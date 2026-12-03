"""Session ID fallback: the NXG reference can stand in for a misread session ID.

All IDs are made up.
"""
from __future__ import annotations

from datetime import datetime

from hypothesis import given, settings, strategies as st

from ghost_credit.pipeline import run_check
from ghost_credit.session_id import (
    choose_session_id,
    session_id_date_mismatch,
    session_id_flag,
)

OLD_ID = "090267" + "251015093000" + "123456789012"  # dated 15 Oct 2025
GOOD_ID = "090267" + "260616170305" + "123456789012"  # 16 Jun 2026 17:03:05
PRINTED = "16-Jun-2026 17:03:09"


def _sms(session: str, reference: str | None) -> str:
    ref = f" Ref: {reference}." if reference else ""
    return (f"Credit Alert: Acct 012****789 credited NGN 45,000.00 on {PRINTED}. "
            f"Session ID: {session}.{ref} Avail Bal: NGN 120,000.00")


def _flags(session: str, reference: str | None) -> list[str]:
    result = run_check(_sms(session, reference), "Bank", None, "other", datetime(2026, 6, 16, 17, 5))
    return result.parsed.red_flags


def test_a_short_session_id_falls_back_to_the_nxg_digits() -> None:
    assert "SESSION_ID_DATE_MISMATCH" in _flags(OLD_ID[:29], "NXG" + OLD_ID)


def test_b_clean_session_id_is_used_as_is() -> None:
    assert choose_session_id(GOOD_ID, None) == GOOD_ID
    assert "SESSION_ID_DATE_MISMATCH" not in _flags(GOOD_ID, None)
    assert "SESSION_ID_DATE_MISMATCH" in _flags(OLD_ID, None)


def test_c_other_references_change_nothing() -> None:
    for ref in ("NXG" + OLD_ID[:29], "NXG" + OLD_ID + "1", "ABC" + OLD_ID, "nxg" + OLD_ID, "GC-1001"):
        assert choose_session_id(OLD_ID[:29], ref) == OLD_ID[:29]
        assert "SESSION_ID_DATE_MISMATCH" not in _flags(OLD_ID[:29], ref)
    assert choose_session_id(GOOD_ID, "ABC" + OLD_ID) == GOOD_ID


BAD_MONTH_1 = "090267" + "261399170305" + "123456789012"  # month 13
BAD_MONTH_2 = "090267" + "261899170305" + "999999999999"  # month 18


def test_d_two_different_ids_that_are_both_impossible_flag() -> None:
    assert "SESSION_ID_DATE_MISMATCH" in _flags(BAD_MONTH_1, "NXG" + BAD_MONTH_2)


def test_d2_two_different_ids_where_one_matches_do_not_flag() -> None:
    other = "090267" + "260616170310" + "999999999999"  # 5 seconds from printed
    assert "SESSION_ID_DATE_MISMATCH" not in _flags(OLD_ID, "NXG" + other)
    assert "SESSION_ID_DATE_MISMATCH" not in _flags(other, "NXG" + OLD_ID)
    assert choose_session_id(GOOD_ID, "NXG" + GOOD_ID) == GOOD_ID


digits30 = st.from_regex(r"[0-9]{30}", fullmatch=True)


moments = st.datetimes(min_value=datetime(2020, 1, 1), max_value=datetime(2090, 1, 1)).map(
    lambda m: m.replace(microsecond=0)
)
stamps = st.one_of(
    digits30,
    moments.map(lambda m: "090267" + m.strftime("%y%m%d%H%M%S") + "123456789012"),
)


@settings(max_examples=300)
@given(session=stamps, ref=stamps, printed=moments)
def test_when_ids_differ_the_rule_flags_only_if_both_would_flag(session, ref, printed) -> None:
    if session == ref:
        return
    expected = session_id_date_mismatch(session, printed) and session_id_date_mismatch(ref, printed)
    assert session_id_flag(session, "NXG" + ref, printed) is expected


@settings(max_examples=200)
@given(session=st.text(max_size=40), ref=st.one_of(st.none(), st.text(max_size=45)))
def test_choose_never_raises_and_never_invents_digits(session, ref) -> None:
    chosen = choose_session_id(session, ref)
    assert chosen is None or chosen == session or ("NXG" + chosen == ref)