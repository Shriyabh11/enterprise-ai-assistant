"""Core domain entities. Pure Pydantic: no framework, database or LLM imports.

Every tenant-owned entity carries ``tenant_id``. ``TenantContext`` is the *only* way identity
travels through the system: it is derived by backend code from the authenticated credential and
is never read from a request body, a prompt or a model/tool argument.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


def utcnow() -> datetime:
    return datetime.now(UTC)


def new_id(prefix: str = "") -> str:
    return f"{prefix}{uuid.uuid4().hex[:16]}"


class Role(StrEnum):
    ADMIN = "admin"
    MANAGER = "manager"
    EMPLOYEE = "employee"
    VIEWER = "viewer"  # read-only: may not trigger any mutating tool


class TenantContext(BaseModel):
    """Trusted identity of the caller for one request. Immutable."""

    model_config = ConfigDict(frozen=True)

    tenant_id: str
    user_id: str
    roles: tuple[str, ...] = ()
    display_name: str = ""
    request_id: str = ""

    def has_role(self, *roles: str) -> bool:
        return any(r in self.roles for r in roles)

    @property
    def can_mutate(self) -> bool:
        return self.has_role(Role.ADMIN, Role.MANAGER, Role.EMPLOYEE)


# --- tenancy & users ------------------------------------------------------------------------
class Tenant(BaseModel):
    id: str
    name: str
    is_active: bool = True
    created_at: datetime = Field(default_factory=utcnow)


class User(BaseModel):
    id: str
    tenant_id: str
    email: str
    display_name: str = ""
    roles: tuple[str, ...] = ()
    is_active: bool = True


# --- conversations ---------------------------------------------------------------------------
class MessageRole(StrEnum):
    USER = "user"
    ASSISTANT = "assistant"
    SYSTEM = "system"


class Conversation(BaseModel):
    id: str = Field(default_factory=lambda: new_id("conv_"))
    tenant_id: str
    user_id: str
    title: str = ""
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)


class Message(BaseModel):
    id: str = Field(default_factory=lambda: new_id("msg_"))
    tenant_id: str
    conversation_id: str
    role: MessageRole
    content: str
    run_id: str | None = None
    created_at: datetime = Field(default_factory=utcnow)


# --- long-term memory (separate from messages and from graph checkpoints) -------------------
class MemoryItem(BaseModel):
    id: str = Field(default_factory=lambda: new_id("mem_"))
    tenant_id: str
    user_id: str
    content: str
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)


# --- documents -------------------------------------------------------------------------------
class AccessLevel(StrEnum):
    TENANT = "tenant"  # any active user of the owning tenant
    RESTRICTED = "restricted"  # tenant users holding one of ``allowed_roles``
    PRIVATE = "private"  # owner only


class DocumentMetadata(BaseModel):
    document_id: str
    tenant_id: str
    owner_id: str
    access_level: AccessLevel = AccessLevel.TENANT
    source: str = ""
    title: str = ""
    allowed_roles: tuple[str, ...] = ()
    created_at: datetime = Field(default_factory=utcnow)


class DocumentChunk(BaseModel):
    chunk_id: str
    text: str
    metadata: DocumentMetadata
    embedding: list[float] | None = None


# --- audit -------------------------------------------------------------------------------------
class AuditEvent(BaseModel):
    id: str = Field(default_factory=lambda: new_id("aud_"))
    tenant_id: str
    user_id: str | None = None
    action: str  # e.g. "approval.approved", "tool.blocked", "tenant_boundary.violation"
    resource_type: str = ""
    resource_id: str = ""
    details: dict[str, Any] = Field(default_factory=dict)
    request_id: str = ""
    created_at: datetime = Field(default_factory=utcnow)
