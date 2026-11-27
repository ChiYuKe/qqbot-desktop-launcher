"""HTTP access to services assembled during application startup."""

from __future__ import annotations

from fastapi import Request

from backend.service.bot_service import BotService


def service(request: Request) -> BotService:
    return request.app.state.bot_service
