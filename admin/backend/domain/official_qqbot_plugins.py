"""Built-in command handlers for official QQ messages."""

from collections.abc import Callable
from dataclasses import dataclass


@dataclass(frozen=True)
class CommandPlugin:
    id: str
    name: str
    command: str | None
    description: str
    reply: Callable[[tuple["CommandPlugin", ...]], str] | None
    kind: str = "command"


def pong(_: tuple[CommandPlugin, ...]) -> str:
    return "Pong! 官方 QQBot 在线。"


def help_text(plugins: tuple[CommandPlugin, ...]) -> str:
    commands = [plugin for plugin in plugins if plugin.kind == "command" and plugin.command]
    return "可用命令\n" + "\n".join(f"{plugin.command}  {plugin.name}" for plugin in commands)


PLUGINS = (
    CommandPlugin("ping", "在线检测", "/ping", "回复 Pong，用于验证消息收发。", pong),
    CommandPlugin("help", "命令帮助", "/help", "列出当前已启用的命令。", help_text),
    CommandPlugin(
        "git-push-notifier",
        "Git 推送通知",
        None,
        "接收 GitHub push webhook，整理提交摘要并发送到指定群聊。",
        None,
        "webhook",
    ),
)
