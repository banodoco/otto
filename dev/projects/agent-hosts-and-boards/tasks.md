# Tasks — Agent hosts and boards

[Plan](plan.md) · [Inputs](inputs.md)

Draft cards. Before dispatch, pin exact inputs, reserve paths and agree proof and authority. HB-1 sets the final card boundaries.

**Task ids:** HB-1 to HB-9, RS1 and R.

**Critical path:** HB-1 → RS1 → HB-2 → HB-3 → HB-8 → R → HB-9.

**Test inventory:**
- Otto's boards and effects tests;
- astrid-dev's board, board-health, model-usage, run-prepare and inbox tests.

| Task / outcome | Route | Depends on | Scope | Focused proof | Progress |
| --- | --- | --- | --- | --- | --- |
|  HB-1 Contracts and inventory: delivery and wake, host adapter, health signals, usage record, readiness; adapter location decided Route S: original design later cards build on; proof cannot catch a wrong contract. | S | — | Read-only; astrid-dev Plan 119 and scripts as evidence | Plan 119's BD-1 to BD-5 each kept, dropped or deferred with a reason; each astrid-dev script mapped to Otto or product | [ ] |
| RS1 Review HB-1, one round | S | HB-1 | Read-only | Independent verdict and dispositions | [ ] |
|  HB-2 `otto board read/watch`: cursor, wake filter, watermark, journal, continuation past the comment cap; exactly-once writes by operation identity Route X: ordering and concurrency: exactly-once writes under retries and lost acknowledgement. | X | RS1 | `otto/boards.py`, `otto/effects.py`, CLI | Cursor and wake cases; a wrong recipient and a lost acknowledgement handled; a full board continues; a lost create reply reconciles without a duplicate | [ ] |
| HB-3 Host adapter contract and the Codex-in-Claude-cloud adapter | N | HB-2 | New adapter interface; optional module | Start, wake, heartbeat, restart cap and BLOCKED on a disposable session | [ ] |
| HB-4 Board roster and health signals with settings | N | HB-2 | Health command | Each signal raised on a fixture board; thresholds from settings | [ ] |
| HB-5 Model-usage recorder | N | HB-2 | Append-only record and summary | Observed and self-reported entries; summary | [ ] |
| HB-6 `run prepare` and `run check-start` | N | RS1 | Read-only commands | A mismatched record is refused; blockers separated from owner decisions | [ ] |
| HB-7 Host-specific guidance moved beside adapters | N | HB-3 | `guidance/` | No host text left in core guidance | [ ] |
| HB-8 Otto dev's lanes run on it | N | HB-3, HB-4, HB-5, HB-6, HB-7 | `dev/` | A live addressed message wakes a session; health and usage reports on Otto dev | [ ] |
| R Final review, one round, then the owner's release | S | HB-8 | Read-only, then release | Verdict, package identity, receipt | [ ] |
|  HB-9 astrid-dev adopts Route X: live data migration while sessions run, plus ordering under custody handover. | X | R | In astrid-dev's own release, one family at a time: shadow for a full day of slots, then switch | A real handoff verified before the listed scripts retire; parity on its boards; tested revert | [ ] |
