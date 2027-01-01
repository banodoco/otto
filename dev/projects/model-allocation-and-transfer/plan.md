# Model allocation and cross-workspace transfer

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-project-model-allocation-and-transfer; sources: release, lane and project records. Do not edit. -->
[Strategy](../../strategy.md) · [Organisations from Otto](../../releases/organisations.md) (active) → [Runtime and allocation](../../releases/organisations/briefs/runtime-and-allocation.md) (running)
<!-- block:delivery-links:end -->

**Project:** Model allocation and cross-workspace transfer

**Goal:** Make one explainable model decision for every launch, including scheduled Otto controller work. Let each development workspace inherit the software template’s routing defaults, change only what it needs or supply a complete table. Show what will actually run before adoption.

**Status:** active

**Owner:** [Runtime and allocation](../../releases/organisations/briefs/runtime-and-allocation.md) · `runtime-and-allocation-orchestrator` on [#590](https://github.com/banodoco/otto/issues/590)

**Estimate:** One Astrid-owned qualification and the reserved final review, after MA-6, MA-6b, MA-8, MA-9 and MA-10 landed through the controller and profile path.

**Waiting on:** the [Astrid placement grant](https://github.com/banodoco/otto/issues/590#issuecomment-8262778367) for MA-7b, which alone holds MA-7b and R. The amendment reconciliation is discharged: the controller path landed at [#1304](https://github.com/banodoco/otto/pull/1304) and [#1321](https://github.com/banodoco/otto/pull/1321) and MA-6’s evidence record [#1421](https://github.com/banodoco/otto/pull/1421) is merged, and any further production controller edit stays `otto-chairman` custody ([#175](https://github.com/banodoco/otto/issues/175)). Track work in [tasks.md](tasks.md).

## Outcome and scope

Seven outcomes define completion.

1. **Hard break from static prose rubrics — one declarative source of truth.** `model-routing.yaml` (+ optional colocated `model-allocation.yaml`) replaces the duplicate prose model-family table in `guidance/settings.md` as the single authoritative rubric for both programmatic dispatchers and semantic agent guidance (briefs, role docs, and rendered routing tables read directly from YAML, never maintained twice). Existing `model-routing.yaml` readers (`sync-omp`, legacy permits, vendored readers) keep working without schema breakage.
2. **One frozen decision governs brief, appointment, subprocess invocation, and receipt.** `select_route()` advertises only executors that the target backend can actually invoke; `render_brief()` renders directly from the already-frozen binding rather than re-resolving a bare model string; native `LocalBackend` passes `--model <selected>` explicitly (and refuses incompatible configured commands for frozen CLI rails); and durable appointments preserve the full frozen decision.
3. **Extendable task types + layered project overrides, always failing closed.** Any valid route name beyond `N`/`X`/`S`/`T` (e.g. `video_qa`, `design`, `frontend`) declared in YAML works immediately across local and EC2 dispatchers. Hard rules (`one-shot pin` > `project override` > `workspace override`) refuse on unavailability, and those three hard sources rank exactly as `MA-C`'s ladder does; soft rules (`credit window` > ordered `rail preferences`) skip unavailable/cooled-down rails cleanly and still fail closed if every approved rail is down. A **calibration arm pin** is one of those hard sources — an explicit one-shot pin — and a **frozen permit** is a pre-admitted artifact verified directly, never re-entered into this ladder (`MA-C` Rules L1, A1–A3, P3–P4).
4. **Opt-in, wheel-packaged transfer reaches new and existing workspaces safely.** `otto new`, `otto setup`, and `otto upgrade` ship an inert, neutral example sidecar inside package data (never activating Otto Dev's Codex-first policy by default), preserve local rail edits across upgrades via reviewed previews, and validate workspace `model-allocation.yaml` against workspace `model-routing.yaml` (never operator-home fallback) in `otto check`.
5. **Managed admission and live outcome feedback are trustworthy and fail closed.** A formal contract (`MA-C`, reviewed at `RS1`) defines the versioned frozen admission envelope (`binding` + `selection` + both source hashes, never silently re-selected after admission), an executor-neutral outcome taxonomy distinguishing confirmed exhaustion/substitution from transient 429s/unknowns/ordinary task failures, idempotent terminal fleet collection, and zero silent replay after uncertain execution.
6. **Controller and consumer agreement.** Keep calibration arm pins hard and record requested, selected and observed models separately. Scheduled AWS wakes and new owner replies use the same allocator as ordinary Otto launches. Astrid Dev qualifies its own dispatcher against the shared fixture.
7. **One optional template default.** A new software workspace can run on its pinned default. Changing one route leaves other inherited routes eligible for updates. A full local table stays independent. Show both effective changes and masked changes before a pin moves.

**Boundaries & deferred items:**
- No billing-dashboard scrapers or credential-bearing endpoints in YAML; cooldowns are reactive (authoritative observed exhaustion/substitution) or manual (`otto routing pause <billing>`).
- No natural-language parsing subsystem inside Otto core and no second route-authoring CLI (`add-route` / `add-rail` removed after sense-check; use data guide + conformance fixture).
- No automatic mid-turn rail swap or silent replay after execution may have begun.
- Keep state on the authoritative operator or controller. Defer distributed cooldown storage until centralized dispatch proves insufficient.
- Within one state store, billing identities intentionally share cooldowns. Keep overrides and credit windows scoped to each workspace’s stable local routing path, even when two workspaces read the same packaged bytes.

## Existing work and decision

**Layer boundaries (`guidance/workstreams/building-on-otto.md`):**
- **Otto core (`otto/runtime/`, `otto/managed_models.py`, `otto/checks.py`, `otto/calibration/`):** Workspace-neutral schema, selection, transactional state, frozen decision/admission/outcome contracts, executor adapter registry (keeping CLI-specific command construction isolated in adapters rather than vendor branches inside generic backends), validation, and calibration provenance.
- **Template and pack.** The [Delivery pack](../../../otto/packs/delivery/pack.toml) supplies the software selection’s versioned default. Reuse its manifest, pin, provenance and reviewed upgrade path. The starter billing example remains inert.
- **Workspace and adapters.** Each workspace owns its custom choices and optional billing sidecar. Otto controller and Astrid’s dispatcher execute the runtime’s admitted decision against their actual capabilities. Only the consumer owner moves its pin.

**Baseline & prior art:** [PR #568](https://github.com/banodoco/otto/pull/568) (merged at `05b07c24`) implemented the initial MA-1 sidecar engine (`otto/runtime/allocation.py`), `dev/model-allocation.yaml`, initial `launch.py` integration, and `otto routing` CLI. An independent `plan_judgment` sense-check on 19 December 2026 (GPT-6.3 Astra against `guidance/workstreams/sense-check.md` and `building-on-otto.md`) returned **HOLD** with 8 blocking and 3 non-blocking findings — surfacing concrete execution-contract gaps in PR #568 (`render_brief()` re-lookup, advertised-vs-executable CLI adapters, bare `omp` fallback), the difference between hashing YAML vs. freezing an admitted decision, wheel packaging for `MA-2`, `ExecBackend` output capture for `MA-5`, calibration provenance separation (`MA-7a`), and consumer-ownership splits (`MA-6`, `MA-7b`). Every finding and its disposition is recorded in [inputs.md](inputs.md#planning-evidence).

## Sequence and readiness

1. **Keep the landings.** PR #568, MA-C, MA-2 through MA-5, the five RS1 fixes and MA-7a have merged. Retain the HOLD and its dispositions. The [lane](../../releases/organisations/briefs/runtime-and-allocation.md) verifies that evidence before dispatch.
2. **Finish controller integration.** MA-6 proves the scheduled Lead path first. MA-6b reuses it for owner replies. Coordinate exact functions with [P4](../p4-headless-runtime-and-relay-boundary/plan.md) and Fleet Operations. Start the offline fixture on the agreed base while a shared file is held. P4 owns release pinning, independent verification, handover and retirement. Preserve its reviewed build and qualify a changed build separately.
3. **Add reusable defaults.** MA-8 consumes the proven selector and materializes software routing. MA-9 implements reviewed changes and explains them. MA-10 qualifies Otto Dev. Begin Astrid source inventory and placement in parallel. MA-7b can qualify the same release alongside MA-10 once its owner agrees. An unavailable Astrid receiver holds only its adoption and final closure.
4. **Review once.** R joins both controller paths, the profile lifecycle, both consumers and the earlier proofs. A passing dry run proves offline behavior only. Keep the final review open for missing consumer evidence.

## Interfaces and handoff

### Controller launches

The controller decides when a slot is due. For each new model invocation, use [select_route](../../../otto/runtime/allocation.py) with the actual workspace, role or logical route, explicit pin, supported target executors and authorized local state. Pass a project only for genuinely project-bound work. The Lead’s scheduled wake and each task it delegates have separate decisions. A deterministic monitor needs none.

Prove both converted clock and board events use the intended workspace. The schedule carries a slug. Resolve it against private host bindings to a workspace root, local policy and authorized state. A missing or mismatched workspace binding must hold before effects. Preserve the supported explicit `--model` case without a routing file on an authorized target. An exact choice must remain exact and must not invent a route. Without either input refuse. Never substitute the controller user’s home table or another workspace. Verify what the fleet actually accepts, including effort and read-only restrictions. If the transport cannot enforce a setting, refuse before submission and coordinate any needed transport extension with #422. For replies keep a durable, non-sensitive decision reference keyed to the operation, outside message content.

Use the [MA-C contract](contract.md) as written for execution. Freeze the binding and selection with routing and allocation hashes once. Render the brief from that binding, enforce the chosen model, effort and role restrictions in the executor, and save the exact request with its durable job identity before submission. Refuse an unsupported hard choice or invalidated admission before launch. Give reasons for allowed soft fallbacks. On uncertain submission, reconcile the original job, even if policy has changed. An in-flight controller `unknown` requires polling the same job. A terminal `uncertain_after_start` requires reconciliation without replay. Never reselect or launch twice. Test lost acknowledgement and repeated collection for a single execution and a single terminal billing outcome. Attribute actual model use and billing feedback only to authoritative observations. An absent observation remains unknown.

### Template routing

Use one optional default from the selected, pinned template through [the existing pack contract](../interoperable-packs/contract.md). Use one workspace choice. Avoid a registry, extra precedence ladder or runtime pack fetch.

| Workspace intent | Result on upgrade |
| --- | --- |
| Inherit | Follow the newly accepted default. |
| Customize named fields | Keep explicit fields, even a value equal to the old default. Resetting a field reveals the current accepted default. |
| Replace | Keep a complete standalone table until the user explicitly restores inheritance. |

Use the existing workspace-local `model-routing.yaml` as the effective input to readers. Reuse tracked pack overrides and provenance for explicit intent and source identity. Include the content digest in preview and invalidation even when the template version label stays the same. Compare the old pin, actual local edits and candidate pin. Identify direct edits since the last materialization and offer to keep them locally, restore inheritance or keep a standalone table. Never infer consent from equal bytes. Refuse ambiguous targets, dangling aliases, invalid role defaults and stale previews before writing. If a pack disappears, require a reviewed replacement or detach with the last accepted table. Preserve a tested undo. Existing full files remain standalone. Existing workspaces without a file retain their prior behavior until opt-in. A template without routing gains no policy.

Keep the canonical ten-field binding, existing required software bands and user-defined task names (for example `video_qa`). Render agent guidance, briefs, OMP sync and CLI output from the same effective data. A workspace keeps its own `model-allocation.yaml`, never inherited accounts, credentials or private state. Show the default, local choice, winning override or preference, capability limits and paid fallback per target. If a new `S` model would still select the previous model via a local billing preference, require an explicit choice before applying. Preserve the existing runtime precedence and legacy permits. Changes affect future admissions only.

## Completion

1. **Execution agreement (`MA-1b`):** Across `video_qa`, read-only independent `review`, an installed-but-unsupported CLI binary, a configured local command override, and native fallback, the logical route, rendered brief, durable appointment, actual subprocess argv, and receipt agree on one frozen decision (or refuse cleanly).
2. **Wheel-installed opt-in transfer (`MA-2`, `MA-3`):** From an installed wheel in a disposable workspace, `otto new`, `otto setup`, and `otto upgrade` supply an inert opt-in example without activating Otto Dev policy, preserve custom rail edits across upgrades, pass `otto check` (and fail on a misspelled preference route using workspace files only), and prove `@video_qa` stays on its OMP-valid canonical selector in `sync-omp`.
3. **Frozen admission (`MA-C`, `MA-4`, `RS1`):** Mismatched `allocation_sha256`, tampered frozen decisions, late cooldown/window drift after admission, and target mismatches are refused without silent reselection; legacy permits without `allocation_sha256` retain their original oracle and behavior.
4. **Trustworthy live feedback (`MA-5`, `RS1`):** Recorded sanitized fixtures prove confirmed exhaustion and confirmed substitution cool down only the affected billing identity (idempotently across repeated fleet polls), while unknown model identity, unclassified transient 429s, prompt-injected text, and ordinary task failures never cool down the rail; uncertain post-start failures never silently replay.
5. **Controller conformance (MA-6, MA-6b).** Repeat the [Lead override regression](inputs.md#controller-amendment) and portable conformance cases on local and EC2. Equal capabilities and inputs give equal decisions. Show truthful refusal or fallback when capabilities differ. Prove crash recovery, reply resume and rollback with isolated fixtures.
6. **Inheritance and upgrade (MA-8, MA-9).** Install the wheel, create two software workspaces on one host and change only one team’s `S`. Upgrade both. Prove unrelated inherited changes advance, local intent and temporary overrides remain isolated, and both controllers see the right table. Exercise replacement, reset, invalid profiles, direct edits, masked choices, stale apply, detach and revert. Leave a nonparticipating workspace unchanged.
7. **Adoption and closure (MA-7a, MA-10, MA-7b, R).** Retain hard calibration pins and distinguish `arm_model`, frozen selection and independently observed model. Rehearse the paired Otto commit and organisation selection on a disposable checkout before requesting the owner’s pin decision. Record exact candidate and adopted revisions, old/new comparison and tested revert for Otto Dev and Astrid Dev, including standard and custom routes and unsupported-target refusal. Link consumer-owned receipts. Require a final independent verdict covering all seven outcomes.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| bridges-gap | gap:operational-state-reflects-reality | primary |
| bridges-gap | gap:workspaces-carry-generic-code | supporting |
| bridges-gap | gap:new-organisation-needs-a-copy | supporting |
