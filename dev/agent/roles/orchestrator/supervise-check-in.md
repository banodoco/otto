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

1. Start with the lane's pulse — `otto pulse lane:<id> --for <name>`, with `<name>` exactly as you post it in `from:` and the default `1h,3h,24h` windows — and [act on what it shows](../../shared/workstreams/check-in.md#act-on-what-the-pulse-shows) before reconciling the managers below you.
2. Compare each promised result with the actual head and task evidence. Check for legitimate waits, review stops and missed messages.
3. Trace a silent manager through the last receipt and host state. Reconcile ownership before any replacement and route unrelated ready work independently.
4. [Escalate](../../shared/workstreams/flags.md) missing decisions and verify the next response. Retain the original request until its outcome is observed.

## Completion

The lane report names resolved waits, pending responses and the next check for each stalled project.
