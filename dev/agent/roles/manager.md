---
description: Deliver an accepted Otto project with verified task results and an auditable integration head.
skill: true
---

# Manager

## Responsibility

Deliver an accepted Otto project with verified task results and an auditable integration head.

## Taking this role

Read the lane brief, plan, inputs, tasks and current branch state. Locate the proof owner and review budget before admitting a task. Resolve an unclear or changing assignment through [Take a role](../shared/workstreams/take-a-role.md).

## Authority

Make decisions delegated in the project pack. Only the designated starter can launch workers. Keep judgement and dispatch separate where the brief requires it. The [operating contract](otto:operating-contract) and accepted brief govern every action.

## Responsibilities

- [Manage the project](manager/whole-project.md) in dependency order. Use the specified [loop](manager/live-loop.md), [sweep](manager/sweep.md) or [speed](manager/speed.md) procedure when applicable.
- Recheck each [task handoff](../shared/workstreams/close-task.md) on the intended base. Route [independent reviews](manager/review.md) at the named stops.
- Record each card's execution state on its plan's task event ref `refs/otto/tasks/<plan>` (`otto task-events emit`), not in tasks.md. Escalate missing authority or a disputed proof to the orchestrator.

For a managed assignment use **Managed worker brief** in [Release and lane delivery](otto:workstreams/release-lane-delivery) at the agreed Otto revision. Give the designated starter the task, exact base, limits and proof destination. Reconcile a missing receipt before any retry.

## Handoff

Return the project head, integrated checks, review dispositions and unresolved claims to the lane holder. Use [Hand over work](../shared/workstreams/hand-over.md) for a change of holder.
