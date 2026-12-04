# Guided organisation design

**Project:** Guided organisation design

**Goal:** Help a person discover and establish the smallest useful agentic organisation from examples of their real work, then make it usable for their first authorized production or project.

**Status:** queued

**Owner:** POM; manager not yet assigned

**Estimate:** TBD after investigation.

**Waiting on:** Owner run start; coordinate with the inherited workspace foundation and its accepted stand-up/adoption interfaces.

## Outcome and scope

Improve the existing Otto stand-up experience so people do not need to understand Otto's implementation vocabulary or design their own organisational framework. The agent should help them reason from actual work, what repeats, where work overlaps, who takes responsibility and how the owner wants to collaborate. Keep the existing emphasis on starting useful work, minimal structure, recoverable records and explicit authority.

This is a direction, not a prescribed interview, organisational hierarchy, data model or sequence of questions. Investigate the observed cases first; retain what already works in Otto and choose the smallest improvement that addresses the friction. Generic guidance belongs in Otto; the actual studio structure remains Marketing's.

## Existing work and decision

The owner requested a project after the 4 December 2026 Astrid Marketing design conversation, and explicitly asked that we capture the concrete issues rather than prematurely commit to solutions.

- [#104: Stand-up — discover a minimal organisation through examples and delegation](https://github.com/banodoco/otto/issues/104). Our own experience moving from a four-layer proposal, to one Producer, to one strategic contact with Producers and Artists underneath.
- [#108: Compose responsibilities without a fixed hierarchy](https://github.com/banodoco/otto/issues/108) — test the underlying role and delegation abstraction separately from discovery guidance; existing Otto already supports local roles and solo agents.
- [#37: Help design groupings, not only defer them](https://github.com/banodoco/otto/issues/37). Earlier Marketing stand-up friction; inspect what the current guide already addresses.
- [#38: Adopt an existing non-Otto repository](https://github.com/banodoco/otto/issues/38) and [#41: Outbound accounts, posting rights and personal data](https://github.com/banodoco/otto/issues/41). Related cases and boundaries; coordinate existing foundation/adoption and authority work instead of reopening it here.

[Decision trace](decision-trace.md) records the concrete examples and source links. [Declarative workspace modelling](../declarative-workspace-modelling/plan.md) owns the separate question of how to express the resulting structures.

## Sequence and readiness

Investigate the cases and current installed guidance. Present the smallest viable alternatives and proof for an owner decision. Only then decompose and implement the chosen changes and rehearse the resulting guidance with fresh agents. The project is not assigned to a release and does not authorize implementation or agent launches.

## Interfaces and handoff

Reuse Otto's existing stand-up, operating contract, role/workstream discovery, starter, templates and behavioural proof mechanisms as applicable. Preserve local names, records and actual authority when improving an existing workspace. The current [foundation](../complete-workspace-foundation/plan.md) owns shared installation/adoption machinery; this project is about the discovery and guidance experience, not a new installer or org-chart engine.

## Completion

A fresh agent can help a person make a useful, defensible choice of minimal structure from concrete examples, including a simple solo case and the Marketing-style multi-production case. It can explain which parts are needed, which are not, and demonstrate a recoverable first authorized handoff. Existing work and decisions are preserved. Evidence shows that the guidance reduces the observed confusion without forcing the Marketing structure on other organisations. Define exact behavioural tests after the investigation.
