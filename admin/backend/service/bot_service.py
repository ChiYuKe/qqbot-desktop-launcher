from __future__ import annotations

from dataclasses import replace

import re
from pathlib import Path
from uuid import uuid4

import backend.config as runtime_config
from backend.config import DEFAULT_NAPCAT_PORT, SCRIPT_DIR
from backend.adapter.launch_script import write_launch_script
from backend.database.repository import BotRepository
from backend.database.stats_repository import MessageStatsRepository
from backend.domain.errors import ConflictError
from backend.domain.models import BotConfig, framework_label
from backend.event.bus import EventBus
from backend.manager.bot_manager import BotManager
from backend.security.secrets import protect_secret
from backend.service import fllbot as fllbot_service
from backend.service.cache_service import CacheService
from backend.service.resource_setup import ResourceSetupManager

FRAMEWORKS = {"nonebot", "astrbot", "fllbot"}


class BotService:
    # Compatibility for existing local callers; script generation lives in the adapter layer.
    _write_script = staticmethod(write_launch_script)

    def __init__(self, repository: BotRepository, manager: BotManager, event_bus: EventBus, stats: MessageStatsRepository) -> None:
        self.repository = repository
        self.manager = manager
        self.event_bus = event_bus
        self.stats = stats
        self.resource_setup = ResourceSetupManager()
        self.cache = CacheService()

    async def shutdown(self) -> None:
        await self.resource_setup.shutdown()

    def list_bots(self) -> list[dict]:
        return self.manager.list()

    def _present(self, bot: BotConfig) -> dict:
        return self.manager.snapshot(bot)

    def create(
        self,
        name: str,
        qq: str,
        port: int,
        password: str | None = None,
        napcat_port: int | None = None,
        framework: str = "nonebot",
    ) -> BotConfig:
        name = name.strip()
        qq = qq.strip()
        framework = framework.strip().lower()
        if not name or not re.fullmatch(r"\d{5,20}", qq):
            raise ValueError("Bot 名称不能为空，QQ 号必须是 5-20 位数字")
        if framework not in FRAMEWORKS:
            raise ValueError("机器人框架必须是 NoneBot、AstrBot 或 FLLBot")
        if self.repository.exists_port(port, framework=framework):
            raise ConflictError(f"端口 {port} 已被占用")
        if self.repository.exists_qq(qq):
            raise ConflictError("这个 QQ 号已经存在")
        if framework == "fllbot":
            self._ensure_fllbot_instance(port)
        selected_napcat_port = napcat_port or self._next_napcat_port()
        if not 1024 <= selected_napcat_port <= 65535:
            raise ValueError("NapCat WebUI 端口必须在 1024-65535 之间")
        if self.repository.exists_napcat_port(selected_napcat_port):
            raise ConflictError(f"NapCat WebUI 端口 {selected_napcat_port} 已被占用")
        bot_id = uuid4().hex[:12]
        script = self._create_script(bot_id, port, framework)
        bot = BotConfig(id=bot_id, name=name, qq=qq, port=port, framework=framework, napcat_port=selected_napcat_port, script=str(script), password_secret=protect_secret(password))
        self.repository.create(bot)
        self.manager.refresh_bot_index()
        self.manager.napcat.sync_onebot_port(bot, runtime_config.ensure_onebot_access_token())
        return bot

    def _next_napcat_port(self) -> int:
        used = {bot.napcat_port for bot in self.repository.list()}
        port = DEFAULT_NAPCAT_PORT
        while port in used and port < 65535:
            port += 1
        return port

    @staticmethod
    def _fllbot_port() -> int:
        return fllbot_service.resolved_port()

    def _ensure_fllbot_instance(self, port: int) -> None:
        expected = self._fllbot_port()
        if int(port) != expected:
            raise ValueError(f"FLLBot 实例固定监听 {expected}，请把 OneBot 连接端口设为 {expected}")

    def _create_script(self, bot_id: str, port: int, framework: str) -> Path:
        SCRIPT_DIR.mkdir(parents=True, exist_ok=True)
        script = SCRIPT_DIR / f"{bot_id}.ps1"
        write_launch_script(script, bot_id, port, framework)
        return script


    async def delete(self, bot_id: str) -> None:
        bot = self.manager.get(bot_id)
        await self.manager.stop_now(bot_id, "删除")
        self.repository.delete(bot_id)
        runtime_config.forget_astrbot_dashboard_password(bot_id)
        self.manager.refresh_bot_index()
        self.stats.remove_bot(bot_id)
        script = Path(bot.script)
        if script.exists() and script.parent == SCRIPT_DIR:
            script.unlink()
        await self.event_bus.publish("INFO", "系统", f"删除了 Bot「{bot_id}」")

    async def action(self, bot_id: str, action: str) -> dict:
        bot = self.manager.get(bot_id)
        if action in {"start", "restart"}:
            write_launch_script(Path(bot.script), bot.id, bot.port, bot.framework)
        return await self.manager.request_action(bot_id, action)

    async def update_password(self, bot_id: str, password: str | None) -> None:
        bot = self.manager.get(bot_id)
        self.repository.update_password(bot_id, protect_secret(password))
        await self.event_bus.publish("INFO", bot.name, "已更新密码回退配置")

    async def update_port(self, bot_id: str, port: int) -> None:
        bot = self.manager.get(bot_id)
        if not 1024 <= port <= 65535:
            raise ValueError("端口必须在 1024-65535 之间")
        if bot.framework == "fllbot" and port != fllbot_service.resolved_port():
            raise ValueError(f"FLLBot 固定使用端口 {fllbot_service.resolved_port()}，无需手动修改")
        if self.repository.exists_port(port, exclude_bot_id=bot_id, framework=bot.framework):
            raise ConflictError(f"端口 {port} 已被其他 Bot 占用")
        write_launch_script(Path(bot.script), bot.id, port, bot.framework)
        self.repository.update_port(bot_id, port)
        updated = self.repository.get(bot_id)
        if updated:
            self.manager.napcat.sync_onebot_port(updated, runtime_config.ensure_onebot_access_token())
        await self.event_bus.publish("INFO", bot.name, f"已更新 OneBot 端口为 {port}，已同步 NapCat 配置，重启 Bot 后生效")

    async def update_framework(self, bot_id: str, framework: str) -> None:
        bot = self.manager.get(bot_id)
        framework = framework.strip().lower()
        if framework not in FRAMEWORKS:
            raise ValueError("机器人框架必须是 NoneBot、AstrBot 或 FLLBot")
        if self.manager.is_running(bot_id):
            raise ValueError("请先停止 Bot，再切换机器人框架")

        note = ""
        if framework == "fllbot":
            expected = self._fllbot_port()
            if int(bot.port) != expected:
                # 切到 FLLBot 时端口由实例决定，顺手把账号端口带过去，免得用户再手动改一次。
                if self.repository.exists_port(expected, exclude_bot_id=bot_id, framework="fllbot"):
                    raise ValueError(f"FLLBot 需要端口 {expected}，但该端口已被其他账号占用")
                old_port = bot.port
                bot = replace(bot, port=expected)
                note = f"，并把 OneBot 端口从 {old_port} 调整为 {expected}"

        if framework != "fllbot" and (bot.framework == "fllbot" or self.repository.exists_port(bot.port, exclude_bot_id=bot_id, framework=framework)):
            # Leaving a shared service needs an independent listener port.
            candidate = 2234
            while candidate <= 65535 and self.repository.exists_port(candidate, exclude_bot_id=bot_id):
                candidate += 1
            if candidate > 65535:
                raise ConflictError("没有可用的 OneBot 端口")
            bot = replace(bot, port=candidate)
            note += f"，独立 OneBot 端口调整为 {candidate}"
        write_launch_script(Path(bot.script), bot.id, bot.port, framework)
        self.repository.update_framework_port(bot_id, framework, bot.port)
        updated = self.repository.get(bot_id)
        if updated:
            self.manager.napcat.sync_onebot_port(updated, runtime_config.ensure_onebot_access_token())
        await self.event_bus.publish(
            "INFO", bot.name, f"已切换机器人框架为 {framework_label(framework)}{note}，重启 Bot 后生效"
        )

    async def update_napcat_port(self, bot_id: str, port: int) -> None:
        bot = self.manager.get(bot_id)
        if not 1024 <= port <= 65535:
            raise ValueError("NapCat WebUI 端口必须在 1024-65535 之间")
        if self.repository.exists_napcat_port(port, exclude_bot_id=bot_id):
            raise ConflictError(f"NapCat WebUI 端口 {port} 已被其他 Bot 占用")
        self.repository.update_napcat_port(bot_id, port)
        await self.event_bus.publish("INFO", bot.name, f"已更新 NapCat WebUI 端口为 {port}，重启 Bot 后生效")

    def webui_status(self, bot_id: str) -> dict[str, object]:
        bot = self.manager.get(bot_id)
        napcat = runtime_config.napcat_webui_credentials(bot.id, bot.napcat_port)
        # Do not include the token in the status response. It is returned only
        # when the user explicitly opens or copies the NapCat login details.
        napcat.pop("token", None)
        result: dict[str, object] = {"napcat": napcat}
        if bot.framework == "astrbot":
            result["astrbot"] = runtime_config.astrbot_dashboard_status(bot.id, bot.napcat_port)
        return result

    def napcat_webui_credentials(self, bot_id: str) -> dict[str, object]:
        bot = self.manager.get(bot_id)
        return runtime_config.napcat_webui_credentials(bot.id, bot.napcat_port)

    def astrbot_webui_credentials(self, bot_id: str) -> dict[str, object]:
        bot = self.manager.get(bot_id)
        if bot.framework != "astrbot":
            raise ValueError("只有 AstrBot 账号可以打开 AstrBot WebUI")
        return runtime_config.astrbot_webui_credentials(bot.id, bot.napcat_port)

    def save_astrbot_password(self, bot_id: str, password: str) -> dict[str, object]:
        bot = self.manager.get(bot_id)
        if bot.framework != "astrbot":
            raise ValueError("只有 AstrBot 账号可以保存 WebUI 密码")
        status = runtime_config.astrbot_dashboard_status(bot.id, bot.napcat_port)
        return runtime_config.save_astrbot_dashboard_password(bot.id, str(status["username"]), password)

    def astrbot_password(self, bot_id: str) -> dict[str, str]:
        bot = self.manager.get(bot_id)
        if bot.framework != "astrbot":
            raise ValueError("只有 AstrBot 账号可以读取 WebUI 密码")
        return runtime_config.astrbot_dashboard_password(bot.id)

    def clear_astrbot_password(self, bot_id: str) -> dict[str, bool]:
        bot = self.manager.get(bot_id)
        if bot.framework != "astrbot":
            raise ValueError("只有 AstrBot 账号可以清除 WebUI 密码")
        runtime_config.forget_astrbot_dashboard_password(bot.id)
        return {"ok": True, "password_saved": False}

    def reset_astrbot_password(self, bot_id: str) -> dict[str, object]:
        bot = self.manager.get(bot_id)
        if bot.framework != "astrbot":
            raise ValueError("只有 AstrBot 账号可以重置 WebUI 密码")
        return runtime_config.reset_astrbot_dashboard_password(bot.id)

    async def command(self, bot_id: str, command: str) -> dict:
        command = command.strip()
        quick_login = re.fullmatch(r"-q\s+(\d{5,20})", command, flags=re.IGNORECASE)
        if not quick_login:
            quick_index = re.fullmatch(r"-q\s+(\d{1,4})", command, flags=re.IGNORECASE)
            if not quick_index:
                raise ValueError("目前支持的控制指令是：-q QQ号，或使用日志中的序号，例如 -q 2")
            target_index = quick_index.group(1)
            target_qq = None
            for event in self.event_bus.history():
                found = re.search(rf"(?:^|\s){re.escape(target_index)}\.\s*(\d{{5,20}})\s+", str(event.get("message", "")))
                if found:
                    target_qq = found.group(1)
                    break
            if not target_qq:
                raise ValueError(f"历史日志中没有找到快速登录序号 {target_index}")
            quick_login = re.fullmatch(r"(\d{5,20})", target_qq)
        return await self.manager.request_login(bot_id, quick_login.group(1))

    def napcat_status(self) -> dict:
        snapshots = self.manager.list()
        return {
            "available": self.manager.napcat.available,
            "path": str(runtime_config.NAPCAT_EXE),
            "running": sum(bool(item.get("runtime", {}).get("napcat", {}).get("running")) for item in snapshots),
        }

    def resources(self) -> dict:
        return runtime_config.resource_status()

    def behavior(self) -> dict[str, bool]:
        return runtime_config.behavior_settings()

    def update_behavior(self, keep_bot_processes_on_exit: bool) -> dict[str, bool]:
        return runtime_config.set_keep_bot_processes_on_exit(keep_bot_processes_on_exit)

    def update_resource(self, kind: str, path: str) -> dict:
        return runtime_config.set_resource_path(kind, path)

    def start_resource_setup(self, kinds: list[str] | None = None) -> dict:
        return self.resource_setup.start(kinds, self.repository.list())

    def resource_setup_status(self, job_id: str | None = None) -> dict:
        return self.resource_setup.status(job_id)

    def _cache_context(self) -> dict[str, object]:
        bots = self.manager.list()
        active_statuses = {"running", "starting", "restarting", "login_required"}
        return {
            "running_bot_ids": {
                str(bot["id"])
                for bot in bots
                if bot.get("status") in active_statuses
            },
            "running_astrbot_bot_ids": {
                str(bot["id"])
                for bot in bots
                if bot.get("framework") == "astrbot" and bot.get("status") in active_statuses
            },
            "nonebot_running": any(
                bot.get("framework") == "nonebot"
                and bot.get("status") in active_statuses
                for bot in bots
            ),
            "astrbot_running": any(
                bot.get("framework") == "astrbot" and bot.get("status") in active_statuses
                for bot in bots
            ),
            "setup_running": self.resource_setup.status().get("status") == "running",
            "bot_labels": {str(bot["id"]): str(bot.get("name") or bot["id"]) for bot in bots},
        }

    def cache_snapshot(self) -> dict:
        return self.cache.snapshot(**self._cache_context())

    def clear_cache(self, cache_id: str) -> dict:
        return self.cache.clear(cache_id, **self._cache_context())

    def clear_all_cache(self) -> dict:
        return self.cache.clear_all(**self._cache_context())
