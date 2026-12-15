# Tasks — Fleet qualification with Astrid Dev

[Plan](plan.md) · [Inputs](inputs.md) · [External prerequisites](../../releases/managed-workers/briefs/fleet-operations.md#projects-and-joins)

**Task ids:** FQ-0, FQ-1, FQ-2, FQ-3, FQ-4, R, FQ-5.

**Critical path:** FQ-0 → FQ-1 → FQ-2 → FQ-3 → R → FQ-5, with FQ-4 joining at R. Keep M3 outside the local pilot.

**Test inventory:** Existing tests/test_dispatch_join.py and tests/test_hosts.py. New tests/fleet/test_astrid_start.py, test_two_workers.py, test_scale.py and test_provider_trial.py under tests/fleet/. External env/dev/test_omp_issue_hook.sh, scripts/test_dev_transitions.py and issue-channel tests/omp-e2e/run.sh.

The named new files are proposed focused checks. Confirm paths at dispatch. Include the relevant tests in each scope. Use disposable fixtures. Preserve existing assertions and capture the revisions, command, expected refusal and observed result. Amend before changing a pinned contract.

| Task / outcome | Route | Depends on | Scope | Focused proof | Progress |
| --- | --- | --- | --- | --- | --- |
| FQ-0 Verify lane readiness | N | — | Read-only lead preflight on an isolated Otto copy. Check dev/otto.toml, scripts/dispatcher_guard.py, scripts/lane_checkpoint.py and scripts/check_review_limits.py or their approved replacements. | Resolve all seven projects. Record roles, actual board and cursor mapping, model and capacity settings, review limits and custody. Prove a safe preview and wrong-lane refusal. Hold automated grants on missing support. | [ ] |
| FQ-1 Prepare the consumer fixture | N | FQ-0 | New tests/fleet/test_astrid_start.py, generated fixture and separate Astrid env/dev/omp-issue.sh proposal with its shell test. | Twice install into fresh homes, test interrupted setup, wrong revision, missing access, rollback and unchanged default profile. Capture the initial failing join. Repeat against WS-2 for M0. | [ ] |
| FQ-2 Complete the handover | X | FQ-1 | New tests/fleet/test_two_workers.py. Join startup, GitHub reads, log backup and recovery at one candidate. Order kill, acknowledgement and replacement explicitly. | Reproduce M1 with real OMP and Astrid plan claim. Test untrusted event, child capture, A lost after receipt, B undisturbed, A replacement and one authoritative completion. | [ ] |
| FQ-3 Prove reuse and simulated scale | X | FQ-2 | New tests/fleet/test_scale.py and Otto dev fixture. Race duplicate admission, restart and simultaneous drain. | Demonstrate M2 with no Astrid checkout in the second run. Report synced and distinct requests, p95 wake time, cost per accepted task, denials, unsettled liability and leaks. | [ ] |
| FQ-4 Rehearse AWS from the consumer | X | FQ-2 | Only the black-box AWS rehearsal in tests/fleet/test_provider_trial.py. Consume the AWS project’s reviewed driver and retirement decisions. | Offline preview without credentials or spend. Simulate a lost create acknowledgement and slow teardown. Prove cost cutoffs and cleanup before selecting the account. | [ ] |
| R Assess the joined candidate | N | FQ-3, FQ-4 | Review the exact candidate, rollback, provider preview, consumer patch and independent recovery evidence. | Close findings or hold. Record pilot qualification separately from authority to use a cloud account. | [ ] |
| FQ-5 Qualify AWS | N | R | Only the approved trial and evidence. Return code changes for review. | On separately authorized M3 run two bounded workers, interrupt one, restore main and child logs from S3 on a fresh machine, prove recovery and show provider readback after teardown. Link consumer disposition. No automatic expansion. | [ ] |
