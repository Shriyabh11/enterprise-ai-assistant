# High-Level Design (HLD): Multi-Tenant Enterprise AI Assistant

## 1. Problem Statement
Enterprise organizations need an AI assistant that answers internal policy/project questions, searches external regulations, and executes operational workflows (incident tickets, notifications, tasks) while enforcing:
- **Strict multi-tenant isolation** (Organization A never sees Organization B's data, even if an LLM or tool requests it).
- **Least-privilege RBAC** on both documents and tools.
- **Controlled execution** via a dedicated agent-harness layer (budgets, limits, retries, fallbacks, PII redaction, guardrails).
- **Human-in-the-loop approval** for mutating actions, bound to the exact tenant, user, conversation, tool, and arguments.

## 2. Reference Repository Mapping (`multi-agent-harness`)
| Concept in `mayank953/multi-agent-harness` | How it maps to this project |
|---|---|
| `middleware.py` (`harness()`) | `harness/runtime.py` (`HarnessRuntime`, `build_default_middlewares`) with explicit `FailurePolicy` and outermost-first ordering |
| `models.py` + `fake_model.py` | `models/providers.py`, `models/factory.py`, `models/fake_model.py` (`FakeChatModel`, `ScriptedChatModel`) |
| `decisions.py` + `guardrails.py` | `guardrails/decisions.py` (`RuleDecisionModel`, `LLMDecisionModel`), `input_guard.py`, `output_guard.py`, `tool_risk.py` |
| `mcp_tools.py` | `mcp/client_manager.py`, `mcp/discovery.py`, `mcp/health.py`, `mcp/registry.py`, `mcp/adapters.py` |
| `agents.py` + `agent.py` | `agents/profiles.py`, `orchestration/graph.py` (LangGraph `StateGraph` supervisor + specialists) |
| `persistence.py` + `memory.py` | Separated into `SqlConversationRepository`, `open_sqlite_checkpointer` (LangGraph), and `SqlMemoryStore` |
| `observability.py` + `evals.py` | `harness/events.py`, `observability/{logging,metrics,langfuse}.py`, `evals/{golden_cases,graders,run_evals}.py` |

## 3. Requirements
### Functional
1. Multi-tenant chat API (JSON & SSE) with persistent conversation history.
2. Internal document search & retrieval with tenant/role/owner filtering and citations.
3. External web research & deterministic calculations.
4. Multi-agent delegation (Supervisor -> Knowledge, Research, Operations).
5. Human-in-the-loop approval (pending, approve, edit-and-approve, reject, expire) with LangGraph interrupt/resume.
6. Per-(tenant, user) long-term memory (save, search, list, update, delete).
7. Independent MCP servers (`documents`, `operations`) over `stdio` or `streamable-http`.

### Non-Functional
- **Security**: Fail-closed guardrails and permission gates; cryptographic binding of identity and approvals.
- **Reliability**: Graceful degradation when an MCP server is down; transient retries and model fallbacks; bounded budgets.
- **Testability**: 100% offline execution using `FakeChatModel`, `RuleDecisionModel`, and `InMemoryConnector`.
- **Observability**: Correlation via `X-Request-ID` and `run_id`; structured JSON events; optional Langfuse sink.

## 4. Assumptions
- Local development uses SQLite (app DB + LangGraph checkpoint DB) and `DevDirectoryAuthenticator` (`config/dev_users.json`).
- Production swaps in PostgreSQL (`asyncpg`), OIDC/JWT authentication, Redis rate limiting, and `streamable-http` MCP servers behind NGINX/load balancer.
- Dense vector embeddings (`Embedder`) are interfaced but not wired in this initial scaffold (`LexicalVectorStore` is used offline).

## 5. System Context & Component Architecture
```mermaid
flowchart LR
    Client["Web / CLI Client"] --> Proxy["NGINX + Load Balancer (Prod Optional)"]
    Proxy --> API["FastAPI Gateway"]
    API --> App["Application Services"]
    App --> Guard["Input / Output Guardrails"]
    App --> Graph["LangGraph Orchestrator"]
    Graph --> Harness["Agent Harness Runtime"]
    Harness --> Models["Model Router (OpenAI / Anthropic / OpenRouter / Fake)"]
    Harness --> MCP["MCP Client Manager"]
    MCP --> DocsMCP["Documents MCP Server"]
    MCP --> OpsMCP["Operations MCP Server"]
    App --> DB["App DB (SQLite / PostgreSQL)"]
    Graph --> Ckpt["LangGraph Checkpointer (SQLite)"]
```

## 6. Component Responsibilities
- **Entry / API (`api/`)**: Routing, auth extraction, request validation, rate limiting, `X-Request-ID`, error mapping. Zero agent logic.
- **Application (`application/`)**: `ChatService`, `ConversationService`, `MemoryService`, `ApprovalService`, `KnowledgeService`, `TenantService`, `UserContextService`.
- **Orchestration (`orchestration/`)**: LangGraph state machine (`supervisor`, `specialist_model`, `execute_tools`, `specialist_finalize`), checkpointing, interrupt/resume.
- **Agent Harness (`harness/`)**: Single gateway for all model and tool calls; enforces budgets, limits, retries, fallbacks, PII redaction, context editing, summarization, tool selection, permission screening, result validation, and telemetry.
- **MCP (`mcp/` + `servers/`)**: Discovers tools from independent servers, tracks health, strips reserved args, and enforces handler-level `ToolGate`.
- **Knowledge (`knowledge/`)**: Parsing, chunking, tenant-partitioned store, `AuthorizedRetriever`, recency ranking, citations.

## 7. Data Stores
1. **Application Relational DB** (`app.sqlite` / PostgreSQL): Tenants, users, roles, conversations, messages, approval requests, document metadata, integrations, audit events, long-term memory items.
2. **LangGraph Checkpoint DB** (`checkpoints.sqlite`): Serialized graph execution state keyed by `tenant_id:conversation_id`.
3. **Knowledge Store** (`LexicalVectorStore` in-memory scaffold): Per-tenant partitioned document chunks.

## 8. API Contracts
- `GET /health` -> service status + per-server MCP health.
- `GET /v1/system/harness` -> active middleware stack + metrics snapshot.
- `POST /v1/chat` & `POST /v1/chat/stream` -> `{message, conversation_id?}` -> `ChatResponse` (`completed | waiting_approval | blocked | escalated | error`).
- `GET /v1/conversations`, `GET /v1/conversations/{id}/messages`.
- `GET /v1/approvals`, `POST /v1/approvals/{id}/decide` -> `{action: approve|edit|reject, edited_args?, reason?}` -> resumes graph and returns `ChatResponse`.
- `GET/POST /v1/memory`, `DELETE /v1/memory/{id}`.

## 9. Security Boundaries & Multi-Tenancy
1. **Ingress**: `Authenticator` derives `TenantContext` from the bearer token; request bodies never carry `tenant_id`.
2. **Database**: Composite foreign keys `(tenant_id, id)` prevent cross-tenant references at the schema level.
3. **Harness -> MCP**: `HarnessRuntime` strips reserved args (`ctx_token`, `approval_token`, `tenant_id`, ...) from model schemas and model outputs, then injects a short-lived HMAC-signed `ctx_token` (and single-use `approval_token` when approved).
4. **MCP Handlers**: `ToolGate` verifies signatures, roles, and exact argument digests independently.

## 10. Failure Handling & Scalability
- **MCP server down**: Marked `FAILED` at discovery; other servers remain `CONNECTED`.
- **Transient model/tool failures**: Retried with exponential backoff; primary model falls back to `backup` if configured.
- **Tool errors**: Converted to `ToolResult(is_error=True)` so the model can recover or explain.
- **Stateless API instances**: In-process rate limiter and `ReplayGuard` can be backed by Redis in multi-instance deployments; DB and PostgreSQL checkpointer are shared.

## 11. Architectural Trade-offs
- **Explicit LangGraph nodes vs opaque `create_agent` loop**: Explicit nodes (`supervisor`, `specialist_model`, `execute_tools`) ensure `interrupt()` resumes only tool execution without re-invoking the model.
- **Symmetric HMAC tokens vs mTLS/OIDC**: Chosen for zero-dependency local/test execution behind a clean `TokenSigner` boundary; swappable for asymmetric JWTs.
- **Lexical store vs FAISS/pgvector**: Keeps the scaffold offline and dependency-light while preserving the exact `VectorStore` + `AuthorizedRetriever` pre-filter contract.
