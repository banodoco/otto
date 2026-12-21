---
description: Produce the validated semantic inventory of the Otto framework, its symbols, concepts and cross-repository consumers from freshness-checked pins and frozen schemas.
skill: true
applies_to: manager, worker, orchestrator, leader
---

# Codebase and consumer semantic inventory

## When to use

When Otto's framework surface, symbol map or cross-repository consumer picture has to be reconstructed from source, and a single deterministic dataset must back every later claim about what exists where, which consumer reaches it, and how much of it was present at a given pin.

## Outcome

One frozen, schema-valid inventory of the pinned Otto framework covering every code unit, symbol and concept, its availability at each consumer pin, its consumer parallels and its global overlaps, reconciled line for line and rendered as an offline explorer with CSV exports that cite exact paths and lines.

## Inputs

Read-only snapshots of the Otto framework and the six consumer checkouts, each pinned by commit, together with the release tags, the framework git history and the assignment's pin map. Every pin is first reconciled against the live upstream main, because a snapshot taken from a stale ref silently attributes new code to an old commit. Each consumer is scanned for imports, CLI invocations, config keys and boundary signals. No snapshot is ever mutated and no fact is inferred without an exact path and line.

## Procedure

Run the phases in order against the pinned, freshness-checked revisions, keeping every intermediate artifact deterministic and byte-stable:

1. [Freshness discovery and schema sense-check](codebase-inventory/phase-0a-freshness-and-schema.md) reconciles every consumer pin against the live upstream main and freezes the three schemas under an independent Opus taste read.
2. [Snapshot and exact extraction](codebase-inventory/phase-0-extract.md) materialises the sources and produces the structural baseline with its enriched per-unit facts.
3. [Freeze the registry](codebase-inventory/phase-1-registry.md) turns that extract into the single capability and concept vocabulary plus the disjoint slice plan.
4. [Populate the slices](codebase-inventory/phase-2-slice-populate.md) runs one worker per slice in parallel, attributing every symbol and unit to a frozen capability ID.
5. [Reconcile and render](codebase-inventory/phase-3-reconcile-and-render.md) attributes LOC, resolves the global overlaps, gates integrity and writes the explorer and CSVs.
6. [Audit, extra signals and explorer verification](codebase-inventory/phase-3b-audit-and-extra-signals.md) reruns the structural audit, folds the shared I/O signals, extracts the deterministic extra signals and verifies the offline explorer's interaction.
7. [The Holistic Surfaces pass](codebase-inventory/phase-3b-audit-and-extra-signals.md) extends the same deterministic `N`/`D` discipline to four capped surfaces — missing ports (A), mechanical prose drift and coverage (B), narrowed effect sites (C) and repo hygiene (F) — under one independent verifier, one stratified `S` spot-check and the graduation rule.

The intermediate formats are fixed by [frozen-registry.schema.json](codebase-inventory/schemas/frozen-registry.schema.json), [slice.schema.json](codebase-inventory/schemas/slice.schema.json) and [inventory.schema.json](codebase-inventory/schemas/inventory.schema.json). The twelve portable scripts — eight that build the inventory and four that run the Holistic Surfaces pass — are invoked with `--config` / `--work-dir` / `--out-dir` (the surface tools add `--inventory` / `--core-sha` / `--run-dir`) and are listed in [the tools readme](codebase-inventory/tools/README.md).

The Holistic Surfaces pass shares one loop: a deterministic `N` extract per surface, a bounded DeepSeek `D` describe that cites `N` ids under a `look_for`/`skip` contract, an independent verifier authored in parallel (one good payload passes and six bad fixtures fail), a stratified ten-row `S` spot-check with the calibrated `0 / 1 / ≥2` escalation rule, and the graduation rule that retires a surface into a mechanical check once it has proved itself.

## Completion

The freshness report records every repository's resolved commit and its drift against upstream main, each schema carries a recorded `ACCEPT` from an independent taste reader, every code unit and symbol is attributed exactly once, the LOC totals reconcile against the framework snapshot, the integrity gate reports no violation, the structural audit passes every gate, the explorer opens offline with its interaction verified and every row citing a path and line, and the four Holistic Surfaces artifacts verify independently with every `D` cell citing an `N` signal and every row cap holding.
