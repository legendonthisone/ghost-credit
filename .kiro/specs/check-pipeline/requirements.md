# Requirements Document

## Introduction

The Check_Pipeline is the one function the app calls to check a credit alert from start to finish. It reads the alert text and/or a screenshot, merges what each source found, decides whether the alert can be looked up in the shop's Paystack account, asks Paystack only when it can, asks the pattern network, lets the rules decide the verdict, builds the reply for the shop owner and reports the pattern to the network. It lives in `src/ghost_credit/pipeline.py`. The routing rules that decide whether Paystack is asked live in a second small pure module, `src/ghost_credit/routing.py`. Those rules also decide whether the reference is sent to Paystack and whether a missing payment may give GHOST. Both depend on whether the reference looks like one of our Paystack references (a Paystack_Shaped_Reference), so that an ordinary bank reference is never searched in Paystack and a missing match for it never gives GHOST.

The pipeline only wires existing parts together. It holds no verdict rules of its own, and it contains no AI call. Every dependency is passed in, so tests run with fakes and no network.

Parts it uses, with the spec that owns each:
- `alert-parser`: `parse_sms_alert`, `ParsedAlert` and `RED_FLAG_CODES` from `src/ghost_credit/parser.py`. `ParsedAlert` now also carries `beneficiary_bank`, `beneficiary_name`, `beneficiary_account_last4`, `status_text` and `session_id`. The red flag codes now also include CONTAINS_LINK and BENEFICIARY_NOT_MERCHANT.
- `screenshot-reader`: the `ScreenshotReader` interface and `FakeScreenshotReader` from `src/ghost_credit/screenshot.py`, and `has_payment_details(alert)`, which is true when any payment field of the alert is present.
- `paystack-verifier`: `verify(parsed, secret_key, now, *, http=None)` and its `PaystackResult` from `src/ghost_credit/paystack.py`. That `PaystackResult` has fields `status`, `checked`, `matched_reference`, `amount_kobo`, `paid_at` and `reason`.
- `pattern-network-hook` (being built): `src/ghost_credit/pattern_network.py` with `PatternNetwork`, `NoopPatternNetwork`, `Signals`, `Verdict`, `LookupResult`, `ReportReceipt`, `safe_lookup(network, signals)` and `safe_report(network, verdict, signals)`, plus the builder that fills Signals with privacy-safe hash fields.
- `verdict-engine`: `src/ghost_credit/verdict.py` with `decide(parsed, paystack_result, lookup_result)`, `risk_notes(parsed, *, alert_text, large_amount_kobo)`, `decide_with_notes(parsed, paystack_result, lookup_result, *, alert_text, large_amount_kobo)` returning a frozen `Decision` (fields `verdict` and `risk_notes`), `Explainer`, `TemplateExplainer` and `build_reply(verdict, parsed, explainer, risk_notes=None)`. `build_reply` builds every reply from fixed text and ignores the `explainer` argument. The engine uses the `PaystackResult` of `src/ghost_credit/paystack.py` directly and defines no second type.

Two decisions made here, where the existing specs leave a gap:
- **One PaystackResult type.** The pipeline passes the `PaystackResult` from `paystack.py` straight to the engine, with no conversion. The engine already treats an UNAVAILABLE result, an unchecked result and an unreadable amount as no Paystack check, so the pipeline only passes such a result on.
- **One Paystack callable shape.** The pipeline calls `paystack_verify(parsed, now)`. The secret key is never a parameter of `run_check`. A helper builds that callable from the real `verify` and reads the key from the environment variable `PAYSTACK_SECRET_KEY` (Requirement 3).

Out of scope: any AI model or vision reader, HTTP routes, WhatsApp or SMS delivery, storing results, owner follow-up answers ("fake" or "real"), and the contents of the verdict rules. The pipeline never writes to disk.

## Glossary

- **Check_Pipeline**: The module `src/ghost_credit/pipeline.py`.
- **Run_Check**: The function `run_check(text, sender_id, image_bytes, merchant_category, now, *, reader, paystack_verify, network, explainer, used_references, merchant_hints)` that returns a Check_Result.
- **Check_Result**: A frozen dataclass with fields `check_id`, `parsed`, `paystack_result`, `verdict`, `reply` and `risk_notes`. Its `paystack_result` holds the Paystack_Result.
- **Check_Id**: A UUID version 4 written as a string, made once per Run_Check call.
- **Alert_Text**: The `text` argument, usable only when it is a string with at least one non-whitespace character.
- **Alert_Image**: The `image_bytes` argument, usable only when it is non-empty `bytes`.
- **Parsed_Alert**: The `ParsedAlert` dataclass from `alert-parser`.
- **Merged_Alert**: The Parsed_Alert produced by the Merge_Rule from the text-derived and screenshot-derived alerts.
- **Merge_Rule**: The rule in Requirement 2 for combining two Parsed_Alert values.
- **Reader**: An object with `read(image_bytes) -> ParsedAlert`, the `ScreenshotReader` interface.
- **Paystack_Callable**: A function with the shape `Callable[[ParsedAlert, datetime], paystack.PaystackResult]`. It holds the secret key inside itself.
- **Paystack_Result**: The `ghost_credit.paystack.PaystackResult` dataclass, with fields `status` (`CONFIRMED`, `NOT_FOUND` or `UNAVAILABLE`), `checked`, `matched_reference`, `amount_kobo`, `paid_at` and `reason`. The pipeline and the verdict-engine both use this one type.
- **Unavailable_Paystack_Result**: A fixed Paystack_Result with `status` "UNAVAILABLE", `checked` False and `reason` "could not check Paystack", with the other fields None.
- **Decision**: The frozen dataclass returned by `decide_with_notes`, with fields `verdict` and `risk_notes`.
- **Red_Flag_Code**: An entry of `RED_FLAG_CODES` in `src/ghost_credit/parser.py`: SENDER_ID_MISMATCH, BALANCE_LINE_MISSING, AMOUNT_FORMAT_ODD, DATE_ODD, PRESSURE_LANGUAGE, SCREENSHOT_EDIT_SIGNS, TRANSFER_REQUEST_WORDING, CONTAINS_LINK and BENEFICIARY_NOT_MERCHANT.
- **Routing_Module**: The module `src/ghost_credit/routing.py`. It is pure: it makes no network call, reads no file and reads no environment variable.
- **Hints_Variable**: The environment variable `MERCHANT_ACCOUNT_HINTS`, a comma-separated list that tells the pipeline which beneficiary details belong to the shop.
- **Merchant_Hints**: The frozen value returned by `parse_hints`. It holds a set of last-4 hints and a tuple of name-fragment hints.
- **Last4_Hint**: A Hints_Variable item that is exactly 4 digits after trimming.
- **Name_Fragment_Hint**: A Hints_Variable item that is not a Last4_Hint and has at least 3 characters after trimming and squeezing whitespace.
- **Hints_Set**: The state of a Merchant_Hints value that holds at least one Last4_Hint or Name_Fragment_Hint.
- **Beneficiary_Shown**: The state of a Parsed_Alert whose `beneficiary_name` or `beneficiary_account_last4` is present, meaning a string with at least one non-whitespace character.
- **Paystack_Route**: The answer "use Paystack" from `decide_route`.
- **Route_Decision**: The frozen record returned by `decide_route`, with the fields `use_paystack`, `extra_flags`, `ghost_allowed` and `drop_reference`.
- **Ghost_Allowed**: The Route_Decision field `ghost_allowed`. It is true only when a Paystack "not found" answer may give the Verdict code `NOT_FOUND`.
- **Drop_Reference**: The Route_Decision field `drop_reference`. It is true when the reference must be removed from what Paystack sees.
- **Paystack_Alert**: The alert passed to the Paystack_Callable. It is the Merged_Alert, except that its `claimed_reference` is None when Drop_Reference is true.
- **Ref_Prefixes_Variable**: The environment variable `PAYSTACK_REF_PREFIXES`, an optional comma-separated list of reference prefixes.
- **Ref_Prefixes**: The tuple returned by `parse_prefixes`. It holds the lower-case prefixes, each trimmed and not blank.
- **Default_Prefix**: The single prefix `GC-`, the format that our own Paystack test payments and fixtures use. It is the only item of Ref_Prefixes when the Ref_Prefixes_Variable is unset or blank.
- **Paystack_Shaped_Reference**: A non-blank reference that starts, without regard to case, with one of the Ref_Prefixes, or that matches the regular expression in the environment variable PAYSTACK_REF_PATTERN (default `^T\d{12,18}$`: a capital T followed by 12 to 18 digits, the format of Paystack payment-page references; an unusable pattern falls back to the default). A 30-digit session-style reference and an ordinary bank reference are not Paystack_Shaped_Reference values unless they start with a listed prefix or match the pattern. PAYSTACK_REF_PATTERN is also an allowed deploy variable and is listed in `.env.example` with an empty value.
- **Ledger_Result**: A fixed Paystack_Result with `status` "NOT_FOUND", `checked` True, the Already_Used_Reason as `reason`, and the other fields None. Run_Check builds it when the Used_References ledger says the `claimed_reference` was already used.
- **Unreadable_Image_Reply**: The exact sentence `I couldn't read payment details from that image. Send a clearer screenshot or paste the alert SMS.`
- **Day_Time_Word**: A whole word, matched without regard to case, from this list: Monday, Tuesday, Wednesday, Thursday, Friday, Saturday, Sunday, weekend, morning, afternoon, evening, night, today, tonight, tomorrow, yesterday.
- **Network**: An object that implements `PatternNetwork`. The default is `NoopPatternNetwork`.
- **Explainer**: The verdict-engine interface that writes the wording of a reply. The default is `TemplateExplainer`.
- **Verdict**: The dataclass from `pattern-network-hook`. Its `code` is `CONFIRMED`, `NOT_FOUND`, `SUSPICIOUS` or `UNVERIFIED`.
- **Check_Reminder**: The exact sentence `Check your own bank app before releasing goods.`
- **Safe_Fallback_Result**: The Check_Result returned when the check cannot be completed, defined in Requirement 7.
- **Fallback_Reason**: The fixed sentence `The check could not be completed.`
- **Secret_Key**: The Paystack secret key read from the environment variable `PAYSTACK_SECRET_KEY`.
- **Kobo**: The integer money unit. NGN 45,000 equals 4500000 kobo.
- **Used_References**: A ledger object with two methods: `is_used(reference: str) -> bool` and `mark_used(reference: str) -> None`. It records which Paystack payment references were already used for an earlier check. It is passed to Run_Check as the optional keyword-only parameter `used_references`.
- **InMemoryUsedReferences**: The small Used_References implementation in `pipeline.py`. It keeps the references in a set guarded by a lock. It lasts only as long as one process (for example one serverless container) and is empty again when the process restarts.
- **Already_Used_Reason**: The constant `REASON_ALREADY_USED` of `src/ghost_credit/paystack.py`, equal to `"This payment was already used for an earlier check"`.

## Requirements

### Requirement 1: Entry point and result

**User Story:** As a developer, I want one function that runs a whole check, so that every channel of the app gets the same answer from the same steps.

#### Acceptance Criteria

1. THE Check_Pipeline SHALL provide Run_Check with the parameters `text`, `sender_id`, `image_bytes`, `merchant_category` and `now`, followed by the keyword-only parameters `reader`, `paystack_verify`, `network` and `explainer`.
2. THE Run_Check SHALL return a Check_Result with the fields `check_id`, `parsed`, `paystack_result`, `verdict`, `reply` and `risk_notes`.
3. THE Run_Check SHALL set `check_id` to a new Check_Id on every call.
4. THE Run_Check SHALL set `parsed` to the Merged_Alert, `paystack_result` to the Paystack_Result passed to the verdict-engine, `verdict` to the `verdict` of the Decision returned by `decide_with_notes`, and `reply` to the string returned by `build_reply`.
5. THE Run_Check SHALL set `risk_notes` to the `risk_notes` of the same Decision, as a list of strings, and to an empty list when the Decision holds none.
6. WHERE a keyword-only parameter is not supplied, THE Run_Check SHALL use `FakeScreenshotReader()` for `reader`, the Paystack_Callable from the helper in Requirement 3 for `paystack_verify`, `NoopPatternNetwork()` for `network`, and `TemplateExplainer()` for `explainer`.
7. THE Run_Check SHALL call the steps in this order: read and merge, route decision, Paystack check (only on a Paystack_Route), network lookup, `decide_with_notes`, `build_reply`, network report.
8. THE Check_Pipeline SHALL contain no AI model name, AI client or AI call, and THE Run_Check SHALL reach an AI model only through an injected Reader or Explainer.

### Requirement 2: Read the alert and merge the sources

**User Story:** As a shop owner, I want the app to use both the SMS text and the screenshot when I send both, so that nothing either one shows is lost.

#### Acceptance Criteria

1. WHEN the Alert_Text is usable, THE Run_Check SHALL call `parse_sms_alert(text, sender_id)` once to produce the text-derived alert.
2. WHEN the Alert_Image is usable, THE Run_Check SHALL call `reader.read(image_bytes)` once to produce the screenshot-derived alert.
3. WHEN both sources are usable, THE Run_Check SHALL build the Merged_Alert so that each field found in both sources takes the text-derived value, and each field found only in the screenshot-derived alert takes the screenshot-derived value.
4. THE Run_Check SHALL treat a field as found when its value is not None.
5. THE Run_Check SHALL set `screenshot_phash` of the Merged_Alert to the value from the screenshot-derived alert, or None when no screenshot was read.
6. THE Run_Check SHALL set `red_flags` of the Merged_Alert to the union of both sources, with each code once, in the order of `RED_FLAG_CODES`, so that SCREENSHOT_EDIT_SIGNS and TRANSFER_REQUEST_WORDING are kept when either source reports them.
7. THE Run_Check SHALL set `sender_id` of the Merged_Alert to the `sender_id` argument when the argument is a string, and to None otherwise.
8. WHEN only one source is usable, THE Run_Check SHALL use that source as the Merged_Alert, with `sender_id` set as in criterion 7.
9. WHEN neither the Alert_Text nor the Alert_Image is usable, THE Run_Check SHALL return a Check_Result with verdict code `UNVERIFIED` and reply built from the Fallback_Reason (the Safe_Fallback_Result in Requirement 7), and SHALL make no Paystack, network or explainer call.
10. IF `reader.read` raises an error or returns a value that is not a Parsed_Alert, THEN THE Run_Check SHALL treat the screenshot-derived alert as an empty Parsed_Alert, and SHALL continue the check unless Requirement 13 applies.
11. WHEN `reader.read` has returned or failed, THE Run_Check SHALL keep no reference to the Alert_Image, so that only the `screenshot_phash` text outlives the read.
12. WHEN a text-derived alert and a screenshot-derived alert are merged, THE Run_Check SHALL leave both input alerts unchanged.
13. WHEN two alerts are merged, THE Run_Check SHALL merge `beneficiary_bank`, `beneficiary_name`, `beneficiary_account_last4`, `status_text` and `session_id` by the same rule as the other fields: the text-derived value wins when it is not None, and a gap is filled from the screenshot-derived alert.

### Requirement 3: Paystack check

**User Story:** As a shop owner, I want the app to look for the payment in my own Paystack account, so that a matching payment can turn the answer into ALIVE.

#### Acceptance Criteria

1. WHEN the Route_Decision is a Paystack_Route and no Ledger_Result applies, THE Run_Check SHALL call `paystack_verify(paystack_alert, now)` exactly once per check, where the Paystack_Alert is defined in Requirement 12, with no secret key in the call. When it is not a Paystack_Route, Requirement 12 applies and the call is not made.
2. THE Check_Pipeline SHALL provide a helper `make_paystack_verify(http=None)` that returns a Paystack_Callable wrapping `paystack.verify`.
3. WHEN the Paystack_Callable made by the helper is called, THE helper SHALL read the Secret_Key from the environment variable `PAYSTACK_SECRET_KEY` at that moment and pass it to `paystack.verify` together with the optional `http` function.
4. IF `PAYSTACK_SECRET_KEY` is unset or empty, THEN THE Paystack_Callable made by the helper SHALL pass None as the key, so that `paystack.verify` answers UNAVAILABLE without any network call.
5. THE Check_Pipeline SHALL write the Secret_Key to no log message, error message, Check_Result field or exception text.
6. WHEN the Paystack_Callable returns a Paystack_Result, THE Run_Check SHALL pass that Paystack_Result unchanged to `decide_with_notes` and store it in `Check_Result.paystack_result`.
7. WHEN the Paystack_Result has `status` "UNAVAILABLE", has `checked` False, or follows an unreadable alert amount, THE Run_Check SHALL pass it on unchanged, because the verdict-engine treats it as no Paystack check.
8. IF the Paystack_Callable raises an error, THEN THE Run_Check SHALL use the Unavailable_Paystack_Result in its place and continue the check.
9. IF the Paystack_Callable returns a value that is not a Paystack_Result, THEN THE Run_Check SHALL use the Unavailable_Paystack_Result in its place and continue the check.
10. THE Run_Check SHALL pass `now` to the Paystack_Callable unchanged.

### Requirement 4: Network lookup

**User Story:** As a shop owner, I want the app to ask the pattern network about the alert without leaking my customer's details, so that known scams can make my verdict stricter.

#### Acceptance Criteria

1. WHEN the Merged_Alert has an `amount_kobo` that is an integer, THE Run_Check SHALL build one Signals value for the check using the privacy-aware Signals builder of `pattern-network-hook`.
2. THE Run_Check SHALL fill the Signals fields as follows: `check_id` from the Check_Id; `checked_at` from `now` as ISO 8601 text with the Lagos offset `+01:00`, treating a naive `now` as Lagos time; `amount_kobo`, `claimed_bank`, `sender_id`, `claimed_reference`, `screenshot_phash` and `red_flags` from the Merged_Alert; `currency` "NGN"; and `merchant_category` from the argument.
3. WHEN the Alert_Text is usable, THE Run_Check SHALL set the Signals `channel` to "sms".
4. WHEN only the Alert_Image is usable, THE Run_Check SHALL set the Signals `channel` to "screenshot".
5. THE Run_Check SHALL pass no raw payer name, phone number or account number to the Signals builder, so that the three payer hash fields are None.
6. IF `merchant_category` is not a string or is empty after trimming, THEN THE Run_Check SHALL use the category "other".
7. THE Run_Check SHALL call `safe_lookup(network, signals)` once per check and SHALL pass the returned LookupResult to `decide_with_notes`.
8. IF the Merged_Alert has no integer `amount_kobo`, THEN THE Run_Check SHALL build no Signals, SHALL call neither `safe_lookup` nor `safe_report`, and SHALL pass a LookupResult with `network_available` False, `matched` False and an empty `matches` list to `decide_with_notes`.
9. IF building the Signals fails, THEN THE Run_Check SHALL continue as in criterion 8.
10. THE Run_Check SHALL use the Verdict code from `decide_with_notes` and SHALL NOT change it using the LookupResult or any Network value.

### Requirement 5: Decide and explain

**User Story:** As a shop owner, I want a short reply that tells me what to do, so that I know whether to release my goods.

#### Acceptance Criteria

1. THE Run_Check SHALL call `decide_with_notes(merged_alert, paystack_result, lookup_result, alert_text=text)` once per check, passing `text` only when it is a string and None otherwise, and use the returned Decision unchanged.
2. THE Run_Check SHALL call `build_reply(decision.verdict, merged_alert, explainer, decision.risk_notes)` once per check and use the returned string as `reply`, as Requirement 14 describes.
3. THE Run_Check SHALL leave the verdict code, `decided_by` and `reasons` of the Verdict unchanged after `decide_with_notes` returns.
4. WHEN the Verdict code is `NOT_FOUND`, `SUSPICIOUS` or `UNVERIFIED`, THE Check_Result `reply` SHALL end with the Check_Reminder, except on the path of Requirement 13.
5. THE Check_Result SHALL have the Verdict code `CONFIRMED` if and only if `decide_with_notes` returns `CONFIRMED` for the same Paystack_Result, and SHALL have a Verdict code other than `CONFIRMED` whenever the Paystack_Result does not have `status` "CONFIRMED".
6. WHEN the Paystack_Result is not a checked result, the Merged_Alert has no red flags and the LookupResult has `network_available` True and `matched` True, THE Check_Result SHALL have the Verdict code `SUSPICIOUS`.
7. WHEN the Paystack_Result is not a checked result, the Merged_Alert has no red flags and the LookupResult is not a network match, THE Check_Result SHALL have the Verdict code `UNVERIFIED`.

### Requirement 6: Report to the network

**User Story:** As a shop owner, I want suspicious alerts reported in the background, so that other checks can learn from them without slowing down my reply.

#### Acceptance Criteria

1. WHEN the Verdict code is `NOT_FOUND`, `SUSPICIOUS` or `UNVERIFIED` and Signals were built, THE Run_Check SHALL call `safe_report(network, verdict, signals)` once, after the reply has been built.
2. WHEN the Verdict code is `CONFIRMED`, THE Run_Check SHALL make no report call.
3. THE Run_Check SHALL make no report call on the Safe_Fallback_Result path and none on the path of Requirement 13.
4. THE Run_Check SHALL NOT wait for the report to finish, so that the report call never delays the return of the Check_Result.
5. IF `safe_report` raises an error, THEN THE Run_Check SHALL discard the error and return the Check_Result unchanged.
6. THE Run_Check SHALL pass the Verdict to `safe_report` with `owner_outcome` "unknown".
7. THE Run_Check SHALL call `safe_report` with the same Signals, including the same `check_id`, that it passed to `safe_lookup`.

### Requirement 7: Safe failure

**User Story:** As a shop owner, I want the app to give me a cautious answer whenever something goes wrong, so that a software fault never tells me money is real.

#### Acceptance Criteria

1. THE Run_Check SHALL return a Check_Result for every input, including `None` or a non-string `text`, a non-string `sender_id`, non-bytes `image_bytes`, any `merchant_category`, any `now`, and injected dependencies that raise errors.
2. IF any step raises an error that this document does not handle by a specific rule, THEN THE Run_Check SHALL return the Safe_Fallback_Result.
3. THE Safe_Fallback_Result SHALL have a Verdict with code `UNVERIFIED`, `decided_by` "rules", `paystack_checked` False, `owner_outcome` "unknown" and `reasons` equal to a list holding the Fallback_Reason.
4. THE Safe_Fallback_Result SHALL have a `reply` equal to the Fallback_Reason, one space and the Check_Reminder, so that the reply ends with the Check_Reminder.
5. THE Safe_Fallback_Result SHALL hold the Merged_Alert when it was built before the failure, and an empty Parsed_Alert otherwise.
6. THE Safe_Fallback_Result SHALL have the Unavailable_Paystack_Result as `paystack_result` and an empty `risk_notes` list.
7. THE Safe_Fallback_Result SHALL be built from fixed values in `pipeline.py` that depend on no injected object.
8. THE Run_Check SHALL leave the Explainer unable to change the Verdict code, because THE Run_Check SHALL read the Verdict code only from the Decision returned by `decide_with_notes`.

### Requirement 8: Privacy, secrets and money

**User Story:** As a shop owner, I want my customers' screenshots and my keys kept private, so that using Ghost Credit puts nothing at risk.

#### Acceptance Criteria

1. THE Check_Pipeline SHALL write no image bytes, alert text, sender value, Secret_Key, hash or Signals value to any log.
2. WHERE the Check_Pipeline logs a failure, THE Check_Pipeline SHALL log only the name of the failed step and the exception type name.
3. THE Check_Pipeline SHALL store no image bytes in a file, a module-level variable, a Check_Result field or a cache.
4. THE Check_Pipeline SHALL write no file to disk.
5. THE Check_Pipeline SHALL carry every money amount as an integer in kobo and SHALL perform no float arithmetic on money.
6. THE Check_Pipeline SHALL contain no code from Fake Alert Shield, Meko, `fake-alert-eval` or any other external project.
7. THE Check_Pipeline SHALL hold no secret, token or key in source code, tests or documentation.

### Requirement 9: Tests

**User Story:** As a developer, I want automated tests for the pipeline, so that a later change cannot weaken a safety rule.

#### Acceptance Criteria

1. THE Check_Pipeline test suite SHALL use only fakes for the Reader, Paystack_Callable, Network and Explainer, and SHALL make no network call, no AI call and no live Paystack call.
2. THE Check_Pipeline test suite SHALL include a Hypothesis property test that, for any `text`, `sender_id`, `image_bytes`, `merchant_category` and `now` values (including None and wrong types), and for dependencies that either succeed or raise, Run_Check returns a Check_Result whose Verdict code is one of the four allowed codes and never raises.
3. THE Check_Pipeline test suite SHALL include a Hypothesis property test that, for any alert on a Paystack_Route and any Paystack_Result, the Verdict code is `CONFIRMED` if and only if `decide_with_notes` returns `CONFIRMED` for that same Paystack_Result (a model-based check), that the Verdict code is never `CONFIRMED` without `status` "CONFIRMED", and that `Check_Result.paystack_result` is the same object that the Paystack_Callable returned.
4. THE Check_Pipeline test suite SHALL include a Hypothesis property test that, for any two Parsed_Alert values, the Merge_Rule gives the text value for each field found in the text-derived alert, the screenshot value for each field found only in the screenshot-derived alert, and a `red_flags` list that holds each code once in `RED_FLAG_CODES` order.
5. THE Check_Pipeline test suite SHALL include a Hypothesis property test that, for any Verdict code other than `CONFIRMED`, the reply ends with the Check_Reminder, except on the path of Requirement 13.
6. THE Check_Pipeline test suite SHALL include one example test for each of these paths: the CONFIRMED path with no report call, the NOT_FOUND path, the SUSPICIOUS path with red flags, the UNVERIFIED path, a screenshot and text merge, and a network match that turns UNVERIFIED into SUSPICIOUS.
7. THE Check_Pipeline test suite SHALL include an example test showing that `safe_report` is called for each Verdict code other than `CONFIRMED` and is not called for `CONFIRMED`.
8. THE Check_Pipeline test suite SHALL include one example test that runs the whole check with `PATTERN_NETWORK=off`, the default `NoopPatternNetwork` and the default `TemplateExplainer`, and gets a valid Check_Result.
9. THE Check_Pipeline test suite SHALL include example tests for the Safe_Fallback_Result (an injected dependency that raises), for the case with no usable text and no usable image, for an unreadable screenshot sent together with usable text (the check continues), for a Paystack_Callable that raises (giving the Unavailable_Paystack_Result and a continued check), for an UNAVAILABLE Paystack_Result passed on unchanged, for `risk_notes` filled from a Friday-afternoon alert and from an `alert_text` mentioning a rider, for red flags SCREENSHOT_EDIT_SIGNS and TRANSFER_REQUEST_WORDING surviving the merge, and for `make_paystack_verify` reading `PAYSTACK_SECRET_KEY` with a fake `http` function and no real key.
10. THE Check_Pipeline test suite SHALL include an example test that the Secret_Key does not appear in the Check_Result, in captured log output or in an error message.
11. THE Check_Pipeline test suite SHALL use synthetic data only, with no real customer data, no real key and no personal email address.

### Requirement 10: Count a payment once

**User Story:** As a shop owner, I want one real Paystack payment to confirm only one check, so that a customer cannot reuse one payment to collect goods twice.

This requirement is an addition. It adds one optional keyword-only parameter after those listed in Requirement 1.1. A durable store for Used_References (for example a DynamoDB table) is out of scope: it needs approval and IAM changes first.

#### Acceptance Criteria

1. THE Run_Check SHALL accept the optional keyword-only parameter `used_references`, after `explainer`, with the default None.
2. WHERE `used_references` is None, THE Run_Check SHALL behave exactly as it does under Requirements 1 to 9 and SHALL make no ledger call.
3. WHERE `used_references` is given and no `paystack_verify` is supplied, THE Run_Check SHALL build the default Paystack_Callable so that it passes `used_references.is_used` to `paystack.verify`.
4. WHEN `used_references` is given and the Verdict code is `CONFIRMED` and `paystack_result.matched_reference` is a string, THE Run_Check SHALL call `used_references.mark_used(paystack_result.matched_reference)` once, after the reply has been built.
5. IF `used_references.mark_used` raises an error, THEN THE Run_Check SHALL discard the error, log only the step name and the exception type name, and return the Check_Result unchanged.
6. WHEN the Verdict code is not `CONFIRMED`, or `matched_reference` is not a string, or the Run_Check returns the Safe_Fallback_Result, THE Run_Check SHALL make no `mark_used` call.
7. WHEN the Paystack_Result is `NOT_FOUND` with the Already_Used_Reason, THE Run_Check SHALL pass it on unchanged, so that the Verdict code is `NOT_FOUND`, and SHALL make no `mark_used` call.
8. THE Check_Pipeline SHALL provide InMemoryUsedReferences, whose `is_used` returns True for exactly the references passed earlier to `mark_used`, and whose methods are safe to call from several threads at once.
9. THE Check_Pipeline SHALL document that InMemoryUsedReferences lasts only as long as one process, so that a restart or a second container starts with an empty ledger.
10. THE Check_Pipeline test suite SHALL include example tests for each of the following: no ledger leaves behaviour unchanged, a first matching payment gives `CONFIRMED` and one `mark_used` call, a second check with the same reference gives `NOT_FOUND` with the Already_Used_Reason and no `mark_used` call, a `mark_used` that raises leaves the `CONFIRMED` result unchanged, an `is_used` that raises gives a Verdict code other than `CONFIRMED`, and InMemoryUsedReferences used from several threads.

### Requirement 11: Decide the Paystack route

**User Story:** As a shop owner, I want the app to ask Paystack only about payments that were meant for my shop, so that an alert paid to someone else's account is never matched against my payments.

This requirement is an addition. It defines the Routing_Module. Its functions are pure and make no network call.

#### Acceptance Criteria

1. WHEN `parse_hints(raw)` receives a string, THE Routing_Module SHALL split the string at commas, trim each item and squeeze each run of whitespace inside an item to one space.
2. THE `parse_hints` function SHALL ignore each blank item.
3. THE `parse_hints` function SHALL treat an item of exactly 4 digits as a Last4_Hint.
4. THE `parse_hints` function SHALL treat every other item of at least 3 characters as a Name_Fragment_Hint, and SHALL ignore every other item.
5. IF `raw` is not a string, THEN THE `parse_hints` function SHALL return a Merchant_Hints value that is not a Hints_Set.
6. THE `beneficiary_shown(parsed)` function SHALL return true if and only if the Parsed_Alert is Beneficiary_Shown.
7. THE `beneficiary_matches(parsed, hints)` function SHALL return true if and only if the `beneficiary_account_last4` of the Parsed_Alert equals a Last4_Hint, or a Name_Fragment_Hint is found as a substring of the `beneficiary_name` of the Parsed_Alert, with the comparison made without regard to case and after whitespace in the name is squeezed to single spaces.
8. THE `decide_route(parsed, hints, prefixes)` function SHALL return a Route_Decision, where `prefixes` is a Ref_Prefixes value.
9. WHILE the Merchant_Hints value is a Hints_Set and the Parsed_Alert is Beneficiary_Shown and `beneficiary_matches` is true, THE `decide_route` function SHALL return `use_paystack` True, an empty `extra_flags` list, `drop_reference` True if and only if the `claimed_reference` is non-blank and is not a Paystack_Shaped_Reference, and `ghost_allowed` True if and only if the `claimed_reference` is a Paystack_Shaped_Reference.
10. WHILE the Merchant_Hints value is a Hints_Set and the Parsed_Alert is Beneficiary_Shown and `beneficiary_matches` is false, THE `decide_route` function SHALL return `use_paystack` False, an `extra_flags` list holding BENEFICIARY_NOT_MERCHANT, `ghost_allowed` False and `drop_reference` False, whether or not the Parsed_Alert has a `claimed_reference` and whether or not that reference is a Paystack_Shaped_Reference.
11. WHILE the Merchant_Hints value is not a Hints_Set, or the Parsed_Alert is not Beneficiary_Shown, THE `decide_route` function SHALL return `use_paystack` True if and only if the `claimed_reference` of the Parsed_Alert is a Paystack_Shaped_Reference, `ghost_allowed` with the same value as `use_paystack`, `drop_reference` False and an empty `extra_flags` list.
12. THE `decide_route` function SHALL treat a `session_id` as no reference, so that a Parsed_Alert with a `session_id` and no `claimed_reference` is not a Paystack_Route by that field.
13. WHILE the Merchant_Hints value is not a Hints_Set, THE `decide_route` function SHALL apply no beneficiary rule, and SHALL never return BENEFICIARY_NOT_MERCHANT.
14. THE Routing_Module SHALL make no network call, read no environment variable, write no file, write no log line and raise no error for any input.

### Requirement 12: Ask Paystack only on a Paystack route

**User Story:** As a shop owner, I want a payment to be checked in my own Paystack account only when the alert points at my account or carries a Paystack reference, so that a missing payment means something.

This requirement is an addition. It changes what Run_Check does between the merge and the network lookup.

#### Acceptance Criteria

1. THE Run_Check SHALL accept the optional keyword-only parameter `merchant_hints`, after `used_references`, with the default None.
2. WHERE `merchant_hints` is a string, THE Run_Check SHALL pass it to `parse_hints`.
3. WHERE `merchant_hints` is None, THE Run_Check SHALL read the Hints_Variable from the environment at the moment of the call and pass its value to `parse_hints`.
4. WHEN the Merged_Alert has been built, THE Run_Check SHALL call `decide_route(merged_alert, hints, prefixes)` once, where `prefixes` is the Ref_Prefixes defined in Requirement 17.
5. WHEN `decide_route` returns `use_paystack` True and no Ledger_Result applies, THE Run_Check SHALL run the Paystack check as Requirement 3 describes, passing the Paystack_Alert to the Paystack_Callable.
6. WHEN `decide_route` returns `use_paystack` False and no Ledger_Result applies, THE Run_Check SHALL make no call to `paystack_verify`, SHALL make no network call for Paystack, SHALL read no Secret_Key, and SHALL use the Unavailable_Paystack_Result as the Paystack_Result.
7. WHEN `decide_route` returns a non-empty `extra_flags` list, THE Run_Check SHALL add each code to the `red_flags` of the Merged_Alert, once, in the order of `FLAG_ORDER`, before the Signals are built and before `decide_with_notes` is called.
8. THE Run_Check SHALL store the Merged_Alert with the added flags in `Check_Result.parsed`.
9. THE Run_Check SHALL write no Merchant_Hints value to any log, error message, Signals value or Check_Result field.
10. WHEN the Route_Decision is a Paystack_Route and the Paystack_Result is a match, THE Check_Result SHALL have the Verdict code `CONFIRMED`, whether or not Ghost_Allowed is true.
11. WHEN the Route_Decision is a Paystack_Route, Ghost_Allowed is true, and the Paystack_Result is checked and holds no match, THE Check_Result SHALL have the Verdict code `NOT_FOUND`.
12. WHEN the Route_Decision is not a Paystack_Route, or Ghost_Allowed is false, and no Ledger_Result applies, and the Merged_Alert has at least one red flag, THE Check_Result SHALL have the Verdict code `SUSPICIOUS`.
13. WHEN the Route_Decision is not a Paystack_Route, or Ghost_Allowed is false, and no Ledger_Result applies, and the Merged_Alert has no red flags, and the LookupResult is not a network match, THE Check_Result SHALL have the Verdict code `UNVERIFIED`.
14. IF `parse_hints`, `parse_prefixes` or `decide_route` raises an error, THEN THE Run_Check SHALL return the Safe_Fallback_Result.
15. WHEN the Route_Decision has Drop_Reference true, THE Run_Check SHALL pass to the Paystack_Callable a Paystack_Alert whose `claimed_reference` is None, so that Paystack searches by amount and time, and SHALL leave the `claimed_reference` of the Merged_Alert and of `Check_Result.parsed` unchanged.
16. WHEN the Route_Decision has Drop_Reference false, THE Run_Check SHALL pass the Merged_Alert to the Paystack_Callable as the Paystack_Alert.
17. WHEN the Route_Decision has Ghost_Allowed false and the Paystack_Callable returns a Paystack_Result with `status` "NOT_FOUND" and a `reason` other than the Already_Used_Reason, THE Run_Check SHALL use the Unavailable_Paystack_Result in its place, so that the verdict-engine treats it as no Paystack check and judges the alert alone.
18. WHEN the Route_Decision has Ghost_Allowed false and the Paystack_Callable returns a Paystack_Result with `status` "CONFIRMED", THE Run_Check SHALL pass it on unchanged.
19. WHILE `used_references` is given, WHEN the `claimed_reference` of the Merged_Alert is a non-blank string and `used_references.is_used` returns True for it, THE Run_Check SHALL use the Ledger_Result as the Paystack_Result and SHALL make no `paystack_verify` call, on a Paystack_Route or not, and whether or not the `claimed_reference` is a Paystack_Shaped_Reference, so that the Verdict code is `NOT_FOUND`.
20. IF `used_references.is_used` raises an error in the check of criterion 19, THEN THE Run_Check SHALL log only the step name and the exception type name, SHALL use the Unavailable_Paystack_Result, and SHALL make no `paystack_verify` call.

### Requirement 13: Image with no payment details

**User Story:** As a shop owner, I want a clear message when my screenshot cannot be read, so that I send a better one instead of getting a misleading answer.

This requirement is an addition.

#### Acceptance Criteria

1. WHEN the Alert_Text is not usable and the Alert_Image is usable and `has_payment_details` returns false for the screenshot-derived alert, THE Run_Check SHALL return a Check_Result with the Verdict code `UNVERIFIED`, `decided_by` "rules", `paystack_checked` False, `owner_outcome` "unknown" and `reasons` equal to a list holding the Unreadable_Image_Reply.
2. THE Check_Result of criterion 1 SHALL have a `reply` equal to the Unreadable_Image_Reply, with no Check_Reminder line added.
3. THE Check_Result of criterion 1 SHALL hold the screenshot-derived alert with `sender_id` set as in Requirement 2.7 as `parsed`, the Unavailable_Paystack_Result as `paystack_result`, and an empty `risk_notes` list.
4. WHEN the path of criterion 1 is taken, THE Run_Check SHALL make no route, Paystack, network lookup, explainer or report call.
5. IF `reader.read` raises an error or returns a value that is not a Parsed_Alert while the Alert_Text is not usable and the Alert_Image is usable, THEN THE Run_Check SHALL take the path of criterion 1.
6. WHEN the Alert_Text is usable and the Alert_Image is usable, THE Run_Check SHALL use the text-derived alert and the Merge_Rule as before, whether or not `has_payment_details` is true for the screenshot-derived alert.
7. THE Run_Check SHALL build the Unreadable_Image_Reply from a fixed constant in `pipeline.py` that depends on no injected object.

### Requirement 14: Replies use fixed text

**User Story:** As a shop owner, I want every verdict reply to be made of fixed text, so that no AI wording can change what I am told.

This requirement is an addition. The fixed-text reply itself is owned by `verdict-engine`.

#### Acceptance Criteria

1. THE Run_Check SHALL accept the `explainer` argument and SHALL NOT let it change the `reply` text.
2. THE Run_Check SHALL set `reply` to the string returned by the fixed-text `build_reply` of the verdict-engine, with the same Verdict, Merged_Alert and Risk_Notes as inputs, whatever the `explainer` argument is.
3. THE WhatsApp handler SHALL pass the `TemplateExplainer`, and no AI-backed Explainer, to Run_Check for verdict replies.
4. THE Lab SHALL pass the `TemplateExplainer`, and no AI-backed Explainer, to Run_Check for verdict replies.
5. THE Check_Pipeline SHALL call no method of the `explainer` argument.

### Requirement 15: Deploy the hints variable

**User Story:** As the operator, I want the hints variable to reach the deployed function and stay out of the plan output, so that routing works online without exposing the shop's account details.

This requirement is an addition. It covers `scripts/deploy_lambda.py` and `.env.example`.

#### Acceptance Criteria

1. THE deploy script SHALL include `MERCHANT_ACCOUNT_HINTS` in the allowed Lambda variable names.
2. THE `.env.example` file SHALL list `MERCHANT_ACCOUNT_HINTS` with an empty value.
3. WHEN the deploy script prints its plan, THE deploy script SHALL hide the value of `MERCHANT_ACCOUNT_HINTS` in the same way it hides the other secret values.
4. WHEN the value of `MERCHANT_ACCOUNT_HINTS` is empty, THE deploy script SHALL leave the variable out of the Lambda settings, as it does for other empty values.
5. THE deploy script SHALL include `PAYSTACK_REF_PREFIXES` in the allowed Lambda variable names.
6. THE `.env.example` file SHALL list `PAYSTACK_REF_PREFIXES` with an empty value.
7. WHEN the deploy script prints its plan, THE deploy script SHALL show `PAYSTACK_REF_PREFIXES` in the same way it shows `MERCHANT_ACCOUNT_HINTS`, which is by variable name only and without the value.
8. WHEN the value of `PAYSTACK_REF_PREFIXES` is empty, THE deploy script SHALL leave the variable out of the Lambda settings, as it does for other empty values, so that the Default_Prefix applies online.

### Requirement 16: Tests for routing and the new paths

**User Story:** As a developer, I want automated tests for the routing, the unreadable-image path and three field-value cases, so that a later change cannot send an alert to the wrong verdict.

This requirement is an addition. All tests use fakes and synthetic field values only, with no image file, no person name and no company name.

#### Acceptance Criteria

1. THE Check_Pipeline test suite SHALL include Hypothesis property tests for `parse_hints` (each 4-digit item is a Last4_Hint, each other item of at least 3 characters is a Name_Fragment_Hint, blank and shorter items are ignored, and the result does not depend on whitespace around items).
2. THE Check_Pipeline test suite SHALL include a Hypothesis property test that, for any Parsed_Alert, any Merchant_Hints value and any Ref_Prefixes value, `decide_route` follows Requirement 11.9 to 11.13.
3. THE Check_Pipeline test suite SHALL include a Hypothesis property test that, for any check without a Paystack_Route, the Verdict code is never `CONFIRMED`, and is `NOT_FOUND` only when the Ledger_Result applied.
4. THE Check_Pipeline test suite SHALL include a Hypothesis property test that, for any screenshot-only check, the Verdict code is `CONFIRMED` only when a Paystack_Result with `status` "CONFIRMED" was returned on a Paystack_Route.
5. THE Check_Pipeline test suite SHALL include a Hypothesis property test that, WHILE the Merchant_Hints value is a Hints_Set and the alert is Beneficiary_Shown without a match, the Merged_Alert always holds BENEFICIARY_NOT_MERCHANT and the Paystack_Callable receives zero calls, even when the alert has a `claimed_reference`.
6. THE Check_Pipeline test suite SHALL include a Hypothesis property test that, WHILE the Merchant_Hints value is not a Hints_Set, BENEFICIARY_NOT_MERCHANT never appears in `Check_Result.parsed.red_flags`, for generated sources that do not themselves hold that code.
7. THE Check_Pipeline test suite SHALL include a Hypothesis property test that, for any inputs, the `reply` holds no Day_Time_Word outside the text of the Risk_Notes of the same Check_Result, so that a reply holds a Day_Time_Word only when a weekend Risk_Note is present.
8. THE Check_Pipeline test suite SHALL include a Hypothesis property test that, for any `explainer` argument (a fake that returns text, returns a non-string or raises), the `reply` is the same as for the `TemplateExplainer`, and the `explainer` receives no call.
9. THE Check_Pipeline test suite SHALL include a Hypothesis property test for Requirement 13 that, for any reader result with no payment details and no usable text, the Check_Result is the fixed Unreadable_Image_Reply result and the Paystack_Callable, network and explainer receive no call.
10. THE Check_Pipeline test suite SHALL include a Hypothesis property test that, for any two Parsed_Alert values, `merge_alerts` merges `beneficiary_bank`, `beneficiary_name`, `beneficiary_account_last4`, `status_text` and `session_id` with the text value first and gaps filled from the screenshot.
11. THE Check_Pipeline test suite SHALL include example regression tests built from field values only. Case A: an amount text "N3,300,000.00" (330000000 kobo), the status text "Transfer Request Successful", a beneficiary that does not match the hints, no reference. The Check_Result has `amount_kobo` 330000000, the red flags TRANSFER_REQUEST_WORDING and BENEFICIARY_NOT_MERCHANT, and the Verdict code `SUSPICIOUS`.
12. THE Check_Pipeline test suite SHALL include the example regression test case B: an amount of 80000000 kobo (NGN 800,000) with a Paystack-style `claimed_reference`, a beneficiary that does not match the hints, and the status text "Transfer Request Successful". The Check_Result has the Verdict code `SUSPICIOUS`, holds both flags TRANSFER_REQUEST_WORDING and BENEFICIARY_NOT_MERCHANT, and the Paystack_Callable received zero calls.
13. THE Check_Pipeline test suite SHALL include the example regression test case C: a bank-style SMS with a balance line, no red flags, no reference and no hints. The Check_Result has the Verdict code `UNVERIFIED` and a `reply` with no Day_Time_Word.
14. THE Check_Pipeline test suite SHALL include example tests for: a matching beneficiary giving a Paystack call (with a Paystack_Shaped_Reference, with an ordinary bank reference that is dropped, and with no reference), a `session_id` alone giving no Paystack call, hints passed through `merchant_hints` and through the Hints_Variable, a Paystack route with a Paystack_Shaped_Reference and no match giving `NOT_FOUND`, the Unreadable_Image_Reply path for an image with no details, an image with no details plus usable text continuing the check, and the hint values being absent from the Check_Result and from captured log output.
15. THE deploy script test suite SHALL include examples showing that `MERCHANT_ACCOUNT_HINTS` is selected when set, left out when empty, listed in `.env.example` with an empty value, and hidden in the plan output.
16. THE deploy script test suite SHALL include examples showing that `PAYSTACK_REF_PREFIXES` is selected when set, left out when empty, listed in `.env.example` with an empty value, and shown in the plan output by name only, as `MERCHANT_ACCOUNT_HINTS` is.
17. THE Check_Pipeline test suite SHALL include a regression example (a): a genuine-looking bank SMS with an ordinary bank reference that is not a Paystack_Shaped_Reference, no beneficiary and no red flags, run with the default Ref_Prefixes. The Check_Result has the Verdict code `UNVERIFIED` and the Paystack_Callable received zero calls.
18. THE Check_Pipeline test suite SHALL include a regression example (b): an alert with a Paystack_Shaped_Reference that the fake Paystack_Callable answers with a checked `NOT_FOUND`. The Check_Result has the Verdict code `NOT_FOUND`.
19. THE Check_Pipeline test suite SHALL include a Hypothesis property test that, for any check whose `claimed_reference` is not a Paystack_Shaped_Reference, the Verdict code is never `NOT_FOUND` unless the Used_References ledger reported that `claimed_reference` as used.
20. THE Check_Pipeline test suite SHALL include a Hypothesis property test that, for any check whose `claimed_reference` is not a Paystack_Shaped_Reference, the Paystack_Alert passed to the Paystack_Callable never holds that reference, and a recording Paystack_Callable never receives it in any field.
21. THE Check_Pipeline test suite SHALL include a Hypothesis property test that, for any Parsed_Alert and any Ref_Prefixes value, `is_paystack_shaped` agrees with a plain restatement of the Paystack_Shaped_Reference definition, and `parse_prefixes` follows Requirement 17.1 to 17.5.
22. THE Check_Pipeline test suite SHALL include example tests for: `ref_prefixes` overriding `PAYSTACK_REF_PREFIXES` (both set to different values), the environment variable read at the moment of the call, a Ghost_Allowed false check where a Paystack `NOT_FOUND` is replaced by the Unavailable_Paystack_Result and the alert is judged alone (`SUSPICIOUS` with a red flag, `UNVERIFIED` without), a Paystack `CONFIRMED` on a route with Ghost_Allowed false still giving `CONFIRMED`, and a used ordinary bank reference giving `NOT_FOUND` with the Already_Used_Reason and no Paystack call.

### Requirement 17: Recognise a Paystack-shaped reference

**User Story:** As a shop owner, I want only references that look like my Paystack references to be searched in Paystack, so that an ordinary bank reference never turns a real transfer into a GHOST verdict.

This requirement is an addition. The functions below live in the Routing_Module and are pure.

#### Acceptance Criteria

1. WHEN `parse_prefixes(raw)` receives a string, THE Routing_Module SHALL split the string at commas, trim each item, ignore each blank item and return the remaining items in lower case, in their original order, as a Ref_Prefixes tuple.
2. IF `raw` is not a string, is None, or yields no item after the split, THEN THE `parse_prefixes` function SHALL return a Ref_Prefixes tuple holding only the Default_Prefix.
3. THE `parse_prefixes` function SHALL return the same Ref_Prefixes for the same `raw` text whatever the case of the letters and whatever whitespace surrounds the items.
4. THE `is_paystack_shaped(reference, prefixes)` function SHALL return true if and only if `reference` is a string that is not blank and, after trimming and without regard to case, starts with at least one item of `prefixes`.
5. THE `is_paystack_shaped` function SHALL return false for a `reference` that is not a string, and for any `prefixes` value that is empty.
6. THE Routing_Module SHALL make `parse_prefixes` and `is_paystack_shaped` pure: no network call, no environment read, no file write, no log line and no raised error for any input.
7. WHERE `ref_prefixes` is a string, THE Run_Check SHALL pass it to `parse_prefixes` and use the result as Ref_Prefixes, in place of the environment.
8. WHERE `ref_prefixes` is None or not a string, THE Run_Check SHALL read the Ref_Prefixes_Variable from the environment at the moment of the call and pass its value to `parse_prefixes`.
9. THE Run_Check SHALL accept `ref_prefixes` as an optional keyword-only parameter after `merchant_hints`, with the default None.
10. WHEN the `claimed_reference` of the Merged_Alert is not a Paystack_Shaped_Reference, THE Run_Check SHALL pass no part of it to the Paystack_Callable.
11. THE Run_Check SHALL write no Ref_Prefixes value to any log, error message, Signals value or Check_Result field.
