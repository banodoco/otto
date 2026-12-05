---
description: Bind pinned astrid-dev release, Lead and lane procedures to Otto for the organisations release, until Otto ships its own.
---

# Organisations release: execution bootstrap

Read the [release master](../../organisations.md), then your lane brief. This page binds astrid-dev's proven procedures for running a release with a Lead and several lanes to Otto. It is temporary: Otto's own release and lane delivery (release-lane delivery, after M2) and the Lead and lane procedures (software development template SW-7) replace it. This release is their second witness, so note on your board where a procedure did not fit Otto.

**Procedure source:** banodoco/astrid-dev at `ae7668371964c3975bd7e9c8f40eb96e83ba35c7` (5 December 2026). Every astrid-dev link below uses that revision. Where Otto's own guidance on main covers the same thing, Otto's wins.

## Bindings

| astrid-dev concept | Here |
| --- | --- |
| Repository | banodoco/otto; workspace at `dev/`, package, tests and guidance at the repository root |
| Release brief | [organisations](../../organisations.md); release lead `organisations-lead` |
| Lane brief | `dev/releases/organisations/briefs/<lane>.md`; each included project's Run start points to it |
| Plan and tasks | `dev/projects/<slug>/plan.md`, `inputs.md` and `tasks.md`; project slugs and task IDs such as DS-1, not plan numbers |
| Release branch `release/<N>/main` | Otto main. Task branches `task/<slug>/<id>` merge into `project/<slug>`; accepted slices and finished projects land on main by PR, merged by the Lead |
| Boards | GitHub issues on banodoco/otto: the Lead's board and one per lane, opened at launch; messages use the run format already on #56 |
| Proof | `otto check` (pinned and source), the Python test suite, the card's focused proof, on the merged project head |
| Packages | Otto package publications at the release's milestones, each the owner's go on an exact candidate |

**Do not run** astrid-dev's commands or scripts in Otto: `astrid_dev.py`, `scripts/boards.py`, `release_branches.py`, `release_issues.py`, product tuples, GPU qualification or deployment. Their checks are done by hand here until Otto has them: board health by reading the boards; release status by reading each project's `tasks.md`.

## Read for your role

| Work | Otto guidance on main | Pinned astrid-dev procedure |
| --- | --- | --- |
| Lead: own the release, divide and re-lane with the owner, gates, hourly cross-lane check | [Leader](../../../../guidance/roles/leader.md) | [Leader](https://github.com/banodoco/astrid-dev/blob/ae7668371964c3975bd7e9c8f40eb96e83ba35c7/agent/roles/leader.md), [Lanes, divided with the owner](https://github.com/banodoco/astrid-dev/blob/ae7668371964c3975bd7e9c8f40eb96e83ba35c7/agent/roles/leader/lane-orchestrators.md), [Zoom out](https://github.com/banodoco/astrid-dev/blob/ae7668371964c3975bd7e9c8f40eb96e83ba35c7/agent/roles/leader/zoom-out.md), [Retrospective](https://github.com/banodoco/astrid-dev/blob/ae7668371964c3975bd7e9c8f40eb96e83ba35c7/agent/roles/leader/retrospective.md) |
| Release records and the brief ladder | — | [Release: keep the release's records](https://github.com/banodoco/astrid-dev/blob/ae7668371964c3975bd7e9c8f40eb96e83ba35c7/agent/shared/workstreams/release.md#keep-the-releases-records), [release template](https://github.com/banodoco/astrid-dev/blob/ae7668371964c3975bd7e9c8f40eb96e83ba35c7/templates/release/release.md), [lane template](https://github.com/banodoco/astrid-dev/blob/ae7668371964c3975bd7e9c8f40eb96e83ba35c7/templates/release/lane.md) |
| Orchestrator: run a lane from its brief, hourly parallelism pass, keep the queue moving | [Orchestrator](../../../../guidance/roles/orchestrator.md) | [Run a lane from its brief](https://github.com/banodoco/astrid-dev/blob/ae7668371964c3975bd7e9c8f40eb96e83ba35c7/agent/roles/orchestrator/lane-orchestrator.md), [Keep a queue moving](https://github.com/banodoco/astrid-dev/blob/ae7668371964c3975bd7e9c8f40eb96e83ba35c7/agent/roles/orchestrator/start-project.md#keep-a-queue-moving) |
| Host Codex workers from a Claude cloud session | [Orchestrator: use Codex from Claude cloud](../../../../guidance/roles/orchestrator.md#use-codex-from-claude-cloud) | [Codex in Claude cloud](https://github.com/banodoco/astrid-dev/blob/ae7668371964c3975bd7e9c8f40eb96e83ba35c7/agent/shared/workstreams/codex-in-claude-cloud.md), [Codex cloud sessions](https://github.com/banodoco/astrid-dev/blob/ae7668371964c3975bd7e9c8f40eb96e83ba35c7/agent/roles/orchestrator/codex-cloud-sessions.md) |
| Start, check in, hand over | [Boards](../../../../guidance/workstreams/boards.md) | [Start a session](https://github.com/banodoco/astrid-dev/blob/ae7668371964c3975bd7e9c8f40eb96e83ba35c7/agent/shared/workstreams/start-session.md), [Check-in](https://github.com/banodoco/astrid-dev/blob/ae7668371964c3975bd7e9c8f40eb96e83ba35c7/agent/shared/workstreams/check-in.md), [Hand over](https://github.com/banodoco/astrid-dev/blob/ae7668371964c3975bd7e9c8f40eb96e83ba35c7/agent/shared/workstreams/hand-over.md) |
| Manage a project's cards and close tasks | [Manager](../../../../guidance/roles/manager.md), [Merge](../../../../guidance/workstreams/merge.md) | [Manager](https://github.com/banodoco/astrid-dev/blob/ae7668371964c3975bd7e9c8f40eb96e83ba35c7/agent/roles/manager.md), [Close a task](https://github.com/banodoco/astrid-dev/blob/ae7668371964c3975bd7e9c8f40eb96e83ba35c7/agent/shared/workstreams/close-task.md) |
| Reviews and sense checks | [Review](../../../../guidance/workstreams/review.md) | [Review](https://github.com/banodoco/astrid-dev/blob/ae7668371964c3975bd7e9c8f40eb96e83ba35c7/agent/roles/manager/review.md), [Sense check](https://github.com/banodoco/astrid-dev/blob/ae7668371964c3975bd7e9c8f40eb96e83ba35c7/agent/shared/workstreams/sense-check.md) |
| Implement a card | [Worker](../../../../guidance/roles/worker.md), [Iterate](../../../../guidance/workstreams/iterate.md) | [Worker](https://github.com/banodoco/astrid-dev/blob/ae7668371964c3975bd7e9c8f40eb96e83ba35c7/agent/roles/worker.md) |
| Qualify, carry forward, close | — | [Release qualification](https://github.com/banodoco/astrid-dev/blob/ae7668371964c3975bd7e9c8f40eb96e83ba35c7/agent/shared/workstreams/release-qualification.md), [Move to release](https://github.com/banodoco/astrid-dev/blob/ae7668371964c3975bd7e9c8f40eb96e83ba35c7/agent/shared/workstreams/move-to-release.md) |

Read astrid-dev's [run contract](https://github.com/banodoco/astrid-dev/blob/ae7668371964c3975bd7e9c8f40eb96e83ba35c7/agent/shared/run-contract.md) and [pipeline](https://github.com/banodoco/astrid-dev/blob/ae7668371964c3975bd7e9c8f40eb96e83ba35c7/agent/shared/pipeline.md) through these bindings, and Otto's own [run contract](../../../../guidance/run-contract.md) first. Selecting a procedure grants no authority: the owner's recorded go and each brief's Owner only section govern.
