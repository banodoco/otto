---
description: Prepare a release decision from carried work, new outcomes and real dependencies.
parent: otto:workstreams/release-lane-delivery
skill: true
---

# Scope an Otto release

## When to use

Prepare a release decision from carried work, new outcomes and real dependencies.

## Outcome

The owner can choose scope, lane split and package milestones independently of launch.

## Inputs

[Strategy](../../../strategy.md#release-sequencing-and-gating-rules), [release register](../../../releases/README.md), [project directory](../../../projects/README.md), previous closure, project packs, gaps and open decisions.

## Procedure

1. Compare existing briefs and holders with project plans, including records added since the last review and open proposals. Trace unshipped work to its current lane. Mark an unmerged proposal as a candidate and link its PR.
2. Group lanes around a result the release can prove together. Keep separate lanes where different holders can progress or stop independently. When a project supplies several releases, keep one holder and describe what each consumer needs.
3. Use [release and lane delivery](otto:workstreams/release-lane-delivery) to propose the scope, exclusions and evidence per milestone. Write a Timeline in the release master. Explain what can start now, what can overlap, which result unlocks the next step, who accepts it and what can slip. Distinguish upstream package qualification from downstream adoption. [Challenge](sense-check.md) consequential assumptions.
4. Keep proposals in draft. Record the owner's actual choices before confirming briefs or changing assignments. Update the register and project directory together. When an outcome or its sequence changes, explain why in the strategy and update both sides of the handoff. Declare membership once in the release and lane Relationships tables. Give each new record a `delivery-links` block as in the [navigation guide](../../../strategy.md#keeping-this-page-current). Refresh the maps with `python3 -m otto.cli --root dev views generate` and [verify the graph](green.md). Leave pending starts explicit.

## Completion

Each outcome has a lane or a recorded deferral. No proposed tag, launch or adoption is treated as approved.
