# Security Architecture

## Core Invariants
1. **Trusted Identity Derivation**: `TenantContext` is derived exclusively from the authenticated credential (`Authenticator.authenticate`). Request bodies, prompts, and tool arguments never supply `tenant_id` or `user_id`.
2. **Reserved Argument Stripping**: `RESERVED_ARGS` (`ctx_token`, `approval_token`, `tenant_id`, `user_id`, `roles`, `conversation_id`) are stripped from all model-visible tool JSON schemas (`mcp/adapters.py`) and from model-produced tool arguments (`HarnessRuntime._execute_tool`).
3. **Cryptographic Context & Approval Binding (`security/tokens.py`)**:
   - `ctx_token`: Short-lived HMAC-SHA256 token signed by the backend and injected at execution time. MCP servers derive `TenantContext` solely from this token.
   - `approval_token`: HMAC-SHA256 token bound to `(approval_id, tenant_id, user_id, conversation_id, tool_name, sha256(canonical_json(final_args)))` and enforced single-use by `ReplayGuard`.
4. **Defence-in-Depth Authorization**:
   - Harness: `ToolPermissionMiddleware` checks agent allowlist, role (`require_can_use`), and `approval_token`.
   - MCP Handler: `ToolGate.authorize` independently re-verifies `ctx_token`, role, and `approval_token` against the exact arguments received.
5. **Document & Retrieval Isolation**:
   - `VectorStore.search` requires `tenant_id` as a mandatory keyword argument.
   - `AuthorizedRetriever` re-checks every candidate with `can_read_document(ctx, meta)` (`TENANT`, `RESTRICTED`, `PRIVATE`).
   - `ToolResultValidationMiddleware` inspects JSON tool results and blocks any payload containing a foreign `tenant_id`.
6. **Fail-Closed Guardrails**:
   - `InputGuard` redacts PII and screens for prompt injection / tenant-override attempts; classifier errors fail closed (`BLOCK`).
   - `OutputGuard` blocks secret leaks and cross-tenant citations; classifier errors fail closed (`WITHHELD`).
