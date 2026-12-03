"""The 40 synthetic benchmark cases give their labelled verdicts, offline."""
from __future__ import annotations

from benchmark_runner import load_cases, run_all

ROUTING_REAL = True  # use the real routing rules


def test_there_are_forty_cases_in_six_groups() -> None:
    cases = load_cases()
    assert len(cases) == 40
    assert {c["category"] for c in cases} == {
        "real", "fake", "reused", "edited wording", "transfer request", "phishing link",
    }


def test_every_case_gets_its_labelled_verdict() -> None:
    bad = [row for row in run_all() if not row["passed"]]
    assert bad == [], bad