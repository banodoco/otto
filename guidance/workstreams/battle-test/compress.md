---
description: Shrink the model to a four-sentence rulebook and a deletion list whose predictions match the traces.
---

# Compress the model

Shrink the abstraction until a user can recite it.

## Route

`T`.

## Input

The draft and `traces.md`.

## Output

`rulebook.md`: at most four sentences, a deletion list of the code the rulebook makes unnecessary, and each traced case's outcome predicted from the rulebook alone.

## Stop

Predictions match the traces. When four sentences cannot carry it, return `HOLD: wrong abstraction`.
