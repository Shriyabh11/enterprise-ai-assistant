"""Authorization for actions (as opposed to data): which roles may use which tools.

Enforced twice on purpose: by the harness (``ToolPermissionMiddleware``) and by the MCP tool
handlers themselves. The handler check is the one that cannot be bypassed by a buggy agent.
"""

from __future__ import annotations

from enterprise_assistant.domain.entities import TenantContext
from enterprise_assistant.domain.exceptions import AuthorizationError, TenantBoundaryViolation
from enterprise_assistant.domain.tools import ToolRisk


def require_can_use(ctx: TenantContext, tool_name: str, risk: ToolRisk) -> None:
    """Viewers are read-only; unknown-risk tools are denied to everyone except admins."""
    if risk == ToolRisk.READ:
        return
    if risk == ToolRisk.UNKNOWN:
        raise AuthorizationError(f"tool {tool_name!r} is not classified; denied")
    if not ctx.can_mutate:
        raise AuthorizationError(f"role(s) {list(ctx.roles)} may not use mutating tool {tool_name!r}")


def assert_same_tenant(ctx: TenantContext, tenant_id: str, what: str = "resource") -> None:
    if tenant_id != ctx.tenant_id:
        raise TenantBoundaryViolation(f"{what} belongs to a different tenant")
