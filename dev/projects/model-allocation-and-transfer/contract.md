# MA-C — Frozen execution, managed-admission, outcome and calibration-provenance contract

[Plan](plan.md) · [Inputs](inputs.md) · [Tasks](tasks.md)

## Status and boundary

This is **MA-C**'s bounded, versioned contract, prepared on `runtime-and-allocation/ma-c` from Otto `d0eb3775714513accd155825ba89aaab6acbc8ee` (`main`). It is the contract `MA-4`, `MA-5`, `MA-6`, `MA-7a`, `MA-7b` and the `RS1` review consume; it is **not** an implementation, a merge, a consumer pin or a release. It changes only this project's records.

The contract fixes the three joins two independent implementations could otherwise disagree on, and which local tests cannot catch when each side is tested alone:

1. **Admission** — what a frozen decision *is* (the bytes), and the exact sites that refuse rather than silently reselect (`MA-4`).
2. **Outcome** — the executor-neutral taxonomy a run reports, and what it may cool down (`MA-5`).
3. **Provenance** — how `arm_model`, `frozen_selection` and `observed_model` are kept apart (`MA-7a`).

Everything below is *data and invariants over the code Otto already ships*, named by symbol and file at the pinned base. Where this contract asks for a new field, it says which card adds it and which existing reader must not change.

**Baseline identity.** `otto/runtime/routing.py` (`load_routing`, `resolve_route`), `otto/runtime/allocation.py` (the sidecar engine PR #568 landed: `select_route`, `_envelope`, `record_outcome`, the state file), `otto/managed_models.py` (`permit_fragment`), `otto/runtime/launch.py` (`Appointment.allocation`, `LaunchRequest.allocation`, `LocalBackend`, `ExecBackend`, `_deliver`, `_allocation_decision`, `_allocation_target`), `otto/runtime/brief.py` (`render_brief`). No card adds a second routing file, a second state store, a second permit format or a second permit verifier.

## Versioned schema

Three versioned documents are fixed here. Each carries an integer version; a reader refuses a version it does not know rather than guessing.

| Contract | Version constant | Carried by | Added by |
| --- | --- | --- | --- |
| Canonical route binding | — (frozen, unversioned) | `routing.resolve_route()` → 10 keys | already shipped |
| Frozen admission envelope | `allocation` document, `STATE_VERSION = 1` state | `allocation._envelope()` | PR #568 (shipped) |
| Managed permit envelope | `permit_fragment()` → `{routing_sha256, managed_profile}` | `managed_models.permit_fragment()` | PR #568 (shipped); `MA-4` adds `allocation_sha256` + frozen `selection` |
| Outcome record | `record_outcome()` result, `action` ∈ {`ok`, `unknown`, `cooldown`, `cooldown_mismatch`} | `allocation.record_outcome()` | PR #568 (shipped); `MA-5` may add `confirmed_*` actions under a new version |

### 1. Canonical route binding — frozen, 10 keys

`routing.resolve_route()` returns **exactly** these keys and their types, and must not change (the oracle is `tests/test_model_routing.py:REQUIRED_FIELDS`):

`role, model, provider, model_id, effort, transport, delegate_to, read_only, independent, use_for`.

**Rule B1.** The frozen admission envelope's `binding` is this 10-key mapping, with `model`, `provider`, `model_id`, `transport` and `effort` replaced by the *chosen candidate's* values (`allocation._envelope`). `role`, `delegate_to`, `read_only`, `independent` and `use_for` are the route's own policy and always survive. No consumer may re-derive any field from a bare model string once the envelope exists.

**Rule B2 (no late re-lookup).** `render_brief()` and `LocalBackend` render and execute from the already-frozen `binding`, never from a re-resolution of the route name. This is `MA-1b`'s guarantee; this contract pins it as a contract obligation, and `MA-4`/`MA-5` must not reintroduce a lookup.

### 2. Frozen admission envelope

`allocation._envelope(canonical, target, ...)` returns:

```text
{
  "binding":   { <the 10 canonical keys, candidate-substituted> },
  "selection": {
    "route":            <logical route name>,
    "source":           <one of: explicit | project_override | owner_override |
                                 credit_window | configured_preference | canonical>,
    "chosen":           <rail/alias/route/model name the value came from>,
    "executor":         <"omp" (native) or a probed CLI executor>,
    "billing":          <billing identity; defaults to provider_of(model)>,
    "target":           <"local" or a managed target name>,
    "skipped":          [ {rail, billing, executor, reason}, ... ],
    "reason":           <free text or "">,
    "expires_at":       <RFC3339 UTC or null>,
    "routing_sha256":   <routing document sha256, or null>,
    "allocation_sha256":<sidecar sha256, or null>
  }
}
```

**Rule A1 (freeze once).** The decision is taken **once**, in `launch._allocation_decision()`, *before* the brief is rendered, and the same `decision` object flows to the brief, the appointment and the executor argv. A consumer that cannot reach the frozen decision must refuse, never re-run `select_route`.

**Rule A2 (no silent reselection after admission).** A cooldown, credit window or rail unavailability that arises *after* the decision is frozen does **not** cause a re-selection. The frozen `binding` is executed as-is, or the launch refuses. (The ladder's "skip and try the next candidate" behaviour applies only *during* `select_route`, before any decision is returned.)

**Rule A3 (both hashes, or neither).** An allocation-aware permit carries `routing_sha256` **and** `allocation_sha256`. `allocation_sha256` is `null` only when the workspace has no sidecar; a consumer must distinguish `null` (no sidecar, canonical-only decision) from a *mismatch* (a sidecar was present at admission and differs now).

### 3. Managed permit envelope

`managed_models.permit_fragment(profile)` today returns `{"routing_sha256": profile["sha256"], "managed_profile": profile["name"]}`.

**Rule P1 (additive, versioned).** `MA-4` extends it to:

```text
{
  "routing_sha256":    <sha256 of the frozen routing document>,
  "managed_profile":   <profile name>,
  "allocation_sha256": <sha256 of the sidecar, or null>,   # MA-4 adds
  "selection":         <the frozen `selection` block above> # MA-4 adds
}
```

**Rule P2 (legacy oracle unchanged).** A permit **without** `allocation_sha256` is a legacy permit: it must match the existing `tests/test_fleet_models.py` oracle exactly, and must **never** consult a sidecar that was added later. The verifier keys off the presence of the `allocation_sha256` key — *absence means legacy*, and legacy is never upgraded by inference.

**Rule P3 (fail closed on drift).** An allocation-aware permit is refused, with no reselection, when any of: `routing_sha256` mismatches; `allocation_sha256` mismatches a present sidecar; the envelope is tampered (any `binding`/`selection` field altered); the frozen `selection.target` differs from the executing target (`launch._allocation_target`). The refusal is raised at the permit verifier (`MA-4`), never by quiet fall-back to canonical.

### 4. Resolution ladder and override layering

`select_route()`'s ladder, and the hardness of each rung, is part of this contract:

| # | Rung | Source value | Hardness | On unusable |
| --- | --- | --- | --- | --- |
| 1 | explicit one-shot `model=` pin | `explicit` | **hard** | raise `AllocationUnavailableError` |
| 2 | active **project** override (`project=`) | `project_override` | **hard** | raise `AllocationUnavailableError` |
| 3 | active **workspace** override | `owner_override` | **hard** | raise `AllocationUnavailableError` |
| 4 | active credit window | `credit_window` | soft | record `_skip`, fall through |
| 5 | ordered `preferences` rails | `configured_preference` | soft | record `_skip`, try next |
| 6 | canonical `model-routing.yaml` binding | `canonical` | **hard (last resort)** | raise `AllocationUnavailableError` |

**Rule L1 (precedence is total and documented).** `one-shot pin > project override > workspace override > credit window > preferences > canonical`. The plan's hard-pin ladder (`one-shot pin > project override > workspace override > frozen permit / calibration arm pin`) is the *same* ladder; a frozen permit or calibration arm pin is a rung-1/2/3 pin by another name, never a rung-5 preference.

**Rule L2 (windows conflict is an error, not a race).** Two active credit windows naming the same route raise `AllocationError`; the caller resolves it. A single active window whose target is unusable is *skipped*, not raised.

**Rule L3 (project overrides are project-scoped).** `project_overrides` are keyed by `project` and only apply to that project's selection; a project override for project A never affects a launch for project B or a project-less launch.

### 5. Cooldown scoping

**Rule C1 (cooldowns are global per billing identity).** `state["cooldowns"]` is keyed by billing identity and is **not** scoped by `scope_key()`. Two workspaces that declare the same billing identity intentionally share its cooldown; two different billing identities never share one. This is why `billing` defaults to `provider_of(model)` and why a rail may set `billing` explicitly.

**Rule C2 (overrides and windows are scoped per routing file).** `state["scopes"][scope_key(routing)]` holds `overrides`, `windows` and `project_overrides`. A workspace's override never leaks into another workspace's selection.

**Rule C3 (a cooldown is reactive or manual, never scraped).** Cooldowns are set by `record_outcome` (authoritative observed exhaustion/substitution) or by `otto routing pause <billing>` (manual). No billing-dashboard scrape exists or is added.

### 6. Outcome taxonomy

`record_outcome(decision, *, quota_exhausted=False, observed_model=None, ...)` classifies one run:

| Observed input | `action` | Effect |
| --- | --- | --- |
| `quota_exhausted=True` | `cooldown` | pause `billing` for `DEFAULT_COOLDOWN_HOURS` (6.0h) |
| no `observed_model` | `unknown` | **no** pause — a missing observation is not a substitution |
| `observed_model` matches requested (`models_match`) | `ok` | no pause |
| `observed_model` ≠ requested | `cooldown_mismatch` | pause `billing` |

**Rule O1 (confirmed vs. unclassified).** Only a *confirmed* quota exhaustion (`quota_exhausted=True`) or a *confirmed* substitution (an observed model that `models_match` rejects) pauses a rail. A bare HTTP 429 that is not a confirmed quota exhaustion, an unknown model identity, prompt-injected text and ordinary task failures **never** pause — they classify as `unknown`/`ok` and cool nothing down.

**Rule O2 (idempotent terminal collection).** `MA-5`'s fleet collector folds each job's terminal outcome **exactly once**, reconciled by job ID. Repeated polls of an already-collected job are no-ops; a second `record_outcome` for the same job must not extend or re-add a cooldown.

**Rule O3 (no replay after uncertain execution).** Once execution may have begun, an uncertain post-start failure must **not** silently replay: no automatic retry, no rail swap mid-run. Uncertainty is surfaced as a distinct receipt state, not resolved by re-running.

**Rule O4 (output is data).** Captured executor output is parsed as data; a prompt-injected "quota exhausted" string in model output is not a `quota_exhausted=True` signal. Only the trusted adapter's own classification may set it.

### 7. Calibration provenance

Three fields are kept strictly apart (`MA-C` defines them; `MA-7a` implements them):

| Field | Meaning | Never |
| --- | --- | --- |
| `arm_model` | the experiment arm's **requested** model (a hard pin) | never overwritten by what ran |
| `frozen_selection` | the frozen `{binding, selection}` the launch admitted | never re-resolved later |
| `observed_model` | what the executor **independently** reported running, or `unknown` | never assumed equal to `arm_model` |

**Rule K1 (hard arm pins stay hard).** An explicit experimental arm pin is a rung-1/2/3 pin: an unavailable pinned model **refuses** (`AllocationUnavailableError`); it is never substituted.

**Rule K2 (no misattribution).** A substituted or spilled trial is **flagged** per the `MA-C` outcome taxonomy and is never filed under the original arm. `observed_model` is recorded independently of `arm_model` and `frozen_selection`; a mismatch is visible, not averaged away.

## Named refusal sites

Each rule above names one code site that enforces it. This is the contract's "refusal site" table.

| Rule | Refusal site | Exception / result |
| --- | --- | --- |
| B1/B2 | `allocation._envelope`, `brief.render_brief`, `launch.LocalBackend` | — (shape) |
| A1 | `launch._allocation_decision` | `AllocationError` caught → launch refuses |
| A2 | `allocation.select_route` (returns frozen once) | — |
| A3/P2/P3 | `managed_models` verifier (`MA-4`) | permit refused |
| L1/L2 | `allocation.select_route` steps 1–6 | `AllocationUnavailableError` / `AllocationError` |
| L3 | `allocation.scope_key`, `_scope_of` | project isolation |
| C1/C2 | `allocation.scope_key`, `load_state`, `pause_billing` | — |
| O1 | `allocation.record_outcome`, `models_match` | `action` result |
| O2 | `MA-5` collector (job-ID reconciliation) | idempotent no-op |
| O3 | `launch._deliver` (`MA-5`) | distinct uncertain state |
| K1/K2 | `allocation.select_route` (hard pin), `MA-7a` ledger | refuse / flag |

## Legacy compatibility rule

The single compatibility rule, repeated because every downstream card depends on it:

> **A decision, permit or ledger entry produced before this contract is honoured exactly as it was authored. `resolve_route()`'s 10-key binding is unchanged; a permit with no `allocation_sha256` key behaves as the legacy oracle and never reads a sidecar; a state file at `STATE_VERSION = 1` loads unchanged. New fields are strictly additive and version-gated; a reader refuses an unknown version rather than inferring one.**

No card may edit `tests/test_model_routing.py:REQUIRED_FIELDS`, the `tests/test_fleet_models.py` legacy-permit oracle, or the `STATE_VERSION = 1` reader to make a new behaviour pass. If a card would, it stops and reports the exact lines (per the operating contract's *Preserve checks*).

## Acceptance and negative cases

Proof obligations for the cards that consume this contract — not tests run here. Each names the observable discriminator.

| Case | Discriminator → required result | Owner |
| --- | --- | --- |
| P01 binding frozen | Frozen `binding`'s 10 keys equal `resolve_route`'s, with candidate `model/provider/model_id/transport/effort` → exact match | MA-4 |
| P02 no late re-lookup | Brief + argv + receipt agree on one decision across `video_qa`, `review`, a config-overridden command → one frozen decision or clean refusal | MA-1b/MA-4 |
| P03 legacy permit | Permit with no `allocation_sha256` → legacy oracle, sidecar ignored | MA-4 |
| P04 allocation-aware permit | `routing_sha256` + `allocation_sha256` both match → admit | MA-4 |
| N05 hash mismatch | `allocation_sha256` ≠ present sidecar → refuse, no reselection | MA-4 |
| N06 tampered envelope | Any `binding`/`selection` byte altered → refuse | MA-4 |
| N07 late drift | Cooldown/window appears after freeze → frozen binding still executed, or refusal; never reselect | MA-4 |
| N08 target mismatch | Frozen `selection.target` ≠ executing target → refuse | MA-4 |
| N09 confirmed exhaustion | `quota_exhausted=True` → cools only the affected billing key | MA-5 |
| N10 confirmed substitution | `observed_model` ≠ requested → cools only that billing key | MA-5 |
| N11 unclassified 429 | 429 with no confirmed exhaustion → **no** cooldown | MA-5 |
| N12 unknown identity | No `observed_model` → action `unknown`, **no** cooldown | MA-5 |
| N13 prompt injection | "quota exhausted" text in executor output → **no** cooldown | MA-5 |
| N14 idempotent poll | Repeated collection of one job ID → one cooldown, never two | MA-5 |
| N15 uncertain replay | Post-start uncertainty → distinct state, **no** silent replay | MA-5 |
| N16 global vs scoped cooldown | Same billing key in two workspaces → shared cooldown; distinct keys → distinct | MA-5/RS1 |
| N17 project isolation | Project-A override → no effect on project B or project-less launch | MA-4/RS1 |
| K18 hard arm pin | Unavailable pinned arm → refuse, never substitute | MA-7a |
| K19 provenance split | Substituted trial → `arm_model` ≠ `observed_model`, flagged, never filed under the arm | MA-7a |
| K20 freeze-once | `frozen_selection` recorded once and never re-resolved | MA-7a |

Existing controls that already cover part of this: `tests/test_model_routing.py` (10-key oracle, 4-band rubric), `tests/test_fleet_models.py` (legacy-permit oracle), `tests/test_model_allocation.py` and `tests/test_routing_cli_and_launch.py` (PR #568). Uncovered cases require new focused controls via the existing framework.

## Open owner decisions

This contract adopts the *recommended* option for each open decision in [inputs.md](inputs.md#owner-decisions); the owner's tick confirms or reverses, and `RS1` reviews the adopted text.

1. **Frozen permit semantics (`MA-C`/`MA-4`)** — adopt *freeze one complete admitted decision and refuse on late unavailability without silent reselection* (Rules A1–A3, P2–P3).
2. **Calibration pinning (`MA-C`/`MA-7a`)** — adopt *keep hard arm pins hard and flag substituted trials* (Rules K1–K2).

Two decisions are **out of this contract's reach** and stay open against their own cards: `MA-6`'s Personal Relay dependency strategy and `MA-7b`'s release placement / Astrid authority. This contract neither authorizes nor blocks them.

## Handoff

- **`MA-4`** implements Rules P1–P3 and the `allocation_sha256` + `selection` fields; keeps `permit_fragment`'s legacy output for permits minted without a sidecar; owns cases P01, P03, P04, N05–N08, N17.
- **`MA-5`** implements Rules O1–O4 and owns cases N09–N15; its classifier is the only source of `quota_exhausted`/`observed_model`.
- **`MA-6`/`MA-7a`/`MA-7b`** consume the envelope and the fixture; `MA-7a` owns K18–K20; all three run only after `RS1` accepts this contract and the `MA-4`/`MA-5` implementations.
- **`RS1`** reviews this contract with `MA-4`/`MA-5` against the completion criteria in [plan.md](plan.md#completion); a HOLD here blocks the three consumer cards.

This contract makes no merge, no pin and no release. Merging it to `main` on green CI is the Lead's, per the lane brief.
