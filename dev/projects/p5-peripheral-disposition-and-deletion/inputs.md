# Inputs — Peripheral disposition and deletion

[Plan](plan.md) · [Tasks](tasks.md)

## Planning evidence

**Scope decision:** Adopt "delete the unclaimed, home the claimed, retire the shims, upstream the shared guidance." Alternatives: (a) keep the peripherals as optional subpackages — rejected, it leaves unearned mass in the distribution; (b) delete every fan-in-0 leaf outright — rejected, a leaf a consumer reaches is homed, not deleted. Proposed for the `S`+`T` convergence; `RS5` is the plan-judgment stop, `RT2` the taste sense-check, pending `RS0-3` and `RS0-5b`.

**Prior art:** Observed in code — weight vs pull and the fan-in-0 leaves (Dossier C §C2/C3); the `compat-shim` (Dossier D §D4); the private reaches on the migrated heads (Dossier A §A6); the 13 shared `guidance.replacements` targets (narrow-facts §2). `issue-channel`'s zero callers (narrow-facts §6) are not in this fork — the owner kept `integrations/issue-channel/` in-repo on 22 December 2026 (the former `P1-0` is waived/superseded), so it is neither retired here nor moved. All unverified until P5-1 re-reads them at the pinned SHA.

**Approach:** Ledger-first deletion. Build the disposition ledger, resolve every caller, then delete. Each deletion names its callers (zero, or each one homed) and a proof. Nothing is deleted that a consumer reaches without homing it, and no owner review is needed to delete dead code (invariant 6).

**Challenge:** `RS5` stress-tests the risk that deletion removes something a consumer needs. The correction: the ledger must show **zero** unresolved callers before a deletion lands, and the consumer matrix must be green after.

**Taste / UX check:** The reader is a brand-new org author. The criterion `T` (owner of `RT2`) will apply: the north-star proof is a **real 10-minute stand-up** for a non-dev org, not a copy of an existing workspace — the measure of the whole release is that a stranger declares an art org and runs it with no Python.

**Proof and limits:** Proof is the verified deletion ledger, zero non-trivial SCCs and zero private reaches on the migrated heads (fresh zero-debt DAG scan), the full consumer matrix, and the timed 0-Python art-org stand-up. Limit: behaviour no consumer exercised stays an open claim, recorded, not passed.

**Review rounds:** `RS5` at most 1 round on route `S` (counted), then `R` at most 1 round on route `S` (counted, post-RS landing verification). `RT2` is an **uncounted** Route `T` taste sense-check (no `counters` cell). Agreed number recorded with the launch.

**Run start:** Pending — no run is authorized. Next: record the owner's start decision, the accountable manager, the branch `lane/architecture-consolidation-p5` at its SHA, and the limits.

## Owner decisions

- [x] **RS0-3 — Peripheral disposition:** do `otto/calibration/**` and `deploy/aws/**` stay in the main package? **Ruled (owner, 22 December 2026): move out** — `deploy/aws` behind a provider port, once custody clears and a named replay replacement lands. Impact: decides what P5-2 may delete or must home. (`integrations/issue-channel/**` is out of this fork — it stays in-repo; the former `P1-0` extraction is waived/superseded, owner 22 December 2026.) Recorded in the [release master](../../releases/architecture-consolidation.md#rulings-and-readiness).
- [x] **RS0-5b — 13 shared guidance targets:** whose body is upstream for each? **Ruled (owner, 22 December 2026): decide each of the 13 targets individually, not a blanket upstream** — the per-target options are astrid-dev's body, otto/dev's body, or a Lead-drafted common base + workspace delta. Impact: decides how P5-5 upstreams them. Recorded in the [release master](../../releases/architecture-consolidation.md#rulings-and-readiness).

## Source identities

| Source | Identity |
| --- | --- |
| `banodoco/otto` framework | `c2667fc1ec7e` (pin as-of 2026-12-20) |
| `astrid-dev` | `8a160af7` (as-of 2026-12-20) |
| `astrid-marketing` main / adoption | `2c444949` / `31249c4d` |
| `2nd-RM` | `6f79e4fb` (as-of 2026-12-20) |
| `personal-relay` | unpinned-loc (as-of 2026-12-20) |

## References

[Technical Philosophy](../../technical-philosophy.md) · Narrow facts · Dossier A · Dossier C · Dossier D · [Release master](../../releases/architecture-consolidation.md) · [Lane brief](../../releases/architecture-consolidation/briefs/architecture-consolidation.md)

## Holistic Surfaces Appendix

**Measured RS0-5b diff artifact** (`surfaces-run/rs0_5b_diff_artifact.json`): 13 shared `guidance.replacements` targets, overridden by **both** `astrid-dev` and `otto dev`; **13/13 bodies divergent, 0 byte-identical**. Body sizes, `astrid-dev` vs `otto/dev`:

- roles — `leader` (`agent/roles/leader.md` 192L vs `dev/agent/roles/leader.md` 30L), `manager` (173 vs 30), `orchestrator` (254 vs 34), `worker` (134 vs 30)
- workstreams — `check-in` (170 vs 40), `green` (157 vs 33), `hand-over` (59 vs 29), `improve` (125 vs 28), `iterate` (63 vs 32), `merge` (75 vs 53), `plan` (152 vs 28), `release-qualification` (117 vs 28), `start-session` (280 vs 34)

Unified diffs run from +9/−39 (`hand-over`) to +13/−259 (`start-session`). A per-target **common-base + workspace-delta** draft for the 13 targets is the concrete input to `RS0-5b`, produced by `P5-5`.

**Surface F — Otto blobs >100 KB & the byte-identical pair.** 30 emitted rows (8 `large_blob` overflow rows reported in Dossier E): **22** tracked blobs >100 KB (incl. `otto/cli.py`, `otto/hosts/base.py`, `otto/health.py`, `tests/test_hosts.py`, `docs/contract.md`) and **1** byte-identical fixture pair — `tests/fixtures/task_dispatch/contract.json` ≡ `dev/projects/task-dispatch-and-flow/evidence/td-1b-fixtures.json` (**241,314 bytes**). Full detail: Dossier E §E5–E6.


**Surface C — narrowed effect sites (the except and write sweep).** 182 rows over `otto/**` + `deploy/aws/**`; the except handlers split **43 `dodge`** (a failure silently swallowed) / 39 `intentional_decision`, and the writes split **40 `record_commit`** / 26 `scratch`, of which **20** are non-atomic `.write_text` record-commits. `P5-3` sweeps the 43 silent `dodge` sites on I/O, JSON, proxy and git/gh paths into explicit errors or refusals, and clears the non-atomic record-commit writes outside `P2`'s scope. Full detail: Dossier E §E3.