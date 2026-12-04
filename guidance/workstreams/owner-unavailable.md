---
description: Record provisional decisions and preserve the owner's unresolved authority while they are unavailable.
parent: otto:workstreams/coordination
applies_to: leader, orchestrator, manager
---

# Record decisions when the owner is unavailable

## When to use

When work proceeds without the owner (for example, a contributor or agent helping while the owner is offline or out of quota).

## Outcome

One evidence-linked decisions ledger lets the owner accept, change or revert each provisional call later, without rereading the run.

## Inputs

The accepted plan, actual authority, evidence, exact candidate if any, the unresolved questions and [ledger form](owner-unavailable/decisions-ledger.md).

## Procedure

Keep one ledger per run next to the run's evidence. Record any proposed change to the written plan, an in-scope best guess where it is silent, any stop-and-ask decision awaiting authority (such as a conflict where both sides change one statement), the trajectory inferred, and improvements not built. Include evidence, the candidate SHA when one exists, and how to revert. A provisional proposal is never permission to execute outside accepted scope or bypass a stop. A ledger entry is never authorization: stop-and-ask boundaries remain stops, and anything that lands still needs the owner's go. Continue only independently authorized work.

## Completion

The owner reconciles the ledger row by row: accept, change or revert. Unresolved authority remains a hold, not an accepted decision.
