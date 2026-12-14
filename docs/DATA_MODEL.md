# Data Model

## Relational Entities (`infrastructure/database/models.py`)
Every tenant-owned table includes `tenant_id` and leads composite indexes with `tenant_id`. Cross-tenant foreign keys are prevented at the schema level using composite `UniqueConstraint("tenant_id", "id")` + `ForeignKeyConstraint(["tenant_id", "<parent_id>"], ...)`.

- **`tenants`**: `id` (PK), `name`, `is_active`, `created_at`.
- **`users`**: `id` (PK), `tenant_id` (FK -> `tenants.id`), `email`, `display_name`, `is_active`. Unique `(tenant_id, id)` and `(tenant_id, email)`.
- **`roles`**: `id` (PK), `tenant_id`, `name`. Unique `(tenant_id, name)` and `(tenant_id, id)`.
- **`user_roles`**: composite PK `(tenant_id, user_id, role_id)` with composite FKs to `users` and `roles`.
- **`conversations`**: `id` (PK), `tenant_id`, `user_id`, `title`, `created_at`, `updated_at`. Indexed on `(tenant_id, user_id, updated_at)`.
- **`messages`**: `id` (PK), `tenant_id`, `conversation_id`, `role`, `content`, `run_id`, `created_at`. Indexed on `(tenant_id, conversation_id, created_at)`.
- **`approval_requests`**: `id` (PK), `tenant_id`, `user_id`, `conversation_id`, `tool_call_id`, `tool_name`, `proposed_args` (JSON), `args_digest`, `final_args` (JSON), `status`, `decided_by`, `reason`, `created_at`, `expires_at`, `decided_at`. Unique `(tenant_id, conversation_id, tool_call_id)`.
- **`document_metadata`**: composite PK `(tenant_id, document_id)`, `owner_id`, `access_level`, `allowed_roles` (JSON), `source`, `title`, `created_at`.
- **`integrations`**: `id` (PK), `tenant_id`, `kind`, `name`, `config` (JSON secret references only), `enabled`, `created_at`.
- **`audit_events`**: `id` (PK), `tenant_id`, `user_id`, `action`, `resource_type`, `resource_id`, `details` (JSON), `request_id`, `created_at`.
- **`memory_items`**: `id` (PK), `tenant_id`, `user_id`, `content`, `created_at`, `updated_at`.

## Separation of State
1. **Conversation History**: `conversations` + `messages` tables (application DB).
2. **LangGraph Checkpoints**: `checkpoints.sqlite` via `AsyncSqliteSaver`, keyed by `thread_id = f"{tenant_id}:{conversation_id}"`.
3. **Long-Term User Memory**: `memory_items` table, scoped to `(tenant_id, user_id)`.
