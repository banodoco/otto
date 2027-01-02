---
description: Give the owner the full lane-by-lane table and one verdict every three hours, under an explicit grant.
skill: true
parent: otto:workstreams/coordination
applies_to: mr-backstop
---

# Owner report

Every three hours by default, turn the pulse snapshot and the latest audit findings into **one short, exceptions-first read** the owner can act on in seconds. [Mr. Backstop](../roles/mr-backstop.md) runs it. It reports movement and exceptions, never a restatement of the board, and it is the **observe-and-report** pass: it diagnoses no cause, requests no repair and takes no action.

## When to use

Every `3h` by default — the [Backstop tick](../settings.md#backstop-cadences) at `1×` — and on demand before the owner's next decision. It is its own obligation: not the [unblocking deep dive](reliability-audit.md), not the [speed and throughput audit](backstop-throughput.md) and not the Chairman's portfolio pass, and never folded into a lane's check-in.

**What this pass does not do.** A cause, a chain walk or a repair belongs to the deep dive; cycle time to the throughput audit. Report the symptom and hand the diagnosis on.

**It runs on a clock only under an explicit grant** naming its schedule, its non-owner writer identity and its one channel. Post only there, only under that identity, never with the owner's credentials or an owner header, and write no lane board or `REQUEST`. This page grants no scheduled writer: without a grant, ask for it once and report only when the owner asks, in that conversation.

## Outcome

The owner reads one scannable report: which lanes moved and which stalled, whether Pulse and remediation are healthy, what was verifiably fixed and what needs owner authority.

**Every report carries the same two parts — the full lane table, then the verdict.** No window drops either of them, and nothing replaces the table with a shortened summary: print every column below, for every active lane, in **every declared workspace — both Otto and Astrid**.

| Lane / repo | Overall Progress | Tasks started 1h / 3h | Tasks completed 1h / 3h | PRs opened / merged 1h / 3h (product · integration · control) | Current state |
| --- | --- | --- | --- | --- | --- |
| one row per active lane, per workspace and repo | `done/total (x.x%)` — Pulse's `progress` | Pulse's `cards_started` | Pulse's `cards_ticked`, accepted-only per window | counts, split product · integration · control | plain English: moving or blocked, with the exact blocker, e.g. `2 projects running / stalled on X / waiting on Y` |

**`Overall Progress` — `done/total (x.x%)` — rolls up and is never dropped.** The same Pulse `progress` reading is the lane's progress in this table, in the `1h` and `3h` check-in alike, and in the `7d` Monday synthesis snapshot for each lane ([the empirical loop](backstop-system-fix.md#the-monday-synthesis)); no summary omits it, and none replaces the table with a shorter one or with prose.

> **Is the system finding and resolving problems?** One plain-English verdict: what works, what is failing, and which of the original conditions remain unrecovered. Add the paired score ([the loop](../../docs/self-improving-loop.md)): certified product landings without the owner beside new failures after merge, the last product landing, and exceptions; unread checks are `UNKNOWN`.

Read the table by five rules:

- **`UNKNOWN`, never zero, for a lane you could not read.** A missing reading is `UNKNOWN` in the cells it affects; `0` is a claim, and this report makes only the claims it read. A reading taken over a partly unread card set is a floor and says so: `≥done/total (x.x%)` for progress, `≥N` for a started count.
- **Opened and merged are separate counts, split by product, integration and control.** A direct push, a bare branch or a change described but not merged is not a pull request, and an integration or control merge never counts as product output.
- **Counts are read, never inferred, and activity is not work.** Board comments, wakes, pulses and check-in posts never enter a count, and a percentage appears only with a real denominator. Report actual card starts and acceptances from the task events, and pull requests from the repository; an unread source prints `UNKNOWN`. The three headline figures — `Overall Progress %`, `Tasks Started` and `Tasks Completed` — are read from Pulse's computed fields — `progress`, `cards_started`, `cards_ticked` — for the lane membership and card set they name, never hand-parsed from board prose; where the producer has no events, the gap is reported as the gap rather than as a count.
- **Started, claimed and accepted are three counts.** `Tasks started` is observed movement, read from Pulse's `cards_started` (the earliest start evidence in the window) and printed `≥N` where a card's log was not read; a `claim` task event is custody, reported as `claimed` and never as verified execution; `Completed/accepted` reads the card **tick** and nothing else — a merge implies neither a start nor an acceptance, and a landed card nobody ticked is `to_tick`. Never add claimed to started. An owner cell whose source was not read is `UNKNOWN`, whatever a claim or a merge suggests.
- **Both windows together.** Report `1h` and `3h` for every count, so one stalled hour inside a moving three hours stays visible.

## Inputs

The pulse snapshot for the window; the latest [deep-dive](reliability-audit.md) findings; the previous report, so movement is a **delta**; and the owner-authority queue, read from each decision's **kind** rather than a sender's altitude.

## Procedure

1. **Report the movement delta** lane by lane across the declared workspaces: what started, landed and stalled. A lane the audit or pulse could not read is `UNKNOWN`, never unchanged.
2. **Report Pulse and remediation health**, leading with broken steps of the [remediation chain](reliability-audit.md#procedure): detection, receipt, response, record, recovery, supervisor.
3. **Say what was fixed and verified**, with the machine receipt; a request or a merge is not a verified fix.
4. **Surface only what needs owner authority**: one line each, with the evidence and the default if the owner stays silent.
5. **An empty window stays compact without losing the report.** Print the full lane table — every column, every active lane, both workspaces, with `UNKNOWN` in any cell this window could not read — and the verdict, and suppress only the *repeated narrative*: the movement prose, the chain walk and the fixed/authority sections collapse into one cursor line, for example `no change | window=<from>..<to> | lanes read=<n>/<n> | cursor=<id>`. The table and the verdict are never suppressed; the one exception to the silent unchanged pulse shortens the prose, not the output.

## Completion

One report per granted slot, carrying the full lane table — every column, every active lane, both workspaces — and the verdict, every claim backed by a machine fact and nothing restated that did not change.
