# Decision and commit boundary

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-project-p2-decision-and-commit-boundary; sources: release, lane and project records. Do not edit. -->
[Strategy](../../strategy.md) · [Consolidate Otto around one neutral core](../../releases/architecture-consolidation.md) (active) → [architecture-consolidation](../../releases/architecture-consolidation/briefs/architecture-consolidation.md) (active)
<!-- block:delivery-links:end -->

**Project:** p2-decision-and-commit-boundary

**Goal:** Make every state change a planned `ChangeSet` committed once through `application.apply()`, so decisions are pure and the write seam is singular, stale-safe and replay-safe.

**Status:** active

**Owner:** boards-hosts-manager (temporary P2 custody on [#176](https://github.com/banodoco/otto/issues/176) per [#175](https://github.com/banodoco/otto/issues/175)/8032442477)

**Estimate:** TBD

**Waiting on:** owner dated deferral of `R1.1`'s `astrid-dev@8a160af7` dry-plan parity row ([`evidence/r1-1.md`](evidence/r1-1.md)) before closing `P2`. Completed on `main`: `P2-1`–`P2-7`, `RS2-verify-2` (`ACCEPT`), `R` (`HOLD`, `R-1`), and `R1.1` (`[x] MEASURED BLOCKER`, `2nd-RM` proof complete).

## Outcome and scope

**Included:**

- Pure decision: `checks.evaluate()` and `transitions.plan()` are pure — they read P1's read model and return a `ChangeSet`; neither writes.
- One commit authority: `application.apply(change_set, authority, expected_revision)` is the single writer over the persisted records `tasks.md`, `inputs.md` and `plan.md`, with **stale-revision rejection** (the write carries the revision it planned against) and **crash/replay rejection** (a replayed `ChangeSet` is refused, not re-applied). The **three-argument signature is constitutional and unchanged** ([technical philosophy §4](../../technical-philosophy.md)): `authority` is a **resource-scoped permission evidence** value — the permission decision *plus* the independently validated holder and custody generation wherever the resource requires one — not a second positional parameter and not a prose assertion. **Revision identity, authorization, custody and replay identity are four separate facts** and are never collapsed into one another: `expected_revision` names the revision planned against, `authority` carries whether the act is permitted, the holder/generation names who may perform it, and the durable change identity names which `ChangeSet` this is.
- **Separation of the four identities (P2-2).** The write contract keeps **revision, authorization, custody and replay identity apart**: a trusted **policy revision** and a **custody generation** are independently validated where the resource needs custody, an authorization decision is never inferred from possession, and a replay is recognised only by its durable change identity. A permission decision is **permission policy, not authorization by possession**: `otto/permissions.py`'s resolver (a P2 consumer, `SP`-owned) decides *whether* a role may act, and standing-permissions explicitly excludes custody (`SP` plan §"Out of scope"); where custody is required it comes from a holder/generation validated against the trusted base, never from the presence of a local file.
- An explicit **Authority Map** (P2-2 + P2-3) keyed by `(workspace, canonical resource, owned span/key, schema)` — covering **both** the Markdown records (`tasks.md` / `inputs.md` / `plan.md`) **and** board posts — giving one named owner per key, an **atomic revision check at commit**, a **durable change identity** per `ChangeSet`, and a **crash-between-effects / lost-acknowledgement reconciliation** (or a fail-closed stop): invariant 4. The map includes `otto/release_train.py`, the release-gate loader whose `release_train.py:335-339` `ImportError → None` must distinguish three cases — explicitly unselected, selected-but-missing, present-but-broken — where only explicit nonselection may skip and a required gate refuses visibly before any write or publication.
- A single `boards` codec, separated from watch / journal / send; retire the private `_api` and `_board_binding` reaches that Dossier A §A6 records into `otto/effects.py`.
- Fold `health` into checks over board state, so health is a view of the declared checks rather than a second engine.
- A **declarative task lifecycle** in `pack:delivery`, absorbing the seven `*-transition` sections of `astrid-dev`'s `otto_dev.py` — the generic task-row and board-post transitions narrow-facts §3 confirms carry no consumer-specific grammar.

**Not included:** the CLI restructuring (P3), the runtime/relay boundary (P4), peripheral deletion (P5). P2 does not change what the read model reads.

## Existing work and decision

The transition machinery exists (`otto/transitions.py`, `otto/effects.py`) and `astrid-dev` already wires it — but it writes its own guards, routing and board updates, and reaches `otto/effects.py` privates `_api` / `_board_binding`. The smallest sound approach is to **name the commit seam and move the generic lifecycle into a pack**, so the consumer's `otto_dev.py` code dies as a substitution, not a rewrite. Dossier A §A3/A4 gives the sections; narrow-facts §3 proves the rows are generic. `RS2` reviews the boundary before any live write.

## Sequence and readiness

Shortest path: pure decision → single `apply()` with revision/replay rejection and the Authority Map → board codec split → fold health → declarative lifecycle pack → consumer parity → `RS2` → `R`. Details in [tasks.md](tasks.md). P2 is the first project that writes state; it may not take live write authority until `RS2` passes, the Authority Map proof is green, and the dry-plan proof is green on all three consumers.

## Interfaces and handoff

**Consumes:** P1's `workspace.resolve()` / `documents.parse()` / `views.plan()`, and the persisted `tasks.md` / `inputs.md` / `plan.md` resources (narrow-facts §5).

**Produces:** `checks.evaluate()`, `transitions.plan() → ChangeSet`, and `application.apply(change_set, authority, expected_revision)` as the single commit authority; the `boards` codec seam; the Authority Map; `pack:delivery`'s declarative lifecycle. P3 consumes the thin seam when it exports per-noun CLI modules. The write contract states the revision tuple, the durable change identity and the replay/reconciliation refusal, and defines `authority` as **resource-scoped permission evidence** — independently validated policy and custody evidence appropriate to the resource — so no new positional parameter is added and the three-argument `apply` signature is preserved. A P2 consumer reads `otto/permissions.py`'s decisions rather than re-deciding permission, and requires trusted, independently attested evidence (not merely the presence of the module) before any live enforcement.

## Completion

1. `checks.evaluate()` and `transitions.plan()` are pure; the proof is that a plan over unchanged input is byte-identical and touches no file.
2. `application.apply(change_set, authority, expected_revision)` is the only writer for the three record paths **and** for board posts; the proof is the Authority Map (invariant 4): a stale patch is refused before mutation, a replayed `ChangeSet` is refused, competing writers and the same normalized name in different homes are refused, foreign spans are preserved, and a crash between effects or a lost acknowledgement across restart reconciles or fails closed. The proof keeps the four identities separate: **revision** (a stale patch refuses), **authorization** (an expired or revoked grant refuses; a valid permission with the wrong holder refuses), and **custody/replay** (a stale holder/generation and a replayed `ChangeSet` refuse). `authority` carries the trusted policy revision and the validated holder/generation where required, so an ordinary document edit is not forced to acquire a runtime lease.
3. **Two-part deletability + `astrid-dev` adoption handoff.** `otto_dev.py`'s seven `*-transition` sections are replaced by `pack:delivery` declarations running on the **existing `transitions.plan()` engine** — any guard or effect primitive the sections need is built inside P2-5, mapped 1:1 to the section it replaces and reviewed at `RS2` against over-abstraction. `otto/dev`, `astrid-dev` and `2nd-RM` dry-plan parity is proven against their pinned checkouts unchanged; a throwaway proof branch of `astrid-dev` at `8a160af7` with the seven sections deleted passes the same parity; the actual deletion is an `astrid-dev` **adoption handoff** on the [release master](../../releases/architecture-consolidation.md#qualification-and-handoff).
4. `_api` / `_board_binding` are no longer reached; `health` reads declared checks, not a second engine.
5. **Limit:** P2 proves the commit boundary and consumer parity; it does not thin the CLI (P3) or move the runtime (P4). P2-5 runs on the existing `transitions.plan()` engine — it never defers an engine to P3.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| bridges-gap | gap:operational-state-reflects-reality | primary |
| bridges-gap | gap:guards-not-in-the-package | supporting |
