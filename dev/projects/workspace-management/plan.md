# Workspace management

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-project-workspace-management; sources: release, lane and project records. Do not edit. -->
[Strategy](../../strategy.md) · No lane declared
<!-- block:delivery-links:end -->

**Project:** Workspace management

**Goal:** One person manages about ten Otto workspaces as one organisation, and other people can do the same with theirs. Each workspace does its work its own way, through its own template, but all of them share one small skeleton: what the tracked things are, what state they are in, who holds them, what dates are set, and what happened when. A management workspace reads that skeleton from every workspace, so the owner sees, for any day:
- what was done;
- what is due or scheduled;
- what is active or blocked;
- what waits on them.

The owner sees this across all workspaces, without thinking about the mechanism underneath.

**Status:** queued

**Owner:** POM; manager not yet assigned

**Estimate:** not given. Size it at WM-1.

**Waiting on:** deferred, in no release (owner, 8 December 2026, [release order](../../releases/README.md#release-order)). It returns when there are more than about three workspaces.

## Outcome and scope

1. **The shared skeleton.** Declared in each workspace through [declared workspace shapes](../declared-workspace-shapes/plan.md), whatever its template:
   - **Items:** every tracked thing has an address, whether it is a record (project, piece, release, campaign) or a row (task, post, milestone).
   - **State categories:** each kind keeps its own state words but maps each to one of five shared categories: waiting, active, blocked, done, cancelled. For example, Marketing's `approved` maps to waiting and `posted` to done; astrid-dev's release `Draft` maps to active and `Final` to done.
   - **Date roles:** each date field declares its role: due, starts, ends or happens. For example, a post's planned date happens, a release freeze happens, a milestone is due, and a campaign's dates are a range.
   - **Holders:** who holds an item, written one way.

   Local detail stays local; only this skeleton is shared.
2. **Activity from history.** What happened, and when, is read from each workspace's Git history of its records:
   - an item created;
   - a state category changed;
   - a task ticked;
   - a post marked posted;
   - a merge recorded.

   Nobody types completion dates, and the record of what was done on a day is as reliable as the history.
3. **A snapshot per workspace.**
   - Each workspace's own pinned Otto writes a generated, versioned snapshot of its skeleton and recent activity.
   - The management workspace reads only snapshots, never another workspace's files. So workspaces on different Otto versions can be managed together.
   - A snapshot is an ordinary generated view, so no new hook is needed.
4. **The management workspace.** An Otto workspace whose records are the owner's workspaces: repository, pinned Otto, template, owner and purpose. It generates:
   - **a day page and a calendar across workspaces:** done, due, scheduled, active and blocked items for any day, linked back to each item;
   - **what waits on the owner:** decisions, approvals and blocked items, from every workspace;
   - **health:** quiet sessions and unanswered asks, from agent hosts and boards.

   It is made from a management template in the [organisation templates](../organisation-templates/plan.md) catalogue, so anyone can stand one up.
5. **Cross-workspace references.**
   - A record or row can refer to an item in another workspace as `<workspace>:<kind>:<id>`, or to a row address there.
   - References are checked against that workspace's latest snapshot.
   - **Witnesses:**
     - Otto dev's adoption projects refer to astrid-dev plans;
     - Marketing's campaigns refer to astrid-dev releases.
6. **Upgrading together.** From the management workspace, one command and an agent workstream move each listed workspace to a new Otto or template version. Each move is its own pull request, with `otto upgrade`'s preview, the checks and a receipt. One failure does not block the rest.
7. **Documentation for newcomers.** Otto is already public.
   - **What remains:** documentation for someone with no context (install, choose a template, bind it, run, upgrade, add to a management workspace), and a versioned declaration and snapshot schema with migration notes.

**Adoption:**
- Otto dev, astrid-dev and Astrid Marketing declare the skeleton and publish snapshots.
- The owner's management workspace lists them, and later workspaces join at stand-up.

**The proof:**
- the owner's day page shows a real day across three workspaces, every entry traceable to its record and commit;
- an agent with only the public documentation stands up a workspace, adds it to a management workspace and sees it on the day page.

**Out of scope:**
- how any workspace does its work (its template);
- hosting or permissions for other people's workspaces;
- a query language;
- any change to the running release.

**Rule for growth:** the skeleton grows only when two workspaces need the same new field. Everything else stays local.

## Existing work and decision

- **Origin:** owner context, 5 December 2026. Workspaces will do their detail differently. A basic shared structure — consistent tasks, dates and states — should let the owner see everything happening on a day and manage about ten workspaces coherently. The list of workspaces should live in its own management workspace. Otto is already public.
- **Builds on:**
  - declared workspace shapes' declarations, states and dates;
  - organisation templates' inheritance and upgrade;
  - agent hosts and boards' health;
  - the generated views machinery;
  - Git history.
- **Related issues:**
  - [#111](https://github.com/banodoco/otto/issues/111) (operational state that reflects reality);
  - [#44](https://github.com/banodoco/otto/issues/44) and [#32](https://github.com/banodoco/otto/issues/32) (newcomer friction);
  - [#38](https://github.com/banodoco/otto/issues/38) (adopting an existing repository).

## Sequence and readiness

1. **WM-1** sets the skeleton and snapshot contract with the owners of declared workspace shapes.
2. **RS1** reviews it.
3. **WM-2 to WM-7** build.
4. **R** reviews, then a release.
5. **WM-8** runs the proof.

WM-1 can start now, read-only. Details are in [tasks.md](tasks.md). Recording this plan does not authorize implementation.

## Interfaces and handoff

**Consumes:**
- declared workspace shapes;
- organisation templates;
- agent hosts and boards;
- each workspace's Git history.

**Produces:**
- the snapshot schema and generator;
- activity from history;
- the management workspace and its template;
- day page, calendar, waiting-on-owner and health pages;
- cross-workspace references;
- upgrade-all;
- newcomer documentation;
- an Otto release.

## Completion

- The owner's management workspace lists every workspace.
- Its day page for any date shows done, due, scheduled, active and blocked items across them, each linked to its record and commit.
- What waits on the owner is on one page.
- A reference into another workspace resolves or fails at its line.
- One command upgrades all listed workspaces, one pull request each.
- A newcomer agent succeeds from the public documentation alone.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| bridges-gap | gap:no-view-across-workspaces | primary |
| bridges-gap | gap:pin-bump-misses-copies | supporting |
| bridges-gap | gap:operational-state-reflects-reality | supporting |
