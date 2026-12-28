# Tasks — Workspace management

[Plan](plan.md) · [Inputs](inputs.md)

The [22 December reset](inputs.md#planning-evidence) starts with a producer and two independently reviewable uses. WM-1 includes the contract and its executable example. WM-9 and WM-10 exercise it before broader adoption. Drafts can use fixtures. Check the actual producer and consumer revisions together before claiming integration.

**Task ids:** WM-1 through WM-10, RS1 and R.

**Critical path:** WM-1 → RS1 → WM-9 and WM-10 → WM-2 → WM-3 → WM-4, WM-5 and WM-6 → R → WM-8. WM-7 joins before R.

**Test inventory:** Declared milestones, record and table readers, calendar projections, time snapshot tests, consumer and Hub readback. The wider programme also needs history, reference, upgrade and newcomer tests.

| Task / outcome | Route | Depends on | Scope | Focused proof | Progress |
| --- | --- | --- | --- | --- | --- |
| WM-1 Define the first time snapshot and exercise it on owned rows | S | — | `otto/time_snapshot.py`, focused tests and guidance. Reuse declared milestones. | Compare a project and another record at an explicit as-of. Distinguish target, deadline, review, window, unset date and blocked prerequisite. Verify source locations, evidence dates, deterministic output and unchanged inputs. | [x] [Source candidate](inputs.md#candidate-evidence) |
| RS1 Review the first contract, one round | S | WM-1 | Read-only review of the producer and example payloads | Trace one row to its owner. Challenge a missing date, stale progress, a cancelled dependency and an ambiguous identity. Record verdict and dispositions. | [x] [Round 1 HOLD](evidence/rs1-round-1.md) — one blocker and four nonblocking findings. The [WM-1 amendment and Lead ruling](inputs.md#first-time-consumers) cleared the blocker for WM-9 and WM-10. |
| WM-9 Exercise the contract in a first consumer | X | RS1 | Separate consumer change with local declarations and source links | Change a project’s next check at source. Verify the refreshed result and the absence of duplicate tasks or inferred dates. | [x] [Move a review and restore it](inputs.md#first-time-consumers) |
| WM-10 Combine snapshots in Hub | X | RS1 | Separate Hub change. Read-only aggregation. | Combine fixtures with the same local key. Trace each to the right source. Distinguish empty, missing, stale and incompatible inputs. Verify no dispatch or write. | [x] [Two sources, coverage and read-only aggregation](inputs.md#first-time-consumers) |
| WM-2 Add activity history to the per-workspace snapshot | X | WM-9, WM-10 | Record history and dated changes | A late entry shows both the supported event date and its recording date. A commit alone cannot establish when someone did the work. | [ ] |
| WM-3 Prove the management workspace and day view | X | WM-2 | Workspace list, template, day page, calendar and owner queue | Reconcile a day across three fixtures. Check every item and exception against its source and account for every listed workspace. | [ ] |
| WM-4 Report health across workspaces | X | WM-3 | Health and outstanding asks | Show quiet sessions and unanswered asks from two sources with the evidence behind each flag. | [ ] |
| WM-5 Resolve cross-workspace references | X | WM-2 | Snapshot-backed record and row references | Resolve a declared reference across workspaces and refuse an unknown one at its source line. | [ ] |
| WM-6 Prepare upgrades independently | X | WM-3 | Coordinated upgrade proposals with separate approvals | Preview three upgrades with isolated evidence. One failed proposal leaves the others intact. | [ ] |
| WM-7 Document adoption and migration | S | WM-3 | Public setup, version compatibility and upgrade guidance | A reader without prior context identifies the producer version and adds a workspace with a compatible snapshot. | [ ] |
| R Review the integrated candidate, one round | S | WM-4, WM-5, WM-6, WM-7 | Independent read-only review | Record verdict, dispositions and exact candidate identity. Publication remains an owner decision. | [ ] |
| WM-8 Verify a real day and a newcomer setup | X | R | Authorised integration and independent rehearsal | Meet the [gap criteria](../../gaps/no-view-across-workspaces.md#closure-evidence) across three real workspaces. Record the verified revisions, redacted results and remaining limits. | [ ] |

The remaining programme from WM-2 through WM-8 stays queued. The original template and host dependencies still need checking at pickup. No row starts a managed run.
