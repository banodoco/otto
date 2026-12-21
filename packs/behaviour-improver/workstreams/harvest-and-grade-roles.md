---
description: Grade every live Lead and Orchestrator against machine evidence on a 24-hour cadence, from grounded role documents through a cheap scout wave to a judging wave and a Run record.
skill: true
parent: otto:workstreams/improve
applies_to: leader, orchestrator
---

# Harvest and grade roles

## When to use

A release, fleet or multi-lane organisation has been running long enough to
produce behavioural evidence — at least a full day of check-ins, merged pull
requests, gates and stalls — and nobody can say which roles are actually
carrying the delivery and which are reporting without moving it. Run this on a
24-hour cadence, beside [root cause and intervene](root-cause-and-intervene.md),
which consumes its grades.

Do not run it after a single window or from prose alone. A grade you cannot
ground in a rendered document and a machine receipt is an opinion, and the
[improve](../../../guidance/workstreams/improve.md) rule that a miss you cannot
reproduce is a guess about a document no one read applies here first.

## Outcome

One dated Run record — the format is in
[the run-record schema](../references/run-record-schema.json), a live instance
is [Run #1](../examples/2026-12-20-run-001.md) — in which every live Lead and
Orchestrator carries a letter grade from
[the rubric](../references/rubric-and-taxonomy.md), the single piece of machine
evidence that decided the band, the root cause behind it, the window the grade
covers and whether the role's behaviour advanced its lane's **North Star**. A
grade is set by the six Layer-1 principles first and the role's boxes second, so
nothing is graded from a transcript alone, no grade is carried forward without
re-reading the current evidence, and the record states the wave pattern and
sample size that produced it.

## Inputs

Read access to the repositories, boards and releases the roles own; the rendered
role and workstream documents each role actually loaded; each lane's accepted
brief, whose stated outcome is that lane's **North Star**; the check-in digests,
board tails and pull-request receipts for the window; the declared check
registry and schedule table for the organisation; and the
[rubric and taxonomy](../references/rubric-and-taxonomy.md). The grounding
procedures this pack composes on are
[diagnose role behaviour](../../../guidance/workstreams/improve/diagnose-role-behaviour.md)
for one role and
[audit fleet behaviour](../../../guidance/workstreams/improve/audit-fleet-behaviour.md)
for a recurring multi-host sweep.

## Procedure

Run the five steps in order. Step 1 is not optional and not skippable at speed:
a grade produced before the documents are grounded is a grade of a document
nobody read.

1. **Ground the role documents first, before any grading.** For each role in
   scope, resolve the exact role and workstream files that loaded, in the
   checkout the session ran in, and read them. Confirm the rendered start or
   wake prompt and the check-in digest the role actually received, with no
   silent fallback to a generic role. Record the document digests beside the
   grade. If a role cannot be grounded — the prompt is truncated, the role
   resolved to the wrong file, or the digest is missing — record the grade as
   ungrounded and route it to
   [diagnose role behaviour](../../../guidance/workstreams/improve/diagnose-role-behaviour.md)
   instead of guessing.

   Ground each lane's **North Star** in the same pass: the one outcome the
   lane's accepted brief names as the thing it exists to deliver, quoted from
   the brief rather than inferred from the role's board. A role whose behaviour
   is clean but does not advance its lane's North Star is misaligned, not
   merely quiet, and the record says so.

2. **Harvest candidate observations in Wave 1, cheap and read-only.** A cheap,
   fast scout pass (DeepSeek in the current harness) reads raw role traces,
   check-ins, board comments and pull-request receipts and produces a flat list
   of candidate observations, one per clip: the role, the window, the exact
   command or comment, and the raw evidence. Wave 1 never grades and never acts.
   It normalises ids, flags every observation whose evidence is missing, and
   reports the sample size it read.

3. **Grade in Wave 2, against machine evidence only, Layer 1 first.** A stronger
   judging pass (Neon in the current harness) takes Wave 1's list and grades
   each role on two things in order: the six
   [Layer-1 general role-behaviour principles](../references/rubric-and-taxonomy.md#layer-1-general-role-behaviour-principles),
   then the six boxes of the role's own rubric, in both cases with the deciding
   receipt quoted. A role that passes its boxes while breaking a Layer-1
   principle, or while its lane's North Star did not move, grades no higher
   than a `C`. Neither wave may grade from the other's prose alone: a box passes
   on machine evidence or it does not pass. Tag every failure strictly
   **behaviour**, **environment** or **authority** so step 4's matrix has one
   home to read.

4. **Split the environment from the behaviour, and rank by what the sample
   supports.** Tag each graded miss with its side per
   [the taxonomy](../references/rubric-and-taxonomy.md#environment-versus-behaviour),
   then rank. A window of three to five comments is noise until a second window
   agrees; say so and rank it `no-op` rather than promoting it. Two or more
   roles missing the same thing, a repeat after being informed, post-compaction
   amnesia and a capability ceiling are the four soft signals that force an
   outcome — record each beside the grade it touches.

5. **Write the Run record and hand it to the intervention pass.** One JSON Run
   record and its readable companion, both matching
   [the schema](../references/run-record-schema.json): the run id and UTC
   timestamp, one entry per role with its grade, deciding evidence, root cause,
   window and North Star alignment, the ranked root causes and the sample sizes
   behind them, and the wave pattern used. Hand it straight to
   [root cause and intervene](root-cause-and-intervene.md); the harvest pass
   never edits a document, a rule or a skill, because a harvest that starts
   fixing stops being a harvest.

### The two-wave pattern is a harness fact to re-check

Wave 1 as a cheap DeepSeek scout and Wave 2 as a Neon grader is a **current
harness environment fact, not permanent doctrine**: it is a property of which
routes this organisation can pay for today. A run may collapse the two waves
into one session, add a third read, or use a single route that harvests and
grades, provided the record names the pattern and the sample each wave saw.
Re-check the split whenever routes or their prices change and move only the
record, never the procedure.

## Completion

Every live Lead and Orchestrator carries a grounded grade with the one receipt
that decided it and the window it covers, set by the six Layer-1 principles
before its own boxes; no grade rests on a transcript alone; each role records
whether its behaviour advanced its lane's North Star, quoted from the lane's
accepted brief; the environment-versus-behaviour split and all four soft signals
present are recorded; the sample size and wave pattern are on the record so a
reader can tell a real trend from a three-comment accident; and the Run record
is handed to [root cause and intervene](root-cause-and-intervene.md) with no
document, rule or skill already edited.
