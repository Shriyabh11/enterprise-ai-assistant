"""MCP server configuration: independent per-server entries read from JSON.

``${NAME}`` placeholders are expanded from an explicit mapping (never blindly from os.environ),
so secrets reach subprocess environments only when named in the config.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from enterprise_assistant.config.settings import PROJECT_ROOT, Settings

_VAR = re.compile(r"\$\{([A-Za-z0-9_]+)\}")


class McpServerConfig(BaseModel):
    name: str
    transport: Literal["stdio", "streamable_http"] = "stdio"
    enabled: bool = True
    # stdio
    command: str = ""
    args: list[str] = Field(default_factory=list)
    cwd: str | None = None
    env: dict[str, str] = Field(default_factory=dict)
    # streamable_http
    url: str = ""
    headers: dict[str, str] = Field(default_factory=dict)

    def connection(self) -> dict[str, Any]:
        """Connection dict in the shape langchain-mcp-adapters expects."""
        if self.transport == "stdio":
            conn: dict[str, Any] = {"transport": "stdio", "command": self.command, "args": self.args}
            if self.env:
                conn["env"] = self.env
            if self.cwd:
                conn["cwd"] = self.cwd
            return conn
        conn = {"transport": "streamable_http", "url": self.url}
        if self.headers:
            conn["headers"] = self.headers
        return conn


def default_variables(settings: Settings) -> dict[str, str]:
    return {
        "PYTHON": sys.executable,
        "PROJECT_ROOT": str(PROJECT_ROOT),
        "EA_SIGNING_SECRET": settings.signing_secret,
        "EA_SAMPLE_DOCUMENTS_DIR": str(settings.sample_documents_dir),
    }


def _expand(value: Any, variables: dict[str, str]) -> Any:
    if isinstance(value, str):
        return _VAR.sub(lambda m: variables.get(m.group(1), ""), value)
    if isinstance(value, list):
        return [_expand(v, variables) for v in value]
    if isinstance(value, dict):
        return {k: _expand(v, variables) for k, v in value.items()}
    return value


def load_mcp_config(path: Path, variables: dict[str, str]) -> list[McpServerConfig]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    out = []
    for name, entry in raw.get("servers", {}).items():
        out.append(McpServerConfig(name=name, **_expand(entry, variables)))
    return out
