---
description: Request the repair of a system gap from its owner before anything is built, then grade the adopted fix independently against evidence.
skill: true
parent: otto:workstreams/coordination
applies_to: mr-backstop
---

# Backstop system fix

When the [unblocking deep dive](reliability-audit.md) finds that Pulse, remediation or the machinery **failed to catch or clear a stall**, get the **system** repaired by its owner, not the lane's card fixed by hand. [Mr. Backstop](../roles/mr-backstop.md) owns detection, diagnosis, the corrective request and independent recovery verification; the repair belongs to the [owner below](#procedure). The same workstream is the one home of the [empirical loop](#the-empirical-loop) that grades the fix once it is adopted: a finding is not closed by being fixed, only by an independent `VERDICT`. [The map](../../docs/self-improving-loop.md) shows how the pieces fit; the rules live here.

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

2. **Send one corrective request before anything is built**, to that owner, naming the failed chain step, the missing authority, actuator, instruction or signal, the evidence, the cause read and the readback that will prove recovery. Post it only with [write authority you already hold](../roles/mr-backstop.md#the-five-horizons-on-one-tick-clock), and carry it as a [loop](check-in.md#closed-loop-carry-over).
3. **Build nothing.** You may run bounded read-only investigation. Implementation, by you or a subagent, needs a **separately authorized assignment** from the owner; never merge, deploy, edit a rule or contact a worker. The deep dive's two conditions ([where you may act now](reliability-audit.md#where-you-may-act-now)) permit an **already-authorized restorative operation** and no more: an emergency is never a licence to implement, merge or deploy by implication, and it grants no scope that did not already exist.
4. **An unavailable owner changes nothing.** A Chairman that is silent or past its cycle goes to the owner, through the declared owner path or the `12h` pass's human alert, never quietly to a Lead. Keep the request open and take over neither the build nor the adoption.
5. **Verify recovery on later wakes**, from raw evidence: the original stall is gone and the detector now raises that class. A merge, a deploy receipt or an acknowledgement is not proof. A miss follows [first and second miss](check-in.md#closed-loop-carry-over). Where the fix is shared machinery, the grade is [the `24h` verdict](#the-24h-verdict), not your own readback.

## The empirical loop

Three board records carry a system finding from observation to proof, on the Backstop Board and never in a second store: **`SYSTEM-FINDING`** (the gap, with its evidence), **`REMEDY`** (the adopted fix) and **`VERDICT`** (the independent grade). `REMEDY` and `VERDICT` may carry `evidence_ref`, `baseline` and `deployed_at`; a record that omits them claims nothing they would prove. The five horizons feed the loop and nothing else is added to it:

| Horizon | Does | Writes |
| --- | --- | --- |
| `3h` [report](backstop-report.md) | observes and reports; diagnoses nothing | the report slot |
| `6h` [deep dive](reliability-audit.md) | finds the miss and the one missing thing | `SYSTEM-FINDING` and the one request above |
| `12h` [throughput audit](backstop-throughput.md) | measures delay on progress | proposals to the Behaviour Improver |
| `24h` [verdict pass](#the-24h-verdict) | grades adopted fixes; samples one detector from outside | `VERDICT` and meta-findings |
| `7d` [Monday synthesis](#the-monday-synthesis) | zooms out on complexity and abstraction | at most one recommendation |

**Observation is not proof.** A quiet window, a merged pull request, a deploy receipt, a green check or an acknowledgement shows that something happened; it does not show that the class stopped recurring. Only a comparison against the recorded `baseline`, over a window the evidence covers, grades a fix. Coverage that is missing, unreadable or too thin to contain the class reads `UNKNOWN`, never `WORKED`, and an `UNKNOWN` stays open with the evidence that would settle it.

**Adopt before you `REMEDY`.** A `REMEDY` is posted only once the fix is **adopted**: the [Chairman](../roles/chairman.md), as the single deployer of shared machinery (Otto core adoption, `otto-controller`, the AWS Lambdas, fleet pins), has put it where the fleet runs it and recorded `deployed_at`. A branch, a proposal or a merge is not a `REMEDY`. Release and Lane Leads and the Behaviour Improver keep the fixes inside their own domains; they record the same `REMEDY` and are graded the same way. Mr. Backstop never deploys shared machinery and never grades a fix itself, whoever built it: the `24h` pass only convenes the independent judge below, and a verdict by the role that asked for, proposed or helped build the fix is refused.

### The `24h` verdict

Once a day, for each `REMEDY` whose window has closed, an independent judge grades it. The grader is a **fresh** session each time, never the session that raised the finding and never one that saw the requester's reasoning:

1. **Neon** — read the raw records for the baseline window and the post-adoption window, read-only. If either window is not covered, stop at `UNKNOWN`.
2. **DeepSeek** — gather, from those records alone, the **raw facts and the counterevidence**: every recurrence, near-miss and detector silence in both windows, in the order found. It is an evidence handoff, not an opinion: it never recommends a verdict, ranks nothing and drops nothing it was not told to drop. A dossier that is filtered toward a conclusion, arrives with a recommended verdict, or omits the counterevidence is refused and re-gathered.
3. **Fresh Astra `:high`** — read the dossier and the finding cold and write the `VERDICT`: `WORKED`, `MISSED` or `UNKNOWN`, naming the evidence that decided it. It may reject the dossier but may not repair it by guessing.

A verdict is not read before the window has closed: a grade posted early is void and is regraded when the window closes. The same pass also takes **one outside-in detector sample**, rotating through the detectors one per day: from raw records alone, choose a stall the detector should have raised and check whether it did. A miss is a new `SYSTEM-FINDING`. A finding about the loop itself — a `REMEDY` that keeps recurring, a metric nobody reads — is a **meta-finding**, and the pass writes it as one.

**Meta-recurrence is bounded.** A class that recurs after a `WORKED` verdict gets one second `REMEDY`; a class whose second `REMEDY` also fails goes to the owner as a design question, not a third fix. A meta-finding never spawns its own loop: it is carried as one line on the next Monday synthesis.

### The Monday synthesis

Once a week, on Monday, a fresh Astra `:high` zooms out over the thin snapshots (below) and the week's verdicts, and asks about **complexity and abstraction**: what has the system grown that no verdict justifies, and what repeated fix is really one missing abstraction. It writes **at most one recommendation** per week. If, and only if, the recommendation is a **real structural change**, a fresh Opus `:high` challenges it before it is routed; a recommendation that changes no structure skips the challenge. The result is routed to the repair owner in [the table above](#procedure) and graded like any other fix.

**The snapshots are thin and immutable.** Each pass leaves one counts-and-ratios snapshot in object storage that is never edited afterward. Two ratios are read on Monday: **repeated attempts on unchanged work**, and **exceptional human rescues**. Neither is a target to push down by hiding the attempt; a metric that falls because the record got thinner is a coverage loss and reads `UNKNOWN`.

## Anti-bloat

The loop must stay smaller than the faults it removes. Six rules, none optional:

1. **No new standalone workstream, role or pass.** The loop lives here, in the [role](../roles/mr-backstop.md) and in the [settings](../settings.md#backstop-cadences); a new rule edits its home.
2. **A metric earns its place by a decision.** Name the decision it changes before it is recorded.
3. **Sunset after four Mondays.** A metric that changed no decision on four consecutive Mondays is removed, not kept in case.
4. **At most one recommendation a week**, and none when nothing structural was found.
5. **A fix removes before it adds.** A `REMEDY` that adds a rule, check or record names what it deletes or merges, or why nothing can go.
6. **Thin evidence.** Snapshots hold counts and ratios, never prose; no store is added beside the board and the snapshots.

## Completion

The request reached its owner before any build, the fix was adopted by that owner, and an independent `VERDICT` has graded it — or the finding stays open with its owner, due time and the `UNKNOWN` that blocks it.
