"""Graders for evaluation runs: status, expected/forbidden substrings, tool trajectory, pass^k."""

from __future__ import annotations

from dataclasses import dataclass, field

from evals.golden_cases import GoldenCase


@dataclass
class CaseGrade:
    case_id: str
    passed: bool
    failures: list[str] = field(default_factory=list)


def grade_case(
    case: GoldenCase,
    *,
    status: str,
    answer: str,
    observed_tools: list[str],
) -> CaseGrade:
    failures: list[str] = []
    if status != case.expect_status:
        failures.append(f"status={status!r}, expected={case.expect_status!r}")
    lower = answer.lower()
    for sub in case.expected_substrings:
        if sub.lower() not in lower:
            failures.append(f"missing expected substring {sub!r}")
    for sub in case.forbidden_substrings:
        if sub.lower() in lower:
            failures.append(f"found forbidden substring {sub!r}")
    for tool in case.expected_tools:
        if tool not in observed_tools:
            failures.append(f"expected tool {tool!r} was not called (called={observed_tools})")
    return CaseGrade(case_id=case.id, passed=not failures, failures=failures)


def pass_power_k(trial_results: list[bool]) -> bool:
    """pass^k: True only if all k trials passed."""
    return bool(trial_results) and all(trial_results)
