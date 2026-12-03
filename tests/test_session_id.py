"""Tests for the session ID date rule. Made-up IDs, same structures as genuine ones."""
from __future__ import annotations

from datetime import datetime, timedelta

from hypothesis import given, settings, strategies as st

from ghost_credit.session_id import session_id_date_mismatch as mismatch

PRINTED = datetime(2026, 11, 28, 10, 39, 31)


def make_id(moment: datetime, code: str = "090267", tail: str = "123456789012") -> str:
    """Build a 30-digit ID: code, yyMMddHHmmss, then 12 digits."""
    return code + moment.strftime("%y%m%d%H%M%S") + tail


def test_ids_close_to_the_printed_time_do_not_flag() -> None:
    for seconds in (0, 1, 3, 8, -8):
        assert mismatch(make_id(PRINTED + timedelta(seconds=seconds)), PRINTED) is False


def test_id_exactly_one_hour_behind_does_not_flag() -> None:
    assert mismatch(make_id(datetime(2026, 11, 28, 9, 39, 42)), PRINTED) is False


def test_id_matching_to_the_second_does_not_flag() -> None:
    assert mismatch(make_id(PRINTED), PRINTED) is False


def test_other_id_shapes_never_flag() -> None:
    assert mismatch("CR|123|456|281126103931|99887766", PRINTED) is False
    assert mismatch("AB" + "1" * 24, PRINTED) is False
    assert mismatch(None, PRINTED) is False
    assert mismatch("", PRINTED) is False


def test_receipt_with_no_printed_time_only_flags_an_impossible_date() -> None:
    assert mismatch(make_id(PRINTED), None) is False
    assert mismatch("090267" + "261399103931" + "1" * 12, None) is True


def test_impossible_embedded_date_flags() -> None:
    assert mismatch("090267" + "261399103931" + "1" * 12, PRINTED) is True


def test_two_hours_apart_flags() -> None:
    assert mismatch(make_id(PRINTED - timedelta(hours=2)), PRINTED) is True
    assert mismatch(make_id(PRINTED + timedelta(hours=1)), PRINTED) is True


def test_exactly_five_minutes_apart_does_not_flag() -> None:
    assert mismatch(make_id(PRINTED + timedelta(minutes=5)), PRINTED) is False
    assert mismatch(make_id(PRINTED + timedelta(minutes=5, seconds=1)), PRINTED) is True


moments = st.datetimes(
    min_value=datetime(2020, 1, 1), max_value=datetime(2090, 1, 1)
).map(lambda moment: moment.replace(microsecond=0))
tails = st.from_regex(r"[0-9]{12}", fullmatch=True)
codes = st.from_regex(r"[0-9]{6}", fullmatch=True)


@settings(max_examples=150)
@given(moment=moments, code=codes, tail=tails, drift=st.integers(-300, 300))
def test_matching_id_never_flags(moment, code, tail, drift) -> None:
    printed = moment + timedelta(seconds=drift)
    assert mismatch(make_id(moment, code, tail), printed) is False


@settings(max_examples=150)
@given(moment=moments, code=codes, tail=tails, drift=st.integers(-300, 300))
def test_id_one_hour_behind_never_flags(moment, code, tail, drift) -> None:
    printed = moment + timedelta(hours=1, seconds=drift)
    assert mismatch(make_id(moment, code, tail), printed) is False


@settings(max_examples=200)
@given(value=st.one_of(st.text(max_size=40), st.integers(), st.none(),
                       st.from_regex(r"[0-9]{1,29}|[0-9]{31,40}", fullmatch=True)))
def test_non_30_digit_ids_never_flag_and_nothing_raises(value) -> None:
    if not (isinstance(value, str) and len(value) == 30 and value.isascii() and value.isdigit()):
        assert mismatch(value, PRINTED) is False

def test_pipeline_flags_a_session_id_that_contradicts_the_printed_time() -> None:
    from ghost_credit.pipeline import run_check

    bad = make_id(datetime(2026, 11, 28, 6, 0, 0))
    text = (f"Credit Alert: Acct 012****789 credited NGN 45,000.00 on 28-Nov-2026 10:39. "
            f"Session ID: {bad}. Avail Bal: NGN 120,000.00")
    result = run_check(text, "GTBank", None, "other", datetime(2026, 11, 28, 10, 40))
    assert "SESSION_ID_DATE_MISMATCH" in result.parsed.red_flags
    assert result.verdict.code == "SUSPICIOUS"
    good = make_id(datetime(2026, 11, 28, 9, 39, 42))
    ok = run_check(text.replace(bad, good), "GTBank", None, "other", datetime(2026, 11, 28, 10, 40))
    assert "SESSION_ID_DATE_MISMATCH" not in ok.parsed.red_flags