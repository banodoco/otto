---
description: Coordinate a bounded set of reproducible defects in rolling slots.
---

# Run a sweep of known fixes

## When to use

Coordinate a bounded set of reproducible defects in rolling slots.

## Outcome

Every item is verified, reclassified or left with an explicit owner.

## Inputs

Accepted inventory, failing examples, project branch, dependencies and concurrency limit.

## Procedure

1. Group duplicate symptoms by cause. Give each independent fix its own failing check and scope. Route uncertain causes to investigation.
2. Admit disjoint ready items within the grant. Keep one writer for shared paths and record execution state on each plan's task event ref `refs/otto/tasks/<plan>` (`otto task-events emit`), not in tasks.md.
3. [Prove and integrate](../../shared/workstreams/close-task.md) each fix and rerun affected cases on the combined head. Reconcile the original inventory before closing.

## Completion

Each reported symptom has a result, evidence or named unresolved decision. No item disappears when another fix lands.
