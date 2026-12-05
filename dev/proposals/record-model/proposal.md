# Proposal — a record model for Otto, and what it changes in the plan

**Status:** superseded on 5 December 2026. The [sense check](evidence/sense-check.md) returned HOLD; the [dispositions](dispositions.md) record each finding's outcome, and the [design](design.md) is the current proposal. This text is kept as the version reviewed at `79f1125c`.

**Written:** 5 December 2026, from Otto `main` [`84fa9828`](https://github.com/banodoco/otto/commit/84fa9828fe0eaa00b9e6d4792fffac311449f3ac) and the lane boards as read at about 10:30 UTC. Board state is reported activity, not confirmed liveness.

## 1. What is running now

One release, [workspace delivery](../../releases/workspace-delivery.md), with one lane ([board #56](https://github.com/banodoco/otto/issues/56)). It moves astrid-dev's proven *operating process* into Otto.

| Project | State | Next |
| --- | --- | --- |
| [Foundation](../../projects/complete-workspace-foundation/plan.md) | Closed ([#57](https://github.com/banodoco/otto/issues/57)). Four actor/judge agent tests unrun. | Hand R1.4 to AD-2. |
| [Contribution automation](../../projects/contribution-automation/plan.md) | R closeout posted; independent verdict still HOLD; R-F6 open ([#59](https://github.com/banodoco/otto/issues/59)). | R-F6 before any consumer caller. |
| [Release and lane delivery](../../projects/release-lane-delivery/plan.md) | RD-6 PARTIAL, holding for validation's join ([#61](https://github.com/banodoco/otto/issues/61)). | RD-6 refresh, R, then RD-7 after M2. |
| [Change-aware validation](../../projects/change-aware-validation/plan.md) | Critical path. CI-2 merged. CI-4 reserved after a 12-hour idle gap, then stopped read-only on an overlap with [astrid-dev#2604](https://github.com/banodoco/astrid-dev/pull/2604) ([#58](https://github.com/banodoco/otto/issues/58)). | Ruling on #2604; CI-4, CI-5, CI-6, R. |
| [astrid-dev adoption](../../projects/astrid-dev-adoption/plan.md) | Holding for M2 ([#72](https://github.com/banodoco/otto/issues/72)). | AD-2, AD-3, AD-4 in parallel, then AD-5. |

Critical path: CI-4 → CI-5 → CI-6 → validation R → package M2 → RD-7 → AD-2/3/4 → AD-5 → release closure.

Queued outside the release, each requiring real adoption in both Astrid Marketing and astrid-dev: [declarative workspace modelling](../../projects/declarative-workspace-modelling/plan.md), [guided organisation design](../../projects/guided-organisation-design/plan.md), [milestones and calendar](../../projects/milestones-calendar/plan.md) and [declared transitions](../../projects/declared-transitions/plan.md).

## 2. What Astrid Marketing showed

Marketing is the first workspace not shaped like software development. Standing it up on Otto v0.3.0 produced these issues:

- A video piece (brief, script, Posts table) could not be a project, because a project must be `plan.md`, `inputs.md` and `tasks.md`. It became a separate `piece` kind ([#39](https://github.com/banodoco/otto/issues/39)), so the generated Now view lists no active work while productions are live ([#105](https://github.com/banodoco/otto/issues/105)).
- Links written as header lines (`**Series:**`, `**Channels:**`) needed about 350 lines of adapter code to become typed relations ([#40](https://github.com/banodoco/otto/issues/40)). Plain field and table rules needed about 100 more ([#45](https://github.com/banodoco/otto/issues/45)).
- A post has no stable identity. It is found by channel and date, so rescheduling it or making several versions is ambiguous ([#105](https://github.com/banodoco/otto/issues/105)).
- An outreach loop could not link to a channel without breaking the series → piece → channel pipeline ([#42](https://github.com/banodoco/otto/issues/42), [#107](https://github.com/banodoco/otto/issues/107)).
- The studio's shape (Studio Lead → Producer → Artist) was found from real work, not chosen from a template ([#104](https://github.com/banodoco/otto/issues/104), [#108](https://github.com/banodoco/otto/issues/108)).

Otto's own workspace shows the same fault. The Now view said no projects were active while five were running, because no launch changed `Status: queued` ([#111](https://github.com/banodoco/otto/issues/111)).

## 3. Diagnosis: two tiers of things

Otto models **records** well: vision, gaps, projects, releases and lanes are files with identity, declared relations, checks and views.

The things people actually work on are **rows inside records**: tasks, owner decisions, posts and milestones. They have no common identity, cannot be the end of a relation, and change status by hand. Each kind of row has its own reader:

- task rows, checked by the task contract in `otto/templates.py`;
- owner-decision checkboxes, read in `otto/views.py`;
- the row edits made by transitions, in `_row_effect` in `otto/effects.py`;
- Marketing's posts, in its local `scripts/workspace.py`;
- milestones, planned as a fifth reader.

The [vision](../../vision.md#1-a-minimal-structure-for-agentic-organisations) lists tasks among the structure. The release master rules that "tasks remain cards, not separate graph records". Status written by hand drifts, which is how #111 happened.

The [4 December design note](https://github.com/banodoco/otto/issues/107#issuecomment-7425796720) on these issues recommended staying small: one keyed-row read helper and an `ID` column convention, justified by two consumers. Counted across the queued projects there are about five. That changes the cost-benefit, though it does not by itself justify a large change.

## 4. Principles for this work

These apply [Otto's design principles](../../../guidance/principles.md) and [driving principles](../../vision.md#driving-principles) to the record model. They add no new rule.

1. **Units of work have identity.** Anything that is scheduled, approved, claimed or closed has a stable ID that never changes. (One home per fact.)
2. **One reader per shape, not per workspace.** A keyed table is read the same way everywhere.
3. **Relations are facts; pipelines are lenses.** A true association is declared once. A pipeline can constrain the relations it covers, but cannot forbid an unrelated one.
4. **A project is an outcome, not a file layout.** Different kinds of work share the project abstraction through their template.
5. **Status is written by the act that changes it.** A launch, claim, approval or close is a declared transition that updates the record. Boards carry coordination and evidence, not the only copy of state. (State outlives the session.)
6. **Files stay the state.** Markdown stays readable and hand-editable; standard library only.
7. **Measure success in code deleted.** The work succeeds when local adapter code disappears, not when a framework appears. (Subtract before adding.)
8. **Mechanism in Otto, policy local.** Marketing's approval rules and astrid-dev's release gates stay in those workspaces. (The layer rule.)

## 5. Proposed end state

**Otto has:**
- records, as today;
- **keyed rows**: an `ID` column convention for every keyed table, one shared reader, and refusal of blank or duplicate IDs;
- **relations declared once**, independent of pipelines. This is already true of `[[relation_kinds]]`. The remaining coupling is that pipeline conformance reports edges outside a stage's kinds (the #107 rider);
- **project templates that choose their own files**, so a video piece is a project (#39);
- **status set by declared transitions** (the declared-transitions work);
- **views over active work of any kind, and over dated rows** (Now; the milestones calendar).

**Otto does not have:** a database, a query language, an expression language, a state-machine engine, a role hierarchy or a second status ledger.

**One open point is how far rows go:**
- *Small:* IDs and one reader. This is the 4 December recommendation.
- *Middle (recommended):* the same, and a row can be the target of a relation, for example a milestone row depending on a task row.
- *Large:* every row is a full graph record.

The contract in §7 picks the point from the real cases.

## 6. How it generalises

| | Astrid Marketing | astrid-dev and Otto dev | A new workspace |
| --- | --- | --- | --- |
| Units of work | Posts become keyed rows with IDs. A piece becomes a project with a piece template. | Task and decision rows already carry IDs (`F-1`, `D1`); they move to the shared reader. | The stand-up asks what the units of work are, not which schema to use. |
| Relations | Series, channel and campaign links are declared. A loop links to a channel outside the pipeline. | Release → lane → project relations come from RD-4; task-level links are possible if the contract admits them. | Declared as needed. Each one must earn its place. |
| Status | Post approval and publication go through transitions (the campaign-launch trial, DT-6). | `plan ready`, manager launch and task close go through transitions (Plan 117 → DT-5). The Now view becomes truthful (#111). | Inherited by default. |
| Local residue | Approval policy, channel rules, field rules where they are business policy. | Release gates, GPU validation, product policy. | Whatever is its own. |
| Evidence of success | The adapter shrinks substantially. | Plan 117's Python becomes declarations. | First hour useful (vision progress test). |

## 7. What changes in the plan

1. **Continue workspace delivery unchanged through M2 and RD-7.** It is process, not data model. RD-7's "rerun the import; the second run changes nothing" is the harness later model migrations will need.
2. **Merge declarative workspace modelling, milestones and calendar, and declared transitions into one queued project**, with #111 as a witness. Their first steps (DM-1, MC-1, DT-1) are read-only inventories of the same code. Merging them gives one contract and one review (RS1), and one migration per consumer instead of three.
3. **Start that contract now, read-only.** It touches none of the paths the lane has reserved.
4. **Let AD-2 (foundation) and AD-3 (contribution) proceed. Make AD-4 conditional.** AD-4 moves astrid-dev's `releases/` and `plans/` onto Otto's records. If the contract lands at the small end, AD-4 proceeds on current shapes. If it lands further along, AD-4 lands with or after the model, so astrid-dev's live task tables move once. Cost: AD-5 and release closure depend on AD-4. AD-4 is a cut-line item, so this is the owner's decision.
5. **Marketing first, astrid-dev last.** Marketing can add post IDs on its current pin with no Otto change. That proves the convention on a small, new workspace before the large, live one.
6. **Guided organisation design after the contract.** It is guidance; the stand-up should teach the settled model.
7. **Regardless of the above:**
   - set `Status` and `Run start` on the five running projects (#111);
   - address the manager threads that do not wake ([#103](https://github.com/banodoco/otto/issues/103)), which cost validation about 12 hours;
   - plan a continuation for [astrid-dev#2090](https://github.com/banodoco/astrid-dev/issues/2090), at 2,209 of GitHub's 2,500-comment cap ([#98](https://github.com/banodoco/otto/issues/98)).

## 8. Owner decisions

1. Merge the three queued projects into one record-model project, or keep them separate.
2. Make AD-4 conditional on the record-model contract, or let it land on current shapes and migrate later.
3. Where on the small/middle/large line, after the contract and its sense check.
4. The CI-4 / astrid-dev#2604 ruling already requested on #58 (independent of this proposal).

## 9. Limits of this note

- Astrid Marketing's source was not read. Line counts come from #40 and #45, and the post-identity point from #105.
- The list of row readers comes from reading Otto `main`, not from an exhaustive search.
- Whether AD-4 rewrites astrid-dev's task tables is inferred from AD-4's text. The AD-1 inventory should be checked.
- No implementation, migration or worker launch is proposed by this note.
