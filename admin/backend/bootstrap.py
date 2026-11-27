"""Create shared services and own their application lifetime."""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import FastAPI

from backend.config import DATA_DIR, DATABASE_FILE, EVENT_LOG_FILE, LEGACY_CONFIG_FILE, PROCESS_LOG_DIR
from backend.database.repository import BotRepository
from backend.database.stats_repository import MessageStatsRepository
from backend.event.bus import EventBus
from backend.manager.bot_manager import BotManager
from backend.plugin.console_plugin import ConsolePluginRegistry
from backend.plugin.registry import PluginRegistry
from backend.service.bot_service import BotService
from backend.service.official_qqbot import OfficialQQBotService


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    repository = BotRepository(DATABASE_FILE, LEGACY_CONFIG_FILE)
    event_bus = EventBus(storage_path=EVENT_LOG_FILE)
    await event_bus.start()
    stats = MessageStatsRepository(DATABASE_FILE)
    stats.backfill_events(EVENT_LOG_FILE, [bot.to_dict() for bot in repository.list()], PROCESS_LOG_DIR)
    manager = BotManager(repository, event_bus, stats)
    app.state.repository = repository
    app.state.event_bus = event_bus
    app.state.stats = stats
    app.state.bot_manager = manager
    app.state.bot_service = BotService(repository, manager, event_bus, stats)
    app.state.official_qqbot = OfficialQQBotService(DATA_DIR / "official-qqbot.json")
    app.state.plugin_registry = PluginRegistry()
    app.state.console_plugin_registry = ConsolePluginRegistry()
    app.state.console_plugin_registry.load_backend(app)
    manager.recover_external_logs()
    manager.start_supervisor()
    await event_bus.publish("INFO", "系统", f"管理 API 已启动，已加载 {len(repository.list())} 个 Bot")
    try:
        yield
    finally:
        # Terminate or detach the tracked processes first: the desktop waits
        # for this process to exit before its cleanup fallback, so starting
        # the process work early keeps the shutdown window short.
        await manager.shutdown()
        await app.state.official_qqbot.stop()
        await app.state.bot_service.shutdown()
        app.state.console_plugin_registry.shutdown_all()
        await event_bus.stop()
