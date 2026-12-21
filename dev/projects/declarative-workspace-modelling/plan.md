# Declarative workspace modelling

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-project-declarative-workspace-modelling; sources: release, lane and project records. Do not edit. -->
[Strategy](../../strategy.md) · No lane declared
<!-- block:delivery-links:end -->

**Project:** Declarative workspace modelling

**Goal:** Make it easier for a workspace to describe its own legitimate record shapes, relationships and views without writing common framework code, while preserving the clarity and guarantees of existing Otto workspaces.

**Status:** cancelled

**Superseded (5 December 2026):** replaced by [Declared workspace shapes](../declared-workspace-shapes/plan.md), which carries this project's whole scope, its issues (#39, #40, #42, #45, #105, #107) and its required adoption in Astrid Marketing and astrid-dev. No task here started. This record is kept for its history and links.

**Owner:** POM; manager not yet assigned

**Estimate:** TBD after inventory and alternative design.

**Waiting on:** Owner run start; coordinate with accepted foundation/template work, milestones and declared transitions where they share record identities or projections.

## Outcome and scope

Astrid Marketing required local Python for ordinary relationships, field and table rules, project shapes and generated inventories. Explore what can be expressed using existing Otto primitives, what needs a modest generic extension, and what should remain workspace-specific policy.

The likely direction is declarative workspace modelling around Otto's existing records, typed graph, templates, checks and views. The project does not commit to a particular schema, query language, child-row representation, manifest shape or new record kind. Prefer existing capabilities or a simpler authored shape when they solve the actual problem; keep genuinely local business rules local. Do not add a general-purpose framework just to eliminate a few lines of code.

**Real adoption is part of this project's scope.** Implement the agreed generic changes in Otto, then adopt them in [Astrid Marketing](https://github.com/banodoco/astrid-marketing) and migrate the applicable existing structures in [Astrid-dev](https://github.com/banodoco/astrid-dev). Marketing should use the supported model for its witnessed creative productions, relationships, publication records and inventories, removing redundant adapter code where justified. Astrid-dev should use the same common capabilities where they replace unnecessary engineering-specific assumptions or local duplication. The exact representation, migration boundary and local policy retained in each consumer are deliberately open until investigation. Neither consumer is a disposable fixture.

## Existing work and decision

Owner requested a queued project on 4 December 2026 and asked that the concrete friction and code be recorded without over-determining the solution.

- [#39: Project templates for non-code work](https://github.com/banodoco/otto/issues/39) — Marketing's pieces use different files and became a separate record kind.
- [#40: Relations from header lines and generated views](https://github.com/banodoco/otto/issues/40) — natural Markdown metadata requires an adapter despite Otto's existing graph support.
- [#45: Declare field and table rules](https://github.com/banodoco/otto/issues/45) — basic validations and shape rules were implemented in local Python.
- [#105: Creative Journey posts and incomplete active-work view](https://github.com/banodoco/otto/issues/105) — one project needs separately identifiable publications; the existing Now view excludes the four active piece records.
- [#107: Relationships independent of pipelines](https://github.com/banodoco/otto/issues/107) — higher-level question arising from #42; investigate whether current modelling or conformance is the actual constraint.
- [#42: Loop projects cannot name channels](https://github.com/banodoco/otto/issues/42) — related constraint to investigate; determine whether it belongs here or can be solved with the existing graph/pipeline modelling.

[Adapter audit](adapter-audit.md) records which parts Otto already supports, which do not have a general declaration today, and the Marketing evidence. These issues are the input to investigation, not a fixed feature list or a requirement to accept their original proposed fixes.

## Sequence and readiness

Inventory and reproduce the concrete issues against the current accepted Otto and Marketing snapshots. Compare existing-capability-only and minimally extended approaches, including how much local code can actually disappear. Agree an outcome and acceptance controls before splitting implementation into bounded cards. Verify compatibility and qualify the common changes through Otto's existing release process. Rehearse adoption in both populated consumer repositories, then land the reviewed changes in both main branches under their separately authorized release/pin/migration process. Coordinate with guided organisation design, foundation, existing release/lane delivery, milestones and declared transitions to avoid duplicate migrations and overlapping implementations; account for ongoing releases, task ownership, exact source custody and active runs before changing shared state.

## Interfaces and handoff

Reuse Otto's record resolver, relationship and pipeline machinery, checks, template and generated-view infrastructure. Coordinate overlap with [foundation](../complete-workspace-foundation/plan.md), [milestones and calendar](../milestones-calendar/plan.md) and [declared transitions](../declared-transitions/plan.md); do not implement competing primitives. Marketing is a real consumer, not a special case to hard-code in core. No implementation, release or change to the current workspace-delivery lane is implied by this record.

## Completion

The project demonstrates a materially simpler, understandable way to model the witnessed Marketing cases, with existing record identities, working views, publication state and exact-approval boundaries preserved. Valid and invalid records are distinguishable; ordinary and Creative Journey projects retain their intended behaviour. Existing Otto consumers are not broken. Record which custom code was removed, what remains local and why, with exact before/after evidence and real consumer validation. The precise solution and migration boundary are chosen after the audit, not by this draft.

- Astrid Marketing has adopted the released capabilities on main, with the real witnessed project, publication and relationship cases preserved and checked. Redundant common adapter code is retired only where equivalent behaviour is proven.
- Astrid-dev has migrated applicable existing records, templates, relationships, checks or views to the released common capabilities on main. The scope follows the actual inventory; preserve stable project/task identities, accepted scope, decisions, progress, release/lane membership, historical evidence, active custody and established workflows. Do not rewrite unrelated history or replace local product rules with generic policy.
- Both consumers have exact before/after pin and source identities, migration receipts, checks and behavioural parity evidence, with explicit justified residual local code/policy and any inapplicable surfaces. A compatible fixture, migration proposal or unmerged PR does not satisfy consumer adoption.
