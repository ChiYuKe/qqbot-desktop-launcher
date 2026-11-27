from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class ApiModel(BaseModel):
    model_config = ConfigDict(extra="allow")


class ErrorResponse(ApiModel):
    detail: str
    code: str
    request_id: str


class HealthResponse(ApiModel):
    ok: bool = True
    api_version: int
    cpu: float
    memory: float


class SessionResponse(ApiModel):
    ok: bool = True


class WebSocketTicketResponse(ApiModel):
    ticket: str


class DiagnosticCheck(ApiModel):
    id: str
    label: str
    status: Literal["pass", "warn", "fail"]
    message: str
    details: dict[str, Any] = Field(default_factory=dict)


class DiagnosticsResponse(ApiModel):
    status: Literal["healthy", "degraded", "unhealthy"]
    generated_at: str
    versions: dict[str, str]
    paths: dict[str, str]
    database: dict[str, Any]
    checks: list[DiagnosticCheck]


# Request payloads shared by the feature routers.


class BotCreatePayload(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    qq: str = Field(min_length=5, max_length=20)
    port: int = Field(ge=1024, le=65535)
    framework: str = Field(default="nonebot", pattern="^(nonebot|astrbot|fllbot)$")
    napcat_port: int | None = Field(default=None, ge=1024, le=65535)
    password: str | None = Field(default=None, max_length=256)


class BotCommandPayload(BaseModel):
    command: str = Field(min_length=1, max_length=100)


class BotPasswordPayload(BaseModel):
    password: str | None = Field(default=None, max_length=256)


class AstrbotPasswordPayload(BaseModel):
    password: str = Field(min_length=1, max_length=256)


class BotPortPayload(BaseModel):
    port: int = Field(ge=1024, le=65535)


class BotFrameworkPayload(BaseModel):
    framework: str = Field(pattern="^(nonebot|astrbot|fllbot)$")


class ResourcePathPayload(BaseModel):
    path: str = Field(min_length=1, max_length=1000)


class ResourceSetupPayload(BaseModel):
    kinds: list[str] = Field(default_factory=lambda: ["nonebot"])


class PluginTogglePayload(BaseModel):
    enabled: bool


class PluginSettingsPayload(BaseModel):
    settings: dict[str, Any] = Field(default_factory=dict)


class BehaviorPayload(BaseModel):
    keep_bot_processes_on_exit: bool


class GitPluginInstallPayload(BaseModel):
    url: str = Field(min_length=1, max_length=2048)
    ref: str | None = Field(default=None, max_length=128)
    replace: bool = False


class StatsRecordPayload(BaseModel):
    bot_id: str = Field(min_length=1, max_length=80)
    direction: str = Field(pattern="^(received|sent)$")
    message_type: str = Field(default="unknown", pattern="^(group|private|media|group_media|private_media|command|unknown)$")
