"""FLLBot 进程托管：由控制台启动/停止 ``python -m fllbot run``，并采集日志。

只在「服务 → FLLBot」页使用。识别三种状态：

- ``managed``：本进程启动、当前存活
- ``external``：端口上有实例，但不是控制台启动的（例如手动开的终端）
- 未运行
"""

from __future__ import annotations

import asyncio
import os
import subprocess
import time
from pathlib import Path
from typing import Any

import psutil

import backend.config as runtime_config
from backend.adapter.process import (
    find_listening_process,
    process_command,
    process_is_alive,
    terminate_processes,
)
from backend.service import fllbot as fllbot_service

_LOG_TAIL_BYTES = 64 * 1024
_LOG_TAIL_LINES = 120


class ProcessError(RuntimeError):
    """启动/停止失败；``status`` 透传给 HTTPException。"""

    def __init__(self, message: str, *, status: int = 400) -> None:
        super().__init__(message)
        self.status = status


class FllBotProcessManager:
    def __init__(self) -> None:
        self._process: subprocess.Popen[bytes] | None = None
        self._started_at: float | None = None
        self._last_error = ""

    # -- 路径 ------------------------------------------------------------- #
    @property
    def root(self) -> Path:
        return runtime_config.FLLBOT_DIR

    @property
    def python(self) -> Path:
        return self.root / ".venv" / "Scripts" / "python.exe"

    @property
    def log_path(self) -> Path:
        return runtime_config.PROCESS_LOG_DIR / "fllbot.log"

    @property
    def port(self) -> int:
        return fllbot_service.resolved_port()

    # -- 状态 ------------------------------------------------------------- #
    def _tracked(self) -> psutil.Process | None:
        process = self._process
        if process is None:
            return None
        code = process.poll()
        if code is not None:
            self._last_error = f"FLLBot 已退出（退出码 {code}），日志：{self.log_path}"
            self._process = None
            self._started_at = None
            return None
        try:
            candidate = psutil.Process(process.pid)
            if not process_is_alive(candidate):
                self._process = None
                self._started_at = None
                return None
            return candidate
        except (psutil.NoSuchProcess, psutil.AccessDenied, OSError):
            self._process = None
            self._started_at = None
            return None

    def _listener_process(self) -> psutil.Process | None:
        return find_listening_process(self.port)

    def status(self) -> dict[str, Any]:
        process = self._tracked()
        listener = find_listening_process(self.port) if process is None else None
        managed = process is not None
        external = listener is not None and not managed
        external_fllbot = bool(
            external and listener is not None and "fllbot" in process_command(listener).lower()
        )
        pid = process.pid if process is not None else (listener.pid if listener is not None else None)
        started_at = self._started_at
        return {
            "running": managed or external,
            "managed": managed,
            "external": external,
            "stoppable": managed or external_fllbot,
            "pid": pid,
            "port": self.port,
            "root": str(self.root),
            "root_valid": (self.root / "pyproject.toml").is_file() and (self.root / "fllbot" / "__init__.py").is_file(),
            "python_available": self.python.is_file(),
            "started_at": started_at,
            "uptime_seconds": round(max(0.0, time.time() - started_at), 1) if started_at and managed else 0,
            "log_path": str(self.log_path),
            "error": self._last_error,
        }

    # -- 启停 ------------------------------------------------------------- #
    async def start(self) -> dict[str, Any]:
        current = self.status()
        if current["running"]:
            if current["external"]:
                raise ProcessError(
                    f"端口 {self.port} 上已有一个 FLLBot 在运行（PID {current['pid']}），"
                    "但不是控制台启动的，请先在对应窗口里关闭它。",
                    status=409,
                )
            raise ProcessError("FLLBot 已经在运行", status=409)

        if not current["root_valid"]:
            raise ProcessError(
                f"FLLBot 目录无效：{self.root}（需要 pyproject.toml 与 fllbot/__init__.py）",
                status=400,
            )
        if not current["python_available"]:
            raise ProcessError(
                f"找不到 FLLBot 的虚拟环境：{self.python}，请先在目录里创建 .venv 并安装依赖",
                status=400,
            )

        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        self._last_error = ""
        command = [
            str(self.python),
            "-m",
            "fllbot",
            "run",
            "--root",
            str(self.root),
            "--port",
            str(self.port),
        ]
        env = os.environ.copy()
        env["PYTHONUNBUFFERED"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)

        with self.log_path.open("ab") as log_file:
            log_file.write(f"\n===== 启动 FLLBot {time.strftime('%Y-%m-%d %H:%M:%S')} =====\n".encode("utf-8"))
            try:
                self._process = subprocess.Popen(  # noqa: S603 - 命令来自本机配置的 FLLBot 目录
                    command,
                    cwd=str(self.root),
                    stdout=log_file,
                    stderr=subprocess.STDOUT,
                    env=env,
                    creationflags=creationflags,
                )
            except OSError as error:
                raise ProcessError(f"启动 FLLBot 失败：{error}", status=500) from error

        self._started_at = time.time()
        if not await self._wait_until_listening(timeout=20.0):
            tail = "\n".join(self.logs(30))
            self._last_error = "FLLBot 未能在 20 秒内监听端口"
            raise ProcessError(f"{self._last_error}\n{tail}", status=500)
        return self.status()

    async def stop(self) -> dict[str, Any]:
        process = self._tracked()
        if process is not None:
            await terminate_processes({process.pid}, timeout=8.0)
            self._process = None
            self._started_at = None
            self._last_error = ""
            return self.status()

        listener = self._listener_process()
        if listener is not None and "fllbot" in process_command(listener).lower():
            # 上一个面板进程按「退出保留」留下的实例：确认命令行是 FLLBot 后再结束。
            await terminate_processes({listener.pid}, timeout=8.0)
            self._last_error = ""
        return self.status()

    async def _wait_until_listening(self, timeout: float) -> bool:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if find_listening_process(self.port) is not None:
                return True
            process = self._process
            if process is not None and process.poll() is not None:
                return False
            await asyncio.sleep(0.3)
        return find_listening_process(self.port) is not None

    # -- 日志 ------------------------------------------------------------- #
    def logs(self, lines: int = _LOG_TAIL_LINES) -> list[str]:
        path = self.log_path
        try:
            with path.open("rb") as handle:
                handle.seek(0, os.SEEK_END)
                size = handle.tell()
                handle.seek(max(0, size - _LOG_TAIL_BYTES))
                text = handle.read().decode("utf-8", "replace")
        except OSError:
            return []
        items = [line.rstrip() for line in text.splitlines() if line.strip()]
        return items[-max(1, int(lines)) :]

    async def shutdown(self, keep_processes: bool = False) -> None:
        """管理服务退出时调用；``keep_processes`` 为真则让 FLLBot 继续运行。"""
        if keep_processes:
            self._process = None
            self._started_at = None
            return
        await self.stop()


manager = FllBotProcessManager()


__all__ = ["FllBotProcessManager", "ProcessError", "manager"]
