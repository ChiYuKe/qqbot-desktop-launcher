"""System HTTP endpoints; application services own the operations."""

from __future__ import annotations

import asyncio
from typing import Any

import psutil
from fastapi import APIRouter, HTTPException, Request

import backend.config as runtime_config
from backend.api.contracts import DiagnosticsResponse, HealthResponse, SessionResponse, WebSocketTicketResponse
from backend.security.session import create_websocket_ticket
from backend.service.diagnostics import collect_diagnostics

API_PROTOCOL_VERSION = 4

router = APIRouter(prefix="/api")


@router.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    return HealthResponse(
        ok=True,
        api_version=API_PROTOCOL_VERSION,
        cpu=psutil.cpu_percent(interval=None),
        memory=psutil.virtual_memory().percent,
    )


@router.get("/session", response_model=SessionResponse)
async def session_status() -> SessionResponse:
    """Cheap authenticated probe used by the desktop supervisor."""
    return SessionResponse(ok=True)


@router.post("/ws/ticket", response_model=WebSocketTicketResponse)
async def websocket_ticket() -> WebSocketTicketResponse:
    return WebSocketTicketResponse(ticket=create_websocket_ticket())


@router.get("/diagnostics", response_model=DiagnosticsResponse)
async def diagnostics(request: Request) -> DiagnosticsResponse:
    payload = await asyncio.to_thread(
        collect_diagnostics,
        request.app.state.repository,
        request.app.state.bot_manager,
    )
    return DiagnosticsResponse.model_validate(payload)


@router.post("/internal/shutdown")
async def request_shutdown(request: Request) -> dict[str, bool]:
    server = getattr(request.app.state, "uvicorn_server", None)
    if server is None:
        raise HTTPException(503, "当前管理服务不支持优雅关闭")
    server.should_exit = True
    # 桌面端根据该标记决定是否跳过整树 taskkill，避免误杀需保留的 Bot 进程。
    return {"ok": True, "keep_bot_processes": runtime_config.keep_bot_processes_on_exit()}


@router.get("/system")
async def system_info(request: Request) -> dict[str, Any]:
    snapshots = await asyncio.to_thread(request.app.state.bot_manager.list)
    return {
        "cpu": psutil.cpu_percent(interval=None),
        "memory": psutil.virtual_memory().percent,
        "memory_total": psutil.virtual_memory().total,
        "running_bots": sum(item["status"] in {"running", "login_required"} for item in snapshots),
    }


@router.get("/logs")
async def list_logs(request: Request) -> list[dict[str, Any]]:
    return request.app.state.event_bus.history()


@router.post("/logs/clear")
async def clear_logs(request: Request) -> dict[str, bool]:
    await request.app.state.event_bus.clear()
    return {"ok": True}
