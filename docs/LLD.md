# Low-Level Design (LLD)

## 1. Package Responsibilities & Dependency Direction
```
api -> application -> orchestration -> agents
                   -> approvals      -> security -> domain
                   -> guardrails     -> harness  -> domain
                   -> knowledge      -> domain
                   -> mcp            -> domain
infrastructure -> domain (implements domain.interfaces)
```
`domain/` imports nothing from any other internal package. `config/` is pure settings.

## 2. Important Classes & Interfaces
- `domain.entities.TenantContext`: Frozen identity `(tenant_id, user_id, roles, display_name, request_id)`.
- `domain.tools.ToolSpec`: Model-visible JSON schema (reserved args stripped) + `ToolInvoker` + `inject_context` / `accepts_approval` flags.
- `harness.middleware.Middleware`: Base class with `wrap_model_call` and `wrap_tool_call`, plus `FailurePolicy` (`fail_closed | fail_open | propagate | convert`).
- `harness.runtime.HarnessRuntime`: Composes `Middleware` chains around `ModelRouter.invoke` and `_execute_tool`.
- `orchestration.graph.Orchestrator`: Compiles the LangGraph `StateGraph` with `BaseCheckpointSaver` and routes `HarnessRuntime` calls.
- `mcp.client_manager.McpClientManager`: Manages `Connector` discovery, `HealthTracker`, and `ToolRegistry`.

## 3. Agent State Schema (`orchestration/state.py`)
`AssistantState(TypedDict)`:
- `messages`: `Annotated[list[BaseMessage], add_messages]` (Supervisor history)
- `specialist_messages`: `list[BaseMessage]` (Isolated context for the active specialist; cleared on return)
- `active_agent`: `str` (`knowledge | research | operations | ""`)
- `active_call_id`: `str` (Matches `delegate_to` tool call ID)
- `active_task`: `str`
- `supervisor_iterations`: `int`
- `specialist_steps`: `int`
- `citations`: `list[dict[str, Any]]`
- `final_answer`: `str`

## 4. Middleware Order (`harness/runtime.py`)
Outermost -> Innermost:
1. `TelemetryMiddleware` (`propagate`) — emits `ExecutionEvent` with latency & token counts.
2. `ExecutionBudgetMiddleware` (`fail_closed`) — enforces `max_tokens` and `max_seconds`.
3. `ModelCallLimitMiddleware` (`fail_closed`) — enforces `max_model_calls`.
4. `ToolErrorMiddleware` (`convert`) — translates `SecurityError`/`ToolError`/unexpected exceptions into `ToolResult`.
5. `ToolCallLimitMiddleware` (`convert`) — blocks further tool calls once `max_tool_calls` is reached.
6. `ToolPermissionMiddleware` (`fail_closed`) — checks agent allowlist, role, strips reserved args, verifies `approval_token`.
7. `ToolResultValidationMiddleware` (`fail_closed`) — rejects foreign `tenant_id` in JSON results, truncates oversized payloads.
8. `PIIRedactionMiddleware` (`fail_closed`) — redacts credit cards, SSNs, API keys before model calls.
9. `ContextEditingMiddleware` (`fail_open`) — clears older `ToolMessage`s when prompt exceeds `context_max_chars`.
10. `SummarizationMiddleware` (`fail_open`) — summarizes older turns without splitting tool-call/result pairs.
11. `ToolSelectorMiddleware` (`fail_open`) — caps visible tools to `tool_selector_max_tools` via `ToolRanker`.
12. `ModelFallbackMiddleware` (`propagate`, optional) — switches `model_key` to `backup` on `ModelError`.
13. `ModelRetryMiddleware` (`propagate`) — retries `TransientModelError` with exponential backoff.
14. `ToolRetryMiddleware` (`propagate`) — retries `TransientToolError` with exponential backoff.

## 5. Model Provider Interface (`models/`)
- `ModelSpec.parse("provider:model")` supports `fake`, `openai`, `anthropic`, `openrouter`.
- `build_models(settings)` builds `{"main": ..., "backup"?: ..., "router"?: ...}` with `max_retries=0` inside SDKs so the harness owns retry policy.

## 6. MCP Client Lifecycle (`mcp/`)
`start()` -> concurrent `_connect_one(cfg)` via `Connector` (`LangChainConnector` or `InMemoryConnector`) -> `to_tool_spec()` strips `RESERVED_ARGS` -> `ToolRegistry.register()` -> `HealthTracker.set(CONNECTED | FAILED)` -> `stop()` closes sessions.

## 7. Approval State Machine (`approvals/models.py`)
```
PENDING --approve--> APPROVED (terminal)
PENDING --edit-----> EDITED_APPROVED (terminal)
PENDING --reject---> REJECTED (terminal)
PENDING --expire---> EXPIRED (terminal)
```
Any transition from a non-`PENDING` state raises `ApprovalStateError` (HTTP 409).

## 8. Error Hierarchy (`domain/exceptions.py`)
All domain/harness errors inherit from `AssistantError(code, http_status)`. `api/middleware.py` maps them directly to JSON error responses without leaking stack traces.

## 9. Test Strategy
- **Unit (`tests/unit/`)**: Middleware order, retries, fallbacks, limits, PII, context editing, MCP discovery/failure, `FakeChatModel`.
- **Integration (`tests/integration/`)**: FastAPI `/health`, `/v1/chat`, validation, approval pause/resume/reject, SQLite checkpoint persistence across restart, memory CRUD.
- **Security (`tests/security/`)**: Cross-tenant document retrieval, RBAC restricted docs, viewer mutating-tool denial, prompt injection blocking.
- **Evaluation (`tests/evaluation/`)**: `GOLDEN_CASES` executed with `pass^2` repeated trials.
