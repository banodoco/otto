# Lane brief — Multi-repo delivery

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-lane-multi-repo-delivery; sources: release, lane and project records. Do not edit. -->
[Strategy](../../../strategy.md) · [Organisations from Otto](../../organisations.md) (active) · [Multi-repo delivery](../../../projects/multi-repo-delivery/plan.md)
<!-- block:delivery-links:end -->

**Lane:** multi-repo-delivery

**Release:** [organisations](../../organisations.md)

**Status:** closed

**State:** The [project pack](../../../projects/multi-repo-delivery/plan.md) and its six-card DAG are recorded, and MR-1..MR-6 have all landed on main ([tasks](../../../projects/multi-repo-delivery/tasks.md)); the lane is closed and starts nothing further.

**Go:** closed — the six cards landed through their own pull requests, so no separate lane launch was needed.

**Orchestrator:** `multi-repo-orchestrator` — session not yet launched; the [release lead](../../organisations.md) on [#174](https://github.com/banodoco/otto/issues/174) coordinates.

**Dispatcher:** `multi-repo-dispatcher` — session not yet launched. The dispatcher alone launches workers.

**Reviewer:** a fresh Codex Astra session independent of the authors, for the single reserved `R` round on the MR-5 candidate only.

**Board:** pending — recorded at launch, alongside the run name and signed handoffs.

This brief is the orchestrator's master document: current state only. The [release master](../../organisations.md) owns scope, joins, milestones and qualification; the [project pack](../../../projects/multi-repo-delivery/plan.md) owns its scope, decisions and cards. Procedure is in the [bootstrap](../references/astrid-execution.md).

## Outcome

A workspace that must land one change across several repositories can opt into a mechanism that fixes each repository's exact revision, verifies ancestry from the remote, proves the change's real paths against its declared scope in every repository, and checks an exported artifact against its consumer before publication. The mechanism also offers an optional release train with a frozen, immutable manifest and an owner approval gate. A single-repository workspace keeps today's behaviour and selects nothing.

## Projects and order

| Project | Starts when | Branch |
| --- | --- | --- |
| [Multi-repo delivery](../../../projects/multi-repo-delivery/plan.md) · [tasks](../../../projects/multi-repo-delivery/tasks.md) | The owner confirms the [open decisions](../../../projects/multi-repo-delivery/inputs.md#owner-decisions) and records a holder. MR-1 starts first; MR-2, MR-3 and MR-4 need MR-1; MR-5 needs MR-2, MR-3 and MR-4; MR-6 needs MR-5. | `project/multi-repo-delivery` from main |

**Branch policy:** `project-branch` — every card lands on `project/multi-repo-delivery` and integration takes it from there. A card writes no other branch and no main.

- **MR-2** is `X`: ancestry, carried work and ordering are concurrency-sensitive, and a wrong assumption can survive the card's own proof.
- **MR-5** is `X`: manifest immutability and chokepoint/cycle invariants cross several modules without a single existing test.
- Keep unrelated concerns out of this lane. The worker `AgentAdapter` and replay stay in [Fleet Operations](../../managed-workers/briefs/fleet-operations.md); auto-merge stays in [transitions-and-dispatch](../../dispatch-mechanism/briefs/transitions-and-dispatch.md); weighted CI shards stay in [change-aware validation](../../../projects/change-aware-validation/plan.md).

## Queue

The cards in the project's tasks table are the queue. Do not copy them here.
- [Multi-repo delivery tasks](../../../projects/multi-repo-delivery/tasks.md)

## Changing a plan

Use [Amend an existing plan](../../../../guidance/workstreams/amend-plan.md) on the current source. After a change lands, address the release lead once on [#174](https://github.com/banodoco/otto/issues/174) with the revision, affected IDs, changed waits and action due. At the next check-in reconcile the project branch against main and report remaining discrepancies, who can clear each and what can proceed.

Before each grant, check the [difficulty reason](../../../../guidance/settings.md#default-execution-route), the current holder and the allowed paths. Preserve existing routes until an authorised decision changes them. Never widen a card's scope without the owner's decision.

## How it runs

One orchestrator and one dispatcher serve the project. No per-card managers, ChatGPT chats, browser relay or cloud workers for this lane.

| Role | Responsibility |
| --- | --- |
| `multi-repo-orchestrator` | Read the [release master](../../organisations.md) and the project board. Recheck dependencies and permitted edits, reserve exact paths, issue one `GO` per card, resolve questions and prepare accepted slices as PRs. |
| `multi-repo-dispatcher` | Reconcile decisions, confirm custody, launch at most one author per card, verify the task and merged project heads, dispose of findings and integrate accepted work into the project branch. |
| [release lead](../../organisations.md) | Resolve cross-lane collisions and merge the qualified project PR to main. |

Reconcile the project branch against current main before each `GO`. Retain the original evidence and the spent review round. Preserve the existing holder on an interrupted attempt. Report pushed, tested and landed heads separately.

## Context

- **Decisions:** the project's owner decisions in its [inputs.md](../../../projects/multi-repo-delivery/inputs.md#owner-decisions).
- **Reuse:** Otto's check registry and runner, `pipelines/delivery.toml`, `templates/delivery/` declarations and `otto/chunks.py`.
- **Procedure source:** the [bootstrap](../references/astrid-execution.md) until Otto's release and lane delivery are released.

## Cut line and coordination

- **Never slips:** the snapshot lockfile and drift refusal (MR-1); repo-qualified scope enforcement (MR-3); the producer-consumer contract check (MR-4).
- **Slips first:** the release-train template (MR-5) and the external graduation proof (MR-6).
- **Shared files:** `otto/cli.py` and `otto/templates.py`. Reserve exact functions on the lane board and take collisions with the other lanes to the release lead.
- **Single-repo guarantee:** a workspace that selects nothing must observe no change.

## Owner only

- The owner's go on this brief and on the project's open decisions.
- Turning auto-merge on for any repository.
- Package publication, consumer pins and any change to a consumer repository.
- Scope or completion changes, new spending, credentials or permissions.

## Launch

1. The owner confirms the [open decisions](../../../projects/multi-repo-delivery/inputs.md#owner-decisions) and records the release lead's go.
2. The release lead records the verified local OMP sessions, the coordinator checkout and the dispatcher binding, and posts one scoped `GO` per card with the actual base SHA, route, evidence location and proof.
3. The dispatcher reconciles the project branch against main and posts preflight evidence before the first launch.
4. For recovery, reconcile existing sessions, processes, logs, remote pushes and any review receipt before retrying. Escalate an unresolved binding to the release lead.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| includes-project | project:multi-repo-delivery | included |
