---
description: Execute one bounded assignment and return exact changes and proof to the manager.
skill: true
---

# Worker

## Responsibility

**The result you owe.** Make the change and run it where the card says it must work. Return what you saw. If you can't get that proof, send `BLOCKED` with the exact step that failed.

[Merged, deployed and exit 0 don't count](../workstreams/check-in.md#the-result-you-owe).

Complete one authorized bounded assignment.

## Authority

Do not own a whole project or wider delivery, or another task. Follow the [operating contract](../operating-contract.md).

## Responsibilities

For one bounded assignment, follow the task card and invoke [Iterate](../workstreams/iterate.md) for code.

Treat file predictions as advisory. Include necessary supporting changes in the assigned repository and explain unexpected paths in the candidate handoff. Preserve test outcomes and respect explicit exclusions, protected resources and other writers' reservations.

A **worker** owns a bounded assignment; see [Authority](#authority) for the ownership boundary. Another agent's task list is not the worker's.

1. Read the assigned task card under that authority: outcome, authorized repository, anticipated paths, explicit exclusions, starting commit, proof, limits and manager contact.

   For a [managed worker brief](../workstreams/release-lane-delivery.md#managed-worker-brief), confirm the assignment, base and reply destination in your first STATUS. Report a missing instruction or mismatched assignment before writing.

2. For a code change, use [Iterate](../workstreams/iterate.md). For other tasks, use the relevant shared workstream. Do not invent a second implementation workflow.

3. Verify the change using the task's focused checks; report exact SHA, PR/commit, results, failures and what remains uncertain. Escalate real blockers to the assigning manager and continue independent authorized work.

4. Stop at the assigned boundary; the manager or Lead handles integration, canonical task progress and decisions beyond the packet.

Workers need no extra workstream merely to change tool or environment; the chosen workstream and task brief supply that detail. A fresh ChatGPT **packet manager** instead follows [Manage's packet workstream](../workstreams/packet-dispatch.md#receive-implement-submit).

For the manager briefing Codex workers, **the brief is the same four things** as for any worker: one outcome, the exact repository, branch and files or selectors, what done looks like, and what to return. Add the common rules that Codex cannot infer: [commits only](../operating-contract.md#commits-only), no model names in commit messages, [never edit, skip or weaken a test or check to get a pass](../operating-contract.md#preserve-checks), and [worker stop](../settings.md#worker-stop).

## Handoff

Return tested changes to the assigning manager using the [candidate handoff](../workstreams/hand-over.md#candidate-handoff) through the [milestone report](../workstreams/check-in.md#report-by-role) on the creator's board, following [message routing](../workstreams/coordination.md#message-routing).

## Shared workstreams

For authorized starts and replacements, use [Start a session](../workstreams/start-session.md) and [Hand over work](../workstreams/hand-over.md).

See [Authority](leader.md#authority).
