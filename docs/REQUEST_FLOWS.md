# Request Flows

## 1. Simple Question
```mermaid
sequenceDiagram
    User->>API: POST /v1/chat ("Hello")
    API->>ChatService: send_message(ctx, "Hello")
    ChatService->>InputGuard: check("Hello") -> ALLOW
    ChatService->>Orchestrator: ainvoke(thread_id="acme:conv_1")
    Orchestrator->>HarnessRuntime: call_model(supervisor)
    HarnessRuntime-->>Orchestrator: AIMessage("(fake model) You asked: Hello")
    Orchestrator-->>ChatService: final_answer
    ChatService->>OutputGuard: check(answer) -> ALLOW
    ChatService-->>API: ChatResponse(completed)
```

## 2. Internal Document Retrieval
```mermaid
sequenceDiagram
    User->>ChatService: "What is our annual leave policy?"
    ChatService->>Orchestrator: supervisor -> delegate_to("knowledge")
    Orchestrator->>HarnessRuntime: call_model(knowledge)
    HarnessRuntime-->>Orchestrator: search_internal_docs(query)
    Orchestrator->>HarnessRuntime: call_tool(search_internal_docs + ctx_token)
    HarnessRuntime->>DocumentsMCP: search_internal_docs
    DocumentsMCP->>AuthorizedRetriever: search(ctx, query)
    AuthorizedRetriever-->>DocumentsMCP: Acme Leave Policy (24 days)
    DocumentsMCP-->>HarnessRuntime: JSON + citations
    HarnessRuntime-->>Orchestrator: ToolResult (validated tenant_id=acme)
    Orchestrator-->>ChatService: Answer + Citations
```

## 3. External Web Research
```mermaid
sequenceDiagram
    User->>ChatService: "Latest external regulations on leave"
    ChatService->>Orchestrator: supervisor -> delegate_to("research")
    Orchestrator->>HarnessRuntime: call_tool(web_search + ctx_token)
    HarnessRuntime->>OperationsMCP: web_search
    OperationsMCP-->>HarnessRuntime: Results + URLs
    HarnessRuntime-->>Orchestrator: ToolResult
    Orchestrator-->>ChatService: Summary with URLs
```

## 4. Multi-Agent Delegation
```mermaid
sequenceDiagram
    User->>Orchestrator: "Compare internal leave policy with external regulations"
    Orchestrator->>KnowledgeAgent: delegate_to("knowledge")
    KnowledgeAgent-->>Orchestrator: "Acme: 24 days"
    Orchestrator->>ResearchAgent: delegate_to("research")
    ResearchAgent-->>Orchestrator: "External: 20 days"
    Orchestrator-->>User: Combined comparison
```

## 5. Sensitive Action Requiring Approval
```mermaid
sequenceDiagram
    User->>ChatService: "Create an incident ticket for the production outage"
    ChatService->>Orchestrator: supervisor -> operations -> create_incident_ticket
    Orchestrator->>ApprovalService: create_or_get_pending(...)
    Orchestrator->>LangGraph: interrupt({approval_id, tool_name, proposed_args})
    ChatService-->>User: status="waiting_approval", approval_id
    User->>API: POST /v1/approvals/{id}/decide {action: "approve"}
    API->>ChatService: resume_approval(...)
    ChatService->>ApprovalService: decide -> sign approval_token
    ChatService->>Orchestrator: ainvoke(Command(resume={approval_token}))
    Orchestrator->>HarnessRuntime: call_tool(create_incident_ticket + ctx_token + approval_token)
    HarnessRuntime->>OperationsMCP: create_incident_ticket
    OperationsMCP-->>ChatService: Created INC-0001
```

## 6. Rejected Action
```mermaid
sequenceDiagram
    User->>API: POST /v1/approvals/{id}/decide {action: "reject", reason: "not ready"}
    API->>ChatService: resume_approval(...)
    ChatService->>Orchestrator: ainvoke(Command(resume={action: "reject"}))
    Orchestrator->>Orchestrator: execute_tools skips tool -> ToolMessage("REJECTED: ...")
    Orchestrator-->>ChatService: Operations agent reports rejection
```

## 7. MCP Server Unavailable
```mermaid
sequenceDiagram
    App->>McpClientManager: start()
    McpClientManager->>DocumentsMCP: connect -> OK (3 tools)
    McpClientManager->>BrokenMCP: connect -> ConnectionError
    McpClientManager->>HealthTracker: set("broken", FAILED)
    Note over App: App starts normally; /health reports documents=connected, broken=failed
```
