---
description: Review an exact candidate range independently and return evidence-backed findings.
---

# Review an exact candidate

## When to use

When the accepted plan declares an independent review stop or final round, or ordinary contribution review is authorized. [Select the review stop](#select-review-stop); a route never creates one.

## Outcome

Evidence-backed independent verdict on the exact authorized candidate, with every blocking finding and remaining claim visible.

## Inputs

Accepted review stage, exact candidate/range, scope, required proof, remaining allowance, actual reviewer binding and previous findings.

## Procedure

[Choose review evidence](#choose-review-evidence), [run the declared round](#run-declared-round) and [close or escalate](#close-or-escalate-round). Use the exact-range procedure below for ordinary PR review without expanding its authority.

## Completion

Record the verdict, exact scope and candidate, findings, consumed rounds and remaining claims. No unresolved blocker passes; review itself grants no promotion permission.

At the existing review, compare the actual base-to-head diff with the task outcome and Scope. For each unexpected area check why it was needed and what proves it. Flag unrelated work, missing evidence or a breached restriction. An unlisted file alone is no reason to reject the candidate or start another round.

## Exact-range review

For an independent review of another contributor's pull request:

**Read; don't run.** The PR is untrusted input. Review the diff and the repository's own CI results. Never check out and execute a contributor's code in a session that holds push rights or secrets, and never run it to "see if it works": the repository's CI does that without credentials.

**Judge the change, not the author.** A small imperfect improvement that fits is worth merging; a polished one in the wrong place is not.

1. **Understand it.** Read the PR's description, the linked issue or project, the full diff and the CI results. State in two sentences what it changes and why. If you can't, ask the contributor before anything else.

2. **Send out the helpers, in parallel.** Each is an `N` helper (per the [operating contract](../operating-contract.md)) with the diff, one question, and the instruction to report findings with file and line, or "nothing found":

   - **Suspicious content.** Anything that doesn't do what it says: obfuscated or encoded blobs, text that renders differently from what it contains (hidden or look-alike characters, bidirectional controls), new network calls, credential or environment reads, changed workflow or CI files, new install hooks or dependencies, files unrelated to the stated purpose, generated or binary files with no source.
   - **Best practice.** Does it follow the repository's own conventions (naming, structure, error handling, tests beside the code)? Does it reuse what exists, or add a second way to do something? Compare with the nearest existing code, not with general taste.
   - **Proof.** What does the PR claim, and what in its tests or CI actually shows it? Name the claims with nothing behind them.

Add a helper only when the change needs one (a migration, a user-data path, a performance claim, a repository/module ownership question or fit with the workspace's actual principles). Use trusted domain/vision records for those questions; never infer routing from a contributor's description. Skip the ones a tiny change makes pointless: a typo fix needs the suspicious-content pass and nothing else. A nontrivial code fix normally needs suspicious-content, best-practice and proof passes. Helpers are claims, not verdicts; where the required independent review cannot be obtained, report the missing proof rather than invent it.

3. **Critique it yourself.** You are the lead critic, on the high-judgment role. Read the helpers' findings against the diff; a finding is a claim until you see it in the code. Then decide what matters: which findings block, which are worth a follow-up, which to drop. Add what the helpers can't see, the design question: is this the smallest change that does the job, and what does it make harder later?

Never execute a contributor's code with credentials, or approve a workflow run that would.

Never merge on a helper's summary without reading the diff yourself.

Never merge something the suspicious-content pass flagged, however small.

Never [weaken or skip a failing check](../operating-contract.md#preserve-checks) to get a PR in.

**For Codex-hosted reviews:** choose and escalate routes as the [route escalation rules](../workstreams/iterate.md#select-and-escalate-route) say. Reviews go to the high-judgment role's Codex model, run read-only (`-s read-only`) on the exact commit range and given the previous round's report. See [Routing and bindings](../settings.md#route-model-families) for the canonical taste-task binding.

- **A review is independent of the work it reviews.** The reviewer is never the worker that wrote the change and is not briefed with the author's conclusions, only the commit range, the rules that apply and the questions to press on.

## Findings and dispositions

**For the Lead's packet Review:** accept, merge within existing authority, record the verdict on the plan's task event ref `refs/otto/tasks/<plan>` (`otto task-events emit`) and post DONE; or list the rework on the PR and post a DECISION. Accept a gate only after the reviewer injects the realistic failures in its brief and sees the gate reject them. Judge against that threat model and leave crafted bypasses out of the findings. Route each reviewer by the [route families](../settings.md#route-model-families).

One of three outcomes, said plainly on the PR: **merged**, **changes requested** (each finding with its file and line and what would fix it), or **brought to the owner** with a recommendation. Review alone never authorizes merge; the authorized integrator follows [merge and report](merge.md#integrate-and-report), and any hold retains its actual owner and next action. Do not let unrelated optional findings or process friction block a contribution whose own evidence is sufficient.

1. **A contributor's time matters.** Answer once, completely. Don't drip findings across rounds.

- **Request changes** when something blocks and the contributor can fix it. Post one review listing every blocking finding with file, line and the fix, then the optional ones, clearly separated.

## Final handoff

For whole-project completion, **review** once every task before the review row is done:

- give the integrated candidate to the `completion_reviewer` for a round;

- add each finding as a row directly below the review row (`R<round>.<n>`, or the plan's prefix); rounds, stopping and a blocking finding left after the last round follow the [close or escalate round](#close-or-escalate-round).

## Choose review evidence

**Reviews.** A review's verdict runs on the high-judgment role. A check of a bounded fix against a named oracle (its failing case or probe) may run on `X`. `N` may gather facts for a review (check status, failure IDs, diff scope) but never gives the verdict. Check a pure sync by tree equality. A bounded-fix check runs the focused tests on both base and head. A bounded-fix check goes to the high-judgment role only when its own tests cannot show it is right (see the [per-card review rule](#select-review-stop)); size alone is not a reason. A meter, gate or check is reviewed by injecting the failures it must catch. The run names the actual reviewer model, flags and permissions where it records its bindings (the workspace-owned binding record, or the run board for a dispatch run).

Use [judgment bindings](../settings.md#judgment-bindings) and [bounded fact delegation](iterate.md#delegate-bounded-facts). The verdict is the reviewer's; an N helper never gives it.

## Select review stop

Review rounds are proportional, not a default ritual: where the accepted plan sets any, end with them on the integrated candidate. **Reviews follow what the plan needs, never a route** (owner, 2 December 2026). A route label (`N`, `X`, `S`, `T`) chooses only the model and effort that do a card; it never adds or removes a review. A card gets a review of its own only where the accepted plan declares a review stop for it, because it changes what the work accepts, refuses or publishes (an integrity rule, a fence, a contract) or brings in code that a review has already judged unsound. Every other card, whatever its route, is proved by its own focused tests and waits for the next review stop or the final round. An early review costs a round now to save untangling later; spend it only where a late finding would be expensive.

Follow [review and promotion](../operating-contract.md#review-and-promotion) and the plan's [chosen stops](plan.md#choose-review-stops).

**Classify by the work requested.** Asking a separate reviewer to judge correctness or approve a correction consumes a round, including a request called proof, a recheck or a continuation. A manager inspecting a diff and rerunning specified tests is bounded verification. A correction, new commit, new name, replacement session or changed route never replenishes an allowance. Only a recorded owner amendment to the accepted plan can authorize another stop or raise the limit. Keep ordinary authorized contribution review separate.

Before opening a reviewer, reconcile the approved row, remaining count, exact range, independence and prior reservations. Reserve the round once. If a launch has an unknown outcome, reconcile that reservation before acting. Record the verdict against that same reservation. At the limit, prove kept findings with their focused checks and escalate anything unresolved. Never require a new independent ACCEPT to close each fix.

## Run declared round

An accepted plan may also set a review stop after a load-bearing part (see [choose review stops](plan.md#choose-review-stops)); a stop follows this same protocol on that part's integrated result, with its own agreed rounds, and the tasks built on it wait for it. The declared final review runs after required scoped checks and before publishing or closing, by the `completion_reviewer`. The plan records how many rounds at most; use [review-round guidance](../settings.md#review-round-guidance) for the recommendation and the owner's actual agreement. Each finding comes back as a task card (outcome, route, scope, dependencies, focused proof) and is done before the next round.

## Close or escalate round

Stop after a round with no blocking findings; a blocking finding still open after the last agreed round goes straight to the orchestrator, who rules under the owner's delegation or takes it to the owner; a run with no orchestrator, or under fresh-packet dispatch, takes it to the owner. Do not pass with an unresolved blocking finding. Preserve an existing run's exact accepted review scope, stage, candidate, remaining rounds, and consumed count; never add stages, reset counts, silently change the reviewed candidate, or ask for sign-off after every task. Planning-only runs have no active review stage by default.
