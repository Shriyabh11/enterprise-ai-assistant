"""Offline models for tests, demos and evals. No network, no keys, fully deterministic.

* ``FakeChatModel`` behaves like a tiny rule-based agent. It looks at the *bound tool names* to
  decide whether it is playing the supervisor (has ``delegate_to``) or a specialist, picks tools
  by keyword, and writes answers from tool results. It exercises the real loop, harness,
  permissions and approval flow, but it is NOT a language model and proves nothing about
  real-model quality.
* ``ScriptedChatModel`` replays a list of messages/exceptions: for retry/fallback/limit tests.
"""

from __future__ import annotations

import json
import re
import uuid
from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import Field

KNOWLEDGE = r"polic|leave|handbook|document|reimburse|expense|internal|project|summar|salary|holiday|benefit"
RESEARCH = r"\bweb\b|online|external|regulation|news|search the web|public"
OPERATIONS = r"incident|ticket|outage|notif|email|\btask\b|to-?do|report"
ARITH = r"\d+\s*[-+*/]\s*\d+"


def _cid() -> str:
    return "call_" + uuid.uuid4().hex[:10]


def _text(m: BaseMessage) -> str:
    c = m.content
    return c if isinstance(c, str) else " ".join(p.get("text", "") for p in c if isinstance(p, dict))


def _result(msg: AIMessage) -> ChatResult:
    return ChatResult(generations=[ChatGeneration(message=msg)])


class FakeChatModel(BaseChatModel):
    tool_names: list[str] = Field(default_factory=list)

    @property
    def _llm_type(self) -> str:
        return "fake"

    def bind_tools(self, tools: Any, **kwargs: Any) -> FakeChatModel:
        names = [t["name"] if isinstance(t, dict) else getattr(t, "name", "") for t in tools]
        return self.model_copy(update={"tool_names": names})

    # ------------------------------------------------------------------------------------
    def _generate(self, messages: list[BaseMessage], stop: Any = None, run_manager: Any = None, **kw: Any) -> ChatResult:
        if "delegate_to" in self.tool_names:
            return _result(self._supervise(messages))
        return _result(self._specialist(messages))

    # -- supervisor ---------------------------------------------------------------------
    def _supervise(self, messages: list[BaseMessage]) -> AIMessage:
        last_h = max((i for i, m in enumerate(messages) if isinstance(m, HumanMessage)), default=-1)
        question = _text(messages[last_h]) if last_h >= 0 else ""
        turn = messages[last_h + 1 :]
        done = [
            c["args"].get("agent")
            for m in turn
            if isinstance(m, AIMessage)
            for c in m.tool_calls
            if c["name"] == "delegate_to"
        ]
        q = question.lower()
        if re.search(r"what do you (know|remember) about me", q):
            system = " ".join(_text(m) for m in messages if m.type == "system")
            mem = re.search(r"earlier chats .*?: (.*)", system)
            return AIMessage(content=f"From what I remember: {mem.group(1)}" if mem else "I don't have any notes about you yet.")
        wanted = []
        if re.search(KNOWLEDGE, q):
            wanted.append("knowledge")
        if re.search(RESEARCH, q):
            wanted.append("research")
        if re.search(OPERATIONS, q):
            wanted.append("operations")
        if wanted == ["operations"] or not wanted:
            pass
        if "knowledge" in wanted and "operations" in wanted and re.search(r"\b(incident|ticket|notify|notif|email)\b", q):
            wanted.remove("knowledge")  # "email the team about policy" -> an action, not retrieval
        if re.search(ARITH, q) and not wanted:
            wanted.append("research")  # the research agent owns the calculator
        for agent in wanted:
            if agent not in done:
                return AIMessage(
                    content="",
                    tool_calls=[{"name": "delegate_to", "args": {"agent": agent, "task": question}, "id": _cid()}],
                )
        results = [_text(m) for m in turn if isinstance(m, ToolMessage)]
        if results:
            return AIMessage(content="Here is what I found:\n" + "\n\n".join(results))
        return AIMessage(content=f"(fake model) You asked: {question[:200]}")

    # -- specialists --------------------------------------------------------------------
    def _specialist(self, messages: list[BaseMessage]) -> AIMessage:
        last = messages[-1]
        if isinstance(last, ToolMessage):
            return AIMessage(content=self._summarise_tool(last))
        task = next((_text(m) for m in messages if isinstance(m, HumanMessage)), "")
        call = self._pick(task)
        if call:
            return AIMessage(content="", tool_calls=[call])
        if re.search(r"\bdraft\b", task.lower()):
            return AIMessage(content=f"Draft:\nSubject: Update\n\n{task}\n\n(Draft only; nothing was sent.)")
        return AIMessage(content=f"(fake model) I have no suitable tool for: {task[:200]}")

    def _has(self, name: str) -> bool:
        return name in self.tool_names

    def _pick(self, task: str) -> dict[str, Any] | None:
        q = task.lower()

        def call(name: str, args: dict[str, Any]) -> dict[str, Any]:
            return {"name": name, "args": args, "id": _cid()}

        drafting = bool(re.search(r"\bdraft\b", q)) and not re.search(r"\bsend\b", q)
        if self._has("create_incident_ticket") and re.search(r"incident|ticket|outage", q) and not drafting:
            sev = "high" if re.search(r"outage|down|critical", q) else "medium"
            return call("create_incident_ticket", {"title": task[:80], "description": task, "severity": sev})
        if self._has("send_notification") and re.search(r"notif|email|\bsend\b", q) and not drafting:
            to = re.findall(r"[\w.+-]+@[\w-]+\.[\w.-]+", task) or ["engineering-team"]
            return call("send_notification", {"channel": "email", "recipients": to, "subject": task[:60], "body": task})
        if self._has("create_task") and re.search(r"\btask\b|to-?do", q):
            return call("create_task", {"title": task[:80], "assignee": "unassigned", "due_date": "2026-12-31"})
        if self._has("create_report") and re.search(r"create (a )?report", q):
            return call("create_report", {"title": task[:60], "body": task})
        if self._has("calculator") and re.search(ARITH, q):
            m = re.search(r"[\d.]+\s*[-+*/]\s*[\d.()+\-*/\s]+", task)
            return call("calculator", {"expression": (m.group(0) if m else "1+1").strip()})
        if self._has("web_search") and re.search(RESEARCH, q):
            return call("web_search", {"query": task[:200]})
        if self._has("search_internal_docs") and re.search(KNOWLEDGE, q):
            return call("search_internal_docs", {"query": task[:200]})
        return None

    @staticmethod
    def _summarise_tool(m: ToolMessage) -> str:
        raw = _text(m)
        if raw.startswith(("ERROR", "BLOCKED", "REJECTED", "EXPIRED")):
            return f"I could not complete that: {raw}"
        try:
            d = json.loads(raw)
        except ValueError:
            return f"Result: {raw[:500]}"
        name = m.name or ""
        if name == "search_internal_docs":
            rs = d.get("results", [])
            if not rs:
                return "No authorized documents matched that query."
            return "\n".join(f"- {r['title']} [{r['document_id']}]: {_clean(r['snippet'])}" for r in rs[:3])
        if name == "get_document":
            return f"{d.get('title')}: {_clean(d.get('text', ''))[:500]}"
        if name == "web_search":
            rs = d.get("results", [])
            return "\n".join(f"- {r['title']} ({r['url']}): {r['snippet']}" for r in rs[:3]) or "No web results."
        if name == "create_incident_ticket":
            return f"Created incident ticket {d['id']}: {d['title']} (severity {d['severity']})."
        if name == "send_notification":
            return f"Notification {d['id']} queued to {', '.join(d['recipients'])}: {d['subject']}"
        if name == "create_task":
            return f"Created task {d['id']}: {d['title']}"
        if name == "create_report":
            return f"Created report {d['document_id']}: {d['title']}"
        return f"Result: {raw[:500]}"


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("#", "")).strip()


class ScriptedChatModel(BaseChatModel):
    """Plays back ``script`` in order. Items are AIMessage or Exception (raised)."""

    script: list[Any] = Field(default_factory=list)
    calls: int = 0
    label: str = "scripted"

    @property
    def _llm_type(self) -> str:
        return self.label

    def bind_tools(self, tools: Any, **kwargs: Any) -> ScriptedChatModel:
        return self  # shared script/counters on purpose

    def _generate(self, messages: list[BaseMessage], stop: Any = None, run_manager: Any = None, **kw: Any) -> ChatResult:
        self.calls += 1
        item = self.script.pop(0) if self.script else AIMessage(content="(script exhausted)")
        if isinstance(item, Exception):
            raise item
        return _result(item)
