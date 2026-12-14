"""Shared bootstrap for the independently runnable MCP servers."""

from __future__ import annotations

import argparse

from mcp.server.fastmcp import FastMCP


def parse_args(default_port: int) -> argparse.Namespace:
    p = argparse.ArgumentParser()
    p.add_argument("--transport", choices=["stdio", "streamable-http"], default="stdio")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=default_port)
    return p.parse_args()


def run(server: FastMCP, transport: str) -> None:
    # stdio: stdout is the protocol channel; never print() to it.
    server.run(transport=transport)  # type: ignore[arg-type]
