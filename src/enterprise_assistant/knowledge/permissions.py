"""Permission filtering lives in ``enterprise_assistant.security.access_control`` (pure, shared
with the Documents MCP server). Re-exported here so the knowledge package reads end-to-end."""

from enterprise_assistant.security.access_control import can_read_document

__all__ = ["can_read_document"]
