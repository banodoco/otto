# Fast Pulse and shared GitHub reads

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-project-pulse-read-performance; sources: release, lane and project records. Do not edit. -->
[Strategy](../../strategy.md) · [Reliability](../../releases/reliability.md) (active) → [Reliability](../../releases/reliability/briefs/reliability.md) (active)
<!-- block:delivery-links:end -->

**Project:** Fast Pulse and shared GitHub reads

**Goal:** A supervisor gets an accurate pending view quickly across workspaces. Workers with identical authorized reads share collection cost. Each recipient retains independent delivery and review history.

**Status:** active

**Owner:** Codex orchestrator `reliability-20261229` ([bounded start](inputs.md#owner-decisions))

**Estimate:** Eight delivery cards and two independent review stops. Size cross-host work from measured overlap after PRP-1.

**Waiting on:** Verify the RS1 corrections and compare authorized incremental reads against complete reads at the same cutoff.

**Start:** [Programme](../pulse-recovery/programme.md) · [Task cards](tasks.md) · [Inputs](inputs.md)

## Outcome and scope

Deliver in two stages. First make an uncached read cheaper by measuring the actual work, preserving optimized pagination through the portfolio reader, reducing repeated authentication and indexing proof candidates once. Then make repeated reads fast with a rebuildable projection of authorized observations. Retain the full read for discovery, repair and comparison.

Optimize the existing Pulse and pending review commands. Preserve assignment-sensitive coverage, holds, outstanding reviews, due times, independent receipt verification and the normal checked writer. Do not share recipient cursors, authorization decisions, tokens or local send journals across machines.

## Existing work and decision

[Shared GitHub reads](../shared-github-reads/inputs.md) delivered per-process merging and rate controls. Its review findings are closed. Extend [the coordinator](../../../otto/shared_reads.py), [budget](../../../otto/github_budget.py), [board reader](../../../otto/core/board_reader.py) and [portfolio adapter](../../../otto/pulse_portfolio.py). Keep historical review stops unchanged. Portfolio access and staggered cross-host reads introduce new performance and privacy questions.

## Sequence and readiness

Measure first. Local implementation, supervisor display design and broker investigation can proceed after a reproducible baseline. Freeze authorization and freshness rules before sharing beyond a process. Select the least complex deployment that meets the measured demand. If identical requests rarely overlap, prioritize incremental board refresh and avoid introducing a distributed cache just to pool unrelated traffic. Document the decision and residual load.

## Interfaces and handoff

The reader supplies evidence, source cutoff, coverage and gaps to [Pulse recovery](../pulse-recovery/plan.md). The consumer re-evaluates holds and deadlines as of the current time. A stale snapshot can inform the operator but cannot settle a review, count as fresh managed delivery or permit an effect. Use independent live checks for admission, send confirmation, approval, spend and release.

A verified access group controls reuse. The installation or user that owns GitHub capacity controls budgets. The recipient controls progress through its own journal. Different identities may share a budget without sharing a page. Reauthorize before serving any cached value and after access changes. An unresolved principal cannot use a cross-host cache.

## Completion

Measure at an identical source cutoff against the unoptimized command. Require no lost or spurious obligations, misleading complete reads, stale write confirmations, cross-scope leaks or duplicate wakes. Report time to first useful output, fresh-complete hit rate, cold refresh time, upstream page count, authentication requests, queue time and quota per workspace. Report incomplete, timed-out and stale runs separately, retaining them in the denominator.

Proposed engineering targets are a fresh warm pending view at p95 within three seconds and a complete fresh refresh at p95 within 90 seconds on the recorded Release 19 workload. A stale fallback cannot satisfy either. Record failures and a revised bottleneck analysis if the targets remain out of reach. Preserve a reversible fallback for every optimization.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| bridges-gap | gap:operational-state-reflects-reality | supporting |
| bridges-gap | gap:agents-reached-by-hand | supporting |
