---
description: Audit the lanes that are already moving for wall-clock cycle time, custody, permit and concurrency friction, and drive the throughput repair inside an authorized scope.
skill: true
parent: otto:workstreams/coordination
applies_to: mr-backstop
---

# Speed and throughput audit

Every twelve hours by default, ask of each lane that **is** moving: **why is it not moving faster?** [Mr. Backstop](../roles/mr-backstop.md) runs it. It measures real wall-clock time between the events a card passes through, separates natural serialization from actionable friction, and — inside an authorized scope — drives the engineering that removes the friction. A stalled lane is not its object; that is the [unblocking deep dive](reliability-audit.md).

## When to use

Every `12h` by default — the [Backstop tick](../settings.md#backstop-cadences) at `4×` — for declared lanes whose status is moving. A lane with no observed start or merge in the window has no rate to improve: report it `UNKNOWN` or hand it to the deep dive, never audit it here.

**What this pass does not do.** It does not diagnose why a stall was missed (the deep dive), restate movement (the [owner report](backstop-report.md)), or rank product work (the Chairman). It changes how fast the machinery lets declared work run, not what the work is.

## Outcome

One measured row per moving lane — phase-by-phase wall-clock time, the custody, permit and concurrency facts beside it, and the gap attributed to serialization or to friction — plus, for the top friction, its repair with a proof, or the finding still open with its owner. A window with nothing actionable records its measurement and stops.

## Inputs

Raw timestamps, never a summary: the card's ready, claim, reserve and release events; commit and pull-request timestamps; CI run start and end; review start and verdict; merge; and the next card's claim. With them: the workspace's declared permits, reservation and custody records, the lane's declared concurrency and slots, the prior audit's numbers, and the schedule that sets the timers. Read the previous pass's measurements so every figure is a delta, and re-read a number you cannot source as `UNKNOWN`.

## Procedure

1. **Measure before judging.** Build one row per card from the raw timestamps: `ready → claimed`, `claimed → first commit`, `first commit → PR opened`, `PR opened → checks green`, `checks green → verdict`, `verdict → merged`, and `merged → next claim` (the inter-card dead gap). Report minutes; a missing timestamp is `UNKNOWN`, never zero, and a lane you could not read is an exception.
2. **Add the standing facts beside the numbers:** who holds custody and since when, which reservations or permits were held, expired or re-issued, and the lane's declared concurrency ceiling against the number of cards actually in flight. A permit that lapsed before the next start and a slot ceiling reached while work waited are measurements, not opinions.
3. **Attribute every gap.** Separate **natural serialization** — a genuine dependency, a declared one-worker-per-lane rule, a required external gate — from **actionable friction**: a dead gap between cards, a custody lock nobody released, a lapsed permit, a queue with no feeder, a review started late, a concurrency ceiling that is the binding constraint, a check re-run for a cause already diagnosed. Only the second list is a throughput finding.
4. **Rank by minutes recovered per unit of change, then take the top one.** Wall-clock minutes saved per hour of engineering, across the moving lanes — never a batch of small changes: one measured repair is what the next cycle can be read against.
5. **Sense-check before building.** A **load-bearing** change — dispatch, scheduling, concurrency, custody or permit semantics, anything whose wrong assumption would survive its own proof — takes an independent `plan_judgment` or `review` read on the actual candidate before implementation ([choose the check](sense-check.md#choose-the-check)). A small, reversible change proceeds on the lead critic's read alone. Splitting the load-bearing part out is usually the cheaper answer.
6. **Drive the repair inside an authorized scope.** Implementation needs a scope that already names it — the owner's grant, or the Chairman's commissioning for shared machinery ([where you may act now](reliability-audit.md#where-you-may-act-now)). Inside that scope, run it through subagents and keep the main thread to verdict, assignment and readback: never hold the measurement, the implementation and the review in one head, and never widen the scope because the fix is small.
7. **Verify one cycle before stacking another fix.** Re-read the same metric over a comparable window once the repair has run, and only then start the next one. A second change to the same metric before the first has been read is not throughput work: it is an unattributable mixture, and it is refused.
8. **Report the measurement, the friction and what an owner must decide.** The row per moving lane, the friction removed with its proof, the natural serialization deliberately left alone, and — one line each — the ceilings or schedules only an owner may change, with the minutes at stake.

## Completion

Every moving lane has a measured row or `UNKNOWN`; every gap is attributed to serialization or friction; the top friction has an owner, an authorized scope and a proof, or stays open; no fix was stacked before its predecessor's cycle was read; and nothing outside the pass's authority was decided.
