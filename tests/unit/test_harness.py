"""Unit tests for the harness middleware: limits, retries, fallback, PII, context editing."""

from __future__ import annotations

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from enterprise_assistant.config.settings import Settings
from enterprise_assistant.domain.entities import TenantContext
from enterprise_assistant.domain.exceptions import (
    ModelCallLimitExceeded,
    ModelError,
    TransientModelError,
    TransientToolError,
)
from enterprise_assistant.domain.tools import ToolCall, ToolSpec
from enterprise_assistant.harness.context_manager import CLEARED, ContextEditingMiddleware
from enterprise_assistant.harness.events import InMemoryEventSink
from enterprise_assistant.harness.execution_budget import RunBudget
from enterprise_assistant.harness.model_router import ModelRouter
from enterprise_assistant.harness.pii_redaction import PIIRedactionMiddleware
from enterprise_assistant.harness.runtime import HarnessRuntime, build_default_middlewares
from enterprise_assistant.harness.types import ModelRequest, RunContext, ToolRequest
from enterprise_assistant.models.fake_model import FakeChatModel, ScriptedChatModel
from enterprise_assistant.security.tokens import TokenSigner


def _run_ctx(settings: Settings, *, max_model: int = 12, max_tool: int = 10) -> RunContext:
    budget = RunBudget(max_model_calls=max_model, max_tool_calls=max_tool)
    return RunContext(
        ctx=TenantContext(tenant_id="acme", user_id="bob", roles=("employee",), request_id="req-1"),
        run_id="run-1",
        conversation_id="conv-1",
        budget=budget,
        sink=InMemoryEventSink(),
    )


async def _noop_sleep(_s: float) -> None:
    return None


def test_harness_middleware_order() -> None:
    s = Settings()
    signer = TokenSigner(s.signing_secret)
    mws = build_default_middlewares(s, signer, has_backup_model=True, sleep=_noop_sleep)
    names = [m.name for m in mws]
    assert names == [
        "telemetry",
        "execution_budget",
        "model_call_limit",
        "tool_error",
        "tool_call_limit",
        "tool_permission",
        "tool_result_validation",
        "pii_redaction",
        "context_editing",
        "summarization",
        "tool_selector",
        "model_fallback",
        "model_retry",
        "tool_retry",
    ]


async def test_model_retry_and_fallback() -> None:
    s = Settings(model_max_retries=2)
    signer = TokenSigner(s.signing_secret)
    primary = ScriptedChatModel(
        script=[TransientModelError("blip"), TransientModelError("blip"), TransientModelError("down")]
    )
    backup = ScriptedChatModel(script=[AIMessage(content="from backup")], label="backup")
    router = ModelRouter({"main": primary, "backup": backup})
    mws = build_default_middlewares(s, signer, has_backup_model=True, sleep=_noop_sleep)
    rt = HarnessRuntime(router, mws, signer)

    resp = await rt.call_model(ModelRequest(run=_run_ctx(s), messages=[HumanMessage(content="hi")]))
    assert resp.message.content == "from backup"
    assert primary.calls == 3
    assert backup.calls == 1


async def test_model_call_limit_enforced() -> None:
    s = Settings(max_model_calls_per_run=1)
    signer = TokenSigner(s.signing_secret)
    router = ModelRouter({"main": FakeChatModel()})
    rt = HarnessRuntime(router, build_default_middlewares(s, signer, sleep=_noop_sleep), signer)
    run = _run_ctx(s, max_model=1)

    await rt.call_model(ModelRequest(run=run, messages=[HumanMessage(content="one")]))
    with pytest.raises(ModelCallLimitExceeded):
        await rt.call_model(ModelRequest(run=run, messages=[HumanMessage(content="two")]))


async def test_tool_retry_and_tool_call_limit() -> None:
    s = Settings(tool_max_retries=2, max_tool_calls_per_run=1)
    signer = TokenSigner(s.signing_secret)
    attempts = 0

    async def flaky(_args: dict[str, object]) -> str:
        nonlocal attempts
        attempts += 1
        if attempts < 2:
            raise TransientToolError("transient")
        return "ok"

    spec = ToolSpec(
        name="calculator",
        description="calc",
        parameters={"type": "object", "properties": {}},
        invoke=flaky,
    )
    rt = HarnessRuntime(
        ModelRouter({"main": FakeChatModel()}),
        build_default_middlewares(s, signer, sleep=_noop_sleep),
        signer,
    )
    run = _run_ctx(s, max_tool=1)
    res1 = await rt.call_tool(
        ToolRequest(run=run, call=ToolCall("c1", "calculator", {}), tool=spec, allowed_tools=frozenset({"calculator"}))
    )
    assert res1.content == "ok"
    assert attempts == 2

    res2 = await rt.call_tool(
        ToolRequest(run=run, call=ToolCall("c2", "calculator", {}), tool=spec, allowed_tools=frozenset({"calculator"}))
    )
    assert res2.blocked is True
    assert "tool call limit" in res2.content


async def test_pii_redaction_and_context_editing() -> None:
    s = Settings()
    pii = PIIRedactionMiddleware(["credit_card", "ssn"])
    seen: list[str] = []

    async def capture(req: ModelRequest):
        seen.extend(str(m.content) for m in req.messages)
        raise ModelError("stop")

    with pytest.raises(ModelError):
        await pii.wrap_model_call(
            ModelRequest(
                run=_run_ctx(s),
                messages=[HumanMessage(content="my card is 4111 1111 1111 1111 and ssn 123-45-6789")],
            ),
            capture,
        )
    assert "[REDACTED_CREDIT_CARD]" in seen[0]
    assert "[REDACTED_SSN]" in seen[0]

    editor = ContextEditingMiddleware(max_chars=50, keep=1)
    edited_msgs: list[str] = []

    async def capture2(req: ModelRequest):
        edited_msgs.extend(str(m.content) for m in req.messages)
        raise ModelError("stop")

    with pytest.raises(ModelError):
        await editor.wrap_model_call(
            ModelRequest(
                run=_run_ctx(s),
                messages=[
                    ToolMessage(content="A" * 40, tool_call_id="1", name="t"),
                    ToolMessage(content="B" * 40, tool_call_id="2", name="t"),
                ],
            ),
            capture2,
        )
    assert edited_msgs[0] == CLEARED
    assert edited_msgs[1] == "B" * 40
