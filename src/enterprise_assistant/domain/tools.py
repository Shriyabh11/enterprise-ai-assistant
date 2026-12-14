"""Tool abstractions shared by the harness, the MCP layer and local tools.

A ``ToolSpec`` is what the *model* may see (name, description, JSON schema) plus how the
*backend* executes it. Identity and approval proofs are never part of ``parameters``: the
harness injects them at execution time, so a model cannot supply or forge them.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

# Arguments only backend code may set. Stripped from model-visible schemas AND from any
# model-produced arguments before execution.
RESERVED_ARGS: frozenset[str] = frozenset(
    {"ctx_token", "approval_token", "tenant_id", "user_id", "roles", "conversation_id"}
)

ToolInvoker = Callable[[dict[str, Any]], Awaitable[str]]


class ToolRisk(StrEnum):
    READ = "read"  # no side effects
    WRITE_INTERNAL = "write_internal"  # reversible write inside the tenant
    WRITE_EXTERNAL = "write_external"  # leaves the system (notifications, tickets)
    UNKNOWN = "unknown"  # unclassified: treated as the most dangerous


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    parameters: dict[str, Any]  # JSON schema shown to the model (reserved args removed)
    invoke: ToolInvoker
    server: str = "local"
    inject_context: bool = False  # harness adds a signed ctx_token
    accepts_approval: bool = False  # harness adds a signed approval_token when approved
    tags: tuple[str, ...] = field(default_factory=tuple)

    def model_schema(self) -> dict[str, Any]:
        return {"name": self.name, "description": self.description, "parameters": self.parameters}


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    args: dict[str, Any]


@dataclass
class ToolResult:
    tool_call_id: str
    name: str
    content: str
    is_error: bool = False
    blocked: bool = False  # refused by policy before execution
    meta: dict[str, Any] = field(default_factory=dict)
