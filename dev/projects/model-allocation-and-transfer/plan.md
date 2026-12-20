# Model allocation and cross-workspace transfer

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-project-model-allocation-and-transfer; sources: release, lane and project records. Do not edit. -->
[Strategy](../../strategy.md) · [Organisations from Otto](../../releases/organisations.md) (active) → [Runtime and allocation](../../releases/organisations/briefs/runtime-and-allocation.md) (running)
<!-- block:delivery-links:end -->

**Project:** Model allocation and cross-workspace transfer

**Goal:** Replace the static prose model rubric with one declarative, extendable model & task-type inventory (`model-routing.yaml` + optional `model-allocation.yaml`) that feeds both programmatic dispatchers and semantic agent guidance, supports hard pins, soft billing-rail/credit preferences, and project-scoped overrides, always fails closed, and transfers cleanly across workspaces.

**Status:** queued

**Owner:** Unassigned

**Estimate:** ~4–6 days across `MA-C`, `MA-2`–`MA-7b`, `RS1`, and `R` (`MA-1` + `MA-1b` execution-contract hardening and project overrides implemented on [PR #568](https://github.com/banodoco/otto/pull/568)).

**Waiting on:** The [lane launch](../../releases/organisations/briefs/runtime-and-allocation.md) and [PR #568](https://github.com/banodoco/otto/pull/568) are recorded. Follow the [task table](tasks.md) for RS1 and downstream holds, and [inputs](inputs.md#owner-decisions) for decisions.

## Outcome and scope

Six concrete end states define done:

1. **Hard break from static prose rubrics — one declarative source of truth.** `model-routing.yaml` (+ optional colocated `model-allocation.yaml`) replaces the duplicate prose model-family table in `guidance/settings.md` as the single authoritative rubric for both programmatic dispatchers and semantic agent guidance (briefs, role docs, and rendered routing tables read directly from YAML, never maintained twice). Existing `model-routing.yaml` readers (`sync-omp`, legacy permits, vendored readers) keep working without schema breakage.
2. **One frozen decision governs brief, appointment, subprocess invocation, and receipt.** `select_route()` advertises only executors that the target backend can actually invoke; `render_brief()` renders directly from the already-frozen binding rather than re-resolving a bare model string; native `LocalBackend` passes `--model <selected>` explicitly (and refuses incompatible configured commands for frozen CLI rails); and durable appointments preserve the full frozen decision.
3. **Extendable task types + layered project overrides, always failing closed.** Any valid route name beyond `N`/`X`/`S`/`T` (e.g. `video_qa`, `design`, `frontend`) declared in YAML works immediately across local and EC2 dispatchers. Hard rules (`one-shot pin` > `project override` > `workspace override`) refuse on unavailability, and those three hard sources rank exactly as `MA-C`'s ladder does; soft rules (`credit window` > ordered `rail preferences`) skip unavailable/cooled-down rails cleanly and still fail closed if every approved rail is down. A **calibration arm pin** is one of those hard sources — an explicit one-shot pin — and a **frozen permit** is a pre-admitted artifact verified directly, never re-entered into this ladder (`MA-C` Rules L1, A1–A3, P3–P4).
4. **Opt-in, wheel-packaged transfer reaches new and existing workspaces safely.** `otto new`, `otto setup`, and `otto upgrade` ship an inert, neutral example sidecar inside package data (never activating Otto Dev's Codex-first policy by default), preserve local rail edits across upgrades via reviewed previews, and validate workspace `model-allocation.yaml` against workspace `model-routing.yaml` (never operator-home fallback) in `otto check`.
5. **Managed admission and live outcome feedback are trustworthy and fail closed.** A formal contract (`MA-C`, reviewed at `RS1`) defines the versioned frozen admission envelope (`binding` + `selection` + both source hashes, never silently re-selected after admission), an executor-neutral outcome taxonomy distinguishing confirmed exhaustion/substitution from transient 429s/unknowns/ordinary task failures, idempotent terminal fleet collection, and zero silent replay after uncertain execution.
6. **Calibration and downstream consumers integrate across clean boundaries.** Otto calibration preserves hard experimental arm pins and separates `arm_model`, `frozen_selection`, `allocation_sha256`, and independently `observed_model` (`MA-7a`). External adoption in `personal-relay` (`MA-6`) and `astrid-dev` (`MA-7b`) consumes Otto's portable conformance fixture under each consumer's own repository authority, with old/new shadow comparison and tested revert.

**Boundaries & deferred items:**
- No billing-dashboard scrapers or credential-bearing endpoints in YAML; cooldowns are reactive (authoritative observed exhaustion/substitution) or manual (`otto routing pause <billing>`).
- No natural-language parsing subsystem inside Otto core and no second route-authoring CLI (`add-route` / `add-rail` removed after sense-check; use data guide + conformance fixture).
- No automatic mid-turn rail swap or silent replay after execution may have begun.
- Multi-machine shared cooldown storage (e.g. DynamoDB/S3) is deferred until centralized dispatch at the operator/relay controller proves insufficient.
- Cooldowns are global per billing identity while overrides and credit windows are scoped per routing file; workspaces sharing one billing key intentionally share its cooldown (documented and tested so unrelated accounts use distinct billing keys).

## Existing work and decision

**Layer boundaries (`guidance/workstreams/building-on-otto.md`):**
- **Otto core (`otto/runtime/`, `otto/managed_models.py`, `otto/checks.py`, `otto/calibration/`):** Workspace-neutral schema, selection, transactional state, frozen decision/admission/outcome contracts, executor adapter registry (keeping CLI-specific command construction isolated in adapters rather than vendor branches inside generic backends), validation, and calibration provenance.
- **Templates / packaged starter resources (`otto/templates.py`, `pyproject.toml`):** Neutral, inert, opt-in `model-allocation.yaml` example and reviewed `setup`/`upgrade` preview mechanics.
- **Workspaces & downstream consumers (`dev/model-allocation.yaml`, `personal-relay`, `astrid-dev`):** Local rail policy (such as Otto Dev's `codex-astra` → AWS Bedrock spillover), consumer admission verifiers, and consumer-authorized adoption releases.

**Baseline & prior art:** [PR #568](https://github.com/banodoco/otto/pull/568) (`feat/routing-rails`, commit `30057b8`) implemented the initial MA-1 sidecar engine (`otto/runtime/allocation.py`), `dev/model-allocation.yaml`, initial `launch.py` integration, and `otto routing` CLI. An independent `plan_judgment` sense-check on 19 December 2026 (GPT-6.3 Astra against `guidance/workstreams/sense-check.md` and `building-on-otto.md`) returned **HOLD** with 8 blocking and 3 non-blocking findings — surfacing concrete execution-contract gaps in PR #568 (`render_brief()` re-lookup, advertised-vs-executable CLI adapters, bare `omp` fallback), the difference between hashing YAML vs. freezing an admitted decision, wheel packaging for `MA-2`, `ExecBackend` output capture for `MA-5`, calibration provenance separation (`MA-7a`), and consumer-ownership splits (`MA-6`, `MA-7b`). Every finding and its disposition is recorded in [inputs.md](inputs.md#planning-evidence).

## Sequence and readiness

```text
PR #568 merged (MA-1 + MA-1b execution contract & project-scoped overrides)
  ├── MA-2  (N) Packaged opt-in transfer (new/setup/upgrade) + workspace-local allocation-valid check
  ├── MA-3  (N) Hard-break prose rubric retirement in guidance/settings.md + YAML-rendered semantic guidance + @video_qa conformance fixture
  └── MA-C  (S) Frozen execution / managed-admission / outcome / calibration provenance contract
        ├── MA-4  (X) Managed permit producer + verifier qualification
        └── MA-5  (X) Local structured outcome capture + idempotent fleet collector
              └── RS1 (review, max 1 round) Contract & runtime verification gate
                    ├── MA-6  (X) Personal Relay integration (separate repo authority)
                    ├── MA-7a (X) Otto calibration provenance & hard-pin separation
                    └── MA-7b (X) Astrid Dev qualification & consumer-owned adoption handoff
                          └── R (review, max 1 round) Final cross-consumer completion review
```

Independent work that can run immediately once PR #568 merges without waiting on downstream repo owners: `MA-2`, `MA-3`, `MA-C`, and recorded sanitized fixtures for `MA-5`. Work that must wait on explicit owner/consumer decisions: `MA-4` verifier wiring (until Astrid's admission verifier source identity is confirmed), `MA-6` (Relay packaging & owner sign-off), and `MA-7b` (Astrid release authority). See [tasks.md](tasks.md) for full scopes, routes, symbol lists, and focused proofs. Recording this plan does not authorize implementation beyond already-opened PR #568.

## Interfaces and handoff

- **Consumes:** `otto/runtime/routing.py` (`load_routing`, `resolve_route`, `parse_routing_yaml`, `sync_omp_config`, `routing["sha256"]`), `otto/runtime/allocation.py` (`select_route`, `record_outcome`, `status_report`, `allocation["sha256"]` from PR #568), `otto/runtime/brief.py` (`render_brief`), `otto/runtime/launch.py` (`launch_role`, `LocalBackend`, `ExecBackend`, `_deliver`), `otto/managed_models.py` (`permit_fragment`), `otto/checks.py`, `otto/templates.py`, `otto/calibration/`, `personal-relay/otto_tools/{aws_tick.py,brief.py}`, `personal-relay/relay/{fleet.py,lanes.py}`, and `astrid-dev` admission/dispatch surfaces.
- **Produces:** End-to-end frozen execution & admission envelope (`binding` + `selection` + `routing_sha256` + `allocation_sha256`), wheel-packaged opt-in starter sidecar + `allocation-valid` check, portable conformance fixture, authoritative outcome classifier + idempotent fleet collector, calibration provenance separation, and consumer handoffs for `personal-relay` and `astrid-dev`.
- **Compatibility boundary:** Canonical route bindings from `routing.resolve_route()` retain their exact 10-field shape (`tests/test_model_routing.py`). Legacy permits without `allocation_sha256` never silently consult a later-added sidecar. Allocation-aware consumers read `{binding, selection}` explicitly.

## Completion

1. **Execution agreement (`MA-1b`):** Across `video_qa`, read-only independent `review`, an installed-but-unsupported CLI binary, a configured local command override, and native fallback, the logical route, rendered brief, durable appointment, actual subprocess argv, and receipt agree on one frozen decision (or refuse cleanly).
2. **Wheel-installed opt-in transfer (`MA-2`, `MA-3`):** From an installed wheel in a disposable workspace, `otto new`, `otto setup`, and `otto upgrade` supply an inert opt-in example without activating Otto Dev policy, preserve custom rail edits across upgrades, pass `otto check` (and fail on a misspelled preference route using workspace files only), and prove `@video_qa` stays on its OMP-valid canonical selector in `sync-omp`.
3. **Frozen admission (`MA-C`, `MA-4`, `RS1`):** Mismatched `allocation_sha256`, tampered frozen decisions, late cooldown/window drift after admission, and target mismatches are refused without silent reselection; legacy permits without `allocation_sha256` retain their original oracle and behavior.
4. **Trustworthy live feedback (`MA-5`, `RS1`):** Recorded sanitized fixtures prove confirmed exhaustion and confirmed substitution cool down only the affected billing identity (idempotently across repeated fleet polls), while unknown model identity, unclassified transient 429s, prompt-injected text, and ordinary task failures never cool down the rail; uncertain post-start failures never silently replay.
5. **Calibration & consumer separation (`MA-6`, `MA-7a`, `MA-7b`, `R`):** Calibration hard pins stay hard and distinguish `arm_model`, `frozen_selection`, and independently `observed_model`; `personal-relay` and `astrid-dev` pass the shared conformance fixture with shadow comparison and tested revert under each repository's own authority.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| bridges-gap | gap:operational-state-reflects-reality | primary |
| bridges-gap | gap:workspaces-carry-generic-code | supporting |
| bridges-gap | gap:new-organisation-needs-a-copy | supporting |
