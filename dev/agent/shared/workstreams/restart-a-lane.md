---
description: Recover a lane after a pause, holder change or unexplained stall.
parent: otto:workstreams/release-lane-delivery
---

# Restart a lane

## When to use

Recover a lane after a pause, holder change or unexplained stall.

## Outcome

The lane has one verified starter, reconciled assignments and a safe next action.

## Inputs

Release state, effective brief, restart authority, board cursor, host health and checkpoint inventory.

## Procedure

1. Trace the last confirmed activity and distinguish a lost reply from a stopped worker. Reconcile reservations, branches and reviews before retrying.
2. Verify the destination machine and [host bindings](../../../hosts/README.md). Resolve conflicting holders through [lane handoff](hand-over-a-lane.md). Respect all release stops.
3. Confirm the authorized starter can reach the board and recover the same task state. Observe the first permitted action and check for duplicate launches.

## Completion

Record the recovered holder, first receipt and next check, or the exact unresolved gate.
