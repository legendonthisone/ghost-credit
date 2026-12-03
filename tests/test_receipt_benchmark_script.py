"""Tests for the receipt benchmark script's parsing and judging (no images, no model)."""
from __future__ import annotations

import importlib.util
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "run_receipt_benchmark.py"
spec = importlib.util.spec_from_file_location("run_receipt_benchmark", SCRIPT)
bench = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bench)

README = """# Receipts
| Case | Label | Amount | Notes |
|---|---|---|---|
| 1 | FAKE - edited | N3,300,000.00 | some free text |
| 2 | Genuine | 45,000 | |
| 03 | Suspected (odd font) | | |
"""


def test_readme_table_is_read_and_free_text_is_dropped() -> None:
    labels = bench.read_labels(README)
    assert labels[1] == {"label": "FAKE", "amount_kobo": 330000000}
    assert labels[2] == {"label": "GENUINE", "amount_kobo": 4500000}
    assert labels[3] == {"label": "SUSPECTED", "amount_kobo": None}


def test_judging() -> None:
    assert bench.judge("FAKE", "SUSPICIOUS", 330000000, 330000000) is True
    assert bench.judge("FAKE", "CONFIRMED", 330000000, 330000000) is False
    assert bench.judge("SUSPECTED", "UNVERIFIED", 1, 2) is False
    assert bench.judge("GENUINE", "UNVERIFIED", None, None) is True


def test_report_has_only_numbers_labels_verdicts_and_flags() -> None:
    rows = [{"case": 1, "label": "FAKE", "verdict": "SUSPICIOUS", "flags": ["CONTAINS_LINK"],
             "read": 330000000, "expected": 330000000, "passed": True}]
    text = bench.render(rows)
    assert "| 1 | FAKE | SUSPICIOUS | CONTAINS_LINK | 3,300,000.00 | 3,300,000.00 | PASS |" in text
    assert "Passed 1 of 1" in text


def test_images_match_by_number(tmp_path) -> None:
    (tmp_path / "case_02.png").write_bytes(b"x")
    (tmp_path / "notes.txt").write_text("x")
    assert list(bench.find_images(tmp_path)) == [2]