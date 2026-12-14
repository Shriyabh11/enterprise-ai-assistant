"""Agent profiles and delegation tool schema.

Each specialist has a distinct responsibility, prompt and tool allowlist.
"""

from __future__ import annotations

from dataclasses import dataclass

from enterprise_assistant.agents.prompts import (
    KNOWLEDGE_PROMPT,
    OPERATIONS_PROMPT,
    RESEARCH_PROMPT,
)
from enterprise_assistant.domain.tools import ToolSpec


@dataclass(frozen=True)
class AgentProfile:
    name: str
    prompt: str
    allowed_tools: frozenset[str]


SPECIALISTS: dict[str, AgentProfile] = {
    "knowledge": AgentProfile(
        name="knowledge",
        prompt=KNOWLEDGE_PROMPT,
        allowed_tools=frozenset({"search_internal_docs", "get_document"}),
    ),
    "research": AgentProfile(
        name="research",
        prompt=RESEARCH_PROMPT,
        allowed_tools=frozenset({"web_search", "calculator"}),
    ),
    "operations": AgentProfile(
        name="operations",
        prompt=OPERATIONS_PROMPT,
        allowed_tools=frozenset(
            {"create_incident_ticket", "send_notification", "create_task", "create_report"}
        ),
    ),
}


async def _noop_delegate(_args: dict[str, object]) -> str:
    return ""


DELEGATE_TOOL = ToolSpec(
    name="delegate_to",
    description="Delegate a sub-task to a specialist agent ('knowledge', 'research', or 'operations').",
    parameters={
        "type": "object",
        "properties": {
            "agent": {
                "type": "string",
                "enum": ["knowledge", "research", "operations"],
                "description": "The specialist to delegate to.",
            },
            "task": {
                "type": "string",
                "description": "Clear, self-contained task description for the specialist.",
            },
        },
        "required": ["agent", "task"],
    },
    invoke=_noop_delegate,
    server="orchestration",
)
