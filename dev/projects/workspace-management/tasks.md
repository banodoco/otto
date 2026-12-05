# Tasks — Workspace management

[Plan](plan.md) · [Inputs](inputs.md)

Draft cards. Before dispatch, pin exact inputs, reserve paths and agree proof and authority. WM-1 sets the final card boundaries.

**Task ids:** WM-1 to WM-8, RS1 and R.

**Critical path:** WM-1 → RS1 → WM-2 → WM-3 → WM-4 → R → WM-8.

**Test inventory:** Otto's record, view, relationship, config and starter tests.

| Task / outcome | Route | Depends on | Scope | Focused proof | Progress |
| --- | --- | --- | --- | --- | --- |
| WM-1 Skeleton and snapshot contract: items, state categories, date roles, holders, activity, snapshot schema; mapped for Otto dev, astrid-dev and Marketing | S | — | Read-only; agreed with declared workspace shapes DS-1 | Each witness's kinds, states and dates mapped onto the skeleton; unmappable cases listed | [ ] |
| RS1 Review WM-1, one round | S | WM-1 | Read-only | Independent verdict and dispositions | [ ] |
| WM-2 Activity from history and the per-workspace snapshot | X | RS1 | Generated view; waits for declared workspace shapes R | Snapshot of a fixture workspace lists items, categories, dates, holders and dated activity from its history | [ ] |
| WM-3 Management workspace and template: workspace records, day page, calendar, waiting on the owner | X | WM-2 | Organisation templates catalogue entry; waits for TM-3 | A day across three fixture workspaces shows done, due, scheduled, active and blocked items with links | [ ] |
| WM-4 Health across workspaces | X | WM-3 | Waits for agent hosts and boards HB-4 | Quiet sessions and unanswered asks from two workspaces on one page | [ ] |
| WM-5 Cross-workspace references against snapshots | X | WM-2 | Relationships | A reference into another workspace resolves; an unknown one fails at its line | [ ] |
| WM-6 Upgrade together: command and workstream | X | WM-3 | Waits for organisation templates TM-4 | Three workspaces upgraded by separate pull requests with previews and receipts; one failure isolated | [ ] |
| WM-7 Newcomer documentation; versioned declaration and snapshot schema with migration notes | S | WM-1 | `docs/`, `README.md` | Reviewed by a reader with no context | [ ] |
| R Final review, one round, then the owner's release | S | WM-4, WM-5, WM-6, WM-7 | Read-only, then release | Verdict, package identity, receipt | [ ] |
| WM-8 Proof: the owner's real day across three workspaces; a newcomer from public documentation | X | R | The owner's management workspace; a fresh agent | Every day-page entry traceable to record and commit; newcomer gaps recorded | [ ] |
