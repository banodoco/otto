# Agents are reached by hand

**Status:** open

**Goal:** [Any host or model can fill any role](../vision.md#any-host-or-model-can-fill-any-role), under Pillar 2.

**Assessed:** 5 December 2026, from the agent hosts and boards inputs and the open issues below.

## Desired state

A message addressed to an agent on a board wakes that agent's session once, on whichever host it runs, and a handoff survives a lost reply or a restart. Each host adapter states what it can do, and a workspace sees which sessions are healthy and what models they used.

## Present reality

- Otto names board message types ([`otto/boards.py`](../../otto/boards.py)) but has no transport: no read, watch, cursor or wake.
- Sessions in this workspace's running release are launched, woken and checked on by hand or by session-specific scripts.
- astrid-dev's own delivery fix, Plan 119, is queued and unimplemented.
- A board stops at GitHub's 2,500-comment cap with no warning or continuation ([#98](https://github.com/banodoco/otto/issues/98)); this workspace's release-lane board already carries over 150 comments.
- An issue write can be duplicated because its marker check reads a lagging list ([#71](https://github.com/banodoco/otto/issues/71)).

This does not show how often wakes are missed today; HB-1 inventories that.

## The gap

Coordination depends on a person or a host-specific script noticing a message, so a role is tied to where its session happens to run.

## Closure evidence

- On this workspace, a live addressed message wakes its session through a host adapter, and a wrong recipient and a lost acknowledgement are each handled.
- A board past the comment cap continues; a lost create reply reconciles without a duplicate.
- An unobserved host shows as unknown, not healthy.

## Projects

- [Agent hosts and boards](../projects/agent-hosts-and-boards/plan.md): board read and watch, host adapters, health, model usage and run preparation.
