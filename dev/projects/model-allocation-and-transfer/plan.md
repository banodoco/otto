# Model allocation and cross-workspace transfer

**Project:** Model allocation and cross-workspace transfer

**Goal:** Every Otto workspace, orchestrator dispatcher, and fleet runner can express billing-rail preferences, time-boxed credit windows, reactive quota cooldowns, and spoken owner overrides purely in data — for both standard (`N`/`X`/`S`/`T`) and newly invented task types — and transfer the mechanism cleanly across workspaces without breaking static `model-routing.yaml` consumers.

**Status:** queued

**Owner:** Unassigned

**Estimate:** ~4–6 days across MA-2 through MA-7 (MA-1 core engine & CLI already implemented on PR #568).

**Waiting on:** Merge of [PR #568](https://github.com/banodoco/otto/pull/568) (`feat/routing-rails`, implementing MA-1) and owner greenlight on scope and open decisions in [inputs.md](inputs.md#owner-decisions). Outside the [current release order](../../releases/README.md#release-order).

## Outcome and scope

Six concrete end states define done:

1. **Static routing stays 100% backwards-compatible.** `model-routing.yaml` remains the deterministic, OMP-valid canonical routing table (`sync-omp`, `otto check`, frozen permits, and legacy readers never break). Dynamic billing rails live in an optional colocated sidecar (`model-allocation.yaml`) with its own `allocation_sha256`, and ephemeral state lives locally in `~/.local/state/otto-routing/state.json`.
2. **Any newly invented task type works out of the box with zero Python edits.** Adding a new task type (e.g. `design`, `video_qa`, `frontend`, `migration`) requires only declaring the route in `model-routing.yaml` and (optionally) listing ordered rails under `preferences:` in `model-allocation.yaml`. `otto routing override`, `prefer`, `pause`, `status`, and `launch_role` automatically honor any route name declared in the workspace.
3. **One clean transfer mechanism reaches every new and existing workspace.** `otto new` / `otto setup` / `otto upgrade` transfer the optional `model-allocation.yaml` template without overwriting local workspace rail choices; `otto check` validates route-to-allocation integrity (`allocation-valid`) so stale or misspelled preference entries fail fast.
4. **Live execution closes the quota/downgrade loop automatically.** `LocalBackend` (parsing `codex exec --json` and other CLI executors) and fleet outcome collectors call `allocation.record_outcome()` automatically on confirmed quota exhaustion or confirmed silent model downgrade — cooling down only the affected billing rail and never false-penalizing unknown identity or ordinary task failures.
5. **Managed permits stay hash-pinned and fail closed.** Permits record `allocation_sha256` alongside `routing_sha256` when an allocation sidecar is active and freeze the selected binding before admission; existing permits without `allocation_sha256` keep their exact frozen behavior.
6. **Personal Relay, Astrid Dev, and `otto calibrate` share one allocation seam.** Relay dispatchers (`fleet.py`, `lanes.py`, `aws_tick.py`, `brief.py`), Astrid's dispatcher, and `otto calibrate` consume the frozen `{binding, selection}` envelope rather than duplicating provider or transport tables.

**Boundaries & deferred items:**
- No billing-dashboard scrapers or credential-bearing endpoints in YAML; cooldowns are reactive (observed quota/downgrade) or manual (`otto routing pause`).
- No natural-language parsing subsystem inside Otto core; spoken owner instructions map directly onto existing structured `otto routing` commands and one-shot `--model` pins.
- No automatic mid-turn rail swap or silent replay after a partial run; allocation freezes once before brief rendering and appointment creation.
- Multi-machine fleet-wide shared cooldown sync (e.g. DynamoDB/S3 state) is deferred until centralized dispatch at the operator/relay controller proves insufficient.

## Existing work and decision

The core allocation architecture (MA-1) was designed from a cross-repo audit of Otto, `personal-relay`, and `astrid-dev`, independently sense-checked by GPT-6.3 Astra (catching the `sync-omp` / `transport: cli` trap, exact 10-key binding invariance, route-constraint preservation, pre-render freeze ordering, and pinned `personal-relay` SHA-256), and implemented in [PR #568](https://github.com/banodoco/otto/pull/568):

- `otto/runtime/allocation.py`: stdlib-only sidecar loader (`model-allocation.yaml`), atomic `fcntl.flock` state store (`~/.local/state/otto-routing/state.json`), strict 5-level pins-vs-preferences `select_route()`, `record_outcome()`, and `status_report()`.
- `dev/model-allocation.yaml` & `examples/model-allocation.yaml`: Codex-first `codex-astra` rail (`gpt-6.3-astra`, `transport: cli`, `executor: codex`, `billing: codex-subscription`) for `S`, `review`, `plan_judgment`, and `advisor`, spilling automatically to canonical AWS Bedrock (`aws/us.openai.gpt-6.3-astra`) on `ec2` or cooldown.
- `otto/runtime/launch.py`: pre-render freeze in `launch_role()`, real `codex exec` CLI command builder in `LocalBackend`, and incompatible-fallback refusal in `_deliver()`.
- `otto/cli.py`: `otto routing {status, override, prefer, pause, resume, clear, record-outcome}`.

Full prior-art trace, Astra's sense-check findings, and open owner decisions are recorded in [inputs.md](inputs.md#planning-evidence).

## Sequence and readiness

Shortest path once PR #568 merges:

- **Parallel wave 1 (after MA-1 merges):**
  - **MA-2** (`N`): Template transfer (`otto new` / `otto upgrade` / `otto check` `allocation-valid` check).
  - **MA-3** (`N`): Custom task-type route workflow & guidance docs (`building-on-otto.md`, `settings.md`, `sync-omp` boundary tests for non-standard routes).
  - **MA-4** (`X`): Managed-worker permit `allocation_sha256` pinning (`otto/managed_models.py`).
  - **MA-5** (`X`): Automatic `record_outcome()` wiring in `LocalBackend` (`codex exec --json` parser) and EC2/fleet outcome collectors.
- **Wave 2 (consumer transfer, after MA-2 + MA-4 + MA-5):**
  - **MA-6** (`X`): `personal-relay` integration (`relay/fleet.py`, `lanes.py`, `aws_tick.py`, `brief.py`).
  - **MA-7** (`X`): `astrid-dev` dispatcher/permit adoption + `otto calibrate` receipt integration (`allocation_sha256` + selection provenance).
- **Wave 3:** **R** (`review`): One independent completion review round before closing.

See [tasks.md](tasks.md) for task scopes, routes, dependencies, and focused proofs. Recording this plan does not authorize implementation beyond already-opened PR #568.

## Interfaces and handoff

- **Consumes:** `otto/runtime/routing.py` (`load_routing`, `resolve_route`, `parse_routing_yaml`, `routing_sha256`), `otto/runtime/allocation.py` (`select_route`, `record_outcome`, `allocation_sha256` from PR #568), `otto/managed_models.py`, `otto/checks.py`, `personal-relay/relay/`, and `astrid-dev` dispatchers.
- **Produces:** Workspace-transferable `model-allocation.yaml` template + `otto check` validation, permit `allocation_sha256` contract, automatic live quota/downgrade cooldown loop, and unified allocation consumption in `personal-relay`, `astrid-dev`, and `otto calibrate`.
- **Compatibility limit:** Any reader that consumes only `model-routing.yaml` continues seeing exact 10-field canonical bindings with zero migration required. Allocation-aware dispatchers consume `{binding, selection}` and record both `routing_sha256` and `allocation_sha256`.

## Completion

1. A freshly scaffolded workspace (`otto new`) declares a brand-new task type (e.g. `video_qa`) in `model-routing.yaml` and maps it to a custom rail in `model-allocation.yaml`; `otto check` passes, `otto routing status --target local` selects the preferred rail, `--target ec2` spills cleanly to canonical, and `sync-omp` emits only OMP-valid canonical selectors.
2. A simulated `codex exec --json` run returning a quota limit or unexpected model id (`gpt-6.2` for `gpt-6.3-astra`) automatically triggers `record_outcome()`, stamps a cooldown in `state.json`, and causes the immediately following `launch_role()` call to select canonical AWS Bedrock with zero manual action.
3. Managed permits reject mismatched `allocation_sha256`, while legacy permits without `allocation_sha256` keep working unchanged.
4. `personal-relay`, `astrid-dev`, and `otto calibrate` resolve routes through the shared allocation envelope and record selection + `allocation_sha256` provenance in receipts.
5. Negative cases proved: misspelled route in `preferences` refused by `otto check`; overlapping credit windows refused; hard owner override against a paused rail refused without creating an Appointment; unknown observed model does NOT trigger a false cooldown; malformed `state.json` fails closed (`AllocationStateError`).

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| bridges-gap | gap:operational-state-reflects-reality | primary |
| bridges-gap | gap:workspaces-carry-generic-code | supporting |
| bridges-gap | gap:new-organisation-needs-a-copy | supporting |
