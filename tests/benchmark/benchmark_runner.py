"""Offline benchmark runner: 40 synthetic alerts with recorded Paystack answers.

The cases were written by us, so this tests rule consistency, not real-world
accuracy. No network, no AI, no real names or numbers.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parents[1] / "src"))

from ghost_credit.paystack import CONFIRMED, NOT_FOUND, UNAVAILABLE, PaystackResult  # noqa: E402
from ghost_credit.pipeline import InMemoryUsedReferences, run_check  # noqa: E402
from ghost_credit.verdict import OWNER_LABELS  # noqa: E402

NOW = datetime(2026, 11, 16, 10, 5)


def load_cases() -> list[dict]:
    """Read the labelled cases."""
    return json.loads((HERE / "cases.json").read_text(encoding="utf-8"))


def _recorded_paystack(case: dict):  # type: ignore[no-untyped-def]
    """Return a function that gives the recorded Paystack answer for the case."""
    if case["paystack"] == "match":
        answer = PaystackResult(CONFIRMED, True, None, case["amount_kobo"], None, "recorded match")
    elif case["paystack"] == "miss":
        answer = PaystackResult(NOT_FOUND, True, None, None, None, "recorded miss")
    else:
        answer = PaystackResult(UNAVAILABLE, False, None, None, None, "recorded: no check")
    return lambda parsed, now: answer


def run_case(case: dict) -> dict:
    """Run one case offline and return its row."""
    ledger = InMemoryUsedReferences()
    if case["prior_used_reference"]:
        ledger.mark_used(case["prior_used_reference"])
    result = run_check(
        case["text"], case["sender"], None, "other", NOW,
        paystack_verify=_recorded_paystack(case), used_references=ledger,
        merchant_hints="", ref_prefixes=None,
    )
    code = result.verdict.code
    flags_ok = all(f in result.parsed.red_flags for f in case["expect_flags"])
    return {
        "id": case["id"], "category": case["category"], "expected": case["expect_verdict"],
        "got": code, "owner_label": OWNER_LABELS[code],
        "flags": list(result.parsed.red_flags), "passed": code == case["expect_verdict"] and flags_ok,
    }


def run_all() -> list[dict]:
    """Run every case."""
    return [run_case(case) for case in load_cases()]


def markdown_table(rows: list[dict]) -> str:
    """Summarise results per category as a markdown table."""
    cats = list(dict.fromkeys(row["category"] for row in rows))
    lines = ["| Category | Cases | Passed | Verdict given |", "|---|---|---|---|"]
    for cat in cats:
        part = [r for r in rows if r["category"] == cat]
        shown = ", ".join(sorted({r["owner_label"] for r in part}))
        lines.append(f"| {cat} | {len(part)} | {sum(r['passed'] for r in part)} | {shown} |")
    lines.append(f"| **Total** | {len(rows)} | {sum(r['passed'] for r in rows)} | |")
    return "\n".join(lines)


if __name__ == "__main__":
    print(markdown_table(run_all()))