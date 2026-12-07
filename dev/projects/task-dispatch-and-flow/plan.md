# Task dispatch and flow

**Project:** Task dispatch and flow

**Goal:** Any Otto workspace can run a lane's tasks through one dispatcher session that admits work under a shared capacity limit. Anyone can see the lane's flow: what is waiting, held, blocked and done, and how long each step takes. Each role, at any level, can see what is waiting on it next.

**Status:** queued

**Owner:** POM; manager not yet assigned

**Estimate:** not given. Size it at TD-1.

**Waiting on:** the owner's go to resume the [organisations release](../../releases/organisations.md), which is paused and third in the [release order](../../releases/README.md#release-order). Then TD-2 onward wait on declared transitions' shared state reader (DT-2) and agent hosts and boards' board reader (HB-2) landing on main. The [mechanism lane brief](../../releases/organisations/briefs/mechanism.md) says when each card starts.

## Outcome and scope

astrid-dev runs lanes on a *deployer*: one session per lane that claims cards, admits worker chats, accepts their proofs and releases dead ones, in place of one manager session per project ([astrid-dev Plan 127](https://github.com/banodoco/astrid-dev/tree/main/plans/127-task-deployer)). The commands live in astrid-dev's `scripts/otto_dev.py`. This project makes the general parts Otto mechanism.

1. **Events.** Each typed board post becomes one event: its time, its scope (the plan board it is on), the task, the holder and the kind (claimed, started, proof, blocked, answered, merged, released). Every reader below works from this one stream. In astrid-dev the parsing lives in two places that drifted apart (`_dev_holder_states` and `task flow`'s `flow_stats`).
2. **Declared task statuses.** The workspace declares its statuses and the events that move a task between them, beside the transitions that post those events, instead of hard-coding them in a reader. astrid-dev's faults of 7 December 2026 are the fixtures, each one rule that was wrong in code:
   - a `delivered:` ACK posted after the holder had already answered its RESUME hid the holder's next stop ([#3386](https://github.com/banodoco/astrid-dev/pull/3386));
   - a start ACK the holder posted itself, as a manager-lane chat did, was never read, so the chat read as unstarted ([#3409](https://github.com/banodoco/astrid-dev/pull/3409));
   - a task closed on its board (the tool's MERGED post) read as open until its record tick reached main, so its dependents waited ([#3396](https://github.com/banodoco/astrid-dev/pull/3396));
   - a reservation for a task whose row was removed (split into two cards) held a slot that nothing could free ([#3408](https://github.com/banodoco/astrid-dev/pull/3408)).
3. **Scope tree.** Workspace, release, lane, project, task, read from the workspace's existing relationships (`includes-project`) and the lane briefs. Every count, status and flag rolls up along it, and a project in no lane is shown as such rather than left out.
4. **Holder states.** Each held task is in one state read from its board: unstarted, active, blocked, stale, nudged, proof, resume waiting, resume admitted. Only states that occupy a worker count as open; a blocked chat that is waiting on an answer does not.
5. **Admission under a capacity limit, on a fixed cadence.** A lane's dispatcher line sets its open-worker limit and new starts per tick. A workspace may set one limit shared across lanes that draw on the same account. Resumes are admitted before new starts. The cadence is configuration too: each role's fixed tick and its slot, staggered across the hour so lanes take turns at the shared limit (astrid-dev's lane cadence, [#3392](https://github.com/banodoco/astrid-dev/pull/3392): every 30 minutes, at most 3 new starts per tick).
6. **Dispatch commands.** Claim for a holder, accept a proof mechanically (listing every refusal in one pass), and release a held task with a reason, carrying its notes. Three cases came from live use:
   - **Inherited red.** Accept takes a completed red run when the orchestrator's ruling on the proof says no test fails that does not also fail on a named base run: the bar is no new failures by test id ([#3405](https://github.com/banodoco/astrid-dev/pull/3405)).
   - **Removed row.** Release frees an open reservation whose task row no longer exists; it posts the release and edits no record ([#3408](https://github.com/banodoco/astrid-dev/pull/3408)).
   - **Closed on the board.** Claim refuses a task its board shows closed, and readiness reports the missing record tick as a check, not a hold ([#3396](https://github.com/banodoco/astrid-dev/pull/3396)).
7. **Views.** A view is a scope, a window, metrics and flags, read from the events and statuses; nothing new is typed in.
   - **Flow:** held by state, admitted against the limit, time since the last start, and claim-to-proof and proof-to-accept durations.
   - **Pulse:** what happened in a window (default 3 hours) at release, lane and project level: counts of starts, proofs, accepts, blocks, answers and releases, each held task's state, and each project's event timeline, with flags (astrid-dev `task pulse`, [#3411](https://github.com/banodoco/astrid-dev/pull/3411)). The flags are `OVER CAP`, `IDLE SLOTS` (a free slot and a ready task, nothing started), `NO CLOSE` (tasks held, none accepted), `PROOF WAITING` (a proof unanswered over an hour), `SILENT CHATS` (stale or nudged holders) and `EMPTY QUEUE` (a free slot, no ready task).
   - **Readiness:** the card check over open rows ("could a capable stranger pick this up now and finish it without asking anyone?"): done is clear and testable, it can start now, it is the holder's to decide, and it runs where the holder works. A row that fails is flagged with the fix, so cards are ready by default.
8. **Role queues.** One view, at every level, of what is waiting on whom.
   - **Obligations.** The workspace declares obligations next to its transitions. Each names the record or board state that opens it (a BLOCKED with no ruling, an unanswered READY-PROOF, an idle slot beside a ready task, a row the reader can't classify, an ask addressed to a role), the role that owes the next step, the transitions that discharge it, and how long until it is overdue.
   - **Discharge.** An obligation ends when its state moves, not when someone replies to the post.
   - **Scope.** A role's queue covers its span in the workspace: one project (manager), a lane's projects (orchestrator), or all lanes of a release (lead). `--owed-by` narrows any view to one role.
   - **Items.** Each one names the post to act on and the transition to run, and only the role that transition allows sees it as its own; that settles who accepts which proof.
   - **Escalation.** An overdue item is also shown to the next role up the workspace's escalation chain (dispatcher, orchestrator, lead, owner), so the lead's queue is mostly what is overdue anywhere.
   - **Admission.** The dispatcher's admission (item 5) is its own queue under the capacity limit.
   - **Flags are obligations.** Each pulse flag is declared as an obligation with its owner: `IDLE SLOTS` the dispatcher's, `EMPTY QUEUE` and `PROOF WAITING` the orchestrator's, `NO CLOSE` the lead's. So a check-in acts on its queue rather than reading boards.
9. **Adoption and migration.** Otto dev's lanes can run on it, and astrid-dev moves onto Otto's commands and deletes its own copies of:
   - holder states (`_dev_holder_states`) and `task ready --held`;
   - admission: `task ready --free`, the lane Deployer line's limits and the shared account limit, with blocked chats not counted as open;
   - `task claim --holder`, `task accept` and `task release`;
   - `task flow` and `task pulse`;
   - the fixes listed in items 2 and 6, which become declared rules and their fixtures;
   - `task queue` (`--plan`, `--lane`, `--release`), built in astrid-dev first (7 Dec 2026) as the evidence for item 8;
   - their tests in `scripts/test_dev_transitions.py`, which carry over as Otto's behavioural cases.

   The deployer role and tick pages stay in astrid-dev as local guidance and point at the Otto commands.

Out of scope: opening worker chats (a host adapter's job), reviews, and the worker's own procedure.

## Existing work and decision

Built and in daily use in astrid-dev (see [inputs](inputs.md#planning-evidence)). It rests on [declared transitions](../declared-transitions/plan.md) for guarded commands and its shared state reader, and on [agent hosts and boards](../agent-hosts-and-boards/plan.md) for board reading (HB-2) and health signals (HB-4).

Not folded into an existing project:
- [Agent hosts and boards](../agent-hosts-and-boards/plan.md) covers sessions, delivery and health, not which task a session works on or admission.
- [Release-lane delivery](../release-lane-delivery/plan.md) puts a scheduler out of scope.
- [Workspace management](../workspace-management/plan.md) reads activity from Git history across workspaces; this project's flow comes from boards within a lane. Its day page can later read this flow view.

The owner decided both open questions on 7 December 2026 ([inputs](inputs.md#owner-decisions)): D1, a separate project; D2, it runs in the organisations release's mechanism lane.

## Sequence and readiness

1. **TD-1, inventory.** Read-only. It starts at the mechanism lane's launch, alongside DT-1 and HB-1.
2. **TD-7 onward** wait until declared transitions' shared state reader (DT-2) and HB-2's board reader land on main, so they build on them rather than on astrid-dev's free-text parsing.
3. **TD-7 builds the event stream, declared statuses and the scope tree;** TD-2 builds holder states, admission and cadence on them; TD-3, TD-4 and TD-6 follow it.
4. **TD-5 adopts and migrates.** astrid-dev's part waits for astrid-dev adoption's AD-4, as the release's rulings require, and joins its single cutover.

The placement is the owner's D2; the [mechanism lane brief](../../releases/organisations/briefs/mechanism.md) says when each card starts, and [tasks](tasks.md) holds the cards.

## Interfaces and handoff

Consumes HB-2's board reader, declared transitions' state reader and guarded commands, and HB-4's settings for thresholds. Produces the event stream, declared statuses, holder states, admission, the flow, pulse and readiness views and role queues as commands; statuses and obligations are declared beside the transitions that post and discharge them; HB-4 may read the flow view for its load signal.

## Completion

To be set at TD-1. At minimum: each status fixture in item 2 reads as a hand reading of its board does; a fixture lane where the flow and pulse views' counts, durations and events match a hand count of its board posts, admission refuses a start over a shared limit, and a blocked holder does not occupy a slot. A fixture release where each role's queue lists exactly the obligations a hand reading assigns it, and an overdue one also appears one level up.
