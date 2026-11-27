"""Media HTTP endpoints; application services own the operations."""

from __future__ import annotations

import asyncio
from urllib.error import HTTPError, URLError

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response

from backend.service.media import _download_media, _is_allowed_media_url, _read_cached_media, _safe_media_filename

router = APIRouter(prefix="/api")


@router.get("/media/download")
async def media_download(url: str, filename: str = "qq-image") -> Response:
    if not _is_allowed_media_url(url):
        raise HTTPException(status_code=400, detail="只允许保存 QQ 图片链接")
    try:
        data, media_type = await asyncio.to_thread(_download_media, url)
    except HTTPError as error:
        raise HTTPException(status_code=502, detail=f"图片服务器返回 HTTP {error.code}") from error
    except (URLError, OSError, ValueError, TypeError) as error:
        raise HTTPException(status_code=502, detail=f"图片下载失败：{error}") from error
    safe_filename = _safe_media_filename(filename)
    return Response(
        content=data,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{safe_filename}"'},
    )


@router.get("/media/cache")
async def media_cache(file: str, download: bool = False) -> Response:
    cached = await asyncio.to_thread(_read_cached_media, file)
    if cached is None:
        raise HTTPException(status_code=404, detail="本地没有找到这张图片的缓存")
    data, media_type = cached
    headers = {"Cache-Control": "private, max-age=3600"}
    if download:
        headers["Content-Disposition"] = f'attachment; filename="{_safe_media_filename(file)}"'
    return Response(content=data, media_type=media_type, headers=headers)
