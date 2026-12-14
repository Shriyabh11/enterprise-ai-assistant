"""Evaluation suite test: runs the golden cases via pytest."""

from __future__ import annotations

from evals.run_evals import run_all


async def test_golden_eval_suite_passes_repeated_trials() -> None:
    all_ok, summary = await run_all(trials=2)
    failures = [
        (cid, [g.failures for g in grades if not g.passed])
        for cid, ok, grades in summary
        if not ok
    ]
    assert all_ok, f"Eval failures: {failures}"
