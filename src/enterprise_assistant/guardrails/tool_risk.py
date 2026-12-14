"""Tool-risk classification: name + arguments -> risk assessment."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from enterprise_assistant.domain.tools import ToolRisk
from enterprise_assistant.guardrails.policies import ToolPolicy


@dataclass(frozen=True)
class RiskAssessment:
    tool: str
    risk: ToolRisk
    requires_approval: bool
    reason: str


def classify_tool(policy: ToolPolicy, name: str, args: dict[str, Any] | None = None) -> RiskAssessment:
    risk = policy.risk_of(name)
    if risk == ToolRisk.UNKNOWN:
        return RiskAssessment(name, risk, True, "unclassified tool: fail closed")
    needs = policy.requires_approval(name)
    return RiskAssessment(name, risk, needs, "mutating: human approval required" if needs else "read-only")
