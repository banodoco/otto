# DT-2 evidence — declaration bodies, bindings and named rules

Base: `3c2eca0bed46b9c498d1da006083cf089ced590e` on `task/declared-transitions/DT-2`.

## Implemented

- `otto/config.py`: `[transitions]` gains `directory?` and `rules?` beside
  `register?`. At least one of `directory`/`register` is required; `register`
  and `rules` are bare export names requiring `[adapters].module`; a
  built-ins-only directory needs no adapter; `rules` alone is not an opt-in.
  `TransitionRegistration(register, directory, rules)` stays positional
  compatible. Registration validation also checks the `rules` export.
- `otto/declarations.py` (new): module-free structural discovery of direct
  `*.toml` children (stem = name, contained non-symlink paths, absent folder
  is empty), closed version-1 schema validation with file/line diagnostics,
  RS1.1 `missing-authority` structural refusal for effectful declarations,
  the §4.1/§8.5 `append-row` input shape (owner record binding, contained
  file, section, exact header, key_columns, fully supplied row; no new
  binding kind), record/row bindings re-resolving by stable identity,
  registered-check context binding, one state read per invocation, the
  named `RuleRegistry` (readers/predicates/effects/decisions, disjoint
  names, signature checks, declared result fields), authority Gates
  (`authority-unresolved`/`authority-denied`), gate/decision aggregation
  grouped by role, `purpose = "fix"` effects, confirmed-result recording
  into the bound row/record by stable identity with fresh-process recovery
  through `confirmed_result()`, and separate registry/collision validation
  (`check_diagnostics`) that loads trusted factories but runs no rule.
- `otto/transitions.py`: `Gate`/`Decision` typed findings and grouped
  `Receipt` rendering (legacy `missing` projection preserved); a
  declared+legacy same-name error in `workspace_registry` (filename stems
  only, no parsing); `invoke` delegates to a declared command when its stem
  matches (legacy `list`/`show` invocation unchanged when no declaration
  collides). Loading/binding lives in new functions in `declarations.py`.
- `otto/cli.py`: plural `otto transitions list|show` (each subcommand its
  own `add_parser` block), handled before workspace adapter loading so
  inspection imports no adapter module and runs no callbacks; a
  `declared-transitions` check entry makes ordinary `otto check` fail on
  malformed declarations with file and line. The existing singular
  `transition` parser and dispatch are untouched.
- `docs/contract.md`: new section 20 only, implementing the §10 handoff
  (bounded exception, authority rule, schema/discovery, named rules, typed
  refusals/fixes, compatibility matrix, module map).
- `tests/test_declarations.py`: 21 focused tests (below).

`otto/effects.py`, `otto/boards.py` and every other lane's commands were
not touched. Built-in effect execution reuses existing `otto/effects.py`
helpers where they exist (`update-row`/`tick-row`/`record-template`/
`board-issue`/`board-comment`); `set-field`, row recording and the
`append-row` six outcomes are implemented in `declarations.py` over the
existing file-effect seam. Admitted built-in expansion itself remains
DT-3a (`otto/builtins.py`), and the safe-send helper remains DT-3b.

## Focused proof (in `tests/test_declarations.py`)

- Traces A/A2 (missing authority, built-in and empty-returning rule
  factory): structural refusal, reader and factory uncalled, zero writes.
- Trace B: `authority-denied` for an actor outside `allowed_actors`,
  `authority-unresolved` when no actor is reported; zero writes.
- Trace C: valid recorded actor applies once, retry is a no-op.
- Trace D: effect-free declaration with `effects = []` and no authority
  runs read-only.
- Legacy only: legacy commands named `list` still invoke through the
  singular surface. Declarations only and mixed configurations run.
- Absent folder: empty inventory, no diagnostics.
- Malformed declaration: `otto check` fails with `transitions/<file>:<line>`;
  an unrelated legacy invocation still works; a malformed file whose stem
  is the requested name is a conflict, not a fallback.
- Out of root: `../` directory refused at config load; symlinked
  declaration file refused at discovery with no callbacks.
- Plural `list`/`show`: adapter import log stays empty (no module import,
  no callbacks, no writes).
- Duplicate declared+legacy name: invocation and check refuse, no writes.
- Refusal aggregation: two Gates and one Decision appear in one receipt
  grouped by role; a fix effect does not apply on refusal, appears in
  dry-run and applies when gates clear; a legacy string stays a gate.
- State reader runs exactly once per invocation across guards/effects
  (dry-run and live counted separately).
- Unknown rule names, wrong predicate return shape and missing PR check
  context refuse before any write; registered-check context from
  invocation arguments passes.
- Confirmed result: a plan-claim-shaped fixture posts an issue number,
  crashes after the post and before recording, then in a fresh subprocess
  recovers the number through `confirmed_result()` and records it by row
  identity without re-posting (post applied exactly once).
- `append-row` (§8.5 shape): absent key inserts one row, identical retry
  no-ops, conflicting content under the same key refuses as a Gate with
  zero writes.
- Config: directory-only without adapter loads; `rules` alone and
  `rules` without an adapter are refused with authored locations.

## Commands run (venv at `/tmp/dt2-venv`, `pip install -e .` exit 0)

| Command | Exit |
| --- | --- |
| `python3 -m venv /tmp/dt2-venv && /tmp/dt2-venv/bin/pip install -q -e .` | 0 |
| `PYTHONPATH=tests python -m unittest tests.test_declarations` (21 tests) | 0 |
| `PYTHONPATH=tests python -m unittest tests.test_transitions tests.test_transitions_cli tests.test_transitions_config tests.test_effects tests.test_declarations` (76 tests) | 0 |
| `PYTHONPATH=tests python -m unittest tests.test_config tests.test_cli` (43 tests) | 0 |
| `PYTHONPATH=tests python -m unittest tests.test_checks tests.test_pipelines` (47 tests) | 0 |
| `otto skills build` in `dev/` | 0 |
| `otto check` in `dev/` (after skills build) | 0 |

Note: `otto check` before the skills build reported only the pre-existing
`skill-packages-current: generated skill packages are missing` finding;
after `otto skills build` it is clean.

## Remaining claims

- DT-3a owns the admitted built-ins module and its own fixtures (including
  the remaining `append-row` cases: duplicate table/key and changed
  target); DT-2 implements and tests insert/retry/conflict.
- DT-3b owns safe-send recovery; DT-2's confirmed-result fixture uses a
  local durable result effect, not a provider.
- Composite-key `update-row` in DT-2 goes through the declaration row
  transform in `declarations.py`; DT-3a may replace it with the built-in.
