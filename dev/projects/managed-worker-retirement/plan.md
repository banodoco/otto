# Managed worker retirement

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-project-managed-worker-retirement; sources: release, lane and project records. Do not edit. -->
[Strategy](../../strategy.md) · [Managed workers](../../releases/managed-workers.md) (active) → [Fleet operations](../../releases/managed-workers/briefs/fleet-operations.md) (active)
<!-- block:delivery-links:end -->

**Project:** Managed worker retirement

**Goal:** Detect wasted compute, safely stop idle or expired workers and account for every resource that could still be charging.

**Status:** queued

**Owner:** Unassigned

**Estimate:** Size after the first replay measures false positives against the selected host signals.

**Waiting on:** [Lane](../../releases/managed-workers/briefs/fleet-operations.md) launch and assignment. Resolve [operating choices](inputs.md#owner-decisions) at their gates. Offline scope first.

## Outcome and scope

Own the decision to drain, the durable stop request and verification of exit. Run a periodic sweep, also on startup and after provider events. Keep a second scheduled expiry check outside the coordinator failure domain. Include child agents, queued deliveries, detached compute and in-flight model operations. Start in report-only mode and compare decisions to labelled fixtures before enabling automatic stops.

## Existing work and decision

[Holder status](../../../otto/dispatch_holders.py) distinguishes stale from released. The [OMP controller](../../../otto/hosts/omp_controller.py) checks ongoing turns and delivery before stopping. [Usage](../../../otto/usage.py) preserves missing observations. Reconcile the installed [dispatcher recovery contract](https://github.com/banodoco/otto/pull/304) before adding state.

Use a deterministic policy with an explanation for every decision. The [decision table](../../releases/managed-workers/retirement.md) distinguishes quiet, suspect, idle, expired and confirmed exit. Keep an independent absolute deadline for disposable compute. A policy-driven cancellation can interrupt work only when that consequence was explicitly accepted at launch.

## Sequence and readiness

RT-1 → RT-2 → RT-3 → RT-4 → R. Begin with synthetic observations while startup is being built. See the [cards and checks](tasks.md). Start only under a recorded assignment.

## Interfaces and handoff

WS-3 owns capacity and SR-3 owns the successor. This project returns a decision, the exact old generation, outstanding effects, checkpoint or loss evidence, provider operation IDs and observed usage intervals. The AWS driver implements the stop and readback calls. Other providers may implement the same contract.

## Completion

Demonstrate zero false stops in the quiet-worker suite, bounded detection of owned orphans, one logical stop per eligible attempt, no stale effect after replacement and explicit gaps on incomplete evidence. Show stopped capacity, retained resources and time spent idle separately.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| bridges-gap | gap:operational-state-reflects-reality | supporting |
