---
description: Transfer worker admission from individual managers to one designated dispatcher or reverse the switch.
---

# Switch a lane to a dispatcher

## When to use

Transfer worker admission from individual managers to one designated dispatcher or reverse the switch.

## Outcome

Each task has one starter and retains its live attempts and review history.

## Inputs

Accepted mode change, lane grant, [dispatch rules](../../../releases/managed-workers/dispatch.md), reservations and rollback owner.

## Procedure

1. Suspend new admissions. Reconcile all holders, open attempts, grants, outstanding reviews and actual capacity with the old starter.
2. Map each task to the incoming starter and verify the same inventory read-only. Resolve discrepancies before retiring the old launch path.
3. Record the cutover and confirm the incoming starter's first authorized receipt. For rollback stop admissions and repeat reconciliation in reverse.

## Completion

The old and new paths cannot both admit work. Uncertain attempts remain reserved pending evidence.
