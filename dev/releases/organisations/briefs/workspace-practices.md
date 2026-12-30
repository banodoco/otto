# Lane brief — Workspace practices

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-lane-workspace-practices; sources: release, lane and project records. Do not edit. -->
[Strategy](../../../strategy.md) · [Organisations from Otto](../../organisations.md) (active) · [Workspace operating practices and the software template](../../../projects/workspace-operating-practices/plan.md)
<!-- block:delivery-links:end -->

**Lane:** workspace-practices

**Release:** [organisations](../../organisations.md)

**Status:** queued

**State:** The [owner authorised implementation](https://github.com/banodoco/otto/issues/174#issuecomment-8208927328) on 30 December 2026 and asked Otto Lead to queue and deploy the lane. The actual run start is pending the checks below. Each receiving owner retains their own adoption window.

**Orchestrator:** `workspace-practices-orchestrator` coordinates the project, confirms dependencies and hands verified results to [Otto Lead](https://github.com/banodoco/otto/issues/174).

**Dispatcher:** `workspace-practices-dispatcher` owns the project queue and proof after activation. Only this role may start workers under an accepted grant.

**Reviewer:** An independent reader on the `review` route for each of the [two review stops](../../../projects/workspace-operating-practices/tasks.md#review-stops).

**Board:** [#1237](https://github.com/banodoco/otto/issues/1237) serves this lane and its one project. Use the existing `otto-organisations-2026-12` envelope. The role names designate responsibilities only.

## Outcome

Make workspace guidance and project structure reusable, keep ordinary notes free to coexist with them, and prove that the declared checks run after each migration. The [project plan](../../../projects/workspace-operating-practices/plan.md) owns the scope. Its [task table](../../../projects/workspace-operating-practices/tasks.md) is the only queue. The earlier [Templates lane](templates.md) retains its other projects and no assignment for this one.

## Run start and limits

**Start authorised.** The [owner decision](https://github.com/banodoco/otto/issues/174#issuecomment-8208927328) supersedes the 29 December setup hold. Otto Lead may reuse or reprovision a verified idle machine or provision a new AWS machine under the [standing fleet limits](https://github.com/banodoco/otto/issues/174#issuecomment-8206695931). Check ownership, active work and leases first. Preserve recoverable work and track cleanup. Keep worker dispatch pending until the actual run start is recorded.

Before dispatch, the Lead and orchestrator must verify the following.

1. Check [WOP-D1 and WOP-D3](../../../projects/workspace-operating-practices/inputs.md#owner-decisions), the [trusted review policy](../../../../scripts/review-stops.toml) and the advertised Otto main revision. Confirm a single project membership and both registered stops on main. Reconcile any intervening claims or task events. Earlier planning reviews consume no run allowance.
2. Confirm the actual holders, trusted programmatic dispatcher entrypoint, [route bindings](../../../model-routing.yaml), capacity and proof venue under [managed dispatch](../../managed-workers/dispatch.md). Bind the real sessions only then. Verify an addressed board round trip and record the actual Run start in the project inputs. A missing binding or permit keeps dispatch blocked. Never borrow a Templates session or grant.
3. Start with WOP-1 alone. Give the dispatcher the accepted head and the [inventory requirements](../../../projects/workspace-operating-practices/migration.md#workspace-adoption-roster). Verify its first receipt and the tested baseline before the design review. Use the [branch policy](../../../.otto/branch-policy.toml) for Otto card PRs from current main. The Lead verifies and merges eligible changes. Receiver owners control changes in their own repositories.

## Projects and order

| When | Work that can proceed together | What must join |
| --- | --- | --- |
| Owner start and confirmed custody | Inventory all six workspaces under WOP-1 while Packs completes independent work. | Freeze the common contract and fixtures. WOP-RS1 must accept them. |
| Design accepted | Resolve guidance, render summaries, prepare the author rubric, read project requirements and verify behavioural checks in parallel. | WOP-2b integrates all five results and verifies the installed readers. |
| Readers integrated | Work on project creation, safe selection changes and CI in parallel. | WOP-3 verifies all three together in the software template. WOP-3a rehearses upgrades and rollback before any receiver switches. |
| Compatible support on main | Each of the [six receiving owners](../../../projects/workspace-operating-practices/migration.md#workspace-adoption-roster) may adopt independently after local approval. | WOP-6 needs every adoption receipt, including any newly identified workspace. WOP-R checks the actual result. |

Parallelism depends on available slots and [file custody](../../../projects/workspace-operating-practices/tasks.md#file-custody). Serialise edits to shared paths. Coordinate with [Packs](https://github.com/banodoco/otto/issues/863), [Shapes](../../../projects/declared-workspace-shapes/tasks.md#consumer-handoff) and [validation](../../../projects/change-aware-validation/plan.md#portable-check-inputs). Keep PK-16, SW-11, selective CI routing, release tags and live switches separate. A waiting receiver holds only its adoption and final closure.

## Handoff

Once running, the [orchestrator](../../../agent/roles/orchestrator/lane-orchestrator.md) verifies grants, handoffs and current holds with the [dispatcher](../../../agent/roles/dispatcher.md) on the same board. Record progress through the existing task events. Resolve an uncertain attempt before retrying. Escalate unresolved cross-lane conflicts to the Lead. Return accepted revisions, proof of actual checks and use, retired callers, recovery evidence and remaining decisions. Keep private evidence with its owner.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| includes-project | project:workspace-operating-practices | included |
