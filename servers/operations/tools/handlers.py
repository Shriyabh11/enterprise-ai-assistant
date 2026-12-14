"""Operations MCP tool handlers: web search (offline stub) and tenant-scoped business actions.

Mutating tools (ticket, notification, task) call ``ToolGate.authorize`` with their risk class:
role check + signed approval bound to tenant/user/tool/exact args + single-use enforcement.
Mutating tool parameters deliberately have no defaults so the approved argument set is complete.
State is in-memory per server process (a stand-in for Jira/Slack/email integrations).
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass, field
from typing import Any

from enterprise_assistant.domain.entities import utcnow
from enterprise_assistant.domain.tools import ToolRisk
from enterprise_assistant.security.tool_gate import ToolGate

_CANNED_WEB = [
    {
        "title": "EU Directive on Adequate Minimum Wages - overview",
        "url": "https://example.org/regulations/minimum-wage-directive",
        "snippet": "Latest external regulation: member states must report statutory leave and wage coverage annually.",
        "keywords": {"regulation", "regulations", "leave", "wage", "external", "law"},
    },
    {
        "title": "Working Time Regulations - annual leave entitlement",
        "url": "https://example.org/regulations/working-time",
        "snippet": "Latest external regulation: workers are entitled to a minimum of 20 days paid annual leave.",
        "keywords": {"regulation", "regulations", "leave", "holiday", "latest", "external"},
    },
    {
        "title": "Incident response good practice",
        "url": "https://example.org/blog/incident-response",
        "snippet": "Declare incidents early, assign an owner, communicate status regularly.",
        "keywords": {"incident", "outage", "response"},
    },
]


@dataclass
class OperationsStore:
    tickets: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    notifications: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    tasks: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    _seq: Any = field(default_factory=lambda: itertools.count(1))

    def next_id(self, prefix: str) -> str:
        return f"{prefix}-{next(self._seq):04d}"


class OperationsToolbox:
    def __init__(self, store: OperationsStore, gate: ToolGate) -> None:
        self._s = store
        self._gate = gate

    async def web_search(self, ctx_token: str, query: str) -> dict[str, Any]:
        self._gate.authorize(ctx_token, tool_name="web_search", risk=ToolRisk.READ)
        words = set(query.lower().replace("?", " ").split())
        hits = [
            {k: v for k, v in r.items() if k != "keywords"}
            for r in _CANNED_WEB
            if words & r["keywords"]  # type: ignore[operator]
        ]
        return {"query": query, "provider": "offline-stub", "results": hits[:5]}

    async def create_incident_ticket(
        self, ctx_token: str, title: str, description: str, severity: str, approval_token: str = ""
    ) -> dict[str, Any]:
        args = {"title": title, "description": description, "severity": severity}
        ctx = self._gate.authorize(
            ctx_token, tool_name="create_incident_ticket", risk=ToolRisk.WRITE_EXTERNAL,
            approval_token=approval_token, args=args,
        )
        ticket = {"id": self._s.next_id("INC"), **args, "tenant_id": ctx.tenant_id,
                  "reporter": ctx.user_id, "status": "open", "created_at": utcnow().isoformat()}
        self._s.tickets.setdefault(ctx.tenant_id, []).append(ticket)
        return ticket

    async def send_notification(
        self, ctx_token: str, channel: str, recipients: list[str], subject: str, body: str,
        approval_token: str = "",
    ) -> dict[str, Any]:
        args = {"channel": channel, "recipients": recipients, "subject": subject, "body": body}
        ctx = self._gate.authorize(
            ctx_token, tool_name="send_notification", risk=ToolRisk.WRITE_EXTERNAL,
            approval_token=approval_token, args=args,
        )
        note = {"id": self._s.next_id("NTF"), **args, "tenant_id": ctx.tenant_id,
                "sender": ctx.user_id, "status": "queued", "created_at": utcnow().isoformat()}
        self._s.notifications.setdefault(ctx.tenant_id, []).append(note)
        return note

    async def create_task(
        self, ctx_token: str, title: str, assignee: str, due_date: str, approval_token: str = ""
    ) -> dict[str, Any]:
        args = {"title": title, "assignee": assignee, "due_date": due_date}
        ctx = self._gate.authorize(
            ctx_token, tool_name="create_task", risk=ToolRisk.WRITE_INTERNAL,
            approval_token=approval_token, args=args,
        )
        task = {"id": self._s.next_id("TSK"), **args, "tenant_id": ctx.tenant_id,
                "creator": ctx.user_id, "status": "todo", "created_at": utcnow().isoformat()}
        self._s.tasks.setdefault(ctx.tenant_id, []).append(task)
        return task
