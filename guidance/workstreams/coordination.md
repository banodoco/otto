---
description: Coordinate authorized sessions, durable decisions and the single addressed handoff.
applies_to: leader, orchestrator, manager, worker
---

# Coordinate a run

## When to use

When an authorized assignment has a sender, receiver, board, check-in or handoff.

## Outcome

One addressed protocol connects accountable holders, current decisions, evidence and next action without duplicate writers or messages.

## Inputs

The accepted brief, its board registry, the actual role and session IDs, the current evidence and the last processed cursor.

## Procedure

Use [message routing](#message-routing), [record decisions](#record-decisions) and the triggered child procedure: [boards](boards.md), [start a session](start-session.md), [check in](check-in.md), [hand over](hand-over.md) or [owner unavailable](owner-unavailable.md). Follow the governing authority; a message is not a new go.

## Completion

The correct receiver has an addressed, evidence-linked record, the cursor and outstanding decisions are durable, and custody and next action are unambiguous.

## Message routing

- **Where to post.** Your own updates go on your own board; a worker or reviewer without a board posts to its creator on the creator's board. A message about a plan goes on that plan's board. Use the accepted run's explicit recipient-board registry where it binds routing. Reply where the message was posted.
- **Chain.** The Lead addresses orchestrators. An orchestrator addresses its manager. A manager relays to packet sessions. Peer orchestrators may post on each other's boards about shared code.
- Post each logical message once, to one addressee; follow [boards](boards.md#message-format) for identity and replay. Use [check-in](check-in.md#report-by-role) for continuing versus milestone reporting.

## Record decisions

Keep the current ruling in its canonical plan or brief; a board message points to the ruling and exact evidence, rather than becoming a second progress record. Read a changed ruling at its source. If the owner is unavailable, the [decisions ledger procedure](owner-unavailable.md) records provisional choices without authorizing blocked work. Use [hand over](hand-over.md) to transfer custody.
