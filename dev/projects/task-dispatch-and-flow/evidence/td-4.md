# TD-4 — flow, pulse and readiness views — evidence

Worker: transitions-dispatch-TD-4-e1. Base: 7219c0c7aa6abd4b2d2812f9b35d4c7056cf9390, branch task/task-dispatch-and-flow/TD-4.

## Delivered

- New `otto/dispatch_views.py`: half-open `[start,end)` windows (default 3h); deduplicated counts (starts/releases per attempt, proofs per unique proof event, accepts per confirmed terminal acceptance, blocks per stop, answers per state-moving answer); accepted-attempt claim->first-proof and last-proof->accept samples with null medians when empty; `readiness_view` card check over the TD-7 snapshot value with per-row fixes; `flow_view` (held by state, capacity from the snapshot allocation projection, last start, medians); `pulse_view` at workspace/release/lane/project levels including unassigned projects, held rows (state/next mover/charge/proof age), per-project in-window timelines, and typed `Signal` flags with one owner/action each (OVER CAP, IDLE SLOTS dispatcher, NO CLOSE lead, PROOF WAITING strictly over threshold, SILENT CHATS from HB-4 health, EMPTY QUEUE listing CHECK cards, PLAN NOT ACTIVE, READINESS CHECK, ORCHESTRATOR NEXT MOVER when supplied elapsed opportunities >=2, open scope ask/tool-fault, expired/invalid known-red findings, projection-stale/allocation-unknown/capacity-unknown). Incomplete boards or unevaluable health yield `board-incomplete`/`schedule-coverage-unknown`, counts_unknown, suppressed EMPTY QUEUE/IDLE/NO CLOSE, healthy=false.
- `otto/dispatch_config.py`: `parse_views`, `parse_signals` (optional `threshold_ref`), `parse_health_thresholds`; parse_manifest wires them typed and cross-checks view->signal ids and obligation/signal agreement.
- `otto/dispatch_ports.py`: `HealthPort` protocol, `HealthObservation`, `HB4HealthPort`/`health_observation_from_report` adapting landed HB-4 `board_health` reports (no HB-4 calculation copied).
- `otto/cli.py`: `_task_views_parser`/`_task_views_dispatch`, `otto task ready|flow|pulse` registration; snapshot via the registered `dispatch.snapshot` reader once, optional `dispatch.health` reader; refuses (exit 1) without dispatch opt-in.
- `otto/delivery_guards.py`: `_dispatch_task_readiness` provider hook; `_task_ready` keeps pack-shape source preflight, delegates only when opted in, legacy path unchanged otherwise, fail-closed when opted-in snapshot unavailable.
- `docs/contract.md`: new dispatch `Views` subsection only.
- Tests/fixtures: `tests/test_dispatch_views.py` (V01-V05, 8 imported TD-4 cases, health port, CLI), view cases in `tests/test_dispatch_config.py`, provider-hook cases in `tests/test_delivery_guards.py`, `tests/fixtures/task_dispatch/td-4/views.json`.

## Proof (exact commands and exit codes)

- `python3 -m unittest discover -s tests -p test_dispatch_views.py` — exit 0 (17 tests OK: V01 hand count/durations/proof-age 70/flags, V02 every flag owner/action incl. exactly-60-min not overdue, V03 real TD-7 D05 reader valid READY + all 11 variants CHECK, V04 window edges/replays/prior history/null medians, V05 unknown coverage, HB-4 board_health adaptation, 8 imported cases, CLI parser/dispatch/JSON/refusal).
- `python3 -m unittest discover -s tests -p test_dispatch_config.py` — exit 0 (11 tests OK).
- `python3 -m unittest discover -s tests -p test_delivery_guards.py` — exit 0 (24 tests OK, includes TD-4 hook cases).
- `python3 -m unittest discover -s tests -p test_cli.py` — exit 0 (17 tests OK).
- V03 resolves `valid-D05` to D05's complete unheld input through World/read_dispatch and TD-7's real validator (no fabricated stamp, no TD-3 import).
- Otto check: created venv at /tmp/td4-venv, `pip install -e .` exit 0; first source `otto check` in dev/ exit 1 (`skill-packages-current: generated skill packages are missing`); after `otto skills build` (exit 0), source-built `otto check` in dev/ exit 0. Pinned published 0.4.0 check NOT run as pass/fail evidence: this base contains DT-4's guidance page, so pinned 0.4.0 fails by construction per dispatcher instruction; not chased.
- Reserved symbols `_task_views_parser`, `_task_views_dispatch`, `_dispatch_task_readiness` were absent at start (grep exit 1); no collision.

## Remaining claims

Live HB-4 health observation wiring in a real opted-in workspace (producer of HB-4 reports per board) is the workspace's HealthPort registration; TD-4 proves the port, HB-4 report adaptation with landed `otto.health.board_health`, and fake-port flag production. Queued-project activation state and orchestrator elapsed-opportunity counts are caller-supplied inputs (TD-7 snapshot carries neither); defaults are empty. Real holder/admission equality with TD-2a/TD-2b/TD-3 is deferred to R per card.
