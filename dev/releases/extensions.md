# Extend an organisation with packs

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-release-extensions; sources: release, lane and project records. Do not edit. -->
[Strategy](../strategy.md) · [Cost accounting](extensions/briefs/accounting.md) · [Pack integration](extensions/briefs/pack-integration.md)
<!-- block:delivery-links:end -->

**Release:** extensions

**Status:** draft

**State:** Proposed on 20 December 2026. Scope and opening await the owner.

**Owner:** not assigned

**Release lead:** not assigned

**Board:** not opened

## Intent

A team can add a capability to an existing organisation, prove what changed and remove it safely. Use accounting as the hard case. A Hub needs a new Accountant, a change to the Chairman's check-in, daily and weekly work and evidence from several projects. A participating workspace should be able to supply receipts without running its own portfolio Accountant.

## Proposed lanes

| Lane | Owns | Handoff |
| --- | --- | --- |
| [Pack integration](extensions/briefs/pack-integration.md) | [Interoperable packs](../projects/interoperable-packs/plan.md), including the selection and upgrade contract | Prove extensions with Desloppify, GPU qualification and the accounting example. |
| [Cost accounting](extensions/briefs/accounting.md) | [Unified cost accounting](../projects/cost-accounting/plan.md), from task receipts to a reconciled portfolio | Supply the offline example and prove the money is counted once. |

Keep these lanes separate. The accounting team can recover missing usage while the pack team finishes selection. They meet at the Accountant example. Neither team should need the other's finished implementation to start.

## Timeline

1. **Before opening.** The owner decides the lane split and which work may begin. For the pack lane, first close the [Templates R1 corrections](organisations/briefs/templates.md#r1-corrections) and identify the tested organisation selector and manifest. For accounting, first resolve the [Phase 1 decisions](../projects/cost-accounting/inputs.md#owner-decisions). Either lane can begin on its own evidence once authorized. The accounting decision called D1 concerns project scope. It is separate from the Dispatch package milestone D1.
2. **Agree on the example early.** At PK-1 use the [Accountant brief](../projects/cost-accounting/accountant.md) to test whether a pack can contribute a role, extend a check-in and declare recurring work. At CA-1a freeze the financial evidence the example consumes. Share a small synthetic day with two projects, a paid retry, a duplicate observation and an unexplained charge.
3. **Prove each side independently.** PK-17 follows PK-13 and RT1 and uses fixtures. CA-9 follows CA-3 and CA-5 and can replay the day without a pack runtime. If either side slips, the other keeps its evidence. Do not mark the joint exercise complete on one result.
4. **Join on a disposable Hub.** After the pack final review and accounting R1, use compatible reviewed revisions together. Install, select, run the example twice, change a late bill, upgrade and remove. A second project must retain its receipts without a second wake. Verify one portfolio total, an actionable discrepancy and no duplicate provider charge. Rehearse a missed day and weekly follow-up.
5. **Decide adoption separately.** Bring the owner the exact tested revisions, rollback, private reporting destination and host permissions. A real Hub pin, credentials, timers, publication and spending each need their applicable approval. Evidence from a disposable Hub grants none of them.

## Cut line and qualification

Preserve the upstream projects' own review and publication decisions. The joint claim requires a host that can actually honour the two cadences. If only hourly slots are available, prove a period-aware due rule or leave scheduled adoption open. [Operational control](operational-control.md) is a possible host implementation. Do not wait for that entire release to test the pack.

Keep the EC2 capture work behind accounting D4, D7 and its own reviews. It can follow the local proof. Without remote receipts, report the gap and limit coverage claims to the sources tested. Keep [Fleet Operations](managed-workers/briefs/fleet-operations.md) and its seven-project scope intact.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| has-lane | lane:pack-integration | delivery |
| has-lane | lane:accounting | delivery |
