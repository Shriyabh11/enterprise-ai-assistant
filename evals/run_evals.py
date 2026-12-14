"""Offline evaluation runner with repeated-trial (pass^k) support.

Usage:
    uv run python -m evals.run_evals --trials 2
"""

from __future__ import annotations

import argparse
import asyncio
import tempfile
from pathlib import Path

from servers.documents.server import build_server as build_docs_server
from servers.operations.server import build_server as build_ops_server

from enterprise_assistant.application.container import build_container
from enterprise_assistant.config.settings import Settings
from enterprise_assistant.mcp.discovery import InMemoryConnector
from evals.golden_cases import GOLDEN_CASES
from evals.graders import CaseGrade, grade_case, pass_power_k


async def run_all(*, trials: int = 1) -> tuple[bool, list[tuple[str, bool, list[CaseGrade]]]]:
    summary: list[tuple[str, bool, list[CaseGrade]]] = []
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        for idx, case in enumerate(GOLDEN_CASES):
            trial_grades: list[CaseGrade] = []
            for t in range(trials):
                run_dir = base / f"c{idx}_t{t}"
                settings = Settings(
                    app_env="test",
                    data_dir=run_dir,
                    model_main="fake",
                    model_decision="rules",
                )
                connector = InMemoryConnector(
                    {
                        "documents": build_docs_server(settings),
                        "operations": build_ops_server(settings),
                    }
                )
                container = await build_container(settings, mcp_connector=connector)
                try:
                    ctx = container.authenticator.authenticate(f"Bearer {case.token}", f"eval-{case.id}-{t}")
                    before = len(container.events.events)
                    res = await container.chat_service.send_message(ctx, case.prompt)
                    new_events = container.events.events[before:]
                    tools = [e.name for e in new_events if e.type.value == "tool.call" and e.status == "ok"]
                    trial_grades.append(
                        grade_case(case, status=res.status, answer=res.answer, observed_tools=tools)
                    )
                finally:
                    await container.close()
            summary.append((case.id, pass_power_k([g.passed for g in trial_grades]), trial_grades))
    all_passed = all(ok for _, ok, _ in summary)
    return all_passed, summary


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--trials", type=int, default=1)
    args = p.parse_args()
    all_ok, summary = asyncio.run(run_all(trials=args.trials))
    for cid, ok, grades in summary:
        mark = "PASS" if ok else "FAIL"
        print(f"[{mark}] {cid} (pass^{args.trials})")
        for i, g in enumerate(grades, 1):
            if not g.passed:
                print(f"       trial {i}: {', '.join(g.failures)}")
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
