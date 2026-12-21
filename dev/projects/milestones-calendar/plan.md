# Milestones and unified calendar

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-project-milestones-calendar; sources: release, lane and project records. Do not edit. -->
[Strategy](../../strategy.md) · No lane declared
<!-- block:delivery-links:end -->

**Project:** Milestones and unified calendar

**Goal:** Any Otto workspace can track significant time-bound outcomes, typed delivery state and dependencies in its existing records and see them in a unified calendar; Astrid Marketing adopts the same mechanism without duplicating Posts or adding a local scheduler.

**Status:** cancelled

**Superseded (5 December 2026):** replaced by [Declared workspace shapes](../declared-workspace-shapes/plan.md). Milestones become a declared table there, and this project's readiness, vocabulary, calendar, guidance and Marketing adoption outcomes are carried as its DS-7 and DS-9. No task here started. This record is kept for its history and links; [board #100](https://github.com/banodoco/otto/issues/100) points to the new project.

**Owner:** POM; manager not yet assigned

**Estimate:** Provisional 5–8 engineering days for core plus 1–3 for consumer adoption, excluding package/review waits; refine at MC-1. Split every card exceeding three engineering days before dispatch.

**Waiting on:** MC-1 contract and independent critique; coordinate with the accepted workspace foundation and release/lane delivery interfaces before implementation. Separate owner run start, package release and consumer promotion decisions.

## Outcome and scope

Pipelines explain relationships; tasks describe work; milestones represent significant outcomes, dates and delivery gates. A calendar is a derived view, not a second source of truth. Provide an optional generic mechanism in Otto (available to new workspaces without copying code, configurable/disableable), with Astrid Marketing as the first real consumer and a release-shaped generic fixture as a second use.

- Common milestone identity scoped to its owning existing record, a human-readable outcome, a type, recorded state, optional target date, inherited or explicit owner, optional prerequisite references and completion evidence. Reuse Otto's canonical record resolver, location diagnostics, existing readers and check/view registry. Prefer an optional Markdown section on the owning record; exact grammar, supported owners, declaration/projection seam and IDs are frozen at MC-1.
- Small common vocabulary: start, delivery, review, approval, publication, deadline; narrowly configured extensions if proven necessary. Proposed recorded states: planned, active, complete, blocked, cancelled. Derive ready/waiting, due/overdue and approval visibility from inputs rather than maintaining a second state ledger. Define cancelled/blocked prerequisite behavior, evidence, cross-record references, terminal states and the distinction between a target and a hard deadline. Do not equate readiness with authority.
- Pure/read-only aggregation from authored records and explicitly configured projections of existing records. No duplicate state or calendar entries. Validate dates (ISO calendar dates or explicit unset), duplicate identity, unknown type/state/references, dependency cycles and evidence claims. Use explicit as-of date/timezone for relative queries; deterministic ordering and static generated views independent of wall clock.
- Generic calendar and delivery views, CLI filters for date window, owning record/group, owner, type and condition; undated and blocked outcomes remain discoverable. Reuse existing view generation and checks; avoid a second graph or query engine. Prefer a small shared read-only query interface, with Markdown and CLI sharing the normalized data. No UI or external calendar synchronization required.
- Inherited templates and guidance: milestones are optional and only for material delivery points; agents inspect upcoming/ready/blocked items, carry out only authorized work, and record actual evidence in the owning source. Existing tasks and their progress remain authoritative. New workspaces receive the generic capability without local copies.
- Astrid Marketing adoption is part of this project, not a separate implementation project: update the existing workspace, piece template and existing Tires in the Snow campaign/first video; adopt the released Otto by an exact pin; map Posts into the calendar once with the existing draft/approved/posted state and direction evidence authoritative; surface distinct channel approval gates without mirrored state. Preserve existing exact-item approval, channel and handle checks, source rights and publication authority. Existing campaign editorial roadmap is not a second milestone inventory; only agreed dates become authored milestones.

Out of scope: minute task dates, auto-scheduling, dispatch, a general state-machine or authority engine, integrations with third-party calendars, automatic posts, live provider calls, spend, changing the current workspace-delivery release or migrating astrid-dev in this project. A dated record, ready result or passing check is not authorization.

## Existing work and decision

Owner requested a unified, typed delivery calendar for key delivery points and publishing gates, accepted Otto as its general home and requested the Astrid Marketing adoption in this same project (4 December 2026). Marketing's current calendar only reads Posts tables; production and review dates are invisible. Otto already has stable records, relationships, checks, generated views and templates. Reuse them rather than create a separate framework. See [inputs](inputs.md) and [board](https://github.com/banodoco/otto/issues/100).

## Sequence and readiness

MC-1 inventories the current accepted foundation and Marketing contracts, establishes a minimal worked schema and obtains an independent simplification critique. RS1 reviews the agreed contract before load-bearing implementation. MC-2 reads/validates records, MC-3 evaluates dependencies and readiness, MC-4 supplies common calendar/queries/views, MC-5 supplies guidance and templates. MA-1 defines Marketing mapping after RS1, alongside independent core work; MC-6 proves the integrated installable candidate including a disposable Marketing-shaped projection fixture and generic release use. MA-2/MA-3/MA-4 run against the exact released pin on a Marketing candidate, preserving existing records and post state. R reviews integrated core proof before release; any consumer-discovered core defect returns to its owner and requires a newly qualified package. MA-4 verifies adoption before consumer promotion; owner approves package tag and consumer pin/landing separately. No Monday video dependency on this work.

## Interfaces and handoff

Consumes Otto's record resolver, readers, checks, views, templates, inherited guidance and change-aware check selection as accepted at dispatch. Marketing consumes the common mechanism and keeps only local post/campaign policy and any unavoidable local mapping. See the [existing Marketing project](https://github.com/banodoco/astrid-marketing/blob/main/projects/tires-01-world-build/README.md), [campaign](https://github.com/banodoco/astrid-marketing/blob/main/campaigns/the-sound-of-the-tires-in-the-snow.md) and [calendar](https://github.com/banodoco/astrid-marketing/blob/main/views/calendar.md). The adopter records old/new pin, exact changed paths, actual checks, preservation and rollback. No local framework fork.

## Completion

1. A clean installed Otto works in root and nested workspaces with and without milestones; upgrade preserves existing authored task/project data and historical evidence.
2. Multiple owning records aggregate into one deterministic calendar. Duplicate IDs, unknown refs, invalid dates/types/states, cycles and unsupported completion claims are refused with source locations.
3. Ready/waiting/blocked/cancelled and due/overdue behavior is tested with an explicit clock, including undated milestones and cross-project dependencies; repeated generation is byte-identical.
4. Existing Posts appear once per planned row, with exact channel, date and authoritative draft/approved/posted state, and distinguish approval waiting from completed delivery. No approval or permission is inferred from dates, evidence links or generic completion. A changed/withdrawn approval cannot appear as a cleared gate when local policy says otherwise.
5. The existing Marketing campaign and first video adopt the shared shape, the project template and agent guidance point to the common facility, all existing publication records/dates/approvals survive, and the calendar and focused validation pass on the actual pinned consumer. Monday's video can proceed independently.
6. Independent review, exact package/source identity and consumer PR proof are recorded; no live send or scheduler claim.
