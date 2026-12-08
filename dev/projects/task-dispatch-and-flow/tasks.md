# Tasks — Task dispatch and flow

[Plan](plan.md) · [Inputs](inputs.md)

Draft cards. Before dispatch, pin exact inputs, reserve paths and agree proof and authority. TD-1 sets the final card boundaries.

**Critical path:** TD-1 → TD-7 → TD-2 → TD-3 → TD-5; TD-4 and TD-6 run beside TD-3. TD-1 starts at the [transitions-and-dispatch lane](../../releases/dispatch-mechanism/briefs/transitions-and-dispatch.md)'s launch; TD-7 onwards also wait on declared transitions DT-2 and agent hosts and boards HB-2 landing on main.

**Test inventory:** None yet. astrid-dev's `scripts/test_dev_transitions.py` holds the current behavioural cases.

| Task / outcome | Route | Depends on | Scope | Focused proof | Progress |
| --- | --- | --- | --- | --- | --- |
| TD-1 Inventory: each astrid-dev dispatch command and page mapped to Otto mechanism or local policy; estimate | S | — | Read-only | Every command and page mapped, with a reason for each local item | [ ] |
| TD-7 Events, declared statuses and the scope tree: typed board posts read as one event stream; statuses and the events that move them declared beside the transitions; rollups along workspace, release, lane, project and task | X | TD-1 | To be set at TD-1 | Fixture boards, one per astrid-dev fault of 7 Dec 2026 (plan, item 2): a late `delivered:` ACK, a holder's own start ACK, a task closed on its board before its record tick, a reservation whose row was removed; each reads as a hand reading does, and a project in no lane is shown; a post that does not match its type is refused when written | [ ] |
| TD-2 Holder states, admission with a per-lane and shared limit, and cadence as configuration | X | TD-7 | To be set at TD-1 | Fixture boards: a blocked holder takes no slot; a start over the shared limit or the per-tick starts is refused; resumes before starts; each role's slot read from configuration; each state names its next mover; a route held until a time admits no start; a row that runs on the owner's computer is never admitted | [ ] |
| TD-3 Claim, accept and release commands | X | TD-2 | To be set at TD-1 | Each refusal listed in one pass; a release keeps the holder's notes; accept takes a red run only with an orchestrator ruling of no new failures by id against a named base run; release frees a reservation whose row is gone; claim refuses a task closed on its board; accept takes an earlier holder's proof and a proof repaired by a named forward-merge; a board RELEASE frees the card | [ ] |
| TD-4 Views: flow, pulse (release, lane and project levels, event timeline, flags) and readiness (the card check) | X | TD-7 | To be set at TD-1 | Counts, durations, events and each flag match a hand count on a fixture release; the card check flags each failing row with its fix | [ ] |
| TD-6 Role queues: obligations declared beside transitions; one queue view scoped to a project, a lane or a release, with escalation when overdue; each pulse flag declared as an obligation with its owner | X | TD-2 | To be set at TD-1 | A fixture release: each role's queue lists exactly the obligations a hand reading assigns it; an answered ask, a moved state and a release each end their obligation; an overdue item appears one level up; a permission refusal stays with its decider; a card whose next move has been the orchestrator's for two slots is its obligation | [ ] |
| TD-5 Adoption and migration: Otto dev runs a lane on it; astrid-dev's deployer lanes switch to Otto's commands and its own copies (listed in the plan, item 9, including `task pulse`) are deleted | X | TD-3, TD-4, TD-6 | `dev/` and astrid-dev | A live lane admits, accepts and releases; astrid-dev's existing deployer test cases pass against Otto's commands before its copies are deleted | [ ] |
