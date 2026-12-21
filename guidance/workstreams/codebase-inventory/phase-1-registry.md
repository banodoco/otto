---
description: Freeze the single capability and concept vocabulary, the domain and layer taxonomy, and the disjoint slice plan over every framework code unit.
skill: false
---

# Phase 1: freeze the registry

Phase 1 is the one place where the inventory's vocabulary is decided. It runs once, in a single worker, and produces `frozen_registry.json`. Every later phase reads capability and concept IDs from it and never invents new ones. The format is fixed by [frozen-registry.schema.json](schemas/frozen-registry.schema.json).

## Define capabilities, not files

A capability is one coherent behaviour a person could name and test, not a file or a class. Each entry has a stable `id` of the form `cap.<domain>.<kebab-name>`, a one-line purpose longer than twenty characters, a `domain`, a `layer`, one or more `primary_units`, optional `supporting_assets` and the `slice_id` it belongs to. A file that exists only to serve another capability is a supporting asset, never a capability of its own.

## Freeze the concept vocabulary

Concepts are the dataclasses, named tuples, typed dicts, enums and protocols the framework defines. Each concept gets one `concept.<family>.<name>` ID, a defining symbol and file, and a one-line meaning. The vocabulary is closed before any slice worker runs, so no slice can name a concept the registry does not hold.

## Name the domains and layers

Fix twelve controlled domains, each bound to one slice, and six layers that describe the role a capability plays: a core primitive, a workspace model, a workflow engine, a policy guard, runtime infrastructure, and the packaging and evaluation bridge. The taxonomy is exhaustive and non-overlapping so that any later attribution has exactly one home.

## Partition the units disjointly

Assign every framework code unit to exactly one slice and every capability to exactly one slice. The partition is a set partition: the union of the six slices is the framework units and their intersections are empty. Record it as `slice_plan`, one entry per slice naming its domains, capability IDs, code-unit paths and consumer-parallel paths.

## Prove the freeze

[validate_frozen_registry.py](tools/validate_frozen_registry.py) re-checks the frozen file against the Phase 0 extract and the assignment contract: unique and well-formed capability IDs, a complete disjoint partition of the framework units, known domains and layers, and non-thin purposes. A failure stops the pipeline before any slice is populated, so a bad vocabulary never reaches Phase 2.
