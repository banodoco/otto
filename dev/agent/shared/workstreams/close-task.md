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

## Completion

The task has an accessible closure receipt on the intended head, or remains open with ownership preserved.
