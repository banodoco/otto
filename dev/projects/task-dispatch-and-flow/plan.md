# Task dispatch and flow

**Project:** Task dispatch and flow

**Goal:** Any Otto workspace can run a lane's tasks through one dispatcher session that admits work under a shared capacity limit, and anyone can see the lane's flow: what is waiting, held, blocked and done, and how long each step takes.

**Status:** queued

**Owner:** Unassigned

**Estimate:** not given. Size it at TD-1.

**Waiting on:** the owner's scope decision ([inputs](inputs.md#owner-decisions)). Skeleton only; nothing is authorised.

## Outcome and scope

astrid-dev runs lanes on a *deployer*: one session per lane that claims cards, admits worker chats, accepts their proofs and releases dead ones, in place of one manager session per project ([astrid-dev Plan 127](https://github.com/banodoco/astrid-dev/tree/main/plans/127-task-deployer)). The commands live in astrid-dev's `scripts/otto_dev.py`. This project makes the general parts Otto mechanism.

1. **Holder states.** Each held task is in one state read from its board: unstarted, active, blocked, stale, nudged, proof, resume waiting, resume admitted. Only states that occupy a worker count as open; a blocked chat that is waiting on an answer does not.
2. **Admission under a capacity limit.** A lane's dispatcher line sets its open-worker limit and new starts per tick. A workspace may set one limit shared across lanes that draw on the same account. Resumes are admitted before new starts.
3. **Dispatch commands.** Claim for a holder, accept a proof mechanically (listing every refusal in one pass), and release a held task with a reason, carrying its notes.
4. **Flow view.** Per lane and across lanes: pending, held by state, admitted against the limit, starts, proofs, accepts and releases in a window, time since the last start, and claim-to-proof and proof-to-accept durations. Derived only from board posts (each post's timestamp and its mailbox header) and records; nothing new is typed in.
5. **Adoption and migration.** Otto dev's lanes can run on it, and astrid-dev moves onto Otto's commands and deletes its own copies of:
   - holder states (`_dev_holder_states`) and `task ready --held`;
   - admission: `task ready --free`, the lane Deployer line's limits and the shared account limit, with blocked chats not counted as open;
   - `task claim --holder`, `task accept` and `task release`;
   - `task flow`;
   - their tests in `scripts/test_dev_transitions.py`, which carry over as Otto's behavioural cases.

   The deployer role and tick pages stay in astrid-dev as local guidance and point at the Otto commands.

Out of scope: opening worker chats (a host adapter's job), reviews, and the worker's own procedure.

## Existing work and decision

Built and in daily use in astrid-dev (see [inputs](inputs.md#planning-evidence)). It rests on [declared transitions](../declared-transitions/plan.md) for guarded commands and its shared state reader, and on [agent hosts and boards](../agent-hosts-and-boards/plan.md) for board reading (HB-2) and health signals (HB-4).

Not folded into an existing project:
- [Agent hosts and boards](../agent-hosts-and-boards/plan.md) covers sessions, delivery and health, not which task a session works on or admission.
- [Release-lane delivery](../release-lane-delivery/plan.md) puts a scheduler out of scope.
- [Workspace management](../workspace-management/plan.md) reads activity from Git history across workspaces; this project's flow comes from boards within a lane. Its day page can later read this flow view.

Whether to fold it into agent hosts and boards instead is decision D1.

## Sequence and readiness

TD-1 inventory first; the rest is outlined in [tasks](tasks.md) and is not ready for dispatch.

## Interfaces and handoff

Consumes HB-2's board reader, declared transitions' state reader and guarded commands, and HB-4's settings for thresholds. Produces holder states, admission and the flow view as commands; HB-4 may read the flow view for its load signal.

## Completion

To be set at TD-1. At minimum: a fixture lane where the flow view's counts and durations match a hand count of its board posts, admission refuses a start over a shared limit, and a blocked holder does not occupy a slot.
