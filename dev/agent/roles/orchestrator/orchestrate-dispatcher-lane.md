---
description: Reconcile one dispatcher's queue, grants and proof across multiple projects.
parent: workspace:otto-dev:roles/orchestrator/lane-orchestrator
---

# Supervise a dispatcher lane

## When to use

Reconcile one dispatcher's queue, grants and proof across multiple projects.

## Outcome

Eligible work is unblocked without duplicate admission or unearned capacity.

## Inputs

Lane limits, assigned starter, reservations, attempt receipts, pending reviews and task tables.

## Procedure

1. Check release stops first. Match each active attempt to a project-qualified row, current holder and permitted base. Keep uncertain launches reserved.
2. Trace full capacity to actual attempts. Resolve stale proof from earlier holders against the current candidate before releasing a slot.
3. Issue bounded decisions within the grant through the agreed board. Leave worker starts with the [dispatcher](../dispatcher.md) and verify readback, and leave each card's custody claim and tick to that dispatcher ([one recorder per card](../../shared/workstreams/close-task.md#one-recorder-per-card)).

## Completion

Every held slot has a current justification or a named reconciliation action. No task has two starters.
