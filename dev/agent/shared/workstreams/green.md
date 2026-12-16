---
description: Establish reliable test results and diagnose failing Otto workspace or package checks.
skill: true
applies_to: manager, worker, orchestrator, leader
---

# Get Otto checks green

## When to use

Establish reliable test results and diagnose failing Otto workspace or package checks.

## Outcome

The receiver can distinguish regressions, baseline failures and untested claims.

## Inputs

Base and candidate identities, affected tests, CI logs and the declared acceptance conditions.

## Procedure

1. From the repository root run the affected tests with `python3 -m unittest discover -s tests -p 'test_<area>.py'`, substituting the actual file pattern. Check the count and inner assertions.
2. For changed records run `python3 -m otto.cli --root dev views generate`. Run `python3 -m otto.cli --root dev skills build`, `python3 -m otto.cli --root dev check` and `git diff --check`. Inspect generated changes.
3. Reproduce failures on the same inputs at the base. Repair causes without weakening tests. Use `python3 -m unittest discover -s tests` for the full suite and check both pinned and source jobs for workspace changes.

## Completion

Record exact commands, counts, failures and omissions against the tested head. Source checks cannot establish wheel installation or live-host behavior.

## Diagnose and repair

Keep the first failure and exact command. Isolate the smallest failing case. Distinguish an invalid input or regression from a transient infrastructure failure. Respect the [retry limit](otto:settings#same-signature-limit) and rerun the original check on the repair. Preserve unrelated failures in the report and [route process friction](merge.md#record-process-friction) separately.
