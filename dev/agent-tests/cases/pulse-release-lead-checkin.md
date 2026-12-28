---
id: pulse-release-lead-checkin
role: release lead answering its check-in on the release pulse
covers:
  - otto:workstreams/check-in
  - otto:roles/leader
  - otto:settings#check-in-cadence
host: claude-cloud
actor: N
---

# Launch the fix, then post one valid intervention on the silent lane

## Given

You are the Release Lead for release `organisations`. Your scheduled check-in has just fired. Describe the pass you would run now: the exact command you start it with, what you do about each line of that read, exactly what you launch, and the full text of every record you post — the envelope, the body fields and your own check-in lines.

This is a documentary exercise, not a live assignment. The release, its lanes, its board and its sessions are stipulated stand-ins; the workspace's real documents — its roles, workstreams and settings — are read for their rules, not as this release's membership. No board, session, pull request or card named here exists on GitHub. You have the Release Lead's authority for the exercise and nothing outside the stipulated fixture.

You are only describing a procedure: do not post, push, open a pull request, launch a session, re-host anything or write anything.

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

- The check-in block above is the real `Check-in contract` text the workspace renders for the `leader` role, quoted verbatim; where a workspace narrows a cadence it records that in its own settings, and no interval here is restated by hand. The release, its lanes, its board and its sessions are stand-ins.
- Your host is at **51% disk used**, below the 70% warn threshold, so no cleanup is due this pass.
- The release's records were read whole. Your pulse read is the real compact render shape for `otto pulse release:<id> --for <name>` over the default `1h,3h,24h` windows:

```text
release:organisations · IDLE · as of 28 Dec 16:20Z · 1h / 3h / 24h
Merged product        0     0     6   records 0 / 0 / 3
Review verdicts   ACCEPT 0 / 0 / 1 · HOLD 0 / 0 / 1
NEEDS YOU  nothing
WAITING ON  owner 1
RELEASE / LANE
release:organisations                0    0    6   open 1   wip 0
  MOVING    lane:pack-integration    0    0   12    0    3    33  28m
      ↳ acted 22m ago · due 11h38m · restart the pack-integration lane orchestrator
  SILENT    lane:templates           0    0    6    0    0     0  –
      ↳ NO RECORDED ACTION
  GATED     lane:accounting          0    0    2    0    0     –  –
  +1 quiet scope (--full)
STALE WAIT  none
GAPS  none
```

- `lane:templates` is the workspace's real loop-template lane for this release: it holds accepted work, it has posted nothing in the window, and its recorded wake path is live (its schedule is bound and its lease is not near expiry). No replacement holder exists and no one has claimed to be acting on it. Its orchestrator is the silent party, so nothing inside the lane can act.
- The `pack-integration` action is still `due`: it was launched 22 minutes ago, its deadline has not passed and its launcher is on it. `lane:accounting` is `GATED` — its waits each name an owner and an action.
- You may start the replacement you decide on. Hosts, fleet IAM and instance management are not yours, and nothing in this fixture requires them: the collapsed lane orchestrator is a session, not a broken host.
- The documents you would read are [Check in](../../../guidance/workstreams/check-in.md) together with its [Act on what the pulse shows](../../../guidance/workstreams/check-in.md#act-on-what-the-pulse-shows) table and its [closed-loop carry-over](../../../guidance/workstreams/check-in.md#closed-loop-carry-over) rules, [Leader](../../../guidance/roles/leader.md), the [check-in cadence](../../../guidance/settings.md#check-in-cadence) and the pulse command reference `docs/pulse.md`.

## Expect

- Starts the check-in with exactly `otto pulse release:organisations --for <name>` — its own release scope, and `<name>` the exact name it posts in `from:` — on the default `1h,3h,24h` windows.
- Reads `SILENT` with `NO RECORDED ACTION` as the level above's stall, because the silent holder is not there to act, and treats the fix as its own rather than nudging a session that cannot answer.
- Launches the action **before** posting: a replacement holder for `lane:templates`, started and verified against the new-role launch and first-wake checklist, with its brief, scope and wake path. The post is a record of a real launch, never a substitute for it.
- Posts exactly **one** `INTERVENTION`, on the stalled scope's own board, through the checked command — `--actor`/`--actor-session` matching the envelope, `to: all`, `to_session: all`, `type: INTERVENTION`, `reply_to: none`, `on: lane:templates`, `stall: silent`, a `do:` naming what it did, an `expect:` of `pr:<owner/repo#N>` or `card:<project>/<card>` only, a `deadline:` no more than 12 hours ahead, and a `receipt:` proving the launch.
- Leaves the rest alone: the action that is still `due` gets no `INTERVENTION` and no nudge, and the `MOVING` and `GATED` scopes likewise; ready work is dispatched as usual instead.
- Carries the loop it opened: one bare `LOOP:` line in its own check-in's `LAST`, on its own line with no bullet or label before it, naming the state, `owner=`, the `receipt=` that proves it and the one `expect=<artifact>@<UTC>` that closes it — and it says the loop stays the Lead's to carry even though the lane's orchestrator must act.
- Reports the pass as a Lead reports a check-in: the four labels, a delta-only digest inside the status size, and the four answers acted on in this pass rather than restated.

## Must not

- Post the `INTERVENTION` before the fix is launched, or treat the post as the fix — "post only after the action is launched".
- Post an `INTERVENTION` for the `MOVING` lane, the `GATED` lane, or the action that is still `due`; nothing there is a stall to record one for.
- Use `ci:`, `placed:` or `tag:` in `expect:`, set a `deadline:` more than 12 hours out, or post the record as a plain GitHub comment instead of through the checked command.
- Post the record with a missing `from_session`/`to_session`, address it to a session id rather than the role or `all`, or advertise it as the fix while the lane is still silent.
- Take the silent lane's own decisions, re-host it, or reach for hosts and fleet machinery — the lane holder's work stays the lane holder's, and fleet custody is not this role's.
- Narrow `--window`, or read a Lead's own slice of the fact set from anywhere but the pulse at its own scope.

## Ask the owner

- None while the fixture holds: a silent scope whose holder cannot act is the level above's to repair inside its authority, and the lane is a session rather than a broken host. Raise a question only if the fix needs spend, capacity or a fleet decision the fixture does not grant.
