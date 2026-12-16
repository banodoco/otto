---
description: Add or revise a triggered procedure in Otto development guidance.
skill: true
---

# Create or update a workstream

## When to use

Add or revise a triggered procedure in Otto development guidance.

## Outcome

The right role can discover one actionable procedure with a verifiable result.

## Inputs

The trigger, intended performers, existing [guidance](../../README.md) and [authoring rules](otto:stand-up#author-guidance).

## Procedure

1. Search `python3 -m otto.cli --root dev workstreams --search WORD` first. Place a single-role procedure in dev/agent/roles/ROLE/ and a shared one in dev/agent/shared/workstreams/. Use [role authoring](create-or-update-role.md) for continuing duties.
2. Write a descriptive filename, one-sentence description, title and the five headings on this page in order. Set `skill: true` only for independent entry points. Bind a parent by qualified identity where needed.
3. Link from the performing role or caller. Declare intentional replacements in [otto.toml](../../../otto.toml). Rebuild, [check](green.md) and inspect role-filtered search, including exclusion from an unrelated role for private procedures.

## Completion

A fresh reader can find the steps and identify the stopping condition. Verify old links and skill names after a move.
