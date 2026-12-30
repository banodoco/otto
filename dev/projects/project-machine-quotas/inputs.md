# Inputs — Project machine quotas and self-service allocation

[Plan](plan.md) · [Tasks](tasks.md)

## Planning evidence

**Scope decision:** On 30 December 2026 the owner requested an Otto plan covering both immediate unblocks and basic concurrent role quotas. The owner then requested usable allowances for the Chairman and Leads, personal consultation with the Lead at capacity, a shared register and an immediate [Lead board milestone](unblock.md#notify-otto-lead-immediately) on clearance. This supersedes the proposed automatic exception. This is planning authority only. Numeric limits, live grants, rollout and any alternative to AP-D1 remain decisions.

**Prior art:** The [Lead](https://github.com/banodoco/otto/issues/174#issuecomment-8225272781) reports both operator handoffs stalled after [the Chairman's rerouting](https://github.com/peteromallet/2nd-Renaissance-Man/issues/22#issuecomment-8212642278). The [operator client](../../../deploy/aws/driver/README.md) can manage machines. [Role Appointments](../role-appointments/inputs.md) owns shared assignment and claim. [Standing Permissions](../standing-permissions/inputs.md) owns the rules. None of these alone reserves delegated machine capacity. See the [baseline](#what-was-verified).

**Approach:** Reuse the trusted roles, appointments, permissions and Fleet writer. A tally of mutable lease owners loses assignments. Separate requester pools double-count the same host. Use [one reservation](allocation.md#start-with-a-fixed-limit) across all applicable target scopes. The Chairman consults the Lead on a shortfall. Only an authorised operator or role can apply their decision through protected controls. Fleet records all allocations. The [Hub register](register.md) shows a redacted view for our organisation.

**Challenge:** The earlier Astra Max reads called for independent launch paths, verified dispatcher binding, protected ceilings, one shared slot identity and migration fences. The simplicity review favoured reusing the existing board and controller paths. This revision moves integrated review ahead of paid use and drops the automated exception and scheduling work. No planning read certifies a deployed path.

**Taste / UX check:** Before implementation, ask a fresh reader on the plan_judgment route to challenge double charging, delegation, approvals and recovery. At MQ-1 and MQ-6 use T to have a first-time operator distinguish waiting for authority, capacity, binding, real work, stale publication and pending cleanup. They must find the accountable role, proof and next action without counting comments. These checks consume no delivery round.

**Proof and limits:** Require [both launch milestones and work receipts](unblock.md), [quota, recovery and register tests](tasks.md), an independently reviewed candidate, live qualification and rollback. Existing assignments, review stops, spending decisions and receiving-owner holds survive.

**Review rounds:** One independent contract review at RS1 after MQ-1 and one integrated review at R after MQ-5 and MQ-6, before MQ-7. Each is limited to one round on the review route with a linked verdict. [Registration #1289](https://github.com/banodoco/otto/pull/1289) is on main under the [standing decision](https://github.com/banodoco/otto/pull/1215). The original handoffs stay under their own authorisations.

**Run start:** Pending. Before MQ-1 require explicit scope and run authority for this project or a verified delegation covering both. The [standing placement list](../../strategy.md#approved-project-references) currently excludes this project. The Lead should identify the receiving lane, assigned holder, base, grant, proof venue, file ownership and budget before implementation. The [two authorized handoffs](unblock.md) can proceed in their owning projects independently of this registration. Reconcile their results on adoption. This filing does not assign a machine, activate a lane or lift any hold.

**Phase:** planning

## What was verified

- At the planning revision both projects had zero remote task refs. The review-limit check showed WOP-RS1, WOP-R, RS1 and R unused in their respective projects. [Workspace Practices](../workspace-operating-practices/inputs.md) still required actual session bindings and a recorded start. Recheck all live facts before acting.
- The [directory](../../agent/README.md) describes responsibilities. [Standing Permissions](../../../otto/permissions.py) has a trusted role vocabulary, a closed set of actions, escalation, expiring grants and numeric conditions. Otto Dev has no top-level permissions enrollment in [otto.toml](../../otto.toml). The source resolver selected packaged defaults. The [checked-in rules](../../.otto/permissions.toml) matched all 115 default role/action decision and notification pairs tested. Editing the file alone will not enroll the workspace.
- The default authorization roles are worker, orchestrator, lead, chairman and owner. Manager and dispatcher are delivery responsibilities. Require explicit trusted mappings, with zero independent provision by default. The generic fleet.lifecycle rule resolves to go even for a worker, while spend.commit resolves to owner_only. Neither establishes AWS access or an approved budget. A rule above its numeric range can stop matching. Fleet must enforce the hard limit independently of a fallback rule.
- The [archived controller](https://github.com/banodoco/otto/blob/46347609e50690c4fe07a4405dba05fd58659ab2/deploy/aws/fleet-baseline/controller/index.py) records reservations and mutable owner labels. Its list path can reconcile inventory and its active map discards terminated hosts. The current [role launcher](../../../otto/runtime/launch.py) can store a local grant before backend delivery. Prove a new effect-free preview against both behaviors. The initial fleet snapshot listed 24 running and 14 stopped, six missing owner labels. These counts establish no headroom or idle assignment.
- The [CLI](../../../otto/bootstrap/command_tree.py) defaults to manual lane mode and has no dispatcher role. The [workspace routes](../../model-routing.yaml) have no explicit dispatcher default. The example module in [managed dispatch](../../releases/managed-workers/dispatch.md) was absent in this checkout. Verify the approved installed path before deciding which reader needs repair.

## Owner decisions

- [ ] [actor: owner, blocks: task:project-machine-quotas/MQ-1, status: open] MQ-D0 — Approve scope, placement authority and an implementation start for this project or identify a verified covering delegation. This does not grant paid qualification or apply to either existing launch.
- [ ] [actor: lead, blocks: project:project-machine-quotas, status: open] MQ-D1 — Within approved scope accept placement and name the implementation holder. Recommend coordination with #175 and an explicit provider handoff from #422. Keep the initial launch work with the already assigned owners.
- [ ] [actor: owner, blocks: task:project-machine-quotas/MQ-7, status: open] MQ-D2 — Select the pilot workspace, enabled roles, assignments, delegations, applicable portfolio, workspace, release and lane ceilings, paid qualification venue, size, lifetime, machine-hour and storage ceilings, cleanup policy and rollback owner. Confirm the Hub owner's approved destination, audience, publisher and recovery contact before publication. Recommend Otto Dev, one medium class, two-hour renewable leases up to a finite total and two shared project machines in one lane. All illustrative limits, including twelve per orchestrator, remain unapproved. Keep AP-D2 and provider authority separate.

## Source identities

The revised plan uses [main after registration](https://github.com/banodoco/otto/tree/b9885cbd3703a8c97b6b4561392217450560bdd6). The original planning base is [Otto main at 46347609](https://github.com/banodoco/otto/tree/46347609e50690c4fe07a4405dba05fd58659ab2). The project was created with the [workspace pin](https://github.com/banodoco/otto/tree/fb38a210786d5c8293cb13bed00c1dfb4333950e). Target Otto main and preserve the existing pin. Refresh the implementation base and reservations at assignment.

The standard project template reports Otto 0.8.0. The source digests below identify its inputs.

- Otto package: templates/standard/template.toml; UTF-8 text sha256 831aa581b8e493a91cccab7ff5ef19f7e841c95b38287158a1a85c6136658bdf
- Otto package: templates/project/plan.md; UTF-8 text sha256 ef74571b928c1259992118ae9240ab691cf166142a41fd3cfc578f338a179577
- Otto package: templates/project/inputs.md; UTF-8 text sha256 49a35b68d218322cb7c7b623281190ec8a874af72891f472ff9fa5a09c17e268
- Otto package: templates/project/tasks.md; UTF-8 text sha256 92efe5a0089d7a070efa9ea8eeb0d34f0a3f3443d42daab29af1f297863d64e1

## References

[Owner's Lead permission](https://github.com/banodoco/otto/issues/174#issuecomment-8206695931) · [Activation conditions](unblock.md) · [Allocation policy](allocation.md) · [P4 tasks](../p4-headless-runtime-and-relay-boundary/tasks.md) · [Retirement](../../releases/managed-workers/retirement.md)
