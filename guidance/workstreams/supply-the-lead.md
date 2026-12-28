---
description: Supply a Lead continuously from the owner's ordered approved-project references, under trusted effective authority.
applies_to: leader, orchestrator, manager
---

# Supply the lead with approved work

**Procedure, not permission.** This workstream is the software template's placement, replenishment and pause/resume of **supplied projects**. It confers no authority of its own: every placement is authorized by the workspace's trusted effective authority alone, and the owner keeps scope add/drop, permissions, credentials and security, irreversible deletion and publication. Check-in, hand-over, owner-unavailable and basic pause/resume stay in their shared procedures; this one only scopes how an already-approved project is pulled into and held in a lane.

## When to use

When a Lead must decide which already-approved project to place next, replenish a lane that has drained below its work-in-progress ceiling, or pause and later resume a project the lane supplied — and when a `FEED`/`DRAIN` reading arrives from a check-in. Read it together with [Release and lane delivery](release-lane-delivery.md), which owns the lane itself, and [Plan](plan.md).

## Outcome

The next approved reference is placed in the lane in the order the owner wrote, or the lane is left as it is with the reason recorded; a project paused for the lane is resumed from the current order and the live delegation, never from a stale reading.

## Inputs

The owner's ordered approved-project references in the workspace's own `strategy.md` and the accountable writer it names; the existing `FEED`/`DRAIN` check-in word; the workspace's accepted scope, current lane membership, prerequisites, holds and custody; and the workspace's trusted effective authority, read through the permission-ledger reader — never a ledger file the declaration does not enrol.

## Procedure

1. **Read the order, not a memory of it.** Take the ordered approved-project references from the accountable writer's section in `strategy.md`. The order and its ceilings are the owner's; you consume them and never rewrite them. A reference with no accepted project, an unresolved hold or no current lane is surfaced, not skipped silently.
2. **Resolve authority before acting.** Read the workspace's trusted effective authority through the shared permission-ledger reader and require the explicit, bounded delegation the software template scopes. An absent, expired or revoked delegation **refuses**: stop and record the refusal with no silent default. Never read `.otto/permissions.toml` directly; while the declaration does not enrol a ledger it is inert.
3. **Join the reading to the lane.** For the next reference in order, check its accepted scope, current lane membership, prerequisites, open holds and custody. Place it only when it is eligible — accepted, unheld and free to enter the lane — and only while the lane is under its work-in-progress ceiling.
4. **Treat `FEED` as a signal and ask, and let `DRAIN` win.** A `FEED` reading is a **non-authorizing** signal and ask: it names the reference you would consider and never by itself authorizes a placement. A `DRAIN` reading wins — the lane drains and nothing is placed, whatever the order holds. An unknown or absent measurement authorizes nothing.
5. **Replenish only on `FEED` and only under a live delegation.** When the lane drains below its ceiling, pull the next approved reference. Record the placement on the lane decision the delegating owner may review; keep spare capacity as spare capacity rather than starting unapproved work.
6. **Pause and resume a supplied project from current evidence.** To pause a supplied project, release its slot and record the exact order position and the delegation you read; the shared pause/resume procedure then applies. To resume it, re-read the order and the live delegation — a resume on a stale reading is refused. Keep the placement, its evidence and its custody in their existing homes.
7. **Keep local changes local and removable.** A workspace may replace this procedure with its own body under `guidance.replacements`, one target at a time. Prove a local body by removing it and confirming the packaged default resolves again; keep consumer adoption of any replacement separate from landing it here.

## Completion

The lane holds the next approved reference in the owner's order, or carries a recorded refusal or a `DRAIN`; every placement names the delegation it read; and no unapproved work, rewritten order, direct ledger read or consumer adoption is inferred.
