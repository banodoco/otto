# Project checks on pull requests

A one-project edit can still break another project's links or delivery graph.
Otto keeps the workspace checks and uses the [repository policy](../.github/project-ci.toml)
to narrow the unittest jobs in [Tests](../.github/workflows/test.yml).

| Diff against the first parent | Scope | Tests |
| --- | --- | --- |
| Only existing `tasks.md` files | `tasks` | Task groups and the edited tables |
| Includes existing `plan.md` or `inputs.md` files | `project` | Task groups plus project groups |
| Any other path, addition, deletion, rename, mode change, incomplete pack, missing policy or ambiguous input | `full` | All shards, census and installed starter |

The focused routes require a pull request into main. Both required Python
versions run. Source and pinned workspace checks and review limits remain
independent. Pushes to main always request full validation. Set the repository
variable `OTTO_PROJECT_CI=full` and rerun all jobs to disable narrowing.
The default and `enabled` allow it. Other values select full validation.

## Try it locally

Run at the Git root with an installed Otto or substitute `python3 -m otto.cli`
in an Otto checkout. Commit the candidate before testing.

```sh
otto ci plan HEAD^1 HEAD
otto ci run --receipt /tmp/project-ci.json
```

For a feature branch, pass its merge base to `plan` and `run --base`. A full
plan refuses the focused runner. The runner validates the checkout against
the plan, exposes the exact sorted folder names in `OTTO_CI_PROJECTS`, and
requires every selected test to pass. The JSON receipt includes commit,
base, tree, scope, projects, selectors and passing test IDs.

## Adopt in another repository

1. Place a reviewed `.github/project-ci.toml` at the Git root. Use version 1,
   the workspace directory relative to that root (`.` is allowed), a
   repository-relative `test_dir`, and nonempty `tasks` and `project` lists.
   Each entry names a unittest module, class or method, including modules
   inside packages such as `unit.test_records`. Each optional
   `[[by_project]]` rule lists `projects` (exact folder names) and `tests`.
   A rule runs once if any of its projects changed. Overlapping rules
   take the union of their tests. The full census rejects
   stale project folders, missing test directories, stale test names and
   overlapping module or class selectors.
   Include tests that read the live workspace indirectly, including copies
   made by fixtures. Keep cross-project and publication checks independent.
2. Run [the standalone planner](../otto/project_ci.py) with Python 3.11+
   from a trusted source. Otto extracts the file from the merge's first
   parent. A consumer can fetch the exact Otto commit declared in that
   parent's `otto.toml` and extract the same file with `git show`. Run
   `python3 -I "$RUNNER_TEMP/project_ci.py" plan --github` in the checked-out
   merge with `PR_HEAD_SHA` set from the event. The planner verifies both
   parents and emits `tree`, `scope` and `projects`. An old base without
   the planner must run the full suite. Never let a candidate choose its
   own planner. Changes to workflows still require code review.
3. Pass those three outputs to `otto ci run --tree "$TREE" --scope "$SCOPE"
   --projects "$PROJECTS" --receipt "$RUNNER_TEMP/project-ci.json"` on the
   same merge with both parents fetched. Preserve a required aggregate that
   refuses unexpected skips, cancellations and failures. Upload the receipt
   as `project-ci-<tree>-<lane>` for comparison on main.
4. Keep a full control. On failure, write parent test IDs with
   `otto.project_ci.record_failures(result, path)` and run
   `otto ci audit failures.json --github <lane>` with read access to Actions.
   Use `--receipt path` for offline comparison. A squash can change the
   commit SHA while preserving the parent and tree. The audit requires
   matching inputs and compares actual test IDs. It requests up to ten
   exact-name matches from GitHub and downloads from one matching run,
   avoiding a scan of unrelated artifacts. Missing, expired or invalid
   receipts fail the comparison. The full shard stays red in every case.

On an omission, set `OTTO_PROJECT_CI=full` before the next merge. Reproduce
the failure, extend the policy or narrow eligibility, and compare the same
candidate again before restoring focused runs. A superseded or cancelled
main run provides no coverage. The separate `otto impact` report remains
advisory.
