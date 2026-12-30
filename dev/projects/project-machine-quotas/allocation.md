# How a project gets a machine

[Plan](plan.md) · [Task order](tasks.md) · [Pilot decisions](inputs.md#owner-decisions) · [Hub register](register.md)

## Start with a fixed limit

**Count machines currently held for the work.** A role's authority determines which requests it can make. The destination determines which limits the machine uses. A Lead can equip a lane before its orchestrator signs in. Both see the same allocation after handoff.

The following numbers illustrate one configuration. They grant no live permission. A first pilot could start with two concurrent machines in one lane. Use the existing role vocabulary with the trusted appointment and the scope of the approved run. Never infer authority from a label or a post.

| Responsible role | What it may do within an explicit delegation | Illustrative concurrent allowance |
| --- | --- | --- |
| Chairman | Use capacity for approved portfolio work or equip an accountable Lead | 40 across the portfolio |
| Initiative Lead | Use workspace capacity directly or equip its Release Leads and orchestrators | 24 across the workspace |
| Release Lead | Equip eligible projects and their orchestrators in the governing release | 16 across the release |
| Orchestrator | Request machines for approved runs within its assigned lane | 12 across the lane |
| Manager, dispatcher, worker or helper | Use assigned capacity under the existing permit | 0 independent provisions |
| Owner | Set and revoke hard ceilings, spending authority and the delegations above | Protected policy outside the agent-editable workspace |

Each allowance covers direct use and capacity assigned beneath it. The Chairman and Leads have usable shares within the same fleet. A Chairman can provision for a Lead and a Lead for a lane. The original requester, current holder and accountable scope can differ. The receiving scope uses its allowance from the start. Passing the machine along changes neither the charge nor the permission to dispatch work.

Resolve only the levels the workspace actually uses. A flat team can use a workspace limit alone. Where a role is required, refuse an absent mapping or cap. Resolve Lead responsibilities by scope even when one person holds both. A lane project cannot be relabelled as direct Lead work. The original Otto Lead permission does not authorise the Chairman or another Lead to spend.

**One machine uses one slot at each applicable level.** Fleet keeps one reservation with its target scope, original requester, current holder and cleanup owner. Compute usage from those reservations under the same conditional write. The smallest remaining allowance along the target path bounds new allocations. Budget, physical supply and ready demand can reduce that number further. Never add allowances together. Reserve at all applicable levels or none. Lowering a ceiling stops new grants until there is room and preserves existing work.

For example, use test ceilings of four machines in the workspace, three in a release and two per lane. The Lead starts one for lane A. Its orchestrator takes over and starts a second. Lane B starts one in the same release. The display reads **workspace 3/4, release 3/3, A 2/2, B 1/2**. A request for B waits on the release even if the Initiative Lead submits it. Releasing one machine in A lets B take the freed slot. Twelve per lane is a possible later limit within the approved totals, never a promise of twelve available hosts.

### When does a slot come back?

| State | Counts against current allowance? |
| --- | --- |
| Waiting for approval or space, no reservation | No |
| Reserved, booting, active, stopped but assigned, draining or uncertain | Yes. Show these separately so the operator can tell what is actually running |
| Cancelled before launch with no outstanding effect, or confirmed released to the pool or destroyed | No. Keep the history. Retained hardware and disks still count against applicable supply and cost limits |

For an authorised replacement at the limit, checkpoint and drain an eligible exclusive assignment first. Verify provider disposition and close the reservation once before admitting a replacement. A time-out, a stop request or a closed issue cannot free the slot. Keep the same request ID for a retry. A deliberate replacement after release uses a new attempt on the same demand key, with the old attempt fenced. Overlap needs room for both machines. No automatic eviction.

Bind the scope to the stable workspace and, where applicable, the lane and [governing release for this run](../../../guidance/workstreams/release-lane-delivery.md). A lane may continue across releases. Keep the original charge until verified release or an atomic transfer under both authorities. A full destination leaves the original charge and holder intact. Use the approved project run and a policy-defined slot as the unique demand key within a workspace. Start with one slot per project run. Revalidate the lane if the project moves. A new requester, generation, alias, session or stated purpose cannot mint a second slot. One lane appointment may span projects and outlive its first host project. Keep dedicated Lead and controller pools separate. Count their physical use and costs in the applicable fleet totals. Defer independent shared-service requests without an approved project run.

For the proposed Otto pilot use a fixed medium class mapped through the [existing host profile](../role-appointments/inputs.md#size-resolution-and-evidence), a proposed two-hour lease and a finite owner-set lifetime, machine-hour allowance and storage bound. Fail closed on unknown identity, policy, budget or incomplete inventory. An increase in spend still requires verified existing authority. Missing quota, a generic permission or a self-declared role supplies none.

## One decision from preview through release

1. **Inspect.** Use a genuinely read-only provider and registry reader. Compare trusted assignment, project readiness, incumbent grants and independent inventory, including incomplete pages and provider-only hosts. Report custody, capacity, price or hours, next wake, expiry, cleanup owner and the exact missing action. Never create an appointment, reservation or message during preview.
2. **Resolve.** Only approved runnable work creates demand. A project waiting solely for a machine qualifies. Exclude unapproved work, drafts, paused runs, blocked dependencies, finished runs and existing coverage. The Lead can request a first allocation before the receiving orchestrator exists. Recheck the caller, spend authority and actual run approval. A queued project, an eligible supply candidate or a task permit alone cannot establish that approval. Return a current matching allocation on replay.
3. **Reserve.** The shared appointment authority owns assignment version and durable intent. Fleet owns physical leases and budgets. Join them with one operation ID. Under Fleet's authoritative write, recheck the holder, policy, request eligibility, demand and headroom for every applicable target scope, safe supply and budget. Atomically reserve the allocation and full bounded cost before any billable effect. Two different requests racing the last slot must have one winner. Persist the provider token before launch.
4. **Select.** Prefer compatible, positively released capacity after checking custody, health, pending work, scheduled jobs and data. A released machine already counted in the provider pool can be reused at the physical cap. Only a new instance needs a new provider slot. Keep unknown, reserved, booting, active, stopped-but-held, uncertain and draining allocations charged until a verified disposition. Track retained storage after release.
5. **Bind.** The Lead may reserve a machine for the approved run before its orchestrator exists. Hold it under a bounded lease with a cleanup owner. Sponsoring capacity transfers no role. For a new role, use Role Appointments once to stage the verified private brief and pinned checkout, recheck authority, redeem the grant and verify first STATUS and any required wake. For more machines, verify the existing holder and bind only the additional allocation. Each new job still needs its own permit and staging. Keep host readiness, role status and actual task start distinct. Enforce the same checks on every managed entry path, including operator attachment, restart, extension, replacement and reassignment. Preserve standalone, unmanaged operator use.
6. **Recover.** On an uncertain result reconcile the same intent and provider token. A timeout cannot release a slot. If a host boots but its role fails, preserve work, prevent new admissions, bound the expense and report who must recover it. Never replay a stale holder after transfer. Keep the lane's other roles running.
7. **Retire.** Drain, verify recoverable evidence off-host and release only the completed assignment. A verified transfer moves the charge exactly once. Require explicit authority for destructive disposal of an exclusive host and disk. Protect shared hosts and local computers. Expiry blocks further grants and renewals. It does not confer deletion rights. An independent watcher enforces approved time bounds. Escalate unresolved cleanup even when new starts are paused.

Retain a private lifecycle record of the operation, policy and grant versions, accountable scope, holder, provider identity, machine class, reservation, start, lease, handoff, stop, termination, surviving resources and costs. Preserve a redacted history after a machine leaves active inventory. CLI, Pulse and the existing boards should refer to the same evidence. Keep one allocation record and one appointment authority.

## How to request and inspect a machine

The normal path is one request for the approved run. Resolve the target from its accepted assignment, validate the caller and return the existing allocation or one decision. Extend the Role Appointments inspection view with the requester, current holder, usage at each applicable level, the limiting reason, next action, expiry and cleanup owner. A genuine role handoff changes the holder after verified acceptance. It creates no machine and resets no allowance. Machine replacement alone preserves the holder. During transfer, block new mutations, fence the former authority version at Fleet, reconcile pending operations, then activate the successor. Test a delayed request from the old session.

Use the existing operator board only if a person needs to act. Send one addressed `REQUEST` with the run, safe operation reference, requested result and deadline. Reply with a `DECISION` linked to the original message ID in the same run. Acceptance can precede provisioning. If the service already acted, link the redacted result or escalate the specific unresolved step. Reconcile a missing reply by the original ID before retrying only publication. No second request or machine issue per host. A recurring service needs a verified reader, escalation route and working reply before relying on its inbox.

## When capacity runs out

1. **Explain the refusal.** Show the limiting scope, current usage, pending cleanup and the next safe action. A refusal creates no machine or reservation. No automatic exception, upgrade, scheduled retry or eviction.
2. **Ask once.** The requester can post an addressed `REQUEST` to the Chairman with the approved run, shortfall, duration, reason and safe operation reference. The Chairman asks the responsible Lead about priority and available capacity. Keep the discussion on their existing boards and link the replies. Use the authorised decision route directly when boards are absent. An unavailable or conflicted approver cannot approve their own request.
3. **Choose deliberately.** The Chairman and Lead may decline, wait, release eligible work, or explicitly assign unused capacity from a higher allowance if already authorised. Record the ruling and scope in the governing record. The authorised role or operator applies any change through the protected Fleet controls. No software reads a comment as a grant. Changes beyond delegated limits, including a higher hard ceiling or more spend, go to the owner.
4. **Retry explicitly.** Reuse the request identity and recheck all limits and permissions. When lending a slot, record the source and recipient, approved run and return condition in Fleet. Commit the transfer and reservation together. The same slot cannot serve the donor at the same time. A failed transfer changes neither side. Return the lent share on verified release. Reuse the existing controller and appointment paths. Never replay a spent schedule or bypass task permits, job caps or pending work.

**Example.** A lane holds two of its two assigned slots. Its release holds three of four. If the lane's hard limit permits three and the Lead has delegated authority to assign the spare slot, a recorded manual decision and a successful reservation take the lane to three and the release to four. If two is the lane's hard ceiling, the request waits for release or an owner ruling. Changing who submits it never creates room.

## Register and notifications

Use the [Machine Allocations register](register.md) for automatic bookkeeping. Publish one sanitised record per allocation and a summary from Fleet. Keep human decisions on the Chairman and Lead boards and work receipts with the project. On delivery failure retry only publication. A flat or boardless workspace can omit the publisher.

## Cutover and reversal

With Fleet Operations identify the actual deployed reservation writer, its durable backing store, enforced entry points, reviewed deployment source and rollback owner. If absent, MQ-3 must deliver this path before qualification. Include direct [calibration launches](../../../otto/calibration/ec2.py), operator starts, attach and restart in the writer inventory. Standalone hosts share physical and cost limits. They cannot silently become managed capacity. Verify every managed use passes admission or is disabled. Verify protected history, import known incumbents, quarantine disputed rows, count uncertain supply and fence old writers before enabling a new path. Reconcile deployed controller and infrastructure template drift. The [fleet baseline](../../../deploy/aws/fleet-baseline/README.md) is archived evidence. Test the [task adapter's host-wide stop](https://github.com/banodoco/otto/blob/46347609e50690c4fe07a4405dba05fd58659ab2/deploy/aws/driver/ec2_task_driver.py) and [orphan handling](https://github.com/banodoco/otto/blob/46347609e50690c4fe07a4405dba05fd58659ab2/deploy/aws/host-ops/handler.py) against shared and reassigned machines.

Compare read-only decisions first. Run the smallest authorized Lead trial, then one delegated lane. Use the accepted P4 authority for any live controller transfer. On rollback pause new starts, preserve receipts and existing work, reconcile every allocation and restore a single writer. Recovery, authorized cleanup and visibility must still work when new starts are denied.
