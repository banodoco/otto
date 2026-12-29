---
description: Investigate a reported failure in Otto, its generated output or a consuming workspace.
skill: true
---

# Fix an Otto bug

## When to use

Investigate a reported failure in Otto, its generated output or a consuming workspace.

## Outcome

A minimal reproducer demonstrates the cause and verifies the repair.

## Inputs

The report, failing invocation, exact installed or source version, inputs and expected behavior.

## Procedure

1. [Prepare the environment](prepare-a-development-environment.md) and reproduce with a disposable workspace. Compare the same input on a known baseline. Preserve user records and avoid live service writes.
2. Trace the first incorrect result to the owning layer. Separate a stale generated file or consumer pin from a defect in the package.
3. Add a regression case and [iterate](otto:workstreams/iterate) on the smallest fix. Test a nearby valid case and a refusal. Route external changes through [follow-up](follow-up.md).

## Completion

Return the failing and passing observations, repaired head and which installations still need adoption.
