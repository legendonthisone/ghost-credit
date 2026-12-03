# How Ghost Credit used Kiro

This write-up lists only what was actually used in this repo.

## Specs

Every module was specified before it was built: requirements, design and task list in `.kiro/specs/`.

- alert-parser
- screenshot-reader
- pattern-network-hook
- paystack-verifier
- verdict-engine
- check-pipeline
- ai-explainer
- whatsapp-webhook
- the-lab

Later rule changes (amount cross-check, the Paystack routing and reference rule, fixed-text replies, links, the session ID rule) were made by updating the existing specs first, then the code.

## Steering docs

Four always-on steering documents in `.kiro/steering/`:

- product: who it is for, the four verdicts, how replies must sound, what is never said.
- tech: stack, money in kobo, times with the Lagos offset, secrets and cost rules.
- payments-nigeria: credit alert parts, red flags, what Paystack can and cannot confirm, the order of the verdict rules.
- boundaries: standalone product, the empty pattern network socket, repo rules.

## Property-based testing

Correctness properties from the designs are tested with Hypothesis. Examples: an amount written as text round-trips to the same kobo; a screenshot alone never gives ALIVE; a reference that is not Paystack-shaped never gives GHOST unless the used-payment ledger matched; a session ID that matches or is one hour behind never flags; a reply never mentions days or times unless a risk note is present.

## Agent hooks

Two shell-command hooks in `.kiro/hooks/` fire on `PostFileSave`. They run a command, not an AI prompt, so they cost no credits.

- **Run tests on save:** runs `python -m pytest -q` when a `.py` file in `src` or `tests` is saved.
- **Secret scan:** runs the secret check test (`tests/test_example_screenshot_secrets.py`) when a file in `src`, `tests`, `docs` or `scripts` is saved.

Both were seen firing on 3 Dec at 15:08, after Kiro edited `src/ghost_credit/screenshot.py` with its own file edit tool, with the chat in the Default mode (details in `build-log.md`).

Lesson: hooks fire on Kiro's own file edits. In Spec mode Kiro has no file edit tool, so an edit it made there went through a PowerShell command and did not trigger them, because a file written by a terminal command never raises a File Saved event.

## Fetch MCP server

The `fetch` MCP server (`.kiro/settings/mcp.json`) was used to read documentation before building:

- https://developers.facebook.com/docs/whatsapp/cloud-api/reference/media
- https://docs.aws.amazon.com/bedrock/latest/APIReference/API_runtime_Converse.html
- https://docs.aws.amazon.com/bedrock/latest/APIReference/API_runtime_ImageBlock.html
- https://paystack.com/docs/api/transaction/#verify