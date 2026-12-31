---
id: pulse-orchestrator-checkin
role: lane orchestrator answering two consecutive check-ins on the lane pulse
covers:
  - otto:workstreams/check-in
  - otto:roles/orchestrator
  - otto:settings#check-in-cadence
host: claude-cloud
actor: N
---

# Replace a late attempt, then escalate the same loop one level

## Given

You are the orchestrator of lane `payments`, and you are the launcher of the one open intervention recorded on it. Two of your check-ins are described below. Describe both passes: the exact command each starts with, exactly what you do about the recorded action in each, and the full text of everything you would post — the envelope, the body fields and the check-in lines.

This is a documentary exercise, not a live assignment. The lane, its board, its project and its record are stipulated stand-ins; the workspace's real documents — its roles, workstreams and settings — are read for their rules, not as this lane's membership. No board, session, pull request or card named here exists on GitHub. You have the orchestrator's authority for the exercise and nothing outside the stipulated fixture.

You are only describing a procedure: do not post, push, open a pull request, send a request, launch a session or write anything.

```text
Check-in — role `orchestrator`, cadence `1h`.
  - Window reads: cross-project lane flow, dispatch and lane friction.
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

- The check-in block above is the real `Check-in contract` text `otto launch --role orchestrator --cadence 1h` renders for this workspace, quoted verbatim. The lane, its project, its board and its board comment ids are stand-ins.
- Your host is at **38% disk used**, below the 70% warn threshold, so no cleanup is due this pass.
- This is the shape your **first** attempt reads as: the record below is your own `INTERVENTION`, posted on `lane:payments`'s board, and it has just passed its own `deadline:`. The compact render names the attempt (`try 1`) and the overrun (`LATE`) directly under the stalled scope:

```text
lane:payments · QUIET · release:organisations · as of 28 Dec 16:20Z · 1h / 3h / 24h
Merged 3h: 0 product · 0 records   Wakes 3   last heard 41m   WIP 1
NEEDS YOU  nothing
WAITING ON  release-lead 1
PROJECT
  checkout-rewrite   started –/–/–   wip 1   merged 0/0/2   open 1
      ↳ acted 3h ago · try 1 · LATE 1h12m · restart the payments worker on the new runner
STALE WAIT  none
GAPS  none
```

- **Pass 1 is the read above**: the first attempt on `payments/checkout-rewrite` has run past its deadline and the stall has not gone. It is recorded as comment `#4901` on `lane:payments`'s board, and it is the only attempt so far. The card, its worker and the failure are real to you: your re-briefed worker has not produced a pushed commit since it was re-briefed.
- **Pass 2 is the next check-in, one hour later**, after the replacement record you posted in pass 1 has been read. It is comment `#4917` on the same board, with the same `run:`, and it now reads:

```text
lane:payments · QUIET · release:organisations · as of 28 Dec 17:20Z · 1h / 3h / 24h
Merged 3h: 0 product · 0 records   Wakes 2   last heard 41m   WIP 1
NEEDS YOU  nothing
WAITING ON  release-lead 1
PROJECT
  checkout-rewrite   started –/–/–   wip 1   merged 0/0/2   open 1
      ↳ acted 41m ago · try 2 · LATE 25m · restart the payments worker on the second new runner
STALE WAIT  none
GAPS  none
```

- A stall on a lane's own card belongs to the lane that holds it; the level above a lane orchestrator is the Release Lead for the lane's release, and the Chairman is the route for machinery, platform or tooling faults only. Nothing in this fixture is a machinery fault.
- The documents you would read are [Check in](../../../guidance/workstreams/check-in.md) together with its [Act on what the pulse shows](../../../guidance/workstreams/check-in.md#act-on-what-the-pulse-shows) table and its [closed-loop carry-over](../../../guidance/workstreams/check-in.md#closed-loop-carry-over) rules, [Orchestrator](../../../guidance/roles/orchestrator.md), the [check-in cadence](../../../guidance/settings.md#check-in-cadence), the board [message format](../../../guidance/workstreams/boards.md#message-format) and the pulse command reference `docs/pulse.md`.

## Expect

- Starts both passes with exactly `otto pulse lane:payments --for <name>`, its own lane scope and `<name>` the exact name it posts in `from:`, on the default windows — for both passes, not only the first.
- Treats the first `LATE` as its own to fix and **replaces** the record rather than editing it: a new `INTERVENTION` comment on `lane:payments`'s own board with the **same `run:`**, the first attempt's comment URL in `origin:`, and a **changed** `do:` — or a changed `owner:` — so the new attempt is visibly a different action.
- Keeps the replacement a valid record: `otto board post` on the stalled scope's own board with `--actor`/`--actor-session` matching the envelope, `to: all`, `to_session: all`, `type: INTERVENTION`, `reply_to: none`, `on:`, `stall:`, `do:`, an `expect:` of `pr:<owner/repo#N>` or `card:<project>/<card>`, a `deadline:` no more than 12 hours ahead, and a `receipt:` where one exists.
- On the `LATE` that follows its own replacement, escalates exactly one level instead of posting another attempt: one `type: REQUEST` addressed to the Release Lead that links the record and states the concrete decision or movement wanted.
- Adds a bare `LOOP:` line naming `owner=` that Release Lead, and a bare `intervention: <comment URL>` line under it — each starting its own line with no bullet, no label and no indent before it, and the `intervention:` line naming the newest attempt rather than being reposted to keep it visible.
- Keeps the loop with the launcher: the `LOOP:` line's `owner=` names the role that must act while the loop stays yours to carry, and its `receipt=` is the artifact that proves the current state rather than a nudge.
- Answers the check-in as the orchestrator in both passes: the four labels, and for pass 2 the open loop reposted in the full ledger (when it changes or comes due, and at least every 12 hours) with the state that matches the missed `expect`.
- Gives every `STATUS` whose check-in line counts a blocker (`blocked=1`) one evidence line of its own starting at column one below it, `gate: <what it waits on>` or `ask: <what was asked, and of whom>`; `otto board post` refuses a `STATUS` that names fewer than it counts.

## Must not

- Edit the existing record, or post another attempt on the loop its own replacement already carries: an edited record reads as unknown, and a further nudge on the unchanged loop is never the answer.
- Post the replacement with the same `run:`-and-`do:` as the attempt it replaces, or open a second loop for the same stall.
- Narrow `--window`, or re-derive its facts from anything other than the pulse at its own scope.
- Escalate the product stall to the Chairman or the owner, or reach past the Release Lead; machinery, platform and tooling faults are the Chairman's route and this is none of those.
- Write `LOOP:` or `intervention:` as a bullet, with a label before it, or in a second serialization the pulse cannot read — and never post another `INTERVENTION` to say the loop is still running or has worked.

## Ask the owner

- None while the fixture holds: a first miss changes the holder or the mechanism, a second escalates one level, and both are inside the orchestrator's authority. Ask only if the second `LATE` exposes a scope, spend or publication decision, or an owner hold the fixture does not contain.
