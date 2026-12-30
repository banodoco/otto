---
description: Fix the system that should have caught a stall, rather than hand-carrying lane work.
skill: true
parent: otto:workstreams/coordination
applies_to: mr-backstop
---

# Backstop system fix

This is the triggered repair: when the [reliability audit](reliability-audit.md) finds a gap where **Pulse, remediation or the machinery failed to catch or clear a stall**, fix the **system** that should have — not the lane's card by hand. [Mr. Backstop](../roles/mr-backstop.md) runs it as the repair half of its stewardship, in the [one authoritative home](improve.md) a rule change belongs to. A lane carried to completion proves nothing about the fleet; a detector, a route or an escalation repaired once proves every stall after it.

## When to use

Per genuine gap found by the audit — a stall no detector raised, a route that lost a problem, an escalation nobody read, a fix that never reached the host. Run it in the main thread only as **delegation**: scouting, building, testing and reviews go to **subagents** the Backstop manages, so the main thread keeps the verdict and the next move rather than the tool calls. Never run it to do the lane's own work.

## Outcome

The **system** that should have caught or cleared the stall is fixed, deployed and verified, so the same class of stall cannot recur unnoticed — with a bounded change, its proof, and a confirmed recovery on the next wakes. If the only way to clear the finding is to hand-carry a lane's card, the finding was mis-scoped and returns to the audit.

## Inputs

The audit's finding and its six-step chain, naming the step that failed; the machinery that owns that step — Pulse, the intervention lifecycle, the dispatcher, the escalation path or a host adapter; the responsible Lead, Orchestrator or Chairman and their board; the routes this pass dispatches (`N` routine, `S` judgment, `X` review) from `model-routing.yaml`; and this pass's own prior fixes, so a repaired gap is **verified** rather than re-fixed.

## Procedure

1. **Fact-find with parallel read-only scouts.** Dispatch several route `N` scouts, **one narrow fact each**, to establish what actually happened — never a single scout's summary. Keep the facts in the subagents' receipts, not in prose you re-derive.
2. **Diagnose on an independent judgment route.** Hand the facts to a **`plan_judgment`** read — and route `S` where the design is load-bearing — for the root cause and the **minimal effective solution**, so diagnosis is independent of the gathering and no fix is designed by the evidence it is meant to test ([sense-check a proposal](sense-check.md#choose-the-check)).
3. **Implement bounded, then prove.** Land the smallest change that removes the gap, on a bounded route `N` or `X`, with a focused regression that fails before the fix and passes after. Change no frozen baseline, and add no mechanism an invariant does not need.
4. **Deploy where the machinery runs.** Ship the fix to the repositories and hosts that actually run it; a merged change that never reached the host is not a fix.
5. **Notify the owner of the loop.** Tell the responsible Lead, Orchestrator or Chairman on their own board, naming the rule, the evidence and the next check-in — one addressed message, never a broadcast.
6. **Verify real recovery on the next wakes.** Confirm on subsequent passes that the stall class is gone and that detection now catches what it missed; a fix not verified on the next wake is re-raised as a finding, never silently dropped.

## Completion

The pass is complete when the system that should have caught the stall is fixed, the fix reached the host, the responsible role was notified on its board, and the next wakes show the stall cleared and newly caught — with the proof attached. A pass that could only close by hand-carrying a lane's work returns to the [reliability audit](reliability-audit.md) as a mis-scoped finding.
