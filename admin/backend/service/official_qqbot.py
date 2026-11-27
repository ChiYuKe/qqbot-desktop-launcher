"""Local configuration and connection lifecycle for the official QQ bot."""

from __future__ import annotations

import asyncio
import json
import re
from collections import OrderedDict, deque
from contextlib import aclosing
from datetime import datetime, timezone
from pathlib import Path

import httpx
from websockets.exceptions import ConnectionClosed, WebSocketException

from backend.adapter.official_qqbot import GatewayError, GatewaySession, IncomingMessage, MessageLogDetails, message_log_details
from backend.config import _write_json_atomic
from backend.domain.official_qqbot_plugins import PLUGINS, CommandPlugin
from backend.security.secrets import protect_secret, reveal_secret


EVENT_MESSAGES = {
    "READY": "QQ 网关鉴权成功",
    "RESUMED": "QQ 网关会话已恢复",
    "C2C_MESSAGE_CREATE": "收到单聊消息",
    "GROUP_AT_MESSAGE_CREATE": "收到群聊 @ 消息",
    "GROUP_MESSAGE_CREATE": "收到普通群聊消息",
}


class OfficialQQBotService:
    def __init__(self, path: Path):
        self._path = path
        try:
            self._config = json.loads(path.read_text(encoding="utf-8-sig"))
            if not isinstance(self._config, dict):
                self._config = {}
        except (OSError, ValueError):
            self._config = {}
        self._task: asyncio.Task[None] | None = None
        self._lock = asyncio.Lock()
        self._status = "stopped"
        self._detail = ""
        self._events: deque[dict[str, str]] = deque(maxlen=20)
        self._logs: deque[dict[str, str | int | MessageLogDetails]] = deque(maxlen=200)
        self._log_id = 0
        self._plugin_results: dict[str, dict[str, str]] = {}
        self._session: GatewaySession | None = None
        self._webhook_lock = asyncio.Lock()
        self._webhook_deliveries: OrderedDict[str, dict[str, object]] = OrderedDict()

    def snapshot(self) -> dict:
        enabled = self._enabled_plugins()
        return {
            "app_id": self._config.get("app_id", ""),
            "has_secret": bool(self._config.get("secret")),
            "status": self._status,
            "detail": self._detail,
            "events": list(self._events),
            "logs": list(self._logs),
            "git_push_config": self._git_push_config_snapshot(),
            "plugins": [
                {
                    "id": plugin.id,
                    "name": plugin.name,
                    "command": plugin.command,
                    "kind": plugin.kind,
                    "description": plugin.description,
                    "enabled": plugin in enabled,
                    "last_result": self._plugin_results.get(plugin.id),
                }
                for plugin in PLUGINS
            ],
        }

    def _log(
        self, level: str, source: str, message: str, event_type: str = "", *, chat: MessageLogDetails | None = None,
    ) -> None:
        self._log_id += 1
        self._logs.append({
            "id": self._log_id,
            "time": datetime.now(timezone.utc).isoformat(),
            "level": level,
            "source": source,
            "message": message,
            "event_type": event_type,
            **({"chat": chat} if chat is not None else {}),
        })

    def _enabled_plugins(self) -> tuple[CommandPlugin, ...]:
        enabled = self._config.get("enabled_plugins")
        return tuple(plugin for plugin in PLUGINS if isinstance(enabled, list) and plugin.id in enabled)

    async def set_plugin_enabled(self, plugin_id: str, enabled: bool) -> dict:
        plugin = next((plugin for plugin in PLUGINS if plugin.id == plugin_id), None)
        if plugin is None:
            raise KeyError(plugin_id)
        async with self._lock:
            current = {plugin.id for plugin in self._enabled_plugins()}
            if enabled:
                current.add(plugin_id)
            else:
                current.discard(plugin_id)
            config = {**self._config, "enabled_plugins": sorted(current)}
            _write_json_atomic(self._path, config)
            self._config = config
            label = plugin.command or "GitHub Webhook"
            self._log("INFO", "插件", f"{plugin.name}（{label}）{'已启用' if enabled else '已停用'}")
            return self.snapshot()

    def _git_push_config_snapshot(self) -> dict[str, object]:
        settings = self._config.get("git_push_notifier")
        settings = settings if isinstance(settings, dict) else {}
        groups = settings.get("group_openids")
        groups = groups if isinstance(groups, list) else []
        return {
            "has_webhook_secret": bool(settings.get("webhook_secret")),
            "group_openids": "\n".join(str(group) for group in groups),
            "repository": str(settings.get("repository") or ""),
            "webhook_path": "/webhooks/official-qqbot/github",
        }

    def git_push_webhook_settings(self) -> dict[str, object]:
        """Return decoded webhook credentials for the signature-checking endpoint only."""
        settings = self._config.get("git_push_notifier")
        settings = settings if isinstance(settings, dict) else {}
        protected_secret = settings.get("webhook_secret")
        try:
            secret = reveal_secret(protected_secret) if protected_secret else ""
        except (ValueError, RuntimeError):
            secret = ""
        groups = settings.get("group_openids")
        return {
            "enabled": any(plugin.id == "git-push-notifier" for plugin in self._enabled_plugins()),
            "webhook_secret": secret,
            "group_openids": groups if isinstance(groups, list) else [],
            "repository": str(settings.get("repository") or ""),
        }

    async def configure_git_push_notifier(self, webhook_secret: str, group_openids: str, repository: str) -> dict:
        candidates = [item.strip() for item in re.split(r"[,;\s]+", group_openids) if item.strip()]
        if not candidates:
            raise ValueError("请至少填写一个接收群 OpenID")
        if len(candidates) > 20 or any(not re.fullmatch(r"[A-Za-z0-9_-]{1,256}", item) for item in candidates):
            raise ValueError("群 OpenID 格式无效，最多可填写 20 个群")
        normalized_repository = repository.strip()
        if normalized_repository and not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", normalized_repository):
            raise ValueError("仓库筛选格式应为 owner/repository")

        async with self._lock:
            current = self._config.get("git_push_notifier")
            current = current if isinstance(current, dict) else {}
            saved_secret = current.get("webhook_secret", "")
            if webhook_secret.strip():
                saved_secret = protect_secret(webhook_secret.strip())
            elif not saved_secret:
                raise ValueError("请填写 GitHub Webhook 密钥")
            config = {
                **self._config,
                "git_push_notifier": {
                    "webhook_secret": saved_secret,
                    "group_openids": list(dict.fromkeys(candidates)),
                    "repository": normalized_repository,
                },
            }
            _write_json_atomic(self._path, config)
            self._config = config
            self._log("INFO", "插件", "已保存 Git 推送通知配置")
            return self.snapshot()

    def record_plugin_result(self, plugin_id: str, status: str, detail: str) -> None:
        plugin = next((item for item in PLUGINS if item.id == plugin_id), None)
        if plugin is None:
            return
        self._plugin_results[plugin_id] = {
            "status": status,
            "detail": detail,
            "time": datetime.now(timezone.utc).isoformat(),
        }
        self._log("ERROR" if status == "error" else "INFO", "插件", f"{plugin.name}（{plugin.command or 'GitHub Webhook'}）{detail}")

    def _trim_webhook_deliveries(self) -> None:
        while len(self._webhook_deliveries) > 256:
            removable = next(
                (key for key, value in self._webhook_deliveries.items() if value.get("status") != "processing"),
                None,
            )
            if removable is None:
                break
            self._webhook_deliveries.pop(removable, None)

    async def deliver_git_push(
        self, delivery_id: str, repository: str, branch: str, commit_count: int, message: str,
    ) -> dict[str, object]:
        if not any(plugin.id == "git-push-notifier" for plugin in self._enabled_plugins()):
            raise GatewayError("Git 推送通知插件已停用")
        settings = self.git_push_webhook_settings()
        targets = list(settings["group_openids"])
        if not targets:
            raise GatewayError("尚未配置接收群 OpenID")

        async with self._webhook_lock:
            state = self._webhook_deliveries.get(delivery_id)
            if state and state.get("status") == "sent":
                return {"duplicate": True, "sent_to": len(state.get("sent_to", []))}
            if state and state.get("status") == "processing":
                return {"duplicate": True, "status": "processing"}
            if state is None:
                state = {"status": "processing", "targets": targets, "sent_to": [], "message": message}
                self._webhook_deliveries[delivery_id] = state
            else:
                state["status"] = "processing"
            self._webhook_deliveries.move_to_end(delivery_id)
            self._trim_webhook_deliveries()
            targets = list(state["targets"])
            sent_to = set(state["sent_to"])

        try:
            for group_openid in targets:
                if group_openid in sent_to:
                    continue
                await self.send_group_message(group_openid, str(state["message"]))
                sent_to.add(group_openid)
                async with self._webhook_lock:
                    state["sent_to"] = sorted(sent_to)
            async with self._webhook_lock:
                state["status"] = "sent"
                self._trim_webhook_deliveries()
        except Exception as error:  # noqa: BLE001 - preserve partial delivery state for a GitHub retry
            response = getattr(error, "response", None)
            status_code = getattr(response, "status_code", None)
            detail = f"QQ API HTTP {status_code}" if isinstance(status_code, int) else str(error)[:160] or type(error).__name__
            async with self._webhook_lock:
                state["status"] = "failed"
                self._trim_webhook_deliveries()
            sent_count = len(sent_to)
            self.record_plugin_result("git-push-notifier", "error", f"发送失败（{detail}，已发 {sent_count}/{len(targets)} 群）")
            raise

        self.record_plugin_result("git-push-notifier", "sent", f"已发送到 {len(targets)} 个群：{repository} {branch}（{commit_count} 个提交）")
        return {"duplicate": False, "sent_to": len(targets)}

    async def configure(self, app_id: str, secret: str) -> dict:
        async with self._lock:
            if self._task and not self._task.done():
                raise ValueError("请先停止官方 QQBot，再修改凭证")
            previous = self._config.get("secret", "") if app_id == self._config.get("app_id") else ""
            if not secret and not previous:
                raise ValueError("请输入此 AppID 对应的 AppSecret")
            config = {**self._config, "app_id": app_id, "secret": protect_secret(secret) if secret else previous}
            _write_json_atomic(self._path, config)
            self._config = config
            self._status = "stopped"
            self._detail = ""
            self._events.clear()
            self._plugin_results.clear()
            self._log("INFO", "服务", "接入凭证已保存")
            return self.snapshot()

    async def start(self) -> dict:
        async with self._lock:
            if self._task and not self._task.done():
                return self.snapshot()
            app_id = self._config.get("app_id")
            try:
                secret = reveal_secret(self._config.get("secret"))
            except (ValueError, RuntimeError) as error:
                raise ValueError("无法读取 AppSecret，请重新保存接入凭证") from error
            if not app_id or not secret:
                raise ValueError("请先保存 AppID 和 AppSecret")
            self._status = "connecting"
            self._detail = ""
            self._events.clear()
            self._plugin_results.clear()
            self._log("INFO", "服务", "正在连接 QQ 网关")
            self._task = asyncio.create_task(self._run(app_id, secret))
            return self.snapshot()

    async def stop(self) -> dict:
        async with self._lock:
            was_active = self._status != "stopped"
            if self._task:
                self._task.cancel()
                await asyncio.gather(self._task, return_exceptions=True)
                self._task = None
            self._status = "stopped"
            self._detail = ""
            if was_active:
                self._log("INFO", "服务", "官方 QQBot 已停止")
            return self.snapshot()

    async def send_group_message(self, group_openid: str, content: str) -> str:
        """Send an authorized proactive group message through the active gateway session."""
        session = self._session
        if session is None or self._status != "connected":
            raise GatewayError("官方 QQBot 未连接")
        return await session.send_group_message(group_openid, content)

    async def _run(self, app_id: str, secret: str) -> None:
        async with httpx.AsyncClient(timeout=10) as client:
            session = GatewaySession(client, app_id, secret)
            self._session = session
            pending: asyncio.Queue[tuple[CommandPlugin, IncomingMessage, float]] = asyncio.Queue(maxsize=32)
            worker = asyncio.create_task(self._reply_worker(session, pending))
            try:
                await self._listen(session, pending)
            finally:
                worker.cancel()
                await asyncio.gather(worker, return_exceptions=True)
                if self._session is session:
                    self._session = None

    def _record_plugin_result(self, plugin: CommandPlugin, status: str, detail: str) -> None:
        self.record_plugin_result(plugin.id, status, detail)

    async def _reply_worker(
        self, session: GatewaySession, pending: asyncio.Queue[tuple[CommandPlugin, IncomingMessage, float]],
    ) -> None:
        clock = asyncio.get_running_loop().time
        while True:
            plugin, message, received_at = await pending.get()
            enabled = self._enabled_plugins()
            if plugin not in enabled:
                continue
            if plugin.reply is None:
                continue
            if clock() - received_at > 30:
                self._record_plugin_result(plugin, "error", "等待回复超时")
                continue
            try:
                await session.reply(message, plugin.reply(enabled))
            except httpx.HTTPStatusError as error:
                self._record_plugin_result(plugin, "error", f"QQ 拒绝回复（HTTP {error.response.status_code}）")
            except Exception:
                # A failed handler or API response must not stop the gateway or expose message data.
                self._record_plugin_result(plugin, "error", "回复失败，请检查 QQ 接口和网络")
            else:
                self._record_plugin_result(plugin, "sent", "已回复")

    async def _listen(
        self, session: GatewaySession, pending: asyncio.Queue[tuple[CommandPlugin, IncomingMessage, float]],
    ) -> None:
        seen: OrderedDict[tuple[str, str, str], None] = OrderedDict()
        clock = asyncio.get_running_loop().time
        delay = 2
        while True:
            retry = True
            try:
                async with aclosing(session.events()) as events:
                    async for kind, payload in events:
                        if kind in {"READY", "RESUMED"}:
                            self._status = "connected"
                            self._detail = ""
                            delay = 2
                        self._events.appendleft({"type": kind, "time": datetime.now(timezone.utc).isoformat()})
                        self._log(
                            "INFO", "网关", EVENT_MESSAGES.get(kind, "收到 QQ 网关事件"), kind,
                            chat=message_log_details(kind, payload),
                        )
                        message = IncomingMessage.from_event(kind, payload)
                        if message is None:
                            continue
                        plugin = next((plugin for plugin in self._enabled_plugins() if plugin.command == message.text.lower()), None)
                        key = (message.target_type, message.target_id, message.message_id)
                        if plugin is None or key in seen:
                            continue
                        if pending.full():
                            self._record_plugin_result(plugin, "error", "待回复消息过多，本条已跳过")
                            continue
                        seen[key] = None
                        if len(seen) > 512:
                            seen.popitem(last=False)
                        pending.put_nowait((plugin, message, clock()))
                self._detail = "QQ 网关已断开"
            except GatewayError as error:
                self._detail, retry = str(error), error.retry
            except httpx.HTTPStatusError as error:
                code = error.response.status_code
                self._detail = f"QQ 接口返回 HTTP {code}"
                retry = code >= 500 or code == 429
            except ConnectionClosed as error:
                code = error.rcvd.code if error.rcvd else None
                self._detail = f"QQ 网关已断开（{code}）" if code else "QQ 网关已断开"
                if code == 4004:
                    session.invalidate_token()
                if code is not None and (code in {4006, 4007, 4009} or 4900 <= code <= 4913):
                    session.reset()
                if code == 4008:
                    delay = 60
                if code in {4914, 4915}:
                    self._detail = f"QQ 网关已停用此机器人连接（{code}），请查看开放平台的机器人状态"
                    retry = False
            except (httpx.RequestError, WebSocketException, OSError):
                self._detail = "无法连接 QQ 官方接口，请检查网络"
            except (AttributeError, KeyError, TypeError, ValueError):
                self._detail = "QQ 官方接口返回了无法识别的数据"
            self._status = "reconnecting" if retry else "error"
            detail = f"{self._detail}，{delay} 秒后重连" if retry else self._detail
            self._log("WARN" if retry else "ERROR", "网关", detail)
            if not retry:
                return
            await asyncio.sleep(delay)
            delay = min(delay * 2, 60)
