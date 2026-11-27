"""QQ media download rules and local cache access."""

from __future__ import annotations

import base64
import hashlib
import mimetypes
import re
import sqlite3
from urllib.error import URLError
from urllib.parse import urlparse
from urllib.request import HTTPRedirectHandler, build_opener
from urllib.request import Request as UrlRequest

import backend.config as runtime_config

_MEDIA_HOSTS = {"multimedia.nt.qq.com.cn", "gchat.qpic.cn", "c2cpicdw.qpic.cn"}
_MAX_MEDIA_BYTES = 20 * 1024 * 1024


def _safe_media_filename(value: str) -> str:
    filename = re.sub(r"[^A-Za-z0-9._-]+", "_", value or "qq-image").strip("._")
    return (filename or "qq-image")[:120]


def _is_allowed_media_url(value: str) -> bool:
    try:
        parsed = urlparse(value)
        hostname = (parsed.hostname or "").lower().rstrip(".")
        return parsed.scheme.lower() == "https" and hostname in _MEDIA_HOSTS and parsed.port in (None, 443)
    except ValueError:
        return False


class _SafeMediaRedirectHandler(HTTPRedirectHandler):
    def redirect_request(self, request, file, code, message, headers, newurl):
        if not _is_allowed_media_url(newurl):
            raise URLError("图片地址重定向到了不受信任的域名")
        return super().redirect_request(request, file, code, message, headers, newurl)


def _download_media(url: str) -> tuple[bytes, str]:
    request = UrlRequest(url, headers={"User-Agent": "QQBotControlPanel/1.0"})
    opener = build_opener(_SafeMediaRedirectHandler)
    with opener.open(request, timeout=20) as response:  # noqa: S310 - host is validated before this call
        content_length = response.headers.get("Content-Length")
        if content_length and int(content_length) > _MAX_MEDIA_BYTES:
            raise ValueError("图片文件超过 20 MB，无法保存")
        data = response.read(_MAX_MEDIA_BYTES + 1)
        if len(data) > _MAX_MEDIA_BYTES:
            raise ValueError("图片文件超过 20 MB，无法保存")
        media_type = response.headers.get_content_type() or "application/octet-stream"
    return data, media_type


def _read_cached_media(filename: str) -> tuple[bytes, str] | None:
    database = runtime_config.NONEBOT_DIR / "data" / "auto_learn" / "rules.db"
    if not database.exists() or not filename:
        return None
    media_hash = "{IMG:" + hashlib.md5(filename.encode("utf-8")).hexdigest()[:10] + "}"
    try:
        with sqlite3.connect(database, timeout=2) as connection:
            row = connection.execute(
                "SELECT data_base64 FROM image_cache WHERE media_hash = ?",
                (media_hash,),
            ).fetchone()
    except (OSError, sqlite3.Error):
        return None
    if not row or not row[0]:
        return None
    try:
        data = base64.b64decode(str(row[0]), validate=True)
    except (ValueError, TypeError):
        return None
    media_type = mimetypes.guess_type(filename)[0] or "application/octet-stream"
    return data, media_type
