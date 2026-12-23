# Decision and commit boundary

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-project-p2-decision-and-commit-boundary; sources: release, lane and project records. Do not edit. -->
[Strategy](../../strategy.md) · [Consolidate Otto around one neutral core](../../releases/architecture-consolidation.md) (active) → [architecture-consolidation](../../releases/architecture-consolidation/briefs/architecture-consolidation.md) (active)
<!-- block:delivery-links:end -->

**Project:** p2-decision-and-commit-boundary

**Goal:** Make every state change a planned `ChangeSet` committed once through `application.apply()`, so decisions are pure and the write seam is singular, stale-safe and replay-safe.

**Status:** queued

**Owner:** TBD (manager, under the lane orchestrator)

**Estimate:** TBD

**Waiting on:** P1 `R` landing SHA on main (read seams)

## Outcome and scope

**Included:**

- Pure decision: `checks.evaluate()` and `transitions.plan()` are pure — they read P1's read model and return a `ChangeSet`; neither writes.
- One commit authority: `application.apply()` is the single writer over the persisted records `tasks.md`, `inputs.md` and `plan.md`, with **stale-revision rejection** (the write carries the revision it planned against) and **crash/replay rejection** (a replayed `ChangeSet` is refused, not re-applied).
- An explicit **Authority Map** (P2-2 + P2-3) keyed by `(workspace, canonical resource, owned span/key, schema)` — covering **both** the Markdown records (`tasks.md` / `inputs.md` / `plan.md`) **and** board posts — giving one named owner per key, an **atomic revision check at commit**, a **durable change identity** per `ChangeSet`, and a **crash-between-effects / lost-acknowledgement reconciliation** (or a fail-closed stop): invariant 4. The map includes `otto/release_train.py`, the release-gate loader whose `release_train.py:335-339` `ImportError → None` must distinguish three cases — explicitly unselected, selected-but-missing, present-but-broken — where only explicit nonselection may skip and a required gate refuses visibly before any write or publication.
- A single `boards` codec, separated from watch / journal / send; retire the private `_api` and `_board_binding` reaches that Dossier A §A6 records into `otto/effects.py`.
- Fold `health` into checks over board state, so health is a view of the declared checks rather than a second engine.
- A **declarative task lifecycle** in `pack:delivery`, absorbing the seven `*-transition` sections of `astrid-dev`'s `otto_dev.py` — the generic task-row and board-post transitions narrow-facts §3 confirms carry no consumer-specific grammar.

**Not included:** the CLI restructuring (P3), the runtime/relay boundary (P4), peripheral deletion (P5). P2 does not change what the read model reads.

## Existing work and decision

The transition machinery exists (`otto/transitions.py`, `otto/effects.py`) and `astrid-dev` already wires it — but it writes its own guards, routing and board updates, and reaches `otto/effects.py` privates `_api` / `_board_binding`. The smallest sound approach is to **name the commit seam and move the generic lifecycle into a pack**, so the consumer's `otto_dev.py` code dies as a substitution, not a rewrite. Dossier A §A3/A4 gives the sections; narrow-facts §3 proves the rows are generic. `RS2` reviews the boundary before any live write.

## Plan rebase — Chairman audit (23 December 2026)

The Chairman's Opus 5.6 convergence audit returned **NEEDS_REBASE** on P2 ([#174, `7997517381`](https://github.com/banodoco/otto/issues/174#issuecomment-7997517381)); this plan records it before `P2-2` starts:

- **Join authority to commit.** `application.apply()` takes the **permission decision** and the **custody generation** as separate inputs rather than reading either for itself — the permission decision from `otto/permissions.py` once `standing-permissions` SP-1 lands (today `otto/policies.py`). A commit names both, so authority is a caller fact and never inferred inside the writer.
- **Stale paths corrected.** `otto/application.py` **already exists** (P1-4's read-model facade, `describe`): `P2-2` **extends** it and creates no second module. `otto/engine/` **does not exist**: `P2-5`'s primitives land in `otto/transitions.py` and `otto/effects.py`, where the `transitions.plan()` engine already lives.

## Sequence and readiness

Shortest path: pure decision → single `apply()` with revision/replay rejection and the Authority Map → board codec split → fold health → declarative lifecycle pack → consumer parity → `RS2` → `R`. Details in [tasks.md](tasks.md). P2 is the first project that writes state; it may not take live write authority until `RS2` passes, the Authority Map proof is green, and the dry-plan proof is green on all three consumers.

## Interfaces and handoff

**Consumes:** P1's `workspace.resolve()` / `documents.parse()` / `views.plan()`, and the persisted `tasks.md` / `inputs.md` / `plan.md` resources (narrow-facts §5).

**Produces:** `checks.evaluate()`, `transitions.plan() → ChangeSet`, and `application.apply()` as the single commit authority; the `boards` codec seam; the Authority Map; `pack:delivery`'s declarative lifecycle. P3 consumes the thin seam when it exports per-noun CLI modules. The write contract states the revision tuple, the durable change identity and the replay/reconciliation refusal.

## Completion

1. `checks.evaluate()` and `transitions.plan()` are pure; the proof is that a plan over unchanged input is byte-identical and touches no file.
2. `application.apply()` is the only writer for the three record paths **and** for board posts; the proof is the Authority Map (invariant 4): a stale patch is refused before mutation, a replayed `ChangeSet` is refused, competing writers and the same normalized name in different homes are refused, foreign spans are preserved, and a crash between effects or a lost acknowledgement across restart reconciles or fails closed.
3. **Two-part deletability + `astrid-dev` adoption handoff.** `otto_dev.py`'s seven `*-transition` sections are replaced by `pack:delivery` declarations running on the **existing `transitions.plan()` engine** — any guard or effect primitive the sections need is built inside P2-5, mapped 1:1 to the section it replaces and reviewed at `RS2` against over-abstraction. `otto/dev`, `astrid-dev` and `2nd-RM` dry-plan parity is proven against their pinned checkouts unchanged; a throwaway proof branch of `astrid-dev` at `8a160af7` with the seven sections deleted passes the same parity; the actual deletion is an `astrid-dev` **adoption handoff** on the [release master](../../releases/architecture-consolidation.md#qualification-and-handoff).
4. `_api` / `_board_binding` are no longer reached; `health` reads declared checks, not a second engine.
5. **Limit:** P2 proves the commit boundary and consumer parity; it does not thin the CLI (P3) or move the runtime (P4). P2-5 runs on the existing `transitions.plan()` engine — it never defers an engine to P3.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| bridges-gap | gap:operational-state-reflects-reality | primary |
| bridges-gap | gap:guards-not-in-the-package | supporting |
