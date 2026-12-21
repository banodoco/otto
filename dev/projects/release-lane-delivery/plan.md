# Reusable release and lane delivery

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-project-release-lane-delivery; sources: release, lane and project records. Do not edit. -->
[Strategy](../../strategy.md) · [Complete workspace delivery](../../releases/workspace-delivery.md) (done) → [Workspace delivery](../../releases/workspace-delivery/briefs/workspace-delivery.md) (done)
<!-- block:delivery-links:end -->

**Project:** Reusable release and lane delivery

**Goal:** A new or upgraded Otto workspace can prepare a release, organize existing projects into lanes, execute their tasks through inherited guidance, qualify the result and adopt the completed workflow without an Astrid checkout or a copied policy tree.

**Status:** done

**Owner:** POM; manager slot otto-delivery-manager (launch pending)

**Estimate:** Refine at RD-1; each implementation card must remain at most three engineering days or be split before dispatch.

**Waiting on:** [Lane launch preflight](../../releases/workspace-delivery/briefs/workspace-delivery.md#launch-preflight); RD-1/RS1 contract; accepted foundation interfaces; final adoption joins all four implementations and the exact published package.

## Outcome and scope

Make release-based delivery an explicitly supported Otto workflow. A release supplies the shared outcome, included work, qualification and rulings; a lane coordinates canonical projects; project packs own scope, decisions and task progress. An agent can discover and execute the whole workflow using its pinned Otto and local bindings. Small workspaces and unassigned backlog projects remain valid without a release.

- **Complete delivery contract:** extract the shared release/lane/project/task obligations from Astrid's working records, procedures and regression cases. Map every obligation to its canonical record, responsible role, readiness check, handoff and acceptance case. Distinguish shared guarantees from local paths, branch targets, host/model choices, proof commands and product publication policy.
- **Structure and setup:** provide release and lane templates, configured record relationships, navigation and adoption through the foundation's existing setup/template interfaces. Reuse existing project packs and task cards. Preserve continuing lane identity, historical release membership and unassigned backlog; never require every project to belong to exactly one release globally.
- **Inherited procedures:** supply release preparation, lane setup/orchestration, cross-level startup, integration, qualification, closure and carry-forward. Clarify release lead, lane orchestrator, manager, worker and reviewer responsibilities through the existing role/run contract. A lower-level brief may narrow a governing ruling, never widen it. Combine roles explicitly when a small run warrants it; do not create extra sessions by default.
- **Checks and guarded operations:** reuse Otto's readers, identity, relationship/pipeline checks, registered checks/views, transitions/effects and boards. Validate the selected workflow's membership, active assignment, required run context and completion claims. Use bounded shared checks where conditional rules cannot be declared. Actual user authorization and host capability remain separate from structural validity; do not invent a permission engine or treat a document as permission.
- **Qualification and delivery:** map the release promises and every project's remaining claims to exact integrated evidence, an accountable receiver and a verdict. Reuse project proof; build only missing checks. Support exact candidate/package/source identity, a configured publication/adoption handoff and carry-forward without resetting history or review budgets. As Otto's first consumer, resolve the bounded package-release instructions/version-to-tag check in [issue #47](https://github.com/banodoco/otto/issues/47), coordinated with existing owners.
- **Final import and transfer:** after the four implementations are accepted and the required package is released, rerun the accepted import/setup/adoption path on Otto's existing development workspace. Transfer the existing release master, lane brief and four projects into the completed structure by preserving their identity and linking/adapting their records in place. Complete Gates A/B of the [transfer checklist](transfer-checklist.md) after the implementation/templates land and before applying adoption, then complete Gate C during RD-7; use a clean clone of the existing Otto repository as the default rehearsal venue, with current local work/custody accounted for. Keep their scope, task IDs and actual progress, decisions, holds, evidence, review history, boards, branches and custody. Rehearse on an exact populated snapshot first, apply only the reviewed delta, rerun to prove idempotence, and retire the temporary Astrid bootstrap only after installed inherited behavior is proven. [Adoption contract](adoption.md) defines the evidence and rollback boundary.

Out of scope: a new workflow language, graph engine, general state/authority engine, scheduler or model executor; a second skill resolver, setup system, test runner or PR bot; automatic migration of unrelated workspaces; Astrid product release branches, tuples, hardware or deployment policy. No package tag, external consumer pin, credential/ruleset change or live bot activation is implied by planning. Existing authorization is reused at its actual scope, without repeated approval for routine work.

## Existing work and decision

Otto already supplies the common mechanism. Its original [extraction contract](../../../docs/contract.md#10-module-and-function-map) retained release documents, active-plan membership, release dispatch and release status in Astrid. The current [foundation](../complete-workspace-foundation/plan.md) distributes guidance and proves one project handoff; [validation](../change-aware-validation/plan.md) selects established checks; [contribution](../contribution-automation/plan.md) handles PRs and explicitly leaves release membership local. Those three outcomes do not require a complete release workflow.

The owner accepted the additional bounded project, a properly release-scoped execution lane and the final rerun/import of existing projects on 2 December 2026. [Inputs](inputs.md) records the source audit, independent critiques, accepted outcome and remaining design choices. A folder correction alone would fix this instance but leave future workspaces incomplete; silently expanding foundation would hide a separately testable delivery outcome.

The current [workspace delivery release](../../releases/workspace-delivery.md) is the bootstrap consumer, not proof that this project is implemented. Its generic declarations provide useful immediate membership checks; RD-2/RD-4 replace the temporary composition with the accepted packaged workflow.

### Observed operational-state witness

[Operational state reflects reality](../../gaps/operational-state-reflects-reality.md) and [issue #111](https://github.com/banodoco/otto/issues/111) record a concrete failure from the bootstrap consumer on 4 December 2026: all five governed project records said queued and unlaunched while manager boards showed real activity, so the generated Now view reported no active projects. RD-4 already addresses actual Run start bindings; RD-6/RD-7 already address populated rehearsal and state preservation. Ask the orchestrator to assess this witness within the accepted adoption scope, using verified current custody, authority, progress and records, and to route any additional common-code defect or scope decision to its owner. Do not silently widen RD-6/RD-7, alter active reservations, or treat this link as a new gate. A truthful post-adoption view is evidence of the existing transfer outcome; a new dashboard alone cannot repair stale authored state.

## Sequence and readiness

RD-1 runs alongside foundation F-1 and supplies requirements before F-3/F-4 interfaces are finalized. RS1 accepts a minimal contract before implementation. RD-2/RD-3 use foundation F-2/F-3/F-4; RD-4/RD-5 add the necessary validation and closure behavior. RD-6 joins the real installed implementation and rehearses migration of a populated workspace. R reviews the exact integrated implementation and adoption proposal. RD-7 is the only post-review operational card: install the accepted released package, rerun adoption on the existing workspace, verify the result and rerun for a no-op.

The [lane's external joins](../../releases/workspace-delivery/briefs/workspace-delivery.md#order-and-joins) apply alongside [local task dependencies](tasks.md). Final RD-6/R proof includes the other three accepted implementations. RD-7 waits for their final reviews, this project's release-ready R and the package it will install; R does not claim that RD-7 has already happened. Common-code defects found during adoption return to the owning implementation and qualification path, not an unreviewed fix inside RD-7.

The organizational release may contain several immutable package milestones. The selector package needed by CI-4 is available before CI-5/CI-6; the integrated package needed by RD-7 is available before final organizational release closure. Neither milestone depends on the adoption it enables. Tags and consumer promotion remain concrete separately recorded decisions. Foundation F-5 finishes its own acceptance without waiting for this project's bootstrap retirement.

## Interfaces and handoff

Consumes foundation's one inherited/local inventory, startup/setup and project-template interfaces; existing records, relationships, check/view registry, task reader, transition/effect seam, board format and behavioral runner. Contribution automation consumes the same local delivery identities/policy; validation inventories the new checks and their actual dependencies. Existing full checks and reviewed PRs remain usable before either optimization is enabled.

Produces a supported release workflow, its templates/procedures/checks, an exact installed acceptance record and the real Otto dev adoption receipt. Workspace-specific policy remains local. The owner-facing finish includes old and new pin/source identities, the preserved project inventory, accepted change set, second-run result, bootstrap retirement and any remaining host or downstream-consumer claims. It does not report a stopped or unlaunched session as running.

## Completion

- From an installed candidate outside the source checkout, a fresh root and nested workspace can select release delivery, establish a release and lane, reference three existing standard/loop projects and discover the full inherited guidance. A differently named workspace uses the same implementation. No Astrid checkout or local framework Python is required.
- Structural and start checks refuse a missing governing release, unknown/inconsistent project membership, conflicting active assignment, missing required run context and false completion. Unassigned backlog, historical membership and a continuing lane remain valid. Preserve the existing meaningful Astrid regression guarantees and document any accepted oracle migration.
- A bounded actor/proof-owner rehearsal covers release lead to lane to manager to worker, exact task and merged-tree evidence, an independent declared review, a replacement/resumption and receipt of remaining claims into qualification. Distinguish deterministic checks, cold reads, actual tools and verified wake/resume. Unsupported unattended operation is explicitly blocked, without blocking a supported manual handoff.
- Qualification names the exact integrated candidate, covered promises, unresolved claims and the publication/adoption or carry-forward result. A merged project, wheel version string or tag alone cannot claim release qualification or consumer adoption. Carry-forward preserves the original project/task history and custody.
- RD-6/R complete the capability and preservation gates of the [transfer checklist](transfer-checklist.md) and prove the exact proposed populated-workspace adoption before publication. RD-7 then actually reruns the accepted mechanism on Otto dev with the published pin, retains the existing release, lane, four canonical projects and their live state, updates only the reviewed membership/navigation/configuration/generated outputs, and proves a second run makes no unintended changes. Failure and rollback preserve authored work and foreign installations. Full details are in [adoption.md](adoption.md).
- The active Astrid bootstrap is removed only after the installed Otto roles and procedures replace every needed binding and the existing lane resumes correctly through them. The real post-adoption evidence is recorded before this project and the organizational release can close; R alone is not that evidence.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| bridges-gap | gap:operational-state-reflects-reality | primary |
| bridges-gap | gap:guards-not-in-the-package | primary |
| bridges-gap | gap:new-organisation-needs-a-copy | supporting |
