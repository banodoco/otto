# Strata, CLI and pack composition

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-project-p3-strata-cli-and-pack-composition; sources: release, lane and project records. Do not edit. -->
[Strategy](../../strategy.md) · [Consolidate Otto around one neutral core](../../releases/architecture-consolidation.md) (active) → [architecture-consolidation](../../releases/architecture-consolidation/briefs/architecture-consolidation.md) (active)
<!-- block:delivery-links:end -->

**Project:** p3-strata-cli-and-pack-composition

**Goal:** Make the strata a mechanically-checked DAG, thin the CLI to per-noun modules, and co-locate every opinion into inert first-party packs.

**Status:** active

**Owner:** `transitions-dispatch-orchestrator`

**Estimate:** TBD

**Waiting on:** RS3 Finding 1 (`P3-F1`) closing the DAG ratchet to zero, then the closing `R` (route `S`) — no other card is open. `RS3` and `RT1` have each **consumed their single round 1** (both **HOLD** — [RS3 round 1](evidence/rs3-round-1.md), [RT1 round 1](evidence/rt1-round-1.md)); every finding is carded, so nothing else waits on them. `P3-1`…`P3-5` and every RS3/RT1 post-RS fix card are **merged on `main`** ([Landed baseline](#landed-baseline)); `P2`'s `R` landed, RS0-4 and RS0-5a were ruled (22 December 2026), and `P3-1`'s DAG test landed early (23 December 2026) so pack and CLI code started compliant.

## Outcome and scope

**Included:**

- A mechanical **Strata DAG test** that implements the [philosophy §2](../../technical-philosophy.md#2-the-cohesive-one-package-strata-dag-banodoco-otto) seven-stratum allowlist and the `bootstrap.py` composition root **verbatim, by reference** (never restated here): `core ← workspace ← engine ← application ← cli` on the layered path, with `adapters/` and `packs/` as side strata. It starts green on a **frozen debt baseline** (0 regressions) and ratchets to **zero non-trivial SCCs** in `core`, `workspace` and `engine` by the P3 join — **not by assuming a fixed two-SCC split but by the P3/P4 split the delta inventory actually measures** (see inputs.md §"Measured residuals"): the frozen side components are now **`hosts` (5 nodes) and `session_logs` (4 nodes)**, while the runtime/calibration/host substrate has **fused into the core-path SCC** (measured **57 → 77** at `18f71ae0`), and P3-3 must carry the **measured, named residual runtime component** across to the P4 baseline in the same change rather than presuming which SCC survives. It enforces the **full allowlist including lazy imports**; the neutrality review includes the **trusted permission-role defaults** carried in [`otto/permissions.py`](../../../otto/permissions.py) (classified **workspace**, not Core), which stay trusted and non-pack-overridable.
- Thin per-noun **`cli/`** modules replacing the multi-capability `otto/cli.py` (the contribution-setup, host, scaffold, watch, queue and workstream capabilities Dossier B §B2 enumerates), with **pack-scoped `--help`** and **library parity**. `P3-2` consumes **`PK-S`'s effective selection inventory** — the contract [`PK-1`](../interoperable-packs/tasks.md) freezes — so it never invents a temporary selector.
- **CLI standardization and a flag allowlist (`P3-2`):** first record a per-verb/role flag mapping table (the owner-ordered rename plan) before any rename; then collapse the measured synonym clusters to one convention each (`--json`/`--format` → one output flag; `--out`/`--destination` → one path flag; `--state`/`--state-dir` → one state flag; `--to`/`--to-session` → one recipient flag, keeping `--actor-session` distinct wherever actor ≠ recipient — an actor/recipient pair that names different sessions is never collapsed), standardize exit codes behind one helper (no mixed `sys.exit`/`return 1`/`argparse.error`), route migrated CLI output through one emitter (no bare `print()`), and add a mechanical **CLI flag allowlist test** so flag proliferation cannot creep back in. Each pinned consumer CLI invocation in the matrix either replays unchanged under the renamed verbs or refuses **before any effect** with an actionable diagnostic, and the migrated verb proves parity on target, effects, stdout/stderr and exit status. Grounding: Surface E (cut) — 140 long flags / 0 short, three spellings of the target session.
- Co-locate template data and its Python into **inert first-party packs** — `guidance`, `boards`, `delivery` (including `dispatch_*`) and `marketing` — selected, never implicitly active; **`P3-4` relocates content only and consumes `PK-S`, never building a second loader**. **Any pack may ship a workspace template** — in-wheel or third-party Git — because a template is just a **named pack selection plus starter values**: the `software` and `marketing` templates ship as **default in-wheel packs** under `otto/packs/` with **zero template-specific loader, path, registry or Core special case**, and `P3-4a` proves the conversion byte-identically. Moving `dispatch_*` also migrates `otto/dispatch_state.py:26`'s `Refusal(ValueError)` **and** `otto/dispatch_types.py`'s `Finding` onto [`P1-0b`](../p1-read-model-and-document-spine/plan.md#carrier-migration-ownership)'s `Outcome` / `Refused` channel, **and removes the two temporary `builtins` boundary translations** introduced in `P1-0b` (acceptance proof: zero `builtins.Refusal` / `_GateFailure` shims remain and the full caller/catch-matrix parity is green).
- Integrate the pack selection/removal contract defined by the philosophy's [§2 pack boundary and §3 extension ladder](../../technical-philosophy.md#2-the-cohesive-one-package-strata-dag-banodoco-otto); ship the verified select-only loader as the minimal implementation — **`PK-S` is that loader**, and P3 consumes it rather than restating it.
- Strip org-chart bleed from Core: the role name `orchestrator`, the location `owner-computer` and the `BRIEF_ROLES` tuple that Dossier D §D2 records at `otto/runtime/brief.py:133`, `otto/dispatch_holders.py:16` and `otto/runtime/context.py:67`.
- Consolidate the singular/plural duplicates: `otto/lanes.py` vs `otto/runtime/lanes.py`. The `transition` vs `transitions` half is **dropped as not present in this tree**: the delta inventory (`evidence/p3-1-t1-delta-inventory.md` §3) records **one** `otto/transitions.py` and **no** singular `transition` module at `T1-SW`/`main`, so no such pair is consolidated here.

**Not included:** the runtime/relay headless extraction (P4), and the peripheral deletion (P5). P3 does not change what the read or write seams do.

## Existing work and decision

The DAG is violated by construction today; Dossier B §B1 names the components and the cli-inflated edge count, and Dossier C §C5 names the flat-vs-subpackage split. The smallest sound approach is to **enforce the DAG as a test, then move code to satisfy it** — not to design new modules. Pack composition implements the [philosophy §3](../../technical-philosophy.md#3-public-seams-and-the-extension-ladder) loader rather than inventing one: **`PK-S` resolves and composes; P3 only relocates content onto it.**

**Module and shared-file custody.** P3 and [Interoperable packs](../interoperable-packs/plan.md) touch the same files, so **every shared file has exactly one landing holder** — `config.py`, `templates.py`, `checks.py`, `cli.py`, `declarations.py` and `dispatch_queues.py` (see [tasks.md](tasks.md#module-and-shared-file-custody)). **`otto/packs.py` is split into `otto/pack_manifest.py` (engine) and `otto/tool_runner.py` (adapter)** and `otto/packs/` is reserved strictly for pack content, so no module shadows the package. P3-2 owns the `otto/cli.py` → `cli/` conversion and nothing else may create `otto/cli/` before it, which is what stops the `packs.py`/`packs/` shadowing from recurring as `cli.py`/`cli/`.

## Sequence and readiness

Shortest path: **`P3-1` DAG test (may land before `P2` `R`)** → split the CLI → dissolve the largest SCC → co-locate packs (through `PK-S`) → `P3-4a` template-to-pack parity → strip org bleed → `RS3` + `RT1` → `R`. Every mandatory card `P3-1 … P3-5` (with `P3-4a`) is on the critical path in [tasks.md](tasks.md); the DAG test lands first and is the gate for every later task.

## Landed baseline

Measured on `origin/main` `9cf69c74` (29 December 2026). The mandatory cards and every RS3/RT1 post-RS fix card are **merged on `main`**; `tasks.md` keeps zero ticks until the closing `R` verifies the integrated landing. `RS3` and `RT1` each consumed their single round 1 — the `RS3` disposition is [round 1](evidence/rs3-round-1.md) (**HOLD**, `rounds used: 1 of 1`) and the `RT1` taste verdict is [round 1](evidence/rt1-round-1.md) (**HOLD**, uncounted) — and every finding is carded (`P3-F1`…`P3-F10`, `P3-FT1`) or, for RT1 N2/N3, carried by `P5-4`.

| Card | Outcome | Evidence |
| --- | --- | --- |
| `P3-1` | The mechanical Strata-DAG test (`tests/test_strata_dag.py`) and the `T1` delta inventory | [PR #819](https://github.com/banodoco/otto/pull/819) `7a830770` |
| `P3-2` | `otto/cli.py` dismantled into thin per-noun `cli/` modules, plus the one exit-helper chokepoint | [PR #1011](https://github.com/banodoco/otto/pull/1011) `9bc07de8`, [PR #885](https://github.com/banodoco/otto/pull/885) `d3d7101b` |
| `P3-3` | The `runtime.lanes` consolidation and the core data-model lift | [PR #1032](https://github.com/banodoco/otto/pull/1032) `1d09d2c8`, [PR #1035](https://github.com/banodoco/otto/pull/1035) `dcaff114` |
| `P3-4` | Outcome-channel consolidation onto `P1-0b`'s `Outcome`/`Refused` and first-party pack co-location | [PR #1049](https://github.com/banodoco/otto/pull/1049) `2d554ffb`, [PR #1059](https://github.com/banodoco/otto/pull/1059) `acb2564b` |
| `P3-4a` | `OrganisationTemplate` converted to a pack selection with starter values | [PR #1065](https://github.com/banodoco/otto/pull/1065) `d97eba0f` |
| `P3-5` | The role ladder read from `pack:guidance`, not Core | [PR #1066](https://github.com/banodoco/otto/pull/1066) `b4d8def2` |
| `P3-F5` (RS3 Finding 5) | First-party wheel selection through the production root | [PR #1076](https://github.com/banodoco/otto/pull/1076) `3283cb66` |
| `P3-F10` (RS3 Finding 10) | The trusted role vocabulary carried through packaged policy, fences and mutation | [PR #1075](https://github.com/banodoco/otto/pull/1075) `f5de5ec4` |
| `P3-FT1` (RT1 B1/B2/N1/N4, RS3 #9) | Role neutrality | [PR #1080](https://github.com/banodoco/otto/pull/1080) `b1908a99` |
| `P3-F2` (RS3 Finding 2) | CLI noun decisions extracted into library use cases | [PR #1084](https://github.com/banodoco/otto/pull/1084) `cd760fe5` |
| `P3-F6` (RS3 Findings 6+7) | Templates resolved from the effective pack selection; starter data bound to verified identity | [PR #1086](https://github.com/banodoco/otto/pull/1086) `16a4a026` |
| `P3-F3` (RS3 Finding 3) | Selected help rendered at the requested root | [PR #1126](https://github.com/banodoco/otto/pull/1126) `a14b2556` |
| `P3-F4` (RS3 Finding 4) | Exit, output and consumer parity at the public entry points | [PR #1127](https://github.com/banodoco/otto/pull/1127) `c3f6d230` |
| `P3-F8` (RS3 Finding 8) | Both missing consumer replays and comparative previews | [PR #1136](https://github.com/banodoco/otto/pull/1136) `e49f15d6` |
| `P3-F1a`…`P3-F1o` (RS3 Finding 1, bounded slices) | Core lifts and ratchet tightening, closing the two §2 sibling-pack edges, then driving the frozen core-path ratchet to **0** | [PR #1143](https://github.com/banodoco/otto/pull/1143) `5f22272d`, [PR #1153](https://github.com/banodoco/otto/pull/1153) `bd0c52e6`, [PR #1162](https://github.com/banodoco/otto/pull/1162) `7943f78f`, [PR #1167](https://github.com/banodoco/otto/pull/1167) `9d1a9e32`, [PR #1183](https://github.com/banodoco/otto/pull/1183) `624429ee`, [PR #1184](https://github.com/banodoco/otto/pull/1184) `e76fd6f8`, [PR #1186](https://github.com/banodoco/otto/pull/1186) `9cf69c74`, [PR #1189](https://github.com/banodoco/otto/pull/1189) `1e188327`, [PR #1193](https://github.com/banodoco/otto/pull/1193) `d798bcc7`, [PR #1233](https://github.com/banodoco/otto/pull/1233) `b9795dcd`, [PR #1245](https://github.com/banodoco/otto/pull/1245) `a9d20295`, [PR #1250](https://github.com/banodoco/otto/pull/1250) `9e33fa33`, [PR #1251](https://github.com/banodoco/otto/pull/1251) `7e5ef23e`, [PR #1255](https://github.com/banodoco/otto/pull/1255) `0721b6f1`, [PR #1262](https://github.com/banodoco/otto/pull/1262) `cf51125b` |

**Closed, then re-opened by `R` (RS3 Finding 1, `P3-F1` ⇒ `P3-F1a`…`P3-F1o`).** Fifteen bounded slices drove the frozen baseline in `tests/test_strata_dag.py` to `BASELINE_CORE_PATH_SCC_MEMBERS` **0** and `BASELINE_CLI_IMPORTS` **0** on `origin/main@cf51125b` (`python3 -m unittest tests.test_strata_dag` → 15 tests OK; `--print-baseline` → no `NEW`/`STALE`). The single closing `R` round (`S`, `r-reviewer`) **returned HOLD**: it holds that the ratchet's success criterion is equality to *nonzero* counts and that `tests/test_strata_dag.py` omits the bare `otto` root and one-component import targets, so the measured protected graph still contains a ~20-module SCC and the allowlist still admits illegal eager/lazy edges (`R1.1`–`R1.2`), alongside `R1.3`–`R1.8`. The eight findings are recorded in [`evidence/r-round-1.md`](evidence/r-round-1.md) and carded in [tasks.md](tasks.md#r-findings--r-round-consumed-hold-cf51125b); their disposition is the [Lead's](../../releases/architecture-consolidation.md) ruling. No further `R` round remains.

## Interfaces and handoff

**Consumes:** P1's read seams and P2's commit seam; **`PK-S`** (`RS1` + `PK-3` + `PK-4a` + `PK-5a`/`PK-5b`) as the single pack resolution and composition path — `P3-2` reads its effective selection inventory and `P3-4` relocates content onto it; the pack contract from the [philosophy §3](../../technical-philosophy.md#3-public-seams-and-the-extension-ladder).

**Produces:** the enforced Strata DAG; thin `cli/` modules; the first-party packs `guidance`, `boards`, `delivery` and `marketing`, with the `software` and `marketing` templates delivered as default in-wheel packs (`P3-4a`); a Core free of org-chart literals (the roles move into `pack:guidance`). P4 consumes a **packaging-neutral `runtime` port boundary** (`runtime` lives per `RS0-1`); P5 consumes the pack-removal path when it deletes peripherals.

## Completion

1. The Strata DAG test is green: the [philosophy §2](../../technical-philosophy.md#2-the-cohesive-one-package-strata-dag-banodoco-otto) allowlist holds by reference (all seven strata + `bootstrap.py`), **0 non-trivial SCCs** in core/workspace/engine, and **0 modules import `cli/`**.
2. `otto/cli.py` is reduced to per-noun modules; a marketing workspace's `--help` shows **0 runtime or board verbs**, and the library reproduces every CLI **decision, effect and refusal**. The migrated verbs share one output convention, one path flag, one state flag and one recipient convention — with `--actor-session` kept distinct from the recipient flag wherever actor ≠ recipient — exit codes go through one helper and output through one emitter; the mechanical flag allowlist test fails on any flag outside the allowlist; every pinned consumer CLI invocation replays unchanged or refuses **before any effect** with an actionable diagnostic and migrated parity (target, effects, stdout/stderr, exit status); and P1-7's dead-verb/dead-flag lint re-runs green before landing.
3. Each first-party pack is inert until selected; the proof is a clean install/remove round-trip that preserves foreign spans and byte-verifies `sha256`.
4. Core carries no org name, role name, location, route letter or `dev/` path; the proof runs the two-vocabulary neutrality harness from P1. The **trusted permission-role defaults** (`otto/permissions.py`'s role hierarchy, classified **workspace**) are included in the neutrality review and stay **trusted and un-selectable**: moving role data into a pack must not let a selectable pack redefine authorization, so extracting role **vocabulary** never moves authorization **precedence** or the shipped defaults.
5. **Limit:** P3 proves structure and composition, not runtime behaviour; the runtime/host substrate stays where it is until P4 (its residual is the measured, named SCC recorded in `tasks.md`).
6. **`P3-4a` parity gate.** The `OrganisationTemplate` (`_SOFTWARE_V1`) is converted to a pack selection with **byte-identical starters**, effective guidance, overrides and upgrade previews, direct-pin skipping proven, and **both recorded `astrid-marketing` baselines** (`2c444949`, `31249c4d`) replayed green. `PK-5b` proves the same byte-identical `T1` behaviour *before* this conversion, so the template contract is preserved at both gates and no consumer skips an intermediate pin by accident.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| bridges-gap | gap:pin-bump-misses-copies | primary |
| bridges-gap | gap:workspaces-carry-generic-code | supporting |
