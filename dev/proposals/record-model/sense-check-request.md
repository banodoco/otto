# Sense-check request — Record model and plan sequencing

[Proposal](proposal.md)

**For:** a fresh high-judgment session that wrote none of this proposal. The owner asked for Codex Astra. It reads; it never edits, approves or executes. Procedure: astrid-dev's [sense check](https://github.com/banodoco/astrid-dev/blob/main/agent/shared/workstreams/sense-check.md).

**Kind and question:** a direction and release-sequencing check. Should Otto give its units of work (tasks, decisions, posts, milestones) a common identity, reader and status, so that the record model is stable? If so, is the proposed change to the plan right? The change is to merge three queued projects into one, and to make astrid-dev's AD-4 conditional on that contract, while workspace delivery otherwise continues unchanged. Is this the smallest sound route, or does existing machinery already suffice?

**Proposal:** `banodoco/otto` `dev/proposals/record-model/proposal.md`, on branch `claude/peaceful-galileo-p1rcvr` at the exact commit given in the launch message.

**Baseline it changes:**

- **Otto `main`** [`84fa9828`](https://github.com/banodoco/otto/commit/84fa9828fe0eaa00b9e6d4792fffac311449f3ac):
  - `dev/releases/workspace-delivery.md`, especially the Cut line and the ruling "tasks remain cards, not separate graph records";
  - `dev/vision.md`;
  - `guidance/principles.md`;
  - the project packs under `dev/projects/`: astrid-dev-adoption (AD-4), release-lane-delivery (RD-4, RD-7), declarative-workspace-modelling with its `adapter-audit.md`, milestones-calendar, declared-transitions, and guided-organisation-design;
  - the code: `otto/templates.py` (task contract), `otto/views.py` (Owner decisions, Now), `otto/effects.py` (`_row_effect`), `otto/relationships.py`, `otto/conformance.py`, `otto/pipelines.py`.
- **astrid-dev `main`** [`fc5ff479`](https://github.com/banodoco/astrid-dev/commit/fc5ff479869f35ffc2228fb8ac03fb4766a8aaa7): `otto.toml`, `plans/`, `releases/`, `scripts/otto_dev.py`.
- **Astrid Marketing** [`125af29a`](https://github.com/banodoco/astrid-marketing/tree/125af29ae75d335d768ecdf91366eb780da785fa): `scripts/workspace.py`, `otto.toml`, `pipelines/production.toml`, `agent/studio.md`.

**Evidence to read:**

- Otto issues #39, #40, #42, #45, #104, #105, #107, #108, #111 and #113.
- The 4 December design note posted on each of those issues; the one on #107 is [here](https://github.com/banodoco/otto/issues/107#issuecomment-7425796720). It recommends a keyed-row helper and an `ID` column convention, and keeping Otto small.
- Lane status on [#56](https://github.com/banodoco/otto/issues/56), and operating problems in [#103](https://github.com/banodoco/otto/issues/103).

**Ask specifically:**

1. **Necessity:** is the two-tier diagnosis (records modelled, rows not) real and load-bearing? Or does the 4 December recommendation already cover the witnessed cases? Count the row readers yourself and say whether the count changes the answer.
2. **Ownership:** should declarative workspace modelling, milestones and calendar, and declared transitions merge into one project? Or does a merge lose something each one protects? Does RD-4 or foundation already own part of this?
3. **Boundary:** small, middle or large (§5)? Name anything in the proposed end state that should not be in Otto, and anything missing that would still force local Python in Marketing or astrid-dev.
4. **Sequencing:** is making AD-4 conditional right? Or should AD-4 land on current shapes and use RD-7's rerun harness to migrate later? Weigh the cost to release closure against migrating astrid-dev's live tables twice. Check from AD-4's text and the AD-1 inventory whether AD-4 rewrites task tables at all.
5. **Generalisation:** test the §6 table against the real Marketing and astrid-dev sources. Name any case that breaks, for example a task that changes ID, a row referenced from another repository, or a post with several versions on one date.
6. **Principles:** are the eight in §4 consistent with `guidance/principles.md` and the vision? Is any of them redundant or new in substance?
7. **Missing cases:** compatibility for existing workspaces on v0.3.0, recovery when an ID is duplicated or edited, concurrency between two transitions on one table, and how status written by transitions interacts with board history.

**How to work:** the owner asks Astra to deploy Codex Luna subagents for the source reading, in parallel. A suggested split, which Astra may change:

- one subagent for Otto's code and row readers (questions 1 and 3);
- one for the queued project packs and the release master (questions 2 and 4);
- one for astrid-dev `main` (questions 4 and 5);
- one for Astrid Marketing (question 5).

Subagents are read-only too: no edits, branches, comments or board posts. Each returns findings with file-and-line evidence. Astra checks every load-bearing claim against the source itself, writes the single report and gives the verdict. A subagent's claim is evidence, not a finding, until Astra has verified it.

**Report:** ACCEPT or HOLD, with every finding numbered. For each finding give what is wrong (file and line, or commit), the impact, the smallest fix, and whether it blocks. Land it at `dev/proposals/record-model/evidence/sense-check.md`. If the session cannot push, return the report text for the requester to file verbatim.
