---
description: Run an assigned Otto role in an ephemeral Claude Code environment.
---

# Work in Claude Code Cloud

## When to use

Run an assigned Otto role in an ephemeral Claude Code environment.

## Outcome

The work survives loss of the host and has an explicit receiver.

## Inputs

[Claude Code guide](otto:references/hosts/claude-code), branch, role, board, time and disk limits.

## Procedure

1. [Verify the checkout](prepare-a-development-environment.md), remaining resources, repository access and the actual wake mechanism. Report unsupported actions before relying on them.
2. Keep checkpoints at the approved durable destination. Record the exact head, proof and cursor before a long wait or host expiry.
3. Confirm a successor can retrieve the candidate and [hand over](otto:workstreams/hand-over) before the allowance expires. Reconcile any pending remote activity.

## Completion

The receiver has a recoverable continuation point and knows whether a manual wake is needed.
