---
description: Use pinned Astrid execution procedures for the Otto workspace-delivery lane until the inherited foundation replaces this bootstrap.
---

# Workspace delivery: execution bootstrap

Start with the [workspace-delivery brief](workspace-delivery.md). It owns this lane's authorization, roles, order, review budgets, proof venues and launch state. This page only binds existing Astrid procedures to Otto while [Complete the inherited workspace foundation](../projects/complete-workspace-foundation/plan.md) supplies their Otto-only replacement.

**Procedure source:** `banodoco/astrid-dev` at `1f67ef8b451e02ab502169e3b30560b8ace1b41a`. Every Astrid link below is pinned to that revision. Read linked source Markdown directly through GitHub or a checkout: that is immediately usable and requires no generated skill installation. A source's role name describes its procedure; it does not assign that role or grant permission.

## Bind the procedure to this lane

| Source concept | Binding here |
| --- | --- |
| Workspace and code repository | `banodoco/otto`; the workspace root is `dev/`, while Python source, tests and packaging live at the repository root. |
| Plan/project and task records | `dev/projects/<slug>/plan.md`, `inputs.md` and `tasks.md`. Use the real slug and task ID, not an Astrid plan number. |
| Lane master document | [workspace-delivery.md](workspace-delivery.md); each project's Run start points there. |
| Orchestrator board | [Otto #56](https://github.com/banodoco/otto/issues/56). |
| Manager boards | [#57 foundation](https://github.com/banodoco/otto/issues/57), [#58 validation](https://github.com/banodoco/otto/issues/58), [#59 contribution](https://github.com/banodoco/otto/issues/59). Workers and reviewers use their manager's board. |
| Project branch | `project/<slug>`, with its exact starting SHA recorded at launch. |
| Task branch | `task/<slug>/<id>`, cut from the assigned project head. Resume an existing task at its recorded head; do not create a second writer. |
| Landing | Task candidates return to their manager; projects land by PR to Otto `main` under the brief's merge authority. |
| Route and host | The brief binds orchestrator and manager roles; the card binds its worker's route; declared reviews use an independent high-judgment reviewer. Resolve actual model availability, effort and host at launch and record them. A source example is not a model binding or evidence that a session is running. |
| Proof | The Otto card's focused commands on its exact candidate, then focused proof on the merged project tree. The brief owns integrated proof and distribution/adoption gates. |

Do not invoke Astrid's release machinery or `scripts/astrid_dev.py` as this lane's runtime. Its numeric-plan preflight, release status, release branches, CI conventions and board IDs do not apply to Otto. Readiness is established from the brief, the actual project records, landed dependencies, reservations and current Otto checks. Likewise, a `Proof:` trailer alone does not dispatch a workflow: verify the Otto workflow actually ran before citing hosted proof.

## Read for the work in front of you

Read the [Astrid pipeline](https://github.com/banodoco/astrid-dev/blob/1f67ef8b451e02ab502169e3b30560b8ace1b41a/agent/shared/pipeline.md) and [run contract](https://github.com/banodoco/astrid-dev/blob/1f67ef8b451e02ab502169e3b30560b8ace1b41a/agent/shared/run-contract.md) through the bindings above, then the procedure for your assigned role:

| Work | Pinned source |
| --- | --- |
| Supervise the three projects and resolve lane-level delivery questions | [Orchestrator](https://github.com/banodoco/astrid-dev/blob/1f67ef8b451e02ab502169e3b30560b8ace1b41a/agent/roles/orchestrator.md) |
| Dispatch one project's cards and integrate their evidence | [Manager](https://github.com/banodoco/astrid-dev/blob/1f67ef8b451e02ab502169e3b30560b8ace1b41a/agent/roles/manager.md) |
| Use the ChatGPT task-chat host named by the brief | [Manager's ChatGPT workstream](https://github.com/banodoco/astrid-dev/blob/1f67ef8b451e02ab502169e3b30560b8ace1b41a/agent/roles/manager/chatgpt-chats.md) and [one-task worker](https://github.com/banodoco/astrid-dev/blob/1f67ef8b451e02ab502169e3b30560b8ace1b41a/agent/roles/worker/chatgpt-task.md) |
| Prepare a session and check its actual startup | [Start a session](https://github.com/banodoco/astrid-dev/blob/1f67ef8b451e02ab502169e3b30560b8ace1b41a/agent/shared/workstreams/start-session.md) |
| Implement or repair a scoped candidate | [Worker](https://github.com/banodoco/astrid-dev/blob/1f67ef8b451e02ab502169e3b30560b8ace1b41a/agent/roles/worker.md) and [Iterate](https://github.com/banodoco/astrid-dev/blob/1f67ef8b451e02ab502169e3b30560b8ace1b41a/agent/shared/workstreams/iterate.md) |
| Validate READY-PROOF, integrate and record a task | [Close a task](https://github.com/banodoco/astrid-dev/blob/1f67ef8b451e02ab502169e3b30560b8ace1b41a/agent/shared/workstreams/close-task.md) |
| Run a declared review and dispose of every finding | [Review](https://github.com/banodoco/astrid-dev/blob/1f67ef8b451e02ab502169e3b30560b8ace1b41a/agent/roles/manager/review.md) |
| Resume or replace a stalled session without duplicating writers | [Check-in](https://github.com/banodoco/astrid-dev/blob/1f67ef8b451e02ab502169e3b30560b8ace1b41a/agent/shared/workstreams/check-in.md) and [Hand over](https://github.com/banodoco/astrid-dev/blob/1f67ef8b451e02ab502169e3b30560b8ace1b41a/agent/shared/workstreams/hand-over.md) |

The current worker source is `agent/roles/worker/chatgpt-task.md`; the removed manager-folder path is not a valid reference. Read procedures for the selected host only. Record a session's first STATUS and tested wake/resume mechanism before describing it as active; a board, launch text or local helper is not a running persistent manager.

## Resolve the known policy conflict

Otto's present [review policy](../../guidance/run-contract.md#review-and-promotion-boundaries) still describes automatic per-card review triggers for `S` work and contract changes. The pinned Astrid policy instead uses **explicit, finite `RS` and `R` rows**. This lane follows the latter, as bound by the canonical brief and each project's accepted review budget: no surprise per-task review gates, no reset of consumed rounds, and no new round inferred from a route label. A manager's bounded check of a fix is distinct from commissioning another independent review.

Actual current user authorization and the lane's recorded decisions govern. Reading or installing guidance cannot widen scope, change merge rights, override a refusal or authorize spending, tagging or downstream adoption. Preserve existing assertions and report any unresolved conflict through the brief's decision chain. Foundation F-1/RS1 must reconcile these source differences for the inherited replacement.

## Optional host packaging and the exit condition

Source reading is sufficient for this bootstrap. If an authorized host needs installed packages, use the existing Astrid builder/installer from a disposable checkout at the pinned revision, with its documented dependencies and a separate scratch destination. Preview the changes, respect the host's permissions and foreign ownership, and keep the source checkout available for its links. Do not copy a second authored policy tree into Otto, replace another installation or treat installation as execution authority.

Foundation **F-5 must prove the replacement before retiring this file**: an installed candidate wheel, without an Astrid checkout or workspace-specific Python, exposes the needed roles, workstreams and skills; a fresh agent can discover them, execute and prove a bounded task, and hand off its evidence and next action under local authority. Include the populated-workspace upgrade and preservation checks from that card. After the accepted proof, switch live lane/startup references to the inherited Otto sources and delete this bootstrap in the same cutover. Leave no compatibility shim or duplicate policy authority; git retains the historical source pin and evidence.
