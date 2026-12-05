# Inputs — Workspace management

[Plan](plan.md) · [Tasks](tasks.md)

## Planning evidence

**Scope decision:** Requested on 5 December 2026 in a planning session. The owner expects about ten workspaces that each do their detail differently, wants a shared structure of tasks, dates and states to see everything happening on a day, and wants the list of workspaces in its own management workspace. Otto is already public. This project was first drafted as "many workspaces" the same day and reshaped around that request.

**Prior art:**
- The [Otto-only organisation design](../../proposals/otto-only-organisation/design.md).
- Declared workspace shapes' states, dates, calendar and milestones.
- Otto's Now view.
- [#111](https://github.com/banodoco/otto/issues/111).
- Marketing's calendar.
- astrid-dev's release status snapshot.

**Approach:** a small shared skeleton declared in every workspace; activity read from Git history; workspaces publish snapshots; a management workspace reads them.

**Challenge:** Codex Astra's sense check (`../../proposals/otto-only-organisation/evidence/`).

**Proof and limits:** the owner's real day across three workspaces; a newcomer rehearsal. No claim about other people's hosting.

**Review rounds:** RS1 and R, one round each (owner, 5 December 2026, in the planning session: "I agree with your recommendations on those open issues").

**Run start:** Prepared — [templates lane](../../releases/organisations/briefs/templates.md) of the [organisations release](../../releases/organisations.md); waiting for the owner's go on that brief. The brief says when each card starts.

## Owner decisions

- [x] **Where the list of workspaces lives:** in its own management workspace. Decided 5 December 2026.
- [x] **D1 — Where activity comes from:** Git history, recording each date's source so a late entry stays intelligible. Decided (owner, 5 December 2026, in the planning session: "I agree with your recommendations on those open issues").

## Source identities

**Planning snapshot, not migration bases:**
- Otto `main` `84fa9828fe0eaa00b9e6d4792fffac311449f3ac`;
- astrid-dev `01f781b`;
- Astrid Marketing `d81275f`.

Recheck at dispatch.

## References

- [Declared workspace shapes](../declared-workspace-shapes/plan.md), [organisation templates](../organisation-templates/plan.md), [software development template](../software-development-template/plan.md), [agent hosts and boards](../agent-hosts-and-boards/plan.md).
