"""HarnessRuntime: the single gateway for every model call and tool call.

Agents never call a model or tool directly; they call ``runtime.call_model`` /
``runtime.call_tool``. Both run through an explicitly ordered middleware chain (outermost first).

DEFAULT ORDER (see ``build_default_middlewares``):

    model call:  telemetry -> execution_budget -> model_call_limit -> pii_redaction
                 -> context_editing -> summarization -> tool_selector
                 -> model_fallback -> model_retry -> [ModelRouter: provider call]

    tool call:   telemetry -> tool_error -> tool_call_limit -> tool_permission
                 -> tool_result_validation -> tool_retry -> [executor: inject identity, call]

Why this order: observation wraps everything; limits/budgets reject *before* spending; redaction
and context shaping happen once, before retries re-send; fallback wraps retry so the backup model
gets its own retries; tool_error sits outside retry so only *final* failures are converted.
"""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass

from enterprise_assistant.config.settings import Settings
from enterprise_assistant.domain.exceptions import TransientToolError
from enterprise_assistant.domain.tools import RESERVED_ARGS, ToolResult
from enterprise_assistant.guardrails.policies import ToolPolicy
from enterprise_assistant.harness.context_manager import ContextEditingMiddleware
from enterprise_assistant.harness.execution_budget import ExecutionBudgetMiddleware
from enterprise_assistant.harness.fallbacks import ModelFallbackMiddleware
from enterprise_assistant.harness.middleware import (
    Middleware,
    compose_model,
    compose_tool,
)
from enterprise_assistant.harness.model_limits import ModelCallLimitMiddleware
from enterprise_assistant.harness.model_router import ModelRouter
from enterprise_assistant.harness.pii_redaction import PIIRedactionMiddleware
from enterprise_assistant.harness.result_validation import ToolResultValidationMiddleware
from enterprise_assistant.harness.retries import (
    ModelRetryMiddleware,
    Sleep,
    ToolErrorMiddleware,
    ToolRetryMiddleware,
)
from enterprise_assistant.harness.summarization import SummarizationMiddleware
from enterprise_assistant.harness.telemetry import TelemetryMiddleware
from enterprise_assistant.harness.tool_limits import ToolCallLimitMiddleware
from enterprise_assistant.harness.tool_permissions import ToolPermissionMiddleware
from enterprise_assistant.harness.tool_selector import ToolSelectorMiddleware
from enterprise_assistant.harness.types import ModelRequest, ModelResponse, ToolRequest
from enterprise_assistant.security.tokens import TokenSigner


@dataclass(frozen=True)
class MiddlewareInfo:
    name: str
    failure_policy: str


class HarnessRuntime:
    def __init__(
        self,
        router: ModelRouter,
        middlewares: Sequence[Middleware],
        signer: TokenSigner,
        *,
        tool_timeout_s: float = 30.0,
        context_token_ttl_s: int = 120,
    ) -> None:
        self._router = router
        self._middlewares = list(middlewares)
        self._signer = signer
        self._tool_timeout = tool_timeout_s
        self._ctx_ttl = context_token_ttl_s
        self._model_chain = compose_model(self._middlewares, router.invoke)
        self._tool_chain = compose_tool(self._middlewares, self._execute_tool)

    def describe(self) -> list[MiddlewareInfo]:
        """The effective execution order, outermost first (also asserted in tests)."""
        return [MiddlewareInfo(m.name, m.failure_policy.value) for m in self._middlewares]

    async def call_model(self, request: ModelRequest) -> ModelResponse:
        return await self._model_chain(request)

    async def call_tool(self, request: ToolRequest) -> ToolResult:
        return await self._tool_chain(request)

    async def _execute_tool(self, request: ToolRequest) -> ToolResult:
        """Terminal handler. Identity and approval proof are injected HERE, from trusted
        backend state; anything the model put under a reserved name is discarded."""
        spec, run = request.tool, request.run
        args = {k: v for k, v in request.call.args.items() if k not in RESERVED_ARGS}
        if spec.inject_context:
            args["ctx_token"] = self._signer.sign_context(run.ctx, self._ctx_ttl)
        if spec.accepts_approval:
            args["approval_token"] = request.approval_token or ""
        try:
            content = await asyncio.wait_for(spec.invoke(args), self._tool_timeout)
        except TimeoutError as exc:
            raise TransientToolError(f"{spec.name} timed out after {self._tool_timeout}s") from exc
        return ToolResult(request.call.id, request.call.name, content)


def build_default_middlewares(
    settings: Settings,
    signer: TokenSigner,
    *,
    policy: ToolPolicy | None = None,
    has_backup_model: bool = False,
    sleep: Sleep = asyncio.sleep,
) -> list[Middleware]:
    s = settings
    mws: list[Middleware] = [
        TelemetryMiddleware(),
        ExecutionBudgetMiddleware(),
        ModelCallLimitMiddleware(),
        ToolErrorMiddleware(),
        ToolCallLimitMiddleware(),
        ToolPermissionMiddleware(policy or ToolPolicy(), signer),
        ToolResultValidationMiddleware(),
        PIIRedactionMiddleware(s.pii_redaction_types),
        ContextEditingMiddleware(s.context_max_chars, s.context_keep_tool_results),
        SummarizationMiddleware(trigger=s.summarize_after_messages, keep=s.summarize_keep_messages),
        ToolSelectorMiddleware(s.tool_selector_max_tools),
    ]
    if has_backup_model:
        mws.append(ModelFallbackMiddleware())
    mws += [
        ModelRetryMiddleware(s.model_max_retries, s.retry_base_delay_s, s.retry_max_delay_s, sleep),
        ToolRetryMiddleware(s.tool_max_retries, s.retry_base_delay_s, s.retry_max_delay_s, sleep),
    ]
    return mws
