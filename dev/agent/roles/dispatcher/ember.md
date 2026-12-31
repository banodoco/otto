---
description: Run a bounded task in an isolated Ember workspace when the lane selects that route.
---

# Dispatch a disposable Ember worker

## When to use

Run a bounded task in an isolated Ember workspace when the lane selects that route.

## Outcome

The result is recoverable after the temporary workspace expires.

## Inputs

Explicit route, authorized attempt, approved source, disposable destination and proof receiver.

## Procedure

1. Verify the assigned route and grant against the [dispatch contract](../../../releases/managed-workers/dispatch.md). Reserve the row and record launch intent before activating the worker; the dispatcher is the card's one recorder, so the worker writes no custody and no closure ([one recorder per card](../../shared/workstreams/close-task.md#one-recorder-per-card)).
2. Prepare a clean checkout at the named base. Restrict changes to the packet and preserve the returned head and proof at the agreed destination.
3. Confirm the receiver can retrieve the candidate before releasing the temporary workspace. Reconcile uncertain delivery before retrying.

## Completion

Record the attempt, accessible head, tests, cleanup and remaining claims. No slot is freed solely on host disappearance.
