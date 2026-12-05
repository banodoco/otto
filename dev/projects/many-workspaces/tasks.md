# Tasks — Many workspaces

[Plan](plan.md) · [Inputs](inputs.md)

Draft cards. Before dispatch, pin exact inputs, reserve paths and agree proof and authority. MW-1 sets the final card boundaries.

**Task ids:** MW-1 to MW-6, RS1 and R.

**Critical path:** MW-1 → RS1 → MW-2 → MW-3 → MW-4 → R → MW-6.

**Test inventory:** Otto's relationship, view, config and starter tests.

| Task / outcome | Route | Depends on | Scope | Focused proof | Progress |
| --- | --- | --- | --- | --- | --- |
| MW-1 Contracts: cross-workspace references, the view across workspaces, upgrading many, public readiness | S | — | Read-only; Otto dev, astrid-dev and Marketing as witnesses | Recorded contracts with witnesses | [ ] |
| RS1 Review MW-1, one round | S | MW-1 | Read-only | Independent verdict and dispositions | [ ] |
| MW-2 Cross-workspace references checked against pinned snapshots | X | RS1 | Relationships and config; waits for declared workspace shapes R | A reference into another workspace resolves; an unknown one fails at its line | [ ] |
| MW-3 The view across workspaces | X | MW-2 | Views; waits for agent hosts and boards HB-4 | Waiting decisions, blocked work, quiet sessions and dates from three workspaces on one page | [ ] |
| MW-4 Upgrade many workspaces: command and workstream | X | RS1 | CLI and guidance; waits for organisation templates TM-4 | Three workspaces upgraded by separate pull requests with previews and receipts; one failure isolated | [ ] |
| MW-5 Public documentation, schema versioning and migration notes, public publication | S | MW-1 | `docs/`, `README.md`, release procedure | Documentation reviewed by a reader with no context | [ ] |
| R Final review, one round, then the owner's release | S | MW-3, MW-4, MW-5 | Read-only, then release | Verdict, package identity, receipt | [ ] |
| MW-6 Rehearsal from public documentation alone | X | R | A fresh agent, public documents only | Stands up, runs and upgrades a workspace; every gap recorded | [ ] |
