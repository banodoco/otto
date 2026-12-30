---
description: Give the owner one concise, exceptions-first pulse report every three hours.
skill: true
parent: otto:workstreams/coordination
applies_to: mr-backstop
---

# Owner Pulse report

This is the triggered owner-facing report: every three hours, turn `otto pulse` and the latest audit findings into **one short, exceptions-first read** the owner can act on in seconds. [Mr. Backstop](../roles/mr-backstop.md) runs it as the reporting half of its stewardship. It reports **movement and exceptions**, never a full restatement of the board.

## When to use

Every three hours (`3h`) on the workspace's declared pace ([check-in cadence](../settings.md#check-in-cadence)), and again on demand before the owner's next decision. Run it as its own short pass — never folded into a lane's check-in, because a report that reads its own summary is not independent — and skip nothing meaningful, but report nothing that did not change.

## Outcome

The owner reads **one scannable report** and nothing else: which lanes moved and which stalled since the last report, whether Pulse and remediation are healthy, what was verifiably fixed at the system level, and the one or two items that genuinely need owner authority. A window with nothing new is a single line, not a re-summary.

## Inputs

`otto pulse` output for the window; the latest [reliability audit](reliability-audit.md) findings and their six-step chains; the previous report, so movement is a **delta** rather than a snapshot; and the owner-authority queue, read from each decision's **kind** rather than a sender's altitude.

## Procedure

1. **Report the movement delta, not the state.** Run `otto pulse` over the window and say **what changed** lane by lane across `otto-dev` and `astrid-dev` — what started, what landed, what stalled. The owner knows the steady state; do not re-summarise the whole board.
2. **Report Pulse and remediation health.** Say whether detection, routing and escalation are working: were genuine stalls **detected**, **received**, **acted on** and **cleared** ([the six-step chain](reliability-audit.md#procedure))? Lead with the exceptions — a broken loop, never a clean one dressed up as news.
3. **Say what was fixed and verified.** Name what the Backstop repaired at the **system** level ([system fix and delegation](backstop-system-fix.md)) and the machine receipt that proves it, so the owner sees improvement rather than effort.
4. **Surface only what needs owner authority.** List the items that need a decision the rules do not already grant — one line each, with the evidence and the default if the owner stays silent. Everything else stays out.
5. **Keep it short and honest.** Exceptions first, an empty report stated as empty, and no claim without a machine fact behind it. Post on the owner's declared board or channel, and answer the report under the [four labels](check-in.md#where-status-is-written-and-how-the-four-labels-read).

## Completion

The report is complete when the owner has one scannable read — the delta, the health of detection and remediation, what was verifiably fixed, and the true owner-authority queue — every claim backed by a machine fact and nothing restated that did not change. A pass that found nothing new records only its cursor and stops.
