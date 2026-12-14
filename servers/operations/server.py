"""Operations MCP server: web search and approval-gated business actions.

Run standalone:
    python -m servers.operations.server
    python -m servers.operations.server --transport streamable-http --port 8102
"""

from __future__ import annotations

import json

from mcp.server.fastmcp import FastMCP

from enterprise_assistant.config.settings import Settings, get_settings
from enterprise_assistant.security.tokens import TokenSigner
from enterprise_assistant.security.tool_gate import ToolGate
from servers.common import parse_args, run
from servers.operations.tools.handlers import OperationsStore, OperationsToolbox


def build_server(
    settings: Settings,
    store: OperationsStore | None = None,
    *,
    host: str = "127.0.0.1",
    port: int = 8102,
) -> FastMCP:
    box = OperationsToolbox(store or OperationsStore(), ToolGate(TokenSigner(settings.signing_secret)))
    mcp = FastMCP("operations", host=host, port=port)

    @mcp.tool()
    async def web_search(ctx_token: str, query: str) -> str:
        """Search the public web (offline stub in this scaffold). Returns titles, URLs, snippets."""
        return json.dumps(await box.web_search(ctx_token, query))

    @mcp.tool()
    async def create_incident_ticket(
        ctx_token: str, title: str, description: str, severity: str, approval_token: str = ""
    ) -> str:
        """Create an incident ticket. severity: low|medium|high|critical. Requires human approval."""
        return json.dumps(
            await box.create_incident_ticket(ctx_token, title, description, severity, approval_token)
        )

    @mcp.tool()
    async def send_notification(
        ctx_token: str, channel: str, recipients: list[str], subject: str, body: str,
        approval_token: str = "",
    ) -> str:
        """Send a notification (channel: email|chat) to recipients. Requires human approval."""
        return json.dumps(
            await box.send_notification(ctx_token, channel, recipients, subject, body, approval_token)
        )

    @mcp.tool()
    async def create_task(
        ctx_token: str, title: str, assignee: str, due_date: str, approval_token: str = ""
    ) -> str:
        """Create a task for an assignee with an ISO due date. Requires human approval."""
        return json.dumps(await box.create_task(ctx_token, title, assignee, due_date, approval_token))

    return mcp


if __name__ == "__main__":
    args = parse_args(8102)
    run(build_server(get_settings(), host=args.host, port=args.port), args.transport)
