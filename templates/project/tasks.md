# Tasks — Project name

[Plan](plan.md) · [Inputs](inputs.md)

A draft can use a short outline with unknowns. Before dispatch, name each task's bounded outcome, inputs and deliverable, dependencies, route and focused proof. Route is the workspace's own way of choosing who does the task. Reuse source identities in inputs instead of repeating them.

**Task ids:** Use stable, unique task IDs, for example AB-1 and AB-2. Start the task cell with its ID, then its outcome. In Depends on, use comma-separated task IDs from this table, or — for no dependencies.

**Critical path:** List the ordered task IDs that bound the finish.

**Test inventory:** Name the existing checks or tests affected, if any.

| Task / outcome | Route | Depends on | Scope | Focused proof |
| --- | --- | --- | --- | --- |
| | | | | |

Add task details below the table only when useful. The planner (or reviewer filing a finding) uses Scope to describe expected areas, shared interfaces and, when useful, example paths. These are coordination and review hints. A necessary supporting edit in the assigned repository can proceed without a path amendment. Explain it with the diff and focused proof. Explicit exclusions, protected resources and writer reservations still apply. Identify dependencies where tasks would change the same thing. A proof names the observable result and how to verify it; do not invent broad checks, duplicate task ledgers or extra approvals. This table is the plan, not its progress: record claims, holds, ticks, evidence and review findings on the plan's task event ref `refs/otto/tasks/<plan>` (`otto task-events emit`), never in this file. A tick links its evidence.
