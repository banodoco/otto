---
description: Request the repair of a system gap from its owner before anything is built, then verify the recovery independently.
skill: true
parent: otto:workstreams/coordination
applies_to: mr-backstop
---

# Backstop system fix

When the [unblocking deep dive](reliability-audit.md) finds that Pulse, remediation or the machinery **failed to catch or clear a stall**, get the **system** repaired by its owner, not the lane's card fixed by hand. [Mr. Backstop](../roles/mr-backstop.md) owns detection, diagnosis, the corrective request and independent recovery verification; the repair belongs to the [owner below](#procedure).

## When to use

Per genuine system gap found by the deep dive: a stall no detector raised, a route that lost a problem, an escalation nobody read, a fix that never reached its host, a role that lacked the authority, actuator, instruction or signal to unblock. Never to do lane work or to build anything.

**Requests go to the owner; they never become the requester's mandate.** A workspace's bound watchdog keeps whatever authority it was given, and this workstream neither widens it nor retires it — a packaged pass is a default, and reallocating a live one is an explicit, owner-approved migration ([live bindings](../roles/mr-backstop.md#live-bindings-and-reusable-defaults)).

## Outcome

The repair owner has the request before anything is built, and the original stall's recovery, and the detector's catch of that class, are verified independently on later wakes.

## Inputs

The deep dive's finding: its evidence, its recorded chain, its root-cause read and **the one missing thing** it named for the accountable role ([why it was not unblocked](reliability-audit.md#procedure)). Reuse them; a finding that lacks them goes back to the [deep dive](reliability-audit.md#procedure), not to a second investigation.

## Procedure

1. **Name the repair owner.**

   | Gap | Owner | The owner |
   | --- | --- | --- |
   | Shared machinery: Pulse, intervention lifecycle, dispatcher, controller, scheduler, escalation path, host adapter | [Chairman](../roles/chairman.md) | commissions the engineering through [Iterate](iterate.md) and authorizes its adoption |
   | A role or workstream rule | the Behaviour Improver ([split the write authority](chairman-meta-checkin.md#fast-pulse-and-deep-dive)) | changes it through [Improve](improve.md) |
   | One lane's local remediation | its Lead or Orchestrator | [routes the repair](check-in.md#own-the-outcome-delegate-the-engineering) |

2. **Send one corrective request before anything is built**, to that owner, naming the failed chain step, the missing authority, actuator, instruction or signal, the evidence, the cause read and the readback that will prove recovery. Post it only with [write authority you already hold](../roles/mr-backstop.md#the-three-passes-on-one-tick-clock), and carry it as a [loop](check-in.md#closed-loop-carry-over).
3. **Build nothing.** You may run bounded read-only investigation. Implementation, by you or a subagent, needs a **separately authorized assignment** from the owner; never merge, deploy, edit a rule or contact a worker. The deep dive's two conditions ([where you may act now](reliability-audit.md#where-you-may-act-now)) permit an **already-authorized restorative operation** and no more: an emergency is never a licence to implement, merge or deploy by implication, and it grants no scope that did not already exist.
4. **An unavailable owner changes nothing.** A Chairman that is silent or past its cycle goes to the owner, through the declared owner path or the `12h` pass's human alert, never quietly to a Lead. Keep the request open and take over neither the build nor the adoption.
5. **Verify recovery yourself** on later wakes, from raw evidence: the original stall is gone and the detector now raises that class. A merge, a deploy receipt or an acknowledgement is not proof. A miss follows [first and second miss](check-in.md#closed-loop-carry-over).

## Completion

The request reached its owner before any build, and recovery is verified, or the finding stays open with its owner and due time.
