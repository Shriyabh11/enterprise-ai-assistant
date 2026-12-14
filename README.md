# Multi-Tenant Enterprise AI Assistant

A production-oriented, multi-tenant enterprise AI assistant built on a dedicated **agent-harness** architecture with **LangGraph** orchestration and **MCP** (Model Context Protocol) tool servers

## Key Capabilities
- **Dedicated Agent Harness (`src/enterprise_assistant/harness/`)**: Controls every model and tool call through an explicit middleware chain (budgets, call limits, retries, fallbacks, PII redaction, context editing, summarization, tool selection, permission screening, result validation, telemetry).
- **LangGraph Multi-Agent Orchestration (`src/enterprise_assistant/orchestration/`)**: Supervisor delegates to isolated `knowledge`, `research`, and `operations` specialists with SQLite checkpointing and `interrupt()` / `Command(resume=...)` human approvals.
- **MCP Tool Servers (`servers/`)**: Independent `documents` and `operations` FastMCP servers (`stdio` or `streamable-http`), discovered dynamically by `McpClientManager` with health tracking and graceful degradation.
- **Strict Multi-Tenant Isolation**: Authenticated `TenantContext`, composite-FK relational schema, per-tenant document partitioning + RBAC (`TENANT`, `RESTRICTED`, `PRIVATE`), HMAC-signed `ctx_token` and single-use exact-args `approval_token` verified by `ToolGate`.
- **100% Offline Testable**: Runs end-to-end without external API keys using `FakeChatModel`, `RuleDecisionModel`, and `InMemoryConnector`.

## Quick Start

```powershell
# 1. Install dependencies
uv sync

# 2. Verify configuration & MCP server discovery (stdio)
uv run --no-sync python scripts/check_setup.py

# 3. Run linter & full test suite (unit, integration, security, evals)
uv run --no-sync ruff check src servers evals tests scripts
uv run --no-sync pytest -v

# 4. Run golden evaluations with repeated trials (pass^2)
uv run --no-sync python -m evals.run_evals --trials 2

# 5. Start the FastAPI server
uv run --no-sync python scripts/run_api.py
```

### Dev Bearer Tokens (`config/dev_users.json`)
- `dev-alice` — Acme Corp (`employee`, `hr`)
- `dev-bob` — Acme Corp (`employee`)
- `dev-carol` — Acme Corp (`viewer`, read-only)
- `dev-dave` — Acme Corp (`admin`)
- `dev-gina` — Globex Inc (`employee`)

## Documentation
- [High-Level Design](docs/HLD.md)
- [Low-Level Design](docs/LLD.md)
- [Architecture Diagrams](docs/ARCHITECTURE.md)
- [Request Flows](docs/REQUEST_FLOWS.md)
- [Data Model](docs/DATA_MODEL.md)
- [Security Architecture](docs/SECURITY.md)
- [Implementation Roadmap](docs/IMPLEMENTATION_ROADMAP.md)
