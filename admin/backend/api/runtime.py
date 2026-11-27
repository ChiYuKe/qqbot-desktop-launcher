"""Runtime HTTP endpoints; application services own the operations."""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse

import backend.config as runtime_config
from backend.api.contracts import BehaviorPayload, ResourcePathPayload, ResourceSetupPayload
from backend.api.dependencies import service

router = APIRouter(prefix="/api")


@router.get("/napcat")
async def napcat_status(request: Request) -> dict[str, Any]:
    return await asyncio.to_thread(service(request).napcat_status)


@router.get("/runtime/resources")
async def runtime_resources(request: Request) -> dict[str, Any]:
    return await asyncio.to_thread(service(request).resources)


@router.get("/runtime/behavior")
async def runtime_behavior(request: Request) -> dict[str, Any]:
    return await asyncio.to_thread(service(request).behavior)


@router.put("/runtime/behavior")
async def update_runtime_behavior(payload: BehaviorPayload, request: Request) -> dict[str, Any]:
    return await asyncio.to_thread(service(request).update_behavior, payload.keep_bot_processes_on_exit)


@router.get("/cache")
async def cache_snapshot(request: Request) -> dict[str, Any]:
    return await asyncio.to_thread(service(request).cache_snapshot)


@router.post("/cache/clear")
async def clear_all_cache(request: Request) -> dict[str, Any]:
    try:
        return await asyncio.to_thread(service(request).clear_all_cache)
    except ValueError as error:
        raise HTTPException(400, str(error)) from error


@router.delete("/cache/{cache_id}")
async def clear_cache(cache_id: str, request: Request) -> dict[str, Any]:
    try:
        return await asyncio.to_thread(service(request).clear_cache, cache_id)
    except ValueError as error:
        raise HTTPException(400, str(error)) from error


@router.put("/runtime/resources/{kind}")
async def update_runtime_resource(kind: str, payload: ResourcePathPayload, request: Request) -> dict[str, Any]:
    try:
        return await asyncio.to_thread(service(request).update_resource, kind, payload.path)
    except ValueError as error:
        raise HTTPException(400, str(error)) from error


@router.post("/runtime/setup")
async def start_runtime_setup(request: Request, payload: ResourceSetupPayload | None = None) -> dict[str, Any]:
    try:
        kinds = payload.kinds if payload else ["nonebot"]
        # ResourceSetupManager.start schedules its worker on this event loop;
        # only the long-running work inside that task is moved to a thread.
        return service(request).start_resource_setup(kinds)
    except ValueError as error:
        raise HTTPException(400, str(error)) from error


@router.get("/runtime/setup/installer-log")
async def runtime_setup_installer_log() -> FileResponse:
    log_path = runtime_config.PROCESS_LOG_DIR / "napcat-installer.log"
    if not log_path.is_file():
        raise HTTPException(404, "还没有 NapCatInstaller.exe 日志")
    return FileResponse(log_path, media_type="text/plain; charset=gb18030", filename="napcat-installer.log")


@router.get("/runtime/setup/{job_id}")
async def runtime_setup_status(job_id: str, request: Request) -> dict[str, Any]:
    return await asyncio.to_thread(service(request).resource_setup_status, job_id)


@router.get("/napcat/qrcode")
async def napcat_qrcode() -> FileResponse:
    candidates = list(runtime_config.NAPCAT_DIR.rglob("qrcode.png")) if runtime_config.NAPCAT_DIR.exists() else []
    if not candidates:
        raise HTTPException(status_code=404, detail="当前没有可用的 NapCat 登录二维码")
    latest = max(candidates, key=lambda item: item.stat().st_mtime)
    return FileResponse(latest, media_type="image/png", headers={"Cache-Control": "no-store"})
