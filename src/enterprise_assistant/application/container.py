"""Application DI container. Created once per app lifespan (or per test), never global."""

from __future__ import annotations

from contextlib import AsyncExitStack
from dataclasses import dataclass
from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel
from sqlalchemy.ext.asyncio import AsyncEngine

from enterprise_assistant.application.services.chat_service import ChatService
from enterprise_assistant.application.services.conversation_service import ConversationService
from enterprise_assistant.application.services.domain_services import (
    KnowledgeService,
    TenantService,
    UserContextService,
)
from enterprise_assistant.application.services.memory_service import MemoryService
from enterprise_assistant.approvals.service import ApprovalService
from enterprise_assistant.config.settings import Settings
from enterprise_assistant.guardrails.decisions import (
    DecisionModel,
    LLMDecisionModel,
    RuleDecisionModel,
)
from enterprise_assistant.guardrails.input_guard import InputGuard
from enterprise_assistant.guardrails.output_guard import OutputGuard
from enterprise_assistant.guardrails.policies import ToolPolicy
from enterprise_assistant.harness.events import (
    CompositeSink,
    InMemoryEventSink,
    LoggingEventSink,
)
from enterprise_assistant.harness.model_router import ModelRouter
from enterprise_assistant.harness.runtime import HarnessRuntime, build_default_middlewares
from enterprise_assistant.infrastructure.database.engine import (
    create_engine,
    create_schema,
    session_factory,
)
from enterprise_assistant.infrastructure.database.repositories.approvals import (
    SqlApprovalRepository,
)
from enterprise_assistant.infrastructure.database.repositories.audit_directory import (
    SqlAuditRepository,
    SqlDirectoryRepository,
)
from enterprise_assistant.infrastructure.database.repositories.conversations import (
    SqlConversationRepository,
)
from enterprise_assistant.infrastructure.database.repositories.memory import SqlMemoryStore
from enterprise_assistant.knowledge.ingestion import load_sample_store
from enterprise_assistant.knowledge.retrieval import AuthorizedRetriever
from enterprise_assistant.mcp.client_manager import McpClientManager
from enterprise_assistant.mcp.config import default_variables, load_mcp_config
from enterprise_assistant.mcp.discovery import Connector
from enterprise_assistant.models.factory import build_models
from enterprise_assistant.models.providers import ModelSpec, build_chat_model
from enterprise_assistant.observability.langfuse import build_langfuse_sink
from enterprise_assistant.observability.metrics import MetricsSink
from enterprise_assistant.orchestration.checkpointing import open_sqlite_checkpointer
from enterprise_assistant.orchestration.graph import Orchestrator
from enterprise_assistant.security.authentication import (
    Authenticator,
    DevDirectory,
    DevDirectoryAuthenticator,
)
from enterprise_assistant.security.tokens import TokenSigner


@dataclass
class AppContainer:
    settings: Settings
    engine: AsyncEngine
    authenticator: Authenticator
    signer: TokenSigner
    mcp_manager: McpClientManager
    runtime: HarnessRuntime
    chat_service: ChatService
    conversation_service: ConversationService
    memory_service: MemoryService
    approval_service: ApprovalService
    tenant_service: TenantService
    user_context_service: UserContextService
    knowledge_service: KnowledgeService
    events: InMemoryEventSink
    metrics: MetricsSink
    _stack: AsyncExitStack

    async def close(self) -> None:
        await self.mcp_manager.stop()
        await self._stack.aclose()
        await self.engine.dispose()


def _build_decision_model(settings: Settings) -> DecisionModel:
    if settings.model_decision == "rules":
        return RuleDecisionModel()
    spec = ModelSpec.parse(settings.model_decision)
    return LLMDecisionModel(build_chat_model(spec, settings))


async def build_container(
    settings: Settings,
    *,
    mcp_connector: Connector | None = None,
    models_override: dict[str, BaseChatModel] | None = None,
    authenticator_override: Authenticator | None = None,
) -> AppContainer:
    stack = AsyncExitStack()
    settings.data_dir.mkdir(parents=True, exist_ok=True)

    # 1. Database & schema
    engine = create_engine(settings.effective_database_url)
    await create_schema(engine)
    sessions = session_factory(engine)

    conv_repo = SqlConversationRepository(sessions)
    approval_repo = SqlApprovalRepository(sessions)
    memory_store = SqlMemoryStore(sessions)
    audit_repo = SqlAuditRepository(sessions)
    dir_repo = SqlDirectoryRepository(sessions)

    # 2. Auth & dev directory seed
    directory = DevDirectory.load(settings.dev_users_path)
    for t in directory.tenants:
        await dir_repo.upsert_tenant(t)
    for u in directory.users:
        await dir_repo.upsert_user(u)
    authenticator = authenticator_override or DevDirectoryAuthenticator(directory)
    signer = TokenSigner(settings.signing_secret)

    # 3. Observability sinks
    mem_sink = InMemoryEventSink()
    metrics_sink = MetricsSink()
    sink = CompositeSink(mem_sink, metrics_sink, LoggingEventSink(), build_langfuse_sink(settings))

    # 4. MCP client manager (graceful degradation on individual server failure)
    mcp_configs = (
        load_mcp_config(settings.mcp_config_path, default_variables(settings))
        if settings.mcp_config_path.exists()
        else []
    )
    mcp_manager = McpClientManager(
        mcp_configs, connector=mcp_connector, connect_timeout_s=settings.mcp_connect_timeout_s
    )
    await mcp_manager.start()

    # 5. Models, Harness, Guardrails, Checkpointer, Orchestrator
    models = models_override or build_models(settings)
    router = ModelRouter(models, timeout_s=settings.model_timeout_s)
    policy = ToolPolicy()
    mws = build_default_middlewares(
        settings, signer, policy=policy, has_backup_model="backup" in models
    )
    runtime = HarnessRuntime(
        router, mws, signer,
        tool_timeout_s=settings.tool_timeout_s,
        context_token_ttl_s=settings.context_token_ttl_s,
    )

    decision_model = _build_decision_model(settings)
    input_guard = InputGuard(decision_model, settings.pii_redaction_types)
    output_guard = OutputGuard(decision_model, settings.pii_redaction_types)

    checkpointer: Any = await stack.enter_async_context(
        open_sqlite_checkpointer(settings.effective_checkpoint_path)
    )

    approval_service = ApprovalService(approval_repo, audit_repo, signer, ttl_s=settings.approval_ttl_s)
    orchestrator = Orchestrator(
        settings=settings,
        runtime=runtime,
        registry=mcp_manager.registry,
        approvals=approval_service,
        policy=policy,
        checkpointer=checkpointer,
    )

    # 6. Knowledge & Application services
    sample_store = await load_sample_store(settings.sample_documents_dir)
    knowledge_service = KnowledgeService(AuthorizedRetriever(sample_store))
    conversation_service = ConversationService(conv_repo)
    memory_service = MemoryService(memory_store)
    tenant_service = TenantService(dir_repo)
    user_context_service = UserContextService()
    chat_service = ChatService(
        settings=settings,
        orchestrator=orchestrator,
        conversations=conversation_service,
        memory=memory_service,
        approvals=approval_service,
        audit=audit_repo,
        input_guard=input_guard,
        output_guard=output_guard,
        sink=sink,
    )

    return AppContainer(
        settings=settings,
        engine=engine,
        authenticator=authenticator,
        signer=signer,
        mcp_manager=mcp_manager,
        runtime=runtime,
        chat_service=chat_service,
        conversation_service=conversation_service,
        memory_service=memory_service,
        approval_service=approval_service,
        tenant_service=tenant_service,
        user_context_service=user_context_service,
        knowledge_service=knowledge_service,
        events=mem_sink,
        metrics=metrics_sink,
        _stack=stack,
    )
