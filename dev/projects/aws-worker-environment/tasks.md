# Tasks — AWS worker environment

[Plan](plan.md) · [Inputs](inputs.md) · [External prerequisites](../../releases/managed-workers/briefs/fleet-operations.md#projects-and-joins)

**Task ids:** AW-1, AW-2, AW-3, AW-4, R.

**Critical path:** AW-1 → AW-2 and AW-3 in parallel → AW-4 → R. No live account is required for these checks.

**Test inventory:** Existing tests/test_hosts.py. New tests/aws/test_plan.py, tests/aws/test_image.py, tests/aws/test_driver.py and tests/aws/test_cleanup.py. The independent consumer driver test is tests/fleet/test_provider_trial.py.

The named new files are proposed focused checks. Confirm paths at dispatch. Include the relevant tests in each scope. Use disposable fixtures. Preserve existing assertions and capture the revisions, command, expected refusal and observed result. Amend before changing a pinned contract.

| Task / outcome | Route | Depends on | Scope | Focused proof | Progress |
| --- | --- | --- | --- | --- | --- |
| AW-1 Describe the deployment | N | — | deploy/aws/plan/ and tests/aws/test_plan.py. Validate the [deployment checklist](../../releases/managed-workers/aws.md) and render a resource and lifetime preview. | Reject an unnamed account, wrong region, missing cleanup owner, insufficient subnet or quota, unbounded lifetime, absent stop authority or shared resource marked for deletion. No AWS calls in offline mode. | [x] [Proof and independent review](https://github.com/banodoco/otto/issues/428#issuecomment-7807735031) |
| AW-2 Build the isolated runtime | N | AW-1 | deploy/aws/image/ and tests/aws/test_image.py. Build a pinned CPU image, role bindings and startup checks. | Install the chosen Astrid profile twice in clean Linux homes. Verify OMP, the separately pinned watcher, patch and proof return, and refusal of mismatched revisions or unassigned access. Repeat with Otto dev. | [ ] |
| AW-3 Implement task operations | X | AW-1 | deploy/aws/driver/ and tests/aws/test_driver.py. Handle duplicate starts, paged reads and delayed state transitions. | Mock RunTask with a lost response and partial failures. Reuse the token with identical inputs. Reject a conflicting retry. Preserve the operation ID, private resource ID, start and stop times through teardown. Verify only the intended task can be stopped without billing access. | [x] [MERGED — PR #494 @ bb3b7111](https://github.com/banodoco/otto/pull/494) |
| AW-4 Provision and remove the stack | X | AW-2, AW-3 | deploy/aws/stack/ and tests/aws/test_cleanup.py. Reconcile partial provisioning, independent expiry and concurrent teardown. | Plan, apply twice against a simulator, remove the coordinator and exercise expiry. Preserve foreign infrastructure and retained evidence. Verify no owned running task and itemize remaining resources. | [ ] |
| R Review the AWS boundary | N | AW-4 | Review permission separation, loss scenarios, persistent resources and teardown inventory. | Resolve findings before an actual cloud launch. Link the exact reviewed manifest and provider fixture results. | [ ] |
