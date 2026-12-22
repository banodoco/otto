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

Resolve recipients and destinations from the tools, never from a list kept here. Your
rendered Turn-1 brief carries the **role directory**: each recipient role with its
canonical board, whether it is reached by an **interrupt** (`DECISION`, `REQUEST`,
`TOOL-FAULT`, `BLOCKED`) or only a **check-in** (`STATUS`, `CLAIM`, `RECEIPT`, `NOTE`,
or any `to: all`), its loop-free **delivery** reroute chain (`target -> accountable Lead
-> Chairman -> BLOCKED`), used for an interrupt it cannot receive rather than for a
decision it owns, and its observed delivery state. Read a board by cursor with `otto board
read`, post with `otto board post`, read your own slot and cadence from `otto schedules`,
and read your outstanding mail -- including any held check-in and any `status:
rerouted` entry it sent you -- with `otto board outstanding`. A rerouted entry keeps
its sender's view of where the interrupt went. The directory is projected from the
brief's derived routes and its governing relations, so no lane is named by a literal
issue number.

**Escalate to the nearest role with authority to decide, and read the destination from the
decision's kind, not the sender's altitude.** A **product or delivery** decision travels
`Orchestrator → Release Lead → Initiative Lead → Owner` and never lands on the Chairman, who
makes no product or UX call inside a workspace. A **machinery, platform or tooling** fault —
Otto core, dispatch, a host adapter, the AWS fleet or a shared workstream — goes to the
**Chairman**, which fixes the cause at its one authoritative home. The reroute chain above is
delivery, not decision: it names who receives an interrupt that cannot be delivered, never who
decides the question inside it.

Route by the role fields, never a raw `session_*` id: an addressed interrupt is read at
the recipient's next natural turn, and a check-in wakes no one. Your own updates go on
your own board; a worker or reviewer without a board posts to its creator on the
creator's board, and a message about a plan goes on that plan's board. Post each logical
message once, to one addressee; follow [boards](boards.md#message-format) for identity
and replay. Use [check-in](check-in.md#report-by-role) for continuing versus milestone
reporting.

## Record decisions

Keep the current ruling in its canonical plan or brief; a board message points to the ruling and exact evidence, rather than becoming a second progress record. Read a changed ruling at its source. If the owner is unavailable, the [decisions ledger procedure](owner-unavailable.md) records provisional choices without authorizing blocked work. Use [hand over](hand-over.md) to transfer custody.
