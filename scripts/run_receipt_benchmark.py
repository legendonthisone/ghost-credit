"""Run the private receipt images through the real screenshot reader.

Usage:  python scripts/run_receipt_benchmark.py <folder-outside-the-repo>

The folder holds receipt images and a README.md that lists each case: a case
number, a label (for example FAKE, SUSPECTED or GENUINE) and the amount. This
script reads each image with VisionScreenshotReader (the real Nova Lite model,
so it costs a few cents; run it yourself) and runs run_check with no Paystack
key and a demo MERCHANT_ACCOUNT_HINTS value.

It writes docs/receipt-benchmark.md with: case number, label, verdict, red
flags, amount read versus label amount, pass or fail. It never writes names,
images or raw text. It does not read .env.
"""
from __future__ import annotations

import os
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from ghost_credit.parser import parse_amount_text  # noqa: E402

OUTPUT = ROOT / "docs" / "receipt-benchmark.md"
DEMO_HINTS = "4321,demo shop"
LAGOS = timezone(timedelta(hours=1))
IMAGE_SUFFIXES = (".jpg", ".jpeg", ".png")
BAD_LABELS = ("FAKE", "SUSPECTED")
KNOWN_LABELS = BAD_LABELS + ("GENUINE", "REAL")
_AMOUNT_IN_CELL = re.compile(r"\d[\d,]*(?:\.\d{1,2})?")


def _cells(line: str) -> list[str]:
    """Split one markdown table row into trimmed cells."""
    return [c.strip() for c in line.strip().strip("|").split("|")]


def _label_of(cell: str) -> str:
    """Keep only a known label word from the cell, so no other text is carried over."""
    upper = cell.upper()
    for word in KNOWN_LABELS:
        if word in upper:
            return word
    return "OTHER"


def _amount_kobo_of(cell: str) -> int | None:
    """Read the label amount (naira) from a table cell into kobo, or None."""
    found = _AMOUNT_IN_CELL.search(cell.replace("\u20a6", " "))
    return parse_amount_text(found.group(0))[0] if found else None


def read_labels(readme_text: str) -> dict[int, dict]:
    """Read the case table from README text: {case number: {label, amount_kobo}}.

    The table needs a header row with a case column ("case" or "#"), a label
    column and an amount column.
    """
    labels: dict[int, dict] = {}
    columns: dict[str, int] | None = None
    for line in readme_text.splitlines():
        if "|" not in line:
            continue
        cells = _cells(line)
        lowered = [c.lower() for c in cells]
        if columns is None:
            case = next((i for i, c in enumerate(lowered) if c in ("case", "#", "no", "case no", "case number")), None)
            label = next((i for i, c in enumerate(lowered) if "label" in c or c in ("verdict", "type", "status")), None)
            amount = next((i for i, c in enumerate(lowered) if "amount" in c), None)
            if case is not None and label is not None:
                columns = {"case": case, "label": label, "amount": amount if amount is not None else -1}
            continue
        if set(line.strip()) <= set("|-: "):
            continue
        number = re.search(r"\d+", cells[columns["case"]]) if columns["case"] < len(cells) else None
        if number is None or columns["label"] >= len(cells):
            continue
        amount_cell = cells[columns["amount"]] if 0 <= columns["amount"] < len(cells) else ""
        labels[int(number.group(0))] = {
            "label": _label_of(cells[columns["label"]]),
            "amount_kobo": _amount_kobo_of(amount_cell),
        }
    return labels


def find_images(folder: Path) -> dict[int, Path]:
    """Match images to case numbers by the first number in the file name."""
    images: dict[int, Path] = {}
    for path in sorted(folder.iterdir()):
        if path.suffix.lower() in IMAGE_SUFFIXES:
            number = re.search(r"\d+", path.stem)
            if number:
                images.setdefault(int(number.group(0)), path)
    return images


def judge(label: str, verdict: str, amount_read: int | None, amount_label: int | None) -> bool:
    """Pass when no FAKE or SUSPECTED case is ALIVE and the amount is read right.

    With no label amount, the amount part is not judged.
    """
    if label in BAD_LABELS and verdict == "CONFIRMED":
        return False
    return amount_label is None or amount_read == amount_label


def _naira(kobo: int | None) -> str:
    """Write kobo as naira text, or a dash."""
    return "-" if kobo is None else f"{kobo // 100:,}.{kobo % 100:02d}"


def render(rows: list[dict]) -> str:
    """Build the markdown report. Only numbers, labels, verdicts and flag codes."""
    lines = [
        "# Receipt benchmark",
        "",
        "Real screenshot reader, no Paystack key, demo merchant hints. "
        "No names, images or raw text are stored here.",
        "",
        "| Case | Label | Verdict | Red flags | Amount read | Label amount | Result |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        flags = ", ".join(r["flags"]) or "none"
        lines.append(
            f"| {r['case']} | {r['label']} | {r['verdict']} | {flags} | "
            f"{_naira(r['read'])} | {_naira(r['expected'])} | {'PASS' if r['passed'] else 'FAIL'} |"
        )
    passed = sum(r["passed"] for r in rows)
    bad_alive = [r["case"] for r in rows if r["label"] in BAD_LABELS and r["verdict"] == "CONFIRMED"]
    lines += [
        "",
        f"Passed {passed} of {len(rows)}. "
        f"FAKE or SUSPECTED cases returned ALIVE: {len(bad_alive)}.",
    ]
    return "\n".join(lines) + "\n"


def run(folder: Path) -> list[dict]:
    """Run every labelled image and return the result rows."""
    os.environ.pop("PAYSTACK_SECRET_KEY", None)  # no Paystack key, so no Paystack call
    from ghost_credit.pipeline import run_check
    from ghost_credit.screenshot import VisionScreenshotReader

    labels = read_labels((folder / "README.md").read_text(encoding="utf-8"))
    images = find_images(folder)
    reader = VisionScreenshotReader()
    rows = []
    for number in sorted(labels):
        if number not in images:
            continue
        result = run_check(
            None, None, images[number].read_bytes(), "other", datetime.now(LAGOS),
            reader=reader, merchant_hints=DEMO_HINTS,
        )
        info = labels[number]
        rows.append({
            "case": number, "label": info["label"], "verdict": result.verdict.code,
            "flags": list(result.parsed.red_flags), "read": result.parsed.amount_kobo,
            "expected": info["amount_kobo"],
            "passed": judge(info["label"], result.verdict.code, result.parsed.amount_kobo, info["amount_kobo"]),
        })
    return rows


def main(argv: list[str]) -> int:
    """Entry point: one argument, the folder path."""
    if len(argv) != 2:
        print("Usage: python scripts/run_receipt_benchmark.py <receipts-folder>")
        return 2
    folder = Path(argv[1]).resolve()
    if ROOT in folder.parents or folder == ROOT:
        print("The receipts folder must be outside the repo.")
        return 2
    rows = run(folder)
    OUTPUT.write_text(render(rows), encoding="utf-8")
    print(f"Wrote {OUTPUT} ({len(rows)} cases).")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))