"""Model router: the terminal model handler. Maps a model key to a configured chat model, binds
tools, enforces the timeout, normalises errors and usage metadata.

The router does NOT retry, fall back or count calls; those are middleware concerns.
"""

from __future__ import annotations

import asyncio

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage

from enterprise_assistant.domain.exceptions import (
    AssistantError,
    ModelConfigurationError,
    ModelError,
    TransientModelError,
)
from enterprise_assistant.harness.types import ModelRequest, ModelResponse, Usage


def _estimate_tokens(text: str) -> int:
    return max(1, len(text) // 4)


class ModelRouter:
    def __init__(self, models: dict[str, BaseChatModel], timeout_s: float = 60.0) -> None:
        if "main" not in models:
            raise ModelConfigurationError("a 'main' model is required")
        self._models = models
        self._timeout = timeout_s

    def keys(self) -> list[str]:
        return list(self._models)

    def has(self, key: str) -> bool:
        return key in self._models

    async def invoke(self, request: ModelRequest) -> ModelResponse:
        model = self._models.get(request.model_key)
        if model is None:
            raise ModelConfigurationError(f"model {request.model_key!r} is not configured")
        if request.tools:
            model = model.bind_tools([t.model_schema() for t in request.tools])  # type: ignore[assignment]
        try:
            msg = await asyncio.wait_for(model.ainvoke(request.messages), self._timeout)
        except (TimeoutError, ConnectionError, OSError) as exc:
            raise TransientModelError(f"{type(exc).__name__}: {exc}") from exc
        except AssistantError:
            raise
        except Exception as exc:
            # Provider SDKs raise their own types; treat rate limits / 5xx as transient.
            name = type(exc).__name__.lower()
            status = getattr(exc, "status_code", None)
            if "ratelimit" in name or "timeout" in name or "connection" in name or (
                isinstance(status, int) and (status == 429 or status >= 500)
            ):
                raise TransientModelError(f"{type(exc).__name__}: {exc}") from exc
            raise ModelError(f"{type(exc).__name__}: {exc}") from exc
        if not isinstance(msg, AIMessage):
            raise ModelError("model returned a non-AI message")
        return ModelResponse(msg, _usage(request, msg), model=getattr(model, "model_name", None) or model._llm_type)


def _usage(request: ModelRequest, msg: AIMessage) -> Usage:
    um = getattr(msg, "usage_metadata", None)
    if um:
        return Usage(um.get("input_tokens", 0), um.get("output_tokens", 0))
    inp = sum(_estimate_tokens(m.content if isinstance(m.content, str) else str(m.content)) for m in request.messages)
    out = _estimate_tokens(msg.content if isinstance(msg.content, str) else str(msg.content)) + 8 * len(msg.tool_calls)
    return Usage(inp, out, estimated=True)
