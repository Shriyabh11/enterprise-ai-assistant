"""Authentication: turn a credential into a trusted identity.

``Authenticator`` is the port. ``DevDirectoryAuthenticator`` is a development adapter that maps
static bearer tokens (``Authorization: Bearer dev-alice``) from ``config/dev_users.json``.
It is NOT production authentication; replace it with an OIDC/JWT adapter behind the same port.
The tenant is always taken from the directory/IdP record, never from the request.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Protocol

from pydantic import BaseModel

from enterprise_assistant.domain.entities import Tenant, TenantContext, User
from enterprise_assistant.domain.exceptions import AuthenticationError


class Authenticator(Protocol):
    def authenticate(self, authorization_header: str | None, request_id: str) -> TenantContext: ...


class DevDirectory(BaseModel):
    tenants: list[Tenant]
    users: list[User]
    tokens: dict[str, str]  # bearer token -> user id

    @classmethod
    def load(cls, path: Path) -> DevDirectory:
        return cls.model_validate(json.loads(path.read_text(encoding="utf-8")))


class DevDirectoryAuthenticator:
    def __init__(self, directory: DevDirectory) -> None:
        self._directory = directory
        self._users = {u.id: u for u in directory.users}
        self._tenants = {t.id: t for t in directory.tenants}

    def authenticate(self, authorization_header: str | None, request_id: str) -> TenantContext:
        if not authorization_header or not authorization_header.lower().startswith("bearer "):
            raise AuthenticationError("missing bearer token")
        token = authorization_header[7:].strip()
        user_id = self._directory.tokens.get(token)
        user = self._users.get(user_id or "")
        if user is None or not user.is_active:
            raise AuthenticationError("invalid credentials")
        tenant = self._tenants.get(user.tenant_id)
        if tenant is None or not tenant.is_active:
            raise AuthenticationError("tenant is inactive")
        return TenantContext(
            tenant_id=user.tenant_id,
            user_id=user.id,
            roles=user.roles,
            display_name=user.display_name,
            request_id=request_id,
        )
