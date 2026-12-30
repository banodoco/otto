---
description: Run the independent six-hour deep dive over stalled lanes, diagnose why the accountable role did not unblock them, equip that role, and prove the dispatcher on real tasks.
skill: true
parent: otto:workstreams/coordination
applies_to: mr-backstop, chairman
---

# Unblocking deep dive

One **independent** read of whether the fleet is genuinely moving, **why the role accountable for a missed obligation, a stall or a failure to recover did not unblock it**, and whether each problem was truly recovered. [Mr. Backstop](../roles/mr-backstop.md) runs it; the [Chairman](../roles/chairman.md) runs it over shared machinery it owns. It is triggered by the clock, not by a fault, and it is the only pass that diagnoses a stall.

## When to use

Every `6h` by default — the [Backstop tick](../settings.md#backstop-cadences) at `2×` — as its own read-only pass: never merged into a lane's check-in, the [owner report](backstop-report.md) or the [speed and throughput audit](backstop-throughput.md), because a pass that supervises itself is not independent. It adds no writer authority beyond what [the passes](../roles/mr-backstop.md#the-five-horizons-on-one-tick-clock) give it.

**What this pass owns, and what it does not.** It owns **missed obligations, stalls and failures to recover** — a card that was due and did not start, a holder that stopped, a loop that did not close — **including inside a lane that otherwise reads `MOVING`**, since one lane can be advancing on one card and stuck on another. It does **not** own the reason *progressing* work is slower than the machinery allows: that is the [speed and throughput audit](backstop-throughput.md). A **mixed lane may appear in both**, but a finding has exactly one diagnosis owner and one repair owner, and this pass never re-opens the throughput audit's.

The passes Otto ships here are reusable defaults; a workspace's own bound watchdog keeps running until the **owner** migrates it explicitly ([live bindings](../roles/mr-backstop.md#live-bindings-and-reusable-defaults)).

## Outcome

Every declared active lane has a verdict from machine facts or is `UNKNOWN`; every genuine problem has its remediation chain recorded; each new failure has a root-cause read, **the one missing thing that let it stall**, and the role that will be equipped to close that class; and the dispatcher is proven on two successive real tasks or named as unproven.

## Inputs

The workspace's declared lanes, releases and boards; task tables, reservations, permits, handoffs, worker sessions and dispatch records; consumer workspaces' declared pins; `model-routing.yaml`; then, only after the raw read, the Pulse snapshot with its `INTERVENTION` lifecycle and this pass's prior findings.

## Procedure

1. **Read the raw evidence first, lane by lane.** Before opening Pulse, its history or any role's summary, read each declared active lane's own records and note what was read and as of when. A lane whose evidence is missing, stale or partial is `UNKNOWN`: an exception, never a clean pass, and never inferred from silence or from another lane.
2. **Sweep each lane.** Is dependency-free eligible work actually starting? Are there dead or stalled workers (a stopped session, or `did=0` for two consecutive cycles), stale reservations, expired permits, failed handoffs, check-ins with no progress between them, unnecessary holds blocking independent work, technical failures or outdated Otto pins? Judge each expected task on its own evidence: **unrelated work moving, even in the same lane, never clears a missed task.** Keep the original due time and first miss across retries and handoffs.
3. **Overlay Pulse and history.** Compare the raw facts with the snapshot, the interventions and your prior findings. A stall Pulse missed is itself a finding.
4. **Record the chain for every genuine problem**, each step separately with its evidence or `not shown`: (1) **detection**; (2) **receipt** by the responsible agent; (3) its **response** (explained, fixed or escalated); (4) the **record** of that response; (5) **actual recovery** of the original condition. When recovery is overdue, also check (6) that the **supervisor noticed** and acted. An acknowledgement, a revised deadline, unrelated progress or a former holder's [`resolved:`](check-in.md#closed-loop-carry-over) never satisfies step 5.
5. **Diagnose what the sweep found, and why it was not unblocked.** Parallel read-only route `N` scouts gather one narrow fact each; a `plan_judgment` read (route `S` where a design decision is load-bearing) finds the root cause and the smallest general repair, independent of the gathering ([sense-check a proposal](sense-check.md#choose-the-check)). Classify it — **agent behaviour**, **configuration**, **rollout failure**, **product defect**, or **a legitimate wait** (a declared external gate, `QUIET` by contract) — and name the accountable role. Then name **which one thing was missing** for that role:

   | Missing | The role could not | The remedy is |
   | --- | --- | --- |
   | **authority** | decide — it had no grant covering this move | the exact grant, from the authority that owns it |
   | **actuator** | act — the tool, verb, permission or host it needed did not exist or failed | the shared-machinery repair, commissioned by the Chairman |
   | **instruction** | know what to do — its own rules did not cover this case | a role or workstream rule change, through the Behaviour Improver |
   | **signal** | know — nothing detected or addressed the stall to it | the detector, route or escalation that was silent |

   **Name it from evidence, not from the shortest story.** Read the permission, actuator and grant record for the role that held the work — the scope it was given, the verb or host it needed, the wake it was owed. Where that evidence is **not shown**, the missing thing is `UNKNOWN`: say so, and say what would settle it, rather than picking one of several plausible capabilities the record never mentions.

6. **Prove the dispatcher separately.** Configuration is not proof. Each real task needs machine evidence of an **assignment**, an **authorized launch**, an **actual worker process**, a returned **result**, an **independent verification** and a **released reservation**. Require two successive **distinct** tasks on the same dispatcher revision and binding; a failure or a material change (revision, binding, configuration or host) resets the streak ([programmatic dispatch](../settings.md#programmatic-dispatch)). Shared dispatcher proof goes to the Chairman.
7. **Equip and empower the accountable role; do not take its lane.** The remedy of record is the one that lets the accountable Lead, Orchestrator or Chairman close this *class* on its next pass without you: the missing thing from step 5, the smallest change that supplies it, the owner of that change, and the readback that will prove it landed. A remedy that only moves this one card forwards is not a finding closed — it is the audit mis-scoped ([improve the system](../roles/mr-backstop.md#primary-principle)).
8. **Report exceptions only:** `UNKNOWN` lanes (every pass until read), new failures, meaningful changes, outstanding ownership, and whether previous remedies worked. Do not re-raise an unchanged problem whose owner is still acting. A system gap goes to [Backstop system fix](backstop-system-fix.md).

## Where you may act now

You may act directly on the **condition** — never on the lane's own work — only while one of these two conditions holds:

- an **explicit standing or owner grant** names the scope of what you may change and who may merge it; or
- the **machinery is broken for everyone** — the scheduler, relay, dispatcher or host path every role stands on — and your action is the smallest step that restores the declared path, taken inside a scope that already authorizes it and recorded as such with its evidence.

**An emergency is a permission to restore, never a permission to build.** The second condition permits an **already-authorized restorative operation** and nothing more: it authorizes no implementation, no merge and no deployment by implication, and it grants no scope that did not already exist. Where the smallest fix is code rather than a restore, the pass requests it — through [Backstop system fix](backstop-system-fix.md) and the Chairman's commissioning — and does not write it.

Outside those two, a request and a proof of recovery are the whole of your action, and the repair belongs to its owner. A second direct action on the same class is itself a system gap: raise it through step 7 and stop acting on it.

## Completion

Every declared lane is checked or named `UNKNOWN`, every genuine problem has its chain, its missing thing and the role to be equipped, and the dispatcher is proven or explicitly unproven. A pass with no exceptions and nothing new records only its cursor.
