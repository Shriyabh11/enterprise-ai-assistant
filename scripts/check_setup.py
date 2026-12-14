"""Verify local setup, configuration, and offline MCP discovery."""

from __future__ import annotations

import asyncio

from enterprise_assistant.config.settings import get_settings
from enterprise_assistant.mcp.client_manager import McpClientManager
from enterprise_assistant.mcp.config import default_variables, load_mcp_config


async def main() -> None:
    s = get_settings()
    print(f"Environment : {s.app_env}")
    print(f"Main model  : {s.model_main}")
    print(f"Decision    : {s.model_decision}")
    print(f"Data dir    : {s.data_dir}")
    print(f"MCP config  : {s.mcp_config_path}")

    cfgs = load_mcp_config(s.mcp_config_path, default_variables(s))
    mgr = McpClientManager(cfgs, connect_timeout_s=s.mcp_connect_timeout_s)
    await mgr.start()
    try:
        for h in mgr.status():
            print(f"MCP [{h.name}] state={h.state.value} tools={h.tools} error={h.error}")
    finally:
        await mgr.stop()


if __name__ == "__main__":
    asyncio.run(main())
