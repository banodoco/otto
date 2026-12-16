---
description: Implement and prove one scoped change against an exact Otto base.
skill: true
---

# Iterate on an Otto change

## When to use

Implement and prove one scoped change against an exact Otto base.

## Outcome

A focused candidate can be inspected and reproduced by its receiver.

## Inputs

The task row, permitted paths, base, proof target and [development environment](prepare-a-development-environment.md).

## Procedure

1. Identify the observable before and after case, then trace the owning source and tests.
2. Edit the source in the agreed scope. Regenerate derived files using the workspace commands. Inspect `git diff` and `git status --short` for unexpected changes.
3. Run [focused proof](green.md), including the failure path. Separate follow-ups from required fixes and preserve any remaining failures.

## Completion

Hand off the exact diff, head, test results and outstanding claims. Use [landing](land.md) only within the assigned authority.

## Live loops

For the loop template, match the standing task in rounds.md to tasks.md. Record the baseline, method and stop rule before the first change. Reproduce one scenario, make a bounded change and repeat the same observation. Record the question, change, result, evidence, limits and next decision in the round. Stop at the agreed condition or budget. The [loop manager](../../roles/manager/live-loop.md) decides which unresolved case to pursue within the grant.
