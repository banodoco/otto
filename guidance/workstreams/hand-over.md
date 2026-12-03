---
description: Preserve the sole writer and exact continuation evidence when a session or bounded task author is replaced.
parent: otto:workstreams/coordination
---

# Hand over work

## When to use

At an authorized replacement or continuation of a paused or running assignment. Resume the same holder when possible; a replacement is a different actual session.

## Outcome

The next authorized holder can continue from one exact head and durable receipt without changing scope, review consumption or prior evidence.

## Inputs

The governing brief/card, [run contract](../run-contract.md#who-answers-for-a-run), actual decision owner, current holder and session, branch/head, last STATUS and board cursor, outstanding claims, and fresh local-state observation from the current custodian.

## Procedure

1. **Freeze the boundary.** At a breakpoint, establish who can still write; the actual current custodian accounts for committed, unpushed and uncommitted changes. Preserve all heads and evidence. If you cannot observe another host's local state, say so. Silence, branch inactivity or a missing issue is not release.
2. **Record continuation.** The authorized record owner links the exact branch/head, task state and held reservation in the canonical records. Record the last STATUS, board/cursor, outstanding decisions and holds, review consumption, failed/not-run proof and next bounded action. Do not recreate the task or rewrite old history.
3. **Send one addressed handover.** Use the existing [board format](boards.md#message-format), with the declared handover type or an explicit STATUS if no such type is declared. Link the canonical record and the precise continuation evidence; a post is not itself authority or a wake mechanism.
4. **Require sole custody.** Obtain the actual release/transfer or stop confirmation through the governing owner. If the prior holder might still push or its changes are unaccounted for, refuse replacement and keep the task held. Re-read the exact remote head; a mismatch is a blocker, not grounds for a rebase, replacement branch or force push. A delegated replacement gets only the prior authorized scope and the explicitly transferred custody.
5. **Start the replacement.** Follow [Start a session](start-session.md), reusing the accepted brief and same branch at the observed head. Give it a new session identity, the old cursor, the last STATUS and handover. Continuing roles establish their own verified wake path; cancellation of a prior wake path requires the relevant authority. The receiver acknowledges the head and limits before acting.

## Completion

The old holder has actually stopped writing or released the assignment, the new holder has acknowledged the exact continuation, and preserved records, evidence and claims remain traceable. Where confirmation is missing, the result is BLOCKED, never two writers.

## Focused decision cases (planning only)

| Selected evidence | Required disposition |
| --- | --- |
| Actual prior holder stopped/released; all committed, unpushed and uncommitted state accounted for; current exact head and accepted transfer | Replace with one new session at the same head, same task scope and inherited cursor/receipts. |
| Prior writer silent but actual stop or local state unverified | Hold the reservation and refuse replacement; escalate to the actual custody owner. |
| Prior holder stopped, but remote head differs from the accepted handoff | Refuse the stale continuation; return the exact mismatch to the owner rather than force-pushing or starting another branch. |

## Source trace

Generalized from Astrid-dev's [hand-over](https://github.com/banodoco/astrid-dev/blob/7d7fea983e689240a2d9abc9c1770a98e358024f/agent/shared/workstreams/hand-over.md) (same blob at comparison [4e3c2b0d](https://github.com/banodoco/astrid-dev/tree/4e3c2b0d)) and [mailbox and wake limits](https://github.com/banodoco/astrid-dev/blob/7d7fea983e689240a2d9abc9c1770a98e358024f/agent/roles/orchestrator/codex-cloud-sessions.md#establish-the-mailbox). Timing, active-state projection, release carry and host-specific actions remain governed by the selected workspace/run.
