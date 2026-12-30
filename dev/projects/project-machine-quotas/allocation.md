# How a project gets a machine

[Plan](plan.md) · [Task order](tasks.md) · [Pilot decisions](inputs.md#owner-decisions)

## Start with a fixed limit

An operator sets a role allowance in trusted Fleet configuration. The workspace names who may ask, what scope they cover and where to escalate. The service verifies the caller, role, assignment revision and scope against current authority. Never accept those facts from a prompt, host label or editable checkout.

The following numbers are proposed pilot settings. They have no effect on existing authority or live AWS.

| Requester | Eligible scope | First version |
| --- | --- | --- |
| Lead | Approved work in the Lead's release or workspace, including a lane still awaiting its orchestrator | Up to two held project machines in the target lane, shared with the orchestrator |
| Orchestrator | Its own current lane, once delegated | Up to two held project machines in that lane, shared with the Lead |
| Manager, dispatcher, worker or helper | An existing assignment under its own permit | Zero independent provisions. Dispatch and use of authorized capacity remain separate |
| Chairman | A verified request from a lower role | No extra slot in the first version. Later, one temporary exception inside the owner's limits |
| Owner | Trust, budget and hard ceilings | Sets and revokes the envelope outside the agent-editable repository |

Keep the ordinary limit configurable by role. Compare the total held for the target lane with the **requesting role's limit**. Never sum limits. With one Lead-created allocation and one orchestrator-created allocation, a third request by either waits. Test unequal limits too. A lower limit restricts the next grant without evicting current work. A separate workspace cap prevents a Lead multiplying capacity across lanes.

Bind the scope to stable workspace and lane identities. Use the approved project run and a policy-defined slot as the unique demand key within a workspace. Start with one slot per project run. Revalidate the lane if the project moves. A new requester, generation, alias, session or stated purpose cannot mint a second slot. One lane appointment may span projects and outlive its first host project. Keep the controller infrastructure in its own approved pool and account for its costs.

Start with a fixed medium class mapped through the [existing host profile](../role-appointments/inputs.md#size-resolution-and-evidence), a proposed two-hour lease and a finite owner-set lifetime, machine-hour allowance and storage bound. Fail closed on unknown identity, policy, budget or incomplete inventory. An increase in spend still requires verified existing authority. Missing quota, a generic permission or a self-declared role supplies none.

## One decision from preview through release

1. **Inspect.** Use a genuinely read-only provider and registry reader. Compare trusted assignment, project readiness, incumbent grants and independent inventory, including incomplete pages and provider-only hosts. Report custody, capacity, price or hours, next wake, expiry, cleanup owner and the exact missing action. Never create an appointment, reservation or message during preview.
2. **Resolve.** Only approved runnable work creates demand. A project waiting solely for a machine qualifies. Exclude unapproved work, drafts, paused runs, blocked dependencies, finished runs and existing coverage. The Lead can request a first allocation before the receiving orchestrator exists. Require the caller's authority now. Return a current matching allocation on replay.
3. **Reserve.** The shared appointment authority owns assignment version and durable intent. Fleet owns physical leases and budgets. Join them with one operation ID. Under Fleet's authoritative write, recheck the holder, policy, eligible demand, unused role allowance, lane, release and workspace headroom, safe supply and budget. Atomically reserve the allocation and full bounded cost before any billable effect. Two different requests racing the last slot must have one winner. Persist the provider token before launch.
4. **Select.** Prefer compatible, positively released capacity after checking custody, health, pending work, scheduled jobs and data. A released machine already counted in the provider pool can be reused at the physical cap. Only a new instance needs a new provider slot. Keep unknown, reserved, booting, active, stopped-but-held, uncertain and draining allocations charged until a verified disposition. Track retained storage after release.
5. **Launch.** Stage the verified private brief and pinned checkout, confirm the authority version again, and require role redemption, a first STATUS and a wake for recurring work. Keep host readiness, role status and actual task start distinct. Enforce the same checks on every managed entry path, including operator attachment, restart, extension, replacement and reassignment. Preserve standalone, unmanaged operator use.
6. **Recover.** On an uncertain result reconcile the same intent and provider token. A timeout cannot release a slot. If a host boots but its role fails, preserve work, prevent new admissions, bound the expense and report who must recover it. Never replay a stale holder after transfer. Keep the lane's other roles running.
7. **Retire.** Drain, verify recoverable evidence off-host and release only the completed assignment. A verified transfer moves the charge exactly once. Require explicit authority for destructive disposal of an exclusive host and disk. Protect shared hosts and local computers. Expiry blocks further grants and renewals. It does not confer deletion rights. An independent watcher enforces approved time bounds. Escalate unresolved cleanup even when new starts are paused.

Retain a private lifecycle record of the operation, policy and grant versions, accountable scope, holder, provider identity, machine class, reservation, start, lease, handoff, stop, termination, surviving resources and costs. Preserve a redacted history after a machine leaves active inventory. CLI, Pulse and the existing boards should refer to the same evidence. Keep one allocation record and one appointment authority.

## Add exceptions and automatic demand later

When the ordinary allowance is exhausted, show whether the binding limit is the role, fleet, budget or readiness. Only the role limit can trigger a Chairman request. Require owner delegation first. Bind an independent decision to one eligible lower role, workspace, lane, project run, request, size, duration, cost and policy version. Prevent self-approval and stacking. Allow at most one extra allocation in a lane within every hard ceiling. Expiry restores the ordinary rule.

Approval retries the original request. A failed readiness check leaves the grant unused until expiry. Consume it atomically with the successful reservation and emit one deduplicated PASSIVE-FLAG. A second request cannot reuse it. Route changes to hard ceilings, spend authority, IAM or irreversible deletion to the owner.

Once the fixed path is proven, the existing controller can request up to the smallest of uncovered ready demand, remaining delegated slots, shared limits, affordable leases and safe fleet supply. Offer one slot per waiting lane before a second, oldest ready request first. Use the existing queue and reconcile on a release or verified decision. No continuous per-machine polling on boards.

## Cutover and reversal

Inventory legacy clients and visible and missing resources. Verify protected history, import known incumbents, quarantine disputed rows, count uncertain supply and fence old writers before enabling a new path. Reconcile deployed controller and infrastructure template drift. The [fleet baseline](../../../deploy/aws/fleet-baseline/README.md) is archived evidence. Test the [task adapter's host-wide stop](../../../deploy/aws/driver/ec2_task_driver.py) and [orphan handling](../../../deploy/aws/host-ops/handler.py) against shared and reassigned machines.

Compare read-only decisions first. Run the smallest authorized Lead trial, then one delegated lane. Use the accepted P4 authority for any live controller transfer. On rollback pause new starts, preserve receipts and existing work, reconcile every allocation and restore a single writer. Recovery, authorized cleanup and visibility must still work when new starts are denied.
