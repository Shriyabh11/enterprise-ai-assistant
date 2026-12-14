# Implementation Roadmap

## Completed in This Foundation
- **Stage 0 (Foundation)**: `uv` packaging, centralized `Settings`, structured JSON logging, FastAPI `/health`, error hierarchy.
- **Stage 1 (Chatbot & Models)**: Provider-independent `ModelRouter` / `build_models`, `FakeChatModel` & `ScriptedChatModel`, `/v1/chat` & `/v1/chat/stream` (SSE), conversation persistence.
- **Stage 2 & 3 (Tools & MCP)**: Local deterministic `calculator`, independent `documents` and `operations` FastMCP servers (`stdio` & `streamable-http`), `McpClientManager` with dynamic discovery, health tracking, and graceful degradation.
- **Stage 4 (Harness Middleware)**: Ordered `HarnessRuntime` with `TelemetryMiddleware`, `ExecutionBudgetMiddleware`, `ModelCallLimitMiddleware`, `ToolErrorMiddleware`, `ToolCallLimitMiddleware`, `ToolPermissionMiddleware`, `ToolResultValidationMiddleware`, `PIIRedactionMiddleware`, `ContextEditingMiddleware`, `SummarizationMiddleware`, `ToolSelectorMiddleware`, `ModelFallbackMiddleware`, `ModelRetryMiddleware`, `ToolRetryMiddleware`.
- **Stage 5 (Memory & Checkpointing)**: Separated `SqlConversationRepository`, `AsyncSqliteSaver` (`tenant_id:conversation_id`), and `SqlMemoryStore` (`(tenant_id, user_id)`).
- **Stage 6 (Guardrails & Approvals)**: `InputGuard`, `OutputGuard`, `ToolPolicy`, `ApprovalService`, LangGraph `interrupt` / `Command(resume=...)`.
- **Stage 7 (Multi-Agent)**: LangGraph `StateGraph` with Supervisor + `knowledge`, `research`, and `operations` specialists, context isolation, and bounded loops.
- **Stage 8 (Observability & Evals)**: Structured `ExecutionEvent`s, `MetricsSink`, `LangfuseEventSink` interface, `GOLDEN_CASES` + `pass^k` runner.

## Next Production Steps
1. **Dense RAG**: Implement `Embedder` and a pgvector/FAISS `VectorStore` adapter with pre-filtered `tenant_id` metadata queries.
2. **Production Auth**: Implement an OIDC/JWT `Authenticator` adapter and replace `DevDirectoryAuthenticator`.
3. **Database Migrations**: Add Alembic migrations under `infrastructure/database/migrations/` for PostgreSQL.
4. **Distributed State**: Back `SlidingWindowRateLimiter` and `ReplayGuard` with Redis for multi-instance API deployments, and swap `AsyncSqliteSaver` for `AsyncPostgresSaver`.
