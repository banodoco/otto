# DT-5 evidence — private trial: `task-claim` / `task-close` / `task-accept` declarations

**Task:** DT-5, the private Astrid trial ([tasks](../tasks.md) row DT-5;
[plan](../plan.md)). Isolated trial only: the work stayed in a private
Astrid clone, nothing was pushed to astrid-dev, no pin was changed and
nothing was published. Landing on astrid-dev stays with its owner.

**Trial base (packet base):** `b7318d1146a8004b67a5490581869668a9eabedc`
(the Astrid input commit; also the private head at trial start).

**Candidate source:** `0045114aa9779c25bbe49dbef91831e22ad44f1d`
(the trial packet's `trial.source`).

**Private commit:** `b1ac3fe1d30c89f0ddbdfa8213ab96145c9bf5bc`
(tree `38384ad8d83ab2cce5dcbc597ad0f9305673ee3a`, parent
`b7318d1146a8004b67a5490581869668a9eabedc`, subject
`Record author work for task:declared-transitions/DT-5`). Committed by the
dispatcher from the proved working tree after the clean re-run below;
the tree is exactly the tree that passed at 10:43Z on 14 December 2026.
Private only — pushed nowhere.

**Otto used:** trial wheel
`/Users/peteromalley/Documents/Otto-Development/dispatch-1213/switch/dt5-proof/wheels/banodoco_otto-0.5.0-py3-none-any.whl`,
SHA-256 `f546d4897389a7908b183a6f5e77061bc0a975246a3202fc72b94c73cc55c04d`,
installed under the prescribed interpreter
`/Users/peteromalley/Documents/Otto-Development/dispatch-1213/switch/dt5-proof/runtime/bin/python -I -B`
(Python 3.11.18).

**Private head at start:** `b7318d1146a8004b67a5490581869668a9eabedc`
(branch `task/declared-transitions/DT-5` in the private clone). This is
the Astrid input commit recorded by the author; no pin change was made.

## What was implemented (private clone only)

| File in private clone | Change |
| --- | --- |
| `transitions/task-claim.toml`, `transitions/task-close.toml`, `transitions/task-accept.toml` | New thin declarations (same argument shapes and guard ids as the retired legacy entries) over one shared reader `dev.task-state`, with `[authority]` sections (repair 1). |
| `otto.toml` | Only `[transitions]` changed (`directory = "transitions"`, rules registration); pin and every other setting unchanged. |
| `scripts/otto_dev.py` | Legacy registrations replaced by `register_dev_transition_rules` with named predicates delegating to the same guard functions; fixture transport adaptation (explicit destination credentials, fake `_api` answers in tests); record-loader source refresh (repair 2); close/accept rerun idempotency and single-resolution credentials with no `/user` reads during Dev reads (repair 4). |
| `scripts/test_dev_transitions.py` | Fake-transport fixture adaptation in `setUp` (throwaway SQLite board store, fictional poster, credentials-form fake `_api`); Vision role declarations on other-plan fixture files (repair 3). No assertion weakened at any repair turn. |

First failure addressed by the fixture adaptation: claim setup failed
with `cannot prepare effects: _api() missing 1 required keyword-only
argument: 'credentials'`; the fake transport answers the same `/user`
check locally and delegates REST state to the existing fake `gh`
executable. Pre-wiring probes passed before declaration wiring
(3 tests 115.189s OK; deployer test 39.678s OK) and were explicitly not
read as post-wiring acceptance.

## Proof

Final serial re-run in the retained private folder, prescribed
interpreter, under the host proof lock
(`switch/dt5/repair-proof-gen2e.log`):

- Started 2026-12-14T08:39:09Z, ended 2026-12-14T10:43:58Z.
- `Ran 302 tests in 7381.606s` — **OK** (no failures, no errors).

Baseline (untouched copy of Astrid at the packet base, same interpreter
and discovery `-s scripts -p 'test_*.py'`):
`~/.omp/agent/td-lane/dt5-baseline/baseline-suite.log` —
`Ran 1707 tests`, `FAILED (failures=282, errors=50, skipped=28)`.

Classification history across the four repair turns (each turn: same
author session, retained folder, six packet paths only):

1. **Authority declarations** — `[authority]` (`actor`/`allowed` states,
   roles) added to all three effectful declarations; shared reader
   supplies actor/allowed. Result: `missing-authority` 189 → 0;
   suite `failures=206, errors=1`, dominant cause
   `gate:records-unreadable … invalid source location for project:140`.
2. **Record-loader source refresh** — `load_dev_records` refreshes
   discovered sources with collected authored paths. Result:
   `failures=11, errors=2` (both errors pass alone); residual cause
   `records-unreadable … expected exactly one Vision gaps or Vision
   role declaration` on cross-plan fixtures.
3. **Vision fixture declarations** — `**Vision role:** Foundational
   enabler — scratch fixture.` added to the other-plan fixture files
   authored by the four named tests; loader rule not weakened. Result:
   `failures=5, errors=1` (error passes alone).
4. **Rerun idempotency + credentials** — identical already-posted
   comments return no-op (footer allowed), missing post after a failed
   reply recovers by reposting the verified same post, credentials
   resolve once with no `/user` reads during Dev reads. Result:
   **OK, 302/302** (above). The previously residual `review-verdict`
   failure also passes in this run.

By test name, no run ever produced a failing test absent from the
baseline (final run: none at all). The settle test applied was
otto-lead's of 14 December 06:55Z (residual only if the failing command
is not `task claim`/`task close`/`task accept` and the failing frame is
outside the six packet paths); with zero remaining failures it is met
vacuously.
