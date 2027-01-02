# Workspace relationships and organisational hierarchy

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-project-workspace-relationships; sources: release, lane and project records. Do not edit. -->
[Strategy](../../strategy.md) · No lane declared
<!-- block:delivery-links:end -->

**Project:** Workspace relationships and organisational hierarchy

**Goal:** Let a team find its parent and children, see what each has agreed to share and reach the right decision maker through Hub.

**Status:** queued

**Owner:** Unassigned

**Estimate:** 15–24 engineering days across Otto and Hub, subject to the design review and the pilot. Excludes waiting for access and adoption windows.

**Waiting on:** The [Otto Lead](https://github.com/banodoco/otto/issues/174) to commission Opus 5.6 with parallel DeepSeek prior-art research, reconcile the critique and place the project in the queue. No lane or run has been assigned.

## Outcome and scope

Imagine a studio that runs engineering and marketing. One release is due on Friday and a campaign depends on it. From Hub I can open the studio, see the release once, follow it to engineering and find the Lead who can move it. Marketing can see the agreed milestone. A separate observer can follow the same work without becoming its parent. If the studio changes hands, the old parent loses its view according to the sharing agreement, and the original project and its history stay put.

### Proposed rules

1. A workspace can stand alone, belong to one parent and have children of its own.
2. The two sides confirm membership, and each source chooses what each audience can read.
3. Only confirmed membership contributes to a total, with each source item counted once.
4. The destination's current assignments and permissions decide every request, including requests from a parent.

The [review brief](inputs.md#prior-art-brief-for-opus-56) asks which rules can be removed. In particular, test whether one structural relation, `part-of`, is enough.

| Question | Proposed source of the answer |
| --- | --- |
| Who belongs to whom? | One accepted relationship with evidence from both sides. Derive children and ancestors from it. |
| Who oversees or hears about the work? | The source's permitted audiences and the existing reporting assignments. A monitor can cover several independent organisations. |
| What goal does the work serve? What depends on it? | Source-owned references to an outcome. A private planner can link to a shared result without revealing the planner's identity or goals to the team. |
| Who can act? | Existing communication lines, custody and target-side permissions. A parent can request a change. Spending, appointment, publication and override each require their own authority. |

Hub maintains the portfolio. It can also be a parent where both parties agree. Registration alone leaves the team independent. Keep the owner's personal workspace independent by default. Test that choice against a personal workspace acting as root and against a Hub-only tree in the [design review](inputs.md#planning-evidence).

## Existing work and decision

[Workspace management](../workspace-management/plan.md) can publish a useful day across a flat list. This project has a separate test of success. Move one team between organisations and see exactly which totals, readers and routes change. The first useful version can answer the membership question before the calendar or Chat is ready.

Reuse the [Hub records](../../../templates/hub/declarations.toml), [typed relations](../../../otto/relationships.py) and [repository registry](../../../otto/repos.py). Start with an opt-in declaration and portable evidence. Promote only a missing, reusable check or view into Otto. Preserve existing workspace pins and the eight-field Hub template. Keep the live organisation, route bindings and private evidence in the adopting workspace.

## Sequence and readiness

| Deliverable | Effort | Earliest useful result |
| --- | --- | --- |
| Membership and discovery, WH-1 to WH-3 | 5–8 days | A child can find its confirmed parent and Hub can show a three-level tree or explain a broken link. |
| Portfolio views, routing and delegation, WH-4 to WH-6 | 7–11 days | Compare the permitted summary, board choices and decisions against today's behaviour without sending anything. These three tasks can proceed in parallel. |
| Private rehearsal and adoption, WH-7 to WH-8 | 3–5 days | Verify an actual move, a revoked audience and a rollback before replacing the hand-maintained lists. |

The [task table](tasks.md) separates fixture work from integration. Keep time work moving independently. It owns snapshot compatibility, calendar generation and refresh. This project consumes its output and adds the membership context. [Hub Chat](../otto-hub-chat/plan.md) owns the interface. [Standing permissions](../standing-permissions/plan.md) owns the permission check.

## Interfaces and handoff

For each reader, resolve the permitted workspace keys and their current repository, root and revision. Keep a source's local identifier stable across a move. Show dates, outstanding decisions, health, goals or cost only when the corresponding source supplies an authorised, compatible observation. Preserve the source link and observation time. Suppress private names, paths, counts and inferred parent links for other audiences.

Compare the derived Chairman board list with the [existing pass](../../../guidance/workstreams/chairman-meta-checkin.md#portfolio-boards-and-repositories). Preserve order, purpose, simultaneous release boards, read-only repositories and the separate owner inbox. Retire a copied list only after accounting for every difference. A failed switch restores the previous reader while continuing to honour current access restrictions.

## Completion

A fresh reader can trace the Friday release through three levels to its owning row, distinguish an empty workspace from a missing feed and identify who may decide. Moving a team changes one branch of the tree and preserves the source history. Removing permission immediately hides the protected output on the next read. A cycle, disputed move or stale binding cannot cause a second count, a send or an expanded grant.

Show this first with reproducible examples and then in an authorised Hub rehearsal. Keep any unverified personal integration explicitly deferred. Record exact versions, redacted comparisons, outstanding differences and the rollback result. A fixture pass alone cannot close adoption.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| bridges-gap | gap:no-view-across-workspaces | primary |
| bridges-gap | gap:operational-state-reflects-reality | supporting |
