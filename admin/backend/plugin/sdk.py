"""Public, synchronous plugin API. Plugins expose setup(context)."""

from __future__ import annotations

import logging
from copy import deepcopy
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable

from fastapi import APIRouter, FastAPI

if TYPE_CHECKING:
    from backend.plugin.console_plugin import ConsolePluginRegistry


class PluginContext:
    """Host services scoped to one plugin; construct only through the registry."""

    def __init__(self, plugin_id: str, registry: ConsolePluginRegistry, app: FastAPI) -> None:
        self.id = plugin_id
        self.directory = Path(registry.plugins[plugin_id]["_dir"])
        self.logger = logging.getLogger(f"console.plugins.{plugin_id}")
        self.host_state = app.state
        self._registry = registry
        self._app = app
        self._cleanups: list[Callable[[], None]] = []

    @property
    def data_dir(self) -> Path:
        from backend.config import DATA_DIR

        path = DATA_DIR / "plugins" / self.id
        path.mkdir(parents=True, exist_ok=True)
        return path

    def get_settings(self, *, include_defaults: bool = True) -> dict[str, Any]:
        if not include_defaults:
            return self._registry.get_settings(self.id)
        schema = self._registry._settings_schema_for(self.id, self._registry.plugins[self.id]) or []
        defaults = {field["id"]: deepcopy(field["default"]) for field in schema if "default" in field}
        return {**defaults, **self._registry.get_settings(self.id)}

    def save_settings(self, settings: dict[str, Any]) -> None:
        self._registry.set_settings(self.id, settings)

    def include_router(self, router: APIRouter) -> None:
        """Routes are relative to /api/plugins/<id>, covered by host session auth."""
        self._app.include_router(router, prefix=f"/api/plugins/{self.id}")

    def on_cleanup(self, callback: Callable[[], None]) -> None:
        """Release resources in reverse registration order on disable or load failure."""
        self._cleanups.append(callback)

    def close(self) -> None:
        callbacks, self._cleanups = self._cleanups, []
        for callback in reversed(callbacks):
            try:
                callback()
            except Exception:
                self.logger.exception("插件资源清理失败")
