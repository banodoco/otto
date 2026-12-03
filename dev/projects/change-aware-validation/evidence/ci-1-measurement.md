# CI-1 — Measure and classify (fixed source census)

**Task:** CI-1, author otto-validation-manager-CI-1. **Authority:** [GO #7370148182](https://github.com/banodoco/otto/issues/58#issuecomment-7370148182), [manager census #7369726629](https://github.com/banodoco/otto/issues/58#issuecomment-7369726629), [reservation #7371608369](https://github.com/banodoco/otto/issues/58#issuecomment-7371608369). Read-only producer/source work; no Astrid command or new proof run by this author.

## 1. Exact measured baseline (manager, not hosted PR)

- Tested clean Astrid Dev commit `fd67bac8e11bbd86c956c76037a4fd33067edbc5`; Otto installed from `2c444949cf8a691431345c2199ca7df08ca8b65c` (v0.3.0). Setup exit **0**, `python3 scripts/astrid_dev.py check` exit **0**, `python3 -m unittest discover -s scripts -p 'test_*.py' -v` with manager's timing instrumentation exit **1**. The later Astrid main eae1a387 is explicitly not the tested tree. AD-1's ca595a3 static snapshot is also distinct.
- Manager-supplied duration JSONL SHA-256 `0ba2b11d8e05229b528defdbb60bd46a1475d2b7803a2912c59bd88e32b9870f`; verbose log SHA-256 `51cb0015de22e3ca09cec058199c76c6290b207aa338be3aede623176d934739`. Original attachments stay with manager; no machine-local paths or raw traceback copied. Local read-only reconciliation exited **0**: 1,070 distinct exact unittest IDs, 1,070 matching log verdicts (including multiline descriptions and intervening diagnostics), no missing or duplicate ID, 58 test modules, 1,057 passed, 11 skipped, **2 failed**, 0 errors. Wall **2,203.123 s**; exact sum **2,071.972802 s**; **131.150198 s** outside recorded per-test durations. Discovery, class/module setup and teardown and timing overhead are not apportioned; do not assume all residual is avoidable.
- Every supplied row is retained in [inventory 01](ci-1-inventory-01.json), [02](ci-1-inventory-02.json), [03](ci-1-inventory-03.json), [04](ci-1-inventory-04.json). Each row is ID, verdict, seconds, definition locator, coverage labels, conservative group, same-file helpers, literal inputs, static signals; module-level pinned source blob and imports preserve transitive entry points. Readback comparison of all 1,070 inventory IDs/results/durations to the duration attachment matched exactly. Top-level source inspection: 101 Python files (43 production, 58 test); all discovered modules represented. The separately declared 51 case files and five workflows are not additional unittest executions.
- Coverage is a **static candidate classification**, not an execution trace. Same-file method/setup/teardown/inheritance and bounded lexical helper traversal identify direct cues and literals; import/config/fixture and shared-reader closures require the conservative group rules below. A literal may be a negative fixture or mock, not a live path. No assertion, duplicate, skip or failure was dropped. Implementation-only-candidate means no broad input was identified by this pass, not proved independence. No group label authorizes exclusion; unresolved transitive/dynamic dependency forces full. Some inherited setup (e.g. class-level fixtures), generated views, mocked calls and inline subprocess programs depend on sources not apparent in method name.

### Failures and skips (measured)

| Exact ID | Seconds | Verdict / observed assertion |
| --- | ---: | --- |
| test_release_issues.IssuesTests.test_cli_admits_declared_release_zero | 0.003387 | FAIL; expected mock call root spelling differs from actual resolved path prefix, [source L417–430](https://github.com/banodoco/astrid-dev/blob/fd67bac8e11bbd86c956c76037a4fd33067edbc5/scripts/test_release_issues.py#L417-L430). |
| test_release_issues.IssuesTests.test_write_replaces_file_atomically | 0.043171 | FAIL; replace destination Path equality differs by the same prefix, [source L384–401](https://github.com/banodoco/astrid-dev/blob/fd67bac8e11bbd86c956c76037a4fd33067edbc5/scripts/test_release_issues.py#L384-L401). |

Inference only: macOS temporary directory aliases may name the same filesystem location while lexical Path equality differs; the manager reports resolving both, but these assertions still failed. Preserve the observed failures, do not normalize them into a pass, do not repair in CI-1. The log shows 11 skips in test_sweep_check because pytest is not installed; preserve IDs and skip reasons. 85 fixture warnings state Git history is unavailable; these are neither errors nor proof of history-aware behavior. No actor/judge executed.

### By module (measured exact sum, not a forecast)

| Module | IDs | Pass | Skip | Fail | Seconds |
| --- | ---: | ---: | ---: | ---: | ---: |
| test_dev_transitions | 33 | 33 | 0 | 0 | 1549.296875 |
| test_checks | 44 | 44 | 0 | 0 | 352.972675 |
| test_views | 77 | 77 | 0 | 0 | 74.123135 |
| test_renamed_paths | 2 | 2 | 0 | 0 | 34.483524 |
| test_run_prepare | 59 | 59 | 0 | 0 | 19.078565 |
| test_run_check_start | 18 | 18 | 0 | 0 | 7.717281 |
| test_agent_tests | 34 | 34 | 0 | 0 | 6.128769 |
| test_golden | 5 | 5 | 0 | 0 | 4.955074 |
| test_release_branches | 18 | 18 | 0 | 0 | 2.224497 |
| test_skill_builder | 88 | 88 | 0 | 0 | 2.030264 |
| test_release_record | 20 | 20 | 0 | 0 | 2.012030 |
| test_otto_delivery_pipelines | 9 | 9 | 0 | 0 | 1.778879 |
| test_check_docs | 48 | 48 | 0 | 0 | 1.656280 |
| test_pack_shape | 20 | 20 | 0 | 0 | 1.541099 |
| test_export_public_vision | 31 | 31 | 0 | 0 | 1.495207 |
| test_release_issues | 17 | 15 | 0 | 2 | 1.493505 |
| test_otto_workspace | 4 | 4 | 0 | 0 | 0.946553 |
| test_check_gap_boundaries | 15 | 15 | 0 | 0 | 0.772067 |
| test_workspace | 21 | 21 | 0 | 0 | 0.647992 |
| test_check_completion | 30 | 30 | 0 | 0 | 0.631571 |
| test_ledger_history | 7 | 7 | 0 | 0 | 0.614070 |
| test_records | 35 | 35 | 0 | 0 | 0.602085 |
| test_project_delivery | 20 | 20 | 0 | 0 | 0.598330 |
| test_review_intake | 28 | 28 | 0 | 0 | 0.382187 |
| test_check_project_planning | 6 | 6 | 0 | 0 | 0.369508 |
| test_auto_merge_author | 5 | 5 | 0 | 0 | 0.328829 |
| test_project_delivery_parity | 3 | 3 | 0 | 0 | 0.313171 |
| test_agent_documents | 25 | 25 | 0 | 0 | 0.296933 |
| test_release_carry | 15 | 15 | 0 | 0 | 0.292653 |
| test_auto_merge | 33 | 33 | 0 | 0 | 0.289115 |
| test_lane_briefs | 16 | 16 | 0 | 0 | 0.252728 |
| test_project_contract | 6 | 6 | 0 | 0 | 0.252365 |
| test_generated_skill_installer | 28 | 28 | 0 | 0 | 0.226073 |
| test_project_delivery_release15_seam | 6 | 6 | 0 | 0 | 0.196111 |
| test_vision_roadmap | 2 | 2 | 0 | 0 | 0.186241 |
| test_gap_relationships | 7 | 7 | 0 | 0 | 0.133669 |
| test_boards | 7 | 7 | 0 | 0 | 0.102280 |
| test_project_delivery_critique_regressions | 6 | 6 | 0 | 0 | 0.086549 |
| test_project_delivery_source_containment | 5 | 5 | 0 | 0 | 0.067670 |
| test_project_source_ownership | 7 | 7 | 0 | 0 | 0.066163 |
| test_agent_reference_inventory | 4 | 4 | 0 | 0 | 0.065216 |
| test_runtime_fixture_preflight | 3 | 3 | 0 | 0 | 0.065172 |
| test_issue_intake | 23 | 23 | 0 | 0 | 0.049034 |
| test_rule_homes | 7 | 7 | 0 | 0 | 0.034463 |
| test_release_status | 10 | 10 | 0 | 0 | 0.020696 |
| test_claim_project | 34 | 34 | 0 | 0 | 0.016646 |
| test_baseline_diff | 19 | 19 | 0 | 0 | 0.016527 |
| test_board_health | 13 | 13 | 0 | 0 | 0.016332 |
| test_project_query | 6 | 6 | 0 | 0 | 0.014340 |
| test_lifecycle | 27 | 27 | 0 | 0 | 0.009073 |
| test_release_gate | 12 | 12 | 0 | 0 | 0.008763 |
| test_project_delivery_source_directories | 9 | 9 | 0 | 0 | 0.006109 |
| test_vision_subject | 9 | 9 | 0 | 0 | 0.002224 |
| test_project_delivery_root_identity | 4 | 4 | 0 | 0 | 0.002010 |
| test_model_usage | 7 | 7 | 0 | 0 | 0.001437 |
| test_document_structure | 6 | 6 | 0 | 0 | 0.000987 |
| test_relationships | 6 | 6 | 0 | 0 | 0.000902 |
| test_sweep_check | 11 | 0 | 11 | 0 | 0.000299 |
| **Total** | **1070** | **1057** | **11** | **2** | **2071.972802** |

### Classification (non-overlapping label combinations; tags describe coverage, not independence)

| Coverage | IDs | Pass | Skip | Fail | Seconds |
| --- | ---: | ---: | ---: | ---: | ---: |
| live-workspace-sensitive;offline-integration;behavioral-transition | 34 | 34 | 0 | 0 | 1549.949938 |
| live-workspace-sensitive;offline-integration | 83 | 81 | 0 | 2 | 465.660054 |
| offline-integration;behavioral-transition | 70 | 70 | 0 | 0 | 26.139463 |
| offline-integration | 289 | 278 | 11 | 0 | 13.039016 |
| implementation-only-candidate | 487 | 487 | 0 | 0 | 9.190709 |
| live-workspace-sensitive;behavioral-infrastructure | 6 | 6 | 0 | 0 | 5.746238 |
| live-workspace-sensitive | 43 | 43 | 0 | 0 | 1.853291 |
| offline-integration;behavioral-infrastructure | 3 | 3 | 0 | 0 | 0.349382 |
| implementation-only-candidate;behavioral-infrastructure | 25 | 25 | 0 | 0 | 0.033149 |
| offline-integration;contribution-policy | 24 | 24 | 0 | 0 | 0.008242 |
| implementation-only-candidate;behavioral-transition | 4 | 4 | 0 | 0 | 0.001732 |
| live-workspace-sensitive;behavioral-transition | 2 | 2 | 0 | 0 | 0.001588 |

### Most expensive measured IDs

| Test ID | Seconds |
| --- | ---: |
| test_checks.RegisteredRuleTests.test_all_golden_fixture_errors_are_discoverable_and_unchanged | 299.781028 |
| test_dev_transitions.DevWorkflowTransitionsTests.test_review_start_requires_fresh_sessions_across_rows_and_rounds | 143.615647 |
| test_dev_transitions.DevWorkflowTransitionsTests.test_round_trip_and_required_refusals | 115.178906 |
| test_dev_transitions.DevWorkflowTransitionsTests.test_submit_declared_body_fields_and_retries | 112.733681 |
| test_dev_transitions.DevWorkflowTransitionsTests.test_completion_reconciles_all_linked_hold_findings | 99.635961 |
| test_dev_transitions.DevWorkflowTransitionsTests.test_completion_requires_later_task_merge_and_exact_reviewed_source | 99.502008 |
| test_dev_transitions.DevWorkflowTransitionsTests.test_completion_requires_closed_finding_merge_after_hold | 91.836880 |
| test_dev_transitions.DevWorkflowTransitionsTests.test_review_and_declined_dependency_dispositions | 90.750368 |
| test_dev_transitions.DevWorkflowTransitionsTests.test_hold_creates_cards_and_closes_only_after_blocking_fix | 87.206512 |
| test_dev_transitions.DevWorkflowTransitionsTests.test_external_otto_release_dependency_uses_recorded_source | 81.593379 |
| test_dev_transitions.DevWorkflowTransitionsTests.test_completion_reconciles_started_accept_round | 72.385131 |
| test_dev_transitions.DevWorkflowTransitionsTests.test_actions_closure_requires_focused_command_result | 72.380827 |

Transitions (33 IDs, 1,549.296875 s) plus checks (44 IDs, 352.972675 s) are **91.81%** of summed per-test time. Add views (77, 74.123135 s) and relocated paths (2, 34.483524 s): **97.05%**. The 24 DevWorkflowTransitionsTests alone account for 1,549.168570 s; do not optimize the hundreds of sub-second tests first. The expensive 299.781028 s golden discovery test is a single unittest ID with subtests, not multiple separately observed IDs.

## 2. Source trace: repeated work versus inherent proof

**Source observations, not measured substage times.** All source links in this section point to the fixed Dev or installed Otto revision.

| Hotspot | Source-level causal path | Safe interpretation and proposed next proof |
| --- | --- | --- |
| Dev workflow transitions | [scripts/test_dev_transitions.py L477-L524](https://github.com/banodoco/astrid-dev/blob/fd67bac8e11bbd86c956c76037a4fd33067edbc5/scripts/test_dev_transitions.py#L477-L524): per-test scratch copy from golden, fake local gh and JSON board, fresh Git index/commit and workspace load. [scripts/golden.py L19-L23](https://github.com/banodoco/astrid-dev/blob/fd67bac8e11bbd86c956c76037a4fd33067edbc5/scripts/golden.py#L19-L23) copies working tree except .git/.otto/.generated/caches/fixtures and preserves symlinks. [scripts/test_dev_transitions.py L543-L605](https://github.com/banodoco/astrid-dev/blob/fd67bac8e11bbd86c956c76037a4fd33067edbc5/scripts/test_dev_transitions.py#L543-L605): snapshot recursively hashes all regular non-symlink source files plus fake board; accepted transitions snapshot before/dry/real/retry and test no-op; refused transitions snapshot and exercise dry and actual refusal. [scripts/test_dev_transitions.py L607-L637](https://github.com/banodoco/astrid-dev/blob/fd67bac8e11bbd86c956c76037a4fd33067edbc5/scripts/test_dev_transitions.py#L607-L637) calls full check in scratch and scaffolds from existing records. [otto/transitions.py L195-L283](https://github.com/banodoco/otto/blob/2c444949cf8a691431345c2199ca7df08ca8b65c/otto/transitions.py#L195-L283) repeats guard/effect preflight on each invocation, with declared registry and CLI arguments resolved per invoke. [scripts/otto_dev.py L370-L447](https://github.com/banodoco/astrid-dev/blob/fd67bac8e11bbd86c956c76037a4fd33067edbc5/scripts/otto_dev.py#L370-L447) rereads project records/rows; L478–580 readiness; L726–785 builds context; L1085–1180 board calls are mocked here. | 24 copies and scratch histories, many full-tree hashes and repeated reader invocations by design; no measured division between copy, Git, hash, guards or parsing. Keep isolation, dry-run/no-op, no-write refusal and actual source witnesses. CI-2 can isolate independent test processes; narrower fixtures or memoization only after explicit read-set/provenance and before/after receipts. Never replace a negative assertion with a stub. |
| Golden oracle / check registry | [scripts/test_checks.py L161-L185](https://github.com/banodoco/astrid-dev/blob/fd67bac8e11bbd86c956c76037a4fd33067edbc5/scripts/test_checks.py#L161-L185) repeats fresh scratch copy per overlay, runs golden._errors (full check), another check and list for each; compares diagnostics and IDs. [scripts/golden.py L26-L75](https://github.com/banodoco/astrid-dev/blob/fd67bac8e11bbd86c956c76037a4fd33067edbc5/scripts/golden.py#L26-L75) calls check on live tree and each overlay (one copy reused with restoration). [scripts/test_golden.py L18-L29](https://github.com/banodoco/astrid-dev/blob/fd67bac8e11bbd86c956c76037a4fd33067edbc5/scripts/test_golden.py#L18-L29) collects in setUpClass, so the expensive shared sweep can sit outside per-ID timings. [scripts/test_checks.py L187-L228](https://github.com/banodoco/astrid-dev/blob/fd67bac8e11bbd86c956c76037a4fd33067edbc5/scripts/test_checks.py#L187-L228) creates separate Git fixture and runs PR check twice against changed project/gap/inputs; do not skip second negative. | These are cross-record integration fixtures, not cheap parser-only tests. Candidate reuse of immutable checkout snapshot and per-snapshot parse results, or minimal fixtures plus retained live equivalence; record exact diagnostics/IDs before and after. No proof of removable 299.781 s. |
| Repeated readers / registry | [scripts/checks.py L25-L87](https://github.com/banodoco/astrid-dev/blob/fd67bac8e11bbd86c956c76037a4fd33067edbc5/scripts/checks.py#L25-L87) reads every plan and priority; _catalog_ready calls _catalog again, used by gated rules at L723–750. Other rules independently read plan status, tasks and inputs (L152–258), release/lane/strategy (L314–403), gaps/plans (L417–473), subjects and public vision (L474–518, L608–617). [scripts/records.py L627-L659](https://github.com/banodoco/astrid-dev/blob/fd67bac8e11bbd86c956c76037a4fd33067edbc5/scripts/records.py#L627-L659) builds project rows; [scripts/otto_dev.py L77-L278](https://github.com/banodoco/astrid-dev/blob/fd67bac8e11bbd86c956c76037a4fd33067edbc5/scripts/otto_dev.py#L77-L278) separately collects declared delivery graph; L296–343 registers actual record contracts and adapter checks without replacing generic rules. [otto/checks.py L447-L479](https://github.com/banodoco/otto/blob/2c444949cf8a691431345c2199ca7df08ca8b65c/otto/checks.py#L447-L479) iterates always and PR checks; [scripts/astrid_dev.py L288-L294](https://github.com/banodoco/astrid-dev/blob/fd67bac8e11bbd86c956c76037a4fd33067edbc5/scripts/astrid_dev.py#L288-L294) runs registry ordered. Generic link/anchor scans also traverse Markdown ([otto/checks.py L97-L190](https://github.com/banodoco/otto/blob/2c444949cf8a691431345c2199ca7df08ca8b65c/otto/checks.py#L97-L190)); body input from event/body file at L191–195. | Source shows repeated opens/parses across predicates and workflow invocations, but no CPU/profile proof of actual attribution or measured irreducible floor. Consider immutable per-root/per-tree/per-context parse reuse; invalidate on scratch mutations/overlay restore/Git state; retain rule-level errors, order and full contract. Profile only with later GO. |
| Views / relocation | [scripts/test_views.py L17-L28](https://github.com/banodoco/astrid-dev/blob/fd67bac8e11bbd86c956c76037a4fd33067edbc5/scripts/test_views.py#L17-L28) copies sources excluding disposable/cache/git and preserves authored symlinks; real-repo tests compare refresh behavior and Git base changes. [scripts/views.py L33-L91](https://github.com/banodoco/astrid-dev/blob/fd67bac8e11bbd86c956c76037a4fd33067edbc5/scripts/views.py#L33-L91) renders from exporter and catalog; L114–161 strategy render; L232–277 tracked block discovery; L310–355 generated views. [scripts/test_renamed_paths.py](https://github.com/banodoco/astrid-dev/blob/fd67bac8e11bbd86c956c76037a4fd33067edbc5/scripts/test_renamed_paths.py) copies tracked Git paths, moves declared roots and live Markdown links, sets scratch Git history and invokes sync, skill build, both checks and export/relationship proof; rejects deliberately broken link. | Keep source/target/dependency graph, declaration relocation and symlink semantics; isolate costly real-tree conformance, not just filenames. Generated cache not a source; views and sync are separate from a read-only check. |

Suggested CI-2: start independent documentation, isolated full-census shards and actual App consumer concurrently, retaining the existing required status and all checks. Balance on measured per-ID durations plus class/module setup and runner startup; don't split shared state without isolation. Single 299.781 s historical-local ID and 24 full-copy transition cases are real skew. Union exact IDs/statuses including skips, forbid missing/extra/duplicate/shard failure/mismatched tree, check source identity for every shard, keep full control. No speed/parallel equivalence claim yet.

## 3. Historical hosted timing, separately identified

[PR #2592 run 46787002502](https://github.com/banodoco/astrid-dev/actions/runs/46787002502), 2 Dec 2026: PR head `716a8893b6c375ba0222050ab70d1131fbce1fa4`, checked merge tree at commit `4e7a7c54be66f615a4efd885be6aaacd03c57ba0` (first parent `98be119b49d96cc3c9ceb01aff597c1194661bfa`, event base `2d5b5f9c191074c0f192eed9f0d86bd2ad4f7cc1`). Otto was `3518cfada9c412b762cca59939adad81da3b2213` (v0.2.0); App checked out `8c594aa2452dcd2b6cb07e1feaf1ab58eac57fde`. These identities and timing are historical, not the GO census. Documentation log: 1,031 tests, 11 skipped, 416.951 s, OK. Different source, host and environment; do not subtract historical from present wall as causal regression.

[Jobs](https://api.github.com/repos/banodoco/astrid-dev/actions/runs/46787002502/jobs) start/end timestamps (whole-second resolution); skipped rows are not work measurements (the skipped publication job's recorded timestamps are inverted by one second, so no elapsed time is assigned); zero-duration rows are rounded, not proof of no work. Job steps can overlap rounded boundaries.

| Job | Stage | Conclusion | Elapsed s |
| --- | --- | --- | ---: |
| documentation (143139447098) | job | success | 449 |
| documentation | Set up job | success | 1 |
| documentation | Run actions/checkout@v4 | success | 4 |
| documentation | Install pinned Otto | success | 5 |
| documentation | Test documentation validators | success | 418 |
| documentation | Check generated agent skill packages | success | 1 |
| documentation | Check the workspace with the pinned Otto | success | 7 |
| documentation | Verify view fixtures after generated-skill build | skipped | n/a |
| documentation | Run repository checks | success | 6 |
| documentation | Validate refreshed generated views | success | 6 |
| documentation | Run repository checks | skipped | n/a |
| documentation | Post Run actions/checkout@v4 | success | 0 |
| documentation | Complete job | success | 0 |
| vision-consumer-contract (143142953471) | job | success | 61 |
| vision-consumer-contract | Set up job | success | 1 |
| vision-consumer-contract | Checkout proposed Astrid Dev content | success | 2 |
| vision-consumer-contract | Checkout the live Astrid App consumer | success | 5 |
| vision-consumer-contract | Run actions/setup-node@v4 | success | 5 |
| vision-consumer-contract | Install pinned Otto | success | 3 |
| vision-consumer-contract | Export exactly the candidate content | success | 0 |
| vision-consumer-contract | Install the App's test dependencies | success | 41 |
| vision-consumer-contract | Require the App parser to accept the candidate feed | success | 1 |
| vision-consumer-contract | Post Run actions/setup-node@v4 | success | 0 |
| vision-consumer-contract | Post Checkout the live Astrid App consumer | success | 0 |
| vision-consumer-contract | Post Checkout proposed Astrid Dev content | success | 1 |
| vision-consumer-contract | Complete job | success | 0 |
| refresh-generated (143142956575) | job | skipped | n/a |
| publish-vision (143143431504) | job | skipped | n/a |

Documentation 449 s (01:24:56Z–01:32:25Z), consumer 61 s (01:32:27Z–01:33:28Z), dependency gap 2 s; first start to final completion **512 s**; two executed jobs total 510 runner seconds, 8.5 runner minutes. Run created 01:24:53Z, first job started 3 s later; this is not a measured general queue estimate. Historic skills + pinned workspace check + PR checks + refresh validation are approximately 20 s (rounded step timestamps). The current workflow [.github/workflows/docs.yml](https://github.com/banodoco/astrid-dev/blob/fd67bac8e11bbd86c956c76037a4fd33067edbc5/.github/workflows/docs.yml) has no path allowlist, full history checkout, pinned setup via [env/otto-setup.sh](https://github.com/banodoco/astrid-dev/blob/fd67bac8e11bbd86c956c76037a4fd33067edbc5/env/otto-setup.sh), serial tests, skill build/check, pinned Otto workspace check on PR, special p73/ view and golden copy repeats, PR base+event check (checked merge HEAD^2 must match event head; use HEAD^1 else event base), sync then check, non-PR check. The actual App consumer needs documentation. Main-only refresh-generated (conditioned on App ID) and publish-vision are separate privileged stages, skipped for this PR; publication needs both documentation and consumer. Do not move them to untrusted PR execution. Do not assume job name equals protected-branch required configuration; preserve observed result names and confirm protection before enforcement.

**Inference, not measured savings:** if these same two jobs had started independently with unchanged work, critical path would be approximately max(449,61)=449 s rather than 512 s (63 s difference including dependency gap), but total runner seconds remain 510. No claim of actual scheduling or fixture time. Cache, copy, parse and startup improvements need independent receipts.

## 4. Actual App consumer input / equivalence

The fixed workflow's consumer uses Ubuntu 24.04, candidate Dev checkout (same PR merge), live App main checkout with persist-credentials false, Node 20.19.0, npm download cache keyed on App package-lock.json, a second pinned Otto installation, `python3 scripts/export_public_vision.py --output "$GITHUB_WORKSPACE/proposed-vision.json"` (default revision is candidate HEAD), `npm ci --legacy-peer-deps`, then `PUBLIC_VISION_FEED_FILE=<candidate JSON> npm run vision:check`. Source [.github/workflows/docs.yml](https://github.com/banodoco/astrid-dev/blob/fd67bac8e11bbd86c956c76037a4fd33067edbc5/.github/workflows/docs.yml); historical job [143142953471](https://github.com/banodoco/astrid-dev/actions/runs/46787002502/job/143142953471). Historical log reports npm cache hit yet install step 41 s (569 packages added in 40 s, 574 audited); export rounded 0 s, parser step 1 s; Vitest 13 passed in 1 file, 861 ms total (transform 106 ms, setup 221 ms, import 34 ms, tests 14 ms, environment 443 ms). This is an actual historical consumer input/acceptance, not a local mock or a current live run.

The exact historical App [package.json](https://github.com/banodoco/astrid-app/blob/8c594aa2452dcd2b6cb07e1feaf1ab58eac57fde/package.json) script invoked Vitest with config/testing/vitest.config.ts and src/pages/Home/publicVisionContent.test.ts. [Consumer test L54–63](https://github.com/banodoco/astrid-app/blob/8c594aa2452dcd2b6cb07e1feaf1ab58eac57fde/src/pages/Home/publicVisionContent.test.ts#L54-L63) reads the environment-specified file, JSON parses it, calls parsePublicVisionContent, checks repository, four pillars/principles and nonempty gaps. Without the env file the real-feed test returns early; running bare fixture tests is insufficient. [Parser L79–166](https://github.com/banodoco/astrid-app/blob/8c594aa2452dcd2b6cb07e1feaf1ab58eac57fde/src/pages/Home/publicVisionContent.ts#L79-L166) validates schemaVersion 1, repository and immutable lower-hex revision, required and optional vision text, pillar/principle/gap/project shapes, statuses/assessments, unique IDs, ordered/primary and supporting refs, source-bound URL prefixes, structured subject consistency and aspiration links. Existing App parser allows extra fields; don't claim it validates the newer roadmap merely because Dev emits it. Historical App pin is not evidence of present App main behavior.

Producer inputs at GO SHA: [scripts/export_public_vision.py L48-L67](https://github.com/banodoco/astrid-dev/blob/fd67bac8e11bbd86c956c76037a4fd33067edbc5/scripts/export_public_vision.py#L48-L67) rewrites links to revision-bound blob/tree URLs and checks target existence/containment, so referenced targets themselves are dependencies; L85–91 reads root README agent prompt; L167–277 reads intro, four declared ordered pillar/principle subjects, **every** declared gap and its relationships/aspirations/sections, **all** project rows (including queued and gapless enablers), primary/supporting refs and priority, and L98–164 builds roadmap from strategy, release briefs and project targets/status. [scripts/records.py L631-L659](https://github.com/banodoco/astrid-dev/blob/fd67bac8e11bbd86c956c76037a4fd33067edbc5/scripts/records.py#L631-L659) reads plan fields and priority (unlisted projects append); identity and paths come from otto.toml and Git. Any added ordinary plan changes projects payload and possibly ordering/roadmap; fixture below **must include App proof**. No Markdown-only shortcut.

For future CI-4/5: only omit App consumer when verified exact base and candidate exports with trusted producer and App parser/test/dependency/Node identities prove semantic equality of every field, array order and relationship, including roadmap and any unknown fields. Verify actual revision and correct pinned URLs before normalization; normalize only the verified source.revision and its exact revision segment in known source-bound URLs (including recognized links embedded in Markdown); do not blanket replace strings or ignore unrecognized fields. Unknown source, target rename/delete, malformed or unresolved export/link, changed App/main identity, producer/runtime/config/pin/workflow or missing parity evidence => consumer proof. Keep full job on periodic/main controls. No equivalence receipt yet. The historical 41 s install plus checkout/startup already threatens 45 s planning budget; not a new measured lower bound.

## 5. Conservative group map (shadow input only)

The following partition assigns all 1,070 IDs once for census/accounting. Group and coverage are intentionally different: a test with a small synthetic fixture may still have declaration or source dependencies. The inventory includes module family separately; select **union of group AND family** when a family input changes, plus workspace-wide whenever any tracked input changes and relevant cross-group consumers. The partition is not a final shard assignment. Both old/new paths and dependent references are inputs, not just filename prefixes.

| Group | IDs | Pass | Skip | Fail | Seconds |
| --- | ---: | ---: | ---: | ---: | ---: |
| workspace-wide | 221 | 219 | 0 | 2 | 2024.362478 |
| transitions | 74 | 74 | 0 | 0 | 26.141195 |
| delivery | 174 | 174 | 0 | 0 | 7.579194 |
| records | 174 | 174 | 0 | 0 | 4.660565 |
| views | 62 | 62 | 0 | 0 | 4.546229 |
| skills | 108 | 108 | 0 | 0 | 1.576989 |
| consumer | 39 | 39 | 0 | 0 | 1.521939 |
| contribution | 128 | 128 | 0 | 0 | 1.072051 |
| case-infrastructure | 28 | 28 | 0 | 0 | 0.382531 |
| guidance | 32 | 32 | 0 | 0 | 0.112805 |
| sweep-runtime | 30 | 19 | 11 | 0 | 0.016826 |

| Group/family | Conservative input closure |
| --- | --- |
| workspace-wide | All tracked source and fixture inputs, including project/release/gap/strategy records, links, Markdown, templates, guidance and pipelines, generated targets and Git state. Keep the whole group for any changed tracked file until a narrower dependency closure is demonstrated. Golden, transition full-copy and relocation tests are not isolated merely because their writes occur in temp directories. |
| transitions | Configured project/release roots and task/brief/board/run-start/owner/authority records; guidance/workstream rule anchors, templates, lifecycle and transition/pipeline declarations; Git heads/ancestry/history, base and PR receipts, fake GH responses. Include records, guidance, delivery and workspace-wide dependencies. |
| delivery | Declared project, release, gap, vision and pipeline relationships, strategy, board/mailbox inputs, release ledger/carry/gate, identity and lifecycle/role declarations, Git tree/provenance and API fixtures. Include records and transitions for cross-record or authority changes. |
| records | All declared record roots (plans, independent gaps, vision, releases), strategy, priority, templates and dependency/link targets; PR base/head/event/body, status/owner/closure/boundary evidence; checked patterns and lifecycle. Include delivery, views and consumer on corresponding output changes. |
| views | Declared view source and destination bytes, README, catalog/priority, strategy, plan/release/gap/vision and agent/workstream indexes, routing and shared blocks, templates, generated policy, source links and changed-target Git evidence. Include skills where derived guidance overlaps; include consumer when projection may change. |
| skills | Authored agent/workstream/role sources, relative links and anchors, referenced docs/templates, skill namespace and installed/generated targets/lock/ownership, filesystem and symlink semantics. Include guidance, views, and case infrastructure when sources or provenance change. |
| consumer | Public-vision producer code, plan records/priority, gap and aspiration refs, vision intro/subjects, root README agent prompt, strategy/releases and linked targets; App exact parser and test dependency identities. Includes all producer/export/vision-related module tests plus actual App job (outside unittest). |
| contribution | Changed-file metadata including both rename sides; project/release/vision/docs policy, owner and contributor association, body labels and event/base/head, claim/review/merge/release guard, issue templates, workflow and API fixtures. Include records/delivery/transitions on authority or lifecycle changes. |
| case-infrastructure | Case files, run sheets, covered/brief sources, downstream after chains, runner and installed guidance provenance, artifact boundary and identities; deterministic parser/status/checkout/prompt tests, separate model-proof selection. Include guidance/skills/views/transition dependencies. |
| guidance | Canonical agent and workstream docs, reference inventory, role homes and rule anchors, route policy, docs, templates, pipelines; source/derived indexes and skills; include case infrastructure and transitions if consumed. |
| sweep-runtime | Runtime/selector/environment fixtures, exact base/candidate test results, dependency availability, external worktree/script inputs. Existing skips are not passes; retain their IDs and reasons; changes to dependencies or runtime force full. |
| full | Unknown path, missing or unverified base, ambiguous/undeclared dependency, changed selector/routing/config/pin/workflow, new/deleted/renamed test or Python/import dependency without proven closure, unsupported link/graph input, missing inventory/receipt: full deterministic proof and applicable consumer, with actor authority separate. |

Declared roots at this SHA, not generic names: [otto.toml](https://github.com/banodoco/astrid-dev/blob/fd67bac8e11bbd86c956c76037a4fd33067edbc5/otto.toml) has agent, .generated/skills, pipelines, templates/project (templates and pack_templates), plans, vision, vision/gaps, releases; goal/gap/project/release/issue kinds and measures/addresses/includes/listed-in relations. Identity and checked patterns, adapter scripts/otto_dev.py, registered checks/views/transitions, link policy and generated targets are shared inputs. Both declared and referenced targets matter: broad Markdown/anchor checks exclude docs/ledger and docs/handoffs according to policy, not all validators. Keep **complete cheap workspace validation** on every PR, current always rules and applicable PR rules (pack shape, planning evidence, completion assessment, gap boundary assessment and generated views). Existing Dev registry [scripts/checks.py L772-L807](https://github.com/banodoco/astrid-dev/blob/fd67bac8e11bbd86c956c76037a4fd33067edbc5/scripts/checks.py#L772-L807) and Otto strict registry [otto/checks.py L308-L479](https://github.com/banodoco/otto/blob/2c444949cf8a691431345c2199ca7df08ca8b65c/otto/checks.py#L308-L479) must agree on relevant authority, never silently bypass adapter checks. Keep pinned setup, skill build/check and sync/check semantics. Candidate scope/config changes cannot decide their own exemptions; verify trusted base policy and compare candidate.

Unknown paths or transitive read-set => full; edits to Python/tests/import graph, configuration/adapter/registry, selector, pin, workflow, dependency/environment or policy affecting routing => full until demonstrably narrow trusted contract and accepted parity. Handle both rename endpoints, deletions, shared link targets and downstream affected records; mixed PR union. Event base/head+actual merge tree/body required even for event-only change, fail closed on missing identity. Do not apply a static filename allowlist. For the planning fixture select full cheap checks, all workspace-wide and records/delivery/transitions/views/consumer/contribution families and relevant referenced guidance/cases; no authoritative exclusion now. Workspace-wide alone contains 221 tests / 2,024.362478 summed seconds: most current measured cost remains. A smaller valid fixture boundary is a real architectural task, not a bookkeeping speed claim. In CI-3 shadow, classify all unknowns as full, in CI-4 initially keep all required work, CI-5 compare exact full/affected receipts on same candidate and inject failures before any enforcement. Re-census integrated actual candidate before enforcement per task card.

### Behavioral proof is not unittest proof

[scripts/agent_tests.py L29-L169](https://github.com/banodoco/astrid-dev/blob/fd67bac8e11bbd86c956c76037a4fd33067edbc5/scripts/agent_tests.py#L29-L169) parses and validates cases, fields, covers, brief and downstream after edges. [scripts/agent_tests.py L330-L356](https://github.com/banodoco/astrid-dev/blob/fd67bac8e11bbd86c956c76037a4fd33067edbc5/scripts/agent_tests.py#L330-L356) prepares clean actor checkout from Git archive, not live model execution. [scripts/agent_tests.py L368-L428](https://github.com/banodoco/astrid-dev/blob/fd67bac8e11bbd86c956c76037a4fd33067edbc5/scripts/agent_tests.py#L368-L428) reads sheets lexically, accepts pass/fail only and checks covers+brief but omits case bytes from freshness; source proof is therefore insufficient. The pinned Otto runner [otto/agent_tests.py L441-L514](https://github.com/banodoco/otto/blob/2c444949cf8a691431345c2199ca7df08ca8b65c/otto/agent_tests.py#L441-L514) has stricter identity/freshness checks including working tree/declared artifacts; preserve its guarantees if wrapper retires. Offline behavioral-transition tests drive state and fake API with assertions; deterministic case infrastructure tests parse/validate, prepare checkout and prompts, report or select evidence; none proves a current actor/judge pass. The actual 51 case files at fixed tree are listed with Git blob IDs in [case inventory](ci-1-case-inventory.json); no per-case timings/results in manager census. Select exact changed case bytes, covers (including anchor and renamed/deleted target), brief, runner, installed guidance provenance and exported/required artifact identities; take downstream closure of after chain. Any unknown freshness or missing linked judge => not proven; explicit not-run/stale/fail remains distinct. Until reviewed precise case map, take conservative all potentially affected cases rather than assume unaffected; selection never automatically runs models. Historical sheet counts below are AD-1's sourced observations, not new actor verdicts.

## 6. AD-1 handoff requirements (binding input, not a new adoption decision)

[AD-1 corrected routing receipt #7363000026](https://github.com/banodoco/otto/issues/56#issuecomment-7363000026) uses ca595a399688a834c97cbd755d135dcea7ced882, separate from this GO SHA. It requires the current executed census instead of stale 100-script/41-case/1,031-test planning figures; this analysis confirms 58 test modules and 51 case files at the fixed tested SHA. It requires cheap complete workspace validation, stable required result identities, exact discovery/shard parity and refusal of missing, failed, duplicate or wrong-tree receipts. CI-4 is sole selector adoption owner; AD-5 joins accepted result. Forced full for unknown, invalid base, routing/config/pin/workflow changes; old/new rename/delete dependency closure and mixed unions; refresh live fixture/dependency map after adopted guidance/templates/record roots change.

AD-1 requires case byte/cover/brief/runner/installed guidance and exported/required artifact identities plus downstream edges; do not auto-execute models or convert stale/not-run/missing judge to pass. Its Plan117 final sheet records 9 pass, 26 fail, 3 not run; separate same-date release-prep sheet records five failures at resolved source refs bc5acaafa8ab93d389ff0f5cd2cc0d1f01c9fbab and 4b5113d57426893e82de9632b0be97134525008c; AD-1 reports changed covered inputs for all five and no separate judge/raw judgment. Preserve both, actor-run authority pending, not baseline pass.

Current pin v0.3.0 installed by commit shape validation, not published-tag enforcement; proposed F-3/AD-2 acceptance will enforce actual immutable tag. CI-4 waits for RS1 and real immutable M1; Plan117 landed and Plan114 cancelled, no phantom DD-8 or unlanded WF successor dependency. Reserve only needed functions in otto.toml, scripts/otto_dev.py, astrid_dev.py/checks.py and docs.yml; preserve Plan119 queued interfaces and DT-5/7/8; no second runner/selector. AD-5 needs exact Dev pin/head, selection declaration, old/full/new executed ID sets, parity/control receipts, App-equivalence basis, claims left; owner-approved D1 window and release/capacity holds rechecked. Do not alter board, tasks, policy or pin here.

## 7. Fixed planning meter and proof limits

[ci-1-fixture.json](ci-1-fixture.json) records exact proposed bytes and PR metadata for adding **only** plans/125-ci-planning-meter/{plan,inputs,tasks}.md on fixed GO base `fd67bac8e11bbd86c956c76037a4fd33067edbc5` (tree `1b0c86d98249f1be036dfbbce6f85cbc6da64508`). The unused ID 125 and extant CA-005 target verified via exact tree and source; headings/fields/table/pending evidence matched statically to [templates/project/plan.md](https://github.com/banodoco/astrid-dev/blob/fd67bac8e11bbd86c956c76037a4fd33067edbc5/templates/project/plan.md), [templates/project/inputs.md](https://github.com/banodoco/astrid-dev/blob/fd67bac8e11bbd86c956c76037a4fd33067edbc5/templates/project/inputs.md), [templates/project/tasks.md](https://github.com/banodoco/astrid-dev/blob/fd67bac8e11bbd86c956c76037a4fd33067edbc5/templates/project/tasks.md), [scripts/pack_shape.py L38-L110](https://github.com/banodoco/astrid-dev/blob/fd67bac8e11bbd86c956c76037a4fd33067edbc5/scripts/pack_shape.py#L38-L110), [scripts/check_project_planning.py L35-L82](https://github.com/banodoco/astrid-dev/blob/fd67bac8e11bbd86c956c76037a4fd33067edbc5/scripts/check_project_planning.py#L35-L82) and [scripts/project_contract.py](https://github.com/banodoco/astrid-dev/blob/fd67bac8e11bbd86c956c76037a4fd33067edbc5/scripts/project_contract.py). No source/priority/catalog/generated/CI/skill/implementation change, no fabricated owner or run. Reconstructed existing root and plans trees from Git object entries, matched both known SHA-1s, then calculated fixture expected candidate tree `273a0bc3b4a1b33d08972551dfed52ac51c83152` from exact file bytes and unchanged parent entries. This is data-only reproducibility, not a candidate commit, PR, proof of validity, exported payload, or executed test. Materialize only with GO in isolated scratch checkout, verify tree and event, compare exact same candidate in full and affected modes, then collect cold/warm timing rounds, separate representative code and full-control rounds. Negative variants are distinct control trees, not the ordinary meter. App required on meter. Never reuse historical timing as a fixture round.

**Claims left:** actual fixture materialization/check/consumer/hosted serial and parallel or selected/full runs on its tree; current-App exact checkout and payload equivalence; dynamic read-set and stage profiling/inherent floor; isolation/parity and group exclusion authority; target budget acceptance and cold/warm measurements; manager's two failed assertions and existing skips remain observed; actual actor/judge evidence/authority pending; integrated-candidate refreshed census before CI-5; manager Otto integration proof. No rerun or repair requested or performed. All work in this change is evidence-only; no PR or integration action by author.
