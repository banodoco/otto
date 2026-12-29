# Declared workspace shapes

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-project-declared-workspace-shapes; sources: release, lane and project records. Do not edit. -->
[Strategy](../../strategy.md) · [Dispatch mechanism](../../releases/dispatch-mechanism.md) (active) → [Boards and hosts](../../releases/dispatch-mechanism/briefs/boards-and-hosts.md) (active)
<!-- block:delivery-links:end -->

**Project:** Declared workspace shapes

**Goal:** A workspace declares the shape of its records in `otto.toml`: fields, links, keyed tables, dates, issue references and the lists people read. Otto checks and generates everything that follows, so Astrid Marketing runs with no local Python for common shape and astrid-dev keeps only its genuine domain rules.

**Status:** active

**Owner:** `boards-hosts-manager`, the boards-and-hosts lane's dispatcher, under `boards-hosts-orchestrator`

**Estimate:** Provisional, to be measured at DS-1:
- about 2 weeks of engineering for the Otto capability and Marketing adoption;
- 1–1.5 weeks for astrid-dev adoption in its own window.

Package and review waits are excluded. Split any card over three days before dispatch.

**Waiting on:** the owner's launch of the [dispatch mechanism](../../releases/dispatch-mechanism.md) release, given on 10 December 2026. The lane's dispatcher starts every worker: DS-1 runs natively on route S via AWS Bedrock `aws/us.openai.gpt-6.3-astra`, N build cards run as Modal DeepSeek workers, and X/S cards and reviews run natively on EC2 via AWS Bedrock (`dev/model-routing.yaml`). Cross-project waits are on specific cards landing on main, listed in the [release's joins](../../releases/dispatch-mechanism.md#joins-between-lanes).

## Outcome and scope

Otto gains one small, declared layer over its existing records, graph, checks and views:

1. **Field bindings.**
   - A kind declares which header fields it has.
   - A field can be `required`, take `one_of` a few values, be a `date` or `url`, or be a `ref` that emits a named relation with a fixed or authored role.
   - **States per kind.** A kind declares its own state words and maps each to one of five shared categories: waiting, active, blocked, done, cancelled. This replaces Otto's unused fixed status list (`otto/lifecycle.py`), and the Now view reads it instead of hard-coding "active".
   - **Dates.** Each date field declares its role: due, starts, ends or happens. A `date` value is an ISO date, optionally with a time and zone (astrid-dev's freeze is "09:00 Europe/Berlin"). A kind may declare one word meaning unset ("TBD", "not set yet"). A `date-range` value covers Marketing's campaign dates and a release's freeze-to-cut window. Impossible dates such as 2026-02-31 are refused.
   - **Lifecycle and date-role ownership (RS1.5; DS-2 owns the declaration surface, DS-5 owns opt-in Now).** DS-2 solely owns the declared lifecycle-category and date-role surface: the category map (workspace word to waiting/active/blocked/done/cancelled), the date roles (due/starts/ends/happens, with a range providing starts and ends) and the declared unset word, parsed and validated with the field bindings in `otto/config.py`, exposed on the one bound batch from `otto/records.py`, and documented in `docs/contract.md`. Any new declared-vocabulary symbols in `otto/lifecycle.py` are DS-2's alone; the existing fixed-default symbols there (`Status`, `STATUSES`, `names`, `terminal`, `phrase`, `route_pattern`, `requiring`, `definitions`) stay unchanged as the default vocabulary and no other card edits that file. DS-2 proves the categories, the date roles and that the **default Now output is unchanged**; it does not edit `otto/views.py`. The opt-in Now that reads the categories is DS-5's alone (see Projections).
   - State categories, date roles and holders are the shared skeleton that [workspace management](../workspace-management/plan.md) reads from every workspace, whatever its template.
   - Bindings read exact authored occurrences, so an indented, duplicated or misspelt line is reported, not dropped.
   - **Occurrence, cardinality and empty policy (RS1.1; DS-3/DS-4a own the behaviour).** A `ref` declaration states whether its value is required or optional, and whether an empty value is permitted. A required row reference is a singleton: exactly one actual target value is required in the cell. Blank, em-dash (`—`, and the other spellings the DS-1 prototype mapped to an empty list) is not a value and never passes vacuously; it is refused at the row's line (see Located tables and Row addresses). An optional header list is different: a present header line with an empty list is a valid empty occurrence when the declaration permits empty, yields no edges and is not a refusal; an absent optional header likewise yields no edge. No general rule language is introduced for this: the declaration reuses the existing `required`/`ref` vocabulary, and DS-2/DS-3 name the exact keys within their reserved symbols.
   - Bindings work for compact `[kinds.*]` and for adapter-owned `[[record_kinds]]`, without a second identity.
   - **Authoritative occurrences for adapter-owned records (RS1.2; DS-2 owns the behaviour).** One canonical identity load produces one bound batch, and that batch — never the adapter's raw field map — is what graph, checks and views consume. For every name a kind opts in by declaration, the located authored occurrences in the record's header region are authoritative and the adapter's pre-existing value and location for that name are never a fallback: absent means absent, so a removed line stays removed and a misspelt line does not count as an occurrence. The header region ends where the existing header reader already ends it (the first level-2 heading after the record's title/owner line; a second located record in the same document, where the existing loader supports one, starts its own region), and DS-2 names that boundary rather than inventing a new region grammar. Three states stay distinct: a missing required occurrence is refused at the owner's line; a present line with explicit empty content is an occurrence, valid only where the declaration permits empty and otherwise refused at its own line; an absent optional name simply yields no value and no edge. A duplicate declared line is refused at the later line naming the first, and an over-indented declared line is diagnosed at its line, as today. A misspelt attempt at a declared name is diagnosed at its authored line and counts for nothing; if it leaves a required name missing, that missing-required refusal is at the owner. Fields no declaration opts in — including genuinely computed adapter values — survive unchanged with their provenance; a computed value for an opted-in name enters only through a named local function (DS-6), never masquerading as an authored occurrence with an authored location. The same semantics apply identically to the compact and expanded forms in the same bound batch.
   - A relation a binding emits is independent of any pipeline. A pipeline constrains only the relations it names, so a record outside the pipeline's stages (for example a Marketing outreach loop) names a channel through its own relation, with no relaxation of conformance ([#107](https://github.com/banodoco/otto/issues/107), [#42](https://github.com/banodoco/otto/issues/42)).
2. **Located tables.**
   - A kind declares a table by its document (for example the sibling `tasks.md`), its exact header and its selection scope.
   - Keys are optional: an explicit column, or the leading token of a cell, as today's task reader does.
   - A table may declare a holder column, so who holds a task is written one way.
   - Reads and row effects use the same selector, so a write can never land in the wrong section.
   - **Layout policy: exclusive section versus intentional omission (RS1.1; DS-3/DS-4a own the behaviour).** A section scope declares one of two policies, and the selector never silently drops a well-formed physical table either way: it always returns the matched header locations and the omitted table locations. Under an **exclusive** policy (Marketing Posts), a well-formed table in the section whose header is not the declared exact header is a located refusal, and its rows are reported, not consumed without a diagnostic; the layout in force (ordinary or Made with Astrid) is the one chosen by the witnessed series field, not guessed from whatever table happens to match. Under `match = one`, a second physical table repeating the exact declared header is likewise refused with both header locations; combining matching tables is permitted only where `match = all` is declared. Under an **intentional-omission** policy (astrid-dev Tasks, which really contains unrelated Unit tables), tables outside the declared header are omitted by declaration: their locations are returned as omitted, their continuation rows belong to the omitted table and are not selected rows or orphans of the selected table, and context resets at headings. Omission is therefore a declared choice with provenance, never the default fate of an unexamined table.
3. **Row addresses.**
   - Owner record, table and key, written `tires-01:post-3` or "Plan 66 CC-13b" through the target kind's existing ID policy.
   - A typed column can reference a row in another record. References are checked to exist.
   - A required typed row reference (for example a post's Channel) must hold exactly one actual target: a blank or em-dash cell is refused at the row's line by the declared check, matching the old Marketing guard, and the row emits no relation and reaches no projection (calendar, channel lists and backlinks exclude rows without an actual channel rather than inventing one). This is distinct from an optional header list, where a valid empty list is permitted and simply emits nothing.
   - Readiness is not decided here: that stays with milestones (DS-7) and with astrid-dev.
4. **Issue references.**
   - `issue` is available as a built-in external kind, identified by GitHub number (`#123`, or `owner/repo#123`), with no file and no live fetch (owner decision D3).
   - Records and table rows can reference issues and declare relations to them. A release can list the issues it fixed, and a campaign can list the critiques and ideas raised about it.
   - A table can emit its relations only while its owning record is in a declared state. This preserves astrid-dev's frozen issue ledger.
   - **External issue endpoint and validated row emission (RS1.3; DS-2 owns endpoint binding and DS-4a owns validated emission).** An issue reference is qualified by the workspace's configured default repository: the unqualified spelling `#123` and the qualified spelling `owner/repo#123` for that default repository are one canonical issue identity (kind `issue` with the qualified repository and number), while the same number in another repository is a distinct issue. A Markdown issue URL must agree with its label and repository. The endpoint has no owned file, anchor document or effect target: no file or row effect may resolve to it, and no referring source becomes its document. Provenance is the referring occurrence itself, carried on the emitted edge as its source record or row and source line through the existing graph (full typed identity, role and direction). A reference declaration without a named relation is validation-only: it is checked at its own line and emits no edge and materializes no membership. Where a relation is declared, row emission runs in the one direction the declaration names (source role, target role and relation), never inferred from column position: both directions are supported where the relation schema permits them, namely owner-to-issue (a campaign row naming the critiques and ideas raised about it) and issue-to-owner (astrid-dev's frozen ledger, issue to release). Emission is validated emission: the same validation the check runs decides whether a row may emit, so invalid rows and rows gated off by the owning record's declared state (for example Pulled or otherwise excluded ledger rows) emit nothing and materialize no membership. The external record is deduplicated by canonical identity, not its memberships: repeated located memberships each keep their own edge and source. Existence is never fetched live (D3): a workspace may supply a closed offline inventory, in which mode an unknown issue is refused at the referring line, or run in the open syntactic mode, which proves syntax and identity only and makes no existence claim; a consumer with no inventory is in open mode and no inventory completeness is invented for it. The existing astrid-dev `issue` identities and frozen graph provenance, including all 131 frozen memberships, are preserved unchanged. DS-2 and DS-4a name the exact declaration keys within their RS1.5-reserved symbols; RS1.3 fixes the semantics those keys must express.
   - **Validated graph batch-emission ownership (RS1.5; DS-4a owns the integration, DS-2 owns its graph prerequisites).** The narrow emission-integration symbol is reserved to DS-4a alone in `otto/checks.py`: after DS-3 locates a row, DS-4a decides from the same validation the check runs (including the owning record's declared state) whether that row may emit, builds the emitted `RelationshipRow`s, and wires them into the batch its graph serves. DS-4a does not edit `otto/relationships.py` or the `Record`/`RecordBatch`/`RelationshipRow` definitions. DS-2, as the graph owner, solely owns the prerequisites that integration consumes: canonical endpoint identity and schema/index acceptance of a canonical external `issue` target that has no `Record`, with referring-occurrence provenance. No other card owns a second emission path into the graph; DS-5 reads typed row references through DS-3 for its own focused proof and the emitted-edge view of the whole workspace is proved once, integrated, at DS-8.
5. **Projections.**
   - `list`: records of a kind, chosen columns, an order source, and optional row counts by state.
   - `backlinks`: records and rows that point here, optionally grouped under each record. This covers Marketing's "posts on this channel".
   - `calendar`: rows by a date column.
   - Now can include any kind with a lifecycle status, as a workspace option. The default output stays unchanged. **Ownership (RS1.5): DS-5 solely owns the opt-in Now in `otto/views.py`** — when a workspace opts in, Now includes every kind that declares lifecycle categories (DS-2's surface, read-only for DS-5) instead of the hard-coded project/active selection; when it does not opt in, the default Now bytes are unchanged. DS-2 proves the unchanged default; only DS-5 proves the opt-in.
6. **Named local functions and a public API.**
   - Where a rule or view is genuinely local, a declaration names a function in the workspace module, for example `check = "local:exact_approval"`.
   - Workspace code uses public Otto functions only. No consumer imports a private helper.
   - **Local-hook lookup and stub policy (RS1.5; DS-6 owns the lookup).** DS-6 solely owns the product lookup that resolves a `local:<name>` declaration to the named bare callable export of the already-loaded workspace module, and the public functions that expose it. The agreed interface is fixed by this plan: the name after `local:` is resolved exactly as a bare export name, arbitrary code strings are never evaluated, and a missing or non-callable name fails closed with a located refusal at the declaration — never a silent skip or pass. Until DS-6 merges there is no product stub owned by any other card: DS-4a and DS-5, which stay parallel to DS-6 and do not gain it as a dependency merely for a witness hook, prove their own behaviour in focused tests with a fixture-local stub callable registered through that same bare-export mechanism, and any proof that needs the real lookup semantics (including a consumer's real named policy) runs at DS-6 or in DS-8's one installed integrated gate. DS-4a owns its call sites in `otto/checks.py` and DS-5 its call sites in `otto/views.py`; both call through DS-6's lookup interface and neither resolves workspace-module attributes directly, and DS-6 does not edit DS-4a's or DS-5's symbols.
7. **Milestones.** Carried over from the superseded [milestones and calendar](../milestones-calendar/plan.md) project:
   - milestones are a declared table on their owning record;
   - Otto adds the readiness evaluation with an explicit as-of date, the milestone vocabulary, guidance and the unified calendar.

**Adoption is part of this project:**
- **Astrid Marketing:** all common shape moves to declarations. `scripts/workspace.py` is deleted, apart from named local policy such as exact-version approval. Posts get stable IDs, ideas and critiques become linked issues, and the Tires campaign adopts milestones.
- **astrid-dev:**
  - plan and gap headers, release and lane tables, the issue ledger, task tables of live plans and cross-plan task references move to declarations;
  - the [AD-1](https://github.com/banodoco/otto/tree/a8af9d2edd399693c37a663db7c0c36203630157/dev/projects/astrid-dev-adoption/evidence) "keep-as-local" residue is re-examined against this capability;
  - domain logic (release gates, custody, readiness, public export) stays local on the public API.
- **Otto dev and the `otto new` starter** declare their own shapes.

**Out of scope:**
- expressions or computed rules across records, and a query language;
- consent semantics, sends and conditional writes (all [declared transitions](../declared-transitions/plan.md));
- per-template project main files (Foundation's template owner decides);
- discovery and stand-up guidance ([guided organisation design](../guided-organisation-design/plan.md));
- any change to the running workspace-delivery release.

**Rule for growth:** a new type needs a witnessed use in two workspaces; otherwise it is a named local function.

## Existing work and decision

This project supersedes two queued projects:
- [Declarative workspace modelling](../declarative-workspace-modelling/plan.md), whose whole scope it carries, including its issues #39, #40, #42, #45, #105 and #107;
- [Milestones and calendar](../milestones-calendar/plan.md), whose outcome it carries as DS-7, with the Marketing calendar adoption folded into DS-9.

Both are kept, marked cancelled with the reason, so their links and history survive.

The design comes from the [record-model proposal](../../proposals/record-model/design.md) and its two independent sense checks:
- the [first](../../proposals/record-model/evidence/sense-check.md), HOLD, with recorded [dispositions](../../proposals/record-model/dispositions.md);
- the [second](../../proposals/record-model/evidence/sense-check-2.md), HOLD.

The second supported header bindings, after five bindings reproduced all 22 Marketing edges. Its blocking findings 1–9 are the acceptance fixtures for DS-1. They are weighed as evidence, not adopted wholesale. In particular, this project does not require every astrid-dev reader to disappear, only those that read common shape.

[Declared transitions](../declared-transitions/plan.md) and [guided organisation design](../guided-organisation-design/plan.md) remain separate. They consume this project's bindings, tables and row addresses.

## Sequence and readiness

1. **DS-1 builds a working prototype rather than another paper design.** It covers the whole Marketing workspace in a disposable copy, plus one astrid-dev slice: plan headers and gap links through `[[record_kinds]]`, Plan 107's tasks, the HP-1 references and the issue ledger.
2. **RS1 reviews the prototype and its fixtures**, one round.
3. **DS-2 to DS-7 harden it.** DS-4a implements declared checks; DS-4b separately owns grandfathering by base or inventory. Interface and symbol ownership across DS-2/DS-3/DS-4a/DS-5/DS-6 is recorded under [Interfaces and handoff](#interfaces-and-handoff) (RS1.5): DS-2 owns lifecycle categories/date roles and proves the unchanged default Now, DS-5 owns opt-in Now, DS-4a owns the validated graph batch-emission integration on DS-2's graph prerequisites, and DS-6 owns local-hook lookup; independent branches are not serialized merely for witness hooks.
4. **DS-8 and R qualify it**, and the owner releases an Otto minor version on the exact reviewed candidate.
5. **Marketing adopts in one PR (DS-9).**
6. **astrid-dev adopts in two steps (DS-10, DS-11),** each as one family, shadow then switch ([otto#168](https://github.com/banodoco/otto/issues/168)).
7. **Otto dev and the starter follow (DS-12).**

Run DS-1 natively on route S via AWS Bedrock `aws/us.openai.gpt-6.3-astra`, started by the lane's dispatcher, not through a Claude cloud session (owner, 10 December 2026, replacing the [organisations bootstrap's](../../releases/organisations/references/astrid-execution.md#ds-1-runs-in-a-claude-cloud-session) cloud worker for this lane). Details are in [tasks.md](tasks.md). Recording this plan does not authorize implementation.

## Requirements inside a template

A kind can already require Owner on a project plan. Let an author reuse that same field rule on the selected study's `findings.md` without turning every note into a record. The template owns the relative document path, headings, task reference and applicability. Shapes supplies the existing typed field, table, row key and relation semantics, including empty versus missing, exact source locations and existing legacy boundaries. A file in a different project with the same basename is outside that scope.

Use the current record identity and the companion's path within it. Project the selected declaration onto that source, reuse its validated rows and report a failure at the field or table cell. Avoid another parser, field-type list or record kind per companion. Preserve the existing task reader for task IDs, dependencies and history. Column presence and nonempty values are different obligations. Keep draft validity separate from dispatch readiness. Reject incompatible overrides before writes. An optional example makes no field mandatory. Apply the same rules to a non-project kind through its existing reader.

[Vision, goals and gaps](../workspace-operating-practices/design.md#vision-goals-and-gaps) demonstrate the identity boundary. A reader may return multiple goals from one subject with separate source anchors. Keep the existing adapter and typed relations. WOP-2b proves [exact path and fragment resolution](../workspace-operating-practices/checks.md#direction-and-published-views) alongside direct record IDs and standalone files.

The existing [template owner](../workspace-operating-practices/tasks.md#file-custody) implements the thin binding in WOP-PT1 and exercises it in WOP-2b. Use the released Shapes interface first. If a necessary operation is missing, bring the two failing host cases to [Boards and hosts](https://github.com/banodoco/otto/issues/176) for an explicit handoff before editing shared internals. Keep unaffected work moving. [Consumer tests](tasks.md#consumer-handoff) belong in the receiving adoption. This leaves the reviewed DS release and its reserved work intact.

## Interfaces and handoff

**Consumes:**
- Otto `main` at dispatch: the record resolver, header reader, relationship graph and pipelines, check registry, view writers, `read_task_rows` and `_row_effect`;
- the [AD-1 inventory](https://github.com/banodoco/otto/tree/a8af9d2edd399693c37a663db7c0c36203630157/dev/projects/astrid-dev-adoption/evidence);
- each consumer's exact pin and head.

**Produces:**
- the declaration schema in `docs/contract.md`;
- the public functions;
- an Otto release;
- one adoption receipt per consumer: old and new pins, deleted code, remaining local functions with reasons, parity results, revert.

**Shared interface and symbol ownership (RS1.5).** One symbol has one owner at a time; every other card only calls or reads it. Exact declaration-key spellings are fixed by the owning card inside its reservation; the semantics are fixed by RS1.1–RS1.4 and RS1.7. No dependency edge is added merely so a parallel branch can wait for a witness hook: each focused proof below runs on prerequisites that have actually merged (DS-2 before DS-3; DS-3 before DS-4a and DS-5; DS-6 parallel after DS-2), and the single installed integrated proof of the merged whole stays at DS-8.

| Interface / symbol | Sole owner | Everyone else |
| --- | --- | --- |
| Field-binding declarations for both config forms in `otto/config.py` (the reserved field-declaration type and kind extension), including required/empty policy keys and the configured default repository | DS-2 | DS-3/DS-4a/DS-5/DS-6 read the parsed declarations only |
| Occurrence binding after one identity load in `otto/records.py`: the bind step inside the existing load path and the `Record`, `RecordBatch`, `RelationshipRow` definitions; the one bound batch | DS-2 | Consumed read-only by graph, checks, tables, views and hooks |
| Declared lifecycle categories, date roles and unset word (`otto/config.py` declarations, bound-batch exposure, any new `otto/lifecycle.py` symbols; existing `otto/lifecycle.py` defaults unchanged) | DS-2 | DS-5 reads categories for opt-in Now only |
| External `issue` endpoint canonical identity in `otto/records.py`, and schema/index acceptance of a canonical external target with no `Record` in `otto/relationships.py` (`RelationshipSchema`, `Relationship`, `RelationshipIndex`) | DS-2, as graph owner | DS-4a emits toward it; nobody else edits the graph symbols |
| Located-table selector, located result (with matched/omitted provenance) and `RowAddress` in the new `otto/tables.py`; selector reuse inside `otto/effects.py` row effects | DS-3 | DS-4a/DS-5/DS-7 read located rows through it; `otto/templates.py` readers stay frozen and are reused, not forked |
| Declared checks and the reserved validated-emission integration in `otto/checks.py` (builds validated `RelationshipRow`s and wires them into the batch its graph serves) | DS-4a | DS-8 proves the integrated emitted graph; DS-5 does not use this path for its focused proof |
| Projections and opt-in Now in `otto/views.py` (`list`, grouped `backlinks`, `calendar`, and the Now renderer/registration) | DS-5 | Default Now path is DS-2's proof obligation and stays byte-unchanged |
| `local:<name>` hook lookup, its fail-closed stub behaviour until it lands, and the public functions/docs in `docs/contract.md` | DS-6 | DS-4a/DS-5 call through the recorded interface from their own call sites; fixture stubs in their tests stand in until DS-6/DS-8 |
| `docs/contract.md` declaration schema, by section: bindings/lifecycle/dates/endpoint (DS-2), tables (DS-3), checks/emission (DS-4a), projections/Now (DS-5), hooks/public API (DS-6) | Named section owner | Sequential, by dependency order; no two cards edit the same section in parallel |

A later declared-transitions version may consume DS-2, DS-3 and DS-6; the current DT-2 card does not declare that dependency. Guided organisation design can teach the declarations at stand-up.

## Completion

- **Marketing:** a new piece, channel or campaign is set up by template and header lines alone. `otto check` reports a misspelt channel, an unknown series, a bad date, a duplicate post ID or a missing approval at its line. Every series, channel and campaign page and the calendar are generated without Marketing Python. The only remaining local code is named policy, with its reason.
- **astrid-dev:** plan, gap, release, lane, issue-ledger and live task-table shapes are declared. `Plan 66 CC-13b` resolves or fails at its line. The 131 frozen issue memberships and the generated catalog and status snapshot are unchanged. Remaining Python is domain logic on the public API.
- **Both consumers:** parity is shown in disposable copies (pinned against candidate, independently): records, located edges, diagnostics and view bytes, with deliberate tightenings listed separately. Each consumer cuts over in one PR with a tested revert, on a released package.
- **Negative cases refused with locations:** a dropped or duplicated header field, an ambiguous table or key, an unknown row or issue reference, a write to the wrong section, edited historical content beyond the grandfathered base, a blank or em-dash value in a required singleton row reference (refused at the row's line, and the row reaches no projection), and a wrong-header or duplicate exact-header physical table inside a section declared exclusive (while tables a scope declares omitted, such as astrid-dev's Unit tables in Tasks, are reported as omitted and their continuation rows are not misattributed), and a stale adapter value resurrecting an opted-in name whose authored line was removed or misspelt (absent means absent: a missing required occurrence is refused at the owner, while unbound adapter fields survive untouched), and an unknown issue reference under a supplied closed offline inventory refused at the referring line (while open syntactic mode makes no existence claim and no live fetch is made), with invalid or state-gated-off rows emitting no issue membership and every issue endpoint keeping referring-occurrence provenance rather than an owned file or effect target.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| bridges-gap | gap:workspaces-carry-generic-code | primary |
| bridges-gap | gap:no-view-across-workspaces | supporting |
| bridges-gap | gap:operational-state-reflects-reality | supporting |
