# Tasks — Shared GitHub reads

[Plan](plan.md) · [Inputs](inputs.md) · [External prerequisites](../../releases/managed-workers/briefs/fleet-operations.md#projects-and-joins)

**Task ids:** GH-1, GH-2, GH-3, R.

**Critical path:** GH-1 → GH-2 and GH-3 in parallel → R.

**Test inventory:** Existing tests/test_boards.py, tests/test_gh.py and tests/test_send.py. New tests/test_shared_reads.py and tests/test_github_budget.py. External issue-channel tests/receiver-e2e/run.sh and tests/astrid-otto/otto.test.mjs.

The named new files are proposed focused checks. Confirm paths at dispatch. Include the relevant tests in each scope. Use disposable fixtures. Preserve existing assertions and capture the revisions, command, expected refusal and observed result. Amend before changing a pinned contract.

| Task / outcome | Route | Depends on | Scope | Focused proof | Progress |
| --- | --- | --- | --- | --- | --- |
| GH-1 Reproduce and count | N | — | New tests/test_shared_reads.py and a transport inventory including Astrid scripts/boards.py, gh_cache.py and otto_dev.py. | Measure 50 concurrent cold and warm readers, separate scopes, pagination, direct gh, search, GraphQL and GH_TOKEN paths. Identify what bypasses sharing. | [x] [133 focused tests and transport counts](https://github.com/banodoco/otto/issues/424#issuecomment-7784691800) |
| GH-2 Share reads and route wakes | X | GH-1 | New otto/shared_reads.py behind boards.py:ConditionalBoardReader. Adapter integration fixture in tests/test_shared_reads.py. Order refreshes against invalidation. | One cold fetch for 50 equal requests. Force an older response after invalidation. Reconcile a missed delivery. Verify wrong recipient, stale holder and duplicate each cause zero extra turns in the real receiver suite. On broad subscriptions consume a STATUS and its replay without waking. A trusted request from a different session on the same account must still wake exactly once. Check cursor progress and reject a forged sender. | [x] [MERGED — PR #496 @ 9e4c9587](https://github.com/banodoco/otto/pull/496) |
| GH-3 Bound repeated dashboard reads | X | GH-1 | New otto/github_budget.py and tests/test_github_budget.py. Coordinate concurrent callers across task flow, pulse, ready and PR checks. | Simulate 403, 429, reset and secondary throttling. Bound retries, distinguish core, search and GraphQL budgets and reserve control capacity. Incomplete reads remain unknown. | [x] [MERGED — PR #488 @ a6f57813](https://github.com/banodoco/otto/pull/488) |
| R Check the joined read path | N | GH-2, GH-3 | Review scope separation, write readback and dispatch bypasses. | Record the measured request delta per operation and close findings before M2. | [x] [HOLD](https://github.com/banodoco/otto/issues/422#issuecomment-7912752265) |
