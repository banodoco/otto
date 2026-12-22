---
description: Collect about ten real unsupported cases, each with its source and actual admission result.
---

# Harvest real cases

Collect the cases the draft does not support, from real admissions rather than invented ones.

## Route

`N` scouts scan the community, repository and real admission code; `T` judges whether each case sits at the abstraction's level.

## Input

The written draft, the named live baseline, and the community, repository and admission-code sources that exercise the abstraction.

## Output

`cases.md`: about ten cases, each with a source link, its actual admission result and a verdict of `fits`, `refused by design`, or `changed the model`. An invented case does not count.

## Stop

Stop at ten cases, or after three consecutive cases that reveal no new failure class.
