# Managed worker startup

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-project-managed-worker-startup; sources: release, lane and project records. Do not edit. -->
[Strategy](../../strategy.md) · [Managed workers](../../releases/managed-workers.md) (active) → [Fleet operations](../../releases/managed-workers/briefs/fleet-operations.md) (active)
<!-- block:delivery-links:end -->

**Project:** Managed worker startup

**Goal:** Start a fresh, authorized worker on an available host and account for its provider use until shutdown.

**Status:** queued

**Owner:** Unassigned

**Estimate:** Size after WS-1 resolves the installed dispatch and host capabilities.

**Waiting on:** [Lane](../../releases/managed-workers/briefs/fleet-operations.md) launch and assignment. Resolve [operating choices](inputs.md#owner-decisions) at their gates. Offline scope first.

## Outcome and scope

Use [programmatic dispatch by default](../../releases/managed-workers/dispatch.md) for new managed projects. Render a self-contained assignment from verified evidence. Prepare a worker identity before launch. Bind it to one workspace, assignment, role, attempt and generation. After confirmed admission, start a private OMP process and verify its native session before reporting ready. Return a refusal or a recoverable unknown when the evidence is incomplete.

## Existing work and decision

[Admission](../../../otto/dispatch_admission.py) expects an intended worker. The [OMP controller](../../../otto/hosts/omp_controller.py) owns a private 17.4.0 process and requires a stopped predecessor for resume. [Workspace environments](../workspace-environments/plan.md) owns the readiness comparison once a shell exists.

Add an explicit fresh-start path if the selected adapter lacks one. Keep controller resume strict. Start with a Linux process driver and a fake provider. Reconcile worker profiles and capacity rules with the lane before adding settings. A workload receives scoped, expiring access to its assignment. Keep personal sign-ins and provider master credentials outside the image.

## Sequence and readiness

WS-1 → RS1 → WS-1a → WS-2 → WS-3 → WS-3a → R. See the [cards and checks](tasks.md). Start only under a recorded assignment.

## Interfaces and handoff

Give the session index an immutable launch receipt containing the binding, native ID, verified source revisions and provider operation ID. A retry resolves the same operation before launching. Give qualification a stop and reconciliation interface.

## Completion

Demonstrate one launch under duplicate requests, no unauthorized start, no copied login and no second launch after a lost reply. Track outstanding operations until cleanup is confirmed.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| bridges-gap | gap:agents-reached-by-hand | supporting |
