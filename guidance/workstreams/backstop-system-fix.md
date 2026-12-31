---
description: Request the repair of a system gap from its owner before anything is built, then grade the adopted fix independently against evidence.
skill: true
parent: otto:workstreams/coordination
applies_to: mr-backstop
---

# Backstop system fix

When the [unblocking deep dive](reliability-audit.md) finds that Pulse, remediation or the machinery **failed to catch or clear a stall**, get the **system** repaired by its owner, not the lane's card fixed by hand. [Mr. Backstop](../roles/mr-backstop.md) owns detection, diagnosis, the corrective request and independent recovery verification; the repair belongs to the [owner below](#procedure). The same workstream is the one home of the [empirical loop](#the-empirical-loop) that grades the fix once it is adopted: a finding is not closed by being fixed, only by an independent `CONFIRMED-CLOSED` verdict. [The map](../../docs/self-improving-loop.md) shows how the pieces fit; the rules live here.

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
5. **Verify recovery on later wakes**, from raw evidence: the original stall is gone and the detector now raises that class. A merge, a deploy receipt or an acknowledgement is not proof. A miss follows [first and second miss](check-in.md#closed-loop-carry-over). Where the fix is adopted, the grade is [the `24h` verdict](#the-24h-verdict), not your own readback.

## The empirical loop

Three board records carry a system finding from observation to proof, on the Backstop Board and never in a second store: **`SYSTEM-FINDING`** (the gap, with its evidence), **`REMEDY`** (the adopted fix) and **`VERDICT`** (the independent grade). Each has **one accountable writer**:

| Record | Written by | When |
| --- | --- | --- |
| `SYSTEM-FINDING` | Mr. Backstop — the `6h` or `12h` pass. The `24h` pass may log a verified **meta-finding** only once a class recurs across **two or more distinct findings or two or more reopened remedies**. | when the pass finds a gap the system missed; one finding has one diagnosis owner |
| `REMEDY` | the **adopting owner** — the [Chairman](../roles/chairman.md) for shared machinery, fleet and Otto core; the accountable Lead or Orchestrator for a local workspace fix. Where a local owner holds no Backstop Board write permission, Mr. Backstop may record the `REMEDY` **only from an independently verified adoption receipt**, naming the immutable `builder`, `adopter` and `requester`. | only **after adoption**: the record carries `deployed_at`, `deployed_to`, `pr_or_commit` and `generation` |
| `VERDICT` | **judged** read-only by a fresh Astra `:high` that is none of the `builder`, `adopter`, `requester` or `facts_gatherer`; **published** by the authorized Backstop publisher (Mr. Backstop's Neon orchestrator). The judge never posts. | once `now >= verify_after` |

`REMEDY` and `VERDICT` may carry `evidence_ref`, `baseline` and `deployed_at`; a record that omits them claims nothing they would prove. The five horizons feed the loop and nothing else is added to it:

| Horizon | Does | Writes to the board |
| --- | --- | --- |
| `3h` [report](backstop-report.md) | observes and reports; diagnoses nothing | **nothing** |
| `6h` [deep dive](reliability-audit.md) | an unblocking deep dive from raw evidence first; finds the miss and the one missing thing | `SYSTEM-FINDING` and the one corrective request above |
| `12h` [throughput audit](backstop-throughput.md) | measures delay and cycle time on moving lanes | `SYSTEM-FINDING`; commissions bounded engineering only under the [custody and handback gate](backstop-throughput.md#the-custody-and-handback-gate) |
| `24h` [verdict pass](#the-24h-verdict) | grades mature adopted fixes; one outside-in blindspot sample | the judge's `VERDICT` (through the publisher) and, after the recurrence threshold, a meta-finding |
| `7d` [Monday synthesis](#the-monday-synthesis) | the same daily pass, then one zoomed-out synthesis | the same, plus at most one structural recommendation |

**Local adoption is not shared deployment.** A fix that lands inside one lane's own surface is adopted by that lane's Lead or Orchestrator, who records its own `REMEDY`; a fix to shared machinery is deployed by the Chairman, the single deployer, who records `deployed_at` once it runs where the fleet runs it. A branch, a proposal or a merge is neither. Mr. Backstop never deploys, never adopts and never grades a fix itself, whoever built it.

**Observation is not proof.** A quiet window, a merged pull request, a deploy receipt, a green check or an acknowledgement shows that something happened; it does not show that the class stopped recurring. Only a comparison against the recorded `baseline`, over a window the evidence covers, grades a fix.

### The four verdict outcomes

The board `VERDICT` is exactly one of four outcomes, and nothing else is a board verdict:

| Outcome | Means | What follows |
| --- | --- | --- |
| `CONFIRMED-CLOSED` | the baseline is complete, the evidence covers the whole `[deployed_at, verify_after]` window, the observation time is trusted, an independent record proves the deployment, and recovery is confirmed | the finding closes |
| `REOPEN-NO-EFFECT` | the remedy is deployed and mature and the symptom persists | the **same finding** (same `finding_id`, same generation) returns to its accountable owner for a changed next attempt |
| `REOPEN-REGRESSION` | the remedy caused a measurable regression or a new failure | the same finding returns to its accountable owner |
| `INCONCLUSIVE-EXTEND` | coverage is missing, stale or too thin — on the **first** inconclusive verdict only | `verify_after` is extended **once**; nothing is claimed closed |

**Missing coverage never closes anything.** Stale, partial, missing or future-dated evidence can never produce `CONFIRMED-CLOSED`. A measurement that is missing or unread is `UNKNOWN` **inside the evidence and the report** — a state of the reading, never a board outcome. `UNKNOWN` maps to `INCONCLUSIVE-EXTEND` the first time it blocks a grade on a remedy attempt. If the same attempt is inconclusive a **second** time, it is **not extended again**: the finding is reopened and escalated to the accountable supervisor or owner with the evidence that would settle it. (An `INTERVENTION`'s `ACTING`, `MISSED`, `WORKED` and `UNKNOWN` are states of a single stall in [Pulse](../../docs/pulse.md#stalls-and-what-is-being-done-about-them), not board verdicts.)

### The `24h` verdict

Once a day, for each `REMEDY` whose window has matured (`now >= verify_after`), an independent chain grades it. Every step is a **fresh** session; none is the session that raised the finding or saw the requester's reasoning:

1. **Neon, the manager** — selects the mature `REMEDY` records, checks that the baseline and the **whole** `[deployed_at, verify_after]` window are covered, and dispatches the rest. It reads, never judges. If either window is not covered it stops at `INCONCLUSIVE-EXTEND` (or, on a second inconclusive, reopen and escalate) without calling a judge to guess.
2. **DeepSeek, the unfiltered raw-facts gatherer** — gathers, from those records alone, **the raw facts and the counterevidence**: every recurrence, near-miss and detector silence in both windows, in the order found. It is an evidence handoff, not an opinion: it never recommends a verdict, ranks nothing and drops nothing it was not told to drop. A dossier that is filtered toward a conclusion, arrives with a recommended verdict, or omits the counterevidence is refused and re-gathered. It is recorded as the `facts_gatherer`.
3. **Fresh Astra `:high`, the independent judge** — reads the dossier and the finding cold and writes the verdict, one of the [four outcomes](#the-four-verdict-outcomes), naming the evidence that decided it. It is **read-only**, is never `:max`, and may reject the dossier but may not repair it by guessing. Its identity must differ from the `builder`, `adopter`, `requester` and `facts_gatherer`; a verdict by any of them is refused.
4. **The authorized Backstop publisher** — posts the judge's verdict to the Backstop Board. The judge never writes it.

A verdict is not read before the window has matured: a grade posted early is void and is regraded once `now >= verify_after`.

**One outside-in blindspot sample.** The same pass takes **one lightweight sample** of one detector from the outside: from raw records alone, choose a stall the detector should have raised and check whether it did. A miss the detector did not flag is **reported to the `6h` pass** as an unflagged blindspot. The `24h` pass opens no `SYSTEM-FINDING` and no `REMEDY` of its own for it, so it never competes with the `6h` owner of that finding.

**Meta-recurrence is bounded.** A class that recurs across two or more distinct findings, or whose remedies are reopened two or more times, is logged once as a **meta-finding** and goes to the owner as a design question, not a third attempt. A meta-finding never spawns its own loop: it is carried as one line on the next Monday synthesis.

### The Monday synthesis

On Monday the `7d` horizon runs the same daily `24h` pass — grading, the one blindspot sample — and then one **zoomed-out synthesis** over the accumulated board records and the weekly snapshots (below), and asks about **complexity and abstraction**: what has the system grown that no verdict justifies, and what repeated fix is really one missing abstraction. The synthesiser is a fresh Astra `:high`. It writes **at most one structural recommendation** a week — delete, replace, or add one abstraction — or states explicitly that **no structural change** is warranted.

**One conditional challenge.** A fresh **Opus 5.6 `:high`** challenges the result only when either holds: the Monday synthesis proposes a **real structural recommendation**, or the `24h` or `7d` evidence surfaces an **evidence contradiction or a low-confidence split**. With neither, no challenge runs, and its absence is not a failure. The challenge changes no verdict by itself: the recommendation or the contradiction is routed to its repair owner in [the table above](#procedure) and graded like any other fix.

**The snapshots are thin, immutable and capped.** Each serialized snapshot is at most **3072 bytes (3 KB)** of counts and ratios, never prose. It is created with a **conditional create** (`IfNoneMatch: "*"`) and read back by `SHA256`; a duplicate or replayed publication is **refused**, and a read-only reconciliation of an existing object is a different act from a second publication. Two ratios are read on Monday: **repeated attempts on unchanged work**, and **exceptional human rescues**. Neither is a target to push down by hiding the attempt; a ratio that falls because the record got thinner is a coverage loss and reads `UNKNOWN`, not an improvement.

## Anti-bloat

The loop must stay smaller than the faults it removes. Six rules, none optional:

1. **No new standalone workstream, role or pass.** The loop lives here, in the [role](../roles/mr-backstop.md) and in the [settings](../settings.md#backstop-cadences); a new rule edits its home.
2. **A bounded signal inventory, each signal bound to a decision.** At most **eight** allowlisted thresholds are active at once; a ninth is refused. A signal names the concrete decision it changes before it is recorded.
3. **Sunset after four Mondays, derived from history.** A signal or metric that changed no decision on four consecutive Mondays **retires automatically**, derived strictly from the historical snapshots — never from a caller-supplied start date that could reset the count. Unused metrics retire; the weekly synthesis itself stays.
4. **At most one recommendation a week**, and none when nothing structural was found.
5. **A fix removes before it adds.** A `REMEDY` that adds a rule, check or record names what it deletes or merges, or why nothing can go.
6. **Thin evidence.** Snapshots hold counts and ratios, never prose, within the 3072-byte cap; no store is added beside the board and the snapshots.

## Completion

The request reached its owner before any build, the fix was adopted by its owner, and an independent verdict — published by the authorized publisher — has graded it `CONFIRMED-CLOSED`, or returned the same finding to its owner as `REOPEN-NO-EFFECT` or `REOPEN-REGRESSION`, or extended it once as `INCONCLUSIVE-EXTEND` and then escalated it.
