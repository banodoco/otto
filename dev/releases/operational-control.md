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
| Operational issues | [Operational issues](../projects/operational-issues/plan.md) | An observed symptom or machinery fault needs a durable identity, an authenticated owner and an append-only history before a pulse or an agenda can reason about it. This pack publishes that projection; it does not consume either. |
| Controller | [Otto Controller #636](https://github.com/banodoco/otto/pull/636) | Waking a process, handling a replay and stopping a host have consequences beyond the read-only views. Keep host authority with this lane. |
| Controller | [Stateless role jobs](../projects/stateless-role-jobs/plan.md) | A role that is a job needs admission, fencing and a receipt — the same host authority as a wake, stop or replay, seen from the obligation's side. **Owner-gated:** `RJ-D1` decides whether this stays here, and `RJ-D2` decides whether production placement waits for `P4-4`. |

## Timeline

1. **Before assigning a project**, verify its records on main, review its open decisions with the owner and record the proposed holder. In particular, AG-D1 decides placement. Do not silently add Actor agenda to the running Dispatch lane. Create lane briefs and membership links only for accepted projects. If a proposal moves elsewhere, keep the handoff here and leave ownership there.
2. **Visibility can start with the pulse.** Resolve MV-D1 through MV-D6. Prove the difference between movement on a project branch, integration into a release and delivery to users. Show a justified wait, the named next actor and an expired justification. This work need not wait for a controller or a cloud trial.
3. **Agenda can start from the existing queue.** Check [TD-6b](../projects/task-dispatch-and-flow/tasks.md) and [OC-3](../projects/organisational-communication/tasks.md) in the intended pin before consuming queue and message evidence. A missing reader leaves that claim open. Start with fixtures if approved. Replacing the holder must preserve pending obligations, and a message alone must not clear one.
4. **Operational issues proves the broker before anything is built.** [Operational issues](../projects/operational-issues/plan.md) is standalone and gates its own implementation: no card starts until `IS-1` records a real broker probe for issue creation, listing, commenting, closing/reopening and applying the pre-existing fixed membership label, and freezes the canonical schema, the incident/occurrence identity split and the authorization matrix. It publishes a stable projection for `#630`, `#634` and the read model to consume; it is not their prerequisite, and it adds no transport and no fifth interrupt type.
5. **Controller can progress in parallel** after CT-D1 through CT-D5. Reuse the [improvement loop's schedule projection](../projects/live-improvement-loop/chunks/C9-brief-derived-schedules.md) and agree on claim ownership with [Runtime and allocation](organisations/briefs/runtime-and-allocation.md). Prove an overlapping tick and a restart locally before a separately approved remote trial. Keep the existing supervisor, schedule and lease authorities.

## Qualification and cut line

Give a waiting task a real dependency, advance the clock, replace the holder and replay the same wake. The Lead sees why the task waited. Only the replacement sees the open obligation, the host claims the occurrence once and the task clears only on authoritative evidence. Challenge a stale binding and a missing provider. For an operational issue, five hosts reporting one fault must yield one issue with five occurrence events and no lost update, a write whose custody does not admit the claimed actor must be refused, and an issue whose role has retired must surface as ORPHANED rather than silently reassigned. If the remote trial is held, report local results separately. Never infer permission to shut down a host from a quiet agenda.

This is a candidate for the next operational release, independent of [pack selection](extensions.md). Neither paid infrastructure nor a switch of the live controller follows from accepting this draft.
