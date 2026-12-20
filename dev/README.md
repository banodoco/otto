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
- [Organisational communication](projects/organisational-communication/plan.md)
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
- [Unified Cost Accounting and Reconciliation](projects/cost-accounting/inputs.md#owner-decisions): D1 — Scope separation: confirm &#96;cost-accounting&#96; stays a standalone backlog project or next-release lane outside &#96;managed-workers&#96; / &#96;fleet-operations&#96; &#40;&#35;422&#41;'s 7-project graph, leaving &#96;FQ-3a&#96; &#40;&#96;otto/run&#95;report.py&#96;&#41; untouched, rather than approving an explicit atomic transfer into that graph.
- [Unified Cost Accounting and Reconciliation](projects/cost-accounting/inputs.md#owner-decisions): D2 — Private Accounting Issue target &#40;Phase 2 gate&#41;: confirm the owner-approved private repository for the write-only edit-in-place GitHub Accounting Issue, the &#96;otto:accounting&#96; label protocol, and &#96;public&#95;summary = "none"&#96;.
- [Unified Cost Accounting and Reconciliation](projects/cost-accounting/inputs.md#owner-decisions): D3 — Credit pools and cost bases: confirm which credit pools exist &#40;balances and bases&#41; and how &#96;per&#95;token&#96;, &#96;capacity&#95;endpoint&#96; and &#96;host&#95;interval&#96; basis amounts combine before filtering.
- [Unified Cost Accounting and Reconciliation](projects/cost-accounting/inputs.md#owner-decisions): D4 — Maintained IaC repository &#40;Phase 3 gate&#41;: designate the maintained infrastructure-as-code repository that receives the Phase 3 EC2 patches. Phases 1–2 do NOT wait on this.
- [Unified Cost Accounting and Reconciliation](projects/cost-accounting/inputs.md#owner-decisions): D5a — Live breaker spend basis and missing-reader policy: confirm repricing live spend from &#96;pricing.yaml&#96; &#40;so Bedrock/Mantle are no longer &#96;$0&#96;&#41; and fail-safe &#96;pause-lane&#96; if the reader dependency is missing &#40;&#96;loud-unknown&#96; plus an alert on an unpriced child&#41;. The threshold D5b will be set from real data after the 1-week &#96;observe&#96; period.
- [Unified Cost Accounting and Reconciliation](projects/cost-accounting/inputs.md#owner-decisions): D6 — Interactive local sessions &#40;&#96;cwd&#96; fallback&#41;: confirm how ad-hoc interactive OMP sessions outside a lane map to &#96;project&#96;, using a prefix table over repo roots such as &#96;&#126;/core-orchestrator/astrid-dev&#96; to &#96;astrid-dev&#96;, &#96;&#126;/Documents/Otto-Development/...&#96; to &#96;otto&#96;, and &#96;/tmp&#96; to &#96;unattributed/scratch&#96;, with &#96;task = "ad-hoc"&#96;.
- [Unified Cost Accounting and Reconciliation](projects/cost-accounting/inputs.md#owner-decisions): D7 — Unreconciled stopped EC2 host on &#96;terminate&#96; &#40;Phase 3&#41;: refuse manual &#96;terminate&#96; of an unreconciled &#96;stopped&#96; host unless &#96;--allow-unreconciled&#96; is passed, recording an explicit &#96;unreconciled&#95;disk&#95;deleted&#96; gap. Recommended: yes.
- [Unified Cost Accounting and Reconciliation](projects/cost-accounting/inputs.md#owner-decisions): D8 — Encrypted off-machine backup target and key: mirror the ledger plus &#96;issue-map.json&#96; after each reconcile, encrypted to an off-Mac &#96;age&#96;/GPG key stored in a password manager, into the Phase 2 private accounting GitHub repo &#40;recommended immediately&#41; and optionally migrating to the private S3 prefix &#96;accounting-private/ledger-backup/&#96; once Phase 3 lands.
- [Astrid Dev implementation and fleet qualification](projects/fleet-qualification/inputs.md#owner-decisions): FQ — Confirm the exact AWS candidate, account, size and time limits and teardown owner at M3. Keep adoption separate.
- [Live improvement loop](projects/live-improvement-loop/inputs.md#owner-decisions): &#42;&#42;IL-5 paid-cloud carve-out.&#42;&#42; Open. IL-5 &#40;AWS EC2 proof offload&#41; is the one element that crosses the offline fence. Options: &#40;a&#41; keep IL-5 offline-only and prove the offload on a local-managed GPU; &#40;b&#41; authorize a bounded EC2 budget for the offload proof. Recommendation: &#40;b&#41; with a per-run cap, because the offload's value is proving &#96;omp-fleet&#96; off the owner's machine. Needs the owner's dated cap before IL-5 starts.
- [Managed worker retirement](projects/managed-worker-retirement/inputs.md#owner-decisions): RT — Start with observation and ordinary idle drains. Set a maximum lifetime, grace interval, cleanup deadline and cancellation authority for each live pool before enabling expiry.
- [Managed worker startup](projects/managed-worker-startup/inputs.md#owner-decisions): WS — Limit the first driver to private Linux processes or build a cloud driver immediately. Recommend Linux first, then one provider in qualification.
- [Model allocation and cross-workspace transfer](projects/model-allocation-and-transfer/inputs.md#owner-decisions): &#42;&#42;Generic workspace enrollment &#40;&#96;MA-2&#96;&#41;:&#42;&#42; Ship an inert, neutral, wheel-packaged &#96;model-allocation.yaml&#96; example activated only by explicit workspace choice &#40;recommended&#41;, vs. auto-activating a default rail policy in &#96;otto new&#96;?
- [Model allocation and cross-workspace transfer](projects/model-allocation-and-transfer/inputs.md#owner-decisions): &#42;&#42;Frozen permit semantics &#40;&#96;MA-C&#96; / &#96;MA-4&#96;&#41;:&#42;&#42; Freeze one complete admitted decision &#40;&#96;binding&#96; + &#96;selection&#96; + both hashes&#41; and refuse on late unavailability without silent reselection &#40;recommended&#41;, vs. permitting dynamic reselection within approved rails after admission?
- [Model allocation and cross-workspace transfer](projects/model-allocation-and-transfer/inputs.md#owner-decisions): &#42;&#42;Calibration pinning &#40;&#96;MA-C&#96; / &#96;MA-7a&#96;&#41;:&#42;&#42; Keep explicit experimental arm pins hard and invalidate/flag any substituted trial rather than silently filing spillover under the original arm &#40;recommended&#41;?
- [Model allocation and cross-workspace transfer](projects/model-allocation-and-transfer/inputs.md#owner-decisions): &#42;&#42;Personal Relay dependency strategy &#40;&#96;MA-6&#96;&#41;:&#42;&#42; Import installed &#96;otto.runtime&#96; in &#96;personal-relay&#96; if compatible with deployment constraints &#40;recommended&#41;, vs. maintaining a vendored &#96;otto&#95;allocation.py&#96; with pinned SHA-256 and packaged-fallback proof?
- [Model allocation and cross-workspace transfer](projects/model-allocation-and-transfer/inputs.md#owner-decisions): &#42;&#42;Release placement &amp; Astrid authority &#40;&#96;MA-7b&#96;&#41;:&#42;&#42; Keep Otto's transfer &amp; qualification cards &#40;&#96;MA-C&#96;, &#96;MA-2&#96;–&#96;MA-5&#96;, &#96;MA-7a&#96;&#41; as a standalone project and hand &#96;MA-7b&#96; adoption to Astrid's own release authority &#40;recommended&#41;?
- [Model allocation and cross-workspace transfer](projects/model-allocation-and-transfer/inputs.md#owner-decisions): &#42;&#42;Review allowance confirmation:&#42;&#42; Approve the recommended &#96;RS1&#96; &#40;max 1 round&#41; + &#96;R&#96; &#40;max 1 round&#41; independent &#96;review&#96; stops and the narrow &#96;T&#96; &#40;&#96;opus-taste&#96;&#41; UX check for &#96;MA-2&#96;/&#96;MA-3&#96;?
- [Multi-repo delivery](projects/multi-repo-delivery/inputs.md#owner-decisions): &#42;&#42;Branch policy and integration destination.&#42;&#42; Options: land every card on &#96;project/multi-repo-delivery&#96; and integrate from there &#40;recommended, keeps one reviewable candidate&#41;, or land card-by-card on main. Recommendation: &#96;project-branch&#96;, per the plan. &#42;&#42;Pending.&#42;&#42;
- [Multi-repo delivery](projects/multi-repo-delivery/inputs.md#owner-decisions): &#42;&#42;Opt-in only.&#42;&#42; Options: a selected &#96;release-train&#96; template a workspace chooses &#40;recommended&#41;, or a default applied to every multi-repo-capable workspace. Recommendation: selected only; a single-repo workspace is unchanged. &#42;&#42;Pending.&#42;&#42;
- [Multi-repo delivery](projects/multi-repo-delivery/inputs.md#owner-decisions): &#42;&#42;Review allowance.&#42;&#42; Options: one independent &#96;R&#96; round on the MR-5 candidate &#40;recommended&#41;, or none before graduation. &#42;&#42;Pending.&#42;&#42;
- [Organisational communication](projects/organisational-communication/inputs.md#owner-decisions): OC-D2 — Use existing scoped bindings and derive the directory. Add a root declaration only if neither an accepted binding nor a workspace record names it uniquely. Confirm the authoritative home before persisting a new fact.
- [Organisational communication](projects/organisational-communication/inputs.md#owner-decisions): OC-D3 — Start with one accountable addressee per request and existing answer forms. Require separate requests for independent decisions. Defer group voting and new response deadlines until a real case needs them.
- [Organisational communication](projects/organisational-communication/inputs.md#owner-decisions): OC-D4 — Carry role obligations across verified replacement and require explicit handoff for exact-session work. Keep paused delivery with Runtime. Require approved history links for moves across runs or repositories.
- [Organisational communication](projects/organisational-communication/inputs.md#owner-decisions): OC-D6 — Rehearse Otto dev and a campaign workspace first. Revisit Astrid and Hub separately after their owners compare pins and rollback.
- [Organisational communication](projects/organisational-communication/inputs.md#owner-decisions): OC-D8 — Defer the portfolio viewer. Reopen if permitted cross-workspace questions still require manual reconstruction or measured read costs exceed the existing budget.
- [Reusable release and lane delivery](projects/release-lane-delivery/inputs.md#owner-decisions): D2 — Resolve the minimal shared delivery contract and exact setup/adoption interface at RD-1/RS1, including lane continuation and conditional membership. Recommendation: reuse current primitives; keep product publication and host details as local bindings. Escalate only consequential choices outside the accepted outcome.
- [Reusable release and lane delivery](projects/release-lane-delivery/inputs.md#owner-decisions): D3 — Name the actual package publication identities and the authorized live host/proof venue at their gates. Recommendation: a prerequisite selector milestone for CI-4, then an integrated package for RD-7, both within the one organizational release. No invented tag, moved tag or assumed consumer promotion.
- [Session history and recovery](projects/session-history-and-recovery/inputs.md#owner-decisions): SR — Guarantee exact native resume or guarantee a recoverable task. Recommend task recovery first with native resume only for proven compatible custody.
- [Main and subagent log backup](projects/session-log-backup/inputs.md#owner-decisions): LB — Start with managed assignments only, private raw transcripts and sanitized operator summaries. Set the retention period, reader roles and loss target before live capture.
- [Shared GitHub reads](projects/shared-github-reads/inputs.md#owner-decisions): GH — Start with a bounded set of operations or proxy arbitrary GitHub traffic. Recommend the measured board and dashboard paths only.
- [Workspace runtime and coordination](projects/workspace-runtime-and-coordination/inputs.md#owner-decisions): &#42;&#42;Branch policy and integration destination.&#42;&#42; Options: land every card on &#96;project/workspace-runtime-and-coordination&#96; and integrate from there &#40;recommended, keeps one reviewable candidate&#41;, or land card-by-card on &#96;main&#96;. Recommendation: &#96;project-branch&#96;, per the plan. &#42;&#42;Pending.&#42;&#42;
- [Workspace runtime and coordination](projects/workspace-runtime-and-coordination/inputs.md#owner-decisions): &#42;&#42;Scope fence — Git-owned coordination, not a new store.&#42;&#42; Options: keep coordination state &#40;claims, 60-minute custody leases, heartbeats, spent receipts and the derived per-tick &#96;READY&#96; counters&#41; on a durable Git ref written conditionally, with &#96;tasks.md&#96; authoritative for planned work and GitHub Issue comments carrying only human-readable escalation &#40;recommended&#41;, or introduce a distributed store &#40;S3&#41;, a cursor database or a second coordination bus now. Recommendation: Git-only, per the non-goals. &#42;&#42;Pending.&#42;&#42;
- [Workspace runtime and coordination](projects/workspace-runtime-and-coordination/inputs.md#owner-decisions): &#42;&#42;Review allowance.&#42;&#42; Options: one independent &#96;RS1&#96; round on WR-1 and one independent &#96;R&#96; round on the integrated candidate &#40;recommended&#41;, or none before integration. &#42;&#42;Pending.&#42;&#42;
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
