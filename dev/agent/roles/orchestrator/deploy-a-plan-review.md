---
description: Arrange an independent review when its project row is due.
parent: workspace:otto-dev:roles/orchestrator/lane-orchestrator
---

# Route a declared review

## When to use

Arrange an independent review when its project row is due.

## Outcome

The right reviewer sees the exact candidate within the remaining review budget.

## Inputs

Review task, base and head, prerequisites, previous findings and frozen round count.

## Procedure

1. Verify that the stop exists, earlier work is integrated and a round remains. Use ordinary focused proof for other rows.
2. Check reviewer independence and route the exact diff, acceptance criteria and proof through the authorized starter. Apply the [review procedure](otto:workstreams/review).
3. Record verdict and consumed round against the reviewed head. Route unresolved findings to the accountable holder without silently adding a round.

## Completion

The project row identifies a valid acceptance or a hold with findings and decision owner.
