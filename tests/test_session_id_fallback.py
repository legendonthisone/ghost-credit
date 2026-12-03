"""Session ID fallback: the NXG reference can stand in for a misread session ID.

All IDs are made up.
"""
from __future__ import annotations

from datetime import datetime

from hypothesis import given, settings, strategies as st

from ghost_credit.pipeline import run_check
from ghost_credit.session_id import choose_session_id, session_id_date_mismatch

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


def test_d_two_different_30_digit_ids_skip_the_rule() -> None:
    other = "090267" + "260616170310" + "999999999999"
    assert choose_session_id(OLD_ID, "NXG" + other) is None
    assert "SESSION_ID_DATE_MISMATCH" not in _flags(OLD_ID, "NXG" + other)
    assert choose_session_id(GOOD_ID, "NXG" + GOOD_ID) == GOOD_ID


digits30 = st.from_regex(r"[0-9]{30}", fullmatch=True)


@settings(max_examples=200)
@given(session=digits30, ref=digits30)
def test_disagreeing_30_digit_ids_never_flag(session, ref) -> None:
    if session == ref:
        return
    chosen = choose_session_id(session, "NXG" + ref)
    assert chosen is None
    assert session_id_date_mismatch(chosen, datetime(2026, 6, 16, 17, 3, 9)) is False


@settings(max_examples=200)
@given(session=st.text(max_size=40), ref=st.one_of(st.none(), st.text(max_size=45)))
def test_choose_never_raises_and_never_invents_digits(session, ref) -> None:
    chosen = choose_session_id(session, ref)
    assert chosen is None or chosen == session or ("NXG" + chosen == ref)