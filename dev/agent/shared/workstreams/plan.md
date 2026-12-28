---
description: Define a separately useful outcome, its evidence and a credible route to delivery.
skill: true
---

# Plan an Otto project

## When to use

Define a separately useful outcome, its evidence and a credible route to delivery.

## Outcome

A receiver can assess a queued project without assuming authority to run it.

## Inputs

The owner's request, [project directory](../../../projects/README.md), gaps, prior art, dependencies and accepted decisions.

## Procedure

1. Prefer [amending an existing plan](otto:workstreams/amend-plan) if its outcome already covers the request.
2. Use the [project pack](../../../projects/templates/project/). Write the outcome and exclusions in plan.md, record alternatives and [challenge](sense-check.md) in inputs.md, then divide tasks.md into stable IDs with scope, dependencies, [route](assess-task-difficulty.md) and focused proof. tasks.md is the plan alone: claims, holds, ticks, evidence and review verdicts are appended to the plan's task event ref `refs/otto/tasks/<plan>` (`otto task-events emit`), never committed to a `Progress` column.
3. For dated actions, use the shared procedure in `guidance/workstreams/dated-work.md` and its linked examples. Keep gate changes in the source task table as well.
4. Check joins, conflicting writers and review stops. Leave Run start pending until actually authorized. Regenerate views and [check the workspace](green.md).

## Completion

The owner can identify the first ready action, acceptance test and unresolved decisions. Placement and launch remain separate.
