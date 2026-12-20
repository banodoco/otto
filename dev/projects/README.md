# Projects

Read the [strategy](../strategy.md) for direction and the [release order](../releases/README.md#release-order) for priorities. Each project owns its plan, decisions and task progress. Lane briefs assign projects to releases without copying tasks or changing their IDs.

## Release-based delivery

**Placement review, 20 December 2026.** Follow the [release register](../releases/README.md#current-lanes) for the next handoff. The tables here answer where work belongs. A running lane can contain queued projects. A closed brief can have landed its work before a plan's status catches up. The project task table and landing evidence settle individual rows.

### Dispatch mechanism

| Lane | Projects and handoff |
| --- | --- |
| [Transitions and dispatch](../releases/dispatch-mechanism/briefs/transitions-and-dispatch.md) | [Declared transitions](declared-transitions/plan.md) and [Task dispatch and flow](task-dispatch-and-flow/plan.md) share the state reader. Follow the [consumer ruling](../releases/dispatch-mechanism.md#rulings) for the remaining Astrid rows. |
| [Boards and hosts](../releases/dispatch-mechanism/briefs/boards-and-hosts.md) | [Agent hosts and boards](agent-hosts-and-boards/plan.md) supplies the host and message interfaces. [Declared workspace shapes](declared-workspace-shapes/plan.md) and [Organisational communication](organisational-communication/plan.md) run alongside one another after their own prerequisites. The communication reader feeds the proposed agenda. |

### Consumer adoption

[Astrid Dev adoption](astrid-dev-adoption/plan.md) runs inside Astrid releases from Release 18. Its Lead lands each [command family](../releases/dispatch-mechanism.md#adoption) on its own evidence. The software template's SW-9 covers the release and lane transition once, including AD-4. Keep consumer work out of a second Otto lane.

### Organisations from Otto

| Lane | Projects and handoff |
| --- | --- |
| [Templates](../releases/organisations/briefs/templates.md) | [Organisation templates](organisation-templates/plan.md) and the [Software development template](software-development-template/plan.md) qualify T1. [Structured sense-checks](structured-sense-checks/plan.md) is queued third, after corrections and T1, with its own owner decisions and two-workspace proof. |
| [Runtime and allocation](../releases/organisations/briefs/runtime-and-allocation.md) | [Model allocation and cross-workspace transfer](model-allocation-and-transfer/plan.md) and [Workspace runtime and coordination](workspace-runtime-and-coordination/plan.md) share a running lane since 19 December. Use the [integration sequence](../releases/organisations.md#timeline) for worker outcomes, repository bindings and schedule evidence. |
| [Multi-repo delivery](../releases/organisations/briefs/multi-repo-delivery.md) | [Multi-repo delivery](multi-repo-delivery/plan.md) closed its lane after MR-1 through MR-6 landed. Future releases use that result. |

### Managed workers

The [Fleet Operations lane](../releases/managed-workers/briefs/fleet-operations.md) owns the seven projects below. Its [qualification milestones](../releases/managed-workers.md#what-counts-as-working) distinguish the local pilot, reusable candidate and cloud proof.

- [Worker startup](managed-worker-startup/plan.md) and [Shared GitHub reads](shared-github-reads/plan.md) prepare and coordinate attempts.
- [Session log backup](session-log-backup/plan.md) and [Session history and recovery](session-history-and-recovery/plan.md) preserve parent and child evidence across host loss.
- [Worker retirement](managed-worker-retirement/plan.md), [AWS worker environment](aws-worker-environment/plan.md) and [Fleet qualification](fleet-qualification/plan.md) prove shutdown, recovery and the combined workflow.

### Workspace delivery

[Workspace delivery](../releases/workspace-delivery.md) closed at v0.4.0. The [delivery lane](../releases/workspace-delivery/briefs/workspace-delivery.md) delivered the [workspace foundation](complete-workspace-foundation/plan.md), [release and lane delivery](release-lane-delivery/plan.md) and [contribution automation](contribution-automation/plan.md). [Change-aware validation](change-aware-validation/plan.md) retains CI-5S and CI-5T in its [backlog](change-aware-validation/tasks.md). SW-7 and SW-8 carry the template transfer.

## Queued follow-up

| Draft destination | Proposed projects and limits |
| --- | --- |
| [Operational control](../releases/operational-control.md) | [Actor agenda #630](https://github.com/banodoco/otto/pull/630), [Momentum and stall visibility #634](https://github.com/banodoco/otto/pull/634) and [Otto Controller #636](https://github.com/banodoco/otto/pull/636) are proposed records. Confirm landing and allocation before adding lane membership. |
| [Extensions](../releases/extensions.md) | [Interoperable packs](interoperable-packs/plan.md) owns reversible selection and the Accountant example. [Cost accounting](cost-accounting/plan.md) owns dispatch attribution and provider reconciliation. Local accounting can start independently on its own decisions. Joint adoption needs both. |
| [Workspace independence](../releases/workspace-independence.md) | [Workspace environments](workspace-environments/plan.md) tests whether the assignment can run on a fresh machine. [Independent organisation templates](independent-organisation-templates/plan.md) tests whether a team can leave the donor workflow after SW-10. |

## Continuing and deferred work

- **Standing work.** The Lead runs the [live improvement loop](live-improvement-loop/plan.md) across workspaces. Its [rounds](live-improvement-loop/rounds.md) feed other lanes. No new release or second owner is needed for those fixes.
- **Deferred by the owner.** Revisit [Workspace management](workspace-management/plan.md), [Guided organisation design](guided-organisation-design/plan.md) and TM-6 distribution when there are more than about three workspaces. [The deferral](../releases/README.md#beyond-the-current-releases) still applies.
- **Superseded.** Declared workspace shapes replaced [Declarative workspace modelling](declarative-workspace-modelling/plan.md) and [Milestones and calendar](milestones-calendar/plan.md).

## Project records

Create one directory per project with a stable lowercase kebab-case name before linking a gap to it. Copy the [plan](templates/project/plan.md), [inputs](templates/project/inputs.md) and [tasks](templates/project/tasks.md) templates there. Keep drafts and evidence alongside them and link to them from the relevant record.

Set the plan's Status field to `active` for active work. Under `## Owner decisions` in `inputs.md`, use one top-level `- [ ]` item per open decision. Record the choice, date and evidence on that item and mark it `- [x]` when resolved. Refresh the workspace's now view after updating project records.
