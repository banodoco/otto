# CA-8 — CLI and issue-body UX polish

[Plan](../plan.md) · [Tasks](../tasks.md) · [Inputs](../inputs.md#owner-decisions)

Route `T`. Depends on `CA-7`. Reviewed by `opus-taste` before `R1`.

## Deliverables

- `otto/accounting/render.py` — the scannable CLI tables and the phone-readable issue body.
- `otto/accounting/github_ledger.py` — the body layout the writer emits.
- `tests/accounting/test_render.py` — snapshot tests.

## CLI tables

- One scannable table per report, with headline numbers first: estimated, billed, credit applied, net cash, and `idle_capacity_usd`.
- A subagent tree beneath the lane total so a reader can see root versus child spend at a glance.
- A header line carrying `last_ingested_at`, `basis` (`omp_writetime` or `otto_repriced`) and `omp_version`.

## Issue body

- Phone-readable in 3 seconds: the headline numbers, then the subagent tree, then any unknown-gap callouts.
- One structured `ACCOUNTING` block that the writer replaces in place, keyed by `effective_report_sha256`.
- Explicit callouts for an unknown amount (never rendered as `$0.00`), a suspended/unpriced model, and an `unreconciled_disk_deleted` gap.

## Negative tests

- Snapshot fixtures cover: normal, Bedrock-heavy, Modal-capacity, credit-exhausted, partial-late-bill and unknown-gap.
- An unknown amount renders as `unknown`, not `$0.00`.
- The `ACCOUNTING` block renders identically for an unchanged `effective_report_sha256`.
- The `opus-taste` review records findings on this card.

## Proof

Snapshot tests cover normal, Bedrock-heavy, Modal-capacity, credit-exhausted, partial-late-bill and unknown-gap fixtures; reviewed by `opus-taste`.
