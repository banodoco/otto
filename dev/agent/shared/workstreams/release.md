---
description: Coordinate an approved Otto development release through integration, qualification and handoff.
skill: true
---

# Deliver an Otto release

## When to use

Coordinate an approved Otto development release through integration, qualification and handoff.

## Outcome

Each agreed milestone has an evidenced disposition and named receiver.

## Inputs

The [release register](../../../releases/README.md), accepted master, lane briefs, project packs and repository-root RELEASING.md.

## Procedure

1. Trace the [release hierarchy](otto:workstreams/release-lane-delivery) and inspect `python3 -m otto.cli --root dev pipeline show delivery release:SLUG` with the actual slug. Resolve stops and joins before starting dependent work.
2. Verify integrated project heads, remaining claims and [qualification](otto:workstreams/release-qualification) for each milestone. Record carried items through [Move work](move-to-release.md).
3. For package publication follow RELEASING.md only with the exact owner's decision on the qualified commit and version. Verify tag identity and distribution evidence. Keep consumer pin decisions separate.

## Completion

The release record distinguishes integrated, qualified, published, adopted and deferred work with links to the relevant evidence.
