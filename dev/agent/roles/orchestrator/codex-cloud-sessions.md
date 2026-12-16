---
description: Hand work between isolated cloud sessions using durable Otto records.
---

# Coordinate Codex Cloud sessions

## When to use

Hand work between isolated cloud sessions using durable Otto records.

## Outcome

A new session can recover the assignment without another machine's local files.

## Inputs

[Cloud guide](otto:references/hosts/codex-cloud), repository, brief, board identity, permissions and durable branch.

## Procedure

1. Verify source and writable destination in each session. Separate local checkout state from the remote head the next session can access.
2. Agree on one writer per task and the [board cursor](otto:workstreams/boards). Exchange exact refs, proof and unresolved claims. Read back receipts before retrying.
3. Before expiry preserve work at an approved destination and verify [handoff](../../shared/workstreams/hand-over.md) from the receiving side.

## Completion

The receiver confirms source identity and next step. Any missing upload or wake remains visible.
