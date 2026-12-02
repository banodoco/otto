# Otto development

Where Otto's own development is planned: its direction, the gaps in the way, and the projects that close them. The Otto package is the rest of this repository; this folder is not part of it.

## Direction

The [vision](vision.md) records where we are going. Use [gaps](gaps/templates/gap.md) to record what stands in the way and [projects](projects/README.md) to organise bounded work.

## Now

<!-- block:now:start -->
<!-- Generated view: now; sources: otto.toml, project plan.md and inputs.md files. Do not edit. -->
### Active projects

None.

### Open decisions

- [Fast, change-aware workspace checks](projects/change-aware-validation/inputs.md#owner-decisions): D1 — Architecture: reuse Otto's registry/runner and put only generic impact selection in Otto; Dev declares local input dependencies. Recommend this over a second framework or independent YAML routing. Pending independent critique and scope decision.
- [Fast, change-aware workspace checks](projects/change-aware-validation/inputs.md#owner-decisions): D2 — Budget: propose &lt;=45 s planning-only and &lt;=90 s representative affected-code gate; full suite remains a control and is parallelized where worthwhile. Report cold/warm latency, queue and runner minutes; do not trade a guarantee for speed. Pending measurement and acceptance.
- [Fast, change-aware workspace checks](projects/change-aware-validation/inputs.md#owner-decisions): D3 — Gate policy: recommend trusted base policy, full fallback on routing/config/unknown changes, stable aggregate required result, shadow comparison before enforcement and periodic full controls. Pending review. No branch protection changes proposed.
- [Fast, change-aware workspace checks](projects/change-aware-validation/inputs.md#owner-decisions): D4 — Integration: recommend one Otto release and a Dev adoption issue; independent measurement can proceed once authorized, but consumer CLI and pin work waits for coordinated predecessors. No product release or priority assignment.
- [Complete the inherited workspace foundation](projects/complete-workspace-foundation/inputs.md#owner-decisions): D1 — Confirm the proposed resolved guidance and skill identity contract, template upgrade behavior, and one focused review before releasing. Owner requested the outcome; detailed implementation and run authority remain pending.
- [Shared contribution automation](projects/contribution-automation/inputs.md#owner-decisions): D1 — Confirm the extraction boundary and opt-in per-repository policy, with read-only cross-repository PR management first. Review the privilege and reconciliation contract before implementation.
- [Shared contribution automation](projects/contribution-automation/inputs.md#owner-decisions): D2 — Confirm the live proof repositories, App separation and permissions before enabling any write automation. No production settings, credentials or bypass changes authorized by this plan.
<!-- block:now:end -->

## Execution lanes

The [workspace delivery lane](lanes/workspace-delivery.md) coordinates the inherited foundation, change-aware validation and contribution automation projects. Its brief records dependencies, shared ownership, the Astrid execution bootstrap, manager boards and launch preflight. It is prepared; persistent sessions have not been launched. See the [lane registry](lanes/README.md).

## Intake

Ideas, bugs and friction arrive as [issues on banodoco/otto](https://github.com/banodoco/otto/issues), triaged by [agent/triage.md](agent/triage.md). Friction from Otto's first real workspaces is issues #37 to #42.

## Owner and authority

The owner is POM, who maintains Otto. Only the owner accepts new work, starts a run, approves a release tag or changes a project's scope or completion; record each decision in the project's `inputs.md` (Owner decisions, Run start). Until the owner has decided, intake stays pending and projects stay `queued`. Merging to `main` and tagging follow the repository's normal review.

## First commands

From this folder: `otto skills build` first (a fresh clone fails `otto check` until the local skills are built), then `otto views generate` after changing records, then `otto check`.

## Front door

Start with [the agent front door](agent/start.md). It describes how to work in this folder. The project templates are under [projects](projects/README.md).

The now block reflects active projects and open decisions using the [project record conventions](projects/README.md). Regenerate it with `otto views generate` after editing sources. The rest of this README is yours to edit.

The installed Otto version at creation is recorded in [otto-version.txt](otto-version.txt). Run `otto check` to verify the workspace and `otto skills build` to regenerate local skills.
