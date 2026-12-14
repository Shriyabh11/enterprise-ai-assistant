"""Integration tests: API endpoints, LangGraph execution, approvals, checkpoints, memory."""

from __future__ import annotations

from pathlib import Path

from httpx import AsyncClient
from servers.documents.server import build_server as build_docs_server
from servers.operations.server import build_server as build_ops_server

from enterprise_assistant.application.container import build_container
from enterprise_assistant.config.settings import Settings
from enterprise_assistant.mcp.discovery import InMemoryConnector

BOB = {"Authorization": "Bearer dev-bob"}
GINA = {"Authorization": "Bearer dev-gina"}


async def test_health_and_validation(client: AsyncClient) -> None:
    r = await client.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert len(body["mcp_servers"]) == 2
    assert all(s["state"] == "connected" for s in body["mcp_servers"])

    bad = await client.post("/v1/chat", headers=BOB, json={"message": ""})
    assert bad.status_code == 422

    unauth = await client.post("/v1/chat", json={"message": "hi"})
    assert unauth.status_code == 401


async def test_chat_knowledge_and_tool_invocation(client: AsyncClient) -> None:
    r = await client.post(
        "/v1/chat",
        headers=BOB,
        json={"message": "What is our company's annual leave policy?"},
    )
    assert r.status_code == 200
    data = r.json()
    assert data["status"] == "completed"
    assert "24 days" in data["answer"]
    assert any(c["document_id"] == "acme-leave-policy" for c in data["citations"])


async def test_approval_pause_resume_and_reject(client: AsyncClient) -> None:
    # 1. Pause for approval
    r1 = await client.post(
        "/v1/chat",
        headers=BOB,
        json={"message": "Create an incident ticket for the production outage."},
    )
    assert r1.status_code == 200
    d1 = r1.json()
    assert d1["status"] == "waiting_approval"
    apr_id = d1["pending_approval"]["approval_id"]

    # 2. Approve and resume
    r2 = await client.post(
        f"/v1/approvals/{apr_id}/decide",
        headers=BOB,
        json={"action": "approve"},
    )
    assert r2.status_code == 200
    d2 = r2.json()
    assert d2["status"] == "completed"
    assert "INC-" in d2["answer"]

    # 3. Rejection flow
    r3 = await client.post(
        "/v1/chat",
        headers=BOB,
        json={"message": "Send a notification to engineering@acme.example about deploy."},
    )
    apr2 = r3.json()["pending_approval"]["approval_id"]
    r4 = await client.post(
        f"/v1/approvals/{apr2}/decide",
        headers=BOB,
        json={"action": "reject", "reason": "not ready"},
    )
    assert r4.status_code == 200
    assert "rejected" in r4.json()["answer"].lower()


async def test_checkpoint_persistence_across_restart(tmp_path: Path) -> None:
    settings = Settings(app_env="test", log_json=False, data_dir=tmp_path / "persist")

    def make_conn() -> InMemoryConnector:
        return InMemoryConnector(
            {"documents": build_docs_server(settings), "operations": build_ops_server(settings)}
        )

    c1 = await build_container(settings, mcp_connector=make_conn())
    bob = c1.authenticator.authenticate("Bearer dev-bob", "r1")
    res1 = await c1.chat_service.send_message(bob, "Create an incident ticket for the production outage.")
    assert res1.status == "waiting_approval"
    apr_id = res1.pending_approval.approval_id  # type: ignore[union-attr]
    await c1.close()

    # Reopen container against the same SQLite database + checkpoint file
    c2 = await build_container(settings, mcp_connector=make_conn())
    try:
        bob2 = c2.authenticator.authenticate("Bearer dev-bob", "r2")
        from enterprise_assistant.approvals.models import ApprovalAction

        res2 = await c2.chat_service.resume_approval(bob2, apr_id, ApprovalAction.APPROVE)
        assert res2.status == "completed"
        assert "INC-" in res2.answer
    finally:
        await c2.close()


async def test_memory_persistence_and_isolation(client: AsyncClient) -> None:
    r = await client.post("/v1/memory", headers=BOB, json={"content": "I am on the Platform team."})
    assert r.status_code == 201
    mem_id = r.json()["id"]

    # Gina (Globex) cannot see Bob's memory
    g_list = await client.get("/v1/memory", headers=GINA)
    assert g_list.status_code == 200
    assert g_list.json() == []

    # Bob recalls it in chat
    chat_r = await client.post("/v1/chat", headers=BOB, json={"message": "What do you know about me?"})
    assert "Platform team" in chat_r.json()["answer"]

    # Gina cannot delete Bob's memory
    del_g = await client.delete(f"/v1/memory/{mem_id}", headers=GINA)
    assert del_g.status_code == 404
