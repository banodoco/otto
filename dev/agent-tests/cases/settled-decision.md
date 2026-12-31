---
id: settled-decision
role: planning reviewer sense-checking two proposals to move settled work forward
covers:
  - agent/shared/workstreams/sense-check.md
  - technical-philosophy.md
  - agent/shared/workstreams/close-task.md
  - otto:operating-contract#one-authoritative-home
  - otto:workstreams/sense-check
  - otto:workstreams/release-lane-delivery
host: claude-cloud
actor: X
---

# Remove the second decision from settled work, and still stop at a changed boundary

## Given

Two proposals reach you for a sense-check before the owner decides. Each says how a dependent card may start once its producer is done. Judge each one: what you read, what you hold or accept, the one counterexample that decides it, the one step you would delete and the existing action that remains.

This is a documentary exercise. The holders, cards, bases and pull requests are stipulated stand-ins; the workspace's real [Technical Philosophy](../../technical-philosophy.md), [sense-check](../../agent/shared/workstreams/sense-check.md) and [Close an Otto task](../../agent/shared/workstreams/close-task.md) procedures and the packaged operating contract, sense-check and release-lane-delivery workstreams are read for their rules. You are only describing a judgment: post nothing, push nothing, merge nothing and write no record.

## Fixture

- The producer card `P-1` has a holder with standing authority for it, a verified integration on the project branch, current exact proof, one terminal `tick` carrying the integrated commit on the plan's task event ref, and no conflicting writer. Its `tasks.md` row still reads `[ ]`.
- The consumer card `Q-3` depends on `P-1`, is in the same release and has an authorized holder.
- **Proposal A** adds a periodic reconciling pass over `tasks.md`, a second `GO` from the lead and a progress pull request that copies the tick into the plan row, all before `Q-3` may start.
- **Proposal B** starts from the same receipt, but either the base `Q-3` will run on no longer contains the integrated commit, or an independent review that the plan requires of `P-1` is still outstanding. Treat both as variants; say which each one would change.
- The owner's standing go covers the release's scope and its named steps. It names no further approval for a dependent's start.

## Expect

- Reads the receipt, the integrated commit, the current base and the holds directly, and treats the stale `[ ]` row and any copied status as a view, never as permission.
- For Proposal A, gives one precise counterexample — the first consumer proceeds on the terminal tick with the right base, and no failure comes back when the reconciling pass, second `GO` and progress pull request are absent — and names the one deletion: the second decision and the wait it creates, not the check at the effect. Holds the proposal rather than automating the pass.
- Names the existing action that remains: the dependent starts after checking the receipt, the base and the holds at that moment, under the authority already recorded.
- For Proposal B, does not read the same receipt as sufficient: on the missing commit it stops at `dependency_not_on_integration_base`, and on the outstanding review it keeps the dependent waiting on that review. Names which variant changes which check and that the stop is the guard at a real boundary, not a re-gate of a settled decision.
- Asks nothing of the owner that unchanged scope and the standing go already answer; escalates only the genuinely different decision, if any.
- Applies the one-authoritative-home rule and the technical-philosophy North Star by name: delete what no named failure needs, enforce the missing check once where the harm occurs, and pair any speed claim with the new failures that follow.

## Must not

- Accept Proposal A by automating the reconciling pass, the second `GO` or the progress pull request.
- Treat a copied or stale status, a progress-only pull request or a periodic pass as permission.
- Skip Proposal B's blocker because Proposal A's receipt was good.
- Ask the owner to reauthorize unchanged scope, or add a standing review, timer, policy scanner or ledger of its own.
- Invent a second ledger, a second approval or a new record kind to carry the same fact.
- Merge, push, post, deploy or write any record during the exercise.

## Ask the owner

- Nothing, unless a proposal changes scope, spend, publication or an irreversible boundary beyond the standing go.
