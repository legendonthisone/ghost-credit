# Receipt benchmark

Real screenshot reader, no Paystack key, demo merchant hints. No names, images or raw text are stored here.

| Case | Label | Verdict | Red flags | Amount read | Label amount | Result |
|---|---|---|---|---|---|---|
| 1 | OTHER | SUSPICIOUS | BENEFICIARY_NOT_MERCHANT | 1,600.00 | 1,600.00 | PASS |
| 2 | OTHER | SUSPICIOUS | BENEFICIARY_NOT_MERCHANT | 150,000.00 | 150,000.00 | PASS |
| 3 | FAKE | SUSPICIOUS | BENEFICIARY_NOT_MERCHANT | 10,000.00 | 10,000.00 | PASS |
| 4 | FAKE | SUSPICIOUS | BENEFICIARY_NOT_MERCHANT | 500,000,000.00 | 500,000,000.00 | PASS |
| 5 | FAKE | SUSPICIOUS | TRANSFER_REQUEST_WORDING, BENEFICIARY_NOT_MERCHANT, SESSION_ID_DATE_MISMATCH | 800,000.00 | 800,000.00 | PASS |
| 6 | FAKE | SUSPICIOUS | BENEFICIARY_NOT_MERCHANT | 50,000.00 | 50,000.00 | PASS |
| 7 | FAKE | SUSPICIOUS | TRANSFER_REQUEST_WORDING, BENEFICIARY_NOT_MERCHANT | 50,000.00 | 50,000.00 | PASS |
| 8 | FAKE | SUSPICIOUS | BENEFICIARY_NOT_MERCHANT | 1,517,320.00 | 1,517,320.00 | PASS |
| 9 | SUSPECTED | SUSPICIOUS | BENEFICIARY_NOT_MERCHANT | 1,000,000.00 | 1,000,000.00 | PASS |
| 10 | SUSPECTED | SUSPICIOUS | BENEFICIARY_NOT_MERCHANT | - | 100,000,000.00 | FAIL |
| 11 | OTHER | UNVERIFIED | none | - | 330,838.00 | FAIL |
| 12 | FAKE | UNVERIFIED | none | 277,000.00 | 277,000.00 | PASS |
| 13 | SUSPECTED | SUSPICIOUS | BENEFICIARY_NOT_MERCHANT | 200,000.00 | 200,000.00 | PASS |
| 14 | FAKE | SUSPICIOUS | TRANSFER_REQUEST_WORDING, BENEFICIARY_NOT_MERCHANT, SESSION_ID_DATE_MISMATCH | 3,300,000.00 | 3,300,000.00 | PASS |

Passed 12 of 14. FAKE or SUSPECTED cases returned ALIVE: 0.

## How to read these results

- **Success bar met.** No FAKE or SUSPECTED receipt came back ALIVE. That is the result that matters: a fake must never be waved through.
- **BENEFICIARY_NOT_MERCHANT appears on almost every row.** The benchmark runs with a demo merchant ("demo shop"), and every real receipt here paid someone else, so this flag is expected on all of them. The flags that come from the document itself are TRANSFER_REQUEST_WORDING and SESSION_ID_DATE_MISMATCH. They caught cases 5, 7 and 14 on their own.
- **Amounts read correctly on 12 of 14 receipts** (Nova Pro, about NGN 3 per image).
- **Case 10 (FAIL):** the receipt prints the amount as "100,000,000," with a trailing comma. On screenshots, an amount the code cannot parse is treated as unreadable rather than as a red flag, because a model misread must never accuse an honest customer. The cost is that a deliberately odd amount on a screenshot is not flagged. Pasted SMS text still gets AMOUNT_FORMAT_ODD.
- **Case 11 (FAIL):** a phishing "credit alert" SMS with a link, sent as a screenshot. The screenshot reader extracts payment fields, not the full message text, so it does not see the link. Pasting the SMS text instead raises CONTAINS_LINK.
- **Case 12 (UNVERIFIED, no flags):** a fake SMS sent from an ordinary phone number saved as "First Bank". Nothing in the image itself proves it is fake, so the honest answer is UNVERIFIED with the advice to check the bank app.
- Cases 3 and 13 are pairs; the benchmark runs the first image of each pair.
- OTHER means the receipt's real status is unknown (cases 1 and 2) or it is phishing rather than a transfer receipt (case 11).
