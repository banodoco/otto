---
description: Define independently useful project scope and a verifiable end state with executable tasks.
skill: true
---

# Plan a new project

## When to use

For a change to an existing project, use [Amend an existing plan](amend-plan.md).

When defining a new project outcome that cannot reasonably be handled as an existing issue or task.

For a flagship abstraction that meets the [battle-test entry bar](battle-test.md#entry-bar), run [Battle-test a flagship abstraction](battle-test.md) before greenlight.

When the outcome involves dated tasks, requests or dependency blocks, [contribute dated work](dated-work.md) alongside the canonical plan.

## Outcome

An agreed, independently useful project scope with a verifiable end state and executable tasks.

## Inputs

The proposed outcome, prior art, current strategy and gaps, design constraints, reviewer input and owner authority, and the layer boundary: [build on Otto](building-on-otto.md) and the workspace's declared boundary document. The route for each check you commission comes from the workspace's `model-routing.yaml` ([judgment bindings](../settings.md#judgment-bindings)); no plan invents a model id.

## Procedure

Investigate existing work, challenge consequential choices and define acceptance evidence. [Choose how to do the work](#choose-how-to-do-the-work) before writing the task cards.

## Completion

The agreed plan is testable and sufficiently decomposed for another agent to run without reopening accepted decisions.

- A draft can mark what is **Pending**, with the next action.

- A defined project needs real prior-art findings, an explained reuse decision, a traceable owner choice and meaningful completion evidence; a consequential design also needs critique or an explicit unresolved blocker.

- Don't make the agent fabricate evidence, or add heavy ritual to a simple decision.

## Define the project

Terms follow the [glossary](../glossary.md).

You, the **planner** (an administrator: gather evidence, write the task cards, and send consequential judgment to the advisor), produce an agreed, testable end state and tasks another agent can run. An orchestrator may also plan a project itself before farming it out.

**Projects are for new, separately useful outcomes** with their own priority, owner and completion proof. Bugs, small fixes and maintenance normally go in issues; existing project tasks use their accepted plan.

**Agree the outcome once.** Record the owner's actual choice with a traceable source; a draft project or PR, or no objection, is not approval. Keep earlier accepted scope; avoid repeated sign-offs.

Trace input → actual implementation → user-visible result, noting useful source revisions, reuse, negative findings and uncertainties. Delegate bounded research when helpful, but no broad audit without a decision it could change.

**Pick the smallest complete result.** Justify placement and tradeoffs from evidence, not architectural preference.

[Challenge the proposal](#challenge-a-proposal) before seeking a consequential decision.

**Agree the outcome.** Present the real options (as many as the owner needs; ten is a useful technique, not a quota), their user-facing tradeoffs and a testable end state. When the change is complex, or the owner has to picture it to decide, offer ten vivid statements as described below.

A long plan hides its biggest decisions. When the work is meaningfully complex (a hard fix, a change to how people work, several decisions the owner must make), ask the owner whether they want about ten statements before they read the plan, and write them if they do. Skip the offer for a simple, bounded project.

- **What they are for:** the owner scans them in a minute, sees the anchor decisions and the edges of the change, and can say "no, not that" before any task is written.

- **Each statement is one sentence about what changes,** phrased boldly enough to disagree with. Contrast works well: "Now, the list defines the plans. After, the plans define the list."

- **Cover the edges, not only the benefits:** what stops being possible, who has to change a habit, what is deliberately left out, and the choice most likely to be controversial.

- **Every statement must be true of the plan as written.** If one overstates it, change the statement or change the plan. Do not write a slogan the tasks don't deliver.

- **Record the owner's reaction** to each contested statement as a decision in `inputs.md`, and revise the plan before seeking greenlight.

Ten is a guide: use fewer when there are fewer real anchors.

Each step below earns its cost only under its condition; skip it otherwise. Each produces a file the next step reads.

| Step | Do it when |
| --- | --- |
| Map current behaviour with parallel N helpers, one read-only area each | the behaviour spans several repositories or areas, or no one planning knows it |
| List each problem with its root cause and where it is fixed | the request starts from symptoms (bugs, confusing UI) rather than a new capability |
| Phase it: a first phase with most of the value, later phases committed, estimates per phase | the estimate exceeds about ten days or value is uneven across tasks |
| Ambiguity pass by N helpers per task group, resolving from code and listing only real owner decisions | other agents will execute the tasks, or any task is X, S or T |
| Record owner decisions in `inputs.md` and enforce them with a test | a later merge could silently undo the decision |

## Challenge a proposal

For each proposal, compare reuse, a smaller change and leaving things alone. For a bounded, reversible choice record the reason briefly. Apply the workspace’s actual thresholds. Seek independent planning judgement before a material architectural, expensive or hard-to-reverse decision. When a workflow, cross-team contract or release commitment changes, inspect its downstream effects and use the applicable sense-check procedure. Provide the exact draft, baseline, affected rows and original evidence. Ask what could be removed, what might break and which independent work should continue.

Use the [judgement binding](../settings.md#judgment-bindings) and a fresh reader who did not write the draft, and give that reader the layer boundary: [build on Otto](building-on-otto.md) and the workspace's declared boundary document, before the code to test where the capability belongs and after it to test where the change landed. Check each finding against source and record its disposition. Leave unresolved consequential decisions explicit. A planning challenge confers no authority. A request to judge delivered work or approve a correction follows the [declared review rules](review.md#select-review-stop), whatever it is called.

**Wire the checks when you add the project, not later.** A load-bearing or complex plan — a contract, data model, protocol, security boundary, cross-repository ordering or shared interface, or one above about five days — declares a `plan_judgment` sense-check on the route chosen in the routing file, and its `RS<n>` stop after the load-bearing part plus its final `R` stop as [choose review stops](#choose-review-stops) requires; the later tasks that build on the checked part depend on that stop. A plan with a user-visible or editorial surface declares a `T` taste sense-check instead of leaving taste to a code review. Record both in `inputs.md` on the **Taste / UX check** line beside `Challenge` and `Review rounds`, with the route, the reader and the required outcome, under [sense-check a proposal](sense-check.md#choose-the-check).

## Choose how to do the work

**Which tasks can you specify now, and which will you discover only by running the result?** Ask this for each stage. In `plan.md` under **Sequence and readiness**, give one sentence explaining your choice.

| Approach | When to use it |
| --- | --- |
| Execution | You can name the tasks and their checks up front. Use the `standard` template. Testing a known requirement is part of the task. |
| Refinement loop | You know what good looks like, but only a real run will tell you what to fix next. Use the `loop` template. |
| Hybrid | Some stages are predictable and others need refinement. Use the same `loop` template with ordinary tasks before or after the loop, or both. |

Give each [live loop](live-loop.md) a standing task in `tasks.md`. If you need to build a first version, make the loop depend on that task. Only tasks that need the refined result should depend on the loop. Link the plan to the loop’s rounds file (`rounds.md` for the first loop) for real cases, measurements, success criteria and limits.

**Example.** Adding an MP4 export button is execution. If users must also find it unaided, build it, then watch three new users try to export a clip. Fix what trips them up and retest with fresh users until all three succeed in each of two consecutive rounds. Cap the loop at four rounds. Once it closes, write the walkthrough.

Other stages can use ordinary cards. Use **discovery** to answer an open question with a bounded experiment, a **sweep** for many known fixes with individual checks, or **qualification** to assess an existing result against agreed criteria.

## Task cards

In the workspace tasks template, the planner or reviewer filing a finding writes **Scope** as a forecast of the likely files, tests and shared contracts. It guides coordination and review. It need not enumerate every supporting edit.

- **Scope detail:** name the functions or classes too (`path:symbol`) when the task changes only part of a file; use these to coordinate a [lease](packet-dispatch.md#dependencies-and-shared-writers).

- Use the shared [task difficulty rubric](../settings.md#default-execution-route). State the reason for any non-default choice. Check the [assignment](packet-dispatch.md#check-the-assignment-before-dispatch) again before work starts.

## Dependencies and proof

- **Dependencies,** only where one task needs another's result or where the [shared-writer rule](packet-dispatch.md#dependencies-and-shared-writers) requires ordering. Sharing a file is not itself a dependency; see that section for parallel disjoint functions and merge order. The same applies across other active projects. If a shared surface needs one model first, consult the advisor.
- **Depend on the earliest usable result, not the whole card.** The unit of dependency is the first result a consumer can build against — often a frozen protocol, fixture or interface — while the producer's landing is a separate, later condition. Name the start prerequisite and, where they differ, the landing prerequisite, so a consumer begins against the frozen contract immediately and its full integration proof waits for the producer.

- **The critical path:** state it in `tasks.md`, and keep it as short as the work allows. Chain tasks only where the rule above requires it.

- **Before implementation:** its actual base and dependency revisions, exact focused checks and authority.

- **Tests only at load-bearing moments,** per the [load-bearing moments](green.md#load-bearing-moments).

- **A test inventory and focused proofs.** `tasks.md` names the existing tests the plan affects (its test inventory) and, for each task, the exact test files that prove it. The manager's local baseline runs only these.

- **Proofs run on inputs any session can rebuild.** A card's proof uses a generated fixture or a structure-only export (no media), never the owner's own project or media. When a real project surfaces a bug, record its shape: add a minimal reproduction to the fixture builder and file an issue, so the fix is proved and guarded on the fixture; a workaround made in the real project is the owner's to undo, not a card.

- **A card's proof is evidence, not a review.** Tests, a measurement, a render or a read-back; never "an independent review". Reviews live only in the `R` row and any agreed `RS` stop, and a per-card high-judgment review follows the [per-card review rule](review.md#select-review-stop).

- **A contract card lists what it makes untrue.** A card that changes a contract, a check's trigger or a message names every existing pinned test, fixture and oracle line the change invalidates, and says how each may change. A card whose proof is a `grep` or a list of pinned tests says "re-check against the code at dispatch", because an earlier card may have moved what it names.

## Name focused proof and joins

A plan names its load-bearing moments in `tasks.md`: the test inventory, each task's focused proof, and any join that needs the shared part re-proven. Use [load-bearing moments](green.md#load-bearing-moments), including the cheap-whole-inventory exception. Pure planning uses the applicable doc validators and focused unit tests, not unauthorized implementation tests.

## Choose review stops

**Suggest reviews only where they earn their cost.** State your recommendation in every plan, including when it is none; don't wait to be asked.

- **A simple, bounded project needs no review rounds,** so leave the review row out. For meaningful complexity, recommend one round at the end, before any publishing task, which depends on it. Recommend more only as the [review-round guidance](../settings.md#review-round-guidance) says, say why, and record the recommendation and the owner's agreed number on the `Review rounds` line in `inputs.md`.

- **Add a review stop after a load-bearing part** of a significant project: a contract, data model, protocol, security boundary or shared interface that later tasks build on, where a mistake found only at the end would mean redoing those tasks or would reach users. Put it right after that part, as its own row (`RS<n>`, named for what it reviews), with the later tasks that build on it depending on it. It uses the same protocol as the final review: rounds at most _n_, findings as task cards, done before the stop clears. Use it sparingly, typically only on larger projects (above about five days, or cross-repository) and at most one or two per plan. Each stop needs a stated reason: which later tasks it protects and what a late finding would cost. Record each stop and its agreed rounds in `inputs.md`, alongside the final review.

The approved review stage and allowance, not a model route, select [the review stop](review.md#select-review-stop).

Nothing here changes the accepted review allowance: the routing file names the route for a declared check, and [choose review stops](#choose-review-stops) still fixes how many rounds the owner approved.
