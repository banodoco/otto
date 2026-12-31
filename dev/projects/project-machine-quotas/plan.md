# Project machine quotas and self-service allocation

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-project-project-machine-quotas; sources: release, lane and project records. Do not edit. -->
[Strategy](../../strategy.md) · No lane declared
<!-- block:delivery-links:end -->

**Project:** Project machine quotas and self-service allocation

**Goal:** Get the two blocked launches working and notify Otto Lead as each clears. Give the Chairman, Leads and orchestrators enforceable concurrent machine allowances, with one visible record of each allocation through release.

**Status:** done

**Owner:** project-machine-quotas-manager

**Estimate:** Eleven delivery cards (3 N, 6 X, 2 S) and two independent review stops. Re-estimate the provider integration after MQ-1 identifies the installed paths.

**Waiting on:** None — closed at MQ-9 by [owner DECISION #174/8255026058](https://github.com/banodoco/otto/issues/174#issuecomment-8255026058) (live pilot 78/78 on `peteromallet/otto-hub#41`; DynamoDB `FleetQuotaStore` and production `max_storage_gib` ceiling deferred as future bounded work).

[Manager handoff](inputs.md#manager-handoff) · [First actions](unblock.md) · [Task order](tasks.md) · [Evidence and decisions](inputs.md) · [Allocation contract](allocation.md) · [Machine Allocations register](register.md)

## Outcome and scope

A lane has five projects. Three are approved and ready, two still have dependencies. The Lead can request a host for the first project before the lane has an orchestrator. When that orchestrator arrives, requesting the same project returns the existing allocation. The second ready project fits the proposed allowance. The third waits, with a reason, a decision maker and a next action. No host starts for the two blocked projects.

Use one [concurrent allocation rule](allocation.md#start-with-a-fixed-limit) from the first implementation. The Chairman can use a portfolio allowance directly or equip a Lead. Initiative and Release Leads can equip their lanes. Charge one reservation to the destination and each applicable parent once. Handovers preserve the charge. Verified release returns the slot. The example limits are proposals.

At capacity, explain the constraint. A requester can [ask the Chairman](allocation.md#when-capacity-runs-out), who consults the responsible Lead. Apply an authorised decision manually within existing limits. No board message grants access or raises a ceiling.

Fleet keeps the full history. Publish the redacted [Machine Allocations register](register.md) in Otto Hub for our organisation, with a summary and one updated comment per allocation. Preserve local and operator-managed work. The same allocation rules work without boards elsewhere.

## Existing work and decision

[Role Appointments](../role-appointments/plan.md) owns the holder, launch and handover. [Standing Permissions](../standing-permissions/plan.md) resolves what an actor may request. [Fleet Operations](../../releases/managed-workers/briefs/fleet-operations.md) owns the provider and physical capacity. This project delivers the missing decision between those three and verifies the first two blocked launches. Its deliverable is an enforced allocation limit with end-to-end proof. It adds no appointment database, worker scheduler, role hierarchy or parallel fleet inventory.

The operator handoffs have stalled even with permission to start. Existing inventory includes stopped machines and mutable lease labels. Counting labels in a client would lose the accountable owner when a different session extends a lease. Make Fleet reserve capacity once, before anyone can incur cost.

## Sequence and readiness

1. **Clear each launch independently.** [MQ-0W and MQ-0A](unblock.md) stay with their existing owners. Verify or repair the installed path, publish the lane receipt and [notify Otto Lead on #174 immediately](unblock.md#notify-otto-lead-immediately) when each is ready. Prove the first real work separately. Reuse prior evidence. Neither waits for staffing here, the register, the other launch or the new quota code.
2. **Build the basic quota first.** After MQ-D0, MQ-D1 and recorded Run start, MQ-1 delivers a tested decision, reservation, release and read-only inspection against an isolated provider. RS1 reviews the contract before new provider writes.
3. **Enforce it in Fleet.** Build trusted role resolution and atomic reservations in parallel. Join them to appointments, then test cleanup and register publication in parallel. At R independently review the integrated candidate and rollback before any paid pilot.
4. **Qualify the same path.** Under MQ-D2 and the existing rollout gates, qualify one Lead and then one delegated lane. Preserve all launch and production holds. A declined pilot remains pending. Close only after verifying the two original starts and the separate pilot evidence.

## Interfaces and handoff

The [task table](tasks.md) owns the implementation order. Coordinate with [#175](https://github.com/banodoco/otto/issues/175) for the AP-3 to AP-7 and controller interfaces, the [architecture consolidation lane](../../releases/architecture-consolidation/briefs/architecture-consolidation.md) for the P4-4 provider interface on Track Y, [#176](https://github.com/banodoco/otto/issues/176) for the trusted permission vocabulary, and [#422](https://github.com/banodoco/otto/issues/422) for Fleet changes and live qualification. The Lead must explicitly assign the provider work or arrange a handoff while Fleet is parked. A contract test with a fake provider leaves that work open.

Confirm the Hub destination and authorised publisher with its owner before publication. Hand [the routing example](register.md#guidance-and-acceptance) to Workspace Practices WOP-2c for the shared guide. Keep automatic demand, fair scheduling, automated Chairman decisions, direct AWS administration, changes to standing spending authority, cross-project host pooling, unrelated controller transfers and adoption by other workspaces out of this project. A host may carry multiple authorized sessions for one allocation if their authority is isolated. Dispatch limits on how many workers run inside a machine continue to apply separately.

## Completion

- Both [initial handoffs](unblock.md) have the lane receipt, immediate #174 milestone and verified first work in the owning projects. An unresolved blocker, a queued lane or a green setup PR cannot satisfy this condition.
- Two controllers racing the same request obtain one allocation. Two projects racing the last slot produce one winner. A new session, changed label or transfer cannot reset the limit. No unauthorized operation reaches the provider.
- The operator can trace a real approved launch through the role check-in, one task receipt, completion, safe release and retained storage. A failed launch and a lost reply each recover without a second purchase.
- Show a refusal, a manual referral and an authorised reassignment without exceeding any ceiling. Verify budget refusal, rollback with one writer, a different role vocabulary and a local-only workspace.
- Restore missed and retired allocations after a GitHub outage. Verify one redacted record per allocation, a correct summary and unchanged Fleet decisions with publication disabled. Keep offline evidence separate from paid qualification.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| bridges-gap | gap:agents-reached-by-hand | primary |
| bridges-gap | gap:operational-state-reflects-reality | supporting |
