# Astrid Dev implementation and fleet qualification

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-project-fleet-qualification; sources: release, lane and project records. Do not edit. -->
[Strategy](../../strategy.md) · [Managed workers](../../releases/managed-workers.md) (active) → [Fleet operations](../../releases/managed-workers/briefs/fleet-operations.md) (active)
<!-- block:delivery-links:end -->

**Project:** Astrid Dev implementation and fleet qualification

**Goal:** Implement the managed workflow in astrid-dev, demonstrate issue-to-result on that real consumer and Otto dev, then qualify AWS.

**Status:** queued

**Owner:** Unassigned

**Estimate:** First local pilot is the near-term target. Size the cloud trial after M2 and provider selection.

**Waiting on:** [Lane](../../releases/managed-workers/briefs/fleet-operations.md) launch and assignment. Resolve [operating choices](inputs.md#owner-decisions) at their gates. Offline scope first.

## Outcome and scope

Deliver working consumer code and tests in a reviewable banodoco/astrid-dev change set alongside a separate Otto integration fixture. Cover install, doctor, assignment, worker execution, authenticated reads, parent and child backups, recovery, cancellation, acceptance and rollback. Use [programmatic dispatch](../../releases/managed-workers/dispatch.md) as the default after managed enrollment. Preserve unrelated profiles and live assignments. Use Otto dev as a second witness. The surviving controller prepares the existing board check-in. An optional offline report can read private evidence after a run ends.

## Existing work and decision

[Astrid setup](https://github.com/banodoco/astrid-dev/tree/41cf5e5eeb796aeaaeba413f92ebfb6995484539/env/dev) and [the adoption project](../astrid-dev-adoption/plan.md) already separate preparation and consumer rollout. The isolated issue-channel prototype includes an opt-in hook and a real Astrid plan-claim fixture. Its host and board tests do not establish worker replacement.

Start from the [mapped reuse points](../../releases/managed-workers/reuse.md). Reuse Astrid’s guarded task flow and proof return. A plan claim binds a manager to a board. Starting a worker requires a separate authorized card and confirmed holder. Add a managed execution route without changing the existing provider checks or starting another dispatcher.

## Sequence and readiness

FQ-0 → FQ-1 → FQ-1a and FQ-1b in parallel → FQ-1c → FQ-2 → FQ-3 and FQ-4 → R → FQ-5. FQ-3a is a separate follow-up after FQ-2. It does not hold R or M3. Keep M3 outside the local pilot. See the [cards and checks](tasks.md). Start only under a recorded assignment.

## Interfaces and handoff

Attach the Astrid base and candidate revisions, change set, both package IDs, image digest, adapter revision, machine identities, attempt history, final task evidence and cleanup. Link the consumer review and adoption disposition. For affected command families include at least a full day of shadow comparison, resolved differences and tested revert before the owner’s switch decision.

## Completion

M1 requires a reproducible Astrid implementation and a completed task after replacement. M2 requires independent reproduction in Otto dev. An outstanding consumer code change keeps the implementation open. Report real AWS qualification and the consumer’s live rollout separately. A deferred rollout cannot count as adoption.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| bridges-gap | gap:workspaces-carry-generic-code | supporting |
