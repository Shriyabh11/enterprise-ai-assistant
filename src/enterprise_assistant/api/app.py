"""FastAPI application factory.

Routing, auth, validation, rate limiting and response formatting live here.
Agent reasoning and business logic do NOT live here.
"""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from langchain_core.language_models.chat_models import BaseChatModel

from enterprise_assistant.api.middleware import (
    RequestIdMiddleware,
    SlidingWindowRateLimiter,
    assistant_error_handler,
)
from enterprise_assistant.api.routes import approvals, chat, conversations, health, memory
from enterprise_assistant.application.container import build_container
from enterprise_assistant.config.settings import Settings, get_settings
from enterprise_assistant.domain.exceptions import AssistantError
from enterprise_assistant.mcp.discovery import Connector
from enterprise_assistant.observability.logging import configure_logging


def create_app(
    settings: Settings | None = None,
    *,
    mcp_connector: Connector | None = None,
    models_override: dict[str, BaseChatModel] | None = None,
) -> FastAPI:
    cfg = settings or get_settings()
    configure_logging(cfg.log_level, json_format=cfg.log_json)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.container = await build_container(
            cfg, mcp_connector=mcp_connector, models_override=models_override
        )
        app.state.rate_limiter = SlidingWindowRateLimiter(cfg.rate_limit_per_minute)
        try:
            yield
        finally:
            await app.state.container.close()

    app = FastAPI(
        title="Enterprise AI Assistant",
        version="0.1.0",
        lifespan=lifespan,
    )
    app.add_middleware(RequestIdMiddleware)
    app.add_exception_handler(AssistantError, assistant_error_handler)  # type: ignore[arg-type]

    app.include_router(health.router)
    app.include_router(chat.router)
    app.include_router(conversations.router)
    app.include_router(approvals.router)
    app.include_router(memory.router)
    return app
