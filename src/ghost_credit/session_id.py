"""Check a 30-digit bank session ID against the date and time on the receipt.

Many banks build the session ID as a 6-digit institution code, then the
time as yyMMddHHmmss, then 12 more digits. A forged receipt often shows a time
that does not match the one inside the ID. Anything that is not exactly 30
digits is never judged, because other banks use other layouts.

Some banks write the time inside the ID in UTC, which is Lagos time minus one
hour, so that gap is accepted too. Pure functions: no network, files or clock.
"""

from __future__ import annotations

from datetime import datetime, timedelta

__all__ = ["session_id_date_mismatch", "TOLERANCE"]

TOLERANCE = timedelta(minutes=5)
_ID_LENGTH = 30
_CODE_LENGTH = 6
_STAMP_LENGTH = 12
_UTC_GAP = timedelta(hours=1)


def _is_thirty_digits(value: object) -> bool:
    """True only for a string of exactly 30 ASCII digits."""
    return (
        isinstance(value, str)
        and len(value) == _ID_LENGTH
        and value.isascii()
        and value.isdigit()
    )


def _embedded_time(session_id: str) -> datetime | None:
    """Read yyMMddHHmmss from the ID, or None when it is not a real date and time."""
    stamp = session_id[_CODE_LENGTH : _CODE_LENGTH + _STAMP_LENGTH]
    try:
        return datetime(
            2000 + int(stamp[0:2]), int(stamp[2:4]), int(stamp[4:6]),
            int(stamp[6:8]), int(stamp[8:10]), int(stamp[10:12]),
        )
    except ValueError:
        return None


def _within(first: datetime, second: datetime) -> bool:
    """True when the two times are no more than 5 minutes apart."""
    return abs(first - second) <= TOLERANCE


def session_id_date_mismatch(session_id: object, printed_time: object) -> bool:
    """Say whether the session ID's own time contradicts the printed time.

    Flags an impossible embedded date, or an embedded time that is more than
    5 minutes from the printed time and also from the printed time minus one
    hour. Never raises. Not 30 digits, or no printed time: no mismatch.
    """
    try:
        if not _is_thirty_digits(session_id):
            return False
        embedded = _embedded_time(session_id)  # type: ignore[arg-type]
        if embedded is None:
            return True
        if not isinstance(printed_time, datetime) or printed_time.tzinfo is not None:
            return False
        return not (
            _within(embedded, printed_time)
            or _within(embedded, printed_time - _UTC_GAP)
        )
    except Exception:  # noqa: BLE001 - a failed check must never stop a receipt check
        return False