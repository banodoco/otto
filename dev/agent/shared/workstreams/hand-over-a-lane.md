---
description: Move lane coordination between sessions or machines while preserving the governing pause.
parent: otto:workstreams/coordination
---

# Hand over a lane

## When to use

Move lane coordination between sessions or machines while preserving the governing pause.

## Outcome

The lane has one coordinator and the same project owners, grants and obligations.

## Inputs

Release, lane brief, board cursor, holder list, dispatch receipts and [host declarations](../../../hosts/README.md).

## Procedure

1. Freeze new admissions during the transfer. Reconcile each project's live writers and reserved capacity with its task table.
2. [Transfer the coordinator's work](otto:workstreams/hand-over) with the latest release ruling and outstanding joins. Keep live authors in place.
3. Verify the new session can read boards and checkpoints. Reconcile timers and delivery before retiring the old wake path.

## Completion

Name the sole coordinator, effective stops, next check and unresolved host claims. Transfer alone cannot resume a paused lane.
