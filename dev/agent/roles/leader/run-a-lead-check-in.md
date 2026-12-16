---
description: Verify release movement and resolve missed commitments at the agreed checkpoint.
parent: otto:workstreams/coordination
---

# Run a Lead check-in

## When to use

Verify release movement and resolve missed commitments at the agreed checkpoint.

## Outcome

Every stalled dependency has an evidenced cause, decision or owner.

## Inputs

Release master, previous report, lane cursors, outstanding requests, current branches and review evidence.

## Procedure

1. Compare what each lane promised with what actually landed. Distinguish an authorization, a launch, a proof receipt and an integrated result.
2. Trace overdue requests to the original message and receiver. Check for access failures or holds before intervention. Resolve authorized joins and [flag](../../shared/workstreams/flags.md) owner decisions.
3. Check the supplier’s integrated revision and proof against the consumer’s actual branch and next dispatch decision. Keep the dependency open until the wait clears for the right holder. [Report](../../shared/workstreams/check-in.md) the change, outstanding risk, next actor and trigger.

## Completion

The next Lead can recover each dependency and verify whether the intervention worked.
