---
description: Route each cross-release item to one terminal home with a seven-step first-match rubric, then recalibrate the rubric against the placements it actually made.
skill: true
applies_to: leader
---

# Programme triage

## When to use

When a workspace runs two or more releases at once and cross-release items — friction-scout findings, contributor branches and pull requests, bug reports, gap intake — arrive faster than the releases that own them can absorb them. Run it as the routing half of the [bounded programme sweep](#the-bounded-programme-sweep), per item, as each item is grounded. Never reconstruct the queue from memory later; a home chosen at the end of the day is a guess about a run nobody can still read.

## Outcome

Every item lands on exactly one terminal home, chosen by the **first rubric step that matches**, and the rubric is corrected from the placements it actually made rather than defended. No item is routed twice, filed nowhere, or escalated to the owner before the cheaper homes are exhausted.

## Inputs

The live front-door board and its items; the active releases, their lanes, plan records and quarantines; the open issues and pull requests that already cover a symptom; and this rubric's own placement history, kept for the [calibration loop](#calibrating-the-rubric).

## Procedure

Route each item with the [first-match rubric](#the-first-match-rubric) below, **stopping at the first step that matches**. Route active **machinery harm** immediately to **Chairman intake**, retaining its canonical ID, before ordinary matching; step 3's Release Lead route is for **release-local** harm only. **Only step 6 requests owner authority.** The steps run cheapest and most reversible first, and the earlier a home is chosen the cheaper it is to undo. Where two homes seem to fit, the **earlier** step wins.

Post one addressed `type: REQUEST` per routine pass on the front door, linking every placement and filed issue. Immediate harm goes directly to its accountable receiver. Then reconcile the week's placements at the [calibration loop](#calibrating-the-rubric). Amend only at the calibration threshold in this document, never by patching an individual item.

## Completion

Every item has one terminal home, its proof gate and its receiver; a home that was chosen but not yet written down is recorded as a claim left, not a placement. The week's placements are reconciled against the rubric, and a step is amended only at the calibration threshold in this document, never silently.

## The bounded programme sweep

Run the sweep as the programme's only intake and triage path, on the [check-in cadence](../settings.md#check-in-cadence), or on demand when a run is producing items faster than the releases that own them can absorb them.

**Triage every item immediately** through the [first-match rubric](#the-first-match-rubric). Admit at most the [programme sweep size](../settings.md#programme-sweep-size) fixes per pass — twelve by default — **one repository per item** and **one release per item**, and record overflow for the next pass. Cross-release coherence decisions remain outside fix execution.

**Red-first, always.** Require red-first proof against each admitted fix's base commit, then green against its candidate.

Record each pass's admitted IDs, repository, release and red/green receipts. **The sweep grants no execution or merge authority.** The receiving Release Lead confirms authorised capacity before landing, and preserves applicable permits, holds, independent reviews and landing guards.

## The first-match rubric

Read down the list and take the first row that matches. The order is the whole judgement: it runs from "this already exists" to "only the owner can decide".

1. **Already owned.** An open issue, plan or pull request already covers this symptom, with the **same matching cause** and an **accountable receiver**. → **Alias it**, pointing at the canonical item; file nothing new. The cheapest correct answer is usually "this already exists".
2. **Not a defect.** It is not real at the grounded commit, it is deliberately out of scope, or it is an intended design boundary — **cited against accepted design evidence**. → **Close with reason**, recording the disposition and its evidence. Deciding that something is deliberate, out of scope or not real is a result, not a miss.
3. **Release-local immediate harm.** It is doing active damage inside one release right now — a broken main, a leak. → **Route it straight to that release's Release Lead** through its release contribution route, even before a fix exists ([Lead-owned miscellaneous contributions](../workstreams/release-lane-delivery.md#lead-owned-miscellaneous-contributions)). Harm does not wait for triage to finish. Active machinery harm is **not** this step: a dispatch outage, a host adapter or a stalled platform run went to Chairman intake before matching.
4. **One release, mergeable.** It is a defect inside one open release's repository, its fix fits one owner's scope, and a focused test can prove it, with **open, unquarantined intake** and **no cross-release consumer impact**. → **A red-first row on that release's sweep or fixes lane** ([Lead-owned miscellaneous contributions](release-lane-delivery.md#lead-owned-miscellaneous-contributions)), proven red against the base commit then green. An operator workaround that is correct precisely because it is never merged (a pin bump, an environment export) is recorded as such, not filed as a merge candidate.
5. **Cross-release coherence.** It changes a shared contract, schema, module boundary or pipeline that more than one release consumes. → **A programme item you own**: either the coherence call itself, or a **carry** that decouples it from the current freeze and records the release that revisits it ([daily programme zoom-out](#daily-programme-zoom-out)).
6. **An unowned structural invariant that needs the owner now.** No release, lane, plan or repository owns it, it is not merely large, and it turns on an **identified decision that is necessary now and that only the owner can make** ([who decides what](../operating-contract.md#who-decides-what)). → **One immediate, owner-only proposal to the owner**, stating in one sentence why steps 1 to 5 could not take it. An unowned invariant whose owner decision is deferrable, or that bears only on a future release, does **not** match here — it falls to step 7. Stay within the [two pending proposals](#no-more-than-two-pending-proposals) the role may hold, and remember this is the only step that requests owner authority, so it is the last resort, never the first.
7. **Otherwise, the backlog.** It is real but not now. → **A dated backlog row** naming the release that opens it, the condition that revisits it, and a **named recheck owner** for every remaining case, so "later" has a trigger and an accountable reader rather than a hope.

## Calibrating the rubric

A rubric is a claim about where items belong, and a claim is worth only what its placements prove. Recalibrate on a fixed loop rather than trusting the wording:

- **Weekly, up to twenty new resolved placements.** Score up to twenty new resolved placements, retaining incomplete samples until twenty are scored. Reconcile each placement once.
- **Score the misfires, not the total.** A placement is a misfire when the item ended somewhere the rubric's step would not have sent it: routed to the owner when step 4 would have taken it, filed on a lane that could not merge it, carried when it should have been closed.
- **Amend at the threshold.** Two or more misfires in twenty is a rubric fault, not twenty item-specific mistakes: one misfire is noise, a repeated one is a missing rule. Where the fault is in this shared rubric, **file an Otto issue carrying the misfires and the exact step you would change** and run the workspace's own **named local rule** until the package carries the fix — never edit the shared copy in place, and never ask one workspace to change it for everyone. Where this rubric is a workspace's own copy, change the offending step here and re-run the loop on the next twenty.
- **Record the amendment, not the argument.** The loop's product is a shorter, sharper rubric with its evidence, not a longer thread about individual items.

The loop is small on purpose: twenty placements is an afternoon's work and enough to catch a step that sends the wrong work to the owner, which is the one error expensive enough to fix first.

## Daily programme zoom-out

Once a day, step back from the individual releases and read the programme as one object:

- the **shared contracts in flight** — which release is about to change one another release consumes;
- the **freezes approaching** — which release is closing, and which late items must become carries rather than casualties;
- the **carries forming** — the **carry PR link** for each: the one atomic carry PR ([One Atomic Carry PR](release-lane-delivery.md#one-atomic-carry-pr-single-owner)) names the source release, the exact head and the release that revisits it, and the link is the record — a dated note is only a pointer to it;
- the **collision risk** — two releases about to become competing writers of the same shared surface.

The zoom-out is one short note, not a second status ledger. Its value is catching a cross-release collision a week early, at the boundary, where one ruling still fixes it.

### Deep Dive questions for an early cut

Once a day the zoom-out also reads each release against the [Release Lead's cut triggers](release-lane-delivery.md#release-qualification-triggers-and-ownership). Ask these **six falsifiable questions** of every open release and answer each with a **number, a timestamp and a link** to its raw machine evidence:

1. What fraction of the release's included plans are `merged` on `release/<N>/main`, and has at least one complete headline promise landed?
2. How many plans remain, and for each: is its forecast longer than one full qualification cycle, or has it produced zero landings across two Deep Dives / 24h?
3. Does any landed plan depend on the remaining tail — a shared surface, pin or contract?
4. Is any never-slips item sitting in the tail?
5. Is `Release N-1` published, or will it be before `N` qualifies?
6. Is the tail entangled with landed work — and if so, is there a separation plan ([trigger 3](release-lane-delivery.md#release-qualification-triggers-and-ownership))?

`UNKNOWN` never counts as a yes. A question you cannot answer with a number and a link is a **gap to close**, not a licence to proceed: the Initiative Lead asks the Release Lead for the missing evidence instead of guessing.

### Early-cut request

The Initiative Lead **never freezes and never runs checks**. When all four early-cut conditions hold, it sends **one** compact `type: REQUEST` to the Release Lead on the front door — not a proposal to the Owner. Offer the options with the Lead's recommended one first, state the facts, and let the Release Lead confirm them:

```text
type: REQUEST
from: initiative-lead
to: release-lead
subject: early-cut assessment — release/<N>

facts:
- merged: <a>/<b> included plans on release/<N>/main (<pct>%), headline promise "<x>" landed (<link>)
- tail: <n> plans remain; forecast <...>; last landing <link>
- dependencies: none landed plan depends on the tail; never-slips item "<y>" not in tail (<link>)
- prior release: N-1 <published | will publish before N qualifies> (<link>)

options:
A. Recommended — cut release/<N> at <sha> now and carry the tail (<plan ids>) to release/<N+1>
B. Hold until the declared cut date, <date>
C. Do nothing — keep integrating and re-assess next zoom-out

default: no cut (C) until the Release Lead confirms the facts above.
```

Default is **no cut**. After the Release Lead confirms the facts, the Initiative Lead sends **one** Owner proposal carrying the Lead's recommendation ([who decides what](../operating-contract.md#who-decides-what)); it never sends the Owner a cut proposal on unconfirmed facts, and never a second one while the first is open ([two pending proposals](#no-more-than-two-pending-proposals)).

## Anti-shadow-PM timeout

You will be tempted to manage inside a release — re-planning a lane, re-running its checks, accepting its cards — whenever a Release Lead is slow, absent or overwhelmed. That is a **shadow programme manager**, and it quietly destroys the altitude the programme depends on.

Stop intervening immediately. Within **24 hours** of the first attempted intervention, return the decision to the Release Lead or escalate the vacancy once.

**Anti-shadow-PM is not indifference.** Staying out of a release's decisions and keeping its Release Lead alive are one mandate: the Initiative Lead **owns Release Lead liveness** across its initiative and detects, nudges and escalates a stalled seat itself ([release lead liveness and replacement routing](../roles/leader.md#release-lead-liveness-and-replacement-routing)). At each check-in and `12h` Deep Dive, a Release Lead silent for **≥1 full cadence cycle** with open asks or queued work gets **one** `REQUEST` nudge with a reply-by; if it stays silent, or its host/wake binding is broken, the Initiative Lead raises **one** `vacancy / re-host` `REQUEST` to the **Chairman** and tracks recovery to the replacement Lead's first movement. It **never re-hosts directly** (no fleet IAM) and **never absorbs the vacant seat's single-release decisions** — a shadow-PM timeout returns the decision upward; it does not make it, and it does not leave the seat dead.

## No more than two pending proposals

Keep at most **two** proposals open with the owner at any time. A third waits until one closes, or displaces the weakest — never a silent extra option bolted onto an existing proposal.

Every proposal carries four parts ([who decides what](../operating-contract.md#who-decides-what)): the **options**, your **recommendation**, a **response deadline** and the **default** within existing authority. Silence leaves every reserved decision on hold. The options are exhaustive but short, and **"do nothing" is always one of them**: a proposal with no null option is not a decision, it is pressure.

## Model triggers

Resolve every binding from the workspace's `model-routing.yaml`, never from prose ([resolve bindings](start-session.md#resolve-bindings), [route families](../settings.md#route-model-families)). The programme needs **breadth, not a frontier model per tick**, so the role's triggers are deliberately cheap:

Use the configured pooled lead for wakes. Delegate mechanical passes to `triage` where declared or `N`. Resolve independent, read-only `plan_judgment` and `advisor` through [judgment bindings](../settings.md#judgment-bindings), not the `S` execution route. Reserve `T` for [user-visible taste checks](sense-check.md#choose-the-check).
