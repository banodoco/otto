# Task dispatch and flow

**Project:** Task dispatch and flow

**Goal:** Any Otto workspace can run a lane's tasks through one dispatcher session that admits work under a shared capacity limit. Anyone can see the lane's flow: what is waiting, held, blocked and done, and how long each step takes. Each role, at any level, can see what is waiting on it next.

**Status:** queued

**Owner:** POM; manager not yet assigned

**Estimate:** not given. Size it at TD-1.

**Waiting on:** the owner's go to resume the [organisations release](../../releases/organisations.md), which is paused and third in the [release order](../../releases/README.md#release-order). Then TD-2 onward wait on declared transitions' shared state reader (DT-2) and agent hosts and boards' board reader (HB-2) landing on main. The [mechanism lane brief](../../releases/organisations/briefs/mechanism.md) says when each card starts.

## Outcome and scope

astrid-dev runs lanes on a *deployer*: one session per lane that claims cards, admits worker chats, accepts their proofs and releases dead ones, in place of one manager session per project ([astrid-dev Plan 127](https://github.com/banodoco/astrid-dev/tree/main/plans/127-task-deployer)). The commands live in astrid-dev's `scripts/otto_dev.py`. This project makes the general parts Otto mechanism.

1. **Holder states.** Each held task is in one state read from its board: unstarted, active, blocked, stale, nudged, proof, resume waiting, resume admitted. Only states that occupy a worker count as open; a blocked chat that is waiting on an answer does not.
2. **Admission under a capacity limit.** A lane's dispatcher line sets its open-worker limit and new starts per tick. A workspace may set one limit shared across lanes that draw on the same account. Resumes are admitted before new starts.
3. **Dispatch commands.** Claim for a holder, accept a proof mechanically (listing every refusal in one pass), and release a held task with a reason, carrying its notes.
4. **Flow view.** Per lane and across lanes: pending, held by state, admitted against the limit, starts, proofs, accepts and releases in a window, time since the last start, and claim-to-proof and proof-to-accept durations. Derived only from board posts (each post's timestamp and its mailbox header) and records; nothing new is typed in.
5. **Role queues.** One view, at every level, of what is waiting on whom.
   - **Obligations.** The workspace declares obligations next to its transitions. Each names the record or board state that opens it (a BLOCKED with no ruling, an unanswered READY-PROOF, an idle slot beside a ready task, a row the reader can't classify, an ask addressed to a role), the role that owes the next step, the transitions that discharge it, and how long until it is overdue.
   - **Discharge.** An obligation ends when its state moves, not when someone replies to the post.
   - **Scope.** A role's queue covers its span in the workspace: one project (manager), a lane's projects (orchestrator), or all lanes of a release (lead). `--owed-by` narrows any view to one role.
   - **Items.** Each one names the post to act on and the transition to run, and only the role that transition allows sees it as its own; that settles who accepts which proof.
   - **Escalation.** An overdue item is also shown to the next role up the workspace's escalation chain (dispatcher, orchestrator, lead, owner), so the lead's queue is mostly what is overdue anywhere.
   - **Admission.** The dispatcher's admission (item 2) is its own queue under the capacity limit.
6. **Adoption and migration.** Otto dev's lanes can run on it, and astrid-dev moves onto Otto's commands and deletes its own copies of:
   - holder states (`_dev_holder_states`) and `task ready --held`;
   - admission: `task ready --free`, the lane Deployer line's limits and the shared account limit, with blocked chats not counted as open;
   - `task claim --holder`, `task accept` and `task release`;
   - `task flow`;
   - `task queue` (`--plan`, `--lane`, `--release`), built in astrid-dev first (7 Dec 2026) as the evidence for item 5;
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
2. **TD-2 onward** wait until declared transitions' shared state reader (DT-2) and HB-2's board reader land on main, so they build on them rather than on astrid-dev's free-text parsing.
3. **TD-2 builds holder states and admission;** TD-3, TD-4 and TD-6 follow it.
4. **TD-5 adopts and migrates.** astrid-dev's part waits for astrid-dev adoption's AD-4, as the release's rulings require, and joins its single cutover.

The placement is the owner's D2; the [mechanism lane brief](../../releases/organisations/briefs/mechanism.md) says when each card starts, and [tasks](tasks.md) holds the cards.

## Interfaces and handoff

Consumes HB-2's board reader, declared transitions' state reader and guarded commands, and HB-4's settings for thresholds. Produces holder states, admission, the flow view and role queues as commands; obligations are declared beside the transitions that discharge them; HB-4 may read the flow view for its load signal.

## Completion

To be set at TD-1. At minimum: a fixture lane where the flow view's counts and durations match a hand count of its board posts, admission refuses a start over a shared limit, and a blocked holder does not occupy a slot. A fixture release where each role's queue lists exactly the obligations a hand reading assigns it, and an overdue one also appears one level up.
