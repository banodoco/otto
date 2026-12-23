# Tasks — Decision and commit boundary

[Plan](plan.md) · [Inputs](inputs.md)

**Task ids:** P2-1, P2-2, P2-3, P2-4, P2-5, RS2, R

**Critical path:** P2-1 → P2-2 → P2-3 → P2-4 → P2-5 → RS2 → R

**Test inventory:** `tests/` transition and effects tests; the `otto/dev`, `astrid-dev` and `2nd-RM` dry-plan fixture; new Authority Map, stale-revision and replay-refusal tests added by P2-2.

| Task / outcome | Route | Depends on | Scope | Focused proof | Progress |
| --- | --- | --- | --- | --- | --- |
| P2-1 Pure `checks.evaluate()` + `transitions.plan() → ChangeSet` | X | — | `otto/checks.py`, `otto/transitions.py` | Plan over unchanged input is byte-identical and writes nothing | [ ] |
| P2-2 `application.apply(change_set, authority, expected_revision)` as sole commit authority over `tasks.md`/`inputs.md`/`plan.md` **and** board posts, with stale-revision + replay rejection, the four separate identities (revision / authorization / custody / replay) and the Authority Map — **extending the existing `otto/application.py` beside `describe`, not a new module** | X | P2-1 | `otto/effects.py`, the existing `otto/application.py`, `otto/release_train.py` | Stale patch refused before mutation; replayed `ChangeSet` refused; competing writers, same-name-different-home, foreign spans, crash-between-effects and lost-ack-across-restart all reconcile or fail closed; the **four refusal proofs** — an **expired/revoked grant**, a **stale holder**, a **valid permission with the wrong holder**, and the **inverse refusal** (a holder with no permission) — each refuse, and the three-argument signature is unchanged (no new positional parameter). Surface C ratchet: non-atomic record-commit sites listed in inputs.md §Surface C appendix do not increase; any new or touched record-commit write inside this card's scope routes through application.apply or is recorded scratch in inputs.md. The writer/replay proof runs from two distinct entrypoints; old vs new canonicalizer agree on Unicode, reordered keys, and unsupported values; each shared resource declares one serialization version and one lock protocol (within P2 scope). | [ ] |
| P2-3 Separate the `boards` codec from watch/journal/send; retire `_api` / `_board_binding` | X | P2-2 | `otto/boards.py`, `otto/effects.py`, `otto/send.py` | Codec is the only board grammar; the Authority Map covers board posts; privates no longer reached | [ ] |
| P2-4 Fold `health` into checks over board state | X | P2-3 | `otto/health.py` | Health is a pure projection; no second engine, no state | [ ] |
| P2-5 Declarative task lifecycle in `pack:delivery` on the existing `transitions.plan()` engine, replacing `otto_dev.py`'s `*-transition` sections | X | P2-4 | `templates/delivery/**`, `otto/transitions.py`, `otto/effects.py` (narrow additive guard/effect primitives only), `dev/projects/p2-decision-and-commit-boundary/evidence/` | `otto/dev` → `astrid-dev` → `2nd-RM` dry-plan parity; each new primitive mapped 1:1 to the section it replaces; the seven sections gone on the proof branch | [ ] |
| RS2 Review the commit boundary before first live write, at most 1 round | S | P2-5 | Read-only | Independent verdict; Authority Map, denial/malformed-board, stale-patch and lost-ack replay proofs attached; the release-gate proof covers `otto/release_train.py`'s three cases — explicitly unselected, selected-but-missing, and present-but-broken — where only explicit nonselection may skip and a required gate refuses visibly before any write or publication | [ ] rounds used: 0 of 1 |
| R Post-RS completion/landing verification: integrated landing, final receipt, post-RS fixes and the adoption-proof bundle | S | RS2 | Read-only | Verdict, package identity, receipt | [ ] rounds used: 0 of 1 |

**Scope notes.** P2-5 is the only task permitted to edit `templates/`; it may not edit a consumer repository — parity is proven by running the pinned checkouts against the new seam, and the deletion itself is an `astrid-dev` adoption handoff. The Authority Map proof and the three refusal proofs (denial/malformed-board, stale patch, lost-ack replay) are mandatory attachments to `RS2`.
