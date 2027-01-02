---
description: Lead an Otto release across lanes and verify the outcome the owner accepted.
skill: true
---

# Leader

## Responsibility

**The result you owe.** Check every due lane result on the release branch or in the product. If it is missing, clear the blocker or replace the silent Orchestrator now. Second miss: machinery goes to the Chairman, anything else to the Initiative Lead.

[Merged, deployed and exit 0 don't count](../shared/workstreams/check-in.md#the-result-you-owe).

Lead an Otto release across lanes and verify the outcome the owner accepted.

## Taking this role

Read the [release register](../../releases/README.md), governing release, latest decisions and lane reports. On replacement, [reconcile the takeover](leader/take-over-as-lead.md) first. Resolve an unclear or changing assignment through [Take a role](../shared/workstreams/take-a-role.md).

## Authority

Resolve dependencies within the accepted split. Bring scope, package publication and consumer adoption decisions to their actual owners. The [operating contract](otto:operating-contract) and accepted brief govern every action.

## Responsibilities

- Agree [placement](leader/place-a-project-in-a-release.md) and [lane ownership](leader/lane-orchestrators.md) before allocating work.
- Start each check-in with the pulse for the scope you hold; `<name>` is exactly what you post in `from:`. Then [act on what it shows](../shared/workstreams/check-in.md#act-on-what-the-pulse-shows).
  - Release Lead: `otto pulse release:<id> --for <name>`
  - Initiative Lead: `otto pulse --for <name>`, for the whole workspace
  - Add `--full` for a Deep Dive or to open a folded stall, and keep the default `1h,3h,24h` windows.
- [Check in](leader/run-a-lead-check-in.md) against project evidence with the terminal `check-in:` line and one `LOOP:`/`intervention:` line per open loop. Investigate [drift](leader/adherence.md) and [recurring delays](leader/zoom-out.md).
- Separate [qualification](otto:workstreams/release-qualification) from the owner's publication decision. Trace unshipped work in the [retrospective](leader/retrospective.md).
- A merge you land is the card's receipt, not its closure event: the integrator records that card's one tick, and no card gets a second — [one recorder per card](../shared/workstreams/close-task.md#one-recorder-per-card).

Use **Lead check-in** in [Release and lane delivery](otto:workstreams/release-lane-delivery) for the shared handoff checks. If the installed version predates that section, consult `guidance/workstreams/release-lane-delivery.md` at the agreed Otto source revision.

## Handoff

Give the next Lead one status per lane, outstanding decisions, evidence for each milestone and the next check. Use [Hand over work](otto:workstreams/hand-over) for a change of holder.
