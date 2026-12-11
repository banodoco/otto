# Projects

Create one directory per project, with a stable lowercase kebab-case name. Copy the [plan](templates/project/plan.md), [inputs](templates/project/inputs.md) and [tasks](templates/project/tasks.md) templates into that directory. Fill the three documents in place; do not treat a template as a live project. Keep project-specific drafts, evidence and other non-pack files in that same directory, beside `plan.md`, `inputs.md` and `tasks.md`, and link to them from the relevant project record. Create the project folder before linking a gap to it.

Set the plan's Status field to `active` to identify active work. Under `## Owner decisions` in inputs.md, write one top-level `- [ ]` item per open decision (including options and recommendation as useful). When resolved, retain the actual choice, date and evidence on that item and change it to `- [x]`. Refresh the workspace's now view after updating project records.

## Release-based delivery

The current four projects are linked from the [workspace delivery release](../releases/workspace-delivery.md) through its [lane](../releases/workspace-delivery/briefs/workspace-delivery.md). Keep these project folders and task IDs canonical. A release/lane grouping links existing work; it does not copy or reset it. Delivery RD-7 owns the final rerun of import/adoption and state-preservation proof. Unassigned backlog remains valid outside this lane.

## Queued follow-up

- [Declared workspace shapes](declared-workspace-shapes/plan.md) — workspaces declare fields, links, keyed tables, dates, issue references and generated lists in `otto.toml`; Astrid Marketing and astrid-dev adopt it. Tackles issues [#39](https://github.com/banodoco/otto/issues/39), [#40](https://github.com/banodoco/otto/issues/40), [#42](https://github.com/banodoco/otto/issues/42), [#45](https://github.com/banodoco/otto/issues/45), [#105](https://github.com/banodoco/otto/issues/105), [#107](https://github.com/banodoco/otto/issues/107) and the milestones board [#100](https://github.com/banodoco/otto/issues/100). It supersedes declarative workspace modelling and milestones and calendar.
- [Organisation templates](organisation-templates/plan.md) — Otto ships empty; organisation templates are chosen at `otto new`, inherited at a pinned version and upgraded with a preview; templates for every kind of record; the marketing template.
- [Software development template](software-development-template/plan.md) — the astrid-dev way of working as a template: lifecycle, evidence, releases, auto-merge; Otto dev and astrid-dev adopt it.
- [Bounded autonomy](bounded-autonomy/plan.md) — proposed shared limits on agent actions, starting with independent reviews and automatic restarts.
- [Agent hosts and boards](agent-hosts-and-boards/plan.md) — board messages reach and wake sessions, sessions run through host adapters, with health, usage and readiness commands.
- [Workspace management](workspace-management/plan.md) — every workspace shares one small skeleton (items, state categories, date roles, holders, activity from history); a management workspace shows each day's done, due and blocked work and what waits on the owner across all of them, with references between workspaces and upgrading them together.
- [Guided organisation design](guided-organisation-design/plan.md) — improve discovery of minimal organisational structure from observed stand-up friction; [issue #104](https://github.com/banodoco/otto/issues/104).
- [Declared transitions](declared-transitions/plan.md) — guarded commands over Otto primitives; builds on declared workspace shapes' bindings, tables and row addresses.
- [Task dispatch and flow](task-dispatch-and-flow/plan.md) — one dispatcher session per lane admits tasks under a shared capacity limit, with holder states and a flow view (waiting, held, blocked, done, and how long each step takes) read from boards; from astrid-dev's deployer.

Superseded and kept for history: [declarative workspace modelling](declarative-workspace-modelling/plan.md) and [milestones and calendar](milestones-calendar/plan.md). All are unassigned queued work outside the current release.
