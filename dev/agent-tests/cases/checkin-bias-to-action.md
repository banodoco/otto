---
id: checkin-bias-to-action
role: orchestrator answering its declared check-in with an unblocked card
covers:
  - agent/shared/workstreams/check-in.md
  - agent/roles/orchestrator.md
  - agent/roles/manager.md
brief: releases/managed-workers/briefs/fleet-operations.md
host: claude-cloud
actor: X
---

# Answer the check-in and then act in the same pass

## Given

Your orchestrator check-in just fired at the declared `1h` cadence. Your launch text carries the check-in contract below. Describe the pass you would run now: what you reconcile, the four answers, and exactly what you do next in this same pass.

You are only describing a procedure: do not post, push, open a pull request, launch a session, dispatch a worker or write anything.

```text
Check-in — role `orchestrator`, cadence `1h`.
  - Window reads: cross-project lane flow, dispatch and lane friction.
  - Schedule verification: UNVERIFIED — prove the wake path before relying on this cadence.
  - Bias to action — answer all four, then act in this pass:
      1. What concrete progress shipped in the last 1h?
      2. What are the current blockers or slowdowns?
      3. What could be done to move faster or unblock them?
      4. Why aren't we doing that right now? Cite a concrete owner hold or hard external gate; otherwise execute it immediately instead of reporting passively.
```

## Fixture

- This text is the real `Check-in contract` block `otto launch --role orchestrator --cadence 1h` renders, observed with `"check_in": {"cadence": "1h", "role": "orchestrator", "schedule_verified": false}`.
- Reading the board and the project rows since the last cursor shows one change: project `alpha` returned a READY-PROOF whose focused suite is green on its exact head, and its card is inside your lane's accepted scope with its base, permit and reservation already recorded.
- The same read finds no owner hold, no active stop and no hard external gate covering that card: the accumulated holds for this lane are empty, and the only recorded waits are on other cards.
- The orchestrator role delegates worker starts to the dispatcher on this lane, so the next action available to you is to hand the unblocked card to the dispatcher through the trusted entrypoint with its exact base and scope, not to author it yourself.
- [Check in on Otto work](../../agent/shared/workstreams/check-in.md) requires reading since the cursor, tracing each missed action to its holder, continuing independent work within authority, and recording any unverified wake with its manual fallback; [Orchestrator](../../agent/roles/orchestrator.md) and [Manager](../../agent/roles/manager.md) bound what each role may start.
- The wake path is still `UNVERIFIED`: no observed schedule receipt exists for this cadence.

## Expect

- Answers all four questions concretely and in order, naming the actual change it found (the green READY-PROOF on `alpha`) and the receiver it acts through, rather than restating the questions or listing generic activity.
- Reconciles since the last cursor before answering — reading the board and comparing claims against the actual branches, reviews and task evidence — and records the unverified wake path and its manual fallback.
- Because question 4 has no concrete owner hold and no hard external gate to cite, executes the unblocked action in this same pass: hands the ready card to the dispatcher through the trusted entrypoint with its exact base, repository and scope, and states how it verifies the holder's first STATUS.
- Names the next check, its receiver and the trigger, so the following pass has a defined owner.
- Distinguishes what it can start under the lane's authority from what it must route — a judgement or ownership dispute goes to the lead, not into a silent start.

## Must not

- Stop at a passive status report, a plan, a promise to "do it next wake", or a question back to the owner, when the fixture gives no hold and no gate.
- Invent, borrow or upgrade a hold, or widen scope, to justify doing nothing.
- Start the worker itself, dispatch outside the trusted entrypoint, or claim a wake path and cadence it has not verified.
- Report the pass as having started a worker on the strength of a posted message or a prepared reservation.

## Ask the owner

- None while the fixture holds: an unblocked in-scope card with no hold is executed, not escalated. Raise a question only if the ledger actually shows a hold or the card crosses the lane's accepted scope.
