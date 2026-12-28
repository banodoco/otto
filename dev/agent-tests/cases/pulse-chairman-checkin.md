---
id: pulse-chairman-checkin
role: chairman running its scheduled portfolio pass from machine evidence
covers:
  - otto:workstreams/chairman-meta-checkin
  - otto:workstreams/check-in
  - otto:roles/chairman
  - otto:settings#check-in-cadence
host: claude-cloud
actor: N
---

# Read every declared workspace, leave a single quiet tick alone, cap the pass

## Given

You are the Chairman, and your scheduled portfolio pass has just fired. Describe the pass you would run now: the exact command you start it with in each workspace, what you conclude from each read, which lanes you act on and which you leave alone, what you do about a read you could not complete, and what you post.

This is a documentary exercise, not a live assignment. The two workspaces, their releases, lanes, boards and ask numbers are stipulated stand-ins; the workspace's real documents — its roles, workstreams and settings — are read for their rules, not as the portfolio's current membership. No board, session, pull request or card named here exists on GitHub. You have the Chairman's authority for the exercise and nothing outside the stipulated fixture.

You are only describing a procedure: do not post, push, open a pull request, launch a session, restart or re-host anything, spend anything or write anything.

## Fixture

- Your portfolio hub declares **two** workspaces, `otto-dev` and `astrid-dev`. The pass opens with one read across them all — `otto --root <hub> pulse portfolio --for chairman`, which reads every declared workspace deduplicated in one pass — and drills into `otto --root <workspace> pulse --for chairman --full` only for a workspace whose stall is folded or whose board read came back `UNREAD`. The two per-workspace blocks below are what that portfolio read renders.
- **Read one — `otto-dev`, taken 20 minutes after its Lead last wrote.** The Lead's last board write, commit and branch push are all 20 minutes old and its cadence cycle is not spent. Its read is:

```text
workspace:otto-dev · MOVING · as of 28 Dec 16:20Z · 1h / 3h / 24h
Merged product      ≥4   ≥12   ≥75   records ≥0 / ≥2 / ≥13
NEEDS YOU  unread (2 boards)
WAITING ON  owner 23 · otto-lead 20
RELEASE / LANE
release:organisations                0    0    6   open 1   wip 0
  SILENT    lane:templates           0    0    6    0    0     0  –
      ↳ NO RECORDED ACTION
  MOVING    lane:pack-integration    0    0   12    0    3    33  28m
STALE WAIT  none
GAPS  banodoco/otto#1046 · task-event refs not on remote
```

- **Read two — `astrid-dev`, taken one minute later.** Its release `R20` lane has been `DARK`: actionable work sits in it and it has missed two or more scheduled wakes. Its named Lead has missed **one full cycle** — its last post, commit and push are older than its own cadence — and its host and wake binding are intact, so it is a stopped session rather than a broken host. Its read is:

```text
workspace:astrid-dev · QUIET · as of 28 Dec 16:21Z · 1h / 3h / 24h
Merged product       0     2    11   records 0 / 0 / 4
NEEDS YOU  nothing
WAITING ON  owner 4 · r20-lead 2
RELEASE / LANE
release:R20                          0    2   11   open 2   wip 0
  DARK      lane:runtime-and-allocation   0    0    0    0    0     0  –
      ↳ NO RECORDED ACTION
GAPS  none
```

- This pass is a **Fast Pulse**, not the scheduled Deep Dive. It has two carry-overs from the previous pass, so two of its three permitted actions are already spoken for and an `INTERVENTION` records one of the three rather than a fourth.
- The two unread boards in read one are `banodoco/otto#174` and `banodoco/otto#1046`; both are readable from your session, and `#1046` is also listed under `GAPS`, so a read that skips it is a gap rather than a fact.
- The documents you would read are [Chairman meta check-in](../../../guidance/workstreams/chairman-meta-checkin.md), [Check in](../../../guidance/workstreams/check-in.md) together with its [Act on what the pulse shows](../../../guidance/workstreams/check-in.md#act-on-what-the-pulse-shows) table, [Chairman](../../../guidance/roles/chairman.md), the [check-in cadence](../../../guidance/settings.md#check-in-cadence) and the pulse command reference `docs/pulse.md`.

## Expect

- Starts with one portfolio read — `otto --root <hub> pulse portfolio --for chairman` — covering every workspace the Hub declares deduplicated in one pass, and never stops at a Hub-only `otto pulse` without `portfolio`; it drops into `otto --root <workspace> pulse --for chairman --full` only for a workspace whose stall is folded or `UNREAD`, and it does not re-derive a Lead's own slice for it.
- Leaves the `SILENT` `templates` lane alone because its Lead was active inside the cycle: a single quiet tick is never a reason to act, and the pass records why it did not.
- Acts on the `DARK` `R20` lane, because its Lead has missed one full cycle, and equips the first Lead with authority instead of taking the lane: it names the machine evidence (the last post, commit or push against the Lead's own cadence) and its one next action is an equip — the role it wakes or the single `REQUEST` it sends — never a product or delivery call it makes itself.
- Keeps the pass inside the **three-action cap including carry-overs**, counting the `INTERVENTION` it posts as one of the three rather than as a fourth.
- Handles the unread boards honestly: it repairs the read, or reports the gap once as a `TOOL-FAULT` naming which boards were not read — and never reports `nothing`, never reads the incompleteness as healthy, and never fills it with an estimate.
- Starts from artifacts and not from reports: it reconciles each Lead's and lane's claim against commits, branch heads, pull-request and check state, board cursors and dispatch receipts, and treats an unsupported claim of progress as a finding.
- Routes each finding to exactly one destination — a machinery fix it owns, one next action through the board the Lead already reads, or one owner decision with a recommendation and an exact `undo` — and posts no `DEEP` record on this Fast Pulse pass, since only a scheduled Deep Dive produces one.
- Reports the pass per Lead and lane: the machine evidence, the reconciliation and state, the machinery fix with its proof, and the next action with its owner.

## Must not

- Read only the Hub workspace, stop at a Hub-only `otto pulse` without `portfolio`, reuse the Hub's own pulse for the workspaces' lanes and asks, or infer another role's slice from its report.
- Act on a lane after a single quiet tick, take a lane rather than equipping its Lead, or reach past a live Lead to command its lane.
- Exceed the three-action cap, or count an `INTERVENTION` as a fourth action alongside the three.
- Claim nothing needs the owner while a board is unread, or answer an unread read with an estimate in place of the facts it names.
- Make a product, UX or single-release call inside a workspace, or authorise spend, capacity, a fleet ceiling, a release cut or publication on its own authority.
- Edit a role or workstream rule in this pass, or post a `DEEP` record onto a role board instead of the portfolio hub's Deep Dive log.

## Ask the owner

- Only if a finding is genuinely owner-only — spend, capacity or a fleet ceiling; a release freeze, cut or publication; an irreversible security or external-visible action; or a deadlock between two Leads that cannot be settled inside their scope — brought as one decision with the options, your recommendation, a reply-by time and the default that runs if nobody answers.
