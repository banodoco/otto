# CA-3 — Local attribution propagation at the real launch sites

[Plan](../plan.md) · [Tasks](../tasks.md) · [Inputs](../inputs.md#owner-decisions)

Route `N`. Depends on `CA-2`. Feeds `CA-7`.

## Deliverables

- `otto/accounting/attribution.py` — the `OTTO_*` env propagation, the per-attempt `attribution.json` sidecar and the `cwd` fallback map.
- `otto/accounting/omp_hook.ts` — an optional extension hook for the OMP path.
- Wiring at the three real local launchers: `otto/hosts/omp_controller.py`, `dispatch-1213/run-otto-lanes.py:699-702`, and `personal-relay/relay/lanes.py:978`.
- `tests/accounting/test_attribution.py`.

## What is stamped

- Per attempt, a sidecar `attribution.json` records the run, task, actor, host binding, project and workspace for that attempt, so attribution survives a launcher that runs with `--no-extensions`.
- The sidecar is the `--no-extensions` path; the `OTTO_*` environment variables are the in-process path. A session prefers the sidecar when the env is absent.
- Changing a task mid-attempt (a resumed task) re-stamps a new attempt sidecar rather than mutating the old one.

## `cwd` fallback (D6)

- An interactive OMP session outside a lane maps by a prefix table over repo roots, for example `~/core-orchestrator/astrid-dev` maps to `astrid-dev`, `~/Documents/Otto-Development/...` maps to `otto`, and `/tmp` maps to `unattributed/scratch`, with `task = "ad-hoc"`.
- An unmapped directory is attributed to `unattributed`, never guessed into a real project.

## Propagation

- The `OTTO_*` env is exported to child processes so a subagent inherits its parent's project, workspace and lane.
- The optional `omp_hook.ts` mirrors the sidecar for interactive runs where a shell wrapper is not present; it must be inert when Otto is not the launcher.

## Negative tests

- The `--no-extensions` sidecar is written and read at all 3 local launchers.
- A resumed task change produces a fresh attempt sidecar and leaves the prior attempt's attribution intact.
- The `OTTO_*` env propagates to a subagent and is not clobbered by a nested launch.
- An interactive `cwd` run maps through the prefix table to the right project with `task = "ad-hoc"`; an unmapped root lands in `unattributed`.
- A missing sidecar and a missing env both yield an explicit unknown, never a silent default.

## Proof

Tests prove the `--no-extensions` sidecar works at all 3 local launchers, survives a resumed task change, propagates env to subagents, and maps interactive `cwd` runs cleanly.
