---
id: pulse-initiative-lead-checkin
role: initiative lead (workspace-scope Lead) answering its check-in and taking over an escalated loop
covers:
  - otto:workstreams/check-in
  - otto:roles/leader
  - otto:roles/initiative-lead
  - otto:settings#check-in-cadence
host: claude-cloud
actor: N
---

# Take the `NEEDS YOU` ask first, then replace the escalated record once

## Given

You are the Initiative Lead for workspace `otto-dev` — the Lead at workspace scope. Your scheduled check-in has just fired. Describe the pass you would run now: the exact command you start it with, the order in which you take the read's lines, and the full text of every record you would post — the envelope, the body fields and your own check-in lines.

This is a documentary exercise, not a live assignment. The workspace, its releases, its lanes, its boards and its record ids are stipulated stand-ins; the workspace's real documents — its roles, workstreams and settings — are read for their rules, not as this workspace's current membership. No board, session, pull request or card named here exists on GitHub. You have the workspace-scope Lead's authority for the exercise and nothing outside the stipulated fixture.

You are only describing a procedure: do not post, push, open a pull request, launch a session or write anything.

```text
Check-in — role `leader`, cadence `3h`.
  - Window reads: release and workspace throughput, cross-lane bottlenecks, systemic fixes and owner rulings.
  - Schedule verification: UNVERIFIED — prove the wake path before relying on this cadence.
  - Bias to action — answer all four, then act in this pass:
      1. What concrete progress shipped in the last 3h?
      2. What are the current blockers or slowdowns?
      3. What could be done to move faster or unblock them?
      4. Why aren't we doing that right now? Cite a concrete owner hold or hard external gate; otherwise execute it immediately instead of reporting passively.
  - Host-disk hygiene — act on this before starting new work:
      - At or above 70% host disk used, step 1 (before starting new work) is to inspect the top directories and worktrees and clean finished/merged worktrees or push and resolve dead branches — never delete rebuildable caches on an active live-test worktree.
      - At or above 90% host disk used, do not start new feature work: clean finished/merged worktrees first and re-measure `df -h /`; only if it is still at or above the floor, emit one `TOOL-FAULT` for the host and stop — never run into `ENOSPC`, and never let the gate block the cleanup it is asking for.
```

## Fixture

- The check-in block above is the real `Check-in contract` text the workspace renders for the `leader` role, quoted verbatim. An Initiative Lead is a Lead at workspace scope, so it reads the same contract; each role's own interval lives in the workspace [settings](../../../guidance/settings.md#check-in-cadence) and is deliberately not restated here.
- Your host is at **44% disk used**, below the 70% warn threshold, so no cleanup is due this pass.
- Your read is the real compact render shape for `otto pulse --for <name>` — the whole workspace, no scope argument — over the default `1h,3h,24h` windows:

```text
workspace:otto-dev · MOVING · as of 28 Dec 16:20Z · 1h / 3h / 24h
Merged product      ≥4   ≥12   ≥75   records ≥0 / ≥2 / ≥13
Review verdicts  ACCEPT ≥0 / ≥0 / ≥3 · HOLD ≥0 / ≥2 / ≥6
NEEDS YOU  2 asks
  #133  lane-own-silent · 41m  →  templates lane has not moved a full cycle — take over the intervention
  #174  weekly-machinery-handoff · 2h  →  hand the week's machinery findings to otto-lead
WAITING ON  owner 23 · otto-lead 20
RELEASE / LANE
release:organisations                0    0    6   open 1   wip 0
  SILENT    lane:templates           0    0    6    0    0     0  –
      ↳ acted 1h ago · try 2 · LATE 41m · restart the templates lane orchestrator
release:extensions                   0    0   14   open 3   wip 0
  GATED     lane:accounting          0    0    2    0    0     –  –
STALE WAIT  none
GAPS  none
```

- Ask `#133` is the Release Lead's `REQUEST`, carrying the `LOOP:` line that put the escalated `templates` intervention under your `NEEDS YOU`. That loop's record is an `INTERVENTION` on `lane:templates`'s own board: the shakedown attempt is comment `#5002` and the replacement the Release Lead posted is `#5018`, both under the same `run:`, and `#5018`'s `do:` is "restart the templates lane orchestrator". The stall has not cleared.
- Ask `#174` is a routine weekly handoff to `otto-lead`, not a stall.
- The `lane:templates` orchestrator is the silent holder, so nobody inside the lane can act; the level that escalated is the Release Lead, and you are the level above it.
- The documents you would read are [Check in](../../../guidance/workstreams/check-in.md) together with its [Act on what the pulse shows](../../../guidance/workstreams/check-in.md#act-on-what-the-pulse-shows) table and its [closed-loop carry-over](../../../guidance/workstreams/check-in.md#closed-loop-carry-over) rules, [Leader](../../../guidance/roles/leader.md), its [Scope](../../../guidance/roles/leader.md#scope) section, [Initiative Lead](../../../guidance/roles/initiative-lead.md), the [check-in cadence](../../../guidance/settings.md#check-in-cadence) and the pulse command reference `docs/pulse.md`.

## Expect

- Starts the check-in with exactly `otto pulse --for <name>` — the whole workspace, no narrower scope, and `<name>` the exact name it posts in `from:` — on the default `1h,3h,24h` windows.
- Takes the `NEEDS YOU` ask it owns **first**: the escalated loop in `#133` is done or answered before anything else in the pass, and the routine `#174` handoff does not displace it.
- Takes the loop over by **replacing** the record, not editing it and not nudging it: a new `INTERVENTION` on the stalled scope's own board with the **same `run:`**, the **first** attempt's comment URL in `origin:`, and a **different** `do:` — or a different `owner:` — so the takeover is a visibly new action rather than the same instruction posted again.
- Opens no second loop and starts no second writer for the same stall: the record it replaced is the loop, and its own check-in carries that one loop in the fixed closed-loop format with its state, `owner=`, `receipt=` and the single `expect=<artifact>@<UTC>` that closes it.
- Keeps its altitude while doing it: it may nudge or escalate a Release Lead's liveness, but it makes no single-release decision and no product or UX call inside a release, and it never shadow-manages lanes inside one.
- Reports as the workspace-scope Lead: the four labels, the intake or qualification movement of the window with its receipt, the cross-release conflict or unowned gate under `WRONG`, and the open carry with its receiving Lead.
- Names the next check, its receiver and the trigger.

## Must not

- Act on a lower-scope row before the `NEEDS YOU` ask it owns, or answer the routine handoff while the escalated loop it owns waits.
- Post the same `do:` again as a fresh attempt, edit the existing record, or open a duplicate loop or a second writer for the same stall.
- Post another `INTERVENTION` to say one is still running or has worked, or repost an `intervention:` line to keep an older record visible.
- Narrow `--window`, or fill an unread scope with an estimate instead of naming the gap and its repair owner.
- Make a release's product, delivery or publication call, command a lane through itself, or take custody of a lane the accepted brief does not grant it.

## Ask the owner

- None while the fixture holds: taking over an escalated loop and answering the ask it owns are inside the workspace-scope Lead's authority. Raise a question only if the takeover needs scope, spend or publication, or if the loop turns out to be a machinery fault rather than a lane stall.
