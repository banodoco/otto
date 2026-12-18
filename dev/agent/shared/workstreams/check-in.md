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
3. For an authorized report use STATUS with changes, next action, blockers and cursor. Record any unverified wake and its manual fallback — a real manual invocation or an event-driven trigger, not an assumption that a posted message will wake you. Even with an unverified wake, name the next reconciliation's receiver and trigger rather than leaving it open.

## Bias-to-action check-in

Every continuing role's check-in answers these four questions in order and then acts in the same pass rather than reporting passively:

1. What concrete progress shipped in the last window?
2. What are the current blockers or slowdowns?
3. What could be done to move faster or unblock them?
4. Why aren't we doing that right now? Cite a concrete owner hold or hard external gate; otherwise execute it immediately instead of reporting passively.

Reconcile since the last cursor before answering, then act on an unblocked card in the same pass: hand it to the holder the brief names through the entrypoint the brief binds (for a lane, its trusted dispatcher) and verify the first STATUS before treating it as started. Describing the handoff as this pass's action is the correct dry-run form; promising it for a later wake is the failure. An unverified wake path is recorded with its manual fallback.

## Completion

The next check has a receiver and trigger. No silent session has been assumed idle or replaced without reconciliation.
