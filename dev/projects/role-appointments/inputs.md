# Inputs — Role appointments across local and AWS hosts

[Plan](plan.md) · [Tasks](tasks.md)

## Planning evidence

**Scope decision:** The owner requested an Otto project for one way to appoint, launch, inspect and retire a role locally or on AWS, with independent Astra Max critique. Keep a laptop sufficient for local work. Leave continuing coverage, deployment, release assignment and live spend to their existing authorities.

**Prior art:** [Launch and claim](../../../otto/runtime/launch.py) store a single-use grant and a per-role ownership version in one controller directory. Two unrelated directories cannot enforce one winner. A replay can combine an earlier receipt with the current holder. The [fleet snapshot](../../../deploy/aws/fleet-baseline/controller/index.py) allows a different owner on run or extend. It is historical evidence. Verify the deployed provider contract before relying on it. The [EC2 task driver](../../../deploy/aws/driver/ec2_task_driver.py) distinguishes task and host observations even though both can report stopped.

**Approach:** Extend the existing shared Git authority. Store a small versioned appointment record with the role claim in one conditional update, following the [sibling document pattern](../../../otto/runtime/quick_chat_open.py). Existing controllers remain responsible for their work. Issue comments alone cannot arbitrate simultaneous claims. A second database would introduce another writer. Keeping only the local receipt cannot tell a second machine who holds the role. The smallest useful first delivery is read-only inspection.

**Challenge:** Pending independent Astra Max planning check on the three-file draft. Record findings and dispositions here before publication.

**Taste / UX check:** At AP-2 use the T route to check whether an operator can distinguish assigned, working, sleeping, stale and cleanup pending, and identify the next safe action. Presentation only. No delivery review round.

**Proof and limits:** Require the [completion scenario](plan.md#completion) and named failure cases. An offline provider proves the protocol. Live AWS safety requires its own approved qualification, including proof that all mutating paths honor the allocation generation.

**Review rounds:** One independent RS1 on ownership and one independent R on the integrated candidate, limited to one round each on the review route. Use the [standing approval for equivalent registrations](https://github.com/banodoco/otto/pull/1215). The planning critique consumes neither.

**Run start:** Pending — no holder, lane, dispatch, spend or deployment is authorized by this record. Record the approved scope, exact revisions, limits and accountable session before starting.

**Phase:** planning

## Dependencies and ownership

Read the task evidence and latest ruling alongside the project header. This snapshot covers Otto main at `e266ab7da39897bc18d661953dbb761f4ae76012`. Recheck before assignment.

| Work | Current evidence | Boundary |
| --- | --- | --- |
| [Shared coordination](../workspace-runtime-and-coordination/tasks.md) and [P4](../p4-headless-runtime-and-relay-boundary/tasks.md) | WR-2 and [P4-2a](https://github.com/banodoco/otto/pull/1199) landed. P4-2b and P4-4 remain open in the task record. | Use the one Git writer. Agree migration and file ownership with P4 before changing runtime callers. Consume its provider port. Preserve the RS4 and P4-6 gates for live controller transfer. |
| [Startup](../managed-worker-startup/tasks.md), [recovery](../session-history-and-recovery/tasks.md) and [retirement](../managed-worker-retirement/tasks.md) | WS-2, SR-2 and RT-3/4 have implementations. The [Fleet check-in](https://github.com/banodoco/otto/issues/422#issuecomment-8202276862) reports a parked lane. The [startup](https://github.com/banodoco/otto/issues/423#issuecomment-7962881287) and [retirement](https://github.com/banodoco/otto/issues/427#issuecomment-7962978256) reviews recorded HOLD on earlier revisions. | Reuse launch, checkpoint, drain and readback. Reconcile holds against accepted fixes. Fleet retains `deploy/aws/`, provider enforcement and [paid qualification](../fleet-qualification/tasks.md). Unsupported host operations stay disabled. |
| [Controller](../otto-controller/plan.md) and [Stateless role jobs](../stateless-role-jobs/plan.md) | Queued, unallocated in the [Operational control proposal](../../releases/operational-control.md). | The controller runs wake and reconciliation loops. Role jobs own occurrences, attempts, placement and accepted effects. This project binds those IDs to a holder across jobs. Use fixtures until their contracts are accepted. |
| [Dispatch](../task-dispatch-and-flow/plan.md) and [Astrid adoption](../astrid-dev-adoption/plan.md) | Astrid uses a marked [MERGED comment](https://github.com/banodoco/astrid-dev/blob/baa5ad71d18f4a499f8c42a20ad144030a7df4e4/scripts/otto_dev.py#L3768-L3786) for an individual card. Otto dev uses task events. | Consume verified outcomes from each workspace. The Astrid plan-complete transition, or an authorized standalone completion, controls project closure. Keep Astrid changes and release placement in that workspace. |

## Operating contract

- Identify the role by stable workspace identity, canonical role and qualified scope. One active holder at a time. Bind each appointment to its run and holder, including a monotonically increasing version. Validate the assignment on every consequential action. Distinguish the launch grant, active appointment, occurrence, attempt and machine allocation. Preserve original receipts on replay.
- Verify a private writable coordination remote supports conditional updates, missing or conflicting writers and restoration. Managed work must never fall back to local claims on an outage. Inventory existing claims, pause old writers, reconcile conflicts and switch once. Keep standalone local use available outside a shared deployment. Rollback pauses admission and reconciles every live allocation before restoring one writer.
- Record intent before provisioning, staging or disposal. Persist accepted command IDs immediately. On uncertain outcomes reconcile the same operation before retry. Require fleet enforcement against reassignment during drain. Capture recoverable evidence off-host. Read back the host independently. Stop retains storage. Terminate only an exclusively leased, explicitly disposable host.
- Keep exact identifiers, commands, private evidence and provider bindings in restricted storage. Put opaque references, reasons, timestamps and evidence digests in shared history. Never copy credentials, raw prompts or transcripts onto a board. Preserve the existing broker. Bind the release-lead alias, initiative guidance, scope checks and board policy in the selected pack. Follow [Build on Otto](../../../guidance/workstreams/building-on-otto.md) and the [layer boundary](../../technical-philosophy.md).

## Owner decisions

- [ ] [actor: owner, blocks: project:role-appointments, status: open] AP-D1 — Select a home and authorize a run when ready. Prefer the proposed Controller lane over starting another scheduler or widening the parked Fleet lane. Registration leaves the project queued.
- [ ] [actor: owner, blocks: phase:rollout, status: open] AP-D2 — Decide the first enabled workspace, approved private remote, disposable pool, cost ceiling and automatic termination policy. Recommend local rehearsal, manual retirement, then preview verified close events before enabling a dedicated pool.

## Source identities

The baseline is [Otto main](https://github.com/banodoco/otto/tree/e266ab7da39897bc18d661953dbb761f4ae76012) with [the dev pin](https://github.com/banodoco/otto/tree/fb38a210786d5c8293cb13bed00c1dfb4333950e). The intended destination for this planning record is Otto main. Record the accepted implementation base separately at run start.

The earlier [Astrid PR 6630](https://github.com/banodoco/astrid-dev/pull/6630) trial at `baa5ad71d18f4a499f8c42a20ad144030a7df4e4` used Otto `22f3d7493498bfac91f616be558d1e223836cf3c`. A separate unpublished launcher trial on the `b9795dcd` baseline verified one isolated EC2 orchestrator through first STATUS. Both test hosts were explicitly terminated. Treat those observations as design inputs. Reproduce from reachable sources before relying on them. No recurring coverage, production lane, initiative launch or automatic retirement was demonstrated.

## References

[Operational state reflects reality](../../gaps/operational-state-reflects-reality.md) · [Agents reached by hand](../../gaps/agents-reached-by-hand.md) · [Fleet retirement contract](../../releases/managed-workers/retirement.md) · [Routing](../../model-routing.yaml)
