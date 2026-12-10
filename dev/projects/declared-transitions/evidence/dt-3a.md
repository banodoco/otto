# DT-3a evidence — admitted built-ins and the RS1.2 shared row writer

Base: `0faa49e7863554db1d5513504b944599ed92642d` on
`task/declared-transitions/DT-3a`. Contract: `contract.md` §§2, 4.1
(including RS1.2 and RS1.6), 8.6, 9 at this base.

## Implemented

- `otto/effects.py` (RS1.2 reserved symbols only): `_row_effect` and
  `update_table_row` extended with three optional keyword parameters whose
  legacy defaults preserve every existing call —
  `section` (one fence-aware level-2 heading scope; zero or multiple such
  sections refuse), `compound_key` (ordered `(column, value)` pairs; a row
  matches only when every pair matches; mutually exclusive with the legacy
  single-key/`task_id` form, both-or-neither is a factory-time
  `ValueError`), and `expected` (preflight snapshot of named cells; a
  mismatch at apply refuses as a changed target with zero writes, while
  unrelated intervening edits are preserved byte-for-byte).
  `tick_table_row` is unchanged and internally shares the extended
  `_row_effect` through the legacy single-key form; no compound tick is
  admitted. Selection reuses the existing `_tables`/`read_task_rows`
  parsing and the existing byte-preserving splice.
- `otto/builtins.py` (new): the complete DT-1 admission list as adapters
  over existing writers — guard built-ins `field-in`, `field-present`,
  `actor-allowed`; effect built-ins `set-field`, `update-row`,
  `append-row`, `tick-row`, `record-template`, `board-issue`,
  `board-comment`, `refresh-views`, plus confirmed-result recording
  (`record_result`) over the same writers. `update-row`/`tick-row` call
  `otto/effects.py` only (compound key, section and expected snapshot are
  supplied from the resolved row binding); there is no second update-row
  writer in this module. `append-row` (RS1.6) has no `effects.py`
  counterpart, so its target resolution (owner record, contained file,
  section, exact header, key columns, fully supplied row), whole-table
  preflight snapshot and insertion live here over the existing
  file-effect seam and table parsing. Refusals raise `Refusal` carrying a
  typed `Gate`; board effects delegate to the existing marker effects.
- Tests: RS1.2 traces and factory validation in `tests/test_effects.py`;
  per-built-in accept/refuse in normal and dry-run (probe-only) modes, the
  six `append-row` outcomes, and fake-transport board tests in new
  `tests/test_builtins.py`. No credentials or network are used.

## Focused proof

RS1.2 traces (executed exactly as §4.1 specifies):

- Trace 1: one row of the four-row Posts table selected by the
  `(Deliverable, Channel, Planned)` tuple whose individual values all
  repeat; only that row's `Status`/`Link` cells change; retry is a no-op.
- Trace 2: `section="Posts"` selects the Posts table over an
  identical-header Archive table; the same key with no section refuses
  with zero writes.
- Trace 3: a duplicated tuple refuses with zero writes, even when one
  copy already carries the requested values.
- Trace 4: an intervening edit to an expected cell (`Status` withdrawn)
  refuses with zero writes and preserves the edit; an unrelated
  intervening edit (prose and another row's `Link`, CRLF file) survives
  byte-for-byte while the requested cells splice into the latest bytes.
- Existing single-key, `key_column` and task-ID row/tick tests stay green;
  fenced `## Posts` headings are ignored by section selection.

`append-row` (§4.1/§8.5): absent key inserts one row as the table's last
row preserving unrelated bytes; identical retry no-ops; conflicting
content, duplicate table, duplicate key and changed-target-at-apply all
refuse with zero writes; dry-run probes insert without writing.

Each admitted built-in has accepting and refusing cases in normal and
dry-run modes with zero writes on refusal (`tests/test_builtins.py`):
guards (field-in/field-present/actor-allowed, unknown names),
`set-field` (record frontmatter and row cell; missing field and key
column refuse), `update-row` (compound accept; key-column, unknown-column
and intervening-edit refusals), `tick-row` (accept with suffix;
non-tickable state refuses), `record-template` (create; conflicting
existing content refuses), `record_result` (confirmed value recorded;
key column refuses), `board-issue`/`board-comment` (fake transport at
`otto.effects._api`: accept, dry-run posts nothing, retry skips on the
marker, unconfirmed/bad POST refuses), and `refresh-views` (fake
load/check/sync: stale views refresh, dry-run syncs nothing, unknown view
and load errors refuse at construction).

## Commands run (venv at `/tmp/dt3a-venv`, `pip install -e .` exit 0)

| Command | Exit |
| --- | --- |
| `python3 -m venv /tmp/dt3a-venv && /tmp/dt3a-venv/bin/pip install -q -e .` | 0 |
| `python -m unittest discover -s tests -p 'test_builtins.py'` (14 tests) | 0 |
| `python -m unittest discover -s tests -p 'test_effects.py'` (25 tests) | 0 |
| `python -m unittest discover -s tests -p 'test_declarations.py'` (21 tests) | 0 |
| `python -m unittest discover -s tests -p 'test_transitions.py'` (21 tests) | 0 |
| `python -m unittest discover -s tests -p 'test_transitions_cli.py'` (11 tests) | 0 |
| `python -m unittest discover -s tests -p 'test_transitions_config.py'` (5 tests) | 0 |
| `python -m unittest discover -s tests -p 'test_task_rows.py'` (9 tests) | 0 |
| `python -m unittest discover -s tests -p 'test_config.py'` (26 tests) | 0 |
| `python -m unittest discover -s tests -p 'test_cli.py'` (17 tests) | 0 |
| `python -m unittest discover -s tests -p 'test_checks.py'` (8 tests) | 0 |
| `python -m unittest discover -s tests -p 'test_pipelines.py'` (39 tests) | 0 |
| `otto skills build` in `dev/` (no tracked changes) | 0 |
| `otto check` in `dev/` | 0 |

## Remaining claims

- Dispatch scope for DT-3a permitted only the new `otto/builtins.py`, the
  `otto/effects.py` writer symbols above, tests and this evidence, so
  `otto/declarations.py` was not rewired: its DT-2 interim inline
  built-ins (including its declaration-side row transform without an
  `expected` snapshot) remain the live declared-invocation path until the
  manager integrates `otto/builtins.py` there. The built-ins module is
  exercised directly by `tests/test_builtins.py` in the §3.2 bound-input
  shapes.
- `tick-row` keeps the legacy single-key/task-ID writer form per §4.1
  (no compound tick in v1); a compound-key row whose first key column is
  not unique refuses through that writer rather than guessing.
- Safe-send recovery (DT-3b), guidance/discovery (DT-4) and both consumer
  trials (DT-5/DT-6) are separate cards; nothing here claims a live send.
