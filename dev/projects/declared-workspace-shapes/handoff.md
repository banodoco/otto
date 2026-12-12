# DS-8 — Integrated installed proof and release handoff

**Worker:** boards-hosts-shapes-DS-8-e3, under the third GO, closing the fresh review of `01c9a6f` (findings F1–F8); earlier corrections by DS-8-e2 recovered above are superseded where they conflict
**Date:** 11 December 2026
**Task base:** `f0ec005bac437d14a67cdeb6c10e4da8c4d8cbc5` (branch `task/declared-workspace-shapes/DS-8`: checkpoint `5c327b0` of the e3 fixture rewrite brought by dispatcher merge onto corrected project head `213a754d4f75abac2b1dad7373cbf3a3bf4f6e36`, which carries the exclusive-header diagnostic fix `c8cf1d6`)
**Dispatch GO:** orchestrator GO #130/7630346141 (third issue)
**Deliverable:** [tests/test_ds8_installed_proof.py](../../../tests/test_ds8_installed_proof.py) and this handoff only. No product code, other test, dev record or consumer repository was touched by this correction. All populated, upgrade and switch-back work runs in disposable copies created by the test.

This handoff records the **author's own run** on the task base above (see "Author run receipts"). It does **not** claim the dispatcher's official exact/merged proof, which remains pending: final exits and counts on the exact committed DS-8 head belong to the dispatcher's rerun in its own checkout.

## Exact old and candidate identities

| Side | Exact identity | How the test obtains it |
| --- | --- | --- |
| Old source | Otto v0.3.0 at `2c444949cf8a691431345c2199ca7df08ca8b65c` | `git archive` of that commit inside the checkout. The identity is asserted: `DS8_OLD_HEAD`, when set, must equal this commit or the fixture fails closed |
| Old wheel | `banodoco_otto-0.3.0`, hash-pinned requirement printed by the test | Built offline from the archived tree (`pip wheel --no-deps --no-index --no-build-isolation` with the fixture venv seeded from the test interpreter's own setuptools/wheel build backend; `PIP_NO_INDEX=1` throughout); installed with `--require-hashes` |
| Candidate source | The committed DS-8 task head (base `f0ec005bac437d14a67cdeb6c10e4da8c4d8cbc5` plus this card's commits) | Copy of this checkout's `otto/ templates/ guidance/ docs/` package inputs (starter-upgrade pattern) |
| Candidate wheel | `banodoco_otto-0.4.0` (`otto.__version__` at the candidate head), hash-pinned | Built the same way; installed with `--require-hashes` |
| Witness | Synthetic Marketing-shaped workspace authored in the test (pieces, series, channels, campaign, shipments, project pack; ordinary and made-with-astrid Posts layouts; issue critiques; frozen ledger; milestones) | Disposable copies only; no consumer repository is read or written |

Old-pin rationale: v0.3.0 (`2c444949`) is the exact pin declared by the selected Marketing witness (`ff9a8107951c5619404c9fd6dac80c02191f2b08`, the DS-1 selected current witness) in its `otto.toml` (`commit`/`tag`). It is therefore the consumer's real old pin, not a synthetic predecessor. The same commit is the recorded DS-1 planning pin for Marketing. No other old head is substituted. The candidate head is likewise asserted when the dispatcher supplies it: `DS8_CANDIDATE_HEAD=<exact reviewed head>` must equal the checkout's git HEAD or the fixture fails closed; the test prints the actual head, both source-tree SHA-256 digests and both wheel SHA-256 digests on every run.

Both installs happen in one isolated venv created by the test, sequentially (old baseline, then candidate upgrade, then old switch-back), mirroring `tests/test_starter_upgrade.py`. The test prints for each side: source head, version, input-tree SHA-256, wheel name/SHA-256 and the exact hash-pinned requirement. Wheel digests identify the actual builds; they need not match across toolchains.

## Commands (dispatcher runs these on the exact committed head)

Foreground, from the DS-8 checkout root, in a venv whose interpreter carries `setuptools==84.2.1` and `wheel` (the fixture builds both wheels offline with `--no-build-isolation --no-index` from that backend):

```sh
DS8_CANDIDATE_HEAD=$(git rev-parse HEAD) <venv-python> -m unittest tests.test_ds8_installed_proof -v
TMPDIR=/private/tmp DS8_CANDIDATE_HEAD=$(git rev-parse HEAD) <venv-python> -m unittest tests.test_ds8_installed_proof -v
<venv-python> -m py_compile tests/test_ds8_installed_proof.py
git diff --check
```

Expected evidence locations, all inside the test's temporary scratch (printed prefix `otto-ds8-proof-`): `wheelhouse/` (both wheels), `otto-pin.txt` (the currently installed exact pin), `witness-*/` disposable workspaces, `old-source/` and `candidate-source/` trees. The authoritative record is the unittest output (identities, installed pins, per-test verdicts, and the printed `DS-8 gen ...` generation lines) plus this handoff's case table.

## Author run receipts (author run; dispatcher official proof pending)

Author: boards-hosts-shapes-DS-8-e3. Interpreter: `/tmp/ds8-venv/bin/python`, Python 3.11.18 with setuptools 84.2.1 and wheel. Candidate head asserted on both runs: `f0ec005bac437d14a67cdeb6c10e4da8c4d8cbc5` (the pre-commit task base; the committing head itself is for the dispatcher rerun). Wheel digests were identical on both venues:

- Old wheel `banodoco_otto-0.3.0-py3-none-any.whl` SHA-256 `61c2f1d11a3496dbb05bb2d1f3c57262df30e3b0decd35e96874aadf9bac038c`; old source tree SHA-256 `a0c9aacb048bd67d09660f1e529ed87d115a077756a6e7702bfe757304919d4b`.
- Candidate wheel `banodoco_otto-0.4.0-py3-none-any.whl` SHA-256 `0db82b821b0c2e5b55d5fda72e06badc492483f35ff320e472678e288dae6137`; candidate source tree SHA-256 `675c0cce548f15cbb54b1594406be8ec83b804d16ae84f2dcfede161b356a73f`.

| Command | Expected | Author exit/count |
| --- | --- | --- |
| `DS8_CANDIDATE_HEAD=f0ec005… /tmp/ds8-venv/bin/python -m unittest tests.test_ds8_installed_proof -v` (ordinary TMPDIR) | 5 tests, OK | exit 0; 5 tests, OK, 118.333s |
| `TMPDIR=/private/tmp DS8_CANDIDATE_HEAD=f0ec005… /tmp/ds8-venv/bin/python -m unittest tests.test_ds8_installed_proof -v` | 5 tests, OK | exit 0; 5 tests, OK, 91.503s |
| `/tmp/ds8-venv/bin/python -m py_compile tests/test_ds8_installed_proof.py` | exit 0 | exit 0 |
| `git diff --check` | exit 0 | exit 0 |

Follow-up correction (review HOLD cards 1–3, heads `60f43ec`/`b3cbddb`): the fixture now has a sixth test, `test_dev_copy_excludes_generated_skills_symlinks`, and the dev-witness copy uses `copy_source_tree`, which excludes `dev/.generated` and never follows symlinks. Note on dispatcher proof conditions: the dispatcher merged ordinary-proof pass (406s) ran on a clean checkout with the generated directory moved out by the Lead — a clean-input condition, not skills-built coverage. The author's skills-built run for this correction (worktree `dev/.generated` present with `repo` symlinks back to the source root, built via `otto --root dev skills build`) completed bounded and green: exit 0, 6 tests OK, 240.470s. The ordinary clean-tree rerun (generated directory removed) also passed: exit 0, 6 tests OK, 275.215s. The earlier author receipts above (5 tests at `f0ec005`) stand as recorded for that base.

The superseded `c1789a6` dispatcher receipt rows are removed; they described the pre-F1 fixture and are not evidence for this correction. Dispatcher official exact/merged proof is still pending and replaces these author receipts at proof time.

The full-suite CI gate (`.github/workflows/test.yml`: `python3 -m unittest discover -s tests` with `setuptools==84.2.1`) discovers this file like every other `tests/test_*.py`; the author runs above took about 92–118s each and build two wheels plus repeated hash-pinned installs in the fixture venv. The proof interpreter must provide the declared build backend (`setuptools>=61`, plus `wheel` for older setuptools); the fixture fails closed with that instruction rather than resolving a backend from an index.

## What the five tests prove (complete DS-8 row)

Every case runs through the ordinary installed front doors (`otto check`, `otto views generate`, `otto skills build` via the venv's `otto` binary). The harness never calls a provider export directly. A separate diagnostic probe (public `load_records` under each installed wheel) supplies only the independent records/edges comparison; no front-door claim rests on it.

1. **`test_unplanted_parity_root_and_nested`.** Old wheel prepares the unplanted witness (generate, skills build, check passes at root and from nested `pieces/` and `pieces/sample/` cwds, for both check and generation). Candidate wheel prepares its copy: `scripts/workspace.py` is absent, the candidate config never names it, and the candidate config's `[otto] commit`/`tag` name the exact candidate head/version (never the stale old 0.3.0 pin). Shared generated bytes are identical (calendar, both channel pages, all three series pages, both campaign pages, README `pieces` and default `now` blocks); records and historical header edges from the diagnostic probe are identical, with the new declared-membership edges (candidate only) distinguished from header parity.
2. **`test_six_marketing_assertions`.** All six original Marketing `tests/test_made_with_astrid_posts.py` semantic assertions reproduced in substance on EACH side through the front doors (old side under the complete actual Marketing provider — Posts, `marketing-fields` and `marketing-project-folders` checks verbatim from `scripts/workspace.py` at the recorded Marketing witness head — candidate side under declared tables plus named policy):
   - separate deliverables distinct: all three labels in calendar AND channel; exact per-deliverable calendar rows (creative-work approved/POM, making-of draft/—, combined draft/—) and exact channel planned/status summaries;
   - invalid deliverable refused at its row line with deliverable substance; missing package column (ordinary header under made-with-astrid) refused at the header line with a diagnostic naming the expected `Deliverable` column (candidate: production `declared-tables` exclusive-layout diagnostic; asserted explicitly);
   - multi-row approval errors with the original rows: exactly one missing-approver diagnostic (making-of row) and one missing-public-link diagnostic (combined posted row), at their row lines; on the candidate ALL Posts-related findings across declared validation (`declared-tables`: none) plus the named policy (`ds8-exact-approval`: exactly those two) are accounted for, and no others;
   - ordinary posts and views unchanged: exact ordinary calendar row AND exact ordinary channel row, independently on both sides;
   - Creative Journey uses the ordinary layout (accepted); the package header there refuses at its header line;
   - existing channel check still applies (existing but unlisted channel refused at its row line, "is not listed").
3. **`test_layout_field_ref_parity_and_tightenings`.** Planted layouts/fields/references on both wheels with failing exit status plus primary located diagnostic substance on each side (see tables below), blank/em-dash Channel in BOTH ordinary and package layouts, complete-provider field cases (missing series Format, bad channel Owner), concrete campaign-range and orphan-row tightenings, and the impossible-date tightening. For EVERY planted case on BOTH pins, check and `views generate` results are recorded and asserted separately (exit plus located substance) at root AND from nested `pieces/`; the old-side post-generation check re-asserts the original primary refusal. Actual generation exits (printed `DS-8 gen …` lines, 38 rounds): old side refuses generation only for wrong-header-table, duplicate-series, missing/indented/misspelt series (exits [1, 1]) and generates otherwise; candidate side writes accepted-row projections then exits 1 reporting declared findings on every planted case ([1, 1] throughout). Candidate no-projection cases assert the offending row reaches NO projection — calendar AND channel AND backlinks all omit it while valid siblings remain; for the orphan-row structural refusal the whole located table is excluded, other pieces' siblings remain.
4. **`test_candidate_integrated_gate`.** The one installed integrated gate on merged DS-4b + DS-5 + DS-6 + DS-7 prerequisites:
   - DS-4a validated emission through the real registry graph (F2/F3): a diagnostic probe loads the principal witness as-is (genuinely opted in via its `[adapters] tables` declaration) and builds the ordinary `workspace_registry` with NO externally injected `declared_tables`; it runs `relationship-validity` and `declared-tables`, captures their findings, and captures the batch/index `graph()` serves. Successful index construction, empty relationship findings, and empty declared findings are required on the principal witness (repeated memberships included); a failed index is reported as such, never masked as empty. Frozen-stamped ledger row emits `issue → shipment / listed-in / frozen` at batch and index; campaign rows emit canonicalized `raises` edges (two located edges to the one `owner/repo#42`, `other/repo#42` distinct) at both layers; valid Posts rows emit located `on-channel` edges at both layers. State-gated negatives are asserted at the correct SOURCE endpoint: `issue:owner/repo#8` (unstamped) and `issue:owner/repo#9` (Pulled owner) appear as source in no edge, in no external membership identity, and as no record. External identity is recorded once in `external_refs`/index records with no issue record materialized. An undeclared control copy (declaration lines removed) builds no declared-tables check and emits no row edges while the historical header edge remains. After an invalid blank-Channel plant, index construction still succeeds, relationship findings stay empty, valid sibling edges are retained, generation writes projections then exits nonzero, and the row reaches no calendar/channel/backlinks projection. No narrower alternate graph witness is used.
   - DS-5 opt-in Now over every lifecycle-declaring kind (piece, project, campaign, shipment) with active records included and inactive records (draft piece, planned project, draft campaign, Pulled shipment) excluded, beside the byte-unchanged default Now; exact full-text `list` projection; grouped `backlinks` keeping all three Sample rows as separate located entries under one owner heading (on the opted-in batch each row line appears twice: its emitted-edge entry and its row-reference entry).
   - DS-6 real local-hook lookup: the ledger gate is `local:ledger_frozen` resolved through the candidate's adapter module; both a missing export and a non-callable export fail the installed check closed with a located `otto.toml` declaration diagnostic (`does not name a callable export`); no fixture stub is involved.
   - DS-4b grandfathering: a legacy piece at its inventoried exact bytes passes; any byte edit loses the exemption and refuses with the row's own located diagnostic (`column 'Channel' … required and empty` at the row line).
   - Closed inventory: an unknown issue refuses at its row line with inventory substance and emits no edge; open mode (the base witness) makes no existence claim.
   - DS-7 milestone view on the frozen explicit `as_of` (`2020-06-01`, deliberately unlike the December 2026 wall clock): done, ready-not-due and undated waiting (`TBD`, prerequisite unsatisfied) lines, with no due/overdue flags a wall-clock renderer would produce.
5. **`test_populated_upgrade_and_switchback`.** In one populated disposable copy: old-pin baseline (shared snapshot + probe) → old-side stale calendar fails check (`generated-views`) → generate → check passes → second generation byte no-op → candidate pin installed, declarations adopted with the exact candidate commit/tag (never the stale 0.3.0 pin asserted-equal in config), old provider file deleted and unreferenced → shared view bytes, records and header edges still equal the baseline → planted stale calendar makes the candidate check fail → generate → check passes → second generation byte no-op → an undeclared copy baselined under the old pin is byte-identical (complete shared snapshot + probe) after candidate generate/skills/check → a disposable whole-tree copy of Otto's actual `dev/` workspace passes candidate check after skills build and generation is a byte no-op over the complete dev tree → actual switch-back in the same copy (old pin reinstalled, old `otto.toml` and `scripts/workspace.py` restored byte-for-byte, candidate-only files removed, `.generated` rebuilt under the old pin) → check passes and the shared snapshot and probe equal the independently captured baseline. Migration differences the switch-back cannot erase are named below and are confined to candidate-added files/blocks, which the switch-back removes.

## Parity cases (old and candidate agree: same outcome, same primary refusal location)

| Case | Old | Candidate |
| --- | --- | --- |
| Unplanted witness (root + nested) | check passes | check passes; shared bytes/records/header edges identical |
| Unknown deliverable | refuses at row `pieces/sample/README.md:11` | same line |
| Missing package column (ordinary header, made-with-astrid, zero rows) | refuses at header `:9` naming `Deliverable` | same line naming the expected `Deliverable` header |
| Multi-row approval/link errors (original rows) | exactly 2: missing approver at `:12`, missing public link at `:13` | same lines/substance via named `exact_approval` policy |
| Creative Journey + package header | refuses at header `pieces/creative/README.md:9` | same line |
| Unlisted existing channel (pom-instagram) | refuses at row `:11` | same line (named local policy) |
| Wrong-header table in exclusive Posts section | refuses at `:13` | same line |
| Duplicate exact Posts header (`match = one`) | refuses at `:13` | same primary line; candidate also names both header locations (`:9`, `:13`) |
| Blank required Channel (ordinary and package layouts) | refuses at row `:11` ("is not listed") | same line ("required and empty"); row reaches no projection after generation |
| Em-dash required Channel (ordinary and package layouts) | refuses at row `:11` ("is not listed") | same line ("required and empty"); row reaches no projection after generation |
| Missing required series Format field | refuses at series owner `:1` (`marketing-fields`) | same line (declared required field) |
| Channel Owner outside Astrid/POM | refuses at Owner line `:4` (`marketing-fields`) | same line (declared `one_of`) |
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
| T5 | Reversed or malformed campaign date range (`Dates` field) | Accepted (opaque text; checks pass) | Refuses at the Dates line (`campaigns/tires.md:4`, ends-before-it-starts / invalid date range) |
| T6 | Orphan table row after the Posts table | Accepted and read as a further post row | Refuses at the stray row line (`pieces/ordinary/README.md:13`, orphan table row); row reaches no projection |

Candidate-only additions (not refusals, listed so they are never mistaken for parity): validated row emission served through `workspace_registry.graph()` (Posts `on-channel`, critiques `raises`, frozen ledger `listed-in` edges on the served batch/index, proved by the gate probe — no standalone edge renderer remains); external issue endpoints with closed-inventory refusal; DS-5 list/backlinks views and the opt-in `now-lifecycle` block; DS-7 milestone view; DS-4b grandfather exemption for exact-byte inventoried content; exclusion of invalid rows from calendar/channel/backlinks projections (accepted located rows only); candidate generation writing projections then exiting nonzero on declared findings (above). The witness ledger kind is named `shipment` (not `release`) so the fixture does not trip the unrelated delivery-guard selection; DS-12 still owns Otto dev and the starter declaring their shapes. The dev-workspace exercise above claims only that the candidate leaves the actual dev workspace byte-unchanged by default (check passes, generation no-op), not that dev has adopted declarations.

## Switch-back record

Rehearsed in `test_populated_upgrade_and_switchback` on the exact test-built pins (the released pin rehearsal remains DS-9/DS-10 at adoption). After restoring the old pin, old config bytes and old adapter in the switched copy and removing candidate-only files (`local_policy.py`, `grandfathering.json`, `views/milestones.md`, `pieces-list.md`, `backlinks-pom-x.md`, the `now-lifecycle` README block and the candidate `.generated` skill set), the old front doors pass and the shared snapshot (all files except `.generated/skills`, which embed each version's own guidance) plus the diagnostic records/header-edges probe are byte-identical to the baseline captured before the upgrade. No migration-specific difference survives the rehearsed switch-back in this witness (no post-ID backfill or data migration exists here); real-consumer differences remain DS-9/DS-10 receipt obligations.

## Author run (summary; receipts above)

The author-run receipts table above is the record for this correction: both venues green (5 tests, OK) on candidate head `f0ec005bac437d14a67cdeb6c10e4da8c4d8cbc5` with the digests printed there. The F6 `Deliverable` assertion passes against the corrected exclusive-layout diagnostic (`c8cf1d6`). Candidate generation expectations in the layout test were filled from the actual printed `DS-8 gen cand …` lines (every planted candidate case [1, 1]; old side as tabled above), not guessed.

Remaining dispatcher proof: rerun the commands above on the exact committed DS-8 head (with `DS8_CANDIDATE_HEAD` set to that head) in the dispatcher's own checkout, replace the author receipts with dispatcher-built digests and exits/counts; then R reviews that exact candidate. DS-8 claims nothing about live consumers, package publication or adoption.
