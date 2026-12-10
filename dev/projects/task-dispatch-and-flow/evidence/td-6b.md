# TD-6b — role queues — evidence

Worker: transitions-dispatch-TD-6b-e1. Base: 88dcda6b476524d91f21a0310db665fb8ef3c064, branch task/task-dispatch-and-flow/TD-6b.

## Delivered

- New `otto/dispatch_queues.py`: `build_queue`/`build_obligations` route every open typed signal in one immutable snapshot to exactly one owning role — TD-7 `ScopeSignal` facts (exact root subject, snapshot owner, coverage, verified resolution only), TD-4 pulse `Signal` flags (computed from the same snapshot unless supplied), known-red validity findings (TD-6a's reader; expired to repair owner, unowned/invalid to the register steward), permission-refusal findings (stay with their decider) and the two-elapsed-opportunities orchestrator next-mover predicate (due basis `elapsed_opportunities`; served slots recorded as evidence only). No board read, native parsing or authority reconstruction; discharge is substantive (verified resolution, moved state, release), so replies, relays and handoffs clear nothing. A signal arriving via both a scope signal/pulse flag or a register entry/snapshot finding routes once. `QueueView.for_scope` spans project/lane/release/workspace including unassigned projects; `for_role` adds overdue escalations as the same obligation identity with `escalated_from`, one level up only.
- `otto/dispatch_config.py`: `ObligationDeclaration`, `parse_obligations` (closed fields, agreement with the declared signal's owner/clear/action/due, one obligation per signal, undeclared signal refuses as `signal-obligation-missing`) and `missing_signal_routes`; `parse_manifest` now wires obligations through `parse_obligations` (stored declarations keep mapping-style access for existing consumers).
- `otto/cli.py`: `_task_queue_parser` registering `otto task queue` beside TD-4's commands and `_task_queue_dispatch` (one `dispatch.snapshot` read, optional `dispatch.health` reader, manifest obligation declarations, `--owed-by`/`--scope`/`--at`/`--window-seconds`/`--json`, exit 1 without dispatch opt-in or on a missing signal route).
- `docs/contract.md`: new dispatch `Role queues` subsection only.
- Tests/fixtures: `tests/test_dispatch_queues.py` (Q01–Q07, routing/span/CLI), obligation cases in `tests/test_dispatch_config.py`, `tests/fixtures/task_dispatch/td-6b/queues.json`, and `tests/test_dispatch_join.py` (J01–J05, lazy TD-2a/TD-2b/TD-3 imports, no mocking of readiness/admission/pulse/known-red/queue logic).

## Proof (exact commands and exit codes)

- `python3 -m unittest discover -s tests -p test_dispatch_queues.py` — exit 0 (11 tests OK: Q01 seven flags one base owner each plus real pulse-flag routing, Q02 E13 typed checkpoints all prefixes with no queue-side read, Q03 KR-1 expiry/escalation same identity one level up, Q04 permission survives relay, Q05 two elapsed opportunities at zero served ticks, Q06 release/condition-move discharge, Q07 steward for unowned entry and `signal-obligation-missing`, declaration routing, span/role filters, CLI).
- `python3 -m unittest discover -s tests -p test_dispatch_config.py` — exit 0 (13 tests OK, includes TD-6b `parse_obligations` cases).
- `python3 -m unittest discover -s tests -p test_cli.py` — exit 0 (17 tests OK; CLI changed).
- `python3 -m unittest discover -s tests -p test_dispatch_views.py` — exit 0 (17 tests OK; extra seam check, TD-4 untouched).
- `tests/test_dispatch_join.py` — NOT RUN, recorded as the card requires. It is authored for R's joined head (TD-2b/TD-3 absent on this base); TD-6b makes no join pass claim. It was not run to make this card look complete.
- Otto check: created venv at /tmp/td6b-venv (`python3 -m venv` exit 0, `pip install -e .` exit 0); first source `otto check` in dev/ exit 1 (`skill-packages-current: generated skill packages are missing`); after `otto skills build` (exit 0), source-built `otto check` in dev/ exit 0. Pinned published 0.4.0 check NOT run: this base contains DT-4's guidance page, so the pinned check fails by construction per dispatcher instruction; proof is on the source-built check and the pin was not chased or edited.
- Reserved symbols `_task_queue_parser` and `_task_queue_dispatch` were free at start; no collision with TD-3's command implementation, upstream ask/health logic, or any production assertion (none touched).

## Remaining claims

- Cross-reader agreement (J01–J05) runs only at R on the joined head; TD-2b admission, TD-3 accept and TD-2a holder projections are not on this base.
- The CLI queue loads obligation declarations from the workspace manifest and consumes snapshot scope signals plus pulse flags; live known-red register entries reach the queue through the snapshot findings a workspace reader supplies (the register binding itself is TD-6a/TD-3 wiring, unchanged here).
- Queued-project activation state and orchestrator elapsed-opportunity counts are caller inputs beyond the snapshot (as in TD-4); defaults are empty.
