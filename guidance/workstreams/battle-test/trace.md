---
description: Follow every harvested case and the nastiest combinations down to real execution.
---

# Trace cases to execution

Follow each case down to the hooks, tensors and `file:line` that decide it.

## Route

`S` at xhigh plus `N` scouts.

## Input

`cases.md` and the pinned runtime source.

## Output

`traces.md`: each case mapped to its hook, tensor and `file:line`, its composition rule, and a verdict of `holds`, `breaks`, or `unknown`. Cover at most seven nasty combinations.

## Stop

Every case and every covered combination has a verdict. An `unknown` goes to [probe](probe.md); it never earns more reading.
