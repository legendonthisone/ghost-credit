# Design Document

## Overview

The Check_Pipeline is one module, `src/ghost_credit/pipeline.py`. Its main function, `run_check`, takes an alert (SMS text, a screenshot, or both) and returns a `CheckResult`. It wires together parts that other specs own and adds no verdict rules and no AI call.

Steps, in the order the requirements fix (Requirement 1.7):

1. Read the sources and merge them into one `ParsedAlert`. An image with no payment details and no usable text ends here with a fixed reply (Requirement 13).
2. Decide the route with `routing.decide_route` and add any extra red flag (Requirements 11, 12, 17). The route says whether to ask Paystack, whether to hide the reference from Paystack, and whether a "not found" answer may give GHOST.
3. Check the used-payment ledger for the claimed reference, then ask Paystack through an injected callable, only on a Paystack route. A "not found" answer counts only when the route allows GHOST.
4. Build `Signals` and ask the pattern network (lookup).
5. Call `decide_with_notes` to get the verdict.
6. Call `build_reply` to get the owner's reply. It is fixed text and ignores the explainer (Requirement 14).
7. Report to the pattern network in the background.

Design decisions:

| Decision | Reason |
|---|---|
| One module with small private helpers, no classes besides `CheckResult` | The pipeline is glue. A beginner can read it top to bottom. |
| Every dependency is a parameter with a safe default | Tests pass fakes. The defaults (`FakeScreenshotReader`, `make_paystack_verify()`, `NoopPatternNetwork`, `TemplateExplainer`) make no paid or network call unless a key is set (Requirement 1.6). |
| The Paystack secret key is read inside `make_paystack_verify`, never passed through `run_check` | The key cannot reach a `CheckResult`, a log line or an error message (Requirements 3.1 to 3.5). |
| Each step has its own small guard, plus one outer guard around everything | Known failures (reader, Paystack, Signals) have specific recoveries. Any other failure returns the fixed `Safe_Fallback_Result` (Requirement 7.2). |
| The verdict code is read only from the `Decision` | Neither the network, the explainer nor the pipeline can change it (Requirements 4.10, 5.3, 7.8). |
| Merge is its own pure function, `merge_alerts` | It is the one piece of real logic in the pipeline, so it gets its own property tests. |
| The Safe_Fallback_Result is built from constants in `pipeline.py` | It depends on no injected object, so it works when every dependency is broken (Requirement 7.7). |
| Routing is its own pure module, `routing.py`, and it does not read the environment | The route rules are the second piece of real logic in the pipeline, so they get their own property tests. `run_check` reads `MERCHANT_ACCOUNT_HINTS` and passes the raw text in, so the module stays pure (Requirement 11.14). |
| A reference counts as ours only when it starts with a configured prefix (default `GC-`) | A bank reference or a 30-digit session id is not a Paystack reference. Searching Paystack for it would find nothing, and "nothing" must not become GHOST for a real bank transfer (Requirement 17). |
| `decide_route` returns a small frozen `Route` record, not a pair | It now carries four answers (`use_paystack`, `extra_flags`, `ghost_allowed`, `drop_reference`). Named fields are easier to read than a 4-tuple (Requirement 11.8). |
| A non-ours reference is removed from the alert Paystack sees, not from the Merged_Alert | Paystack then searches by amount and time. The owner's parsed alert, the Signals and the reply keep the reference (Requirement 12.15). |
| `ghost_allowed` false turns a Paystack "not found" into "no check" in the pipeline | The engine stays unchanged. It already judges the alert alone on an UNAVAILABLE result (Requirement 12.17). |
| The ledger is checked by the pipeline before Paystack, on every route | Reuse of a payment must give GHOST even for a reference that never goes to Paystack (Requirement 12.19). |
| Paystack is skipped, not "asked and ignored", when the route says no | A skipped call cannot match a payment that belongs to another account, and the secret key is never read (Requirement 12.6). |
| `BENEFICIARY_NOT_MERCHANT` is added to the merged alert before Signals and the verdict | One flag list feeds the lookup, the engine, the reply and `Check_Result.parsed`, so the four agree (Requirement 12.7). |
| The unreadable-image reply is a fixed constant and ends the check early | No rule, explainer, network or reminder is involved, so nothing can contradict the plain instruction to send a clearer image (Requirement 13). |
| Reporting uses `safe_report` from `pattern_network.py` | That function already starts a background thread and swallows errors. The pipeline does not add threads (Requirements 6.4, 6.5). |

Research: no outside sources were needed. The design rests on `requirements.md`, the `src/ghost_credit/*.py` files and the designs of `pattern-network-hook` and `verdict-engine`.

### Reconciliation with the other modules

The names and signatures below were read from the repo on the day this design was written.

| Item | Where it lives | Exact form used here |
|---|---|---|
| `ParsedAlert` | `parser.py`, frozen dataclass | Fields: `amount_kobo`, `currency`, `claimed_bank`, `sender_id`, `account_masked`, `narration`, `alert_time`, `available_balance_kobo`, `claimed_reference`, `red_flags` (list), `screenshot_phash`, plus the new `beneficiary_bank`, `beneficiary_name`, `beneficiary_account_last4`, `status_text` and `session_id`. Built with `dataclasses.replace`. |
| `parse_sms_alert(text, sender_id)` | `parser.py` | Never raises. Returns a `ParsedAlert`. |
| `RED_FLAG_CODES` | `parser.py` | Holds the new codes `CONTAINS_LINK` and `BENEFICIARY_NOT_MERCHANT`. The pipeline's `FLAG_ORDER` still adds any code the tuple lacks (see Open Points). |
| `ScreenshotReader.read(image_bytes)`, `FakeScreenshotReader(recorded_response=None)`, `has_payment_details(alert)` | `screenshot.py` | The reader returns a `ParsedAlert` with `sender_id` always None. `has_payment_details` is true when any payment field is present, ignores flags and `status_text`, and never raises. |
| `PaystackResult`, `verify(parsed, secret_key, now, *, http=None)` | `paystack.py` | Status strings `CONFIRMED`, `NOT_FOUND`, `UNAVAILABLE` are imported from `paystack.py`, not retyped. The unavailable result is built as `PaystackResult(UNAVAILABLE, False, None, None, None, "could not check Paystack")`. |
| `Verdict`, `LookupResult`, `Signals`, `NoopPatternNetwork`, `safe_lookup(network, signals)`, `safe_report(network, verdict, signals)` | `pattern_network.py` (not built yet) | Imported. `LookupResult(network_available=False, matched=False, matches=[])` is the empty lookup. |
| Signals builder | `pattern_network.py` (hook task 5.2) | See "Signals builder contract" below. |
| `decide_with_notes`, `build_reply`, `Decision`, `TemplateExplainer`, `Explainer`, `CHECK_REMINDER` | `verdict.py` | See the note on the module path below. `build_reply` builds every reply from fixed text and ignores its `explainer` argument. |
| `parse_hints`, `parse_prefixes`, `is_paystack_shaped`, `beneficiary_shown`, `beneficiary_matches`, `decide_route`, `MerchantHints`, `Route` | `routing.py` (new, this spec) | See "Routing module" below. |

**Module path of the verdict engine.** The verdict engine is `src/ghost_credit/verdict.py`, so `pipeline.py` imports from `ghost_credit.verdict`.

### Signals builder contract

The hook design (`.kiro/specs/pattern-network-hook/design.md`) says "One function builds `payer_name_hash`, `payer_account_hash`, `payer_phone_hash` and `merchant_ref` from raw payer values" and its task 5.2 is "Implement the Signals privacy builder". Neither document gives that function a name or arguments. So this design proposes the contract below, and the hook code (task 5.2) must match it.

- **Expected name:** `build_signals`, a public function exported by `src/ghost_credit/pattern_network.py`. The pipeline calls whatever public builder `pattern_network.py` exports. If task 5.2 picks another name, only one import line and one call in `pipeline.py` change.
- **Expected arguments (all keyword-only):**

```python
def build_signals(
    *,
    check_id: str,
    checked_at: str,
    channel: str,                       # "sms" or "screenshot"
    amount_kobo: int,
    currency: str,                      # "NGN"
    claimed_bank: str | None,
    sender_id: str | None,
    claimed_reference: str | None,
    screenshot_phash: str | None,
    red_flags: list[str],
    merchant_category: str,
    payer_name: str | None = None,      # raw, hashed inside, never stored
    payer_account: str | None = None,   # raw, hashed inside, never stored
    payer_phone: str | None = None,     # raw, hashed inside, never stored
) -> Signals: ...
```

- **Behaviour the pipeline relies on:** it fills the three payer hash fields and `merchant_ref` from Hook_Config and the raw payer values, exactly as the hook design table says. The pipeline passes no payer value, so the three payer hash fields are None (Requirement 4.5). It raises `ValueError` if `amount_kobo` is not an integer, and the pipeline's guard covers that (Requirement 4.9).

## Architecture

```mermaid
flowchart TD
    IN[text, sender_id, image_bytes, merchant_category, now] --> U{usable sources?}
    U -->|none| FB[Safe_Fallback_Result]
    U -->|text| P[parse_sms_alert]
    U -->|image| R[reader.read]
    P --> M[merge_alerts]
    R --> M
    R -->|no usable text and no payment details| UI[Unreadable_Image_Reply, UNVERIFIED]
    M --> RT[decide_route, add extra flags]
    RT --> LG{ledger says reference used?}
    LG -->|yes| LR[Ledger_Result NOT_FOUND, no call]
    LG -->|no, Paystack route| PS[paystack_verify paystack_alert, now]
    LG -->|no, no route| UN[Unavailable_Paystack_Result, no call]
    PS -->|NOT_FOUND and ghost_allowed false| UN
    LR --> SG
    UN --> SG[build_signals]
    PS --> SG
    SG -->|ok| LK[safe_lookup]
    SG -->|no amount or error| EL[empty LookupResult]
    LK --> D[decide_with_notes]
    EL --> D
    PS --> D
    UN --> D
    M --> D
    D --> BR[build_reply]
    BR --> RES[CheckResult]
    BR --> RP{code is not CONFIRMED and Signals built?}
    RP -->|yes| SR[safe_report, background]
    RP -->|no| END[no report]
    X[any unhandled error] --> FB
```

Sequence for the common success path:

```mermaid
sequenceDiagram
    participant A as App
    participant P as run_check
    participant S as Reader / parser
    participant K as Paystack_Callable
    participant N as Network
    participant E as Verdict engine
    A->>P: run_check(text, sender_id, image_bytes, category, now)
    P->>S: parse_sms_alert / reader.read
    S-->>P: ParsedAlert(s)
    P->>P: merge_alerts
    P->>P: decide_route(merged, hints, prefixes)
    P->>K: paystack_verify(paystack_alert, now) only on a Paystack route and when the ledger has not used the reference
    K-->>P: PaystackResult
    P->>N: safe_lookup(network, signals)
    N-->>P: LookupResult
    P->>E: decide_with_notes(...)
    E-->>P: Decision
    P->>E: build_reply(...)
    E-->>P: reply text
    P-)N: safe_report(network, verdict, signals) in background
    P-->>A: CheckResult
```

## Components and Interfaces

All names live in `src/ghost_credit/pipeline.py`.

### Constants

| Name | Value |
|---|---|
| `FALLBACK_REASON` | `"The check could not be completed."` |
| `UNAVAILABLE_REASON` | `"could not check Paystack"` |
| `DEFAULT_CATEGORY` | `"other"` |
| `LAGOS` | `timezone(timedelta(hours=1))`, the same fixed +01:00 used in `paystack.py` |
| `CHECK_REMINDER` | Imported from the verdict engine, not retyped. |
| `HINTS_ENV` | `"MERCHANT_ACCOUNT_HINTS"` |
| `PREFIXES_ENV` | `"PAYSTACK_REF_PREFIXES"` |
| `DEFAULT_PREFIX` (in `routing.py`) | `"gc-"`, the lower-case form of `GC-` |
| `_LEDGER_RESULT` | `PaystackResult(NOT_FOUND, True, None, None, None, REASON_ALREADY_USED)`, with `REASON_ALREADY_USED` imported from `paystack.py` |
| `UNREADABLE_IMAGE_REPLY` | `"I couldn't read payment details from that image. Send a clearer screenshot or paste the alert SMS."` |

### Routing module

`src/ghost_credit/routing.py` is pure. It imports only the standard library and `ParsedAlert`. It reads no environment variable, writes no log and never raises (Requirement 11.14).

```python
BENEFICIARY_NOT_MERCHANT = "BENEFICIARY_NOT_MERCHANT"

@dataclass(frozen=True)
class MerchantHints:
    last4: frozenset[str] = frozenset()
    fragments: tuple[str, ...] = ()      # lower-case, whitespace squeezed

    @property
    def is_set(self) -> bool: ...        # last4 or fragments is not empty

DEFAULT_PREFIX = "gc-"

@dataclass(frozen=True)
class Route:
    use_paystack: bool
    extra_flags: list[str]
    ghost_allowed: bool
    drop_reference: bool

def parse_hints(raw: object) -> MerchantHints
def parse_prefixes(raw: object) -> tuple[str, ...]
def is_paystack_shaped(reference: object, prefixes: tuple[str, ...]) -> bool
def beneficiary_shown(parsed: ParsedAlert) -> bool
def beneficiary_matches(parsed: ParsedAlert, hints: MerchantHints) -> bool
def decide_route(parsed: ParsedAlert, hints: MerchantHints, prefixes: tuple[str, ...]) -> Route
```

| Function | Behaviour | Requirements |
|---|---|---|
| `parse_hints(raw)` | A non-string gives empty hints. Otherwise split at commas, trim each item, squeeze whitespace runs to one space, drop blanks. An item that is exactly four ASCII digits goes to `last4`. Any other item of at least 3 characters goes to `fragments`, lower-cased. Other items are dropped. | 11.1 to 11.5 |
| `parse_prefixes(raw)` | A non-string, or a string with no item left after splitting at commas, trimming and dropping blanks, gives `(DEFAULT_PREFIX,)`. Otherwise the items, lower-cased, in order. | 17.1 to 17.3 |
| `is_paystack_shaped(reference, prefixes)` | True when `reference` is a string, not blank, and its trimmed lower-case form starts with any item of `prefixes`. Empty `prefixes` or a non-string reference gives False. | 17.4, 17.5 |
| `beneficiary_shown(parsed)` | True when `beneficiary_name` or `beneficiary_account_last4` is a string with a non-whitespace character. | 11.6 |
| `beneficiary_matches(parsed, hints)` | True when the stripped last-4 is in `hints.last4`, or a fragment is a substring of the lower-cased, whitespace-squeezed name. | 11.7 |
| `decide_route(parsed, hints, prefixes)` | See the table below. | 11.8 to 11.13 |

`decide_route` rules, checked in order. Let `shaped` be `is_paystack_shaped(parsed.claimed_reference, prefixes)` and `has_ref` be true when `claimed_reference` is a string with a non-whitespace character. `session_id` is never read.

| Hints set | Beneficiary shown | Matches | `use_paystack` | `extra_flags` | `ghost_allowed` | `drop_reference` |
|---|---|---|---|---|---|---|
| yes | yes | yes | True | `[]` | `shaped` | `has_ref and not shaped` |
| yes | yes | no | False | `["BENEFICIARY_NOT_MERCHANT"]` | False | False |
| otherwise | | | `shaped` | `[]` | `shaped` | False |

With no hints, only the last row applies, so BENEFICIARY_NOT_MERCHANT can never be returned. In the first row Paystack is asked even with no reference or an ordinary bank reference, and the reference is then hidden from Paystack, so Paystack searches by amount and time. A match found that way gives ALIVE. A miss gives no GHOST unless the reference is Paystack-shaped.

### CheckResult

```python
@dataclass(frozen=True)
class CheckResult:
    check_id: str
    parsed: ParsedAlert
    paystack_result: PaystackResult
    verdict: Verdict
    reply: str
    risk_notes: list[str]
```

### run_check

```python
def run_check(
    text, sender_id, image_bytes, merchant_category, now,
    *, reader=None, paystack_verify=None, network=None, explainer=None,
    used_references=None, merchant_hints=None, ref_prefixes=None,
) -> CheckResult
```

Never raises. Steps:

1. `check_id = str(uuid.uuid4())`. Replace any `None` keyword argument with its default (Requirement 1.6).
2. Put everything else inside one `try` block. A `_safe_fallback(check_id, merged)` result is returned from the `except` branch, where `merged` is the Merged_Alert if it was already built, else an empty `ParsedAlert()`.
3. **Sources.** `text_alert = _read_text(text, sender_id)` and `image_alert = _read_image(reader, image_bytes)`. If both are `None`, return `_safe_fallback(check_id, ParsedAlert())` at once, with no Paystack, network or explainer call (Requirement 2.9).
4. **Unreadable image.** If `text_alert` is `None` and `image_alert` is not `None` and `has_payment_details(image_alert)` is false, return `_unreadable_image_result(check_id, image_alert, sender_id)` at once (Requirement 13). No route, Paystack, lookup, explainer or report call is made. This also covers a reader that raised or returned junk, because `_read_image` has already turned that into an empty `ParsedAlert`.
5. **Merge.** `merged = merge_alerts(text_alert, image_alert, sender_id)`.
6. **Route.** `hints = parse_hints(merchant_hints if isinstance(merchant_hints, str) else os.environ.get(HINTS_ENV))` and `prefixes = parse_prefixes(ref_prefixes if isinstance(ref_prefixes, str) else os.environ.get(PREFIXES_ENV))`, then `route = decide_route(merged, hints, prefixes)`. If `route.extra_flags` is not empty, `merged = replace(merged, red_flags=_merge_flags(merged.red_flags, route.extra_flags))`. The hints and prefixes values stay in local variables and are never logged or stored (Requirements 12.9, 17.11). The prefixes are not secret, but the rule is kept simple.
7. **Paystack.** `paystack_result = _resolve_paystack(route, merged, paystack_verify, used_references, now)`. This helper does, in order:
   1. **Ledger.** When `used_references` is given and `merged.claimed_reference` is a non-blank string, call `used_references.is_used(reference)` once. True gives `_LEDGER_RESULT` and ends the helper, with no Paystack call, on any route and for any reference shape (Requirement 12.19). If `is_used` raises, log the step name and exception type and return `_UNAVAILABLE` with no Paystack call (Requirement 12.20).
   2. **No route.** When `route.use_paystack` is false, return `_UNAVAILABLE`. `paystack_verify` is not called, so the default callable never reads `PAYSTACK_SECRET_KEY` (Requirement 12.6).
   3. **Ask.** `paystack_alert = replace(merged, claimed_reference=None) if route.drop_reference else merged`, then `result = _check_paystack(paystack_verify, paystack_alert, now)`. `merged` itself is not changed, so `Check_Result.parsed` and the Signals keep the reference (Requirements 12.15, 12.16).
   4. **Ghost gate.** When `result.status == NOT_FOUND`, `result.reason != REASON_ALREADY_USED` and `route.ghost_allowed` is false, return `_UNAVAILABLE`. Any other result, including every CONFIRMED result, is returned unchanged (Requirements 12.17, 12.18).
8. **Network lookup.** `signals = _build_signals(...)` (or None). `lookup = safe_lookup(network, signals)` when `signals` is not None, else `_EMPTY_LOOKUP` (Requirements 4.7 to 4.9).
9. **Decide.** `decision = decide_with_notes(merged, paystack_result, lookup, alert_text=text if isinstance(text, str) else None)`.
10. **Reply.** `reply = build_reply(decision.verdict, merged, explainer, decision.risk_notes)`. The engine's `build_reply` is fixed text and ignores `explainer`, so the pipeline passes the argument only to keep the call shape (Requirement 14).
11. **Report.** If `signals` is not None and `decision.verdict.code != "CONFIRMED"`, call `_report(network, decision.verdict, signals)`. This helper wraps `safe_report` in try/except and discards any error (Requirements 6.1, 6.5).
10. Return `CheckResult(check_id, merged, paystack_result, decision.verdict, reply, list of str notes)`.

The report is called after the reply is built and before the return. `safe_report` only starts a background thread, so the return is not delayed (Requirement 6.4). The report call is placed inside its own try block so that a failure there never replaces the already-built result with the fallback (Requirement 6.5).

### Source helpers

| Helper | Behaviour | Requirements |
|---|---|---|
| `_text_usable(text)` | True when `text` is a `str` with at least one non-whitespace character. | Alert_Text |
| `_image_usable(image_bytes)` | True when `image_bytes` is `bytes` and not empty. | Alert_Image |
| `_read_text(text, sender_id)` | Returns `parse_sms_alert(text, sender_id if str else None)` when usable, else None. One call. | 2.1 |
| `_read_image(reader, image_bytes)` | Returns the reader's result when usable, else None. If `reader.read` raises, or returns a value that is not a `ParsedAlert`, returns `ParsedAlert()`. Logs only the step name and the exception type. Keeps no reference to the bytes. One call. | 2.2, 2.10, 2.11 |

`image_bytes` is never assigned to anything that outlives the call: no module variable, no field of `CheckResult`, no cache (Requirements 2.11, 8.3).

### merge_alerts

```python
def merge_alerts(text_alert, image_alert, sender_id) -> ParsedAlert
```

Pure and total. Rules (Requirements 2.3 to 2.8, 2.12):

- If both inputs are None, return an empty `ParsedAlert` with `sender_id` set (used only on defensive paths).
- Take the field list from `dataclasses.fields(ParsedAlert)`, so a new field in the parser is merged without an edit. This is how `beneficiary_bank`, `beneficiary_name`, `beneficiary_account_last4`, `status_text` and `session_id` are merged (Requirement 2.13); a property test names them so a later change to the loop cannot drop them. For each field except `red_flags`, `sender_id` and `screenshot_phash`: take the text value when it is not None, else the image value, else None.
- `screenshot_phash`: the image alert's value, or None when there is no image alert.
- `sender_id`: the `sender_id` argument when it is a `str`, else None.
- `red_flags`: `_merge_flags(text_flags, image_flags)`.
- The result is built with a new `ParsedAlert(...)`. Neither input is changed, and the new `red_flags` list is a new list object.

`_merge_flags(a, b)` keeps each code once. Known codes come first, in the order of `FLAG_ORDER`, which is `RED_FLAG_CODES` followed by `TRANSFER_REQUEST_WORDING` when the parser tuple does not already hold it. Any other string code is kept after the known ones in first-seen order, so no flag is dropped. Non-string entries are ignored.

### make_paystack_verify and _check_paystack

```python
def make_paystack_verify(http=None) -> Callable[[ParsedAlert, datetime], PaystackResult]
```

Returns a closure `call(parsed, now)` that reads `os.environ.get("PAYSTACK_SECRET_KEY")` at the moment of the call, converts an empty string to None, and returns `verify(parsed, key, now, http=http)` (Requirements 3.2 to 3.4). `verify` already answers UNAVAILABLE without a network call when the key is missing or is not a test key, so the pipeline adds no key checks. The key is a local variable and is never logged, stored or put in an error text (Requirement 3.5).

`_check_paystack(paystack_verify, parsed, now)`:

1. Call `paystack_verify(parsed, now)` once, with `now` unchanged.
2. If it raises, log the step name and the exception type, and return `_UNAVAILABLE` (Requirement 3.8).
3. If the value is not a `PaystackResult`, return `_UNAVAILABLE` (Requirement 3.9).
4. Otherwise return the same object, unchanged (Requirements 3.6, 3.7).

`_UNAVAILABLE` is a module constant: `PaystackResult(UNAVAILABLE, False, None, None, None, UNAVAILABLE_REASON)`.

### Signals step

`_build_signals(check_id, merged, text, image_bytes, merchant_category, now)` returns a `Signals` or None.

- Returns None when `merged.amount_kobo` is not an integer (a `bool` does not count) (Requirement 4.8).
- `channel` is `"sms"` when the text is usable, else `"screenshot"` (Requirements 4.3, 4.4). The only way to get here without usable text is a usable image.
- `checked_at = _lagos_iso(now)`.
- `merchant_category = _clean_category(merchant_category)`.
- Calls `build_signals(...)` with the fields from the contract above and no payer values.
- Any exception, including a `ValueError` from the builder or a failure in `_lagos_iso`, returns None after a log line with only the step name and the exception type (Requirement 4.9).

`_lagos_iso(now)` treats a naive `datetime` as Lagos time, converts an aware one with `astimezone(LAGOS)`, and returns `isoformat(timespec="seconds")`, for example `2026-11-20T10:02:11+01:00`. A value that is not a `datetime` raises `TypeError`, which `_build_signals` turns into None.

`_clean_category(value)` returns `value.strip()` when `value` is a `str` with a non-empty stripped form, else `"other"` (Requirement 4.6).

### Reply and fallback

`_safe_fallback(check_id, parsed)` returns:

```python
CheckResult(
    check_id=check_id,
    parsed=parsed,
    paystack_result=_UNAVAILABLE,
    verdict=Verdict(code="UNVERIFIED", decided_by="rules", paystack_checked=False,
                    owner_outcome="unknown", reasons=[FALLBACK_REASON]),
    reply=FALLBACK_REASON + " " + CHECK_REMINDER,
    risk_notes=[],
)
```

It reads no injected object (Requirement 7.7). Each call builds a new `Verdict` and a new `reasons` list, so a caller cannot change a shared object.

`_unreadable_image_result(check_id, image_alert, sender_id)` returns the same shape with these differences (Requirement 13):

```python
CheckResult(
    check_id=check_id,
    parsed=replace(image_alert, sender_id=sender_id if isinstance(sender_id, str) else None),
    paystack_result=_UNAVAILABLE,
    verdict=Verdict(code="UNVERIFIED", decided_by="rules", paystack_checked=False,
                    owner_outcome="unknown", reasons=[UNREADABLE_IMAGE_REPLY]),
    reply=UNREADABLE_IMAGE_REPLY,        # no reminder line
    risk_notes=[],
)
```

It reads no injected object and makes no report call. It is the one non-CONFIRMED reply that does not end with the Check_Reminder, on purpose: the owner is asked for a better input, and no verdict claim is made.

### Logging

The module logs through `logging.getLogger("ghost_credit.pipeline")`. The only helper is `_log_failure(step, exc)`, which writes `"step %s failed: %s"` with the step name and `type(exc).__name__`. No alert text, sender, image, hash, key or Signals value is ever passed to a logger (Requirements 8.1, 8.2). The module opens no file and writes nothing to disk (Requirement 8.4).

## Data Models

| Type | Source | How it is used |
|---|---|---|
| `CheckResult` | defined here, frozen | Result of `run_check`. Six fields, listed above. |
| `ParsedAlert` | `parser.py` | The merged alert is stored in `CheckResult.parsed`. |
| `PaystackResult` | `paystack.py` | Passed through unchanged. `_UNAVAILABLE` is the only one this module builds. |
| `Signals`, `LookupResult`, `Verdict` | `pattern_network.py` | Built by `build_signals`, returned by `safe_lookup`, produced by the engine. |
| `Decision` | verdict engine | `verdict` and `risk_notes` are copied into `CheckResult`. |

Money is an integer in kobo everywhere. The pipeline does no arithmetic on money (Requirement 8.5).

## Used-payment ledger (addition, Requirement 10)

One real payment must confirm only one check. The decision is made inside `paystack.verify` (see the paystack-verifier design). The pipeline only supplies the ledger and records a confirmed reference.

```python
class UsedReferences(Protocol):
    def is_used(self, reference: str) -> bool: ...
    def mark_used(self, reference: str) -> None: ...

class InMemoryUsedReferences:
    """A set of used references guarded by a threading.Lock."""

run_check(..., explainer=None, used_references=None)   # new keyword-only parameter, last
make_paystack_verify(http=None, *, is_used=None)       # new optional parameter, passed to verify
```

Flow:
1. `used_references` None: nothing changes.
2. `used_references` given and `paystack_verify` not supplied: `run_check` builds the default callable with `make_paystack_verify(is_used=used_references.is_used)`. An injected `paystack_verify` is used as supplied and owns its own ledger wiring.
2a. Before any Paystack call, `run_check` itself asks `used_references.is_used(claimed_reference)` for a non-blank claimed reference (step 7 of `run_check`). A used reference gives the Ledger_Result (`NOT_FOUND` with the already-used reason) with no Paystack call, on a Paystack route or not, and for a reference of any shape. This is the only way an ordinary bank reference can give GHOST. The check inside `verify` stays, because a payment found by amount and time has a reference the pipeline has not seen yet.
3. `verify` returns `NOT_FOUND` with the already-used reason for a used reference, or `UNAVAILABLE` when `is_used` fails. The pipeline passes either result on unchanged. The verdict engine turns the first into `NOT_FOUND` with the same sentence, and the second into a non-CONFIRMED verdict.
4. After the reply is built, and only when the verdict code is `CONFIRMED` and `paystack_result.matched_reference` is a string, `run_check` calls `mark_used(reference)` once inside its own try/except. A failure is logged as step name `mark_used` and the exception type, and the finished result is returned unchanged. The call sits before the report step and after `build_reply`.

Limits, stated plainly:
- `InMemoryUsedReferences` lasts only as long as one process. In a serverless container it is empty after a restart and is not shared between containers, so a payment can be used again once per fresh container. It is a stop-gap for the demo, not a guarantee.
- A durable store (for example DynamoDB) needs Ayobami's approval, a quoted cost and IAM changes. It is out of scope here. A later store only has to implement the two methods of `UsedReferences`.
- Check and mark are two separate steps. Two checks of the same payment at the same moment could both pass `is_used` before either calls `mark_used`. Closing that gap needs an atomic "mark if unused" call on a durable store, which is also out of scope.
- A confirmed alert checked a second time by the same owner, for example to look again, gets `NOT_FOUND` with the already-used reason. This is intended, and it is the owner's cue to check the bank app.

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system-essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

Reflection: criteria 1.3, 1.4, 1.5, 4.10, 5.1, 5.2, 5.3 and 7.8 merge into the model-based Property 4. Criteria 2.3, 2.4, 2.5, 2.7, 2.8 and 2.12 merge into Property 6. Criteria 4.2 to 4.5 merge into Property 9. Criteria 6.1, 6.2, 6.3, 6.6 and 6.7 merge into Property 11. Criteria 12.10 to 12.13 are covered by Properties 2, 15 and 16, and criteria 11.9 to 11.13 merge into Property 14. Criteria 5.6 and 5.7 are two concrete network cases, so they stay as example tests. Criteria 1.6 to 1.8, 2.9 to 2.11, 3.1 to 3.5, 3.8, 3.9, 6.4, 6.5, 7.3 to 7.7, 8.1 to 8.5 are example or smoke tests (see the Testing Strategy). Criteria 8.6, 8.7 and Requirement 9 are process rules and are not testable.

### Property 1: Run_Check is total and returns a valid result

For any `text`, `sender_id`, `image_bytes`, `merchant_category` and `now` (including None and values of the wrong type), and for any reader, Paystack_Callable, network and explainer that each either succeed or raise, `run_check` does not raise, returns a `CheckResult` whose `check_id` is a UUID version 4 string, whose `verdict.code` is one of `CONFIRMED`, `NOT_FOUND`, `SUSPICIOUS` or `UNVERIFIED`, and whose `reply` is a string.

**Validates: Requirements 1.2, 1.3, 7.1, 7.2, 9.2**

### Property 2: CONFIRMED matches the engine, and the result passes through

For any alert on a Paystack route (no hints, with a Paystack-shaped `claimed_reference` and no used-payment ledger), any network behaviour, any explainer and any `PaystackResult`, the verdict code is `CONFIRMED` if and only if `decide_with_notes` called directly with the same merged alert, the same `PaystackResult` and the same LookupResult returns `CONFIRMED` (a model-based check). The verdict code is never `CONFIRMED` when the result's `status` is not "CONFIRMED". `CheckResult.paystack_result` is the same object the Paystack_Callable returned.

**Validates: Requirements 3.6, 3.7, 5.5, 9.3**

### Property 3: Dependency failures never produce CONFIRMED or an error

For any input on a Paystack route where the Paystack_Callable raises or returns a value that is not a `PaystackResult`, `run_check` continues the check with the Unavailable_Paystack_Result, and the verdict code is not `CONFIRMED`.

**Validates: Requirements 3.8, 3.9, 5.5**

### Property 4: The verdict comes only from the engine (model-based)

For any inputs, with any network answer and any explainer, `CheckResult.verdict` equals the `verdict` of `decide_with_notes(merged, paystack_result, lookup, alert_text=...)` called directly with the same merged alert, Paystack_Result and LookupResult. `CheckResult.risk_notes` equals the `risk_notes` of that Decision, and `CheckResult.reply` equals `build_reply` called directly with the same explainer. The merged alert here is the one after the extra route flags were added. This property covers every path except the Safe_Fallback_Result and the unreadable-image path.

**Validates: Requirements 1.4, 1.5, 4.10, 5.1, 5.2, 5.3, 7.8**

### Property 5: Replies for unconfirmed verdicts end with the reminder

For any inputs whose verdict code is `NOT_FOUND`, `SUSPICIOUS` or `UNVERIFIED`, including the Safe_Fallback_Result but excluding the unreadable-image path (Property 18), `reply` ends with the Check_Reminder, and `CheckResult.verdict.code` is never changed after `decide_with_notes` returns.

**Validates: Requirements 5.4, 7.4, 9.5**

### Property 6: Merge keeps text values first, fills gaps from the screenshot

For any two `ParsedAlert` values `text_alert` and `image_alert` and any `sender_id`, `merge_alerts` gives, for each field except `red_flags`, `sender_id` and `screenshot_phash`, the text value when it is not None, else the screenshot value. `screenshot_phash` equals the screenshot alert's value (None when there is no screenshot alert). `sender_id` equals the argument when it is a string, else None. With only one source, the merged alert equals that source apart from `sender_id`. Both inputs, including their `red_flags` lists, equal deep copies taken before the call.

**Validates: Requirements 2.3, 2.4, 2.5, 2.7, 2.8, 2.12, 9.4**

### Property 7: Merged red flags are the ordered union

For any two lists of red flag codes, the merged `red_flags` holds every code from either list exactly once, holds known codes in `FLAG_ORDER` order before any other codes, and holds `SCREENSHOT_EDIT_SIGNS` and `TRANSFER_REQUEST_WORDING` whenever either list holds them.

**Validates: Requirements 2.6, 9.4**

### Property 8: Sources are read once when, and only when, usable

For any `text` and `image_bytes` values, `parse_sms_alert` is called exactly once when the text is a string with a non-whitespace character and not at all otherwise, and `reader.read` is called exactly once when `image_bytes` is non-empty `bytes` and not at all otherwise. When neither is usable, the result is the Safe_Fallback_Result and the Paystack_Callable, network and explainer receive no call.

**Validates: Requirements 2.1, 2.2, 2.9**

### Property 9: Signals carry the merged alert and no payer data

For any merged alert with an integer `amount_kobo`, any `now` (naive or aware) and any `merchant_category`, the Signals passed to `safe_lookup` has `check_id` equal to the result's `check_id`; `checked_at` equal to `now` as ISO 8601 text at offset `+01:00` naming the same instant (a naive `now` read as Lagos time); `amount_kobo`, `claimed_bank`, `sender_id`, `claimed_reference`, `screenshot_phash` and `red_flags` equal to the merged alert's values; `currency` "NGN"; `channel` "sms" when the text is usable and "screenshot" otherwise; and all three payer hash fields None.

**Validates: Requirements 4.1, 4.2, 4.3, 4.4, 4.5**

### Property 10: Merchant category is trimmed or defaults to "other"

For any `merchant_category` value, the Signals `merchant_category` equals the value stripped of surrounding whitespace when it is a string that is not empty after stripping, and equals "other" otherwise.

**Validates: Requirements 4.6**

### Property 11: Reports follow the verdict and reuse the lookup Signals

For any inputs, `safe_report` is called exactly once, after the reply is built, when Signals were built and the verdict code is `NOT_FOUND`, `SUSPICIOUS` or `UNVERIFIED`, and is not called when the code is `CONFIRMED`, when no Signals were built, or on the Safe_Fallback_Result or unreadable-image path. The Signals passed to `safe_report` is the same object, with the same `check_id`, as the one passed to `safe_lookup`, and the reported verdict has `owner_outcome` "unknown".

**Validates: Requirements 6.1, 6.2, 6.3, 6.6, 6.7, 13.4**

### Property 12: No amount means no network traffic

For any inputs where the merged alert has no integer `amount_kobo`, `run_check` calls neither `safe_lookup` nor `safe_report`, and the engine receives a LookupResult with `network_available` False, `matched` False and an empty `matches` list. The same holds when the Signals builder raises.

**Validates: Requirements 4.8, 4.9**

### Property 13: Hints are parsed by item type

For any list of items joined with commas and any whitespace around them, `parse_hints` puts every item that is exactly four digits into `last4`, every other item of at least three characters (after trimming and squeezing) into `fragments` in lower case, and drops blank and shorter items. A non-string input gives hints that are not set.

**Validates: Requirements 11.1, 11.2, 11.3, 11.4, 11.5, 16.1**

### Property 14: The route follows the hints and the reference

For any `ParsedAlert`, any `MerchantHints` and any prefixes, `decide_route` follows the rule table in "Routing module": with hints set and the beneficiary shown and matching it returns `use_paystack` True, no flags, `ghost_allowed` equal to `shaped` and `drop_reference` equal to "reference present and not shaped"; with hints set and the beneficiary shown and not matching it returns `use_paystack` False, `["BENEFICIARY_NOT_MERCHANT"]`, `ghost_allowed` False and `drop_reference` False, whether or not a reference exists; and otherwise `use_paystack` and `ghost_allowed` both equal to `shaped`, no flags and `drop_reference` False. A `session_id` never changes the result. With hints not set, the flag list is always empty. A model-based test compares `decide_route` with a plain restatement of this table.

**Validates: Requirements 11.6, 11.7, 11.8, 11.9, 11.10, 11.11, 11.12, 11.13, 16.2**

### Property 15: No Paystack route never gives CONFIRMED or NOT_FOUND

For any inputs for which `decide_route` returns `use_paystack` False, the Paystack_Callable receives no call and the verdict code is never `CONFIRMED`. When the used-payment ledger did not report the reference as used, `CheckResult.paystack_result` is the Unavailable_Paystack_Result and the verdict code is `SUSPICIOUS` when the merged alert has a red flag and `UNVERIFIED` otherwise, never `NOT_FOUND`. A network match can turn `UNVERIFIED` into `SUSPICIOUS` and nothing else. When the ledger reported the reference as used, `CheckResult.paystack_result` is the Ledger_Result and the verdict code is `NOT_FOUND`, on any route.

**Validates: Requirements 12.5, 12.6, 12.12, 12.13, 12.19, 16.3**

### Property 16: A screenshot-only check is CONFIRMED only through Paystack

For any check with a usable image and no usable text, the verdict code is `CONFIRMED` only when the Paystack_Callable was called on a Paystack route and returned a result with `status` "CONFIRMED".

**Validates: Requirements 12.10, 16.4**

### Property 17: A beneficiary mismatch adds the flag and makes no Paystack call

For any inputs with hints set and a beneficiary shown that does not match, `CheckResult.parsed.red_flags` holds BENEFICIARY_NOT_MERCHANT once, the Paystack_Callable receives zero calls even when a `claimed_reference` exists, and the verdict code is `SUSPICIOUS`. With hints not set, BENEFICIARY_NOT_MERCHANT never appears in `red_flags` unless the parser or the reader put it there, and in the tests the sources never do.

**Validates: Requirements 12.6, 12.7, 12.8, 16.5, 16.6**

### Property 18: An image with no payment details gets the fixed reply

For any reader result with no payment details (including a raise or junk) and no usable text, the CheckResult has verdict code `UNVERIFIED`, `reply` exactly the Unreadable_Image_Reply, empty `risk_notes`, and the Paystack_Callable, network and explainer receive no call. With usable text and a usable image, the check is run as before.

**Validates: Requirements 13.1, 13.2, 13.3, 13.4, 13.5, 13.6, 16.9**

### Property 19: The explainer never changes the reply

For any explainer (text, non-string or raising), the `reply` of a check equals the `reply` of the same check run with `TemplateExplainer`, and the explainer receives no call.

**Validates: Requirements 14.1, 14.2, 14.5, 16.8**

### Property 20: Day and time words appear only inside Risk_Notes

For any inputs, after the text of each Risk_Note of the same CheckResult is removed from the `reply`, the remaining text holds no Day_Time_Word. A reply therefore holds such a word only when a Risk_Note (for example the weekend note) holds it.

**Validates: Requirements 16.7**

### Property 21: Merge covers the new fields

For any two `ParsedAlert` values, `merge_alerts` gives for each of `beneficiary_bank`, `beneficiary_name`, `beneficiary_account_last4`, `status_text` and `session_id` the text value when it is not None, else the screenshot value.

**Validates: Requirements 2.13, 16.10**

### Property 22: Hints stay out of results and logs

For any hints text, no part of it appears in the string form of the CheckResult, in captured log output, or in the Signals passed to the network.

**Validates: Requirements 12.9, 16.14**

### Property 23: Prefixes are parsed and matched by the definition

For any text, `parse_prefixes` returns the trimmed, non-blank, lower-case items in order, or `("gc-",)` when none is left or the input is not a string, and gives the same result whatever the letter case or surrounding whitespace. For any reference and any prefixes, `is_paystack_shaped` is true exactly when the reference is a non-blank string whose trimmed lower-case form starts with a prefix (a model-based check against a plain restatement). A non-string reference or empty prefixes give false.

**Validates: Requirements 17.1, 17.2, 17.3, 17.4, 17.5, 16.21**

### Property 24: A non-Paystack-shaped reference never gives GHOST without the ledger

For any check whose `claimed_reference` is not Paystack-shaped, with any hints, any Paystack_Callable answer (including a checked `NOT_FOUND`) and any network answer, the verdict code is not `NOT_FOUND` unless the ledger reported the reference as used.

**Validates: Requirements 12.11, 12.17, 16.19**

### Property 25: A non-Paystack-shaped reference is never passed to the Paystack_Callable

For any check whose `claimed_reference` is not Paystack-shaped, every alert received by a recording Paystack_Callable has `claimed_reference` None, and the reference text appears in no argument of any call.

**Validates: Requirements 12.15, 17.10, 16.20**

### Property 26: A Paystack-shaped reference that Paystack does not find gives GHOST

For any alert with a Paystack-shaped `claimed_reference`, with no hints or matching hints, and a Paystack_Callable that answers a checked `NOT_FOUND`, the verdict code is `NOT_FOUND`, and the callable received the alert with the reference intact.

**Validates: Requirements 12.11, 12.16, 16.18**

### Property 27: A ghost-blocked miss is judged on the alert alone

For any check on a Paystack route with `ghost_allowed` false and a Paystack_Callable that answers a `NOT_FOUND` other than the already-used one, `CheckResult.paystack_result` is the Unavailable_Paystack_Result and the verdict code is `SUSPICIOUS` when the merged alert has a red flag and `UNVERIFIED` otherwise. A CONFIRMED answer on the same route is passed on unchanged and gives `CONFIRMED`.

**Validates: Requirements 12.12, 12.13, 12.17, 12.18**

## Error Handling

| Situation | Handling |
|---|---|
| Neither text nor image is usable | Safe_Fallback_Result at once. No Paystack, network or explainer call (Requirement 2.9). |
| `reader.read` raises or returns a non-`ParsedAlert` | Treated as an empty `ParsedAlert`. The check continues. One log line with the step name and exception type (Requirement 2.10). |
| Paystack_Callable raises or returns a non-`PaystackResult` | `_UNAVAILABLE` is used. The check continues (Requirements 3.8, 3.9). |
| `PAYSTACK_SECRET_KEY` unset or empty | `make_paystack_verify` passes None, and `verify` returns UNAVAILABLE with no network call (Requirement 3.4). |
| No integer `amount_kobo`, or the Signals builder raises | No Signals, an empty LookupResult, no report (Requirements 4.8, 4.9). |
| `safe_lookup` raises (it should not) | Falls under the unhandled-error rule, so the Safe_Fallback_Result is returned. |
| `safe_report` raises | The error is discarded. The finished result is returned (Requirement 6.5). |
| Explainer raises or returns bad text | Handled inside `build_reply`, which falls back to the reasons and still enforces the Check_Reminder. |
| Any other exception | Safe_Fallback_Result with the Merged_Alert if it exists, else an empty `ParsedAlert` (Requirements 7.2, 7.5). |
| Hints variable unset, empty or only unusable items | Hints are not set. Only the reference rule applies (Requirement 11.13). |
| Prefixes variable unset, blank or not a string | `parse_prefixes` returns the default prefix `gc-` (Requirement 17.2). |
| Paystack answers `NOT_FOUND` but `ghost_allowed` is false | The result is replaced by `_UNAVAILABLE` and the alert is judged alone (Requirement 12.17). |
| `used_references.is_used` raises in the pipeline's own ledger check | Logged by step name and exception type. `_UNAVAILABLE` is used and Paystack is not called (Requirement 12.20). |
| `parse_hints` or `decide_route` raises (they should not) | Falls under the unhandled-error rule, so the Safe_Fallback_Result is returned (Requirement 12.14). |
| Image with no payment details, no usable text | `_unreadable_image_result`. No other call is made (Requirement 13). |
| `used_references.is_used` raises (inside `verify`) | `verify` returns UNAVAILABLE. The check continues and the verdict is not CONFIRMED (Requirement 10.3). |
| `used_references.mark_used` raises | The error is discarded and logged by step name and exception type. The CONFIRMED result is returned unchanged (Requirement 10.5). |

The Safe_Fallback_Result never says money arrived (UNVERIFIED, `paystack_checked` False). It has the reply `The check could not be completed. Check your own bank app before releasing goods.`

Secrets and privacy: the key lives only inside the Paystack_Callable. Logs hold only the step name and the exception type. The image bytes are used only for the read and are not kept.

## Testing Strategy

Property-based testing applies because `run_check` and `merge_alerts` are logic over a large input space, and every dependency can be replaced by an in-memory fake. Library: Hypothesis (already used in `tests/`). No property-based testing is built from scratch. Test file: `tests/test_pipeline.py`. All tests use synthetic data only, set `PATTERN_NETWORK=off`, make no network call, no AI call and no live Paystack call, and need no real key.

**Property tests** (Requirements 9.2 to 9.5):

- One Hypothesis test for each of Properties 1 to 27, each with at least 100 examples (`@settings(max_examples=100)` or more).
- Each test carries the tag comment `Feature: check-pipeline, Property N: <property text>`.
- Fakes, defined at the top of the file:
  - `RecordingReader`: counts calls, returns a given `ParsedAlert`, or raises, or returns junk.
  - `FakePaystack`: returns a given object (a `PaystackResult`, junk, or raises) and records its arguments.
  - `RecordingNetwork`: a `PatternNetwork` that records the Signals from `lookup_patterns` and the calls to `report_pattern`, returns a given `LookupResult`, and can raise. Tests that read `safe_report` calls wait for the background thread with a short `threading.Event`, so they stay fast and deterministic.
  - `FakeExplainer` (from the engine) and a few small explainers that return arbitrary text, return a non-string, or raise.
- Generators: `ParsedAlert` built from optional kobo integers, short text, naive `datetime`, and flag subsets (including `TRANSFER_REQUEST_WORDING` and unknown codes); text values that are strings (blank and non-blank), None and other types; bytes values that are empty, non-empty, None and other types; `now` as naive and aware datetimes at several offsets, plus junk; `merchant_category` as text, blank text, None and other types. `PaystackResult` values are built only in the shapes that `paystack.verify` can return (`CONFIRMED` always with `checked` True, `NOT_FOUND` with `checked` True or False, `UNAVAILABLE`).

**Routing, unreadable-image and fixed-reply tests** (Requirement 16). Properties 13 to 22 each get their own file, in the same style as Properties 1 to 12. Routing tests need no reader or network. Check-level tests pass hints through the `merchant_hints` argument, and one example sets `MERCHANT_ACCOUNT_HINTS` with `monkeypatch` to show the call-time read. Day and time words are found with a whole-word, case-insensitive regex over the Day_Time_Word list.

Regression examples use field values only. Each builds a `ParsedAlert` through `FakeScreenshotReader` or the parser, with synthetic values and no image file and no person or company name:

| Case | Field values | Hints | Expected |
|---|---|---|---|
| A | amount text "N3,300,000.00", status "Transfer Request Successful", a beneficiary last-4 or name fragment that is not in the hints, no reference | set | `amount_kobo` 330000000, flags TRANSFER_REQUEST_WORDING and BENEFICIARY_NOT_MERCHANT, verdict `SUSPICIOUS` |
| B | 80000000 kobo, a Paystack-style `claimed_reference`, the same status, a beneficiary that does not match | set | verdict `SUSPICIOUS`, both flags, zero Paystack calls |
| C | bank-style SMS with a balance line, no red flags, no reference | none | verdict `UNVERIFIED`, reply holds no Day_Time_Word |
| D | genuine-looking bank SMS with a balance line, an ordinary bank reference (for example 12 digits), no beneficiary, no red flags | none, default prefixes | verdict `UNVERIFIED`, zero Paystack calls |
| E | alert with a reference starting `GC-` that the fake Paystack answers with a checked `NOT_FOUND` | none | verdict `NOT_FOUND` (GHOST), the callable received the reference |

Cases D and E are the regression examples (a) and (b) of Requirement 16.17 and 16.18. Further examples: `ref_prefixes` overriding a different `PAYSTACK_REF_PREFIXES` value; a matching-beneficiary alert with an ordinary bank reference, where the callable receives `claimed_reference` None and a miss gives `UNVERIFIED` or `SUSPICIOUS` by flags; a used ordinary bank reference giving `NOT_FOUND` with no Paystack call.

**Example tests** (Requirements 9.6 to 9.10):

- One run for each verdict path: CONFIRMED with no report call; NOT_FOUND; SUSPICIOUS from red flags; UNVERIFIED; a screenshot and text merge; a network match that turns UNVERIFIED into SUSPICIOUS (5.6) and the same alert without a match giving UNVERIFIED (5.7).
- `safe_report` called once for each non-CONFIRMED code and not for CONFIRMED.
- Defaults: `run_check` with no keyword arguments, `PATTERN_NETWORK=off`, gives a valid result (1.6, 9.8).
- Call order: a shared recorder shows read, Paystack, lookup, then report (1.7). Arguments to the Paystack_Callable are the merged alert and the same `now` object (3.1, 3.10).
- Failure paths: a dependency that raises and reaches the Safe_Fallback_Result with the fixed values and reply (7.3 to 7.7); no usable text or image; an unreadable screenshot; a Paystack_Callable that raises; an UNAVAILABLE `PaystackResult` passed on unchanged (3.7); a slow `report_pattern` that does not delay the return (6.4); a `report_pattern` that raises (6.5).
- Risk notes: a Friday-afternoon `alert_time` and an `alert_text` mentioning a rider both appear in `CheckResult.risk_notes`.
- Flags: `SCREENSHOT_EDIT_SIGNS` and `TRANSFER_REQUEST_WORDING` survive the merge.
- `make_paystack_verify`: with a fake `http` function and an obviously fake test key set through `monkeypatch`, the Authorization header carries the key; with the variable unset or empty, no `http` call is made and the result is UNAVAILABLE (3.2 to 3.4).
- Secret key: with a fake key set, the key text is absent from the `CheckResult` (as text), from captured log output (`caplog`) and from the text of an error raised by a failing dependency (3.5, 9.10).

**Smoke checks:**

- The source of `pipeline.py` holds no AI model name, AI client import, HTTP library or socket import, `open(` call, float arithmetic on money, or secret (1.8, 8.4, 8.5, 8.7).
- `run_check` has the parameter order in Requirement 1.1.
- No module-level name in `pipeline.py` holds image bytes (8.3).

Because the pattern-network-hook and verdict-engine modules are not built yet, the pipeline tests can run only after those specs' tasks are done (see the implementation order).

## Suggested Implementation Order

Do this only after `pattern_network.py` (with `build_signals`) and the verdict engine exist.

1. **Skeleton and fixed pieces.** Create `src/ghost_credit/pipeline.py` with imports, constants, `CheckResult`, `_UNAVAILABLE`, `_log_failure`, `_safe_fallback`, `make_paystack_verify`, `_lagos_iso` and `_clean_category`.
   - Tests: fallback shape example; `make_paystack_verify` examples; Property 10. Requirements 3.2 to 3.5, 4.6, 7.3 to 7.7.
2. **Read and merge.** Add `_text_usable`, `_image_usable`, `_read_text`, `_read_image`, `merge_alerts` and `_merge_flags`.
   - Tests: Properties 6 and 7; unreadable-screenshot example. Requirements 2.1 to 2.8, 2.10 to 2.12.
3. **Paystack and network steps.** Add `_check_paystack`, `_build_signals`, the empty-lookup constant and `_report`.
   - Tests: Paystack failure examples; Properties 9 and 12; Signals builder failure example. Requirements 3.1, 3.6 to 3.10, 4.1 to 4.9.
4. **Wire `run_check`.** Add defaults, the source step, the outer guard, `decide_with_notes`, `build_reply`, the report call and the result.
   - Tests: Properties 1 to 5, 8 and 11; the verdict-path, call-order, default and report examples. Requirements 1, 2.9, 5, 6, 7.
5. **Smoke checks and secrets.** Add the source scan, the parameter-order check and the secret-key and log-capture example.
   - Requirements 1.8, 3.5, 8, 9.10.
6. **Checkpoint.** Run the whole suite with `PATTERN_NETWORK=off` and fix any failure. Requirement 9.8.
7. **Routing module (addition).** Create `routing.py` and its tests (Properties 13 and 14). Requirement 11.
8. **Merge and route in `run_check` (addition).** Check the new fields in the merge (Property 21), add the route step, the extra flags and the no-route Paystack skip, then the `merchant_hints` parameter (Properties 15, 16, 17, 22). Requirements 2.13, 12.
9. **Unreadable image and fixed replies (addition).** Add the early return, then make the WhatsApp handler pass `TemplateExplainer` (Properties 18, 19, 20). Requirements 13, 14.
10. **Deploy variable (addition).** Add `MERCHANT_ACCOUNT_HINTS` to the deploy script and `.env.example`. Requirement 15.
11. **Regression cases and checkpoint.** Cases A, B and C, then the full suite. Requirement 16.
12. **Paystack-shaped references (refinement).** Add `parse_prefixes`, `is_paystack_shaped` and the `Route` record to `routing.py` (Properties 14 and 23). Then add `ref_prefixes`, `_resolve_paystack` with the ledger pre-check, the reference drop and the ghost gate to `pipeline.py` (Properties 24 to 27). Then add `PAYSTACK_REF_PREFIXES` to the deploy script and `.env.example`. Then update the earlier tests that sent any non-blank reference to Paystack, add regression cases D and E, and run the full suite. Requirements 11, 12, 15, 16, 17.

## Open Points

- **Signals builder name and arguments.** The hook design and tasks name no function. This design expects `build_signals` with the keyword-only arguments listed above. The hook code (task 5.2) must match, or the hook design must be updated and the one call in `pipeline.py` changed.
- **`TRANSFER_REQUEST_WORDING` is not in `RED_FLAG_CODES` yet.** `parser.py` lists six codes. The pipeline keeps the code during the merge through its own `FLAG_ORDER`, so nothing is lost. The parser spec or code should add it.
- **Outdated docstring in `paystack.py`.** It says the verdict engine has its own `PaystackResult`. It does not, so the docstring needs a fix in a later code change.
- **Signals and the new flag code.** The merged alert can now carry BENEFICIARY_NOT_MERCHANT or CONTAINS_LINK, and these go into `Signals.red_flags`. If the pattern-network hook validates flag codes against its own list, that list must hold both codes.
- **Default prefix and real Paystack references.** Paystack's own generated references are not guaranteed to start with `GC-`. The default fits our test payments and fixtures. A shop that uses other references sets `PAYSTACK_REF_PREFIXES`. Until it does, a missing payment with another reference gives no GHOST and the alert is judged alone.
- **Prefix value is not secret.** `PAYSTACK_REF_PREFIXES` is shown by name only in the deploy plan, like `MERCHANT_ACCOUNT_HINTS`, because the plan lists no values.
- **Ledger key.** The ledger check uses the claimed reference, and `mark_used` still records the Paystack `matched_reference`. A claimed reference that differs from the matched one (for example after a reference drop) is not caught by the pre-check, only by the check inside `verify`.
- **Hints text is secret-like.** `MERCHANT_ACCOUNT_HINTS` holds account details of the shop. It is read at call time, kept in local variables and never logged. The deploy plan hides its value (Requirement 15.3).
- **Callers.** `lab_router.py` already passes `TemplateExplainer`. `whatsapp.py` currently resolves an AI explainer through `get_explainer`, so a task changes it (Requirement 14.3). Because `build_reply` ignores the explainer, this makes the intent explicit and stops the AI object from being built.
- **Network hook is not built.** `src/ghost_credit/pattern_network.py` and the verdict engine do not exist yet, so no pipeline code or test can run until they do.
