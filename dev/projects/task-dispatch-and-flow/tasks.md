# Tasks — Task dispatch and flow

[Plan](plan.md) · [Inputs](inputs.md)

Draft cards. Before dispatch, pin exact inputs, reserve paths and agree proof and authority. TD-1 sets the final card boundaries.

**Critical path:** TD-1 → TD-2 → TD-3 → TD-5; TD-6 runs beside TD-3. TD-1 starts at the [mechanism lane](../../releases/organisations/briefs/mechanism.md)'s launch; TD-2 onwards also wait on declared transitions DT-2 and agent hosts and boards HB-2 landing on main.

**Test inventory:** None yet. astrid-dev's `scripts/test_dev_transitions.py` holds the current behavioural cases.

| Task / outcome | Route | Depends on | Scope | Focused proof | Progress |
| --- | --- | --- | --- | --- | --- |
| TD-1 Inventory: each astrid-dev dispatch command and page mapped to Otto mechanism or local policy; estimate | S | — | Read-only | Every command and page mapped, with a reason for each local item | [ ] |
| TD-2 Holder states and admission with a per-lane and shared limit | X | TD-1 | To be set at TD-1 | Fixture boards: a blocked holder takes no slot; a start over the shared limit is refused; resumes before starts | [ ] |
| TD-3 Claim, accept and release commands | X | TD-2 | To be set at TD-1 | Each refusal listed in one pass; a release keeps the holder's notes | [ ] |
| TD-4 Flow view | X | TD-2 | To be set at TD-1 | Counts and durations match a hand count on a fixture board | [ ] |
| TD-6 Role queues: obligations declared beside transitions; one queue view scoped to a project, a lane or a release, with escalation when overdue | X | TD-2 | To be set at TD-1 | A fixture release: each role's queue lists exactly the obligations a hand reading assigns it; an answered ask, a moved state and a release each end their obligation; an overdue item appears one level up | [ ] |
| TD-5 Adoption and migration: Otto dev runs a lane on it; astrid-dev's deployer lanes switch to Otto's commands and its own copies (listed in the plan, item 6) are deleted | X | TD-3, TD-4, TD-6 | `dev/` and astrid-dev | A live lane admits, accepts and releases; astrid-dev's existing deployer test cases pass against Otto's commands before its copies are deleted | [ ] |
