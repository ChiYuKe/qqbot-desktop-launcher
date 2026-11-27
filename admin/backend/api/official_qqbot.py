"""Authenticated controls for the official QQ bot."""

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field, SecretStr, StrictBool


router = APIRouter(prefix="/api/official-qqbot")


class CredentialsPayload(BaseModel):
    app_id: str = Field(pattern=r"^[0-9]{1,32}$")
    app_secret: SecretStr = Field(default=SecretStr(""), max_length=256)


class PluginStatePayload(BaseModel):
    enabled: StrictBool


class GitPushPluginConfigPayload(BaseModel):
    webhook_secret: SecretStr = Field(default=SecretStr(""), max_length=512)
    group_openids: str = Field(max_length=2000)
    repository: str = Field(default="", max_length=200)


@router.get("")
async def status(request: Request) -> dict:
    return request.app.state.official_qqbot.snapshot()


@router.put("/config")
async def configure(payload: CredentialsPayload, request: Request) -> dict:
    try:
        return await request.app.state.official_qqbot.configure(payload.app_id, payload.app_secret.get_secret_value().strip())
    except ValueError as error:
        raise HTTPException(400, str(error)) from error


@router.post("/start")
async def start(request: Request) -> dict:
    try:
        return await request.app.state.official_qqbot.start()
    except ValueError as error:
        raise HTTPException(400, str(error)) from error


@router.post("/stop")
async def stop(request: Request) -> dict:
    return await request.app.state.official_qqbot.stop()


@router.put("/plugins/{plugin_id}")
async def set_plugin_state(plugin_id: str, payload: PluginStatePayload, request: Request) -> dict:
    try:
        return await request.app.state.official_qqbot.set_plugin_enabled(plugin_id, payload.enabled)
    except KeyError as error:
        raise HTTPException(404, "官方 QQBot 插件不存在") from error


@router.put("/plugins/git-push-notifier/config")
async def configure_git_push_plugin(payload: GitPushPluginConfigPayload, request: Request) -> dict:
    try:
        return await request.app.state.official_qqbot.configure_git_push_notifier(
            payload.webhook_secret.get_secret_value(), payload.group_openids, payload.repository,
        )
    except ValueError as error:
        raise HTTPException(400, str(error)) from error
