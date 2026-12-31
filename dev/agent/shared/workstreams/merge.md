---
description: Evaluate a proposed Otto change and integrate it when authorized.
skill: true
applies_to: leader, orchestrator, manager, worker
---

# Review and merge an Otto pull request

## When to use

Evaluate a proposed Otto change and integrate it when authorized.

## Outcome

An exact candidate has an evidenced verdict and a clear integration disposition.

## Inputs

PR, base, head, review limits, relevant project, checks and merge authority.

## Procedure

1. Verify the intended destination and inspect the actual diff against the named base. Separate your own [landing](land.md) from independent review.
2. Check scope, regressions, package versus source behavior and [test evidence](green.md). Record blocking findings against exact lines and preserve the declared review count.
3. Recheck the head, base and required checks immediately before any authorized merge. If changed, reassess affected evidence. Verify the resulting destination commit and task record.

## Completion

Return the integrated head and proof, or a specific hold with the next actor. Leave publication and consumer pins unchanged.

## Route and inspect

Bind repository and PR IDs, head and base repositories, refs and commits, trusted policy revision and workspace root. In this repository the workspace starts at `dev/`. Confirm the owner and destination from trusted project records and explicit repository relations. Hold missing, stale or conflicting routes. Never borrow another repository's transport or execute untrusted candidate code with credentials.

Inspect the full diff including renames, author permissions, holds, reviews and required checks on the current head. Use [exact-range review](otto:workstreams/review#exact-range-review) and [findings and dispositions](otto:workstreams/review#findings-and-dispositions). Escalate sensitive changes involving permissions, user data, cost, migration, workflows, publication, licensing or suspicious content to the owner.

## Intake and review requests

[Triage](triage.md) untrusted text separately from decisions in project records. Identify whether the request concerns scope, implementation or completion and route it to the recorded reviewer. A label, acknowledgement or read-only eligibility result cannot confer approval or merge rights.

## The merge is the receipt, not a tick

Verifying the durable acceptance is yours; recording it is the [one recorder per card](close-task.md#one-recorder-per-card)'s. The authorized integrator writes **one** tick on the plan's task event ref — the terminal receipt, the integrated commit and the evidence link — and the merge you landed supplies the receipt the tick names. Never record a second tick for the same card and never complete one whose acceptance is not yet durable. A worker or chat returns evidence only: custody and closure stay with the route's one recorder.

## Land your own change

Use the [landing procedure](land.md) for a bounded change. Respect holds, pending owner decisions and actual review gates. Do not activate automation or bypass the configured review path. Hand each unresolved PR to a named receiver with the exact next step.

A queued planning correction can be ready for review while later decisions remain pending. Resolve them before affected work begins. If the PR itself would accept scope, start work, change priority or place work in a release, hold it for the decision owner. Only a separately authorized and active local policy can handle automatic landing after its required checks and reviews.

## Preserve evidence and custody

Before closing a superseded contribution verify the replacement covers the same evidence, preserve cited branches and receipts and confirm closure authority. Keep contributors' commits intact. If no destination is established, retain the work for the decision owner.

## Record process friction

Report an unrelated runner or process failure separately from the contribution verdict. Check for an existing issue, then use authorized intake or give its owner the event, impact, source and proposed [improvement](otto:workstreams/improve). Leave unrelated machinery untouched.
