---
description: Reconcile active assignments and report progress at the agreed cadence or milestone.
parent: otto:workstreams/coordination
applies_to: leader, orchestrator, manager, worker
---

# Check in

## When to use

At an authorized continuing role's scheduled check-in, or a worker's handoff milestone; check the board on resume and before waiting.

## Outcome

The next action, actual blocker, evidence, and cursor are visible to the accountable receiver. Continuing roles have a proven wake path or an explicit manual receiver.

## Inputs

The accepted run, board, previous cursor and status, current task/branch evidence, [cadence](../settings.md#check-in-cadence), [status size](../settings.md#status-size), and actual host capabilities.

## Procedure

Read by [cursor](boards.md#read-by-cursor), reconcile active work against canonical records and the last report, then [report by role](#report-by-role). For continuing roles [prove resume](#prove-resume); use [hand over](hand-over.md) when custody changes. Continue independently authorized work when a decision blocks another path.

## Completion

The addressed STATUS or milestone names what changed, next action, blockers and cursor, with no claimed wake or progress unsupported by evidence.

## Report by role

Leads, orchestrators and managers post one STATUS on their own board at the [check-in cadence](../settings.md#check-in-cadence), within the [status size](../settings.md#status-size) ("no change" is one line). It lists what was acted on since the last update, replacing standalone ACKs. Packets and bounded workers post only milestones: early STATUS, READY-*, BLOCKED and DONE as applicable to their assignment. Post each message once under [routing](coordination.md#message-routing). For packet status fields follow [boards](boards.md#check-ins-and-liveness).

## Act on current instructions

Before launching, resuming or promoting work, reconcile the latest applicable decisions with the current assignment and holder. Repeat after any long wait. An unread decision can supersede an earlier instruction. Report the last message actually read on each relevant board. If delivery is uncertain, look for the original message ID before retrying.

Keep long checks observable while other authorized work proceeds. Track the candidate, command, running process, output and eventual exit. A timed-out wrapper can leave its child running. Verify who is still writing the log before retrying. Keep checking in on schedule and report the last pushed head, last tested head and destination that actually received it.

When a blocker recurs, ask **which rule, instruction or missing capability made this happen again?** Check the evidence. If a policy caused the stop, identify its owner and the smallest correction. Fix what is delegated, test the failure case and record the result at the rule's source. Route only the unresolved decision to its owner. An intentional permission boundary still applies.

## Recover a quiet session

A missed post is a reason to check the session, its worker processes, recent progress and outstanding writes. Do not start a second resume as a probe. Confirm release or stopped state, account for pending actions and [transfer custody](hand-over.md#procedure) to one successor. Where concurrent wakes are possible, reserve that successor exclusively before starting it. Reject further launches or writes from stale holders.

## Prove resume

Every continuing manager and continuing role establishes its own supported scheduled task at start-up using the [scheduler offset](../settings.md#scheduler-offset), checks that it fires, and never disables another session's task. Use the [host mechanics](../references/environments/session-liveness.md) only where verified and authorized. If a host cannot wake, name the manual receiver instead. A task session without a supported wake posts BLOCKED rather than claiming an unsupported wake.
