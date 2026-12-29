## Otto development project records

Use the [project directory](workspace:otto-dev:resource/projects/README.md) and [project pack templates](workspace:otto-dev:resource/projects/templates/project/plan.md). Write the outcome and exclusions in plan.md, record alternatives and [challenge](workspace:otto-dev:shared/workstreams/sense-check) in inputs.md, then divide tasks.md into stable IDs with scope, dependencies, [route](workspace:otto-dev:shared/workstreams/assess-task-difficulty) and focused proof.

Keep the plan in `tasks.md`. Append claims, holds, ticks, evidence and review verdicts to `refs/otto/tasks/<plan>` with `otto task-events emit`. Never commit these events to a `Progress` column. For dated actions, use [dated work](otto:workstreams/dated-work) and its linked examples. Keep gate changes in the source task table as well.

For a new project with one independent contract review (`RS1`) and one final review (`R`), both on the `review` route with linked verdicts, use the [standing owner approval](https://github.com/banodoco/otto/pull/1215). Register it in `scripts/review-stops.toml` without asking again. Land that entry first because CI reads the manifest from the base branch. Preserve existing limits, verdicts and holds. Check the authority for any different arrangement. The planning critique spends no delivery round.

Check joins, conflicting writers and review stops. Leave Run start pending until actually authorized. Regenerate views and [check the workspace](workspace:otto-dev:shared/workstreams/green). The owner can identify the first ready action, acceptance test and unresolved decisions. Placement and launch remain separate.
