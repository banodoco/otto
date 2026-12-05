# Design — declared record shapes

[Dispositions of the first sense check](dispositions.md) · [Sense-check request](sense-check-request-2.md)

**Status:** proposal for a second sense check. It changes no scope, project, task or release. The owner, POM, decides. Written 5 December 2026 against Otto `main` `84fa9828`, astrid-dev `fc5ff479` and Astrid Marketing `125af29a` and `d81275f`.

**Proposed owner:** the queued [declarative workspace modelling](../../projects/declarative-workspace-modelling/plan.md) project, which already requires released adoption in both consumers. Milestones and declared transitions reference its contract rather than writing their own readers.

## 1. Goal

Otto offers a first-class, declared way to describe the common shape of a workspace's records:

- the fields a record states;
- which fields link to other records;
- the keyed tables inside a record;
- the generated lists people read.

A workspace then writes no Python for those behaviours. Astrid Marketing and astrid-dev adopt it natively on their main branches, with behaviour preserved and proven. Procedures, consent, authority and product rules stay where they are today.

This is the vision's "declared, not coded" applied to shape, and its progress test: real workspaces need no local Python for what Otto claims to cover. Otto must state that it covers these behaviours, and that is the owner's decision (see [dispositions](dispositions.md), finding 8).

## 2. Evidence

**Otto already does half of this.**
- It reads bold header lines into `Record.fields` with source locations (`otto/records.py` `_header_fields`).
- It reads `## Relationships` tables into typed edges.
- It reads leading-token task IDs (`read_task_rows`).
- It writes keyed rows (`otto/effects.py` `_row_effect`).

What it lacks is a way to declare what a field or column *means*.

**Astrid Marketing.** [`scripts/workspace.py`](https://github.com/banodoco/astrid-marketing/blob/d81275ff9def01aa452aaada0af783d49b2ea294/scripts/workspace.py) has 369 lines:

| Job | Lines (approx.) | Covered by this design? |
| --- | --- | --- |
| Header lines to links | ~55 | Yes |
| Posts table reader | ~35 | Yes |
| Post rules (channel, date, status, approval, link) | ~25 | Mostly. Exact-version consent stays local. |
| Required fields and allowed values | ~15 | Yes |
| Piece-or-pack folder rule | ~5 | Yes, through project templates |
| Reverse lists on series, channel and campaign pages, and the README table | ~70 | Yes |
| Calendar | ~25 | Yes |
| Shared helpers | the rest | Removed with the jobs above |

It also imports three private Otto internals (`_live_lines`, `_block_regions`, `_records`), so any upgrade can break it.

**astrid-dev.** Shape reading is spread across:
- `scripts/records.py`: header regexes per field, release, lane and Run start parsing;
- `scripts/pack_shape.py`;
- the table and field checks in `scripts/checks.py`;
- the issue-record adapter in `scripts/otto_dev.py`, which turns release ledger rows into 131 issue records to obtain `listed-in` edges;
- the row readers in `release_status.py`, `release_carry.py` and `check_completion.py`;
- the generated catalog and status snapshot.

Its larger scripts are procedures, not shape: release gates, branch custody, run preparation, boards, skills and public export. Those are out of scope. Line counts are to be measured at DM-1.

## 3. The design: a closed list of field types

A kind may declare fields and tables. Anything undeclared behaves exactly as today.

```toml
[kinds.piece.fields]
Status   = { status = "lifecycle" }
Series   = { ref = "series", max = 1, relation = "in-series" }
Channels = { ref = "channel", many = true, relation = "on-channel" }

[kinds.piece.tables.Posts]                 # the "## Posts" section
key = { column = "ID" }                    # or { column = "Task / outcome", leading = true }
columns.Channel = { ref = "channel", within = "Channels" }
columns.Planned = { date = true, allow = ["TBD"] }
columns.Status  = { one_of = ["draft", "approved", "posted"] }
columns.Link    = { url = true }
states.Status   = { approved = ["Approved by"], posted = ["Approved by", "Link"] }

[kinds.channel.fields]
Owner = { one_of = ["Astrid", "POM"], required = true }
```

**Field and column types (the whole list):**
- `required`;
- `one_of` (optionally checking only the part before `;`, for values with commentary);
- `date` with `allow`;
- `url`;
- `ref`, with `many` or `max`, optional `relation` name and optional `(role)` suffix;
- `status` (a lifecycle value list with its active subset);
- `within` (the value must appear in another field of the same record);
- `states` (columns or fields required when a status field has a value).

**Tables:** a named `##` section plus an exact header, with columns typed as above.
- `key` is an explicit column or a leading token, unique per table or per record (declared).
- Optional columns are allowed. A table may also be declared only for the kinds or templates that carry it.

**References** resolve in any of three forms: a slug, a Markdown link to the record's file, or the target kind's existing ID policy ("Plan 66" → `66-…`). A row reference is qualified (`66-h3-composable-core:CC-13b`, or "Plan 66 CC-13b" through the ID policy) and resolves to record, table and key. External evidence stays a link.

**Derived behaviour.** Nothing else is declared.
- `ref` fields emit ordinary relationship rows, so the graph, cardinality and pipelines are unchanged.
- Every type produces located check errors.
- Typed values are what transitions validate against.

**Views (fixed set):**
- `list`: records of a kind with chosen columns, an order source, and optional row counts by state;
- `backlinks`: records and rows that reference this record;
- `calendar`: rows by a date column;
- Now: covers any kind with a `status` field. The default output stays unchanged until a workspace opts in.

**Project templates** may name their main file and required documents (#39), coordinated with Foundation's template owner. This lets a piece be a project with its own files.

**Out:**
- expressions;
- computed rules across records;
- a query language;
- mandatory IDs;
- graph identity for rows;
- consent semantics;
- concurrency guarantees, which stay with declared transitions.

Anything beyond the list stays a registered local check. **Rule for growth:** a new type needs a witnessed use in two workspaces; otherwise it stays local.

**History** is exempt. Records in terminal or frozen states are not re-validated against newly declared rules.

## 4. Implementation in Otto

Owned by declarative workspace modelling. These cards are a sketch; DM-1 sets the real ones.

| Card | What | Main code |
| --- | --- | --- |
| DM-1 | Inventory both consumers. Fix the type list. Write parity fixtures: all of Marketing, plus one astrid-dev slice. Measure line counts. | read-only |
| RS1 | Review of the contract, at most one round | — |
| S1 | Parse and validate declarations; document them in `docs/contract.md` | `otto/config.py` |
| S2 | Typed header fields; `ref` fields to relationship rows; reference resolution | `otto/records.py`, `otto/relationships.py` |
| S3 | Public keyed-table reader. This is the 4 December helper, extended with typed columns. `_row_effect`, milestones and transitions reuse it. | new `otto/tables.py`, `otto/effects.py` |
| S4 | Checks generated from types, states and keys, with file and line | `otto/checks.py` |
| S5 | `list`, `backlinks` and `calendar` views; opt-in status-aware Now | `otto/views.py` |
| S6 | Template main file and required documents, with Foundation | `otto/templates.py` |
| R | Integrated review; release as an Otto minor version **after** workspace-delivery's M2 | — |

## 5. Adoption in Astrid Marketing (first)

1. **Today, on its v0.3.0 pin, independently of this design:** add a post `ID` column. The first sense check showed this works with unchanged views.
2. **Shadow mode:** declare the shapes alongside `scripts/workspace.py` on the candidate pin. Require all of:
   - the same relationship set;
   - byte-identical generated README, series, channel and campaign blocks and calendar;
   - the same refusals on planted data: unknown channel, a channel not listed by the piece, `2026-02-31`, a blank or duplicate post ID, approved without an approver, posted without a link, and a missing required channel field.
3. **Delete** the script jobs that pass parity. What stays is a small registered check for exact-version consent, if it is not expressible as `states`. Make `piece` a project template only if its references, views and pipeline stage membership map cleanly in the same change.
4. The owner bumps the pin. Receipt: before/after pins, deleted lines, remaining local code and the reason for each.

## 6. Adoption in astrid-dev (after AD-4)

The work is mostly reader-only, so it does not conflict with AD-4's in-place transfer. Task IDs already exist as leading tokens, so no ID-column rewrite is needed.

Shadow mode per layer, matching existing checks and adding no new rules:

1. Plan header fields and `Vision gaps` links, with role.
2. Release and lane headers; the Lanes, Moved in/out and Branches tables; and the release issue ledger as a keyed table. That replaces the 131-record adapter, and `listed-in` edges must match exactly.
3. Task tables of live plans only. Preview keys and collisions across all 122 plans first. Terminal plans are exempt.
4. Cross-plan `Depends on` as row references, proven on HP-1. Add a generated "unblocked" list only after parity.

Delete each layer's Python only on parity: identical edges and errors on planted data, and byte-identical generated catalog and status snapshot.

What stays local:
- release gates and qualification;
- branch custody;
- Run start authority;
- boards;
- run preparation;
- the skill builder;
- public export;
- GPU proof.

Plan 117 commands move with declared transitions, which can now validate against typed tables.

## 7. Sequencing

- **Now:** nothing changes in the running workspace-delivery release. Marketing may add post IDs on its pin. DM-1 can start read-only once the owner records its run start.
- **After M2:** S1 to S6, then R, then an Otto release.
- **Then:** Marketing adopts, then astrid-dev layers 1 to 4 after AD-4.
- Milestones builds on S3 and S5. Declared transitions builds on S2 and S3. Guided organisation design can teach the declared shape at stand-up.

## 8. Completion

- Marketing has no local Python for links, fields, tables or views, with parity proven. Any residue is named with its reason.
- astrid-dev's shape readers for layers 1 to 4 are deleted with parity proven. Procedures are untouched.
- Otto's own dev workspace and the `otto new` starter declare their shapes the same way.
- The type list is no longer than §3, unless both consumers witnessed an addition.

## 9. Risks and open questions

- **Type-list creep.** astrid-dev alone needs:
  - link and ID-policy references;
  - leading-token keys with per-record scope;
  - values with commentary;
  - history exemption;
  - row counts in `list`.

  If its slice needs more than these, cut back.
- **Header-field links in Otto at all.** The first sense check's finding 8 and the 4 December note said keep them local. This design argues the opposite.
- **Implicit continuation in prose references**, as in "Plan 66 CC-13b, CC-14". Is CC-14 also Plan 66's?
- Whether a key is unique per table or per record should be the default.
- Estimates are not set: DM-1 measures them.
