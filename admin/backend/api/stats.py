"""Stats HTTP endpoints; application services own the operations."""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, HTTPException, Request

from backend.api.contracts import StatsRecordPayload

router = APIRouter(prefix="/api")


@router.get("/stats")
async def message_stats(request: Request) -> dict[str, Any]:
    repository = request.app.state.repository
    stats = request.app.state.stats
    bots = await asyncio.to_thread(repository.list)
    return await asyncio.to_thread(stats.summary, bots)


@router.post("/stats/record")
async def record_message_stat(payload: StatsRecordPayload, request: Request) -> dict[str, bool]:
    if request.app.state.repository.get(payload.bot_id) is None:
        raise HTTPException(404, "Bot 不存在")
    await asyncio.to_thread(request.app.state.stats.record, payload.bot_id, payload.direction, payload.message_type)
    return {"ok": True}
