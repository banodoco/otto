---
description: Find an existing workstream appropriate to your task and assigned role.
skill: true
---

# Find a workstream

## When to use

When you need to perform a task and do not already know its established procedure.

## Outcome

The suitable existing workstream is identified and read, or no matching procedure is found.

## Inputs

Your assigned role, if any, the workspace root and the task you need to perform.

## Procedure

1. From the workspace root, run `otto workstreams --role <role> --search "<task>" --format xml`. Omit the role if none is assigned. If you already know the procedure, read it directly instead.
2. Prefer a relevant workstream owned by your role; consider shared workstreams when they fit better. The role and shared grouping is a discovery aid, not an authority check.
3. If necessary, use shorter search terms, omit the search to browse, or add `--all` while retaining your role. Other roles' procedures are for understanding or routing responsibilities, not assuming their authority.
4. Read the selected authored document in full and follow it only within the active assignment and operating contract. If nothing fits, proceed under your existing role guidance; do not invent organizational policy. An unreadable or invalid inventory is an error, not evidence that no procedure exists.

## Completion

The task has an appropriate procedure, or the absence of a match is established without claiming new authority.
