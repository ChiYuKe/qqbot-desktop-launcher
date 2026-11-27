"""Compose feature routers. Add endpoint implementations to their feature module."""

from fastapi import APIRouter

from backend.api.bots import router as bots_router
from backend.api.media import router as media_router
from backend.api.official_qqbot import router as official_qqbot_router
from backend.api.plugins import router as plugins_router
from backend.api.runtime import router as runtime_router
from backend.api.stats import router as stats_router
from backend.api.system import router as system_router

router = APIRouter()
router.include_router(system_router)
router.include_router(runtime_router)
router.include_router(plugins_router)
router.include_router(media_router)
router.include_router(bots_router)
router.include_router(stats_router)
router.include_router(official_qqbot_router)
