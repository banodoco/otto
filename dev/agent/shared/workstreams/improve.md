---
description: Correct a recurring failure in workspace guidance, commands, templates or generated output.
skill: true
---

# Improve Otto development

## When to use

Correct a recurring failure in workspace guidance, commands, templates or generated output.

## Outcome

One authoritative source fixes the observed behavior for the intended audience.

## Inputs

A failing example, relevant role, current procedure and affected consumers.

## Procedure

1. Trace the failure to the shared package, a template, local configuration or the Otto development workspace.
2. Change the owning rule once. Use [role authoring](create-or-update-role.md) for standing responsibilities and [workstream authoring](create-or-update-workstream.md) for triggered actions. Edit generators at the source.
3. [Verify the change](green.md) and add an [agent test](create-an-agent-test.md) when a fresh reader must decide differently. Check another consumer before claiming a shared fix.

## Completion

Link the result to the original failure and name any pending package release or consumer upgrade.
