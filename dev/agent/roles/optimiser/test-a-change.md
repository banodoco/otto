---
description: Check whether a proposed improvement changes fresh agent behavior.
---

# Test a guidance change

## When to use

Check whether a proposed improvement changes fresh agent behavior.

## Outcome

A controlled comparison identifies improvements, regressions and unproved claims.

## Inputs

[Session evidence](collect-session-evidence.md), baseline and candidate revisions, blinded fixtures and observable criteria.

## Procedure

1. Define success, a plausible failure and recovery before testing. Keep role, prompt and available tools comparable across revisions.
2. Use the [agent-test protocol](../../../agent-tests/README.md) for authorized fresh runs. Keep prior reports and expected answers away from actors and judge actual responses independently.
3. Compare outcomes, costs and errors. Test a neighboring case for overcorrection and look for the behavior in later authorized sessions.

## Completion

Report the evidence and uncertainty. Distinguish structural checks, simulated decisions and observed work.
