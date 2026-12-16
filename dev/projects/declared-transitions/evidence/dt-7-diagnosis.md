# DT-7.d diagnosis — Astrid smoke failures on the released wheel

**Task:** DT-7.d (Lead ruling #174/7771296292 item 2; records GO-02
#131/7775196058). Question: why did Astrid's smoke suite show 12
FAIL/ERROR results on the released wheel when the same suite passed on
the DT-5 trial build on 14 Dec?

**Answer: environment, for all twelve. No released-package cause and no
consumer-records cause was found.** Every one of the twelve passes on
both wheels once the invocation environment is clean (below).

## Method

Modules containing the twelve (from the bounded rerun log), each run one
module at a time in the retained trial folder under the proof lock
(600s bound per module; test_checks module as a whole exceeds the bound
on both wheels, so its one failing test was run singly):

- Released wheel: `banodoco_otto-0.5.0-py3-none-any.whl` SHA-256
  `9fe7ab55…` in `/tmp/tdmgr/dt7-smoke-venv` (Python 3.13).
- Trial build: DT-5 candidate wheel SHA-256 `f546d489…` in
  `switch/dt5-proof/runtime` (Python 3.11) — the build DT-5's final
  302-test pass ran on.

| Module | Released (polluted env) | Trial build (polluted env) | Released (clean env) | Trial build (clean env) |
| --- | --- | --- | --- | --- |
| test_auto_merge (39) | FAILED failures=2 | FAILED failures=2 | OK | OK |
| test_boards (15) | FAILED errors=3 | FAILED errors=3 | OK | OK |
| test_check_docs (49) | FAILED failures=6 | FAILED failures=6 | OK | OK |
| test_checks (single named test) | FAIL (module timed out at 600s) | FAIL (module timed out at 600s) | OK (1 test) | OK (1 test) |

"Polluted env" = the first diagnosis rerun inherited this dispatcher's
proof-lock PYTHONPATH (`control/otto-current/lib`) and ambient PATH/env,
exactly as the bounded DT-7 rerun had. "Clean env" = `env -u PYTHONPATH`,
`ASTRID_DEV_REPOSITORY=banodoco/astrid-dev` set, and the running venv's
`bin` first on PATH (so subprocess `python3` resolves to the venv
interpreter, as in the DT-5 proof invocations).

## The twelve, with causes

All twelve: **environment**.

1. `test_auto_merge.DirectMergeWorkflowTests.test_eligible_after_green_checks_merges_the_pinned_head` — the workflow subprocess runs `python3 scripts/auto_merge.py` (workflow `run:` block). Polluted: `ModuleNotFoundError: No module named 'tomllib'` via the shadowed controller lib. Clean but system PATH: `No module named 'otto'`. Venv-first PATH: passes on both wheels. Cause: subprocess interpreter/package resolution in the invocation environment.
2. `test_auto_merge.DirectMergeWorkflowTests.test_eligible_with_unfinished_checks_does_not_merge` — same cause, same evidence.
3. `test_boards.BoardsTest.test_comments_pages_until_short_page` — `ValueError: workspace repository identity unavailable; set ASTRID_DEV_REPOSITORY`. The trial folder has no git remote, so identity must come from the env var; first runs lacked it. Passes with it set, both wheels.
4. `test_boards.BoardsTest.test_find_boards_filters_titles_and_roster_output` — same cause.
5. `test_boards.BoardsTest.test_roster_finds_lane_boards_for_briefs_listing_the_release` — same cause.
6. `test_check_docs.StrategyTests.test_real_strategy_passes` — `releases/16.md: Issues block has an invalid row` / `Final Issues block must be frozen` under the polluted PYTHONPATH (controller-lib strategy validation shadowed the venv's). Clean env: passes on both wheels; `releases/16.md` itself is unchanged (trial folder clean at `b1ac3fe`). Cause: invocation PYTHONPATH shadowing.
7. `test_check_docs.StrategyTests.test_branches_valid_and_gated_by_release_number` — same cause.
8. `test_check_docs.StrategyTests.test_branches_repository_may_be_astrid_dev` — same cause.
9. `test_check_docs.StrategyTests.test_every_included_plan_has_a_plan_row` — same cause.
10. `test_check_docs.StrategyTests.test_fix_row_issue_must_be_in_issues_block` — same cause.
11. `test_check_docs.StrategyTests.test_issue_rows_reject_extra_text` — same cause.
12. `test_checks.ProjectDeliveryCheckTests.test_real_repository_passes_delivery_check` — FAIL under polluted env in the bounded run; passes singly under clean env on both wheels (0.152s). Same PYTHONPATH cause. (The full test_checks module exceeds a 600s bound on both wheels in this environment — its long subprocess tests — which is why the bounded suite timed out in this region regardless of wheel.)

## Reading

- Identical results on both wheels in both environments: the released
  wheel (`9fe7ab55…`) and the DT-5 trial build (`f546d489…`) behave the
  same on every module tested. Nothing in the release delta
  (candidate → tag) breaks these Astrid tests.
- The DT-5 final pass (14 Dec, 302 OK) ran with the clean invocation
  environment; the DT-7 bounded reruns inherited this dispatcher's
  proof-lock PYTHONPATH and ambient env, which broke subprocess package
  resolution, shadowed strategy validation, and lacked
  `ASTRID_DEV_REPOSITORY`. The suite's long tail (2h+ of subprocess
  waits) is unchanged.
- No consumer-records cause: trial folder is clean at the DT-5 private
  commit `b1ac3fe`; the same records pass clean-env on both wheels.

No cause lies in the released package, so no #174 escalation and no
0.5.1 patch row arising from this diagnosis. The Astrid smoke suite
itself remains uncompleted at full length on the released wheel (the
45m bounded rerun timed out in its long tail with these environment
failures included); a full-length pass on the released wheel under the
clean invocation environment is the remaining proof, at DT-5's ~2h03
normal duration, whenever the lock order reaches it.

Signed: transitions-dispatch-manager (records evidence, dispatcher-run)
