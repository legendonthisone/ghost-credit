# Ghost Credit

Ghost Credit helps the person at a small shop's counter spot a fake bank "credit alert" before the goods leave. In many Lagos shops the person taking payment is not the person who holds the bank app, so they cannot simply check the account. Whoever is selling sends the alert SMS text or a screenshot of the transfer to the shop's WhatsApp number and gets a short, fixed-wording answer. Staff never need the owner's bank login to run a check.

| Owner sees | Meaning |
|---|---|
| ALIVE | A matching payment was found in the shop's own Paystack account. Release the goods. |
| GHOST | The payment should be in Paystack and is not, or it was already used for an earlier check. Hold the goods. |
| SUSPICIOUS | Only the document could be judged, and it shows red flags. Hold the goods. |
| UNVERIFIED | Only the document could be judged, and nothing proves it either way. Check first. |

Every answer except ALIVE ends with: "Check your own bank app before releasing goods."

For a plain bank transfer, the bank app still has the final word today. See [What's next](#whats-next).

## What it does

1. Reads the alert (SMS text, screenshot, or both). Screenshots are read by Amazon Nova Pro, which only copies the fields. Our code converts the amount and decides everything else.
2. Runs the red-flag rules on the text: phone-number sender, missing balance line, odd amount, odd date, pressure to release now, "transfer request" wording, links, a payment made to an account that is not the shop's, and a session ID whose embedded time contradicts the printed time.
3. Asks Paystack only when it can. That means the alert carries a Paystack-shaped reference (a prefix from `PAYSTACK_REF_PREFIXES`, default `GC-`, or a match for `PAYSTACK_REF_PATTERN`, default `^T\d{12,18}$`, the format of Paystack payment-page references), or the person paid matches the shop's Paystack-linked account (`MERCHANT_ACCOUNT_HINTS`).
4. Chooses the verdict by fixed rules. No AI writes or changes a verdict reply. The reply is a fixed headline, the red flags in plain English, fixed risk notes and the bank-app reminder.

## Honest limits

- **Only Paystack confirms money.** A screenshot or an SMS alone can never give ALIVE. Without a Paystack match the best answer is UNVERIFIED.
- **Paystack can only see money that moved through Paystack.** A plain transfer into a normal bank account is invisible to it. For those, Ghost Credit judges the document and says so.
- **No edit detection.** Ghost Credit does not detect edited images. It reads the words and numbers in the screenshot and applies rules to them. A well-made forgery with consistent text will look fine. The `SCREENSHOT_EDIT_SIGNS` flag exists for a future reader and is not produced today.
- **Rules are only as good as the formats they know.** The session ID rule applies only to 30-digit IDs. Other layouts are never judged.
- **Reference shape.** Only references that start with a configured prefix or match the pattern go to Paystack. A reference in any other format is judged as a document, and a miss on it never gives GHOST.
- Test mode only. Paystack keys must be test keys.

## Architecture

```
WhatsApp (Meta Cloud API) -> Lambda Function URL -> whatsapp.py
                                                    |
        text -> parser.py      image -> screenshot.py (Nova Pro copies fields)
                      \              /
                       merge (pipeline.py) -> session_id.py (flag)
                                                    |
                                    routing.py: ask Paystack?
                                       yes -> paystack.py (verify by reference or search)
                                       no  -> document only
                                                    |
                          verdict.py: rules choose the verdict, fixed-text reply
                                                    |
        ledger.py (used payments)   lab.py (anonymised log, /lab page)   pattern network: off
```

- `parser.py`, `screenshot.py`, `routing.py`, `session_id.py`, `paystack.py`, `verdict.py` and `pipeline.py` are plain Python with type hints and tests. Money is always an integer in kobo.
- The pattern network socket exists but only a no-op version ships. `PATTERN_NETWORK` is `off`.
- `ai_explainer.py` is kept in the code but is not used for verdict replies.

## Deploy

One AWS Lambda function behind a Function URL. See [docs/deploy.md](docs/deploy.md). Copy `.env.example` to `.env`, fill in test keys, then:

```powershell
python scripts\deploy_lambda.py --dry-run
python scripts\deploy_lambda.py
```

Settings you may need (all in `.env`, never committed): `MERCHANT_ACCOUNT_HINTS` (comma-separated last 4 digits and account-name fragments), `PAYSTACK_REF_PREFIXES` (comma-separated, default `GC-`), `SCREENSHOT_READER` (`fake` or `vision`).

The Lab page at `/lab` shows the newest anonymised checks, with times like "28 Nov, 12:10 PM".

## Privacy

Screenshots are processed in memory and discarded. The check log keeps only the verdict, amount, bank, red-flag codes and reasons for 30 days. It never keeps message text, names, phone numbers, account digits or references. The beneficiary account is reduced to its last 4 digits at read time. Used payments are stored as a keyed hash only. See [PRIVACY.md](PRIVACY.md).

## Tests

```powershell
$env:PATTERN_NETWORK = "off"
python -m pytest
```

Everything passes with `PATTERN_NETWORK=off`. Tests use recorded or fake answers: no AI, AWS, Meta or Paystack calls.

## Benchmarks

### Synthetic benchmark (40 cases, offline)

Run with `python tests/benchmark/benchmark_runner.py`. Paystack answers are recorded.

| Category | Cases | Passed | Verdict given |
|---|---|---|---|
| real | 8 | 8 | ALIVE, UNVERIFIED |
| fake | 8 | 8 | GHOST, SUSPICIOUS |
| reused | 6 | 6 | GHOST |
| edited wording | 6 | 6 | SUSPICIOUS |
| transfer request | 6 | 6 | SUSPICIOUS |
| phishing link | 6 | 6 | SUSPICIOUS |
| **Total** | 40 | 40 | |

Note: the cases were written by us, so they test rule consistency, not real-world accuracy.

### Receipt benchmark (private receipts, real screenshot reader)

`python scripts/run_receipt_benchmark.py <private-folder>` reads a private folder of labelled receipt images (kept outside this repo), runs each through the real reader with no Paystack key and demo merchant hints, and writes `docs/receipt-benchmark.md`. The report holds only case numbers, labels, verdicts, red-flag codes and amounts. Success means no FAKE or SUSPECTED case returns ALIVE and every amount is read correctly. First run (3 Dec 2026, Nova Pro, 14 receipts collected from Nigerian social media):

- 0 of 14 fake or suspected receipts returned ALIVE.
- The amount was read correctly on 12 of 14.
- The receipts' own red flags (transfer-request wording, a session ID that contradicts the printed date) caught 3 of 14 on their own.
- The "not your account" flag (BENEFICIARY_NOT_MERCHANT) fires on almost every row because the benchmark uses a demo merchant, so it is not counted as detection.

Full table, misses included, in [docs/receipt-benchmark.md](docs/receipt-benchmark.md).

## What's next

- **Confirm plain bank transfers without the bank app.** Match each receipt against the shop's own bank credit-alert emails, accepted only when the bank's DKIM signature checks out, so the counter can be told "your bank never received this" for payments Paystack cannot see. Not built yet.
- **Talk to shops first.** Before building it, ask Lagos shop owners, starting at Computer Village, Ikeja, who takes payment when they are not in the shop and how that person knows the money has landed.
- **Fake Alert Shield.** Plug the PatternNetwork socket into a shared scam-memory service, so one shop's catch warns the next shop before the same scammer walks in.

## Pre-existing work

No code was copied from any earlier project. Two rule ideas came from written descriptions of real forged receipts (the "transfer request" wording and the session ID layout). Only the written patterns and a results table were used, never images or names.