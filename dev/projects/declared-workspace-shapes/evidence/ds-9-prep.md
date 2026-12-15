# DS-9 preparation rehearsal evidence (13 December 2026)

Dispatcher rehearsal, disposable copies only. No live Marketing write, no pin change in the real repository.

## Identities

- Witness: banodoco/astrid-marketing `ff9a8107951c5619404c9fd6dac80c02191f2b08`, old pin `2c444949cf8a691431345c2199ca7df08ca8b65c` (otto 0.3.0).
- Old wheel (built offline from archive): `banodoco_otto-0.3.0-py3-none-any.whl` SHA-256 `a6d1384ff98b81a28fea3ee254da611fd8c64cedac63b3f0bd97405a92bcb244`.
- Candidate: Otto main `959e16b37017b73bcdff4e5152e1b3153fe517db`; wheel `banodoco_otto-0.5.0-py3-none-any.whl` SHA-256 `98076cee9fbfdf170815e335a98acac151f2ad41dd5d5e3bd9f8b3629950f980`.
- Script: `evidence/ds-9-rehearsal.py` (this directory; R1.1 proof script extended with stale/revert steps, candidate version 0.5.0).

## Commands run (under proof flock)

- `python3 scripts/proof_lock.py ~/Documents/Otto-Development/proof.flock --wait-min 120 --min-free-gib 15 -- python3 dev/projects/declared-workspace-shapes/evidence/r1-1-proof.py` via installed controller path, builder venv Python 3.11.18/setuptools 84.2.1: exit 0.
  Old side: skills build / views generate / check all exit 0; 17-item manifest recorded.
  Candidate side: disposable copy with production declarations (declared posts tables, named local policy incl. exact approval, custom views from canonical batch), old provider file deleted and unreferenced; skills build / views generate / check all exit 0; **17/17 manifest items byte-identical** to old side (full digest table in r1-1.md run of the same script at project head; this rehearsal reproduced it at main candidate).
- Planted stale output: one generated calendar cell altered inside the generated block in the candidate copy; candidate `otto check` exited 1 (refusal recorded), then revert restored the pristine provider/config, deleted the adapter, regenerated with the old wheel: skills build/check/views generate all exit 0 and manifest matched the old baseline **17/17**.

## Limits / next step

Rehearsal only. The DS-9 adoption PR reruns this against the exact released v0.5.0 before opening; landing stays with the Marketing owner. Todo: PR #348 slice held on pinned leg until 0.5.0 publication/pin.

## Six original Marketing tests (added 13 December 2026, orchestrator ASK)

`tests/test_made_with_astrid_posts.py` (6 tests) run on both disposable copies, old venv / candidate venv respectively, command `python -m unittest tests.test_made_with_astrid_posts -v` from copy root: OLD side exit 0, Ran 6 tests OK. CANDIDATE side (old provider disabled): exit 1, Ran 1 test FAILED (errors=1) — loader ModuleNotFoundError (`scripts.workspace` deleted in candidate copy by design). The six tests import and call the old provider internals, so as written they cannot run against the candidate; DS-9 adoption must repoint/rewrite them to the candidate adapter/front doors. Front-door equivalents proved in the rehearsal above: candidate check/generate clean + 17/17 parity + stale refusal + revert 17/17.


## Six Marketing tests repointed (Lead option 2, #176/7699081634)

Per-test investigation: the suite is `tests/test_made_with_astrid_posts.py` (6 tests, the repo's only test file at witness). Old pin: `python -m unittest tests.test_made_with_astrid_posts -v` = 6 OK (0.008s). Candidate as written: loader error `ModuleNotFoundError: No module named 'scripts.workspace'` (tests import old-provider internals).

Repoint rehearsal (disposable candidate copy, old provider deleted, candidate adapter + front doors): each original test re-asserted through `otto check` / `views generate` after planted source edits (incl. skills build + views generate baseline in setUpClass; check() runs generate then check). Result: `Ran 6 tests in 6.674s OK` on candidate. Front-door assertion adaptations (semantic equivalents, not weakenings): invalid-deliverable diagnostic is the declared-tables enum message (`value 'unknown' is not one of ...`) vs provider wording; deliverable labels are the display values `Creative work` / `Making-of` / `Creative work + making-of`; approval/link test asserts both policy messages present at the check surface (provider counted exact error list). Driver: `evidence/ds-9-six-tests.py` (reuses r1-1-proof helpers/wheels; old side runs original tests, candidate side runs repointed tests).

## Exact v0.5.0 adoption rehearsal (orchestrator GO #130/7737768330)

Exact release base `31249c4d46c88c55825c4fba2be005d4b02bbcd2` (annotated tag `v0.5.0` peeled to this commit, verified via the GitHub API). Witness `ff9a8107951c5619404c9fd6dac80c02191f2b08` cloned fresh under `/tmp` for every copy; no live Marketing write.

- Command: `R11_CANDIDATE_HEAD=31249c4d46c88c55825c4fba2be005d4b02bbcd2 R11_SCRATCH=/tmp/ds9-v050-scratch python3.11 dev/projects/declared-workspace-shapes/evidence/ds-9-rehearsal.py` — exit 0. Script change for the release: the candidate `otto.toml` tag replacement now writes `v0.5.0` (was `v0.4.0`).
- Wheels built offline (`pip wheel --no-index --no-build-isolation`, builder Python 3.11 / setuptools 84.2.1): candidate `banodoco_otto-0.5.0-py3-none-any.whl` SHA-256 `9fe7ab55091ebd5fc30fc7f9185fd74aef2326834e9231cf74eec6e02266e3d4` (matches the Lead-named `9fe7ab55…`). Old `banodoco_otto-0.3.0-py3-none-any.whl` rebuilt here as SHA-256 `61c2f1d11a3496dbb05bb2d1f3c57262df30e3b0decd35e96874aadf9bac038c`, which differs from the prep-recorded `a6d1384f…`; the old side's commands and manifest below are from this rebuilt wheel, so do not cite `a6d1384f…` for this run.
- Parity: old side `skills build` / `views generate` / `check` all exit 0; candidate side (production declarations, `scripts/workspace.py` deleted) `skills build` / `views generate` / `check` all exit 0; **17/17 manifest items byte-identical**.
- Planted stale output: one generated calendar cell altered inside the generated block (`views/calendar.md`); candidate `otto check` **exit 1** (`generated-views: view calendar: the generated part of views/calendar.md does not match its sources…`).
- Switch-back: pristine provider and `otto.toml` restored, candidate adapter deleted, regenerated with the old wheel: `skills build` / `views generate` / `check` all exit 0 and manifest matched the old baseline **17/17 byte-identical**.
- Six tests: `python3.11 dev/projects/declared-workspace-shapes/evidence/ds-9-six-tests.py` — exit 0. Driver updated to this checkout's rehearsal helpers, the exact release head above, and a fresh `/tmp` witness clone (no assertion deleted or weakened; repointed text unchanged). OLD side (original `tests/test_made_with_astrid_posts.py` on old pin): `Ran 6 tests in 0.024s OK`, exit 0. CANDIDATE side (repointed front-door tests, old provider deleted): `Ran 6 tests in 23.300s OK`, exit 0.

## Marketing adoption PR

Disposable copy `/tmp/ds9-adoption` on branch `adoption/v0.5.0` from witness `ff9a810…`, one commit `908f579920be7ebb7713527dcb038bd50b2e0c15`: pin bump to commit `31249c4…` / tag `v0.5.0`, candidate adapter `scripts/candidate_adapter.py` plus declarations as rehearsed, old provider `scripts/workspace.py` removed, `tests/test_made_with_astrid_posts.py` replaced by the repointed front-door tests. The committed test file only adds root/binary defaults (repo root from `__file__`, `otto` from PATH; `CAND_ROOT`/`OTTO_BIN` overrides kept) so Marketing CI's `python -m unittest discover -s tests -p test_made_with_astrid_posts.py` runs it with no extra env; assertions unchanged. One stale `otto.toml` comment line naming the old provider was reworded in the adoption copy only.

Verified in that copy with the candidate venv (wheel SHA-256 `9fe7ab55…`, `otto 0.5.0`): `skills build` exit 0, `views generate` exit 0, `check` exit 0, and CI-style `python -m unittest discover -s tests -p test_made_with_astrid_posts.py` exit 0 (`Ran 6 tests in 9.512s OK`, no `CAND_ROOT`/`OTTO_BIN` set). Test-planted generated files were restored before committing, so the commit carries only the four adoption files.

Branch pushed and PR opened against `banodoco/astrid-marketing` `main`: https://github.com/banodoco/astrid-marketing/pull/28 — **not merged**; landing stays with the Marketing owner. No patch fallback was needed.
