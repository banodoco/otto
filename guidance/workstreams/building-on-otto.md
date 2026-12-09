---
description: Place a capability in Otto core, an opt-in template or a workspace without leaking local policy.
parent: otto:workstreams/improve
applies_to: leader, orchestrator, manager, worker
---

# Build on Otto

## When to use

When deciding where a capability belongs or reviewing a proposed generalisation.

## Outcome

A small, neutral core; opt-in reusable opinions; and workspace code that is about the workspace.

## Inputs

The concrete failure or second consumer, current behaviour, consumer differences and relevant contracts and tests.

## Procedure

**Otto is opinionated about safety and integrity, not a workspace's workflow.**

1. Place the capability:

| Layer | Owns | Examples |
| --- | --- | --- |
| **Otto core** | Stable, independently useful, workspace-neutral mechanisms | Records, guarded effects, board transport, host interfaces and declaration engines |
| **Template** | Reusable, opt-in workflow opinions | A software lifecycle or release-and-lane convention |
| **Workspace** | Domain meaning and local policy | Schemas, role meanings, proof standards, routing and provider policy |

2. Promote into core only when its semantics are stable, a second consumer or concrete failure justifies it, its contract needs no consumer vocabulary, policy can remain outside and its tests need no consumer.
3. Otherwise keep it local and improve the extension point. Similar code, fewer lines or possible future reuse are not reasons to generalise; duplication is cheaper than premature abstraction.
4. Prove core independently and each consumer's policy separately. Migrate consumers through shadow comparison and a tested revert.

Ask: **can a second workspace use this without becoming the first?** If not, it does not belong in core.

## Completion

The mechanism works without consumer-specific nouns or imports. Local differences live in configuration, templates, named rules or adapters, and no consumer inherits another's policy.
