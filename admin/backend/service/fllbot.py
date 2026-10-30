"""FLLBot 后端代理。

控制台面板不能直接跨端口访问 FLLBot（前端 CSP 只放行本机 6700），
同时也不应该把 FLLBot 的 admin token 交给渲染进程。因此由管理服务
代客请求，并复用 ``security.secrets`` 用 DPAPI 保存令牌。

只允许连接回环地址：FLLBot 是本地后端，代理不应变成任意 URL 转发器。
"""

from __future__ import annotations

import asyncio
import json
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlparse
from urllib.request import Request as UrlRequest, urlopen

import backend.config as runtime_config
from backend.security.secrets import protect_secret, reveal_secret

_LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


class FllBotError(RuntimeError):
    """代理调用失败；``status`` 会透传给 HTTPException。"""

    def __init__(self, message: str, *, status: int = 502) -> None:
        super().__init__(message)
        self.status = status


# --------------------------------------------------------------------------- #
# 连接配置
# --------------------------------------------------------------------------- #


def normalize_base_url(value: str) -> str:
    raw = str(value or "").strip().rstrip("/")
    if not raw:
        raise FllBotError("请填写 FLLBot 地址", status=400)
    if not raw.startswith(("http://", "https://")):
        raw = f"http://{raw}"
    parsed = urlparse(raw)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise FllBotError("FLLBot 地址格式不正确", status=400)
    if (parsed.hostname or "").lower() not in _LOOPBACK_HOSTS:
        raise FllBotError("只允许连接本机 FLLBot（127.0.0.1 / localhost）", status=400)
    return raw


def _resolve_token() -> tuple[str, str]:
    """返回 ``(token, 来源)``：优先已保存令牌，其次 FLLBot 目录里的 admin_token.txt。"""
    record = runtime_config.load_fllbot_connection()
    secret = record.get("token_secret", "")
    if secret:
        try:
            return reveal_secret(secret), "saved"
        except RuntimeError as error:
            raise FllBotError(f"无法解密已保存的 FLLBot 令牌：{error}", status=500) from error
    token = runtime_config.fllbot_token_from_dir()
    return (token, "file") if token else ("", "none")


def resolved_port() -> int:
    """FLLBot 端口：取连接配置里的 base_url，缺省 6701。"""
    record = runtime_config.load_fllbot_connection()
    base = str(record.get("base_url") or runtime_config.DEFAULT_FLLBOT_BASE_URL).rstrip("/")
    parsed = urlparse(base)
    return parsed.port or (443 if parsed.scheme == "https" else 80)


def connection_info() -> dict[str, Any]:
    record = runtime_config.load_fllbot_connection()
    base_url = record.get("base_url") or runtime_config.DEFAULT_FLLBOT_BASE_URL
    try:
        token, source = _resolve_token()
    except FllBotError:
        token, source = "", "error"
    resource_dir = runtime_config.FLLBOT_DIR
    return {
        "base_url": base_url,
        "token_configured": bool(token),
        "token_source": source,
        "configured": bool(base_url and token),
        "default_base_url": runtime_config.DEFAULT_FLLBOT_BASE_URL,
        "resource_dir": str(resource_dir),
        "resource_valid": (resource_dir / "fllbot" / "__init__.py").is_file(),
    }


def save_connection(base_url: str, token: str | None = None) -> dict[str, Any]:
    """保存连接配置。

    ``token`` 为 ``None`` 时保留已保存的令牌；传空串表示清除，改用
    FLLBot 目录下 ``data/admin_token.txt`` 自动读取。
    """
    base = normalize_base_url(base_url)
    current = runtime_config.load_fllbot_connection()
    secret = current.get("token_secret", "")
    if token is not None:
        secret = protect_secret(token.strip()) if token.strip() else ""
    runtime_config.save_fllbot_connection(base, secret)
    return connection_info()


def webui_target() -> dict[str, Any]:
    """返回可直接嵌入 iframe 的 FLLBot 控制台地址（带令牌参数）。"""
    info = connection_info()
    base = str(info.get("base_url") or runtime_config.DEFAULT_FLLBOT_BASE_URL).rstrip("/")
    parsed = urlparse(base)
    port = parsed.port or (443 if parsed.scheme == "https" else 80)

    if not info.get("token_configured"):
        return {
            "available": False,
            "url": "",
            "port": port,
            "reason": "尚未读取到 FLLBot 令牌，请先在「服务 → FLLBot」选择目录或手动填写",
        }
    try:
        token, _ = _resolve_token()
    except FllBotError as error:
        return {"available": False, "url": "", "port": port, "reason": str(error)}
    return {
        "available": True,
        "url": f"{base}/ui?token={quote(token, safe='')}",
        "port": port,
        "reason": "",
    }


# --------------------------------------------------------------------------- #
# 代理请求
# --------------------------------------------------------------------------- #


def _build_path(path: str, query: dict[str, Any] | None = None) -> str:
    if not query:
        return path
    params = {key: value for key, value in query.items() if value is not None and value != ""}
    if not params:
        return path
    return f"{path}?{urlencode(params)}"


def _request(
    method: str,
    path: str,
    *,
    body: dict[str, Any] | None = None,
    timeout: float = 10.0,
) -> Any:
    """同步请求 FLLBot；由 :func:`request` 放到线程里执行。"""
    record = runtime_config.load_fllbot_connection()
    # 还没手工保存过地址时，用默认的 127.0.0.1:6701；配置了 FLLBot 目录即可直接连通。
    base = record.get("base_url") or runtime_config.DEFAULT_FLLBOT_BASE_URL
    if not base:
        raise FllBotError("尚未配置 FLLBot 地址", status=400)

    try:
        token, _ = _resolve_token()
    except FllBotError:
        raise

    data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
    headers = {"Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = f"Bearer {token}"

    request = UrlRequest(f"{base}{path}", data=data, headers=headers, method=method)
    try:
        with urlopen(request, timeout=timeout) as response:
            raw = response.read()
    except HTTPError as error:
        detail = ""
        try:
            payload = json.loads(error.read().decode("utf-8", "replace"))
        except (OSError, ValueError):
            payload = {}
        if isinstance(payload, dict):
            detail = str(payload.get("detail") or payload.get("msg") or "")
        message = detail or f"FLLBot 返回 HTTP {error.code}"
        status = 401 if error.code == 401 else 502
        if error.code == 503:
            status = 503
        raise FllBotError(message, status=status) from error
    except URLError as error:
        reason = getattr(error, "reason", error)
        text = str(reason)
        refused = (
            isinstance(reason, ConnectionRefusedError)
            or getattr(reason, "errno", None) in {10061, 111}
            or "10061" in text
            or "refused" in text.lower()
        )
        if refused:
            raise FllBotError(
                f"FLLBot 未启动：{base} 拒绝连接。请先运行 "
                f"`python -m fllbot run --root <FLLBot 目录>`，再点刷新。",
                status=503,
            ) from error
        raise FllBotError(f"无法连接 FLLBot：{reason}", status=503) from error
    except TimeoutError as error:
        raise FllBotError("FLLBot 响应超时", status=504) from error

    if not raw:
        return {}
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeError, ValueError) as error:
        raise FllBotError("FLLBot 返回了非 JSON 内容", status=502) from error


async def request(
    method: str,
    path: str,
    *,
    body: dict[str, Any] | None = None,
    timeout: float = 10.0,
) -> Any:
    return await asyncio.to_thread(_request, method, path, body=body, timeout=timeout)


# --------------------------------------------------------------------------- #
# 便捷封装
# --------------------------------------------------------------------------- #


async def health() -> dict[str, Any]:
    return await request("GET", "/api/health", timeout=5.0)


async def status() -> dict[str, Any]:
    return await request("GET", "/api/status", timeout=8.0)


async def plugins(group_id: int | None = None) -> list[dict[str, Any]]:
    data = await request("GET", _build_path("/api/plugins", {"group_id": group_id}))
    return data if isinstance(data, list) else []


async def groups() -> list[dict[str, Any]]:
    data = await request("GET", "/api/groups")
    return data if isinstance(data, list) else []


async def plugin_settings(name: str, group_id: int | None = None) -> dict[str, Any]:
    path = _build_path(
        f"/api/plugins/{quote(str(name), safe='')}/settings",
        {"group_id": group_id},
    )
    return await request("GET", path)


async def plugin_readme(name: str) -> dict[str, Any]:
    return await request("GET", f"/api/plugins/{quote(str(name), safe='')}/readme")


_LLM_FIELDS = {
    "enabled",
    "default",
    "base_url",
    "api_key",
    "model",
    "timeout",
    "max_tokens",
    "temperature",
    "max_context_messages",
    "max_context_chars",
    "enable_private",
    "enable_group",
    "trigger",
    "trigger_prefix",
    "persona",
    "chunk_size",
    "cooldown_seconds",
    "system_extra",
}


def _looks_masked(value: Any) -> bool:
    """判断是不是 FLLBot 返回的打码密钥（``abcd...wxyz`` 或纯 ``*``）。"""
    text = str(value or "")
    return "..." in text or (bool(text) and set(text) == {"*"})


async def llm_config() -> dict[str, Any]:
    """读取 LLM 配置（密钥已打码）、可用 provider 与人格列表。"""
    payload = await request("GET", "/api/config", timeout=8.0)
    settings = payload.get("config") if isinstance(payload, dict) else {}
    llm = dict((settings or {}).get("llm") or {}) if isinstance(settings, dict) else {}
    try:
        providers = await request("GET", "/api/llm/providers", timeout=5.0)
    except FllBotError:
        providers = []
    try:
        personas = await request("GET", "/api/personas", timeout=5.0)
    except FllBotError:
        personas = []
    return {
        "config": llm,
        "providers": providers if isinstance(providers, list) else [],
        "personas": [
            str(item.get("name"))
            for item in personas
            if isinstance(item, dict) and item.get("name")
        ]
        if isinstance(personas, list)
        else [],
    }


async def update_llm_config(values: dict[str, Any]) -> dict[str, Any]:
    """合并写入 ``[llm]``；打码或空的 api_key 视为「不修改」。"""
    current = await llm_config()
    llm = dict(current.get("config") or {})
    for key, value in values.items():
        if key not in _LLM_FIELDS:
            continue
        if key == "api_key" and (not value or _looks_masked(value)):
            continue
        llm[key] = value
    # 当前配置里的 api_key 本来就是打码值，直接回写会覆盖真实密钥。
    if _looks_masked(llm.get("api_key")):
        llm.pop("api_key", None)
    providers = llm.get("providers")
    if isinstance(providers, dict):
        for item in providers.values():
            if isinstance(item, dict) and _looks_masked(item.get("api_key")):
                item.pop("api_key", None)
    await request("PATCH", "/api/config", body={"llm": llm}, timeout=10.0)
    return await llm_config()


async def update_plugin_settings(
    name: str,
    values: dict[str, Any],
    group_id: int | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {"values": values}
    if group_id is not None:
        payload["group_id"] = group_id
    return await request("PATCH", f"/api/plugins/{quote(str(name), safe='')}/settings", body=payload)


async def set_plugin_enabled(
    name: str,
    enabled: bool,
    group_id: int | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {"enabled": bool(enabled)}
    if group_id is not None:
        payload["group_id"] = group_id
    return await request("POST", f"/api/plugins/{quote(str(name), safe='')}/enabled", body=payload)


__all__ = [
    "FllBotError",
    "connection_info",
    "groups",
    "health",
    "llm_config",
    "normalize_base_url",
    "plugin_readme",
    "plugin_settings",
    "plugins",
    "request",
    "save_connection",
    "set_plugin_enabled",
    "status",
    "update_llm_config",
    "update_plugin_settings",
    "webui_target",
]
