# Operational state reflects reality

**Status:** open

**Goal:** [Records show the work as it really is](../vision.md#records-show-the-work-as-it-really-is), under Pillar 2.

**Assessed:** 4 December 2026, from [issue #111](https://github.com/banodoco/otto/issues/111); reshaped to the goal structure on 5 December 2026.

## Desired state

An organisation's operational state should be a reliable consequence of its actual operations, not a separately maintained description of them. A person or fresh agent should be able to understand what the organisation is working on, who is accountable, what is waiting or blocked and what needs attention, without reconstructing the answer from conversations.

## Present reality

On 4 December 2026, Otto's generated Now view reported no active projects. It correctly read the authored project records: all five projects in the active workspace-delivery release were marked queued and their Run start fields said prepared, not launched, despite recorded manager launches, task integrations, ongoing proof, blockers and dependency waits. This violates the intended **Files are the state** principle. See [issue #111](https://github.com/banodoco/otto/issues/111) for the exact snapshot and contrasting board evidence.

This is not a claim that five workers were executing simultaneously or that a reported session is still alive. Distinguish project lifecycle, actual run authority and custody, last reported activity and verified live execution. A generated view can be correct about its inputs while those inputs are wrong about the organisation.

## The gap

A view can be correct about its inputs while the organisation has moved on, so nobody can trust the files without checking the boards.

**Direction.** Keep meaningful operational changes and authoritative records consistent, including launch, delegation, blocking, handover and completion. Make the current state and its evidence, including stale or uncertain information, accessible without duplicating state in another ledger. Preserve existing identities, decisions, holds, progress, evidence, and actual authority. Do not prescribe a new record kind, state machine, dashboard, or execution engine.

## Closure evidence

Evidence of closure should demonstrate a recoverable, accurate account of active and waiting work, real accountability, outstanding decisions and blockers from authoritative records, including the actual adopted Otto workspace. It must not infer execution or authority from a plan, board message or timestamp alone.

## Projects

- [Linked records and conversations](../projects/linked-records/plan.md) traces a correction through its original evidence to the affected briefs, preserving the actual decision and its authority.
- Primary: [Reusable release and lane delivery](../projects/release-lane-delivery/plan.md), running. RD-4, RD-6 and RD-7 already cover selected run context and populated adoption. Ask the orchestrator to assess this concrete witness against the accepted scope, especially whether adoption can reconcile verified live records without fabricating or resetting state. Any additional implementation or change to accepted completion goes through the owning project's scope decision and review.
- Supporting: [Declared transitions](../projects/declared-transitions/plan.md), for consistent operational changes where its actual scope applies; [declared workspace shapes](../projects/declared-workspace-shapes/plan.md), whose state categories let the Now view read real states instead of a hard-coded "active"; [workspace management](../projects/workspace-management/plan.md), for activity derived from Git history. None is assigned new implementation by this gap. [Declarative workspace modelling](../projects/declarative-workspace-modelling/plan.md) was the earlier supporting project and is cancelled.

Determine the minimum necessary change after investigating existing capabilities and the delivery witness. No new project or run authorization follows from this record.
