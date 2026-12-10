---
description: Select, measure and repair focused or qualifying checks without weakening their proof.
applies_to: manager, worker, orchestrator, leader
---

# Prove and repair checks

## When to use

When a candidate needs qualification or existing CI failures prevent reliable integration.

## Outcome

Complete, trustworthy test evidence showing either no new failures or diagnosed repair of old red without weakening checks.

## Inputs

The exact source and baseline revisions, original test inventories, runner and dependency identities, and authorized proof scope.

## Procedure

[Choose focused proof](#choose-focused-proof), [measure and reconcile results](#measure-and-reconcile-results), [diagnose and repair](#diagnose-and-repair), then reconcile actual evidence against the [baseline](#baseline-and-regressions). Apply [exact proof](../operating-contract.md#exact-proof) and [preserve checks](../operating-contract.md#preserve-checks) throughout. Use the [proof receipt](green/proof-receipt.md) and [route provenance](hand-over.md#route-provenance).

## Completion

Native outcomes and raw exits reconcile with the stated claim, including blockers and any remaining red. Follow [flips and closure](#flips-and-closure) for a qualifying result.

## Choose focused proof

Locally, run only explicitly scoped, feature-focused test runs; never broad, auto-discovered, repository-wide, full affected, or opt-in suites. The full relevant suite runs on hosted CI, only at the moments the [load-bearing moments](#load-bearing-moments) names. Pure planning and research do not execute implementation checks unless specifically requested. Editing planning documents or check code still requires the appropriate local documentation validators and focused unit tests before submitting a PR; that validation is not permission to execute implementation tests. Use a documented narrow command/selector grounded in the current repository and task; do not invent test names, selectors, or commands.

## Diagnose and repair

Preserve the initial failure and its exact command/candidate. If a check fails, repair its in-scope cause and rerun that same actual failing check on the repaired candidate. Keep implementation failures distinct from infrastructure failures. Transient capacity, readiness, network, eviction, or missing-result failures may be retried with the same inputs; invalid requests must be corrected. At the [same-signature limit](../settings.md#same-signature-limit), do not run unchanged again: first change or diagnose the cause, fixture, environment, or input. Do not mask a failure, replace it with a broader check, or claim an unrun check passed. If an unrelated runner, instruction or workflow problem caused friction, [record it through contribution intake](merge.md#record-process-friction); report it separately from the product's result, and do not change unrelated machinery without authority.

- **Run less to learn more.** Diagnose on one shard or one file, not the whole matrix. Re-run a cancelled shard only after you have changed or diagnosed its cause ([same-signature limit](../settings.md#same-signature-limit)).
- **Never wait on a run.** While it runs, cluster the last results and brief the next batch.
- **Run everything independent at once:** measurement, clustering and disjoint fix cards, using cheap helpers for the mechanical parts ([routes](iterate.md#select-and-escalate-route)).
- **Spend review where it bears load:** a disputed bucket, a change to an assertion, the decision to spec a project, and the qualifying run.

## Carry forward proof

Carry proof forward only when its relevant inputs and implementation/dependency/generated/installed bytes are evidenced unchanged. A changed candidate invalidates only evidence dependent on the change; preserve unaffected passing proof. Protected surfaces and changed relevant inputs require proof for the exact candidate. Accepted scoped checks do not support a claim that an entire repository or suite passed.

## Measure and reconcile results

- **Measure before you judge.** A comparison is only as good as its least complete side.
- **No result is not a pass.** A required job that was cancelled, timed out, skipped when it should have run, or stopped in setup has **NO-RESULT**, as does a test job that ran zero tests. Never count it as green, and never count its tests as missing. A log that omits passes (pytest `-ra`) shows its failures, but can never support a complete comparison or a claim of zero regressions.
- **Diagnose freely; qualify once.** A NON-PROOF run tells you what is there, and never counts for a gate. Only an ordinary run of the exact candidate, with complete reporting, qualifies ([Iterate, Prove and hand off](iterate.md#prove-and-hand-off)).
- **Read the checks on the shared token.** Take a pull request's state from `otto gh checks <owner/name> <number>`, and watch it with `--watch`; polling per check spends the quota every session on the machine shares ([mechanics](../references/environments/github-requests.md)).

**Question, mode, and where it ends.** For candidate-versus-baseline qualification or diagnosis of existing red, begin by measuring. If measurement cannot complete, the first card fixes reporting.

For each side, and each workflow in scope:

1. **Inventory the jobs** of the exact run, and sort each one into a kind:
   - a **test job**, which must report per-test results;
   - an **aggregate**;
   - a **non-test check** (lint, mypy, a build), compared by its own output;
   - an **expected omission**, a job that is meant to be skipped on this trigger.

   The kind says what a usable result is: per-test lines for a test job, its own output for a non-test check, and its dependencies' results for an aggregate. Every required job needs one. A required job that is unexpectedly cancelled, skipped or absent is NO-RESULT, and blocks qualification; only an omission the workflow defines for this trigger is exempt, with the reason recorded.

2. **Fetch the logs**, strip the timestamp prefix, and keep the raw copies.
3. **Count each test job's tests.** A count far below that job's usual count means a setup break, a collection abort or a hang, even when the job reads "success". Count failures as distinct (job, id) pairs, not summary lines: one id can appear twice in a job's summary.

For missing results follow [diagnose before qualification](#diagnose-before-qualification).

## Diagnose before qualification

1. **Find out what is behind each NO-RESULT** with a NON-PROOF run. Change only what stops the run, and keep every marker, selector and lane option:

| Stop | NON-PROOF way through |
| --- | --- |
| A hang ([Manager's threshold](../roles/manager.md#steps)) | Cancel it; don't wait. Name the test: collect the shard exactly as CI does (the same command, `--splits`, `--group` and `--durations-path`), map the last progress line's characters onto that order, and read the pytest-timeout dumps. Run that test alone on both sides with `-o faulthandler_timeout=300`. A scratch run that leaves out the hanging file changes coverage, and the shards' membership with it. So compare by test id, account for every id of the original inventory, and keep the left-out ids unsorted |
| A setup step fails, so no tests run | Fix the setup; it is usually one card. Then run again |
| A suite stops at its first failure (`-x`, `--maxfail`, a serial chain) | Override only the stop. Append `--maxfail=0` after the job's own options, or run a serial chain one test at a time with an isolating filter |
| A failing gate skips the job's later steps | Run the skipped steps once on a scratch ref |

2. **Then qualify.** A NO-RESULT closes only through an ordinary run of the exact commit with complete reporting. Usually that means a reviewed reporting fix lands first, for example `-rA` in that repository's workflow.
   - A baseline run from a scratch commit counts only if the commit changes reporting alone, so the same tests run, and its row names that commit.
   - A commit that leaves tests out is diagnostic, and its left-out tests stay unsorted.
   - The gate's owner rules on any other case, and the ruling is recorded on the row.

Gate rules do not apply to iteration. A scratch or diagnostic run within the accepted assignment needs no additional qualifying-run authorization, no independent review and no sanitized-only output. Keep raw logs while diagnosing; redact only what you commit, and never print credentials. Two things hold in both modes: [no check is weakened to get a pass](../operating-contract.md#preserve-checks), and paid spend always needs its own authorization.

## Load-bearing moments

Run tests at the moments where the result changes a decision, and at no others. A run is load-bearing when someone is about to rely on it:

| Moment | Run | Why it bears load |
| --- | --- | --- |
| **Before the first task** | The plan's test inventory, once, on the starting versions | Without it, a later failure can't be told from one that was already there |
| **After each task** | Only that task's focused proof: the tests that would fail if this task were wrong | It decides whether the task is done |
| **Before others build on it** (a contract, data model, shared interface or security boundary lands, or a chain hands over to a different worker) | The tests that cover that shared part | A mistake found later means redoing every task built on it |
| **Before review, and before anything reaches `main` or users** | The full relevant suite, once, on the integrated head, on CI | It is the last point where a failure is cheap |

**One exception, by cost:** when the whole inventory runs in seconds, run all of it at every moment above. The table exists to ration expensive runs, not to justify skipping cheap ones.

A plan names its load-bearing moments and joins in [task cards](plan.md#name-focused-proof-and-joins).

## Baseline and regressions

Not load-bearing, so skip it: a broad suite after every task; re-running a proof whose inputs have not changed (carry it forward); a test with no baseline to compare against; a run whose result nobody will act on. A **regression** is a test that ran and passed on a baseline and fails on the candidate. A test that is absent, skipped or uncollected on every baseline has no baseline, so it is not a regression; it is fixed only if this run added it. After each load-bearing run, compare with the baseline by this rule and fix only what is new. For a merge or a rebuild onto another branch, the baseline is the branch you merged onto, not the one you came from, and the test scope is every test file that touches a changed module, on both, not a focused subset: a clean textual merge can still break (one side deletes a file the other starts reading), and the old branch's existing failures hide it.

One row per failing or missing id. Each row gives the bucket, candidate SHA, one-line cause, the commit or work track that introduced it, owner, disposition and link.

## Flips and closure

**Flips:** compare same-commit baseline runs with each other. A test that flips between runs of one commit gets its own row, with both runs, and is never retried until green. **A flip excuses nothing:** a candidate failure that passed on any baseline run is still a regression, and still blocks.

Re-sort failing and missing IDs at each load-bearing run. The gate stands on the frozen candidate's qualifying run, with no blocking row left and no required job without a usable result.
