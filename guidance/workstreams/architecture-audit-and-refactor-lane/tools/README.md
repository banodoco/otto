---
description: Document verify_lane.py, the programmatic self-check that proves a refactor lane's task dependency graph, review-stops manifest, links and stale counts before it is trusted.
skill: false
---

# Lane tools

The lane's rules are prose until a script re-checks them. [`verify_lane.py`](verify_lane.py) is that script: one deterministic, offline self-check for a whole refactor lane, run before the lane is trusted and before its manifest is merged. It takes one flag, `--lane-dir <refactor-lane>`, naming the lane folder that holds the release bundle, the dossiers and the philosophy, and it exits non-zero on any failure.

```sh
python3 verify_lane.py --lane-dir /path/to/refactor-lane
```

## What it proves

The verifier reads the lane's own artifacts — the release master, the lane brief, every project pack under `projects/`, the dossiers and the philosophy — and re-checks the invariants a reader would otherwise have to hold in their head:

| Check | Invariant |
| --- | --- |
| Dependency reachability | every task id another task depends on exists in the same pack, so the dependency graph is a real DAG and not a dangling reference |
| Stop gating | a counted stop strictly precedes the card it gates, so a load-bearing card cannot run before its review has passed |
| Counted stops present | every stop named in the manifest's `stops` appears as exactly one `tasks.md` row, as wide as its table; a historical table with a `Progress` column carries the exact counted form in that cell, and a five-column row carries no counter (the event-backed contract records the round on the plan's task event ref) |
| Manifest validity | the review-stops patch parses as TOML with exactly one `[projects]` table, so the guard never has to resolve an ambiguous manifest |
| Link resolution | every relative link in the lane's files resolves, so a dropped-in record is never a broken reference |
| No stale counts | the philosophy carries no hardcoded live count (comma-grouped integers, `N LOC`, `N modules`, `N files`), so a figure is always read from its source rather than typed once and drifting |

The link and stale-count checks mirror the ones [the convergence loop](../convergence-loop.md) relies on: a figure belongs to the inventory it is read from, and a lane that hardcodes one is a lane that will read wrong the moment the inventory is rebuilt.

## How it fits the loop

The verifier is the programmatic gate in the [convergence loop](../convergence-loop.md#the-programmatic-gate): the manifest is trusted only once `verify_lane.py` exits zero, alongside `otto check` for the record-level invariants in [the lane and pack handoff](../lane-pack-handoff.md). It complements, and does not replace, the `N` scout facts in [the narrow-facts contract](../narrow-facts-template.md) and the human `S`+`T` verdicts: it catches the mechanical mistakes so the readers can spend their attention on judgment.

## Completion

The lane passes its own verifier when `verify_lane.py --lane-dir <lane>` exits zero: every dependency resolves, every counted stop precedes its gate and appears as a well-formed `tasks.md` row (with its exact counter where the table has a `Progress` column), the manifest is one valid `[projects]` table with unique non-empty stops, every link resolves and no stale count remains in the philosophy. Only then is the manifest merged and the lane delivered.
