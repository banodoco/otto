# Inputs — Organisation templates

[Plan](plan.md) · [Tasks](tasks.md)

## Planning evidence

**Scope decision:** Requested on 5 December 2026 in a planning session.
- **The owner asked for:**
  - Otto shipping empty, with chosen templates;
  - templates as a first-class way to define every kind of record and connect it with its workstream;
  - an end state that scales to about ten workspaces and other people's.
- **On 5 December 2026 the software development template's content was split out** into its [own project](../software-development-template/plan.md), so this one is the mechanism plus the marketing template.

**Prior art:**
- The [Otto-only organisation design](../../proposals/otto-only-organisation/design.md).
- Otto's template loader (`otto/templates.py`, whose manifest already names and checks a workstream).
- Foundation's inherited guidance.
- In astrid-dev: the speed, sweep and qualification templates and their loose gap and release templates.
- In Astrid Marketing: the piece, Creative Journey and loop templates, which have no manifests.

**Findings from 5 December 2026 exploration:**
- Templates are first-class only for project packs.
- `otto new` copies the project template into a folder Otto never reads.
- Workstreams are recognised by folder name.
- Three sense-check workstreams are unlinked.
- A role's workstream list is written three different ways.

**Approach:** one manifest model for every kind; inheritance like Foundation's guidance; reverse links generated rather than authored.

**Challenge:** Codex Astra's map and sense check of the design (`../../proposals/otto-only-organisation/evidence/`).

**Proof and limits:** the marketing rehearsal and upgrade; Astrid Marketing's adoption.

**Review rounds:** RS1 and R, one round each (owner, 5 December 2026, in the planning session: "I agree with your recommendations on those open issues").

**Run start:** The owner opened the [templates lane](../../releases/organisations/briefs/templates.md) of the [organisations release](../../releases/organisations.md) on 11 December 2026 for contract work. `templates-orchestrator` coordinates on [#133](https://github.com/banodoco/otto/issues/133) and gives each task its own `GO`. `templates-dispatcher` runs this project on [#134](https://github.com/banodoco/otto/issues/134) from `project/organisation-templates`. The Lead coordinates on [#174](https://github.com/banodoco/otto/issues/174). The first assignment is TM-1. Worker custody starts with its actual reservation.

## Owner decisions

- [x] **O3 — Base and templates:** Otto ships empty; organisation templates are chosen at `otto new`. Decided 5 December 2026.
- [x] **D1 — What the empty base keeps:** identity, pin, entry point, stand-up guidance and the vision structure (vision, pillars, goals, gaps). Roles, workstreams and release process come from the chosen template. Decided 5 December 2026; TM-1 settles the detail.

## Source identities

**Planning snapshot, not migration bases:**
- Otto `main` `84fa9828fe0eaa00b9e6d4792fffac311449f3ac`;
- astrid-dev `01f781b`;
- Astrid Marketing `d81275f`.

Before dispatch, pin the exact current sources and check dependencies and permitted edits against the code. Record the inputs used in the contract. The dispatcher uses Codex Astra for S and X tasks and the declared reviewers, and Meta Muse Ember only for N tasks. Only RS1 and R have review rounds. The lane brief governs reservations, recovery and owner decisions.

## References

- [Design](../../proposals/otto-only-organisation/design.md).
- [Software development template](../software-development-template/plan.md), [workspace management](../workspace-management/plan.md), [agent hosts and boards](../agent-hosts-and-boards/plan.md).
- [Declared workspace shapes](../declared-workspace-shapes/plan.md).
