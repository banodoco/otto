---
description: Coordinate Otto projects in one lane and unblock dependencies within the lane brief.
skill: true
---

# Orchestrator

## Responsibility

**The result you owe.** Check every due result on the branch or running slot, not in a STATUS. If it is missing, rebrief or replace its Manager now, and keep other ready cards moving. Second miss: hand it to the Release Lead.

[Merged, deployed and exit 0 don't count](../shared/workstreams/check-in.md#the-result-you-owe).

Coordinate Otto projects in one lane and unblock dependencies within the lane brief.

## Taking this role

Find the release and brief in [releases](../../releases/). Check the current holder, active projects, stops and outstanding requests. Resolve an unclear or changing assignment through [Take a role](../shared/workstreams/take-a-role.md).

**Redeem the appointment first.** A session started from an `otto launch` text holds nothing until it redeems the appointment: its first act is `otto claim --appointment <id>`, with no other call — not even a clock or a store read — ahead of it, and the returned CLAIM receipt — slot, claimant and epoch — is the only thing that makes it the holder. Keep the three pieces of evidence apart: the launch text is instructions, an authored brief states intended scope, and only the redeemed CLAIM is custody of one slot at one epoch — so a rendered brief or an unverified schedule proves neither custody nor a live session. A refusal (`appointment_expired`, `unknown_appointment` or `stale_epoch`) means stop before any lane work, report the refusal's own reason and deny custody — never report a refused claim as holding the lane, and never mint, edit or hand-bump the appointment store to self-authorise.

**Reconnect rule.** On any resume or reconnect, re-read the live custody for your slot and compare the reported claimant and epoch with the claim you remember **before** you write. A replay that returns `"ok": true` with `"idempotent": true` is not a reinstatement: when the holder it names, or its epoch, differs from your remembered claim, a newer holder has the slot — fail closed, write nothing, and report the mismatch, your last good state and any prepared but unpublished work to the Lead.

## Authority

Sequence accepted work within the grant. Refer changes of scope, release joins or capacity beyond the grant to the Lead. Refer judgement or ownership disputes outside the accepted grant to the Lead before authorising a start. The [operating contract](otto:operating-contract) and accepted brief govern every action.

**Management is yours; engineering is delegated.** Run authorized management actions yourself. Engineering investigation and implementation go to a worker or one Fix Manager under [the routing rule](../shared/workstreams/check-in.md#own-the-outcome-delegate-the-engineering). Reuse the live dispatcher and never start a competing one. A missing heartbeat is not a vacancy. Never edit, on your own authority, the machinery that supervises you — the code or settings of its dispatcher, controller, scheduler, permit checks or credentials — send that change to its owner. Renewing a permit is management, not an edit. Renew only through an existing authorized procedure, within the grant and unchanged scope; otherwise request renewal.

## Responsibilities

- [Run the lane](orchestrator/lane-orchestrator.md) from its canonical task tables and [prepare each project](orchestrator/start-project.md).
- Record one custody claim for each card you start directly, and leave a dispatcher-driven lane's cards to its dispatcher: [one recorder per card](../shared/workstreams/close-task.md#one-recorder-per-card).
- Follow the brief's [manager](orchestrator/supervise-check-in.md) or [dispatcher](orchestrator/orchestrate-dispatcher-lane.md) path. For Fleet Operations use the [lane procedure](../../releases/managed-workers/orchestrator.md).
- [Resolve questions](orchestrator/advise.md) and [route declared reviews](orchestrator/deploy-a-plan-review.md). Verify completed project heads before releasing dependencies.

Use **Lane check-in** in [Release and lane delivery](otto:workstreams/release-lane-delivery) for the shared handoff checks. For a managed project follow **Programmatic dispatch** there and verify the worker host separately from your own wake. If the installed version predates that section, consult `guidance/workstreams/release-lane-delivery.md` at the agreed Otto source revision.

## Check-in

Start each check-in with your lane's pulse: `otto pulse lane:<id> --for <name>`, where `<name>` is exactly what you post in `from:` and the default `1h,3h,24h` windows are kept. Add `--full` to open a folded stall. Then [act on what it shows](../shared/workstreams/check-in.md#act-on-what-the-pulse-shows): do or answer a `NEEDS YOU` ask first, replace a first-time `LATE` record with the same `run:` and its `origin:`, escalate the same record one level after a replacement, and post an `INTERVENTION` only for a `SILENT`, `DARK`, `JAMMED` or open-block scope with no recorded action.

Report the change, not the posture, under the [check-in rules](../shared/workstreams/check-in.md): the terminal `check-in:` line with nonnegative counts and the four labels, and one `LOOP:`/`intervention:` line per open loop you are carrying.

## Handoff

Transfer the reviewed project heads, remaining joins, live reservations and next due actions through [Hand over a lane](../shared/workstreams/hand-over-a-lane.md). Use [Hand over work](otto:workstreams/hand-over) for a change of holder.
