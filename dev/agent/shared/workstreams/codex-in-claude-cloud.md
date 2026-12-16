---
description: Coordinate a permitted Codex child session in a temporary Claude Cloud environment.
---

# Host Codex inside Claude Cloud

## When to use

Coordinate a permitted Codex child session in a temporary Claude Cloud environment.

## Outcome

The parent retains custody and can recover an interrupted child's work.

## Inputs

Bound parent and child roles, source head, tool availability, limits and durable destination.

## Procedure

1. Check the [cloud host](run-in-claude-code-cloud.md) and actual Codex capability. Verify delegation, access and resource limits before launching anything.
2. Give the child one bounded assignment and separate writes from the parent. Record the attempt and checkpoint work at the agreed durable destination.
3. Inspect the actual diff and returned tests. After interruption reconcile the child and its head before any restart. Escalate missing proof to the designated receiver.

## Completion

The parent can recover the exact candidate and report what ran, what remains and which resources were released.
