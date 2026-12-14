"""Server health tracking. Discovery outcomes and runtime call failures both feed it."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum

from enterprise_assistant.domain.entities import utcnow


class ServerState(StrEnum):
    CONNECTED = "connected"
    DEGRADED = "degraded"  # connected at discovery, recent calls failing
    FAILED = "failed"  # could not connect / discover
    DISABLED = "disabled"


@dataclass
class ServerHealth:
    name: str
    state: ServerState
    transport: str = ""
    tools: list[str] = field(default_factory=list)
    error: str = ""
    latency_ms: float | None = None
    consecutive_failures: int = 0
    checked_at: datetime = field(default_factory=utcnow)

    def as_dict(self) -> dict[str, object]:
        return {
            "name": self.name,
            "state": self.state.value,
            "transport": self.transport,
            "tools": self.tools,
            "error": self.error,
            "latency_ms": self.latency_ms,
            "checked_at": self.checked_at.isoformat(),
        }


class HealthTracker:
    DEGRADED_AFTER = 3

    def __init__(self) -> None:
        self._servers: dict[str, ServerHealth] = {}

    def set(self, health: ServerHealth) -> None:
        self._servers[health.name] = health

    def get(self, name: str) -> ServerHealth | None:
        return self._servers.get(name)

    def all(self) -> list[ServerHealth]:
        return list(self._servers.values())

    def record_success(self, name: str) -> None:
        h = self._servers.get(name)
        if h:
            h.consecutive_failures = 0
            if h.state == ServerState.DEGRADED:
                h.state = ServerState.CONNECTED

    def record_failure(self, name: str, error: str) -> None:
        h = self._servers.get(name)
        if h:
            h.consecutive_failures += 1
            h.error = error[:200]
            if h.state == ServerState.CONNECTED and h.consecutive_failures >= self.DEGRADED_AFTER:
                h.state = ServerState.DEGRADED
