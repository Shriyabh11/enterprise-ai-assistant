"""FastAPI dependency injection helpers."""

from __future__ import annotations

from fastapi import Depends, Header, Request

from enterprise_assistant.application.container import AppContainer
from enterprise_assistant.domain.entities import TenantContext
from enterprise_assistant.domain.exceptions import RateLimited


def get_container(request: Request) -> AppContainer:
    return request.app.state.container  # type: ignore[no-any-return]


def get_current_context(
    request: Request,
    authorization: str | None = Header(default=None),
    container: AppContainer = Depends(get_container),
) -> TenantContext:
    req_id = getattr(request.state, "request_id", "")
    ctx = container.authenticator.authenticate(authorization, req_id)
    limiter = request.app.state.rate_limiter
    if not limiter.allow(f"{ctx.tenant_id}:{ctx.user_id}"):
        raise RateLimited("rate limit exceeded; retry in a minute")
    return ctx
