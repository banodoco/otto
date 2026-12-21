---
description: Turn a Run record's graded root causes into at most three interventions, each pre-registering one mechanical GitHub product metric and its baseline before any document, rule or tool changes.
skill: true
parent: otto:workstreams/improve
applies_to: leader, orchestrator
---

# Root cause and intervene

## When to use

[Harvest and grade roles](harvest-and-grade-roles.md) has produced a Run record
with graded root causes and the four soft signals marked, and those causes now
have to become a bounded set of changes instead of a list of complaints. Run
this immediately after the harvest, in the same pass, and only from a grounded
Run record.

Never run it from a single noisy window. If the record's sample is three to five
comments and no second window agrees, the correct output is `no-op` and this
workstream ends there.

## Outcome

At most three interventions, each with exactly one **pre-registered mechanical
product metric and its baseline**, an **action type** from the closed
environment-versus-behaviour set, and a **receipt** naming what was changed and
where. Every intervention is either executed at its one authoritative home
under the [improve](../../../guidance/workstreams/improve.md) rules or explicitly
deferred to its owner, and the Run record's `interventions` array holds all
three (or fewer) so the verification pass can read them back.

## Inputs

The current Run record from
[harvest and grade roles](harvest-and-grade-roles.md); the
[rubric and taxonomy](../references/rubric-and-taxonomy.md), which owns the
A-F scale, the environment-versus-behaviour split, the four soft signals and the
decision matrix; the current mechanical readings for the metrics the
organisation already declares; and authority to change guidance, a template, a
check or a tool, or the owner to escalate to.

## Procedure

Run the six steps in order. Steps 3 and 4 are the anti-Goodhart gate and are not
skippable: an intervention with no pre-registered mechanical metric is not an
intervention.

1. **Re-read the matrix, do not improvise an outcome.** For each ranked root
   cause, read the row of the
   [decision matrix](../references/rubric-and-taxonomy.md#root-cause-x-intervention-decision-matrix)
   that matches the machine evidence, then the column that matches where the
   cause lives. The cell is the outcome; there is no other vocabulary. The one
   canonical name for a document fix is **`fix-one-home`**, never `fix-doc`:
   an audit that writes `fix-doc` has split one home in two and its fix is
   rejected until it is re-tagged.

2. **Decide the outcome from the exact decision tree.** Apply the branches in
   this order and stop at the first that fits:
   - **Sample too small.** Three to five comments, or one window with no second
     agreement → **`no-op`**. Record the window, the sample and why it was
     insufficient; do not force an intervention on noise.
   - **A term or rule drifted.** One rule with more than one home, or a synonym
     where one word belongs → **`fix-one-home`**.
   - **The actor never saw the rule.** The rule is correct and absent from what
     the role loaded or was told → **`inform-on-board`**.
   - **The role repeats a miss after being informed, or lost state after
     compaction.** → **`restart-session`**.
   - **A verb, CLI or API failed outright.** → **`fix-tool`**.
   - **Dispatch, fleet, schedules, leases or brief rendering failed.** →
     **`fix-harness`**.
   - **The actor was starved of a brief field, digest or data it was told it
     had.** → **`unblock-input`**.
   - **The actor was right but too weak for the judgement, and the fix is model
     strength.** → **`upgrade-route`**, and write the cost note with it.
   - **The cause is known but the decision is not the improver's.** →
     **`escalate-owner`**.

   The four soft signals in
   [the taxonomy](../references/rubric-and-taxonomy.md#the-four-soft-signals)
   force their outcome when present: two or more roles missing the same thing is
   `fix-one-home`; a repeat after inform is `restart-session`; post-compaction
   amnesia is `restart-session`; a capability ceiling is `upgrade-route` plus a
   cost note.

3. **Cap the run at three interventions and pre-register each one's mechanical
   metric and baseline.** Rank the outcomes — `no-op` never consumes a slot —
   and take the top three at most; a fourth cause is recorded as deferred, with
   its reason. For each of the three, before changing anything, write down:
   - **one mechanical, GitHub-observed product metric**, never an LLM grade and
     never a self-report. Valid examples: merged pull requests in the window,
     gates passed, stall-hours, bare `CLAIM` comments that never produced a
     push, unresolved intake rows, open asks past their expiry. Invalid:
     "compliance", "quality", "adherence score".
   - **its baseline**, read now, from the same observation the metric will be
     re-read from later, so the delta is a diff and not a memory.
   - **the action type**, from step 2's closed set, and the **receipt** the
     change will produce (the pull request, commit, board message or record).

   An intervention whose metric is flat at verification is recorded `no-effect`
   even if its grade rose: the
   [verification pass](verify-impact-after-3h.md) judges the mechanical delta
   first, and a grade rise with no mechanical movement is not an improvement.

4. **Refuse the two Goodhart traps explicitly.** Do not pick a metric the
   intervention cannot miss (a `CLAIM` count drops by deleting `CLAIM`), and do
   not pick a metric the intervention raises trivially (a merged-pull-request
   count rises by merging noise). The metric must be one that **falls or rises
   because the product moved**, and the record must say, in one sentence, why
   this metric could still move if the intervention did nothing.

5. **Execute each intervention at its one authoritative home.** Apply the
   [improve](../../../guidance/workstreams/improve.md) rules: find the one
   authoritative source, change the smallest coherent thing, replace copies with
   links, and never special-case a test or fixture to get a pass. Behaviour
   fixes go to the document, rule or skill that owns them; environment fixes go
   to the tool, harness, brief or schedule that owns them; authority decisions
   go to the owner with a recommendation. **Do not edit this pack to fix a
   miss:** a meta-edit to this pack's own rubric, workstreams or schema only
   happens through a reviewed pull request after the same miss has recurred
   across **two or more runs** (see
   [verify impact after 3h](verify-impact-after-3h.md#meta-edits-go-through-review)).

6. **Schedule the verification before you close the pass.** Every executed
   intervention gets a durable `+3h or N role actions, whichever is later`
   verification on a real scheduler — never a session-only timer — per
   [verify impact after 3h](verify-impact-after-3h.md). Record `due_after` and
   `verify_status: "pending"` on each intervention and finish the pass.

### The throughput gate

A grade that stays high while the product stays flat is the Goodhart failure
this workstream exists to catch. When two **consecutive** windows show zero
mechanical product ticks — no merged pull request, no gate passed, no stall
cleared — the gate fires: the pass must either **redirect the lane** (rule a
different next actor, owner or work split at the boundary) or **escalate to the
Chairman or Owner**, and it must do one of the two rather than record a third
flat window. A third flat window with no redirect and no escalation is itself a
miss of this workstream.

## Completion

Every root cause in the Run record carries one outcome from the closed set, or
is recorded `no-op` with its sample size and reason; at most three interventions
were executed or deferred, each with one mechanical GitHub product metric, its
pre-registered baseline, its action type and its receipt; no intervention was
verified by a grade alone; the two consecutive zero-product-tick windows, if
present, produced a lane redirect or an escalation; this pack was not edited
except through the reviewed pull request the recurrence rule requires; and every
intervention carries a durable `+3h or N role actions` verification with
`verify_status: "pending"`.
