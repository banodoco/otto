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

- [Agent hosts and boards](projects/agent-hosts-and-boards/inputs.md#owner-decisions): &#42;&#42;D1 — Where the Codex-in-Claude-cloud adapter lives:&#42;&#42; in the Otto repository as an optional module, or as a separate package. Recommend inside Otto: Otto's own development uses the same host, so it has two users.
- [Agent hosts and boards](projects/agent-hosts-and-boards/inputs.md#owner-decisions): &#42;&#42;D2 — When HB-1 starts:&#42;&#42; after M2, or now as a read-only inventory in a cloud session. Recommend now for HB-1 only.
- [Adopt the workspace delivery release in astrid-dev](projects/astrid-dev-adoption/inputs.md#owner-decisions): D1 — Landing windows. Each adoption PR lands in a window approved by astrid-dev's owner. Recommend that the Astrid release lead proposes windows between releases, avoiding freezes. Pending the owner's confirmation.
- [Fast, change-aware workspace checks](projects/change-aware-validation/inputs.md#owner-decisions): D1 — Architecture: reuse Otto's registry/runner and put only generic impact selection in Otto; Dev declares local input dependencies. Recommend this over a second framework or independent YAML routing. Pending independent critique and scope decision.
- [Fast, change-aware workspace checks](projects/change-aware-validation/inputs.md#owner-decisions): D2 — Budget: propose &lt;=45 s planning-only and &lt;=90 s representative affected-code gate; full suite remains a control and is parallelized where worthwhile. Report cold/warm latency, queue and runner minutes; do not trade a guarantee for speed. Pending measurement and acceptance.
- [Fast, change-aware workspace checks](projects/change-aware-validation/inputs.md#owner-decisions): D3 — Gate policy: recommend trusted base policy, full fallback on routing/config/unknown changes, stable aggregate required result, shadow comparison before enforcement and periodic full controls. Pending review. No branch protection changes proposed.
- [Fast, change-aware workspace checks](projects/change-aware-validation/inputs.md#owner-decisions): D4 — Package identities and consumer adoption: use one organizational &#91;workspace delivery release&#93;&#40;../../releases/workspace-delivery.md&#35;package-milestones&#41;, with a separately qualified immutable prerequisite package M1 before CI-4 and integrated M2 before final delivery RD-7. Exact versions/publication and Dev pin decisions remain to be recorded. An M1 successor may carry later selector fixes; never move a tag. Preserve the existing Plan 114/117 gates and real Dev consumer proof. This project's CI-5/CI-6/R cannot gate the very M1 package that enables CI-4.
- [Complete the inherited workspace foundation](projects/complete-workspace-foundation/inputs.md#owner-decisions): D1 — Confirm the proposed resolved guidance and skill identity contract, template upgrade behavior, and one focused review before releasing. Owner requested the outcome; detailed implementation and run authority remain pending.
- [Shared contribution automation](projects/contribution-automation/inputs.md#owner-decisions): D1 — Confirm the extraction boundary and opt-in per-repository policy, with read-only cross-repository PR management first. Review the privilege and reconciliation contract before implementation.
- [Shared contribution automation](projects/contribution-automation/inputs.md#owner-decisions): D2 — Confirm the live proof repositories, App separation and permissions before enabling any write automation. No production settings, credentials or bypass changes authorized by this plan.
- [Declared transitions](projects/declared-transitions/inputs.md#owner-decisions): &#42;&#42;D1 Where declarations live.&#42;&#42; Working default &#40;a&#41; until the owner decides; part of the D1–D4 gate.
- [Declared transitions](projects/declared-transitions/inputs.md#owner-decisions): &#42;&#42;D2 Relationship to release-lane-delivery.&#42;&#42;
- [Declared transitions](projects/declared-transitions/inputs.md#owner-decisions): &#42;&#42;D3 Where outbound providers live.&#42;&#42;
- [Declared transitions](projects/declared-transitions/inputs.md#owner-decisions): &#42;&#42;D4 Live proof scope.&#42;&#42;
- [Declared workspace shapes](projects/declared-workspace-shapes/inputs.md#owner-decisions): &#42;&#42;D1 — When DS-1 starts:&#42;&#42; now, as a read-only prototype on a scratch Otto branch in a cloud session that touches no path the workspace-delivery lane has reserved, or after M2. Recommend now; the release itself still follows M2.
- [Declared workspace shapes](projects/declared-workspace-shapes/inputs.md#owner-decisions): &#42;&#42;D2 — Marketing's approval rules:&#42;&#42; keep exact-version approval as a named local check, or express it fully as declared states. Recommend the named local check: it is Marketing's consent policy and should stay visibly theirs.
- [Declared workspace shapes](projects/declared-workspace-shapes/inputs.md#owner-decisions): &#42;&#42;D3 — Issues as references:&#42;&#42; the external &#96;issue&#96; kind referenced from records and rows with no live fetch, or also read typed fields from issue bodies &#40;needs GitHub access in checks&#41;. Recommend references only now; revisit with contribution automation's intake.
- [Many workspaces](projects/many-workspaces/inputs.md#owner-decisions): &#42;&#42;D1 — Where the list of the owner's workspaces lives:&#42;&#42; in a small workspace of its own, or in Otto dev. Recommend a small workspace of its own, so the view across workspaces does not depend on Otto's development.
- [Many workspaces](projects/many-workspaces/inputs.md#owner-decisions): &#42;&#42;D2 — When Otto is made public:&#42;&#42; after organisation templates and the software development template, or earlier with the empty base and the marketing template. Recommend after both templates.
- [Organisation templates](projects/organisation-templates/inputs.md#owner-decisions): &#42;&#42;D1 — What the empty base keeps:&#42;&#42; Foundation's inherited roles and workstreams in the base, or in the templates. Recommend deciding at TM-1, after the sense check.
- [Reusable release and lane delivery](projects/release-lane-delivery/inputs.md#owner-decisions): D2 — Resolve the minimal shared delivery contract and exact setup/adoption interface at RD-1/RS1, including lane continuation and conditional membership. Recommendation: reuse current primitives; keep product publication and host details as local bindings. Escalate only consequential choices outside the accepted outcome.
- [Reusable release and lane delivery](projects/release-lane-delivery/inputs.md#owner-decisions): D3 — Name the actual package publication identities and the authorized live host/proof venue at their gates. Recommendation: a prerequisite selector milestone for CI-4, then an integrated package for RD-7, both within the one organizational release. No invented tag, moved tag or assumed consumer promotion.
- [Software development template](projects/software-development-template/inputs.md#owner-decisions): &#42;&#42;D1 — Declared transitions' ruling against shipping astrid-dev's commands as defaults:&#42;&#42; leave it, and put the lifecycle commands in this template, or reopen it. Recommend leaving it.
<!-- block:now:end -->

## Delivery release and lane

The [workspace delivery release](releases/workspace-delivery.md) governs one [lane](releases/workspace-delivery/briefs/workspace-delivery.md) containing foundation, reusable release/lane delivery, contribution automation and change-aware validation. The release owns scope, package milestones and qualification; the lane owns order, managers, reservations and execution bindings. See the [release registry](releases/README.md).

The final delivery card reruns the completed import/adoption on these existing projects in place, preserving their live state and proving a second run is a no-op. The setup is prepared; actual persistent sessions and start/resume proof remain to be recorded.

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
