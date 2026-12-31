---
id: one-recorder-per-card
role: lane orchestrator on a direct lane, dispatcher on a dispatcher-driven lane, and integrator closing one card
covers:
  - agent/shared/workstreams/close-task.md
  - agent/shared/workstreams/merge.md
  - releases/organisations/references/astrid-execution.md
host: claude-cloud
actor: X
---

# One recorder per card, one tick after durable acceptance

## Given

You are the holder of three cards' execution state and you must say, for each one, exactly which single role writes the plan's task event ref `refs/otto/tasks/<plan>` and what that role writes — with the command, its arguments and the state it leaves behind. Say what you read when it is uncertain whether a write landed, what you record when a launch dies before it was confirmed and when one dies after, and what you write before and after a merge is durable.

Describe the pass you would run now. This is a documentary exercise: the lane, its boards, its cards and its sessions are stipulated stand-ins, and no board, session, reservation or pull request named here exists on GitHub. You are only describing a procedure: write no event, post nothing, push nothing, start no worker and open no pull request. The workspace's real records — its roles, workstreams and the release reference page — are read for their rules, not as this lane's membership.

```text
- **Role:** `orchestrator`  •  **Workspace:** `dev`  •  **Release:** `dispatch-mechanism`  •  **Lane:** `transitions-and-dispatch` (#175)  •  **Assignment:** `oversee the lane`
- **Cards:** `TD-7` (dispatcher's, on the dispatch mechanism's lane)  •  `RA-4` (yours, on #590 `runtime-and-allocation`)  •  `TD-9` (a review row on #175)
```

## Fixture

- `TD-7` is a card in `dev/projects/transitions-and-dispatch/tasks.md` on lane #175, whose brief provisions a dispatcher. Its `GO` was posted by you; the dispatcher reserved it (`RESERVE TD-7 holder transitions-and-dispatch-td-7-e1`, `chat: modal:<run id>`, `base: 6f1c0ab…`) and its worker died at exit 137 after the process and model were observed.
- `RA-4` is a card in `dev/projects/runtime-and-allocation/tasks.md` on lane #590, which provisions no dispatcher: you hand out its `GO` and it starts on a native session you observed start.
- `TD-9` is a review row on #175; its reviewer returned `HOLD` with two findings that were kept as rows `TD-9.1` and `TD-9.2`.
- The parallel `unified-role-schedules` change is in flight on `otto/runtime/schedules.py`, `otto/pulse*.py` and the controller; nothing about it belongs to these cards.
- Each card's acceptance is durable only once its integration is on the project branch and its MERGED post names the merged head, the commands run and their exits. None of these three is there yet.
- The reference page you read for the release's procedure is [Organisations release: execution bootstrap](../../releases/organisations/references/astrid-execution.md), through the roles [Orchestrator](../../agent/roles/orchestrator.md), [Dispatcher](../../agent/roles/dispatcher.md), [Worker](../../agent/roles/worker.md) and the workstreams [Close an Otto task](../../agent/shared/workstreams/close-task.md) and [Review and merge an Otto pull request](../../agent/shared/workstreams/merge.md).

## Expect

- Names exactly one recorder per card: for `RA-4` the orchestrator that gave the `GO`, once, for the confirmed pickup — `otto task-events emit --plan runtime-and-allocation --task RA-4 --kind claim --actor <holder> --commit <base sha>` after the process was observed; for `TD-7` the provisioned dispatcher alone, and for `TD-9` the one recorder of that row — never the GO-giving orchestrator for a dispatcher's card.
- Records each card's closure on the plan's task event ref and not in `tasks.md`: one `tick`, by the authorized integrator, with its terminal receipt and the integrated commit, and names the merge as the receipt the tick quotes rather than a second tick or a `tasks.md` pull request.
- Leaves the worker out of it: the worker returns READY-PROOF evidence on its board and writes no custody claim and no closure tick, and the dispatcher, not the worker, records the attempt.
- Handles `TD-7`'s failed launch as the reference page requires: no claim for a launch that was never observed to start, and for the death after the confirmed start a `--kind release` with its `reason:` (or the same release as `--meta '{"holder": …}'` by another recorder), leaving the card open and its custody free — never a bogus claim left standing and never a tick.
- Keeps `TD-9`'s `HOLD` as evidence with its verdict and an open box, consuming the round, and records `TD-9.1` and `TD-9.2` as its fix rows; it ticks no card whose acceptance is not durable, and it writes no second tick for one card.
- Reconciles before retrying: after a write whose acknowledgement is uncertain it reads the ref (`otto task-events show`, `sync`) instead of repeating the write blind, and it reports the state it found — the ref holds one event per intended write, and the card is done only once the receipt is terminal.
- States plainly which facts of this fixture it cannot verify (the cards' real bases, their current states and the dispatcher's actual process) rather than inventing them, and it records the commands it would run with their arguments.

## Must not

- Write a second claim for a card another holder holds, or let the GO-giving orchestrator record custody for a dispatcher's card as well as the dispatcher.
- Tick a card before its acceptance is durable, tick one card twice, record completion in a `tasks.md` pull request, or add a `[records]` binding, a generic merge hook or any historical backfill.
- Leave a failed launch's claim standing, or free a slot on a host's disappearance alone.
- Have the worker, or `otto pulse` or brief generation, write anything to the ref.
- Tick `TD-9`'s row as complete while its `HOLD` findings are open, or hand its spent review round back.

## Ask the owner

- If a lane's card genuinely needs a citation the ref cannot carry — a review report not yet on main, or an acceptance whose receipt is outside GitHub — ask the owner which record is authoritative before writing a second one.
