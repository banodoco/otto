# Guided organisation design

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-project-guided-organisation-design; sources: release, lane and project records. Do not edit. -->
[Strategy](../../strategy.md) · No lane declared
<!-- block:delivery-links:end -->

**Project:** Guided organisation design

**Goal:** Help a person discover and establish the smallest useful agentic organisation from examples of their real work, then make it usable for their first authorized production or project.

**Status:** queued

**Owner:** POM; manager not yet assigned

**Estimate:** TBD after investigation.

**Waiting on:** deferred, in no release (owner, 8 December 2026, [release order](../../releases/README.md#release-order)). It returns when there are more than about three workspaces.

**Scope narrowed, 5 December 2026:** Otto now ships an empty base and organisation templates are chosen ([organisation templates](../organisation-templates/plan.md)). This project's job becomes discovering the organisation from real work and then choosing and binding a template, or recording why none fits. Organisation templates writes only the minimal stand-up guidance its empty base needs; the discovery itself stays here.

## Outcome and scope

Improve the existing Otto stand-up experience so people do not need to understand Otto's implementation vocabulary or design their own organisational framework. The agent should help them reason from actual work, what repeats, where work overlaps, who takes responsibility and how the owner wants to collaborate. Keep the existing emphasis on starting useful work, minimal structure, recoverable records and explicit authority.

This is a direction, not a prescribed interview, organisational hierarchy, data model or sequence of questions. Investigate the observed cases first; retain what already works in Otto and choose the smallest improvement that addresses the friction. Generic guidance belongs in Otto; the actual studio structure remains Marketing's.

**Real adoption is part of this project's scope.** Implement the accepted improvements in Otto, adopt them in [Astrid Marketing](https://github.com/banodoco/astrid-marketing) and migrate the relevant existing guidance and operating conventions in [Astrid-dev](https://github.com/banodoco/astrid-dev). Both workspaces must actually use the accepted common capability, with unnecessary local duplication retired where the common version covers it. This is not a request to reorganise either organisation into the other's shape, recreate active assignments, or migrate unrelated surfaces. The exact changes in each consumer are to be established from its real needs and current accepted structure.

## Existing work and decision

The owner requested a project after the 4 December 2026 Astrid Marketing design conversation, and explicitly asked that we capture the concrete issues rather than prematurely commit to solutions.

- [#104: Stand-up — discover a minimal organisation through examples and delegation](https://github.com/banodoco/otto/issues/104). Our own experience moving from a four-layer proposal, to one Producer, to one strategic contact with Producers and Artists underneath.
- [#108: Compose responsibilities without a fixed hierarchy](https://github.com/banodoco/otto/issues/108) — test the underlying role and delegation abstraction separately from discovery guidance; existing Otto already supports local roles and solo agents.
- [#37: Help design groupings, not only defer them](https://github.com/banodoco/otto/issues/37). Earlier Marketing stand-up friction; inspect what the current guide already addresses.
- [#38: Adopt an existing non-Otto repository](https://github.com/banodoco/otto/issues/38) and [#41: Outbound accounts, posting rights and personal data](https://github.com/banodoco/otto/issues/41). Related cases and boundaries; coordinate existing foundation/adoption and authority work instead of reopening it here.

[Decision trace](decision-trace.md) records the concrete examples and source links. [Declarative workspace modelling](../declarative-workspace-modelling/plan.md) owns the separate question of how to express the resulting structures.

## Sequence and readiness

Investigate the cases and current installed guidance. Present the smallest viable alternatives and proof for an owner decision. Only then decompose and implement the chosen changes and rehearse the resulting guidance with fresh agents. Qualify the common changes through the existing Otto release process; rehearse each consumer's adoption on its actual populated state before landing the reviewed changes in both repositories. Coordinate with declarative workspace modelling and the existing foundation/release-lane adoption work so that shared changes are not performed twice. Preserve active work, authority, decisions and feedback history. Release, consumer pin and migration execution retain their separate authorization boundaries. The project is not assigned to a release and does not authorize implementation or agent launches.

## Interfaces and handoff

Reuse Otto's existing stand-up, operating contract, role/workstream discovery, starter, templates and behavioural proof mechanisms as applicable. Preserve local names, records and actual authority when improving an existing workspace. The current [foundation](../complete-workspace-foundation/plan.md) owns shared installation/adoption machinery; this project is about the discovery and guidance experience, not a new installer or org-chart engine.

## Completion

A fresh agent can help a person make a useful, defensible choice of minimal structure from concrete examples, including a simple solo case and the Marketing-style multi-production case. It can explain which parts are needed, which are not, and demonstrate a recoverable first authorized handoff. Existing work and decisions are preserved. Evidence shows that the guidance reduces the observed confusion without forcing the Marketing structure on other organisations. Define exact behavioural tests after the investigation.

- Astrid Marketing has adopted the released improvements on its main branch and proved a fresh-agent handoff through its existing Studio Lead, Producer and Artist structure.
- Astrid-dev has adopted the applicable improvements on its main branch and proved its established delegation and operating paths remain usable. Existing role names, releases, lanes, active projects, sessions, evidence and authority are preserved; overlapping foundation or delivery migration is reused rather than repeated.
- Both adoption receipts identify exact old/new pins and revisions, changed or retired local guidance, preserved state, actual proof and remaining local policy. A fixture, proposed migration, unmerged consumer PR or compatibility check alone is not completion. Any genuinely inapplicable surface is documented with evidence, not migrated for its own sake.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| bridges-gap | gap:new-organisation-needs-a-copy | primary |
