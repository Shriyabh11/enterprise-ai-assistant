"""Centralised configuration. The only module that reads environment variables.

Every tunable of the harness (retries, limits, budgets, model names) lives here so it can be
changed by configuration rather than code. Model specs use ``provider:model`` strings:

    fake                       offline deterministic model (no key needed)
    openai:gpt-4o-mini         OPENAI_API_KEY
    anthropic:claude-...       ANTHROPIC_API_KEY
    openrouter:vendor/model    OPENROUTER_API_KEY
"""

from __future__ import annotations

from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_prefix="EA_", extra="ignore", populate_by_name=True
    )

    # --- application ---------------------------------------------------------------------
    app_env: str = "dev"  # dev | test | prod
    log_level: str = "INFO"
    log_json: bool = True
    rate_limit_per_minute: int = 120
    max_message_chars: int = 8000

    # --- models (provider:model specs) ----------------------------------------------------
    model_main: str = "fake"
    model_backup: str = ""  # optional fallback model
    model_router: str = ""  # optional small model for routing / classification
    model_decision: str = "rules"  # guardrail decision model: "rules" or provider:model
    model_timeout_s: float = 60.0
    model_temperature: float = 0.0
    openai_api_key: str = Field(default="", validation_alias="OPENAI_API_KEY")
    anthropic_api_key: str = Field(default="", validation_alias="ANTHROPIC_API_KEY")
    openrouter_api_key: str = Field(default="", validation_alias="OPENROUTER_API_KEY")
    openrouter_base_url: str = "https://openrouter.ai/api/v1"

    # --- harness: retries, limits, budgets ------------------------------------------------
    model_max_retries: int = 2
    tool_max_retries: int = 2
    retry_base_delay_s: float = 0.5
    retry_max_delay_s: float = 8.0
    max_model_calls_per_run: int = 12
    max_tool_calls_per_run: int = 10
    max_tokens_per_run: int = 40_000
    max_seconds_per_run: float = 120.0
    max_supervisor_iterations: int = 4
    max_specialist_steps: int = 5
    tool_timeout_s: float = 30.0
    tool_selector_max_tools: int = 6
    context_max_chars: int = 24_000
    context_keep_tool_results: int = 3
    summarize_after_messages: int = 30
    summarize_keep_messages: int = 8
    pii_redaction_types: list[str] = Field(default_factory=lambda: ["credit_card", "ssn", "api_key"])
    memory_top_k: int = 5

    # --- security --------------------------------------------------------------------------
    # Shared by the API (signer) and MCP servers (verifier). MUST be overridden outside dev.
    signing_secret: str = "dev-only-signing-secret-change-me"
    context_token_ttl_s: int = 120
    approval_ttl_s: int = 900
    dev_users_path: Path = PROJECT_ROOT / "config" / "dev_users.json"

    # --- persistence ----------------------------------------------------------------------
    data_dir: Path = PROJECT_ROOT / "data" / "state"
    database_url: str = ""  # default: sqlite+aiosqlite in data_dir; use postgresql+asyncpg://...
    checkpoint_db_path: Path | None = None  # default: data_dir/checkpoints.sqlite

    # --- knowledge / MCP --------------------------------------------------------------------
    sample_documents_dir: Path = PROJECT_ROOT / "data" / "sample_documents"
    mcp_config_path: Path = PROJECT_ROOT / "config" / "mcp_servers.json"
    mcp_connect_timeout_s: float = 20.0

    # --- observability ----------------------------------------------------------------------
    langfuse_public_key: str = Field(default="", validation_alias="LANGFUSE_PUBLIC_KEY")
    langfuse_secret_key: str = Field(default="", validation_alias="LANGFUSE_SECRET_KEY")
    langfuse_host: str = Field(default="", validation_alias="LANGFUSE_HOST")

    @property
    def effective_database_url(self) -> str:
        return self.database_url or f"sqlite+aiosqlite:///{(self.data_dir / 'app.sqlite').as_posix()}"

    @property
    def effective_checkpoint_path(self) -> Path:
        return self.checkpoint_db_path or (self.data_dir / "checkpoints.sqlite")


def get_settings() -> Settings:
    """Build settings from the environment. Deliberately not cached: callers (app factory)
    own the lifetime, so tests can construct isolated settings."""
    return Settings()
