"""Discovery: connect to one server and list its tools. Pluggable ``Connector`` port.

* ``LangChainConnector`` (default): official MCP SDK via langchain-mcp-adapters, stdio or
  streamable HTTP. Sessions are opened per call (stateless), so a restarted server heals itself.
* ``InMemoryConnector``: runs FastMCP server objects in-process over the SDK's in-memory
  transport. Used by tests/evals so they exercise the real MCP protocol without subprocesses.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Protocol

from langchain_core.tools import BaseTool
from langchain_mcp_adapters.client import MultiServerMCPClient
from langchain_mcp_adapters.tools import load_mcp_tools
from mcp.server.fastmcp import FastMCP
from mcp.shared.memory import create_connected_server_and_client_session

from enterprise_assistant.mcp.config import McpServerConfig


@dataclass
class ConnectedServer:
    name: str
    tools: list[BaseTool]
    close: Callable[[], Awaitable[None]] | None = None


class Connector(Protocol):
    async def connect(self, cfg: McpServerConfig) -> ConnectedServer: ...


class LangChainConnector:
    async def connect(self, cfg: McpServerConfig) -> ConnectedServer:
        client = MultiServerMCPClient({cfg.name: cfg.connection()}, handle_tool_errors=False)  # type: ignore[arg-type]
        tools = await client.get_tools()
        return ConnectedServer(cfg.name, tools)


@dataclass
class InMemoryConnector:
    servers: dict[str, FastMCP]
    _stops: list[asyncio.Event] = field(default_factory=list)
    _tasks: list[asyncio.Task[None]] = field(default_factory=list)

    async def connect(self, cfg: McpServerConfig) -> ConnectedServer:
        server = self.servers.get(cfg.name)
        if server is None:
            raise ConnectionError(f"no in-memory server named {cfg.name!r}")
        loop = asyncio.get_running_loop()
        ready: asyncio.Future[list[BaseTool]] = loop.create_future()
        stop = asyncio.Event()
        self._stops.append(stop)

        # The session context must be entered and exited by the same task (anyio rule), so a
        # dedicated task owns it for the connection's lifetime.
        async def run() -> None:
            try:
                async with create_connected_server_and_client_session(server) as session:
                    tools = await load_mcp_tools(session, handle_tool_errors=False)
                    ready.set_result(tools)
                    await stop.wait()
            except Exception as exc:
                if not ready.done():
                    ready.set_exception(exc)

        task = asyncio.create_task(run())
        self._tasks.append(task)
        tools = await ready

        async def close() -> None:
            stop.set()
            await task

        return ConnectedServer(cfg.name, tools, close)
