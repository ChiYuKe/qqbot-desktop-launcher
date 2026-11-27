"""Public GitHub webhook receiver for the official QQ bot plugin."""

from __future__ import annotations

import hashlib
import hmac
import json
import re
from typing import Any, Mapping

from fastapi import APIRouter, HTTPException, Request


router = APIRouter(prefix="/webhooks/official-qqbot")
MAX_WEBHOOK_BYTES = 5 * 1024 * 1024
MAX_QQ_MESSAGE_BYTES = 1800
DELIVERY_RE = re.compile(r"^[A-Za-z0-9._-]{1,128}$")


def _single_line(value: object, limit: int = 240) -> str:
    if not isinstance(value, str):
        return ""
    return re.sub(r"[\x00-\x1f\x7f]+", " ", value).strip()[:limit]


def _truncate_utf8(value: str, byte_limit: int) -> str:
    encoded = value.encode("utf-8")
    if len(encoded) <= byte_limit:
        return value
    suffix = "…"
    return encoded[: byte_limit - len(suffix.encode("utf-8"))].decode("utf-8", errors="ignore") + suffix


def _signature_matches(secret: str, body: bytes, signature: str | None) -> bool:
    if not signature or not signature.startswith("sha256="):
        return False
    supplied = signature[7:]
    if not re.fullmatch(r"[0-9a-fA-F]{64}", supplied):
        return False
    expected = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, supplied.lower())


def _format_push(payload: Mapping[str, Any], repository_name: str) -> tuple[str, str, int]:
    ref = _single_line(payload.get("ref"), 300)
    branch = ref.removeprefix("refs/heads/") if ref else "未知分支"
    sender = payload.get("sender")
    sender = sender if isinstance(sender, Mapping) else {}
    pusher = payload.get("pusher")
    pusher = pusher if isinstance(pusher, Mapping) else {}
    pushed_by = _single_line(sender.get("login") or pusher.get("name"), 120) or "未知用户"
    raw_commits = payload.get("commits")
    commits = [item for item in raw_commits if isinstance(item, Mapping)] if isinstance(raw_commits, list) else []

    lines = [
        f"📦 GitHub 推送：{repository_name}",
        f"🌿 分支：{branch}",
        f"👤 推送者：{pushed_by}",
    ]
    if payload.get("deleted") is True:
        lines.append("🗑️ 此次推送删除了分支。")
    else:
        lines.append(f"📝 提交：{len(commits)} 个")
        for commit in commits[:8]:
            sha = _single_line(commit.get("id"), 64)[:7] or "???????"
            raw_message = commit.get("message")
            subject = raw_message.splitlines()[0] if isinstance(raw_message, str) and raw_message.splitlines() else ""
            message = _single_line(subject, 500) or "（无提交说明）"
            author = commit.get("author")
            author = author if isinstance(author, Mapping) else {}
            author_name = _single_line(author.get("name"), 80)
            lines.append(f"• {sha} {message}{f' — {author_name}' if author_name else ''}")
        if len(commits) > 8:
            lines.append(f"… 还有 {len(commits) - 8} 个提交")
        if not commits:
            lines.append("（GitHub 未附带提交详情）")

    compare = _single_line(payload.get("compare"), 500)
    if compare:
        lines.append(f"🔗 {compare}")
    return _truncate_utf8("\n".join(lines), MAX_QQ_MESSAGE_BYTES), branch, len(commits)


@router.post("/github")
async def github_push(request: Request) -> dict[str, object]:
    service = request.app.state.official_qqbot
    settings = service.git_push_webhook_settings()
    if not settings["enabled"]:
        raise HTTPException(404, "Git 推送通知插件已停用")
    secret = str(settings["webhook_secret"] or "")
    if not secret:
        raise HTTPException(503, "GitHub Webhook 密钥尚未配置")

    content_length = request.headers.get("content-length")
    if content_length and content_length.isdigit() and int(content_length) > MAX_WEBHOOK_BYTES:
        raise HTTPException(413, "Webhook 请求体过大")
    raw_body = await request.body()
    if len(raw_body) > MAX_WEBHOOK_BYTES:
        raise HTTPException(413, "Webhook 请求体过大")
    if not _signature_matches(secret, raw_body, request.headers.get("x-hub-signature-256")):
        raise HTTPException(401, "GitHub Webhook 签名无效")
    if request.headers.get("x-github-event", "") != "push":
        return {"ok": True, "ignored": "event"}

    delivery_id = request.headers.get("x-github-delivery", "")
    if delivery_id and not DELIVERY_RE.fullmatch(delivery_id):
        raise HTTPException(400, "GitHub delivery id 格式无效")
    if not delivery_id:
        delivery_id = hashlib.sha256(raw_body).hexdigest()
    try:
        payload = json.loads(raw_body)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise HTTPException(400, "Webhook JSON 无效") from error
    if not isinstance(payload, dict):
        raise HTTPException(400, "Webhook 数据格式无效")

    repository = payload.get("repository")
    repository = repository if isinstance(repository, Mapping) else {}
    repository_name = _single_line(repository.get("full_name"), 200)
    if not repository_name:
        raise HTTPException(400, "Webhook 缺少仓库名称")
    expected_repository = str(settings["repository"] or "").strip()
    if expected_repository and repository_name.casefold() != expected_repository.casefold():
        return {"ok": True, "ignored": "repository"}

    message, branch, commit_count = _format_push(payload, repository_name)
    try:
        result = await service.deliver_git_push(delivery_id, repository_name, branch, commit_count, message)
    except Exception as error:  # noqa: BLE001 - QQ API failures become webhook delivery failures
        raise HTTPException(502, "QQ 群消息发送失败，请检查官方 QQBot 连接和群聊推送权限") from error
    return {"ok": True, **result}
