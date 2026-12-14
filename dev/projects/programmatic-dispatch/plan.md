# Programmatic dispatch

**Project:** Programmatic dispatch

**Goal:** A live parent can send a confirmed Otto reservation to a native or CLI worker and recover its exact proof without starting a second writer. A workspace can change an approved model or effort through configuration and use the same drivers for authors, independent reviewers and bounded helpers.

**Status:** active

**Owner:** Codex parent for the [programmatic dispatch lane](../../releases/dispatch-mechanism/briefs/programmatic-dispatch.md)

**Estimate:** One isolated implementation pass and a supervised development rollout. Allow another 5–8 engineering days for PD-14 through PD-20, excluding consumer migration and live qualification.

**Waiting on:** The programmatic dispatch orchestrator reconciles the new rows against the active branch and grants before assigning them. Existing holders continue under their original bindings.

## Outcome and scope

Deliver a reusable Python capability for first attempts. Support different projects in the same lane. Keep authorization, test selection, provider policy and scheduling at the workspace boundary.

## Existing work and decision

Reuse the [task dispatch and flow](../task-dispatch-and-flow/plan.md) snapshot, scope, custody, capacity and ordering. The [evidence](inputs.md) explains why a second scheduler or task database would introduce conflicting ownership.

## Sequence and readiness

[Tasks](tasks.md) separate the authority check from the Git adapter. Their join must prove exclusive handoff and recovery before consumer use. The owner requested a working pass on 12 December. PD-5 starts at the ready queue and exercises it end to end in disposable projects. A preview or unknown reservation is insufficient. PD-6 reads existing project tables and explicit calendar occurrences. Workspace policy can defer or rank new starts within the existing priority order. PD-7 through PD-10 bring recent Astrid behavior into this interface. They cover explicit lane scope, authenticated receipt corrections, a single authorized clean integration and bounded readback of a draft. PD-11 makes the project and lane preview discoverable from a cloned delivery workspace using only the installed package. The software template project owns generated start pages and adoption. PD-12 protects the review transport under the existing round limit.

PD-13 uses the [Otto development adapter](../../../docs/otto-dev-dispatch.md) for fresh ordinary authors in transitions-and-dispatch, boards-and-hosts and Templates. The incumbent dispatcher verifies its existing grant, capacity and checkpoint before handing off one isolated attempt. Reconcile interrupted attempts against their original holder and charge. Automated admission waits for TD-5a.

## Portable worker profiles

[PD-14 through PD-20](tasks.md) extend the existing pass. Preserve the [current boundaries and independent challenge](inputs.md#portable-worker-decision). A route describes the work. Its existing `model_binding` resolves a named profile in the workspace. A profile identifies a registered driver, provider account reference, model, optional effort and usage policy. The role restricts access. An author may write only in the permitted checkout, a reviewer can read only the approved evidence, and a helper can perform bounded checks. Keep provider commands and account configuration on the trusted host.

For example, one workspace can select Muse with Meta for routine work, oh-my-pi with Modal for harder work and Codex with Astra at medium effort for design and independent review. Another can select the same GLM model through a compatible Codex endpoint. Both GLM clients must use the same account budget. Preserve Otto development's current model choices until separately changed.

One dispatcher owns admission. Each driver validates availability and capabilities, starts or hands off a single attempt, reports progress, collects the result and stops only its own run. Preserve one operation identity across retries of the transport. Reconcile an unknown start or charge before any replacement. The parent records observed execution and unresolved evidence separately from requested settings.

## Interfaces and handoff

The contract consumes a confirmed allocation and a trusted adapter. It returns evidence to the already accountable parent. The existing accept and release transitions remain responsible for their own effects.

## Completion

Test simultaneous parents, project identity, stale source, interrupted execution, exact proof and independent findings locally. Document compatibility, residual limits and staged migration. Verify the adapter in disposable projects before the first eligible development start. Record live evidence separately. Production, package publication and consumer adoption remain outside scope.

For the new work, demonstrate a model change without a dispatcher edit, a new fixture driver without another queue, and two clients sharing one spending limit. Recover an interrupted review without a second send or a second round. Run a helper within the parent's limits and exclude contributors from independent judgment. Demonstrate all three roles from an installed package using local fakes. A missing provider holds only affected work. Leave consumer cutover and retirement to the [Astrid adoption procedure](../../../docs/astrid-dev-dispatch-adoption.md).
