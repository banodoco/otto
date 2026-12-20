# Inputs — Strata, CLI and pack composition

[Plan](plan.md) · [Tasks](tasks.md)

## Planning evidence

**Scope decision:** Adopt "enforce the DAG as a test, then move code to satisfy it, and implement the pack loader the philosophy defines." Alternatives: (a) thin the CLI without enforcing the DAG — rejected, the cycles return; (b) design a new module layout — rejected by `S`, it is larger than the outcome and re-litigates the philosophy. Proposed for the `S`+`T` convergence; `RS3` is the plan-judgment stop, `RT1` the taste sense-check, pending RS0-4 and RS0-5a.

**Prior art:** Observed in code — the framework's import graph, its largest circular component, the mutual-import pairs and the cli-inflated edge count (Dossier B §B1); the multi-capability `otto/cli.py` split (Dossier B §B2); the flat-vs-subpackage layout (Dossier C §C5); the org literals `orchestrator`, `owner-computer`, `BRIEF_ROLES` (Dossier D §D2). All unverified until P3-1 re-reads them at the pinned SHA.

**CLI standardization and flag allowlist (`P3-2`).** Surface E (cut) records **140** long flags and **0** short flags, carrying synonym clusters — `--json`/`--format`, `--out`/`--destination`, `--state`/`--state-dir`, `--to`/`--to-session`/`--actor-session` — and **three** spellings of the target session. `P3-2` collapses each cluster to one convention, routes output through one emitter and exit codes through one helper, and installs a mechanical flag allowlist test so the surface cannot drift again.

**Approach:** Test-first structure, then move. The DAG test is the oracle, implementing the [philosophy §2](../../technical-philosophy.md#2-the-cohesive-one-package-strata-dag-banodoco-otto) allowlist by reference; code moves only to satisfy it. Pack composition implements the [philosophy §3](../../technical-philosophy.md#3-public-seams-and-the-extension-ladder) loader. Shared `otto/*.py` writers are partitioned: P3-2 owns `otto/cli.py`, P3-3 owns the SCC members, serialized. Where a card performs a real file/dir move, `desloppify move SRC DST --dry-run` is an opt-in execution aid in a disposable checkout (never the source tree), followed by a grep for string patch targets and prose links.

**Challenge:** `RS3` stress-tests the risk that thinning the CLI becomes a rewrite. The correction: each `cli/` module is a move of an existing handler, and library parity is the proof that nothing was re-implemented.

**Taste / UX check:** The reader is a workspace author who runs `otto --help`. The criterion `T` (owner of `RT1`) will apply: the help surface reflects only the **selected** packs and never starts a host or the network; a marketing org must not see runtime or board verbs.

**Proof and limits:** Proof is the DAG test (philosophy §2 allowlist by reference, 0 non-trivial SCCs, 0 CLI importers, lazy imports enforced) starting green on a frozen debt baseline and ratcheting to 0, a marketing `--help` with 0 runtime/board verbs, library parity for decisions, effects and refusals, and a clean pack install/remove round-trip. Limit: this proves structure and composition, not runtime behaviour, which is P4's.

**Review rounds:** `RS3` at most 1 round on route `S` (counted), then `R` at most 1 round on route `S` (counted, post-RS landing verification). `RT1` is an **uncounted** Route `T` taste sense-check (no `counters` cell). Agreed number recorded with the launch.

**Run start:** Pending — no run is authorized. Next: record the owner's start decision, the accountable manager, the branch `lane/architecture-consolidation-p3` at its SHA, and the limits.

## Owner decisions

- [ ] **RS0-4 — Agent org-chart vocabulary: pack default or Otto-wide convention?** Recommended: **ships strictly as `pack:guidance`/`pack:delivery` defaults any org can rename**. Impact: fixes P3-5's destination for the stripped roles. _open_
- [ ] **RS0-5a — One version number, or independently versioned extras?** Recommended: **one version number; in-wheel packs**. Impact: fixes P3-4's packaging. _open_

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
