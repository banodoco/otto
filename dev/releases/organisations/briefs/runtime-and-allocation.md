# Lane brief — Runtime and allocation

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-lane-runtime-and-allocation; sources: release, lane and project records. Do not edit. -->
[Strategy](../../../strategy.md) · [Organisations from Otto](../../organisations.md) (active) · [Action-first role check-ins](../../../projects/action-first-role-checkins/plan.md) · [Model allocation and cross-workspace transfer](../../../projects/model-allocation-and-transfer/plan.md) · [Otto Hub Chat](../../../projects/otto-hub-chat/plan.md) · [Pulse resolutions](../../../projects/pulse-resolutions/plan.md) · [Declarable roles, check-ins and reminders](../../../projects/unified-role-schedules/plan.md) · [Workspace runtime and coordination](../../../projects/workspace-runtime-and-coordination/plan.md)
<!-- block:delivery-links:end -->

**Lane:** runtime-and-allocation

**Release:** [organisations](../../organisations.md)

**Status:** running

**State:** running under the owner's 19 December 2026 launch below. Check the [project queues](#projects-and-order) and board before assigning work. The initial landings are recorded in the [release timeline](../../organisations.md#timeline). No package is published, no consumer pin moves and no host is created by this launch.

**Go:** the owner's authorization of 19 December 2026 (`@peteromallet`: create the lane for `model-allocation-and-transfer` and `workspace-runtime-and-coordination`, and start cooking). It covers both projects, the owner decisions recorded in each project's `inputs.md`, and their reserved review rounds. Merging accepted cards to `main` is delegated to the Lead on green CI and recorded proof.

**Orchestrator:** `runtime-and-allocation-orchestrator` on [#590](https://github.com/banodoco/otto/issues/590), accountable for both projects.

**Dispatcher:** none — this lane runs one role. `runtime-and-allocation-orchestrator` holds direct `GO` and bounded-worker dispatch authority: dispatch bounded subagent/worktree workers, verify them independently on a clean checkout, open linear zero-merge-commit PRs to `main`, never write a card by hand. The binding is recorded once in `dev/pulse-reviews.toml` ([ruling](https://github.com/banodoco/otto/issues/590#issuecomment-8208261095)).

**Reviewer:** a fresh Codex Astra session, independent of the authors, for the reserved `RS1` and `R` rounds only. One round per project.

**Board:** [#590](https://github.com/banodoco/otto/issues/590). The [Lead](https://github.com/banodoco/otto/issues/174) coordinates all lanes. Use run `otto-organisations-2026-12` and preserve signed handoffs.

**Host and schedule:** one `t3.medium` AWS worker host, `cron 45 * * * *`, a 25-minute pass each hour at `:45` (that is, `:45`–`:10`). It never overlaps the `:15` lanes, which own their own minute. The relay binds the actual session; this brief names no account, host ID or credential.

This brief is the orchestrator's master document: current state only. The [release master](../../organisations.md) owns scope, joins, milestones and qualification; each project pack owns its scope, decisions and cards. Procedure is in the [bootstrap](../references/astrid-execution.md).

## Outcome

A workspace declares its models, rails and task types once, in data, and every reader — programmatic dispatcher, rendered brief and semantic guidance — agrees on one frozen, admitted decision that fails closed when a rail is unavailable or a hash disagrees. The same workspace declares its repositories and runtime setup once, and its fleet controllers, relays and sweeps consume those declarations instead of hardcoding them. Live claims, spent receipts and 60-minute Lead custody leases live in one durable Git coordination ref that a host move or a lost push cannot silently reclaim; every `HOLD` is accounted for; and each host consumes one declared schedule instead of a hand-maintained slot table.

Two projects deliver this. **[Model allocation and cross-workspace transfer](../../../projects/model-allocation-and-transfer/plan.md)** replaces the static prose rubric with one declarative inventory and a frozen admission contract that transfers cleanly into new workspaces. **[Workspace runtime and coordination](../../../projects/workspace-runtime-and-coordination/plan.md)** gives the runtime a declared repository/setup contract, a durable Git coordination ref and canonical review accounting. A workspace that declares nothing keeps today's behaviour and selects nothing.

## Projects and order

| Project | Starts when | Branch |
| --- | --- | --- |
| [Model allocation and cross-workspace transfer](../../../projects/model-allocation-and-transfer/plan.md) · [tasks](../../../projects/model-allocation-and-transfer/tasks.md) | Verify the [merged repairs and controller amendment](../../../projects/model-allocation-and-transfer/inputs.md#controller-amendment). Start MA-6 on the in-repo controller, then qualify shared software routing. Astrid placement holds MA-7b and final closure only. | `runtime-and-allocation/<card>` from main |
| [Workspace runtime and coordination](../../../projects/workspace-runtime-and-coordination/plan.md) · [tasks](../../../projects/workspace-runtime-and-coordination/tasks.md) | [PR #583](https://github.com/banodoco/otto/pull/583) landed the plan. WR-1 supplies the runtime contract. Its RS1 review gates both WR-2 and WR-4. WR-3 and WR-5 can proceed independently on their own assignments. R requires all nine cards. | `runtime-and-allocation/<card>` from main |
| [Otto Hub Chat](../../../projects/otto-hub-chat/plan.md) · [tasks](../../../projects/otto-hub-chat/tasks.md) | Lead placement [#590/7936723963](https://github.com/banodoco/otto/issues/590#issuecomment-7936723963) (recorded here per [inputs](../../../projects/otto-hub-chat/inputs.md#reconciled-findings-hc-2)). `HC-4b.1`–`HC-4b.6` landed and `HC-1`/`RS1`/`RS2`/`HC-2` are reconciled; `HC-4c.1` and `HC-4c.3` are Otto-side and proceed now, as does the **minimum `HC-3`** offline contact resolver (`HC-2` ticked, no live credential required). Only the live-release cards wait on grants (Hub write/PR, AWS staging, private Railway, coordinator identity) and on the `P4-2` coordination adapter (`HC-4c.2`). | `runtime-and-allocation/<card>` from main |
| [Declarable roles, check-ins and reminders](../../../projects/unified-role-schedules/plan.md) · [tasks](../../../projects/unified-role-schedules/tasks.md) | **Active — `URS-1` dispatching.** The owner's placement ruling ([`#174/8246032658`](https://github.com/banodoco/otto/issues/174#issuecomment-8246032658), 31 December 2026) decides `URS-D1` (the next eligible pull inside `WIP ≤ 8`, no displacement) and the recommended `URS-D2` defaults. `URS-2` to `URS-4` wait on `URS-D4`, `URS-D3` and `URS-D5`; schedule-reader custody is reconciled against `WR-4` and `HC-4b.5` before either is edited. | `runtime-and-allocation/<card>` from main |
| [Action-first role check-ins](../../../projects/action-first-role-checkins/plan.md) · [tasks](../../../projects/action-first-role-checkins/tasks.md) | **Placed — `RC-1` and `RC-2` ready.** The owner's ruling of 2 January 2027 ([`#590/8306008697`](https://github.com/banodoco/otto/issues/590#issuecomment-8306008697)) places the pack here and records that nothing further is awaited before a start. `RC-1` and `RC-2` start independently; `RS1` gates `RC-3`, which owns the one composer writer; `R` closes over the combined head. `#176` stays paused. | `runtime-and-allocation/<card>` from main |
| [Pulse resolutions](../../../projects/pulse-resolutions/plan.md) · [tasks](../../../projects/pulse-resolutions/tasks.md) | **Placed — `RES-1` only.** The same ruling places the pack here and allows `RES-1` (isolated fixture plus its `RS1` review) to start. `RES-2` to `RES-4` stay held until `RES-1` is accepted and the custody transfer for the six Pulse and reviews modules is recorded on [#590](https://github.com/banodoco/otto/issues/590); [#1243](https://github.com/banodoco/otto/issues/1243) keeps single-writer custody and its park until then. | `runtime-and-allocation/<card>` from main |

**Branch policy:** `direct-to-main` — each card opens its own PR to `main` from an isolated `runtime-and-allocation/<card>` branch, cut from current `main`. A card writes no other branch. Integration takes each accepted, reviewed card from its PR.

**Sequence guards.** Card scope narrows, never widens, the owning project pack:

- **Verify the integration base.** Check [RT-3](https://github.com/banodoco/otto/pull/581) alongside the [MA-5 receipts](../../../projects/model-allocation-and-transfer/tasks.md) before relying on worker drain and replay handling together. A merge to a project branch alone does not establish that result. Check ownership before further changes to shared launcher or template paths.
- **Resume allocation.** Reconcile the original RS1 HOLD and five merged repairs, existing holders and trusted assignment on #590. The [orchestrator holds direct dispatch](https://github.com/banodoco/otto/issues/590#issuecomment-8208261095). Replace the external relay wait with the isolated MA-6 Lead override test. Confirm controller function custody with #175 and Fleet Operations before production edits. P4 retains its deployment decision and pin. Report the first worker’s identity, base and receipt or the exact remaining obstacle to the Lead.
- **Reuse the shared readers.** WR-1 builds on the [repository registry](https://github.com/banodoco/otto/pull/585). WR-4 consumes [the schedule reader](https://github.com/banodoco/otto/pull/578) after RS1. Verify both on the receiving revision.

Keep unrelated concerns out of this lane. Pricing, billing dashboards and credential-bearing endpoints stay out of the YAML; multi-machine shared cooldown storage stays deferred until centralized dispatch proves insufficient. Weighted CI shards stay in [change-aware validation](../../../projects/change-aware-validation/plan.md); auto-merge stays in [transitions-and-dispatch](../../dispatch-mechanism/briefs/transitions-and-dispatch.md).

## Queue

The cards in each project's tasks table are the queue. Do not copy them here.
- [Model allocation and cross-workspace transfer tasks](../../../projects/model-allocation-and-transfer/tasks.md)
- [Workspace runtime and coordination tasks](../../../projects/workspace-runtime-and-coordination/tasks.md)
- [Otto Hub Chat tasks](../../../projects/otto-hub-chat/tasks.md)
- [Action-first role check-ins tasks](../../../projects/action-first-role-checkins/tasks.md)
- [Pulse resolutions tasks](../../../projects/pulse-resolutions/tasks.md)

## Changing a plan

Use [Amend an existing plan](../../../../guidance/workstreams/amend-plan.md) on the current source. After a change lands, address the Runtime and allocation orchestrator once on [#590](https://github.com/banodoco/otto/issues/590) with the revision, affected IDs, changed waits and action due. At the next check-in reconcile each card branch against current `main` and report remaining discrepancies, who can clear each and what can proceed. The Lead verifies the result.

Before each grant, check the [difficulty reason](../../../../guidance/settings.md#default-execution-route), the current holder, the sequence guards above and the allowed paths. Preserve existing routes until an authorised decision changes them. Verify the task prerequisites and permitted scope against the installed controller. Never widen a card's scope without the owner's decision.

## How it runs

One orchestrator serves both projects and holds the lane's dispatch authority. No per-card managers, ChatGPT chats, browser relay or cloud workers for this lane.

| Role | Check-in minutes each hour | Responsibility |
| --- | --- | --- |
| `runtime-and-allocation-orchestrator` | `:45` | Read [#174](https://github.com/banodoco/otto/issues/174), [#590](https://github.com/banodoco/otto/issues/590) and both project boards. Recheck the sequence guards and permitted edits, reserve exact paths, issue one `GO` per card, resolve questions and prepare accepted slices as PRs. Reconcile decisions, confirm custody, launch at most one author per card, verify the task and merged heads, dispose of findings and integrate accepted work. |
| [release lead](../../organisations.md) | `:52` | Resolve cross-lane collisions and merge the qualified cards to `main`. |

Reconcile each card branch against current `main` before `GO`. Retain the original evidence and the spent review round. Preserve the existing holder on an interrupted attempt. Report pushed, tested and landed heads separately.

The lane's host and `:45` window are declared once, above. Reading this brief or changing a plan schedules nothing; the relay owns the session binding.

## Context

- **Decisions:** each project's owner decisions in its `inputs.md` — [model allocation](../../../projects/model-allocation-and-transfer/inputs.md#owner-decisions) and [workspace runtime](../../../projects/workspace-runtime-and-coordination/inputs.md). The model-allocation project carries a recorded Astra `plan_judgment` sense-check and its eleven dispositions; reuse them.
- **Reuse:** Otto's existing readers and seams — `otto/runtime/routing.py`, `otto/runtime/allocation.py`, `otto/runtime/brief.py`, `otto/runtime/launch.py`, `otto/managed_models.py`, `otto/config.py`, `otto/templates.py`, `otto/checks.py`, `otto/hosts/schedule.py` and the review-limit guard. No card adds a second runner, registry, ledger, message bus or approval.
- **Gaps this lane bridges:** [operational state reflects reality](../../../gaps/operational-state-reflects-reality.md), [workspaces carry generic code](../../../gaps/workspaces-carry-generic-code.md) and [a new organisation needs a copy](../../../gaps/new-organisation-needs-a-copy.md).
- **Procedure source:** the [bootstrap](../references/astrid-execution.md) until Otto's release and lane delivery are released.

## Cut line and coordination

- **Never slips:** the frozen admission/outcome contract (`MA-C`); the wheel-packaged opt-in transfer with its `allocation-valid` check (`MA-2`); the durable coordination ref for claims, custody leases and spent receipts (`WR-2`); canonical review-record accounting (`WR-3`).
- **Slips first:** Astrid-owned adoption timing, with final review held until its receipt. MA-7a has landed. MA-6 is an Otto controller change and has no external relay prerequisite.
- **Shared files:** `otto/runtime/{launch,routing,allocation}.py`, `otto/bootstrap/routing.py`, `otto/templates.py` and `otto/config.py`. Other lanes change these too — reserve exact functions on [#590](https://github.com/banodoco/otto/issues/590) and take collisions to the Lead. The sequence guards above name the known overlaps with [fleet-operations](../../managed-workers/briefs/fleet-operations.md), the templates lane and the live-improvement-loop landings.
- **A declared-nothing workspace observes no change:** both projects are opt-in. A workspace that selects nothing keeps today's behaviour.
- **CI:** shared with the other lanes. Stagger full runs; run targeted suites plus `otto --root dev check` on each card.

## Owner only

- The owner's go on this brief. It delegates merging accepted cards and project PRs to `main` to the Lead, on green CI and recorded proof.
- Owner decisions listed in each project's `inputs.md`.
- Turning auto-merge on for any repository.
- Package publication, consumer pins, and any change to `personal-relay` or `astrid-dev` (their owners land their own adoption PRs).
- Creating, resizing or retiring an AWS host, and any new spending, credential or permission.
- Scope or completion changes.

## Launch

1. Reuse [#590](https://github.com/banodoco/otto/issues/590). The Lead records the verified local OMP sessions, the coordinator checkout and the lane's role binding. Verify exactly one session schedule for the lane.
2. Fetch `main` and inspect both project branches. Confirm [`model-allocation-and-transfer`](../../../projects/model-allocation-and-transfer/plan.md) is on `main` (landed with [PR #569](https://github.com/banodoco/otto/pull/569)) and that [`workspace-runtime-and-coordination`](../../../projects/workspace-runtime-and-coordination/plan.md) has landed through [PR #583](https://github.com/banodoco/otto/pull/583). Verify task branches and existing holders before dispatch. Advance an unchanged ancestor by fast-forward only after the setup lands; preserve any divergent work and contact the Lead.
3. Post preflight evidence on [#590](https://github.com/banodoco/otto/issues/590). The orchestrator posts one scoped `GO` per card with the actual base SHA, route, evidence location, source pins and proof, and [checks freshness and identity](../references/astrid-execution.md#dispatch-mechanism-launch-checks) immediately before each launch. Record worker identity and actual start separately from `GO`.
4. For recovery, reconcile existing sessions, processes, logs, remote pushes and any review receipt before retrying. Do not use a new session to reset an allowance. Escalate an unresolved binding to the Lead.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| includes-project | project:model-allocation-and-transfer | included |
| includes-project | project:workspace-runtime-and-coordination | included |
| includes-project | project:otto-hub-chat | included |
| includes-project | project:unified-role-schedules | included |
| includes-project | project:action-first-role-checkins | included |
| includes-project | project:pulse-resolutions | included |
