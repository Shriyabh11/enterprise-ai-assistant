"""Health, readiness, MCP status, and observability endpoints."""

from __future__ import annotations

from dataclasses import asdict

from fastapi import APIRouter, Depends

from enterprise_assistant.api.dependencies import get_container, get_current_context
from enterprise_assistant.application.container import AppContainer
from enterprise_assistant.domain.entities import TenantContext

router = APIRouter(tags=["system"])


@router.get("/health")
async def health(container: AppContainer = Depends(get_container)) -> dict[str, object]:
    servers = [s.as_dict() for s in container.mcp_manager.status()]
    return {
        "status": "ok",
        "environment": container.settings.app_env,
        "model": container.settings.model_main,
        "mcp_servers": servers,
    }


@router.get("/v1/system/harness")
async def harness_info(
    _ctx: TenantContext = Depends(get_current_context),
    container: AppContainer = Depends(get_container),
) -> dict[str, object]:
    return {
        "middlewares": [
            {"name": m.name, "failure_policy": m.failure_policy}
            for m in container.runtime.describe()
        ],
        "metrics": asdict(container.metrics.snapshot()),
    }
