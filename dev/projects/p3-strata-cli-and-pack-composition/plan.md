# Strata, CLI and pack composition

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-project-p3-strata-cli-and-pack-composition; sources: release, lane and project records. Do not edit. -->
[Strategy](../../strategy.md) · [Consolidate Otto around one neutral core](../../releases/architecture-consolidation.md) (draft) → [architecture-consolidation](../../releases/architecture-consolidation/briefs/architecture-consolidation.md) (queued)
<!-- block:delivery-links:end -->

**Project:** p3-strata-cli-and-pack-composition

**Goal:** Make the strata a mechanically-checked DAG, thin the CLI to per-noun modules, and co-locate every opinion into inert first-party packs.

**Status:** queued

**Owner:** TBD (manager, under the lane orchestrator)

**Estimate:** TBD

**Waiting on:** P2 `R` landing SHA on main; RS0-4 and RS0-5a owner rulings

## Outcome and scope

**Included:**

- A mechanical **Strata DAG test** that implements the [philosophy §2](../../technical-philosophy.md#2-the-cohesive-one-package-strata-dag-banodoco-otto) seven-stratum allowlist and the `bootstrap.py` composition root **verbatim, by reference** (never restated here): `core ← workspace ← engine ← application ← cli` on the layered path, with `adapters/` and `packs/` as side strata. It starts green on a **frozen debt baseline** (0 regressions) and ratchets to **zero non-trivial SCCs** in `core`, `workspace` and `engine` by the P3 join, proving the dissolution of the framework's largest circular component that Dossier B §B1 records; it enforces the **full allowlist including lazy imports**, and lists the two 5-node runtime/host SCCs as **deferred to P4**.
- Thin per-noun **`cli/`** modules replacing the multi-capability `otto/cli.py` (the contribution-setup, host, scaffold, watch, queue and workstream capabilities Dossier B §B2 enumerates), with **pack-scoped `--help`** and **library parity**.
- **CLI standardization and a flag allowlist (`P3-2`):** first record a per-verb/role flag mapping table (the owner-ordered rename plan) before any rename; then collapse the measured synonym clusters to one convention each (`--json`/`--format` → one output flag; `--out`/`--destination` → one path flag; `--state`/`--state-dir` → one state flag; `--to`/`--to-session` → one recipient flag, keeping `--actor-session` distinct wherever actor ≠ recipient — an actor/recipient pair that names different sessions is never collapsed), standardize exit codes behind one helper (no mixed `sys.exit`/`return 1`/`argparse.error`), route migrated CLI output through one emitter (no bare `print()`), and add a mechanical **CLI flag allowlist test** so flag proliferation cannot creep back in. Each pinned consumer CLI invocation in the matrix either replays unchanged under the renamed verbs or refuses **before any effect** with an actionable diagnostic, and the migrated verb proves parity on target, effects, stdout/stderr and exit status. Grounding: Surface E (cut) — 140 long flags / 0 short, three spellings of the target session.
- Co-locate template data and its Python into **inert first-party packs** — `guidance`, `boards`, `delivery` (including `dispatch_*`) and `marketing` — selected, never implicitly active. Moving `dispatch_*` also migrates `otto/dispatch_state.py:26`'s `Refusal(ValueError)` **and** `otto/dispatch_types.py`'s `Finding` onto [`P1-0b`](../p1-read-model-and-document-spine/plan.md#carrier-migration-ownership)'s `Outcome` / `Refused` channel, **and removes the two temporary `builtins` boundary translations** introduced in `P1-0b` (acceptance proof: zero `builtins.Refusal` / `_GateFailure` shims remain and the full caller/catch-matrix parity is green).
- Integrate the pack selection/removal contract defined by the philosophy's [§2 pack boundary and §3 extension ladder](../../technical-philosophy.md#2-the-cohesive-one-package-strata-dag-banodoco-otto); ship the verified select-only loader as the minimal implementation.
- Strip org-chart bleed from Core: the role name `orchestrator`, the location `owner-computer` and the `BRIEF_ROLES` tuple that Dossier D §D2 records at `otto/runtime/brief.py:133`, `otto/dispatch_holders.py:16` and `otto/runtime/context.py:67`.
- Consolidate the singular/plural duplicates: `otto/lanes.py` vs `otto/runtime/lanes.py`, and `transition` vs `transitions`.

**Not included:** the runtime/relay headless extraction (P4), and the peripheral deletion (P5). P3 does not change what the read or write seams do.

## Existing work and decision

The DAG is violated by construction today; Dossier B §B1 names the components and the cli-inflated edge count, and Dossier C §C5 names the flat-vs-subpackage split. The smallest sound approach is to **enforce the DAG as a test, then move code to satisfy it** — not to design new modules. Pack composition implements the [philosophy §3](../../technical-philosophy.md#3-public-seams-and-the-extension-ladder) loader rather than inventing one; the shared `otto/*.py` writers are partitioned so P3-2 owns `otto/cli.py` and P3-3 owns the SCC members, serialized rather than raced.

## Sequence and readiness

Shortest path: DAG test → split the CLI → dissolve the largest SCC → co-locate packs → strip org bleed → `RS3` + `RT1` → `R`. Every mandatory card `P3-1 … P3-5` is on the critical path in [tasks.md](tasks.md); the DAG test lands first and is the gate for every later task.

## Interfaces and handoff

**Consumes:** P1's read seams and P2's commit seam; the pack contract from the [philosophy §3](../../technical-philosophy.md#3-public-seams-and-the-extension-ladder).

**Produces:** the enforced Strata DAG; thin `cli/` modules; the first-party packs `guidance`, `boards`, `delivery` and `marketing`; a Core free of org-chart literals (the roles move into `pack:guidance`). P4 consumes a **packaging-neutral `runtime` port boundary** (`runtime` lives per `RS0-1`); P5 consumes the pack-removal path when it deletes peripherals.

## Completion

1. The Strata DAG test is green: the [philosophy §2](../../technical-philosophy.md#2-the-cohesive-one-package-strata-dag-banodoco-otto) allowlist holds by reference (all seven strata + `bootstrap.py`), **0 non-trivial SCCs** in core/workspace/engine, and **0 modules import `cli/`**.
2. `otto/cli.py` is reduced to per-noun modules; a marketing workspace's `--help` shows **0 runtime or board verbs**, and the library reproduces every CLI **decision, effect and refusal**. The migrated verbs share one output convention, one path flag, one state flag and one recipient convention — with `--actor-session` kept distinct from the recipient flag wherever actor ≠ recipient — exit codes go through one helper and output through one emitter; the mechanical flag allowlist test fails on any flag outside the allowlist; every pinned consumer CLI invocation replays unchanged or refuses **before any effect** with an actionable diagnostic and migrated parity (target, effects, stdout/stderr, exit status); and P1-7's dead-verb/dead-flag lint re-runs green before landing.
3. Each first-party pack is inert until selected; the proof is a clean install/remove round-trip that preserves foreign spans and byte-verifies `sha256`.
4. Core carries no org name, role name, location, route letter or `dev/` path; the proof runs the two-vocabulary neutrality harness from P1.
5. **Limit:** P3 proves structure and composition, not runtime behaviour; the runtime/host substrate stays where it is (as two SCCs) until P4.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| bridges-gap | gap:pin-bump-misses-copies | primary |
| bridges-gap | gap:workspaces-carry-generic-code | supporting |
