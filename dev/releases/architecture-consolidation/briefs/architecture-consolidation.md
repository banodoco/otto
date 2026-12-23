# Lane brief — architecture-consolidation

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-lane-architecture-consolidation; sources: release, lane and project records. Do not edit. -->
[Strategy](../../../strategy.md) · [Consolidate Otto around one neutral core](../../architecture-consolidation.md) (active) · [Read model and document spine](../../../projects/p1-read-model-and-document-spine/plan.md) · [Decision and commit boundary](../../../projects/p2-decision-and-commit-boundary/plan.md) · [Strata, CLI and pack composition](../../../projects/p3-strata-cli-and-pack-composition/plan.md) · [Headless runtime and relay boundary](../../../projects/p4-headless-runtime-and-relay-boundary/plan.md) · [Peripheral disposition and deletion](../../../projects/p5-peripheral-disposition-and-deletion/plan.md)
<!-- block:delivery-links:end -->

**Lane:** architecture-consolidation

**Release:** release:architecture-consolidation

**Status:** active

**State:** Open — the owner opened this release on 22 December 2026 ([#174, `7961773642`](https://github.com/banodoco/otto/issues/174#issuecomment-7961773642)), effective on the merge of [#793](https://github.com/banodoco/otto/pull/793) (`536968f1`); current state is on the [release master](../../architecture-consolidation.md). WIP-first on board [#175](https://github.com/banodoco/otto/issues/175): finish `P1`'s last cards (`P1-7a` Part 2b, `RS1`, `R`) and run `P3-1` (delta inventory + Strata-DAG test) alongside, then `P2` → `P3-2..R`.

**Go:** given — the owner's opening decision of 22 December 2026 ([#174, `7961773642`](https://github.com/banodoco/otto/issues/174#issuecomment-7961773642)), effective on [#793](https://github.com/banodoco/otto/pull/793) (`536968f1`). It covers this brief and its projects' recorded owner decisions and review rounds; the six `RS0` forks and publication stay owner-only.

**Orchestrator:** `transitions-dispatch-orchestrator` on [#175](https://github.com/banodoco/otto/issues/175).

**Dispatcher:** not yet appointed; the Lead appoints it.

**Reviewer:** fresh S/T per stop

**Board:** [#175](https://github.com/banodoco/otto/issues/175), for `P1`–`P3`.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| includes-project | project:p1-read-model-and-document-spine | included |
| includes-project | project:p2-decision-and-commit-boundary | included |
| includes-project | project:p3-strata-cli-and-pack-composition | included |
| includes-project | project:p4-headless-runtime-and-relay-boundary | included |
| includes-project | project:p5-peripheral-disposition-and-deletion | included |

## Outcome

Deliver Otto 0.6.0-draft as one cohesive package whose Core interprets data and never imports a named consumer, whose strata form a DAG, whose CLI is thin, pack-scoped and **standardized** (one flag convention per synonym cluster, one output emitter, one exit helper, a mechanical flag allowlist), and whose peripherals and cruft are gone. The lane carries the [Technical Philosophy](../../../technical-philosophy.md) from rules on paper to a verified end state: the DAG, the authority map, the deletion ledger and the pin/replay proof all hold. It is complete when the [release's qualification matrix](../../architecture-consolidation.md#qualification-and-handoff) passes on every consumer row and a brand-new non-dev art org stands up from declaration alone with zero workspace Python.

## Projects and order

The lane runs strict order `P1 → P2 → P3 → P4 → P5`. Each project's `plan.md` owns its scope; this brief owns their order and start conditions. A project starts only on the **`R` landing SHA of its predecessor on `main`** (recorded, exact) plus its own `RS0` ruling — never on a mid-project card. `P1-7` is `RS0`-free and may be authorized at `Go` (`P1-0`, the `integrations/issue-channel/` extraction, is **waived/superseded** — owner, 22 December 2026); `P2` and `P3` open instead on the **file-custody release** of the files they touch plus a **`T1` delta re-inventory** re-run. The first row of every project's `tasks.md` waits on that predecessor `R` SHA, matching this table.

| Order | Project | Start condition | Branch | Gate |
| --- | --- | --- | --- | --- |
| 1 | [P1 — read model and document spine](../../../projects/p1-read-model-and-document-spine/plan.md) | RS0-2 ruled; `P1-7` is `RS0`-free and may start at `Go` (`P1-0` is waived/superseded) | `lane/architecture-consolidation-p1` | `RS1` |
| 2 | [P2 — decision and commit boundary](../../../projects/p2-decision-and-commit-boundary/plan.md) | P1 `R` landing SHA on main; file-custody release of `cli.py`/`config.py`/`templates.py`/`builtins.py`/`runtime/launch.py` + `T1` delta re-inventory | `lane/architecture-consolidation-p2` | `RS2` |
| 3 | [P3 — strata, CLI and pack composition](../../../projects/p3-strata-cli-and-pack-composition/plan.md) | P2 `R` landing SHA on main; RS0-4 and RS0-5a ruled; file-custody release + `T1` delta re-inventory | `lane/architecture-consolidation-p3` | `RS3` (+ uncounted `RT1`) |
| 4 | [P4 — headless runtime and relay boundary](../../../projects/p4-headless-runtime-and-relay-boundary/plan.md) | P3 `R` landing SHA on main; RS0-1 ruled | `lane/architecture-consolidation-p4` | `RS4` |
| 5 | [P5 — peripheral disposition and deletion](../../../projects/p5-peripheral-disposition-and-deletion/plan.md) | P4 `R` landing SHA on main; RS0-3, RS0-5a and RS0-5b ruled | `lane/architecture-consolidation-p5` | `RS5` (+ uncounted `RT2`) |

P1 is the only project safe to authorize before the runtime, peripheral and versioning forks are settled: its read model is neutral to RS0-1/RS0-3, and RS0-2 only fixes the declarative scope of P1-4. P1 assumes nothing about RS0-4 or RS0-5. `P1-7` carries no `RS0` gate at all and may run at `Go` (`P1-0` is waived/superseded — owner, 22 December 2026); the dependent `P1-0b`, `P1-4` and `P1-7a` wait on RS0-2 plus the `T1` custody release, and P2/P3 open on a per-file custody release rather than whole-lane completion — exactly as the [release master](../../architecture-consolidation.md#rulings-and-readiness) records.

**P4 decouples into two tracks, and Track X is assigned elsewhere (owner, 23 December 2026).** The owner authorized the `personal-relay` deprecation to start immediately, so P4's relay/controller sunset runs as **Track X** (`P4-5a` → `P4-6b` → `RS4` → `P4-6` → `P4-7` → `P4-7a`) on the [transitions-and-dispatch lane](../../dispatch-mechanism/briefs/transitions-and-dispatch.md), board [#175](https://github.com/banodoco/otto/issues/175), with [#422 `fleet-operations`](../../managed-workers/briefs/fleet-operations.md) supporting deployment and the two-host contention proof. **`P4-5a` is a dependency-isolated leaf** — it edits only `otto/controller/**` and `tests/controller/**`, zero lines of `otto/runtime/**` or `otto/cli.py`, reaching pinned Otto solely through the versioned `otto task pulse` subprocess contract — so Track X does **not** wait on this lane's P3 `R`. **Track Y** (`P4-1` → `P4-2` → `P4-3` → `P4-4` → `P4-5b`) keeps the P3 `R` start condition and stays with this lane. The two tracks converge at `P4-7a`, and **`R` covers both**. The P4 pack's [tasks.md](../../../projects/p4-headless-runtime-and-relay-boundary/tasks.md) remains the single home for the whole DAG.

## Standing rulings

These bind every project in the lane and are read from the [Technical Philosophy](../../../technical-philosophy.md), not restated here.

1. **The nine invariants.** Every task and every review stop tests against the philosophy's [nine invariants](../../../technical-philosophy.md#4-nine-falsifiable-sense-check-invariants) — invariant 9, the *executable-prose floor* (every command resolves against the shipped parser; every rule has one home), is enforced mechanically by the `P1-7` dead-verb/dead-flag lint and coverage ratchet. Lens 0 (`S`) names the future check and its baseline at design time; Lens 5 (`T`) verifies the end state.
2. **Pin-tuple discipline.** No cutover is accepted unless the tuple `(otto_sha, workspace_sha, pack_hashes, state_schema)` is tested: a supported pin works unchanged, or refuses **before** mutating state.
3. **N / S / T division of labour.** `N` reads raw source and returns cited facts; `S` judges plan and sequence; `T` judges taste and deletion. Judgment roles (`S`/`T`) read the candidate diffs and the evidence artifacts; they do **not** crawl the tree — any additional fact lookup routes through `N`.
4. **Subtraction before addition.** Every task names the code that dies. A "no predecessor" claim needs an explicit owner-reviewed note.
5. **One home per rule.** A rule lives in exactly one place; the lane links it, never copies it.
6. **Two-part consumer rule.** A framework card proves **deletability**, never the deletion itself. For any consumer-felt claim it shows the pinned checkout *works unchanged or refuses cleanly* (invariant 8), **and** a throwaway proof branch of the consumer at its pinned SHA, with the superseded code deleted and rewired onto the new seam, passing parity. The actual consumer edit executes as a named **consumer-owned adoption handoff** tracked on the [release master's qualification table](../../architecture-consolidation.md#qualification-and-handoff) — the lane never edits a consumer repository. Cover each consumer separately: `astrid-marketing` v0.5.0 and v0.3.0, `otto/dev`, `astrid-dev`, `2nd-RM`, `personal-relay`, and the new non-dev art org.

7. **Test hygiene.** When any card edits tests, it asserts outcome, reason and effect — keeping exact byte/string assertions only for genuine wire or text contracts — and runs any implicated `os.chdir`/`TZ`/`PATH` test in reversed pairs, verifying restoration on exception.

8. **File-custody release, never lane completion.** No card waits on another lane finishing. A card opens on the **file-custody release** of each file it edits — `cli.py`, `config.py`, `templates.py`, `builtins.py`, `runtime/launch.py` — and on a **Phase 0a delta re-inventory** re-run to the `T1` SHA capturing `broker.py`, `provisioning.py`, `MA-4/5`, `WR-5`, `switching-models` and `ci_unittest_shards.py`. `P1-7` is `RS0`-free and runs at `Go` (`P1-0` is waived/superseded); `P2` and `P3` open on this release plus their own rulings.

## How it runs

Each project is a native Otto pack: `plan.md` (scope), `inputs.md` (decisions and review budget), `tasks.md` (dependencies, routes, proof). The orchestrator deploys a manager per project, in order, and holds each project to its counted `RS<n>` stop and its uncounted `RT<n>` taste sense-check before the next begins. The dispatcher routes cards by the `N`/`X`/`S`/`T` route declared in `tasks.md` and reconciles every grant with its reservation and journal. Reviews run fresh: a stop is done by a reader who wrote none of the work, and the reviewer for `RS<n>` is not the reviewer for `RT<n>`.

Landing order is the project order. A later project builds from Otto main only after its predecessor has landed there. Cross-project waits are resolved by the orchestrator; cross-lane or owner decisions are referred to the Lead.

## File homes and relinking

These artifacts are staged under `refactor-lane/lane-bundle/` and drop into `dev/` unchanged. Links here are repo-relative to the staging tree; on drop-in every link is **rebased for its destination** — the philosophy moves to `dev/technical-philosophy.md` beside `vision.md`, the release master under `dev/releases/`, this brief under `dev/releases/architecture-consolidation/briefs/`, and the project packs under `dev/projects/`. No link may resolve above `dev/technical-philosophy.md`, and external evidence is pinned by its own reference, not by the staging path.

## Owner only

The following are reserved to the owner and are never settled inside the lane:

- **The six forks** `RS0-1 … RS0-5b` in the [release master](../../architecture-consolidation.md#rulings-and-readiness). The lane may recommend; the owner decides.
- **Spend and capacity** beyond the run-start record.
- **Publication** of the release, including the exact Final bytes and the cut.
- **Policy amendments** to `scripts/review-stops.toml` and to the philosophy itself. An amendment needs its own owner-approved pull request, ahead of any records pull request that depends on it, so a candidate can never widen its own coverage.

## Cut line and coordination

The cut line is the integration commit on `main` at which every consumer row in the release matrix resolves. The Lead owns the cut, the cross-lane rulings and the consumer hand-off; the orchestrator owns in-lane coordination and the per-project landings. A consumer is told it may build once the slice it needs has landed on `main`, and is told the exact SHA. No project changes a consumer repository: a framework card proves *deletability* (the pinned checkout works unchanged or refuses cleanly, plus a throwaway proof branch at the pinned SHA with the superseded code deleted passes parity), and the edit itself ships as a named **consumer-owned adoption handoff** recorded on the [release master's qualification table](../../architecture-consolidation.md#qualification-and-handoff). A dated exception defers a claim; it never counts as parity.

## Launch

This brief authorizes nothing. It queues a lane. The launch sequence is:

1. Owner rules `RS0-1 … RS0-5b` — **all six ruled 22 December 2026**, so this step is closed; P1 may be authorized alone.
2. Owner issues the launch message naming the run start; it is recorded in each project's `inputs.md` under **Run start**.
3. The Lead appoints the orchestrator and dispatcher; both acknowledge custody on the board.
4. The orchestrator deploys the P1 manager; the P1 `RS1` stop is scheduled.
