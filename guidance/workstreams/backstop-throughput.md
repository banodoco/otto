---
description: Audit the lanes that are already moving for wall-clock cycle time, custody, permit and concurrency friction, and drive the throughput repair inside an authorized scope.
skill: true
parent: otto:workstreams/coordination
applies_to: mr-backstop
---

# Speed and throughput audit

Every twelve hours by default, ask of work that **is** progressing: **why is it not moving faster?** [Mr. Backstop](../roles/mr-backstop.md) runs it. It measures real wall-clock time between the events a card passes through, separates natural serialization from actionable friction, and — through [the custody and handback gate](#the-custody-and-handback-gate) — drives the engineering that removes the friction.

Its object is a **delay**, not a lane: a card waiting on a review, a claim that came late, a permit that lapsed, a ceiling that binds. A **missed obligation or a stall is the [unblocking deep dive](reliability-audit.md)'s finding**, even inside a lane that is otherwise moving; a **mixed lane may appear in both**, but a finding has exactly one diagnosis owner and one repair owner.

It runs in **two tiers**: parallel read-only route `N` scouts gather every raw wall-clock fact first — the cycle times, the waits, the custody, permit and concurrency state, the incumbent writers — and **all** of it is then handed to the high-judgment `plan_judgment` read (route `S`), which synthesizes the structural speedups and sequencing wins and delegates its own fact-finding back to `N`. Nothing is judged from a summary, and no judgment seat grinds raw lookups its helpers can return.

## When to use

Every `12h` by default — the [Backstop tick](../settings.md#backstop-cadences) at `4×` — over declared lanes whose work is progressing. A lane with no observed start or merge in the window has no rate to improve: report it `UNKNOWN`, and let the delay — not the lane — decide whether anything here is actionable.

**What this pass does not do.** It does not diagnose why a stall or a missed obligation was not caught (the deep dive), restate movement (the [owner report](backstop-report.md)), or rank product work (the Chairman). It changes how fast the machinery lets declared work run, not what the work is.

The passes Otto ships here are reusable defaults; a workspace's own bound watchdog keeps running until the **owner** migrates it explicitly ([live bindings](../roles/mr-backstop.md#live-bindings-and-reusable-defaults)).

## Outcome

One measured row per progressing card — phase-by-phase wall-clock time, the custody, permit and concurrency facts beside it, and each gap attributed to serialization or to friction — plus, for the top friction, its repair with a proof, or the finding still open with its owner. An actionable friction is opened as a `SYSTEM-FINDING` on the Backstop Board so its repair, once adopted, is graded independently ([the empirical loop](backstop-system-fix.md#the-empirical-loop)); a window with nothing actionable records its measurement and stops.

## Inputs

Raw timestamps, never a summary: the card's ready, claim, reserve and release events; commit and pull-request timestamps; CI run start and end; **review start** and verdict; merge; and the next card's claim. With them: the workspace's declared permits, reservation and custody records, the lane's declared concurrency and slots, the controller's slot utilization, the open findings on the same mechanisms, every incumbent writer, the prior audit's numbers, and the schedule that sets the timers. Read the previous pass's measurements so every figure is a delta, and re-read a number you cannot source as `UNKNOWN`. The raw read is [fanned out](#procedure) to the `N` scouts; nothing is judged before they return.

## Procedure

1. **Fan the raw read out to `N` scouts — evidence first, judgment later.** Before anything is judged, dispatch the pass's own cheap, read-only route `N` (`default_route`) helpers **in parallel**, one narrow slice each, over the raw sources and never a summary. They return a number, a timestamp and a link, or the literal `UNKNOWN`; a scout reports facts and offers no verdict. Between them they cover: one row per card, built from the raw timestamps — `ready → claimed`, `claimed → first commit`, `first commit → PR opened`, `PR opened → checks green`, `checks green → review started`, `review started → verdict`, `verdict → merged`, and `merged → next claim` (the inter-card dead gap); the CI, review-start, review-verdict and merge waits those figures rest on; **custody locks** with their holder and duration; **permit lapses** and re-issues; the lane's **declared concurrency ceiling and slots** against the cards actually in flight, and the **controller's slot utilization**; the **open findings** on the same mechanisms; every **incumbent writer** — an active writer, an open pull request or an open intervention on the same mechanism; and the previous pass's measurements. Report minutes; a missing timestamp is `UNKNOWN`, never zero, and a card a scout could not read is an exception. The three review phases matter separately: a fast green with a late review start is a different fault from a slow review.
2. **Hand every raw fact to the `plan_judgment` read — the synthesis is a judgment route's job.** Give the independent `plan_judgment` seat (route `S` where a design decision is load-bearing) the **complete** gathered context and nothing narrower. It separates **policy serialization** from **avoidable friction**, reads each figure as a delta against the prior cycle, and names the highest-leverage **structural speedups** and **sequencing wins**, with the wall-clock minutes each is worth, ranked as step 4 below requires. **It never does its own footwork.** Any further fact-finding — a git or pull-request detail, a file, a verification sweep — is stated as a question and delegated back to an `N` scout, dispatched by the orchestrating Backstop session; where that seat runs read-only it returns the question and the pass answers it with a scout. It never opens the raw tree itself and never spends its context on a lookup an `N` helper could return, so its attention stays on the high-level judgment. A figure the scouts could not source stays `UNKNOWN`.
3. **Attribute every gap — serialization or idle, by that read rather than by impression.** **Natural serialization** is a wait something declared: a genuine dependency, a declared one-worker-per-lane rule, a required external gate, a ceiling the workspace set. **Actionable friction** is idle time nothing declared required — a dead gap between cards, a custody lock nobody released, a lapsed permit, a queue with no feeder, **a review that started late because nobody claimed it**, a ceiling that binds while an unused second lane sits open, a check re-run for a cause already diagnosed. A wait is only serialization when you can name the declaration that imposed it; if you cannot, it is friction.
4. **Rank by minutes recovered per unit of change, then take the top one.** Wall-clock minutes saved per hour of engineering — never a batch of small changes: one measured repair is what the next cycle can be read against.
5. **Sense-check before building.** A **load-bearing** change — dispatch, scheduling, concurrency, custody or permit semantics, anything whose wrong assumption would survive its own proof — takes an independent `plan_judgment` or `review` read on the actual candidate before implementation ([choose the check](sense-check.md#choose-the-check)). A small, reversible change proceeds on the lead critic's read alone. Splitting the load-bearing part out is usually the cheaper answer.
6. **Drive the repair through the gate, inside an authorized scope.** Commission it only after [the custody and handback gate](#the-custody-and-handback-gate) clears, and only under a scope that already names it — the owner's grant, or the Chairman's commissioning for shared machinery. Inside that scope run it through subagents and keep the main thread to verdict, assignment and readback: never hold the measurement, the implementation and the review in one head, and never widen the scope because the fix is small.
7. **Verify one cycle before stacking another fix.** Re-read the same metric over a comparable window once the repair has run, and only then start the next one. A second change to the same metric before the first has been read is not throughput work: it is an unattributable mixture, and it is refused.
8. **Report the measurement, the friction and what an owner must decide.** The row per card, the friction removed with its proof, the natural serialization deliberately left alone, and — one line each — the ceilings or schedules only an owner may change, with the minutes at stake.

## The custody and handback gate

**Finding friction is not a licence to build it away, and this pass holds no engineering authority of its own.** Throughput engineering is a **separate authorized assignment** — never implied by the audit, by a watchdog role, or by the fact that this pass is the one that measured the delay ([live bindings](../roles/mr-backstop.md#live-bindings-and-reusable-defaults)). Before any implementation, by you or by a subagent, all of these must hold or the repair stays a request:

1. **A named commissioning holder.** The owner's grant, or the Chairman's commissioning, names who asked for this change and who may merge it — with the paths or scope it covers. No named holder, no dispatch.
2. **Authorized paths and scope.** The change touches only what that grant names. A fix that needs a file, host or behaviour outside it is a request to that owner, not a wider scope.
3. **No competing writer.** Check for an existing active writer, an open pull request or an open intervention on the same mechanism. If someone already owns it, **contribute the measurement and the evidence to that work** — never dispatch a second writer onto the same files, and never race the incumbent to a merge.
4. **An isolated candidate.** The work runs as an isolated candidate branch through [implement one scoped change](iterate.md#procedure), so the measurement in flight and the fix are never the same object.
5. **Independent review where it is load-bearing.** Step 5's `plan_judgment` or `review` read of the actual candidate, before implementation — not a self-review by the author.
6. **A handback to the authorized adopter.** The change returns to the role that owns the mechanism, with its evidence, for adoption on its own authority. Backstop does not merge it, adopt it, or keep it running.
7. **Carry the thread across wakes.** Record the prior metric, the candidate, and the comparable-cycle verification; a later pass resumes the same finding rather than re-measuring from zero or opening a second one beside it.

## Completion

Every progressing card has a measured row or `UNKNOWN`; every gap is attributed to a named serialization or to friction; the top friction has an owner, a cleared gate and a proof, or stays open; no fix was stacked before its predecessor's cycle was read; and nothing outside the pass's authority was decided.
