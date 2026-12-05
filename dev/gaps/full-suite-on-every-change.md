# Every change pays for the full suite

**Status:** open

**Goal:** [Proof costs only what the change needs](../vision.md#proof-costs-only-what-the-change-needs), under Pillar 3.

**Assessed:** 5 December 2026, from the change-aware validation plan.

## Desired state

A pull request runs the checks and tests that can prove its change, says why each was selected, and falls back to the full suite whenever the selection is unsure.

## Present reality

- On astrid-dev's PR #2592, CI ran 1,031 unit tests in about 417 seconds, documentation in 449 seconds and the App consumer job in 61 seconds, while the cheap workspace checks took about 20 seconds ([change-aware validation](../projects/change-aware-validation/plan.md), [astrid-dev#2597](https://github.com/banodoco/astrid-dev/issues/2597)).
- Change-aware validation is running in the workspace-delivery release; its astrid-dev candidate CI-4 was still in correction on 5 December 2026.

## The gap

Every change waits for the expensive suite, so the merge gate grows with the workspace rather than with the change.

## Closure evidence

- A narrow change in astrid-dev runs a smaller, explained selection, and an unsure selection runs the full suite.
- A renamed path selects its tests correctly.

## Projects

- [Change-aware validation](../projects/change-aware-validation/plan.md), running.
