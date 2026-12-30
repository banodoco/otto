---
description: Give the owner one concise, exceptions-first pulse report every three hours, under an explicit grant.
skill: true
parent: otto:workstreams/coordination
applies_to: mr-backstop
---

# Owner Pulse report

Every three hours, turn `otto pulse` and the latest audit findings into **one short, exceptions-first read** the owner can act on in seconds. [Mr. Backstop](../roles/mr-backstop.md) runs it. It reports movement and exceptions, never a restatement of the board.

## When to use

Every `3h` ([check-in cadence](../settings.md#check-in-cadence)), and on demand before the owner's next decision. It is its own obligation: not either [Backstop watchdog](../roles/mr-backstop.md#the-6h-check-in-effectiveness-and-12h-zoomed-out-meta-split), not the Chairman's portfolio pass, and never folded into a lane's check-in.

**It runs on a clock only under an explicit grant** naming its schedule, its non-owner writer identity and its one channel. Post only there, only under that identity, never with the owner's credentials or an owner header, and write no lane board or `REQUEST`. This page grants no scheduled writer: without a grant, ask for it once and report only when the owner asks, in that conversation.

## Outcome

The owner reads one scannable report: which lanes moved and which stalled, whether Pulse and remediation are healthy, what was verifiably fixed and what needs owner authority.

## Inputs

`otto pulse` output for the window; the latest [reliability audit](reliability-audit.md) findings; the previous report, so movement is a **delta**; and the owner-authority queue, read from each decision's **kind** rather than a sender's altitude.

## Procedure

1. **Report the movement delta** lane by lane across the declared workspaces: what started, landed and stalled. A lane the audit or pulse could not read is `UNKNOWN`, never unchanged.
2. **Report Pulse and remediation health**, leading with broken steps of the [remediation chain](reliability-audit.md#procedure): detection, receipt, response, record, recovery, supervisor.
3. **Say what was fixed and verified**, with the machine receipt; a request or a merge is not a verified fix.
4. **Surface only what needs owner authority**: one line each, with the evidence and the default if the owner stays silent.
5. **An empty window posts one heartbeat line and nothing else**: the window, the evidence read and the cursor, for example `no change | window=<from>..<to> | lanes read=<n>/<n> | cursor=<id>`. It is verified from this window's reads, carries no repeated narrative, and is this report's one exception to the silent unchanged pulse.

## Completion

One report or one heartbeat per granted slot, every claim backed by a machine fact and nothing restated that did not change.
