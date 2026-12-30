# Pulse recovery and verified outcomes

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-project-pulse-recovery; sources: release, lane and project records. Do not edit. -->
[Strategy](../../strategy.md) · [Reliability](../../releases/reliability.md) (active) → [Reliability](../../releases/reliability/briefs/reliability.md) (active)
<!-- block:delivery-links:end -->

**Project:** Pulse recovery and verified outcomes

**Goal:** A supervisor can see the exact stalled attempt, who owes the next decision and whether work actually resumed. A reply can satisfy the duty to respond while recovery remains open.

**Status:** active

**Owner:** Codex orchestrator `reliability-20261229` ([bounded start](inputs.md#owner-decisions))

**Estimate:** Eight delivery cards and two independent review stops. Re-estimate after the first contract fixture.

**Waiting on:** Verify the RS1 corrections, carry outstanding findings and prove cross-host attribution before the joined recovery test.

**Start:** [Project map and release tests](programme.md) · [Inputs](inputs.md) · [Tasks](tasks.md)

## Outcome and scope

Show a holder and their direct supervisor the last verified managed read, last action, outstanding answers, promised dates and verified outcomes. Keep answering in the existing `pulse respond` and checked STATUS path. Use the same machinery at every declared level. Offer a filtered systemic view with incident references. No new board per finding.

Include eligible work that never starts. Compare each expected dispatch with independent evidence of that task starting and making progress. A stalled card stays visible while its siblings move, even before a worker or receipt exists. [Steerable Motion](https://github.com/banodoco/astrid-dev/issues/4871#issuecomment-8198243301) is the regression case. Astrid [plan 154](https://github.com/banodoco/astrid-dev/pull/6612) owns safe re-admission and recovery. Pulse observes and carries the outstanding duty.

Cover four boundaries. Accept attempt observations from a declared workspace adapter. Persist unanswered duties through evidence changes. Verify the sender from another machine. Recheck the intended result separately from the answer. Preserve the current gate and name the next decision when evidence is uncertain.

## Existing work and decision

[Pulse reviews](https://github.com/banodoco/otto/pull/1157) supplied the original planning records. [The implementation](https://github.com/banodoco/otto/pull/1158) and [carry fix](https://github.com/banodoco/otto/pull/1203) landed separately. Keep their review history, trial and the deferred agent-test project intact. Build on [worker recovery](../../../otto/hosts/worker_recovery.py), [Pulse custody](../../../otto/pulse_reviews.py) and [GitHub identity](../github-identity-consolidation/plan.md). The collector currently returns no custody observations. The worker check proves a linked reply. Add an independent outcome for the affected work.

## Sequence and readiness

Freeze the smallest shared example with [Astrid dispatcher hygiene](https://github.com/banodoco/astrid-dev/pull/6612) first. Use synthetic, offline inputs to prove the consumer. Land the evidence reader and historical obligations independently behind compatible defaults. Keep the existing publisher until the ledger, attribution and retry checks pass together. The [read performance project](../pulse-read-performance/plan.md) can ship separately after parity.

## Interfaces and handoff

The workspace owns its live worker checks, permits and effects. Otto consumes a redacted observation bound to an attempt. An inspection never authorizes a launch. Distinguish a message to a live session, restart of the same recoverable attempt, a replacement under fresh authority and a completed head awaiting proof. Use the existing recovery decision only when identity, checkpoint and transfer semantics agree. An unknown adapter or absent observation exposes a coverage gap.

Apply the same identity checks to local and cross-workspace supervision. Resolve the declared direct parent, including any external Hub relationship. A configured edge proves neither delivery nor action. Preserve separate visibility for a missing route and a missing response.

## Completion

The [release tests](programme.md#acceptance-tests) pass on the recorded candidate pair. A fresh supervisor sees the missed obligation after a restart and changed evidence. The associated task stays outstanding until matching proof arrives. A late reply cannot close a different attempt. Unrelated work proceeds. Run the existing CLI and writer against isolated providers, then verify both sides of one ordinary live cycle under separate rollout authority. Publish the exact revisions, fixture results, remaining unknowns and rollback evidence.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| bridges-gap | gap:operational-state-reflects-reality | primary |
