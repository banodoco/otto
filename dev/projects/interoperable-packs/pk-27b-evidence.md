# PK-27b — rehearse independent adoption on five disposable roots

**Status: OBSERVED.** Installed-package integration tests, local Git fixtures and
this project evidence, on branch `pack-integration/pk-27b-five-root-rehearsal`
built on `origin/main@28802034`. Nothing here is a publication, a package
publish, a pin bump, a spend, a cloud job or a live Hub/dispatch/schedule
change: every test runs offline (the pack tool runs and the Git fetches are
wrapped in `tests.pk27a_consumer_fixtures.offline`, which raises on any socket).

This is the five-disposable-root rehearsal for [PK-27b](tasks.md) and the
[Additional Stage B evidence](plan.md#additional-stage-b-evidence) row. It is
not the independent `R` review and does not close `R`. The task-table row stays
unticked here; the orchestrator ticks it after merge.

## What was built

| Item | Value |
| --- | --- |
| Test module | `tests/test_pk27b_five_root_rehearsal.py` (new, 20 tests) |
| Reused fixtures | `tests/pk27a_consumer_fixtures.py` (`materialise`, `git_repo`, `tree_digest`, `offline`) and `tests/fixtures/pk27a_consumer/` |
| Reused prerequisites | PK-21/22 (`otto.pack_cli` transaction + removal ownership), PK-23 (`otto.pack_manifest.admit`), PK-24 (`otto.pack_cli.reviewed_packs` / `_live_review_inputs`), PK-25 (`scripts/bump_workspace_pin.compare_effects` / `replacement_findings`), PK-26 (`packs/gpu-qualification`) |
| Files changed | `tests/test_pk27b_five_root_rehearsal.py`, `tests/pk27b_red_check.py`, this file only |
| Core files changed | none — no worker/hot file (`otto/config.py`, `templates.py`, `checks.py`, `cli.py`, `declarations.py`, `dispatch_queues.py`, `pack_cli.py`, `adaptations.py`, `inventory.py`), no `.github/workflows/**`, no `scripts/ci_dev_workspace.py` |

## The five disposable roots

Each root is a fresh temp directory with its own local Git repo (`git init`, an
initial commit, and `refs/remotes/origin/main` published so a granted
`otto tool` run has a trusted branch policy). The source packs are rebuilt as a
deterministic local Git origin (`git_repo` under the pinned `GIT_ENV` identity),
and the vendored bytes are extracted with the same `git archive` the engine's
`_fetch` uses.

| # | Card shape | Root | Materialised from / construction |
| --- | --- | --- | --- |
| 1 | fresh software | `fresh` | `workspaces/fresh-software` (wheel `delivery` + git `interop-demo`) |
| 2 | solo Lean workspace | `lean` | `workspaces/solo-lean` (the repo authors its own `local` pack) |
| 3 | manual local edits | `edits` | `workspaces/manual-divergence` (hand-edited answer, version-stamped override, local replacement) |
| 4 | optional addition | `addition` | `fresh-software` + Desloppify and GPU qualification installed later through `otto packs add` |
| 5 | replacement | `replacement` | `fresh-software` + a `[guidance.replacements]` entry replacing a pack target with a workspace file |

`test_five_roots_are_distinct_tracked_trees_each_with_a_local_git_repo` proves
all five exist, are distinct, and compose as declared.

## Card clause → test → result

| Card clause (verbatim) | Test | Result |
| --- | --- | --- |
| "Rehearse independent adoption on five disposable roots … installed-package integration tests, local Git fixtures" | `FiveRootTests.test_five_roots_are_distinct_tracked_trees_each_with_a_local_git_repo` | PASS — 5 distinct tracked trees, each with `.git` |
| "Exercise fresh software" | `AdditionTests.test_desloppify_alone_selects_and_runs_offline_without_a_new_duty` (+ every other test's `fresh` root) | PASS |
| "a solo Lean workspace" | `FiveRootTests.…` (lean root) | PASS — one `unmet-requires: delivery` refusal, named (see gaps) |
| "manual edits" | `RemovalRollbackTests.test_a_removal_keeps_workspace_manual_edits_and_leaves_the_rest_alone`; `RollingUpdateTests.test_a_safe_move_applies_and_a_duty_activating_move_is_held` | PASS — workspace-authored files survive a removal and a held update writes nothing |
| "additions" | `AdditionTests.test_desloppify_alone_…`, `test_gpu_qualification_alone_…`, `test_both_packs_together_add_exactly_their_union_with_one_duty` | PASS — the delta equals the pack's own declaration, nothing more |
| "replacement" | `RollingUpdateTests.test_a_conflict_behind_a_local_replacement_is_held_by_the_pk25_comparison` | PASS — hidden-fix and conflicting-intent both classified |
| "Include Desloppify and GPU qualification separately and together" | the three `AdditionTests` above, each running the real declared tool offline through `otto tool` | PASS — `desloppify scan` exits `0` with empty stderr and writes its `operation: scan` record; `gpu-qualification verify` exits `0` with empty stderr and reports `qualified: true` |
| "no unexpected duty or role appears" | `AdditionTests…` (role/duty sets) and the same assertions in the together case | PASS — roles `{sweep-coordinator}`, duties `{deslop-sweep-due}`, GPU adds none |
| "Bump base, add-on and both" | `BumpTests.test_bumping_the_base_pack_names_only_its_own_new_items`, `…the_add_on…`, `…bumping_both_reports_both_changes_independently` | PASS — `plan_update` names the moving packs, their per-file diffs and their silent additions |
| "Update two roots while three retain identical tracked hashes" | `RollingUpdateTests.test_two_roots_update_while_the_other_three_keep_identical_tracked_hashes` | PASS — `fresh` and `replacement` move; `lean`, `addition`, `edits` keep identical tracked digests |
| "Prove safe versus held rolling updates" | `RollingUpdateTests.test_a_safe_move_applies_and_a_duty_activating_move_is_held` | PASS — prose-only move applies (`exit 0`); duty-activating move is refused (`exit 1`, "would newly activate binding cadence") |
| "with PK-23 … active" | `RollingUpdateTests.test_pk23_admission_is_active_for_the_rolling_selection`, `RemovalRollbackTests.test_a_removal_of_a_pack_another_pack_requires_is_blocked` | PASS — `admit` refuses `unmet-requires` by name; `packs add` refuses and writes nothing; removing `delivery` is blocked by `desloppify requires delivery` |
| "PK-24 … active" | `RollingUpdateTests.test_pk24_live_review_inputs_reopen_after_a_rolling_update` | PASS — a stale recorded input drops the pack out of `reviewed_packs`, and re-signing restores it |
| "conflicts" | `RollingUpdateTests.test_a_conflict_behind_a_local_replacement_is_held_by_the_pk25_comparison` | PASS — `replacement_findings` → `hidden-fix` then `conflicting-intent`; `compare_effects` blocks and prints "**Held for review**" |
| "offline replay" | `ReplayTests.test_offline_replay_with_the_pack_git_source_absent_is_identical` | PASS — with the Git source deleted the composition digest, effective set and tracked digest are identical; control: absent vendored bytes are refused |
| "two install orders on one host" | `InstallOrderTests.test_two_install_orders_on_one_host_produce_the_same_effective_workspace` | PASS — Desloppify→GPU and GPU→Desloppify give one composition digest and one effective set |
| "interruption" | `InterruptionTests.test_an_interrupted_update_is_unchanged_then_resumes_to_the_target`, `…after_a_partial_landing_still_resumes` | PASS — a failed first write leaves the tree unchanged and a re-run commits the target; a partial landing resumes; a further re-run is a `no-op` |
| "both removals and rollback" | `RemovalRollbackTests.test_both_removals_restore_the_recorded_pre_adoption_tree_hash` (both orders), `test_a_full_rollback_restores_the_recorded_previous_pin` | PASS — both removal orders restore the recorded pre-adoption tree (blob-for-blob) and leave nothing behind; rollback restores the recorded previous bytes and pin |

## Focused proof — commands and results

| Run | Command | Result |
| --- | --- | --- |
| New module | `python3 -m unittest tests.test_pk27b_five_root_rehearsal` | exit `0` — `Ran 20 tests … OK` (7.666s) |
| Recheck batch | `python3 -m unittest tests.test_pk27a_consumer_fixtures tests.test_inventory tests.test_packs tests.test_pk22_removal tests.test_pk23_admission tests.test_pk24_review_inputs tests.test_bump_workspace_pin` | exit `0` — `Ran 252 tests … OK` (29.136s) |
| Related engine/packs | `python3 -m unittest tests.test_pack_transaction tests.test_desloppify_pack tests.test_gpu_qualification_pack tests.test_versioned_templates` | exit `0` — `Ran 144 tests … OK` (26.429s) |

## Failure controls (the tests can go red)

The controls are committed as `tests/pk27b_red_check.py` (not `test*.py`, so
`unittest discover` never collects it). Each mutation breaks one behaviour the
suite claims to defend and runs the one test that must notice, in a fresh
interpreter: `python3 -m tests.pk27b_red_check --all` exits `0` only when every
control went red (observed: `exit 0`, ~6.6s).

| Mutation (behaviour broken) | Test that went red |
| --- | --- |
| `effective_items` gains an undeclared `roles:shadow-role` | `AdditionTests.test_desloppify_alone_selects_and_runs_offline_without_a_new_duty` |
| `plan_remove` stops reporting blockers | `RemovalRollbackTests.test_a_removal_of_a_pack_another_pack_requires_is_blocked` |
| `reviewed_packs` echoes every selected pack | `RollingUpdateTests.test_pk24_live_review_inputs_reopen_after_a_rolling_update` |
| `plan_update` drops its silent additions (a held update would apply) | `RollingUpdateTests.test_a_safe_move_applies_and_a_duty_activating_move_is_held` |
| `_release_steps` releases nothing (a removal leaves the pack bytes) | `RemovalRollbackTests.test_both_removals_restore_the_recorded_pre_adoption_tree_hash` |

## Disclosed gaps

1. **Fixtures, not live migrations.** The five roots materialise the committed
   PK-27a fixtures in temp directories with local Git repos; they are not five
   live migrations, which the plan explicitly places outside this release
   ([Additional Stage B evidence](plan.md#additional-stage-b-evidence): "Five
   live migrations … are outside this release").
2. **"Base pack" means the workspace's own base contribution pack.** The bump
   proof moves `interop-demo` (a Git pack the workspace pins) as the base and
   Desloppify as the add-on. The template base pack `delivery` is a `wheel`
   pack pinned by Otto's own release — it has no Git origin and cannot be
   bumped offline, so it is out of scope for this rehearsal.
3. **The solo Lean and manual-divergence roots each carry one admission
   refusal.** `solo-lean` authors its own pack but has not selected the
   `delivery` pack that pack declares, so its composition reports
   `unmet-requires: delivery`; `manual-divergence` keeps only that same pack and
   refuses identically. Both are visible PK-23 facts, asserted by name, not
   fixed here.
4. **PK-25 is exercised through its pure callable.** The rolling comparison is
   driven by `scripts/bump_workspace_pin.compare_effects` and
   `replacement_findings` over local repos, not the whole `prepare()` GitHub
   flow; that end-to-end rolling-PR proof is PK-25's own merged row
   (`tests/test_bump_workspace_pin.py`).
5. **PK-24 is exercised through the trusted-tree reader.** The proof uses
   `otto.pack_cli.reviewed_packs` / `_live_review_inputs` (what `freeze` and
   `publish` consume); the release gate itself is PK-24's own merged row
   (`tests/test_pk24_review_inputs.py`).
6. **Removal releases the pack's own override.** Removing `interop-demo` from
   the manual-divergence root releases its version-stamped
   `.otto/overrides/interop-demo.toml` (pack-owned, PK-22's rule) while the
   workspace-authored `agent/team/reconcile.md` and
   `bindings/interop-demo/drivers.json` survive.
7. **Runtime state is out of the hash.** The tracked-tree comparisons exclude
   the untracked `.otto/commit.db` transaction ledger, which any run writes.

## What this does not close

The independent `R` review, the released pin switch (SW-8), Astrid's authorised
two-pack adoption (PK-16) and Otto Dev's separate adoption (PK-28) are
untouched. No owner decision blocks this row.
