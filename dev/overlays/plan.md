## Otto development project records

Use the [project directory](workspace:otto-dev:resource/projects/README.md) and [project pack templates](workspace:otto-dev:resource/projects/templates/project/plan.md). Write the outcome and exclusions in plan.md, record alternatives and [challenge](workspace:otto-dev:shared/workstreams/sense-check) in inputs.md, then divide tasks.md into stable IDs with scope, dependencies, [route](workspace:otto-dev:shared/workstreams/assess-task-difficulty) and focused proof.

tasks.md is the plan alone: claims, holds, ticks, evidence and review verdicts are appended to the plan's task event ref `refs/otto/tasks/<plan>` (`otto task-events emit`), never committed to a `Progress` column. For dated actions, use [dated work](otto:workstreams/dated-work) and its linked examples. Keep gate changes in the source task table as well.

Check joins, conflicting writers and review stops. Leave Run start pending until actually authorized. Regenerate views and [check the workspace](workspace:otto-dev:shared/workstreams/green). The owner can identify the first ready action, acceptance test and unresolved decisions; placement and launch remain separate.
