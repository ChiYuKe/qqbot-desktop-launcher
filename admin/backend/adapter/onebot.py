from __future__ import annotations

import os
from dataclasses import replace
from pathlib import Path
import subprocess
import time

import psutil

from backend.adapter.launch_script import write_launch_script
from backend.adapter.process import (
    EventSink,
    OutputProcessAdapter,
    find_listening_process,
    find_processes_by_command,
    process_command,
)
import backend.config as runtime_config
from backend.domain.errors import AdapterUnavailableError
from backend.domain.models import BotConfig


class OneBotAdapter(OutputProcessAdapter):
    def __init__(self, sink: EventSink) -> None:
        super().__init__(sink, runtime_config.PROCESS_LOG_DIR, "nonebot")

    @staticmethod
    def _target(bot: BotConfig) -> BotConfig:
        return replace(bot, id="fllbot-shared", name="FLLBot", script=str(Path(bot.script).with_name("fllbot-shared.ps1"))) if bot.framework == "fllbot" else bot

    def tracked_for_bot(self, bot: BotConfig) -> psutil.Process | None:
        return self.tracked_process(self._target(bot).id)

    def forget_for_bot(self, bot: BotConfig) -> None:
        self.forget(self._target(bot).id)

    def prepare(self, bot: BotConfig) -> None:
        if bot.framework == "fllbot":
            status = runtime_config.resource_status()["fllbot"]
            python = runtime_config.FLLBOT_DIR / ".venv" / "Scripts" / "python.exe"
            if not status.get("valid") or not python.is_file():
                raise AdapterUnavailableError(
                    "FLLBot 资源不完整：需要 pyproject.toml、fllbot/ 与 .venv，请先在「服务 → FLLBot」选择目录"
                )
            return
        if bot.framework == "astrbot":
            status = runtime_config.resource_status()["astrbot"]
            if not status.get("valid"):
                raise AdapterUnavailableError("AstrBot 资源不完整：需要 main.py、pyproject.toml 和依赖环境")
            runtime_config.ensure_astrbot_dashboard(bot.id)
            runtime_config.ensure_astrbot_config(bot.id, bot.port, bot.napcat_port)
            return
        runtime_config.ensure_nonebot_environment(bot.port)

    async def start(self, bot: BotConfig) -> None:
        if self.is_running_for_bot(bot):
            return
        script = Path(self._target(bot).script)
        if bot.framework == "fllbot":
            # A shared service must outlive deletion of the account that launched it.
            write_launch_script(script, "fllbot-shared", bot.port, "fllbot")
        if not script.exists():
            raise AdapterUnavailableError("Bot 启动脚本不存在")

        environment = os.environ.copy()
        environment["QQ_NONEBOT_DIR"] = str(runtime_config.NONEBOT_DIR)
        environment["QQ_ASTRBOT_DIR"] = str(runtime_config.ASTRBOT_DIR)
        environment["QQ_ASTRBOT_INSTANCE_DIR"] = str(runtime_config.astrbot_instance_dir(bot.id))
        environment["QQ_FLLBOT_DIR"] = str(runtime_config.FLLBOT_DIR)
        environment["PYTHONIOENCODING"] = "utf-8"
        environment["PYTHONUTF8"] = "1"
        environment["PYTHONUNBUFFERED"] = "1"
        environment["QQ_BOT_ID"] = bot.id
        compat_path = Path(__file__).resolve().parents[1] / "runtime_compat"
        python_path = [str(compat_path)]
        if environment.get("PYTHONPATH"):
            python_path.append(environment["PYTHONPATH"])
        environment["PYTHONPATH"] = os.pathsep.join(python_path)

        if bot.framework == "fllbot":
            working_directory = runtime_config.FLLBOT_DIR
        elif bot.framework == "astrbot":
            working_directory = runtime_config.ASTRBOT_DIR
        else:
            working_directory = runtime_config.NONEBOT_DIR
        log_path = self.prepare_log_path(self._target(bot))
        start_position = log_path.stat().st_size
        with log_path.open("a", encoding="utf-8", buffering=1) as output:
            process = subprocess.Popen(
                ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(script)],
                cwd=working_directory,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=environment,
                stdout=output,
                stderr=subprocess.STDOUT,
            )
        self.register(self._target(bot), process, start_position)

    def discover(self, bot: BotConfig) -> psutil.Process | None:
        target = self._target(bot)
        tracked = self.tracked_process(target.id)
        if tracked is not None:
            return tracked
        listener = find_listening_process(bot.port)
        if listener is not None:
            command = process_command(listener)
            if bot.framework == "astrbot":
                matches_framework = "main.py" in command or "astrbot" in command
            elif bot.framework == "fllbot":
                matches_framework = "fllbot" in command
            else:
                matches_framework = "bot.py" in command or "nonebot" in command
            if matches_framework:
                self.attach_external(target, listener)
                return listener
        matches = find_processes_by_command(str(Path(target.script).resolve()))
        if matches:
            self.attach_external(target, matches[0])
            return matches[0]
        return None

    def external_process(self, bot: BotConfig) -> psutil.Process | None:
        return self.discover(bot)

    def is_running_for_bot(self, bot: BotConfig) -> bool:
        return self.discover(bot) is not None

    def process_ids_for_bot(self, bot: BotConfig) -> set[int]:
        if bot.framework == "fllbot":
            process = self.discover(bot)
            return {process.pid} if process is not None else set()
        pids = self.process_ids(bot.id)
        process = self.discover(bot)
        if process is not None:
            pids.add(process.pid)
        pids.update(item.pid for item in find_processes_by_command(str(Path(bot.script).resolve())))
        return pids

    def uptime(self, bot_id: str) -> int:
        started_at = self.start_time(bot_id)
        if started_at is None:
            return 0
        return max(0, int(time.time() - started_at))
