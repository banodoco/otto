---
description: Compare execution and review routes using completed work and observed costs.
---

# Calibrate model routes

## When to use

Compare execution and review routes using completed work and observed costs.

## Outcome

A recommendation identifies which task class could change route and how to reverse it.

## Inputs

Task difficulty, bound routes, retry history, review outcomes, time, cost and [profile defaults](../../../managed-models.toml).

## Procedure

1. Group comparable work by the decision required at assignment. Separate implementation, independent challenge and final review.
2. Compare cost per accepted result including retries, corrections and missed defects. Test whether a fixture or smaller task would remove the difficult choice.
3. Recommend a bounded trial with acceptance and rollback criteria. Preserve active bindings and obtain the relevant decision before changing future defaults.

## Completion

State the supported task class, counterexamples and evidence still needed. A route recommendation does not change an active permit.
