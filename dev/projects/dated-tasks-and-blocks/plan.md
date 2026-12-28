# Dated tasks and blocks

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-project-dated-tasks-and-blocks; sources: release, lane and project records. Do not edit. -->
[Strategy](../../strategy.md) · No lane declared
<!-- block:delivery-links:end -->

**Project:** Dated tasks and blocks

**Goal:** Give a person and an agent the same dated, editable dependency graph and let a permitted parent see which actions will move work forward.

**Status:** done

**Owner:** Codex (dated-tasks-manager), accountable for project coordination and integration. POM sponsors the work.

**Estimate:** The original estimate was 30–45 person-days. The bounded delivery reached integrated local qualification on 26 December 2026. A wider rollout has no agreed date.

**Waiting on:** None for the bounded local pilot. The [runtime](https://github.com/banodoco/otto/pull/979) and this project record have separate repository reviews. Broader adoption remains deferred under the [pilot decision](https://github.com/banodoco/otto/issues/977#issuecomment-8100465723).

[Decisions and reviews](inputs.md) · [Task graph](tasks.md) · [First assignments and acceptance example](start.md)

## Result on 26 December 2026

[Final review accepted the local candidate](https://github.com/banodoco/otto/issues/977#issuecomment-8100425599). The [pilot](https://github.com/banodoco/otto/issues/977#issuecomment-8100465723) exercised a reversible manager edit and reproduced five working days on a simulated clock. The three sources retain their original release rules and owner decisions. The installed reader can prepare a private week now. Cross-workspace execution, additional sources and package deployment remain separate work.

The [post-pilot change](inputs.md#project-timestamps-after-the-pilot) adds a separate clock to the whole project. Use the [current source format](../../../guidance/references/dated-work.md) with a reader that supports `[timing]`. The pilot links below retain their original revisions.

## Outcome and scope

Open a day, see the work that needs you, answer at its source and see which people or agents can now proceed. Each request shows the exact subject, timing, evidence, immediate releases, responsible holder and person who will follow up. A contributor can insert a required check or a reusable group of tasks, preview the consequences and change a date without silently moving another commitment.

The local Lead or Producer follows unaccepted assignments, missed checks and missing proof. The Chairman carries permitted owner decisions through the existing digest. A private action can stay local to its owner. An answer closes one ask. The subsequent assignment, acknowledgement and verified result remain independently visible.

The first pilot covers a management workspace with its own local work, a publishing workspace and a private project workspace. Keep all source names, permissions, actual task mappings and private evidence in the owning workspaces. Public examples use synthetic data. Later adoption is a separate decision.

## Existing work and decision

Keep project task rows, document evidence and authority at source. Add the common dated action and block rules once in Otto. A workspace must be able to use them on its own. A management workspace reads scoped results. It must not need to execute consumer code or maintain a second editable copy of progress.

[Workspace management](../workspace-management/tasks.md) retains the time producer, consumer proofs, day history, registration and reference work. [Actor agenda](../actor-agenda/tasks.md) owns actor visibility and discharge. [Task dispatch and flow](../task-dispatch-and-flow/tasks.md) owns assignment and receipt semantics. This project owns the dated graph, its use by those interfaces and the three-source acceptance case. The [evidence record](inputs.md) names the outstanding joins and prior holds.

## Sequence and readiness

**Open now.** [Plan a week](https://github.com/banodoco/otto/blob/7d2cf8d8decb5d3cb2e7f1f886dfe6915e2b6ca5/guidance/references/plan-week.md) with the existing records. See the [candidate command guide](https://github.com/banodoco/otto/blob/4d241c14afaf5cae372d08f310085d5a39a309eb/docs/dated-work.md) and [qualification checklist](https://github.com/banodoco/otto/blob/4d241c14afaf5cae372d08f310085d5a39a309eb/docs/dated-work-proof.md). Use the [shared contribution procedure](https://github.com/banodoco/otto/blob/7d2cf8d8decb5d3cb2e7f1f886dfe6915e2b6ca5/guidance/workstreams/dated-work.md) and [end state and format](https://github.com/banodoco/otto/blob/7d2cf8d8decb5d3cb2e7f1f886dfe6915e2b6ca5/guidance/references/dated-work.md) to author proposals. Each of the first three workspaces can reconcile its own migration independently. This project's [companion file](commitments.toml) maps the same IDs as its task table. No authoring change consumes a review round or starts a run.

1. Reconcile custody and source revisions. In parallel after the first path is verified, prepare the example, registry checks and the two time consumer proofs. The contract verdict precedes dependent implementation.
2. Build the reader, queue, edit preview and receipts in disjoint scopes. Compare the prepared local mappings with the accepted contract. Integrate the minimum synthetic day early. Prove the audience boundary before exposing any live pilot records to another reader.
3. After audience review, overlap the owner-local walkthrough, full permitted read and disposable edit checks when their respective inputs are ready. Reconcile the two actor views, authorised parent totals and an inserted prerequisite on one combined revision.
4. Qualify the exact candidate and record the owner’s PT-GO decision before any reversible pilot. Exercise five distinct working-day scenarios on a controlled clock, prove rollback and keep adoption bounded. Record any later live observation separately.

The [task table](tasks.md) owns progress and dependency edges. Do not book release capacity from this estimate. A queued project, accepted plan, running assignment, approved live action and deployed consumer are distinct states.

## Interfaces and handoff

- **Authoring.** Preserve the six-column task table. Draft schedule and assignment metadata beside the selected record in `commitments.toml`. Reference an existing task or a named request in a document. Keep stable IDs on reschedule. New insertions get fresh IDs. A document heading locates an action and cannot confer approval.
- **Graph.** A block may require other tasks or blocks before any member starts. Its completion requires accepted results from all required members. An edge to one member can release work earlier. Validate the expanded graph. A superseded or cancelled prerequisite needs a recorded replacement decision.
- **Time.** Distinguish planned day, earliest start, target, deadline and follow-up. Preserve source civil days and offset-aware instants. Use an explicit as-of time and display zone. Record observed and entered times separately. Unknown time stays unset.
- **Views.** Preserve the day-level `otto.time.v1` exchange. The action view carries qualified references, dependencies, revision, observation time, audience, freshness, timing and permitted evidence. The same source and clock must yield the same list and graph. Distinguish missing, stale, restricted, incompatible and empty sources locally. For a restricted parent, expose only approved fields and a generic indication of partial coverage.
- **Edits.** Propose and preview changes first. Recheck source revision, authority and current holder at commit. A retry must be harmless. A direct answer at source counts once. Keep any disputed handoff stopped while independent work continues.
- **Parent reporting.** Start with explicit sharing. Optional confirmed membership is distinct from registration and does not widen permissions. Count each visible action once and exclude the parent summary from its own inputs.

## Completion

A single decision releases two eligible assignments. Each is acknowledged by the correct holder. The first result leaves the return review waiting. The second accepted result produces one review. An inserted gate, changed candidate or reopened prerequisite changes the queue and permitted report consistently. A stale writer, a duplicate event and a revoked audience produce no unauthorised effect.

Require source-backed, redacted results for all three pilot roots, including limitations, five explicitly dated reconciliation cases and a reversible adoption decision. This does not close [the wider management gap](../../gaps/no-view-across-workspaces.md) or authorise additional migrations.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| bridges-gap | gap:no-view-across-workspaces | primary |
| bridges-gap | gap:operational-state-reflects-reality | supporting |
