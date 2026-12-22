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

Route each item with the [first-match rubric](#the-first-match-rubric) below, **stopping at the first step that matches**. The steps run cheapest and most reversible first; only the last two can spend owner authority, and the earlier a home is chosen the cheaper it is to undo. Where two homes seem to fit, the **earlier** step wins.

Post each placement as one addressed `type: REQUEST` on the front door, linking every issue the pass filed ([message format](../workstreams/boards.md#message-format)). Then reconcile the week's placements at the [calibration loop](#calibrating-the-rubric) and, when a step misfires, amend the rubric here — its one home — rather than patching the individual item.

## Completion

Every item has one terminal home, its proof gate and its receiver; a home that was chosen but not yet written down is recorded as a claim left, not a placement. The week's placements are reconciled against the rubric, and any step that misrouted is amended in this document, never silently.

## The first-match rubric

Read down the list and take the first row that matches. The order is the whole judgement: it runs from "this already exists" to "only the owner can decide".

1. **Already owned.** An open issue, plan or pull request already covers this symptom. → **Alias it**, pointing at the canonical item; file nothing new. The cheapest correct answer is usually "this already exists".
2. **A deliberate boundary.** It reproduces, but it is an intended design boundary, not a defect. → **Close with reason**, recording the boundary as deliberate. Deciding that something is deliberate is a result, not a miss.
3. **Immediate harm.** It is doing active damage right now — a broken main, a leak, a stalled run. → **Route it straight to the owning Release Lead** through its release contribution route, even before a fix exists ([Lead-owned miscellaneous contributions](../workstreams/release-lane-delivery.md#lead-owned-miscellaneous-contributions)). Harm does not wait for triage to finish.
4. **One release, mergeable.** It is a defect inside one open release's repository, its fix fits one owner's scope, and a focused test can prove it. → **A red-first row on that release's sweep or fixes lane** ([sweep the contribution queue](../workstreams/queue-sweep.md#procedure)), proven red against the base commit then green. An operator workaround that is correct precisely because it is never merged (a pin bump, an environment export) is recorded as such, not filed as a merge candidate.
5. **Cross-release coherence.** It changes a shared contract, schema, module boundary or pipeline that more than one release consumes. → **A programme item you own**: either the coherence call itself, or a **carry** that decouples it from the current freeze and records the release that revisits it ([daily programme zoom-out](../roles/initiative-lead.md#daily-programme-zoom-out)).
6. **An unowned structural invariant.** No release, lane, plan or repository owns it, and it is not merely large. → **One [proposal](../operating-contract.md#who-decides-what) to the owner**, stating in one sentence why steps 1 to 5 could not take it. This is the only step that spends owner authority, so it is the last resort, never the first.
7. **Otherwise, the backlog.** It is real but not now. → **A dated backlog row** naming the release that opens it and the condition that revisits it, so "later" has a trigger rather than a hope.

## Calibrating the rubric

A rubric is a claim about where items belong, and a claim is worth only what its placements prove. Recalibrate on a fixed loop rather than trusting the wording:

- **Weekly, over ~20 placements.** Take the last twenty placements the programme made — or the whole week's, if fewer — and for each one compare the home the rubric predicted with the home the item actually reached.
- **Score the misfires, not the total.** A placement is a misfire when the item ended somewhere the rubric's step would not have sent it: routed to the owner when step 4 would have taken it, filed on a lane that could not merge it, carried when it should have been closed.
- **Amend at the threshold.** Two or more misfires in twenty is a rubric fault, not twenty item-specific mistakes: change the offending step here, in this document, and re-run the loop on the next twenty. One misfire is noise; a repeated one is a missing rule.
- **Record the amendment, not the argument.** The loop's product is a shorter, sharper rubric with its evidence, not a longer thread about individual items.

The loop is small on purpose: twenty placements is an afternoon's work and enough to catch a step that sends the wrong work to the owner, which is the one error expensive enough to fix first.

## Source trace

The rubric's shape — first-match, cheapest home first, one home per item — is the labelling half of the friction-scout pack's routing matrix, promoted from one run's ledger to a workspace programme. The calibration loop is Otto's own: a routing rule that is never measured against its outcomes is folklore.
