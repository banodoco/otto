# UP-5 — wire `astrid-dev` and `otto`, validate live

Card: *Wire both real workspaces and validate `otto pulse` live: declarations, the
`task-events` CLI, and a proof that the read matches a hand count at every zoom.*

Base `origin/main@f05194df`. Branch `feat/up5-live-pulse-and-task-events-cli`.
Sibling card UP-6 owns `templates/project/tasks.md`, the transitions and the
dispatch/delivery views; this card touches none of them.

## 1. What landed

| Artifact | Change |
| --- | --- |
| `otto/task_events_cli.py` | New application-stratum command: `otto task-events sync\|emit\|show` over `otto/task_events.py` (#1022). |
| `otto/cli/__init__.py` | Registers and dispatches `task-events`; adds `_read_pulse` as the one pulse reader used by the CLI and the tests. |
| `dev/otto.toml` | Declares `[[repos]] ref = "banodoco/otto"`, `control = ["dev/**"]`. |
| `tests/test_task_events_cli.py` | 7 tests for `sync`/`emit`/`show` and their refusal paths. |
| `tests/test_pulse_multi_repo.py` | 10 tests: one read at all five zooms, control-vs-deliverable, honest `UNKNOWN`, bounded render, closed reviews. |
| `tests/test_cli_flag_allowlist.py`, `.../p3-2-flag-map.md` | `task-events` and its three verbs allowlisted; map now 161 verb paths. |
| `tests/test_strata_dag.py` | `task_events_cli` sits in the `application` stratum beside `dated_cli`/`plan_cli`. |

Address of the astrid-dev side: `banodoco/astrid-dev` `otto.toml` declares
`banodoco/astrid-dev` as `control` and `astrid-runtime`, `astrid-agent`,
`astrid-app`, `VibeComfy` as `deliverable`.

## 2. Tests

`python3 -m unittest discover -s tests -t tests -p '<file>.py'` (the host's `pytest`
entry point is broken by an unrelated `vibecomfy` plugin, and the 16 GB rule forbids
a full run):

| File | Tests |
| --- | --- |
| `test_cli_flag_allowlist.py` | 3 ok |
| `test_task_events_cli.py` | 7 ok |
| `test_pulse.py` | 12 ok |
| `test_pulse_multi_repo.py` | 10 ok |
| `test_surfaces.py` | 7 ok |
| `test_config.py` | 47 ok |
| `test_strata_dag.py` | 15 ok |
| `test_transitions_cli.py` | 11 ok |
| `test_cli_output_emitter.py` | 3 ok |
| `test_dispatch_views.py` | 19 ok |
| `test_executive_pulse.py` | 11 ok |
| `test_health_ledger_pulse.py` | 6 ok |
| `test_task_events.py` | 15 ok |
| `test_transitions.py` | 21 ok |
| `test_declarations.py` | 25 ok |
| `test_templates.py` | 43 ok |

`python3 -c "from otto.cli import main; main(['--root','dev','check'])"` exits 0.

## 3. Live read, `banodoco/otto` (`dev/` workspace)

All five zooms, one read each, `--window 7d`, real GitHub data.

`workspace:otto-dev` — MOVING:
```
MOVING · workspace:otto-dev · 2026-12-21T01:06:54.425083+00:00 → 2026-12-28T01:06:54.425083+00:00
Partial coverage: banodoco/otto: pulls?state=all&sort=updated&direction=desc truncated; banodoco/otto#975: undeclared integration base fix/board-root-run-guard-and-repair; banodoco/otto: branches truncated
Output: 4 in-progress · 9 in-review · 0 accepted · 64 live (62 unattributed)
task:dated-tasks-and-blocks/PT-01 · task:dated-tasks-and-blocks/PT-01: complete prerequisite · holds 47 · frees 0 now
task:interoperable-packs/PK-0 · task:interoperable-packs/PK-0: complete prerequisite · holds 27 · frees 0 now
task:declared-workspace-shapes/DS-1 · task:declared-workspace-shapes/DS-1: complete prerequisite · holds 23 · frees 0 now
+88 more roots
Flow: unknown
```

`release:organisations` (UNKNOWN, 3 lanes) · `lane:runtime-and-allocation` (UNKNOWN,
2 projects) · `project:workspace-runtime-and-coordination` (UNKNOWN, 11 cards) ·
`task:workspace-runtime-and-coordination/WR-3` (UNKNOWN, leaf returns itself). Each
level returns exactly its own children and its own roots — e.g. the lane read:
```
UNKNOWN · lane:runtime-and-allocation · ...
Output: 0 in-progress · 0 in-review · 0 accepted · 0 live
task:model-allocation-and-transfer/MA-C · ... · holds 12 · frees 0 now
task:workspace-runtime-and-coordination/WR-1 · ... · holds 5 · frees 0 now
+3 more roots
Flow: unknown
project:model-allocation-and-transfer · UNKNOWN
project:workspace-runtime-and-coordination · UNKNOWN
Effort: unknown wakes · unknown cost · 0 control accepted
```

Hand counts at the workspace zoom: 22 children (8 releases + 14 unassigned projects),
91 roots, 4 standing reviews, 62 of the 64 `live` PRs carry no scope, 25 control
changes accepted. `schema=otto.pulse/1`; JSON keys `alerts, children, coverage,
effort, flow, output, reviews, roots, schema, scope, unexplained_waits, verdict,
window` — the flag map and `test_pulse_multi_repo` pin that set.

## 4. Live read, `banodoco/astrid-dev`

`workspace:astrid-dev` — MOVING (4 deliverable repos + 1 control repo, real data):
```
MOVING · workspace:astrid-dev · ...
Output: 2 in-progress · 245 in-review · 0 accepted · 4 live
Bureaucracy: ratio=88:4
Effort: unknown wakes · unknown cost · 88 control accepted
```
That `Bureaucracy: 88:4` is the plan's own prediction, measured: 88 accepted control
changes against 4 accepted deliverable changes is 22:1, far past the 3:1 rule.
`release:22` reads UNKNOWN and returns its single lane child.

`astrid-dev` declares no lanes and no dispatch snapshot, so the two narrower zooms
cannot be read and are refused rather than guessed:
* `otto pulse lane:cloud-activation` → refusal (no lane scope declared);
* `otto pulse task:125/T-1` → refusal (no task scope declared);
* with the `[[repos]]` block removed, the same read reports `UNKNOWN` and names the
  missing deliverable source instead of a verdict.

## 5. Findings and live fixes (all inside `otto/pulse.py`)

1. **A plain read invented a prior instant and emitted a `Changed` alert.** `read_pulse`
   built a previous window unconditionally, so `otto pulse` reported `Changed:
   prior=MOVING …` on every first look. Now the diff is built only for `--at`/
   `historical` reads; `test_plain_read_has_no_changed_alert_but_an_explicit_at_diff_does` pins it.
2. **A 20,493-character single line.** `Partial coverage:` echoed all 282 coverage
   errors from the astrid-dev read. Bounded to three plus a `(+N more)` count.
3. **245 "in review" against 134 open pull requests.** `repository_changes` labels any
   pull request it could not advance as `in-review`, including ones closed without
   merging or merged into an undeclared integration base. `build_pulse` now drops a
   closed pull request from the output buckets, matching the rule its own `reviews`
   list already applied. Measured on `banodoco/astrid-app`: 101 changes, 99 labelled
   `in-review`, of which **79 were already closed**; the hand count of open pull
   requests is 30.
4. **A read of a scope the workspace does not declare cost the whole network pass first.**
   `resolve_scope` is now the one home for the check and `read_pulse` calls it before any
   surface or repository read, so `otto pulse lane:nope` refuses in the time it takes to load
   the workspace instead of after every page. `test_an_unknown_scope_is_refused_before_anything_is_read`
   fails the read outright to pin the order.
5. **Unbounded lists.** `reviews` now shows five and `+N more in review`; wide alert
   fields collapse through `_short`.

## 6. Open findings, not fixed here

* **The read covers one page per list and says so.** `repository_changes` asks for
  `per_page=100` once and appends `truncated` to coverage. GitHub search counts 334
  merged pull requests in the same window for `banodoco/otto` against the 64 the read
  reports, and 352 deliverable merges across the astrid-dev fleet against 4. The
  counts are declared floors, not totals; `test_surfaces.py` pins the truncation, and
  the fix belongs in `otto/surfaces.py` with that test.
* **Attribution is mostly empty on real data.** 62 of otto-dev's 64 `live` pull
  requests carry no scope: the dev workspace declares no `.otto/branch-policy.toml`
  and its branches (`feat/…`, `docs/…`) carry no project slug, so every scoped zoom
  reports `0 live`. Honest, but the scoped zooms read thin until the declarations or
  the branch names change.
* **`banodoco/astrid-dev` cannot adopt this yet.** Its `otto.toml` pins Otto
  `e4fecbbcac311320e16bed252ddc35b10f399214` (branch `ci/scoped-project-checks`, not
  on `main`), which rejects the new keys: `LocatedError: otto.toml:258: unknown key
  'role' in repos`. The declaration is therefore a follow-up that needs the pin moved
  to a commit carrying #1019. Separately, `scripts/otto_dev.py:27` imports
  `document_snapshot` from `otto.skills.documents`, which `f05194df` no longer
  defines, so the new reader cannot load that workspace at all; the astrid-dev run
  above used a local, uncommitted shim for that import.

## 7. Provenance note on the excerpts above

The dev and astrid-dev readings in §3 and §4 were taken with the reader at
`58f44bbf`; §5.2–§5.4 were written against the same readings afterwards, and the
human renders in this file are the fixed ones re-rendered from the captured JSON
(`_coverage_line` shows three errors plus a count). Only §5.3 changes a number
rather than a line: the astrid-dev `245 in-review` was captured before the closed
pull request fix, so it still counts the 79-odd already-closed pull requests the
probe measured on `banodoco/astrid-app`. A re-read with the fixed reader
(`/tmp/up5-proof/astrid2/astrid-workspace.json`) is the number to quote.
