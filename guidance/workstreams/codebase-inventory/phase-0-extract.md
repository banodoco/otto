---
description: Materialise the pinned snapshots and extract the exact per-file structural baseline, symbol spans, churn, pin availability and consumer scans deterministically.
skill: false
---

# Phase 0: snapshot and exact extraction

Phase 0 turns read-only snapshots into three deterministic artifacts: `baseline.json`, the structural and AST extract written by [extract_baseline.py](tools/extract_baseline.py); and `phase0.json` with its compact `registry_input.json` digest, written by [run_phase0.py](tools/run_phase0.py), which also emits its own `phase0_selfcheck.json` proof. It reads source and never writes to a snapshot. Both scripts ship with this blueprint; run them in order.

Before any extraction, [Pre-Phase 0](phase-0a-freshness-and-schema.md) reconciles each snapshot against the live upstream main and freezes the schemas under an independent taste read. Phase 0 assumes those pins are already resolved and never re-reads a remote; it reads the resolved snapshots and nothing else.

## Snapshot the sources

Materialise each repository at an exact revision with `git archive <ref> | tar -x`, so the tree carries no `.git` directory and no working-tree state. Keep one snapshot per source: the Otto framework at its source-of-truth ref, and the six consumers at the commits the pin map names. Record the resolved commit SHA, the commit date and the declared Otto pin for each, and carry that map forward as `pin_header`.

## Extract exact symbol spans

Parse every framework `.py` file with `ast` and record each top-level class and function, including async and decorated forms, as one symbol span: `path::name`, `start`, `end`, `loc`, privacy, the dataclass flag, the first docstring line and the internal modules it calls. Spans are inclusive line ranges taken from the parser and are never inferred from text.

## Hold the preamble invariant

For every framework Python file the identity `preamble_loc + sum(symbol.loc) == file.loc` must hold exactly, where `preamble_loc` is the file length minus the lines the top-level symbol spans cover. The self-check in [run_phase0.py](tools/run_phase0.py) fails closed on any file that breaks it, so a missed span is caught here rather than in a later phase.

## Batch the git churn

Read the framework history in one pass, then answer per-file questions from that cache: first and last commit, 30-day and 90-day churn and commit count. Resolve each release tag to a tree with a single listing and derive `introduced_in` from tag membership before falling back to history, so no per-file subprocess is spawned.

## Pin the availability matrix

For every code unit and every consumer pin, test membership of each file in that pin's tree and record an `n/m` file coverage plus an `available_at_pin` boolean. The matrix states what each consumer could import at its pinned commit, not what the tip now contains.

## Scan the six consumers

For each of `astrid_dev`, `mkt_main`, `mkt_adopt`, `otto_dev`, `personal_relay` and `second_rm`, scan Python imports, CLI invocation keys, `otto.toml` keys and boundary signals such as shell use, network use, environment reads and private reaches. Attribute every hit back to the exact framework file and symbol the consumer reaches, so later phases can cite the site.

## Keep it deterministic

Sort every collection and read no clock, network or environment. Two runs on the same pins produce byte-identical artifacts. The seed lists that later phases consume, the concept candidates, the overlap candidates and the consumer parallels, are emitted here and then carried forward unchanged.
