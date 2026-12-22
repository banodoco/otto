---
description: Break a flagship abstraction against real cases, shrink it, then probe it.
skill: true
parent: otto:workstreams/plan
applies_to: leader, orchestrator, manager
---

# Battle-test a flagship abstraction

## When to use

Before greenlighting a flagship abstraction that others will build on and that would be expensive to reverse. Apply the [entry bar](#entry-bar) first; when any condition is unmet, run the one-round [sense-check](sense-check.md) instead. Battle-testing is never a second sense-check.

## Entry bar

Load this workstream only when all four hold:

- It introduces an abstraction or contract that others will build on.
- Reversal is expensive: a public surface, stored data, or three or more dependents.
- A written draft and a named live baseline exist.
- Someone can name a real case that might break it.

Any miss → the one-round [sense-check](sense-check.md). Never run both as one review.

## Outcome

A flagship abstraction that reality has already judged: every harvested case is `fits`, `refused by design`, or `changed the model`, and the surviving rulebook is small enough to recite.

## Exit bar

A battle-test clears only when all five hold:

- Every harvested case is `fits`, `refused by design`, or `changed the model`.
- The rulebook is at most four sentences.
- No blocking audit finding is open.
- Every runtime unknown has a probe carrying a kill criterion.
- The gates are written into `RS1` and `R` in `tasks.md`.

## Inputs

The written draft and its named live baseline, the pinned runtime source, the incoming real cases with their actual admission results, and the project's North Star and accepted boundaries. Routes come from the workspace's `model-routing.yaml` ([judgment bindings](../settings.md#judgment-bindings)); nothing here fixes a model id.

## Procedure

Run the six loads in order, loading each only on entry and skipping one only with a one-line reason. The [routing table](#routing-table) names what each load answers, and each writes the artifact the next reads.

## Routing table

| Question | Load |
| --- | --- |
| Does reality fit? | [harvest](battle-test/harvest.md) |
| Does it survive execution? | [trace](battle-test/trace.md) |
| Can it be smaller? | [compress](battle-test/compress.md) |
| Can it be abused or drift? | [audit](battle-test/audit.md) |
| What can't reading settle? | [probe](battle-test/probe.md) |
| How does it stay true? | [bake](battle-test/bake.md) |

## Completion

Every case has a verdict, the rulebook is four sentences or fewer beside its deletion list, no blocking finding is open, every unknown has a probe with a kill criterion, and the `RS1` and `R` gates in `tasks.md` name their evidence and can fail. The [audit](battle-test/audit.md) verdict satisfies the pre-greenlight [sense-check](sense-check.md#choose-the-check), so the abstraction is challenged once, not twice.

## Guardrails

> **Bad abstractions grow special cases; true abstractions shrink to a 4-sentence rulebook.**

- **Shrink ratchet.** Each pass leaves the rulebook the same length or shorter. A new concept must delete one or cite a failing case.
- **Two-exception trip.** A second special case sends the draft back to redesign, not to patching.
- **Evidence-only edits.** No case, trace, finding or probe ID, no change. Wording preferences are discarded.
- **One lap max.** Only a killed probe or `HOLD: wrong abstraction` permits a second lap. After that the owner narrows scope or drops it.
- **Refusal is success.** "Unsupported by design" is a valid outcome when the rulebook predicts it.

## Relationship to plan and sense-check

| File | Owns |
| --- | --- |
| [plan.md](plan.md) | Plan shape, tasks, review stops, greenlight |
| [sense-check.md](sense-check.md) | One-round judgment and its cap |
| `battle-test.md` | Evidence that the abstraction deserves a plan |

This file links to both and restates neither. Its [audit](battle-test/audit.md) verdict stands in for the pre-greenlight `plan_judgment` check, so nobody reviews twice.
