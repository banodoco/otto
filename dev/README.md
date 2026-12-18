# Otto development

Where Otto's own development is planned: its direction, the gaps in the way, and the projects that close them. The Otto package is the rest of this repository; this folder is not part of it.

## Direction

Start with the [strategy](strategy.md) and [release map](releases/README.md) to see how the lanes fit together. The [vision](vision.md) defines the goals, [gaps](vision.md#gaps) record what stands in the way and the [project directory](projects/README.md) lists active, queued and completed work.

## Now

<!-- block:now:start -->
<!-- Generated view: now; sources: otto.toml, project plan.md and inputs.md files. Do not edit. -->
### Active projects

- [Agent hosts and boards](projects/agent-hosts-and-boards/plan.md)
- [Declared transitions](projects/declared-transitions/plan.md)
- [Declared workspace shapes](projects/declared-workspace-shapes/plan.md)
- [Live improvement loop](projects/live-improvement-loop/plan.md)
- [Organisation templates](projects/organisation-templates/plan.md)
- [Shared GitHub reads](projects/shared-github-reads/plan.md)
- [Software development template](projects/software-development-template/plan.md)
- [Task dispatch and flow](projects/task-dispatch-and-flow/plan.md)

### Open decisions

- [AWS worker environment](projects/aws-worker-environment/inputs.md#owner-decisions): AW — Use ECS Fargate for the initial two-task AWS trial unless the operator selects existing EC2 capacity. Confirm the account, region and limits at the live gate.
- [Fast, change-aware workspace checks](projects/change-aware-validation/inputs.md#owner-decisions): D1 — Architecture: reuse Otto's registry/runner and put only generic impact selection in Otto; Dev declares local input dependencies. Recommend this over a second framework or independent YAML routing. Pending independent critique and scope decision.
- [Fast, change-aware workspace checks](projects/change-aware-validation/inputs.md#owner-decisions): D3 — Gate policy: recommend trusted base policy, full fallback on routing/config/unknown changes, stable aggregate required result, shadow comparison before enforcement and periodic full controls. Pending review. No branch protection changes proposed.
- [Fast, change-aware workspace checks](projects/change-aware-validation/inputs.md#owner-decisions): D4 — Package identities and consumer adoption: use one organizational &#91;workspace delivery release&#93;&#40;../../releases/workspace-delivery.md&#35;package-milestones&#41;, with a separately qualified immutable prerequisite package M1 before CI-4 and integrated M2 before final delivery RD-7. Exact versions/publication and Dev pin decisions remain to be recorded. An M1 successor may carry later selector fixes; never move a tag. Preserve the existing Plan 114/117 gates and real Dev consumer proof. This project's CI-5/CI-6/R cannot gate the very M1 package that enables CI-4.
- [Complete the inherited workspace foundation](projects/complete-workspace-foundation/inputs.md#owner-decisions): D1 — Confirm the proposed resolved guidance and skill identity contract, template upgrade behavior, and one focused review before releasing. Owner requested the outcome; detailed implementation and run authority remain pending.
- [Shared contribution automation](projects/contribution-automation/inputs.md#owner-decisions): D2 — Confirm the live proof repositories, App separation and permissions before enabling any write automation. No production settings, credentials or bypass changes authorized by this plan.
- [Astrid Dev implementation and fleet qualification](projects/fleet-qualification/inputs.md#owner-decisions): FQ — Confirm the exact AWS candidate, account, size and time limits and teardown owner at M3. Keep adoption separate.
- [Live improvement loop](projects/live-improvement-loop/inputs.md#owner-decisions): &#42;&#42;IL-5 paid-cloud carve-out.&#42;&#42; Open. IL-5 &#40;AWS EC2 proof offload&#41; is the one element that crosses the offline fence. Options: &#40;a&#41; keep IL-5 offline-only and prove the offload on a local-managed GPU; &#40;b&#41; authorize a bounded EC2 budget for the offload proof. Recommendation: &#40;b&#41; with a per-run cap, because the offload's value is proving &#96;omp-fleet&#96; off the owner's machine. Needs the owner's dated cap before IL-5 starts.
- [Managed worker retirement](projects/managed-worker-retirement/inputs.md#owner-decisions): RT — Start with observation and ordinary idle drains. Set a maximum lifetime, grace interval, cleanup deadline and cancellation authority for each live pool before enabling expiry.
- [Managed worker startup](projects/managed-worker-startup/inputs.md#owner-decisions): WS — Limit the first driver to private Linux processes or build a cloud driver immediately. Recommend Linux first, then one provider in qualification.
- [Multi-repo delivery](projects/multi-repo-delivery/inputs.md#owner-decisions): &#42;&#42;Branch policy and integration destination.&#42;&#42; Options: land every card on &#96;project/multi-repo-delivery&#96; and integrate from there &#40;recommended, keeps one reviewable candidate&#41;, or land card-by-card on main. Recommendation: &#96;project-branch&#96;, per the plan. &#42;&#42;Pending.&#42;&#42;
- [Multi-repo delivery](projects/multi-repo-delivery/inputs.md#owner-decisions): &#42;&#42;Opt-in only.&#42;&#42; Options: a selected &#96;release-train&#96; template a workspace chooses &#40;recommended&#41;, or a default applied to every multi-repo-capable workspace. Recommendation: selected only; a single-repo workspace is unchanged. &#42;&#42;Pending.&#42;&#42;
- [Multi-repo delivery](projects/multi-repo-delivery/inputs.md#owner-decisions): &#42;&#42;Review allowance.&#42;&#42; Options: one independent &#96;R&#96; round on the MR-5 candidate &#40;recommended&#41;, or none before graduation. &#42;&#42;Pending.&#42;&#42;
- [Reusable release and lane delivery](projects/release-lane-delivery/inputs.md#owner-decisions): D2 — Resolve the minimal shared delivery contract and exact setup/adoption interface at RD-1/RS1, including lane continuation and conditional membership. Recommendation: reuse current primitives; keep product publication and host details as local bindings. Escalate only consequential choices outside the accepted outcome.
- [Reusable release and lane delivery](projects/release-lane-delivery/inputs.md#owner-decisions): D3 — Name the actual package publication identities and the authorized live host/proof venue at their gates. Recommendation: a prerequisite selector milestone for CI-4, then an integrated package for RD-7, both within the one organizational release. No invented tag, moved tag or assumed consumer promotion.
- [Session history and recovery](projects/session-history-and-recovery/inputs.md#owner-decisions): SR — Guarantee exact native resume or guarantee a recoverable task. Recommend task recovery first with native resume only for proven compatible custody.
- [Main and subagent log backup](projects/session-log-backup/inputs.md#owner-decisions): LB — Start with managed assignments only, private raw transcripts and sanitized operator summaries. Set the retention period, reader roles and loss target before live capture.
- [Shared GitHub reads](projects/shared-github-reads/inputs.md#owner-decisions): GH — Start with a bounded set of operations or proxy arbitrary GitHub traffic. Recommend the measured board and dashboard paths only.
<!-- block:now:end -->

## Delivery release and lane

The [workspace delivery release](releases/workspace-delivery.md) closed with v0.4.0. The [dispatch release](releases/dispatch-mechanism.md) runs two lanes. The [Templates lane](releases/organisations/briefs/templates.md) has completed the first two contracts. SW-7 can prepare guidance independently. TM-2 can prepare the catalogue after Shapes R. Integration waits for D1.

Read the [release register](releases/README.md) for dependencies and the [Lead board](https://github.com/banodoco/otto/issues/174) for current coordination. The generated list above uses project status. An active project may be waiting on a package or a consumer decision.

## Intake

Ideas, bugs and friction arrive as [issues on banodoco/otto](https://github.com/banodoco/otto/issues), triaged by [the triage workstream](agent/shared/workstreams/triage.md). Friction from Otto's first real workspaces is issues #37 to #42.

## Owner and authority

The owner is POM, who maintains Otto. Only the owner accepts new work, starts a run, approves a release tag or changes a project's scope or completion; record each decision in the project's `inputs.md` (Owner decisions, Run start). Until the owner has decided, intake stays pending and projects stay `queued`. Merging to `main` and tagging follow the repository's normal review.

## First commands

From this folder: `otto skills build` first (a fresh clone fails `otto check` until the local skills are built), then `otto views generate` after changing records, then `otto check`.

## Front door

Start with [the agent front door](agent/start.md). The [role and workstream directory](agent/README.md) explains how to find the right procedure. The project templates are under [projects](projects/README.md).

The now block reflects active projects and open decisions using the [project record conventions](projects/README.md). Regenerate it with `otto views generate` after editing sources. The rest of this README is yours to edit.

The installed Otto version at creation is recorded in [otto-version.txt](otto-version.txt). Run `otto check` to verify the workspace and `otto skills build` to regenerate local skills.
