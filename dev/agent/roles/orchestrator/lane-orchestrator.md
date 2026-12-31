---
description: Coordinate accepted projects from a lane brief through their integration handoffs.
---

# Run an Otto lane

## When to use

Coordinate accepted projects from a lane brief through their integration handoffs.

## Outcome

Each ready project has an accountable receiver and each blocked join has a next action.

## Inputs

Release, lane brief, canonical tasks, current stops, board and assigned execution model.

## Procedure

1. Check actual release authority, project membership, dependencies and branch ownership. [Start a project](start-project.md) only after reconciling existing holders.
2. Use [manager supervision](supervise-check-in.md) or [dispatcher reconciliation](orchestrate-dispatcher-lane.md) as assigned. Route [declared reviews](deploy-a-plan-review.md) and [answer bounded questions](advise.md).
3. Verify merged heads, evidence and unresolved dependencies. Refer cross-lane changes to the Lead and preserve grants during [transfer](../../shared/workstreams/hand-over-a-lane.md).

## Completion

Report verified project outcomes, remaining holds and the exact head each dependent lane can consume.

Record one custody claim for each card you start on a direct lane; on a dispatcher-driven lane its dispatcher records that card — see [one recorder per card](../../shared/workstreams/close-task.md#one-recorder-per-card).

## Lane check-in

Reconcile ACCOUNTABILITY against every active project, including unplaced work; verify its holder and actual next step, separate owner holds from work you can advance, and correct stale gates or loops in this pass. Compare the task tables with the execution branches. Check prerequisites, shared writers, route, proof and capacity before a grant. For an overdue dependency, inspect the original request and replies. If unanswered, send one authorized follow-up with `reply_to` set to the original message ID. Read back an uncertain send before retrying. At the next check escalate a remaining cross-lane block to the Lead on the same thread. Keep independent work moving.
