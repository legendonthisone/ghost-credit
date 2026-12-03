"""Decide whether a check should ask Paystack, from the merchant's own hints.

Paystack can only confirm money that moved through the merchant's Paystack
account. So a check asks Paystack only when the alert carries a Paystack
reference, or when the person who was paid matches the merchant's
Paystack-linked account. Everything here is pure: no network, no files.

Hints come from the ``MERCHANT_ACCOUNT_HINTS`` setting, a comma-separated
list. An item of exactly 4 digits is the last 4 digits of an account. Any
other item of 3 or more characters is part of an account name.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from ghost_credit.parser import ParsedAlert

__all__ = [
    "Hints",
    "Route",
    "parse_hints",
    "beneficiary_shown",
    "beneficiary_matches",
    "decide_route",
    "DEFAULT_REF_PREFIXES",
    "parse_prefixes",
    "is_paystack_shaped",
    "DEFAULT_REF_PATTERN",
    "compile_pattern",
]

MIN_NAME_FRAGMENT = 3
# Our own Paystack test payments and fixtures use references like "GC-1001".
DEFAULT_REF_PREFIXES = ("gc-",)  # compared in lower case
# Paystack payment-page references: capital T, then 12 to 18 digits.
DEFAULT_REF_PATTERN = r"^T\d{12,18}$"
_LAST4_RE = re.compile(r"\d{4}")
_SPACES_RE = re.compile(r"\s+")


@dataclass(frozen=True)
class Hints:
    """The merchant's account hints: last-4 digits and name fragments."""

    last4s: frozenset[str] = frozenset()
    name_fragments: tuple[str, ...] = ()

    def is_set(self) -> bool:
        """True when at least one usable hint exists."""
        return bool(self.last4s or self.name_fragments)


@dataclass(frozen=True)
class Route:
    """Whether to ask Paystack, and any red flags the routing adds."""

    use_paystack: bool
    extra_flags: tuple[str, ...] = ()
    ghost_allowed: bool = True  # may a Paystack "not found" give GHOST?
    drop_reference: bool = False  # hide a non-Paystack reference from Paystack


def _squeeze(text: str) -> str:
    """Lower-case the text and turn every run of spaces into one space."""
    return _SPACES_RE.sub(" ", text.strip().lower())


def parse_hints(raw: object) -> Hints:
    """Read the hints text. Blank, short or non-text items are ignored."""
    if not isinstance(raw, str):
        return Hints()
    last4s: set[str] = set()
    fragments: list[str] = []
    for item in raw.split(","):
        item = item.strip()
        if _LAST4_RE.fullmatch(item):
            last4s.add(item)
        elif len(item) >= MIN_NAME_FRAGMENT:
            fragments.append(_squeeze(item))
    return Hints(frozenset(last4s), tuple(fragments))


def beneficiary_shown(parsed: ParsedAlert) -> bool:
    """True when the alert shows who was paid (a name or account last 4)."""
    return bool(parsed.beneficiary_name or parsed.beneficiary_account_last4)


def beneficiary_matches(parsed: ParsedAlert, hints: Hints) -> bool:
    """True when the person paid matches one of the merchant's hints."""
    if parsed.beneficiary_account_last4 in hints.last4s:
        return True
    name = _squeeze(parsed.beneficiary_name or "")
    return bool(name) and any(fragment in name for fragment in hints.name_fragments)


def parse_prefixes(raw: object) -> tuple[str, ...]:
    """Read the Paystack reference prefixes (comma-separated).

    Blank, unset or unusable text gives the default, ``GC-``.
    """
    if not isinstance(raw, str):
        return DEFAULT_REF_PREFIXES
    items = tuple(item.strip().lower() for item in raw.split(",") if item.strip())
    return items or DEFAULT_REF_PREFIXES


def compile_pattern(raw: object) -> "re.Pattern[str]":
    """Compile the reference pattern text; blank or invalid gives the default."""
    if isinstance(raw, str) and raw.strip():
        try:
            return re.compile(raw.strip())
        except re.error:
            pass
    return re.compile(DEFAULT_REF_PATTERN)


def is_paystack_shaped(
    reference: object,
    prefixes: tuple[str, ...],
    pattern: "re.Pattern[str] | None" = None,
) -> bool:
    """True when the reference starts with a Paystack prefix or fits the pattern.

    Why: only a reference in our Paystack format can be looked up there. A
    bank reference or a 30-digit session ID must never be sent to Paystack.
    """
    if not isinstance(reference, str) or not reference.strip():
        return False
    text = reference.strip()
    if any(text.lower().startswith(prefix) for prefix in prefixes):
        return True
    return (pattern or compile_pattern(None)).search(text) is not None


def _has_reference(parsed: ParsedAlert) -> bool:
    """True when the alert carries a reference (a session ID does not count)."""
    ref = parsed.claimed_reference
    return isinstance(ref, str) and bool(ref.strip())


def decide_route(
    parsed: ParsedAlert,
    hints: Hints,
    prefixes: tuple[str, ...] = DEFAULT_REF_PREFIXES,
    pattern: "re.Pattern[str] | None" = None,
) -> Route:
    """Choose the route: ask Paystack, or judge the document only.

    A shown beneficiary that does not match set hints means the money went
    somewhere else, so Paystack is skipped and a red flag is added. A
    reference that is not Paystack-shaped is never sent to Paystack, and a
    Paystack "not found" can give GHOST only when the reference is shaped.
    """
    shaped = is_paystack_shaped(parsed.claimed_reference, prefixes, pattern)
    if hints.is_set() and beneficiary_shown(parsed):
        if beneficiary_matches(parsed, hints):
            return Route(True, (), shaped, _has_reference(parsed) and not shaped)
        return Route(False, ("BENEFICIARY_NOT_MERCHANT",))
    return Route(shaped)