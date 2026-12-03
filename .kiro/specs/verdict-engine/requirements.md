# Requirements Document

## Introduction

The Verdict_Engine turns a parsed credit alert, a Paystack result and a pattern-network lookup into one verdict, then builds the reply the shop owner reads. The verdict comes from fixed rules, in the order written in `.kiro/steering/payments-nigeria.md` ("How the verdict is chosen"). A network match can only make an UNVERIFIED verdict stricter (SUSPICIOUS), as in safety rule 1 of `docs/pattern-network-contract.md`. The reply the owner reads is built from fixed text only. It holds no AI free text and can never change the verdict.

The `decide` function lives in `src/ghost_credit/verdict.py`. It is pure: no network, file, clock or AI calls.

Inputs and outputs come from other specs and modules:
- `ParsedAlert` comes from `alert-parser` (`src/ghost_credit/parser.py`). This spec reads `red_flags`, `amount_kobo` and `alert_time`.
- `PaystackResult` is the existing dataclass in `src/ghost_credit/paystack.py`, with the fields `status`, `checked`, `matched_reference`, `amount_kobo`, `paid_at` and `reason`. This spec imports it and does not define a second type with that name. Calling Paystack is out of scope.
- `Verdict` and `LookupResult` come from `pattern-network-hook` (`src/ghost_credit/pattern_network.py`), with the fields named in the contract. This spec reads `matched` and `network_available` from `LookupResult` and fills `code`, `decided_by`, `paystack_checked`, `owner_outcome` and `reasons` of `Verdict`. The `Verdict` dataclass is not extended.

Output shape. `decide(parsed, paystack_result, lookup_result)` keeps its signature and returns a `Verdict` exactly as in the contract. `risk_notes(parsed, *, alert_text, large_amount_kobo)` returns a list of plain-English caution strings. `decide_with_notes(...)` returns a small frozen `Decision` that holds the `Verdict` and the `risk_notes`. Risk notes live only on `Decision`. They never change the verdict code or the red flags.

Out of scope: calling Paystack, calling the pattern network, parsing alerts, screenshots, sending messages to the owner, and any AI model. No AI model is named and no AI call is made, because the cost must be approved first. The Explainer interface, TemplateExplainer, FakeExplainer and the `ai_explainer` module stay in the code but are out of the reply path. `build_reply` keeps its `explainer` parameter for compatibility and ignores it.

## Glossary

- **Verdict_Engine**: The module `src/ghost_credit/verdict.py`, holding Decide_Function, Risk_Notes_Function, Decide_With_Notes, Decision, Explainer, TemplateExplainer, FakeExplainer and Reply_Builder.
- **Decide_Function**: The function `decide(parsed, paystack_result, lookup_result)` that returns a Verdict.
- **Risk_Notes_Function**: The function `risk_notes(parsed, *, alert_text=None, large_amount_kobo=50000000)` that returns a list of Risk_Note strings.
- **Decide_With_Notes**: The function `decide_with_notes(parsed, paystack_result, lookup_result, *, alert_text=None, large_amount_kobo=50000000)` that returns a Decision.
- **Decision**: A frozen dataclass with two fields, `verdict` (a Verdict) and `risk_notes` (a list of Risk_Note strings).
- **Verdict**: The dataclass from `pattern-network-hook` with fields `code`, `decided_by`, `paystack_checked`, `owner_outcome` and `reasons`.
- **Verdict_Code**: One of the four strings `CONFIRMED`, `NOT_FOUND`, `SUSPICIOUS`, `UNVERIFIED`.
- **Owner_Label**: The word shown to the owner for a Verdict_Code: `ALIVE` for CONFIRMED, `GHOST` for NOT_FOUND, `SUSPICIOUS` for SUSPICIOUS and `UNVERIFIED` for UNVERIFIED.
- **ParsedAlert**: The dataclass from `alert-parser`. Its `red_flags` field is a list of Red_Flag_Code strings. It has no field for the raw alert text.
- **Red_Flag_Code**: A string in `red_flags`. The known codes are the entries of `RED_FLAG_CODES` in `src/ghost_credit/parser.py`: SENDER_ID_MISMATCH, BALANCE_LINE_MISSING, AMOUNT_FORMAT_ODD, DATE_ODD, PRESSURE_LANGUAGE, SCREENSHOT_EDIT_SIGNS and, as the last entry, TRANSFER_REQUEST_WORDING (added by `alert-parser`). The Verdict_Engine also knows CONTAINS_LINK and BENEFICIARY_NOT_MERCHANT, which `alert-parser` is to add to `RED_FLAG_CODES`.
- **PaystackResult**: The existing dataclass `ghost_credit.paystack.PaystackResult` with fields `status` (`CONFIRMED`, `NOT_FOUND` or `UNAVAILABLE`), `checked`, `matched_reference`, `amount_kobo`, `paid_at` and `reason`.
- **Paystack_Confirmed**: A PaystackResult whose `status` equals `CONFIRMED`.
- **Paystack_No_Match**: A PaystackResult whose `status` equals `NOT_FOUND` and whose `checked` is True.
- **No_Paystack_Check**: Any Paystack input that is neither Paystack_Confirmed nor Paystack_No_Match. This covers a PaystackResult with `status` `NOT_FOUND` and `checked` False, a PaystackResult with `status` `UNAVAILABLE`, None, and any value that is not a PaystackResult or has an unreadable `status` or `checked`.
- **LookupResult**: The dataclass from `pattern-network-hook` with fields including `network_available` and `matched`, both booleans.
- **Network_Match**: A LookupResult whose `network_available` is True and whose `matched` is True.
- **Risk_Note**: A plain-English caution string produced by Risk_Notes_Function. A Risk_Note is advice only and is not a reason.
- **Alert_Text**: The optional keyword argument `alert_text` (a string or None) that carries the text of the alert, because ParsedAlert has no raw text field.
- **Large_Amount_Threshold**: The keyword argument `large_amount_kobo`, an integer number of kobo. The default is 50000000 (NGN 500,000).
- **Lagos_Time**: Time at offset +01:00. A naive `alert_time` is Lagos_Time. An aware `alert_time` is converted to +01:00.
- **Explainer**: An interface with one method, `explain(verdict, parsed, risk_notes)`, that returns text as a string. It stays in the code but is not used to build a reply.
- **TemplateExplainer**: The Explainer that builds text from fixed templates, with no AI call and no network call. It stays in the code and is not used to build a reply.
- **FakeExplainer**: A test implementation of Explainer that returns a fixed, deterministic string and makes no external call.
- **Reply_Builder**: The function `build_reply(verdict, parsed, explainer, risk_notes=None)` that returns the final reply string for the owner. The `explainer` parameter is kept for compatibility and is ignored.
- **Check_Reminder**: The exact sentence `Check your own bank app before releasing goods.`
- **Confirmed_Reply**: The exact sentence `Paystack confirms the money is in. You can release the goods.`
- **Reply_Headline**: The fixed first line of a reply for a Verdict_Code other than `CONFIRMED`, as set in Requirement 6.
- **Flags_Heading**: The exact line `Red flags found:`
- **Flag_Line**: A line that starts with `- ` followed by the plain-English sentence for one Red_Flag_Code, taken from this table:
  - SENDER_ID_MISMATCH: `The message came from a phone number, not from a bank.`
  - BALANCE_LINE_MISSING: `The alert has no available balance line, which banks normally include.`
  - AMOUNT_FORMAT_ODD: `The amount is written in a strange way.`
  - DATE_ODD: `The date on the alert looks wrong.`
  - PRESSURE_LANGUAGE: `The message pushes you to release goods before you can check.`
  - SCREENSHOT_EDIT_SIGNS: `The screenshot shows signs it may have been edited.`
  - TRANSFER_REQUEST_WORDING: `The message says a transfer was requested, not received.`
  - CONTAINS_LINK: `The message has a link in it.`
  - BENEFICIARY_NOT_MERCHANT: `The payment was made to an account that is not yours.`
  - any other entry, including a non-string: `Something else about this alert looks wrong.`
- **No_Flags_Line**: The exact line `No red flags found in the document.`
- **Weekend_Note**: The Risk_Note `Sent late on a Friday or at the weekend, a common time for fake alerts.`
- **Link_Note**: The Risk_Note `Do not click any link in this message.`
- **Day_Time_Word**: Any of the whole words monday, tuesday, wednesday, thursday, friday, saturday, sunday, weekend, time, hour, minutes, o'clock, am, pm, night, morning, today and tonight, matched ignoring letter case.

## Requirements

### Requirement 1: Choose the verdict from Paystack and red flags

**User Story:** As a shop owner, I want the verdict to follow fixed rules, so that the same alert always gets the same answer.

#### Acceptance Criteria

1. WHEN the Paystack input is Paystack_Confirmed, THE Decide_Function SHALL return a Verdict with code `CONFIRMED`.
2. WHEN the Paystack input is Paystack_No_Match, THE Decide_Function SHALL return a Verdict with code `NOT_FOUND`.
3. WHEN the Paystack input is No_Paystack_Check and the ParsedAlert `red_flags` list holds one or more entries, THE Decide_Function SHALL return a Verdict with code `SUSPICIOUS`.
4. WHEN the Paystack input is No_Paystack_Check and the ParsedAlert `red_flags` list is empty and the LookupResult is not a Network_Match, THE Decide_Function SHALL return a Verdict with code `UNVERIFIED`.
5. THE Decide_Function SHALL apply rules 1 to 4 of "How the verdict is chosen" in `.kiro/steering/payments-nigeria.md` in that order and stop at the first rule that applies.
6. THE Decide_Function SHALL count any non-empty `red_flags` list as one or more red flags, including a list that holds a code outside the known Red_Flag_Code values.

### Requirement 2: Limit the effect of the pattern network

**User Story:** As a shop owner, I want a network match to only make a verdict stricter, so that a shared database can never approve a fake alert.

#### Acceptance Criteria

1. WHEN the Paystack input is No_Paystack_Check and the ParsedAlert `red_flags` list is empty and the LookupResult is a Network_Match, THE Decide_Function SHALL return a Verdict with code `SUSPICIOUS`.
2. WHEN the Paystack input is Paystack_Confirmed, THE Decide_Function SHALL return code `CONFIRMED` for every LookupResult value.
3. WHEN the Paystack input is Paystack_No_Match, THE Decide_Function SHALL return code `NOT_FOUND` for every LookupResult value.
4. THE Decide_Function SHALL return code `CONFIRMED` only when the Paystack input is Paystack_Confirmed.
5. WHERE the LookupResult has `network_available` False, THE Decide_Function SHALL return the same Verdict code as it returns for a LookupResult of None.

### Requirement 3: Fill the Verdict fields and reasons

**User Story:** As a shop owner, I want short plain-English reasons, so that I understand why I got this answer.

#### Acceptance Criteria

1. THE Decide_Function SHALL set `decided_by` to `"rules"` in every Verdict.
2. THE Decide_Function SHALL set `owner_outcome` to `"unknown"` in every Verdict.
3. THE Decide_Function SHALL set `paystack_checked` to True when the Paystack input is Paystack_Confirmed or Paystack_No_Match, and to False otherwise.
4. THE Decide_Function SHALL set `reasons` to a non-empty list of strings written in plain English, each string of 1 to 120 characters.
5. IF a reason is longer than 120 characters, THEN THE Decide_Function SHALL cut the reason to its first 120 characters, so that the limit holds for every reason whatever its source.
6. WHEN the Verdict code is `SUSPICIOUS` because of red flags, THE Decide_Function SHALL include one reason for each entry of `red_flags`, written in everyday words, naming no Red_Flag_Code, using the sentence of the Flag_Line table without its `- ` prefix.
7. WHEN the Verdict code is `SUSPICIOUS` because of a Network_Match, THE Decide_Function SHALL include one reason stating that the pattern network has seen a similar alert.
8. WHEN the Verdict code is `CONFIRMED`, THE Decide_Function SHALL include one reason stating that Paystack found a matching payment.
9. WHEN the Verdict code is `NOT_FOUND`, THE Decide_Function SHALL include one reason stating that Paystack found no matching payment.
10. WHEN the Verdict code is `UNVERIFIED`, THE Decide_Function SHALL include one reason stating that no Paystack check was possible and no red flags were found.
11. THE Decide_Function SHALL leave every Risk_Note out of `reasons`.
12. WHEN the Paystack input is Paystack_No_Match and its `reason` equals the constant `REASON_ALREADY_USED` of `src/ghost_credit/paystack.py` (`"This payment was already used for an earlier check"`), THE Decide_Function SHALL return a Verdict with code `NOT_FOUND` whose `reasons` holds that exact sentence in place of the reason in criterion 9, and SHALL keep `paystack_checked` True.
13. THE Decide_Function SHALL write no Day_Time_Word in any reason.

### Requirement 4: Keep the decision pure and total

**User Story:** As a developer, I want the decision to be a safe, side-effect-free function, so that it can sit on the money path without failing.

#### Acceptance Criteria

1. THE Decide_Function, Risk_Notes_Function and Decide_With_Notes SHALL perform no network, file, clock, random or AI calls.
2. WHEN called twice with equal arguments, THE Decide_Function SHALL return equal Verdict values.
3. THE Decide_Function SHALL return a Verdict whose code is one of the four Verdict_Code values for every input, including None for any argument.
4. IF the Paystack input is None, is not a PaystackResult, or has an unreadable `status` or `checked`, THEN THE Decide_Function SHALL treat the input as No_Paystack_Check.
5. IF the ParsedAlert is None or its `red_flags` value is not a list, THEN THE Decide_Function SHALL treat `red_flags` as empty.
6. IF the LookupResult is None or lacks a boolean `matched` or `network_available` value, THEN THE Decide_Function SHALL treat the LookupResult as not a Network_Match.
7. THE Decide_Function SHALL leave its three arguments unchanged.
8. IF an unexpected error occurs inside the Decide_Function, THEN THE Decide_Function SHALL return a Verdict with code `UNVERIFIED`, `decided_by` `"rules"` and one reason stating that the check could not be completed.

### Requirement 5: Add risk notes that never change the verdict

**User Story:** As a shop owner, I want extra cautions about risky timing, large amounts and rushed collection, so that I take more care even when the verdict is the same.

#### Acceptance Criteria

1. THE Decide_With_Notes SHALL return a Decision whose `verdict` equals the Verdict that the Decide_Function returns for the same ParsedAlert, Paystack input and LookupResult.
2. THE Decide_With_Notes SHALL leave the `red_flags` of the ParsedAlert unchanged.
3. WHEN the `alert_time` of the ParsedAlert, read as Lagos_Time, falls on a Friday at or after 14:00, or on a Saturday, or on a Sunday, THE Risk_Notes_Function SHALL include the note `Sent late on a Friday or at the weekend, a common time for fake alerts.`
4. WHEN the `amount_kobo` of the ParsedAlert is an integer at or above the Large_Amount_Threshold, THE Risk_Notes_Function SHALL include the note `Large amount. Take extra care before releasing goods.`
5. WHEN the Alert_Text contains the word rider, dispatch or driver, or the phrase "pick up now" or "pickup now", THE Risk_Notes_Function SHALL include the note `Someone is coming to collect at once. Do not release goods until the money shows in your bank app.`
6. THE Risk_Notes_Function SHALL match the words and phrases of criterion 5 as whole words, ignoring letter case, treating each run of whitespace as one space and replacing curly quotes with straight quotes before matching.
7. THE Risk_Notes_Function SHALL take the Alert_Text as the optional keyword argument `alert_text`, and WHEN `alert_text` is None or not a string, THE Risk_Notes_Function SHALL add no note under criterion 5.
8. THE Risk_Notes_Function SHALL take the Large_Amount_Threshold as the keyword argument `large_amount_kobo`, as an integer number of kobo with the default 50000000, and SHALL use no floating-point value for money.
9. IF `large_amount_kobo` is not an integer, or is a boolean, THEN THE Risk_Notes_Function SHALL use the default 50000000.
10. IF the `alert_time` is None, THEN THE Risk_Notes_Function SHALL add no note under criterion 3, and IF the `amount_kobo` is None or not an integer, THEN THE Risk_Notes_Function SHALL add no note under criterion 4.
11. THE Risk_Notes_Function SHALL return each note at most once, in the order of criteria 3, 4, 5 and 14, and SHALL return an empty list when no note applies.
12. IF an unexpected error occurs inside the Risk_Notes_Function, THEN THE Risk_Notes_Function SHALL return an empty list.
13. THE Risk_Notes_Function SHALL leave its ParsedAlert argument unchanged.
14. WHEN the `red_flags` of the ParsedAlert include CONTAINS_LINK, THE Risk_Notes_Function SHALL include the Link_Note after every other Risk_Note it returns.

### Requirement 6: Build the reply from fixed text

**User Story:** As a shop owner, I want a short reply made of fixed, predictable text, so that I know what to do next and no free-written text can mislead me.

#### Acceptance Criteria

1. THE Reply_Builder SHALL build every reply only from fixed text, the Verdict code, the `red_flags` of the ParsedAlert and the Risk_Notes, with no AI free text.
2. THE Reply_Builder SHALL accept the `explainer` argument and ignore it, and SHALL call no method of it.
3. WHEN the Verdict code is `CONFIRMED`, THE Reply_Builder SHALL return exactly the Confirmed_Reply, with no flags section, no Risk_Note and no Check_Reminder.
4. WHEN the Verdict code is `NOT_FOUND`, `SUSPICIOUS` or `UNVERIFIED`, THE Reply_Builder SHALL build the reply from these parts in this order: (a) the Reply_Headline; (b) a blank line, then the flags section of criterion 6 or 7; (c) a blank line, then the Risk_Notes of criterion 8, when there are any; (d) a blank line, then the Check_Reminder as the last line.
5. THE Reply_Builder SHALL use these Reply_Headline lines: `GHOST. Hold the goods. Paystack has no matching payment for this alert.` for `NOT_FOUND`, `SUSPICIOUS. Hold the goods. This alert has warning signs.` for `SUSPICIOUS`, and `UNVERIFIED. Check first before you release anything. Nothing here proves this alert either way.` for `UNVERIFIED`.
6. WHEN the ParsedAlert `red_flags` list holds one or more entries, THE Reply_Builder SHALL write the Flags_Heading, then one Flag_Line for each entry in list order.
7. WHEN the ParsedAlert `red_flags` list is empty, THE Reply_Builder SHALL write the No_Flags_Line as the only line of the flags section, with no Flags_Heading.
8. THE Reply_Builder SHALL write each Risk_Note on its own line, in the order given, and SHALL leave out the blank line and the section when there is no Risk_Note.
9. WHEN the `red_flags` of the ParsedAlert include CONTAINS_LINK and the Link_Note is not among the Risk_Notes given, THE Reply_Builder SHALL add the Link_Note after the last Risk_Note.
10. WHEN the Verdict code is `NOT_FOUND` and the Verdict `reasons` include the sentence `REASON_ALREADY_USED` (`"This payment was already used for an earlier check"`), THE Reply_Builder SHALL write the Reply_Headline as exactly `GHOST. Hold the goods. This payment was already used.` and SHALL leave the headlines of all other cases unchanged.
11. THE Reply_Builder SHALL use plain English, name no Red_Flag_Code or other code name, and name or accuse no customer.
12. THE Reply_Builder SHALL leave the Verdict unchanged and SHALL return a string for every input, including None for any argument.
13. IF the Verdict code is not one of the four Verdict_Code values or cannot be read, THEN THE Reply_Builder SHALL build the reply as for `UNVERIFIED`.
14. IF the `red_flags` value is not a list, THEN THE Reply_Builder SHALL treat `red_flags` as empty, and IF a Risk_Note is not a string, THEN THE Reply_Builder SHALL leave that Risk_Note out.
15. THE Verdict_Engine SHALL keep the Explainer interface, TemplateExplainer, FakeExplainer and the `ai_explainer` module in the code, unchanged in behaviour, and THE Reply_Builder SHALL call none of them.
16. THE Verdict_Engine SHALL contain no AI model name, no AI client and no AI call.

### Requirement 7: Keep the confirmed sentence and the check reminder exact

**User Story:** As a shop owner, I want a confirmed reply only when Paystack confirms, and the bank-app reminder on every other reply, so that I never release goods on a fake alert.

#### Acceptance Criteria

1. WHEN the Verdict code is `NOT_FOUND`, `SUSPICIOUS` or `UNVERIFIED`, THE Reply_Builder SHALL return a reply that ends with the Check_Reminder exactly as written in the Glossary, with no characters after it, and with the Check_Reminder appearing once.
2. WHEN the Verdict code is `NOT_FOUND`, `SUSPICIOUS` or `UNVERIFIED`, THE Reply_Builder SHALL return a reply that holds either the Flags_Heading or the No_Flags_Line.
3. THE Reply_Builder SHALL return the Confirmed_Reply only when the Verdict code is `CONFIRMED`.
4. IF the ParsedAlert carries a `screenshot_phash` and the Paystack input is not Paystack_Confirmed, THEN THE Decide_Function SHALL return a Verdict whose code is not `CONFIRMED`, and THE Reply_Builder SHALL return a reply that is not the Confirmed_Reply and does not start with `ALIVE`.
5. THE Reply_Builder SHALL place the Risk_Notes after the flags section and before the Check_Reminder, and SHALL never place a Risk_Note in `reasons`.
6. WHEN called twice with equal arguments, THE Reply_Builder SHALL return equal replies.

### Requirement 8: Test the engine with properties and examples

**User Story:** As a developer, I want automated tests for the safety rules, so that a later change cannot weaken them.

#### Acceptance Criteria

1. THE Verdict_Engine test suite SHALL include a Hypothesis property test that, for any LookupResult, including any Network_Match, and any Paystack input that is not Paystack_Confirmed, the returned code is not `CONFIRMED`.
2. THE Verdict_Engine test suite SHALL include a Hypothesis property test that, for any ParsedAlert, any LookupResult and a Paystack_Confirmed input, the returned code equals `CONFIRMED`.
3. THE Verdict_Engine test suite SHALL include a Hypothesis property test that, for any ParsedAlert that carries a `screenshot_phash` and an empty `red_flags` list, any LookupResult and any Paystack input that is not Paystack_Confirmed, the returned code is not `CONFIRMED`.
4. THE Verdict_Engine test suite SHALL include a Hypothesis property test that, for any ParsedAlert, Paystack input, LookupResult, `alert_text` and `large_amount_kobo`, the Verdict code of Decide_With_Notes equals the code returned by the Decide_Function and the `red_flags` of the ParsedAlert are unchanged.
5. THE Verdict_Engine test suite SHALL include a Hypothesis property test that, for any inputs including None, the returned code is one of the four Verdict_Code values and `decided_by` equals `"rules"`.
6. THE Verdict_Engine test suite SHALL include a Hypothesis property test that, for any `red_flags` list, including codes outside the known values and long strings, every string in `reasons` has at most 120 characters.
7. THE Verdict_Engine test suite SHALL include one example test for each of rules 1 to 4, and one example test for a Network_Match turning UNVERIFIED into SUSPICIOUS.
8. THE Verdict_Engine test suite SHALL include example tests for the Paystack mapping: `NOT_FOUND` with `checked` False, `UNAVAILABLE`, None and an unreadable value each give No_Paystack_Check.
9. THE Verdict_Engine test suite SHALL include example tests for each Risk_Note, covering Friday at 13:59 (no note), Friday at 14:00 (note), Saturday, Sunday, an aware `alert_time` in another offset, an amount one kobo below and exactly at the threshold, and an `alert_text` with curly quotes and mixed letter case.
10. THE Verdict_Engine test suite SHALL include a Hypothesis property test that every reply for a verdict other than `CONFIRMED` ends with the Check_Reminder, whatever `explainer` value is passed.
11. THE Verdict_Engine test suite SHALL include example tests that a reply for each of the three non-confirmed codes shows the Reply_Headline, the flags section, the Risk_Notes and the Check_Reminder in that order, that the Confirmed_Reply is exact, and that the Link_Note follows the other Risk_Notes.
12. THE Verdict_Engine test suite SHALL use synthetic data only, with no secrets and no real personal data, and SHALL pass with PATTERN_NETWORK set to `off`.
13. THE Verdict_Engine test suite SHALL include a Hypothesis property test (P-new-1) that a reply contains no Day_Time_Word unless the Weekend_Note is among its Risk_Notes.
14. THE Verdict_Engine test suite SHALL include a Hypothesis property test (P-new-2) that a reply built from a ParsedAlert carrying a `screenshot_phash`, with a Paystack input that is not Paystack_Confirmed, is not the Confirmed_Reply and does not start with `ALIVE`.
15. THE Verdict_Engine test suite SHALL include a Hypothesis property test (P-new-3) that the reply for a `CONFIRMED` Verdict equals the Confirmed_Reply.
16. THE Verdict_Engine test suite SHALL include a Hypothesis property test (P-new-4) that every reply for a verdict other than `CONFIRMED` ends with the Check_Reminder and holds either the Flags_Heading or the No_Flags_Line.
17. THE Verdict_Engine test suite SHALL include a Hypothesis property test (P-new-5) that two calls to Reply_Builder with equal arguments return equal replies.
18. THE Verdict_Engine test suite SHALL include example tests for the Flag_Line of CONTAINS_LINK, BENEFICIARY_NOT_MERCHANT and DATE_ODD, and for the Link_Note.

### Requirement 9: Follow the project conventions

**User Story:** As a maintainer, I want the engine to follow the project steering rules, so that it fits the rest of Ghost Credit.

#### Acceptance Criteria

1. THE Verdict_Engine SHALL contain no code from Fake Alert Shield or any other external service.
2. THE Verdict_Engine SHALL hold no secret, token or key in source, tests or logs.
3. WHERE a money amount appears in a reason or reply, THE Verdict_Engine SHALL write it as an integer in kobo.
4. THE Verdict_Engine SHALL import `Verdict` and `LookupResult` from `src/ghost_credit/pattern_network.py`, `ParsedAlert` from `src/ghost_credit/parser.py` and `PaystackResult` from `src/ghost_credit/paystack.py`, without redefining them.

### Requirement 10: Keep day and time words out of the reply

**User Story:** As a shop owner, I want replies that never mention a day or time unless a timing caution applies, so that a reply never sounds like a judgement about when the money arrived.

#### Acceptance Criteria

1. THE Reply_Builder SHALL write no Day_Time_Word in any Reply_Headline, Flag_Line, No_Flags_Line, Flags_Heading, Check_Reminder or Confirmed_Reply.
2. THE Reply_Builder SHALL write the Flag_Line of DATE_ODD as exactly `- The date on the alert looks wrong.`
3. THE Decide_Function SHALL write no Day_Time_Word in any Paystack reason or other reason.
4. WHERE the Risk_Notes come from the Risk_Notes_Function, THE Reply_Builder SHALL let only the Weekend_Note hold a Day_Time_Word, and only when the Weekend_Note is present in the reply.
5. WHEN the Weekend_Note is not among the Risk_Notes of a reply, THE Reply_Builder SHALL return a reply that holds no Day_Time_Word.
