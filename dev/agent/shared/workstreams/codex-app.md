---
description: Prepare or resume an assigned Codex app thread and verify its next check.
---

# Coordinate work in the Codex app

## When to use

Prepare or resume an assigned Codex app thread and verify its next check.

## Outcome

The thread is bound to the right checkout, role and receiver.

## Inputs

[Codex app guide](otto:references/hosts/codex-app), assignment, current thread, host capabilities and allowed schedule.

## Procedure

1. Confirm the repository and branch in the intended thread. Use [session startup](start-session.md) only for a new assignment.
2. On resume reconcile the last board cursor, outstanding work and existing timers. Configure an authorized wake only if the host supports it and no equivalent schedule exists.
3. Verify delivery against the intended thread. If automatic wake is unsupported, name a manual receiver and the next due action.

## Completion

The handoff distinguishes a recorded schedule from an observed wake and preserves one active holder.
