"""Regression tests: the time note, blurry WhatsApp images and the vision log line."""
from __future__ import annotations

import json
import logging
from datetime import datetime

import pytest

from ghost_credit.parser import ParsedAlert
from ghost_credit.paystack import UNAVAILABLE, PaystackResult
from ghost_credit.screenshot import VisionScreenshotReader, vision_log_line
from ghost_credit.verdict import risk_notes
from test_whatsapp_image_examples import _go, _reply, _routes
from vision_fakes import FakeBedrock, png_payload
from whatsapp_fakes import RecordingGet, image_message

ROUTING_REAL = True
NOTE = "Receipt time: Sat 24 Oct, 3:36 AM. Outside normal banking hours, so confirm in your own bank app first."


def test_tuesday_1703_receipt_gives_no_time_note() -> None:
    assert risk_notes(ParsedAlert(alert_time=datetime(2026, 11, 24, 17, 3))) == []


def test_saturday_0336_receipt_gives_the_exact_note() -> None:
    assert risk_notes(ParsedAlert(alert_time=datetime(2026, 10, 24, 3, 36))) == [NOTE]


def test_receipt_with_no_time_gives_no_note() -> None:
    assert risk_notes(ParsedAlert(alert_time=None)) == []


def test_sms_without_a_time_never_gets_the_check_time_filled_in() -> None:
    from ghost_credit.parser import parse_sms_alert
    from ghost_credit.pipeline import run_check

    text = "Credit Alert: Acct 012****789 credited NGN 45,000.00 on 21-Nov-2026. Avail Bal: NGN 1.00"
    assert parse_sms_alert(text, "Bank").alert_time is None
    saturday_night = datetime(2026, 11, 21, 3, 36)  # the check time is out of hours
    result = run_check(text, "Bank", None, "other", saturday_night)
    assert result.parsed.alert_time is None
    assert not any(n.startswith("Receipt time") for n in result.risk_notes)


def test_blurry_image_with_flags_but_no_amount_gets_a_verdict_not_the_sms_ask() -> None:
    reply_json = json.dumps({"bank": "Sample Bank", "amount": None,
                             "status": "Transfer Request Successful"})
    unavailable = PaystackResult(UNAVAILABLE, False, None, None, None, "no key")
    _, send = _go(
        image_message(),
        get=RecordingGet(_routes(png_payload(), "image/png")),
        reader=VisionScreenshotReader(FakeBedrock(reply_json)),
        paystack_verify=lambda parsed, now: unavailable,
    )
    reply = _reply(send)
    assert reply.startswith("SUSPICIOUS")
    assert "transfer was requested" in reply


def test_image_with_no_payment_details_still_asks_for_the_sms() -> None:
    from ghost_credit.whatsapp import ASK_FOR_SMS_REPLY

    _, send = _go(
        image_message(),
        get=RecordingGet(_routes(png_payload(), "image/png")),
        reader=VisionScreenshotReader(FakeBedrock(json.dumps({"amount": None}))),
    )
    assert _reply(send) == ASK_FOR_SMS_REPLY


def test_vision_log_line_has_names_and_weekday_only() -> None:
    data = {"amount": "N5,000.00", "status": "Secret status", "date_time": "2026-11-24T17:03:00",
            "beneficiary_name": "  ", "remark": None}
    line = vision_log_line(data)
    assert line.startswith("vision_fields found=amount,date_time,status ")
    assert "beneficiary_name" in line.split("empty=")[1]
    assert line.endswith("weekday=Tue")
    assert "5,000" not in line and "Secret" not in line and "2026" not in line


def test_vision_read_logs_one_safe_line(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO)
    reply = json.dumps({"amount": "N5,000.00", "status": "Secret status"})
    VisionScreenshotReader(FakeBedrock(reply)).read(png_payload())
    lines = [r.getMessage() for r in caplog.records if r.getMessage().startswith("vision_fields")]
    assert len(lines) == 1 and "weekday=none" in lines[0]
    assert "Secret" not in caplog.text and "5,000" not in caplog.text