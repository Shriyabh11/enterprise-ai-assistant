"""Shared test fixtures: isolated temp dirs, in-memory MCP servers, FastAPI test client."""

from __future__ import annotations

from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient
from servers.documents.server import build_server as build_docs_server
from servers.operations.server import build_server as build_ops_server

from enterprise_assistant.api.app import create_app
from enterprise_assistant.application.container import AppContainer, build_container
from enterprise_assistant.config.settings import Settings
from enterprise_assistant.mcp.discovery import InMemoryConnector


@pytest.fixture
def test_settings(tmp_path: Path) -> Settings:
    return Settings(
        app_env="test",
        log_json=False,
        data_dir=tmp_path / "state",
        model_main="fake",
        model_decision="rules",
        retry_base_delay_s=0.0,
        retry_max_delay_s=0.0,
    )


@pytest.fixture
def mcp_connector(test_settings: Settings) -> InMemoryConnector:
    return InMemoryConnector(
        {
            "documents": build_docs_server(test_settings),
            "operations": build_ops_server(test_settings),
        }
    )


@pytest.fixture
async def container(test_settings: Settings, mcp_connector: InMemoryConnector) -> AppContainer:
    c = await build_container(test_settings, mcp_connector=mcp_connector)
    try:
        yield c
    finally:
        await c.close()


@pytest.fixture
async def client(test_settings: Settings, mcp_connector: InMemoryConnector) -> AsyncClient:
    app = create_app(test_settings, mcp_connector=mcp_connector)
    async with app.router.lifespan_context(app):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            yield ac
