# P3-R1.8 — the framework-side adoption bundle and the `time_snapshot` cold start

Card: [`tasks.md`](../tasks.md) → `R1.8` ("Complete the framework-side adoption
bundle: per-consumer exact baseline/candidate/rewire/parity receipts", blocks
"R receipt").

Ruling: `otto-lead-decision-175-p3r1-1-pin-bump-bootstrap-20261230T1008Z`
([`banodoco/otto#175`, comment 8217505907](https://github.com/banodoco/otto/issues/175#issuecomment-8217505907)),
read with rollout notice [`#174`/8217135707](https://github.com/banodoco/otto/issues/174#issuecomment-8217135707).

Two deliverables, one commit:

1. the framework-side cold start that `R1.1`'s composition-root re-cut
   (`26db0ed5`, PR #1274) exposed inside `banodoco/otto` itself, and
2. the exact per-consumer baseline/candidate/rewire receipts for the two held
   Option-C consumers.

No consumer repository is edited: every consumer fact below is read through
`gh api` / `gh pr view` against the live repo.

## 1. The framework-side cold start

### Symptom

`otto/__init__.py` is `__version__`-only (R1.1 removed its lazy wiring root):
nothing composes the engine seams on import. `load_workspace` reads those seams
through `otto/core/engine_seams.py`, whose accessor raises

```
RuntimeError: engine seam 'compose_selections' is not registered; call otto.bootstrap.composition.compose() first
```

`otto.bootstrap` is the one cold-start entry — its `__init__` runs `compose()`.
A library caller that never runs the CLI must enter it first.

### Where it bit inside the wheel

* **`otto/packs/delivery/time_snapshot.py`** — the module door at `:188`
  (`main()` → `load_workspace(args.root)`) was reached by
  `python -m otto.packs.delivery.time_snapshot …` in a bare interpreter, so the
  door crashed cold. The Lead's ruling
  `otto-lead-decision-175-1280-p3r1-8-bootstrap-door-20261230T1112Z`
  ([`banodoco/otto#175`, comment 8218982310](https://github.com/banodoco/otto/issues/175#issuecomment-8218982310))
  names this file and rules that the fix is to **relocate the runnable door into
  `otto/bootstrap/`**, leaving the pack module a pure library. **Fixed here.**
* **`scripts/bump_workspace_pin.py`** — the `_EFFECTIVE_CODE` `-I -c` child
  probe (`:431-460`) imports `otto.config.load_workspace` without entering the
  root. Already fixed on `main` by
  [`#1279`](https://github.com/banodoco/otto/pull/1279) `13f3249d` before this
  card; **not touched here**. The other probe, `target_organisation`
  (`:310-326`), needs no entry: its exact code run cold in a fresh interpreter
  returns `["1", "fcb823ed1f4fb22415ab34dabdd6c9c5b4d0b0eb5b897d9d43f7d8e327d9a66d"]`
  with no composition — `templates.workspace_packs` / `organisation_selection`
  read the installed catalogue and never touch the seams. So the ruling's
  "update both probes" reduces, on this base, to the one probe already fixed.

### Fix (`otto/bootstrap/time_snapshot.py`, new)

The runnable door moves out of the pack into the composition root's own package.
There its entry into `otto.bootstrap` is **same-stratum** — a legal
`bootstrap -> packs` delegation — not the upward pack → bootstrap edge the pack
would have needed:

```python
"""The runnable ``time_snapshot`` door (otto.time.v1). …"""
from __future__ import annotations

import otto.bootstrap  # noqa: F401  (compose the engine seams ``load_workspace`` reads)

from otto.packs.delivery.time_snapshot import main

if __name__ == "__main__":
    main()
```

`otto/packs/delivery/time_snapshot.py` is restored to `origin/main` and stays a
**pure pack library** — `main()` still runs `load_workspace(args.root)`, but the
module imports only the seams the root already publishes, never `otto.bootstrap`
itself. Nothing is wired into `otto/__init__.py` or `otto.config` (§2 preserved).

### `tests/test_strata_dag.py` is unchanged

Keeping the door inside the `otto.bootstrap` package is exactly what makes the
pack → bootstrap edge disappear: the door's import of `otto.bootstrap` is now
same-stratum, so no declared-capability edge is needed and `RULES`'s allowed
pack → bootstrap prohibition is never exercised. `DECLARED_CAPABILITY_EDGES`
stays `frozenset()` — identical to `origin/main` — so
`tests/test_strata_dag.py` shows **zero diff** against `origin/main`. No baseline
entry is added, and every assertion runs and passes (`Ran 18 tests … OK`).

### Commands and results

Cold start, refreshed pin (never the working checkout — `dev/otto.toml` is a
CODEOWNERS path and the skew is by design):

```
python3 -c "
import shutil, pathlib
from tests.dev_candidate import prepare_candidate_dev
root = pathlib.Path('/tmp/devcopy')
if root.exists(): shutil.rmtree(root)
shutil.copytree(pathlib.Path('dev'), root, ignore=shutil.ignore_patterns('.generated','__pycache__'))
prepare_candidate_dev(root)"
python3 -m otto.bootstrap.time_snapshot --root /tmp/devcopy \
    --workspace otto-dev --revision HEAD --as-of 2026-12-30
```

→ exit `0`, stdout JSON with `"schema": "otto.time.v1"`.

The same command on the pristine `dev/` exits `2` by design:

```
time_snapshot.py: error: otto.toml:13: organisation 'software' sha256 does not
match the installed catalogue
```

That is the `allow_catalogue_skew` refusal, not the seam bug — the committed
selection belongs to the installed fallback, which is why the test uses
`tests/dev_candidate.py`.

Anti-tautology: the pack module is now a pure library, so running *it* directly
under `-I` in the same stand-in interpreter fails with the exact seam error — the
door, not the pack, is what composes:

```
RuntimeError: engine seam 'compose_selections' is not registered; call
otto.bootstrap.composition.compose() first
```

The door lives inside the `otto.bootstrap` package, so importing it enters the
composition root both through the package `__init__` (`compose()`) and the
explicit `import otto.bootstrap` line. Deleting that line alone no longer fails —
`python -I -m otto.bootstrap.time_snapshot` still imports `otto.bootstrap` — so
the pack probe above is the anti-tautology that stays load-bearing at the new
location.

Test: `tests/test_time_snapshot.py` → `class ColdStart` (`:142`). It stands in
for an installed wheel without building one — a `venv --without-pip` plus a
`.pth` pointing at the checkout — then runs the module door under `-I` in that
interpreter and requires exit `0` and `"schema" == "otto.time.v1"`.

Touched suites:

```
python3 -m unittest tests.test_bump_workspace_pin tests.test_time_snapshot -v
Ran 72 tests in 10.857s
OK

python3 -m unittest tests.test_strata_dag -v
Ran 18 tests in 10.644s
OK
```

## 2. Per-consumer adoption receipts

The framework contract after R1.1: *a library caller that never runs the CLI
must enter `otto.bootstrap` first.* Both held consumers are Option-C pin bumps
whose own code reads a workspace (or builds an engine seam) from a bare
interpreter; the one-line rewire is `import otto.bootstrap  # noqa: F401`.

| consumer | adoption owner | baseline pin (composes) | candidate pin (does not) | rewire site | receipt | parity |
| --- | --- | --- | --- | --- | --- | --- |
| [`banodoco/astrid-dev#6663`](https://github.com/banodoco/astrid-dev/pull/6663) | `astrid-initiative-lead` | `9e33fa331f81a038e1e32fc93e3d47f84718adc8` (main; `otto/__init__.py` still lazily composes) | `34f727df2de3ff40e4f2e3b01b246b22c0f35b9d` (`__init__` is `__version__`-only) | `scripts/workspace.py:24` (**landed**), `scripts/test_checks.py:123` (**open**) | partial | **partial** |
| [`peteromallet/2nd-Renaissance-Man#39`](https://github.com/peteromallet/2nd-Renaissance-Man/pull/39) | `chairman` / `@peteromallet` | — | — | same one-line rewire (`otto-check` `CheckPolicy` seam) | **unreachable** | **deferred** |

### `banodoco/astrid-dev#6663` — partial

`scripts/workspace.py` is already rewired: the guard-comment plus
`import otto.bootstrap  # noqa: F401` sit at `:24`, landed by
[`#6689`](https://github.com/banodoco/astrid-dev/pull/6689) "Enter the Otto
composition root before reading the workspace" (merge
`9bf6b3e1c55b8c1eac1b2d06553f7318bfaf9e93`, `2026-12-30T10:18:38Z`; the only
changed file is `scripts/workspace.py`, `+4-0`), and it is present on `main`,
on `#6663`'s base `990275ac3b`, and on its head `402c568875b1`.

The consumer has a **second** cold reader, and `#6663` is red on it.
`scripts/test_checks.py:123` spawns a `python -c` probe that reads the workspace
with no prior composition:

```python
from otto.checks import Context, workspace_registry
from otto.config import load_workspace
workspace = load_workspace(root, validate_registrations=False)
```

Under the candidate pin that raises the seam error, so
`documentation-tests (6)` fails (run `52733222639`, job `163208105467`,
`2026-12-30T10:50:37Z`):

```
FAIL: test_otto_declared_link_policy_and_clean_checkout (test_checks.RegisteredRuleTests)
  File ".../scripts/test_checks.py", line 144, in test_otto_declared_link_policy_and_clean_checkout
    self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
  ...
  File ".../site-packages/otto/core/engine_seams.py", line 224, in __getattr__
RuntimeError: engine seam 'compose_selections' is not registered; call
otto.bootstrap.composition.compose() first
```

`#6663`'s other red check, `workspace-validation`, is **not** this bug:

```
ERROR generated-views: view plan-catalog: the generated part of plans/index.md
does not match its sources; edit plans/*/plan.md, plans/priority.md instead
```

— a generated-view artifact (`plans/index.md` is in the PR's own file list).

Why `main` is green while the bump is not: the pin is the difference.
`git show 9e33fa33:otto/__init__.py` still carries the lazy `_compose_guidance`
/ `_compose_boards` root, so `main`'s bare reader composes on import;
`git show 34f727df:otto/__init__.py` is `__version__ = "0.8.0"` only. On
`990275ac3b` the documentation-test / workspace-validation checks are 19 success
/ 6 not-run; `#6663`'s head `402c568875b1` is `diverged` from `main`
(ahead 1, behind 2).

**Consumer action (no edit here):** add
`import otto.bootstrap  # noqa: F401` at the top of the `-c` probe in
`scripts/test_checks.py` (the same one-line rewire as `scripts/workspace.py`),
then re-run the docs shards. `workspace-validation` needs the generated-view
refresh, which is a separate, mechanical `plans/` change.

### `peteromallet/2nd-Renaissance-Man#39` — deferred (unreachable)

The repository is not visible to this GitHub App:

```
gh api repos/peteromallet/2nd-Renaissance-Man/pulls/39
  → HTTP 403: Resource not accessible by integration

gh pr view 39 --repo peteromallet/2nd-Renaissance-Man
  → GraphQL: Resource not accessible by integration (repository.pullRequest)
```

The App token has no access to that repo, so no baseline/candidate/check receipt
can be produced from here. Recorded as **`deferred`** with that reason — never
as parity. The Lead's ruling already carries the symptom
(`otto-check` 16 errors → `RuntimeError: engine seam 'CheckPolicy' is not
registered`), and the required rewire is the same one line
(`import otto.bootstrap  # noqa: F401` before the check registry is built);
`chairman` / `@peteromallet` owns applying it.

## 3. Records reconciliations

Two record defects are visible from this card and are corrected here so the `R`
receipt reads the tree, not a stale snapshot.

* **`P3-F1` is `P3-F1a … P3-F1o`, not one card and not seven.** At
  `origin/main@cf51125b`, [`tasks.md`](https://github.com/banodoco/otto/blob/cf51125b/dev/projects/p3-strata-cli-and-pack-composition/tasks.md)
  line 19 named `P3-F1` as still **open** with slices `P3-F1a … P3-F1g` (7).
  [`plan.md`](../plan.md) and [`tasks.md`](../tasks.md) now name
  `P3-F1a … P3-F1o` (15 slices; PRs #1143, #1153, #1162, #1167, #1183, #1184,
  #1186, #1189, #1193, #1233, #1245, #1250, #1251, #1255, #1262) and record
  `R` re-opening the narrower residual.
* **`9cf69c74` is one slice, not the endpoint.** plan.md's "Landed baseline"
  measures on `9cf69c74` (line 46) with `BASELINE_EDGES` 39, `BASELINE_LAZY_EDGES`
  73, `BASELINE_CLI_IMPORTS` 0, `BASELINE_CORE_PATH_SCC_MEMBERS` 44 (line 66).
  `9cf69c74` is the merge of **PR #1186** (`lane/p3-f1g-reader-protocol`) — the
  **F1g** slice, not the F1 endpoint. The endpoint is the full `P3-F1a … P3-F1o`
  set that drove the ratchet to 0 on `origin/main@cf51125b`.
* **The records pass itself:** `8859d272` ("reconcile the pre-R RS3/RT1
  dispositions and the zero-tick baseline", `2026-12-29`) reconciled the pre-R
  state, and `ae18f15a` ("land the R round-1 HOLD verdict and card its eight
  findings", `2026-12-30`) landed this round's `R1.1 … R1.8` table.
* **Do not read the ratchet as zero.** `R1.1`'s collector counts the bare `otto`
  root and one-component targets, so `test_strata_dag` still measures a
  ~20-module SCC (`R` round 1, Finding 1) — `R1.2`'s subject, not this card's.

## Limits

* Consumer facts are read-only, via `gh api` / `gh pr view / gh run view`, at
  the PR heads named above; nothing in either consumer repo is cloned, written
  or opened for change.
* `#6663`'s checks were read at head `402c568875b18c3d6c6aeeb8e7c9204c3135b012`
  (the PR is open and `diverged` from `main`), so its rollup is a snapshot of
  that head, not of `main`.
* The `2nd-Renaissance-Man` receipt is `deferred` on a 403; it is not a
  judgement about that consumer's readiness.
* The runnable door was relocated to `otto/bootstrap/` per the Lead's ruling, so
  no `DECLARED_CAPABILITY_EDGES` entry is needed and `tests/test_strata_dag.py`
  is unchanged from `origin/main`.
