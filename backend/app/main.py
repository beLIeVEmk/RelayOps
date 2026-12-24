"""FastAPI application entry point and lifespan configuration."""

from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.router import api_router
from app.config import Settings, get_settings
from app.core.exceptions import register_exception_handlers
from app.core.middleware import (
    RateLimitMiddleware,
    RequestContextMiddleware,
    configure_logging,
)
from app.database import db_manager


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Connect to MongoDB on startup and close cleanly on shutdown."""
    settings = getattr(app.state, "settings", None) or get_settings()
    await db_manager.connect(settings)
    try:
        yield
    finally:
        await db_manager.close()


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure the FastAPI application instance."""
    cfg = settings or get_settings()
    configure_logging(cfg.log_level)

    app = FastAPI(
        title=cfg.app_name,
        description="Reliable Webhook Delivery & Incident Management Platform",
        version="0.1.0",
        lifespan=lifespan,
    )
    app.state.settings = cfg
    if settings is not None:
        app.dependency_overrides[get_settings] = lambda: settings

    app.add_middleware(
        RateLimitMiddleware,
        max_requests_per_minute=cfg.rate_limit_per_minute,
        enabled=cfg.rate_limit_enabled and cfg.app_env != "test",
    )
    app.add_middleware(RequestContextMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[cfg.frontend_url],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    register_exception_handlers(app)
    app.include_router(api_router)
    return app


app = create_app()
