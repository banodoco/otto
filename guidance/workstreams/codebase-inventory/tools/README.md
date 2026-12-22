---
description: List the twelve deterministic inventory scripts — eight that build the inventory and four that run the Holistic Surfaces pass — and the portable config that runs them, naming the artifacts each reads and writes.
skill: false
---

# Inventory tools

The pipeline is twelve deterministic Python scripts — eight that build the inventory and four that run the Holistic Surfaces pass — each reading only files an earlier stage produced. All twelve ship with this blueprint; every script sorts its output and reads no clock, network or environment, so two runs on the same pins are byte-identical.

## Portable configuration

Every pipeline script takes the same flags, so the blueprint drops into any machine and any checkout instead of one hardcoded path. Precedence is the CLI flag, then the TOML value, then a CWD-relative default:

| Flag | Meaning |
| --- | --- |
| `--config <inventory.toml>` | the run description, read once and shared by every script |
| `--src-dir <dir>` | where the read-only snapshots live |
| `--work-dir <dir>` | where the intermediate artifacts are read and written |
| `--out-dir <dir>` | where `otto-inventory.json`, the CSVs and the explorer are written |
| `--as-of <YYYY-MM-DD>` | the pin date recorded in `meta`, replacing the fixed date a naive run would bake in |

[`../schemas/inventory.example.toml`](../schemas/inventory.example.toml) is the config those flags read: a `[target]` table naming the framework repo, ref and pin; a `[paths]` table with `src_dir`, `work_dir` and `out_dir`; a `[run]` table with `as_of`; and one `[[consumers]]` entry per checkout naming its `name`, `repo`, `ref`, `pin`, `role` and `subdir`. Copy it, point it at your checkouts, and pass it with `--config`. The four surface scripts add `--inventory <otto-inventory.json>`, `--core-sha <core.sha256>` and `--run-dir <dir>` on top of the shared flags; `render_explorer.py` is the one exception of the eight, taking `--input`, `--output`, `--summary` and `--no-summary` because it reads the finished JSON alone.

## The eight inventory scripts

| Script | Phase | Reads | Writes |
| --- | --- | --- | --- |
| [extract_baseline.py](extract_baseline.py) | 0 | the read-only source snapshots named by the config, and the framework git history | `baseline.json` |
| [run_phase0.py](run_phase0.py) | 0 | `baseline.json`, the source snapshots and the framework git history and release tags | `phase0.json`, `registry_input.json` and `phase0_selfcheck.json` |
| [build_frozen_registry.py](build_frozen_registry.py) | 1 | `registry_input.json` and `phase0.json` | `frozen_registry.json` |
| [validate_frozen_registry.py](validate_frozen_registry.py) | 1 | `frozen_registry.json`, `registry_input.json` and `phase0.json` | a report, and a non-zero exit on any contract violation |
| [reconcile_inventory.py](reconcile_inventory.py) | 3 | `phase0.json`, `frozen_registry.json` and every `slices/slice_<S>.json` | `otto-inventory.json` (with its embedded integrity report) and the CSV exports |
| [verify_inventory.py](verify_inventory.py) | 3 | `phase0.json`, `frozen_registry.json`, every `slices/slice_<S>.json` and `otto-inventory.json` | nothing but an exit status: it re-derives every invariant independently and exits non-zero on any failure |
| [extract_extra_signals.py](extract_extra_signals.py) | 3b | the pinned sources named by the config and `otto-inventory.json` | `extra-signals.json` — the literal-context bleed, the adapter-section breakdown and the co-change and state-target scan |
| [render_explorer.py](render_explorer.py) | 3 | `otto-inventory.json` | the self-contained offline HTML explorer and a Markdown orientation summary |

## The four surface scripts

The Holistic Surfaces pass runs four more scripts over the frozen pins, described in [Phase 3b](../phase-3b-audit-and-extra-signals.md):

| Script | Phase | Reads | Writes |
| --- | --- | --- | --- |
| [extract_surfaces_abf.py](extract_surfaces_abf.py) | 3c | the pinned sources named by `--src-dir`, `otto-inventory.json` and `pipeline-state/phase0.json` | `surface_a_n.json`, `surface_a_sample.json`, `surface_b_n.json`, `rs0_5b_diff_artifact.json` and `surface_f_n.json` |
| [extract_surface_c.py](extract_surface_c.py) | 3c | the pinned `otto/` and `deploy/aws/` sources, `otto-inventory.json` and an optional `desloppify_run.json` | `surface_c_n.json` and `surface_c_sample.json` |
| [assemble_surfaces.py](assemble_surfaces.py) | 3c | every `surface_*` file and `desloppify_run.json` | `otto-surfaces.json` (with its precomputed `badge_index`), the four flat CSVs and the stratified spot-check packet |
| [verify_surfaces.py](verify_surfaces.py) | 3c | the assembled artifacts, `core.sha256` and `otto-inventory.json` | nothing but an exit status; `--self-test` runs one good payload and six bad fixtures |

The two extractors and the assembler are the deterministic `N` half; the `D` half is a bounded DeepSeek worker that cites `N` ids under a `look_for`/`skip` contract into `surface_{a,c}_d.json`. `verify_surfaces.py` is authored in parallel with the extractors — verifier author ≠ data author — and fails closed on a broken `core.sha256`, an unresolved `path`, an unknown `cap_id`, a `D` cell with no `N` citation, a cap overrun or a `badge_index` count mismatch.

Phase 0 is the only phase with two scripts: `extract_baseline.py` produces the structural `baseline.json`, and `run_phase0.py` enriches it into `phase0.json` with its compact `registry_input.json` digest and its `phase0_selfcheck.json` proof. Phase 2 authors no pipeline script; it is the six parallel slice workers described in [Phase 2](../phase-2-slice-populate.md). Phase 3b authors one: `extract_extra_signals.py` writes the deterministic signals the refactor lane consumes, described in [Phase 3b](../phase-3b-audit-and-extra-signals.md).

Re-running a phase against unchanged inputs reproduces its artifact exactly, which is what lets a later phase trust the files an earlier one left behind.

The formats these scripts read and write are fixed by the schemas in the sibling [schemas folder](../schemas/): [frozen-registry.schema.json](../schemas/frozen-registry.schema.json), [slice.schema.json](../schemas/slice.schema.json) and [inventory.schema.json](../schemas/inventory.schema.json). The phases themselves are described in [Pre-Phase 0](../phase-0a-freshness-and-schema.md), [Phase 0](../phase-0-extract.md), [Phase 1](../phase-1-registry.md), [Phase 2](../phase-2-slice-populate.md), [Phase 3](../phase-3-reconcile-and-render.md) and [Phase 3b](../phase-3b-audit-and-extra-signals.md).
