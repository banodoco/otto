---
description: Declare a guarded workspace command as TOML over Otto's engine, with the named-rule escape hatch.
applies_to: leader, orchestrator, manager, worker
skill: true
---

# Declare a command

## When to use

When a workspace needs a new guarded command — something that checks preconditions, then changes records or posts — and the command body can be configuration instead of a Python callback. Use this page to declare the command, prove it, and respond to its refusals.

A declaration is one TOML file per command. Otto binds the arguments to records, evaluates every guard, preflights every effect, and only then applies anything. There is no expression language in the file: no conditionals, loops, imports, shell fragments or callable paths. What TOML cannot say belongs in a named local rule (below), not in a new built-in and not in an expression.

## Outcome

A command that passes `otto check`, previews in dry-run, applies once, is a no-op on retry, and refuses with every missing item named in one pass — each with its source, and each decision with its role and clearing step.

## Inputs

- Your workspace's `otto.toml`: the actual record kind keys, labels, paths and IDs. Never invent a kind name; read it there.
- The records the command acts on, with their real field names and table headers.
- The recorded permission: which `(role, session)` actors may run the command, and where that permission is written.
- Authority to change the workspace's configuration and records. A declaration grants no authority by itself.

## The admission rule

Otto's built-in vocabulary grows only on a concrete failure or an independent second use — a second workspace that needs the same semantics without becoming the first (see [Build on Otto](building-on-otto.md) and principle 8). Similarity, fewer lines, or a hoped-for third consumer are not reasons.

So, in order:

1. Can the built-ins below say it? Use them.
2. Does it need your workspace's nouns, policy, external evidence, or judgement? Keep it local as a named rule.
3. Only then consider a new built-in — and that is an Otto core change with its own failure or second use named, never a declaration-local invention.

Ask of every proposed built-in: *can a second workspace use this without becoming the first?*

## Opt in

Declarations are opt-in. Without a `[transitions]` table Otto does not scan any folder, and legacy behaviour is unchanged. Add to `otto.toml`:

```toml
[transitions]
directory = "transitions"          # one *.toml file per command in this folder
rules = "register_transition_rules" # optional: bare export name in your [adapters].module
# register = "register_legacy_transitions"  # optional: legacy Python commands coexist
```

At least one of `directory` or `register` is required. `rules` needs the existing `[adapters].module`; a built-ins-only folder needs no adapter and no `rules`. Each file's stem is the command name and must equal `name` in the file. An absent configured folder is an empty inventory, not an error.

Inspect declarations without running anything — no state read, no guard, no factory, no provider call, no credentials:

```sh
otto transitions list
otto transitions show <name>
```

Invoke a command through the singular surface, exactly as legacy commands are invoked (legacy `list` and `show` command names keep working):

```sh
otto transition <name> [arguments]
otto transition --dry-run <name> [arguments]   # preview: writes nothing, sends nothing
```

Exit 0 means applied, no-op, or a clean dry-run. A refusal or execution failure exits 1; argument errors exit 2. A refusal applies no effect at all — not even a fix.

## Anatomy of a declaration

The top-level keys are closed: `version`, `name`, `description`, `arguments`, `state`, `bindings`, `authority`, `guards`, `effects`. `version = 1`, `name` is a nonempty token equal to the file stem, `description` is one line. Unknown keys, wrong types and duplicate names fail with file and line.

| Key | What it declares |
| --- | --- |
| `arguments` | Ordered entries: `name`, `type` (`string`, `integer`, `boolean`), exactly one of positive `position` or nonempty `flags`, optional `required`, `repeat`, `choices`, `default`, `help`. Positionals are contiguous from 1. `--dry-run` is reserved by the runner. |
| `state` | Optional `{ reader = "registered-name" }`: one named local reader, called exactly once per invocation. Its result reaches every binding, guard and effect. |
| `bindings` | Ordered `record` or `row` bindings (below). |
| `authority` | Required for every effectful declaration (below). |
| `guards` | Ordered checks. Each has a unique `id`, exactly one of `builtin`, `rule` or `check`, a fixed `inputs` map, and a `source`. A `check` guard may add `context` (`base`, `event`, `body_file` only). A guard may add `[guards.override]` (below). |
| `effects` | Ordered changes. Each has a unique `id`, exactly one of `builtin` or `rule`, a fixed `inputs` map, optional `purpose = "fix"`, optional `list_join` on a data-writing builtin (below), optional `record` (record a confirmed result), optional `requires` naming earlier effects only. |

Values are `ValueRef`s — a table with exactly one of `literal`, `arg`, `binding`, `state`, `result`. Dot paths (`state = "claim.progress"`, `result = "post.url"`) only select fields. There is no indexing, wildcard, arithmetic, concatenation, comparison or fallback. A missing optional argument stays absent; a ruleGuard decides what absence means. Nested input maps are literal field-name-to-ValueRef maps.

### Bindings

- **record**: `name`, `kind = "record"`, `record_kind` (a stable kind key from `otto.toml`), and `id` as a ValueRef. Resolves to exactly one record or refuses. The `id` value follows the kind's identity policy in `otto.toml` — for a `slug` kind read from filename stems, the stem (for example `pier-1`), not the path.
- **row**: `name`, `kind = "row"`, `owner` (an earlier record binding), optional contained sibling `file` and literal `section`, exact `header`, `key_columns`, one `key` ValueRef per key column, optional `key_mode = "task-id"`. Selects one live table and one row by the full key tuple; absent, malformed or duplicate matches refuse. Key columns are immutable: no effect may update them. Store identity, never a line number.

`append-row` needs no binding kind: its effect inputs name the owner record binding, optional `file`/`section`, exact `header`, `key_columns`, and a fully supplied `row` covering the header exactly. An absent key appends once; an identical retry is a no-op; conflicting content, a duplicate key or a changed table refuses before any write.

### Authority — required, with no substitute

A declaration with a non-empty `effects` array is effectful — any entry counts, including a `fix` and a rule factory that might return nothing at runtime. Every effectful declaration must declare:

```toml
[authority]
actor = { state = "actor" }          # or arg / literal / binding
allowed = { state = "allowed_actors" }
roles = ["manager"]
source = "path/to/permission.md#anchor"
```

The actor passes only when the resolved canonical `(role, session)` is in the resolved `allowed` set **and** its role is in `roles`. There are no default actors. No guard, however named, substitutes for this block.

- No `[authority]` on an effectful declaration: structural refusal `missing-authority` at the first `[[effects]]` line. `otto check` fails it; invocation refuses before the state read, with zero writes.
- A block that cannot resolve (no actor, unknown actor): Gate `authority-unresolved`.
- An actor outside the recorded permission: Gate `authority-denied`.

Both gates are located at the block's `source` and aggregate with other findings in the same pass. An effect-free declaration (`effects = []`) may omit `[authority]`; if it declares one, the block is evaluated normally. Legacy Python `Transition`s keep their existing semantics and gain no authority prerequisite.

Identity is recorded, not authenticated. Resolve the actor from authoritative local records through a state reader where you can; a caller-supplied actor string is a claim the workspace chose to record, not proof of who called. Where an actor value is a string, its recorded form is `role:session`; in `allowed` literals, each actor is a `[role, session]` pair.

## Built-ins vocabulary

Guards (`builtin =`):

| Built-in | Inputs | Passes when |
| --- | --- | --- |
| `field-in` | `record`, `field`, `values` | the record's field value is one of `values` |
| `field-present` | `record`, `field` | the field exists and is non-blank |
| `actor-allowed` | `actor`, `allowed`, optional `roles` | the actor is in the allowed set (and role, if given) |
| `path-exists` | `path`; optional `base` (`"root"`/`"record"`), `record`, `allow_dir` | the path is contained in the workspace and exists |

Effects (`builtin =`):

| Built-in | Inputs | Notes |
| --- | --- | --- |
| `set-field` | `target` (record or row binding), `field`, `value` | refuses to update a row key column |
| `update-row` | `target` (row binding), `values` map | non-key columns only |
| `append-row` | `owner`, `header`, `key_columns`, `row`; optional `file`, `section` | see Bindings; identical retry is a no-op |
| `tick-row` | `target` (row binding); optional `column`, `suffix` | ticks one cell; the caller supplies the suffix, this primitive does not judge its proof |
| `record-template` | `path`, `template` (exact text); optional `replacements`, `previous` | writes authored template text with literal one-pass substitutions; create-only or identical-skip without `previous` |
| `board-issue` | `repo`, `title`, `body`, `marker`; optional `labels` | confirmed result fields: `url`, `number`, `operation_id` |
| `board-comment` | `repo`, `number`, `body`, `marker` | confirmed result fields: `url`, `operation_id` |
| `refresh-views` | optional `views` (names, or all) | runs after the record effects it depends on |

Data-writing effects (`set-field`, `update-row`, `append-row`, `tick-row`, `record-template`) also accept an effect-local `list_join` policy (below).

A `check` guard names a registered check ID and resolves exactly that registry; missing required PR context is a gate, never a skipped pass.

### `path-exists`

`path-exists` refuses unless a declared path resolves, without following
symlinks, to an existing entry inside the workspace.

```toml
[[guards]]
id = "brief-exists"
builtin = "path-exists"
inputs = { path = { literal = "docs/brief.md" } }
source = "docs/authority.md#intake"
```

`base` is static and chooses what `path` is relative to: `"root"` (the
default) is the workspace root; `"record"` confines the path strictly to
the bound record's own directory and then requires `record`, the binding
name (and forbids it otherwise). `allow_dir` defaults false, so a
directory refuses unless you opt in. Inputs are ordinary `ValueRef`s;
`base` and `allow_dir` are literals. Containment is descriptor-relative
and non-following: every component is opened with `O_DIRECTORY |
O_NOFOLLOW` from the workspace root and the leaf is `stat`-ed without
following links, so no path — and no `"record"` base — may pass through or
name a symlink, and any symlink (inside the workspace, pointing out, or
dangling) refuses identically as `path-escape`. Precedence is safety
before existence: any non-waivable refusal — empty, malformed, escaping,
a symlink, a wrong type, unreadable or unresolvable — refuses the whole
guard, in input order, ahead of a waivable miss (`path-missing`). The
result is a guard-time observation, not
token — a later effect sees its own filesystem state (TOCTOU), so
`path-exists` never replaces `[authority]` or an effect preflight.

### Formatting list values (`list_join`)

A value that is a list is never written as Python `repr`. Name an
effect-local `list_join` policy — a sibling key of the `[[effects]]`
entry — to join it into the emitted text:

```toml
[[effects]]
id = "set-tags"
builtin = "set-field"
list_join = "comma-space"
inputs = { target = { binding = "target" }, field = { literal = "Tags" },
           value = { binding = "tags" } }
```

`list_join` is allowed on the five data-writing effects — `set-field`,
`update-row`, `append-row`, `tick-row` and `record-template` — and takes
`"comma-space"` (`, `) or `"newline"` (`\n`). `"newline"` is allowed on
`record-template` only, where authored template text is the natural
sink. It joins the resolved list into the emitted text at that effect's
sink; it does not change `ValueRef` grammar, which stays the closed
references above. A non-string element refuses (`list-invalid-element`),
an empty list refuses (`list-empty`), and a list reaching a data effect
with no policy refuses cleanly (`list-unformatted`) instead of writing
`repr`. Joining is presentation, not a lossless encoding — the text is
not the list, and no reader reverses it. Destination validation (key
columns, declared fields, exact header coverage) still runs on the
joined result after the join.

### Per-guard overrides (`[guards.override]`)

A guard can clear a specific business refusal by recording an exception
through exactly one command argument, with an opt-in `[guards.override]`
nested in the guard:

```toml
[[guards]]
id = "brief-exists"
builtin = "path-exists"
inputs = { path = { literal = "docs/brief.md" } }
source = "docs/authority.md#intake"
[guards.override]
arg = "reason"
min_length = 8
codes = ["path-missing"]
```

The table is closed — `arg` names the argument, `min_length` its
shortest acceptable value, and `codes` the business codes it may clear.
Overrides are restricted to guards with a discrete business refusal and
to core-allowlisted codes only:

| Guard | Codes it may clear |
| --- | --- |
| `path-exists` | `path-missing` |
| `field-present` | `field-missing` |
| `field-in` | `field-in-denied` |

An override is forbidden on `[authority]`, on `actor-allowed`, and on
any `rule` or `check` guard. The binding is one-to-one: each guard has
at most one override and each argument backs at most one guard. When the
guard already passes, the override is unused and the declaration refuses
(`override-unused`) — an exception must clear a failure that would
otherwise refuse, never paper over a pass. A malformed or
non-allowlisted override refuses (`override-invalid`); a value shorter
than `min_length` refuses (`override-too-short`). A cleared guard is
reported as a structured `OverrideRecord(guard_id, gate_codes, arg,
reason)` in `Receipt.overridden`, kept separate from the ordinary
`checked` findings — never mixed into them. The receipt is the engine's
account of this invocation; it is not durable workspace auditing unless
a declared effect persists it.

## Typed refusals and fixes

Every finding is one of:

- **Gate** — an objective precondition is false or unverifiable. It refuses. Each carries a stable code, message, source(s) and remedy when known.
- **Decision** — a legitimate discretionary decision is missing. It refuses and must name the deciding role and the exact step that clears it. A gate may declare `satisfied_by = [<decision-reader names>]`: a registered local reader that verifies a recorded exception (authority, exact scope, evidence). It never grants one.
- **Fix** — an effect with `purpose = "fix"` that repairs deterministic form damage from established facts. It never refuses and is never a guard result. It shows in the dry-run, applies in ordinary order when all gates clear, and applies nothing when any gate or decision refuses. Missing authority or evidence is never a fix.

A plain string returned by a legacy predicate stays a gate. All independent gates and decisions are reported in one pass, grouped by the role that acts, deduplicated by identity — fixing only the first refusal and re-running to find the next is the failure this prevents. On refusal, state for each finding: what is missing, its source, who acts, and the concrete remedy. Supply the missing fact, or record the decision through its named step. Never weaken, remove or reword a guard to get a pass.

## The named-rule escape hatch

When declaration vocabulary is not enough, register named local rules in your trusted adapter module and call them by name. The `rules` export is called with the workspace and returns one `RuleRegistry` with four disjoint collections — `readers`, `predicates`, `effects`, `decisions`. A name such as `myws.card-state` is looked up in that registry; it is never imported, shelled out to, or parsed as a path.

| Kind | Signature | Contract |
| --- | --- | --- |
| Reader | `read(Invocation) -> StateRead(values, findings)` (or a plain mapping) | Read-only; called once per invocation; no effects. Report every independent failure you can establish as explicit unknowns, never silent passes. |
| Predicate | `check(Context, bound_inputs) -> list[Gate \| Decision \| str]` | Read-only. Empty list passes. A plain string is a gate. |
| Decision reader | `resolve(Context, bound_inputs) -> DecisionEvidence(found=True) \| MissingDecision` | Read-only. Verifies a named, scoped recorded exception; never creates one. |
| Effect factory | `prepare(Context, bound_inputs) -> Effect` or a finite tuple of effects | Preparation/probes are read-only; only `apply()` writes. Return an empty tuple for a genuine no-op. |

Minimal registration:

```python
from otto.declarations import RuleEntry, RuleRegistry, StateRead
from otto.transitions import Gate

def read_state(inv):
    return StateRead({"actor": ("manager", inv.arguments.get("session", "")),
                      "allowed_actors": [("manager", "sess-1")]})

def pred_clearance(ctx, bound):
    slip = bound.get("slip")
    if slip is None or not slip.record.fields.get("Clearance"):
        return [Gate("clearance-missing", "Clearance reference is missing",
                     "docs/harbour-rules.md#clearance", step="record the clearance reference")]
    return []

def register_transition_rules(workspace):
    return RuleRegistry(
        readers={"myws.state": RuleEntry(read_state)},
        predicates={"myws.clearance": RuleEntry(pred_clearance)},
    )
```

Duplicate names, unknown names, the wrong kind or a wrong return shape fail at the declaration before any write. Trusted adapter code runs as repository code: import-time writes, provider calls or mutations violate this contract — keep the factory read-only by contract and let only effect `apply()` write. A result-capable effect declares its result fields and returns a typed confirmed result from `confirmed_result()`; the runner never scrapes a display string for an issue number. Record that confirmed result with the effect's `record = { target = <binding>, values = { ... } }`, or a later effect's `{ result = "effect-id.field" }` — earlier effects only, never forward.

## Worked example (built-ins only)

A workspace with a `note` kind. This command sets `Note` to `ready`, but only on a proposed note whose keeper is recorded, and only by the recorded manager session:

```toml
version = 1
name = "note-set"
description = "Set the note field on the bound record"
arguments = [
  { name = "record", type = "string", position = 1, required = true },
  { name = "actor", type = "string", flags = ["--actor"], required = true },
]
[[bindings]]
name = "target"
kind = "record"
record_kind = "note"
id = { arg = "record" }
[authority]
actor = { arg = "actor" }
allowed = { literal = [["manager", "sess-1"]] }
roles = ["manager"]
source = "docs/authority.md#note-set"
[[guards]]
id = "proposed"
builtin = "field-in"
inputs = { record = { binding = "target" }, field = { literal = "Status" },
           values = { literal = ["proposed"] } }
source = "docs/authority.md#note-set"
[[guards]]
id = "keeper-present"
builtin = "field-present"
inputs = { record = { binding = "target" }, field = { literal = "Keeper" } }
source = "docs/authority.md#keeper"
[[effects]]
id = "set-note"
builtin = "set-field"
inputs = { target = { binding = "target" }, field = { literal = "Note" },
           value = { literal = "ready" } }
```

With a state reader, bind `actor` and `allowed` from `state` instead of trusting the caller — that is the usual shape in a real workspace.

## Procedure

1. Read `otto.toml` and the target records. Use the workspace's own kind keys, field names, headers and permission source. If a name you need is not there, stop and ask — do not invent it.
2. Decide the layer for each piece: built-in, registered check, or named local rule. Apply the admission rule above to anything you think is missing from Otto.
3. Write `transitions/<name>.toml` (stem equals `name`) and opt in under `[transitions]`. Every effectful command declares `[authority]`. Give every guard a `source` that names where its requirement lives.
4. Prove in this order, keeping receipts separate from your judgement about them:
   - `otto transitions list` and `otto transitions show <name>` — inspection only, nothing ran.
   - `otto check` — structural validity, unknown or duplicate names, signature and collision failures, with file and line. A malformed declaration fails `otto check` even though an unrelated legacy command may still run.
   - `otto transition --dry-run <name> ...` — the preview. Confirm it names the planned changes and writes nothing.
   - `otto transition <name> ...` — apply once. Then run it again: a correct retry is a no-op, not a second write or post.
   - Refusal cases: run against a record missing two independent items and confirm both are named, with sources, in one receipt and nothing was written. Run as an actor outside the recorded permission and confirm `authority-denied` with zero writes.
5. Respond to refusals by finding, not by guard-editing: for each gate or decision, name the missing item, its source, the acting role and step, and supply the fact or route the decision. If the declaration itself was wrong (wrong field, wrong binding, missing authority), fix the declaration and say what changed.

## Completion

- `otto transitions list` shows the command; `otto check` is green.
- Dry-run previews the exact planned effects and writes nothing.
- Apply succeeds once; an identical retry is a no-op.
- A record missing two independent items is refused with both named and sourced in one pass, zero writes.
- An actor outside the recorded permission is refused (`authority-denied`), zero writes.
- Every non-built-in behaviour is a named local rule with a stated source, and no new built-in was assumed.
- The receipt (what the engine did, command by command) is recorded separately from the actor's judgement (what the author concluded from it).

