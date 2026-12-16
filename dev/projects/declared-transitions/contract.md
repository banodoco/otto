# Declared transitions — DT-1 contract

**State:** specification candidate for RS1; no implementation, consumer migration, publication or live send is claimed. **Task:** DT-1. **Base:** `737ceadf7a0b139d3eed51942d23de548d83f7f8`. The [inventory and proof record](evidence/dt-1.md) is the source map for this contract. The task changes only these two documents. DT-2 owns the eventual amendment to the root `docs/contract.md`.

## 1. Authority, sources and an explicit divergence

The [task](tasks.md), [inputs](inputs.md) and dispatch brief govern this design. D1 selects opt-in `transitions/*.toml`; D2 creates no dependency on release-lane delivery; D3 keeps Discord and X adapters in Marketing; D4 permits only a separately owner-approved scratch Discord proof, with X faked. Those are recorded owner decisions in the inputs, not evidence that any send has happened.

Dispatch reads used these immutable identities:

| Source | Full identity |
| --- | --- |
| Otto main, including this project's instructions | `72bb074507fc07faac59c135bf8312bc2aa12484` |
| astrid-dev main | `379d61682c0dcaa710fa494f2bd4dafb3a8e419a` |
| Astrid Marketing main | `ff9a8107951c5619404c9fd6dac80c02191f2b08` |
| Historical landed Plan 117, used only to locate the required evidence rules | `03c0903fb3b892e47d83d04a2fc92f0dc934dc4a` |
| Borrowed worker procedure, as dispatched | `16146226611552b125b227b1c8d9b9d4ae3624bc` |

The inventory compares these with every planning identity in `inputs.md`, verifies the old tags and Plan 117 landing, and separates observed code, upstream dispositions, recorded owner decisions and unverified external claims.

### Evidence oracle ruling and named divergences

The [dispatcher ruling of 10 December](https://github.com/banodoco/otto/issues/131#issuecomment-7572193488), answering [the source conflict](https://github.com/banodoco/otto/issues/131#issuecomment-7572142628), selects **the strict DT-1 specification**. Keep the task criterion unchanged, record the differences below in both documents, and make no astrid-dev assertion or outcome change in DT-1. The dispatcher flagged its reversible ruling for the orchestrator's review; RS1 reviews this contract before DT-2.

| ID | Observed dispatch behavior | Normative DT-1 requirement and later owner |
| --- | --- | --- |
| DIV-1 | Close accepts absent READY-PROOF and an unclaimed ordinary card: Dev `scripts/otto_dev.py:4038–4068`; tests `1261–1276,1765–1774`. | Holder READY-PROOF **and** merged-head focused proof are independently required for an ordinary code-card close. DT-5's authorized trial owner must reconcile the conflicting assertions. |
| DIV-2 | `_dev_close_run:3880–3927` accepts a descendant run and only warns on incomplete/non-success. Accept `4484–4534` checks run metadata and named exceptions. | Exact merged candidate and actual focused outcomes, with only explicit, evidenced decision alternatives. A warning is not an implicit waiver. DT-5 owns any authorized outcome change. |
| DIV-3 | Neither current close nor accept reads focused jobs/logs or rechecks `run_attempt`. | The local Actions evidence reader checks the attempt again after jobs/logs; changed/incomplete evidence refuses. DT-5 owns restoration/adaptation, not DT-1. |
| DIV-4 | Close uses live REST refs; `--checkout` is unused. Local fetched-ref helper remains for other commands (`3665–3669,4042–4055,5037–5041`). | Preserve repository identity and fetched-ref evidence in the strict closure route. A different evidence venue needs an explicitly reviewed equivalence, not an accidental parser substitution. |
| DIV-5 | Close warns on an unrecorded session, copies free review text, and does not check cleanup (`3976–3990,4056–4067`). | Compare canonical recorded actors; require applicable cleanup attestations and either matching review evidence or the explicit no-review-stop route. Do not manufacture an approval or a cleanup fact. |

These are deliberate upstream changes, described by merged [astrid-dev PR #3045](https://github.com/banodoco/astrid-dev/pull/3045), merge `afad36d3109c718c9ca1b5b54d14ac361e86f57d`. They are **not current parity claims** and are not newly verified owner wording. The current immutable PR-source-head check per repository remains present (`5846–5946`). The required historical rules are mapped individually in the inventory. DT-5 must obtain its authorized assertion changes before changing incompatible tests; DT-M2 must still explain every shadow difference. This document supplies no permission to alter either source.

## 2. Boundary and admitted vocabulary

Otto supplies binding, ordering, source locations, typed results and generic record operations. A workspace supplies its policy, its authoritative actor/state readers, and any provider adapter. A declaration has no expressions, conditionals, loops, imports, shell fragments, environment expansion, arbitrary callable paths or executable templates. A named local rule is trusted repository code, registered at one known module, and is the escape hatch for actual domain logic.

Existing Otto behavior is reused, not relabelled as new work: `Guard.from_check`, `Effect`, `Receipt`, guard aggregation, effect preflight, template writes, exact keyed-row updates, ticks, issue/comment effects, registered views, record/relationship readers and pipeline checks. Otto's delivery-ready/completion/qualification registrations already exist at the dispatch pin; this project neither replaces their policy nor silently opts a workspace into delivery. Source: Otto `transitions.py:39–279`, `effects.py:94–384`, `views.py:176–229,497–550`, `delivery_guards.py:707–721`.

The following is the complete admission list for DT-3a; no additional generic policy follows from the examples.

| Facility | Treatment and exact contract | Failure or independent second use |
| --- | --- | --- |
| Record/field/status binding and `field-in`, `field-present` | Bind an existing `RecordRef`; read a named field/status and compare with literal declared values. No lifecycle vocabulary or transition graph is inferred. | Dev active-plan checks (`2397–2398,4009–4010`) and Marketing campaign/post fields (`workspace.py:173–212`). |
| Unique row binding | Select one live exact-header table, then one row by a declared immutable key or tuple of keys; absent, malformed or duplicate matches refuse. Reuse Otto's table parsing and task-ID reader. Selection and writing go through the one shared row writer in `otto/effects.py`, extended by DT-3a under RS1.2 (§4.1); `otto/builtins.py` holds no second row writer. | Dev task IDs (`otto_dev.py:466–473,1013–1025`) and Marketing's multiple same-channel/same-day deliverables (`workspace.py:57–63,128–159`; package template `33–38`). A line number or channel alone can select the wrong post. |
| `actor-allowed` | Compare complete canonical `(role, session)` values against a resolved set; never compare a mailbox string with a session ID. Source resolution and delegation policy stay local. | Dev role/session checks (`930–983,3744–3754`) and Marketing's permitted-poster rule (`agent/start.md:43–44`, channel records `13–15`). |
| `set-field` | Set a declared existing header/frontmatter field or non-key row cell; preserve unrelated bytes, expected source identity and idempotence. Status is an ordinary field. | Dev status/owner changes (`2300–2303`) and Marketing campaign activation/confirmed Posts cells. |
| `append-row` | Append one completely supplied row to a uniquely selected table named in the effect inputs from an existing owner record (contained file/section, exact header, immutable key columns, full row; §4.1). No new binding kind: a row binding still requires an existing row. Its immutable key is absent (insert), or already present with the same authored values (identical retry, no-op); conflicting content, duplicate table/key and a changed target fail before writes. It grants no approval. | Dev review finding insertion/collision handling (`5504–5544`) and Marketing's independently keyed planned Posts (`templates/piece/README.md:42–47`, package template `33–38`). These are two authored table uses, not two proven live send implementations. |
| `tick-row` | Reuse `tick_table_row`; a caller supplies the approved suffix, and this primitive does not judge its proof. | Already exists: Otto `effects.py:255–274`; Dev review/task progress uses. |
| `record-template`, `update-row` | Declaration bindings over the existing exact-previous-content and exact-row effects. No second implementation of their file/row writer: `update-row` calls the shared writer in `otto/effects.py` (`update_table_row` over `_row_effect`), extended by DT-3a under RS1.2 with table identity, compound key and expected relevant values (§4.1); `otto/builtins.py` only adapts declarations to that writer. | Otto `effects.py:125–165,174–252`; existing Dev factories. |
| `board-issue`, `board-comment` | Bind existing Otto effects and their safe confirmed outputs. Message/envelope/routing policy remains local. The old list-marker retry guarantee is not strengthened by a new name. | Existing effects `354–384`; concrete duplicate-issue failure [Otto #71](https://github.com/banodoco/otto/issues/71). Safe-send/result binding owns the missing guarantee. |
| `refresh-views` | Invoke selected registered views, or all registered views, using the existing ownership/target checks. Preflight projected inputs before writes; apply after the relevant record effects. | Dev catalog generation (`673–710`) and Marketing five view families (`workspace.py:293–368`). |
| Confirmed-result binding | Carry a typed, durably recoverable confirmed result from a named earlier effect into a stable record/row target. | Dev board number/comment URL (`2289–2348,5565–5598`), Marketing post URL, and #71's lost/list-delayed result. DT-2 owns binding; DT-3b owns send recovery. |

**Not admitted:** `weekday`, `date-window`, an Astrid review/closed-line parser, a release-carry engine, a generalized format language, a generic Git merge/fast-forward effect, or Discord/X provider implementations. Friday has only Marketing's proposed use. Keep it a named Marketing rule. Git fast-forward remains an existing local effect. `submit-formats.json` stays the single authored body-format source.

## 3. Declaration and registry schema

### 3.1 Opt-in and discovery

Extend the existing closed `[transitions]` table with optional `directory` and `rules`, retaining optional `register`:

```toml
[transitions]
directory = "transitions"
rules = "register_transition_rules"
# register = "register_legacy_transitions"  # optional coexistence
```

At least one of `directory` or `register` is required. `rules` requires the existing `[adapters].module` and is a bare export name in that module. `register` keeps its existing adapter requirement. A built-ins-only directory needs no adapter. `rules` alone is not an opt-in. An absent `[transitions]` table leaves legacy behavior unchanged and does not scan a conventional folder. A configured absent directory is an empty inventory.

Discover only direct `*.toml` children, sorted by relative path. A file's stem is its command name; it must equal `name` in the file. The directory and files must be ordinary contained paths: reject absolute/drive/UNC paths, `..`, backslashes, control characters, symlink components, escaped or unreadable files, and a configured non-directory. Do not expand environment or home syntax. Duplicate names/aliases, unsupported versions, unknown keys and wrong types have file/line diagnostics.

Structural discovery and structural validation **must not load a trusted module or registry**. The current `load_workspace(validate_registrations=False)` still imports its adapter (`config.py:1028–1042`); it is not sufficient for this new inspection boundary. DT-2 must separate declaration parsing from registry loading.

Use a new plural discovery surface, `otto transitions list` and `otto transitions show NAME`, for declaration metadata and source. These perform no state read, check callback, effect preparation/probe, provider call or write and need no credentials. Keep **every** existing singular invocation, including `otto transition list` and `otto transition show`, as an invocation of that legacy command name. The new plural commands do not steal those names. Runtime declarations may also be invoked through the singular surface.

Ordinary `otto check` reports every malformed declaration with its source and line. It may load the trusted registration factory to validate exported names, metadata and collisions, just as existing check discovery loads trusted registrations; it must not invoke a transition's reader, predicate, effect factory, probe or provider. Module/factory import is trusted, read-only by contract, and is explicitly different from structural inspection. Existing ordinary workspace checks still run as before.

On invocation, a duplicate command between a valid declaration and a legacy/local registration is an error for that command, never silent precedence or fallback. Check reports all collisions. Preserve the existing package-delivery/local override rule for unrelated legacy commands (`transitions.py:173–208`). A malformed unrelated declaration makes `otto check` fail but does not prevent invocation of a uniquely named legacy command; validate the selected declaration and global filename identities, rather than executing the broken file. A malformed file whose stem is the requested legacy name is a conflict, not permission to fall back. These cases are separate fixtures.

### 3.2 Closed command schema

Every command file uses `version = 1`, a nonempty token `name`, and a one-line `description`. Arrays retain authored order. The top-level keys are exactly `version`, `name`, `description`, `arguments`, `state`, `bindings`, `authority`, `guards`, `effects`. No inheritance or included fragments are needed for the four examples.

| Key | Shape |
| --- | --- |
| `arguments` | Ordered array. Each entry has `name`, `type` (`string`, `integer`, `boolean`), either positive `position` or nonempty `flags`, optional `required`, `repeat`, `choices`, `default`, `help`. Unique names/flags/positions; positionals are contiguous. Boolean options are flags with false default; repeat produces an ordered array (empty default). No abbreviations. Names such as `as_role` may bind flag `--as`. `--dry-run` remains reserved to the runner. |
| `state` | Optional closed table `{reader = "registered-name"}`. One invocation-local reader, described below. A reader sees the immutable invocation arguments and records; no declaration supplies Python. |
| `bindings` | Ordered array with unique `name`, `kind = "record"` or `"row"`, and the fields in §4.1. The closed set has no append binding kind; `append-row` names its not-yet-existing row in its own effect inputs from an existing record binding (§4.1). |
| `authority` | Closed table `{actor = ValueRef, allowed = ValueRef, roles = [literal roles], source = SourceRef}`. Compiles to `actor-allowed`; no default actors/roles. **Required for every effectful declaration** and exempt only when effect-free; see “Authority requirement and readback traces” below. |
| `guards` | Ordered array with unique `id`; exactly one of `builtin`, `rule`, `check`; fixed `inputs` map; optional `context` only for `check`; `source` identifying the declaration/rule. A local rule may additionally declare `satisfied_by = [registered decision-reader names]`. |
| `effects` | Ordered array with unique `id`; exactly one of `builtin` or `rule`; fixed `inputs` map; optional `purpose = "fix"`; optional `record` result binding; optional `requires = [prior effect IDs]`. References to results may name only earlier effects. A non-empty array makes the declaration effectful and triggers the authority requirement below. |

`ValueRef` is a table with **exactly one** of `literal`, `arg`, `binding`, `state`, `result`. `literal` contains ordinary TOML data without expansion. `arg`/`binding` are exact declared names. `state` is a fixed dotted field path in the reader's declared output; `result` is `effect-id.field` in an earlier effect's declared result. Dot selection only selects immutable fields: no indexing, wildcard, arithmetic, concatenation, substitution, comparisons, fallbacks or method calls. Nested `inputs`/row-update maps are literal field-name-to-ValueRef maps. Lists contain only literals or ValueRefs of the declared parameter type; they do not imply iteration or filtering. A missing optional argument remains absent, not the string `"None"`. A consumer rule decides what absence means.

`SourceRef` is a located workspace path/anchor or an immutable external permalink. Structural errors cite the TOML line; runtime findings also cite the actual record/rule location. Source metadata describes provenance and never grants authority.

Argument types, repeat/default semantics and destination keys are validated before any callback. Usage errors keep exit 2. A valid invocation returns the existing receipt and exits 0 only for successful applied/no-op/dry-run results; refusal or execution failure exits 1. The Dev wrapper keeps its existing command spelling and status conversion (`scripts/astrid_dev.py:30–51`).

#### Authority requirement and readback traces (RS1.1)

A declaration is **effectful** when its `effects` array is non-empty. Any entry counts: a `builtin`, a `rule` effect factory, and a `purpose = "fix"` effect alike, because each can write or post. Effectfulness is decided by the declaration alone, never by a runtime result: a rule factory that would return an empty tuple for this invocation is still an effect of the declaration. A `reconcile`-only path that records confirmed results is likewise effectful, since recording writes.

Every effectful declaration **must** declare the closed `[authority]` table. There are no default actors or roles, and no substitute: an arbitrary predicate or built-in guard, however named, does not satisfy this requirement, and no local-guard equivalent is retained. Only the `[authority]` block, compiled to `actor-allowed` (§2), counts. The active actor passes only when **both** hold: the resolved canonical `(role, session)` actor is a member of the resolved `allowed` set, and the actor's role appears in the declared `roles` list.

Missing and unresolved authority refuse with zero effects, in two located forms:

- **No `[authority]` block on an effectful declaration** is a structural refusal (`missing-authority`). `otto check` fails it at the declaration file and the line of the command's first `[[effects]]` entry (naming the command), and selecting the command refuses at structural validation, before the state read, bindings beyond structure, guards, effect factories or any preflight. The finding cites the declaration path; no reader or factory runs; zero writes or posts occur; exit is 1.
- **A present block that cannot be resolved** — the `actor` or `allowed` ValueRef resolves to no value, or the state reader reports the actor unknown — is a Gate, `authority-unresolved`, located at the block's `source` and the declaration. It aggregates with the other independent gates in one pass (§§5–6). An actor that resolves but is outside the recorded permission (not in `allowed`, or its role not in `roles`) is likewise a Gate, `authority-denied`, at the same locations. On any of these refusals no effect applies, including a fix (§5).

An **effect-free inspection declaration is exempt**: with `effects = []` and no effect factory it may omit `[authority]`, no authority gate is synthesised, and it runs read-only subject to its guards. If an effect-free declaration does declare `[authority]`, the block is evaluated normally; declared authority is never silently ignored. The module-free `otto transitions list/show` inspection (§3.1) needs no authority in either case and runs no callbacks.

**Legacy invocation is unchanged.** This requirement applies only to TOML declarations discovered under `[transitions].directory`. A legacy Python `Transition` supplied through `[transitions].register` keeps its existing semantics exactly — including an empty `guards` tuple — and gains no authority prerequisite. The four §8 specimens all have non-empty `effects` and declare `[authority]`, so they remain valid under this rule without change.

The minimal readbacks below pin the outcomes. They share this skeleton; `test.actor-state` is a DT-2 fixture reader returning the stated `actor` and `allowed_actors`, and no trace writes or posts except the valid case's single declared field write. DT-2 executes these exact fixtures (§9).

```toml
version = 1
name = "note-set"
description = "Set the note field on the bound record"
arguments = [
  { name = "record", type = "string", position = 1, required = true },
  { name = "session", type = "string", flags = ["--session"], required = true },
]
[state]
reader = "test.actor-state"
[[bindings]]
name = "target"
kind = "record"
record_kind = "note"
id = { arg = "record" }
```

**Trace A — missing authority (built-in effect).** Append the effect below and no `[authority]` table:

```toml
[[effects]]
id = "set-note"
builtin = "set-field"
inputs = { target = { binding = "target" }, field = { literal = "Note" }, value = { literal = "ready" } }
```

Outcome: structural refusal `missing-authority`, located at `transitions/note-set.toml` (first `[[effects]]` line); `otto check` fails; invocation exits 1 with the reader and every factory uncalled, and **zero writes or posts**.

**Trace A2 — missing authority (factory may return empty).** Replace the effect with the rule effect below — its factory returns `()` for this invocation — and still declare no `[authority]`:

```toml
[[effects]]
id = "maybe-write"
rule = "test.maybe-write"
```

Outcome: identical structural refusal before the factory is called; the runtime empty result is irrelevant, and **zero writes or posts** occur.

**Trace B — actor outside the recorded permission.** Declare authority and the Trace A effect:

```toml
[authority]
actor = { state = "actor" }
allowed = { state = "allowed_actors" }
roles = ["manager"]
source = "test/authority.md#note-set"
```

With fixture state `actor = (manager, sess-2)`, `allowed_actors = [(manager, sess-1)]`: Gate `authority-denied` located at `test/authority.md#note-set` and the declaration, exit 1, **zero writes or posts**. A role outside `roles` (e.g. `(dispatcher, sess-1)` against the same block) is the same Gate. With fixture state reporting no actor, the Gate is `authority-unresolved` instead, with the same zero-effect outcome.

**Trace C — valid recorded actor.** The same declaration with `actor = (manager, sess-1)`: the actor is in `allowed_actors` and its role is in `roles`, so the authority step passes; the `set-note` effect preflights and applies once, the receipt exits 0, and a retry is the existing idempotent no-op.

**Trace D — effect-free inspection, exempt.** The skeleton with a top-level `effects = []` declared before `[state]`, no `[[effects]]` entry and no `[authority]` table: no `missing-authority` finding is raised, the command runs read-only subject to its guards, exits 0, and writes or posts nothing because it declares no effects.

### 3.3 One named-rule registration contract

The configured export is called with `Workspace` and returns one immutable `RuleRegistry`, containing four disjoint named collections: `readers`, `predicates`, `effects`, `decisions`. Each entry declares its name, source, accepted parameter/field types and result shape. Bare names may contain a local namespace separator, e.g. `dev.card-state`; that string is looked up in the registry and is never imported. Duplicate, unknown, wrong-kind, wrong-signature or wrong-return-shape entries fail at their declaration before writes. Do not accept arbitrary import paths or shell strings as rule names.

The semantic callback interfaces are:

| Kind | Inputs and output | Permission |
| --- | --- | --- |
| Reader | `read(Invocation) -> StateRead(values, findings)` | Read-only. One call for the entire invocation; no effects. Values are an immutable typed field map, with source identities and explicit unknowns. |
| Predicate | `check(Context, bound_inputs) -> list[Gate | Decision | str]` | Read-only. Empty list passes. No mutation of arguments/state and no effect execution. |
| Decision reader | `resolve(Context, bound_inputs) -> DecisionEvidence | MissingDecision` | Read-only. Verifies a named, scoped recorded exception; never grants one. |
| Effect factory | `prepare(Context, bound_inputs) -> Effect` or a finite ordered tuple of `Effect`/result-capable wrappers | Read-only preparation/probes; only each `apply()` may write. A tuple permits existing local multi-repository operations; it is not a TOML loop or an unevaluated plan program. |

`Invocation` contains command name, root, immutable parsed arguments, local record snapshot and source locations. `Context` additionally contains the one state result, resolved bindings and canonical actor. Callback metadata is checked without calling its runtime body. The trusted adapter factory itself is not a sandbox; import-time/provider/write behavior violates this contract and is covered by spies in DT-2 fixtures.

A result-capable wrapper keeps the existing `Effect(name, kind, needed, apply)` API intact, with declared safe result fields and a read-only `confirmed_result()` resolver. Its ordinary `apply()` still returns a safe display string or `None`. The resolver returns `ConfirmedResult(operation_id, payload_digest, target_identity, values, evidence)` only from a confirmed durable/provider result. The runner must not scrape a display string for an issue number. Existing effects with no result capability remain valid; binding a result from one is a structural/registry error.

## 4. Bindings and invocation state

### 4.1 Argument to record or keyed row

A record binding has `name`, `kind = "record"`, `record_kind` and `id = ValueRef`. Resolve the configured kind/ID policy against the invocation's record snapshot and require exactly one record. The result is a stable `RecordHandle(ref, source, source_identity)`, not a caller-chosen filesystem path. Dev's local reader resolves a plan number or exact folder to its canonical project ID once; Otto does not learn Astrid numbering policy.

A row binding has `name`, `kind = "row"`, `owner` (an earlier record binding), optional contained sibling `file` (e.g. `tasks.md`, otherwise the owner's source), optional literal `section`, exact `header`, `key_columns`, equally sized `key` ValueRefs, and optional `key_mode = "task-id"`. Default mode is literal text equality; task-ID mode uses the existing leading task-ID reader and only the first column. Require one matching live table and one well-formed matching row. Missing or multiple candidates are gates. Store the key plus source identity, not the line number. Re-resolve the same identity at apply; never update the first match.

Key fields are immutable within the operation; effects cannot update them. Non-key updates preserve unrelated text, indentation, row delimiters and line endings. On a changed target, re-resolve and check expected relevant input bytes; do not overwrite an intervening authored change. This preserves current per-file effect protections, not a new guarantee of concurrent writers in one checkout.

#### Shared row writer extension: table identity, compound key, expected values (RS1.2, owned by DT-3a)

The row binding above promises a uniquely selected table (optional `section`), a key or tuple of keys, and an expected-relevant-input check at apply. The existing writer cannot yet keep that promise: `otto/effects.py` `_row_effect` / `update_table_row` take one `key_column`, search every same-header table in the file, compare one cell, and have no invocation-snapshot parameter. A thin wrapper in `otto/builtins.py` cannot supply tuple selection or section scoping through that API. RS1.2 therefore assigns the bounded extension of this one shared writer to **DT-3a**. This card amends the contract only; it changes no code and reserves the symbols below for DT-3a against other lanes (DT-2, DT-3b and DT-4 must not edit them).

**Ownership and reservation.** DT-3a owns, in `otto/effects.py`: `_row_effect`, `update_table_row`, and `tick_table_row` only insofar as it internally shares the successor helper (its public signature and behaviour are unchanged, and no compound tick is admitted in v1); plus focused tests in `tests/test_effects.py` and the binding/built-in tests that exercise it. If DT-3a introduces one shared successor helper, it lives in `otto/effects.py` and is the only row-selection/splice path used by `update_table_row` and, internally, `tick_table_row`. `otto/builtins.py` (DT-3a) adapts resolved declarations to this writer and contains **no second file/row writer**: no table scanning, key matching or cell splicing is reimplemented there. Section-aware selection is implemented inside `otto/effects.py`, reusing the existing table parsing (`_tables`/`_cells` semantics) and the existing fence-aware level-2 heading rule; `otto/templates.py` and `otto/markdown.py` need no change for this card.

**Reserved extension API.** DT-3a extends the shared writer with three optional keyword arguments whose defaults preserve every existing call:

| Parameter | Shape | Rule |
| --- | --- | --- |
| `section` | `str \| None`, default `None` | Table identity scope. `None` keeps legacy behaviour: search the whole file. A string names the single level-2 heading with that literal title (fenced code ignored, as in Otto's existing section rule; the span runs to the next level-2 heading). Zero or multiple such sections refuse. |
| `compound_key` | ordered sequence of `(column, value)` pairs, or `None` | Compound selection: a row matches only when **every** pair's cell equals its value (trimmed cell text, as today). Columns are distinct members of `header`; values are valid cells. Mutually exclusive with the legacy single-key form (`key`/`key_column`/`task_id`): supplying both forms, or neither, is a factory-time `ValueError` before any write. `task_id` remains legacy-only, first column only. |
| `expected` | mapping of column to cell text, or `None`, default `None` | Expected relevant values: a snapshot of the selected row's named cells (key columns and the columns the effect will update), captured when the effect is constructed at preflight. `None` (every legacy call) means no snapshot check and today's reread-latest behaviour. |

`update_table_row` keeps its existing positional shape; `key` becomes optional only so the compound form can omit it, and existing single-key and task-ID calls — positional `key`, `key_column=`, `task_id=True` — keep their exact behaviour, including rereading the latest file at apply and not restoring a stale other row. Updates still may not name any key column, single or compound. A selected row must be exactly one well-formed match: absent, malformed or multiple matches (including a duplicate tuple in the selected table) refuse, as today.

**How the declared-binding path supplies the extension.** At binding resolution the binder resolves the row binding to a table identity — contained `file`, optional literal `section`, exact `header` — plus the ordered key columns and resolved key values. The built-in `update-row` (and a `record` completion writing through it) then calls the shared writer with `section=` the binding's section (or `None`) and `expected=` a snapshot of the selected row's key cells and every column named in the effect's `values`, read from the live file when the effect is constructed. Key matching follows the binding's mode: a literal-mode binding (including a single-column one) passes `compound_key=` the ordered `(key_column, key_value)` pairs in declaration order, while a `key_mode = "task-id"` binding passes the legacy single-key form with `task_id=True` — section scoping and `expected` apply in both modes, and legacy Python callers keep the single-key form with the new parameters omitted. For a deferred result value (e.g. a confirmed `Link`), the snapshot still records that cell's preflight value, so an intervening edit to it refuses at apply even though its new value is known only after confirmation. The writer stores no line number: at apply it re-resolves the same table identity and key, checks `expected` if given, and splices into the latest file bytes.

**Apply-time rule.** Re-resolve the table identity — the candidate exact-header tables in the file, or in the single named section when `section` is given (zero or multiple such sections refuse) — and the key to exactly one well-formed row across those candidates, as the legacy whole-file search does today; then, if `expected` is given, every expected cell must still equal the live cell. Any mismatch — table moved or duplicated, key now absent or duplicate, or an expected relevant cell edited between preflight and apply — stops that effect as a changed target with **zero writes**; a fresh invocation re-resolves from the new state. Edits outside the expected cells (another row, another column of the same row, or anywhere else in the file) do not refuse: the writer rereads the latest bytes and splices only the selected cells, preserving the intervening edit. This is the existing byte-preserving writer reused, not whole-checkout concurrency protection; the narrower `expected` snapshot is deliberate, and differs from `append-row`'s whole-table snapshot below because an append's key-absence claim depends on every row of the selected table, while an update's claim depends only on its key and target cells. Dry-run performs the same selection and `expected` check read-only. Idempotence is unchanged: when the live selected cells already equal the requested values, `needed()` is false and apply writes nothing.

**Worked traces (RS1.2 readbacks).** DT-3a executes these exact fixtures (§9); this card supplies the traces, not an engine run. The table is the §8.4 Posts shape; in all four rows `Status` is `approved`, `Approved by` is `POM` and `Link` is `—`, and every individual key-column value repeats:

| Deliverable | Channel | Planned | Status | Approved by | Link |
| --- | --- | --- | --- | --- | --- |
| creative-work | scratch-x | 2026-12-11 | approved | POM | — |
| creative-work | scratch-discord | 2026-12-11 | approved | POM | — |
| making-of | scratch-x | 2026-12-11 | approved | POM | — |
| making-of | scratch-discord | 2026-12-11 | approved | POM | — |

- **Trace 1 — one row of four by tuple.** Binding: `section = "Posts"`, header as above, `key_columns = [Deliverable, Channel, Planned]`, key `(creative-work, scratch-x, 2026-12-11)`. Effect constructed with `expected = {Deliverable: creative-work, Channel: scratch-x, Planned: 2026-12-11, Status: approved, Link: —}` and updates `Status = posted`, `Link = https://example.invalid/x`. No single-column selector can make this choice (every key-column value repeats), but the tuple matches exactly the first row, so apply changes only that row's `Status`/`Link` cells; the other three rows and every byte outside those cells are unchanged. A retry is the existing no-op.
- **Trace 2 — one of two same-header tables by section.** The file holds the Trace 1 table under `## Posts` and an identical-header table under `## Archive` containing the same tuple. With `section = "Posts"` the writer selects the Posts table's row and writes only there. With no `section`, the same key matches one row in each of two same-header tables, so selection refuses with zero writes — it never updates the first match.
- **Trace 3 — duplicate tuple refuses.** The selected Posts table gains a second `creative-work | scratch-x | 2026-12-11` row. Binding/preflight and apply both refuse (multiple matches) with zero writes, even if one copy already carries the requested values.
- **Trace 4 — intervening relevant-cell edit refuses; unrelated edit is preserved.** After the Trace 1 effect is constructed (snapshot above) but before apply, an editor changes the selected row's `Status` from `approved` to `withdrawn`. Apply re-resolves the tuple, finds `Status` differs from `expected`, and refuses as a changed target: zero writes by this effect, and the `withdrawn` edit remains. If instead the intervening edit touches only an unrelated cell (e.g. another row's `Link`, or prose above the table), apply still succeeds, splicing the requested cells into the latest bytes so the unrelated edit survives byte-for-byte, with spacing, indentation, delimiters and line endings preserved.

#### `append-row` target signature (no new binding kind)

A row binding above requires one existing matching row, so it cannot name the row `append-row` creates. The append target is therefore named in the effect's own fixed `inputs` map, from an existing owner record; the closed binding set gains no third kind, and `update-row` keeps using row bindings. Every input is a `ValueRef` (§3.2) resolving at preflight against the invocation snapshot:

| Input | Resolved shape | Rule |
| --- | --- | --- |
| `owner` | existing `RecordHandle` | Required `{ binding = … }` naming an earlier `record` binding. This is the only record the append may extend. |
| `file` | contained sibling path string | Optional `{ literal = "…" }`; omitted means the owner's source. Same containment rules as a row binding's `file` (no absolute/`..`/symlink escape). The file must exist and be readable. |
| `section` | literal heading string | Optional `{ literal = "…" }`; when present the table must lie in that section. |
| `header` | array of strings | Required; the exact header cells, in order, of the target table. |
| `key_columns` | nonempty array of strings | Required; immutable key columns, each a member of `header`, with no duplicates. Key equality is literal cell equality (trimmed cell text); there is no `key_mode` for append. |
| `row` | field-name-to-`ValueRef` map | Required and fully supplied: its keys are exactly `header` (every column, no extras), each value resolving to one string cell. The key tuple is `row` restricted to `key_columns`. |

Before any write, resolve `owner`/`file`/`section`/`header` to exactly one live table with that exact header; zero or multiple candidate tables (including two same-header tables in the selected file or section) refuse. Then look up the key tuple in that table only. An effect factory or probe must not invent the table, scan other files, or fall back to the first match. Capture the owner source identity, the selected table's identity and its existing rows at preflight; at apply, re-resolve the same identity and refuse as a changed target if the selected table's rows differ from that snapshot in any way (a row added, edited or removed in that table). Unrelated bytes outside the table are preserved. A missing/unreadable file, an absent section, a malformed header, a `row` that does not cover `header` exactly, or a `key_columns` entry outside `header` refuses at structural/type validation or preflight, before writes.

| Case at preflight/apply | Outcome (zero writes unless stated) |
| --- | --- |
| Absent key: no row carries the key tuple | Append exactly one new row, rendered in header order as the table's last row in its existing delimiter and line-ending style; unrelated bytes preserved. Success. |
| Identical retry: exactly one row carries the key tuple and every cell equals the supplied `row` | No-op (`needed()` is false); zero writes. Success. |
| Conflicting content: exactly one row carries the key tuple but any cell differs from `row` | Refuse (Gate) before writes; the existing row is never overwritten or duplicated. |
| Duplicate table: zero or multiple exact-header tables in the selected file/section | Refuse (Gate) before writes. |
| Duplicate key: multiple rows carry the key tuple | Refuse (Gate) before writes, even if one of them matches `row` exactly — the key must stay unique for retry to be defined. |
| Changed target: at apply the selected table's rows differ from the preflight snapshot, or the owner/file identity no longer matches | Stop with a refusal; no write and no partial append. A fresh invocation re-resolves from the new state. |

One complete worked fragment is in §8.5. DT-3a executes the six cases above as fixtures with zero writes on every refusal.

Marketing currently has no universal Post ID. The worked fixture uses the existing package header and unique `(Deliverable, Channel, Planned)` tuples, explicitly checked for uniqueness and frozen for the operation. Neither current code nor this contract asserts that all live rows are unique on that tuple. Duplicate or changed tuples refuse; DT-6 uses disposable records and does not silently add an ID column, edit an approval or pick a line number. Any live normalization is separately reviewed work. Ordinary five-column Posts can use `(Channel, Planned)` only if the selected operation proves it unique; channel alone is insufficient.

### 4.2 Registered-check reference

`check = "registered-id"` resolves exactly the same registry as `Guard.from_check`, including prerequisite errors. Bind `Context.root` from the workspace. A `context` table may bind only `base`, `event`, `body_file` from invocation arguments or immutable state. Missing required PR context is a gate, never a skipped pass. A PR check requires `base` and exactly one of `event`/`body_file`. A selected check runs once, without changing its existing policy or converting unknown failures into approvals.

For example, the following **guard fragment**, not a whole command, is sufficient; its two arguments must be declared in that command:

```toml
[[guards]]
id = "changed-records"
check = "pack-shape"
context = { base = { arg = "base" }, event = { arg = "event" } }
source = "otto.toml#check_policies"
```

This reuses Otto `transitions.py:49–84` and `checks.py:15–28`. A `checks.Context` object is constructed by the binder; the declaration never constructs Python or chooses a second registry.

### 4.3 Confirmed result to record

An effect's optional `record` table contains a target binding and named non-key fields whose values are constants or that effect's declared result fields. It is an ordered, explicit record effect immediately following its producer; it is preflighted with that producer before any application. The same binding can instead be written as a later `set-field`/`update-row` effect with `result` references. References cannot point forward or form cycles.

A pending result is a typed deferred value during preflight, not a fabricated URL or issue number. Preflight validates its schema, target identity, writable columns and collision rules. Apply resolves it only after confirmation; failure to confirm stops dependent writes. A skipped send must recover its earlier confirmed result, so retry can finish an unwritten record. An unknown send produces no `posted` entry and no `posted` row. If source/target/content does not match the stored operation, do not bind the result to a different item.

The DT-2 fixture must faithfully exercise Dev **plan claim's created board number** or **review verdict's confirmed comment URL**, with restart between send and record. Task close's update-before-post ordering is not a substitute for this fixture. Dev currently uses a process-local `created_number` plus a board-pending/record mechanism (`2289–2348`); #71 shows why a list lookup is insufficient.

### 4.4 Named state reader: exactly once

Parse arguments and load local records first; call the selected reader **once**; then resolve state-dependent bindings, authority and all guards against that same result. Dev's three examples use the **same registration** `dev.card-state`, not three independently derived snapshots. It resolves role plus session once and derives closed/holder/dependency/proof state from authoritative board markers, actual branch tips and exact evidence. Table Progress cells are projections; compatibility with historical shapes belongs to the reader and DT-M1/M2, not a second source of truth.

The reader reports all independent input/read failures it can establish. An unavailable prerequisite carries an explicit missing value and a located gate; dependent checks are listed as not evaluable with that cause, never silently passed. Other independent checks still run. Do not re-run the whole reader in a guard, effect factory or result projection, or mutate parsed arguments as current close does. The existing `_dev_reads_once` GET cache (`1812–1910`) is useful local plumbing, not this invocation contract.

One snapshot does not freeze the outside world. Effect preflight/application may read its **specific live preconditions**: current target identity, expected branch tip, operation state, consent and clock. A mismatch fails/stops that effect and requires a fresh invocation; it does not refresh half of the shared state and continue. Provider confirmation and post-send result resolution are also distinct reads, not extra state-reader invocations. Tests count the reader once across multiple guards/effects in success, refusal, dry-run and retry.

## 5. Typed refusals and fixes

| Type | Required fields | Meaning |
| --- | --- | --- |
| `Gate` | stable `code`, message, source(s), affected record/operation; acting role and concrete remedy when known | An objective precondition is false or cannot be verified. It refuses. A wrong actor, missing proof, ambiguous row or incomplete run is not automatically a request for discretionary permission. |
| `Decision` | all gate fields, **deciding role**, **exact clearing step**, expected evidence scope | A legitimate discretionary decision is missing. It refuses until the authorized role records that exact decision. Naming a role in an error string alone does not make it a decision. |
| Fix effect | ordinary effect ID, source, preview and idempotent application; `purpose = "fix"` | Repairs deterministic form/projection damage using established facts. It **never returns a refusal** and is never a guard result. Missing authority/evidence cannot be invented as a fix. |

Legacy nonempty strings stay gates. Preserve the legacy `Receipt.missing` projection and status/exit behavior, while adding typed findings sufficient for code, role, step, source and satisfied-decision evidence. Render every gate and decision in one pass, grouped by the role that acts, with deterministic source/order and deduplication by identity. Plain legacy strings use the invoking role/operator group when no better provenance exists. Invalid return shapes and callback exceptions fail closed as located operational errors; do not convert arbitrary exception text into owner-approval requests.

A `satisfied_by` entry names a registered local decision reader, not an arbitrary approval URL or a boolean `force`. A gate is satisfied only when that reader verifies authority, reply/subject identity, repository, exact candidate/range, conditions and any required proof, returning typed evidence of the allowed exception. Keep every other gate. Examples are an orchestrator's by-ID comparison against a named base, an authorized forward-run standing for proof, or a scoped known-red entry. Incomplete evidence is not a known-red decision; no decision can silently substitute a different candidate.

Allowed fixes include preserving long notes/claims in an existing durable board record and rendering a short pointer, normalizing an unambiguous open-note presentation, and regenerating a stale row from confirmed authoritative state. A real hold, conflicting holder, absent approval, absent run, ambiguous old close or unknown send is not a formatting repair. On any refusing invocation **no effect, including a fix, applies**; the receipt may show independently known planned fixes. With all gates clear, fixes appear in dry-run and apply in ordinary order. An I/O failure applying a fix is an execution failure with a truthful partial receipt, never a policy refusal manufactured by the fix.

The inventory classifies every current claim/close/accept refusal site and distinguishes execution-time failures and duplicate wrapper catches. Those classifications are the local-policy input to DT-5; the core does not parse their English messages.

## 6. Execution and compatibility

The order is fixed: structural validation; registration/type/collision validation; arguments and local records; one state read; bindings and authority; all independent guards; all effect factories and read-only preflights; dry-run return or ordered application; safe result recording and final receipt. No early guard failure suppresses unrelated known refusals. No effect application occurs before all initial guards and all effect preflights have passed. Structural validation includes the §3.2 authority requirement: an effectful declaration with no `[authority]` block is refused there, located, before the state read, with zero effects. A present block whose actor is unresolved or outside the recorded permission contributes its Gate (`authority-unresolved` or `authority-denied`) to the same one-pass aggregation at the authority step; as for every refusal, no effect — including a fix — then applies. An effect-free declaration has no authority step unless it declares a block.

Every effect declares its target and can be safely inspected before its predecessor has produced a value. A deferred result does not make target selection deferred: target identity and field permissions must already be known. `requires` can name only earlier effects and requires their confirmed result/complete operation, not merely an `apply()` call. Actual application still rechecks its own live preconditions. On failure, stop later effects, preserve earlier confirmed changes/posts, and report uncertain outcomes without claiming rollback.

The runner returns an immutable receipt; the CLI prints it. It is **not** a durable workflow ledger, cross-effect transaction, scheduler or rollback manager. Local effects retain idempotent `needed()`/`apply()` obligations. Dry-run performs no write, reservation, ref update, credential retrieval or send. It can describe deferred outputs and cannot claim they exist.

Legacy-only, declaration-only, mixed, empty-directory, malformed and out-of-root configurations all have defined tests. Retain the callable Python registration interface, ordinary check/view registrations, exact public argument spellings and alias behavior. `manager launch` remains legacy compatibility during DT-5 and migrates with plan claim in DT-8; a green alias smoke in DT-5 is not evidence that the alias became declarative. Do not preserve a retired registry as a hidden fallback merely to keep test imports passing.

## 7. Safe-send and exact-item consent

### 7.1 Operation identity and authority

The generic helper wraps the existing Effect seam; Marketing owns Discord/X transport and consent policy. An outbound operation has a stable logical ID, workspace/record identity, provider, exact target channel/account, permitted poster, content/version digest (including media/attachments and relevant formatting), its approval evidence identity, and its **governing launch timezone with the window interpretation bound to it** (§7.1.1) when the operation is window-bound. Bind the logical ID to that immutable tuple. Do not derive a fresh key automatically when content changes: the same key with changed content/target/poster is a collision gate and requires a deliberately authorized new operation.

A live transport obtains destination-scoped credentials only after the exact remote operation is authorized: either a new send or a read-only confirmation lookup during reconciliation. Inspection, ordinary checks, previews and fake-transport proofs need no credential. Secrets are not command-file literals, receipt values, stored target URLs or exception text. The adapter supplies a sanitized destination identity even when a webhook URL contains a secret. Redact exceptions, redirect locations, headers and nested transport errors before they reach the runner, which currently renders exception text. Do not forward credentials to a changed redirect authority. This is a narrow send interface, not a claim to sandbox trusted Python.

Before each **new send**, under the operation's writer protection, re-read exact-item consent and compare actual outgoing bytes/version, attachments, channel, account and permitted poster with the owner's recorded approval; reject withdrawal or mismatch. Marketing's existing nonempty `Approved by` check is retained but is insufficient for this decision. Its authoritative places remain the piece's Posts row and exact version/copy/account/date in direction (`agent/start.md:43–44`; `agent/roles/producer/review-content.md:26`). Campaign activation, a merge, an agent's assurance or an available credential is never approval.

The Friday rule stays `marketing.launch-window`, governed by the fixed policy timezone (§7.1.1) and an injected clock in proof. Check the weekday **in the governing timezone** again immediately before **each new send**, not just at initial preflight. If Discord confirms before governing-zone midnight and X would send after it, retain Discord's truth, send no X, and leave the campaign inactive. These send-time checks do not re-run the invocation state reader.

#### 7.1.1 Governing launch timezone and readback traces (RS1.4)

Each window-bound operation — the Marketing campaign launch — has exactly one authoritative timezone, its **governing timezone**. RS1.4 chooses the **fixed declaration policy** home: the `campaign-launch` declaration names the governing timezone as a literal (`Europe/Berlin` in the §8.4 specimen, as a fixed input to `marketing.launch-prerequisites` and as the timezone `marketing.launch-state` binds into every SendSpec), never a value derived from a caller argument or from re-read state. Recorded approval evidence fixes the approved date and item; the date is **interpreted in the governing timezone**. No new Otto time primitive is admitted: the Friday rule and this policy stay local to Marketing (§2, §8.6).

A caller-supplied `--timezone` may remain in the specimen only as an assertion against that policy, never as a redefinition of the window:

- **Equality is required.** The caller's timezone (the `--timezone` value, or its declared default when the flag is omitted) must equal the governing timezone exactly. A different value is Gate `launch-timezone-mismatch`, located at the declaration's `--timezone` argument and the fixed policy literal's source, aggregated with the other independent prerequisite findings in one pass (§5). It refuses before any send and before any effect applies — on the first attempt and on every fresh-process retry alike, because the requirement is evaluated from the declaration and the stored operation each invocation, not from process-local state.
- **The stored operation binds the governing timezone.** The immutable operation tuple (§7.1) and the SendSpec manifest (§8.6) carry the governing timezone taken from fixed policy, together with the window interpretation (approved date read in that timezone; weekday evaluated in that timezone). A stored operation whose timezone differs from the governing policy is the same key with a changed window interpretation: a collision refusal before any send (§7.2). A retry re-derives the window from the governing timezone and the stored operation; it never re-interprets the approved date in a caller-selected zone.
- **Re-checked before each new send.** `marketing.launch-prerequisites` checks equality at preflight, and each send wrapper re-checks equality **and** the governing-zone weekday immediately before a new send, under the operation's writer protection (§7.1) — including a fresh-process retry of a pending operation. Withdrawal, a governing-zone midnight crossing, or a timezone mismatch at that point stops that send; an earlier confirmation already recorded stands (§7.1, §7.3).
- **Reconcile.** `campaign-launch --mode reconcile` never sends (§7.3), so no weekday/window check gates it; but the equality requirement still applies, so a reconcile invocation cannot record results under a caller-selected window interpretation either. Reconciliation with the governing timezone records confirmed results without sending, on Friday or Saturday alike.

The three readbacks below pin the outcomes. They share the §8.4 fixture: intended Friday launch, governing timezone `Europe/Berlin`, planned date `2026-12-11` (a Friday in `Europe/Berlin`), Discord and X operations pending with exact approval recorded. DT-6 executes these exact fixtures with its injected clock (§9); no fixture sends.

**Trace T1 — different timezone on the first attempt.** Friday 2026-12-11, 10:00 `Europe/Berlin`; invocation passes `--timezone America/Los_Angeles`. Gate `launch-timezone-mismatch` (caller `America/Los_Angeles` ≠ governing `Europe/Berlin`), exit 1, **zero sends, zero writes or posts**. The weekday in any caller zone is never evaluated because the window interpretation is not the caller's to choose.

**Trace T2 — pending operation retried after governing midnight in a still-Friday caller zone.** Friday 2026-12-11, 23:40 `Europe/Berlin`: Discord confirms and is recorded; X is still pending. A fresh-process retry at Saturday 2026-12-12, 00:10 `Europe/Berlin` (= Friday 2026-12-11, 15:10 `America/Los_Angeles`) passes `--timezone America/Los_Angeles` and the same planned date. The retry refuses before any new send: Gate `launch-timezone-mismatch` on the caller zone, and independently the governing-zone weekday is Saturday, outside the Friday window. **Zero sends on the retry**; Discord's confirmed result and row stand, X stays pending, the campaign stays inactive. That the planned date is still Friday in `America/Los_Angeles` does not pass, because the approved date is interpreted only in `Europe/Berlin`.

**Trace T3 — same-policy reconciliation the next day.** Saturday 2026-12-12, `Europe/Berlin`; the Trace T2 state (Discord confirmed and recorded, X pending) is reconciled with `--mode reconcile` and the governing timezone (`--timezone Europe/Berlin`, or the flag omitted so the declared default applies). No weekday/window gate applies in reconcile mode and the equality check passes, so reconciliation records the already-confirmed Discord result without sending: **zero sends**, no new X attempt, X stays pending, and the campaign stays inactive until X is confirmed (§7.3). Had both sends confirmed on Friday, the same Saturday reconcile would complete both rows and activation, likewise with zero sends. A reconcile invocation passing a different `--timezone` refuses with Gate `launch-timezone-mismatch` and records nothing.

### 7.2 Durable recovery and independent callers

Each adapter must provide either provider-supported atomic idempotency or a durable single writer covering **all callers/clones** for the logical operation. A local process lock or the current issue-list marker search is insufficient. If writer ownership is uncertain, no new send occurs. Any takeover must fence the old writer; a timestamp expiry alone does not prove that the old caller stopped. The operation store may be supplied by the consumer/provider, but its identity and compare-and-set guarantees must be stated and tested. This is minimal per-send recovery state, not a general transition journal or a new approval store.

| Operation observation | Permitted action |
| --- | --- |
| No attempt, exact binding recorded, writer acquired | Recheck consent/window, durably record attempt identity before the call, then send once. |
| Confirmed provider result | Directly verify/recover that result and complete missing record effects; never send again. |
| Proven not sent | A new attempt is possible only with a fresh live authorization/window check — in the operation's governing timezone, with caller-timezone equality (§7.1.1) — and the same protected operation identity. |
| Unknown (timeout, lost acknowledgement, crash before confirmation, unreadable provider) | Stop automatic resend. Preserve operation identity and uncertainty. Perform confirmed lookup or explicit reconciliation. Absence from an eventually consistent list is not proof of no send. |
| Same key, different content or destination | Refuse collision before provider/write; do not overwrite recovery state. |
| Another writer owns the operation | Return a located custody gate/pending outcome; do not race the provider call. |

Persist a confirmed provider ID/URL before depending on a business-record write. A restart after confirmation but before the Posts row must recover that identity by direct lookup and complete the row once. A crash after POST but before any durable confirmation stays unknown; there is no exactly-once claim unless provider idempotency/lookup or exclusive durable custody actually proves it. A manually reconciled outcome records who decided, the original operation, exact target/content and provider evidence. The helper does not turn an operator's guess into confirmation.

These requirements are earned by [Otto #71](https://github.com/banodoco/otto/issues/71): a successful issue POST was absent from a delayed list, and retry created a duplicate. The upstream repair's direct-ID lookup is a useful witness; it does not prove the crash window or independent-caller case solved in the engine.

### 7.3 Reconciliation and activation

`campaign-launch --mode reconcile` is a read/record recovery invocation: it never invokes a provider create/send, even on Friday. It may confirm and record a Friday send on Saturday, and refresh views. The unsent or unknown X operation remains pending; a fake or absent URL is never written. An unknown result blocks dependent record/activation effects, with a truthful partial/failed receipt and the unresolved operation named. Successful recovery of Discord is not a successful complete launch.

Activation is an ordinary `set-field` on the selected campaign, dependent on **both required send confirmations and both stable Posts writes** — the writes to the two distinct rows established by the §8.4 (RS1.5) prerequisites, not merely to two completion IDs. It is a no-op on an already matching complete campaign. No expression such as `if all(sent)` belongs in TOML; the named launch-state rule supplies the exact required operation set, and effect result dependencies enforce completion. Unrelated campaigns/pieces are never selected by a global search.

DT-6 uses disposable records and two fake transports for the complete two-channel proof. The actual Marketing dispatch records still have placeholder handles and no Discord channel. The separately approved live scratch Discord operation proves only that destination/adapter. X access/tier and credentials are unverified, and X remains fake under D4. Existing Marketing checks and views remain registered; after a successful fixture launch require a green `otto check` including views, then one invalid hand edit must fail for that specific row.

## 8. Worked declarations

The four complete TOML specimens below are **design artifacts**, not files installed in either consumer. Their names, references and fixed parameters are expressible by the preceding schema. The small registry manifest after them specifies every proposed local name they use. DT-2/3/5/6 implement and execute them; TOML parsing here proves syntax only. Section 8.5 adds one complete `append-row` fragment (RS1 finding 6), which reuses the Marketing Posts header and the registrations already named here and adds no binding kind and no new local rule name.

### 8.1 `task-claim.toml`

```toml
version = 1
name = "task-claim"
description = "Reserve an authorized open card on its verified dependencies"
arguments = [
  { name = "plan", type = "string", position = 1, required = true },
  { name = "card", type = "string", position = 2, required = true },
  { name = "session", type = "string", flags = ["--session"], required = true },
  { name = "holder", type = "string", flags = ["--holder"], required = true },
]

[state]
reader = "dev.card-state"

[[bindings]]
name = "plan"
kind = "record"
record_kind = "project"
id = { state = "plan_id" }

[[bindings]]
name = "card"
kind = "row"
owner = "plan"
file = "tasks.md"
header = ["Task / outcome", "Route", "Depends on", "Scope", "Focused proof", "Progress"]
key_columns = ["Task / outcome"]
key = [{ arg = "card" }]
key_mode = "task-id"

[authority]
actor = { state = "actor" }
allowed = { state = "allowed_actors" }
roles = ["manager", "dispatcher", "orchestrator"]
source = "agent/roles/manager/chatgpt-chats.md#start"

[[guards]]
id = "open-and-authorized"
rule = "dev.claim-open"
inputs = { card = { binding = "card" } }
source = "agent/shared/workstreams/start-session.md#procedure"

[[guards]]
id = "dependencies"
rule = "dev.dependencies"
inputs = { card = { binding = "card" } }
source = "agent/shared/workstreams/close-task.md#the-closed-line"

[[guards]]
id = "holder"
rule = "dev.holder"
inputs = { requested = { arg = "holder" }, card = { binding = "card" } }
source = "agent/roles/manager/chatgpt-chats.md#start"

[[guards]]
id = "legacy-continuation"
rule = "dev.legacy-continuation"
inputs = { card = { binding = "card" } }
source = "scripts/otto_dev.py"

[[effects]]
id = "preserve-notes"
rule = "dev.claim-notes"
purpose = "fix"
inputs = { projection = { state = "claim" } }

[[effects]]
id = "reserve-row"
builtin = "update-row"
inputs = { target = { binding = "card" }, values = { Progress = { state = "claim.progress" } } }

[[effects]]
id = "reservation"
rule = "dev.reservation"
inputs = { post = { state = "claim.reservation" } }
requires = ["reserve-row"]
```

The named rules retain current carried/continuation/reclaim policy. A board-released holder is resolved from current authoritative evidence, never removed merely because a string looks stale. An exact same holder/reservation is a no-op. For the bounded Plan-38 continuation, the local reservation effect must retain the existing record-first/main-serialization rule (`3353–3397`); a declaration does not broaden that exception. Normalization preserves long notes before shortening their projection.

### 8.2 `task-close.toml`

Argument spelling stays compatible with the dispatch source; strict evidence is checked as located guards rather than hidden parser defaults. In particular, accepting an optional argument syntactically does not mean that ordinary code closure can omit its required evidence.

```toml
version = 1
name = "task-close"
description = "Record a verified closure with holder and merged-head evidence"
arguments = [
  { name = "plan", type = "string", position = 1, required = true },
  { name = "card", type = "string", position = 2, required = true },
  { name = "merge", type = "string", flags = ["--merge"] },
  { name = "landed", type = "string", flags = ["--landed"] },
  { name = "receipt", type = "string", flags = ["--receipt"] },
  { name = "run", type = "string", flags = ["--run"] },
  { name = "ready_proof", type = "string", flags = ["--ready-proof"] },
  { name = "claims_left", type = "string", flags = ["--claims-left"] },
  { name = "task_sha", type = "string", flags = ["--task-sha"] },
  { name = "session", type = "string", flags = ["--session"] },
  { name = "as_role", type = "string", flags = ["--as"], choices = ["manager", "orchestrator"] },
  { name = "checkout", type = "string", flags = ["--checkout"] },
  { name = "review", type = "string", flags = ["--review"] },
  { name = "branch_deleted", type = "boolean", flags = ["--branch-deleted"], default = false },
  { name = "branch_retained", type = "boolean", flags = ["--branch-retained"], default = false },
  { name = "worktree_removed", type = "boolean", flags = ["--worktree-removed"], default = false },
]

[state]
reader = "dev.card-state"

[[bindings]]
name = "plan"
kind = "record"
record_kind = "project"
id = { state = "plan_id" }

[[bindings]]
name = "card"
kind = "row"
owner = "plan"
file = "tasks.md"
header = ["Task / outcome", "Route", "Depends on", "Scope", "Focused proof", "Progress"]
key_columns = ["Task / outcome"]
key = [{ arg = "card" }]
key_mode = "task-id"

[authority]
actor = { state = "actor" }
allowed = { state = "allowed_actors" }
roles = ["manager", "orchestrator"]
source = "agent/shared/workstreams/close-task.md#steps"

[[guards]]
id = "close-context"
rule = "dev.close-context"
inputs = { card = { binding = "card" } }
source = "agent/shared/workstreams/close-task.md#steps"

[[guards]]
id = "holder-ready-proof"
rule = "dev.holder-ready"
inputs = { proof = { arg = "ready_proof" }, card = { binding = "card" } }
source = "agent/shared/workstreams/close-task.md#limits"

[[guards]]
id = "merged-focused-proof"
rule = "dev.merged-proof"
inputs = { merge = { arg = "merge" }, proof = { arg = "run" }, card = { binding = "card" } }
satisfied_by = ["dev.inherited-red", "dev.forward-proof", "dev.known-red", "dev.prior-landing"]
source = "agent/shared/workstreams/close-task.md#limits"

[[guards]]
id = "review-and-cleanup"
rule = "dev.review-cleanup"
inputs = { card = { binding = "card" } }
source = "agent/shared/workstreams/close-task.md#steps"

[[effects]]
id = "preserve-claims"
rule = "dev.close-notes"
purpose = "fix"
inputs = { projection = { state = "close" } }

[[effects]]
id = "close-row"
builtin = "update-row"
inputs = { target = { binding = "card" }, values = { Progress = { state = "close.progress" } } }

[[effects]]
id = "merged-post"
rule = "dev.merged-post"
inputs = { post = { state = "close.merged_post" } }
requires = ["close-row"]
```

The strict ordinary-code route is: holder's candidate READY-PROOF **and** a separate focused proof on the merge SHA. The latter is either a valid Actions observation **or** a valid board proof receipt. Missing either required item refuses; replacing one with the other does not pass. `dev.merged-proof` checks fetched repository/ref identity, task-in-merge/merge-in-plan ancestry and actual focused outcomes. Its Actions reader rereads run identity/status/conclusion/head/attempt after all jobs/logs. Unsupported runner recipes use the established explicit board-proof route, not a guessed successful run. `dev.review-cleanup` requires applicable cleanup facts and either matching ACCEPT/tree evidence or the explicit no-review-stop reason; it never creates another review round.

Non-code/no-push and explicitly approved carried prior-landings remain separately classified local modes. They cannot use absence of a branch to select a weaker route. The row's no-push statement or exact carried source plus the recorded Lead decision must establish the mode; its accepted receipt is separately verified. A decision alternative cannot erase the ordinary code route's holder requirement. These modes and DIV-1–5 must be part of DT-5's authorized assertion reconciliation.

### 8.3 `task-accept.toml`

```toml
version = 1
name = "task-accept"
description = "Accept verified task proof and record each repository's fast-forward"
arguments = [
  { name = "plan", type = "string", position = 1, required = true },
  { name = "card", type = "string", position = 2, required = true },
  { name = "session", type = "string", flags = ["--session"], required = true },
  { name = "ready_proof", type = "string", flags = ["--ready-proof"], required = true },
  { name = "also_ready_proof", type = "string", flags = ["--also-ready-proof"], repeat = true, default = [] },
  { name = "approved", type = "string", flags = ["--approved"] },
  { name = "forward_merge", type = "string", flags = ["--forward-merge"] },
  { name = "forward_run", type = "string", flags = ["--forward-run"] },
  { name = "also_forward", type = "string", flags = ["--also-forward"], repeat = true, default = [] },
]

[state]
reader = "dev.card-state"

[[bindings]]
name = "plan"
kind = "record"
record_kind = "project"
id = { state = "plan_id" }

[[bindings]]
name = "card"
kind = "row"
owner = "plan"
file = "tasks.md"
header = ["Task / outcome", "Route", "Depends on", "Scope", "Focused proof", "Progress"]
key_columns = ["Task / outcome"]
key = [{ arg = "card" }]
key_mode = "task-id"

[authority]
actor = { state = "actor" }
allowed = { state = "allowed_actors" }
roles = ["manager", "dispatcher", "orchestrator"]
source = "agent/shared/workstreams/close-task.md#steps"

[[guards]]
id = "accept-context"
rule = "dev.accept-context"
inputs = { card = { binding = "card" } }
source = "agent/shared/workstreams/close-task.md#steps"

[[guards]]
id = "holder-and-review-stop"
rule = "dev.accept-holder"
inputs = { card = { binding = "card" } }
satisfied_by = ["dev.earlier-holder"]
source = "agent/roles/dispatcher.md#authority"

[[guards]]
id = "proof-and-all-repositories"
rule = "dev.accept-proof"
inputs = { targets = { state = "accept.targets" } }
satisfied_by = ["dev.inherited-red", "dev.forward-proof", "dev.known-red", "dev.accepted-claims"]
source = "agent/shared/workstreams/close-task.md#limits"

[[effects]]
id = "preserve-claims"
rule = "dev.accept-notes"
purpose = "fix"
inputs = { projection = { state = "accept" } }

[[effects]]
id = "fast-forwards"
rule = "dev.accept-fast-forwards"
inputs = { targets = { state = "accept.targets" } }

[[effects]]
id = "accepted-row"
builtin = "update-row"
inputs = { target = { binding = "card" }, values = { Progress = { state = "accept.progress" } } }
requires = ["fast-forwards"]

[[effects]]
id = "accepted-post"
rule = "dev.merged-post"
inputs = { post = { state = "accept.merged_post" } }
requires = ["accepted-row"]
```

The local fast-forward factory expands a finite verified repository list into uniquely named effects; `requires = ["fast-forwards"]` means all members completed or were verified already applied. Preflight every member before the first ref write. Each member rechecks its expected current ref and uses only non-forced advancement; a partial second-repository failure leaves the first result visible and the row unclosed, then a fresh invocation resumes by actual ref identity. This is not a new generic Git/shell primitive. Retain the same-holder additional-repository proofs and narrowly scoped decision alternatives; amend only the forward route's plan-tip equality as follows.

**RS1.3 — exact forward-member recovery (local policy).** Source: [RS1 finding 3](https://github.com/banodoco/otto/blob/3c2eca0bed46b9c498d1da006083cf089ced590e/dev/projects/declared-transitions/evidence/rs1-round-1.md#finding-3-define-retry-after-an-individual-forward-merge-has-already-applied), [RS1.3 card](https://github.com/banodoco/otto/blob/bd66650efd10453df39c462efe1e51d325d571cf/dev/projects/declared-transitions/tasks.md) and [Dev accept source at `379d61682c0dcaa710fa494f2bd4dafb3a8e419a`](https://github.com/banodoco/astrid-dev/blob/379d61682c0dcaa710fa494f2bd4dafb3a8e419a/scripts/otto_dev.py) (`4351–4356`, `4460–4470`, `4662–4726`, `4769–4777`, `4890–4951`). The original first-parent/current-tip check rejects a retry after the first member lands, before its ref effect can no-op. The row is still open; do not rely on the completed-card shortcut.

For each forward member independently (primary `--forward-merge`/`--forward-run` or matching `--also-ready-proof`/`--also-forward`), `dev.card-state` reads the recorded repository/plan ref, READY-PROOF identity and proven tip S, exact approved merge M, its ordered parents and required forward proof, and observed current ref T once. `dev.accept-proof` verifies the same repository/ref/card/holder and proof association, M's exact identity in that repository, exactly two readable ordered parents `(P, S)` (P the merge's verified first parent, S the READY-PROOF tip), and the required proof on M (including the existing workflow, focused-outcome and scoped decision checks). Those checks apply to **both** states below; equality of T and M is not proof or an authority bypass.

| Verified member state | Required observed tip T | Ref effect |
| --- | --- | --- |
| Pending | `T == P` | Preflight and recheck T against P; non-forced advance to the exact M and confirm M before completing. |
| Already applied | `T == M` | Preflight and recheck exact M; complete by verified no-op, with zero ref writes, no second merge or push. |
| Refusal | Missing/unreadable tip, or T equals neither P nor M; or any repository, topology, holder or proof gate fails | Located Gate (or existing narrowly scoped decision where applicable); all initial gates/preflights must pass before any writes/fixes/posts. A descendant containing M is not the exact M. |

Carry the verified state and expected tip in the member's RefTarget. At application, a change from that expected tip stops the member and later effects (§4.4/§6); retry by a fresh invocation, not a stale snapshot, forced ref update or generic descendant exemption. Only a confirmed advance or a verified already-applied member satisfies the group dependency. Keep the existing non-forward containment route separate; this does not change it, weaken the forward proof, or require a new durable ledger. Neither row closure nor MERGED posting occurs while any member is incomplete; the existing row/post recovery handles a failure after that group completes.

**Focused readback traces (RS1.3; symbolic identities, not executed consumer tests).** A and B are distinct recorded repositories; for each i, `P_i` is its verified plan head, `S_i` its same-holder READY-PROOF tip, `M_i = merge(P_i, S_i)` its exact approved merge, `Q_i` its READY-PROOF post and `R_i` its valid required proof on M_i in i's repository. All other gates pass. Use the same session, card, Q/M/R values and full argument list on each fresh retry.

- Trace A (applied primary): `task-accept PLAN CARD --session SESSION --ready-proof Q_A --also-ready-proof Q_B --forward-merge M_A --forward-run R_A --also-forward B=M_B@R_B`. Start `(P_A,P_B)`; both preflight pending; A advances and confirms M_A; inject a B ref-write failure before it applies. Receipt fails with `(M_A,P_B)`, one A advance, zero B advances, zero row closures/posts. Fresh **identical** invocation reads A already applied and B pending; all proofs reverify; A completes without a write, B advances and confirms M_B. End `(M_A,M_B)` with one row closure and one MERGED post; retry writes `(0,1)` to A/B respectively.
- Trace B (applied additional): `task-accept PLAN CARD --session SESSION --ready-proof Q_B --also-ready-proof Q_A --forward-merge M_B --forward-run R_B --also-forward A=M_A@R_A`. Repeat the A-first/B-fails fault-state trace with A in the additional slot: `(P_A,P_B) -> (M_A,P_B)`, row open, no post; a fresh invocation with those identical B-primary/A-additional arguments verifies A without any ref write, completes B and closes/posts once. This is a readback over the fault state, independent of argument slot, not a requirement to reorder production effects. The pinned Dev factory runs primary first: DT-5 may establish `(M_A,P_B)` by an approved A advance in fixture setup, fail B in the first B-primary invocation, then retry that exact invocation. Preflight must verify A before any B write even in primary-first order. The successful retry still has A/B writes `(0,1)` and one closure/post; no extra A write in the seeded run either.
- Negatives, in both argument slots with B otherwise valid and pending: A at its exact M_A but M_A's second parent is not S_A; A at exact M_A but R_A names another SHA (or is otherwise invalid); A at a divergent or unrecognized tip D_A (including a descendant of M_A). Each independently refuses at its affected topology, proof or tip Gate; A/B writes `(0,0)`, row remains open, zero closure/posts. A branch containing M_A is insufficient. Neither an exact tip nor a valid run cures the other mismatches.

See [RS1.3 evidence](evidence/rs1-3.md) for the corresponding inventory correction, detailed trace counters and proof limits. DT-5 executes these fixtures and records any affected assertion reconciliation through its existing authorization; this card authorizes neither a Dev code change nor landing.

### 8.4 `campaign-launch.toml`

This example intentionally uses a **disposable Made with Astrid package** with two already approved, uniquely keyed Posts rows and scratch channel records. The supplied `planned` date is part of row identity; it is not an instruction to schedule. The launch timezone has one declared home: the fixed policy literal `Europe/Berlin`, passed to `marketing.launch-prerequisites` as `governing_timezone` and bound by `marketing.launch-state` into every operation's SendSpec (§7.1.1). The reader binds each operation to the approval's date/window interpreted in that governing timezone. The `--timezone` argument (default `Europe/Berlin`) is only an equality assertion against the policy literal; a different value refuses with Gate `launch-timezone-mismatch` before any send, on first attempt and on retry. The fixture's `owner`/`producer` role list grants no posting permission by itself: its scratch channel records must explicitly name any permitted producer. Current live records authorize POM, with later explicit delegation possible only for Astrid accounts; personal accounts remain POM-only (`agent/start.md:43–44`, channel records `13–15`).

```toml
version = 1
name = "campaign-launch"
description = "Confirm approved launch posts and activate only after both are recorded"
arguments = [
  { name = "campaign", type = "string", position = 1, required = true },
  { name = "piece", type = "string", position = 2, required = true },
  { name = "session", type = "string", flags = ["--session"], required = true },
  { name = "planned", type = "string", flags = ["--planned"], required = true },
  { name = "deliverable", type = "string", flags = ["--deliverable"], default = "creative-work", choices = ["creative-work", "making-of", "combined"] },
  { name = "discord_channel", type = "string", flags = ["--discord-channel"], default = "scratch-discord" },
  { name = "x_channel", type = "string", flags = ["--x-channel"], default = "scratch-x" },
  { name = "mode", type = "string", flags = ["--mode"], choices = ["send", "reconcile"], default = "send" },
  { name = "timezone", type = "string", flags = ["--timezone"], default = "Europe/Berlin" },
]

[state]
reader = "marketing.launch-state"

[[bindings]]
name = "campaign"
kind = "record"
record_kind = "campaign"
id = { arg = "campaign" }

[[bindings]]
name = "piece"
kind = "record"
record_kind = "piece"
id = { arg = "piece" }

[[bindings]]
name = "discord-post"
kind = "row"
owner = "piece"
section = "Posts"
header = ["Deliverable", "Channel", "Planned", "Status", "Approved by", "Link"]
key_columns = ["Deliverable", "Channel", "Planned"]
key = [{ arg = "deliverable" }, { arg = "discord_channel" }, { arg = "planned" }]

[[bindings]]
name = "x-post"
kind = "row"
owner = "piece"
section = "Posts"
header = ["Deliverable", "Channel", "Planned", "Status", "Approved by", "Link"]
key_columns = ["Deliverable", "Channel", "Planned"]
key = [{ arg = "deliverable" }, { arg = "x_channel" }, { arg = "planned" }]

[authority]
actor = { state = "actor" }
allowed = { state = "allowed_actors" }
roles = ["owner", "producer"]
source = "agent/start.md"

[[guards]]
id = "campaign-state"
builtin = "field-in"
inputs = { record = { binding = "campaign" }, field = { literal = "Status" }, values = { literal = ["proposed", "active"] } }
source = "pipelines/campaigns.toml"

[[guards]]
id = "posts-structure"
check = "marketing-posts"
source = "scripts/workspace.py"

[[guards]]
id = "record-fields"
check = "marketing-fields"
source = "scripts/workspace.py"

[[guards]]
id = "folder-shape"
check = "marketing-project-folders"
source = "scripts/workspace.py"

[[guards]]
id = "exact-items-and-window"
rule = "marketing.launch-prerequisites"
inputs = { campaign = { binding = "campaign" }, piece = { binding = "piece" }, discord = { binding = "discord-post" }, x = { binding = "x-post" }, mode = { arg = "mode" }, caller_timezone = { arg = "timezone" }, governing_timezone = { literal = "Europe/Berlin" } }
source = "agent/roles/producer/review-content.md#procedure"

[[effects]]
id = "send-discord"
rule = "marketing.send-discord"
inputs = { operation = { state = "discord_operation" }, mode = { arg = "mode" } }
record = { target = "discord-post", values = { Status = { literal = "posted" }, Link = { result = "send-discord.url" } } }

[[effects]]
id = "views-after-discord"
builtin = "refresh-views"
inputs = { views = { literal = "all" } }
requires = ["send-discord.record"]

[[effects]]
id = "send-x"
rule = "marketing.send-x"
inputs = { operation = { state = "x_operation" }, mode = { arg = "mode" } }
record = { target = "x-post", values = { Status = { literal = "posted" }, Link = { result = "send-x.url" } } }

[[effects]]
id = "activate"
builtin = "set-field"
inputs = { target = { binding = "campaign" }, field = { literal = "Status" }, value = { literal = "active" } }
requires = ["send-discord.record", "send-x.record"]

[[effects]]
id = "views-after-launch"
builtin = "refresh-views"
inputs = { views = { literal = "all" } }
requires = ["activate"]
```

An effect with `record` exposes a reserved internal completion ID `<effect-id>.record`; declared IDs cannot contain `.` or collide with it. That record completion includes confirmation of its producer. On Saturday, the send wrappers operate in reconcile mode: confirmed Discord can finish its record and first view refresh; unconfirmed X prevents its record and activation and reports the incomplete launch without a new send. If both had already confirmed, both rows and activation can complete on Saturday. Initial mismatches in either pending send are aggregated before any send; a later withdrawal or clock boundary stops that send at apply without erasing an earlier confirmation.

#### Distinct Posts rows and provider-compatible channels (RS1.5)

The two required operations must each have their own Posts row and their own correctly typed destination. Three local prerequisite rules, checked during initial prerequisite validation before either send, state this; uniqueness of each row lookup alone does not:

1. **Distinct selected rows.** `marketing.launch-state` reports a stable identity for each bound row — the piece source identity, the selected Posts table identity and its `(Deliverable, Channel, Planned)` key tuple (§4.1). `marketing.launch-prerequisites` requires the `discord-post` and `x-post` identities to differ. Equal channel arguments select the same tuple and therefore the same row, however valid each lookup is on its own, and refuse.
2. **Provider-compatible channels.** The reader resolves each channel argument to Marketing's channel record for that handle and reports its recorded `Platform`. The Discord operation requires `Platform` `Discord`; the X operation requires `Platform` `X`. These are Marketing record values, not an Otto-core provider vocabulary. An argument resolving to no channel record, or to a channel whose `Platform` does not match its operation's provider, refuses.
3. **Operation-to-row mapping.** Each typed SendSpec (`discord_operation`, `x_operation`) carries its provider, its resolved channel identity and that channel's `Platform`, and the stable identity of the row it must record to. The prerequisite requires, for each operation, that the SendSpec's row identity equal the corresponding binding's identity, its channel equal that row's `Channel` key, and its provider match that channel's `Platform`. A crossed or mismatched assignment (for example the X SendSpec bound to the Discord row) refuses, even if both rows and both channels exist.

All three rules live only in `marketing.launch-state` (facts) and `marketing.launch-prerequisites` (judgement) under §8.6; Otto core gains no provider, platform or Posts vocabulary. A breach is a Gate, not a Decision: it is an objective precondition that is false, aggregated with the other initial prerequisite findings in one pass (§§5–6). Because guards run before effect factories and application, a breach means **zero sends, zero Posts row writes, zero view refreshes and no campaign activation change** — no effect, including a fix, applies on a refusing invocation (§5). The checks use invocation-frozen bindings and the one reader snapshot; no second reader run is introduced.

Readback traces (DT-6 executes them on disposable records with fake transports; §9). Common fixture unless a trace varies it: piece with two approved rows `(creative-work, scratch-discord, 2026-12-11)` and `(creative-work, scratch-x, 2026-12-11)` in one Posts table, channel records `scratch-discord` (`Platform` `Discord`) and `scratch-x` (`Platform` `X`), all consent, poster and window facts valid.

- **Trace A — equal channel arguments.** `--discord-channel scratch-discord --x-channel scratch-discord`. Both bindings uniquely resolve, but to the same stable row identity. Gate `aliased-post-rows` at the prerequisites source, exit 1, zero sends, both rows and the campaign `Status` unchanged.
- **Trace B — swapped provider channels.** `--discord-channel scratch-x --x-channel scratch-discord`. The rows are distinct, but the Discord operation's channel `Platform` is `X` and the X operation's is `Discord`. `channel-platform-mismatch` Gates (one per operation, aggregated), exit 1, zero sends and zero row or activation changes.
- **Trace C — wrong Platform, distinct rows.** `--discord-channel scratch-x --x-channel scratch-x-alt`, where `scratch-x-alt` is a second channel record with `Platform` `X` and its own approved row for the same deliverable and planned date. The rows are distinct and the X operation is correctly typed, but the Discord operation's channel `Platform` is `X`, not `Discord`. One `channel-platform-mismatch` Gate, exit 1, zero sends and zero row or activation changes. A SendSpec crossed between the two rows (rule 3) refuses the same way as `operation-row-mismatch`.
- **Trace D — ordinary valid launch.** Defaults `--discord-channel scratch-discord --x-channel scratch-x`: distinct rows, matching platforms, correct operation-to-row mapping. Both fake sends confirm, each confirmed link is recorded on its own row (`send-discord.record` on `discord-post`, `send-x.record` on `x-post`), and activation applies only after both records, per the specimen's `requires` (§7.3).

### 8.5 Worked `append-row` fragment: `plan-post.toml`

This complete command fragment exercises the §4.1 append signature before the keyed row exists. It plans one Posts row on an existing piece record: the piece is an ordinary `record` binding, and the not-yet-existing row is named only in the effect inputs (`owner` RecordHandle, contained `file`, `section`, exact `header`, `key_columns`, fully supplied `row`). There is no `row` binding and no new binding kind. It reuses `marketing.launch-state` for actor/authority and the registered `marketing-posts` check, as in §8.4; it grants no approval and sends nothing.

```toml
version = 1
name = "plan-post"
description = "Plan one approved Posts row on a piece before launch"
arguments = [
  { name = "piece", type = "string", position = 1, required = true },
  { name = "session", type = "string", flags = ["--session"], required = true },
  { name = "deliverable", type = "string", flags = ["--deliverable"], default = "creative-work", choices = ["creative-work", "making-of", "combined"] },
  { name = "channel", type = "string", flags = ["--channel"], required = true },
  { name = "planned", type = "string", flags = ["--planned"], required = true },
  { name = "approved_by", type = "string", flags = ["--approved-by"], required = true },
]

[state]
reader = "marketing.launch-state"

[[bindings]]
name = "piece"
kind = "record"
record_kind = "piece"
id = { arg = "piece" }

[authority]
actor = { state = "actor" }
allowed = { state = "allowed_actors" }
roles = ["owner", "producer"]
source = "agent/start.md"

[[guards]]
id = "posts-structure"
check = "marketing-posts"
source = "scripts/workspace.py"

[[effects]]
id = "plan-row"
builtin = "append-row"

[effects.inputs]
owner = { binding = "piece" }
file = { literal = "README.md" }
section = { literal = "Posts" }
header = { literal = ["Deliverable", "Channel", "Planned", "Status", "Approved by", "Link"] }
key_columns = { literal = ["Deliverable", "Channel", "Planned"] }
row = { Deliverable = { arg = "deliverable" }, Channel = { arg = "channel" }, Planned = { arg = "planned" }, Status = { literal = "planned" }, "Approved by" = { arg = "approved_by" }, Link = { literal = "—" } }
```

Read back against §4.1: `owner` is the earlier `piece` record binding; `file` is a contained sibling literal and `section` selects the Posts table in it; `header` is the exact §8.4 Posts header; `key_columns` is a nonempty duplicate-free subset of it; `row` supplies every header column exactly once, so the key tuple is `(deliverable, channel, planned)`. The six outcomes in §4.1 then apply: absent tuple inserts one row, an identical retry no-ops, conflicting content refuses, zero/multiple exact-header tables refuse, multiple rows on the tuple refuse, and any change to the selected table between preflight and apply stops the append for a fresh invocation. DT-3a owns executing those fixtures; this fragment claims syntax and structural/type readback only.

### 8.6 Required local registrations for these specimens

These are proposed names for implementation, not claims that the functions already exist. All unspecified policy stays in the inventory's retained-local entries. Rule inputs are exactly the named handles/data in the specimens; all receive the shared Context. Every state field below has a declared type, source and explicit missing state; it is not executable text.

| Registration(s) | Responsibility and output |
| --- | --- |
| `dev.card-state` | Resolve canonical `plan_id: string`, `actor: Actor`, `allowed_actors: tuple[Actor]`, immutable board/row/ref/evidence observations, `claim/close/accept` projection structures. Each projection has safe text `progress`; claim has a reservation PostSpec; close/accept have a merged PostSpec; accept has a finite tuple of RefTarget values with the per-member recorded repository/ref, proof identities, proven SHA, approved forward merge, ordered parent observations, observed tip and candidate pending/already-applied state (§8.3); missing/invalid observations remain typed refusal facts, never verified targets. Include input identities and typed known/unknown observations; `dev.accept-proof` verifies the candidates before any effects. The same reader supports all three commands by the immutable invocation name and arguments. |
| `dev.claim-open`, `dev.dependencies`, `dev.holder`, `dev.legacy-continuation` | Split the current local claim reasons into aggregate typed findings over the shared facts. Sources are Dev `2351–2413`, dependencies `1177–1809`, reservations `2416–2510`, and the narrowly scoped legacy readers. No generic parse of Progress as truth. |
| `dev.close-context`, `dev.holder-ready`, `dev.merged-proof`, `dev.review-cleanup` | Strict ordinary closure and separately declared non-code/prior-landing modes from §8.2. The historical evidence rules are normative under the ruling; dispatch differences remain DIV-1–5. Return no effect and no guessed missing fact. |
| `dev.accept-context`, `dev.accept-holder`, `dev.accept-proof` | Aggregate all current accept checks, resolve actor/holder once, bind every repo's proof/branch, and preserve narrow ruling alternatives. For primary and additional forward members apply the same §8.3 verification: exact two parents (second is the proven tip), exact required proof on the approved merge, and tip equal to its first parent (pending) or to the exact merge (already applied). No other tip is admitted by this forward route. Apply the strict evidence stance after DT-5's authorized divergence changes. |
| `dev.inherited-red` | Recorded orchestrator comparison on the exact candidate/run and a named different base, by test ID with no new failures. An incomplete run cannot satisfy it. |
| `dev.forward-proof` | Recorded decision and exact forward-merge topology/run where allowed; never arbitrary descendant containment or wrong workflow by implication. |
| `dev.known-red` | A scoped recorded known-red entry from the governing source, with exact affected proof and authority. If none exists, MissingDecision; do not invent a known-red registry or unconditional bypass. |
| `dev.prior-landing` | Release Lead decision for this carried card and exact prior repo/SHA, with verified carried-from release ancestry. |
| `dev.earlier-holder` | Current holder ACK or orchestrator RULING replying to the exact earlier holder proof, under existing local policy. |
| `dev.accepted-claims` | Lane-authored accepted phrases or orchestrator RULING replying to the exact READY-PROOF. No general `--approved` bypass. |
| `dev.claim-notes`, `dev.close-notes`, `dev.accept-notes` | Ordinary idempotent fixes, often empty. Preserve complete authoritative notes/claims and produce bounded projections; no evidence or consent invented. |
| `dev.reservation`, `dev.merged-post` | Local message shape, markers, reply routing and permitted replacement over Otto board effects/safe-send. Reconcile a previously confirmed post and retain exact-content collision checks. |
| `dev.accept-fast-forwards` | Existing local non-forced ref effects, one verified effect per repository. Preflight every member, recheck its expected ref, advance pending members only, and complete already-applied members by exact-ref verification without a write (§8.3). Keep partial results and stop before closing on an incomplete group; no forward descendant exemption. |
| `marketing.launch-state` | Read piece/campaign/channel relation, both stable post identities, direction approval/version, canonical actor and permitted roles once; return `discord_operation`/`x_operation` as typed SendSpecs with public destination identity, content digest, approval source, **governing timezone from the fixed declaration policy (§7.1.1)** and required result set. Each SendSpec also carries its provider, its resolved channel identity and that channel's recorded `Platform`, and the stable identity of its bound Posts row (§8.4, RS1.5). It never loads credentials and never takes the operation timezone from a caller argument. |
| `marketing.launch-prerequisites` | Check selected piece belongs to selected campaign, targets correspond to bound rows, the two selected rows are distinct stable identities, each operation's provider matches its channel's `Platform` and its SendSpec maps to its bound row (§8.4, RS1.5), both pending sends have exact consent and authorized poster, handles are real, and the declared window holds **in the governing timezone**. Require `caller_timezone` == `governing_timezone` in both modes (Gate `launch-timezone-mismatch` on inequality, §7.1.1). In reconcile mode require record/recovery authority and operation identity, but no new-send window. Missing discretionary consent is a Decision to owner with exact item; mismatches are Gates. |
| `marketing.send-discord`, `marketing.send-x` | Consumer-owned ResultEffects wrapping safe-send. Expose confirmed `url`, `provider_id`, `operation_id` and content/target evidence. Both invoke the local consent/window recheck — governing-zone weekday and caller-timezone equality against the operation's stored governing timezone — immediately before a new send, including on fresh-process retry, and never create/send in reconcile mode. |

The manifest does not authorize implementation of the other command families. It makes the four specimens and the §8.5 append fragment typeable without turning conditionals, provider calls or evidence interpretation into a TOML language.

## 9. Required evidence and migration proof

DT-2 proves structural discovery has zero callback/provider/write/secret activity; checks registry shape, unknown names, duplicates and signatures before writes; exercises legacy-only, declarations-only, mixed, absent folder, malformed and out-of-root inputs; preserves legacy `list`/`show`; executes the §3.2 RS1.1 readbacks exactly — Trace A and A2 refuse structurally with reader/factory spies uncalled and zero writes or posts, Trace B refuses `authority-denied` (and `authority-unresolved` for a missing actor) with zero writes or posts, Trace C applies once for a valid recorded actor, Trace D runs effect-free with no authority block, and a legacy `Transition` with empty guards invokes unchanged; binds PR-check context including missing-context refusal; aggregates two independent gates and one decision; shows a fix in dry-run and application; and counts one reader across guards/effects. A faithful plan-claim or review-verdict confirmed-result fixture must resume in a fresh process.

DT-3a proves each admitted built-in's passing/failing target shape with zero writes on refusal. Under RS1.2 (§4.1) it owns the shared row writer extension in `otto/effects.py` (`_row_effect`, `update_table_row`, and `tick_table_row` only as an internal sharer; those symbols are reserved for DT-3a) and executes the four traces exactly: Trace 1 updates only the `(creative-work, scratch-x, 2026-12-11)` row of the four-row table whose key columns each repeat; Trace 2 selects the `Posts` table over an identical-header `Archive` table by `section`, and refuses the same key with no section; Trace 3 refuses a duplicate tuple with zero writes; Trace 4 refuses an intervening edit to an expected relevant cell with zero writes while preserving that edit, and applies over an unrelated intervening edit preserving its bytes, spacing and line endings. Existing single-key/`key_column`/task-ID calls keep their behaviour, and the existing effects tests for them stay green; `otto/builtins.py` contains no second row writer (its `update-row` only calls `otto/effects.py`). For `append-row` (§4.1, §8.5) it executes absent-key insert, identical retry, conflicting existing content, duplicate table, duplicate key and changed-target fixtures, each refusal with zero writes. DT-3b proves lost acknowledgement, restart before record, same-key content/target conflict, two independent callers, unknown outcome, direct confirmed lookup and redaction on both error and redirect. Tests need no credentials.

DT-5 re-pins astrid-dev main again, compares current code/tests/dispositions with this inventory, and obtains authorization for the named DIV changes before changing any incompatible assertion. Freeze by status, actual effects and refusal kind/role, not English message punctuation. Use both `otto transition` and the Dev wrapper, exact argument forms including repeats, dry-run, exits, receipts and a fresh-process retry. A declaration mutation must change observed behavior; removing the old registration must not break the declared route or reveal fallback. A dependency closed by claim/close/accept policy must satisfy the same shared reader in one- and two-repository cases. Preserve `submit-formats.json` as one authored source when its family migrates; conditional role/type fields, full-match patterns, duplicate/empty/placeholder rejection and dedicated READY-PROOF/verdict readers remain.

DT-5 executes the §8.3 RS1.3 two-repository partial-failure/fresh-retry traces with the already-applied member in both argument slots, asserting exact ref identities, the per-repository write counts, and one closure/MERGED post only after the group completes. Keep the wrong-second-parent, wrong-proof and divergent/descendant-tip negatives independently refusing with zero writes or posts, in both slots. Preserve the existing non-forward route. Reconcile only the affected forward retry assertions with the authorized DT-5 owner; the [RS1.3 inventory note](evidence/rs1-3.md) is a specification amendment, not a green runtime test or a Dev landing decision.

For strict ordinary closure, require four distinct fixtures: READY-PROOF plus Actions proof succeeds; READY-PROOF plus board proof succeeds; missing READY-PROOF refuses; missing merge proof refuses. Additional negatives cover changed Actions attempt after jobs/logs, wrong checkout/ref/candidate, missing cleanup evidence, applicable review missing or mismatched, and an invalid no-review-stop claim. Keep the final PR's immutable source `head.sha` for every required repository; squash/rebase merge SHA is not that source identity. These are local evidence rules, not Otto defaults.

DT-6 proves both confirmed links and activation on disposable records, no duplicate send after retry/restart or with independent callers, zero sends for each initial consent/window/destination/poster failure, send-time midnight/withdrawal behavior, Saturday reconciliation with no new send, a green check including views, and the specific hand-edit negative. It also executes the §7.1.1 RS1.4 traces exactly: Trace T1 (different `--timezone` on the first attempt) refuses `launch-timezone-mismatch` with zero sends; Trace T2 (pending X retried in a fresh process after `Europe/Berlin` midnight with `--timezone America/Los_Angeles`, still Friday there) refuses before any new send with Discord's confirmation standing; Trace T3 (same-policy Saturday reconcile) records confirmed results with zero sends. It also executes the §8.4 RS1.5 traces exactly: equal channel arguments refuse `aliased-post-rows`, swapped provider channels and a wrong-`Platform` channel refuse `channel-platform-mismatch` (a crossed SendSpec refuses `operation-row-mismatch`), each with zero sends and zero row or activation changes, while the ordinary two-distinct-channel case records both confirmed links on their own rows before activation. Its approved scratch Discord run is separately scoped; fake X is never described as live proof.

DT-M1/M2/M3 own inventory, shadow comparison, approved normalization and actual cutover/revert. DT-1 does not hand-normalize live cards, select another project's source pin, or restart their work. Use one installable candidate containing the guidance for both consumer trials and R, record full source SHA and package digest, and repeat affected proofs on a successor. Tags/consumer pins require their later authorization. Report transition-only local Python, shared-reader size, declaration size and newly maintained Otto code separately; code reduction is not the acceptance oracle.

## 10. Exact amendment handoff for root `docs/contract.md`

**Owner: DT-2. This section specifies the amendment; DT-1 does not edit that file.** The line locations below are in Otto `72bb074507fc07faac59c135bf8312bc2aa12484`; DT-2 must relocate them if the file moves and coordinate its reserved symbols/sections with the other lane.

| Existing location | Required amendment |
| --- | --- |
| §1, line 16, blanket non-goals “execution, transitions” | Replace that blanket exclusion with the bounded opt-in exception below. Retain scheduler, general state machine, granting approval/publication authority, expression language and sandbox non-goals. Keep the promise that declaration inspection never calls providers or writes. |
| §2, lines 18–28, discovery/schema | Add opt-in shallow transition discovery, stem/name identity, contained paths, closed version-1 schema and source-line diagnostics. Do not opt old workspaces in by presence of a directory. Include §3.2's authority rule: a declaration with any effect (including a factory that may return no effects) must declare `[authority]`; missing authority is a located structural refusal with zero effects, unresolved or unauthorised actors are located Gates, effect-free declarations are exempt, and legacy Python invocation is unchanged. No guard substitutes for the block. |
| §3, lines 32–50, top-level keys | Add `[transitions]` with `register?`, `directory?`, `rules?`, the adapter requirements and coexistence rules of §3 here. Retain existing fields and legacy configs. |
| §4, lines 231–262, trusted adapter/check/view boundary | Add the single trusted named-rule registry, immutable invocation Context, one-reader contract, exact callback signatures and typed results. Explicitly separate module-free structural inspection from registry validation/import. Keep `Guard.from_check` context and existing checks/views interfaces. |
| §5, lines 264 onward, pipeline declarations | Keep pipeline queries read-only; a transition is a separate explicitly invoked command, not a pipeline status engine or executor. |
| §6, lines 310 onward, diagnostics | Add Gate/Decision fields, acting/deciding role and clearing step, legacy strings as gates, fix effects, all-independent-findings aggregation and safe partial receipts. |
| §10, lines 431 onward, module map | Add declaration loading/binding in `otto/declarations.py` and transition seam; admitted operations in `otto/builtins.py` as declaration adapters over the existing writers; the shared row writer stays in `otto/effects.py`, extended under RS1.2 with table identity (`section`), compound key and expected relevant values (§4.1) — no second row writer in `otto/builtins.py`; safe-send helper in `otto/send.py`. Consumer policy/providers stay in their trusted modules. |
| §12, especially line 717, old exclusions | Qualify historical “status transitions”/“record creation commands” exclusions as applying to the old pipeline contract; the new explicit guarded-command section is the bounded exception. Do not imply arbitrary pipeline execution or generalized workflow expressions. |
| New public section after existing amendments | Publish the actual DT-2 schema, compatibility/inspection matrix, one-state-reader and named-rule contracts, typed refusal/fix contract, result binding, and the safe-send/consent boundary. Link the normative public API once implemented; this project contract remains its design evidence. |

The new public scope paragraph must say, in substance:

> An opted-in workspace may declare an explicitly invoked guarded command as fixed argument bindings, registered guards and ordered effects. A declaration with any effect, including a rule factory that may return no effects at runtime, must declare its recorded authority; missing authority is a located refusal with zero effects, and an unresolved or unauthorised actor refuses the same way. An effect-free declaration may omit authority. The command can change its bound records or perform a separately authorized outbound effect only after its authority check, guards and effect preflight pass. Legacy Python-registered commands keep their existing invocation behaviour. Discovery and structural validation execute no adapter callbacks, contact no provider and write no record. Runtime trusted adapters remain repository code, not sandboxed extensions. Otto records and checks authority evidence; it does not grant authority, schedule work, infer a state machine or evaluate expressions.

The public send paragraph must retain the actual limit: the runner returns a receipt and has no cross-effect rollback or generic durable ledger; each send needs exact-content/target operation identity, a proven writer/idempotency mechanism, confirmed lookup or explicit reconciliation, and no automatic resend after unknown outcome. A printed URL or an eventually consistent marker list is not sufficient recovery state. Consent is checked again for the exact outgoing item immediately before a new send.

The public compatibility matrix must include:

| Invocation | Structural/registry behavior | Runtime callbacks/writes |
| --- | --- | --- |
| `otto transitions list/show` | Parse declaration metadata/source only; errors located | None, including no module import or credential access |
| `otto check` | Validate all declarations, then names/shapes/collisions through trusted registry metadata | Existing checks may run; transition readers/predicates/effects/providers do not |
| Unrelated legacy `otto transition NAME` with another malformed declaration | Preserve the unique legacy route; no fallback for a conflicting stem/name | Its existing guards/effects, under existing semantics |
| Selected declared `otto transition NAME --dry-run` | Validate chosen schema, bindings, names, one state and all guards/effect preflights | Read-only callbacks; no application, credential retrieval or send |
| Selected declared live invocation | Same preflight and typed receipt, then ordered effects | Only authorized effect applications; fresh per-effect identity/consent/window checks |
| Selected declared effectful command with no `[authority]` | Located structural error at the declaration; `otto check` fails | None: no state read, guard, factory, preflight, write or post |
| Selected declared effect-free command with no `[authority]` | Valid; no authority gate synthesised | Read-only callbacks only; the command declares no effects to apply |

No public documentation may call current dispatch behavior strict parity, describe R1.10 as green, turn declined Plan 117 concurrency findings into this project's work, or claim a live X/Discord capability that the named proof has not established.

