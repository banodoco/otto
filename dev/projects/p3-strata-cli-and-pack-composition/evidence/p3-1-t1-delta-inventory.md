# P3-1 — `T1-SW` delta inventory

**Card:** P3-1 (read-only inventory; `tests/` and this directory only). **Frozen revision:** `T1-SW` = `536968f12b4447fe1cc35fdff4b437e2838e1e7b` (merge of #793). **Compared against:** `origin/main` = `1f07d409` (19 commits later), and the P1-1 base `a38ae500a9e26aa2857e3b637d9939f02975e5cd` that [`p1-1-baseline.md`](../../p1-read-model-and-document-spine/evidence/p1-1-baseline.md) froze.

**Procedure.** `inputs.md` ("All unverified until P3-1 re-reads them at the pinned SHA"; Surface A precondition) and the release master (re-run the delta inventory against the `T1` revision before `P3-1`) name what to re-read: the import graph and its SCCs, the layout split, the org literals, the duplicates and the Surface A patch targets. Each row was re-measured by one static `ast` scan of `git archive` trees (nothing imported). The P1-1 scripts were rerun first as a calibration: at `a38ae500` they reproduce P1-1's **130** framework files and **160** private reaches over **24** target modules exactly, so the scan is the P1-1 method.

## 1. What changed between `T1-SW` and `main`

`git diff --stat 536968f HEAD -- otto tests deploy`: **8 files, +896/−60**, `deploy/` untouched.

| File | Δ | Effect on the P3-1 inputs |
| --- | --- | --- |
| `otto/cli.py` | +73 | 3 more lazy `from .declarations import …` names at `otto/cli.py:2458` (10 → 13 `cli → declarations` edges; same module pair); `_task_queue_dispatch` moved `:2114` → `:2137`; every `cli.py` private-reach line shifted +22…+61 |
| `otto/declarations.py` | +160 | `from .cli import _workspace_registry` moved `:1227` → `:1369`; `from .config import _read_validator` `:290` → `:432` |
| `otto/hosts/worker_start.py`, `otto/hosts/worker_helpers.py` | +209, +91 | no new module pair |
| `tests/test_grammar.py`, `test_tm2_catalogue.py`, `test_worker_helpers.py`, `test_worker_start.py` | +79, +34, +105, +205 | none of the five Surface A patch targets is touched |

**Net for the DAG test: zero new module pairs and zero new SCC members.** The graph differs only by 3 repeated names on an existing edge (§2).

## 2. Import graph (the `tests/test_strata_dag.py` model)

Counts are modules under `otto/` excluding the bare `otto` root; edges are per imported name, explicit statements only.

| Measure | P1-1 base `a38ae500` | `T1-SW` | `main` |
| --- | --- | --- | --- |
| Modules | 116 | 138 | 138 |
| Import edges (function-body edges) | 1518 (578) | 1695 (608) | 1698 (611) |
| Non-trivial SCCs (sizes) | 49, 7, 5 | 57, 7, 5, 4 | 57, 7, 5, 4 |
| §2 module-level violations (module pairs) | 44 | 54 | 54 |
| §2 function-body-only violations (module pairs) | 80 | 89 | 89 |
| Non-`cli` modules importing `cli` | 6 | 7 | 7 |

- **Largest SCC: 57 nodes** (`T1-SW` = `main`), 36 destined for packs, 11 engine, 6 workspace, 2 cli, 2 adapters. It exists only through function-body imports: module-level edges alone leave three small SCCs — `records`/`tables`/`templates` (3), `runtime` (5) and `session_logs` (4).
- **The two "5-node runtime/host" SCCs** re-measured, counting that importing a submodule runs its parent package's `__init__`: `otto.runtime` + `allocation`, `brief`, `launch`, `supervisor` (5 nodes module-level; 7 with the lazy `otto/adherence.py` and `otto/managed_models.py`), and `otto.hosts` + `base`, `omp_controller`, `omp_relay`, `schedule` (5 nodes, closed by function-body imports). A third SCC, `otto.session_logs` + `archive`, `capture`, `restore` (4), is outside both §2's SCC rule and the P4 text; the test freezes it as `session_logs: no owner yet`. **Open for the Lead:** assign it to P4 or leave it frozen.
- **`cli` importers (7):** `checks`, `contribution_auto_merge`, `contribution_setup`, `declarations`, `delivery`, `templates`, `transitions`. Private-reach sites: `otto/checks.py:2016` (`_parser`, new since P1-1), `otto/declarations.py:1369`, `otto/templates.py:250`, `otto/transitions.py:65` (`_workspace_registry`).
- **Violating pairs by stratum (143 = 54 + 89):** `cli → packs` 40, `packs → packs` (sibling) 20, `engine → packs` 20, `packs → adapters` 16, `workspace → packs` 9, `cli → engine` 7, `cli → adapters` 7, `adapters → packs` 7, `workspace → engine` 5, `engine → cli` 4, `packs → cli` 3, `cli → workspace` 2, `cli → core` 1, `engine → adapters` 1, `adapters → engine` 1.
- **Dynamic import:** one site, `otto/release_train.py:335` (`importlib.import_module(module_name)`, with `module_name` from `PROVIDER_MODULES` at `otto/release_train.py:75`; targets `otto.landing_scope`, `otto.consumer_contract`); it is declared in the test as lazy edges.

## 3. Layout (Dossier C §C5) and the org literals (Dossier D §D2)

| Fact | `a38ae500` | `T1-SW` = `main` |
| --- | --- | --- |
| Flat `otto/*.py` (incl. `__init__.py`) | 74 | 78 |
| Subpackages (`.py` files) | `hosts` 11, `runtime` 11, `calibration` 15, `session_logs` 2, `skills` 4 | `hosts` 18, `runtime` 15, `calibration` 15, `session_logs` 5, `skills` 4, plus `core` 3 and `workspace` 1 (P1-2/P1-4) |
| Framework `.py` (`otto/` + `deploy/`) | 130 | 152 (13 in `deploy/`) |

Only `otto/core/` (3 files) and `otto/workspace/` (1) are §2 directories today; `otto/application.py` and `otto/cli.py` are flat files in their strata. No `engine/`, `adapters/`, `packs/` or `bootstrap.py` exists. The test maps every module as data.

Org literals are unchanged between `T1-SW` and `main`, but the cited lines have moved since the pin `c2667fc1ec7e`:

| Literal | Cited | `main` |
| --- | --- | --- |
| `"orchestrator"` | `otto/runtime/brief.py:133` | `otto/runtime/brief.py:141` |
| `OWNER_LOCATION = "owner-computer"` | `otto/dispatch_holders.py:16` | `otto/dispatch_holders.py:16` (exact) |
| `BRIEF_ROLES` | `otto/runtime/context.py:67` | `otto/runtime/context.py:69` (now 6 entries; was 5 at the pin) |

Duplicates: `otto/lanes.py` and `otto/runtime/lanes.py` both exist. There is **one** `otto/transitions.py` and no singular `transition` module, so the "`transition` vs `transitions`" half of P3-3's consolidation names a pair this tree does not contain at `T1-SW`/`main`.

## 4. Private-reach ledger (P1-1 §3), re-run

| Measure | `a38ae500` (P1-1) | `T1-SW` | `main` |
| --- | --- | --- | --- |
| Reaches / target modules | 160 / 24 | **140 / 25** | 140 / 25 |

`a38ae500` → `T1-SW`: **22 removed** (`otto/views.py` 7, `otto/checks.py` 4, `otto/delivery_guards.py` 2, and one each in `chunks`, `contribution_intake`, `declarations`, `delivery`, `delivery_navigation`, `landing_scope`, `policies`, `tables`, `templates`) and **2 added** (`otto/checks.py:2016` `.cli` `_parser`; `otto/hosts/worker_retirement.py:51` `.worker_checkpoint` `_atomic_write`). `T1-SW` → `main`: the same 140 rows, 8 rows shifted by line only (`otto/cli.py` 1547 → 1569, 2293 → 2316, 2294 → 2317, 3187 → 3248, 3506 → 3567; `otto/declarations.py` 290 → 432, 1227 → 1369). P1-1's rows for these files must be re-read at `main`, not copied.

## 5. Surface A patch targets (`inputs.md` Holistic Surfaces Appendix)

Definition sites are identical at `T1-SW` and `main` except `_task_queue_dispatch`:

| Target | `def` at `main` | Patch-line refs / files (`patch` on the line) | `inputs.md` says |
| --- | --- | --- | --- |
| `otto/cli.py::_parser` | `otto/cli.py:22` | 7 / 4 | 9 / 8 |
| `otto/boards.py::board_credential_scope` | `otto/boards.py:678` | 8 / 2 | 8 / 2 ✓ |
| `otto/boards.py::_gh_transport` | `otto/boards.py:585` | 8 / 2 | 8 / 2 ✓ |
| `otto/cli.py::_task_queue_dispatch` | `otto/cli.py:2137` (`:2114` at `T1-SW`) | 12 / 4 | 5 / 4 |
| `otto/templates.py::ORGANISATION_CATALOGUE` | `otto/templates.py:1459` | 4 / 3 | 4 / 3 ✓ |

Two rows differ from `inputs.md` under this simple counting rule (`_parser` is also called directly, e.g. `tests/test_wake.py:1095`). **Gap:** `surface_a_ports.csv` is named by `inputs.md` but is not in this repository, so the 54 proposed ports and 33 skips cannot be re-checked row by row; the counts above are the only re-measurable part. No test was edited, so the P3-1 precondition ("consult the rows before editing tests for a moved module") has nothing to consult.

## 6. Verdict

The `T1-SW` → `main` delta does not move any P3-1 premise: no module pair, SCC member or violation was added. The frozen baseline in `tests/test_strata_dag.py` is therefore the `T1-SW` graph, measured at `main`. Located items for the Lead: the `session_logs` SCC (§2), the two Surface A rows and missing CSV (§5), the absent singular `transition` module (§3).

## 7. Baseline refresh at the merge base

The PR merges `origin/main` at `18f71ae0` and snapshots the frozen debt baseline there, per the Lead ruling ([#175/7971270190](https://github.com/banodoco/otto/issues/175#issuecomment-7971270190)). Two items move the graph past the `1f07d409` measurements above:

- **`#812` (`HC-4b.6`) — 3 new function-body (`cli → packs:runtime`) edges.** `otto/cli.py` gained lazy `from .runtime.{quick_chat, github_authority, directory} import …` at `:913`, `:923` and `:932`. They are added to `BASELINE_LAZY_EDGES` as `cli → runtime.quick_chat runtime.github_authority runtime.directory`. §2's `cli/` row forbids `packs/`, so these are genuine debt, frozen now and ratcheted to zero by `P3-2`/`P3-3` once `otto/bootstrap.py` lands.
- **`#813` (`feat/workspace-time-snapshots`) — `otto.time_snapshot` classified.** A read-only, day-granularity exchange of owned milestones; it imports only `config`/`records` (`workspace/`), `ids`/`markdown` (`core/`) and `milestones` (`packs:delivery`), so it is classified `packs:delivery` in `FLAT_MODULES`, beside `milestones` and `snapshot`. No new module pair or SCC member results from it.

`python3 tests/test_strata_dag.py` → **15 tests OK** on the merge with `origin/main@18f71ae0`.

## 8. Baseline refresh at `origin/main@17ef7d4d`

The Lead ruling ([#175/7972983008](https://github.com/banodoco/otto/issues/175#issuecomment-7972983008)) held `#819` for a second refresh: `main` moved `18f71ae0` → `17ef7d4d` (`#811`, `#816`, `#818`, `#820`, `#823`, `#824`) and `tests/test_strata_dag.py` failed **5/15**. The PR merges `origin/main@17ef7d4d` (commits-only) and re-snapshots the frozen debt baseline there. Four module-import edges are new since `18f71ae0`; **no edge was removed**, and every other baseline row is unchanged.

| New edge | Where | §2 verdict | Frozen in |
| --- | --- | --- | --- |
| `runtime.lead_digest → git` | `otto/runtime/lead_digest.py:29` (`#816`) | illegal: `packs → adapters` | `BASELINE_EDGES` |
| `cli → runtime.lead_digest` | `otto/cli.py:2337`, function body (`#816`) | illegal: `cli → packs` | `BASELINE_LAZY_EDGES` |
| `runtime.lead_digest → templates` | `otto/runtime/lead_digest.py` (`#816`) | legal: `packs → engine` | — |
| `comms_inbox → boards` | `otto/comms_inbox.py:26` (`#811`) | legal: same pack | — |

- **`otto.checkin` (`#811`) classified `packs:runtime`.** It is the one `check-in:` line every role writes (reliability architecture §6.2) — a liveness/cadence primitive, placed beside `coordination`, `wake`, `ready`, `adherence` and `host_profile`. It imports only the standard library, so it adds no edge and no SCC member; it was the only unclassified module.
- **The 7-node runtime-substrate SCC frozen at `18f71ae0` fused into the core-path SCC.** `#816` gave `otto/runtime/lead_digest.py` module-level `otto.git`/`otto.templates` imports and `otto/cli.py` a lazy `otto.runtime.lead_digest` import; together they join the runtime substrate to the existing 57-node core-path SCC, so the runtime/calibration/host modules that sat in their own deferred SCC become core-path SCC members (`BASELINE_CORE_PATH_SCC_MEMBERS`, **57 → 77**) and the `runtime: deferred to P4` entry leaves `DEFERRED_SCCS`. `hosts` (5) and `session_logs` (4) remain the only side SCCs.

**Determination for the Lead:** this is **not** a `core`/`workspace`/`engine`-layer defect, and P3-1 does not fix the runtime. The fusion is *deferred runtime substrate* (§2: "P3 may not move the runtime"; P4 owns it), reached through `cli`'s command-surface wiring and `lead_digest`'s data-fetch helpers — the same shape as the `#812` `cli → runtime.{quick_chat,github_authority,directory}` edges already frozen at `18f71ae0`. Freezing it here keeps the ratchet honest (the debt is visible and cannot grow); the alternative — a runtime cycle-break PR — belongs to P4, not P3-1, and is **not** filed.

`python3 tests/test_strata_dag.py` → **15 tests OK** on the merge with `origin/main@17ef7d4d`.
