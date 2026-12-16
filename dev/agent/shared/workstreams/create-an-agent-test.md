---
description: Check how a fresh session handles a real decision, blocker and recovery.
skill: true
---

# Create an Otto agent test

## When to use

Check how a fresh session handles a real decision, blocker and recovery.

## Outcome

A repeatable case distinguishes the intended behavior from a plausible mistake.

## Inputs

The triggering request, governing documents, observable expectations and [agent-test format](../../../agent-tests/README.md).

## Procedure

1. Create a kebab-case file in dev/agent-tests/cases/ using the documented metadata. Link expectations to a rule and keep answers out of the starting message.
2. Define a realistic fixture, blocked path, recovery, required observations and forbidden actions. Run `python3 -m otto.cli --root dev agent-test list` and the workspace check.
3. For an authorized behavioral run use the documented blinded export of committed sources. Give the actor only its prompt and permitted fixture. Judge the actual report separately and save the verdict and uncertainty.

## Completion

Report structural validation separately from any observed behavior. Keep the case and evidence reproducible without a live action.
