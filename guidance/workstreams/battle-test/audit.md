---
description: Attack the rulebook's contracts, custody and live-lane fit in one bounded pass.
---

# Audit the rulebook

Attack the abstraction's contracts, custody and live-lane fit with a reader that did not trace it.

## Route

A fresh `S` that did not run [trace](trace.md).

## Input

The rulebook, the North Star, the live baselines and the actual PR diff.

## Output

`audit.md`: an `ACCEPT` or `HOLD` verdict, numbered findings each marked blocking or not, and the evidence that clears each one.

## Stop

One pass, plus one recheck limited to the blockers and the changed diff.
