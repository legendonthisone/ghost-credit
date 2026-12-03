"""Regression and property tests for routing, fixed replies and phishing links.

All data is synthetic and built from field values. No images and no real names.
"""
from __future__ import annotations

import re
from datetime import datetime

from hypothesis import given, settings, strategies as st

from ghost_credit.parser import RED_FLAG_CODES, ParsedAlert, parse_amount_text, parse_sms_alert
from ghost_credit.paystack import CONFIRMED as PS_CONFIRMED
from ghost_credit.paystack import NOT_FOUND as PS_NOT_FOUND
from ghost_credit.paystack import UNAVAILABLE, PaystackResult
from ghost_credit.pattern_network import Verdict
from ghost_credit.pipeline import NO_DETAILS_REPLY, run_check
from ghost_credit.routing import Hints, decide_route, parse_hints
from ghost_credit.screenshot import build_alert_from_response
from ghost_credit.verdict import (
    CHECK_REMINDER,
    CONFIRMED_REPLY,
    NOTE_COLLECT,
    NOTE_LARGE,
    NOTE_LINK,
    build_reply,
    time_note,
)

ROUTING_REAL = True  # use the real routing rules in this module

NOW = datetime(2026, 11, 28, 12, 10)
NOTE_WEEKEND = time_note(datetime(2026, 11, 21, 3, 36))
HINTS = "4321, demo shop"
DAY_TIME_WORDS = re.compile(
    r"\b(monday|tuesday|wednesday|thursday|friday|saturday|sunday|weekend|time|"
    r"hours?|minutes?|o'clock|am|pm|night|morning|today|tonight)\b",
    re.IGNORECASE,
)
NOT_CONFIRMED = PaystackResult(PS_NOT_FOUND, True, None, None, None, "no match")
NO_KEY = PaystackResult(UNAVAILABLE, False, None, None, None, "no key")


class _Reader:
    """A reader that returns a fixed screenshot answer (recorded field values)."""

    def __init__(self, fields: dict) -> None:
        self._alert = build_alert_from_response(fields, None)

    def read(self, image_bytes: bytes) -> ParsedAlert:
        return self._alert


PAYSTACK_CALLS: list[object] = []


def _must_not_call(parsed, now):  # type: ignore[no-untyped-def]
    """Record the call. The pipeline hides exceptions, so tests check this list."""
    PAYSTACK_CALLS.append(parsed)
    return NO_KEY


def _shot(fields: dict, hints: str | None = HINTS, paystack=_must_not_call):  # type: ignore[no-untyped-def]
    PAYSTACK_CALLS.clear()
    return run_check(None, None, b"img", "other", NOW, reader=_Reader(fields),
                     paystack_verify=paystack, merchant_hints=hints)


# --- Regression cases A, B, C ----------------------------------------------


def test_case_a_transfer_request_to_other_bank_is_suspicious() -> None:
    result = _shot({
        "amount": "N3,300,000.00", "status": "Transfer Request Successful",
        "beneficiary_bank": "Sterling", "beneficiary_name": "Sample Payee",
        "beneficiary_account": "0123456789",
    })
    assert result.parsed.amount_kobo == 330000000
    assert "TRANSFER_REQUEST_WORDING" in result.parsed.red_flags
    assert "BENEFICIARY_NOT_MERCHANT" in result.parsed.red_flags
    assert result.verdict.code == "SUSPICIOUS"
    assert result.reply.startswith("SUSPICIOUS")
    assert PAYSTACK_CALLS == []


def test_case_b_paystack_titan_account_not_matching_hints_is_suspicious() -> None:
    result = _shot({
        "amount": "N800,000.00", "status": "Transfer Request Successful",
        "beneficiary_bank": "Paystack-Titan", "beneficiary_name": "Another Payee",
        "beneficiary_account": "9988776655",
    })
    assert result.parsed.amount_kobo == 80000000
    assert {"TRANSFER_REQUEST_WORDING", "BENEFICIARY_NOT_MERCHANT"} <= set(result.parsed.red_flags)
    assert result.verdict.code == "SUSPICIOUS"
    assert PAYSTACK_CALLS == []


def test_case_c_clean_bank_sms_without_route_is_unverified_with_no_day_words() -> None:
    sms = ("GTBank Credit Alert: Acct 012****789 credited NGN 45,000.00 "
           "on 16-Nov-2026 10:02. Avail Bal: NGN 120,000.00")
    PAYSTACK_CALLS.clear()
    result = run_check(sms, "GTBank", None, "other", NOW, paystack_verify=_must_not_call,
                       merchant_hints=None)
    assert result.parsed.red_flags == []
    assert result.verdict.code == "UNVERIFIED"
    assert not DAY_TIME_WORDS.search(result.reply)
    assert "No red flags found in the document." in result.reply
    assert PAYSTACK_CALLS == []


def test_matching_beneficiary_asks_paystack_and_can_confirm() -> None:
    hit = PaystackResult(PS_CONFIRMED, True, "ref1", 80000000, None, "match")
    result = _shot({"amount": "N800,000.00", "beneficiary_account": "0000004321"},
                   paystack=lambda parsed, now: hit)
    assert result.verdict.code == "CONFIRMED"
    assert result.reply == CONFIRMED_REPLY


def test_name_fragment_matches_case_insensitively() -> None:
    parsed = ParsedAlert(beneficiary_name="THE DEMO  SHOP LTD")
    assert decide_route(parsed, parse_hints(HINTS)).use_paystack is True


def test_reference_without_beneficiary_asks_paystack() -> None:
    assert decide_route(ParsedAlert(claimed_reference="GC-123"), Hints()).use_paystack
    assert not decide_route(ParsedAlert(claimed_reference="abc123"), Hints()).use_paystack
    assert not decide_route(ParsedAlert(session_id="1" * 30), Hints()).use_paystack


def test_no_hints_means_no_beneficiary_flag() -> None:
    route = decide_route(ParsedAlert(beneficiary_name="Someone"), Hints())
    assert route.extra_flags == () and route.use_paystack is False


def test_image_with_no_payment_details_gets_the_fixed_sentence() -> None:
    result = _shot({})
    assert result.reply == NO_DETAILS_REPLY
    assert result.verdict.code == "UNVERIFIED"


# --- Amount text and links ---------------------------------------------------


def test_amount_texts_convert_to_the_same_kobo() -> None:
    for text in ("N3,300,000", "N3,300,000.00", "NGN3,300,000", "NGN 3,300,000.00", "\u20a63,300,000"):
        assert parse_amount_text(text) == (330000000, False)
        assert parse_sms_alert(f"Credit alert {text} Bal: N1.00", "Bank").amount_kobo == 330000000


def test_bad_amount_text_gives_none_and_odd() -> None:
    assert parse_amount_text("N3,30,000") == (None, True)
    assert build_alert_from_response({"amount": "N3,30,000"}, None).red_flags == []  # misread, not a flag


def test_link_flag_and_warning_sentence() -> None:
    for text in ("pay at http://x.example", "see www.x.example", "go bit.ly/abc", "t.co/zz"):
        assert "CONTAINS_LINK" in parse_sms_alert(text, None).red_flags
    assert "CONTAINS_LINK" not in parse_sms_alert("Credit alert from net.com bank", None).red_flags
    result = run_check("Alert N5,000.00 click http://x.example Bal: N1.00", "Bank", None,
                       "other", NOW, merchant_hints=None)
    assert NOTE_LINK in result.reply
    assert "Do not click any link in this message." in result.reply


# --- Properties --------------------------------------------------------------

codes = st.sampled_from(["NOT_FOUND", "SUSPICIOUS", "UNVERIFIED"])
flag_sets = st.lists(st.sampled_from(RED_FLAG_CODES), unique=True, max_size=9)
safe_notes = st.lists(st.sampled_from([NOTE_LARGE, NOTE_COLLECT, NOTE_LINK]), unique=True, max_size=3)


@settings(max_examples=100)
@given(code=codes, flags=flag_sets, notes=safe_notes)
def test_reply_has_no_day_or_time_words_without_the_weekend_note(code, flags, notes) -> None:
    verdict = Verdict(code=code, paystack_checked=False, reasons=["x"])
    reply = build_reply(verdict, ParsedAlert(red_flags=flags), None, notes)
    assert not DAY_TIME_WORDS.search(reply)
    assert reply.endswith(CHECK_REMINDER)


@settings(max_examples=50)
@given(flags=flag_sets)
def test_weekend_note_is_the_only_place_a_day_may_appear(flags) -> None:
    verdict = Verdict(code="SUSPICIOUS", paystack_checked=False, reasons=["x"])
    reply = build_reply(verdict, ParsedAlert(red_flags=flags), None, [NOTE_WEEKEND])
    assert NOTE_WEEKEND in reply


paystack_misses = st.sampled_from([NOT_CONFIRMED, NO_KEY])
amount_texts = st.one_of(st.none(), st.sampled_from(["N5,000.00", "N3,300,000", "x", "N1,2"]))
statuses = st.sampled_from([None, "Successful", "Transfer Request Successful"])
hint_texts = st.sampled_from([None, "", HINTS, "9999"])
benefs = st.one_of(st.none(), st.just("0000004321"), st.just("0000001111"))
refs = st.one_of(st.none(), st.just("REF12345"))


@settings(max_examples=150, deadline=None)
@given(amount=amount_texts, status=statuses, hints=hint_texts, acct=benefs, ref=refs,
       miss=paystack_misses, edit=st.booleans())
def test_screenshot_without_a_paystack_match_is_never_alive(amount, status, hints, acct, ref, miss, edit) -> None:
    fields = {"amount": amount, "status": status, "beneficiary_account": acct,
              "reference": None, "claimed_reference": ref, "edit_signs": edit,
              "claimed_bank": "Demo Bank"}
    result = _shot(fields, hints=hints, paystack=lambda parsed, now: miss)
    assert result.verdict.code != "CONFIRMED"
    assert result.reply != CONFIRMED_REPLY
    assert not result.reply.startswith("ALIVE")


@settings(max_examples=100, deadline=None)
@given(flags=flag_sets, miss=paystack_misses)
def test_fake_style_alert_without_a_paystack_match_is_never_alive(flags, miss) -> None:
    class _Flagged:
        def read(self, image_bytes):  # type: ignore[no-untyped-def]
            return ParsedAlert(amount_kobo=500000, claimed_reference="REF1", red_flags=list(flags))

    result = run_check(None, None, b"img", "other", NOW, reader=_Flagged(),
                       paystack_verify=lambda parsed, now: miss, merchant_hints=None)
    assert result.verdict.code in ("NOT_FOUND", "SUSPICIOUS", "UNVERIFIED")

# --- Paystack-shaped references ---------------------------------------------

from ghost_credit.pipeline import InMemoryUsedReferences  # noqa: E402
from ghost_credit.routing import is_paystack_shaped, parse_prefixes  # noqa: E402

BANK_SMS = (
    "GTBank Credit Alert: Acct 012****789 credited NGN 45,000.00 "
    "on 16-Nov-2026 10:02. Ref: 20261116ABCD1234. Avail Bal: NGN 120,000.00"
)
MISS = PaystackResult(PS_NOT_FOUND, True, None, None, None, "Paystack has no matching payment")


def test_prefix_defaults_and_matching() -> None:
    assert parse_prefixes(None) == ("gc-",)
    assert parse_prefixes(" , ") == ("gc-",)
    assert parse_prefixes("PS_, gc-") == ("ps_", "gc-")
    assert is_paystack_shaped("gc-1001", ("gc-",))
    assert not is_paystack_shaped("1" * 30, ("gc-",))
    assert not is_paystack_shaped(None, ("gc-",))


def test_a_bank_sms_with_bank_reference_is_unverified_and_paystack_is_not_called() -> None:
    PAYSTACK_CALLS.clear()
    result = run_check(BANK_SMS, "GTBank", None, "other", NOW,
                       paystack_verify=_must_not_call, merchant_hints=None, ref_prefixes=None)
    assert result.parsed.claimed_reference == "20261116ABCD1234"
    assert result.parsed.red_flags == []
    assert result.verdict.code == "UNVERIFIED"
    assert PAYSTACK_CALLS == []


def test_b_paystack_shaped_reference_that_is_not_found_gives_ghost() -> None:
    sms = BANK_SMS.replace("20261116ABCD1234", "GC-5001")
    result = run_check(sms, "GTBank", None, "other", NOW,
                       paystack_verify=lambda parsed, now: MISS, merchant_hints=None)
    assert result.verdict.code == "NOT_FOUND"
    assert result.reply.startswith("GHOST")


def test_ledger_alone_gives_ghost_even_for_a_bank_reference() -> None:
    ledger = InMemoryUsedReferences()
    ledger.mark_used("20261116ABCD1234")
    result = run_check(BANK_SMS, "GTBank", None, "other", NOW, paystack_verify=_must_not_call,
                       used_references=ledger, merchant_hints=None)
    assert result.verdict.code == "NOT_FOUND"
    assert result.reply.startswith("GHOST")


def test_matching_beneficiary_with_bank_reference_hides_the_reference_and_never_ghosts() -> None:
    seen: list[object] = []

    def paystack(parsed, now):  # type: ignore[no-untyped-def]
        seen.append(parsed.claimed_reference)
        return MISS

    result = _shot({"amount": "N800,000.00", "beneficiary_account": "0000004321",
                    "claimed_reference": "20261116ABCD1234"}, paystack=paystack)
    assert seen == [None]
    assert result.verdict.code in ("SUSPICIOUS", "UNVERIFIED")


ref_texts = st.one_of(
    st.text(max_size=30).filter(lambda s: not s.strip().lower().startswith("gc-")),
    st.from_regex(r"[0-9]{30}", fullmatch=True),
    st.sampled_from(["20261116ABCD1234", "NIP|1234", "abc"]),
)


@settings(max_examples=150, deadline=None)
@given(ref=ref_texts, flags=flag_sets, miss=paystack_misses, used=st.booleans(),
       hints=hint_texts, acct=benefs)
def test_c_non_paystack_reference_never_ghosts_unless_the_ledger_matched(
    ref, flags, miss, used, hints, acct
) -> None:
    class _Flagged:
        def read(self, image_bytes):  # type: ignore[no-untyped-def]
            return ParsedAlert(amount_kobo=500000, claimed_reference=ref,
                               beneficiary_account_last4=(acct or "")[-4:] or None,
                               red_flags=list(flags))

    ledger = InMemoryUsedReferences()
    if used and ref.strip():
        ledger.mark_used(ref)
    sent: list[object] = []

    def paystack(parsed, now):  # type: ignore[no-untyped-def]
        sent.append(parsed.claimed_reference)
        return miss

    result = run_check(None, None, b"img", "other", NOW, reader=_Flagged(),
                       paystack_verify=paystack, used_references=ledger,
                       merchant_hints=hints, ref_prefixes=None)
    assert ref not in [r for r in sent if r is not None] or not ref.strip()
    if result.verdict.code == "NOT_FOUND":
        assert used and ref.strip()

def test_paystack_page_references_are_shaped_and_others_are_not() -> None:
    from ghost_credit.routing import compile_pattern

    pattern = compile_pattern(None)
    prefixes = parse_prefixes(None)
    for good in ("T829947092094373", "T000000000000001", "GC-1001"):
        assert is_paystack_shaped(good, prefixes, pattern)
    for bad in ("TRF|2MPTfglcm|2118336160928350208", "1" * 30,
                "NXG000014261024230546213043779634", "t829947092094373", "T12345"):
        assert not is_paystack_shaped(bad, prefixes, pattern)
    assert compile_pattern("(").pattern == compile_pattern(None).pattern

# --- A model misread of the amount is not a red flag -------------------------


def test_screenshot_amount_that_cannot_be_parsed_gives_no_amount_and_no_flag() -> None:
    alert = build_alert_from_response({"amount": "N3,300.000", "bank": "Sample Bank"}, None)
    assert alert.amount_kobo is None
    assert "AMOUNT_FORMAT_ODD" not in alert.red_flags


def test_the_same_odd_amount_in_an_sms_still_flags() -> None:
    sms = parse_sms_alert("Credit alert N3,300.000 Avail Bal: N1.00", "Bank")
    assert sms.amount_kobo is None
    assert "AMOUNT_FORMAT_ODD" in sms.red_flags