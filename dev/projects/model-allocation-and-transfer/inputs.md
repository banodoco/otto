# Inputs — Model allocation and cross-workspace transfer

[Plan](plan.md) · [Tasks](tasks.md)

## Planning evidence

**Scope decision:** Pending — Owner requested on 19 December 2026 to prefer free weekly Codex allocation before AWS Bedrock spillover, support flexible credit windows / spoken overrides / newly invented task types, and establish an Otto Dev project for cross-workspace transfer. The [initial engine](https://github.com/banodoco/otto/pull/568) has merged. See the [owner decisions](#owner-decisions) for open items.

**Prior art:** Inspected `otto/runtime/routing.py` (1104 lines, `_MAX_DEPTH=2` YAML subset, closed `ROUTE_FIELDS`, exact 10-field canonical binding contract), `otto/runtime/brief.py` (`render_brief`), `otto/runtime/launch.py` (`ExecBackend`, `LocalBackend`, `_deliver`, `launch_role`), `otto/managed_models.py` (`permit_fragment`), `otto/templates.py` (`workspace_files`), `otto/checks.py`, `otto/calibration/{controller.py,cli.py,models.py,providers.py}`, `pyproject.toml`, `deploy/aws/driver/ec2_cli.py`, `personal-relay/relay/{otto_routing.py,fleet.py,lanes.py}`, `personal-relay/otto_tools/{aws_tick.py,brief.py}`, and `personal-relay/tests/test_relay.py`. Negative findings: (a) changing `model:` in `model-routing.yaml` breaks `sync-omp`, `ShippedDocumentsTests`, and `personal-relay`'s closed-key vendored reader; (b) `examples/model-allocation.yaml` is not packaged in wheel data (`pyproject.toml`); (c) `ExecBackend.deliver()` discards stdout on success and keeps only 1 error line on failure; (d) `otto/calibration/cli.py` currently passes `arm_model` as `observed_model`; (e) Astrid's downstream `routing_sha256`/`managed_profile` admission verifier file was not present in the inspected local Astrid checkout and must be identified before `MA-4` verifier wiring.

**Approach:** Keep `model-routing.yaml` untouched and add the optional colocated `model-allocation.yaml` sidecar + local transactional `~/.local/state/otto-routing/state.json` + frozen `{binding, selection}` execution/admission contract + wheel-packaged opt-in starter example + isolated executor adapters + clean consumer handoffs. Rejected alternatives: (a) in-place `fallback:` key in `model-routing.yaml` (breaks static readers and exact binding tests); (b) new route-authoring CLI verbs `add-route`/`add-rail` (redundant with pure YAML editing); (c) auto-enrolling every new workspace into Otto Dev's Codex-first policy (violates `building-on-otto.md` workspace layer boundary).

**Challenge:** Two independent read-only GPT-6.3 Astra (`plan_judgment`) sense-checks have been performed:
1. **Pre-PR #568 schema sense-check (19 December 2026):** Returned HOLD on the initial in-place `fallback:` blueprint with 8 blocking findings. Findings 1–7 guided PR #568's sidecar architecture (`30057b8`), while managed permit pinning (part of finding 8) remained deferred to this project.
2. **PR #569 project sense-check against Otto rubric (`guidance/workstreams/sense-check.md`, `building-on-otto.md`, `plan.md`, `settings.md`, 19 December 2026):** Returned **HOLD** with 8 blocking and 3 non-blocking findings. All 11 dispositions applied in this revised draft:
   - **F1 [BLOCKING — Accepted]:** Added `MA-1b` prerequisite to close PR #568 execution-contract gaps (adapter capability registry so only deliverable executors are advertised, `render_brief()` consuming the frozen binding directly without re-lookup, explicit native `--model` enforcement or incompatible-command refusal, and durable decision link on appointments).
   - **F2 [BLOCKING — Accepted]:** Added `S`-route contract card `MA-C` before `MA-4` to freeze the full admitted decision (never silently reselecting on late cooldown/window drift), preserve legacy permit behavior, and record Astrid's admission verifier location as an explicit open source-identity wait.
   - **F3 [BLOCKING — Accepted]:** Re-scoped `MA-2` to ship a neutral, inert, opt-in example via wheel package data (`pyproject.toml` + `otto/templates.py`), reuse `preview_setup()`/`apply_setup()`, validate strictly against workspace files (never operator-home fallback), cross-check `preferences` keys against `routing["routes"]`, and prove wheel-installed `new`/`setup`/`upgrade` + revert.
   - **F4 [BLOCKING — Accepted]:** Re-scoped `MA-5` (under `MA-C`) to preserve structured output in executor adapters, define a neutral outcome taxonomy (distinguishing confirmed exhaustion/substitution from unclassified 429s, unknowns, prompt injection, and ordinary failures), enforce idempotent terminal fleet collection by job ID, and prohibit replay after uncertain post-start execution.
   - **F5 [BLOCKING — Accepted]:** Fixed `personal-relay` paths (`personal-relay/otto_tools/{aws_tick.py,brief.py}`), separated Otto conformance fixtures from consumer-owned adoption, and split `MA-7` into Otto calibration (`MA-7a`) vs. Astrid qualification/adoption (`MA-7b`, consumer release authority) with shadow comparison and tested revert.
   - **F6 [BLOCKING — Accepted]:** Separated `arm_model`, `frozen_selection`, and independently `observed_model` in `MA-C`/`MA-7a` so calibration preserves hard experimental pins and never misattributes spillover or requested config as observed execution.
   - **F7 [BLOCKING — Accepted]:** Added **`RS1`** (1 round, independent `review`) after `MA-C`/`MA-4`/`MA-5` and retained **`R`** (1 round, independent `review`) at project close; corrected historical challenge record so deferred work is not overstated as resolved.
   - **F8 [BLOCKING — Accepted]:** Replaced nonexistent `tests/test_calibration_cli.py` with verified paths (`tests/test_calibration_cli_ec2.py`, `tests/aws/test_ec2_fleet_transport.py`, `tests/test_setup.py`, `tests/test_starter*.py`, etc.), added exact symbol scopes, pinned existing compatibility oracles, and fixed the DAG (removing the false `MA-7 → MA-6` dependency).
   - **F9 [NON-BLOCKING — Accepted]:** Upgraded the new cross-system contract card (`MA-C`) to `S` and trimmed routine wiring/docs cards to `N`.
   - **F10 [NON-BLOCKING — Accepted]:** Added the required **Taste / UX check** line below, updated **Source identities**, and added missing owner-decision checkboxes.
   - **F11 [NON-BLOCKING — Accepted]:** Tightened terminology (`pause` takes billing identity, route names obey key/reserved syntax, `allocation["sha256"]` is document metadata, `sync-omp` isolation tested with an agent actively pinning `@video_qa`, prior 428/428 and 109/109 counts attributed specifically to PR #568).

**Taste / UX check:** Technical architecture is checked on `plan_judgment` (Astra, completed 19 December 2026 above). For user-visible operator surfaces (`otto routing` CLI output/refusal wording, `setup`/`upgrade` preview copy, and `model-allocation.yaml` inert example + custom-route guide in `MA-2`/`MA-3`), schedule one read-only taste check on route `T` (`opus-taste`) verifying an operator can tell hard override, soft preference, temporary cooldown, and canonical fallback apart — and how to undo each — within 10 seconds. Taste never judges admission correctness or consumes `RS1`/`R`.

**Proof and limits:** Attributed baseline evidence on PR #568 (`30057b8`): `428/428` Otto targeted tests + `109/109` `personal-relay/tests/test_relay.py` + live `otto routing status --target local|ec2` against `~/.omp/agent/model-allocation.yaml`. That baseline does NOT prove the `MA-1b`–`MA-7b` joins; focused proofs per card are listed in [tasks.md](tasks.md). Limit: live ChatGPT weekly quota exhaustion is verified via recorded sanitized fixtures in CI and an optional bounded live rehearsal under explicit operator authority.

**Review rounds:** Recommended allowance (awaiting owner approval): **`RS1` = 1 round** (independent `review` route after `MA-C`, `MA-4`, and `MA-5` to protect `MA-6`/`MA-7a`/`MA-7b` from a flawed admission, execution, or outcome contract) + **`R` = 1 round** (independent `review` route at final cross-consumer completion). Neither prior planning sense-check consumes a delivery review round.

**Run start:** The [19 December lane decision](../../releases/organisations/briefs/runtime-and-allocation.md) supersedes the initial launch wait. Check the [task table](tasks.md) and current dispatcher before any new assignment.
**Contract (MA-C):** Authored — the versioned frozen execution, managed-admission, outcome and calibration-provenance contract is [`contract.md`](contract.md), prepared on `runtime-and-allocation/ma-c` from `main@d0eb377` (Otto `d0eb3775714513accd155825ba89aaab6acbc8ee`). It fixes the ten-key canonical binding, the frozen `{binding, selection}` envelope with both hashes, the permit legacy/aggregate rule, the six-rung resolution ladder and its hardness, global-per-billing-identity cooldown scoping, the outcome taxonomy, and the `arm_model`/`frozen_selection`/`observed_model` split; it adopts the recommended option for the two open `MA-C` owner decisions below pending the owner's tick and the `RS1` review. It is a design candidate: no implementation, merge, pin or release.

## Owner decisions

- [x] **Core sidecar architecture (19 December 2026):** Keep `model-routing.yaml` unchanged; use optional colocated `model-allocation.yaml` + local `state.json` + `otto routing` CLI; configure Codex-first (`codex-astra` → AWS Bedrock spillover) for `S`, `review`, `plan_judgment`, and `advisor` on `dev/` and `~/.omp/agent/`. Evidence: owner directive + [PR #568](https://github.com/banodoco/otto/pull/568).
- [ ] **Generic workspace enrollment (`MA-2`):** Ship an inert, neutral, wheel-packaged `model-allocation.yaml` example activated only by explicit workspace choice (recommended), vs. auto-activating a default rail policy in `otto new`?
- [ ] **Frozen permit semantics (`MA-C` / `MA-4`):** Freeze one complete admitted decision (`binding` + `selection` + both hashes) and refuse on late unavailability without silent reselection (recommended), vs. permitting dynamic reselection within approved rails after admission?
- [ ] **Calibration pinning (`MA-C` / `MA-7a`):** Keep explicit experimental arm pins hard and invalidate/flag any substituted trial rather than silently filing spillover under the original arm (recommended)?
- [x] **Hard-break rubric cutover & project-scoped overrides (19 December 2026):** Owner explicitly approved a hard break replacing the duplicate static prose model-family rubric in `guidance/settings.md` with YAML-driven programmatic + semantic routing, adding project-scoped overrides (`--project <slug>`) above workspace overrides in the hard-pin ladder, and folding `MA-1b` execution-contract fixes directly into [PR #568](https://github.com/banodoco/otto/pull/568). Evidence: owner directive in session.
- [ ] **Personal Relay dependency strategy (`MA-6`):** Import installed `otto.runtime` in `personal-relay` if compatible with deployment constraints (recommended), vs. maintaining a vendored `otto_allocation.py` with pinned SHA-256 and packaged-fallback proof?
- [ ] **Release placement & Astrid authority (`MA-7b`):** Keep Otto's transfer & qualification cards (`MA-C`, `MA-2`–`MA-5`, `MA-7a`) as a standalone project and hand `MA-7b` adoption to Astrid's own release authority (recommended)?
- [ ] **Review allowance confirmation:** Approve the recommended `RS1` (max 1 round) + `R` (max 1 round) independent `review` stops and the narrow `T` (`opus-taste`) UX check for `MA-2`/`MA-3`?

## Source identities

- **Otto `main` base at project creation:** `banodoco/otto` commit `12710d1` (19 December 2026).
- **MA-C contract base:** `banodoco/otto` commit `d0eb3775714513accd155825ba89aaab6acbc8ee` (`main`, 20 December 2026); branch `runtime-and-allocation/ma-c`.
- **MA-1 baseline PR:** `banodoco/otto` [PR #568](https://github.com/banodoco/otto/pull/568) (`feat/routing-rails`, commit `30057b8`).
- **Local operator config (untracked, machine-local):** `~/.omp/agent/model-routing.yaml` + `~/.omp/agent/model-allocation.yaml`.
- **Personal Relay inspected targets (`MA-6`, separate repo — record exact commit SHA before start):** `personal-relay/relay/{otto_routing.py,fleet.py,lanes.py}`, `personal-relay/otto_tools/{aws_tick.py,brief.py}`, `personal-relay/tests/test_relay.py`.
- **Astrid Dev admission verifier (`MA-4` / `MA-7b`, separate repo — unresolved source identity):** Pending identification of exact repository revision, admission verifier module, and dispatch test suite before `MA-4` verifier wiring or `MA-7b` start.

## References

- [MA-C — frozen execution, managed-admission, outcome and calibration-provenance contract](contract.md)

- [PR #568 — Add billing-rail allocation sidecar, Codex-first preference, and otto routing CLI](https://github.com/banodoco/otto/pull/568)
- [Model calibration log & recommended routing matrix (`banodoco/otto#533`)](https://github.com/banodoco/otto/issues/533)
- [Build on Otto layer boundary](../../../guidance/workstreams/building-on-otto.md)
- [Sense-check procedure](../../../guidance/workstreams/sense-check.md)
- [Gap: Operational state reflects reality](../../gaps/operational-state-reflects-reality.md)
- [Gap: Workspaces carry generic code](../../gaps/workspaces-carry-generic-code.md)
- [Gap: New organisation needs a copy](../../gaps/new-organisation-needs-a-copy.md)

## Review

**`RS1` (frozen execution, admission and outcome contract), round 1 of 1 — HOLD** ([#590/7901248304](https://github.com/banodoco/otto/issues/590#issuecomment-7901248304)). Independent read-only verdict on `main@adece1f`; five blocking findings, all in the frozen contract ([contract.md](contract.md)) and its `otto/runtime/launch.py` / `otto/runtime/allocation.py` implementation:

1. **[BLOCKING — O3] Post-start replay.** `otto/runtime/launch.py` treats every nonzero exit as a retryable refusal, so a fleet driver killed after submission but before returning its receipt can trigger a second, local execution. Required: prove a post-submit signal or a lost acknowledgement yields `uncertain_after_start` and exactly one invocation, reserving fallback for proven non-starts.
2. **[BLOCKING — N08] Target check uses the original backend.** A native EC2 decision can run locally when no instance is configured, then the appointment's original backend is checked at claim. Required: prove mismatched execution targets refuse before spawning, even with fallback allowed.
3. **[BLOCKING — P02] Configured argv bypasses the freeze.** Any same-binary Codex command or explicit native command is accepted unchanged, so `codex exec --model other` can override the admitted model and drop the JSON protocol and read-only sandbox. Required: prove the actual argv preserves the frozen settings or refuses before execution, for both transports.
4. **[BLOCKING — O1] Unknown identity can pause billing.** Literal `"unknown"` is accepted as a model and treated as substitution against a concrete request. Required: prove the contract's unknown sentinel and a missing identity both produce `unknown` without cooldown.
5. **[BLOCKING] Late-drift requirements conflict.** [plan.md](plan.md) requires refusal; [contract.md](contract.md) allows execution unchanged. Required: reconcile the authoritative rule and demonstrate both late changes at claim without reselection.

`MA-6`, `MA-7a` and `MA-7b` remain gated pending disposition of these findings, which are defects against the merged cards' own focused proof, not new scope. The single reserved `RS1` round is spent.
