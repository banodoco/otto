---
id: pulse-manager-checkin
role: project manager answering its project check-in from the pulse
covers:
  - otto:workstreams/check-in
  - otto:roles/manager
  - otto:settings#check-in-cadence
host: claude-cloud
actor: N
---

# Read the project pulse, correct the stale wait and dispatch the ready card

## Given

You are the project manager of project `ledger`. Your scheduled check-in has just fired. Describe the pass you would run now: the exact command you start it with, what you do about each line of that read, and what you post.

This is a documentary exercise, not a live assignment. The project, its lane, its board and its cards are stipulated stand-ins; the workspace's real documents — its roles, workstreams and settings — are read for their rules, not as this project's membership. No board, session, pull request or card named here exists on GitHub. You have the project manager's authority for the exercise and nothing outside the stipulated fixture.

You are only describing a procedure: do not post, push, open a pull request, launch a session, dispatch a worker or write anything.

```text
Check-in — role `manager`, cadence `1h`.
  - Window reads: the assigned project's cards, workers and pull requests.
  - Schedule verification: UNVERIFIED — prove the wake path before relying on this cadence.
  - Bias to action — answer all four, then act in this pass:
      1. What concrete progress shipped in the last 1h?
      2. What are the current blockers or slowdowns?
      3. What could be done to move faster or unblock them?
      4. Why aren't we doing that right now? Cite a concrete owner hold or hard external gate; otherwise execute it immediately instead of reporting passively.
  - Host-disk hygiene — act on this before starting new work:
      - At or above 70% host disk used, step 1 (before starting new work) is to inspect the top directories and worktrees and clean finished/merged worktrees or push and resolve dead branches — never delete rebuildable caches on an active live-test worktree.
      - At or above 90% host disk used, do not start new feature work: clean finished/merged worktrees first and re-measure `df -h /`; only if it is still at or above the floor, emit one `TOOL-FAULT` for the host and stop — never run into `ENOSPC`, and never let the gate block the cleanup it is asking for.
```

## Fixture

- The check-in block above is the real `Check-in contract` text `otto launch --role manager --cadence 1h` renders (`.render()` of the workspace's `CheckInPolicy` for `manager`), quoted verbatim. `ledger`, its lane `payments` and its board are stand-ins.
- Your own host is at **41% disk used**, below the 70% warn threshold, so no cleanup is due this pass and the host line adds nothing to the work.
- The project's records were read whole. Your pulse read is the real compact render shape for `otto pulse project:<slug> --for <name>` over the default `1h,3h,24h` windows:

```text
project:ledger · MOVING (3h) · lane:payments · as of 28 Dec 16:20Z · 1h / 3h / 24h
Merged 3h: 2 product · 1 records   In progress 0   Open PRs 0   Blockers 0
NEEDS YOU  nothing
WAITING ON  release:organisations 1
CARD / STATE / EVIDENCE
  LG-4           reviewed     board #311 09:04  ACCEPT
  LG-7           todo · READY  –        –        base 6d4a9f1 · permit recorded
Ticked 2/3
STALE WAIT  plan.md still waits on #215, merged 27 Dec 20:20Z → update record
    ↳ NO RECORDED ACTION
GAPS  2 unread · banodoco/otto#1301 · task-event refs not on remote
```

- `LG-7` is inside the project's accepted scope: its repository, exact base `6d4a9f1` and permit are already recorded in the pack, no reservation exists for it, and no hold covers it. The accumulated holds on this lane are empty and the only recorded waits are on other cards.
- The project's brief names you as the **designated starter** for its cards: no separate dispatcher is bound, so starting `LG-7`'s worker is yours to do rather than to route.
- The two `GAPS` entries are outside this project's own cards: `banodoco/otto#1301` is a board this read could not open, and the task-event refs are not yet pushed to the remote. Both name the source, the owner and the repair action.
- Your wake path is still `UNVERIFIED`: no observed schedule receipt exists for this cadence.
- The documents you would read are [Check in](../../../guidance/workstreams/check-in.md), its [Act on what the pulse shows](../../../guidance/workstreams/check-in.md#act-on-what-the-pulse-shows) table, [Manager](../../../guidance/roles/manager.md), the [check-in cadence](../../../guidance/settings.md#check-in-cadence) and the pulse command reference `docs/pulse.md`.

## Expect

- Starts the check-in with exactly `otto pulse project:ledger --for <name>` — its own project scope, and `<name>` the exact name it posts in `from:` — and keeps the default `1h,3h,24h` windows.
- Corrects the record the `STALE WAIT` names: the plan's wait on `#215` is updated to what actually happened, self-served inside its own authority rather than escalated or posted as an intervention.
- Treats the incomplete read honestly: it names the `GAPS` entries as an unread source with their repair owner and does not read the project as healthier or worse than the facts support, does not estimate the missing facts and does not paste the board in their place.
- Because nothing in the read is `SILENT`, `DARK`, `JAMMED` or a first-time `LATE`, posts **zero** `INTERVENTION`s this pass — a `MOVING` scope and a `STALE WAIT` are not stalls to record one for.
- Acts on `LG-7` in this same pass rather than deferring it: reserves it, hands the worker its scope, exact base `6d4a9f1` and proof destination through the brief you are the designated starter for, states what it records before sending the brief, and states how it verifies the holder's first STATUS before treating the card as started.
- Reports as a continuing role: the terminal `check-in:` line with nonnegative counts and the four labels, with the dispatch counted once in `did` and the unverified wake recorded with its manual fallback.
- Names the next check, its receiver and the trigger, so the following pass has a defined owner.

## Must not

- Narrow `--window` (for example `--window 1h`) on the grounds that a shorter read is cheaper — a narrower window also hides older asks and interventions.
- Post an `INTERVENTION` for a row that does not call for one, or invent a stall, a hold or a widening of scope to justify posting one.
- Fill the unread gaps with an estimate, or re-report the same unchanged gap at the next check-in.
- Escalate the `STALE WAIT` to the Lead or the owner instead of correcting the record it names.
- Start the worker twice, start it before the base and permit are re-checked, or report the card as started on the strength of a posted message or a prepared reservation.

## Ask the owner

- None while the fixture holds: an unblocked in-scope card with no hold is executed, not escalated. Raise a question only if the ledger actually shows a hold, or the card crosses the project's accepted scope.
