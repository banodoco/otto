# CI-5 parity evidence

**Candidate:** `task/change-aware-validation/CI-5` at `7ee3c309424c45886aee3961a8a6920803eba942`, tree `ca913755265327641307ee8aeedd5692db17011f`, base `0af3d74c79a30078b78755a1bf816f5303537380`.

The single-letter row labels in the orchestrator's ACCEPT message are not defined in the checked-in CI-5 card. This table uses the card's spelled-out representative cases and records uncovered evidence instead of guessing at those labels.

## Representative matrix

| Card row | Exact evidence | Fault / result |
| --- | --- | --- |
| Ordinary planning pack | `scripts.test_ci_selection.ShadowReceiptTests.test_scratch_pr_pair_matrix`, `pack` case | The affected selection includes `scripts/test_ci5_records.py` and excludes the unrelated spare fixture module. No pack-specific malformed-header/link fault is injected by this case. |
| Progress / owner / status record | Same selector, `progress` case | Conservative `mode=full`; no separate owner/status variants are injected. |
| Role, workstream or shared guidance | Same selector, `guidance` case | Conservative `mode=full`; this is a handbook input, not an independent role/workstream fixture. |
| Case edit, rename or delete | Same selector, `case`, `rename` and `removed-cover` cases | Changed and renamed case inputs select the dependent note module; both rename endpoints are recorded. Removing a covered input falls back to full. |
| Template / pipeline | Same selector, `template` and `pipeline` cases | Each mapped input selects the records module. No malformed-template or pipeline-specific defect is injected. |
| Python or test edit | Same selector, `python` case | Test-code change falls back to full. |
| Export / consumer contract | `scripts.test_ci_selection.ShadowReceiptTests.test_actual_fixture_export_and_consumer_input_binding`; `test_recursive_vision_source_marks_both_views_and_selects_consumers`; hosted `vision-consumer-contract` jobs in both runs | The fixture comparator rejects non-equivalent export input; the recursive vision probe selects consumer and view modules. Both hosted App parser jobs accepted the candidate. The fixture test substitutes dependency and Node-version probes, so only the hosted job is live App-consumer evidence. |
| Mixed PR | `test_scratch_pr_pair_matrix`, `mixed` case | The selected set is the union, including the otherwise unrelated spare module. |
| Unknown input / missing identity / routing policy | `test_scratch_pr_pair_matrix`, `unknown` and `policy` cases; `test_scratch_faults_and_exact_identity`; `test_unmapped_module_and_duplicate_registry_remain_full`; `test_invalid_event_and_new_unmapped_module_keep_full` | Unknown path, invalid/missing event identity, unknown module and duplicate registry metadata fall back to full. A policy edit is covered, but the explicit attack where a candidate-authored selector/policy attempts to exempt itself is not separately demonstrated. The silent omission of a *valid but incomplete dependency edge* is also open; see gaps. |
| Missing, duplicate, failed or skipped ID/result and wrong identity | `scripts.test_ci_selection.ShadowReceiptTests.test_scratch_faults_and_exact_identity` | Injects missing receipt, false `ok`, nonzero exit, wrong tree/commit/run/kind, empty selection, duplicate/missing ID, missing/failed/unexpected-skip verdict, stale base, non-PR event and absent event. The parity helper raises for every injected receipt fault. This is fixture-level refusal evidence, not a fault-injected hosted required aggregate. |
| Selected real defect | `scripts.test_ci_selection.ShadowReceiptTests.test_selected_fixture_detects_real_defect` | A broken note makes the affected selected test and full control both fail on the identical test ID; parity refuses the affected receipt. |

These focused selectors were part of the 21 passing `test_ci_selection.py` tests recorded in READY-PROOF. No new test command or hosted run was started for this evidence note.

## Same-candidate hosted receipts

Both scratch PRs use code candidate `7ee3c309424c45886aee3961a8a6920803eba942` as base. Their merge candidates differ only by their scratch input files.

| Route | Receipt | Result |
| --- | --- | --- |
| Mapped affected probe, [PR #2960 / run 47568775747](https://github.com/banodoco/astrid-dev/actions/runs/47568775747) | `dev-impact-1` artifact 15953197675; six `docs-shard-1-*` artifacts 15953352658, 15954030052, 15953860945, 15952878673, 15953269050, 15952259827 | All required jobs passed. Receipt says `mode=affected`, no fallback reasons, `required_jobs_skipped=[]`; selected 62 modules. The would-skip set relative to full is exactly `scripts/test_baseline_diff.py` and `scripts/test_sweep_check.py`. |
| Unknown-file full control, [PR #2959 / run 47571019650](https://github.com/banodoco/astrid-dev/actions/runs/47571019650) | `dev-impact-1` artifact 15953718434; six `docs-shard-1-*` artifacts 15954571482, 15953778484, 15953967725, 15953703153, 15953573591, 15953758014 | All required jobs passed. Receipt says `mode=full`, with expected fallback `unknown or incomplete test-group mapping: CI5_SCRATCH_FULL_CONTROL.txt`; `required_jobs_skipped=[]`; selected 64 modules. |

For each hosted run the six documentation shard artifacts contain 1,173 unique started IDs and a verdict for every ID: 1,162 pass and 11 existing skips. All six shard jobs passed. The sorted ID-to-verdict manifests are identical across the two runs (SHA-256 `a69a408b29538e11b70e75d8700bcb40f0dd64f2323b226cd2d4aec358c05b4a`). Thus the candidate's shadow gate executed the full census on both routes; the two-module set above is only the affected receipt's computed would-skip set. The consumer proof remains required in both runs, and neither receipt authorizes skipping.

## Evidence limits still open

- **F1, semantic dependency completeness:** no injected valid-but-incomplete dependency declaration currently demonstrates that a silent missing edge is caught. Existing unknown/unmapped-input tests cover invalid or absent mappings, not this case.
- **F2, selector/policy self-exemption:** a changed policy falls back to full, and identity mismatches are injected, but no direct candidate-authored self-exemption attack is recorded here.
- **F3, hosted aggregate fault refusal:** receipt fault injections are exercised through the local parity helper, but no hosted job/aggregate was fault-injected with a missing, stale or failed shard artifact. The two actual hosted runs are green controls only.
- **F4, provenance:** the hosted consumer job proves checkout, export and parser acceptance for its recorded candidate; it does not prove arbitrary actor/judge freshness or sandboxing for agent cases.
- The board's opaque single-letter row sequence needs an explicit key if it is intended to identify rows different from the spelled-out matrix in `dev/projects/change-aware-validation/tasks.md`.

**Disposition:** evidence supports the accepted shadow candidate only. No routing switch, required-check change or merge into Astrid Dev main is claimed. Release 17 hold remains in force.
