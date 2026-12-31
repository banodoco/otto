# Workspace management

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-project-workspace-management; sources: release, lane and project records. Do not edit. -->
[Strategy](../../strategy.md) · No lane declared
<!-- block:delivery-links:end -->

**Project:** Workspace management

**Goal:** See what needs attention across workspaces on a given day and follow each item back to the record that owns it.

**Status:** active

**Owner:** owner. No standing manager assigned.

**Estimate:** TBD

**Waiting on:** The [22 December reset](inputs.md#planning-evidence) starts with time on existing records. The wider programme has no assigned release or lane.

## Outcome and scope

Start with a project. Its first cut is a target, a screening is a deadline and a review is a chance to change course. If the screening date is unknown, the review can still have a date. The project keeps its tasks and evidence. The calendar reads the milestones that matter.

A campaign, release or other record can own milestones on the same terms. Declare the table for its kind. A workspace can keep its own words for state, dates and responsibility. Leave estimates, priority order and dependencies as they are. None supplies a missing date.

### What the first version should answer

- **When?** Distinguish a target, deadline, review and time window. Show undated work separately. An unknown date can never be overdue.
- **What changed?** Show the recorded state and evidence alongside the readiness derived from prerequisites. An active item can still be waiting on something. Keep completed and cancelled outcomes distinct.
- **Who can act?** Identify the owner, next action and next check when provided. Surface an overdue check or stale progress with the date and rule that triggered it. Without a recorded progress date, the age of progress is unknown.
- **Where did this come from?** Follow the entry back to its workspace, owning record and milestone row at the source revision. A project and a campaign can use the same local key.

A reader supplies an explicit as-of value. Reading the same sources at the same instant should give the same answer. The view never edits a source, sends a reminder, starts a worker or grants permission. Recurring schedules are outside this first version.

## Existing work and decision

[Declared workspace shapes](../declared-workspace-shapes/tasks.md) delivered date roles and lifecycle categories, calendar projections (DS-5), milestone readiness (DS-7) and a first workspace adoption (DS-9). Build on [the milestone reader](../../../otto/milestones.py) and [its authoring guidance](../../../guidance/workstreams/milestones.md). The earlier [milestones project](../milestones-calendar/plan.md) was superseded.

The original plan bundled the day view with cross-workspace health, coordinated upgrades and onboarding. A single workspace should be able to answer the questions above before any of those is ready. [Inputs](inputs.md) preserve the earlier decisions and the handoff from the old board.

## Sequence and readiness

1. Produce a read-only time snapshot from the same declared milestones on a project and a second kind of record. Check the source links, dates and exceptions against examples with a fixed clock.
2. Review the contract. Exercise it through a first consumer and Hub in separate changes. A workspace can verify its own output while Hub tests aggregation with fixtures.
3. Prove a day across real workspaces. Record coverage and outstanding gaps. The [task table](tasks.md) keeps the later history, health, cross-reference, upgrade and onboarding work separate from the first slice.

## Interfaces and handoff

The [producer](../../../otto/time_snapshot.py) and [worked example](../../../docs/time-snapshots.md) use located rows and reuse Otto’s date ordering and readiness rules. Each workspace runs its own selected version. Pass the snapshot format version, source identity and as-of with its rows. Keep workspace configuration and the list of sources with the management workspace.

Hub combines compatible snapshots and preserves each source link. Report missing, incompatible or stale inputs separately from a successful read of an empty workspace. Hub should never need to open a consumer’s project files to interpret a row.

An as-of assessment answers what the supplied records show at that reference time. Reconstructing what was actually recorded on a past day requires historical sources. Keep the date an event happened separate from when it was entered. The [repository lockfile](../../../otto/snapshot.py) already identifies checkout revisions and has a different purpose.

## Completion

The first slice is demonstrated when a project and a different record kind feed the same view, changing an owning row changes the next result, and every exception can be checked against its source. Verify the same local key in two workspaces, a blocked prerequisite, an unknown date, a completed item and a missing source. Prove that reading leaves the inputs untouched.

Full completion still requires the [cross-workspace evidence](../../gaps/no-view-across-workspaces.md#closure-evidence), an owner queue and health view, checked cross-workspace references, isolated upgrade proposals and a newcomer rehearsal. A fixture, a candidate pull request and a released consumer are separate claims.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| bridges-gap | gap:no-view-across-workspaces | primary |
| bridges-gap | gap:pin-bump-misses-copies | supporting |
| bridges-gap | gap:operational-state-reflects-reality | supporting |
