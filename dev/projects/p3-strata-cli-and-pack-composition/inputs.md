# Inputs — Strata, CLI and pack composition

[Plan](plan.md) · [Tasks](tasks.md)

## Planning evidence

**Scope decision:** Adopt "enforce the DAG as a test, then move code to satisfy it, and implement the pack loader the philosophy defines." Alternatives: (a) thin the CLI without enforcing the DAG — rejected, the cycles return; (b) design a new module layout — rejected by `S`, it is larger than the outcome and re-litigates the philosophy. Proposed for the `S`+`T` convergence; `RS3` is the plan-judgment stop and `RT1` the taste sense-check. `RS0-4` and `RS0-5a` were ruled by the owner on 22 December 2026 (pack defaults; one wheel version with Git packs keeping their own commit).

**Prior art:** Observed in code — the framework's import graph, its largest circular component, the mutual-import pairs and the cli-inflated edge count (Dossier B §B1); the multi-capability `otto/cli.py` split (Dossier B §B2); the flat-vs-subpackage layout (Dossier C §C5); the org literals `orchestrator`, `owner-computer`, `BRIEF_ROLES` (Dossier D §D2). All unverified until P3-1 re-reads them at the pinned SHA.

**Measured residuals (delta inventory §3, §8; DAG baseline).** The delta inventory (`evidence/p3-1-t1-delta-inventory.md` §3) distinguishes three states honestly: the **historical 57**-node core-path SCC recorded by Dossier B §B1; the **frozen 77**-node `BASELINE_CORE_PATH_SCC_MEMBERS` measured at `18f71ae0` after `#816` fused the 7-node runtime substrate into it; and the **unowned frozen `session_logs` (4)** alongside **`hosts` (5)**, which are now the **only side SCCs** (`runtime: deferred to P4` left `DEFERRED_SCCS`). So the plan must not assume a fixed two-SCC split: `hosts` and `session_logs` are the frozen side components, the runtime substrate is **core-path debt** at `18f71ae0`, and the component P3-3 transfers to the P4 baseline is the **measured residual runtime component**, named at re-read time — no blanket exemption and no requirement to remove lawful one-way dependencies.

**Trusted permission-role defaults.** [`otto/permissions.py`](../../../otto/permissions.py)'s role hierarchy is classified **workspace** (`tests/test_strata_dag.py`), not Core, so P3-5's vocabulary handoff is a move of role **data** under SP custody, never of authorization **policy**: the shipped defaults and precedence order stay trusted and un-overridable, and moving the role list into a selectable pack may not let that pack redefine who is authorized.

**CLI standardization and flag allowlist (`P3-2`).** Surface E (cut) records **140** long flags and **0** short flags, carrying synonym clusters — `--json`/`--format`, `--out`/`--destination`, `--state`/`--state-dir`, `--to`/`--to-session`/`--actor-session` — and **three** spellings of the target session. `P3-2` collapses each cluster to one convention, routes output through one emitter and exit codes through one helper, and installs a mechanical flag allowlist test so the surface cannot drift again.

**Approach:** Test-first structure, then move. The DAG test is the oracle, implementing the [philosophy §2](../../technical-philosophy.md#2-the-cohesive-one-package-strata-dag-banodoco-otto) allowlist by reference; code moves only to satisfy it. Pack composition implements the [philosophy §3](../../technical-philosophy.md#3-public-seams-and-the-extension-ladder) loader — **`PK-S` is that one loader; P3 relocates content onto it and never resolves packs itself**. Shared `otto/*.py` writers are partitioned with **exactly one landing holder per shared file** — P3-2 owns `otto/cli.py` and its `cli/` conversion (so nothing else creates `otto/cli/` first), P3-3 owns the SCC members, and `config.py`, `templates.py`, `checks.py`, `declarations.py` and `dispatch_queues.py` each have a single named holder agreed with [Interoperable packs](../interoperable-packs/tasks.md#module-and-shared-file-custody). `otto/packs.py` is split into `otto/pack_manifest.py` (engine) and `otto/tool_runner.py` (adapter) so `otto/packs/` stays pack content and no module shadows a package. Where a card performs a real file/dir move, `desloppify move SRC DST --dry-run` is an opt-in execution aid in a disposable checkout (never the source tree), followed by a grep for string patch targets and prose links.

**Challenge:** `RS3` stress-tests the risk that thinning the CLI becomes a rewrite. The correction: each `cli/` module is a move of an existing handler, and library parity is the proof that nothing was re-implemented. A second risk is that P3 re-implements pack resolution while relocating content: the correction is that **`PK-S` resolves and composes, and `P3-2` reads its effective selection inventory** for pack-scoped `--help` rather than inventing a temporary selector.

**Taste / UX check:** The reader is a workspace author who runs `otto --help`. The criterion `T` (owner of `RT1`) will apply: the help surface reflects only the **selected** packs and never starts a host or the network; a marketing org must not see runtime or board verbs.

**Proof and limits:** Proof is the DAG test (philosophy §2 allowlist by reference, 0 non-trivial SCCs, 0 CLI importers, lazy imports enforced) starting green on a frozen debt baseline and ratcheting to 0, a marketing `--help` with 0 runtime/board verbs, library parity for decisions, effects and refusals, and a clean pack install/remove round-trip. **Template-to-pack parity is proven twice:** `PK-5b` preserves the installed `T1` behaviour **byte-identically before** the conversion, and `P3-4a` proves the conversion itself — byte-identical starters and effective guidance, overrides, upgrade previews, direct-pin skipping, and **both recorded `astrid-marketing` baselines** (`2c444949`, `31249c4d`). Any pack, in-wheel or third-party Git, may ship a workspace template (a named pack selection plus starter values); the `software` and `marketing` templates ship as **default in-wheel packs** under `otto/packs/` with zero template-specific loader. Limit: this proves structure and composition, not runtime behaviour, which is P4's.

**Review rounds:** `RS3` at most 1 round on route `S` (counted), then `R` at most 1 round on route `S` (counted, post-RS landing verification). `RT1` is an **uncounted** Route `T` taste sense-check (no `counters` cell). Agreed number recorded with the launch. **Rounds spent:** `RS3` **1 of 1** (HOLD — ten findings carded and fixed), `R` **1 of 1** (HOLD on `cf51125b`, eight blocking findings `R1.1`…`R1.8`, report [`evidence/r-round-1.md`](evidence/r-round-1.md)). `R`'s disposition is the Lead's ruling; no further round remains.

**Run start:** Pending — no run is authorized. Next: record the owner's start decision, the accountable manager, the branch `lane/architecture-consolidation-p3` at its SHA, and the limits.

## Owner decisions

- [x] **RS0-4 — Agent org-chart vocabulary: pack default or Otto-wide convention?** **Ruled A (owner, 22 December 2026):** ships strictly as `pack:guidance`/`pack:delivery` defaults any org can rename. Fixes P3-5's destination for the stripped roles.
- [x] **RS0-5a — One version number, or independently versioned extras?** **Ruled (owner, 22 December 2026):** one version for the wheel; Git packs keep their own commit and are vendored. Fixes P3-4's packaging.

## Source identities

| Source | Identity |
| --- | --- |
| `banodoco/otto` framework | `c2667fc1ec7e` (pin as-of 2026-12-20) |

## References

[Technical Philosophy](../../technical-philosophy.md) · Narrow facts · Dossier B · Dossier C · Dossier D · [Release master](../../releases/architecture-consolidation.md) · [Lane brief](../../releases/architecture-consolidation/briefs/architecture-consolidation.md)

## Holistic Surfaces Appendix

Surface A (Missing Ports Map) is P3's precondition: the patch targets the strata move must absorb *are* the ports the tests lock in today, so it is read before any `tests/` edit for a moved module.

**Summary.** 54 proposed ports / 33 skips / 0 overflow against the ≤60-row cap. Ports by target stratum: adapters 28, engine 10, workspace 7, core 4, application 4, cli 1. Top patched modules and their proposed ports:

| Patch target | refs / files | Proposed port |
| --- | --- | --- |
| `otto/cli.py::_parser` | 9 / 8 | `cli.parse_argv` |
| `otto/boards.py::board_credential_scope` | 8 / 2 | `BoardTransportPort` |
| `otto/boards.py::_gh_transport` | 8 / 2 | `BoardTransportPort` |
| `otto/cli.py::_task_queue_dispatch` | 5 / 4 | `application.task_queue` |
| `otto/templates.py::ORGANISATION_CATALOGUE` | 4 / 3 | `OrganisationCataloguePort` |

Row-level detail is `surface_a_ports.csv` at the inventory root; the full narrative is Dossier E §E1. The P3-1 card carries the precondition to consult these rows before editing tests for a moved module.

**CLI & config surface (Surface E, cut).** Run once to settle the vocabulary, then retire the table into the allowlist + schema check: **140** long flags, the four synonym clusters above, **5** divergent `version = 1` `otto.toml` schemas (validated by `P1-7a`), and 3 target-session spellings. `P3-2` owns the flag allowlist and output/exit standardization; the `otto.toml` schema validator is `P1-7a`'s.
