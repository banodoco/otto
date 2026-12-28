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

1. Start with the pulse for the scope you hold — `otto pulse release:<id> --for <name>`, or `otto pulse --for <name>` for the whole workspace, with `<name>` exactly as you post it in `from:` and the default `1h,3h,24h` windows — and [act on what it shows](../../shared/workstreams/check-in.md#act-on-what-the-pulse-shows) before comparing lanes.
2. Compare what each lane promised with what actually landed. Distinguish an authorization, a launch, a proof receipt and an integrated result.
3. Trace overdue requests to the original message and receiver. Check for access failures or holds before intervention. Resolve authorized joins and [flag](../../shared/workstreams/flags.md) owner decisions.
4. Check the supplier’s integrated revision and proof against the consumer’s actual branch and next dispatch decision. Keep the dependency open until the wait clears for the right holder. [Report](../../shared/workstreams/check-in.md) the change, outstanding risk, next actor and trigger.

## Completion

The next Lead can recover each dependency and verify whether the intervention worked.
