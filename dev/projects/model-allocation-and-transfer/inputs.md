# Inputs — Model allocation and cross-workspace transfer

[Plan](plan.md) · [Tasks](tasks.md)

## Planning evidence

**Scope decision:** Pending — Owner requested on 19 December 2026 to bias Codex-backed routes toward free weekly Codex allocation before AWS Bedrock spillover, support flexible credit windows / spoken overrides / newly invented task types, and create an Otto Dev project for full cross-workspace transfer. PR #568 implements the MA-1 core engine and live settings; MA-2 through MA-7 await owner sign-off on priority and the open decisions below.

**Prior art:** Inspected `otto/runtime/routing.py` (1104 lines, `_MAX_DEPTH=2` YAML subset, closed `ROUTE_FIELDS`, exact 10-field binding contract pinned by `tests/test_model_routing.py`), `otto/runtime/brief.py`, `otto/runtime/launch.py`, `otto/managed_models.py`, `deploy/aws/driver/ec2_cli.py`, `personal-relay/relay/otto_routing.py` (vendored copy with pinned SHA-256 in `personal-relay/tests/test_relay.py`), and `astrid-dev` permit dispatch. Negative finding: putting `codex/*` directly as `model:` in `model-routing.yaml` breaks `sync-omp`, `ShippedDocumentsTests`, and `personal-relay`'s closed-key reader; putting dynamic state in git-tracked YAML corrupts `routing_sha256` permit pinning.

**Approach:** Colocated optional sidecar `model-allocation.yaml` (reusing `parse_routing_yaml`, zero vendor literals in core, own `allocation_sha256`) + local transactional state (`~/.local/state/otto-routing/state.json`) + pre-render freeze in dispatchers + `otto routing` operator CLI. Rejected alternatives: (a) extending `model-routing.yaml` in place with `fallback:` (breaks vendored `personal-relay` reader and exact `REQUIRED_FIELDS` tests); (b) hardcoding Codex/AWS rules in Python dispatchers (violates Otto's routing-as-data invariant and breaks when new task types or credit promos appear).

**Challenge:** Independent read-only sense-check performed by GPT-6.3 Astra (`aws/us.openai.gpt-6.3-astra`) on 19 December 2026 before MA-1 implementation. Astra issued HOLD on the initial in-place `fallback:` blueprint with 8 blocking findings (all resolved in PR #568's sidecar design): (1) `transport: cli` had no real executor and broke `sync-omp`; (2) `ShippedDocumentsTests` asserts exact 10-field bindings; (3) fallback candidates need explicit `executor` + `billing` identity; (4) alias substitution must preserve `read_only`/`independent`/`delegate_to`; (5) selection must freeze before `render_brief()` and `Appointment` creation; (6) reactive cooldowns need an explicit `record_outcome()` path that treats unknown identity as non-accusatory; (7) pins (explicit/owner override) must fail closed while preferences (windows/rails) skip cleanly; (8) `personal-relay` rejects unknown YAML keys in `model-routing.yaml` and managed permits require `allocation_sha256` alongside `routing_sha256`.

**Proof and limits:** MA-1 verified with `428/428` Otto unit tests + `109/109` `personal-relay` tests + live `otto routing status --target local|ec2` against `~/.omp/agent/model-allocation.yaml`. Remaining proofs for MA-2 through MA-7 are specified per task in [tasks.md](tasks.md). Limit: live Codex CLI execution against real ChatGPT weekly quota exhaustion requires a live rehearsal or recorded fixture and cannot be forced inside offline CI.

**Review rounds:** Recommended: **1 independent completion review round (`R`)** at the end before closing, because MA-4 (permit pinning), MA-5 (live outcome parsing), and MA-6/MA-7 (cross-repo transfer into `personal-relay` and `astrid-dev`) touch trust boundaries and cross-repository contracts. No intermediate `RS` stop needed because Astra already sense-checked the core schema and contract before MA-1. Pending owner confirmation.

**Run start:** Pending — MA-1 is open as [PR #568](https://github.com/banodoco/otto/pull/568). MA-2 through MA-7 are queued and not yet authorized for lane execution.

## Owner decisions

- [x] **Core allocation architecture (19 December 2026):** Use the colocated optional `model-allocation.yaml` sidecar + local `state.json` + `otto routing` CLI (keeping `model-routing.yaml` untouched and backwards-compatible) and configure Codex-first (`codex-astra` → AWS Bedrock spillover) for `S`, `review`, `plan_judgment`, and `advisor` on `dev/` and `~/.omp/agent/`. Evidence: owner directive in session + [PR #568](https://github.com/banodoco/otto/pull/568).
- [ ] **Transfer scope & release placement:** Keep MA-2 through MA-7 as a standalone queued follow-up project, or attach MA-2/MA-4/MA-5 to the `managed-workers` / `organisations` release lanes? Recommendation: land MA-2 + MA-3 + MA-5 immediately after PR #568 merges so new workspaces and live Codex cooldowns work right away, then run MA-4/MA-6/MA-7 alongside managed-workers/Astrid adoption.
- [ ] **Personal Relay packaging (`MA-6`):** Continue vendoring `otto_allocation.py` alongside `otto_routing.py` (with pinned SHA-256 test) or switch `personal-relay` to import `otto.runtime` directly as an installed dependency? Recommendation: vendor with pinned SHA-256 if `personal-relay` must stay zero-install; otherwise import installed `otto` to eliminate copy drift.
- [ ] **Review rounds confirmation:** Confirm the recommended 1 independent final review round (`R`) for MA-2 through MA-7.

## Source identities

- **Otto `main` base at project creation:** `banodoco/otto` commit `12710d1` (19 December 2026).
- **MA-1 implementation PR:** `banodoco/otto` [PR #568](https://github.com/banodoco/otto/pull/568) (`feat/routing-rails`, commit `30057b8`).
- **Operator active config:** `~/.omp/agent/model-routing.yaml` + `~/.omp/agent/model-allocation.yaml` (local machine only, never committed).
- **Downstream consumers targeted by MA-6 and MA-7:** `personal-relay` (`relay/otto_routing.py`, `relay/fleet.py`, `relay/lanes.py`, `relay/aws_tick.py`) and `banodoco/astrid-dev` (managed dispatch & calibration).

## References

- [PR #568 — Add billing-rail allocation sidecar, Codex-first preference, and otto routing CLI](https://github.com/banodoco/otto/pull/568)
- [Model calibration log & recommended routing matrix (`banodoco/otto#533`)](https://github.com/banodoco/otto/issues/533)
- [Gap: Operational state reflects reality](../../gaps/operational-state-reflects-reality.md)
- [Gap: Workspaces carry generic code](../../gaps/workspaces-carry-generic-code.md)
- [Gap: New organisation needs a copy](../../gaps/new-organisation-needs-a-copy.md)
