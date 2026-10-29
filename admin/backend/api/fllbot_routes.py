"""FLLBot 管理 API 代理路由。

面板通过控制台自己的 6700 端口访问这些接口，由管理服务带上
DPAPI 保存的 admin token 转发给本机 FLLBot。
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from backend.service import fllbot, fllbot_process

router = APIRouter(prefix="/api/fllbot", tags=["fllbot"])


class FllbotConnectionPayload(BaseModel):
    base_url: str = Field(min_length=1, max_length=300)
    token: str | None = Field(default=None, max_length=1000)


class FllbotPluginEnabledPayload(BaseModel):
    enabled: bool = True
    group_id: int | None = Field(default=None, ge=1)


class FllbotPluginSettingsPayload(BaseModel):
    values: dict[str, Any] = Field(default_factory=dict)
    group_id: int | None = Field(default=None, ge=1)


def _translate(error: Exception) -> HTTPException:
    return HTTPException(status_code=getattr(error, "status", 500), detail=str(error))


@router.get("/connection")
async def read_connection() -> dict[str, Any]:
    return fllbot.connection_info()


@router.put("/connection")
async def write_connection(payload: FllbotConnectionPayload) -> dict[str, Any]:
    try:
        return fllbot.save_connection(payload.base_url, payload.token)
    except fllbot.FllBotError as error:
        raise _translate(error) from error


@router.get("/webui")
async def read_webui() -> dict[str, Any]:
    """可直接嵌入 iframe 的 FLLBot 控制台地址。"""
    return fllbot.webui_target()


@router.get("/status")
async def read_status() -> dict[str, Any]:
    """轻量探活；离线时返回 ``online: false`` 而不是错误码，方便面板直接渲染。"""
    try:
        health = await fllbot.health()
    except fllbot.FllBotError as error:
        return {"online": False, "version": "", "uptime_seconds": 0, "error": str(error)}
    return {
        "online": bool(health.get("ok", True)),
        "version": str(health.get("version") or ""),
        "uptime_seconds": float(health.get("uptime_seconds") or 0),
        "connections": int(health.get("connections") or 0),
        "error": "",
    }


@router.get("/plugins")
async def read_plugins(group_id: int | None = Query(default=None, ge=1)) -> list[dict[str, Any]]:
    try:
        return await fllbot.plugins(group_id)
    except fllbot.FllBotError as error:
        raise _translate(error) from error


@router.post("/plugins/{name}/enabled")
async def write_plugin_enabled(name: str, payload: FllbotPluginEnabledPayload) -> dict[str, Any]:
    try:
        return await fllbot.set_plugin_enabled(name, payload.enabled, payload.group_id)
    except fllbot.FllBotError as error:
        raise _translate(error) from error


@router.get("/plugins/{name}/settings")
async def read_plugin_settings(
    name: str,
    group_id: int | None = Query(default=None, ge=1),
) -> dict[str, Any]:
    try:
        return await fllbot.plugin_settings(name, group_id)
    except fllbot.FllBotError as error:
        raise _translate(error) from error


@router.patch("/plugins/{name}/settings")
async def write_plugin_settings(name: str, payload: FllbotPluginSettingsPayload) -> dict[str, Any]:
    try:
        return await fllbot.update_plugin_settings(name, payload.values, payload.group_id)
    except fllbot.FllBotError as error:
        raise _translate(error) from error


@router.get("/groups")
async def read_groups() -> list[dict[str, Any]]:
    try:
        return await fllbot.groups()
    except fllbot.FllBotError as error:
        raise _translate(error) from error


@router.get("/process")
async def read_process() -> dict[str, Any]:
    """FLLBot 进程状态（managed / external / 未运行）。"""
    return fllbot_process.manager.status()


@router.post("/process/start")
async def start_process() -> dict[str, Any]:
    try:
        return await fllbot_process.manager.start()
    except fllbot_process.ProcessError as error:
        raise _translate(error) from error


@router.post("/process/stop")
async def stop_process() -> dict[str, Any]:
    try:
        return await fllbot_process.manager.stop()
    except fllbot_process.ProcessError as error:
        raise _translate(error) from error


@router.get("/process/logs")
async def read_process_logs(lines: int = Query(default=120, ge=10, le=1000)) -> dict[str, Any]:
    manager = fllbot_process.manager
    return {"path": str(manager.log_path), "lines": manager.logs(lines)}
