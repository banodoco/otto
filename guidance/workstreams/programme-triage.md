---
description: Route each cross-release item to one terminal home with a seven-step first-match rubric, then recalibrate the rubric against the placements it actually made.
skill: true
applies_to: initiative-lead, leader, orchestrator
---

# Programme triage

## When to use

When a workspace runs two or more releases at once and cross-release items — friction-scout findings, contributor branches and pull requests, bug reports, gap intake — arrive faster than the releases that own them can absorb them. Run it as the routing half of the [bounded programme sweep](../roles/initiative-lead.md#the-bounded-programme-sweep), per item, as each item is grounded. Never reconstruct the queue from memory later; a home chosen at the end of the day is a guess about a run nobody can still read.

## Outcome

Every item lands on exactly one terminal home, chosen by the **first rubric step that matches**, and the rubric is corrected from the placements it actually made rather than defended. No item is routed twice, filed nowhere, or escalated to the owner before the cheaper homes are exhausted.

## Inputs

The live front-door board and its items; the active releases, their lanes, plan records and quarantines; the open issues and pull requests that already cover a symptom; the friction-scout pack's routing-matrix guardrails where that pack is installed; and this rubric's own placement history, kept for the [calibration loop](#calibrating-the-rubric).

## Procedure

Route each item with the [first-match rubric](#the-first-match-rubric) below, **stopping at the first step that matches**. Route active **machinery harm** immediately to **Chairman intake**, retaining its canonical ID, before ordinary matching; step 3's Release Lead route is for **release-local** harm only. **Only step 6 requests owner authority.** The steps run cheapest and most reversible first, and the earlier a home is chosen the cheaper it is to undo. Where two homes seem to fit, the **earlier** step wins.

Post one addressed `type: REQUEST` per routine pass on the front door, linking every placement and filed issue. Immediate harm goes directly to its accountable receiver. Then reconcile the week's placements at the [calibration loop](#calibrating-the-rubric). Amend only at the calibration threshold in this document, never by patching an individual item.

## Completion

Every item has one terminal home, its proof gate and its receiver; a home that was chosen but not yet written down is recorded as a claim left, not a placement. The week's placements are reconciled against the rubric, and a step is amended only at the calibration threshold in this document, never silently.

## The first-match rubric

Read down the list and take the first row that matches. The order is the whole judgement: it runs from "this already exists" to "only the owner can decide".

1. **Already owned.** An open issue, plan or pull request already covers this symptom, with the **same matching cause** and an **accountable receiver**. → **Alias it**, pointing at the canonical item; file nothing new. The cheapest correct answer is usually "this already exists".
2. **A deliberate boundary.** It reproduces, but it is an intended design boundary, not a defect, **cited against accepted design evidence**. → **Close with reason**, recording the boundary as deliberate with that evidence. Deciding that something is deliberate is a result, not a miss.
3. **Release-local immediate harm.** It is doing active damage inside one release right now — a broken main, a leak. → **Route it straight to that release's Release Lead** through its release contribution route, even before a fix exists ([Lead-owned miscellaneous contributions](../workstreams/release-lane-delivery.md#lead-owned-miscellaneous-contributions)). Harm does not wait for triage to finish. Active machinery harm is **not** this step: a dispatch outage, a host adapter or a stalled platform run went to Chairman intake before matching.
4. **One release, mergeable.** It is a defect inside one open release's repository, its fix fits one owner's scope, and a focused test can prove it, with **open, unquarantined intake** and **no cross-release consumer impact**. → **A red-first row on that release's sweep or fixes lane** ([sweep the contribution queue](../workstreams/queue-sweep.md#procedure)), proven red against the base commit then green. An operator workaround that is correct precisely because it is never merged (a pin bump, an environment export) is recorded as such, not filed as a merge candidate.
5. **Cross-release coherence.** It changes a shared contract, schema, module boundary or pipeline that more than one release consumes. → **A programme item you own**: either the coherence call itself, or a **carry** that decouples it from the current freeze and records the release that revisits it ([daily programme zoom-out](../roles/initiative-lead.md#daily-programme-zoom-out)).
6. **An unowned structural invariant that needs the owner now.** No release, lane, plan or repository owns it, it is not merely large, and it turns on an **identified decision that is necessary now and that only the owner can make** ([who decides what](../operating-contract.md#who-decides-what)). → **One immediate, owner-only proposal to the owner**, stating in one sentence why steps 1 to 5 could not take it. An unowned invariant whose owner decision is deferrable, or that bears only on a future release, does **not** match here — it falls to step 7. Stay within the [two pending proposals](../roles/initiative-lead.md#no-more-than-two-pending-proposals) the role may hold, and remember this is the only step that requests owner authority, so it is the last resort, never the first.
7. **Otherwise, the backlog.** It is real but not now. → **A dated backlog row** naming the release that opens it, the condition that revisits it, and a **named recheck owner** for every remaining case, so "later" has a trigger and an accountable reader rather than a hope.

## Calibrating the rubric

A rubric is a claim about where items belong, and a claim is worth only what its placements prove. Recalibrate on a fixed loop rather than trusting the wording:

- **Weekly, up to twenty new resolved placements.** Score up to twenty new resolved placements, retaining incomplete samples until twenty are scored. Reconcile each placement once.
- **Score the misfires, not the total.** A placement is a misfire when the item ended somewhere the rubric's step would not have sent it: routed to the owner when step 4 would have taken it, filed on a lane that could not merge it, carried when it should have been closed.
- **Amend at the threshold.** Two or more misfires in twenty is a rubric fault, not twenty item-specific mistakes: change the offending step here, in this document, and re-run the loop on the next twenty. One misfire is noise; a repeated one is a missing rule.
- **Record the amendment, not the argument.** The loop's product is a shorter, sharper rubric with its evidence, not a longer thread about individual items.

The loop is small on purpose: twenty placements is an afternoon's work and enough to catch a step that sends the wrong work to the owner, which is the one error expensive enough to fix first.

## Source trace

The rubric's shape — first-match, cheapest home first, one home per item — generalises the friction-scout workstream's own routing, which orders its buckets from cheapest to most consequential (`scout-friction.md`) and keeps its awkward cases in a separate guardrail matrix (`routing-matrix.md`). The calibration loop measures the rubric against the placements it actually made: a routing rule that is never measured against its outcomes is folklore.
