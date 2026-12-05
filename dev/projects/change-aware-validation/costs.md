# Costs — Fast, change-aware workspace checks

**Standing task:** CI-6

This supporting measurement record preserves the original speed-plan method without installing a Dev-specific template in Otto. It records measured costs and rounds, not task progress. Authority lives in [plan.md](plan.md) and [inputs.md](inputs.md).

## Budget

Proposed, pending owner agreement: <=45 seconds for the fixed ordinary planning-only PR from first required job start to final required result; <=90 seconds for a representative affected-code PR. Measure cold and warm runs separately, plus queue time and total runner minutes. Full-suite fallback must remain correct and available; do not weaken proof to reach the target. No accepted budget or measured floor yet.

## Meter

Fixed ordinary planning-only PR: [exact fixture bytes, base and expected tree](evidence/ci-1-fixture.json). GO base `fd67bac8e11bbd86c956c76037a4fd33067edbc5`; expected scratch candidate tree `273a0bc3b4a1b33d08972551dfed52ac51c83152`. Three added planning pack files only; no product/shared guidance/pipeline/CI/Python change. App consumer is applicable because producer exports every project. Fixture validity and timing not run: future authorized proof must verify exact commit/tree, same fixture contents, base/head/merge identity, workflow, runner type, pinned Otto and App, run IDs and cache conditions. Separate implementation and full-regression controls. Distinguish queue from execution and critical-path stages from parallel runner totals.

[CI-1 measurement and group map](evidence/ci-1-measurement.md) records exact source, receipt, per-ID inventories and historical workflow steps. **Measured baseline (manager, clean base not fixture):** pinned Otto `2c444949cf8a691431345c2199ca7df08ca8b65c`, setup exit 0; workspace check exit 0; serial unittest census exit 1, 1,070 IDs (1,057 pass, 11 skips, 2 failures, 0 errors), wall 2,203.123 s, summed per-test 2,071.972802 s, unallocated 131.150198 s. Failures are retained; path-alias diagnosis is inference. No new census.

Historical reference only: [PR #2592 run 46787002502](https://github.com/banodoco/astrid-dev/actions/runs/46787002502) ran 1,031 tests (11 existing skips), suite 416.951 seconds; documentation 449 seconds, dependent App consumer 61 seconds, 512 seconds from initial job start to final completion, 510 runner seconds. Earlier [run 46785631569](https://github.com/banodoco/astrid-dev/actions/runs/46785631569) had 1,029 tests in 439.082 seconds. These were not the fixed fixture. Do not compare directly to local base census as a performance regression.

## Floor

No irreducible floor measured. Source traces identify repeated real-tree copy, Git setup, full-tree snapshots and parser invocation, not separately timed removable components. Action-time/floor and action-time/accepted-budget ratios not yet meaningful; do not invent them.

| Cost | Measured inherent minimum | Avoidable cost | Removal | Owner |
| --- | ---: | ---: | --- | --- |
| Required structural/authority proof | Unmeasured | Unmeasured | Reuse existing checks; preserve complete cheap validation, profile before narrowing | CI-1 / CI-6 |
| Unit/live-tree suite | Unmeasured | Unmeasured | Exact census/shard parity, then reviewed impact selection and fixture boundary | CI-2 / CI-3 / CI-5 |
| App consumer proof | Unmeasured | Unmeasured | Parallelize; omit only on verified semantic non-impact; exact dependency setup identity | CI-2 / CI-4 |

## Rounds

No fixed-fixture rounds recorded. Record actual measurements only. The manager's full serial baseline is measured on its base, not a fixture round. Further timing requires GO.

| Round | Code | Warm | Cold | Trace | Stages named | Kept |
| --- | --- | ---: | ---: | --- | --- | --- |

## Costs

| Cost | Stage | Seconds | Count | Verdict | Owner | Check | State |
| --- | --- | ---: | ---: | --- | --- | --- | --- | --- |
| C1 | Historical serial unittest suite | 416.951 | 1031 discovered | historical OK (11 skipped) | CI-1 | exact run #2592 | historical |
| C2 | Other historical documentation job work | about 32 | 1 job | historical 449 s total; rounded steps | CI-1 | actual job receipt | historical |
| C3 | Historical dependent consumer job | 61 | 1 job | actual App parser passed; npm install 41 s even cache hit | CI-1 | candidate feed input | historical |
| C4 | Fixed-source serial census wall | 2203.123 | 1070 IDs | exit 1; two fail, 11 skip | CI-1 | manager receipt, exact IDs and log | measured base |
| C5 | Fixed-source per-ID summed time | 2071.972802 | 1070 IDs | exact duration reconciliation; not wall | CI-1 | inventory files | measured base |
| C6 | Dev transitions | 1549.296875 | 33 IDs | pass; real-tree scratch copies and repeated guards/snapshots | CI-2 / CI-6 | exact-ID receipt; preserve assertions | measured subset of C5 |
| C7 | Checks | 352.972675 | 44 IDs | pass; golden oracle test 299.781028 s | CI-2 / CI-6 | diagnostics and full-check parity | measured subset of C5 |
| C8 | Views + relocated paths | 108.606659 | 79 IDs | pass; live tree and configured root/derived-output conformance | CI-2 / CI-6 | preserve live witness | measured subset of C5 |
| C9 | Wall minus per-ID sum | 131.150198 | unallocated | no per-stage attribution | CI-6 | later authorized trace | measured residual |

C6–C8 are included in C5; never sum them again. C9 is not demonstrated waste. C6+C7 alone are 91.81% of C5. Source evidence points to reuse opportunities but not savings. Group workspace-wide alone is 2,024.362478 s on base; no safe 45-second claim. If historical independent jobs were concurrent with unchanged elapsed times, theoretical critical path ~449 s vs 512 s; this is an inference, not a kept attempt.

### Attempts

| Cost | Attempt | Route and model | Branch | Result | Kept | Learned |
| --- | --- | --- | --- | --- | --- | --- |
| C4–C9 | Analyze supplied serial census and exact source; no new run | CI-1 / GO route X | task/change-aware-validation/CI-1 | 1070 ID/result/time matches; exit 1 retained | Evidence only | Focus full-copy transition/check cost before sub-second units; fixture and floor remain unmeasured |

## Follow-ups

| Cost | Evidence | Route | Where | Disposition at close |
| --- | --- | --- | --- | --- |
| Duplicate Dev agent-test runner | [AD-1 corrected requirements](https://github.com/banodoco/otto/issues/56#issuecomment-7363000026); former [DD-8](https://github.com/banodoco/astrid-dev/blob/4d9a9781e595c21fc56c5b54db427986c0756b85/plans/114-dev-declares-its-structure-once/tasks.md) | Owned | CI-4 / AD-5 | Plan114 cancelled; preserve stricter Otto guarantees, no DD-8 waiting condition |
| Dev pin/CLI overlap | [AD-1 corrected requirements](https://github.com/banodoco/otto/issues/56#issuecomment-7363000026); former [WF-4](https://github.com/banodoco/astrid-dev/blob/4d9a9781e595c21fc56c5b54db427986c0756b85/plans/117-workflow-cli/tasks.md) | Owned | CI-4 | Plan117 landed; wait RS1 and actual immutable M1, coordinate exact functions and approved landing window |
| Fixture correctness / cold-warm / floor | [CI-1 measurement](evidence/ci-1-measurement.md) | Later authorized proof | CI-2 / CI-5 / CI-6 | not measured or proved; use exact fixed fixture tree |
| Serial failures and skips | [Manager census](https://github.com/banodoco/otto/issues/58#issuecomment-7369726629) | Owner/manager disposition | Dev | preserve exact 2 failures, 11 skips; no fix under CI-1 |

## CI-6 read-only trace — 2026-12-05

These are existing hosted runs inspected under the CI-6 read-only GO. They are scratch CI-5 receipt runs and a recent main run, not the fixed planning-only fixture in `evidence/ci-1-fixture.json`; they do not count as fixed-fixture rounds or establish the proposed budget.

| Run | Candidate / route | Workflow elapsed | Longest required job | Other relevant job times |
| --- | --- | ---: | --- | --- |
| [47568775747](https://github.com/banodoco/astrid-dev/actions/runs/47568775747) | `fe37346c8bc4b85800ac8e23198bd8b88ead7dfa`, affected probe | 14m23s (21:01:32–21:15:55Z) | documentation-tests (2), 14m01s | other shards: 0 3m36s, 1 7m48s, 3 4m10s, 4 6m47s, 5 4m17s; workspace validation 29s; consumer contract 1m31s; aggregate 17s |
| [47571019650](https://github.com/banodoco/astrid-dev/actions/runs/47571019650) | `2a2d81f93151d42583adb8b738535c6fee191fbf`, full control | 9m29s (21:24:41–21:34:10Z) | documentation-tests (2), 9m10s | other shards: 0 3m03s, 1 7m45s, 3 5m37s, 4 5m17s, 5 5m19s; workspace validation 35s; consumer contract 1m03s; aggregate 15s |
| [47573546126](https://github.com/banodoco/astrid-dev/actions/runs/47573546126) | `c6ce8d9e5b44b8d77b0a3bb1118684f52d89c2a7`, recent main push | 11m56s (21:51:33–22:03:29Z) | documentation-tests (2), 11m21s | other shards: 0 8m08s, 1 8m22s, 3 3m03s, 4 5m57s, 5 6m41s; workspace validation 18s; consumer contract 1m24s; aggregate 11s; generated refresh/publish each 16s |

Durations are GitHub job start-to-completion elapsed time rounded to the nearest second; parallel jobs overlap. The slowest in-scope cost is the documentation-test shard critical path, especially shard 2 (9m10s–14m01s across these runs). Its duration varies materially across candidates, so these observations do not establish a stable speedup or a budget pass.

**Proposed fix (not authorized or implemented):** rebalance the six documentation shards using the exact current per-test duration inventory, then keep the same discovered-ID union, verdicts, failure propagation and complete-receipt checks. Compare at least two fixed-fixture runs with cold/warm state and queue time separated. Any workflow edit or hosted rerun waits until CI-5 is merged and a separate RESERVE/GO authorizes the change.
