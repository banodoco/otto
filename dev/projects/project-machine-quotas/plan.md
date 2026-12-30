# Project machine quotas and self-service allocation

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-project-project-machine-quotas; sources: release, lane and project records. Do not edit. -->
[Strategy](../../strategy.md) · No lane declared
<!-- block:delivery-links:end -->

**Project:** Project machine quotas and self-service allocation

**Goal:** Let an authorized Lead start an approved project and let an appointed orchestrator request its machines within an enforceable allowance. Keep the work safe when a machine or its owner changes.

**Status:** queued

**Owner:** Unassigned

**Estimate:** Eleven delivery cards and two independent review stops. Re-estimate the provider integration after MQ-1 identifies the installed paths.

**Waiting on:** Scope and run authority for this project and Otto Lead placement and staffing under [MQ-D0 and MQ-D1](inputs.md#owner-decisions). The [two existing launches](unblock.md) have their own authority and can proceed independently now.

[First actions](unblock.md) · [Task order](tasks.md) · [Evidence and decisions](inputs.md) · [Allocation contract](allocation.md)

## Outcome and scope

A lane has five projects. Three are approved and ready, two still have dependencies. The Lead can request a host for the first project before the lane has an orchestrator. When that orchestrator arrives, requesting the same project returns the existing allocation. The second ready project fits the proposed allowance. The third waits, with a reason, a decision maker and a next action. No host starts for the two blocked projects.

Use one [concurrent allocation rule](allocation.md#start-with-a-fixed-limit) from the first implementation. Check the target lane, its release when present and its workspace together. A Lead can request on behalf of the lane without giving it another allowance. Verified release returns a slot even after many earlier launches. Start with one approved machine class and duration. Add temporary exceptions and demand-based allocation only after the fixed limit survives concurrent requests, crashes and recovery.

Ship a way to see the requesting role, project, assignment, machine state, cost bound, lease, first check-in, next wake and cleanup owner in one place. Keep provider identifiers and credentials private. Record history after a machine is destroyed. Preserve local and operator-managed work.

## Existing work and decision

[Role Appointments](../role-appointments/plan.md) owns the holder, launch and handover. [Standing Permissions](../standing-permissions/plan.md) resolves what an actor may request. [Fleet Operations](../../releases/managed-workers/briefs/fleet-operations.md) owns the provider and physical capacity. This project delivers the missing decision between those three and verifies the first two blocked launches. Its deliverable is an enforced allocation limit with end-to-end proof. It adds no appointment database, worker scheduler, role hierarchy or parallel fleet inventory.

The operator handoffs have stalled even with permission to start. Existing inventory includes stopped machines and mutable lease labels. Counting labels in a client would lose the accountable owner when a different session extends a lease. Make Fleet reserve capacity once, before anyone can incur cost.

## Sequence and readiness

1. **Get the existing projects moving.** The Lead runs [MQ-0A and MQ-0W](unblock.md) through their current owners. Fix any missing launch bindings, verify real work, and link results back here. Neither launch depends on this project being staffed, the new quota code or the other project's start. If already started, verify and reuse its receipt.
2. **Build the basic quota first.** After MQ-D0, MQ-D1 and recorded Run start, MQ-1 delivers a working, tested decision and reservation path against an isolated provider, plus a side-effect-free inspection view. Refuse excess requests. No exceptions or automatic scale-up yet. RS1 tests the ownership contract before enabling any new provider writes.
3. **Enforce it in Fleet.** Implement verified role delegation and provider-side atomic reservations in parallel under their existing owners. Join them to the Lead, then a single lane. Prove retirement and a safe return to operator control before live use.
4. **Extend the same path.** Qualify fixed limits with one Lead and one lane. Develop the optional one-slot exception and fair retry alongside this work. Enable an exception only under a separate affirmative decision. Preserve the existing review, rollout and production gates. A declined pilot remains visible as pending.

## Interfaces and handoff

The [task table](tasks.md) owns the implementation order. Coordinate with [#175](https://github.com/banodoco/otto/issues/175) for the AP-3 to AP-7 and controller interfaces, the [architecture consolidation lane](../../releases/architecture-consolidation/briefs/architecture-consolidation.md) for the P4-4 provider interface on Track Y, [#176](https://github.com/banodoco/otto/issues/176) for the trusted permission vocabulary, and [#422](https://github.com/banodoco/otto/issues/422) for Fleet changes and live qualification. The Lead must explicitly assign the provider work or arrange a handoff while Fleet is parked. A contract test with a fake provider leaves that work open.

Keep direct AWS administration, changes to standing spending authority, cross-project host pooling, unrelated controller transfers and adoption by other workspaces out of this project. A host may carry multiple authorized sessions for one allocation if their authority is isolated. Dispatch limits on how many workers run inside a machine continue to apply separately.

## Completion

- Both [initial handoffs](unblock.md) have verifiable results in the owning projects. An unresolved blocker, a queued lane or a green setup PR cannot satisfy this condition.
- Two controllers racing the same request obtain one allocation. Two projects racing the last slot produce one winner. A new session, changed label or transfer cannot reset the limit. No unauthorized operation reaches the provider.
- The operator can trace a real approved launch through the role check-in, one task receipt, completion, safe release and retained storage. A failed launch and a lost reply each recover without a second purchase.
- Exercise a single-use exception offline and verify its live behavior only if delegated. Prove an over-budget refusal and a rollback with no duplicate writer. Repeat the policy tests with another role vocabulary and a local-only workspace. Keep offline evidence distinct from the separately authorized live trial.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| bridges-gap | gap:agents-reached-by-hand | primary |
| bridges-gap | gap:operational-state-reflects-reality | supporting |
