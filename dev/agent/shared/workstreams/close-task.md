---
description: Verify a READY-PROOF submission before releasing dependent work.
---

# Close an Otto task

## When to use

Verify a READY-PROOF submission before releasing dependent work.

## Outcome

The plan's task event ref reflects an accepted integration or a precise reason to stay open.

## Inputs

Task ID, holder, candidate, base, acceptance criteria, tests run and claims left.

## Procedure

1. Compare the receipt with the held task and actual diff. Reproduce the required [proof](green.md) and satisfy any due [review](otto:workstreams/review).
2. Use the approved integration route. Check the resulting project head for changed inputs and rerun affected proof. Return failures to the holder with exact evidence.
3. On acceptance record completion and its evidence link on the plan's task event ref `refs/otto/tasks/<plan>` (`otto task-events emit`) using the active project procedure. Keep `tasks.md` the plan alone. Reconcile capacity and the [board](otto:workstreams/boards) before admitting dependents.

## One recorder per card

Execution state lives on the plan's task event ref, not in a `tasks.md` edit, and exactly one role writes it for a card:

- the orchestrator that gave the `GO`, on a direct lane — one `claim` for the confirmed pickup, naming the holder and the base it started from;
- the provisioned dispatcher, on a dispatcher-driven lane — the same one `claim`, and never in addition to the GO-giving orchestrator;
- the authorized integrator — one `tick` after it has verified the durable acceptance itself, with the terminal receipt and the integrated commit.

A worker or a chat returns evidence (READY-PROOF) and writes no custody and no closure. The merge that lands the card is its receipt, never a second tick: one tick per card, and none before the acceptance is durable. Release custody a lane abandons with `--kind release` and its reason. Read the ref before you write and after any uncertain write — `otto task-events show --plan <plan>`, and `otto task-events sync --plan <plan>` to reconcile this checkout — rather than retrying blind.

No tick pull request, no new `[records]` binding, no generic merge hook and no historical backfill; `otto pulse` and brief generation write nothing.

## Completion

The task has an accessible closure receipt on the intended head, or remains open with ownership preserved.
