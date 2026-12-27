# Cost accounting

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-lane-accounting; sources: release, lane and project records. Do not edit. -->
[Strategy](../../../strategy.md) · [Extend an organisation with packs](../../extensions.md) (active) · [Unified Cost Accounting and Reconciliation](../../../projects/cost-accounting/plan.md)
<!-- block:delivery-links:end -->

**Lane:** accounting

**Release:** [extensions](../../extensions.md)

**Status:** draft

**State:** Proposed grouping. No active custody or schedule.

**Go:** Pending owner decision.

**Orchestrator:** not assigned

**Dispatcher:** not assigned

**Board:** not opened

## Run start and limits

Use [the accounting plan](../../../projects/cost-accounting/plan.md) and its [owner decisions](../../../projects/cost-accounting/inputs.md#owner-decisions). Start local work only on allocation and D1, D3, D5a and D6. Keep these decisions distinct from release package names.

## Projects and order

1. Agree on a shared day of synthetic data with [Pack integration](pack-integration.md). Price distinct usage once, preserve unknowns and follow a task across retries, children, reviewers and GPU jobs. CA-5 can use the CA-2 fixtures while CA-3 finishes launcher attribution.
2. CA-9 joins CA-3 and CA-5. Use the [Accountant exercise](../../../projects/cost-accounting/accountant.md#reconciliation-acceptance-test) to follow a discrepancy to its cause and show what remains unresolved. Keep provider reads outside workers. Do not copy billing data into fixtures.
3. Preserve D2 and D8 for Phase 2, the private publication and backup decisions. Bring CA-8 and CA-9 to R1. The release rehearsal additionally needs the pack team's reviewed candidate. Neither project waits on that rehearsal for its independent proof.

## Handoff

Report the period, source freshness and coverage the local proof supports. Remote capture needs D4, D7, the infrastructure review and a separate deployment decision. Coordinate host evidence with [Fleet Operations](../../managed-workers/briefs/fleet-operations.md) without reassigning FQ-3a. Keep any remote gap visible.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| includes-project | project:cost-accounting | included |
