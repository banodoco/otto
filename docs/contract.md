# Otto v0 workspace contract

**Task:** Plan 95 / OT-4 (packet P95-04).
**State:** Design candidate for RS1. This document specifies OT-7 through OT-14 and the Dev migration; it does not claim those implementations or their proof exist.

## 1. Scope and source of truth

Otto reads a workspace's Markdown, constructs an immutable in-memory record and relationship snapshot, checks declared constraints, and renders read-only pipeline queries. Markdown remains authoritative. A pipeline never owns a project's status, owner, tasks, or evidence.

The contract has two consumers: Dev's existing delivery and frozen-issue compositions, and the entirely synthetic Marketing example beside this document. Every option below serves one of those consumers or a named acceptance fixture. No private Marketing data, contacts, analytics, credentials, or run logs belong in these examples.

Source baseline: [astrid-dev at a9da325e274a70a249239d1f95913495797780ee](https://github.com/banodoco/astrid-dev/tree/a9da325e274a70a249239d1f95913495797780ee). Read in full: the eleven Python modules in section 10, `agent/README.md`, `docs/extending.md`, Plan 95's plan/inputs/tasks, and [Plan 96's public plan](https://github.com/banodoco/astrid-dev/blob/a9da325e274a70a249239d1f95913495797780ee/plans/96-astrid-marketing-organisation/plan.md). Supporting source reads: `project_contract.py` and `pack_shape.py`. The [OT-1 receipt](https://github.com/banodoco/astrid-dev/blob/37e9fd2dafc05a8ca05dd57a9a63abf301511040/plans/95-composable-agentic-workspaces/evidence/baseline/summary.md) is the parity oracle, including its stated limits. The initial Otto parent is `ef946b9d291bceb9eab1271a44e15c3d54918234`.

The packet calls Marketing's second pipeline `issue`; Plan 95's plan/tasks and Plan 96 call it `intake`. The [Lead's Step 1 decision](https://github.com/banodoco/astrid-dev/issues/1886#issuecomment-7174437754) confirms `intake` and identifies the packet wording as a slip. It also accepts preserving Dev cardinality without new global obligations, leaving `.otto/runs` with Dev, and separating stable IDs from locator extraction. Dev's separate `issue` pipeline keeps its name. There is no alias or third Marketing pipeline.

**Non-goals:** a scheduler, execution, transitions, a state machine, approval or publication authority, a graph database, a visual builder, a general expression/query language, template inheritance, remote adapter loading, or an extension sandbox. Otto owns this small declarative layer; Plan 72's earlier exclusion of a generic pipeline language is not reopened. Workspace Python is as trusted as its repository. Reading declarations does not install packages, fetch live issues, call a provider, or modify records.

## 2. Files, roots and schema conventions

The root is the directory containing the selected `otto.toml`. CLI commands use the current directory, with an explicit `--root DIRECTORY` override; no upward search or fallback to an unrelated checkout. A root must be an existing directory. `otto list` alone retains OT-3's no-config behavior: empty stdout, `no otto.toml found` on stderr, exit 0. Other workspace commands require the file.

Declarations use UTF-8 TOML and schema `version = 1`. Unknown keys, wrong types, missing required keys, duplicate named entries, and unsupported versions are errors. Tables are closed except the explicitly keyed `paths`, `ids` and `by_role` maps. Array order is meaningful only where this document says it is. Identifiers for kinds, relations, pipeline/stage IDs and template names are lowercase kebab-case; record IDs have their own policy.

All source paths are slash-separated and relative to their declared root. Reject absolute paths (including drive/UNC forms), backslashes, control characters, `..` components, and resolved escapes. `"."` is permitted only as an input root, for Marketing's `strategy.md`. Input aliases wholly inside the root may retain Dev's existing behavior; dangling or escaped symlinks fail. Generated output and view targets retain the stricter no-symlink-component rule of their existing engines. No environment-variable, shell, or home-directory expansion occurs.

Discovery is shallow for declarations: `<pipelines>/*.toml` and `<templates>/*/template.toml`. A nonexistent optional declaration directory means an empty inventory; a configured existing non-directory, dangling symlink, escape, or unreadable inventory is an error. Template discovery also detects and rejects a `template.toml` below the allowed one-level layout, instead of silently ignoring it. Declared record roots must exist as directories; empty directories are valid. Source patterns are relative glob patterns, not commands. Zero matching records is allowed; malformed matching sources are not silently dropped by generic readers. A workspace with no record kinds, relations, pipelines, views or opted-in skills is valid.

The examples under `tests/fixtures/dev/` and `tests/fixtures/marketing/` are **TOML design specimens**, not complete runnable workspaces in OT-4. OT-14 and OT-19/20 provide their referenced Markdown, adapters, template documents and generated outputs. The `examples/` files are specimens of package manifests, outside workspace template discovery. All supplied TOML must parse; parsing is not a claim that a workspace passes `otto check`.

## 3. The otto.toml schema

### Top-level keys

| Key | Type and requirement | Meaning and consumer |
| --- | --- | --- |
| `version` | Required integer, exactly `1`; a boolean is not an integer here | Declaration schema, distinct from the package version |
| `otto` | Optional table with `commit` and optional `tag` | Consumer pin metadata; Dev and Marketing pin a real tag and its commit at OT-23 |
| `workspace` | Required table with `name` and `skill_namespace` | Human workspace name and generated skill identity |
| `paths` | Optional string map | Reserved paths below, plus roots named by a record kind |
| `skills` | Optional closed table | Opt-in skill packaging compatibility settings; absent means the strict defaults |
| `kinds` | Optional table of compact kind blocks | Stable keys, workspace vocabulary, sources and optional identity overrides; normalizes to the existing model |
| `ids` | Required for each legacy `record_kinds` entry | Stable identity validation and path-component extraction |
| `record_kinds` | Legacy array of tables, default `[]` | Known kinds and their authored sources; existing version 1 declarations remain valid |
| `relation_kinds` | Array of tables, default `[]` | Directed endpoint, role and degree rules |
| `adapters` | Optional table | One trusted local module and optional record-loader export |
| `checks` | Optional table with `register` | Export returning additional check registrations |
| `link_anchors` | Optional closed table with optional `target_pattern` | Narrow the built-in Markdown anchor target scope |
| `issues` | Optional closed table with optional `types` string map | Add workspace issue intake types (see §19) |
| `boards` | Optional closed table with optional `types` string map | Add workspace board message types (see §19) |
| `task_events` | Optional closed table with `remote` (default `origin`) or `local = true` | Where task event refs publish (see "Task event publication" in §20) |
| `views` | Optional table with `register`, `marker_prefix`, `hint` | Export returning views/preflight errors; presentation parameters |

`otto.commit` is exactly 40 lowercase hex characters. `tag`, if present, is a nonempty tag string and requires `commit`. Pin metadata records identity; it does not fetch, install, or prove the tag's referent. The orchestrator verifies tag-to-commit equality against the requirement pin at OT-23. The example commit is the real starting skeleton, not a claim that it implements this contract. No invented release tag is supplied.

`workspace.name` is a nonempty single-line string. `skill_namespace` matches `[a-z0-9]+(?:-[a-z0-9]+)*-` and includes the trailing hyphen. Complete generated package names retain the 64-character limit. Dev uses `astrid-dev-`; the synthetic consumer uses `demo-marketing-`. Namespace and source root map to OT-6's `SkillConfig`. Marker, lock and staging names are derived from that configuration by default. The optional `[skills]` table exposes only the existing eight keyword-only compatibility settings; the ownership marker, lock content and install-stage prefix are always namespace-derived.

The optional `[link_anchors]` table accepts only `target_pattern`, a nonblank string compiled as a Python regular expression. An absent table or key retains the strict default: all relative Markdown targets (`.md`). When supplied, the built-in `link-anchors` check uses `re.fullmatch` against the normalized repository-relative target path, including same-file links, and intersects the match with the default Markdown domain. It does not filter source paths or change existing exclusions, heading recognition or diagnostics. For example, `target_pattern = 'docs/[^/]+\.md'` selects top-level documents under `docs/`. Invalid types, blank or invalid regex values, and unknown keys are rejected with authored configuration locations. This table is independent of adapter registration in `[checks]` and does not replace or disable the built-in check.

Reserved `paths` keys are:

| Key | Default if omitted | Purpose |
| --- | --- | --- |
| `agent` | `agent` | Markdown skill source root |
| `skills_output` | `.generated/skills` | Generated package root, passed to `SkillConfig.output` |
| `pipelines` | `pipelines` | Pipeline declarations |
| `templates` | `templates` | Workspace additions to package template names |
| `pack_templates` | Otto's package `templates/project/` resources | Common `plan.md`, `inputs.md`, `tasks.md` shapes |

Every other authored path key must be referenced by at least one legacy `record_kinds.root`; this permits `projects`, `vision`, `gaps`, `releases`, `strategy`, `campaigns`, `issues` and `ideas` without accepting arbitrary unused misspellings. A legacy record root key must be explicitly present. Compact kinds supply their own roots, as below. Empty roots are valid. Explicit `pack_templates` must exist and supply all three common files when a pack is checked; a typo does not fall back to package defaults. Source and generated-output roots must not overlap. Defaults create no directories on read.

### Compact kinds

New workspaces can declare each kind in one `[kinds.<key>]` block, still with
`version = 1`. The table key is the stable kind ID used by typed references,
relations and pipeline stages. `name` is the workspace's word for it; changing
that word does not change record identities. For example, this workspace calls
its projects "briefs":

```toml
version = 1

[workspace]
name = "briefing-room"
skill_namespace = "briefing-room-"

[kinds.direction]
name = "vision"
files = ["vision.md"]

[kinds.gap]
name = "gaps"
files = ["gaps/*.md"]

[kinds.project]
name = "briefs"
folder = "briefs"
```

| Field | Meaning and default |
| --- | --- |
| Table key | Stable lowercase kebab-case kind ID, such as `project` |
| `name` | Required nonempty, trimmed, single-line workspace name, such as `briefs` |
| `folder` | Workspace-relative directory containing one record per immediate child folder, at `*/plan.md`; IDs default to that child folder's name and `pack` defaults to true |
| `files` | Nonempty list of workspace-relative file patterns; IDs default to the filename without its final suffix and `pack` defaults to false |
| `reader` | Optional; defaults to Otto's `headers` reader. `frontmatter` and `adapter` retain their existing contracts |
| `pack` | Optional boolean overriding the source form's default; true still requires every discovered source to be named `plan.md` |
| `id` | Optional inline table with `policy`, `source` and, for `regex`, `pattern`; omitted fields retain the defaults below |

Each block requires exactly one of `folder` or `files`. A folder must exist
and be a directory; an empty directory is valid. Files use the existing glob,
deduplication, ordering and containment rules, including symlink checks. A
pattern with no matches contributes no records. Loading never creates or
renames files. `folder` is specifically the folder-per-record convention;
for Markdown files directly inside a directory, use `files = ["gaps/*.md"]`.

The default ID policy is `slug`: the entire selected filename stem or child
folder name is the identity. The default source is `parent` for `folder` and
`stem` for `files`; an explicit `reader = "adapter"` uses `adapter` instead
and still requires the registered adapter. Override only what differs:
`id = { policy = "NN-slug" }` extracts `01` from `briefs/01-launch/plan.md`.
For a custom files pattern over packs, write, for example,
`files = ["briefs/*/plan.md"]`, `pack = true`, and
`id = { source = "parent" }`. A regex policy still needs `pattern`.

The loader normalizes these declarations into the same `RecordKind`,
`IdPolicy`, resolved paths and discovered sources used by legacy consumers.
`RecordKind.name` remains the stable key; `RecordKind.label` carries the
workspace name (and defaults to the stable key for legacy declarations).
Each compact kind owns an internal path entry `kinds.<key>`; consumers use
`workspace.paths[kind.root]`. An authored `paths` entry cannot replace that
entry or let a kind overwrite a reserved skill or pipeline path. Normalized
diagnostics and source-map lookups retain the original block, field and
array-item lines. Both `load_workspace` and `load_skill_config` use this
normalization.

Use either compact `kinds` or legacy `record_kinds` with `ids`, never both in
one declaration. Existing version 1 files keep their required fields,
validation and defaults; this spelling does not relax legacy assertions.
Relations remain explicit `[[relation_kinds]]` declarations. Pipelines and
their stages and links remain explicit files under `paths.pipelines`.
Nothing infers them from a kind's key, name or folder. Several pipelines can
refer to the same stable `project` records with no Python adapter; the
`tests/fixtures/compact` workspace demonstrates this with `editorial` and
`pitching` pipelines over one `project:launch-note` brief.

### Optional skill packaging compatibility

The eight keys in the closed `[skills]` table are optional. Omit the table or any individual key to retain that setting's existing default. The following synthetic example opts in to all eight:

```toml
[skills]
generated_header = "<!-- Built from {source}; edit the source. -->"
lock_name_override = ".shared.lock"
lock_stage_prefix_override = ".shared-lock-"
probe_stage_prefix_override = ".shared-probe-"
build_stage_prefix_override = ".shared-build-"
legacy_owned_dirs = ["archive/skills"]
legacy_retire_names = ["old-start", "common"]
path_based_link_ownership = true
```

The header and the four filename/prefix overrides are strings (omitted: no header or override). The header is one printable line containing exactly one literal `{source}` placeholder and no other braces. The two legacy lists are arrays of strings (omitted: empty); legacy directories are nonempty checkout-relative lexical paths below the root, not resolved aliases. The path-mode flag is a boolean (omitted: false), and only an explicit true opts in to the existing path-based ownership rule. The presence of a legacy list alone never enables it.

Invalid types, unknown keys and malformed values fail at their declaration line (or array-item line). Declared filenames and path components must be portable: no separators within a filename, controls, Windows device names, forbidden filename characters, empty or dot components, parent traversal, absolute paths, or trailing dots/spaces. A declared lock override may not collide with a skill source/output root, an ancestor or descendant of either, or the workspace declaration. No lock or generated directory is created while reading the declaration. These TOML-boundary guards do not change the Python `SkillConfig` constructor's existing grammar. Legacy roots are not resolved into new ownership: a symlink outside the checkout cannot grant custody of its target. Builder and installer ownership, lock and publication rules remain unchanged. Configuration never selects an installation destination or authorizes installation.

`load_workspace(root)` resolves one frozen `SkillConfig`, using the namespace and checkout-relative paths from the existing declarations plus these optional settings. `workspace.skill_config` and `otto.checks.skill_config(workspace)` expose that same object. All generic skill commands and `skill-packages-current` use it. A consumer adapter that needs the settings before workspace loading finishes can call `otto.config.load_skill_config(root)`: it shares TOML and path validation but does not discover records, execute an adapter module or call a registry factory. Separate loads of the same unchanged declaration return equal immutable values, not a process-global cache. Normal workspace loading still performs its usual discovery and adapter loading; `validate_registrations=False` does not suppress adapter module execution.

### Identity policies and bidirectional resolution

Each legacy `[ids.<kind>]` contains `policy` and `source`; compact kinds normalize their defaults and `id` overrides to the same policy. `pattern` is required only for `policy = "regex"`. `source` is `parent`, `stem` or `adapter`. For generic readers, parent is the immediate parent directory name, and stem is the filename without its final suffix. An adapter supplies the ID directly and is validated against the policy's **identity** pattern, not a synthesized path.

| Policy | Component-to-ID rule | ID validation and consumer |
| --- | --- | --- |
| `NN-slug` | Full match `\d{2,}-[a-z0-9-]+`; keep the text before the first hyphen | `\d{2,}`, as a string; Dev projects |
| `XX-NNN` | Full match `([A-Z]{1,3}-\d{3})(?:-[a-z0-9-]+)?`; keep capture 1 | `[A-Z]{1,3}-\d{3}`; Dev gaps |
| `slug` | Component is already the ID | `[a-z0-9]+(?:-[a-z0-9]+)*`; all synthetic Marketing kinds |
| `regex` | Component is already the ID; `pattern` is a full-match validator | Dev's qualified goals and decimal release/issue IDs |

The Dev presets intentionally retain the existing Python regular-expression semantics. Do not cast numeric IDs to integers: `"01"` and `"1"` differ, and project `"100"` is valid. `NN-slug` describes a locator component, not a project identity that changes with its title.

The resolver indexes the discovered `(kind, id)` to its canonical `SourceLocation`, and paths/anchors back to the identities declared there. It does not invent a filename from an ID or rename a folder. An ID resolves to exactly one canonical source; two files claiming the same identity fail. A source can hold several records (goals in one strategy page, frozen issues in one release). Reverse resolution then needs the anchor/record location, or returns the ordered identities at the path; it must not arbitrarily pick one. Renaming a project folder without changing its numeric prefix keeps its identity. An adapter consolidates repeated occurrences of one frozen issue before emitting its one record; each relationship retains the actual row that declared it.

Every identity is also nonempty, trimmed, without whitespace or control characters. Colon and slash remain legal when the declared policy permits them; qualified Dev goal IDs require both. The printable reference is `kind:id`, splitting on its first colon only.

### Record-kind declarations and readers

Each legacy `[[record_kinds]]` has these fields, also produced by compact-kind normalization:

| Key | Value |
| --- | --- |
| `name` | Unique kind ID |
| `root` | A key in `paths` |
| `files` | Nonempty array of relative glob strings, deduplicated before reading |
| `reader` | `headers`, `frontmatter`, or `adapter` |
| `pack` | Optional boolean, default false; true gives the record a common project pack at its source file's parent |

Every kind has exactly one ID policy, and every ID policy has a kind. Generic readers use `parent` or `stem` identity sources; adapter readers use `adapter`. A `pack` record's source is `plan.md` and its parent is its pack root. Both consumers have one pack kind, `project`; record kinds need not all be packs.

`headers` requires the first nonblank live line to be a nonempty H1 title, and reads optional single-line `**Status:**` metadata before the first real H2. `frontmatter` uses the existing narrow one-line frontmatter reader and an optional `status` string; the body starts with a title. Write `status: queued`, not YAML collections or quoted values requiring a full YAML decoder. Both expose ordinary fields to local checks, preserve source offsets, and reject duplicate machine-readable status fields. Neither assumes that all records have a status. `**Template:**` selection uses the separate rules in section 7 for either reader.

Generic authored relations have one optional real H2 `Relationships` section, containing only the simple table below (zero rows is allowed). Ignore fenced/body examples when finding the section. A second live section, wrong/duplicate header, wrong cell count, blank cell, or non-table prose in it is an error. Table cells do not support embedded pipes. This is the single generic relationship authoring form; Dev keeps its existing forms through its adapter.

```markdown
## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| serves | goal:clear-example | primary |
```

The source is the enclosing record; the target must be a typed reference to an existing record. Relations declared in an adapter may be authored in another record's file: frozen issue membership is the concrete example. Generic Markdown/frontmatter/heading/table helpers remain separately importable for bespoke readers; no parser expressions are added to TOML.

### Relation-kind declarations

Each `[[relation_kinds]]` contains `name`, nonempty arrays `sources` and `targets` of declared kind IDs, nonempty `roles`, and optional `per_source`, `per_target` and `by_role`. Lists contain unique values. The allowed pairs are the Cartesian product of sources and targets; a workspace needing a different pair set declares another relation kind.

All cardinalities use exactly four strings:

| Value | Minimum | Maximum |
| --- | ---: | ---: |
| `exactly-one` | 1 | 1 |
| `at-most-one` | 0 | 1 |
| `one-or-more` | 1 | unbounded |
| `any` | 0 | unbounded |

Omitted degree rules mean `any`. `by_role.<role>` has optional `per_source` and `per_target` with the same vocabulary and must name an allowed role. Unlisted allowed roles have degree `any`. Global rules count distinct edges over **all** records of each endpoint kind, including zero-degree records. Per-source counts outgoing targets; per-target counts incoming sources. Role-specific rules count only that role; total and role-specific bounds both apply. Reject a declaration whose total and role-specific ranges have no possible common count.

Record identity is `(kind, id)`. Ordinary authored edge identity is `(source, relation, target)`, deliberately excluding role: two ordinary edges differing only by primary/supporting are contradictory, not two valid edges. Validated declared-table emission explicitly marks a located `RelationshipRow` as `declared_membership`; `Relationship.from_row` carries that marker into the graph. Those memberships have a separate occurrence key `(source, relation, target, role, source_path, source_line)` and require a positive referring line. Repeated memberships at distinct locations, including a header edge and several declared listings of the same pair, remain separate edges. An exact repeated located membership is not another edge. Ordinary duplicates and role conflicts still fail even in a batch containing declared memberships; location alone never grants the exception. Unknown endpoints, wrong endpoint kinds, invalid roles and provenance, and all total and per-role cardinality bounds still apply to every edge. The index remains immutable and sorts edges by `source.kind, source.id, relation, target.kind, target.id, role, source_path`, then source line and the explicit membership marker for exact ties. IDs sort as text, preserving Plan 72 order.

The vocabulary has no special universal meaning for `primary` or `supporting`. Their meaning is the declared role plus its bounds. Dev's `included` and `frozen` roles remain valid, separate roles.

### Declared field bindings, lifecycle categories, dates and the external issue endpoint

A record kind may declare the shape of its header fields in either config form, with identical semantics. Compact kinds use a `[kinds.<name>.fields]` table; legacy `[[record_kinds]]` entries use an inline `fields` table. Each key is the authored header-field name (for example `"Vision gaps"`) and each value is a closed inline table:

| Key | Meaning |
| --- | --- |
| `type` | `text` (default), `one_of`, `date`, `date-range`, `url`, `ref` or `lifecycle`; may be inferred from `ref`, `one_of`, `categories` or `date_role` when omitted |
| `required` | The authored occurrence must be present (default false) |
| `allow_empty` | A present line with explicit empty content is a valid empty occurrence (default false) |
| `one_of` | Nonempty unique allowed values for `one_of`; authored commentary after `;` is ignored for the check, the raw value is retained |
| `ref` | Target kind for `ref` fields, or the built-in external kind `issue` |
| `relation` / `role` | Named relation a `ref` emits, with a fixed role; without `role`, each authored value carries its role as a `(role)` suffix. A `ref` without `relation` is validation-only (below) |
| `many` | A `ref` list (comma/semicolon separated values or links); without it, exactly one value is required |
| `date_role` | Required for `date`: one of `due`, `starts`, `ends`, `happens`. A `date-range` provides `starts` and `ends` and declares no single role |
| `categories` | Required for `lifecycle`: authored state word to one of `waiting`, `active`, `blocked`, `done`, `cancelled` |

A kind may also declare `unset`, one word or phrase meaning unset (for example `"TBD"`) for its date fields. Reference and relation names are cross-checked against the declared kinds and `[[relation_kinds]]`: a `ref` target kind must exist (or be `issue`), and a named relation must run from the declaring kind to the target kind with the declared role. Unknown keys, wrong types and per-type key misuse fail at their declaration lines.

One identity load produces one bound batch (`load_records`): generic sources and the adapter batch are identity-loaded once, occurrences are bound, and that bound batch — never an adapter's raw field map — is what graph, checks and views consume. For every opted-in name, located authored occurrences alone decide, in both config forms alike: the pre-existing adapter value and location for that name are never a fallback. The header region ends where the existing header reader ends it (the first level-2 heading after the record's title/owner line; a second located record in the same document starts its own region; frontmatter kinds read their frontmatter block). Absent means absent: a missing required occurrence is refused at the owner's line, and an absent optional name yields no value and no edge. A present line with explicit empty content is an occurrence with its location, valid only where `allow_empty` permits it and otherwise refused at its own line; for `ref` lists, blank, `—`, `–`, `-` and `none` are empty spellings with no items. A duplicate declared line is refused at the later line naming the first location; an over-indented (four or more spaces, or a tab) declared line is refused at its line; a misspelt attempt at a declared name is refused at its authored line and counts for nothing. Fields no declaration opts in, including genuinely computed adapter values, survive unchanged with their provenance; a computed value for an opted-in name enters only through a named local function, never as an authored occurrence. A valid authored occurrence replaces any stale adapter value and location. Bound records expose explicit empty occurrences separately (`Record.empty_occurrences`) from absent names.

A `date` value is a real ISO calendar date, or a datetime with an explicit UTC offset or IANA zone (`2026-12-10 09:00 Europe/Berlin`, `2026-12-10T09:00[Europe/Berlin]`, `2026-12-10T09:00+01:00`); no host timezone is inferred, and ambiguous or nonexistent zone-local times require an explicit offset. Impossible dates such as `2026-02-31` are refused at the field line. A `date-range` value is `<start>..<end>` with endpoints of the same kind, not running backwards; the configured unset word is accepted for both types and records an unset declared date. Raw authored strings are retained in `Record.fields`; validated meaning is exposed on the bound batch (`RecordBatch.dates`, `RecordBatch.categories`, and the `category()` / `declared_date()` accessors). A `lifecycle` field's authored word must be a declared category word; the raw word stays in `fields` (and in `status` when the lifecycle field is the status field). Declaring categories does not change the default Now view, which still selects records whose status word is exactly `active`; opt-in Now over declared categories is separate later work.

`issue` is a built-in external kind, identified by GitHub number with no file and no live fetch. `[issues] repository = "owner/repo"` configures the default repository: `#123` and `owner/repo#123` for that repository are one canonical identity `issue:owner/repo#123`; the same number in another repository is a distinct issue. A Markdown issue URL must agree with its label and repository, or it is refused at its line. `[issues] inventory`, when supplied, is a closed offline inventory of canonical issues: an unknown issue is refused at the referring line. Without an inventory the mode is open syntactic: syntax and canonical identity only, no existence claim, and no completeness invented. The endpoint has no owned file, anchor document or effect target: no file or row effect resolves to it, no record is materialized for it, and provenance stays with the referring occurrence (source record and line) on the emitted graph edge. A `ref` declaration to `issue` without a named relation is validation-only: checked at its own line (including closed-inventory membership), emitting no edge and materializing no membership. The graph schema and index accept a canonical external issue ref (qualified `owner/repo#number`, or a legacy bare decimal number) at either endpoint with no `Record`; repeated located memberships each keep their own edge and source.

### Declared located tables and row addresses

`otto.tables.select_table(text, *, owner, table, header, document=".", heading=None, heading_level=2, match="one", layout="exclusive", key_column=None, leading_token=False, holder_column=None, owner_source=None)` is the one selector that resolves a declared logical table and its rows. Reads and row effects share it: `otto.effects.update_table_row` and `tick_table_row` resolve their target row through the same selector, so a write can never land in the wrong section. Physical table parsing reuses the frozen readers in `otto/templates.py` (`_tables`, `_cells`, `_task_cell`) read-only; they are not forked and their semantics are preserved, including live-line masking of fenced examples and skipping correctly sized all-empty scaffold rows.

A declaration names the owner (`Record`, or a `RecordRef` with `owner_source`), the logical table name, the exact ordered header, and the document and scope: `document="."` is the owner's own document and any other value is an owner-relative sibling (for example `"tasks.md"`) resolved against the owner's directory by `resolve_document`, never as a bare filename; `heading` selects one exact heading section at `heading_level` (whole document when omitted). `match="one"` refuses a second physical table repeating the exact header, naming both header locations; `match="all"` combines matched physical tables in document order. `layout="exclusive"` refuses any other well-formed table in scope at its offending header; `layout="omit"` returns those headers as omitted and attributes their continuation rows to the omitted tables until a heading resets context. Keys are optional: an explicit `key_column`, or `leading_token` (defaulting to the first column) reading the leading token through the frozen task-cell grammar so bold/code IDs work as in `read_task_rows`. An unkeyed table is read-only and its rows are counted, never dropped by key handling. `holder_column` names one declared column whose value each located row exposes as `holder`. A blank or em-dash value in a non-key cell (for example a required singleton row reference) is surfaced exactly as authored on the located row; refusing it belongs to the declared check, not the selector.

The result (`LocatedTable`) always carries provenance independently of row count: the canonical full resolved document path, the declared scope (heading text and its heading line, or whole document), the logical table identity, and every matched and omitted physical-header location at full path and header line — so a header-present table with zero data rows still locates itself and reports a zero `count`. Each `LocatedRow` carries its owner, logical table, key, cells, row source and containing header source, and its `RowAddress(owner, table, key)` when keyed. `LocatedTable.row(key)` and `row_matching(pairs)` resolve one row for reads and writes alike. Every refusal is a `LocatedError` at its owning or offending location, never a path taken from the first selected row or the bare declaration string: an orphan row (including after an intervening note) at the row's exact line naming the scope and matched header; a wrong-header table in an exclusive section at the offending header naming the matched header; a second exact header under `match = one` at both headers; a duplicate key across matched tables at both rows and both headers; a blank, malformed-keyed or malformed-width row at its line with its containing header; a missing heading or matched header at the scope heading's line where it exists, otherwise at the owner record's line in the canonical document; and a wrong-section row lookup at the selected scope naming the canonical path, scope and attempted key. A refused row-effect update writes nothing, and a successful one changes only the selected row's bytes, leaving outside-scope bytes identical.

### Declared checks and validated row emission

An opted-in workspace registers its Python declarations in the already trusted adapter module:

```toml
[adapters]
module = "workspace.py"
records = "load_records" # existing optional record loader
tables = "declared_tables"
grandfather = "grandfather_boundary" # optional; requires tables
```

The two new names must be bare callable exports of that module. `declared_tables(workspace)` returns a tuple of `DeclaredTable` values; `grandfather_boundary(workspace)` returns a `GrandfatherBoundary` for that workspace. Missing/non-callable exports, factory exceptions, wrong return shapes and a grandfather declaration without tables are refused at the corresponding declaration line. Neither name is an expression or an import path. With neither key present the existing record, check and view path is unchanged.

For an opted-in loaded workspace, `load_records(workspace)` serves one canonical bound and emitted batch to the ordinary check registry, registered view factories and renderers, and generated-view checking. Use the supplied workspace, not a separately reloaded one. The batch's `accepted_rows` is a tuple of (declared table, located row) pairs from the emission pass, including valid rows without an edge. Select row projection inputs from these pairs, retaining the actual canonical located-row object, not just its equal cells, declaration name, owner or source location; do not reparse or infer acceptance from relationships. Two equal or repeated declarations can have distinct outcomes, even at the same physical row. Relocation preserves the canonical association between each selected occurrence and its accepted object; a copy or independent selection does not confer acceptance. On opted-in batches, grouped backlinks and calendar projections filter these canonical objects, preserving distinct accepted occurrences and input order. The undeclared batch has `accepted_rows = None`. Existing row projection wrappers consume only accepted occurrences in the opted-in path. Any row refusal, including a late relation-role disagreement, discards every staged edge and external identity for that row; valid siblings still emit. Owner, row-state and local gates exclude rows from this set as well as emission. Grandfathering scopes diagnostics, never emission or row eligibility: the same evaluation records each declaration/owner occurrence's refusals, retains global declaration failures and structured outside-source gate refusals, and applies the byte boundary to those outcomes without invoking any validator or local gate again. `check_grandfathered_tables(workspace, tables, boundary)` on a registered workspace filters the original declaration ordinals for supported subsets, including single declarations. Identity selects a unique registered occurrence, or equality selects a unique matching occurrence; the complete original tuple retains its positional meaning. Ambiguous, repeated or unsupported selections raise `DeclaredTableSubsetError`, never fall back to evaluation. On a registered workspace `check_declared_tables(workspace, batch, tables)` accepts the current canonical batch and those same supported subsets and returns their raw validation findings (before grandfather suppression); `emit_declared_tables` accepts the current canonical batch and full registered declaration order and returns it unchanged. Unsupported emission subsets and noncanonical batches raise `DeclaredTableSubsetError`; neither compatibility entry point re-evaluates rows. Standalone explicit evaluation remains available without registered declarations. Ordinary `views generate` evaluates before writing, renders only accepted rows, reports the same located declared-table refusals as `otto check` (including when initial view registration refuses a dependency) and exits nonzero when there are findings. If settlement refuses after a supported published source transition, report the latest certified relocated findings and reconsidered grandfather exemptions, even though the failed provider can no longer serve its batch. Certification inside an unpublished private candidate is not diagnostic publication; refusal there retains the original real-root findings. If registered generated regions change an authored source, their exact before/after body replacements relocate the unchanged source lines, headers, records and edges without a second identity load or row evaluation. The existing table selector resolves the final coordinates as a shape guard, without changing any accepted or refused decision. The layout pass executes the ordinary registered declaration order, including whole-file summaries and any source-region consumers; it does not group authored targets ahead of their content dependencies. If coordinates move, the provisional contents must already be consistent in that ordinary order, then registered closures are rebound to the coordinate-rebased immutable snapshot for one final ordered coordinate refresh. A source region can refresh displayed coordinates but cannot move them again. All opted-in targets, including separate and mixed targets, share the ordinary-order and final consistency obligation. Missing dependencies and unsettled render or registration-time captures are refused with `ViewDependencyError`. A read-only registration witness uses the same provider against provisional coordinates before any coordinate refresh and again against the final snapshot; it never schedules an additional content-writing pass. Opted-in adapter initialization and view registration witness exact byte versions of their ordinary workspace file reads. The scoped ordinary `os.open` observer supplies the actual directory origin for descriptor-relative reads (using `F_GETPATH` on macOS or a descriptor pathname on other supported systems, with a live directory type/device/inode identity witness); it never guesses the process working directory when `dir_fd` provenance is missing. An unobservable or unprovable relative open is refused rather than silently omitted from the retained-input ledger. Platforms without a usable descriptor path witness refuse that input; this is trusted file-read provenance, not a sandbox. Registration retains every observed version, including inputs read only on the first invocation and cached by later invocations. Independently certified provider-owned record, evaluation and grandfather verification reads are not registration captures. If an observed retained input changes, reusing that loaded module cannot certify its captured dependency: generation refuses with `ViewDependencyError` even if a repeated factory call would return matching stale output without reading the input again. Live render-time producer/consumer reads may still settle normally in declaration order. The witness is conservative for trusted Python file readers, not a sandbox or an analysis of arbitrary code; it never reloads the module, declarations or gates to make a stale witness pass. The opted-in direct `sync` call uses the workspace explicitly or the context carried by `load_views(workspace)`; incompatible or unregistered declaration sets that cannot be checked against fresh registration are refused. Standalone undeclared generation retains its historical behavior. A generated edit that cannot preserve a tracked authored occurrence, the authored header/field/relationship shape or the selected table shape is refused rather than guessing its location or semantics. Adapter record source edits that cannot be certified without another identity load are likewise refused. The generator checks actual discovery membership with the existing discovery rules, rejects writes through physical aliases of authored sources, and refuses changed source edits whose exact outside-region bytes cannot be proved (including normalized CRLF or mixed line endings). The grandfather boundary is applied only after a supported final-byte transition; a source whose bytes changed is not treated as unchanged legacy content. The named local gate callable may declare `allow_row.otto_coordinate_independent = True` (using its own callable name) as its author's semantic contract that its decision is independent of the owner and row coordinates. Only the exact boolean `True` qualifies. An unmarked, false or otherwise uncertified gate on a moving governed row produces a located refusal before **any generated workspace write**; a nonmoving row is unaffected, and an explicitly marked stateful gate still runs only once per occurrence. When a registered target could move an uncertified row or its owner coordinates, the existing ordered layout and bounded coordinate refresh run against a private candidate tree, using the same loaded workspace, declarations, provider and authoritative evaluation. Before the candidate's ordered pass, the same loaded adapter recreates the registered closures against the private root, with unchanged view signatures, and temporarily binds the loaded module's `__file__` to its corresponding candidate path. Both a factory-captured live path and a render-time module-relative path read a preceding producer's candidate output. Restore the original module file anchor on every planning exit, including refusal; rebinding does not discard retained content-read evidence, reload the adapter or reevaluate a gate. The candidate must certify the complete layout before publishing its exact generated target bytes; the actual source/target snapshot and ownership/alias guards are rechecked before publication. Remaining captured original-root file inputs that disagree with the candidate cause a typed dependency refusal rather than certification of a stale layout. This is a gate-sensitive prepublication plan, not a general rollback or a second identity load. Otto neither inspects arbitrary Python for the gate capability nor invokes the gate a second time to infer it. Other ordinary dependency or I/O refusals retain the nontransactional writer contract: they do not roll back earlier writes or report a settled result.

`otto.checks.DeclaredTable` declares one logical table's check shape in Python, beside the workspace's other declarations: the owner kind, the exact header, document and heading scope, `match` and `layout` (the DS-3 selector vocabulary), the optional key column, and `columns` — DS-2 `FieldBinding` values naming each authored cell's type (`text`, `one_of`, `date`, `date-range`, `url`, `ref`, `lifecycle`), required and empty policy, lifecycle categories and date role. `owner_when` field/value pairs restrict a declaration to owners whose witnessed fields match, so two Posts layouts (ordinary and Made with Astrid) are two declarations distinguished by the series field, never guessed from whichever table matches. `check_declared_tables(workspace, batch, tables)` returns every located refusal: selector refusals (wrong header under an exclusive layout, a second exact header under `match = "one"`, duplicate keys, orphans) at their offending lines; intentional-omission layouts instead report omitted tables and their continuation rows pass unattributed to the selected table. Each row's cells are then checked against the column bindings at the row's line: a required ref singleton is exactly one actual value — blank, em-dash, en-dash, hyphen and `none` spellings are refused at the row line, never passed vacuously over an empty list — a present empty cell in any column is refused unless the binding declares `allow_empty`, and an optional column with a permitted empty value emits nothing. Unknown lifecycle words, impossible dates, non-URL values, wrong-kind or unknown references, an unqualified issue with no configured default repository, a Markdown issue URL disagreeing with its label, and (in closed-inventory mode) an issue outside the supplied inventory are likewise refused at the cell's row line. A ref column with no named relation is validation-only: checked, but emitting no edge and materializing no membership.

Emission is validated emission, and `otto/checks.py` holds its sole integration. `emit_declared_tables(workspace, batch, tables)` runs the same evaluation as the check and returns the bound batch with the validated rows wired into the relationships its graph serves; `workspace_registry(..., declared_tables=tables)` adds a `declared-tables` check after `relationship-validity` and serves the graph from that emitted batch, while a registry assembled without declarations is unchanged. A row emits only when the validation reports no error for it and every declared gate passes: the owning record's status in `owner_emit_states`, the row's `row_state_column` value in `row_emit_states`, and (when `gate` names one) the `local:<name>` hook resolved through DS-6's lookup accepting `(owner, row)` — a missing or non-callable hook fails closed at the declaration and emits nothing for that table. Invalid and state-gated rows (draft rows, Pulled or otherwise excluded ledger owners included) emit no edge, materialize no record and no membership. Each `RowRelation(column, relation, role, direction)` names the one direction emitted — `out` for owner to target (a campaign row naming its critique and idea issues) or `in` for target to owner (the frozen ledger's issue to release `listed-in`/`frozen`) — never inferred from column position; a fixed declared role must agree with any authored `(role)` suffix. Emitted rows carry the full typed `RecordRef`s, the relation role, the declared direction and the referring row's source path and line on the existing graph edge. Issue targets use the canonical external identity from the bindings section: `#123` and the qualified default-repository spelling are one identity, another repository's same number is distinct, no record is materialized for an issue and no live fetch occurs — open mode proves syntax and identity only, closed mode refuses unknowns at the referring line. Repeated validated located memberships each keep their own edge and referring source, even with the same source, relation and target (for example separate Posts deliverables on one channel or repeated references to the same canonical issue). The emitter marks only accepted row edges as `declared_membership`; ordinary authored header/relationship edges remain unmarked. Identical emission of the same located edge is idempotent, not a way to collapse different authored listings. Canonical external identity deduplication remains separate: each external endpoint is recorded once in the batch's `external_refs` and accepted once by the graph index. A row refused for a missing channel emits no relation, so list, backlink and calendar projections exclude it rather than inventing a channel; a valid header-present table with zero rows passes and emits nothing.

### Declared projections and opt-in Now

`otto.views` owns the bounded projections — `list`, grouped `backlinks` and `calendar` — and the opt-in Now. It reads the one bound batch (DS-2), the located rows (DS-3) and the `local:<name>` lookup (DS-6) read-only; it edits no declaration, located row or graph symbol, and a row the declared checks refuse reaches no projection. Workspace view factories build ordinary `View` values with `otto.views.list_view(workspace, name, target, kind, columns=..., order=..., date_field=..., unset=...)`, `backlinks_view(workspace, name, target, subject, rows=..., row_references=...)` and `calendar_view(workspace, name, target, kind=..., date_field=..., unset=...)` (or over located rows with `rows=` and `date_column=`); the structured forms `list_records(batch, kind, ...)`, `grouped_backlinks(batch, target, rows=..., row_references=...)` and `calendar_entries(items, date_of=..., batch=batch, ...)` return the located entries directly for a factory that renders its own bytes. Supply the canonical batch when structured calendar inputs include opted-in located rows; omitting it retains the standalone chronological primitive for context-free or legacy callers, not an authority for registered row eligibility. There is no expression or query language: columns select raw authored fields, and displayed cells keep their raw authored bytes.

Every projection matches subjects and targets by the canonical typed `RecordRef` — kind plus canonical ID — never by a bare ID string or a raw summary cell compared to `ref.id`. Two target kinds sharing one ID are distinct subjects: a relation or row reference to kind B's ID produces no list entry, backlink, count or calendar row for kind A's ID, and vice versa. A declared row reference (`otto.views.RowReference(column, target_kind, relation=None, role=None)`) resolves a typed `kind:id` cell to exactly that ref; a bare ID resolves only within its declared target kind, so it can never cross-match another kind.

Row backlinks stand independently of any owner-level edge. A located row referencing the target with no header edge to it still yields its own `BacklinkEntry` at the row's canonical source location (full path and row line, through DS-3's `LocatedRow`), grouped under the owning record's ref (`grouped_backlinks` returns owners in first-seen order, entries in input sequence). Multiple rows under one owner pointing at one target stay separate entries; they are never collapsed or deduplicated.

Order follows the declaration. `list_records` with an `order` source (a sequence of typed refs or records) emits listed entries in exactly that sequence — never re-sorted by canonical ID or raw date string — with unlisted entries keeping their underlying located sequence after them; with a `date_field` it orders chronologically instead. Ties under either source are stable in the underlying located sequence and every tied entry is retained. Chronological order (`calendar_entries`, `calendar_view`, a date-ordered list, and later milestones) uses the one normalized key `otto.views.chronological_key`: zoned values by absolute instant with the offset or IANA zone resolved (so `09:00+02:00`, that is `07:00Z`, precedes `08:30Z` although lexical order reverses), date-only values by calendar date anchored to 00:00 UTC for mixed zoned/date-only comparison only, valid unset values (the declared unset word, or an empty occurrence the declaration permits) after every set value with tied unset entries retaining tie order, and raw authored values still displayed. Lexical string order and the host timezone are never used, and unset is never coerced to an invented instant. A blank or otherwise invalid required date is a located refusal at the record field or row line, never an unset projection entry.

The default Now is unchanged: a README `now` block still renders project records whose status word is exactly `active`, byte for byte as before, and declaring lifecycle categories alone does not alter it. A workspace opts in to the lifecycle Now by carrying a separate `now-lifecycle` block marker pair in its README; `otto.views.render_now_lifecycle(workspace, root)` then lists, under `### Active`, every record of any kind declaring lifecycle categories (the DS-2 surface, read read-only) whose declared category is `active`, in declared kind order then source path, with open decisions still drawn from project packs. The two blocks are independent views (`now` and `now-lifecycle`); carrying only the default block leaves every existing byte unchanged, which keeps all 17 Marketing views (16 custom plus the default Now) byte-identical.

### Declared milestones and readiness

`otto.milestones` owns declared milestones: a `MilestoneTable` declares one keyed milestone table on records of an owning kind, declared in Python beside the workspace's other declarations (like `DeclaredTable`); DS-7 adds no `otto.toml` key and no record kind. The declaration names the exact header and the column roles — `key_column` (default `Milestone`), `outcome_column`, `type_column`, `state_column`, `due_column`, `prerequisites_column` and `evidence_column` (each optional except key and state) — plus `categories`, the authored state word to shared-category map (waiting, active, blocked, done, cancelled), an optional closed `types` vocabulary for the type column, the declared `unset` word and `allow_empty_due` for the due column, and the DS-3 selector keys (`document`, `heading`, `match`, `layout`, `leading_token`, `holder_column`). `otto.milestones.read_milestones(workspace, batch, tables)` reads every milestone through the one DS-3 selector on the bound batch, so a milestone's identity is its owning typed `RecordRef`, the logical table and its row key (`MilestoneIdentity`), and its row carries the selector's canonical source location. Authored state words outside `categories`, types outside `types` (or a blank type where the column is declared), and due values that are neither valid dates nor a valid unset occurrence (the declared unset word, or a blank cell only where `allow_empty_due` permits) are located refusals at the milestone row, as are duplicate milestone identities.

Prerequisites are authored in the prerequisites column as a comma- or semicolon-separated list: a bare key names a milestone in the same table, `owner-id:key` names one owned by another record, and `kind:owner-id:key` names it by its typed owner. An unknown, malformed or ambiguous (owner ID shared by two read owners) reference is refused at the referring row naming the authored token, and a prerequisite cycle — including a milestone depending on itself — is refused naming the cycle route reached from a cycle member's row. The evidence column is carried through as authored evidence; it is never itself a completion claim, and readiness is never inferred from it.

`otto.milestones.assess_milestones(milestones, *, as_of)` derives readiness and due/overdue from the read milestones and the explicit `as_of` value alone. `as_of` is a required argument — a date-only value or a zoned datetime — validated at the call (an empty, unset-word or otherwise invalid as-of is refused); no wall clock is ever read, and the same milestones at the same as-of always assess the same way. Status is derived, never stored: a milestone whose own category is cancelled, blocked or done reports that category (`cancelled`, `blocked`, `done`); a waiting- or active-category milestone is `ready` when every prerequisite's category is done and `waiting` otherwise — a cancelled or blocked prerequisite therefore never satisfies a dependent, and a milestone's own blocked state is never overridden by satisfied prerequisites. Readiness is information, not authority. Assessments return in chronological order on DS-5's one normalized axis (`otto.views.chronological_key`, consumed read-only — no second lexical ordering and no host timezone): zoned due and as-of values compare by absolute instant, so lexical reversal (09:00 at +02:00 against 08:30Z) cannot invert due or overdue, and date-only values compare by calendar date anchored to 00:00 UTC for mixed zoned/date-only comparison only, with raw authored values retained for display. A milestone is due when its set due key is at or before the as-of key and overdue when that key is strictly before the as-of key and its category is neither done nor cancelled; a valid unset due value is undated — ordered after every set value, never due and never overdue at any as-of — while tied due values retain the milestones' located sequence with every tied milestone kept. `otto.milestones.milestone_view(workspace, name, target, tables, *, as_of, region=None)` declares a generated `View` of those assessments (due value, typed identity, outcome, derived status and due/overdue flag per milestone) beside the DS-5 projection factories; its as-of is fixed and validated at declaration, so regenerating an unchanged workspace is byte-identical until the declaration changes.

### Generated grammar tables

These tables are generated from `otto.declarations.WORKSPACE`, the one structural
`otto.toml` walker. `otto docs grammar --write` regenerates them and `otto docs
grammar --check` refuses a stale block, so the grammar is data and this block is
never hand-edited.

<!-- block:otto-toml-grammar:start -->
<!-- Generated from otto.declarations.WORKSPACE by `otto docs grammar --write`; edit the grammar, not this block. -->

**`otto.toml`**

| Key | Kind | Required |
| --- | --- | --- |
| `version` | integer | yes |
| `otto` | table | no |
| `workspace` | table | yes |
| `paths` | any | no |
| `ids` | table | no |
| `record_kinds` | array of tables | no |
| `kinds` | table | no |
| `relation_kinds` | array of tables | no |
| `adapters` | table | no |
| `checks` | table | no |
| `views` | table | no |
| `transitions` | table | no |
| `skills` | table | no |
| `link_anchors` | table | no |
| `issues` | table | no |
| `boards` | table | no |
| `check_policies` | any | no |
| `guidance` | table | no |
| `delivery` | table | no |
| `dispatch` | table | no |
| `organisation` | any | no |
| `runtime` | any | no |
| `orchestration` | any | no |
| `repos` | any | no |
| `role` | any | no |
| `bindings` | any | no |
| `contribution` | any | no |

**`otto`**

| Key | Kind | Required |
| --- | --- | --- |
| `commit` | string | no |
| `tag` | string | no |

**`workspace`**

| Key | Kind | Required |
| --- | --- | --- |
| `name` | string | yes |
| `skill_namespace` | string | no |

**`ids`**

| Key | Kind | Required |
| --- | --- | --- |
| `*` (any key) | table | no |

**`ids.*`**

| Key | Kind | Required |
| --- | --- | --- |
| `policy` | string | yes |
| `source` | string | yes |
| `pattern` | string | no |

**`record_kinds`**

| Key | Kind | Required |
| --- | --- | --- |
| `name` | string | yes |
| `root` | string | yes |
| `files` | array of strings | yes |
| `reader` | string | yes |
| `pack` | boolean | no |
| `fields` | any | no |
| `unset` | boolean | no |

**`kinds`**

| Key | Kind | Required |
| --- | --- | --- |
| `*` (any key) | table | no |

**`kinds.*`**

| Key | Kind | Required |
| --- | --- | --- |
| `name` | string | no |
| `files` | array of strings | no |
| `folder` | string | no |
| `pack` | string | no |
| `fields` | any | no |
| `identity` | any | no |

**`relation_kinds`**

| Key | Kind | Required |
| --- | --- | --- |
| `name` | string | yes |
| `sources` | array of strings | yes |
| `targets` | array of strings | yes |
| `roles` | array of strings | no |
| `per_source` | string | no |
| `per_target` | string | no |

**`adapters`**

| Key | Kind | Required |
| --- | --- | --- |
| `module` | string | no |
| `tables` | string | no |
| `config` | any | no |

**`checks`**

| Key | Kind | Required |
| --- | --- | --- |
| `register` | string | no |

**`views`**

| Key | Kind | Required |
| --- | --- | --- |
| `register` | string | no |
| `marker_prefix` | string | no |
| `hint` | string | no |

**`transitions`**

| Key | Kind | Required |
| --- | --- | --- |
| `directory` | string | no |
| `rules` | string | no |
| `register` | array of strings | no |

**`skills`**

| Key | Kind | Required |
| --- | --- | --- |
| `*` (any key) | any | no |

**`link_anchors`**

| Key | Kind | Required |
| --- | --- | --- |
| `target_pattern` | string | no |

**`issues`**

| Key | Kind | Required |
| --- | --- | --- |
| `types` | table | no |

**`issues.types`**

| Key | Kind | Required |
| --- | --- | --- |
| `*` (any key) | string | no |

**`boards`**

| Key | Kind | Required |
| --- | --- | --- |
| `types` | table | no |

**`boards.types`**

| Key | Kind | Required |
| --- | --- | --- |
| `*` (any key) | string | no |

**`guidance`**

| Key | Kind | Required |
| --- | --- | --- |
| `replacements` | table | no |
| `overlays` | any | no |

**`guidance.replacements`**

| Key | Kind | Required |
| --- | --- | --- |
| `*` (any key) | string | no |

**`delivery`**

| Key | Kind | Required |
| --- | --- | --- |
| `planning_origins` | array of strings | no |
| `planning_ref` | string | no |

**`dispatch`**

| Key | Kind | Required |
| --- | --- | --- |
| `manifest` | string | no |

<!-- block:otto-toml-grammar:end -->

## 4. Trusted adapter and registration boundary

`[adapters]` has required `module` (one root-relative `.py` file) and optional `records` (an export name). The module is loaded once from that exact contained path. No package search, remote import target, expression, callable argument string or entry-point discovery is encoded in TOML. The module and its imports execute as trusted workspace code; containment is a source-identity rule, not a sandbox.

The records export is required if any kind has `reader = "adapter"`. It is called once with the loaded workspace context and returns an in-memory `RecordBatch(records, relationships)` covering those kinds. It may call existing workspace readers. Generic readers contribute their own batches, and Otto combines all batches before checking endpoint existence. At the ordinary `adapters.records` return boundary, every relationship must have `declared_membership` equal to the exact Boolean `False` (its default). Otto refuses the reserved marker at that boundary, even without opted-in tables; a raw adapter cannot select the graph's exceptional membership identity. Only validated declared-table emission sets it after ordinary loading. This is a return-contract check, not an arbitrary Python sandbox; explicit low-level graph fixtures remain supported. Adapter code must not return records assigned to a generic reader, introduce undeclared kinds, silently suppress invalid authored records, or add implicit edges. Reading remains read-only by contract; this is not enforced isolation of arbitrary Python.

The public data boundary is:

| Value | Required information |
| --- | --- |
| Workspace context | Resolved root; validated immutable configuration; declaration source map; sorted source paths per kind |
| `Record` | `ref: RecordRef`, canonical `source: SourceLocation`, optional `title` and `status`, ordinary field values and their source locations |
| `SourceLocation` | Root-relative `path` and positive 1-based `line`; optional anchor for embedded records |
| `RecordBatch` | Ordered records and relationships; no persistent registry |
| `Relationship` | Existing `source, kind, target, role, source_path` plus positive `source_line` for authored edges |

Generic readers always supply a title; an adapter may omit a title absent from the canonical source, as with Dev's frozen issue rows. Record locations must belong to the kind's discovered source files, and relation provenance to a discovered source file of some kind. Lines must be within that file's actual line range.

Low-level compatibility constructors used by Plan 72's in-memory unit fixtures may leave line metadata absent. A loaded workspace may not: missing/invalid adapter locations produce a registration error at the `adapters.records` declaration, never fabricated `:1` evidence. A missing-edge diagnostic uses the source/target record's declaration line because no edge line exists.

`checks.register` and `views.register` are bare export names in this same module. A missing module/export, non-callable export, exception during loading, or wrong return shape fails closed at its declaration. Factories receive the workspace context:

- The check factory returns an ordered tuple of the existing `Check(id, trigger, description, run)` values. `run(Context) -> list[str]` keeps its current API, including `root, base, event, body_file`. Closures can retain the validated workspace snapshot.
- The view factory returns `(tuple[View, ...], list[str])`, matching Dev's existing composition/preflight shape. All preflight errors must be reported before any output write.

Otto's fixed generic check order is `markdown-links`, `link-anchors`, `pack-shape`, `relationship-validity`, `pipeline-conformance`, `skill-packages-current`, `generated-views`, `model-routing`, followed by local registrations in their declared factory order. A registry assembled with declared tables inserts `declared-tables` immediately after `relationship-validity` (see Declared checks and validated row emission); without supplied declarations the order is unchanged. Each check runs only with its necessary context; `pack-shape` always validates explicit template opt-ins, and uses `base` to identify new common packs/downgrades. Empty inventories pass. No registration can replace or disable a generic check. Duplicate IDs, including collisions with generic IDs, fail; Dev's additional checks therefore have `dev-` IDs.

`otto list` reports the assembled IDs, triggers and descriptions. `otto check` keeps the injectable runner's `always`/`pr` semantics and `ERROR <check-id>: <message>` rendering. A PR-context check needs `--base` and exactly one of `--event` or `--body-file` together. Core conformance is `always`. A missing registration never means an empty successful check.

Dev's existing `astrid_dev.py` wrapper retains its own exact 23-entry registry and legacy dispatch/output. Its domain checks call Otto's mechanisms as needed; the new Otto CLI need not masquerade as that wrapper. The adapter's `dev-record-contracts` check invokes the retained Dev domain rules, and `dev-project-addresses` owns the enabler/ordinary-project exception described in section 8. Registration data does not move those policies into Otto.

The `View` contract retains name, source patterns, target, render callable and optional string region. A region is a string or absent, never boolean `true`. `views.marker_prefix` is optional; absent passes `None` for the plain generated marker. Dev passes its exact existing prefix. `views.hint` is optional, default `"regenerate the view"`. Dev keeps its own legacy diagnostic presentation where byte parity requires it. Adapter-local index preflight, shared-block discovery and root allow/deny rules stay Python, not new TOML features.

### Named local functions: `local:<name>`

Where a rule or view step is genuinely local policy, a declaration names a function in the workspace module with a value of the exact form `local:<name>`, for example `check = "local:exact_approval"`. The name after `local:` must be one bare identifier (not a keyword). It resolves only the named bare callable export of the already-loaded workspace module (`adapters.module`); the hook value is never evaluated as code and no module is imported from it. Qualified names (`local:module.function`), calls, attribute access and every other expression-shaped value are refused, as are a missing prefix, an empty name and surrounding whitespace. Resolution goes through the public `Workspace.local_hook(value, declaration=...)` (with `otto.config.parse_local_hook(value)` for the pure form check); declaring surfaces in checks, columns and views call that lookup with their own declaration location and then call the returned callable with the arguments that surface defines. No surface resolves workspace-module attributes directly, and no product stub stands in for a hook: a missing or non-callable export, an invalid name, or a workspace with no loaded module fails closed with a located refusal at the declaration and never silently passes or is skipped. An invalid hook therefore aborts the declaring check, column or view rather than yielding an empty result.

Workspace code uses public Otto functions only — the loaded workspace, its bound records and graph, and the public readers and check/view helpers — and imports no private (underscore-named) Otto helper. Named local policy stays visible in the workspace module under its declared reason (for example Marketing's exact-version approval); common shape moves to declarations, and a new common type still needs a witnessed use in two workspaces before it stops being a named local function.

## 5. Pipeline declarations

One `<paths.pipelines>/<id>.toml` contains `version`, `id`, `stages` and `links`. The declared ID must match the filename stem and be unique in the workspace. A chain has at least two stages and exactly one link connecting each adjacent pair. Stage IDs are unique; a kind may occur at more than one stage. This is an ordered chain, not a branching program. Multiple pipelines can refer to the same records and edges.

### Stage and link fields

Each `[[stages]]` has `id`, a nonempty unique `kinds` array, optional `optional` (false by default), and optional nonempty unique `statuses` array. Kinds must be declared. Statuses are exact strings, not a lifecycle or transition table. An omitted status list imposes no status constraint.

Each `[[links]]` has `relation`, `from` and `to` naming adjacent stage IDs, optional `per_source`/`per_target`, and optional `by_role` with the same structure as relation-kind rules. `from` is the **authored relation source**, even when the display chain goes in the opposite direction. For Dev the display order is goal, gap, project, release, while the arrows are gap -> goal, project -> gap and release -> project.

The stage kind sets must be subsets of the relation's respective allowed endpoints. A link's role keys must be allowed by its relation. Repeated links for the same adjacent pair, missing pairs, nonadjacent links, unknown stages/relations, and an empty chain fail. Pipeline constraints add to global relation constraints; they never override or relax global rules. Reject an impossible intersection of bounds.

### Membership, degree and optional stages

The population of a stage is every loaded record of its allowed kinds. There is no membership flag, query expression, status-based exclusion, copied owner, or second task list. Thus a Marketing project with no `serves` edge still belongs to the project stage and can fail the required goal rule. Status restrictions are validations, not filters that make bad records disappear.

Each link examines every edge of its named relation. An edge that does not match the declared source/target stage kinds is a pipeline endpoint violation, even if the more general relation declaration permits it. Each endpoint's degree is counted over its stage population, including records with zero links. A different semantic use needs a different relation kind; v0 has no subgraph selector. A campaign may later track issues with another declared relation, without changing Otto.

The five constraints have these precise meanings:

1. **Cardinality at both ends.** Per-source and per-target bounds, for totals and declared roles, apply independently to the distinct edge set.
2. **Required and optional stages.** A required stage keeps the configured lower bounds on links that count its records. An optional stage lowers those **pipeline** lower bounds to zero. It changes neither upper bounds nor global relation rules. This is a structural absence rule, not permission to omit a declaration or to ignore malformed records.
3. **Primary/supporting roles.** Allowed roles come from the relation, and `by_role` constrains their counts at either end. A second primary can fail even when the total number of links is allowed.
4. **Allowed kinds.** Relation endpoints and stage-kind subsets are both checked; no silent dropping or coercion of wrong-kind edges.
5. **Allowed statuses.** Every stage record must have one of the listed statuses when a list is present. Missing status fails at the record declaration; a wrong value fails at its authored status field. No list means no new restriction, as needed for Dev.

For a link from A to B, making **B** optional relaxes `per_source` and its per-source role lower bounds (A counts B neighbors). Making **A** optional relaxes `per_target` and its per-target role lower bounds (B counts A neighbors). A present optional campaign can still be required to name a project; an ordinary project need not have a campaign.

An optional stage is incompatible with a facing `exactly-one` bound: reject the declaration instead of silently changing it to `at-most-one`. This applies to the corresponding total and role bounds. A global positive lower bound facing an optional stage is also a contradiction because a pipeline cannot relax the global rule. A facing pipeline `one-or-more` becomes zero-or-more when optional and keeps its lower bound when required.

**There is no hidden lower bound.** `optional = false` plus `any` does not make every project belong to a release or require every goal to have a gap. Required stages must be present in a complete traversal result; graph validity still uses the explicitly declared degree bounds. When a missing neighbor violates a positive lower bound, report the required-stage absence; when an upper bound is exceeded, report cardinality. Both are the same counted data, not two inconsistent validators.

The Dev adapter validates all non-enabler primary-address rules separately. Its delivery pipeline leaves `addresses` degree unrestricted so it does not invent a predicate language or reject valid enablers. A delivery path still needs actual goal/gap/project/release edges before the compatibility wrapper prints it.

### Deterministic read-only queries

`otto pipeline list` prints one pipeline ID per line, sorted lexicographically. An empty inventory prints nothing and exits 0.

`otto pipeline show <pipeline-id> <record-id>` accepts a typed `kind:id`, or an unqualified ID only when unique across the pipeline's kinds. Unknown pipeline is a declaration/usage error, exit 1. Unknown record prints `Unknown record <record-id>` and exits 0; an ambiguous unqualified ID names the candidates and exits 1. Dev's wrapper continues to print nothing and exit 0 for an unknown goal or issue.

Traversal follows declared stage order in either direction from the queried record, respecting each authored relation direction. It emits each distinct complete path containing that record once, ordered lexicographically by its stage-slot references and edge role/kind tuples. A missing optional end stage is rendered `<stage-id>=-`. Missing required slots produce no complete row. Optional interior stages do not invent bypass edges: a path cannot jump a missing middle record. Partial adjacency can still be inspected by the index's incoming/outgoing API.

The generic row format is `<stage-id>=<kind:id> -> <stage-id>=<kind:id>`, one slot per stage; noninitial present slots append `(<relation>, <role>)` for their joining edge, regardless of authored direction. Optional empty slots append no edge text. Example: `goal=goal:clear-example -> project=project:launch-note (serves, primary) -> campaign=-`. Records or edges reached through more than one path are not duplicated in storage.

The traversal tracks `(stage position, RecordRef)` on the current path and never recurses into an already visited state; it deduplicates final paths, not globally visited records. This preserves converging paths and terminates even when record kinds repeat and authored relationships form a cycle. Finite stage count also bounds depth. It never modifies graph, files or status. Removing a pipeline deletes only that declaration's conformance/traversal, not records, edges, other pipelines, or global relation checks.

## 6. Source locations and diagnostic ownership

TOML syntax/values are parsed by `tomllib`. The loader must retain a source map keyed by full table/key path **and array-table occurrence**, so repeated `[[links]]` do not all point at the first link. Semantic errors name the offending key line; a missing key names its containing table's header line. Syntax errors use the parser's actual line. Do not search for a value's first text occurrence or attach line 1 to every error.

Generic record readers retain the first H1/identity location, status/template field locations, and exact relationship table row lines. Dev adapters obtain offsets from their canonical source: embedded goal heading, gap metadata line, project header link, release membership bullet, frozen issue row. Missing required edges point to their record declaration; excess edges point to the first excess edge in authored source order and include the relevant reference/count in the message.

New checker diagnostics have `<relative-path>:<line>: <message>`, within the existing runner's check prefix. Sort diagnostics by path, line, then message within each check; check order remains registration order. Invalid configuration stops dependent loaders; invalid graph stops pipeline traversal. Independent domain checks may still report their own errors. Missing-edge diagnostics must not be emitted from a partially loaded graph. When zero total neighbors violates a required-stage minimum, emit that absence once rather than cascading missing-role errors for the same endpoint/link. A missing root-level TOML key may correctly point to the document's first line; this is a scope location, not an invented record location.

Plan 72's structural message text remains unchanged, with location added separately for the Otto CLI. In particular:

| Condition | Preserved message body |
| --- | --- |
| Duplicate record | `duplicate record identity` |
| Unknown record kind | `unknown record kind: '<kind>'` |
| Unknown edge endpoint | `<path>: <relation> names unknown <kind:id>` |
| Wrong endpoint pair | `<relation> requires <source-kind> -> <target-kind>, got <actual-source> -> <actual-target>` |
| Invalid role | `<relation>: invalid role '<role>'` |
| Duplicate/conflicting edge | `<path>: duplicate or contradictory <relation> <source> -> <target>` |
| Primary count | `<ref>: expected one primary <relation> relationship, found <n>` |
| Enabler with addresses | `<path>: enabler <project-ref> cannot declare addresses` |

A legacy body that already contains a path keeps that body; the location wrapper does not rewrite its wording. Dev's legacy CLI retains its old formatting and byte output. New location-aware diagnostics are an Otto entry-point feature, not permission to alter the Dev golden fixture.

## 7. Project template manifests

`**Template:** <name>` is one optional, unquoted single-line field in the project document's live header, before its first real H2. Absent means `standard`. A duplicate, empty, body-only, unknown, or fence-only header selector fails. A selector inside a fenced header example is not a live opt-in and must be reported rather than silently downgrading to standard. Examples in later body sections do not select a template.

Otto ships `templates/standard/template.toml`, `templates/loop/template.toml` and `templates/release-train/template.toml`. A workspace adds `<paths.templates>/<name>/template.toml`. Name must equal its immediate parent directory; no deeper template nesting, inheritance, includes, variable interpolation, parent templates or override precedence. Duplicate names across package/workspace inventories fail. Existing built-in names are not overridden; the workspace's `pack_templates` customizes the common pack once.

Every manifest contains `version`, `name`, `workstream` and optional `documents` (default `[]`):

| Key | Contract |
| --- | --- |
| `workstream` | Root-relative Markdown path with optional `#anchor`; relative to the package root for a package manifest, workspace root for a workspace manifest |
| `documents` | Array of additive document requirements |
| `documents[].path` | Unique pack-relative file path; cannot collide with `plan.md`, `inputs.md` or `tasks.md` |
| `documents[].source` | File path relative to the manifest directory, used as the new-document example; containment required |
| `documents[].headings` | Nonempty array of unique required H2 headings, in order; extra headings are allowed |
| `documents[].task_reference_field` | Optional bold header field whose value names a real standing task in this pack's `tasks.md`. Such a document covers one task: each optional `<stem>-<name>` sibling with the same suffix must meet the same requirement and name a different task |

The referenced workstream and optional anchor must exist when the manifest is loaded; its selection never authorizes execution. The source document must exist and satisfy its declared heading shape. There is no mandatory content assertion about baseline results: a draft may say its baseline is pending.

Common pack shape comes from `plan.md` and `inputs.md` H2 headings and the first `tasks.md` table header in the configured common templates, as in Plan 48. A manifest is **one additive level** on that common pack. The standard manifest has no additional documents. The loop manifest adds `rounds.md` with `Baseline`, `Method`, `Stop rule`, `Rounds` and `task_reference_field = "Standing task"`. The field is authored in `rounds.md` as, for example, `**Standing task:** LOOP-1`. The value must be an actual unique task ID in this pack, not a generic word like “loop”. A project with another loop adds `rounds-<name>.md` beside `rounds.md`. Only `rounds.md` is required and created. Order between loops is the task table's `Depends on`. The release-train manifest adds `manifest.md` with `Frozen`, `Repositories`, `Readiness`, `Chokepoints` and `Approval`; a project selects it deliberately with `**Template:** release-train`, nothing selects it by default, and a project that selects another template or none is unchanged.

The generic task reference reader takes the first token of the first cell of a live tasks-table data row, allowing an enclosing code or bold span; IDs match `[A-Za-z][A-Za-z0-9]*(?:[.-][A-Za-z0-9]+)*`. It ignores fenced examples and header/separator rows. An adapter can retain a stricter existing task parser, but cannot satisfy a reference with a nonexistent row. The loop reference accommodates Dev's actual `SL-4` (Plan 77) and `ER-L` (Plan 94) without renaming their tasks or putting project-specific IDs in the common manifest.

The `research` example adds `findings.md` and a local research workstream, without a new Otto feature. Its headings serve the third-template acceptance fixture. Template additions do not introduce record kinds or duplicate project status/tasks.

### Existing packs and downgrade detection

For Dev, common-pack shape checks remain on **new packs relative to the supplied Git base**, retaining Plan 48's rename-aware gate. Every explicit `Template` opt-in is checked against the selected manifest regardless of pack age. Existing packs with no selector remain standard and are not retroactively rejected by newly added common headings. A new fixture workspace is checked with a base/new-pack set supplied by its harness; no private persistent adoption ledger is introduced.

With a base supplied, compare the same stable project identity at base and head. Removing an explicit old nonstandard selector reports `explicit Template field removed from <ref>; write **Template:** standard to select standard deliberately`. Renames do not evade this comparison. An explicit change to another known template, including standard, selects and fully validates that template and its common pack; it does not delete former extra documents. There is no migration approval language or hidden adoption ledger in Otto. The ordinary workspace review can assess the explicit authored change.

Without a base, a snapshot cannot prove that a selector was deleted. It validates current explicit selections and reports no historical claim. PR checks must supply the base to prove downgrade detection; unavailable base fails the PR-context check. This is why a hand-edited historical pack is not silently certified as an unchanged standard pack.

OT-20 opts in only the named real loop plans. It may add missing headings/reference fields that link existing evidence; it must not invent rounds, measurements, completed baselines or task IDs. Plan 89 requires its own release Lead's go; Plans 87/88 and all other standard packs do not opt in automatically.

## 8. Exact Dev mapping and parity boundary

The following accounts for every Plan 72 kind/relation literal and domain cardinality rule; none is left implicit.

| Existing literal/rule | Contract home |
| --- | --- |
| `RECORD_KINDS = {goal, gap, project, release, issue}` | Exactly five `record_kinds` entries in the Dev example |
| `measures = (gap, goal, {primary, supporting})` | Dev `relation_kinds.measures` endpoints/roles |
| `addresses = (project, gap, {primary, supporting})` | Dev `relation_kinds.addresses` endpoints/roles |
| `includes = (release, project, {included})` | Dev `relation_kinds.includes` |
| `listed-in = (issue, release, {frozen})` | Dev `relation_kinds.listed-in` |
| Exactly one primary `measures` per gap | `measures.by_role.primary.per_source = "exactly-one"` globally; supporting and incoming degree remain any |
| Exactly one primary `addresses` per non-enabler project | Named adapter check `dev-project-addresses`: ordinary-project primary count, using canonical `plan_gap_links`; the global declaration stays any to permit enablers |
| Enablers declare no `addresses` | The same `dev-project-addresses` rule rejects every addresses edge from an explicitly validated enabler |
| Enabler set contains only existing projects | The same adapter rule, retaining `foundational enabler must be an existing project` |
| Primary/supporting cannot duplicate an edge | Otto's role-independent edge identity |
| No release-membership lower bound in this graph | `includes` and `listed-in` total/role bounds are any; pipeline declarations add no minimum |

`dev-project-addresses` uses the explicit `**Vision role:** Foundational enabler` or `Communication enabler` grammar. Lack of edges is never evidence of an enabler. The canonical parser still requires exactly one Vision gaps/role declaration, a primary first linked gap, no duplicate/contradictory roles, and existing canonical target hrefs. These are not recreated as generic TOML predicates.

| Dev kind | Stable identity and retained adapter |
| --- | --- |
| goal | `pillar:<subject-stem>/<goal-id>` or `principle:<subject-stem>/<goal-id>`; `vision_subject.parse_subject` |
| gap | `XX-NNN` from canonical filename, matching title; `gap_relationships` metadata and primary-goal parser |
| project | Numeric folder prefix verbatim; `project_contract.project_number` and `plan_gap_links` |
| release | Numeric filename stem matching release heading/field; `records.release_brief` |
| issue | Decimal issue number, emitted only from frozen release rows; `records.release_issue_block` |

The Dev adapter retains root/source containment checks; duplicate gap/project source checks; real canonical href matching; release folder/membership validation; and frozen-vs-draft issue semantics. A project marked done never implies release membership or gap closure. No live GitHub result is promoted into an authored relation. Dev stages omit status lists because `load_delivery` currently imposes none.

The two declarations are `delivery` (goal, gap, project, release) and `issue` (issue, release). The old `DeliveryPath` projection and wrappers preserve:

```text
Validated <N> records and <M> typed relationships
goal:<id> -> gap:<id> (<role>) -> project:<id> (<role>) -> release:<id>
issue:<id> -> release:<id>
ERROR project delivery: <message>
```

The complete-path wrapper emits no partial release-less row, even though such records are valid. Generic Otto query text in section 5 is separate. The wrapper must not change lexicographic order, duplicate/converging path behavior, or empty-output semantics.

OT-1 records check counts and a full suite, but explicitly lacks real goal/issue output hashes. Do not invent them. Preserve its existing fixture tests and exact check result as the stated oracle; the orchestrator can add a real source query hash if it establishes one. Public vision JSON and skill-tree hash use the exact OT-1 revision/input controls.

## 9. Synthetic Marketing shape

The example uses only invented entities and the namespace `demo-marketing-`. All five kinds use slug IDs: goal, project, campaign, issue, idea. Goals are embedded in synthetic `strategy.md` and use a local reader; projects/campaigns/issues use bold headers, and ideas demonstrate the existing narrow frontmatter reader. Ordinary knowledge documents are not record kinds.

The synthetic goal reader reads one live `## Goals` table with header `| ID | Goal |`. Each unique slug in ID creates one goal, the Goal cell is its title, and the row supplies its source line; no relations or statuses are inferred. `register_checks` supplies `example-title-length`, an `always` check requiring each project title to be at most 80 characters. `register_views` supplies `project-catalog`, a sorted project-ID/title table at `projects/index.md`. OT-14 also supplies one `skill: true` draft-note workstream under `agent/shared/workstreams/` with the existing required headings. These are local demonstration policies, not Otto defaults.

Relations are:

| Relation | Endpoints | Roles and global degree |
| --- | --- | --- |
| `serves` | project -> goal | primary/supporting; any globally, so the strategy pipeline owns required goal membership |
| `includes` | campaign -> project | included; any globally |
| `routes-to` | issue or idea -> project | primary/supporting; any globally |

`strategy` requires each project to serve one primary goal and permits supporting goals. A campaign, when present, includes one or more projects. Campaign is optional for a project and its facing pipeline lower bound relaxes to zero. `intake` allows an issue or idea to remain unassigned; if assigned, at most one project is primary and any number supporting. Project membership in both pipelines is one record and one task list.

The later positive corpus has `goal:clear-example`, standard `project:launch-note`, loop `project:try-message`, ungrouped `project:standalone-note`, optional `campaign:sample-week`, `issue:clarify-heading` and `idea:short-example`. Each project serves the goal, the campaign includes the first two, the issue routes to launch-note, and the idea may remain unassigned. “Ungrouped” means no campaign, not a missing required goal. All sample project statuses are `queued`; the strategy project stage permits the six existing default lifecycle names. No stage changes them.

This corpus supplies an optional campaign, a zero-degree intake record, a multi-kind stage, an allowed-status rule, roles, both directions of cardinality, two project templates and the research-template extension. No additional facility is justified by a hypothetical third production consumer.

## 10. Module and function map

This map covers every top-level function/class in the eleven required source modules. Methods follow their owning class unless separately named. “Split” means one mechanism in Otto plus the existing domain wrapper/policy in Dev, not two diverging generic copies. No Python is changed by OT-4.

### Markdown, Git and records

| Source | Move to Otto | Stay in Dev / split detail |
| --- | --- | --- |
| `document_structure.py` | Entire module into `otto/markdown.py`: `_heading_spans, headings, markdown_heading_anchors, ordered_heading_error, frontmatter, section, ordered_bold_fields` | Caller-owned required labels/headings remain local data |
| `records.py` generic readers | `read_text, _search, _finditer, heading, heading_present, section_after_match, matching_sections, field_match, named_field_matches, key_value_lines, split_table_row, is_placeholder` -> `otto/markdown.py` | Placeholder token sets remain Dev/test data; no Dev constants in Otto |
| `records.section` | Same body as `otto.markdown.section_by_heading` | Dev aliases it back to `section`; `document_structure.section` keeps Otto's `section` name, per OT-5 decision |
| `records.py` Git helpers | `git_result, git_output, git_show` -> `otto/git.py` | Existing failure/missing-blob behavior retained |
| `records.py` domain readers | None of `project_fields, release_issue_block, release_branch_errors, active_plan_errors, release_fix_issue_errors, release_brief, priority_order, projects` becomes generic policy | All remain Dev, calling Otto readers/resolver. `projects` replaces path discovery/identity literals with configuration while retaining catalog order and output |
| `records.py` constants | Only mechanism regexes used by moved helpers move with them | `PLAN_CELL`, all `PLACEHOLDERS_*`, `PROJECT_FIELDS`, `RELEASE_*`, `ISSUE_*` and `BRANCH_*` stay with their Dev consumers |

### Lifecycle and relationships

| Source | Disposition |
| --- | --- |
| `lifecycle.py` | Entire passive module -> `otto/lifecycle.py` under OT-5: `Status, names, terminal, phrase, route_pattern, requiring, definitions`; `STATUSES, NAMED_OWNER, COMPLETION_ASSESSMENT, NEEDS` are the existing **default** vocabulary. Dev imports it unchanged. Stage lists are explicit constraints; they neither execute these needs nor introduce transition APIs |
| `relationships.RelationshipError` | Otto exception |
| `relationships.RecordRef` (`__post_init__, __str__`) | Otto immutable typed identity; kind membership comes from configuration |
| `relationships.Relationship` (`__post_init__, identity`) | Otto configured endpoint/role/provenance validation, role-independent identity, added authored source line |
| `relationships.RelationshipIndex` (`__init__, outgoing, incoming`) | Split: immutable sorted index, duplicate/existence validation and queries in Otto; configured degree checks generic; enabler-specific policy in Dev |
| `relationships.RECORD_KINDS, RELATION_KINDS` | Deleted as generic literals, represented by Dev declaration data |

### Check registry and command dispatch

| Source symbols | Disposition |
| --- | --- |
| `checks.Context, Check, _body` | Otto contracts/body helper |
| `checks._markdown_links, _link_anchors` | Split: generic link/anchor mechanism in Otto; Dev mandatory source list, catalog gate and anchor target regex in Dev. Otto anchor `target_pattern=None` means all relative Markdown targets |
| `checks._workstream_structure, _generated_views` | Split: call Otto document/view mechanisms; retain Dev index/routing policy, duplicate-diagnostic suppression, trigger and legacy hint wording |
| `checks._pack_shape_impl, _pack_shape` | Split: generic manifest/common-shape mechanism; Dev new-pack gate, planning-label ownership and legacy diagnostics |
| `checks._catalog, _catalog_ready, _unique_project_numbers, _release_documents, _active_plans_in_releases, _strategy_consistency, _catalog_paths, _gap_structure, _plan_files, _subjects, _obsolete_sources, _canonical_principles, _obsolete_templates, _ledger, _public_vision` | Stay Dev |
| `checks._completion_impl, _boundary_impl, _planning_impl, _completion, _boundary, _planning, _project_delivery` | Stay Dev; these are domain/gate wrappers, not Otto defaults |
| `checks.REGISTRY` | Stay Dev, exact order/descriptions/gates; adapter registers additional checks separately |
| `astrid_dev.main` | Split: injectable list/check parser, selection, Context construction and runner -> `otto/checks.py`; Dev keeps release dispatch, legacy `sync`, skill/view dispatch and registry. OT-13 wires Otto CLI to the new config. `ROOT` remains a Dev wrapper default |

The retained registry order is `plan-catalog, unique-project-numbers, release-documents, active-plans-in-releases, strategy-consistency, catalog-paths, gap-structure, plan-files, subjects, obsolete-sources, canonical-principles, obsolete-templates, ledger, markdown-links, link-anchors, public-vision-content, workstream-structure, project-delivery, generated-views, completion-assessment, gap-boundary-assessment, project-planning-evidence, pack-shape`. This list is a parity inventory, not an Otto registration literal.

### Views

| Source symbols | Disposition |
| --- | --- |
| `View, _index_parts, _with_marker, expected, touched, check_view, check, sync` | Otto engine; explicit declarations, marker prefix and hint parameters; string/absent region, no boolean compatibility |
| `rebase_links, _blank_fences, _block_regions, _owner_body, _render_block` | Otto generic marker/link helpers |
| `block_views` | Stay Dev, including tracked-file discovery, allowed copy roots/history exclusions and generated declarations; per OT-5 decision |
| `_checks` | Split: generic rendering can consume a registry; Dev's check-catalog view and wrapper command remain Dev |
| `_agent_index, agent_index_errors, views_for` | Stay Dev composition/preflight, calling generic helpers and injecting the resulting declarations into Otto |
| `_vision, _root_readme, _root_statement, _catalog, _status_definitions, release_membership, _strategy, _agent_routing_errors` | Stay Dev renderers and policy |
| `VIEWS, ROLE_INDEX_TARGETS, BLOCK_COPY_ROOTS, BLOCK_COPY_HISTORY` | Stay Dev. `MARKER_PREFIX` becomes the supplied Dev parameter. Generic marker/fence regexes move with helpers |

The existing `public-vision`, root summaries, catalog, lifecycle, check-catalog, role/shared-workstream indexes and strategy-version regions keep their registrations/renderers. The runtime view engine has no hidden Dev global registry.

### Skill documents, build and installation

| Source symbols | Disposition |
| --- | --- |
| `agent_documents.AgentDocument` (including `skill_name`), `routing_table_headers, _kind, parse_document, discover_documents, validate_documents` | `otto/skills/documents.py`; namespace/source root from `SkillConfig`. Generic role/workstream section conventions and name limits move; Dev document content and route-policy ownership do not |
| `skill_builder._active_lines, _real_anchors, _ref_key, _mask_code_spans, _rewrite_links, render_skill, expected_packages` | `otto/skills/builder.py`; preserve source-link validation and emitted package bytes under Dev settings |
| `skill_builder._output_root, _assert_package_dir, _check_output, check_packages, _build_output, _build_lock, _exchange_paths, _probe_exchange, build_packages, _build_packages, PublicationCommittedError` | Same Otto module; namespace-isolated output/ownership/lock/staging parameters, existing atomic-publication and honest partial-failure behavior |
| `skill_builder` constants | Generic link regexes remain with mechanism; `OUTPUT, MARKER, REPO_LINK, _MARKER_SOURCE, _LOCK_CONTENT` derive from configuration (repository link from output depth) |
| `skill_installer.CommittedRetargetCleanupError, PartialInstallationError, default_destinations, _target_of, _identity, _retarget_owned_link` | `otto/skills/installer.py`, parameterized namespace/staging |
| `skill_installer._owned_link, install_packages` | Split: generic current-namespace, exact owned-generation link handling in Otto; legacy Dev `skills/` links and special `astrid-dev`/`shared` names stay in a named Dev migration helper |

The split is carried by opt-in `SkillConfig` settings (P95-06b), all keyword-only and all off by default, so a default workspace keeps the strict namespace rules and its output is unchanged:

| Setting | Effect when set |
| --- | --- |
| `generated_header` | One printable line with exactly one `{source}` placeholder. `render_skill` writes it after the frontmatter, then a blank line, then the body. Unset: no header. Otto supplies no wording |
| `lock_name_override`, `lock_stage_prefix_override`, `probe_stage_prefix_override`, `build_stage_prefix_override` | Replace the namespace-derived lock file name and the three scratch prefixes. Lock content and the install stage prefix are unchanged |
| `legacy_owned_dirs`, `legacy_retire_names`, `path_based_link_ownership` | With path-based ownership on, a symlink is owned when its resolved target lies under the output directory or a listed legacy directory, with no namespace or marker rule; the named legacy names join the namespace-prefixed names as retirement candidates. The root is resolved by the installer; legacy directories are not resolved, so a symlinked legacy directory cannot grant ownership outside the checkout. Everything else in the installer (the all-destination preflight, publication before retirement, dry run, partial-failure reporting) is the one code path |

A consumer can now declare its own compatibility settings once in `[skills]` and use `load_skill_config(root)` in its wrapper. The wrapper migration is separate from Otto; Otto contains no consumer-specific wording or migration values.

No namespace can retire the other's packages. A matching prefix alone does not prove ownership. No Otto installer special-case names Dev's old packages. Real installation still needs its existing authorization; OT-4 config selects no destinations and runs no installation. Guidance content/role-rule moves are OT-15 through OT-21's map, not implicitly moved by this code map.

### Delivery adapters and supporting modules

| Source | Disposition |
| --- | --- |
| `project_delivery.load_delivery` (including nested `require_authored_source`), `ROOT, GAP_FILE` | Stay Dev as the canonical-source adapter; replace graph mechanics with Otto imports, retain all domain checks |
| `project_delivery.DeliveryPath` | Stay Dev compatibility projection |
| `project_delivery.deliveries_for_goal, frozen_releases_for_issue` | Split: generic traversal/index in Otto, exact Dev projection/roles/frozen semantics/order in wrappers |
| `project_delivery.main` | Stay Dev compatibility CLI and byte formatting |
| `project_contract.project_number, PLAN_FOLDER` | Split: configured ID/path resolver replaces generic extraction/pattern ownership; Dev callable/diagnostics remain compatible |
| `project_contract.plan_gap_links, plan_gap_ids` and gap/enabler regexes | Stay Dev; one canonical source parser |
| `pack_shape._headings, _first_table_header, _ordered_error` | Generic shape helpers use Otto Markdown |
| `pack_shape.template_shape, shape_errors, new_packs` | Split: configurable common/manifest shape and stable-identity new-pack mechanics in Otto; Dev planning-label gates, legacy wording and rename interpretation remain at the adapter boundary |
| `pack_shape._planning_labels` | Stay Dev planning-evidence interpretation |
| `check_docs.local_links` and link/anchor mechanics | Generic portion moves under OT-5; all other Dev catalog/release/gap/public-feed policy stays |
| `vision_subject, gap_relationships, export_public_vision, release_status, check_completion, check_gap_boundaries, check_project_planning` | Remain Dev domain modules; reuse imported mechanisms only |
| `agent/README.md, docs/extending.md` | Dev navigation, commands and domain examples remain Dev; generic authoring mechanisms are documented by Otto. Guidance rule dispositions belong to OT-15's separate map |
| All other astrid-dev modules, workflows and tests not explicitly assigned a generic lift | Remain Dev. No release/GPU/product-repository/claim/publication/issue-fetch/merge automation moves under this contract |

Test assertion/oracle changes are not authorized by this map. OT-5/6 list mechanical import/setup adaptations; OT-8 lists any contract-level message changes; Dev golden assertions remain protected.

### Run-state ownership

**Otto v0 leaves `<project>/.otto/runs/<run-id>/` to Dev.** Its existing ignored run recovery files, `run.yaml` and `model-usage.jsonl` are neither a config input nor a database for Otto. No module here scans, writes, migrates or resets them. Generic guidance may describe a local recovery convention through OT-15's rule map, but the shared spelling grants Otto no run engine or authority. Raw model/provider IDs and private provenance logs stay out of this public repository.

## 11. Planted fixture specifications and expected messages

These are named, reproducible fixture specifications for the later owning cards, **not executed tests or already-created negative workspaces**. Each starts from the positive Dev/Marketing corpus, makes only the stated change, and expects failure with the location in section 6. The fixture identifier is the stable handoff name; OT-7 through OT-14 turn these into executable tests. This keeps OT-4 within its document/TOML-only scope.

Expected messages below are the body after `<file>:<line>:`. `<...>` placeholders bind to the changed fixture's actual ID/count/location. Each executable fixture must assert the exact affected file and authored key/row line, not merely a nonzero exit or message substring.

### Five constraints and their boundaries

| Fixture ID | Single planted change / control | Expected message or result | Owner |
| --- | --- | --- | --- |
| `degree-source-max` | One primary and one supporting route from issue:clarify-heading to different projects, with a test link total `at-most-one` | `pipeline intake: issue:clarify-heading has 2 routes-to targets; expected at-most-one` | OT-10 |
| `degree-target-max` | Two campaigns include launch-note with test link `per_target = "at-most-one"` | `pipeline strategy: project:launch-note has 2 incoming includes sources; expected at-most-one` | OT-10 |
| `required-stage-absent` | Remove launch-note's serves row | `pipeline strategy: project:launch-note has no required goal through serves` | OT-10 |
| `optional-stage-absent` | Remove all sample-week includes edges and the campaign record; keep projects | PASS, no campaign required for projects | OT-10 |
| `optional-stage-present-empty` | Keep campaign sample-week but remove its project edges | `pipeline strategy: campaign:sample-week has no required project through includes` | OT-10 |
| `role-two-primaries` | Two distinct primary serves goals; total degree allows both | `pipeline strategy: project:launch-note has 2 primary serves targets; expected exactly-one` | OT-10 |
| `role-supporting-valid` | One primary plus two distinct supporting goals | PASS | OT-10 |
| `stage-source-kind` | A narrower test intake stage admits only issue; existing idea routes-to remains globally legal | `pipeline intake: routes-to source idea:short-example is not allowed in stage intake` | OT-10 |
| `stage-target-kind` | Campaign includes a goal instead of a project | `includes requires campaign -> project, got campaign -> goal` | OT-8/10 |
| `stage-status` | Change launch-note status to `published` | `pipeline strategy: project:launch-note status 'published' is not allowed in stage project` | OT-10 |
| `stage-status-missing` | Remove its Status field | `pipeline strategy: project:launch-note has no status for stage project` | OT-10 |
| `zero-degree-record-counted` | Add a project without serves, with otherwise valid metadata | Same required-goal diagnostic for that project | OT-10 |
| `no-pipelines` | Remove both pipeline files from a copy, keep records and global rules | PASS; same snapshot identities/bytes | OT-10/14 |
| `delete-one-pipeline` | Remove intake only | No intake verdict; strategy and relation verdicts unchanged; no record deletion | OT-10/14 |
| `shared-project-identity` | Query launch-note through strategy and intake | One RecordRef, one source file and one tasks.md, present in both results | OT-9/14 |
| `cycle-terminates` | A test pipeline repeats the project kind at distinct stages and has a record cycle | Deterministic finite output, no repeated traversal state or source mutation | OT-9 |
| `query-unknown` | Query a nonexistent typed record | `Unknown record project:missing`, exit 0 | OT-9 |
| `query-ambiguous` | Same bare slug in two participating kinds | `ambiguous record id 'shared': goal:shared, project:shared`, exit 1 | OT-9 |

The source/target maximum fixtures and the primary-role fixture separate total degree from role degree. The optional negative distinguishes an absent optional record from a malformed existing campaign. Status absence is not treated as a filter.

### Configuration and adapter declaration failures

| Fixture ID | Planted change | Expected message | Owner |
| --- | --- | --- | --- |
| `config-root-missing` | Select nonexistent root | `workspace root is not an existing directory: <root>` (CLI argument, no invented source file) | OT-7 |
| `config-file-missing` | Existing root without otto.toml, command check | `no otto.toml found in <root>` | OT-7 |
| `toml-syntax` | Supply unclosed string in an ephemeral config | `invalid TOML: <tomllib reason>` at parser line | OT-7 |
| `config-version` | `version = 2` | `unsupported declaration version 2; expected 1` | OT-7 |
| `config-unknown-key` | Add `workspace.nam` | `unknown key 'nam' in workspace` | OT-7 |
| `config-missing-key` | Remove workspace name | `missing required key 'name' in workspace` | OT-7 |
| `config-type` | Set record_kinds to a string | `record_kinds must be an array of tables` | OT-7 |
| `declaration-empty-list` | Empty a required nonempty kind/role/status/heading/source list | The field-specific `<field> must be nonempty` message, parameterized over those declarations | OT-7/8/9/11 |
| `declaration-duplicate-list` | Repeat a value in a unique kind/role/status/heading list | The field-specific `<field> contains duplicate '<value>'` message, parameterized over those declarations | OT-7/8/9/11 |
| `config-duplicate-kind` | Repeat a project entry | `duplicate record kind 'project'` at second entry | OT-7 |
| `config-bad-name` | Kind `Project Items` | `invalid record kind name 'Project Items'; expected lowercase kebab-case` | OT-7 |
| `config-namespace` | Remove the namespace's final hyphen | `skill namespace must be lowercase kebab-case with a trailing hyphen` | OT-7 |
| `config-pin` | Nonhex commit, or tag without commit | `otto.commit must be 40 lowercase hex characters` / `otto.tag requires otto.commit` | OT-7 |
| `config-path-escape` | Root `../outside`, absolute/drive path, or escaped symlink | `<key> must resolve inside the workspace root` | OT-7 |
| `config-path-type` | A directory path names a file | `<key> must name a directory` | OT-7 |
| `config-path-unused` | Unused `paths.projetcs` | `unused record root 'projetcs'` | OT-7 |
| `config-root-key` | Kind references absent path key | `record kind project names unknown root 'missing'` | OT-7 |
| `config-source-output-overlap` | Generated output under agent source | `skill source and output roots must not overlap` | OT-7 |
| `config-id-policy` | Unknown policy or missing per-kind policy | `unknown ID policy '<policy>'` / `missing ID policy for kind project` | OT-7 |
| `config-id-extra` | ID policy for undeclared kind | `ID policy names unknown kind '<kind>'` | OT-7 |
| `config-id-regex` | Invalid regular expression or pattern on a preset | `invalid ID regex for <kind>: <reason>` / `pattern is only valid for regex ID policy` | OT-7 |
| `config-id-reader` | Generic reader with adapter ID source, or converse | `ID source '<source>' is incompatible with reader '<reader>'` | OT-7 |
| `record-id-policy` | Folder `Bad Slug` under slug project source | `invalid project identity component 'Bad Slug' for policy slug` | OT-7 |
| `config-reader` | Unknown reader string | `unknown reader '<reader>'; expected headers, frontmatter or adapter` | OT-7 |
| `config-empty-sources` | Empty files array | `record kind project requires at least one source pattern` | OT-7 |
| `config-adapter-missing` | Adapter kind without records export/module | `adapter record kinds require adapters.module and adapters.records` | OT-7 |
| `adapter-file-missing` | Module file absent | `adapter module does not exist: <path>` | OT-7 |
| `adapter-export-missing` | Named export absent/non-callable | `adapter export '<name>' is missing or not callable` | OT-7/13 |
| `adapter-return-shape` | Loader/factory returns wrong data | `adapter export '<name>' returned an invalid <contract>` | OT-7/13 |
| `adapter-provenance` | Record/edge has missing or out-of-root location | `adapter export '<name>' returned invalid source location for <ref>` | OT-7/8 |
| `registration-duplicate` | Two checks/views share ID, including a core collision | `duplicate check id '<id>'` / `duplicate view name '<name>'` | OT-13 |
| `registration-invalid` | Bad Check trigger, description or callable | Existing `Check` validation message (`check trigger must be always or pr` etc.) | OT-13 |
| `registration-import-error` | Trusted module raises while loading | `cannot load adapter <module>: <exception>` | OT-13 |

Unknown-key, missing-key and wrong-type fixtures are parameterized over **every table/entry defined in sections 3, 5 and 7**, including role maps, not just the illustrative keys above. Empty/duplicate lists and nonpositive source lines get their field-specific message. They cover the closed schema without accepting unlisted syntax.

### Relation and pipeline declaration failures

| Fixture ID | Planted change | Expected message | Owner |
| --- | --- | --- | --- |
| `relation-duplicate-kind` | Duplicate relation name | `duplicate relation kind '<name>'` | OT-8 |
| `relation-unknown-kind` | Undeclared source/target kind | `relation <name> names unknown record kind '<kind>'` | OT-8 |
| `relation-empty-endpoint` | Empty sources, targets or roles | `relation <name> requires nonempty <field>` | OT-8 |
| `relation-duplicate-role` | Repeated role value | `relation <name> repeats role '<role>'` | OT-8 |
| `relation-cardinality-token` | `per_source = "two"` | `unknown cardinality 'two'` | OT-8 |
| `relation-role-bound` | by_role names an unallowed role | `relation <name> has cardinality for unknown role '<role>'` | OT-8 |
| `relation-impossible-bounds` | Total at-most-one with two roles each exactly-one | `inconsistent cardinality bounds for relation <name> at source` | OT-8 |
| `pipeline-id-mismatch` | ID differs from filename stem | `pipeline id '<id>' does not match filename '<stem>'` | OT-9 |
| `pipeline-duplicate-id` | Two loaded declarations with one ID (loader fixture) | `duplicate pipeline id '<id>'` | OT-9 |
| `pipeline-empty-chain` | Empty stages, or one stage | `pipeline <id> requires at least two stages` | OT-9 |
| `pipeline-stage-duplicate` | Repeat stage ID | `pipeline <id> repeats stage '<stage>'` | OT-9 |
| `pipeline-stage-kind` | Stage references unknown kind | `pipeline <id> stage <stage> names unknown kind '<kind>'` | OT-9 |
| `pipeline-link-relation` | Link references unknown relation | `pipeline <id> names unknown relation '<relation>'` | OT-9 |
| `pipeline-link-stage` | from/to references unknown stage | `pipeline <id> link names unknown stage '<stage>'` | OT-9 |
| `pipeline-link-direction` | Swap endpoints against relation kinds | `pipeline <id> link <relation> endpoints do not match stages <from> -> <to>` | OT-9 |
| `pipeline-link-topology` | Missing/repeated/nonadjacent stage pair | `pipeline <id> requires exactly one link between adjacent stages <a> and <b>` | OT-9 |
| `pipeline-optional-one` | Optional campaign with facing per_target exactly-one | `pipeline strategy: optional stage campaign conflicts with exactly-one per_target on includes` | OT-9 |
| `pipeline-optional-role-one` | Same contradiction in facing by_role included | `pipeline strategy: optional stage campaign conflicts with exactly-one per_target for role included on includes` | OT-9 |
| `pipeline-optional-global-min` | Global includes per_target has positive minimum while campaign optional | `pipeline strategy: optional stage campaign conflicts with global minimum on includes` | OT-9 |
| `pipeline-impossible-bounds` | Pipeline lower bound cannot satisfy relation upper bound | `pipeline <id> has incompatible bounds for <relation> at <end>` | OT-9 |
| `pipeline-status-list` | Empty, repeated or non-string status values | `pipeline <id> stage <stage> statuses must be nonempty unique strings` | OT-9 |

### Authored graph and template refusals

| Fixture ID | Planted change | Expected message | Owner |
| --- | --- | --- | --- |
| `graph-duplicate-record` | Second source with same typed identity | `duplicate record identity` | OT-8 |
| `graph-unknown-target` | Valid typed reference to absent target | Preserved `<path>: <relation> names unknown <ref>` | OT-8 |
| `graph-contradictory-role` | Same source/relation/target primary and supporting | Preserved duplicate-or-contradictory message | OT-8 |
| `graph-invalid-role` | `secondary` where only primary/supporting allowed | `<relation>: invalid role 'secondary'` | OT-8 |
| `graph-invalid-identity` | Empty, untrimmed, whitespace/control-containing or policy-breaking adapter ID | Preserved `invalid <kind> identity: '<id>'` or the policy-specific diagnostic | OT-7/8 |
| `dev-gap-two-primaries` | Gap has two primary measures | `gap:<id>: expected one primary measures relationship, found 2` | OT-8/20 |
| `dev-project-missing-primary` | Non-enabler has no primary addresses (adapter/index fixture) | `project:<id>: expected one primary addresses relationship, found 0` | OT-8/20 |
| `dev-enabler-addresses` | Explicit valid enabler also emits an addresses edge | Preserved enabler-cannot-declare-addresses message | OT-8/20 |
| `dev-invalid-enabler` | Arbitrary Vision role or nonproject exemption | Canonical unsupported Vision role / existing-project diagnostic | OT-20 |
| `dev-canonical-href` | Project link carries real gap ID but resolves to another file | Preserved `gap:<id> link '<href>' does not name canonical source <path>` | OT-20 |
| `dev-unfrozen-issue` | Replace frozen stamp with a valid draft stamp | No issue/edge emitted from that draft; no false membership | OT-20 |
| `markdown-relation-shape` | Duplicate section, bad header/row or prose in table | `invalid Relationships table: <specific shape error>` | OT-7/8 |
| `markdown-duplicate-status` | Two live status fields | `duplicate status field` | OT-7 |
| `markdown-title` | No nonempty H1 at the reader's required title position | `record document must start with a nonempty # title` | OT-7 |
| `markdown-frontmatter` | Missing/unclosed block, duplicate key, or multiline/empty value | The existing `frontmatter` reader's exact message, at the offending source line | OT-7 |
| `template-unknown` | `Template: missing` | `unknown project template 'missing'` | OT-11 |
| `template-selector-shape` | Empty/duplicate/body-only/fence-only selector | `empty Template field` / `duplicate Template field` / `Template must be in the project header` / `Template declaration is inside a fenced block` | OT-11 |
| `template-duplicate` | Workspace redeclares built-in loop | `duplicate template name 'loop'` | OT-11 |
| `template-name-location` | Manifest name differs from its folder | `template name '<name>' does not match directory '<directory>'` | OT-11 |
| `template-nested` | Manifest deeper than one named directory | `template manifests must be one level below the template root` | OT-11 |
| `template-inheritance` | Add extends/include key | `unknown key 'extends' in template` (or that actual unknown key) | OT-11 |
| `template-workstream` | Missing target or anchor | `template <name>: workstream target does not exist: <reference>` / `template <name>: workstream anchor does not exist: <reference>` | OT-11 |
| `template-path-escape` | Extra doc/source/workstream escapes owning root | `template <name>: <field> must resolve inside <root>` | OT-11 |
| `template-document-collision` | Duplicate extra path or collision with common pack | `template <name>: duplicate or common document path '<path>'` | OT-11 |
| `template-source-missing` | Extra document source absent | `template <name>: missing document source '<source>'` | OT-11 |
| `template-source-shape` | Source lacks a required heading | `template <name>: document source <source> is missing heading '## <heading>'` | OT-11 |
| `template-heading-list` | Empty/duplicate/non-string headings | `template <name>: headings must be nonempty unique strings` | OT-11 |
| `loop-rounds-missing` | Opted-in loop with no rounds.md | `template loop: missing required document rounds.md` | OT-11/12 |
| `loop-stop-rule-missing` | Remove Stop rule H2 | `template loop: rounds.md is missing heading '## Stop rule'` | OT-11/12 |
| `loop-heading-order` | Put Method before Baseline | `template loop: rounds.md heading '## Method' is out of order` | OT-11/12 |
| `loop-standing-task-missing` | Remove Standing task header or its task row | `template loop: rounds.md needs **Standing task:** naming one existing task` | OT-11/12 |
| `loop-sibling-shape` | `rounds-live.md` lacks a heading or a real task | The same heading or standing-task message, naming `rounds-live.md` | OT-11/12 |
| `loop-sibling-shared-task` | `rounds-live.md` and `rounds.md` name one task | `template loop: rounds-live.md and rounds.md both name LOOP-1 as **Standing task:**; give each its own task` | OT-11/12 |
| `loop-draft-baseline` | Valid headings, real standing row, baseline text Pending | PASS; no fabricated measurement required | OT-12 |
| `template-downgrade` | Delete explicit loop selector against base | `explicit Template field removed from <ref>; write **Template:** standard to select standard deliberately` | OT-11 |
| `template-switch` | Explicit loop -> research or standard against base | Selected template and common pack fully checked; former extra files remain untouched | OT-11 |
| `template-base-missing` | Historical comparison base unavailable | `cannot compare template selection: base revision '<base>' is unavailable` | OT-11 |
| `template-research-addition` | Add supplied research manifest/docs/workstream | PASS without changing Otto code | OT-12/14 |
| `old-standard-pack` | Existing no-selector pack has old common headings | PASS under unchanged new-pack gate | OT-11/20 |
| `local-check-runs` | Give a synthetic project an 81-character title | `project:<id> title exceeds 80 characters` from `example-title-length` | OT-13/14 |
| `generated-view-stale` | Hand-edit registered output | Existing stale-view diagnostic with configured hint/prefix | OT-13 |
| `generated-skill-stale` | Hand-edit one owned SKILL.md | `<package>: generated SKILL.md is stale` | OT-13 |

TOML syntax errors are generated as ephemeral test input by the later harness, not committed as invalid `.toml` examples: OT-4's parse-all proof must remain meaningful. Source-line assertions include escaped/multiline strings and repeated array tables. Filesystem refusal fixtures cover escaped and dangling source roots and output symlink components; no malformed declaration is accepted because it happened to yield zero records.

## 12. Implementation handoff and proof

OT-7 implements config/readers/resolver and source maps; OT-8 global relation checks and preserved graph messages; OT-9 declarations/traversal; OT-10 conformance; OT-11/12 templates; OT-13 registry assembly; OT-14 runnable synthetic/blank fixtures. OT-19/20 preserve Dev's domains and exact compatibility outputs. RS1 reviews this contract before those dependent cards proceed.

The packet's selectors are **none**. On the exact candidate head, the orchestrator runs this standard-library parse command from the Otto root:

```sh
python3 - <<'PY'
from pathlib import Path
import tomllib

paths = sorted(
    path
    for root in (Path("tests/fixtures/dev"), Path("tests/fixtures/marketing"))
    for path in root.rglob("*.toml")
)
if not paths:
    raise SystemExit("No OT-4 TOML examples found")
for path in paths:
    with path.open("rb") as source:
        tomllib.load(source)
    print(path.as_posix())
print(f"Parsed {len(paths)} TOML examples")
PY
```

Expected OT-4 scope: this document and the nine TOML example files described below, with no Python, executable tests, private data or astrid-dev edits. The orchestrator records the actual parse result and commissions the one read-only RS1 round. This packet does not claim schema/conformance execution, unit-suite success, installed behavior, or acceptance.

| Example file | Role |
| --- | --- |
| `tests/fixtures/dev/otto.toml` | Existing five kinds, four relations, numeric/qualified identities, Dev adapter registrations |
| `tests/fixtures/dev/pipelines/delivery.toml` | The read-only goal/gap/project/release chain |
| `tests/fixtures/dev/pipelines/issue.toml` | Frozen issue/release chain |
| `tests/fixtures/dev/examples/standard.template.toml` | Specimen of Otto's standard manifest, outside workspace discovery |
| `tests/fixtures/dev/examples/loop.template.toml` | Specimen of Otto's additive loop manifest |
| `tests/fixtures/marketing/otto.toml` | Synthetic slug workspace and local reader/check/view registration |
| `tests/fixtures/marketing/pipelines/strategy.toml` | Required project goal, optional campaign, status and role examples |
| `tests/fixtures/marketing/pipelines/intake.toml` | Multi-kind issue/idea intake; unassigned records remain valid |
| `tests/fixtures/marketing/templates/research/template.toml` | Third template added without engine changes |

Deliberately omitted: per-workspace parser/query expressions, arbitrary graph selection, status transitions, inheritance/overrides, configurable ownership-marker strings, provider or model bindings, installation destinations, record creation commands and pipeline execution. The two fixtures do not need them. Existing Dev policy remains explicit local code instead of being generalized without a consumer.

## 13. Amendments from the RS1 review (25 November 2026)

RS1 accepted this contract with no blocking finding and seven bounded follow-ups. The orchestrator rules each one here; where a section above reads differently, this section governs.

1. **Overlap rule (RS1.1).** The prohibition that source and generated-output roots must not overlap applies to `paths.agent` and `paths.skills_output` only. A record root may contain the generated-output folder (the Marketing specimen sets a record root to `.`); records keep the containment and discovered-file protections.
2. **Graph API binding (RS1.2).** The configured graph is built from an explicit per-workspace schema object passed to the constructors and to the relationship index (kinds, roles, endpoints, cardinality, enablers). There is no process-global active schema. astrid-dev keeps a thin compatibility facade that binds Dev's schema, so the existing assertions (immediate rejection of an unknown kind, immediate endpoint and role validation, an `enablers` argument and property on the index) keep passing unchanged. OT-8 defines the object; OT-19 adds the facade.
3. **Dev's partial-tree loader (RS1.3).** Dev's `load_delivery` keeps its existing eligibility for a tree containing only a `plans/` folder (and the contained-symlink control), while using the shared graph. It is not routed unconditionally through the stricter full-workspace loader that requires every configured record root to exist.
4. **Source-kind negative (RS1.4).** The `stage-source-kind` planted case starts from an assigned idea (an idea that has its project edge) and then narrows the stage's source kinds; a separate control keeps an unassigned intake record valid. The constraint semantics are unchanged.
5. **Diagnostic precedence (RS1.5).** When two rows in section 11 can describe one condition, the more specific row is the message; a generic row applies only where no specific row exists. For example, an empty `record_kinds.files` reports `record kind project requires at least one source pattern`, not `<field> must be nonempty`. Each later packet follows this rule and does not author the generic message for a condition a specific row covers.
6. **Guidance layout (RS1.6).** For a workspace whose skill source root is `guidance`, documents under `guidance/workstreams/<file>.md` and `guidance/roles/<role>.md` are classified as workstreams and roles and get the same heading and content checks as Dev's `agent/shared/workstreams` and `agent/roles` documents. OT-16 and OT-17 carry this classification, with a malformed-workstream case; the TOML schema needs no new option.
7. **Helper moves (RS1.7).** `checks._body` and `views._index_parts` are extracted into Otto by OT-13 (check and view assembly); until then Dev keeps its own thin helpers, and Dev does not import them from Otto before OT-13 has merged.

## 14. Approved wording for refusals section 11 does not list (OT-7)

These messages are approved for the cases OT-7 met that sections 11 and 13 do not word. Where a generic field-specific message (required, type, nonempty, containment, directory) already applies, that message is used instead.

| Case | Message |
| --- | --- |
| Invalid workspace name | `invalid workspace name '<value>'; expected lowercase kebab-case` |
| Empty tag | `otto.tag must be nonempty` |
| Unknown ID source | `unknown ID source '<value>'; expected <the sources section 3 lists, joined with ", ">` |
| Bad source pattern | `invalid source pattern '<pattern>': <reason>` |
| Output path through a symlink | `<key> must not be or pass through a symlink` |
| Unreadable file or root | `cannot read <path>: <operating-system message>` |
| Adapter module not a Python file | `adapters.module must name a .py file inside the workspace` |
| Adapter export not a bare name | `adapter export name '<name>' must be a bare identifier` |
| Registration without a module | `registrations require adapters.module` |
| Pack kind matching a file not named plan.md | `record kind <kind> sets pack = true but its pattern matched '<file>', which is not named plan.md` |
| Empty role or name field | `<field> must be a nonempty string` |
| Relationships table | `invalid Relationships table: <suffix>`, with the suffixes `duplicate Relationships section`, `expected Relation | Target | Role header`, `invalid separator row`, `expected exactly three cells`, `blank cell`, `non-table content` and `invalid typed target reference` |

## 15. Approved wording for relation refusals section 11 does not list (OT-8)

| Case | Message |
| --- | --- |
| Repeated source kind in a relation declaration | `relation <name> repeats source kind <repr(kind)>` |
| Repeated target kind in a relation declaration | `relation <name> repeats target kind <repr(kind)>` |
| Invalid relationship source line | `<relation>: invalid source line <repr(line)>` |
| Endpoint mismatch for a relation with several source or target kinds | `<relation> requires <sorted source kinds joined " or "> -> <sorted target kinds joined " or ">, got <actual-source> -> <actual-target>` |
| Outgoing degree outside the declared cardinality | `<ref> has <n> [<role> ]<relation> targets; expected <token>` |
| Incoming degree outside the declared cardinality | `<ref> has <n> [<role> ]incoming <relation> sources; expected <token>` |
| Enablers passed without a schema rule | `enablers require an explicit schema rule` |

Plan 72's own messages (duplicate record identity, unknown record kind, invalid identity, unknown relationship kind, endpoint and role errors, the one-primary rule and the enabler prohibition) keep their wording; authored cases add a separate `path:line` prefix.

## 16. Approved wording for template refusals section 11 does not list (OT-11)

These messages are approved for the cases OT-11 met. Where a generic field-specific message already applies, that message is used instead.

| Case | Message |
| --- | --- |
| Name | `invalid template name '<value>'; expected lowercase kebab-case` |
| Version type | `version must be an integer` |
| Document keys | `unknown key '<key>' in documents` / `missing required key '<key>' in documents` |
| Document field types | `documents.<field> must be a string` / `documents.<field> must be a nonempty string` / `documents must be an array of tables` |
| Workstream not Markdown | `template <name>: workstream must name a Markdown document` |
| Quoted/non-token selector | `unknown project template '<authored value>'` |
| Source heading order | `template <name>: document source <source> heading '## <heading>' is out of order` |
| Common source missing | `common pack: missing template document <name>` |
| Common source shape | `common pack: template <name> has no H2 headings` / `common pack: template tasks.md has no task table` |
| Common actual missing | `common pack: missing required document <name>` |
| Common actual headings | `common pack: <name> is missing heading '## <heading>'` / `common pack: <name> heading '## <heading>' is out of order` |
| Common actual table | `common pack: no task table; start the file's first table with the template's header row.` / `common pack: the first table's header row differs from the template's; copy it exactly.` |
| Missing default standard | `unknown project template 'standard'` |
| Inventory | `template root must name a directory` / `template root must resolve inside <root>` |
| Actual pack escape | `template <name>: <field> must resolve inside <root>` (actual document path, pack root) |
| History failure | `cannot compare template selection: <reason>` |

## 17. Approved wording for pipeline refusals section 11 does not list (OT-9)

| Condition | Message body |
| --- | --- |
| Invalid pipeline ID | `invalid pipeline id '<value>'; expected lowercase kebab-case` |
| Invalid stage ID | `invalid stage id '<value>'; expected lowercase kebab-case` |
| Unknown link role | `pipeline <id> link <relation> has cardinality for unknown role '<role>'` |
| Unknown pipeline query | `unknown pipeline '<id>'` |
| Pipeline inventory root type/containment | `paths.pipelines must name a directory` / `paths.pipelines must resolve inside the workspace root` |
| Child type/containment | `pipeline declaration must name a file` / `pipeline declaration must resolve inside the workspace root` |
| Root unknown/missing key | `unknown key '<key>' in pipeline` / `missing required key '<key>' in pipeline` |
| Nested unknown/missing keys | `unknown key '<key>' in <table>` / `missing required key '<key>' in <table>` (stages, links, links.by_role.<role>) |
| Field type/empty list/duplicates | Existing generic field-specific messages; dotted labels without occurrence indices. In particular `stages.kinds must be nonempty` / `stages.kinds contains duplicate '<kind>'` |
| Version type / token | Existing `version must be an integer` / `unsupported declaration version <n>; expected 1` |
| Unknown cardinality | Existing `unknown cardinality '<token>'` |
| Filesystem read failure | Existing `cannot read <path>: <operating-system message>` |
| Topology including nonadjacent/self link | Existing `pipeline <id> requires exactly one link between adjacent stages <a> and <b>`; actual display-ordered endpoint names for nonadjacent/self links |
| Impossible effective role/total intervals | Existing `pipeline <id> has incompatible bounds for <relation> at <end>` |

## 18. Approved wording for pipeline conformance refusals section 11 does not list (OT-10)

| Case | Body |
| --- | --- |
| Outgoing total or role degree | `pipeline <id>: <ref> has <n> [<role> ]<relation> targets; expected <token>` |
| Incoming total or role degree | `pipeline <id>: <ref> has <n> [<role> ]incoming <relation> sources; expected <token>` |
| Zero admitted neighbors with positive total or role minimum | `pipeline <id>: <ref> has no required <opposite-stage-id> through <relation>` |
| Narrower target stage rejects a globally valid endpoint | `pipeline <id>: <relation> target <ref> is not allowed in stage <to-stage-id>` |
| Status restrictions (generalized section 11) | `pipeline <id>: <ref> status <repr(status)> is not allowed in stage <stage-id>`; `pipeline <id>: <ref> has no status for stage <stage-id>` |

## 19. Issue intake and board communication (TP-4)

Issues are intake, not task authorization. An intake record captures an observation or request, its type, who decides, and the disposition or project link. The starter intake template and triage procedure illustrate how an authorized decision turns a request into bounded project work. Task progress belongs in tasks.md; a consequential decision belongs in the project, with a link back to the issue or board.

The built-in type tables have one implementation home: otto.boards.DEFAULT_ISSUE_TYPES and otto.boards.DEFAULT_BOARD_TYPES. The issue_types(extra_types) and board_types(extra_types) functions return independent dictionaries of names and descriptions, including the built-ins. An optional mapping adds workspace-specific names, never redefines a default. Issue names are lowercase kebab-case; board names are uppercase tokens, with hyphens or underscores permitted between segments. Each extension needs a nonempty text description. Invalid declarations raise ValueError.

Declare extensions once in the workspace's `otto.toml`:

```toml
[issues.types]
research = "A request to investigate."

[boards.types]
ACK = "Acknowledge receipt of a request."
READY-PROOF = "Present an exact candidate and proof."
```

Both tables and their `types` maps are optional; absent or empty means the built-ins alone. The existing `load_workspace` declaration loader validates and normalizes both vocabularies, rejecting unknown parent keys, invalid maps, bad names/descriptions and default redefinitions with authored source locations. `workspace.config.issue_types` and `workspace.config.board_types` expose the complete immutable name-to-description maps. For a consumer needing just the configured additions, `workspace.config.issue_type_extensions` and `workspace.config.board_type_extensions` expose immutable extension-only maps. For example, use `parse_message(text, extra_types=workspace.config.board_type_extensions)` and the same extensions for `format_message`. The loader is the only TOML reader for this configuration; no parallel declaration is needed.

A board message consists of the six required fields in REQUIRED_HEADER_FIELDS, followed by a blank line and opaque message body. The canonical spelling and order live in otto.boards; see the board workstream for an example. The optional paired from_session and to_session fields preserve multi-session routing. Identifiers are opaque routing labels; the wire reply_to value none maps to Python None. parse_message(text, extra_types=...) returns an immutable BoardMessage and format_message(message, extra_types=...) writes the canonical header. Malformed, duplicate, unknown or missing header fields and unknown message types raise BoardFormatError (a ValueError); unknown types must not be silently accepted or remapped. LF and CRLF headers are accepted. The body is retained without interpreting instructions. Neither parser nor formatter authenticates a sender, assigns authority, performs deduplication, or sends messages.

A workspace chooses the carrier (GitHub issue comments or a Markdown thread) and owns any labels, bots, polling, delivery/cursor policy and release freezing. No GitHub API or other transport is required by these primitives. The workspace must verify authority before acting.


### Generated workstream navigation

`otto.views.workstream_index_views(root, skill_config, marker_prefix=None, required=False)` supplies the ordinary `View` declarations and preflight errors for authored workstream navigation. `otto views generate` and the registered view checks opt in when the agent source README or a role contains a live index marker. The legacy authored convention has `workstreams` and `shared-workstreams` regions per role and a shared region in the source README. Own-role rows include the authored title, relative path and description; shared rows include only title and relative path. Reference documents and packaging flags do not affect selection. The target set is discovered from role documents, not a fixed role-name list. All marker pairs are validated before writes. An adapter that requires this convention may use the factory's `required=True` to refuse even removal of every marker. Do not register duplicate local views for these regions; local routing and domain policy remain in the workspace.


### Operating layer guidance

The [operating contract](../guidance/operating-contract.md) is the common law and authority home; [settings](../guidance/settings.md) holds stable anchored defaults, not actual run bindings. [Principles](../guidance/principles.md) explain the laws. Every role links the operating contract; a workspace adds local laws without weakening it and may override an allowed default at the matching settings anchor. Responsibilities belong in roles, triggered procedures in workstreams, and forms and tool mechanics in named references beside their owner. Selecting a role, workstream or setting does not assign authority. The [coordination parent](../guidance/workstreams/coordination.md) groups independently callable procedures; its children declare one qualified `parent` in front matter. The path remains their authored identity. A role-specific procedure belongs in that role's folder; shared workstreams may declare `applies_to` as distinct comma-separated role IDs. Contract clauses and settings may place an audience annotation immediately after the relevant heading: `<!-- applies_to: role-id -->`. The annotation is an audience hint, not an ownership or permission declaration.

The installed `otto guidance list` and `otto guidance show <qualified-id>` reader uses the effective inherited/local document inventory, not skill publication flags. Read `otto:operating-contract` and `otto:settings` before applying a procedure; `otto:workstreams/start-session` establishes actual source, authorization and bindings. Ordinary links retain the original source and anchor; a semantic parent follows its validated replacement edge to the selected source. Protected common laws are not replaceable. Missing or ambiguous identities, unknown audiences, invalid parents and missing anchors fail closed.

The modern authored role view regions are `your-workstreams`, `also-binds-you` and `settings-you-use`. For installed roles the same sections are derived in `guidance show` and generated skills without writing package files. Local roles opt into the three marker pairs; `otto views generate` writes only local authored targets. The same role selector serves the views and `otto workstreams --role`. Its grouped workstreams, relevant contract clauses and effective setting links are derived, never another policy source. Existing legacy index regions above remain supported.

## 20. Declared transitions amendment (DT-2)

This section is the bounded opt-in exception to the earlier blanket
non-goals for execution and transitions in section 1, and to the
historical status-transition and record-creation exclusions in
section 12 as they applied to the old pipeline contract. It does not
make a pipeline an executor or a state machine. Scheduler, general
state machine, granting approval or publication authority, expression
language, and sandbox non-goals remain in force.

An opted-in workspace may declare an explicitly invoked guarded
command as fixed argument bindings, registered guards and ordered
effects. A declaration with any effect, including a rule factory that
may return no effects at runtime, must declare its recorded authority;
missing authority is a located refusal with zero effects, and an
unresolved or unauthorised actor refuses the same way. An effect-free
declaration may omit authority. The command can change its bound
records or perform a separately authorized outbound effect only after
its authority check, guards and effect preflight pass. Legacy
Python-registered commands keep their existing invocation behaviour.
Discovery and structural validation execute no adapter callbacks,
contact no provider and write no record. Runtime trusted adapters
remain repository code, not sandboxed extensions. Otto records and
checks authority evidence; it does not grant authority, schedule work,
infer a state machine or evaluate expressions.

The runner returns a receipt and has no cross-effect rollback or
generic durable ledger; each send needs exact-content/target operation
identity, a proven writer/idempotency mechanism, confirmed lookup or
explicit reconciliation, and no automatic resend after unknown outcome.
A printed URL or an eventually consistent marker list is not sufficient
recovery state. Consent is checked again for the exact outgoing item
immediately before a new send.

### Opt-in schema and discovery

`[transitions]` in `otto.toml` accepts `register?`, `directory?` and
`rules?`. At least one of `directory` or `register` is required.
`register` is a bare export name in the module named by `[adapters].module`
and requires that adapter. `rules` is either that same bare export name or
`packaged:<name>`, which names a rules factory shipped in the otto package
and needs no workspace adapter. A built-ins-only `directory` needs no
adapter, and `rules` alone is not an opt-in. An
absent `[transitions]` table scans no conventional folder.

Discovery reads only direct `*.toml` children of the configured
directory, sorted by path. A file stem is its command name and must
equal `name` in the file. Paths must be ordinary contained paths: no
absolute, drive, UNC, `..`, backslash, control-character, environment,
home-expansion or symlink-component forms, and no configured
non-directory. An absent configured directory is an empty inventory.
Each file is a closed version-1 table with exactly `version`, `name`,
`description`, `arguments`, `state`, `bindings`, `authority`, `guards`
and `effects` at the top level (the last five may be empty or absent
where the contract allows). Arguments are typed
(`string`, `integer`, `boolean`), positional or flagged, unique, and
contiguous; `--dry-run` is reserved. Bindings are `record` or `row`
only; `append-row` names its not-yet-existing row in its own effect
inputs from an existing owner record (contained `file`, `section`,
exact `header`, immutable `key_columns`, and a fully supplied `row`
covering `header` exactly), with no third binding kind. Values are
closed references: exactly one of `literal`, `arg`, `binding`, `state`
or `result` (an earlier effect's declared field). No expressions,
conditionals, loops, imports, shell fragments or arbitrary callable
paths appear in a declaration.

`[authority]` is a closed table `{actor, allowed, roles, source}`.
Effectfulness is decided by the declaration alone: any entry in
`effects` counts, including a `purpose = "fix"` effect and a rule
factory that would return no effects for this invocation. An
effectful declaration without `[authority]` is a structural
`missing-authority` refusal at the first `[[effects]]` line, before
any state read, guard, factory or preflight, with zero writes or
posts. A present block whose actor cannot be resolved is the Gate
`authority-unresolved`; an actor outside `allowed` or outside `roles`
is the Gate `authority-denied`, both located at the block's `source`.
An effect-free declaration may omit authority and no authority gate is
synthesised, but a declared block is always evaluated. Legacy Python
`Transition` objects gain no authority prerequisite.

### Built-in guards and effects

Otto's built-in vocabulary is closed. Guards are `field-in`,
`field-present`, `actor-allowed` and `path-exists`; effects are
`set-field`, `update-row`, `append-row`, `tick-row`, `record-template`,
`board-issue`, `board-comment` and `refresh-views`. A declaration names
only these; anything else is a named local rule, never a new built-in
and never an expression.

| Guard | Inputs | Passes when |
| --- | --- | --- |
| `field-in` | `record`, `field`, `values` | the record's field value is one of `values` |
| `field-present` | `record`, `field` | the field exists and is non-blank |
| `actor-allowed` | `actor`, `allowed`, optional `roles` | the actor is in the allowed set (and role, if given) |
| `path-exists` | `path`; optional `base`, `record`, `allow_dir` | the resolved path exists inside the workspace |

| Effect | Inputs | Notes |
| --- | --- | --- |
| `set-field` | `target` (record or row binding), `field`, `value` | refuses to update a row key column |
| `update-row` | `target` (row binding), `values` map | non-key columns only |
| `append-row` | `owner`, `header`, `key_columns`, `row`; optional `file`, `section` | identical retry is a no-op |
| `tick-row` | `target` (row binding); optional `column`, `suffix` | ticks one cell |
| `record-template` | `path`, `template`; optional `replacements`, `previous` | literal one-pass substitutions; create-only without `previous` |
| `board-issue` | `repo`, `title`, `body`, `marker`; optional `labels` | confirmed result fields: `url`, `number`, `operation_id` |
| `board-comment` | `repo`, `number`, `body`, `marker` | confirmed result fields: `url`, `operation_id` |
| `refresh-views` | optional `views` (names, or all) | runs after the record effects it depends on |

`path-exists` resolves `path` against a static `base`: `"root"` (the
default) is the workspace root; `"record"` confines the path strictly to
the bound record's own directory and then requires `record`, the binding
name, which is forbidden otherwise. `allow_dir` defaults false, so an
existing file is the default target and a directory refuses unless opted
in. Inputs are ordinary `ValueRef`s; `base` and `allow_dir` are literals.
Containment is descriptor-relative and non-following: every component is
opened with `O_DIRECTORY | O_NOFOLLOW` from the workspace root and the
leaf is `stat`-ed without following links, so no path — and no `"record"`
base — may pass through or name a symlink, and a symlink that stays inside
the workspace, points outside it or dangles all refuse identically as
`path-escape`. Precedence is safety before existence: a non-waivable
refusal — an empty (`path-empty`) or malformed (`path-invalid`) path, an
escape (`path-escape`), a wrong type (`path-wrong-type`), an unreadable
entry (`path-inaccessible`) or a resolution failure
(`path-resolution-failed`) — refuses the whole guard, in input order,
ahead of any waivable miss (`path-missing`), so no escape is ever masked
by a missing sibling. The result is a guard-time observation, not
an authorization token: a later effect sees its own filesystem state
(TOCTOU), so `path-exists` never substitutes for `[authority]` or an
effect's own preflight.

The five data-writing effects (`set-field`, `update-row`, `append-row`,
`tick-row`, `record-template`) accept an effect-local `list_join`
sibling key — a bare policy string drawn only from
`{"comma-space": ", ", "newline": "\n"}`. `"newline"` is permitted on
`record-template` only, where authored template text is the natural
sink. `list_join` joins a resolved list into the text at that effect's
data sink; it does not change `ValueRef` grammar, whose values remain
the closed references above. Formatting is presentation, not a lossless
encoding: the emitted text is not the list and no reader reverses it. A
non-string element refuses (`list-invalid-element`), an empty list
refuses (`list-empty`), and a list reaching a data effect with no
policy refuses cleanly (`list-unformatted`) instead of emitting Python
`repr`. Destination validation — key columns, declared fields, exact
header coverage — still runs on the joined result after the join.

### Per-guard overrides

A guard may opt in to a per-guard exception by recording it through
exactly one command argument, with a closed nested `[guards.override]`
table: `arg` names that argument, `min_length` sets its shortest
acceptable value, and `codes` lists the business codes this override
may clear. Overrides are restricted to guards whose failure is a
discrete business refusal and to core-allowlisted codes only:
`path-exists` may clear only `path-missing`, `field-present` only
`field-missing`, and `field-in` only `field-in-denied`. An override is
forbidden on `[authority]`, on `actor-allowed`, and on any `rule` or
`check` guard. The binding is one-to-one: each guard has at most one
override and each argument backs at most one guard. When the guard
already passes, the override is unused and the declaration refuses with
`override-unused` — an exception clears a failure that would otherwise
refuse, never a pass. A malformed or non-allowlisted override refuses
(`override-invalid`) and a value below `min_length` refuses
(`override-too-short`). A cleared guard is recorded as a structured
`OverrideRecord(guard_id, gate_codes, arg, reason)` in
`Receipt.overridden`, kept apart from the ordinary `checked` findings —
never mixed into them. The receipt is the engine's account of this
invocation; it is not durable workspace auditing unless a declared
effect persists it.

### Named rules and one state read

The `rules` export receives the `Workspace` and returns one immutable
`RuleRegistry` with disjoint `readers`, `predicates`, `effects` and
`decisions`. Names are looked up in that registry and never imported.
Readers are `read(Invocation) -> StateRead(values, findings)` and run
exactly once per invocation; predicates are
`check(Context, bound_inputs) -> list[Gate | Decision | str]`;
decision readers return `DecisionEvidence` or `MissingDecision`;
effect factories `prepare(Context, bound_inputs)` return an `Effect`
or a finite tuple of effects. A result-capable effect declares its
result fields and exposes `confirmed_result()`; ordinary `apply()`
still returns a safe display string or `None`, and the runner never
scrapes a display string for an identity. Duplicate, unknown,
wrong-kind, wrong-signature or wrong-return-shape entries fail at
their declaration before any write. Registered-check guards resolve
the same registry as `Guard.from_check`, bind only `base`, `event` and
`body_file` context from invocation arguments or state, and refuse
(rather than skip) when required PR context is missing.

Execution order is fixed: structural validation; registration, type
and collision validation; arguments and local records; one state read;
bindings and authority; all independent guards; all effect factories
and read-only preflights; dry-run return or ordered application;
recorded confirmed results and the final receipt. A confirmed result
is recorded by stable binding identity immediately after its producer
and can be recovered on a fresh-process retry through the producer's
`confirmed_result()`.

### Typed refusals and fixes

A `Gate` (stable code, message, sources, acting role and remedy when
known) and a `Decision` (the same plus deciding role, exact clearing
step and evidence scope) both refuse. A plain legacy string stays a
gate. Every gate and decision is rendered in one pass, grouped by the
acting or deciding role, with legacy `Receipt.missing` preserved.
A guard may declare `satisfied_by` decision readers; a gate clears
only when a named reader verifies scoped recorded evidence. A
`purpose = "fix"` effect repairs deterministic form damage, never
refuses, appears in dry-run, and applies only when every gate and
decision has cleared; on any refusing invocation no effect, including
a fix, applies. Invalid callback shapes and exceptions fail closed as
located operational errors.

### Compatibility and inspection

| Invocation | Structural/registry behaviour | Runtime callbacks/writes |
| --- | --- | --- |
| `otto transitions list/show` | Parse declaration metadata/source only; errors located | None, including no module import or credential access |
| `otto check` | Validate all declarations, then names, shapes and collisions through trusted registry metadata | Existing checks may run; transition readers, predicates, effects and providers do not |
| Unrelated legacy `otto transition NAME` with another malformed declaration | Preserve the unique legacy route; no fallback for a conflicting stem/name | Its existing guards/effects, under existing semantics |
| Selected declared `otto transition NAME --dry-run` | Validate chosen schema, bindings, names, one state and all guards/effect preflights | Read-only callbacks; no application, credential retrieval or send |
| Selected declared live invocation | Same preflight and typed receipt, then ordered effects | Only authorized effect applications; fresh per-effect identity/consent/window checks |
| Selected declared effectful command with no `[authority]` | Located structural error at the declaration; `otto check` fails | None: no state read, guard, factory, preflight, write or post |
| Selected declared effect-free command with no `[authority]` | Valid; no authority gate synthesised | Read-only callbacks only; the command declares no effects to apply |

Every existing singular invocation, including
`otto transition list` and `otto transition show` naming legacy
commands, is preserved; the plural commands do not steal those names.
Runtime declarations may also be invoked through the singular surface.
A duplicate name between a valid declaration and a legacy registration
is an error for that command, never silent precedence or fallback, and
check reports all collisions. The existing package-delivery/local
override rule for unrelated legacy commands is unchanged. A malformed
file whose stem is the requested name is a conflict, not permission to
fall back to a legacy registration of that name.

Declaration loading, binding and invocation live in
`otto/declarations.py` and the transition seam in `otto/transitions.py`;
admitted built-in operations live in `otto/builtins.py` and the
safe-send helper in `otto/send.py` when those cards land. Consumer
policy and providers stay in their trusted modules.

### Task event publication

A task card's execution state lives on `refs/otto/tasks/<plan>`, shared
through one authoritative remote: `[task_events] remote`, `origin` when
undeclared. Card writes, dispatch records and `otto task-events emit` read the
remote tip, swap against it and succeed only once the remote accepted the
write. An unreachable or missing remote refuses; a reachable remote without the
ref is an empty log. `[task_events] local = true` keeps writes in one checkout
for offline work.

Every command that records card state checks the repository, the remote and its
push access before its first effect, so a command that cannot record posts
nothing. A write is bound to the card as the command observed it: any other
write on that card since refuses it, even one of the same kind and metadata,
while other cards may move. A claim over another claimer or on a held card, and
a release naming someone who no longer holds it, refuse.

A card's review round is consumed once: by any recorded verdict or receipt, or
by its committed review badge. Later status wording never returns it, so
`review-start` and delivery readiness refuse the card. Whether the card releases
its dependents follows its current completion instead, so a reopened card
releases nobody.

Events held only by one checkout block its shared writes until `otto task-events
sync --plan <plan>` publishes them. `sync` never publishes a change to a card the
remote has moved since; it keeps that history under `refs/otto/superseded/` and
reports it.

If a dispatch command's board record is confirmed and its task event cannot be
appended, run the same command with a new `--request`: it verifies the original
board evidence, posts nothing and appends the missing event once. Repeating the
old request still refuses with `lost-ack`.

## Task dispatch and flow

Task dispatch is opt-in. The workspace declares `[dispatch]` in `otto.toml`, pointing
`manifest` to a TOML file beneath the workspace root. The manifest declares its
scope, board forms, status vocabulary, moving rules, decision kinds and named
bindings. A packaged rules factory, selected as `rules = "packaged:dispatch"`,
composes `otto.dispatch_ports.bind_dispatch_rules` with the DT rule registry, so
a workspace declares dispatch without an adapter module of its own. The registered `dispatch.snapshot` reader returns one
immutable snapshot (including task states, scope signals, findings, board coverage,
allocation projections and decision evidence). Consumers use that snapshot rather
than calling the inputs again. Named dispatch predicates and the condition-confirmed
decision resolver inspect that snapshot. No dispatch registration is implicit for
a workspace that has not opted in.

The board port is deliberately layered. `prepare_dispatch_post` validates the
closed typed dispatch payload, including unknown fields, missing fields and field
types, before calling the HB port. Errors name the offending field path. HB still
checks its own required-field presence gate; the board reader and writer remain
HB's responsibility. A workspace may use a raw JSON body or an HB-declared
`payload` presence field for that JSON. Dispatch does not interpret unrelated
untyped comments as events.

On read, an authoritative event requires original provider provenance, exact
board/run/subject identity, a trusted scoped sender binding, and the declared
authority and evidence rules. Edits and unverified originals are not authoritative,
even on a fresh read. The snapshot retains original verified message bytes and
native provenance; a consumer may supply those observations on the next read via
the retained-evidence port. A later edit cannot manufacture an original receipt.
A correction is a new message with its own message ID. Replayed originals are
deduplicated by logical identity and exact digest. Missing coverage and disputed
identities produce explicit findings, not fabricated task or capacity facts.

Task lifecycle, worker allocation, decision evidence, and scope signals are distinct.
Status names and moving rules are declared beside transition rules; rule evaluation
does not bypass custody, authority, causality or terminal checks. Dependencies
reference exact tasks. Unknown evidence or ambiguous operational ownership yields
CHECK. Read-only capacity observations are optional; absent or partial observations
remain unknown rather than being treated as free capacity. Admission effects and
later view/queue consumers are separate from this reader.

### Holder states and cadence

`otto/dispatch_holders.py` owns the holder projections over the TD-7
snapshot: `holder` is custody with its attempt and `next_mover` is the
task's substantive next mover, kept distinct in every projection.
Unstarted, active, stale and nudged name the worker and charge one
(reserved for unstarted, active otherwise); blocked and proof name the
decider and charge zero while custody remains; resume-waiting names
the dispatcher and charges zero; a pending admitted resume charges
one (reserved) even before delivery. A release ends the old attempt's
custody: `holder` clears, the charge falls to zero, and the open task
keeps the dispatcher as next mover (READY when the other gates pass)
or its explicit gate owner when one is declared. Only a terminal task
has no mover and is not startable. An owner-computer row keeps its
owner as mover and is never worker-eligible; a chatless role-held card
(orchestrator holding its own card with no worker binding) charges
zero and takes no worker slot. Credible activity after a stop without
a current admission keeps the decider and custody and charges one in
the unknown component until reconciled. Quiet workers go stale only
past a configured threshold, and a verified recent push in a recorded
code repository keeps a quiet chat active; no threshold is a package
constant. Admission ordering and commit remain TD-2b's.

Routes and pools are closed declarations parsed by `parse_routes` and
`parse_pools` in `otto/dispatch_config.py`, with `parse_cadence_reference`
binding the one HB-3 slot table by reference. The RS1.5 topology
validator refuses a route in two pools, routes of one canonical
account in different pools (`overlapping-capacity-pools`), a
dispatchable route in no pool, a pool naming an undeclared route, a
lane missing from either pool-local `lane_limits` or
`new_starts_per_slot` map (aliased duplicate lane keys refuse too), a
shared capacity store, and split custody directories; the closed
schema admits no global limit declaration, so no limit is shared
across independent pools. Lane and per-slot start limits are per
`(pool, lane)`, read through `pool_lane_limit` and `pool_new_starts`.
A route held until an exact UTC instant admits no start before it and
is reconsidered at expiry; a temporarily limited route waits one
served tick, and two consecutive served limited ticks propose
replacement, which starts only with confirmed custody transfer onto a
declared compatible fallback that admits starts. Unserved slots
advance no streak.

Cadence is consumed, never re-authored: `HB3SchedulePort` in
`otto/dispatch_ports.py` binds landed HB-3 `plan_schedule` unchanged
and enumerates declared slot occurrences from its plan. `elapsed_opportunities`
counts distinct declared slots after an anchor whose
`latest_expected` is at or before the observation time, with no served
tick required; `served_slots` counts distinct
`(binding, slot_id, schedule_version)` receipts as evidence only and
never satisfies a due rule. A late tick serves its declared slot once;
duplicates add nothing. Landed HB-3 ships no measured expected-delay
API, so `latest_expected` is present only when the caller supplies the
measurement; without it the elapsed count is unknown, never
zero-as-healthy.

### Admission

TD-2b consumes the immutable shared snapshot and its allocation-charge union.
`evaluate_admission(snapshot, context, scope)` is a proposal, not a reservation.
It uses a trusted `AdmissionContext` (the manifest, HB-3's exact `SlotFact` and
the verified current served tick with its binding generation, schedule version,
dispatcher and scope). The context reader is responsible for supplying the
current receipt from the declared HB binding, never a wall-clock guess or
catch-up receipt. A late tick uses its original slot. Resumes sort by verified
instruction event order, then starts by declared priority, row order and TaskRef.
The route, pool-local lane and shared pool limits all apply; resumes consume
capacity but not the pool-local start budget. Unknown coverage is not free.

The authoritative Card port supplies closed `fields.admission` facts: selected
`route`, explicit `routes` (all possible prior/alternate routes until their
custody is reconciled), work kind, exact repository list and full SHA per
repository in `bases`, intended holder/worker binding, logical board, priority,
row order and project activation. The workspace owns completeness of these
bindings, including route history during reconfiguration. A route must authorize
the work, `write`, each exact `repository:owner/name`, and
`multi-repository` for multi-repository work. Links in evidence are not
repositories. Owner-computer rows and unactivated projects are not candidates.
An already held resume must retain its exact holder, route, binding, attempt
and instruction; the proposal never manufactures a fallback or a ticket.

The workspace rules factory calls the existing
`bind_capacity_store(registry, factory, name=..., context_for=...)` before
`bind_dispatch_rules`. Its manifest names that capacity observer. The factory
supplies a verified `CapacityStore` from the one trusted coordinator host;
`context_for` supplies the typed admission context, registered as
`dispatch.admission-context`. No implicit local coordinator is created.
`otto task ready --free` (optionally `--json`) reads those registered facts
and the single snapshot; it never commits, starts workers or reparses READY.
A preview may still require final custody revalidation under the task guard.

`parse_admission` checks resolved route/account identities, distinct contained
stores, a common verified custody directory and coordinator generation.
The owner provisions the durable domain explicitly; observation cannot create
or reset it. Capacity receipts and per-slot start usage are stored in one
atomically replaced revisioned file per pool, with a persistent pool lock
separate from that file. A store identity, topology, or guard change requires
reconciliation and an authorized migration under the old domain. The read-only
observer returns the full receipt/link/counter union and exact revision at the
requested board frontiers. TD-7 remains the only allocation projection.

`commit_admission` takes the first selected proposal in a pool and one stable
operation ID. TD-3 will compose it using the fresh registered snapshot/context
and the checked HB post binding. It holds the canonical TaskRef guard before
the selected pool lock, checks live source/config/frontier/slot/custody and
capacity, and persists the operation before applying the typed HB effect.
No cross-pool atomic batch is supported. Before the first effect there is no
positive POST outcome evidence, so the durable fence is conservatively unknown
until exact event reconciliation; the unknown outcome retains one charge and
a consumed start, if applicable. An exact same-operation retry reads the
existing receipt without another send; a changed immutable request refuses.
Only an exact authoritative safe-send ready/no-effect receipt can settle a
provisional allocation as refused and release its start budget. Reconciliation
records an exact verified event/attempt/allocation link and retains it across
restarts and lagging board frontiers; only TD-7's shared projection changes
the charge as the corresponding event becomes visible.

**Non-worker custody index (RS1.5, Lead ruling #177 comment 7616660219).**
TD-2b owns the common TaskRef guard and a durable index containing only
canonical (workspace, TaskRef) to safe-send operation ID links. It does not
store payloads, outcomes, holder state or an alternative board parser. The
index uses task-namespaced event IDs from `chatless_event_id`; the registered
HB operation is the exact message-ID marker. The pool store headers anchor the
same provisioned index identity. Under the guard, TD-3 must obtain a fresh
shared snapshot, prepare the typed HB effect, call `guard.register_chatless`
with its exact payload, body, board, sender and safe-send spec, then perform
the first POST before releasing the guard. TD-3 owns command authority,
claim/release/transfer composition and safe-send reconciliation, not TD-2b.
An existing registration means reconciliation only, never another first POST.
`guard.observe_chatless` discovers every indexed operation via the public
safe-send read-by-operation-ID API. Missing/orphaned/foreign linkage or
unverifiable receipts refuse closed. An attempted POST with no visible board
event remains exclusive, even after restart; confirmed receipts require the
exact original verified board event, native target, poster and content digest.
The shared snapshot decides whether visible custody is still live. The
safe-send ready state proves definitive no effect, not a provider list miss.
Prior and alternate worker receipts are checked through RS1.3 observations
under this same guard; unrelated TaskRefs do not consume worker capacity.
Chatless claims always charge zero. No upstream safe-send, board, host or
event-reader change is required.

### Views

`otto/dispatch_views.py` owns the flow, pulse and readiness projections. Each
consumes the one immutable `dispatch.snapshot` plus an injected window and
clock; none re-reads boards, cards or stores and none parses another
command's printed lines. The window is half-open `[start, end)` (default
three hours): status is as of `end`, full earlier history establishes
current state and durations, and boundary events belong to the next window.
Counts deduplicate replays: starts and releases once per attempt, proofs
once per unique valid proof event, accepts once per confirmed terminal
acceptance, blocks per stop event and answers per state-moving answer.
Claim-to-first-proof and last-proof-to-accept samples come only from the
accepted attempt, with null medians when there are no samples.

Pulse renders workspace/release/lane/project levels (unassigned projects
included at workspace level), held tasks with state, next mover, charge and
proof age, per-project in-window timelines, capacity from the snapshot's
single allocation projection, and typed `Signal` flags. Every flag carries
exactly one owner and one clearing action: OVER CAP (orchestrator, lead for
a shared pool), IDLE SLOTS (dispatcher), NO CLOSE (lead), PROOF WAITING
(orchestrator; strictly older than the configured threshold, exactly at the
threshold is not overdue), SILENT CHATS (orchestrator, from HB-4 health via
the `HealthPort` in `otto/dispatch_ports.py`, never an HB-4 calculation
copied into dispatch), EMPTY QUEUE (orchestrator, listing CHECK cards),
PLAN NOT ACTIVE for a queued project, unresolved CHECK, open scope
asks/tool faults, expired or invalid known-red entries, and stale
projection, incomplete-board, capacity-unknown and allocation-unknown
coverage. Incomplete boards or unevaluable health are explicit findings
(`board-incomplete`, `schedule-coverage-unknown`): counts read unknown,
healthy-emptiness flags are suppressed, and the view never renders healthy
on unknown coverage.

Readiness is the card check over the snapshot's one readiness value: an
explicit owner gate with a known next mover and no earlier blocker reads
`WAITING`, while a prose condition with no confirmed evidence reads
`CHECK` with its fix (confirm or repair),
a valid TD-7 condition stamp reads `READY` only through TD-7's own reader,
a done card with a stale projection stays `DONE` plus `projection-stale`,
and no row reads ready-but-check. `otto task ready|flow|pulse` registers
these views; for a dispatch-opted workspace `delivery_guards._task_ready`
delegates to `_dispatch_task_readiness`, which consumes the same snapshot
readiness while preserving the existing source pack preflight, and an
unrelated workspace keeps its existing policy unchanged. Manifest `views`
and `signals` declarations are parsed by `parse_views`/`parse_signals` in
`otto/dispatch_config.py`; a signal may name HB-4's registered health
thresholds via `threshold_ref`, validated against the manifest `health`
reference. TD-6b routes the emitted signals into role queues; admission
equality with TD-2b/TD-3 holders is proven at R, not here.

### Commands

TD-3's package-owned declarations `task-claim.toml`, `task-accept.toml`,
and `task-release.toml` are installed as ordinary DT declarations by the
workspace. There is no separate runner. The workspace registers the command
decision adapters before `bind_dispatch_rules`, then calls
`bind_command_rules` on that registry. Its manifest names distinct trusted
`command_inputs`, `command_store`, `promotion`, and
`decision_authority` bindings (a `projection` binding from an earlier release
is accepted and never called). The command reader composes the existing
`dispatch.snapshot`; fresh reads under the shared guard use the same
invocation-local factory. Command arguments name the exact task, session,
operation or attempt, and a workspace request reference. Arguments do not
authenticate a sender or grant a proof exception.

Claim uses the shared readiness and admission result, and commits a worker
reservation only through `commit_admission`. The chatless path uses the
same task guard and durable HB receipt: the card's dispatcher may register
a bound non-worker holder, and its current scoped orchestrator may register
only itself. The latter requires the canonical sender, actor, subject and
holder to agree, the actual card proof-decider binding, and the same exact
board, scope, task and receipt checks; no worker can use this exception.
A competing operation cannot consume a second start, charge or send.
A same-operation retry reconciles the original request; an unknown outcome
is not a new claim.

The Card adapter supplies any full pre-claim note as opaque
`fields.claim_note` text. The checked reservation renders its canonical typed
payload, followed by a blank line and the entire note, before hashing and
preparing the HB request. A reservation without a note is byte-identical.
The shared reader strictly validates the typed portion and does not
interpret the prose as policy. The task event references the exact
reservation rather than copying the note. All note bytes remain on the
verified original board post.

Release names the exact held actor, generation and attempt, verified stop
or authorized-transfer evidence, all repository branch/head facts (or
explicit no branch), reason, and complete current holder notes. The
existing public held guard authorizes the checked RELEASE; transfer uses
the same release identity and requires a later ordinary claim. A removed
row can release its retained board reservation without creating or changing
a nonexistent row.

After the exact board event is observed, each command appends it to the
plan's task event ref `refs/otto/tasks/<plan>` (`claim`, `release`, or a
`tick` carrying the landed head and closure receipt) — never to `tasks.md`.
The event id derives from the board event, so a replay records nothing new,
and a replayed older event never overrides a later holder's state.

Accept requires the current held proof, exact original receipt per
repository, current authority and review requirements, verified base,
candidate, run and selected ref identities, and the decisions below.
PromotionPort supplies exact selected forward refs and non-forced effects;
no generic merge or Git effect is implemented here. All effects preflight
before a first effect. The shared guard records the immutable acceptance
plan, grants one exact promotion at a time and authorizes MERGED only after
every ref is confirmed. A partial result retains custody. Reconciliation
recovers the exact stored original request (including the original
recipient/reply identity) and reads the exact effect receipt. A missing
or unknown outcome is not permission for another first POST. A proof or
release on an earlier attempt is not automatically authority for a new one.

Stranded acceptance retirement is a single guarded no-effect operation,
not force or abandonment. The ordinary task's bound current orchestrator
records the decision and the dispatcher executes it, under the same
TaskRef guard. It names the exact task, canonical holder with binding
generation, attempt, operation identity, original acceptance record digest,
current relevant store identity/generation/revisions, authority and validity
interval, and positive no-effect evidence for every selected ref and the
unpermitted post. The guard renews the authoritative coverage, reads back
each exact effect through the trusted registered ports, and retains the
immutable request, original record and audit decision. A retired record
resolves the acceptance fence without a MERGED event; it does not itself
release the reservation. An ordinary guarded release still requires its
own evidence. A stale ruling, unknown coverage/outcome, partly confirmed
or confirmed promotion, or an already authorized closure stays fenced.
Never clear the record manually or retry a send under another identity.

### Recorded decisions

The common declaration parser remains TD-7's. Command-specific kinds add
closed subjects and exact gate families: `no-new-failures` for
`proof-result/<repository>`, `forward-proof` for
`proof-binding/<repository>`, `holder-chain` for
`proof-author/<repository>`, and `claims-carried` for
`claims/<repository>`. The manifest must name the corresponding
`dispatch.<kind>` resolver and the exact allowed gate IDs. The trusted
DecisionAuthorityPort resolves the recorded original evidence and current
scoped authority; the consumer additionally checks the full subject,
kind/version, decision identity, validity, conditions and revocation.
Different task, repository, attempt, workflow, run, candidate or gate
never shares a ruling. Conflicting active decisions refuse.

Inherited red compares the complete observed failing-test IDs against a
named completed base run, and needs the orchestrator's exact recorded
ruling; a missing run or a new ID is not a waived test. A forward proof
binds the selected head, exact current plan parent, proven task parent,
run/attempt/workflow and original proof; a separate ruling is required
for each repository. A proof-only child requires an exact verified source
equality and direct parent observation. Earlier-holder proof retains the
original receipt and must be adopted by a current valid held proof with
verified explicit transfer and a scoped holder-chain decision. Released
attempts never revive. Independent repository receipts retain their
original references. Residual claims are empty, expressly allowed by
trusted workspace policy, or carried by a decision binding exact claims
digest and IDs, receiving owner and later responsibility; they are not
reported as passed. TD-6a's existing known-red adapter remains responsible
for owned unexpired exact register entries. Preclaim condition confirmation
stays TD-7's shared readiness decision. Identity, permission, missing
source and uncertain effects are never satisfied by proof exceptions.

### Known-red register

`otto/dispatch_known_red.py` owns the canonical known-red entry schema, the
exact matcher, validity findings and the `known-red` decision reader. The
manifest's single `[known_red]` declaration (`parse_known_red` in
`otto/dispatch_config.py`) binds the register `record_binding`, the register
`steward` and the `matcher`; when a `known-red` decision kind is declared,
the matcher must bind its resolver. The steward is a canonical actor or role
ref and is the fallback owner for unowned entries, because an unowned entry
has no owner of its own to escalate to.

One entry records one known check or test failure: `id`, repository, check
ID, test IDs, exact failure signature, reason, evidence, repair owner,
authorizing decider and authority source, created and expiry instants,
revocation, and explicit bindings of `(TaskRef, gate, candidate SHA or exact
run+attempt)`. There are no wildcard cards, floating branches or blanket
future-head approvals; one entry may list several exact bindings. Structural
errors refuse at parse; semantic validity is reported as findings, so an
unowned or expired entry still parses and can open its obligation.

At evaluation time an owned, authorized, unrevoked entry with
`created_at <= now < expires_at` passes only its named gate when the
repository, check, signature, failing test IDs and one exact binding all
match. At the exact expiry instant it fails. Gate output retains the failure
and the satisfying entry ID; it never reports the test green, and an
unrelated new failure beside the covered IDs still refuses. Known-red cannot
cover a missing or incomplete run, a custody or permission gate, or any gate
other than its bound one. Conflicting duplicate entry IDs fail closed.
An expired entry opens exactly one repair-owner obligation; an
unowned, malformed-owner, unauthorized or conflicting entry opens exactly
one register-steward obligation. Expiry is never silently renewed. This
module records no actual waiver and performs no acceptance or queue effect;
TD-3 consumes the decision reader and TD-6b routes the findings.

### Role queues

`otto/dispatch_queues.py` owns obligation declaration validation, queue
ownership, discharge and escalation. `parse_obligations` in
`otto/dispatch_config.py` parses the manifest `obligations` declarations:
each names one declared signal and must agree with that signal's owner,
clear predicate, action and due rule, and no signal may carry two
obligations. An obligation naming an undeclared signal refuses as
`signal-obligation-missing`, as does any emitted signal with no route
when declarations are supplied; `missing_signal_routes` lists declared
signals with no route.

The builder consumes one immutable snapshot and its typed signals only:
TD-7 `ScopeSignal` facts (exact root subject, snapshot owner, coverage
and verified resolution), TD-4 pulse `Signal` flags, known-red validity
findings, permission-refusal findings and the two-elapsed-opportunities
next-mover predicate. It reads no board, parses no native message and
reconstructs no authority. An obligation exists exactly while its
opening predicate holds in that snapshot, so discharge is substantive:
a verified scope resolution ends only its own ask or fault, a moved
task state or release ends only its own flag, and a reply, relay or
session handoff ends nothing. Permission refusals stay with their
decider. Every base obligation has exactly one owning role; a signal
seen through both a scope signal and a derived pulse flag, or through
both a register entry and a snapshot finding, routes once.

Due rules are `seconds` from the opening evidence or
`elapsed_opportunities` for the named role, counted from the slot table
and clock alone; served ticks are recorded as evidence only and never
satisfy a due rule. When an obligation is overdue, the next role up its
declared escalation chain sees the same obligation identity with
`escalated_from` set: a labelled copy, never a second owner or count,
and never permission to act in place of the decider. Queues filter by
span (project, lane, release, workspace including unassigned projects)
and by `--owed-by` role; `otto task queue` registers the view beside
`ready|flow|pulse` over the one snapshot reader. Expired known-red
entries belong to their repair owner and unowned or invalid entries to
the register steward, each exactly once. Cross-reader agreement
(readiness, admission, pulse and queue on one fixture) is proven at R
by `tests/test_dispatch_join.py`, authored here and not run by this card.

## 21. Public read seams (P1-4)

The framework publishes the read half of the [five contracts](../dev/technical-philosophy.md#3-public-seams-and-the-extension-ladder)
as four named callables. Each is reachable from outside `otto/` with no `_`
reach, and each returns or refuses through the single `P1-0b` channel
(`otto/outcomes.py`): a seam *returns* an `Outcome`, and a refusal is an
`Outcome.refused(code, detail, where=...)`, never a bare `ValueError`. A caller
that wants the exception form calls `Outcome.raise_if_refused()`, which raises
`Refused` — itself a `ValueError`, so a caller guarding only malformed input
still catches it. None of these seams writes: they open no file for writing,
call no provider and mutate no record — a read seam returns a snapshot or a
refusal.

| Seam | Returns on success | Refuses when |
| --- | --- | --- |
| `otto.workspace.resolve(root, *, validate_registrations=True)` | `Outcome.resolved(workspace=Workspace)` | the declaration is malformed (`code="located-error"`, carrying `where`), or the root is missing or has no `otto.toml` (`code="unresolved-binding"`) |
| `otto.application.describe(target, *, validate_registrations=True)` | `Outcome.resolved(description=dict)` — `name`, `root`, `paths`, `record_kinds`, `views`, `view_errors` | resolution of `target` refuses; the refusal is returned unchanged |
| `otto.core.documents.parse(pattern)` | `tuple[str, ...]` of normalised glob segments | never (a pure string function) |
| `otto.views.plan(target)` | `Outcome.resolved(views=(...), errors=(...))` — each view is `{"name", "target", "region"}`, `errors` the non-fatal diagnostics | resolution of `target` refuses, or a registered view adapter fails (`code="unresolved-binding"`) |

`target` is a workspace root or an already resolved `Workspace`. `Workspace` is
the public type of a resolved root, re-exported from `otto.workspace`.
`documents.parse` is the one home per parser (`P1-2`); `views.plan` reads the
built-in and declared views without writing them; `workspace.resolve` is the
one entry to the read model; `application.describe` is the facade that composes
the two.

## Reading the pulse: `otto pulse`, `[[repos]]`, `[[surfaces]]` and the task event ref

`otto pulse [scope] [--window <duration>] [--at <ISO>] [--json]` is the one
read-only projection over output, flow, cause and effort. It writes nothing:
no claim, resume, wake, close or publication follows from a read. It reduces
evidence per scope and never sums a child's totals, so `children` carries one
already-reduced report per child. `--window` is a positive duration (`30m`,
`24h`, `7d`), `24h` by default; `--json` emits the same document the human
render reads, at schema `otto.pulse/1`; `--at` reads that instant and, because
every source is then asked to prove it, reports `historical_unavailable` for
any source that cannot reconstruct it rather than today's state. A scope the
workspace does not declare is refused before any read is spent.

**Five zooms, one parser.** `workspace:<name>` (the default), `release:<id>`,
`lane:<id>`, `project:<slug>` and `task:<project-slug>/<card-id>`. Grouping
coarser than the scope is refused and a leaf scope returns itself.

**Four axes.** *Output* is the deliverable lifecycle `in-progress`,
`in-review`, `accepted`, `live`; *Flow* counts each card's readiness `READY`,
`HELD`, `WAITING`, `CHECK`; *Cause* resolves the wait graph to roots with an
`owner`, an `action`, their `holds` and their `frees_now`; *Effort* reports
`wakes`, `cost_usd`, `control_accepted`, `served`, `missed`, `unscheduled` and
`dark` as a denominator only, so an unattributable number is `null` and never
`0`.

**One verdict per scope, first-match-wins:** `UNKNOWN`, `JAMMED`, `MOVING`,
`DRY`, `GATED`, `QUIET`, `DARK`, `SPINNING`. A scope whose required sources are
incomplete reads `UNKNOWN`, never `MOVING` or `DRY`, and `coverage.reasons`
names the axis, the source, its owner and the repair action.

### `[[repos]]` and `[[surfaces]]`

Two optional top-level keys decide what counts as product output.

`repos` is an array of `owner/name` strings or closed tables with exactly
`ref`, `role` and `control`. `role` is `deliverable` (the default) or
`control`. `control` is a list of relative globs; a repository declared with
`control` is classified per change — mixed changes ship product, and a change
whose paths cannot be read is never proof of control. Only deliverable changes
advance the output axis, so records, docs and planning churn never read as
product progress. A workspace that declares nothing keeps today's behaviour,
and a workspace that declares no deliverable source reads `UNKNOWN`.

`surfaces` is an array of closed tables that bind a record kind or a registered
read-only reader to the four lifecycle steps: `{kind, steps}` for a declared
record kind whose statuses map onto `in-progress`, `in-review`, `accepted` and
`live`, or `{reader = "<registered name>"}` for a surface reader that returns
`StateRead({'changes': [...]})`. A duplicate `kind` and an unknown status or
step are refused at their declaration line. A surface reader is invoked, never
imported by core; a repository the registry does not name is refused.

### Attribution and `.otto/branch-policy.toml`

Output is attributed by a change's own branches, never its title. A branch
names a scope when it begins with `<slug>`, `lane/<slug>`, `project/<slug>`,
`task/<slug>`, `records/<slug>` or `review/<slug>`; an exact name outranks mere
nesting, so `task/<project-slug>/<card>` is that card's work and not only its
project's. A change several scopes claim is attributed to none of them and
reports its candidates; a change that names no scope stays unattributed and is
disclosed rather than assigned to the scope being read.

A project may also declare the base branch its pull requests target in
`.otto/branch-policy.toml`, read **only** from the trusted ref (`origin/main`,
or the remote default branch), never from a pull-request head:

| Key | Meaning |
| --- | --- |
| `schema` | Exactly `1`; any other value is refused |
| `trunk` | The trunk branch name, `main` by default |
| `default` | The policy every project without its own entry resolves; absent means no default |
| `projects` | A table of project slug to policy |

Each policy names exactly one `kind`: `direct-to-main` (base `trunk`);
`project-branch` (base `project/<slug>`, or `project/<slug>` derived from the
project key in a `default` entry); or `release-train`, naming `release` and
`plan` (base `release/<n>/plan-<nn>`) or a `pattern` (base any matching
branch). An unknown field, an unknown kind, an invalid branch name, a
non-positive release or plan, a slug that disagrees with its project key, and a
declaration that cannot be read are each refused rather than defaulted. A
declared base claims a pull request by its base or head, `integrates` names the
bases a merge may legitimately target, and a merge into an undeclared base is
reported rather than silently counted. `python3 -m otto.policies check-pr
--repo . --project <slug> --base <ref>` resolves one verdict without the
command surface.

### `otto task-events`

Execution state — a claim, a tick, an untick, a hold, a release, a route
override, a board reference, evidence — is appended to one Git ref per plan,
`refs/otto/tasks/<plan>`, under compare-and-swap. It is never a pull request and
never a committed `tasks.md` cell, so routine progress opens no review and
cancels no `main` CI. `otto pulse` folds exactly these events.

`otto task-events emit|sync|show` is the whole command surface: `emit` appends
one typed event (`--plan`, `--task`, `--kind`, `--actor`, with `--commit`,
`--route`, `--reason`, `--board`, `--meta` carrying the kind's payload), `sync`
brings the remote ref into the local one and pushes nothing, and `show` prints
the projected per-task state, with `--json` adding the raw events on every verb.
`--repo` selects the repository holding the ref (`--root` by default).
Publication, authority and the refusal rules are "Task event publication" in
§20 above; the kinds are declared in `otto/task_events.py`.
