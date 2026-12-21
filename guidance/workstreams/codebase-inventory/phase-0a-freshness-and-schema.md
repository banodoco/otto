---
description: Reconcile every consumer pin against the live upstream main and sense-check the inventory schemas with an independent taste reader before any slice worker populates them.
skill: false
---

# Pre-Phase 0: freshness discovery and schema sense-check

Pre-Phase 0 runs before extraction and closes the two gaps that would otherwise corrupt every later artifact: a pin that no longer matches the live remote, and a schema that no independent reader ever saw. It produces the freshness report and the frozen schemas, and it gates [Phase 0](phase-0-extract.md) and [Phase 2](phase-2-slice-populate.md). It is not an extraction step: it reads remotes and schemas, and it writes no inventory fact.

## Reconcile the local remote-tracking refs

A snapshot is only as honest as the ref it was taken from. For every repository, compare the local `origin/main` tracking ref against the live remote and record the resolved commit, the commit date and whether the local ref is behind. The extractor records this as `remote_main_commit` and `commits_ahead`, and it writes a stale-ref note when the live remote has moved past the ref the snapshot used, so a lag is visible rather than silent. Never trust a cached ref for a pin: fetch first, then read.

## Measure drift between each pin and upstream main

Each consumer declares the Otto revision it builds against. For every consumer pin, count the commits between that pin and Otto `origin/main` with a single `git rev-list --count <pin>..origin/main`, recorded as `commits_between_pin_and_otto_main`; a pin that is far behind is a consumer that has not adopted recent framework work, and a pin that is ahead is a pin that no longer exists upstream. Carry the resolved SHA, the date and the declared Otto pin for every source forward as the `pin_header`, and treat the live remote, not the assignment's prose, as the authority for what a pin means today.

## Re-pin before extracting

When the freshness pass finds a snapshot ref that is stale or a consumer pin that has moved, re-materialise the snapshot at the resolved commit before extraction begins. Recording a pin that no longer matches the remote is worse than recording none: it silently attributes new code to an old commit. The freshness report is the record of what was read and what moved, and it is the artifact a re-run diffs against.

## Sense-check the schemas before population

The three schemas — [frozen-registry.schema.json](schemas/frozen-registry.schema.json), [slice.schema.json](schemas/slice.schema.json) and [inventory.schema.json](schemas/inventory.schema.json) — are the contract every phase reads from and writes to, so they are designed and frozen before any slice worker runs. Hand them to one independent Opus (`T`) taste reader under the same no-cross-talk discipline as [the dual-model critique](../architecture-audit-and-refactor-lane/dual-model-critique.md): the reader sees the schemas and the stated outcome, never the raw source and never the author's reasoning.

The sense-check asks whether each schema earns its fields and reaches the outcome. Does every field carry a fact a later phase or a reader actually consumes, or is it ceremony the outcome does not ask for? Does the schema capture identity, authority and evidence — the capability and concept IDs, the code-unit paths, the `path:line` citations — without collapsing lifecycle, execution or state into one shape? Is there a field whose absence would force a later phase to invent one? The reader returns `ACCEPT` or `HOLD` with numbered findings, each citing the exact schema property it rests on.

## Amend on HOLD, then freeze

A `HOLD` amends the schema before the freeze. Adopt or decline every finding with a one-line reason, edit the schema, and re-run the sense-check until it returns `ACCEPT` on the exact schema text. The freeze is the moment the schema stops changing: no slice worker may add a field, and a later phase that needs one runs a new registry-style pass rather than widening the schema in place. Freezing the vocabulary and freezing the shape it is written in happen together, here.

## Completion

The freshness report records every repository's resolved commit, its drift count against upstream main and any stale-ref note; every snapshot is materialised at the resolved pin; and each of the three schemas carries a recorded `ACCEPT` from an independent taste reader on its exact frozen text. Only then does [Phase 0](phase-0-extract.md) begin.
