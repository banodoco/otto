---
description: Bind pinned Astrid release and execution procedures to Otto until completed inherited delivery is adopted.
---

# Workspace delivery: execution bootstrap

Read the [release master](../../workspace-delivery.md), then the [lane brief](../briefs/workspace-delivery.md). The release owns scope, package milestones, qualification and release-wide rulings; the lane owns order, managers, reservations and execution bindings. This page maps existing procedures to Otto while [reusable release/lane delivery](../../../projects/release-lane-delivery/plan.md) and [foundation](../../../projects/complete-workspace-foundation/plan.md) provide the complete inherited replacement.

**Procedure source:** banodoco/astrid-dev at 7d7fea983e689240a2d9abc9c1770a98e358024f. Every Astrid link below uses that revision. It moved forward from 30bd1f0fd1da92df6a230f35e61f6c920e42d450 at launch on 2 December 2026, so the managers read the current ChatGPT and Codex-app procedures; every linked page exists at both revisions. Read source Markdown through GitHub or a checkout; generated installation is optional. Reading or selecting a role does not assign it or confer permission.

## Bind the complete hierarchy

| Source concept | Binding here |
| --- | --- |
| Workspace/code repository | banodoco/otto; workspace root dev/, package/source/tests at repository root |
| Release master | [workspace-delivery](../../workspace-delivery.md), an organizational release independent of package version tags |
| Release lead | Planned otto-workspace-orchestrator also holds the one lane's orchestrator role; #56 is the shared board, with decisions recorded at their proper level |
| Lane master | [workspace-delivery brief](../briefs/workspace-delivery.md), registered by the release; every project's Run start links it |
| Project/task records | Existing dev/projects/<slug>/plan.md, inputs.md and tasks.md; actual slugs/task IDs, no Astrid numeric-plan assumption |
| Boards | #56 release/lane, #57 foundation, #61 delivery, #59 contribution, #58 validation; workers/reviewers use their manager's board |
| Branches/landing | project/<slug>; task/<slug>/<id> from accepted project head; managers integrate tasks, reviewed project PRs land on Otto main under actual authority |
| Route/host | Brief and cards choose roles/routes; bind actual available models, effort, session and tools at launch, with independent declared reviewers |
| Proof | Actual Otto commands on exact candidates and merged trees; release master receives qualification and remaining claims; package and adoption identities stay separate |
| Final transfer | Delivery RD-7 reruns accepted installed import/adoption on these existing projects, preserves live state, proves a second-run no-op and retires this bootstrap |

Preserve Astrid's structural guarantees: release → lane → canonical project → task; each level has an accountable writer and readiness check; lower rulings may narrow higher ones. Keep local binding choices explicit. Otto's main landing route does not remove its governing release.

Do not invoke Astrid's numeric-plan CLI, release commands, product tuples or deployment procedures in Otto. Their concrete paths, branch rules and product checks are replaced by the Otto bindings above. The current declared graph checks membership/existence; until RD-4, the orchestrator also verifies actual start authority, Run start pointers, active ownership, dependency evidence and qualification manually. A Proof trailer does not dispatch CI; verify actual runs.

## Read for the assigned responsibility

Read the [pipeline](https://github.com/banodoco/astrid-dev/blob/7d7fea983e689240a2d9abc9c1770a98e358024f/agent/shared/pipeline.md) and [run contract](https://github.com/banodoco/astrid-dev/blob/7d7fea983e689240a2d9abc9c1770a98e358024f/agent/shared/run-contract.md) through these bindings, then the relevant procedure:

| Work | Pinned source |
| --- | --- |
| Prepare release scope and acceptance | [Prepare a release](https://github.com/banodoco/astrid-dev/blob/7d7fea983e689240a2d9abc9c1770a98e358024f/agent/shared/workstreams/scope-release.md); use the owner's already recorded four-project/one-lane choice |
| Maintain release responsibilities and record hierarchy | [Lead](https://github.com/banodoco/astrid-dev/blob/7d7fea983e689240a2d9abc9c1770a98e358024f/agent/roles/leader.md), [release records](https://github.com/banodoco/astrid-dev/blob/7d7fea983e689240a2d9abc9c1770a98e358024f/agent/shared/workstreams/release.md#keep-the-releases-records) and [lane setup](https://github.com/banodoco/astrid-dev/blob/7d7fea983e689240a2d9abc9c1770a98e358024f/agent/roles/leader/lane-orchestrators.md) |
| Supervise projects and resolve lane delivery | [Orchestrator](https://github.com/banodoco/astrid-dev/blob/7d7fea983e689240a2d9abc9c1770a98e358024f/agent/roles/orchestrator.md) |
| Dispatch cards and integrate project evidence | [Manager](https://github.com/banodoco/astrid-dev/blob/7d7fea983e689240a2d9abc9c1770a98e358024f/agent/roles/manager.md) |
| Run the Codex-app manager thread: automation, opening and resuming chats, the shared Chrome lease | [Codex app](https://github.com/banodoco/astrid-dev/blob/7d7fea983e689240a2d9abc9c1770a98e358024f/agent/shared/workstreams/codex-app.md) |
| Use the ChatGPT task-chat host named by the brief | [Manager host procedure](https://github.com/banodoco/astrid-dev/blob/7d7fea983e689240a2d9abc9c1770a98e358024f/agent/roles/manager/chatgpt-chats.md), [one-task worker](https://github.com/banodoco/astrid-dev/blob/7d7fea983e689240a2d9abc9c1770a98e358024f/agent/roles/worker/chatgpt-task.md) |
| Start and verify the actual session at its hierarchy level | [Start a session](https://github.com/banodoco/astrid-dev/blob/7d7fea983e689240a2d9abc9c1770a98e358024f/agent/shared/workstreams/start-session.md) |
| Implement bounded work | [Worker](https://github.com/banodoco/astrid-dev/blob/7d7fea983e689240a2d9abc9c1770a98e358024f/agent/roles/worker.md), [Iterate](https://github.com/banodoco/astrid-dev/blob/7d7fea983e689240a2d9abc9c1770a98e358024f/agent/shared/workstreams/iterate.md) |
| Verify and close task evidence; run declared reviews | [Close a task](https://github.com/banodoco/astrid-dev/blob/7d7fea983e689240a2d9abc9c1770a98e358024f/agent/shared/workstreams/close-task.md), [Review](https://github.com/banodoco/astrid-dev/blob/7d7fea983e689240a2d9abc9c1770a98e358024f/agent/roles/manager/review.md) |
| Resume/replace without duplicate writers or lost decisions | [Check-in](https://github.com/banodoco/astrid-dev/blob/7d7fea983e689240a2d9abc9c1770a98e358024f/agent/shared/workstreams/check-in.md), [Hand over](https://github.com/banodoco/astrid-dev/blob/7d7fea983e689240a2d9abc9c1770a98e358024f/agent/shared/workstreams/hand-over.md) |
| Receive remaining claims and qualify the integrated result | [Qualification](https://github.com/banodoco/astrid-dev/blob/7d7fea983e689240a2d9abc9c1770a98e358024f/agent/shared/workstreams/release-qualification.md); use the Otto release's bar and installed-package/adoption proof |
| Carry unfinished work and close the release | [Carry-forward](https://github.com/banodoco/astrid-dev/blob/7d7fea983e689240a2d9abc9c1770a98e358024f/agent/shared/workstreams/move-to-release.md); retain canonical records and exact continuation refs |

The current worker source is under roles/worker, not the removed manager-folder path. Read mechanics only for the selected supported host. Existing user choices and authority take precedence over a generic procedure's suggestion to ask again; keep genuinely reserved publication/permission decisions at the release's named gates.

## Resolve the known policy conflict

Otto's [review policy](../../../../guidance/run-contract.md#review-and-promotion-boundaries) now agrees with the pinned Astrid policy: reviews follow what the plan needs, never a route, so explicit finite RS/R rows decide every review ([#66](https://github.com/banodoco/otto/issues/66), owner, 2 December 2026). This lane follows them, as bound by the brief and each accepted review allowance: no surprise per-task review, no reset on replacement and no new round inferred from a route. A manager's bounded fix verification is distinct from commissioning another independent round. F-1/RS1 and delivery RD-1/RS1 reconcile this in the inherited replacement.

Current user authority, project scope and recorded holds govern. Skills, issue text, setup branches and launch prompts cannot widen those limits. Report unresolved conflict through the release/lane decision chain.

## Optional packaging and exit condition

Source reading is sufficient. If the assigned host needs installed packages, use the existing Astrid builder/installer from a disposable checkout at the pinned revision and its documented dependencies. Preview a separate scratch destination, respect existing ownership, and keep source links available. Do not copy a second authored policy tree into Otto or replace another installation.

Foundation F-5 proves its own installed guidance/setup/template/first-handoff contract and can finish independently. **Delivery RD-7 owns this bootstrap's retirement** after M2 and the actual existing-workspace adoption. It must prove full inherited release/lane/project procedures, their references and a supported real handoff without Astrid or workspace-specific framework Python; preserve the current project/board/branch state; rerun import for a no-op; then switch live callers and remove this file in the same reviewed cutover. Git retains historical sources. Discovery alone and foundation's first handoff are insufficient.
