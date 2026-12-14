"""Tool-risk policy: a configurable table, not model judgement.

Unclassified tools are UNKNOWN and fail closed (approval required, and denied to non-admins by
the handler gate). Add new tools here when you add them to an MCP server.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from enterprise_assistant.domain.tools import ToolRisk

DEFAULT_TOOL_RISK: dict[str, ToolRisk] = {
    "calculator": ToolRisk.READ,
    "search_internal_docs": ToolRisk.READ,
    "get_document": ToolRisk.READ,
    "web_search": ToolRisk.READ,
    "create_report": ToolRisk.WRITE_INTERNAL,
    "create_task": ToolRisk.WRITE_INTERNAL,
    "create_incident_ticket": ToolRisk.WRITE_EXTERNAL,
    "send_notification": ToolRisk.WRITE_EXTERNAL,
}


@dataclass(frozen=True)
class ToolPolicy:
    risks: dict[str, ToolRisk] = field(default_factory=lambda: dict(DEFAULT_TOOL_RISK))
    approval_required_for: frozenset[ToolRisk] = frozenset(
        {ToolRisk.WRITE_INTERNAL, ToolRisk.WRITE_EXTERNAL, ToolRisk.UNKNOWN}
    )

    def risk_of(self, tool_name: str) -> ToolRisk:
        return self.risks.get(tool_name, ToolRisk.UNKNOWN)

    def requires_approval(self, tool_name: str) -> bool:
        return self.risk_of(tool_name) in self.approval_required_for
