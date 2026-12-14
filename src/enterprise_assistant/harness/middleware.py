"""Middleware contract and composition.

A middleware wraps a *model call* and/or a *tool call*. It receives the request and a
``call_next`` handler, and may: change the request, short-circuit with its own response, retry,
or translate errors. ``MiddlewareChain`` composes an ordered list, first = OUTERMOST.

Every middleware documents three things in its docstring: input, output and failure policy
(``FailurePolicy``). Middleware never import agents; agents never import middleware.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Sequence
from enum import StrEnum

from enterprise_assistant.domain.tools import ToolResult
from enterprise_assistant.harness.types import ModelRequest, ModelResponse, ToolRequest

ModelHandler = Callable[[ModelRequest], Awaitable[ModelResponse]]
ToolHandler = Callable[[ToolRequest], Awaitable[ToolResult]]


class FailurePolicy(StrEnum):
    FAIL_CLOSED = "fail_closed"  # on internal failure refuse/stop (security controls)
    FAIL_OPEN = "fail_open"  # on internal failure continue unchanged (optimisations)
    PROPAGATE = "propagate"  # let the error flow to outer middleware / run-level handler
    CONVERT = "convert"  # turn the error into a value the model/loop can act on


class Middleware:
    name: str = "middleware"
    failure_policy: FailurePolicy = FailurePolicy.PROPAGATE

    async def wrap_model_call(self, request: ModelRequest, call_next: ModelHandler) -> ModelResponse:
        return await call_next(request)

    async def wrap_tool_call(self, request: ToolRequest, call_next: ToolHandler) -> ToolResult:
        return await call_next(request)


def compose_model(middlewares: Sequence[Middleware], terminal: ModelHandler) -> ModelHandler:
    handler = terminal
    for mw in reversed(middlewares):
        handler = _bind_model(mw, handler)
    return handler


def compose_tool(middlewares: Sequence[Middleware], terminal: ToolHandler) -> ToolHandler:
    handler = terminal
    for mw in reversed(middlewares):
        handler = _bind_tool(mw, handler)
    return handler


def _bind_model(mw: Middleware, nxt: ModelHandler) -> ModelHandler:
    async def call(request: ModelRequest) -> ModelResponse:
        return await mw.wrap_model_call(request, nxt)

    return call


def _bind_tool(mw: Middleware, nxt: ToolHandler) -> ToolHandler:
    async def call(request: ToolRequest) -> ToolResult:
        return await mw.wrap_tool_call(request, nxt)

    return call
