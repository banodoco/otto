# How a project gets a machine

[Plan](plan.md) · [Task order](tasks.md) · [Pilot decisions](inputs.md#owner-decisions)

## Start with a fixed limit

**Count machines currently held for the work.** A role's authority determines which requests it can make. The destination determines which limits the machine uses. A Lead can equip a lane before its orchestrator signs in. Both see the same allocation after handoff.

These are proposed defaults for a pilot. The standing Otto Lead permission does not extend to other roles. Keep all new grants disabled until explicitly approved.

| Who may ask after delegation | What they may request | Where to count it |
| --- | --- | --- |
| Initiative Lead | Approved project runs in the workspace. A launch for a release needs authority covering that release. | One workspace ceiling across releases and direct assignments |
| Release Lead | Approved projects in that release, including a lane awaiting its orchestrator | Release ceiling inside the workspace ceiling, subject to the target lane's limit |
| Orchestrator | Projects in its appointed lane | Lane ceiling inside the applicable parent ceilings. Pilot two, evaluate twelve after measuring usage |
| Manager, dispatcher, worker or helper | Use existing capacity under a permit | Zero independent provisions |
| Chairman | Decide an escalated request if delegated | No independent pool. At most one later temporary exception |
| Owner | Set and revoke authority, hard ceilings and spending limits | Protected policy outside the agent-editable workspace |

Use the existing role and appointment records. Map the two Lead responsibilities explicitly by trusted assignment scope even if both use the same permission role. A single Lead wearing both hats gains no extra capacity. In a flat workspace omit levels that genuinely do not exist. Reject a missing mapping or cap for a required level. A lane project cannot be relabelled as direct Lead work. The Initiative Lead gains no authority to run another Lead's lane by funding it.

**One machine uses one slot at each applicable level.** Fleet keeps one reservation with its target scope, original requester, current holder and cleanup owner. Compute usage from those reservations under the same conditional write. The smallest remaining allowance along the target path bounds new allocations. Budget, physical supply and ready demand can reduce that number further. Never add allowances together. Reserve at all applicable levels or none. Lowering a ceiling stops new grants until there is room and preserves existing work.

For example, use test ceilings of four machines in the workspace, three in a release and two per lane. The Lead starts one for lane A. Its orchestrator takes over and starts a second. Lane B starts one in the same release. The display reads **workspace 3/4, release 3/3, A 2/2, B 1/2**. A request for B waits on the release even if the Initiative Lead submits it. Releasing one machine in A lets B take the freed slot. Twelve per lane is a possible later limit within the approved totals, never a promise of twelve available hosts.

### When does a slot come back?

| State | Counts against current allowance? |
| --- | --- |
| Waiting for approval or space, no reservation | No |
| Reserved, booting, active, stopped but assigned, draining or uncertain | Yes. Show these separately so the operator can tell what is actually running |
| Cancelled before launch with no outstanding effect, or confirmed released to the pool or destroyed | No. Keep the history. Retained hardware and disks still count against applicable supply and cost limits |

At the limit, checkpoint and drain an eligible exclusive assignment first. Verify provider disposition and close the reservation once before admitting a replacement. A time-out, a stop request or a closed issue cannot free the slot. Keep the same request ID for a retry. A deliberate replacement after release uses a new attempt on the same demand key, with the old attempt fenced. Overlap needs room for both machines. No automatic eviction.

Bind the scope to stable workspace and lane identities. Use the approved project run and a policy-defined slot as the unique demand key within a workspace. Start with one slot per project run. Revalidate the lane if the project moves. A new requester, generation, alias, session or stated purpose cannot mint a second slot. One lane appointment may span projects and outlive its first host project. Keep dedicated Lead and controller pools separate. Count their physical use and costs in the applicable fleet totals. Defer independent shared-service requests without an approved project run.

Start with a fixed medium class mapped through the [existing host profile](../role-appointments/inputs.md#size-resolution-and-evidence), a proposed two-hour lease and a finite owner-set lifetime, machine-hour allowance and storage bound. Fail closed on unknown identity, policy, budget or incomplete inventory. An increase in spend still requires verified existing authority. Missing quota, a generic permission or a self-declared role supplies none.

## One decision from preview through release

1. **Inspect.** Use a genuinely read-only provider and registry reader. Compare trusted assignment, project readiness, incumbent grants and independent inventory, including incomplete pages and provider-only hosts. Report custody, capacity, price or hours, next wake, expiry, cleanup owner and the exact missing action. Never create an appointment, reservation or message during preview.
2. **Resolve.** Only approved runnable work creates demand. A project waiting solely for a machine qualifies. Exclude unapproved work, drafts, paused runs, blocked dependencies, finished runs and existing coverage. The Lead can request a first allocation before the receiving orchestrator exists. Recheck the caller and actual run approval. A queued project, an eligible supply candidate or a task permit alone cannot establish that approval. Return a current matching allocation on replay.
3. **Reserve.** The shared appointment authority owns assignment version and durable intent. Fleet owns physical leases and budgets. Join them with one operation ID. Under Fleet's authoritative write, recheck the holder, policy, request eligibility, demand and headroom for every applicable target scope, safe supply and budget. Atomically reserve the allocation and full bounded cost before any billable effect. Two different requests racing the last slot must have one winner. Persist the provider token before launch.
4. **Select.** Prefer compatible, positively released capacity after checking custody, health, pending work, scheduled jobs and data. A released machine already counted in the provider pool can be reused at the physical cap. Only a new instance needs a new provider slot. Keep unknown, reserved, booting, active, stopped-but-held, uncertain and draining allocations charged until a verified disposition. Track retained storage after release.
5. **Bind.** The Lead may reserve a machine for the approved run before its orchestrator exists. Hold it under a bounded lease with a cleanup owner. Sponsoring capacity transfers no role. For a new role, use Role Appointments once to stage the verified private brief and pinned checkout, recheck authority, redeem the grant and verify first STATUS and any required wake. For more machines, verify the existing holder and bind only the additional allocation. Each new job still needs its own permit and staging. Keep host readiness, role status and actual task start distinct. Enforce the same checks on every managed entry path, including operator attachment, restart, extension, replacement and reassignment. Preserve standalone, unmanaged operator use.
6. **Recover.** On an uncertain result reconcile the same intent and provider token. A timeout cannot release a slot. If a host boots but its role fails, preserve work, prevent new admissions, bound the expense and report who must recover it. Never replay a stale holder after transfer. Keep the lane's other roles running.
7. **Retire.** Drain, verify recoverable evidence off-host and release only the completed assignment. A verified transfer moves the charge exactly once. Require explicit authority for destructive disposal of an exclusive host and disk. Protect shared hosts and local computers. Expiry blocks further grants and renewals. It does not confer deletion rights. An independent watcher enforces approved time bounds. Escalate unresolved cleanup even when new starts are paused.

Retain a private lifecycle record of the operation, policy and grant versions, accountable scope, holder, provider identity, machine class, reservation, start, lease, handoff, stop, termination, surviving resources and costs. Preserve a redacted history after a machine leaves active inventory. CLI, Pulse and the existing boards should refer to the same evidence. Keep one allocation record and one appointment authority.

## How to request and inspect a machine

The normal path is one request for the approved run. Resolve the target from its accepted assignment, validate the caller and return the existing allocation or one decision. Extend the Role Appointments inspection view with the requester, current holder, usage at each applicable level, the limiting reason, next action, expiry and cleanup owner. A genuine role handoff changes the holder after verified acceptance. It creates no machine and resets no allowance. Machine replacement alone preserves the holder. During transfer, block new mutations, fence the former authority version at Fleet, reconcile pending operations, then activate the successor. Test a delayed request from the old session.

Use the existing operator board only if a person needs to act. Send one addressed `REQUEST` with the run, safe operation reference, requested result and deadline. Reply with a `DECISION` linked to the original message ID in the same run. Acceptance can precede provisioning. If the service already acted, link the redacted result or escalate the specific unresolved step. Reconcile a missing reply by the original ID before retrying only publication. No second request or machine issue per host. A recurring service needs a verified reader, escalation route and working reply before relying on its inbox.

## Add exceptions and automatic demand later

Explain the binding limit. Distinguish the ordinary lane allowance from its owner-set hard ceiling. These may be equal in the fixed pilot, leaving no room for exceptions. Only the ordinary lane limit can trigger a Chairman request. Workspace, release, provider and budget limits still apply. Require explicit MQ-D3 delegation and room for one more machine under the hard lane ceiling. Use Standing Permissions to supersede exactly one named, bounded rule for a lower role with an expiring grant eligible for `ACT+FLAG`. Deny wildcard, owner-only, denied and unbounded bases. Bind an independent decision to one eligible lower role, workspace, lane, project run, request, size, duration, cost and policy version. Prevent self-approval and stacking. Allow at most one extra allocation in a lane within every hard ceiling. Expiry restores the ordinary rule.

Approval retries the original request. A failed readiness check leaves the grant unused until expiry. Consume it atomically with the successful reservation and emit one deduplicated PASSIVE-FLAG. A second request cannot reuse it. Route changes to hard ceilings, spend authority, IAM or irreversible deletion to the owner.

Use the existing controller through AP-7 and P4. A capacity retry rechecks demand. Never replay a spent schedule slot. Only a proven `deferred_no_launch` may reopen under the controller's fence. Include adopted, private and uncertain jobs in applicable controller caps. Keep task order and permits with dispatch. Record the machine reference beside the existing permit without changing its schema.

Once the fixed path is proven, the existing controller can request up to the smallest of uncovered ready demand, remaining lane slots, parent limits, affordable leases and safe fleet supply. Offer one slot per waiting lane before a second, oldest ready request first. Use the existing queue and reconcile on a release or verified decision. No continuous per-machine polling on boards.

## Cutover and reversal

With Fleet Operations identify the actual deployed reservation writer, its durable backing store, enforced entry points, reviewed deployment source and rollback owner. If absent, MQ-3 must deliver this path before qualification. Include direct [calibration launches](../../../otto/calibration/ec2.py), operator starts, attach and restart in the writer inventory. Standalone hosts share physical and cost limits. They cannot silently become managed capacity. Verify every managed use passes admission or is disabled. Verify protected history, import known incumbents, quarantine disputed rows, count uncertain supply and fence old writers before enabling a new path. Reconcile deployed controller and infrastructure template drift. The [fleet baseline](../../../deploy/aws/fleet-baseline/README.md) is archived evidence. Test the [task adapter's host-wide stop](https://github.com/banodoco/otto/blob/46347609e50690c4fe07a4405dba05fd58659ab2/deploy/aws/driver/ec2_task_driver.py) and [orphan handling](https://github.com/banodoco/otto/blob/46347609e50690c4fe07a4405dba05fd58659ab2/deploy/aws/host-ops/handler.py) against shared and reassigned machines.

Compare read-only decisions first. Run the smallest authorized Lead trial, then one delegated lane. Use the accepted P4 authority for any live controller transfer. On rollback pause new starts, preserve receipts and existing work, reconcile every allocation and restore a single writer. Recovery, authorized cleanup and visibility must still work when new starts are denied.
