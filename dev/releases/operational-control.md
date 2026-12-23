# Keep work moving across hosts

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-release-operational-control; sources: release, lane and project records. Do not edit. -->
[Strategy](../strategy.md)
<!-- block:delivery-links:end -->

**Release:** operational-control

**Status:** draft

**State:** Proposed on 20 December 2026. Scope and opening await the owner.

**Owner:** not assigned

**Release lead:** not assigned

**Board:** not opened

## Intent

When a lane stalls, the Lead should be able to tell why, the next holder should see the obligation, and the authorized host should wake that holder once. Treat these as three parts of one recovery exercise. Reading a signal must never itself start a worker.

## Proposed scope

As of 20 December, the three project proposals below are open PRs. [Review policy #631](https://github.com/banodoco/otto/pull/631) names them. That does not assign them to a lane. Follow the records PRs until the canonical project directories land.

| Proposed lane | Candidate projects | Why together |
| --- | --- | --- |
| Work visibility | [Momentum and stall visibility #634](https://github.com/banodoco/otto/pull/634) and [Actor agenda #630](https://github.com/banodoco/otto/pull/630) | A pulse explains what stopped. The agenda answers who owes the next action. Both read existing work and must agree on evidence and scope. |
| Controller | [Otto Controller #636](https://github.com/banodoco/otto/pull/636) | Waking a process, handling a replay and stopping a host have consequences beyond the read-only views. Keep host authority with this lane. |

## Timeline

1. **Before assigning a project**, verify its records on main, review its open decisions with the owner and record the proposed holder. In particular, AG-D1 decides placement. Do not silently add Actor agenda to the running Dispatch lane. Create lane briefs and membership links only for accepted projects. If a proposal moves elsewhere, keep the handoff here and leave ownership there.
2. **Visibility can start with the pulse.** Resolve MV-D1 through MV-D6. Prove the difference between movement on a project branch, integration into a release and delivery to users. Show a justified wait, the named next actor and an expired justification. This work need not wait for a controller or a cloud trial.
3. **Agenda can start from the existing queue.** Check [TD-6b](../projects/task-dispatch-and-flow/tasks.md) and [OC-3](../projects/organisational-communication/tasks.md) in the intended pin before consuming queue and message evidence. A missing reader leaves that claim open. Start with fixtures if approved. Replacing the holder must preserve pending obligations, and a message alone must not clear one.
4. **Controller can progress in parallel** after the absorbed `P4-D1`..`P4-D5` decisions ([Headless runtime and relay boundary](../projects/p4-headless-runtime-and-relay-boundary/inputs.md#absorbed-decisions-from-the-retired-otto-controller-pack)). Reuse the [improvement loop's schedule projection](../projects/live-improvement-loop/chunks/C9-brief-derived-schedules.md) and agree on claim ownership with [Runtime and allocation](organisations/briefs/runtime-and-allocation.md). Prove an overlapping tick and a restart locally before a separately approved remote trial. Keep the existing supervisor, schedule and lease authorities. The controller's own packaging card is **P4-6b**.

## Qualification and cut line

Give a waiting task a real dependency, advance the clock, replace the holder and replay the same wake. The Lead sees why the task waited. Only the replacement sees the open obligation, the host claims the occurrence once and the task clears only on authoritative evidence. Challenge a stale binding and a missing provider. If the remote trial is held, report local results separately. Never infer permission to shut down a host from a quiet agenda.

This is a candidate for the next operational release, independent of [pack selection](extensions.md). Neither paid infrastructure nor a switch of the live controller follows from accepting this draft.
