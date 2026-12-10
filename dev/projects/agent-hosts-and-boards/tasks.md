# Tasks — Agent hosts and boards

[Plan](plan.md) · [Inputs](inputs.md)

Draft cards. Before dispatch, pin exact inputs, reserve paths and agree proof and authority. HB-1 sets the final card boundaries.

**Task ids:** HB-1 to HB-9, HB-2a/2b/2c, RS1 and R.

**Critical path:** HB-1 → RS1 → {HB-2a, HB-6}; RS1 + main-landed DT-3b → HB-2b. HB-2a + HB-2b → {HB-3 → HB-7, HB-4}; HB-2a → HB-5. {HB-3, HB-4, HB-6, HB-7} → HB-8 → R → owner's release + SW-9 handoff receipt + owner landing ruling → HB-9. HB-5 is optional and does not hold HB-8 or R.

**Test inventory:**
- Otto's boards and effects tests;
- astrid-dev's board, board-health, model-usage, run-prepare and inbox tests.

| Task / outcome | Route | Depends on | Scope | Focused proof | Progress |
| --- | --- | --- | --- | --- | --- |
| HB-1 **Contracts and inventory:** delivery and wake, host adapter, health signals, usage record, readiness; adapter location decided. Route S: original design later cards build on; proof cannot catch a wrong contract. | S | — | Read-only; astrid-dev Plan 119 and scripts as evidence | Plan 119's BD-1 to BD-5 each kept, dropped or deferred with a reason; each astrid-dev script mapped to Otto or product | [x] [MERGED](https://github.com/banodoco/otto/issues/132#issuecomment-7573474976) a4bc26c |
| RS1 **Review HB-1** (at most 1 round). | S | HB-1 | Read-only | Independent verdict and dispositions | [x] [ACCEPT](https://github.com/banodoco/otto/issues/132#issuecomment-7573971220) rounds used: 1 of 1 |
| RS1.1 **Make logical-message delivery deduplication explicit.** Nonblocking clarification from RS1 Finding 1. | N | HB-1 | `evidence/hb-1.md` §§5.1–5.2 and a small worked example; no code or authority change | Two distinct native comment IDs with one logical ID and identical payload reuse one delivery receipt and emit no second host signal; changed payload under that logical ID is a conflict | [x] [MERGED](https://github.com/banodoco/otto/issues/132#issuecomment-7574542579) d287dae |
| HB-2a **`otto board read/watch`:** cursor, wake filter, watermark, journal and continuation past the comment cap. Route X from 10 December 2026: two Muse Ember workers exited without a commit, the second on its sole retry, so the card moved from N on Ember to one ChatGPT chat at Extra High and does not return to Ember ([GO](https://github.com/banodoco/otto/issues/132#issuecomment-7575928424)). | X | RS1 | `otto/boards.py` read/watch functions and CLI | Cursor and wake cases; a wrong recipient is filtered; a full board continues; unchanged reads use the conditional-request cache | [x] [MERGED](https://github.com/banodoco/otto/issues/132#issuecomment-7578218408) 1776ca2 |
| HB-2b **Exactly-once board writes by operation identity**, consuming DT-3b's safe-send helper and unknown-outcome contract. Route X: ordering and concurrency under retries and lost acknowledgement. | X | RS1 | Cross-project prerequisite: main-landed DT-3b. Scope: `otto/boards.py` write functions, `otto/effects.py`, CLI, DT-3b `otto/send.py` reuse | A lost create reply reconciles without a duplicate; conflicting content under one operation identity refuses; an unknown outcome pauses rather than resending | [ ] |
| HB-2c **Checked bodies on post, and original-message proof on read.** Route X: ordering and verification under edits are easy to get subtly wrong, and two lanes build on it. | X | RS1, HB-2a, HB-2b | `otto/boards.py`: the body-form registry and its pre-post check, and the read's original receipt or edit provenance; the post and read CLI. Forms come from the workspace's declared message vocabulary, with no Astrid-specific prose in Otto | A post whose body does not match its type's declared form is refused before any network call, and the refusal names the fields and shows the required form. A read returns a verified original receipt or edit provenance for each message; a fresh reader with no journal is refused an authoritative message whose original it cannot verify; an unedited message and a correction posted as a new message both pass | [ ] |
| HB-3 **Host adapter contract and the Codex-in-Claude-cloud adapter.** | N | HB-2a, HB-2b | New adapter interface; optional module | Start, wake, heartbeat, restart cap and BLOCKED on a disposable session | [ ] |
| HB-4 **Board roster and health signals with settings.** | N | HB-2a, HB-2b | Health command | Each signal raised on a fixture board; thresholds from settings | [ ] |
| HB-5 **Model-usage recorder.** Optional at the release cut line; it does not gate HB-8 or R. | N | HB-2a | Append-only record and summary | Observed and self-reported entries; summary | [x] [MERGED](https://github.com/banodoco/otto/issues/132#issuecomment-7579007113) 0df65ca |
| HB-6 **`run prepare` and `run check-start`.** | N | RS1 | Read-only commands | A mismatched record is refused; blockers separated from owner decisions | [x] [MERGED](https://github.com/banodoco/otto/issues/132#issuecomment-7575085201) 423efb2 |
| HB-7 **Host-specific guidance moved beside adapters.** | N | HB-3 | `guidance/` | No host text left in core guidance | [ ] |
| HB-8 **Otto dev's lanes run on it.** | N | HB-3, HB-4, HB-6, HB-7 | `dev/` | A live addressed message wakes a session; health reports on Otto dev | [ ] |
| R **Final review** (at most 1 round), then the owner's release. | S | HB-8 | Read-only, then release | Verdict, package identity, receipt | [ ] rounds used: 0 of 1 |
| HB-9 **astrid-dev adopts.** Route X: live data migration while sessions run, plus ordering under custody handover. | X | R | After the owner's release, SW-9 handoff receipt and owner landing ruling, in astrid-dev's own Release 18 or later, one family at a time: shadow for a full day of slots, then switch | A real handoff verified before the listed scripts retire; parity on its boards; tested revert | [ ] |
