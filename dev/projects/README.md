# Projects

Read the [strategy](../strategy.md) for direction and the [release order](../releases/README.md#release-order) for priorities. Each project owns its plan, decisions and task progress. Lane briefs assign projects to releases without copying tasks or changing their IDs.

## Release-based delivery

### Dispatch mechanism

The [active release](../releases/dispatch-mechanism.md) connects two lanes. Their [shared dependencies](../releases/dispatch-mechanism.md#joins-between-lanes) identify which changes must land on Otto main first.

| Lane | Project | What it provides |
| --- | --- | --- |
| [Transitions and dispatch](../releases/dispatch-mechanism/briefs/transitions-and-dispatch.md) | [Declared transitions](declared-transitions/plan.md) | Guarded commands, a shared state reader for dispatch and safe writes for boards. |
| Transitions and dispatch | [Task dispatch and flow](task-dispatch-and-flow/plan.md) | One dispatcher per lane admits work within capacity and tracks who holds each task and who acts next. |
| [Boards and hosts](../releases/dispatch-mechanism/briefs/boards-and-hosts.md) | [Agent hosts and boards](agent-hosts-and-boards/plan.md) | Checked messages, session wakeups, shared schedules and host health for dispatch. |
| Boards and hosts | [Declared workspace shapes](declared-workspace-shapes/plan.md) | Fields, links and tables for record templates, tested against development and marketing records. |

### Consumer adoption

[astrid-dev adoption](astrid-dev-adoption/plan.md) runs in astrid-dev's own releases from Release 18. It covers the released foundation and contribution automation. Each [dispatch command family](../releases/dispatch-mechanism.md#adoption) runs alongside its predecessor for at least a day of slots. Resolve differences and test reversal before switching. SW-9 owns the single release and lane workflow adoption (AD-4).

### Organisations from Otto

The [templates lane](../releases/organisations/briefs/templates.md) has prepared the first contracts for [Organisations from Otto](../releases/organisations.md). Implementation waits for D1 and the [required changes on main](../releases/organisations.md#joins-with-the-dispatch-mechanism).

- [Organisation templates](organisation-templates/plan.md) provide an empty base and optional pinned templates. TM-5 connects each role and parent procedure to the applicable guidance. Two workspaces sharing a pin must preview an upgrade and retain local choices. Marketing tests the mechanism outside software development.
- [Software development template](software-development-template/plan.md) packages shared engineering procedures, including [how a lane acts on a plan change](software-development-template/plan.md#changing-an-active-plan). Prove them in Otto dev, then demonstrate a complete release from a fresh workspace using the installed package alone. Consumer owners control adoption.
- [Structured sense-checks](structured-sense-checks/plan.md) is **queued third** on the lane, behind every open `R1` correction and `T1`, and is not started. It gives a sense-check a declared durable record, a typed target and one reusable question set, and runs the whole idea-to-queued-project loop from a single shared idea. Two sense-checks hold the folded contract in its [evidence](structured-sense-checks/evidence/sense-check-astra-opus.md).

### Workspace delivery

The [workspace delivery release](../releases/workspace-delivery.md) closed with Otto v0.4.0. Its [lane](../releases/workspace-delivery/briefs/workspace-delivery.md) delivered the [inherited foundation](complete-workspace-foundation/plan.md), [release and lane delivery](release-lane-delivery/plan.md), [contribution automation](contribution-automation/plan.md) and [change-aware validation](change-aware-validation/plan.md). CI-5S and CI-5T remain in the [validation backlog](change-aware-validation/tasks.md).

## Queued follow-up

[Fleet operations](../releases/managed-workers/briefs/fleet-operations.md) groups [managed worker startup](managed-worker-startup/plan.md), [shared GitHub reads](shared-github-reads/plan.md), [main and subagent log backup](session-log-backup/plan.md), [session history and recovery](session-history-and-recovery/plan.md), [managed worker retirement](managed-worker-retirement/plan.md), [AWS worker environment](aws-worker-environment/plan.md) and [Astrid Dev implementation and qualification](fleet-qualification/plan.md). The [release](../releases/managed-workers.md) uses Astrid as the first integration case. Adoption stays in the consumer release.

**[Workspace environments](workspace-environments/plan.md)** asks whether a particular machine can run the assigned work. Compare the host, skill and template evidence before building anything. The [Astrid handoff](astrid-dev-adoption/plan.md#environment-handoff) records which parts can move today and which must stay local. No release or lane is allocated.

**Queued.** [Interoperable packs and Semantic PRs](interoperable-packs/plan.md) would let any workspace pin, select and share interoperable packs that carry declared tools, checks and perspective-driven Semantic PRs, with `packs/desloppify/` as the flagship example pack. It waits on `#134` and `#135` and on the owner's allocation decision.

**Queued.** [Model allocation and cross-workspace transfer](model-allocation-and-transfer/plan.md) extends the optional `model-allocation.yaml` sidecar and `otto routing` CLI ([PR #568](https://github.com/banodoco/otto/pull/568)) across new-workspace templates, custom task-type routes, managed permit `allocation_sha256` pinning, automatic quota/downgrade cooldown capture, `personal-relay`, `astrid-dev`, and `otto calibrate`. It waits on PR #568 merging and on the owner's allocation decision.

**Queued.** [Workspace runtime and coordination](workspace-runtime-and-coordination/plan.md) gives a workspace one declared home for the repositories it spans and the runtime that prepares them, and puts live claims and spent delivery receipts on a durable Git coordination ref so silence never reclaims a live job — Git owns intent and durable decisions, Otto owns execution invariants, and the relay owns fleet discovery and placement. It waits on the owner's allocation decision and a lane brief.

**Proposed.** After the shared template proves itself, [independent organisation templates](independent-organisation-templates/plan.md) would demonstrate a locally authored template and a fork that works without its original template. The [programmatic dispatcher proposal #304](https://github.com/banodoco/otto/pull/304) and [bounded autonomy draft #287](https://github.com/banodoco/otto/pull/287) are separate draft PRs. The [approved development handoff](https://github.com/banodoco/otto/issues/174#issuecomment-7652672524) uses the installed dispatcher while its upstream PR remains open. Neither draft adds a project to the current lane queues.

**Queued.** [Organisational communication](organisational-communication/plan.md) helps a new role holder find outstanding questions and reply on the right board. [Try two exchanges offline](organisational-communication/first-turn.md) or [see how Boards, Dispatch and Runtime fit together](organisational-communication/evidence/coverage.md). The first proposed change is a read-only view in the existing brief. Runtime owns reachability and wake behaviour.

**Queued.** [Actor agenda](actor-agenda/plan.md) would give one actor one read of everything it currently owes: a stored `Charge` (`terminal` or `standing`), a derived `Trigger` (`clock`, `signal` or `message`) and an `Obligation` that is never stored but adapted from the released role queues. `otto agenda --as <actor> [--json]` is a read filter and never a credential; `otto discharge` drafts evidence and cannot clear anything; the OMP extension stays read-only. It sits above [task dispatch and flow](task-dispatch-and-flow/tasks.md)'s `TD-6b` and the `#610` `OC-3` reader without absorbing either, and stays unallocated until the owner records `AG-D1` — [the folded Opus 5.5 and Astra design](actor-agenda/evidence/sense-check-opus-astra.md) is the record.

**Deferred.** [Workspace management](workspace-management/plan.md) would show due and blocked work across workspaces. [Guided organisation design](guided-organisation-design/plan.md) would help a team choose a structure from its actual work. External template distribution remains deferred as [TM-6 in organisation templates](organisation-templates/tasks.md).

**Superseded.** Declared workspace shapes replaced [declarative workspace modelling](declarative-workspace-modelling/plan.md) and [milestones and calendar](milestones-calendar/plan.md).

## Project records

Create one directory per project with a stable lowercase kebab-case name before linking a gap to it. Copy the [plan](templates/project/plan.md), [inputs](templates/project/inputs.md) and [tasks](templates/project/tasks.md) templates there. Keep drafts and evidence alongside them and link to them from the relevant record.

Set the plan's Status field to `active` for active work. Under `## Owner decisions` in `inputs.md`, use one top-level `- [ ]` item per open decision. Record the choice, date and evidence on that item and mark it `- [x]` when resolved. Refresh the workspace's now view after updating project records.
