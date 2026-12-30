---
description: Run one independent reliability pass over every active lane and the remediation chain behind it, and prove the dispatcher on real tasks.
skill: true
parent: otto:workstreams/coordination
applies_to: mr-backstop, chairman
---

# Reliability audit

This is the triggered reliability pass: one periodic, **independent** read of whether the fleet is genuinely moving and whether each reported problem was truly recovered. [Mr. Backstop](../roles/mr-backstop.md) runs it as the independent reliability half of its stewardship; the [Chairman](../roles/chairman.md) runs it over shared machinery it owns. It is triggered by the clock, not by a fault — a pass does not wait to be told something is wrong — and it reports only the exceptions it can prove. What it finds feeds [Owner Pulse report](backstop-report.md) (what the owner reads) and [Backstop system fix](backstop-system-fix.md) (the repair of the system that should have caught it).

## When to use

On the workspace's declared reliability cadence ([check-in cadence](../settings.md#check-in-cadence)): hourly (`1h`) while a fleet is stabilising, every third hour (`3h`) once it is steady. Run it as its own read-only pass — never merged into a lane's own check-in, because a pass that supervises itself is not independent — and run the deeper investigation below only for the problems a pass actually finds. A pass that finds nothing new writes nothing and stops.

## Outcome

Every active lane has been checked against machine facts rather than a summary; every genuine problem carries a verified six-step chain or is recorded as an open finding; root causes are diagnosed on a judgment route independent of the evidence-gathering; and the dispatcher is either proven on two consecutive real tasks or named as unproven. The report is exceptions only.

## Inputs

The workspace's declared lanes, releases and boards; the Pulse snapshot and its `INTERVENTION` lifecycle; the lane, worker and dispatch boards with their reservations, permits and handoffs; the consumer workspaces' declared pins; `model-routing.yaml` for the routes this pass dispatches; and this pass's own prior findings, so a remedy is checked rather than re-requested.

## Procedure

1. **Sweep every active lane independently of Pulse.** For each declared lane, read the machine facts and answer the same questions, never a role's summary of them: is **dependency-free eligible work actually starting**, or is a lane idle with accepted, unstarted work beside it? Are there **dead or stalled workers** — a session that stopped, or a role whose `STATUS` shows `did=0` for two consecutive cycles ([the Chairman's liveness rule](../roles/chairman.md))? Are there **stale reservations** (a claimed card no live session holds), **expired permits**, or **failed handoffs** (a card handed to a role that never received it)? Do **repeated check-ins** carry no meaningful progress between them? Is an **unnecessary hold** blocking work that is independent of the held scope? Is there a **technical failure** — a slow or failed read — or a consumer pinning an **outdated Otto**? Read liveness from the output delta, never from the fact of a post.

2. **Verify the six-step remediation chain for every genuine problem.** For each problem the sweep found — and each one Pulse reported — require all six: **(1)** Pulse **detected** it; **(2)** the responsible agent **received** it; **(3)** that agent **explained, fixed or escalated** it; **(4)** the response was **recorded**; **(5)** the **underlying problem actually went away**; **(6)** when it did not, the **supervisor noticed**. **An acknowledgement, a revised deadline, or progress on unrelated work never counts as recovery.** A chain that stops short of step 5 is an open finding, and a problem whose supervisor did not notice a failed step 5 is itself a finding.

3. **Investigate at the right level.** Dispatch **parallel read-only route `N` scouts**, one narrow fact each, to gather evidence — then hand the evidence to a **`plan_judgment` read** (and route `S` where a design decision is load-bearing) for root-cause analysis and solution design, so diagnosis is independent of the gathering ([sense-check a proposal](sense-check.md#choose-the-check)). Classify the cause before proposing a fix: **agent behaviour** (a role acted outside its brief), **configuration** (a declaration, schedule or binding is wrong), **rollout failure** (a change never reached the host that needed it), **product defect** (the code itself is wrong), or **a legitimate wait** (a declared external gate — `QUIET` by contract, never scored as a stall). **Prefer a general improvement over an incident-specific workaround**: fix the fault at its one authoritative home, and route a rule change to the workspace's rule owner rather than patching a single lane.

4. **Verify the dispatcher separately, on real tasks.** Never accept configuration as proof. Require machine evidence, for a **real** task, of all six — a genuine **assignment**, an **authorized launch**, an **actual worker process**, a returned **result**, an **independent verification** of that result, and a **released reservation** — and require **two consecutive successful real tasks**, not one, before calling the dispatcher proven ([programmatic dispatch](../settings.md#programmatic-dispatch)). A configured-but-silent scheduler is the default failure; a single pass is a coincidence, never proof. Where the dispatcher is shared machinery, hand the proof to the [Chairman](../roles/chairman.md).

5. **Report exceptions only.** Write up **meaningful changes**, **newly discovered failures**, **outstanding ownership** (who now owes the fix), and whether **previous remedies actually worked** — nothing else. Do not re-raise a problem whose state is unchanged and whose owner is still acting; escalation is for change, not volume. Each finding is one addressed request carrying its rule, its evidence and its next check-in, answered under the [four labels](check-in.md#where-status-is-written-and-how-the-four-labels-read).

## Completion

The pass is complete when every declared lane has an independent verdict, every genuine problem has a verified six-step chain or a recorded open finding, each new failure has an independent root-cause read and a named owner, and the dispatcher is either proven on two consecutive real tasks or explicitly unproven. A pass that found nothing new records only its cursor and stops.
