"""Registry of discovered tools. The harness asks for tools by *name allowlist* per agent."""

from __future__ import annotations

import logging

from enterprise_assistant.domain.tools import ToolSpec

log = logging.getLogger(__name__)


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, ToolSpec] = {}

    def register(self, spec: ToolSpec) -> bool:
        """Names are global; a duplicate from another server is rejected, not silently shadowed."""
        existing = self._tools.get(spec.name)
        if existing is not None:
            log.warning(
                "tool name conflict: %r from %s ignored (already provided by %s)",
                spec.name, spec.server, existing.server,
            )
            return False
        self._tools[spec.name] = spec
        return True

    def get(self, name: str) -> ToolSpec | None:
        return self._tools.get(name)

    def all(self) -> list[ToolSpec]:
        return list(self._tools.values())

    def for_agent(self, allowed: tuple[str, ...] | frozenset[str]) -> list[ToolSpec]:
        """Only allowlisted tools that were actually discovered (missing ones simply absent)."""
        return [t for name, t in self._tools.items() if name in allowed]

    def names_by_server(self) -> dict[str, list[str]]:
        out: dict[str, list[str]] = {}
        for t in self._tools.values():
            out.setdefault(t.server, []).append(t.name)
        return out
