# Tasks — Declared workspace shapes

[Plan](plan.md) · [Inputs](inputs.md)

Draft cards. Before dispatch, pin exact inputs, reserve paths and agree proof and authority. DS-1 sets the final card boundaries and estimates.

**Task ids:** DS-1 to DS-12, RS1 and R.

**Critical path:** DS-1 → RS1 → DS-2 → DS-3 → DS-5 → DS-8 → R → DS-9. DS-10 and DS-11 follow R and astrid-dev's AD-4.

**Test inventory:** Existing tests for Otto's records, relationships, conformance, templates, effects, views and checks. Marketing's `tests/test_creative_journey_posts.py`. astrid-dev's release-status, issue-graph, gap and project-delivery tests named in the [second sense check](../../proposals/record-model/evidence/sense-check-2.md).

| Task / outcome | Route | Depends on | Scope | Focused proof | Progress |
| --- | --- | --- | --- | --- | --- |
| DS-1 Working prototype and contract: bindings, located tables, row and issue references, list, backlinks and calendar, running all of Marketing and one astrid-dev slice | X | — | The prototype on `task/declared-workspace-shapes/DS-1`, kept and not merged; the contract at `evidence/ds-1.md`, which merges; disposable consumer copies; no consumer or Otto `main` writes. Slice: plan headers and gap links through `[[record_kinds]]`, Plan 107 tasks, HP-1 references, the frozen issue ledger. Map each AD-1 keep-as-local script to declared, named local function or domain logic. Try the existing heading locator on aspiration headings before proposing section records | Marketing's check and every generated view match the pinned baseline with the script disabled, apart from listed tightenings. The slice reproduces its edges and rows. Second-sense-check findings 1–9 each have a fixture and result. Line counts measured | [ ] |
| RS1 Review the prototype contract, one round | S | DS-1 | Read-only | Independent verdict and recorded dispositions | [ ] |
| DS-2 Field bindings for both config forms; the external issue kind | X | RS1 | `otto/config.py`, `otto/records.py`, `otto/relationships.py`, `docs/contract.md` | Exact occurrences: indented, duplicated and empty values diagnosed. Declared states drive Now. Dates with times and zones, the unset word, ranges, and refusal of impossible dates. Adapter-owned kinds bound without a second identity. Issue references resolve by number | [ ] |
| DS-3 Located table reader and row addresses, shared by reads and row effects | X | DS-2 | New `otto/tables.py`; `otto/effects.py`; `otto/templates.py` reuse | Same selector for read and write. Ambiguous table or key refused with both locations. An archive-section write cannot change the live section. Leading-token and explicit keys | [ ] |
| DS-4 Declared checks: types, states, keys, state-gated relation emission, grandfathering by base or inventory | X | DS-3 | `otto/checks.py` | Planted Marketing and astrid-dev cases refused at their lines. Unchanged legacy files pass. Draft ledger rows emit no frozen edges | [ ] |
| DS-5 Projections: list, grouped backlinks, calendar, opt-in Now over lifecycle kinds | X | DS-3 | `otto/views.py` | Byte-identical to Marketing's README, series, channel and campaign blocks and calendar. Default Now unchanged | [ ] |
| DS-6 Named local functions and the public API | S | DS-2 | Public functions and docs; declaration hooks for local checks, columns and views | Marketing's remaining policy runs as a named function with no private imports | [ ] |
| DS-7 Milestones: declared milestone tables, readiness with an explicit as-of date, guidance and template | X | DS-3, DS-5 | Carried from milestones and calendar MC-2 to MC-5 | Ready, waiting, blocked and cancelled, due and overdue, cycles and unknown references, all on a frozen clock. Deterministic calendar | [ ] |
| DS-8 Integrated installed proof and release handoff | X | DS-4, DS-5, DS-6, DS-7 | Clean wheel; root and nested workspaces; populated upgrade; Otto dev unchanged by default | Installed candidate passes. Existing workspaces see no change until they declare | [ ] |
| R Final review, one round, then the owner's release after M2 | S | DS-8 | Read-only, then the release decision | Verdict, exact package identity, release receipt | [ ] |
| DS-9 Astrid Marketing adopts in one PR | X | R | Pin, declarations, post IDs, milestones for the Tires campaign, issue types for ideas and critiques, the outreach loop naming its channels through a relation outside the pipeline (#42), deletion of `scripts/workspace.py` apart from named policy | Parity in disposable copies; tested revert; owner merges; receipt with remaining local code and reasons | [ ] |
| DS-10 astrid-dev layer 1: plan and gap headers, release and lane tables, the issue ledger | X | R | In astrid-dev's own release, shadow then switch; shape readers only. Release freeze and cut become date fields; the version "Target milestone" header is renamed so it does not clash with dated milestones | 131 frozen memberships unchanged; catalog and status snapshot byte-identical; tested revert | [ ] |
| DS-11 astrid-dev layer 2: task tables of live plans and cross-plan task references | X | DS-10 | Live plans; history grandfathered | Key and collision preview first; HP-1 references resolve; integrity check behaviour preserved | [ ] |
| DS-12 Otto dev and the `otto new` starter declare their shapes | S | R | `dev/otto.toml`, the starter | `otto check` and views unchanged; fresh starter passes | [ ] |
