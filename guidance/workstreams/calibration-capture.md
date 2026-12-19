---
description: Add a recreatable calibration task with exact provenance, a self-contained brief, a proven red-to-green control and a reviewer rubric.
skill: true
---

# Capture a calibration task

## When to use

When a calibration corpus must grow or repair: adding a task a model is measured on, or replacing one whose brief, scope or check has drifted. A task is a frozen input plus an exact human reference, so any later run recreates it from two commits alone. Use it to add tasks in batches — a release of real fixes is the richest source — and never to author one task in isolation.

## Outcome

A committed `<id>.json` that rebuilds the task from repository provenance, whose visible check is proven to fail on the pristine base and pass on the reference before anything is written, carrying a brief that states the contract without revealing the fix and a rubric a reviewer can hold a candidate against.

## Inputs

The repository, the `reference` commit that holds a real human fix and the base it starts from, the public contract that fix satisfies, the task's writable scope and the checks that grade it. The runner and hooks that run the project's own tests inside the evaluator sandbox.

## Procedure

Add tasks in batches, spread across repositories, languages, plans and files. Clustering every task in one plan, one module or one language measures the harness, not the model.

1. **Choose a discriminating task.** Pick a task a weak model plausibly gets wrong and a strong one gets right: a real defect or a missing behaviour, not a reformatting. Prefer current fixes from new releases over anything already in the corpus.
2. **Capture the provenance** below. Record the repository URL and both commits as exact 40-hex ids.
3. **Write the self-contained brief** below. It must read without the repository, name the public contract and its boundaries, and never disclose the fix.
4. **Declare the scope and checks** below. `writable` bounds the diff; `visible` runs the task's own check; `hidden` restores the held-out tests so the actor cannot weaken what grades it.
5. **Prove red to green** below. `otto calibrate capture` runs the control and refuses to write a task whose visible check did not discriminate.
6. **Author the rubric** below. Name the two to four real invariants and the superficial tells, for the reviewer, never for the actor.
7. **Keep the corpus clean** below. Rotate task sources and watch for a candidate patch that simply reproduces the reference.

## Completion

The `<id>.json` is committed with exact provenance, its red-to-green control is recorded and passing, and its rubric separates a real fix from a plausible imitation. A task that has not gone red then green is not a task: it is repaired or dropped, never committed.

## Capture the provenance

`otto calibrate capture` resolves and records what a later run needs, then writes `<out-dir>/<id>.json`:

```sh
otto calibrate capture \
  --repo /path/to/repo --id PROJ-1234 --route project \
  --base 1111111111111111111111111111111111111111 \
  --reference 2222222222222222222222222222222222222222 \
  --brief-file cases/PROJ-1234.md \
  --writable src/component --context src/contract.py \
  --overlay tests/fixtures/component.json \
  --clean-config pyproject.toml \
  --visible "pytest -q tests/test_component.py" \
  --hidden "pytest -q" \
  --rubric-summary "Add the documented behaviour without changing the public surface." \
  --hard-stuff "Rejects an empty key." --watch-outs "Passes only the new happy path." \
  --out-dir cases
```

Both commits resolve through `git rev-parse <rev>^{commit}` to 40-hex ids, and the repository URL through `git remote get-url origin`. The record is `id`, `route`, `kind`, `repo_url`, `base_sha`, `reference_sha`, the base and reference commit dates, the reference diff stat, `brief` with its `brief_sha256`, `writable`, `context`, `overlay`, `visible`, `hidden`, `clean_configs`, `rubric` and `captured_at`.

Omit `--base` only to let the capture read it from `<reference>^1` and derive `writable` from `git diff --name-only base..reference`; correct the derived scope by hand when the real fix is narrower than the commit. An id becomes a directory name and a ledger column, so it carries letters, digits, dot, dash or underscore and nothing else, and every relative path is confined to the repository root.

## Write the brief

The brief is the only thing the actor sees of the task. It must stand alone:

- **State the public contract**: the observable behaviour, the exact message strings, the boundary conditions and the error cases the change must handle. Name the interface the fix must satisfy, not the file it lives in.
- **Name the boundaries**: which paths are in scope, what must stay unchanged, and which existing tests must keep passing.
- **Never leak the solution**: no diff, no reference file, no stack trace pointing at the fix, no "add an early return on the empty key". Describe the symptom and the contract; let the actor find the cause.

A brief that names the fix measures copying, not reasoning; a brief too vague to reveal the contract fails every model equally. See [Iterate on one scoped change](iterate.md) for how the same care applies to an ordinary bounded task.

## Declare the scope and checks

The corpus grades a candidate in three parts, and the evaluator never lets the actor touch the machinery that grades it:

- **`writable`** is the only scope the candidate's diff may touch; an undeclared scope is graded `unknown`, never `clean`.
- **`visible`** is the check the actor is told to run; it is also the control's own check, so it must be red on the base and green on the reference.
- **`hidden`** rebuilds the candidate from the base plus its own patch, then restores `tests/` and every `clean_configs` path from the reference and drops the `overlay` files on top, so the tests it runs are the reference's, not the actor's.
- **`context`** names files the actor may read but not write.

A check is a runner name, an argv array, or a table of `runner`, `selectors`, `command` and `env_name`. Declare `[runners.<name>]` with its `cmd`, `cwd` and `env` in the corpus so the project's own harness runs unchanged. Grading the same project two ways to flatter a model is a harness defect, not a task.

## Prove red to green

Run the capture and let it refuse a bad task:

```sh
otto calibrate capture --repo /path/to/repo --id PROJ-1234 --route project \
  --base 1111111111111111111111111111111111111111 \
  --reference 2222222222222222222222222222222222222222 \
  --brief-file cases/PROJ-1234.md \
  --visible "pytest -q tests/test_component.py" --out-dir cases
```

The command unpacks the base, runs the visible check, and fails unless it is red on the base with at least one genuinely failing case and green on the reference with every case passing. On a failure it raises and writes nothing, so an uncalibrated task never enters the corpus. `--no-verify` exists only to inspect a case under construction; a committed task has passed the control. The same proof is re-run for every coding task before a live campaign spends a model call ([Run a calibration campaign](calibration-run.md#prove-the-controls)).

## Author the rubric

The rubric is reviewer-side and never reaches the actor. Write it to be specific enough that a fresh reviewer reaches the same verdict:

- **`summary`** — one line naming the change and the contract it satisfies.
- **`hard_stuff`** — the two to four real invariants or traps where a weak model fails: the concurrency guarantee, the off-by-one boundary, the error path that must propagate, the invariant that must survive a round trip. Each is a claim a reviewer can check against the patch.
- **`watch_outs`** — the superficial tells and the test-gaming moves: a happy-path-only pass, a widened or deleted assertion, a change that satisfies the visible check while breaking the hidden one, a regression in behaviour the brief said must not move.

A rubric of platitudes ("clean code", "good tests") is noise; a rubric that lists the exact traps is what makes a cheap review decisive.

## Keep the corpus clean

A corpus decays when tasks become known. Rotate: retire tasks a model has started to solve by memorisation and draw fresh ones from new releases. Treat a candidate patch that is suspiciously identical to `reference.patch` as a signal, not a pass — a task whose fix can be recalled rather than derived contaminates the measurement. The reviewer checks the same divergence ([Review a calibration campaign](calibration-review.md#what-a-reviewer-looks-for)); a corpus whose tasks all collapse to their references is evidence of contamination and belongs on the owner's desk, not in a scorecard.
