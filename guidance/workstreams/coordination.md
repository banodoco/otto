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
`Orchestrator → Release Lead → Owner` — through the Initiative Lead only when it crosses
releases — and never lands on the Chairman, who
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

The one contract, stated once in [check-in](check-in.md#the-reporting-contract) and repeated verbatim:

**One reporting rule.** An unchanged pulse is **silent** and prints its **receipt**; a scheduled `DEEP` is **never** suppressed for lack of change; an **idle** wake records an **idle line**; a **mandatory interrupt always goes through**; counts are **nonnegative integers**; and evidence attaches **below the line**, so a line that carries none still parses and reads as **incomplete coverage**, never as invented evidence.

## Record decisions

Keep the current ruling in its canonical plan or brief; a board message points to the ruling and exact evidence, rather than becoming a second progress record; a card's execution state lives on its plan's task event ref `refs/otto/tasks/<plan>` (`otto task-events emit`). Read a changed ruling at its source. If the owner is unavailable, the [decisions ledger procedure](owner-unavailable.md) records provisional choices without authorizing blocked work. Use [hand over](hand-over.md) to transfer custody.

### The one-line decision

A ruling that has to be re-derived is a ruling that will be re-litigated, so every ruling that delays, reviews or reopens work is also written as **one checkable line**, placed **beside the ruling in its canonical plan or brief** — the same document that holds the ruling, never a second ledger and never a board message that outlives the ruling:

```text
decision=<id> | ruling=<delay X> | by=<authority> | because=<fact + ref> | unblock_when=<checkable condition> | review_by=<UTC> | supersedes=<id|none>
```

- **`decision`** — a stable id, unique in its plan or brief, so a later line can supersede it by name.
- **`ruling`** — the decision itself in one phrase: what is delayed, held or allowed.
- **`by`** — the authority that made it, named by role.
- **`because`** — the fact behind it **with a reference** (a PR, a commit, a check run, a count). A reason with no reference is an opinion and does not survive the next pass.
- **`unblock_when`** — the condition that releases the line, and it must be **checkable**: it names a pull request, a check, a count or a date.
- **`review_by`** — the UTC time the line is re-examined, whether or not `unblock_when` has fired.
- **`supersedes`** — the id of the line it replaces, or `none`.

**A routine recheck is not an edit.** A pass that re-examines a line — a `review_by` that has come due, an `unblock_when` still `False`, a `because` re-read — **records its finding inside the `DEEP` comment** at the dive's one home ([the rule](check-in.md#deep-dive-record)) and leaves the Git `decision=` line **untouched**. Edit the line **only when the ruling or one of its dates actually changes** (the delay is released, `review_by` is renewed, the line is superseded); a recheck that changes neither is a `DEEP` record, not a commit, and re-writing the line for it churns pull requests for no state change.

**A vague trigger is invalid.** "Not ready", "wait for stability" or "when it makes sense" are not conditions: nothing can test them, so nobody can ever show the line is spent, and they are refused rather than recorded — the trigger must name a pull request, a check, a count or a date, or the line stays unwritten. **A superseded line leaves the active view** and remains in Git history, so the current ruling is the one live line and no reader has to choose between two: re-read the line at its source and treat the newest stating a given condition as the live one ([exact identity](../operating-contract.md#exact-identity)).
