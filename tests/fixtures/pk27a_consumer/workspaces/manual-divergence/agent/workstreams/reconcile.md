---
description: This workspace's own reconciliation procedure, replacing the pack's inherited one and diverging from it by hand.
---
# Workspace reconcile

## When to use

At the close of each demonstration period, and whenever a recorded driver moves.

## Procedure

1. Read the workspace's recorded drivers.
2. Compare each driver with the evidence the pack's check produced.
3. Record a difference with the driver it belongs to.
4. Raise the difference with the demo owner before the next period opens.

## Local note

Steps 1-3 are inherited from the pack. Step 4 is this workspace's own edit and
must survive an upgrade: the pack's next revision must not silently drop it.
