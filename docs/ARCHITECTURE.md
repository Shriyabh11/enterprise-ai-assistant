# Architecture Diagrams

## 1. Overall System Architecture
```mermaid
flowchart TB
    subgraph Entry["Entry / Infrastructure Layer"]
        C[Client] --> RP[NGINX / Load Balancer]
        RP --> GW[FastAPI Gateway + Middleware]
    end
    subgraph App["Application Layer"]
        CS[ChatService]
        CVS[ConversationService]
        MS[MemoryService]
        AS[ApprovalService]
        KS[KnowledgeService]
    end
    subgraph Agent["Orchestration & Harness"]
        IG[InputGuard] --> LG[LangGraph Orchestrator]
        LG --> HR[HarnessRuntime]
        LG --> OG[OutputGuard]
        HR --> MR[ModelRouter]
        HR --> MCM[McpClientManager]
    end
    subgraph External["Models, MCP & Storage"]
        MR --> LLM["Fake / OpenAI / Anthropic / OpenRouter"]
        MCM --> DMCP[Documents MCP Server]
        MCM --> OMCP[Operations MCP Server]
        App --> SQL[(App DB: SQLite / Postgres)]
        LG --> CKPT[(Checkpointer: SQLite)]
    end
    GW --> CS & CVS & MS & AS
    CS --> IG & LG & OG
```

## 2. Request Lifecycle
```mermaid
flowchart LR
    Req[HTTP Request] --> ReqID[RequestIdMiddleware]
    ReqID --> Auth[Authenticator -> TenantContext]
    Auth --> RL[RateLimiter]
    RL --> InG[InputGuard: PII + Injection]
    InG -->|Allow| Mem[Load User Memories]
    InG -->|Block/Escalate| Out[Safe Refusal]
    Mem --> Graph[LangGraph Invoke]
    Graph -->|Completed| OutG[OutputGuard: Leak + Tenant Check]
    Graph -->|Interrupted| Wait[Return Pending Approval]
    OutG --> Persist[Save Messages & Emit Events]
```

## 3. Agent and Tool Execution Loop
```mermaid
stateDiagram-v2
    [*] --> supervisor
    supervisor --> specialist_model: delegate_to(agent, task)
    supervisor --> [*]: final answer / max_supervisor_iterations
    specialist_model --> execute_tools: tool_calls
    specialist_model --> supervisor: specialist answer
    execute_tools --> specialist_model: ToolMessages (steps < max)
    execute_tools --> specialist_finalize: steps >= max
    specialist_finalize --> supervisor
```

## 4. MCP Client / Server Interaction
```mermaid
sequenceDiagram
    participant HR as HarnessRuntime
    participant MCM as McpClientManager
    participant MCP as Documents/Operations MCP
    participant Gate as ToolGate
    Note over MCM,MCP: Startup: connect & discover tools, strip RESERVED_ARGS
    HR->>HR: ToolPermissionMiddleware (allowlist, role, approval)
    HR->>HR: Inject signed ctx_token (+ approval_token)
    HR->>MCP: call_tool(business_args + tokens)
    MCP->>Gate: verify_context + verify_approval + ReplayGuard
    Gate-->>MCP: TenantContext
    MCP-->>HR: JSON result (tagged with tenant_id)
    HR->>HR: ToolResultValidationMiddleware (verify tenant_id)
```

## 5. Human Approval and Resume
```mermaid
flowchart TD
    T[Tool Call] --> Risk{Requires Approval?}
    Risk -->|No| Exec[HarnessRuntime.call_tool]
    Risk -->|Yes| Pend[Create PENDING ApprovalRequest]
    Pend --> Intr[LangGraph interrupt]
    Intr --> API[Return waiting_approval + approval_id]
    API --> User{Human Decision}
    User -->|Approve / Edit| Sign[Sign approval_token bound to exact args]
    Sign --> Res1[Command resume -> Exec with token]
    User -->|Reject| Res2[Command resume -> REJECTED ToolMessage]
```

## 6. Memory and Checkpointing
```mermaid
flowchart LR
    Chat[Conversation History<br/>messages table] --- Scope1[Scoped by tenant_id + user_id]
    Ckpt[LangGraph Checkpoints<br/>checkpoints.sqlite] --- Scope2[Keyed by tenant_id:conversation_id]
    Mem[Long-Term Memory<br/>memory_items table] --- Scope3[Scoped by tenant_id + user_id]
```

## 7. Middleware Execution Order
```mermaid
flowchart TB
    subgraph ModelChain["Model Call Chain (Outermost -> Innermost)"]
        M1[Telemetry] --> M2[ExecutionBudget] --> M3[ModelCallLimit] --> M4[PIIRedaction]
        M4 --> M5[ContextEditing] --> M6[Summarization] --> M7[ToolSelector]
        M7 --> M8[ModelFallback] --> M9[ModelRetry] --> M10[ModelRouter]
    end
    subgraph ToolChain["Tool Call Chain (Outermost -> Innermost)"]
        T1[Telemetry] --> T2[ToolError] --> T3[ToolCallLimit] --> T4[ToolPermission]
        T4 --> T5[ToolResultValidation] --> T6[ToolRetry] --> T7[Executor + Token Injection]
    end
```

## 8. Multi-Tenant Data Isolation
```mermaid
flowchart TD
    Token[Bearer Token] -->|DevDirectory / IdP| Ctx[Immutable TenantContext]
    Ctx -->|DB Queries| DB[(Composite FK: tenant_id + id)]
    Ctx -->|Vector Search| VS[Per-Tenant Partition + can_read_document]
    Ctx -->|Checkpoints| CK["thread_id = tenant_id:conversation_id"]
    Ctx -->|Signed ctx_token| MCP[MCP ToolGate]
    MCP -->|Result| Val[ToolResultValidationMiddleware]
```
