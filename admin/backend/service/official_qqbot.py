"""Local configuration and connection lifecycle for the official QQ bot."""

from __future__ import annotations

import asyncio
import json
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

    def snapshot(self) -> dict:
        enabled = self._enabled_plugins()
        return {
            "app_id": self._config.get("app_id", ""),
            "has_secret": bool(self._config.get("secret")),
            "status": self._status,
            "detail": self._detail,
            "events": list(self._events),
            "logs": list(self._logs),
            "plugins": [
                {
                    "id": plugin.id,
                    "name": plugin.name,
                    "command": plugin.command,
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
            self._log("INFO", "插件", f"{plugin.name}（{plugin.command}）{'已启用' if enabled else '已停用'}")
            return self.snapshot()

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

    async def _run(self, app_id: str, secret: str) -> None:
        async with httpx.AsyncClient(timeout=10) as client:
            session = GatewaySession(client, app_id, secret)
            pending: asyncio.Queue[tuple[CommandPlugin, IncomingMessage, float]] = asyncio.Queue(maxsize=32)
            worker = asyncio.create_task(self._reply_worker(session, pending))
            try:
                await self._listen(session, pending)
            finally:
                worker.cancel()
                await asyncio.gather(worker, return_exceptions=True)

    def _record_plugin_result(self, plugin: CommandPlugin, status: str, detail: str) -> None:
        self._plugin_results[plugin.id] = {"status": status, "detail": detail, "time": datetime.now(timezone.utc).isoformat()}
        self._log("ERROR" if status == "error" else "INFO", "插件", f"{plugin.name}（{plugin.command}）{detail}")

    async def _reply_worker(
        self, session: GatewaySession, pending: asyncio.Queue[tuple[CommandPlugin, IncomingMessage, float]],
    ) -> None:
        clock = asyncio.get_running_loop().time
        while True:
            plugin, message, received_at = await pending.get()
            enabled = self._enabled_plugins()
            if plugin not in enabled:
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
