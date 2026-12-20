---
description: Populate each frozen slice in parallel, attributing every symbol, unit and consumer parallel with evidence-backed judgement and typed boundary observations.
skill: false
---

# Phase 2: populate the slices

Phase 2 runs one worker per slice, all against the same frozen registry. A worker may read the whole corpus but may write only `slice_<S>.json`, and may only reference capability and concept IDs that Phase 1 already froze. Because the six slices are disjoint, the workers never collide on a file. The format is fixed by [slice.schema.json](schemas/slice.schema.json).

## Attribute every symbol

The union of `symbol_assignments` across the slices must equal the Phase 0 symbol set exactly: every framework symbol is mapped to exactly one capability ID, with no unmapped symbol and no invented one. The same completeness holds for `code_units` and `consumer_parallels` against the slice plan, so coverage is proved by set equality rather than by spot checks.

## Separate mechanism from opinion

Each capability carries a `mechanism_vs_opinion` value of `pure-mechanism`, `org-opinion` or `mixed`. Anything that is not pure mechanism cites `opinion_evidence` as `path:line` entries naming the exact declaration that embeds a policy choice. A bare assertion is not evidence, so the field is emptied only when the behaviour really is policy-free.

## Type the boundary observations

`boundary_observations` name the places where the framework reaches past its own interface, using only the fixed kinds `hardcoded-org-literal`, `private-reach`, `env-var`, `shell-subprocess`, `network-call`, `duplicated-parser`, `fallback-path`, `compat-shim` and `escape-hatch`. Each carries a `path:line` evidence string and a note of at most fifteen words.

## Keep prose free of judgement

The authored prose is descriptive only. Words such as should, could, unnecessary, candidate, refactor, bloated, over-engineered, messy and clean up are rejected by the slice self-check, so a slice stays a description of what exists and never becomes a review of it.

## Fill the slice, not the registry

A worker that believes the registry lacks a capability does not add one. It leaves the frozen files untouched and reports the gap out of band, so the freeze is amended only by a later registry pass. `proposed_caps` and `proposed_concepts` stay empty in a conforming slice, reserved for exactly that escalation. A slice is accepted only when its self-check passes against the frozen registry and the Phase 0 extract, following the [workstream](../codebase-inventory.md).
