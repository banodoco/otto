---
description: Bake the probes, elegance checks and deletion list into the plan's RS1 and R gates.
---

# Bake conclusions into gates

Turn the conclusions into review gates that can fail.

## Route

The lead writes; `S` on `plan_judgment` confirms.

## Input

Every artifact from [harvest](harvest.md), [trace](trace.md), [compress](compress.md), [audit](audit.md) and [probe](probe.md).

## Output

Edits to `tasks.md` and `inputs.md`:

- `RS1`: the probe evidence, rulebook conformance and no special cases.
- `R`: the deletion list executed, the cases replayed and lane sequencing respected.

## Stop

Every gate names its evidence and can fail.
