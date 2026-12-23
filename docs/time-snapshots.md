# Time on an existing record

Use a [declared milestone](../guidance/workstreams/milestones.md) for a point you want to find again, such as a review or a delivery. The project still owns its task list. A campaign, release or other kind can own its own points. A date is optional. A missing date says nothing about whether the work is finished.

## Try it on a project

Add this section to a project plan in a trusted Otto workspace. Use one owning record per document. The optional section is the opt-in. Keep the header and leave unused cells blank. Use `TBD` for an unknown due date.

~~~markdown
## Timed outcomes

| Milestone | Outcome | Type | State | Due | Prerequisites | Evidence | Period | Start | Holder | Next actor | Action | Review | Progress | Completed |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| rough | Rough cut | target | active | 2027-01-08 | | tasks.md | 2027-01 | | Studio | Editor | Compare takes | 2027-01-07 | 2027-01-04 | |
| show | Screen the film | deadline | planned | 2027-01-10 | rough | | | 2027-01-09 | Studio | Producer | Book screen | 2027-01-08 | | |
~~~

From the source checkout containing this feature, run the following command against that workspace. A trusted workspace can load its normal local Python adapters. Keep the output private.

~~~sh
python3 -m otto.time_snapshot --root "$WORKSPACE" --workspace studio \
  --revision working-tree --as-of 2027-01-07 --kind project
~~~

There are two items. The rough cut needs review and has gone three days without recorded progress. The screening waits for the cut. When the cut is actually complete, mark that row done, record its evidence and actual day under Completed, then run again. The screening becomes ready if its remaining prerequisites are done. No date or state is copied to the parent.

Repeat `--kind` to include additional kinds in the same dependency graph. A bare prerequisite key refers to this table. Use `project:sample:rough` for a different owner. Use stable keys when rescheduling. Bad dates, malformed tables, ambiguous references, missing dependencies and cycles fail the read.

## What to author

- **Timing.** Type is target, deadline, scheduled, window, review or practice. An inclusive window uses Start and Due together or leaves both unknown. A planning Period such as `2027` or `2027-01` never creates a deadline. Use distinct rows for separately completed outcomes. Review is the next check on this item. A review that is itself a deliverable gets its own row.
- **State.** Use proposed, planned, active, waiting, blocked, done or cancelled. An undated proposal is an intention. A missed target remains a target. A done item without a known completion day cannot establish when it happened. A recorded completion needs evidence. Keep evidence in the owning workspace.
- **Responsibility.** Holder is accountable for the work. Next actor and Action say who can move it and how, for example by following a task link. A wait needs a named holder, next move and review date. A blocked or late prerequisite can threaten the start even while the deadline is in the future.
- **Progress.** Supply the actual last movement on this item. With no date, activity is unknown. Active work is flagged after three calendar days by default, configurable with `--stale-days`. An ongoing practice is exempt. A check-in, edit or live session alone proves no progress. The reader never claims a task, sends a reminder or changes a schedule.

## Exchange contract

`otto.time.v1` is a day view of the records supplied now. Use a single agreed civil date for a portfolio. Instants require an explicit conversion upstream. The reader refuses to truncate them. For a historical reconstruction use the source at that revision. Supply a verified clean source SHA as revision or label it `working-tree`. The reader records that label and does not attest Git provenance.

The document contains schema, workspace (registry key), revision, as_of, read_parameters, items and undated_records. `read_parameters` records the rule and the scope the read used — `stale_days`, the threshold behind "stalled", and `kinds`, the selected owner kinds — so a consumer can state the rule that triggered an alert and tell a kind left out of the read from one read and found empty. Each item has a stable local id, outcome, kind, authored state, readiness status, due, start, review, progress, completed, holder, next_actor, action, evidence, relative source with line, goals, prerequisite IDs, coverage and alerts. Period is optional. Unknown dates are null. A reader joins on workspace and id. Unrepresented records are a separate inventory. A source with no rows only says that no timed outcomes were supplied for the requested scope.

For a workspace with existing tables, pass located rows from `read_milestones` directly to `build_snapshot(workspace, revision, as_of, milestones, records=..., goals=..., stale_days=..., kinds=...)`. `kinds` is the owner-kind scope the caller read and `stale_days` the stale threshold; both are echoed in `read_parameters`. The remaining arguments take owner references and an optional mapping from owner reference to related goal references. The extra columns above supply optional metadata. This uses the same prerequisite checks and assessment as the standard reader. An adapter can retain custom state words and kinds, including a provisional draft. Qualify new producer versions and consumer pins separately. The [project pack](../dev/projects/workspace-management/plan.md) tracks wider adoption.
