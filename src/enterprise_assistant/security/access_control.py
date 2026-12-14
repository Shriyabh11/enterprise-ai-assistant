"""Document-level access control. Pure functions: easy to test, impossible to "forget" to call
because ``AuthorizedRetriever`` and the Documents MCP tools route every read through them.

Rules (evaluated in order, first failure denies):
1. Tenant must match exactly. No role, including admin, crosses tenants.
2. PRIVATE  -> only the owner.
3. RESTRICTED -> owner, or a user holding one of ``allowed_roles`` (admin always allowed
   within the tenant).
4. TENANT -> any user of the tenant.
"""

from __future__ import annotations

from enterprise_assistant.domain.entities import (
    AccessLevel,
    DocumentMetadata,
    Role,
    TenantContext,
)


def can_read_document(ctx: TenantContext, doc: DocumentMetadata) -> bool:
    if doc.tenant_id != ctx.tenant_id:
        return False
    if doc.access_level == AccessLevel.TENANT:
        return True
    if doc.owner_id == ctx.user_id:
        return True
    if doc.access_level == AccessLevel.PRIVATE:
        return False
    # RESTRICTED
    return ctx.has_role(Role.ADMIN) or ctx.has_role(*doc.allowed_roles)
