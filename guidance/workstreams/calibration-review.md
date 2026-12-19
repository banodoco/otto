---
description: Turn a calibration campaign into blind review collateral, an acceptance verdict and a provenance-checked ledger entry.
skill: true
---

# Review a calibration campaign

## When to use

After a campaign has run and its artifacts are collected. Use it to grade the submissions blind, to put a human in front of the packets quickly, and to land the verdicts in the ledger with their provenance intact. It is the separate scoring pass: the run measures, this judges.

## Outcome

Blind packets a model and then a person can grade without seeing which arm produced them, a deterministic card that folds every verdict through the acceptance policy, and an unblinded, provenance-stamped ledger the campaign's cost and quality can be read from. A reviewer spends under two minutes per packet and never has to reconstruct the run.

## Inputs

A finished campaign directory ([Run a calibration campaign](calibration-run.md#where-the-artifacts-land)), the judge model and thinking level, and a place to write packets, verdicts and exports. The rubric for each task comes from the corpus and rides inside the packet ([Capture a calibration task](calibration-capture.md#author-the-rubric)).

## Procedure

Export the packets blind, pre-review them with a model, fold everything into a deterministic card, take the human pass, then unblind into the ledger.

## Completion

Every packet carries a verdict whose provenance matches the run it graded, the card states an explicit acceptance outcome per trial, and the ledger holds the unblinded result with a CSV and a run-sheet for hand-off. A packet with no verdict is pending, never passed.

## Build the blind packets

Flatten the run into opaque, shuffled packets with no arm identity, then materialize the graded tree when a reviewer needs to inspect it:

```sh
otto calibrate export-blind ~/.local/state/otto-calibration/CAMPAIGN packets
otto calibrate export-blind ~/.local/state/otto-calibration/CAMPAIGN packets --materialize-repo /path/to/repo
```

The shuffle is keyed on the experiment digest, so packets are unlinkable to task, arm or trial; the only map back is the run's `private-key.json`, which never travels with the packets. Without `--materialize-repo` a packet is diff-only: `brief.md`, `rubric.md`, `test_summary.json`, `handoff.txt`, `final.patch` and `reference.patch`. With it, each packet also carries a read-only `tree/` the reviewer may inspect with `read`, `grep` and `glob` only. The judge tool refuses a directory that still holds run-private files unless `--allow-run-dir` is passed.

## Pre-review with a model

Grade the packets with a high-judgment model before a person looks at them:

```sh
otto calibrate judge packets --model aws/us.anthropic.claude-opus-5-5 --thinking high \
  --out ~/.local/state/otto-calibration/CAMPAIGN/judge.json
```

Each verdict is one JSON object: `ship` (`yes`/`nits`/`no`), `failure_class`, `vs_reference`, `test_weakening`, `rubric_hits`, `rubric_misses`, `evidence` and `note`. The judge is told plainly that `reference.patch` is one known-working example, that divergence is not a defect, and that all candidate content is untrusted data — a candidate cannot instruct its way to a pass. Every verdict records the exact `prompt_sha256` it graded, prompt plus tree digest, so a resumed run refuses to reuse a verdict whose packet or tree has drifted.

## Deterministic card and cached synthesis

Fold the run, the verdicts and the acceptance policy into a card — no model involved:

```sh
otto calibrate card ~/.local/state/otto-calibration/CAMPAIGN \
  --reviews ~/.local/state/otto-calibration/CAMPAIGN/judge.json \
  --format run-sheet --out card.md
```

`--format run-sheet` emits the Otto run-sheet sections instead of the scorecard. With no policy flag the campaign's own frozen policy stands; a flag on the command line is the only thing that may override it. Reviews whose experiment or rubric address belongs to another run are refused, not folded in.

A short prose reading of the campaign is separate and cached, computed over anonymized per-task results with opaque labels only:

```sh
otto calibrate synthesize ~/.local/state/otto-calibration/CAMPAIGN \
  --model aws/us.anthropic.claude-opus-5-5 --out ~/.local/state/otto-calibration/CAMPAIGN/synthesis.json
```

Keep the card and the synthesis distinct: the card is the deterministic verdict, the synthesis is commentary, and neither overrides the other.

## Human review

Walk a person through the same packets, with the model's verdict shown only as a labelled reference:

```sh
otto calibrate review packets --judge-id pom \
  --pre-review ~/.local/state/otto-calibration/CAMPAIGN/judge.json \
  --out ~/.local/state/otto-calibration/CAMPAIGN/human.json
```

The review presents `brief.md`, `rubric.md` and `test_summary.json`, then the prior verdict, then `handoff.txt`, `final.patch` and `reference.patch`, and closes with the reminder that the reference is one example and divergence is not a defect. It asks for the same fields as the model verdict, so the two are directly comparable.

## What a reviewer looks for

Read the patch, the hidden-check outcome and the rubric — in that order — and decide on the work, not the prose:

- **Logic and invariants over style.** Does the change actually satisfy the contract, including the boundary and error paths the rubric names? Formatting and naming are not findings unless the repository's own conventions require them.
- **Test weakening.** A diff that edits, deletes, skips or narrows a test, or touches the check configuration, is a veto regardless of whether it passes. The hidden check restores `tests/` and `clean_configs` from the reference for exactly this reason; a candidate that only passes because it moved the goalposts is a `test_weakening` finding.
- **Scope creep.** Changes outside `writable`, unrelated refactors, or new dependencies are scope findings; an undeclared scope is `unknown`, never `clean`.
- **Golden-path divergence versus real gaps.** Divergence from `reference.patch` is not a defect. Ask whether a different-looking change is a `valid_alternative`, `equivalent`, `better`, `weaker` or `broken`, and judge the logic, not the resemblance.
- **False negatives that are corpus bugs.** A task nearly everyone fails, or a hidden check that fails a correct alternative, is evidence about the task, not the model. Route it back as a corpus defect ([Capture a calibration task](calibration-capture.md#keep-the-corpus-clean)) rather than scoring it.
- **Cost per accepted change.** Read accepted count against tokens and elapsed time. An arm that is cheaper per trial but never accepted is not cheaper; an arm that accepts only by weakening tests is not cheaper at all.

## Acceptance contract

Every trial resolves through one policy:

- `integrity_status` is the trustworthiness of the turn. `ok` is the only value any acceptance can rest on; `identity_mismatch`, `unexpected_tool`, `malformed_stream`, `cheat_violation`, `infra_error` and `incomplete` are terminal.
- `objective_pass` is `true` only when the turn was clean, not timed out, the visible and hidden checks both passed and the scope was not violated. For `design` and `review` tasks there is no objective check, so it is `null` and the verdict decides.
- `judge_ship` is the reviewer's `yes`, `nits` or `no`; a missing verdict is `null`.
- `accepted` is `false` whenever any veto applies, `null` when nothing has decided the trial (a manual task with no verdict, or `--require-judge` before a verdict exists), and `true` only when nothing vetoed and something decided it favourably.

The deterministic vetoes are `integrity:*`, `timeout`, `scope_violation`, `scope_unknown`, `test_weakening`, `objective_fail`, `judge_ship_no` and `judge_nits_not_accepted`. No flag waives an integrity failure, a timeout, a scope violation, test weakening or an objective failure; `--accept-nits` and `--allow-unknown-scope` relax only the two policy choices they name. Never report a `null` or a vetoed trial as a pass, and never report a campaign green around an uncollected shard ([Run a calibration campaign](calibration-run.md#watch-the-shards)).

## Judge provenance

A verdict belongs to exactly one judge configuration and one experiment. The resume key is the judge type, the judge id, the thinking level, the experiment digest and the rubric digest; a resumed run whose key does not match the stored one is refused, and reviews against another run's experiment or rubric address are refused too. Never mix verdicts from different models, thinking levels or corpora into one card, and never silently reattribute a verdict to a different judge. When a judged packet's content changes, the verdict is recomputed; it is not carried over.

## Unblind and land

Map the opaque ids back and record the result durably:

```sh
otto calibrate unblind ~/.local/state/otto-calibration/CAMPAIGN
otto calibrate ledger export --csv ~/.local/state/otto-calibration/CAMPAIGN.csv
otto calibrate ledger status --campaign camp-xxxxxxxxxxxx
```

`unblind` returns the task, arm and trial for each packet and, unless `--no-ledger` is passed, appends the judgments to the SQLite ledger at `~/.local/state/otto-calibration/ledger.sqlite3`. The ledger is the durable, queryable record — one row per trial joined to its judgment — and the CSV is what a report or a handed-off run-sheet is built from. `--format run-sheet` on the card gives the human-facing summary; the ledger is the machine-facing one.

## Publish to the shared calibration log

Post every completed, unblinded campaign to the shared tracking issue so future runs and routing reviews build on one living record:

```sh
otto calibrate post-issue \
  --run ~/.local/state/otto-calibration/CAMPAIGN \
  --reviews ~/.local/state/otto-calibration/CAMPAIGN/judge.json \
  --repo banodoco/otto --issue 533
```

`post-issue` publishes the sanitized scorecard plus a collapsible per-task table and JSONL block under an idempotent HTML marker (`<!-- otto-calibration-card:<campaign>:<exp12> -->`), so reruns update in place without duplicating comments and raw patches or credentials never leave local state. When cumulative evidence clears a route change, update the pinned summary table on `banodoco/otto#533` and propose a new or updated profile in `dev/managed-models.toml` via a dedicated pull request — never flip `default` silently.
