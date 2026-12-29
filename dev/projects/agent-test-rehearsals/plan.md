# Agentic regression tests from incident data

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-project-agent-test-rehearsals; sources: release, lane and project records. Do not edit. -->
[Strategy](../../strategy.md) · No lane declared
<!-- block:delivery-links:end -->

**Project:** Agentic regression tests from incident data

**Goal:** Give software teams reusable agent tests and a way to exercise current code and instructions against the conditions of an earlier incident. See what the agent actually changed and what the next role could verify.

**Status:** queued

**Owner:** Unassigned

**Estimate:** Seventeen delivery cards and one independent review. One coordinated release across Otto and Astrid-dev.

**Waiting on:** The owner has deferred implementation. No lane, date or launch is assigned. Wait for an explicit restart, appointment and run start. A plan merge grants no authority to dispatch, spend, publish or change a consumer pin.

[Case-by-case migration](case-map.md) · [Trial design, evidence and release](delivery.md) · [Tasks](tasks.md) · [Inputs](inputs.md) · [Hub Chat](hub-chat.md)

## Outcome and scope

A team adopting Otto’s software-development template should get two kinds of tests in the same `agent-test` catalog. Ordinary cases check whether an agent understands a task. An optional scenario gives fresh agents their real tools against a disposable environment. It checks which actions committed, what another role could see and whether the problem was resolved. Existing cases, handovers, run sheets and report checks must keep working.

For [Otto Hub Chat](hub-chat.md), restore the data from before the intervention. Let the lane, dispatcher and Lead run normal check-ins against the baseline and the latest candidate. Did they recover the missing project and start authorized work? A corrected lane list earns placement credit only. A legitimate hold must stay in force. The runner must also work outside Pulse and without either source repository installed.

## Existing work and decision

| Home | What belongs there |
| --- | --- |
| [Otto agent-test](../../../otto/packs/guidance/agent_tests.py) | One public reader and execution interface, isolated providers, clock, evidence, comparisons and freshness. A neutral lost-acknowledgement example proves reuse. |
| [Software template in the delivery pack](../../../otto/packs/delivery/pack.toml) | A versioned suite of report cases and executable regressions. Use the existing pack selection and inventory. Keep shared role and board tests with the capabilities that supply those rules. |
| [Otto dev](../../agent-tests/README.md) | Local bindings, the Hub Chat reconstruction, its hidden verdict and proof of actual work. |
| [Astrid-dev adoption](../astrid-dev-adoption/plan.md) | Installation, local entry points, product-specific fixtures and judgments, original history and verified replacement of duplicates. |

The [120-case inventory](case-map.md) proposes **31 software cases**, **68 shared software rules with Astrid variants**, **13 cross-workspace cases** and **8 local cases**. These are source-case counts. Consolidate equivalent rules once. Preserve all 499 expectations, 276 prohibitions and 25 dependencies, including later additions discovered at restart. Keep the 55 historical run sheets readable. Compare the six matching IDs in Otto explicitly.

Follow the [software-development template contract](../software-development-template/evidence/sw-1.md). Promote behavior proved in both workspaces. Keep local policies local. SW-2 through SW-7 supply the rules for lifecycle, proof, review, release, contribution and guidance. Reuse the SW-8 through SW-10 adoption and clean-install evidence where applicable. [SW-9](../software-development-template/plan.md) already owns the Astrid release and lane switch. The template rollout and the [improvement loop](../live-improvement-loop/plan.md) can continue independently. The loop can request a rerun and consume its receipt. It need not own another test runner.

## Sequence and readiness

1. **At a later start**, refresh both catalogs, exact pins, effective guidance, local variants, role bindings and current template selections. Agree the evidence format, redaction, allowed installs, model routes and trial budget. Preserve the [incident cutoff](evidence/hub-chat-start.json).
2. **Prove isolation first.** Run the same installed command in a clean unrelated workspace. Two fresh roles must recover a committed send whose reply was lost and observe exactly one remote object. Block real writes, hidden inputs and live fallback. A scripted simulation alone cannot pass.
3. **Build one candidate.** Compose the cases from installed packs and local additions. Preserve coverage, aliases and old run references. Rehearse software intake and the task lifecycle in both consumers. Run Hub Chat, Format, blocked transfer and the seven-recipient shift. Compare repeated independent runs, counterexamples and recovery under real constraints. [Proof details](delivery.md) define the evidence.
4. **Qualify together.** Require the same package and suite revision in Otto dev, Astrid-dev and a clean software workspace. Exercise a non-software workspace, pin drift, missing capabilities and rollback. Close findings from the registered independent review before any release decision.

## Interfaces and handoff

The [tasks](tasks.md) divide preparation, never adoption waves. Coordinate one release decision for the runner, versioned software suite, template selection, Otto dev and Astrid-dev. Test proposed changes in isolated checkouts while existing readers remain active. Reuse Astrid adoption’s AD-1 inventory and AD-5 retirement evidence. Respect each repository’s merge and publication authority. A missing approval, failed check, changed candidate or unproved rollback keeps the old workflow active in both consumers.

## Completion

A fresh installation discovers the inherited catalog, explains each case’s source and runs both kinds of test. Each original obligation has evidence or a reviewed reason for a changed binding. Existing consumer checks pass and a fresh session can use each documented entry point. The judge rejects invented success, unsafe retries, missing receipts and manual rescue. Separate simulation outcomes from production claims. Keep unreproduced failures inconclusive and any required proof gap open. The [release procedure](delivery.md#release-and-switch) requires verified activation in both consumers and a demonstrated route back.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| bridges-gap | gap:improvement-runs-by-hand | primary |
| bridges-gap | gap:operational-state-reflects-reality | supporting |
