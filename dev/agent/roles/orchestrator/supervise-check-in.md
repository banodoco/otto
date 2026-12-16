---
description: Reconcile manager progress and recover stalled handoffs at a lane check-in.
parent: workspace:otto-dev:roles/orchestrator/lane-orchestrator
---

# Supervise project managers

## When to use

Reconcile manager progress and recover stalled handoffs at a lane check-in.

## Outcome

Each manager has a verified next step without duplicate writers.

## Inputs

Previous manager commitments, board cursors, branch activity, task status and host health.

## Procedure

1. Compare each promised result with the actual head and task evidence. Check for legitimate waits, review stops and missed messages.
2. Trace a silent manager through the last receipt and host state. Reconcile ownership before any replacement and route unrelated ready work independently.
3. [Escalate](../../shared/workstreams/flags.md) missing decisions and verify the next response. Retain the original request until its outcome is observed.

## Completion

The lane report names resolved waits, pending responses and the next check for each stalled project.
