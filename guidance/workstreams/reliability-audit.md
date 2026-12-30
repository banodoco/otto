---
description: Run one independent reliability pass over every declared active lane and its remediation chain, and prove the dispatcher on real tasks.
skill: true
parent: otto:workstreams/coordination
applies_to: mr-backstop, chairman
---

# Reliability audit

One **independent** read of whether the fleet is genuinely moving and whether each problem was truly recovered. [Mr. Backstop](../roles/mr-backstop.md) runs it; the [Chairman](../roles/chairman.md) runs it over shared machinery it owns. It is triggered by the clock, not by a fault.

## When to use

Every `3h` ([check-in cadence](../settings.md#check-in-cadence)), as its own read-only pass: never merged into a lane's check-in or either [Backstop watchdog](../roles/mr-backstop.md#the-6h-check-in-effectiveness-and-12h-zoomed-out-meta-split), because a pass that supervises itself is not independent. It adds no [writer authority](../roles/mr-backstop.md#the-two-3h-passes).

## Outcome

Every declared active lane has a verdict from machine facts or is `UNKNOWN`; every genuine problem has its remediation chain recorded; each new failure has a root-cause read and a named owner; and the dispatcher is proven on two successive real tasks or named as unproven.

## Inputs

The workspace's declared lanes, releases and boards; task tables, reservations, permits, handoffs, worker sessions and dispatch records; consumer workspaces' declared pins; `model-routing.yaml`; then, only after the raw read, the Pulse snapshot with its `INTERVENTION` lifecycle and this pass's prior findings.

## Procedure

1. **Read the raw evidence first, lane by lane.** Before opening Pulse, its history or any role's summary, read each declared active lane's own records and note what was read and as of when. A lane whose evidence is missing, stale or partial is `UNKNOWN`: an exception, never a clean pass, and never inferred from silence or from another lane.
2. **Sweep each lane.** Is dependency-free eligible work actually starting? Are there dead or stalled workers (a stopped session, or `did=0` for two consecutive cycles), stale reservations, expired permits, failed handoffs, check-ins with no progress between them, unnecessary holds blocking independent work, technical failures or outdated Otto pins? Judge each expected task on its own evidence: **unrelated work moving, even in the same lane, never clears a missed task.** Keep the original due time and first miss across retries and handoffs.
3. **Overlay Pulse and history.** Compare the raw facts with the snapshot, the interventions and your prior findings. A stall Pulse missed is itself a finding.
4. **Record the chain for every genuine problem**, each step separately with its evidence or `not shown`: (1) **detection**; (2) **receipt** by the responsible agent; (3) its **response** (explained, fixed or escalated); (4) the **record** of that response; (5) **actual recovery** of the original condition. When recovery is overdue, also check (6) that the **supervisor noticed** and acted. An acknowledgement, a revised deadline, unrelated progress or a former holder's [`resolved:`](check-in.md#closed-loop-carry-over) never satisfies step 5.
5. **Diagnose what the sweep found.** Parallel read-only route `N` scouts gather one narrow fact each; a `plan_judgment` read (route `S` where a design decision is load-bearing) finds the root cause and the smallest general repair, independent of the gathering ([sense-check a proposal](sense-check.md#choose-the-check)). Classify it: **agent behaviour**, **configuration**, **rollout failure**, **product defect**, or **a legitimate wait** (a declared external gate, `QUIET` by contract).
6. **Prove the dispatcher separately.** Configuration is not proof. Each real task needs machine evidence of an **assignment**, an **authorized launch**, an **actual worker process**, a returned **result**, an **independent verification** and a **released reservation**. Require two successive **distinct** tasks on the same dispatcher revision and binding; a failure or a material change (revision, binding, configuration or host) resets the streak ([programmatic dispatch](../settings.md#programmatic-dispatch)). Shared dispatcher proof goes to the Chairman.
7. **Report exceptions only:** `UNKNOWN` lanes (every pass until read), new failures, meaningful changes, outstanding ownership, and whether previous remedies worked. Do not re-raise an unchanged problem whose owner is still acting. A system gap goes to [Backstop system fix](backstop-system-fix.md).

## Completion

Every declared lane is checked or named `UNKNOWN`, every genuine problem has its chain or an open finding, and the dispatcher is proven or explicitly unproven. A pass with no exceptions and nothing new records only its cursor.
