---
description: Set up or switch a checkout for an Otto task and verify which code will run.
skill: true
---

# Prepare an Otto development environment

## When to use

Set up or switch a checkout for an Otto task and verify which code will run.

## Outcome

The operator knows the repository, base, runtime, workspace root and local changes.

## Inputs

Assignment, expected revision, Python 3.11 or newer and [workspace declaration](../../../otto.toml).

## Procedure

1. From the Otto repository root inspect `git status -sb`, `git remote -v` and `git rev-parse HEAD`. Compare with the assignment. Preserve unrelated edits and separate incompatible work.
2. Check `python3 -m otto.cli --version` and `python3 -c 'import otto; print(otto.__file__)'`. For source work use `python3 -m otto.cli --root dev` from this root. An installed consumer may use another pin.
3. Run `python3 -m otto.cli --root dev skills build` then `python3 -m otto.cli --root dev check`. Record baseline failures before editing. For installed proof use an isolated environment outside the source checkout.

## Completion

Report the exact head, interpreter, import origin, check result and any missing capability before claiming readiness.
