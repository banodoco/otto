# Inputs — Project machine quotas and self-service allocation

[Plan](plan.md) · [Tasks](tasks.md)

## Planning evidence

**Scope decision:** On 30 December 2026 the owner asked in the originating Codex conversation to create and push this Otto project, include delivery of the immediate unblock and put a basic role quota in the first implementation. Start with fixed concurrent ownership. The proposed numbers, delegation, live rollout and any alternative to AP-D1 remain decisions.

**Prior art:** The [Lead](https://github.com/banodoco/otto/issues/174#issuecomment-8223548642) reports both operator handoffs stalled after [the Chairman's rerouting](https://github.com/peteromallet/2nd-Renaissance-Man/issues/22#issuecomment-8212642278). The [operator client](../../../deploy/aws/driver/README.md) can manage machines. [Role Appointments](../role-appointments/inputs.md) owns shared assignment and claim. [Standing Permissions](../standing-permissions/inputs.md) owns the rules. None of these alone reserves delegated machine capacity. See the [baseline](#what-was-verified).

**Approach:** Reuse the existing role vocabulary, registry, permission decision, appointment authority and controller. A client-side tally of mutable lease owners loses assignments. A separate pool for the Lead duplicates lane capacity. A literal machine for every project would allocate for drafts and dependencies. The owner asked to count concurrent machines and allow Leads to equip orchestrators. This revision proposes fixed limits on the [target scopes](allocation.md#start-with-a-fixed-limit) and delegated requests. The proposed twelve per orchestrator remains an option for a later trial.

**Challenge:** GPT-6.3 Astra at maximum reasoning reviewed the original two-machine proposal before filing. RS1 must review the target limits, replacement and delegation refinements against the implemented contract. The first read required independent launch paths, a verified dispatcher binding, safe session isolation and shutdown, protected ceilings, one shared slot identity and migration fences. The revised proposal was accepted for planning. Its final clarification is included in [the exception transaction](allocation.md#add-exceptions-and-automatic-demand-later). This review used source evidence, with live deployment still unverified.

**Taste / UX check:** At MQ-1 use the T route to ask whether a first-time operator can distinguish waiting for permission, waiting for a machine, booted without a holder, working and pending cleanup. Require the next action and accountable role for each case. This advisory read consumes no delivery round.

**Proof and limits:** Require the [two launch receipts](unblock.md), [fixed-quota and recovery tests](tasks.md), an independently verified trial and rollback. Distinguish the old operator launches from qualification of the new service. Existing assignments, review stops, spending decisions and receiving-owner holds survive.

**Review rounds:** One independent contract review at RS1 after MQ-1 and one integrated review at R, each limited to one round on the review route with linked verdicts. [Registration #1289](https://github.com/banodoco/otto/pull/1289) follows the [standing decision](https://github.com/banodoco/otto/pull/1215). The planning critique consumes neither.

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
- [ ] [actor: owner, blocks: task:project-machine-quotas/MQ-7, status: open] MQ-D2 — Select the pilot workspace, authorized assignments and delegations, applicable workspace, release and lane ceilings, paid qualification venue, size, lifetime, machine-hour and storage ceilings, cleanup policy and rollback owner. Recommend Otto Dev, one medium class, two-hour renewable leases up to a finite total and two shared project machines per lane. Keep AP-D2 and provider authority separate.

## Optional live exception

**MQ-D3** applies only to enabling the [one-slot extension](allocation.md#add-exceptions-and-automatic-demand-later). It is off by default. A request to turn it on needs a recorded owner decision naming the eligible rule, lane, ceiling, expiry and grant authority. An absent or negative decision keeps exceptions disabled and requires proof of refusal. Neither fixed-limit qualification nor closure depends on enabling it.

## Source identities

The planning base is [Otto main at 46347609](https://github.com/banodoco/otto/tree/46347609e50690c4fe07a4405dba05fd58659ab2). The project was created with the [workspace pin](https://github.com/banodoco/otto/tree/fb38a210786d5c8293cb13bed00c1dfb4333950e). Target Otto main and preserve the existing pin. Refresh the implementation base and reservations at assignment.

The standard project template reports Otto 0.8.0. The source digests below identify its inputs.

- Otto package: templates/standard/template.toml; UTF-8 text sha256 831aa581b8e493a91cccab7ff5ef19f7e841c95b38287158a1a85c6136658bdf
- Otto package: templates/project/plan.md; UTF-8 text sha256 ef74571b928c1259992118ae9240ab691cf166142a41fd3cfc578f338a179577
- Otto package: templates/project/inputs.md; UTF-8 text sha256 49a35b68d218322cb7c7b623281190ec8a874af72891f472ff9fa5a09c17e268
- Otto package: templates/project/tasks.md; UTF-8 text sha256 92efe5a0089d7a070efa9ea8eeb0d34f0a3f3443d42daab29af1f297863d64e1

## References

[Owner's Lead permission](https://github.com/banodoco/otto/issues/174#issuecomment-8206695931) · [Activation conditions](unblock.md) · [Allocation policy](allocation.md) · [P4 tasks](../p4-headless-runtime-and-relay-boundary/tasks.md) · [Retirement](../../releases/managed-workers/retirement.md)
