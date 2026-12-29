# Shared GitHub reads

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-project-shared-github-reads; sources: release, lane and project records. Do not edit. -->
[Strategy](../../strategy.md) · [Managed workers](../../releases/managed-workers.md) (active) → [Fleet operations](../../releases/managed-workers/briefs/fleet-operations.md) (active)
<!-- block:delivery-links:end -->

**Project:** Shared GitHub reads

**Goal:** Let many workers observe one issue or queue without each polling GitHub.

**Status:** active

**Owner:** `fleet-dispatcher` under `fleet-orchestrator` for the [Fleet Operations lane](../../releases/managed-workers/briefs/fleet-operations.md).

**Estimate:** Size after GH-1 identifies the high-volume operations.

**Waiting on:** the owner's ruling at [#174/8168726741](https://github.com/banodoco/otto/issues/174#issuecomment-8168726741) — holder `@peteromallet`, acted on by `fleet-orchestrator`, expiry 2026-12-30T00:00Z. FQ-0 readback and GH-1 integration. GH-2 also needs the receiver shutdown and resume checks. GH-3 can use the [GH-1 measurements](https://github.com/banodoco/otto/issues/424#issuecomment-7784691800) after integration. Resolve the [operating choices](inputs.md#owner-decisions) at their gates.

## Outcome and scope

Run a shared reader beside the coordinator. Keep the existing local CLI path. Partition observations by effective access, exact request, representation and page. Authorize each consumer separately, combine concurrent misses and revalidate on change. Maintain independent recipient journals.

## Existing work and decision

[Otto board reads](../../../otto/boards.py) memoize within a command. [GitHub helpers](../../../otto/gh.py) revalidate REST reads and batch PR checks. A local fake transport saw 50 calls for 50 warm readers sharing a disk cache. [Astrid #3905](https://github.com/banodoco/astrid-dev/pull/3905) records core and search exhaustion.

Use signed events to invalidate reads, with staggered reconciliation for missing events. Serve board and dashboard queries through existing reader interfaces. Keep authorization, admission and safe-send readback authoritative. Preserve standalone issue filtering and strict board semantics as separate paths.

## Sequence and readiness

GH-1 → GH-2 and GH-3 in parallel → R. See the [cards and checks](tasks.md). Start only under a recorded assignment.

## Interfaces and handoff

Return scoped observations, freshness and quota telemetry. Give recovery a durable original delivery ID and outcome. Link the adapter revision and consumer transport patch. Keep raw tokens, query bodies and private content out of metrics.

## Completion

One upstream fetch per simultaneous identical cold page and scope. No cross-scope reuse, no missed change after a dropped webhook, no stale write confirmation and no duplicate wake. Measure idle demand for distinct issues too.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| bridges-gap | gap:agents-reached-by-hand | supporting |
