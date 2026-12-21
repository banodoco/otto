---
description: Verify each intervention against its pre-registered mechanical metric on a durable +3h or N-role-action trigger, judge the mechanical delta before the grade, and record improved, no-effect, inconclusive, regressed or verify-missed.
skill: true
parent: otto:workstreams/improve
applies_to: leader, orchestrator
---

# Verify impact after 3h

## When to use

[Root cause and intervene](root-cause-and-intervene.md) has executed or deferred
its at-most-three interventions, each with a pre-registered mechanical metric
and baseline, and the window in which its effect should be visible has now
passed. Run this at the durable trigger below, once per intervention, and again
whenever a later run's evidence touches the same root cause.

Do not verify from the same session that made the change. The judgement is worth
more when the grader did not write the intervention, and worth nothing when it
is taken from a grade the same pass awarded.

## Outcome

Every intervention from the Run record carries a verification entry with
`due_after`, `status`, the mechanical `metric_deltas` and one `outcome` from
**`improved`**, **`no-effect`**, **`inconclusive`**, **`regressed`** or
**`verify-missed`**. The mechanical delta was judged **before** any grade, so a
grade rise with a flat metric is recorded `no-effect`. Any meta-edit this pass
wants to make to the pack itself is proposed as a reviewed pull request, never
applied in place.

## Inputs

The Run record and its `interventions` array; each intervention's
pre-registered mechanical metric and baseline; the same GitHub observation the
baseline was read from; the current grades for the roles the intervention
touched; a durable scheduler the organisation already runs (`otto schedule`,
`launchd`, or `personal-relay`); and the
[rubric and taxonomy](../references/rubric-and-taxonomy.md).

## Procedure

Run the five steps in order. Steps 2 and 3 are ordered deliberately: the
mechanical delta is read and judged first, and the grade is only consulted
after.

1. **Schedule the trigger durably, before the window opens.** The trigger is
   **`+3 hours or N role actions, whichever is later`**, and it runs on a real
   scheduler — `otto schedule add`, a `launchd` job, or `personal-relay` —
   **never** a session-only timer, a `sleep` in a live turn, or a promise to
   check later. A session that ends takes every in-memory timer with it; a
   durable job survives it. Record `due_after` on each intervention and, if no
   durable scheduler is available, that is a blocker to escalate, not a reason
   to fall back to a timer.

2. **Re-read the pre-registered mechanical metric and diff it against the
   baseline.** Read the metric from the same GitHub observation the baseline came
   from, using the canonical reader, and compute the delta. This is the
   intervention's verdict input, and it is read **before** any grade. If the
   observation or the baseline is missing so the delta cannot be computed, the
   outcome is `inconclusive`, not `improved` — a missing measurement is not a
   good one.

3. **Judge the mechanical delta first, then the grade.** In this order:
   - **delta moved in the intended direction and the grade held or rose** →
     **`improved`**.
   - **delta flat while the grade rose** → **`no-effect`**. This is the
     anti-Goodhart rule: a grade is a judgement, the metric is the product, and
     a flat product is not an improvement however fluent the reporting became.
   - **delta moved against the intended direction, or a metric the
     intervention should not touch got worse** → **`regressed`**.
   - **delta unreadable — observation missing, window too short, or confounded
     by another change** → **`inconclusive`**, and say which confound.
   - **the trigger never ran because it was skipped, dropped, or set on a
     session-only timer that died** → **`verify-missed`**, recorded as a
     **failed state**, not as a neutral one. `verify-missed` is the one outcome
     that is also a defect in this pass.

4. **Decide the restart and escalation rules.** Act on the outcome:
   - `improved` → close the intervention, record the receipt and the delta, and
     leave the metric as a standing reading for the next run.
   - `no-effect` → the intervention did not move the product. Re-run
     [root cause and intervene](root-cause-and-intervene.md) on the same root
     cause once, with a **different** action type from the matrix; if the second
     attempt is also `no-effect`, **escalate to the Chairman or Owner** rather
     than trying a third.
   - `regressed` → treat it as a new failure: either **restart the affected
     session** from disk (per the `restart-session` outcomes in
     [the taxonomy](../references/rubric-and-taxonomy.md#environment-versus-behaviour))
     or **revert the change at its one home**, then escalate the regression with
     its delta.
   - `inconclusive` → extend the window exactly once and re-read; a second
     inconclusive verdict escalates, because a metric nothing can move is itself
     the finding.
   - `verify-missed` → **restart the verification on a durable scheduler** and
     fix the reason it was skipped; if the reason is that the organisation has no
     durable scheduler, escalate that to the Chairman as a harness gap, because
     unattended verification cannot exist without one.

5. **Fold the outcome back into the Run record and stop.** Write the
   verification entry — `due_after`, `status`, `metric_deltas`, `outcome` — back
   into the Run record matching
   [the schema](../references/run-record-schema.json), and record any meta
   lesson on `meta_lessons[]` for the next run. Only after two or more runs
   agree does a meta lesson become a reviewed change to the pack.

### Meta edits go through review

The pack's own rubric, workstreams and schema are not edited to patch a single
miss. A meta-edit to this pack happens **only through a reviewed pull request**,
and only once the same miss has recurred across **two or more runs** with its
recurrence recorded on `meta_lessons[]`. The reviewed pull request names the
recurring miss, links the runs that showed it, and states what the edit costs.
A live pass that edits this pack in place to make its own grade look better has
broken the rule this whole loop exists to enforce.

## Completion

Every intervention carries a durable `due_after` on a real scheduler and one
outcome from the closed set; the mechanical delta was read and judged before the
grade, and any grade rise with a flat metric is recorded `no-effect`; a skipped
or session-only verification is recorded `verify-missed` as a failed state and
restarted; `no-effect`, `regressed`, `inconclusive` and `verify-missed` each
took their restart or escalation branch instead of a silent retry; and the
pack's own documents were changed only by the reviewed pull request the
two-run recurrence rule requires.
