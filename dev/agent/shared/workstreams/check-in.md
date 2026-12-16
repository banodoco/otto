---
description: Reconcile an active assignment on wake, resume or a reporting milestone.
parent: otto:workstreams/coordination
applies_to: leader, orchestrator, manager, worker
---

# Check in on Otto work

## When to use

Reconcile an active assignment on wake, resume or a reporting milestone.

## Outcome

The receiver can see what changed, who acts next and which dependency is stuck.

## Inputs

The previous cursor, task table, live attempts, [host schedule](../../../hosts/README.md) and accepted cadence.

## Procedure

1. Read messages since the cursor and compare claims against branches, reviews and task evidence.
2. Trace each missed action to its holder. Continue independent work within authority. Route unresolved questions through [flags](flags.md).
3. For an authorized report use STATUS with changes, next action, blockers and cursor. Record any unverified wake and its manual fallback.

## Completion

The next check has a receiver and trigger. No silent session has been assumed idle or replaced without reconciliation.
