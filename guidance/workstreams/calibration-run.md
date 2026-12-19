---
description: Run a calibration campaign locally or on EC2 in dispatch or replay mode and read its artifacts without mistaking an infrastructure failure for a model failure.
skill: true
---

# Run a calibration campaign

## When to use

When a corpus and its arms are ready to measure, whether on this machine or on the fleet. Use it to prove the harness before spending a live call, to run the trials in the two modes that answer different questions, and to collect and read the artifacts afterwards.

## Outcome

A campaign directory holding one graded result per `(task, arm, trial)` unit, or an explicit statement that a shard was infra, not the model. A campaign is trusted only when every scheduled trial ran with a clean integrity status and none errored; a rejected submission is a result, an `infra_error` or an `incomplete` shard is not.

## Inputs

A corpus (`corpus.toml` or its directory), the repository the corpus refers to, the arm names under test, credentials for any live arm, the mode, and a run directory per campaign. The Otto pin that fixes the check environment, and a per-trial budget in seconds.

## Procedure

Prove the arms, prove the controls, plan the shards, run the units, and collect the artifacts. Never start a live campaign before the controls have passed on every coding task ([Capture a calibration task](calibration-capture.md#prove-red-to-green)).

## Completion

Every scheduled unit has a result with a clean integrity status, the campaign directory holds the manifest, results, blind packets and per-unit evidence, and any shard that did not finish is named as infra rather than scored as a model failure for grading ([Review a calibration campaign](calibration-review.md)).

## Probe the arms

One credential-free turn per arm, before anything is spent:

```sh
otto calibrate probe --arms deepseek kimi haiku --mode dispatch --out probes
```

The probe renders each arm's provider and model, runs a single turn, and reports whether the arm answered and whether its identity matched the selector. It writes `probe.json` and exits non-zero if any arm is unreachable. An arm that fails here fails every trial, so fix or drop it first. `probe` never costs a real call; it is the cheap reachability check, not a score.

## Prove the controls

Before a live campaign, prove each task's check discriminates:

```sh
otto calibrate calibrate --corpus corpus/ --repo /path/to/repo --out controls
```

This runs the red-then-green control on every selected task and writes one `controls.json` per task plus a corpus-level summary. `otto calibrate run --live` runs the same gate itself and marks a task whose control fails as `infra_error` rather than spending a model call on it. `--tasks` narrows the gate to named ids; `--pin` pins a Linux Docker test image digest, while `--pin-repo` supplies a local dependency checkout (such as Otto) unpacked onto `PYTHONPATH` for cases that pin a dependency commit.

## Run the trials

Local campaign over a corpus:

```sh
otto calibrate run --corpus corpus/ --repo /path/to/repo \
  --arms deepseek kimi --mode dispatch --repeat 1 --jobs 2 --live \
  --out ~/.local/state/otto-calibration/CAMPAIGN
```

`run` writes `manifest.json`, `results.json`, `private-key.json` and `blind/packets.json` into the run directory, and one folder per unit under `<task>/<arm>/trial-<n>/`. `--jobs` caps concurrency at four; `--repeat` sets trials per `(task, arm)`; `--seed` fixes the arm rotation; `--fail-fast` stops at the first rejected unit; `--budget` is the per-trial seconds; `--subagent-arm <arm>` enables `task`/`hub` delegation in `--mode dispatch` and prices every child session JSONL into `subagent_cost_usd` alongside `actor_cost_usd`. Unless `--no-ledger` is passed, the run is recorded in the calibration ledger at `~/.local/state/otto-calibration/ledger.sqlite3`.

The acceptance flags change what counts as passed, never what counts as trustworthy: `--accept-nits` admits a judge's `nits` verdict, `--allow-unknown-scope` admits a diff whose scope could not be declared, and `--require-judge` leaves a submission pending until a verdict exists. No flag waives an integrity failure, a timeout, a scope violation, test weakening or an objective failure.

## Two modes

The mode decides what the actor is allowed to do, and therefore what the campaign measures:

- **`--mode dispatch`** is the realistic arm: the file tools plus `bash`, repository rules on, one persistent turn, and an `AllowlistProxy` so the actor reaches the provider host and nothing else. A refused request is a `cheat_violation`, never a silent retry. Use it to measure the model as an agent.
- **`--mode replay`** is the stripped check loop: the file tools only, `--no-rules --no-skills --no-session`, up to eight turns sharing one budget and stopping after three identical failures. It runs the project's own check between turns and carries the bounded failure output forward. Use it to isolate the reasoning from the scaffolding.

Run a corpus in both modes when the question is whether capability or the harness is failing; report them separately, never as one number.

## Plan and launch the shards

Plan the fleet offline first — the default never imports AWS or reads a credential:

```sh
otto calibrate ec2 --tasks T1 T2 T3 --arms deepseek kimi --repeat 1 \
  --budget-minutes 45 --max-job-minutes 110 --campaign-id CAL-1
```

The planner packs every `(task, arm, trial)` unit into shards whose worst case is one unit's live budget plus a ten-minute check overhead, times the units, plus a twenty-minute reserve, all inside `--max-job-minutes` and therefore the fleet's ten-to-120-minute window. It refuses a plan that would overrun rather than silently truncating a job. `plan.json` and one checkpoint per shard land under the state directory, defaulting to `.otto-calibration/ec2/<campaign>/`.

Launch only when the plan and its cost are accepted:

```sh
otto calibrate ec2 --tasks T1 T2 T3 --arms deepseek kimi --campaign-id CAL-1 --live --collect
```

Each shard's bootstrap tells the worker to run exactly its own units:

```sh
otto calibrate run --corpus <ref> --repo <ref> --out $OMP_OUT/<shard> \
  --mode dispatch --budget 2700 --units T1:deepseek:0 T2:kimi:0 --live
```

`--units` ships the precise `task:arm:trial` list, so the worker runs those units and never a `tasks x arms x repeat` expansion it would have to reproduce by hand. Never edit a shard's unit list after it is planned: the plan digest binds the dispatch record to the plan it claims.

## Watch the shards

A host boot window is at most 120 minutes, while each individual SSM command on `omp-fleet` times out at 30 minutes: size foreground shards to finish inside ~20 minutes or run longer shards via a detached `setsid` script that calls `omp-upload` incrementally after each wave. Check in about every 20–30 minutes; re-invoking the same `ec2` command is idempotent through its checkpoint and never re-launches a shard already submitted. Collect with `--collect`, which reads a shard's artifacts only after the fleet confirms success.

Read the state honestly:

- A shard the fleet cannot confirm is `incomplete`; a shard that returned no usable result is an `infra_error`. Neither is a model failure, and neither is retried as one. Re-dispatch the same plan once the fleet is healthy.
- A trial whose integrity status is not `ok` — `identity_mismatch`, `unexpected_tool`, `malformed_stream`, `cheat_violation`, `infra_error` or `incomplete` — is terminal and never retried, because a retry would launder the violation into an apparently clean sample.
- A campaign is trusted only when every scheduled unit ran clean and none errored. A rejected submission is a result; an uncollected shard is not, and the campaign is never reported green around one.

## Where the artifacts land

Keep each campaign under `~/.local/state/otto-calibration/<campaign>/`. It holds `manifest.json` (the frozen experiment, policy and credentials status), `results.json` (one row per unit), `private-key.json` (the only map from a blind id back to task, arm and trial), and `blind/` (opaque packets for grading). Each unit folder holds `attempt.json`, `submission.json`, `first.patch`, `final.patch`, `reference.patch`, `handoff.txt` and the sanitized `test_summary.json`. These are the inputs to the review pass ([Review a calibration campaign](calibration-review.md#build-the-blind-packets)); the ledger holds the durable, queryable summary.
