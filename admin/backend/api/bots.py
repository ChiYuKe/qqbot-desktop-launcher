"""Bots HTTP endpoints; application services own the operations."""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, HTTPException, Request

from backend.api.contracts import (
    AstrbotPasswordPayload,
    BotCommandPayload,
    BotCreatePayload,
    BotFrameworkPayload,
    BotPasswordPayload,
    BotPortPayload,
)
from backend.api.dependencies import service
from backend.domain.errors import DomainError

router = APIRouter(prefix="/api")


@router.get("/bots")
async def list_bots(request: Request) -> list[dict[str, Any]]:
    return await asyncio.to_thread(service(request).list_bots)


@router.get("/operations/{operation_id}")
async def operation_status(operation_id: str, request: Request) -> dict[str, Any]:
    operation = request.app.state.bot_manager.operation(operation_id)
    if operation is None:
        raise HTTPException(404, "操作不存在或已过期")
    return operation


@router.post("/bots")
async def create_bot(payload: BotCreatePayload, request: Request) -> dict[str, Any]:
    try:
        bot = service(request).create(payload.name, payload.qq, payload.port, payload.password, payload.napcat_port, payload.framework)
        await request.app.state.event_bus.publish(
            "INFO", "系统", f"创建了 Bot「{bot.name}」，NapCat WebUI 端口 {bot.napcat_port}，OneBot 端口 {bot.port}"
        )
        return {"ok": True, "id": bot.id}
    except DomainError as error:
        raise HTTPException(error.status_code, str(error)) from error
    except ValueError as error:
        raise HTTPException(400, str(error)) from error


@router.delete("/bots/{bot_id}")
async def delete_bot(bot_id: str, request: Request) -> dict[str, bool]:
    try:
        await service(request).delete(bot_id)
        return {"ok": True}
    except DomainError as error:
        raise HTTPException(error.status_code, str(error)) from error


@router.post("/bots/{bot_id}/command")
async def bot_command(bot_id: str, payload: BotCommandPayload, request: Request) -> dict[str, Any]:
    try:
        return await service(request).command(bot_id, payload.command)
    except DomainError as error:
        raise HTTPException(error.status_code, str(error)) from error
    except ValueError as error:
        raise HTTPException(400, str(error)) from error


@router.put("/bots/{bot_id}/password")
async def update_bot_password(bot_id: str, payload: BotPasswordPayload, request: Request) -> dict[str, bool]:
    try:
        await service(request).update_password(bot_id, payload.password)
        return {"ok": True}
    except DomainError as error:
        raise HTTPException(error.status_code, str(error)) from error
    except ValueError as error:
        raise HTTPException(400, str(error)) from error


@router.put("/bots/{bot_id}/port")
async def update_bot_port(bot_id: str, payload: BotPortPayload, request: Request) -> dict[str, bool]:
    try:
        await service(request).update_port(bot_id, payload.port)
        return {"ok": True}
    except DomainError as error:
        raise HTTPException(error.status_code, str(error)) from error
    except ValueError as error:
        raise HTTPException(400, str(error)) from error


@router.put("/bots/{bot_id}/framework")
async def update_bot_framework(bot_id: str, payload: BotFrameworkPayload, request: Request) -> dict[str, bool]:
    try:
        await service(request).update_framework(bot_id, payload.framework)
        return {"ok": True}
    except DomainError as error:
        raise HTTPException(error.status_code, str(error)) from error
    except ValueError as error:
        raise HTTPException(400, str(error)) from error


@router.put("/bots/{bot_id}/napcat-port")
async def update_bot_napcat_port(bot_id: str, payload: BotPortPayload, request: Request) -> dict[str, bool]:
    try:
        await service(request).update_napcat_port(bot_id, payload.port)
        return {"ok": True}
    except DomainError as error:
        raise HTTPException(error.status_code, str(error)) from error
    except ValueError as error:
        raise HTTPException(400, str(error)) from error


@router.get("/bots/{bot_id}/webui/status")
async def webui_status(bot_id: str, request: Request) -> dict[str, Any]:
    try:
        return await asyncio.to_thread(service(request).webui_status, bot_id)
    except DomainError as error:
        raise HTTPException(error.status_code, str(error)) from error
    except ValueError as error:
        raise HTTPException(400, str(error)) from error


@router.get("/bots/{bot_id}/napcat/webui")
async def napcat_webui_credentials(bot_id: str, request: Request) -> dict[str, Any]:
    try:
        return await asyncio.to_thread(service(request).napcat_webui_credentials, bot_id)
    except DomainError as error:
        raise HTTPException(error.status_code, str(error)) from error
    except ValueError as error:
        raise HTTPException(400, str(error)) from error


@router.get("/bots/{bot_id}/astrbot/webui")
async def astrbot_webui_credentials(bot_id: str, request: Request) -> dict[str, Any]:
    try:
        return await asyncio.to_thread(service(request).astrbot_webui_credentials, bot_id)
    except DomainError as error:
        raise HTTPException(error.status_code, str(error)) from error
    except ValueError as error:
        raise HTTPException(400, str(error)) from error


@router.get("/bots/{bot_id}/astrbot/password")
async def astrbot_password(bot_id: str, request: Request) -> dict[str, Any]:
    try:
        return await asyncio.to_thread(service(request).astrbot_password, bot_id)
    except DomainError as error:
        raise HTTPException(error.status_code, str(error)) from error
    except ValueError as error:
        raise HTTPException(400, str(error)) from error


@router.put("/bots/{bot_id}/astrbot/password")
async def save_astrbot_password(bot_id: str, payload: AstrbotPasswordPayload, request: Request) -> dict[str, Any]:
    try:
        return await asyncio.to_thread(service(request).save_astrbot_password, bot_id, payload.password)
    except DomainError as error:
        raise HTTPException(error.status_code, str(error)) from error
    except ValueError as error:
        raise HTTPException(400, str(error)) from error


@router.delete("/bots/{bot_id}/astrbot/password")
async def clear_astrbot_password(bot_id: str, request: Request) -> dict[str, bool]:
    try:
        return await asyncio.to_thread(service(request).clear_astrbot_password, bot_id)
    except DomainError as error:
        raise HTTPException(error.status_code, str(error)) from error
    except ValueError as error:
        raise HTTPException(400, str(error)) from error


@router.post("/bots/{bot_id}/astrbot/password/reset")
async def reset_astrbot_password(bot_id: str, request: Request) -> dict[str, Any]:
    try:
        return await asyncio.to_thread(service(request).reset_astrbot_password, bot_id)
    except DomainError as error:
        raise HTTPException(error.status_code, str(error)) from error
    except ValueError as error:
        raise HTTPException(400, str(error)) from error


@router.post("/bots/{bot_id}/{action}")
async def bot_action(bot_id: str, action: str, request: Request) -> dict[str, Any]:
    try:
        return await service(request).action(bot_id, action)
    except DomainError as error:
        raise HTTPException(error.status_code, str(error)) from error
    except ValueError as error:
        raise HTTPException(400, str(error)) from error
