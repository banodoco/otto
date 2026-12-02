# Costs — Fast, change-aware workspace checks

**Standing task:** CI-6

This supporting measurement record preserves the original speed-plan method without installing a Dev-specific template in Otto. It records measured costs and rounds, not task progress. Authority lives in [plan.md](plan.md) and [inputs.md](inputs.md).

## Budget

Proposed, pending agreement and CI-1 calibration: <=45 seconds for the fixed ordinary planning-only PR from first required job start to final required result; <=90 seconds for a representative affected-code PR. Measure cold and warm runs separately, plus queue time and total runner minutes. Full-suite fallback must remain correct and available; do not weaken proof to reach the target.

## Meter

One real PR-shaped fixture on a fixed Dev base: add a minimal valid project pack with no product, shared guidance, pipeline, CI or Python change. Use the same candidate contents and same base, runner type, pinned Otto, workflow and required result boundary each round; record exact commit/tree, run IDs and cache conditions. CI-1 constructs the fixture and measures baseline before comparing candidate routing. Compare representative implementation and full-regression controls separately, not as the planning meter. Use hosted Actions job/step timings and per-test durations; store exact traces and selected/full receipts under this plan's evidence folder. Distinguish queue from execution and sum critical-path stages, not parallel runner totals.

Historical reference, not a measured fixture round: [PR #2592 run 46787002502](https://github.com/banodoco/astrid-dev/actions/runs/46787002502) ran 1,031 tests (11 existing skips), suite 416.951 seconds; documentation 449 seconds, dependent App consumer 61 seconds, about 512 seconds from initial job start to final completion. Earlier [run 46785631569](https://github.com/banodoco/astrid-dev/actions/runs/46785631569) had 1,029 tests in 439.082 seconds. Those PRs changed guidance and tests, not the fixed planning fixture.

## Floor

No irreducible floor has been measured. CI-1 separates inherent work from waste and records action time divided by measured floor and accepted budget.

| Cost | Measured inherent minimum | Avoidable cost | Removal | Owner |
| --- | ---: | ---: | --- | --- |
| Required structural/authority proof | Unmeasured | Unmeasured | Reuse existing checks; profile before narrowing | CI-1 |
| Unit/live-tree suite | Unmeasured | Unmeasured | Impact selection and balanced shards | CI-1 |
| App consumer proof | Unmeasured | Unmeasured | Parallelize; omit only on proven non-impact | CI-1 |

## Rounds

No rounds recorded. Record actual measurements only.

| Round | Code | Warm | Cold | Trace | Stages named | Kept |
| --- | --- | ---: | ---: | --- | --- | --- |

## Costs

Initial observations from the historical reference, pending fixed-fixture timing and verdicts.

| Cost | Stage | Seconds | Count | Verdict | Owner | Check | State |
| --- | --- | ---: | ---: | --- | --- | --- | --- |
| C1 | Serial unittest suite | 416.951 | 1031 discovered | Pending dependency/timing trace | CI-1 | exact ID census | named |
| C2 | Other documentation job work | about 32 | 1 job | Pending trace | CI-1 | required checks unchanged | named |
| C3 | Dependent consumer job | 61 | 1 job | Pending trace | CI-1 | actual consumer input contract | named |

### Attempts

| Cost | Attempt | Route and model | Branch | Result | Kept | Learned |
| --- | --- | --- | --- | --- | --- | --- |

## Follow-ups

| Cost | Evidence | Route | Where | Disposition at close |
| --- | --- | --- | --- | --- |
| Duplicate Dev agent-test runner | [DD-8](https://github.com/banodoco/astrid-dev/blob/4d9a9781e595c21fc56c5b54db427986c0756b85/plans/114-dev-declares-its-structure-once/tasks.md) | Owned | Plan 114 | Pending coordination |
| Dev pin/CLI overlap | [WF-4](https://github.com/banodoco/astrid-dev/blob/4d9a9781e595c21fc56c5b54db427986c0756b85/plans/117-workflow-cli/tasks.md) | Owned | Plan 117 | Pending coordination |
