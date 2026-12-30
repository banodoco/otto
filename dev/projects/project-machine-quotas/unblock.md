# Start the two waiting projects

[Plan](plan.md) · [Tasks](tasks.md) · [Authority and decision record](inputs.md)

The [Lead report](https://github.com/banodoco/otto/issues/174#issuecomment-8225272781) on 30 December 2026 records both launches waiting for operator help. Recheck the boards and task refs before acting. If the work has moved, verify the existing receipt and skip the corresponding launch. The two procedures below track delivery by the existing owners. Never create competing assignments here.

## Notify Otto Lead immediately

Treat each cleared launch blocker as a milestone in its own right. The assigned operator owns delivery to [Otto Lead on #174](https://github.com/banodoco/otto/issues/174) until the receiving role explicitly takes it over. Do this during the handoff, before waiting for a worker result, a scheduled check-in, the other launch or the quota pilot.

1. **Ready to start.** Once the machine, lease, correct role bindings and installed start path are verified, post the redacted receipt once on the owning lane board. For Workspace Practices use [#1237](https://github.com/banodoco/otto/issues/1237#issuecomment-8213226267) and verify that the WOP-1 dispatcher can proceed. For Role Appointments use [#175](https://github.com/banodoco/otto/issues/175) and verify the AP-1 manager path. A booted host with a missing binding is still blocked. Report that specific gap, responsible person and next check instead.
2. **Immediately send one linked STATUS to Otto Lead on #174.** Follow the [board format](../../../guidance/workstreams/boards.md#message-format) for the current run. Reference the original request, link the lane receipt and name the next actor, action and expected check-in. For example, “Workspace Practices unblocked. Machine and both sessions verified. Assigned dispatcher to start WOP-1. First worker receipt pending.” Use the returned permalink as the milestone in the owning task evidence and link it from the corresponding MQ-0 card on adoption.
3. **Prove the start separately.** Link the actual task claim, live check-in and work evidence in the owning history. Include the link in the next Lead report. If dispatch fails or the binding lapses, immediately report the changed blocker against the same handoff. Keep the delivery card open until the work and the Lead notification are verified.

Use one unique message ID per logical update. Reconcile an existing receipt or lost response before sending. If publication fails, preserve the pending notice and retry delivery only. Never repeat a launch or hold an otherwise authorised dispatch for a lost status post. If already underway, link the real start and supply only a missing report.

## Shared operator check

The [standing decision](https://github.com/banodoco/otto/issues/174#issuecomment-8206695931) applies to Otto Lead only. Identify a named authorized operator with a working launch, session staging, recovery and cleanup path. Verify the current assignments, grants, pending requests, actual fleet ceiling, budget, leases and custody. Resolve which pool the three-host limit in the original requests covered. Archived limits and a count of running instances cannot establish remaining capacity.

Check ownership, active and scheduled work, shared services, dirty state and recoverable evidence before any reuse. Preserve uncertain machines. Use the [safe reuse rules](https://github.com/banodoco/otto/issues/174#issuecomment-8210577461). Record one durable request and one cleanup owner for each authorized launch. Bound cost and verify independent expiry before spending. A job timeout alone cannot stop a machine. Return only redacted references on shared boards.

If nobody can run the approved operation, Otto Lead names the missing capability and secures an explicit handoff to the owner or a designated Fleet operator. That operator restores or installs the approved launch path at its actual destination under the existing change controls. Verify access, staging, recovery and cleanup there, then complete the same request. Link any shared repair once from both affected cards. If authority or access is missing, keep the affected card blocked with the responsible person and next check. Never claim clearance on a referral alone.

Take the first request that is ready. Run both independently if capacity permits. Use the existing operator path while the quota service is built. Never grant a generic AWS credential to a role.

## MQ-0A · Role Appointments

[Operator request](https://github.com/peteromallet/2nd-Renaissance-Man/issues/22#issuecomment-8207001160) · [AP-D1 and AP-D2](../role-appointments/inputs.md#owner-decisions)

1. The Lead and #175 check for an existing allocation or AP-1 claim and reconcile the recorded base with current main. Preserve path reservations. Prepare the dedicated, time-bounded medium EC2 Codex manager, brief, continuation and cleanup under AP-D1.
2. Obtain the authorized operator's launch receipt before the AP-1 claim. Record the allocation, expiry, accountable holder, wake and recovery references on [#175](https://github.com/banodoco/otto/issues/175) and [notify the Lead](#notify-otto-lead-immediately). Verify the first manager STATUS and AP-1 claim against the same revision. Keep AP-D2 held.
3. If an operator cannot be reached, propose a narrow amendment to AP-D1 for AP-1 only on a separate approved local controller. The owner must accept it in the governing records before use. Confirm the original request is cancelled or fenced, check the holder and preserve the existing file restrictions. Never use #175's own host. Require an explicit transfer before any later EC2 start. No automatic fallback.

**Done when** the authorized path is actually installed or provisioned, the manager has checked in and AP-1 has a verified claim and initial work receipt. Link the evidence, #174 milestone and cleanup owner. A request to an operator leaves the card open.

## MQ-0W · Workspace Practices

[Start decision](https://github.com/banodoco/otto/issues/174#issuecomment-8208927328) · [Lane launch checks](../../releases/organisations/briefs/workspace-practices.md#run-start-and-limits) · [Operator request](https://github.com/peteromallet/2nd-Renaissance-Man/issues/22#issuecomment-8210740624)

**Immediate route.** The [existing handoff](https://github.com/banodoco/otto/issues/1237#issuecomment-8213226267) needs the owner or a designated Fleet operator with an actual provisioning path. Keep that request. Confirm one operator has accepted it and can stage, recover and retire the host. If the route is unavailable, redirect that same operation to a verified replacement and prevent the prior route from acting. Report the missing capability and who can supply it. Neither another approval of WOP-D1 nor raising a quota installs the launcher.

1. The Lead verifies current main, one project membership, unresolved claims and both review stops. Confirm a working WOP-1 S route, proof destination, programmatic mode, current permit and exact trusted starter. Bind the real dispatcher and orchestrator sessions separately. The [dispatch example](../../releases/managed-workers/dispatch.md) cannot authorize an entrypoint.
2. **Repair the installed path where needed.** The [board directory](../../hosts/boards.json) already maps both the lane and project to #1237. The earlier [guard](../../../scripts/dispatcher_guard.py) and [checkpoint reader](../../../scripts/lane_checkpoint.py) omit this pair. Identify the actual running reader. If it needs changes, its owner delivers and installs the smallest reviewed fix, sharing one #1237 read position alongside #174. Record the approved command, version, assignment, generation, permit and route in the accepted binding. If no starter exists, supply and qualify one. Prove refusal for absent permit, stale holder or cursor and a substituted command. Preserve other lanes.
3. Check one safe allocation and independent authority for the two roles. Verify private brief staging, digest and a cleanup watcher. Two ordinary jobs under a shared OS identity cannot prove separation. If isolation is unavailable, obtain an accepted placement using a separate authorized control session for the orchestrator and one machine for the dispatcher. Never borrow Templates sessions or grants.
4. Verify the addressed [#1237](https://github.com/banodoco/otto/issues/1237) board round trip. Verify WOP-D3 on trusted main and record the actual Run start in the [owning inputs](../workspace-operating-practices/inputs.md) when authorised. Return the binding and lease receipt on #1237 and [notify the Lead immediately](#notify-otto-lead-immediately). Only the assigned dispatcher starts WOP-1, alone. Preserve the review limits, SW-11 deferral and each receiver's own cutover.

**Done when** the installed starter has admitted the authorized attempt, a live worker has checked in and the WOP-1 receipt matches the accepted base and holder. Link the #174 milestone and proof of any repair at its real destination. A proposed fix, booted host or role acknowledgement alone leaves this card open.
