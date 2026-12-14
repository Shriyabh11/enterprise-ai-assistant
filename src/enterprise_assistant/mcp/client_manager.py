"""MCP client manager: owns server connections, discovery, health and the tool registry.

Lifecycle:  start() -> [per server, concurrently: connect -> list tools -> register]
            -> serve -> stop().
A server that fails to connect is recorded as FAILED and skipped; the rest keep working.
MCP only *exposes* capabilities; which agent may use which tool is decided by agent allowlists
and the harness, not here.
"""

from __future__ import annotations

import asyncio
import logging
import time

from enterprise_assistant.mcp.adapters import to_tool_spec
from enterprise_assistant.mcp.config import McpServerConfig
from enterprise_assistant.mcp.discovery import ConnectedServer, Connector, LangChainConnector
from enterprise_assistant.mcp.health import HealthTracker, ServerHealth, ServerState
from enterprise_assistant.mcp.registry import ToolRegistry

log = logging.getLogger(__name__)


class McpClientManager:
    def __init__(
        self,
        configs: list[McpServerConfig],
        connector: Connector | None = None,
        connect_timeout_s: float = 20.0,
    ) -> None:
        self._configs = configs
        self._connector = connector or LangChainConnector()
        self._timeout = connect_timeout_s
        self.health = HealthTracker()
        self.registry = ToolRegistry()
        self._connected: dict[str, ConnectedServer] = {}

    async def start(self) -> None:
        await asyncio.gather(*(self._connect_one(c) for c in self._configs))

    async def _connect_one(self, cfg: McpServerConfig) -> None:
        if not cfg.enabled:
            self.health.set(ServerHealth(cfg.name, ServerState.DISABLED, cfg.transport))
            return
        began = time.perf_counter()
        try:
            conn = await asyncio.wait_for(self._connector.connect(cfg), self._timeout)
        except Exception as exc:  # noqa: BLE001 - one bad server must never stop the others
            err = f"{type(exc).__name__}: {exc}"[:300]
            log.warning("mcp server %s unavailable: %s", cfg.name, err)
            self.health.set(ServerHealth(cfg.name, ServerState.FAILED, cfg.transport, error=err))
            return
        self._connected[cfg.name] = conn
        names = []
        for tool in conn.tools:
            if self.registry.register(to_tool_spec(cfg.name, tool, self.health)):
                names.append(tool.name)
        self.health.set(
            ServerHealth(
                cfg.name, ServerState.CONNECTED, cfg.transport, tools=names,
                latency_ms=round((time.perf_counter() - began) * 1000, 1),
            )
        )
        log.info("mcp server %s connected with tools %s", cfg.name, names)

    async def reconnect(self, name: str) -> ServerHealth:
        cfg = next(c for c in self._configs if c.name == name)
        await self._connect_one(cfg)
        return self.health.get(name)  # type: ignore[return-value]

    async def stop(self) -> None:
        for conn in self._connected.values():
            if conn.close:
                await conn.close()
        self._connected.clear()

    def status(self) -> list[ServerHealth]:
        return self.health.all()
