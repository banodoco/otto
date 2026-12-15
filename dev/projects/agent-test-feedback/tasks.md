# Tasks — Agent test feedback

[Plan](plan.md) · [Inputs](inputs.md)

Queued outline. Confirm the scope, routes, focused checks and review allowance before dispatch.

**Task ids:** AT-1 through AT-5.

**Critical path:** AT-1 → retained AT-2 and AT-3 in parallel → AT-4 → AT-5. Close after AT-1 if existing mechanisms cover every case.

**Test inventory:** [Runner tests](../../../tests/test_agent_tests.py), [Otto dev cases](../../agent-tests/README.md) and disposable fixtures. Check an installed candidate separately from source.

| Task / outcome | Route | Depends on | Scope | Focused proof | Progress |
| --- | --- | --- | --- | --- | --- |
| AT-1 Establish the gaps | N | — | Compare current runner, host capabilities, case chains and run sheets against both example workflows | Trace each requested observation to existing evidence or a specific missing result. Remove covered tasks. | [ ] |
| AT-2 Preserve chain evidence | N | AT-1 | Runner message selection, judge inputs and related runner tests | Two recipients receive only their own original messages. The judge sees each delivered message. Missing handovers and empty reports cannot earn a pass. | [ ] |
| AT-3 Record offline actions | X | AT-1 | Fixture tools, clock and traces. Ordering across retries can misattribute a wake to a new attempt. | Replay a refused schedule, a delayed receipt and a retained job. Distinguish a claimed action from a successful call and its later delivery. Verify no real side effects. | [ ] |
| AT-4 Connect findings to corrections | N | AT-2, AT-3 | Existing judge, run sheets, status and improvement guidance | Attribute one shared cause to its owning instruction or tool. Change only the preparer's source and identify affected recipients for replay. Preserve the earlier verdict and unrelated evidence. | [ ] |
| AT-5 Prove repeatability | N | AT-4 | Installed candidate, disposable software and publication workspaces | Replay both from ordinary requests with fresh actors. A repaired instruction changes the observed action. An unapproved publication stays held. Compare the traces and record boundaries. | [ ] |
