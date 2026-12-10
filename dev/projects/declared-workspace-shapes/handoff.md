# DS-8 — Integrated installed proof and release handoff

**Worker:** boards-hosts-shapes-DS-8-e1, under boards-hosts-manager
**Date:** 10 December 2026
**Task base:** `a6cd49048856c8fd5917913dd28f86cfe9c649a5` (branch `task/declared-workspace-shapes/DS-8`)
**Dispatch GO:** [boards-hosts-manager GO](https://github.com/banodoco/otto/issues/130#issuecomment-7598362867)
**RESERVE:** [boards-hosts-shapes-DS-8-e1 RESERVE](https://github.com/banodoco/otto/issues/130#issuecomment-7598602891)
**Deliverable:** [tests/test_ds8_installed_proof.py](../../../tests/test_ds8_installed_proof.py) and this handoff only. No earlier-card product code, shape reader, check, projection or consumer repository was touched; no task row, tick or prior evidence was edited. All populated, upgrade and switch-back work runs in disposable copies created by the test.

This handoff fixes the exact identities, commands and expected evidence for the dispatcher's official exact-head proof. It does **not** claim that proof: final command exits and counts on the committed DS-8 head belong to the dispatcher's run in its own checkout (see "Dispatcher proof" below). The author's focused foreground run is recorded at the end, at the pre-commit base tree.

## Exact old and candidate identities

| Side | Exact identity | How the test obtains it |
| --- | --- | --- |
| Old source | Otto v0.3.0 at `2c444949cf8a691431345c2199ca7df08ca8b65c` | `git archive` of that commit inside the checkout (override: `DS8_OLD_HEAD`) |
| Old wheel | `banodoco_otto-0.3.0`, hash-pinned requirement printed by the test | Built offline (`pip wheel --no-deps`) from the archived tree; installed with `--require-hashes` |
| Candidate source | The committed DS-8 task head (base `a6cd49048856c8fd5917913dd28f86cfe9c649a5` plus this card's commits) | Copy of this checkout's `otto/ templates/ guidance/ docs/` package inputs (starter-upgrade pattern) |
| Candidate wheel | `banodoco_otto-0.4.0` (`otto.__version__` at the candidate head), hash-pinned | Built the same way; installed with `--require-hashes` |
| Witness | Synthetic Marketing-shaped workspace authored in the test (pieces, series, channels, campaign, shipments, project pack; ordinary and made-with-astrid Posts layouts; issue critiques; frozen ledger; milestones) | Disposable copies only; no consumer repository is read or written |

Old-pin rationale: v0.3.0 (`2c444949`) is the exact pin declared by the selected Marketing witness (`ff9a8107951c5619404c9fd6dac80c02191f2b08`, the DS-1 selected current witness) in its `otto.toml` (`commit`/`tag`). It is therefore the consumer's real old pin, not a synthetic predecessor. The same commit is the recorded DS-1 planning pin for Marketing. No other old head is substituted; if the dispatcher selects a different exact old head, run with `DS8_OLD_HEAD=<commit>` and record the new identity here before qualifying.

Both installs happen in one isolated venv created by the test, sequentially (old baseline, then candidate upgrade, then old switch-back), mirroring `tests/test_starter_upgrade.py`. The test prints for each side: source head, version, input-tree SHA-256, wheel name/SHA-256 and the exact hash-pinned requirement. Wheel digests identify the actual builds; they need not match across toolchains.

## Commands (dispatcher runs these on the exact committed head)

Foreground, from the DS-8 checkout root:

```sh
python3 -m unittest tests.test_ds8_installed_proof -v
python3 -m py_compile tests/test_ds8_installed_proof.py
git diff --check
```

Expected evidence locations, all inside the test's temporary scratch (printed prefix `otto-ds8-proof-`): `wheelhouse/` (both wheels), `otto-pin.txt` (the currently installed exact pin), `witness-*/` disposable workspaces, `old-source/` and `candidate-source/` trees. The authoritative record is the unittest output (identities, installed pins, per-test verdicts) plus this handoff's case table; the dispatcher records the final exits/counts here at proof time:

| Command | Expected | Dispatcher exit/count (fill at proof) |
| --- | --- | --- |
| `python3 -m unittest tests.test_ds8_installed_proof -v` | 5 tests, OK | exit 0; 5 tests, OK, 119.244s on Python 3.14.3 at `c1789a63077b1e9d100d63f847772cb260927cd0` |
| `python3 -m py_compile tests/test_ds8_installed_proof.py` | exit 0 | exit 0 at `c1789a63077b1e9d100d63f847772cb260927cd0` |
| `git diff --check` | exit 0 | exit 0 at `c1789a63077b1e9d100d63f847772cb260927cd0` |

The full-suite CI gate (`.github/workflows/test.yml`: `python3 -m unittest discover -s tests` with `setuptools==84.2.1`) discovers this file like every other `tests/test_*.py`; it runs in about a minute locally and builds four wheels plus three installs in its venv.

## What the five tests prove (complete DS-8 row)

Every case runs through the ordinary installed front doors (`otto check`, `otto views generate`, `otto skills build` via the venv's `otto` binary). The harness never calls a provider export directly. A separate diagnostic probe (public `load_records` under each installed wheel) supplies only the independent records/edges comparison; no front-door claim rests on it.

1. **`test_unplanted_parity_root_and_nested`.** Old wheel prepares the unplanted witness (generate, skills build, check passes at root and from a nested `pieces/` cwd). Candidate wheel prepares its copy: `scripts/workspace.py` is absent and the candidate config never names it (old provider disabled); shared generated bytes are identical (calendar, both channel pages, README `pieces` and default `now` blocks); records and header edges from the diagnostic probe are identical. Nested invocation passes on the candidate too.
2. **`test_six_marketing_assertions`.** All six original Marketing `tests/test_made_with_astrid_posts.py` semantic assertions, re-asserted through the front doors (each side under its own installed pin):
   - separate deliverables remain distinct (three package rows valid; all three labels in calendar and channel views);
   - invalid deliverable refused at its row line, and missing package column (ordinary header under made-with-astrid) refused at the header line;
   - multi-row approval errors: exactly the approved-without-approver and posted-without-link rows refuse, at their row lines;
   - ordinary posts and views unchanged;
   - Creative Journey uses the ordinary layout; the package header there refuses at its header line;
   - existing channel check still applies (existing but unlisted channel refused at its row line).
3. **`test_layout_field_ref_parity_and_tightenings`.** Planted layouts/fields/references on both wheels (see tables below).
4. **`test_candidate_integrated_gate`.** The one installed integrated gate on merged DS-4b + DS-5 + DS-6 + DS-7 prerequisites:
   - DS-4a validated emitted graph (`views/edges.md` via `views generate`): frozen-stamped ledger row emits `issue → shipment / listed-in / frozen` at its source line; the unstamped row and the Pulled owner's row emit nothing and materialize no record; campaign critique rows emit owner→issue edges with qualified/unqualified spellings canonicalized to one identity and another repository's same number kept distinct; valid Posts rows emit located `on-channel` edges.
   - DS-5 opt-in Now (README `now-lifecycle` block lists every lifecycle-active piece) beside the byte-unchanged default Now; DS-5 `list` and grouped `backlinks` views (row backlinks at their row lines).
   - DS-6 real local-hook lookup: the ledger gate is `local:ledger_frozen` resolved through the candidate's adapter module; removing that export fails the installed check closed (`does not name a callable export`); no fixture stub is involved.
   - DS-4b grandfathering: a legacy piece at its inventoried exact bytes passes the candidate check; any byte edit refuses at the row line.
   - Closed inventory: an unknown issue refuses at its row line under a supplied inventory; open mode (the base witness) makes no existence claim.
   - DS-7 milestone view renders ready/waiting/done and overdue state on the frozen explicit `as_of`.
5. **`test_populated_upgrade_and_switchback`.** In one populated disposable copy: old-pin baseline (shared snapshot + probe) → candidate pin installed, declarations adopted, old provider file deleted and unreferenced → shared view bytes, records and header edges still equal the baseline → planted stale calendar makes the candidate check fail (`generated-views`) → `views generate` → check passes → second generation is a byte no-op → an undeclared copy under the candidate wheel is unchanged by default (existing workspaces see no change until they declare) → actual switch-back in the same copy (old pin reinstalled, old `otto.toml` and `scripts/workspace.py` restored byte-for-byte, candidate-only files removed, `.generated` rebuilt under the old pin) → check passes and the shared snapshot and probe equal the independently captured baseline. Migration differences the switch-back cannot erase are named below and are confined to candidate-added files/blocks, which the switch-back removes.

## Parity cases (old and candidate agree: same outcome, same primary refusal location)

| Case | Old | Candidate |
| --- | --- | --- |
| Unplanted witness (root + nested) | check passes | check passes; shared bytes/records/header edges identical |
| Unknown deliverable | refuses at row `pieces/sample/README.md:11` | same line |
| Missing package column (ordinary header, made-with-astrid, zero rows) | refuses at header `:9` | same line (unexpected header) |
| Multi-row approval/link errors | refuses at rows `:11`, `:13` (exactly 2) | same lines via named `exact_approval` policy |
| Creative Journey + package header | refuses at header `pieces/creative/README.md:9` | same line |
| Unlisted existing channel (pom-instagram) | refuses at row `:11` | same line (named local policy) |
| Wrong-header table in exclusive Posts section | refuses at `:13` | same line |
| Duplicate exact Posts header (`match = one`) | refuses at `:13` | same primary line; candidate also names both header locations (`:9`, `:13`) |
| Blank required Channel | refuses at row `:11` | same line |
| Em-dash required Channel | refuses at row `:11` | same line |
| Unknown channel reference | refuses at row `:11` | same line |
| Unknown lifecycle state word | refuses at row `:11` | same line |
| Malformed Planned value | refuses at row `:11` | same line |
| Duplicate declared Series line | refuses at `:5` | same line, naming the first occurrence |

## Deliberate tightenings (old-accept/new-refuse, or relocated refusal — never relabelled as parity)

| # | Case | Old behaviour | Candidate behaviour |
| --- | --- | --- | --- |
| T1 | Impossible date `2026-02-31` in Planned | Content accepted (regex-shaped date; check passes after regeneration) | Refuses at the row line (`pieces/ordinary/README.md:11`, impossible date) |
| T2 | Required Series line removed | Refuses downstream at the Posts header (`pieces/sample/README.md:8`) | Refuses at the owner line (`pieces/sample/README.md:1`, missing required declared field) |
| T3 | Over-indented declared Series line | Indented line ignored; refuses downstream at the Posts header (`:9`) | Refuses at the authored line (`:4`, over-indented declared field) |
| T4 | Misspelt declared Series line | Refuses downstream at the Posts header (`:9`) | Refuses at the authored line (`:4`, misspelt declared field) |

Candidate-only additions (not refusals, listed so they are never mistaken for parity): validated row edges (Posts `on-channel`, critiques `raises`, frozen ledger `listed-in`) in `views/edges.md`; external issue endpoints with closed-inventory refusal; DS-5 list/backlinks views and the opt-in `now-lifecycle` block; DS-7 milestone view; DS-4b grandfather exemption for exact-byte inventoried content. The witness ledger kind is named `shipment` (not `release`) so the fixture does not trip the unrelated delivery-guard selection; DS-12 still owns Otto dev and the starter declaring their shapes, and no dev-workspace default change is claimed here beyond the undeclared-witness case above.

## Switch-back record

Rehearsed in `test_populated_upgrade_and_switchback` on the exact test-built pins (the released pin rehearsal remains DS-9/DS-10 at adoption). After restoring the old pin, old config bytes and old adapter in the switched copy and removing candidate-only files (`local_policy.py`, `grandfathering.json`, `views/edges.md`, `views/milestones.md`, `pieces-list.md`, `backlinks-pom-x.md`, the `now-lifecycle` README block and the candidate `.generated` skill set), the old front doors pass and the shared snapshot (all files except `.generated/skills`, which embed each version's own guidance) plus the diagnostic records/header-edges probe are byte-identical to the baseline captured before the upgrade. No migration-specific difference survives the rehearsed switch-back in this witness (no post-ID backfill or data migration exists here); real-consumer differences remain DS-9/DS-10 receipt obligations.

## Author's focused run (pre-commit base tree, not the official proof)

Run foreground in this worktree before committing (`python3 -m unittest tests.test_ds8_installed_proof -v`, candidate source at base `a6cd49048856c8fd5917913dd28f86cfe9c649a5` plus this test file):

- 5 tests ran in 62.970s — **OK** (exit 0).
- Old wheel `banodoco_otto-0.3.0` SHA-256 `61c2f1d11a3496dbb05bb2d1f3c57262df30e3b0decd35e96874aadf9bac038c`; candidate wheel `banodoco_otto-0.4.0` SHA-256 `9ed956be8a093994df0350180798cb8f175ae75ea5ec22ab2ae10fb769a1b341` (build-local digests; the dispatcher rebuilds and records its own).
- `python3 -m py_compile tests/test_ds8_installed_proof.py` — exit 0. `git diff --check` — exit 0.

Remaining dispatcher proof: rerun the three commands above on the exact committed DS-8 head and fill the exit/count table; then R reviews that exact candidate. DS-8 claims nothing about live consumers, package publication or adoption.
