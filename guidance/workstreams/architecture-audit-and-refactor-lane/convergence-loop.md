---
description: Define the bounded convergence protocol that plugs the dual-model critique into Otto's sense-check, review stops and owner-fork escalation.
skill: false
---

# Convergence loop

The two critiques from [the dual-model critique](dual-model-critique.md) are advisory. The Main/Lead reads them against the dossiers, adopts or declines every finding, and drives the draft to a single recorded `ACCEPT` under a bounded loop. This page is the exact protocol. It builds on Otto's sense-check workstream, its review workstream, the `RS<n>` and `RT<n>` review stops, and the workspace review-stops manifest; it invents no new state vocabulary. Whenever a critique raises a fact the dossiers do not carry, the loop dispatches an `N` scout under [the narrow-facts contract](narrow-facts-template.md) rather than letting a judgment role open the source.

## Tier and lens selection

Run the critique as sense-check Tier 3, "whole release or architectural inflection": all lenses apply, with a full Lens 0 vision-and-strategy pass before the lane locks and the fresh-eyes convergence gate at the end. The refactor lane is an architectural inflection by definition, so Tier 3 is the floor, not a choice. Lens 0 reads the Technical Philosophy beside the vision, principles and gaps; Lens 5 runs the deletion audit and is governed by one rule: unify identity, authority and evidence, not lifecycle, execution or state representation.

## Stop naming

Three stop kinds protect a refactor lane, and two of them are counted:

- `RS<n>` — a **counted** plan-judgment stop on the `plan_judgment` route (`S`, Astra). It reviews a load-bearing part, such as the contract or the capability boundary that later cards build on.
- `RT<n>` — an **uncounted** taste sense-check on the `T` route (Opus). It judges the proposed end state and its deletions.
- `R` — a **counted** post-RS completion and landing verification, on the `S` route. It confirms the integrated landing, the final receipt and the post-RS fixes and adoption-proof bundle; it is never a redundant second judgment round on unchanged work.

The review-limit guard counts only `RS<n>` and `R`, because its stop grammar is `RS?\d*`: `R` matches and `RT<n>` does not. A counted stop is declared in the manifest and recorded on the plan's task event ref `refs/otto/tasks/<plan>` (`otto task-events emit`) plus its `inputs.md` agreement prose; a historical six-column pack may still carry exactly one committed `rounds used: N of 1` cell, read but not demanded, while a pack on the event-backed contract writes none. `RT<n>` is declared instead as an uncounted Route `T` row with no counter, the same exempt surface the interoperable-packs lane uses. A stop's route chooses the model and effort that do the card; it never adds or removes a review. Each stop follows Otto's review protocol: rounds at most the agreed number, every finding returned as a task card (outcome, route, scope, dependency, focused proof) and done before the next round.

## The loop

1. **Round 0 — dual critique.** Astra and Opus each return `ACCEPT` or `HOLD` with numbered findings, in parallel and blind to each other.
2. **Disposition.** The Lead reads every finding against the dossier citation and either adopts it or declines it with a one-line reason, including timid and ceremonial findings, so the record shows the judgment. A finding that rests on an unread claim is downgraded to a question.
3. **Fork extraction.** A finding that changes the refactor's shape, cost or risk, and where two defensible answers exist, is a load-bearing owner fork. Everything else the Lead settles within delegation.
4. **Amend and re-run.** Apply the adopted findings to the draft, then re-run only the stop whose finding changed. Cap the gate at one or two loops once no ownership or promise contradiction remains.
5. **Converge.** The loop ends when both stops return `ACCEPT` with no open blocking finding on the exact draft. Record the verdict, the consumed rounds and every remaining claim.

A blocking finding still open after the last agreed round goes straight to the orchestrator, who rules under the owner's delegation or takes it to the owner. Do not pass with an unresolved blocking finding, and do not reset a round to get past one.

In practice the loop runs as two rounds of the parallel `S`+`T` pair. Round 1 returns `HOLD` with numbered findings; the Lead settles the factual ones through an `N` scout, applies the adopted fixes, and re-runs Round 2, which returns `ACCEPT` or a single remaining blocking finding. The loop is capped at one or two rounds once no ownership or promise contradiction remains, and the `R` stop then verifies the landing on the integrated draft.

## The split Step 6 delta gate

The final convergence round runs as a **split packet**, so each model judges only its own superpower on real evidence rather than re-reading the whole draft:

- **Astra (`S`)** receives the lane diff — the exact `lane-bundle/` change — plus the two surgical card hunks, Main's raw verifier exit codes and the Step 4 stratified spot-check receipt. It judges the record the lane lands.
- **Opus (`T`)** receives [Dossier E](dossier-templates.md), the `next-candidates.md` backlog, the two rendered drawer screenshots and the `render_explorer.py` diff, plus the same two card hunks. It judges the end state and the deletions.

Splitting the packet halves the tokens each model spends and keeps each blind to the other's evidence, so neither anchors the other. Main — never `S` or `T` — runs the fast verifiers directly and pastes the raw exit codes into the packet: [`verify_surfaces.py`](../codebase-inventory/tools/verify_surfaces.py), [`verify_lane.py`](tools/verify_lane.py) and [`verify_inventory.py`](../codebase-inventory/tools/verify_inventory.py), together with a `shasum` over the frozen core, so verification never rests on a self-report. Both returns are read against the same numbered-finding and disposition protocol as Round 0, and each carries an explicit discussion of the delta the round introduced rather than a fresh review of unchanged work.

## Owner-fork escalation

Bring only load-bearing forks to the owner, each with a recommendation and the exact consequence of each choice. A fork is load-bearing when it decides what identity is unified, what code dies, what order the lane lands in, or what the refactor is allowed to change outside the framework. A fork that is merely unfamiliar, large or sensitive is not load-bearing and stays with the Lead. Record each ruling once, with its date and session, and leave settled points closed.

## The manifest

Add one entry per refactor lane to the workspace `scripts/review-stops.toml`, positionally matching `stops` to `routes`, exactly as Otto's review-limit guard reads it. Count only the `RS<n>` stops and the closing `R`; leave `RT<n>` taste checks out of the manifest entirely, because the guard's `RS?\d*` grammar cannot count them:

```toml
[projects]
"otto-refactor-lane" = { stops = ["RS1", "R"], routes = ["S", "S"], counters = true }
```

One entry per project pack, so a five-pack lane lists five rows, each pairing its own `RS<n>` with the shared `R` (`p1 = ["RS1", "R"]` … `p5 = ["RS5", "R"]`). The example above is a single-pack lane for brevity. `stops = []` is the explicit exemption for a lane whose work is not governed by review rounds; an exempt lane is listed on purpose so leaving coverage is a visible manifest edit, never a silent skip. A lane that records a consumed stop as its canonical linked review entry alone sets `counters = false`. A policy amendment to this manifest needs its own owner-approved pull request ahead of any records pull request that depends on it, so a candidate can never widen its own coverage.

## The programmatic gate

Before the manifest is trusted, run the lane's own verifier, [`verify_lane.py --lane-dir <refactor-lane>`](tools/README.md), which re-checks the machine-checkable invariants: task reachability and the dependency DAG, a single `[projects]` table that parses, every counted stop present as a well-formed `tasks.md` row (its counter exact when written, optional under the event-backed contract), every relative link resolving, and no stale hardcoded count left in the philosophy. It exits non-zero on any failure, so the convergence gate is a command, not a reading. Main runs it beside [`verify_surfaces.py`](../codebase-inventory/tools/verify_surfaces.py), [`verify_inventory.py`](../codebase-inventory/tools/verify_inventory.py) and a `shasum` over the frozen core, and pastes the raw exit codes into the Step 6 packet, so no verdict rests on a self-report.

## Pre-`Go` Operational Stress-Test

Before the `Go` gate releases a project, the lane runs one operational stress-test: a small set of adversarial probes proving the refactor's operational truth — that a change did not quietly delete a control, mutate the process interpreter, clash two authorities, or let a child run unbounded. Each row names the lens, the hazard it hunts, the exact negative-proof template that must fail closed, and the card pattern that owns the probe.

| Lens | Hazard | Negative-Proof Template | Owning Card Pattern |
| --- | --- | --- | --- |
| Control / gate loss | `ImportError → None` silent skip | unselected / selected-but-missing / present-but-broken | Commit-boundary card |
| Process-global mutation & env bleed | `sys.addaudithook`, `os.open` rebind, full-`os.environ` child | `A → failing B → A` single-process + sentinel secret absent | Read-isolation & launch cards |
| Identity & exclusion clash | divergent `_canonical()`, competing `flock` vs SQLite locks | two distinct entrypoints race same revision + interrupt before ack + replay + canonical parity | Authority-map / commit card |
| Unbounded progress & clock bypass | missing subprocess timeout, bypassed `Clock` | wedged child + wall-clock jump under single monotonic budget | Runtime / runner cards |

Two of these probes rest on a source fact the dossiers do not carry, so they run as `N` probes under [the narrow-facts contract](narrow-facts-template.md); they add **no counted stop**, use **no new budget**, and ban any new lint, branch, assert or `ValueError` quota as proof.

### Portfolio fit (part of the pre-`Go` stress-test)

Before owner `Go`, the same `N` scout (using [the narrow-facts contract](narrow-facts-template.md)) and the `S`/`T` pass answer **three universal questions and one optional codebase-custom question** against live `origin/main` — never a stale inventory snapshot:

1. **`Custody`** *(universal)*: which active lanes or PRs hold custody of the files each card edits? Gate on custody release, not whole-lane completion.
2. **`Same seam, two owners`** *(universal)*: does any active or queued project build a seam this lane introduces, or pre-empt an open owner fork in code? Resolve: rule now, mark provisional, or adopt and replan.
3. **`Pays twice`** *(universal)*: can every consumer skip intermediate refactor pins without losing behavior or taking authority twice? Any pre-landed seam this lane replaces needs data-only parity or deferred adoption.
4. **`Custom: <domain continuity check>`** *(derived from the codebase's inventory and dossiers — one row specific to this repo's architecture)*: for example, a framework or template engine proves template-to-pack / starter-output byte parity; a UI or creative-studio app proves active creative assets, prompts or live sessions survive with zero re-authoring; a data or ML pipeline proves existing checkpoints, weights or partitions replay without full backfill or retrain; a live service or API proves old and new versions co-serve behind flags with zero-downtime rollback.

If the inventory snapshot is older than live `origin/main`, run the Phase 0a freshness check and a delta re-inventory before the structural cards, refreshing only the delta since the recorded SHA on existing Lead check-ins.

## Completion

The lane closes its convergence when the manifest entry exists, the programmatic gate exits zero, both stops have returned `ACCEPT` on the exact brief — the split Step 6 packet delivered as its two evidence halves — every finding carries an adopt or decline reason, every owner fork carries a dated ruling, and no blocking finding is open on the integrated draft. Making the lane converge authorizes no implementation and no repository change.
