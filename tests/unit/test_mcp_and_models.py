"""Unit tests for MCP discovery, graceful degradation, and fake model."""

from __future__ import annotations

from langchain_core.messages import HumanMessage
from servers.documents.server import build_server as build_docs_server
from servers.operations.server import build_server as build_ops_server

from enterprise_assistant.config.settings import Settings
from enterprise_assistant.mcp.client_manager import McpClientManager
from enterprise_assistant.mcp.config import McpServerConfig
from enterprise_assistant.mcp.discovery import InMemoryConnector
from enterprise_assistant.mcp.health import ServerState
from enterprise_assistant.models.fake_model import FakeChatModel


async def test_mcp_discovery_and_unavailable_server(test_settings: Settings) -> None:
    connector = InMemoryConnector(
        {
            "documents": build_docs_server(test_settings),
            "operations": build_ops_server(test_settings),
        }
    )
    mgr = McpClientManager(
        [
            McpServerConfig(name="documents"),
            McpServerConfig(name="operations"),
            McpServerConfig(name="unavailable"),
        ],
        connector=connector,
    )
    await mgr.start()
    try:
        by_name = {h.name: h for h in mgr.status()}
        assert by_name["documents"].state == ServerState.CONNECTED
        assert set(by_name["documents"].tools) == {"search_internal_docs", "get_document", "create_report"}
        assert by_name["operations"].state == ServerState.CONNECTED
        assert "create_incident_ticket" in by_name["operations"].tools
        assert by_name["unavailable"].state == ServerState.FAILED
        assert mgr.registry.get("search_internal_docs") is not None
    finally:
        await mgr.stop()


async def test_fake_model_response() -> None:
    m = FakeChatModel().bind_tools([{"name": "delegate_to"}])
    resp = await m.ainvoke([HumanMessage(content="hello there")])
    assert "(fake model) You asked: hello there" in resp.content
