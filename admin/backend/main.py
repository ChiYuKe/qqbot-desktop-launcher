"""Application composition root; business behavior belongs to feature services."""

from __future__ import annotations

from fastapi import FastAPI

from backend.api.fllbot_routes import router as fllbot_router
from backend.api.http import configure_http
from backend.api.official_qqbot_webhook import router as official_qqbot_webhook_router
from backend.api.routes import router as api_router
from backend.bootstrap import lifespan
from backend.config import API_HOST, API_PORT
from backend.plugin.console_plugin import assets_router
from backend.websocket.routes import router as websocket_router


def create_app() -> FastAPI:
    application = FastAPI(
        title="QQ Bot Control Panel",
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    configure_http(application)
    application.include_router(api_router)
    application.include_router(official_qqbot_webhook_router)
    application.include_router(fllbot_router)
    application.include_router(websocket_router)
    application.include_router(assets_router)
    return application


app = create_app()


if __name__ == "__main__":
    import uvicorn

    server = uvicorn.Server(uvicorn.Config(app, host=API_HOST, port=API_PORT))
    app.state.uvicorn_server = server
    server.run()
