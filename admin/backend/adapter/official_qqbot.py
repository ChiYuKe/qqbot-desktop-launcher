"""QQ Open Platform WebSocket transport."""

from __future__ import annotations

import asyncio
import json
import re
import time
from collections.abc import AsyncIterator, Mapping
from dataclasses import dataclass, field
from typing import TypedDict
from urllib.parse import urlsplit

import httpx
from websockets.asyncio.client import connect


TOKEN_URL = "https://bots.qq.com/app/getAppAccessToken"
API_URL = "https://api.sgroup.qq.com"
GATEWAY_URL = f"{API_URL}/gateway"
GROUP_AND_C2C_EVENTS = 1 << 25
MENTION_PREFIX = re.compile(r"^(?:<@!?[A-Za-z0-9_-]+>\s*)+")
GROUP_MESSAGE_EVENTS = {"GROUP_AT_MESSAGE_CREATE", "GROUP_MESSAGE_CREATE"}


class MessageLogDetails(TypedDict):
    scope: str
    group_name: str
    group_openid: str
    sender_name: str
    sender_openid: str
    content: str
    attachment_count: int


def _log_text(value: object, limit: int = 256) -> str:
    if not isinstance(value, str):
        return ""
    text = value.strip()
    return text if len(text) <= limit else text[:limit] + "…"


def message_log_details(kind: str, payload: object) -> MessageLogDetails | None:
    is_group = kind in GROUP_MESSAGE_EVENTS
    if (not is_group and kind != "C2C_MESSAGE_CREATE") or not isinstance(payload, Mapping):
        return None
    author = payload.get("author")
    author = author if isinstance(author, Mapping) else {}
    attachments = payload.get("attachments")
    return {
        "scope": "group" if is_group else "direct",
        "group_name": _log_text(payload.get("group_name")) if is_group else "",
        "group_openid": _log_text(payload.get("group_openid")) if is_group else "",
        "sender_name": _log_text(author.get("username")) or _log_text(author.get("nickname")),
        "sender_openid": _log_text(author.get("member_openid" if is_group else "user_openid")),
        "content": _log_text(payload.get("content"), limit=4000),
        "attachment_count": len(attachments) if isinstance(attachments, list) else 0,
    }


class GatewayError(Exception):
    def __init__(self, message: str, *, retry: bool = True):
        super().__init__(message)
        self.retry = retry


@dataclass(frozen=True)
class IncomingMessage:
    target_type: str
    target_id: str
    message_id: str
    text: str

    @classmethod
    def from_event(cls, kind: str, data: object) -> "IncomingMessage | None":
        if kind not in {"C2C_MESSAGE_CREATE", "GROUP_AT_MESSAGE_CREATE"} or not isinstance(data, Mapping):
            return None
        author = data.get("author")
        author = author if isinstance(author, Mapping) else {}
        if author.get("bot"):
            return None
        group = kind == "GROUP_AT_MESSAGE_CREATE"
        target = data.get("group_openid") if group else author.get("user_openid")
        message_id, content = data.get("id"), data.get("content")
        if not isinstance(target, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,256}", target):
            return None
        if not isinstance(message_id, str) or not message_id or not isinstance(content, str):
            return None
        text = content.strip()
        if group:
            text = MENTION_PREFIX.sub("", text)
        return cls("groups" if group else "users", target, message_id, text)


@dataclass
class GatewaySession:
    client: httpx.AsyncClient
    app_id: str
    secret: str = field(repr=False)
    id: str = ""
    sequence: int | None = None
    _token: str = field(default="", init=False, repr=False)
    _token_expires_at: float = field(default=0, init=False)
    _token_lock: asyncio.Lock = field(default_factory=asyncio.Lock, init=False)

    def reset(self) -> None:
        self.id = ""
        self.sequence = None

    def invalidate_token(self) -> None:
        self._token_expires_at = 0

    async def _headers(self) -> dict[str, str]:
        async with self._token_lock:
            if time.monotonic() >= self._token_expires_at:
                response = await self.client.post(TOKEN_URL, json={"appId": self.app_id, "clientSecret": self.secret})
                response.raise_for_status()
                payload = response.json()
                token = payload.get("access_token")
                if not isinstance(token, str) or not token:
                    raise GatewayError("QQ 未签发访问凭证，请检查 AppID 和 AppSecret", retry=False)
                lifetime = int(payload.get("expires_in") or 7200)
                self._token = token
                self._token_expires_at = time.monotonic() + max(0, lifetime - min(60, lifetime / 2))
            return {"Authorization": f"QQBot {self._token}", "X-Union-Appid": self.app_id}

    async def reply(self, message: IncomingMessage, content: str) -> None:
        url = f"{API_URL}/v2/{message.target_type}/{message.target_id}/messages"
        payload = {"content": content, "msg_type": 0, "msg_id": message.message_id, "msg_seq": 1}
        response = await self.client.post(url, headers=await self._headers(), json=payload)
        if response.status_code == 401:
            self.invalidate_token()
            response = await self.client.post(url, headers=await self._headers(), json=payload)
        response.raise_for_status()
        if not response.json().get("id"):
            raise GatewayError("QQ 未确认消息已发送")

    async def send_group_message(self, group_openid: str, content: str) -> str:
        """Send a group message without a msg_id (a platform-authorized push)."""
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,256}", group_openid):
            raise ValueError("无效的群聊 OpenID")
        url = f"{API_URL}/v2/groups/{group_openid}/messages"
        payload = {"content": content, "msg_type": 0}
        response = await self.client.post(url, headers=await self._headers(), json=payload)
        if response.status_code == 401:
            self.invalidate_token()
            response = await self.client.post(url, headers=await self._headers(), json=payload)
        response.raise_for_status()
        message_id = response.json().get("id")
        if not isinstance(message_id, str) or not message_id:
            raise GatewayError("QQ 未确认群消息已发送")
        return message_id

    async def events(self) -> AsyncIterator[tuple[str, object]]:
        headers = await self._headers()
        response = await self.client.get(GATEWAY_URL, headers=headers)
        if response.status_code == 401:
            self.invalidate_token()
            headers = await self._headers()
            response = await self.client.get(GATEWAY_URL, headers=headers)
        if response.status_code in {401, 403, 404}:
            raise GatewayError("QQ 网关拒绝接入，请检查 WebSocket 权限和 IP 白名单", retry=False)
        response.raise_for_status()
        url = response.json().get("url")
        if not isinstance(url, str) or urlsplit(url).scheme != "wss":
            raise GatewayError("QQ 返回了无效的 WebSocket 地址", retry=False)

        async with connect(url, open_timeout=10, close_timeout=2) as socket:
            hello = json.loads(await asyncio.wait_for(socket.recv(), 10))
            if hello.get("op") != 10:
                raise GatewayError("QQ 网关未发送握手消息")
            interval = float(hello["d"]["heartbeat_interval"]) / 1000
            if not 0 < interval <= 300:
                raise GatewayError("QQ 网关返回了无效的心跳间隔")
            authorization = headers["Authorization"]
            if self.id:
                payload = {"op": 6, "d": {"token": authorization, "session_id": self.id, "seq": self.sequence}}
            else:
                payload = {"op": 2, "d": {"token": authorization, "intents": GROUP_AND_C2C_EVENTS, "shard": [0, 1]}}
            await socket.send(json.dumps(payload))

            clock = asyncio.get_running_loop().time
            heartbeat_at = clock() + interval
            ready_by = clock() + 20
            awaiting_ack = False
            while True:
                now = clock()
                if now >= ready_by:
                    raise GatewayError("QQ 网关鉴权超时")
                if now >= heartbeat_at:
                    if awaiting_ack:
                        raise GatewayError("QQ 网关心跳超时")
                    await socket.send(json.dumps({"op": 1, "d": self.sequence}))
                    awaiting_ack = True
                    heartbeat_at = now + interval
                try:
                    raw = await asyncio.wait_for(socket.recv(), min(heartbeat_at, ready_by) - clock())
                except TimeoutError:
                    continue
                event = json.loads(raw)
                match event.get("op"):
                    case 0:
                        kind = event.get("t")
                        if isinstance(event.get("s"), int):
                            self.sequence = event["s"]
                        if kind == "READY":
                            self.id = event["d"]["session_id"]
                        if kind in {"READY", "RESUMED"}:
                            ready_by = float("inf")
                        if isinstance(kind, str) and kind.isascii() and kind.replace("_", "").isalnum() and len(kind) <= 80:
                            yield kind, event.get("d")
                    case 1:
                        await socket.send(json.dumps({"op": 1, "d": self.sequence}))
                    case 7:
                        raise GatewayError("QQ 网关要求重新连接")
                    case 9:
                        had_session = bool(self.id)
                        if event.get("d") is not True:
                            self.reset()
                        raise GatewayError("QQ 网关拒绝会话，请检查事件订阅权限", retry=had_session)
                    case 11:
                        awaiting_ack = False
