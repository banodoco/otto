---
description: Run a project's task cards on local isolated worktrees or a configured remote driver, reconcile the pushed branch, and promote only after a canary.
skill: true
parent: otto:workstreams/release-lane-delivery
applies_to: leader, orchestrator, manager, worker
---

# Farm worker tasks

## When to use

When a project's task cards are executed somewhere other than the session that
holds the plan: a local isolated worktree, or a configured remote worker host
reached through a driver.

Use it whenever you dispatch a card under [Release and lane delivery](release-lane-delivery.md#managed-worker-brief),
[resume and replace](release-lane-delivery.md#resume-and-replace) a holder, or run
the [standing loop](live-loop.md) of a [loop plan](../glossary.md). A card is one run of
[Iterate](iterate.md); this workstream adds only the transport — how a card
reaches a worker and how its result comes back. The plan, its routes and its
merge authority stay with the accountable [Manager](../roles/manager.md).

This procedure is transport-neutral. It names no scheduler, launcher or cloud
binary, and no account identifier; a workspace supplies those through its own
driver configuration.

## Outcome

Every farmed card returns one candidate branch whose exact head the accountable
session can reconcile from the worker's own push, with focused proof and CI
evidence carried forward, and no card promoted before one canary proves the
transport end to end.

## Inputs

- the accepted plan and the card being farmed, in the project's `tasks.md`;
- the exact starting base and the proof files the card names;
- the card's route and the model family it selects;
- the transport: a local isolated worktree, or a configured remote driver;
- the custody, permission and cost limits the transport needs.

## Procedure

Confirm the transport, then run each card as one Iterate: claim it under a fenced
lease, render its brief, execute it on the worker, reconcile the pushed branch,
prove it and merge it — canarying one lane before the rest.

## Completion

The candidate is linked to exact revisions and its focused results, its branch
was reconciled from the remote rather than trusted from a worker summary, and
every remaining claim, refusal or replacement holder is visible.

## Claim the card and fence the lease

One writer per branch. Before a worker starts, reserve the card and record the
holder, base and transport so a second session cannot start the same card, and
so a stopped holder can be replaced without guessing. Keep the lease fenced until
the branch lands or is released: an expired or dead holder is reaped and
replaced under [resume and replace](release-lane-delivery.md#resume-and-replace),
never waited on.

## Render the brief

Build one self-contained brief from the card. It carries the six `tasks.md`
columns unchanged, so nothing is retyped by hand:

| Task / outcome | Route | Depends on | Scope | Focused proof | Progress |
| --- | --- | --- | --- | --- | --- |

Add only what the card cannot hold: the exact base, the transport, the proof
command to run and nothing else, and the manager session to answer to. Tell an
`X` or `S` card to keep the judgment and delegate bounded reading, mechanical
edits and checks to cheaper `N` helpers, per
[delegate bounded facts](iterate.md#delegate-bounded-facts) and the
[route families](../settings.md#route-model-families); the posture is named by
route, never by a model vendor. The brief is transport-neutral: it says what to
produce, not which host to use.

## Execute

Run the card on the cheapest transport that can prove the claim.

- **Local isolated worktree.** Create a fresh checkout of the exact base, one per
  card, and delete it with its dependencies as soon as the branch lands.
- **Remote driver.** Reach the worker only through the configured driver (a
  workspace points at `deploy/aws/driver/`), and keep the same brief and card
  fields. The card changes only in where it runs, never in what it must prove.

In both cases the worker adds commits only, pushes its branch, and returns raw
output plus its best guess on failure. A worker that stops past its threshold
hands back the raw output, what it tried and the exact next action.

## Reconcile the pushed branch

Read the result from the source of truth, not the report. Query the remote for
the branch — a read-only `git ls-remote`, or the driver's `reconcile_branch` —
so a candidate is found even when the worker died before it uploaded its output.
A branch that is not on the remote is not a candidate.

Then verify the [proof](green.md#load-bearing-moments): run the focused check the
card named on the pushed head, and confirm no check covering the card's scope
newly fails against its base. Check the diff stays inside the card's scope.

## Canary one lane

Before promoting more than one card, run a single lane end to end: claim, render,
execute, reconcile, prove and merge one card on the transport. Only when that
canary holds — push visible on the remote, proof green, CI green — roll the same
transport out to the rest. A transport that fails the canary is a transport
defect to fix at its source, not a reason to hand-run every card.

## Promote and merge

A card is ready when its focused proof passes on its own head and no check
covering its scope newly fails against its base; a check already failing on the
base is noted once and left to its own project. Merge disjoint cards as soon as
their proof passes, keep one writer per branch, and record each landing in
`tasks.md`. Stop and ask the owner for anything outside the card's accepted
scope, spend or permission.
