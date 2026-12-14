"""Adapt LangChain MCP tools to the harness's ``ToolSpec``.

* Reserved arguments (ctx_token, approval_token, ...) are removed from the model-visible schema.
* Errors are normalised: server-reported failures -> ``ToolError`` (not retryable);
  transport/timeouts -> ``TransientToolError`` (retryable), so retry policy stays in the harness.
* Health is updated on every call.
"""

from __future__ import annotations

import copy
from typing import Any

from langchain_core.tools import BaseTool, ToolException

from enterprise_assistant.domain.exceptions import ToolError, TransientToolError
from enterprise_assistant.domain.tools import RESERVED_ARGS, ToolSpec
from enterprise_assistant.mcp.health import HealthTracker


def input_schema(tool: BaseTool) -> dict[str, Any]:
    schema = tool.args_schema
    if isinstance(schema, dict):
        return copy.deepcopy(schema)
    if schema is not None:
        return schema.model_json_schema()
    return {"type": "object", "properties": {}}


def strip_reserved(schema: dict[str, Any]) -> dict[str, Any]:
    out = copy.deepcopy(schema)
    props = out.get("properties", {})
    for key in RESERVED_ARGS:
        props.pop(key, None)
    out["properties"] = props
    if "required" in out:
        out["required"] = [r for r in out["required"] if r not in RESERVED_ARGS]
    return out


def content_to_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, dict):
                parts.append(str(block.get("text", "")))
            else:
                parts.append(str(getattr(block, "text", block)))
        return "\n".join(p for p in parts if p)
    return str(content)


def to_tool_spec(server: str, tool: BaseTool, health: HealthTracker) -> ToolSpec:
    full = input_schema(tool)
    props = full.get("properties", {})

    async def invoke(args: dict[str, Any]) -> str:
        try:
            result = await tool.ainvoke(args)
        except ToolException as exc:  # server executed the tool and reported an error
            health.record_success(server)  # the server is reachable
            raise ToolError(str(exc)) from exc
        except (ConnectionError, TimeoutError, OSError) as exc:
            health.record_failure(server, f"{type(exc).__name__}: {exc}")
            raise TransientToolError(f"{server} unavailable: {exc}") from exc
        except Exception as exc:
            health.record_failure(server, f"{type(exc).__name__}: {exc}")
            raise TransientToolError(f"{server} call failed: {type(exc).__name__}: {exc}") from exc
        health.record_success(server)
        return content_to_text(result)

    return ToolSpec(
        name=tool.name,
        description=tool.description or "",
        parameters=strip_reserved(full),
        invoke=invoke,
        server=server,
        inject_context="ctx_token" in props,
        accepts_approval="approval_token" in props,
    )
