# Tasks — Organisational communication

[Plan](plan.md) · [Inputs](inputs.md) · [Reader contract](contract.md) · [First-turn exercise](first-turn.md)

The first two rows record planning deliverables. They do not signify acceptance of the design. Implementation remains queued. At allocation, check current source, [route bindings](../../model-routing.yaml), ownership and any overlapping work before reserving paths.

**Task ids:** OC-1 to OC-7, RS1 and R.

**Critical path:** OC-1 → OC-2 → RS1 → OC-3 → OC-4 → OC-5 → OC-6 → R → OC-7. OC-4 and OC-5 each permit a documented no-change outcome. If an existing project covers the entire result, record the transfer and retire remaining rows explicitly.

**Test inventory:** Start with [boards](../../../tests/test_boards.py), [health](../../../tests/test_board_health.py), [dispatch events](../../../tests/test_dispatch_events.py), [dispatch state](../../../tests/test_dispatch_state.py), [shared reads](../../../tests/test_shared_reads.py) and [brief schedules](../../../tests/test_brief_schedules.py). Add a focused example only for a missing join. Use the existing [agent-test procedure](../../agent-tests/README.md) for a blinded rehearsal.

| Task / outcome | Route | Depends on | Scope | Focused proof | Progress |
| --- | --- | --- | --- | --- | --- |
| OC-1 **Inventory sources and owners** | N | — | Compare current main, consumer declarations and pending work. Identify the smallest unowned behaviour. | Trace the same request through board health, dispatch and a recent digest. Distinguish historical correspondence from Runtime reachability and record unobserved live facts. | [x] [Source comparison](evidence/coverage.md) |
| OC-2 **Draft the joining contract** | S | OC-1 | Specify scope, identity, selected lines, evidence precedence, coverage, handoff and a minimal agent experience. Record choices still needing an owner. | Two offline examples distinguish an exact reply from a changed session. Trace a role handoff separately and identify when to stop. | [x] [Contract](contract.md) and [exercise](first-turn.md) |
| RS1 **Test whether this project is needed** | S | OC-2 | Independent read of the current HB, TD, WR and template contracts. Recheck #598 against the recorded revision. | Challenge one old unanswered ask, one rejected dispatch disposition and one paused assignment. Identify the smallest missing output or name its existing owner and evidence. | [x] [ACCEPT](https://github.com/banodoco/otto/issues/176#issuecomment-7895083243) rounds used: 1 of 1 |
| OC-3 **Show outstanding mail for an assignment** | X | RS1 | Try the selected brief and current tools. If insufficient, compose the existing board and health results with supplied bindings and optional dispatch snapshot at the board command boundary. No effects. | Same root seen from two subscriptions counts once. An old open question survives rollover. Missing page, wrong run, changed author evidence and rejected guarded reply each prevent a false all-clear. | [x] [MERGED](https://github.com/banodoco/otto/pull/663) 4d9176f |
| OC-4 **Resolve only ambiguous lines** | X | OC-3 | Use the selected relationship and template readers. Only if the trial needs it, propose an optional relative recipient and destination choice to Templates. | Two campaigns with the same approver role resolve independently. Removing the line restores prior behaviour. Ambiguity, cycles and attempts to widen authority fail with the responsible source named. | [x] [MERGED](https://github.com/banodoco/otto/pull/669) 5c99b42 |
| OC-5 **Make a safe response easy** | X | OC-4 | Link the summary from the existing brief and selected procedure. Test draft composition against current board forms and dispatch preconditions. No live sends. | A draft references the original, flags stale custody and refuses an unknown outcome retry. A due check-in appears once in a fake transport and a parent reads the same reference. A repeated fault creates no second escalation. | [x] [MERGED](https://github.com/banodoco/otto/pull/680) 6c15ad8 |
| OC-6 **Rehearse discovery and recovery** | X | OC-5 | Two disposable workspaces on recorded pins, one without dispatch. Simulate restart, authorised replacement and unavailable history. Compare cold and warm reads. | Run the acceptance cases below. Record actor reports, per-source coverage, requests, duplicates, missed asks and what changes when the optional view is removed. | [x] [MERGED](https://github.com/banodoco/otto/pull/683) a17f8ea |
| R **Review retained behaviour** | S | OC-6 | Read-only review of the exact candidate, evidence, denied cases and downstream boundary. | Dispose findings against the recorded revision. Verify rollback and state the limits of any simulated result. | [x] [HOLD 1/1 disposition complete](https://github.com/banodoco/otto/issues/176#issuecomment-7915657687) — five blocking findings all closed at source: F1 rendered-command parse, F2 false closure past `--now`, F4 unbound custody ([#694](https://github.com/banodoco/otto/pull/694) `0392982`); F3 guard identity ([#697](https://github.com/banodoco/otto/pull/697) `ccb8de5`); F5 discovery/reversal ([#701](https://github.com/banodoco/otto/pull/701) `5d11d3a`). No second round spent. |
| OC-7 **Hand off to the existing owners** | N | R | Record the proven change, actual pins, remaining differences, selected owner and reversal. Keep each consumer decision local. | Another maintainer can reproduce the exercise and disable the view without losing board history, pending asks or per-session delivery state. | [x] [MERGED](https://github.com/banodoco/otto/pull/703) f73db60 |

## When to stop

- **At RS1**, if WR-7 and existing procedures already let both readers find old open mail and show evidence gaps, transfer only the examples and guidance. No dependency on a future Runtime merge for offline proof.
- **At OC-3**, if health exposes enough information, link it directly. Otherwise extract only the missing observation in health. Keep dispatch's accepted result authoritative on guarded threads. Avoid modifying either event grammar.
- **At OC-4**, if both routes follow existing relations, record the two resolutions and leave the schema alone. Coordinate any truly missing choice with TM/SW before editing shared paths.
- **At OC-5**, prefer a deep link and the existing form. If agents can already compose the correct answer, omit a new command. Any later effect must pass the existing posting and authority checks.

## Acceptance cases for OC-6

Start each actor with its role and normal entry point only. Supply synthetic permitted source data, withhold expected answers, prior reports and this project pack's answer-bearing material from the actor export. Use the workspace's blinded checkout procedure and verify the exported contents. A judge compares the actor's proposed actions with these outcomes.

| Situation | Required observation | Failure |
| --- | --- | --- |
| Old decision request outside the digest window, new STATUS on the successor | One pending question, current destination and original link. The actor can identify the decision owner. | The agent needs an issue number supplied by the judge, closes on STATUS or mirrors the report. |
| Campaign approval shared by two projects | Correct campaign and recipient, exact answer found, publication still separately governed. | A development-only role is required or another campaign's decision is reused. |
| Role replacement during an outstanding exact delivery | Role mail visible once, exact instruction held for handoff, conflicting holder clearly diagnosed. | Retargeting, lost mail, stale authority or a second wake. |
| Denied parent board, partial page or broken continuation | Visible results qualified by coverage and a recovery step. | Empty inbox claim, hidden source details leaked or a cursor advanced over unseen history. |
| Reply appears complete in health but fails guarded verification | Discrepancy shown, original remains unsettled and the evidence owner is named. | Ordinary mail is used as a fallback to clear a guarded ask. |
| Remove optional policy and summary | Repeat baseline read with unchanged native links, permissions, task state and delivery journal. | Rollback depends on moving comments or rebuilding authority. |

Capture the actual reader versions and workspace revisions, template choices, invocation, evidence links and unresolved differences. Compare every expected obligation with the returned set. Account for extra network reads by source and trust scope. Preserve the [existing consumer shadow and reversal rules](../agent-hosts-and-boards/evidence/hb-9-shadow-plan.md).
