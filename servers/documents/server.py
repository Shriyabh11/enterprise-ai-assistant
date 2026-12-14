"""Documents MCP server: tenant- and permission-aware internal knowledge.

Run standalone:
    python -m servers.documents.server                         # stdio
    python -m servers.documents.server --transport streamable-http --port 8101

Tools: search_internal_docs, get_document, create_report.
Resources: handbook://{ctx_token}, knowledge://{ctx_token}/{document_id}
"""

from __future__ import annotations

import json

from mcp.server.fastmcp import FastMCP

from enterprise_assistant.config.settings import Settings, get_settings
from enterprise_assistant.knowledge.ingestion import load_sample_store_sync
from enterprise_assistant.knowledge.retrieval import LexicalVectorStore
from enterprise_assistant.security.tokens import TokenSigner
from enterprise_assistant.security.tool_gate import ToolGate
from servers.common import parse_args, run
from servers.documents.tools.handlers import DocumentsToolbox


def build_server(
    settings: Settings, store: LexicalVectorStore | None = None, *, host: str = "127.0.0.1", port: int = 8101
) -> FastMCP:
    if store is None:
        store = load_sample_store_sync(settings.sample_documents_dir)
    box = DocumentsToolbox(store, ToolGate(TokenSigner(settings.signing_secret)))
    mcp = FastMCP("documents", host=host, port=port)

    @mcp.tool()
    async def search_internal_docs(ctx_token: str, query: str, limit: int = 5) -> str:
        """Search the caller's authorized internal documents. Returns ranked passages with citations."""
        return json.dumps(await box.search_internal_docs(ctx_token, query, limit))

    @mcp.tool()
    async def get_document(ctx_token: str, document_id: str) -> str:
        """Fetch the full text of one authorized document by id."""
        return json.dumps(await box.get_document(ctx_token, document_id))

    @mcp.tool()
    async def create_report(ctx_token: str, title: str, body: str, approval_token: str = "") -> str:
        """Create a private report document. Requires human approval."""
        return json.dumps(await box.create_report(ctx_token, title, body, approval_token))

    @mcp.resource("handbook://{ctx_token}")
    async def handbook(ctx_token: str) -> str:
        """The caller's company handbook."""
        return await box.handbook(ctx_token)

    @mcp.resource("knowledge://{ctx_token}/{document_id}")
    async def knowledge_document(ctx_token: str, document_id: str) -> str:
        """An internal knowledge document (permission-checked)."""
        return await box.knowledge_document(ctx_token, document_id)

    return mcp


if __name__ == "__main__":
    args = parse_args(8101)
    run(build_server(get_settings(), host=args.host, port=args.port), args.transport)
