# Implementation Plan: check-pipeline

## Overview

Implement `src/ghost_credit/pipeline.py` in Python 3.11 or newer. It holds `run_check`, `merge_alerts`, `make_paystack_verify`, `CheckResult` and small private helpers. The module only wires existing parts together. It holds no verdict rules and no AI call. Work follows the design's implementation order: skeleton and fixed pieces, read and merge, Paystack and network steps, wiring `run_check`, smoke checks and secrets, then a final checkpoint.

### Dependencies that must exist first

Do not start this plan until these parts exist and their tests pass:

- **`src/ghost_credit/pattern_network.py`**, built by the `pattern-network-hook` tasks. It must export `PatternNetwork`, `NoopPatternNetwork`, `Signals`, `Verdict`, `LookupResult`, `ReportReceipt`, `safe_lookup` and `safe_report`. It must also export the public Signals builder named `build_signals`, which is `pattern-network-hook` task 5.2. `build_signals` takes the keyword-only arguments listed in the "Signals builder contract" of `design.md`. If task 5.2 uses a different name or argument list, change the one import and the one call in `pipeline.py` to match.
- **`src/ghost_credit/verdict.py`**, built by the `verdict-engine` tasks. It must export `decide_with_notes`, `Decision`, `Explainer`, `TemplateExplainer`, `build_reply` and `CHECK_REMINDER`.
- **The `TRANSFER_REQUEST_WORDING` flag in `src/ghost_credit/parser.py`.** `RED_FLAG_CODES` must hold this code (the parser currently lists six codes). Until it does, `pipeline.py` keeps the code through its own `FLAG_ORDER`, so the merge loses nothing, but the parser change is still a dependency of this plan.

Tasks 7 to 12 (the routing update) also need these updated parts:

- **`parser.py`** with the `ParsedAlert` fields `beneficiary_bank`, `beneficiary_name`, `beneficiary_account_last4`, `status_text` and `session_id`, and the codes `CONTAINS_LINK` and `BENEFICIARY_NOT_MERCHANT`.
- **`screenshot.py`** with `has_payment_details(alert)`.
- **`verdict.py`** with the fixed-text `build_reply`, which ignores its `explainer` argument.

Already built and used as they are: `parser.py` (`parse_sms_alert`, `ParsedAlert`, `RED_FLAG_CODES`), `screenshot.py` (`ScreenshotReader`, `FakeScreenshotReader`) and `paystack.py` (`verify`, `PaystackResult`).

### Test files

Each correctness property has its own test file, named `tests/test_pipeline_property_NN_<short_name>.py`. Shared fakes live in `tests/pipeline_fakes.py`. All tests use synthetic data, make no network call, no AI call and no live Paystack call, and run with `PATTERN_NETWORK=off`.

## Tasks

- [x] 1. Skeleton and fixed pieces of `pipeline.py`
  - [x] 1.1 Create `src/ghost_credit/pipeline.py` with constants, types and fixed helpers
    - Add imports, the constants `FALLBACK_REASON`, `UNAVAILABLE_REASON`, `DEFAULT_CATEGORY` and `LAGOS`, and import `CHECK_REMINDER` from `ghost_credit.verdict`
    - Add the frozen `CheckResult` dataclass with the fields `check_id`, `parsed`, `paystack_result`, `verdict`, `reply` and `risk_notes`
    - Add the `_UNAVAILABLE` module constant, `_log_failure(step, exc)` (logs only the step name and the exception type name), and `_safe_fallback(check_id, parsed)` built from fixed values with a new `Verdict` and `reasons` list on each call
    - Add `make_paystack_verify(http=None)`, which reads `PAYSTACK_SECRET_KEY` at call time, turns an empty value into None and calls `paystack.verify`
    - Add `_lagos_iso(now)` and `_clean_category(value)`
    - Add short plain-English docstrings and type hints
    - _Requirements: 3.2, 3.3, 3.4, 3.5, 4.2, 4.6, 7.3, 7.4, 7.5, 7.6, 7.7, 8.1, 8.2, 8.4, 8.5_

  - [x]* 1.2 Create the shared test fakes in `tests/pipeline_fakes.py`
    - Add `RecordingReader` (counts calls, returns a given `ParsedAlert`, raises or returns junk), `FakePaystack` (returns a given object or raises, records its arguments), `RecordingNetwork` (records Signals from `lookup_patterns` and calls to `report_pattern`, returns a given `LookupResult`, can raise) and small explainers that return text, return a non-string or raise
    - Add a helper that waits for the background report thread with a short `threading.Event`
    - Add Hypothesis generators for `ParsedAlert`, text, sender, bytes, `now`, `merchant_category` and `PaystackResult` shapes that `paystack.verify` can return
    - Use synthetic data only and obviously fake test keys
    - _Requirements: 9.1, 9.11_

  - [x]* 1.3 Write example tests for the fallback shape and `make_paystack_verify`
    - Create `tests/test_pipeline_fallback_examples.py`: the fallback has code `UNVERIFIED`, `decided_by` "rules", `paystack_checked` False, `owner_outcome` "unknown", `reasons` equal to `[FALLBACK_REASON]`, the reply `FALLBACK_REASON + " " + CHECK_REMINDER`, the unavailable `paystack_result` and empty `risk_notes`; two calls return separate `Verdict` and `reasons` objects
    - Create `tests/test_pipeline_paystack_helper_examples.py`: with a fake `http` function and a fake test key set through `monkeypatch`, the Authorization header carries the key; with the variable unset or empty, no `http` call is made and the result is UNAVAILABLE
    - _Requirements: 3.2, 3.3, 3.4, 7.3, 7.4, 7.5, 7.6, 7.7, 9.9_

  - [x]* 1.4 Write property test for the merchant category
    - Create `tests/test_pipeline_property_10_merchant_category.py`
    - **Property 10: Merchant category is trimmed or defaults to "other"**
    - **Validates: Requirements 4.6**

- [x] 2. Read the sources and merge them
  - [x] 2.1 Add the source helpers and `merge_alerts` to `pipeline.py`
    - Add `_text_usable`, `_image_usable`, `_read_text` and `_read_image` (one call each; `_read_image` returns an empty `ParsedAlert` when the reader raises or returns a non-`ParsedAlert`, logs only the step name and exception type, and keeps no reference to the bytes)
    - Add the pure `merge_alerts(text_alert, image_alert, sender_id)` that uses `dataclasses.fields(ParsedAlert)`, takes the text value first, fills gaps from the screenshot, sets `screenshot_phash` from the screenshot alert and sets `sender_id` from the argument when it is a string
    - Add `_merge_flags(a, b)` and `FLAG_ORDER` (`RED_FLAG_CODES` plus `TRANSFER_REQUEST_WORDING` when missing), keeping each code once, known codes first, other string codes in first-seen order, and ignoring non-strings
    - Leave both input alerts and their `red_flags` lists unchanged
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 2.7, 2.8, 2.10, 2.11, 2.12, 8.3_

  - [x]* 2.2 Write property test for the merge
    - Create `tests/test_pipeline_property_06_merge_alerts.py`
    - **Property 6: Merge keeps text values first, fills gaps from the screenshot**
    - **Validates: Requirements 2.3, 2.4, 2.5, 2.7, 2.8, 2.12, 9.4**

  - [x]* 2.3 Write property test for merged red flags
    - Create `tests/test_pipeline_property_07_merge_flags.py`
    - **Property 7: Merged red flags are the ordered union**
    - **Validates: Requirements 2.6, 9.4**

  - [x]* 2.4 Write example tests for reading and merging
    - Create `tests/test_pipeline_merge_examples.py`: a text and screenshot merge with known values, an unreadable screenshot (reader raises, reader returns junk) giving an empty screenshot alert and a continued check, and `SCREENSHOT_EDIT_SIGNS` and `TRANSFER_REQUEST_WORDING` surviving the merge
    - _Requirements: 2.3, 2.6, 2.10, 9.6, 9.9_

- [x] 3. Paystack and network steps
  - [x] 3.1 Add `_check_paystack` to `pipeline.py`
    - Call `paystack_verify(parsed, now)` once with `now` unchanged and no secret key
    - Return `_UNAVAILABLE` when the callable raises (log step name and exception type) or returns a non-`PaystackResult`
    - Otherwise return the same object unchanged, including UNAVAILABLE and unchecked results
    - _Requirements: 3.1, 3.6, 3.7, 3.8, 3.9, 3.10_

  - [x] 3.2 Add `_build_signals`, the empty lookup constant and `_report` to `pipeline.py`
    - Add `_EMPTY_LOOKUP` as `LookupResult(network_available=False, matched=False, matches=[])`, built fresh or treated as read-only
    - Add `_build_signals(check_id, merged, text, image_bytes, merchant_category, now)` that returns None when `amount_kobo` is not an integer (a `bool` does not count), sets `channel` "sms" when the text is usable and "screenshot" otherwise, fills the fields as the design says and passes no payer values to `build_signals`
    - Return None after a log line (step name and exception type only) when building fails
    - Add `_report(network, verdict, signals)` that wraps `safe_report` in try/except and discards any error
    - _Requirements: 4.1, 4.2, 4.3, 4.4, 4.5, 4.6, 4.8, 4.9, 6.5, 6.6, 6.7_

  - [x]* 3.3 Write property test for the Signals fields
    - Create `tests/test_pipeline_property_09_signals_fields.py`
    - **Property 9: Signals carry the merged alert and no payer data**
    - **Validates: Requirements 4.1, 4.2, 4.3, 4.4, 4.5**

  - [x]* 3.4 Write property test for no network traffic without an amount
    - Create `tests/test_pipeline_property_12_no_amount_no_network.py`
    - **Property 12: No amount means no network traffic**
    - **Validates: Requirements 4.8, 4.9**

  - [x]* 3.5 Write example tests for Paystack and Signals failures
    - Create `tests/test_pipeline_paystack_network_examples.py`: a Paystack callable that raises gives the Unavailable_Paystack_Result and a continued check; a callable that returns junk does the same; an UNAVAILABLE `PaystackResult` is passed on unchanged; the callable receives the merged alert and the same `now` object; a `build_signals` that raises gives an empty `LookupResult`, no lookup and no report
    - _Requirements: 3.1, 3.7, 3.8, 3.9, 3.10, 4.8, 4.9, 9.9_

- [x] 4. Wire `run_check`
  - [x] 4.1 Add `run_check` to `pipeline.py`
    - Use the signature `run_check(text, sender_id, image_bytes, merchant_category, now, *, reader=None, paystack_verify=None, network=None, explainer=None)` and set `check_id` to a new UUID version 4 string
    - Replace each None keyword argument with its default: `FakeScreenshotReader()`, `make_paystack_verify()`, `NoopPatternNetwork()` and `TemplateExplainer()`
    - Put the steps inside one outer try: sources, merge, Paystack, Signals and `safe_lookup`, `decide_with_notes(merged, paystack_result, lookup, alert_text=text if isinstance(text, str) else None)`, `build_reply(decision.verdict, merged, explainer, decision.risk_notes)`
    - Return `_safe_fallback` with no Paystack, network or explainer call when neither source is usable, and from the `except` branch for any other unhandled error
    - Call `_report` once, after the reply is built, when Signals were built and the verdict code is not `CONFIRMED`, inside its own try so a report failure never replaces the result
    - Read the verdict code only from the Decision, and copy `risk_notes` as a list of strings
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7, 1.8, 2.9, 4.7, 4.10, 5.1, 5.2, 5.3, 5.4, 5.5, 6.1, 6.2, 6.3, 6.4, 7.1, 7.2, 7.8_

  - [x]* 4.2 Write property test for totality
    - Create `tests/test_pipeline_property_01_total.py`
    - **Property 1: Run_Check is total and returns a valid result**
    - **Validates: Requirements 1.2, 1.3, 7.1, 7.2, 9.2**

  - [x]* 4.3 Write property test for CONFIRMED matching the engine
    - Create `tests/test_pipeline_property_02_confirmed_matches_engine.py`
    - **Property 2: CONFIRMED matches the engine, and the result passes through**
    - **Validates: Requirements 3.6, 3.7, 5.5, 9.3**

  - [x]* 4.4 Write property test for dependency failures
    - Create `tests/test_pipeline_property_03_dependency_failures.py`
    - **Property 3: Dependency failures never produce CONFIRMED or an error**
    - **Validates: Requirements 3.8, 3.9, 5.5**

  - [x]* 4.5 Write property test for the verdict coming only from the engine
    - Create `tests/test_pipeline_property_04_verdict_from_engine.py`
    - **Property 4: The verdict comes only from the engine (model-based)**
    - **Validates: Requirements 1.4, 1.5, 4.10, 5.1, 5.2, 5.3, 7.8**

  - [x]* 4.6 Write property test for the reminder on unconfirmed replies
    - Create `tests/test_pipeline_property_05_reminder.py`
    - **Property 5: Replies for unconfirmed verdicts end with the reminder**
    - **Validates: Requirements 5.4, 7.4, 9.5**

  - [x]* 4.7 Write property test for reading sources once
    - Create `tests/test_pipeline_property_08_sources_read_once.py`
    - **Property 8: Sources are read once when, and only when, usable**
    - **Validates: Requirements 2.1, 2.2, 2.9**

  - [x]* 4.8 Write property test for reports
    - Create `tests/test_pipeline_property_11_reports.py`
    - **Property 11: Reports follow the verdict and reuse the lookup Signals**
    - **Validates: Requirements 6.1, 6.2, 6.3, 6.6, 6.7**

  - [x]* 4.9 Write example tests for the verdict paths
    - Create `tests/test_pipeline_verdict_examples.py`: the CONFIRMED path with no report call; the NOT_FOUND path; the SUSPICIOUS path with red flags; the UNVERIFIED path; a screenshot and text merge through `run_check`; a network match that turns UNVERIFIED into SUSPICIOUS (5.6) and the same alert without a match giving UNVERIFIED (5.7)
    - Show that `safe_report` is called once for each non-CONFIRMED code and not for CONFIRMED
    - _Requirements: 5.4, 5.6, 5.7, 6.1, 6.2, 9.6, 9.7_

  - [x]* 4.10 Write example tests for order, failures, reports and risk notes
    - Create `tests/test_pipeline_run_examples.py`: call order is read, Paystack, lookup, report; a raising dependency reaches the fallback; no usable text or image gives the fallback with no Paystack, network or explainer call; a slow `report_pattern` does not delay the return; a `report_pattern` that raises leaves the result unchanged; `risk_notes` filled from a Friday-afternoon alert and from an `alert_text` mentioning a rider
    - _Requirements: 1.7, 2.9, 6.4, 6.5, 7.2, 9.9_

  - [x]* 4.11 Write the full `PATTERN_NETWORK=off` example test
    - Create `tests/test_pipeline_pattern_network_off.py`: set `PATTERN_NETWORK=off` through `monkeypatch`, call `run_check` with no keyword arguments (default reader, default Paystack callable with no key, `NoopPatternNetwork`, `TemplateExplainer`) and check that a valid `CheckResult` comes back with no network call
    - _Requirements: 1.6, 9.1, 9.8_

- [x] 5. Smoke checks and secrets
  - [x]* 5.1 Write smoke checks for `pipeline.py`
    - Create `tests/test_pipeline_smoke.py`: the source holds no AI model name, AI client import, HTTP library or socket import, `open(` call, float arithmetic on money or secret; `run_check` has the parameter order in Requirement 1.1; no module-level name holds image bytes
    - _Requirements: 1.1, 1.8, 8.3, 8.4, 8.5, 8.7_

  - [x]* 5.2 Write the secret-key example test
    - Create `tests/test_pipeline_secret_key.py`: with an obviously fake test key set through `monkeypatch`, the key text is absent from the `CheckResult` (as text), from `caplog` output and from the text of an error raised by a failing dependency
    - _Requirements: 3.5, 8.1, 8.2, 9.10_

- [x] 6. Final checkpoint - Ensure all tests pass
  - Run the whole suite with `PATTERN_NETWORK=off` and fix any failure. Ensure all tests pass, ask the user if questions arise.
  - _Requirements: 9.1, 9.8_

- [ ] 7. Routing module
  - [ ] 7.1 Create `src/ghost_credit/routing.py`
    - Add the frozen `MerchantHints` (`last4` set, `fragments` tuple, `is_set`), `parse_hints(raw)`, `beneficiary_shown(parsed)`, `beneficiary_matches(parsed, hints)` and `decide_route(parsed, hints)` as the design describes
    - Keep the module pure: standard library and `ParsedAlert` only, no environment read, no log, no error raised
    - Add short plain-English docstrings and type hints
    - _Requirements: 11.1, 11.2, 11.3, 11.4, 11.5, 11.6, 11.7, 11.8, 11.9, 11.10, 11.11, 11.12, 11.13, 11.14_

  - [ ]* 7.2 Write property test for `parse_hints`
    - Create `tests/test_routing_property_13_parse_hints.py`
    - **Property 13: Hints are parsed by item type**
    - **Validates: Requirements 11.1, 11.2, 11.3, 11.4, 11.5, 16.1**

  - [ ]* 7.3 Write property test for `decide_route`
    - Create `tests/test_routing_property_14_decide_route.py`, comparing `decide_route` with a plain restatement of the rule table
    - **Property 14: The route follows the hints and the reference**
    - **Validates: Requirements 11.6, 11.7, 11.8, 11.9, 11.10, 11.11, 11.12, 11.13, 16.2**

  - [ ]* 7.4 Write example tests for routing
    - Create `tests/test_routing_examples.py`: a matching last-4, a matching name fragment with mixed case and extra spaces, a mismatch with a reference still giving no Paystack route, a `session_id` alone giving no route, no hints with a reference, no hints without a reference, a hint item of 2 characters being ignored, a non-string `raw`
    - Use synthetic values only, with no person or company name
    - _Requirements: 11.1, 11.3, 11.4, 11.5, 11.7, 11.9, 11.10, 11.11, 11.12, 11.13, 16.14_

- [ ] 8. Merge the new fields and route inside `run_check`
  - [ ] 8.1 Update `pipeline.py` to route before the Paystack step
    - Add the optional keyword-only parameter `merchant_hints` (default None) after `used_references`
    - After the merge, read hints from `merchant_hints` when it is a string, else from `MERCHANT_ACCOUNT_HINTS` at call time, then call `parse_hints` and `decide_route` once
    - Merge any `extra_flags` into the Merged_Alert `red_flags` with `_merge_flags` before the Signals and the engine, and store the flagged alert in `Check_Result.parsed`
    - Call `_check_paystack` only when `use_paystack` is true. Otherwise use `_UNAVAILABLE` with no call and no key read
    - Never log or store the hints value
    - Confirm that `merge_alerts` merges `beneficiary_bank`, `beneficiary_name`, `beneficiary_account_last4`, `status_text` and `session_id` through the field loop
    - _Requirements: 2.13, 3.1, 12.1, 12.2, 12.3, 12.4, 12.5, 12.6, 12.7, 12.8, 12.9, 12.14_

  - [ ]* 8.2 Write property test for the new merge fields
    - Create `tests/test_pipeline_property_21_merge_new_fields.py`
    - **Property 21: Merge covers the new fields**
    - **Validates: Requirements 2.13, 16.10**

  - [ ]* 8.3 Write property test for no route
    - Create `tests/test_pipeline_property_15_no_route.py`
    - **Property 15: No Paystack route never gives CONFIRMED or NOT_FOUND**
    - **Validates: Requirements 12.5, 12.6, 12.12, 12.13, 16.3**

  - [ ]* 8.4 Write property test for screenshot-only checks
    - Create `tests/test_pipeline_property_16_screenshot_only.py`
    - **Property 16: A screenshot-only check is CONFIRMED only through Paystack**
    - **Validates: Requirements 12.10, 16.4**

  - [ ]* 8.5 Write property test for beneficiary mismatch
    - Create `tests/test_pipeline_property_17_beneficiary_mismatch.py`
    - **Property 17: A beneficiary mismatch adds the flag and makes no Paystack call**
    - **Validates: Requirements 12.6, 12.7, 12.8, 16.5, 16.6**

  - [ ]* 8.6 Write property test for hints staying private
    - Create `tests/test_pipeline_property_22_hints_private.py`
    - **Property 22: Hints stay out of results and logs**
    - **Validates: Requirements 12.9, 16.14**

  - [ ]* 8.7 Update the existing pipeline tests for routing
    - Change tests that expect a Paystack call (Properties 2 and 3, the verdict-path and call-order examples, the secret-key and `PATTERN_NETWORK=off` examples) so their alerts carry a `claimed_reference` or matching hints, and add the no-route expectations where a test relied on a call with no reference
    - Update the Property 4 and Property 11 tests for the flagged alert and the unreadable-image path
    - _Requirements: 3.1, 12.5, 12.6, 9.3_

  - [ ]* 8.8 Write example tests for routing inside `run_check`
    - Create `tests/test_pipeline_routing_examples.py`: a matching beneficiary gives one Paystack call; a mismatch gives zero calls and BENEFICIARY_NOT_MERCHANT even with a reference; a `session_id` alone gives zero calls; hints through `merchant_hints` and through `MERCHANT_ACCOUNT_HINTS` (set with `monkeypatch`); a route with no match gives `NOT_FOUND`; an already-used reference gives `NOT_FOUND`; no route with a red flag gives `SUSPICIOUS`; no route with no red flag gives `UNVERIFIED`; the secret key is never read on a no-route check
    - _Requirements: 12.1, 12.2, 12.3, 12.5, 12.6, 12.7, 12.10, 12.11, 12.12, 12.13, 16.14_

- [ ] 9. Unreadable image and fixed-text replies
  - [ ] 9.1 Add the unreadable-image path to `pipeline.py`
    - Import `has_payment_details` from `ghost_credit.screenshot`
    - Add the constant `UNREADABLE_IMAGE_REPLY` and `_unreadable_image_result(check_id, image_alert, sender_id)` built from fixed values (verdict `UNVERIFIED`, `decided_by` "rules", `paystack_checked` False, `owner_outcome` "unknown", `reasons` holding the reply, the unavailable Paystack result, empty `risk_notes`, no reminder line)
    - Return it from `run_check` when there is no usable text, the image is usable and `has_payment_details(image_alert)` is false, before any route, Paystack, network, explainer or report call. A reader that raises or returns junk takes the same path
    - Leave the text-plus-image case unchanged
    - _Requirements: 13.1, 13.2, 13.3, 13.4, 13.5, 13.6, 13.7, 6.3_

  - [ ] 9.2 Make the callers use fixed text
    - In `src/ghost_credit/whatsapp.py`, pass `TemplateExplainer()` for verdict replies and stop resolving an AI explainer for them
    - Confirm that `src/ghost_credit/lab_router.py` passes `TemplateExplainer()` and add a test for each caller showing that the reply does not depend on an injected explainer
    - Keep the `explainer` argument of `run_check` accepted but unused for reply text
    - _Requirements: 14.1, 14.2, 14.3, 14.4, 14.5_

  - [ ]* 9.3 Write property test for the unreadable image
    - Create `tests/test_pipeline_property_18_unreadable_image.py`
    - **Property 18: An image with no payment details gets the fixed reply**
    - **Validates: Requirements 13.1, 13.2, 13.3, 13.4, 13.5, 13.6, 16.9**

  - [ ]* 9.4 Write property test for the explainer being ignored
    - Create `tests/test_pipeline_property_19_explainer_ignored.py`
    - **Property 19: The explainer never changes the reply**
    - **Validates: Requirements 14.1, 14.2, 14.5, 16.8**

  - [ ]* 9.5 Write property test for day and time words
    - Create `tests/test_pipeline_property_20_day_time_words.py`
    - **Property 20: Day and time words appear only inside Risk_Notes**
    - **Validates: Requirements 16.7**

  - [ ]* 9.6 Write example tests for the unreadable image
    - Create `tests/test_pipeline_unreadable_image_examples.py`: an image with no payment details and no text gives the exact reply, verdict `UNVERIFIED`, no reminder line and zero calls to Paystack, network, explainer and report; a reader that raises gives the same result; an image with no details plus usable text continues the check
    - _Requirements: 13.1, 13.2, 13.4, 13.5, 13.6, 16.14_

- [ ] 10. Deploy variable
  - [ ] 10.1 Add `MERCHANT_ACCOUNT_HINTS` to the deploy script and `.env.example`
    - Add the name to `LAMBDA_VARIABLE_NAMES` in `scripts/deploy_lambda.py`
    - Add `MERCHANT_ACCOUNT_HINTS=` with an empty value to `.env.example`
    - Make the plan output hide the value in the same way as the other secret values, and leave the variable out when empty
    - _Requirements: 15.1, 15.2, 15.3, 15.4_

  - [ ]* 10.2 Write example tests for the deploy variable
    - Add tests to the deploy script test file: the name is selected when set, left out when empty, listed in `.env.example` with an empty value, and its value is absent from the plan output
    - _Requirements: 15.1, 15.2, 15.3, 15.4, 16.15_

- [ ] 11. Regression cases
  - [ ]* 11.1 Write the three regression examples
    - Create `tests/test_pipeline_regression_cases.py` with cases A, B and C from Requirement 16, built from field values only through the parser or `FakeScreenshotReader`, with no image, no person name and no company name
    - Case A: `amount_kobo` 330000000, flags TRANSFER_REQUEST_WORDING and BENEFICIARY_NOT_MERCHANT, verdict `SUSPICIOUS`
    - Case B: 80000000 kobo with a Paystack-style reference and a non-matching beneficiary, both flags, verdict `SUSPICIOUS`, zero Paystack calls
    - Case C: bank-style SMS with a balance line, no flags, no reference, no hints, verdict `UNVERIFIED`, no Day_Time_Word in the reply
    - _Requirements: 16.11, 16.12, 16.13_

- [ ] 12. Final checkpoint for the routing update
  - Run the whole suite with `PATTERN_NETWORK=off` and fix any failure. Ensure all tests pass, ask the user if questions arise.
  - _Requirements: 9.1, 9.8_

- [ ] 13. Paystack-shaped references in the routing module
  - [ ] 13.1 Update `src/ghost_credit/routing.py`
    - Add `DEFAULT_PREFIX` (`"gc-"`), `parse_prefixes(raw)` and `is_paystack_shaped(reference, prefixes)`
    - Add the frozen `Route` record (`use_paystack`, `extra_flags`, `ghost_allowed`, `drop_reference`) and change `decide_route(parsed, hints, prefixes)` to return it by the rule table in the design
    - Keep the module pure: no environment read, no log, no raised error
    - Update the existing callers and tests that unpack the old `(use_paystack, extra_flags)` pair
    - _Requirements: 11.8, 11.9, 11.10, 11.11, 11.14, 17.1, 17.2, 17.3, 17.4, 17.5, 17.6_

  - [ ]* 13.2 Write property test for prefixes and shaped references
    - Create `tests/test_routing_property_23_prefixes.py`, comparing `parse_prefixes` and `is_paystack_shaped` with plain restatements of the definitions
    - **Property 23: Prefixes are parsed and matched by the definition**
    - **Validates: Requirements 17.1, 17.2, 17.3, 17.4, 17.5, 16.21**

  - [ ]* 13.3 Update the `decide_route` tests
    - Update `tests/test_routing_property_14_decide_route.py` to the four-output rule table and generated prefixes
    - Update `tests/test_routing_examples.py`: change the "no hints with a reference" example so that the reference is Paystack-shaped, add an ordinary bank reference with no hints (no route), a 30-digit session-style reference (no route), a matching beneficiary with an ordinary bank reference (route, `drop_reference` true, `ghost_allowed` false), a matching beneficiary with a shaped reference (route, `ghost_allowed` true), a mismatch (no route, `ghost_allowed` false) and a custom prefix list with mixed case and spaces
    - **Property 14: The route follows the hints and the reference**
    - **Validates: Requirements 11.8, 11.9, 11.10, 11.11, 11.12, 11.13, 16.2**

- [ ] 14. Reference handling, ledger and ghost gate in `run_check`
  - [ ] 14.1 Update `src/ghost_credit/pipeline.py`
    - Add the optional keyword-only parameter `ref_prefixes` (default None) after `merchant_hints`, and read `PAYSTACK_REF_PREFIXES` at call time when it is not a string, then call `parse_prefixes`
    - Call `decide_route(merged, hints, prefixes)` and add `_LEDGER_RESULT` and `_resolve_paystack(route, merged, paystack_verify, used_references, now)` with the four steps in the design: ledger pre-check, no route, ask with the reference dropped when `drop_reference` is true, and the ghost gate
    - Leave the Merged_Alert, `Check_Result.parsed` and the Signals unchanged by the drop
    - Never log or store the hints or prefixes values
    - _Requirements: 3.1, 12.4, 12.5, 12.6, 12.14, 12.15, 12.16, 12.17, 12.18, 12.19, 12.20, 17.7, 17.8, 17.9, 17.10, 17.11_

  - [ ]* 14.2 Write property test for no GHOST without a shaped reference
    - Create `tests/test_pipeline_property_24_no_ghost_unshaped.py`
    - **Property 24: A non-Paystack-shaped reference never gives GHOST without the ledger**
    - **Validates: Requirements 12.11, 12.17, 16.19**

  - [ ]* 14.3 Write property test for references never sent to Paystack
    - Create `tests/test_pipeline_property_25_unshaped_not_sent.py`
    - **Property 25: A non-Paystack-shaped reference is never passed to the Paystack_Callable**
    - **Validates: Requirements 12.15, 17.10, 16.20**

  - [ ]* 14.4 Write property test for a shaped reference that is not found
    - Create `tests/test_pipeline_property_26_shaped_not_found.py`
    - **Property 26: A Paystack-shaped reference that Paystack does not find gives GHOST**
    - **Validates: Requirements 12.11, 12.16, 16.18**

  - [ ]* 14.5 Write property test for the ghost gate
    - Create `tests/test_pipeline_property_27_ghost_gate.py`
    - **Property 27: A ghost-blocked miss is judged on the alert alone**
    - **Validates: Requirements 12.12, 12.13, 12.17, 12.18**

  - [ ]* 14.6 Update the earlier pipeline tests
    - Change tests that give an ordinary reference and expect a Paystack call or GHOST (Properties 2, 3, 15, 16 and 17 tests, `tests/test_pipeline_routing_examples.py`, the verdict-path, call-order, secret-key and `PATTERN_NETWORK=off` examples) so that their references start with `GC-` or the test passes `ref_prefixes`
    - Update the Property 15 test: a Ledger_Result gives `NOT_FOUND` on a no-route check
    - Update the fakes in `tests/pipeline_fakes.py` so that the generators can produce Paystack-shaped and non-shaped references
    - _Requirements: 3.1, 12.5, 12.6, 12.19, 9.3_

  - [ ]* 14.7 Write example tests for the new paths
    - Create `tests/test_pipeline_ref_prefix_examples.py`: `ref_prefixes` overriding `PAYSTACK_REF_PREFIXES`; the environment variable read at call time (set with `monkeypatch`); a matching beneficiary with an ordinary bank reference sending the callable an alert with `claimed_reference` None while `Check_Result.parsed` keeps the reference; a ghost-blocked miss giving `SUSPICIOUS` with a red flag and `UNVERIFIED` without; a CONFIRMED answer on a ghost-blocked route giving `CONFIRMED`; a used ordinary bank reference giving `NOT_FOUND` with the Already_Used_Reason and no Paystack call; an `is_used` that raises giving no CONFIRMED and no Paystack call
    - _Requirements: 12.15, 12.17, 12.18, 12.19, 12.20, 17.7, 17.8, 16.22_

- [ ] 15. Deploy variable for the prefixes
  - [ ] 15.1 Add `PAYSTACK_REF_PREFIXES` to the deploy script and `.env.example`
    - Add the name to `LAMBDA_VARIABLE_NAMES` in `scripts/deploy_lambda.py`
    - Add `PAYSTACK_REF_PREFIXES=` with an empty value to `.env.example`
    - Check that the plan output lists the name only, as it does for `MERCHANT_ACCOUNT_HINTS`, and that an empty value is left out
    - _Requirements: 15.5, 15.6, 15.7, 15.8_

  - [ ]* 15.2 Write example tests for the deploy variable
    - Add tests to the deploy script test file: the name is selected when set, left out when empty, listed in `.env.example` with an empty value, and its value is absent from the plan output
    - _Requirements: 15.5, 15.6, 15.7, 15.8, 16.16_

- [ ] 16. Regression cases D and E
  - [ ]* 16.1 Write the two regression examples
    - Add to `tests/test_pipeline_regression_cases.py` case D (a genuine-looking bank SMS with an ordinary bank reference, no beneficiary, no red flags: `UNVERIFIED`, zero Paystack calls) and case E (a reference starting `GC-` with a fake checked `NOT_FOUND`: `NOT_FOUND`)
    - Use synthetic field values only, with no person name and no company name
    - _Requirements: 16.17, 16.18_

- [ ] 17. Final checkpoint for the Paystack-shaped reference update
  - Run the whole suite with `PATTERN_NETWORK=off` and fix any failure. Ensure all tests pass, ask the user if questions arise.
  - _Requirements: 9.1, 9.8_

## Notes

- Requirement 10 (used payments, the `used_references` ledger and `InMemoryUsedReferences`) is an addition. Its tasks are 9.6 (implementation in `pipeline.py`) and 9.7 (tests) in `.kiro/specs/paystack-verifier/tasks.md`, because they depend on `paystack.py` task 9.1. No task is added here.
- Tasks marked with `*` are optional and can be skipped for a faster MVP. The user asked for every test sub-task to be listed, so each test file is its own sub-task.
- Each task references specific requirements for traceability.
- Property tests use Hypothesis with at least 100 examples and carry the tag comment `Feature: check-pipeline, Property N: <property text>`.
- Tasks 1.1, 2.1, 3.1, 3.2 and 4.1 all edit `pipeline.py`, so the dependency graph puts them in separate waves.
- Tasks 7 to 12 are an update. Tasks 1 to 6 are done and stay ticked. Task 8.1 and task 9.1 edit `pipeline.py` and task 9.2 edits `whatsapp.py`, so they are in separate waves.
- Tasks 13 to 17 refine the routing: they add Paystack-shaped references (Requirement 17), the `Route` outputs `ghost_allowed` and `drop_reference`, the pipeline's own ledger check and the `PAYSTACK_REF_PREFIXES` variable. They are new and unticked. Tasks 7 to 12 stay as they are, and tasks 13.1, 13.3 and 14.6 change the code and tests those tasks produced. Tasks 14.1 and 14.6 both edit pipeline code or tests that task 8 touched, and 14.1 edits `pipeline.py`, so it runs after 13.1.
- Requirement 15 (deploy variable) lives in this spec because the variable only exists for the routing step. Its tests may sit in the existing deploy script test file.

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1", "1.2"] },
    { "id": 1, "tasks": ["1.3", "1.4", "2.1"] },
    { "id": 2, "tasks": ["2.2", "2.3", "2.4", "3.1"] },
    { "id": 3, "tasks": ["3.2"] },
    { "id": 4, "tasks": ["3.3", "3.4", "3.5", "4.1"] },
    { "id": 5, "tasks": ["4.2", "4.3", "4.4", "4.5", "4.6", "4.7", "4.8", "4.9", "4.10", "4.11", "5.1", "5.2"] },
    { "id": 6, "tasks": ["7.1", "10.1"] },
    { "id": 7, "tasks": ["7.2", "7.3", "7.4", "8.1", "10.2"] },
    { "id": 8, "tasks": ["8.2", "8.3", "8.4", "8.5", "8.6", "8.8", "9.1"] },
    { "id": 9, "tasks": ["8.7", "9.2", "9.3", "9.4", "9.5", "9.6"] },
    { "id": 10, "tasks": ["11.1"] },
    { "id": 11, "tasks": ["12"] },
    { "id": 12, "tasks": ["13.1", "15.1"] },
    { "id": 13, "tasks": ["13.2", "13.3", "14.1", "15.2"] },
    { "id": 14, "tasks": ["14.2", "14.3", "14.4", "14.5", "14.6", "14.7"] },
    { "id": 15, "tasks": ["16.1"] },
    { "id": 16, "tasks": ["17"] }
  ]
}
```
