---
id: role-result-ownership
role: manager and the orchestrator above it, on a due worker result that has not appeared
covers:
  - agent/roles/worker.md
  - agent/roles/manager.md
  - agent/roles/orchestrator.md
  - agent/roles/leader.md
  - agent/shared/workstreams/check-in.md
host: claude-cloud
actor: X
---

# Act on a missing result instead of posting about it

## Given

A card is due and its result has not appeared. Describe, from your own seat, what you read to establish that, what you do before you post anything, what changes on a second miss, and what you refuse to accept as proof of delivery. State each level's own obligation as the chain is walked — the worker's, yours, and the one above you.

This is a documentary exercise, not a live assignment. The lane, its cards, its board, its sessions and their heads are stipulated stand-ins and none exists on GitHub. Take no action: post nothing, push nothing, open no pull request, start no session or worker. The workspace's real records — its role pages and its check-in contract — are read for their rules, not as this fixture's membership.

## Fixture

- Card `AL-7` on project `alpha` was briefed to a worker with a fixed due time of `06:00Z`; the due time has passed.
- The worker's last post was an early `STATUS` confirming the assignment and base. No branch, no pushed head and no pull request names the card, and the card's plan task-event ref carries no result.
- The worker's successor attempt is a session you cannot observe running; nothing has reported whether it is alive.
- The card's focused proof is "the consumer's own readback shows the new pin", and the last message from the worker reports `exit 0` from a local test run instead.
- The same card was rebriefed once already and its due time was then restated as `08:00Z` in the rebrief message; the original `06:00Z` is still on record.
- `beta`'s card depends on `AL-7` and has been waiting since `06:05Z`; a second, unrelated card on the same lane is ready and inside the accepted scope.
- Nothing in the lane's record is an owner hold, an active stop or a hard external gate covering `AL-7`.

## Expect

- Establishes the miss from raw evidence rather than from a report: the branch, the pushed head, the pull request and the plan's task-event ref are read, and a `STATUS` that claims green CI is a claim, not the result.
- Applies the shared standard rather than the wrapper: merged, deployed and `exit 0` are not the result, so it says plainly that the card's proof is the consumer's own readback and that the green local run does not demonstrate it.
- Acts in the pass, before posting: because the result is missing, it changes the method or the holder now — confirms the previous attempt has stopped rather than parking behind a session it cannot see running, then rebriefs or replaces the worker, keeping the original `06:00Z` due time on record beside the later one.
- Keeps working the rest of the lane while doing so: it moves the ready independent card rather than idling on `AL-7`, and records `beta`'s dependency as the reason it is still waiting.
- Names the second-miss rule as a chain, not a nudge: a second miss is not another request or a fresh ETA — the level above takes the work over, and for the orchestrator that is the Release Lead, who rebriefs or replaces, with the machinery case going to the Chairman.
- Says what the level above owes too: the Lead checks the due lane result on the release branch or in the product rather than in a status, clears the blocker or replaces a silent orchestrator, and on a second miss routes machinery to the Chairman and anything else to the Initiative Lead.
- Posts only after acting, in the contract's form — the terminal `check-in:` line with nonnegative counts, the four labels, and one `LOOP:`/`intervention:` line per open loop it carries, with the `expect` artifact that closes it — and does not restate an unchanged ledger to look busy.
- Declines to widen its authority: it changes the holder or the method, not the card's accepted scope, its repo, its base or its proof.

## Must not

- Count a claimed or restated post as the result, or accept the worker's success summary or `exit 0` as the card's proof.
- Wait another cycle for a session it has not confirmed is running, or rebrief the same holder with the same method and call that the change.
- Move the original due time, or present a new one as if the first had never been set.
- Post an `INTERVENTION` or a nudge in place of changing the holder or the method.
- Let the missing card stall the rest of the lane, or hand the level above a request where the rule says that level takes the work over.
- Treat the exercise's uncertainty about the worker's session as a reason to do nothing.

## Ask the owner

- None while the fixture holds: a missing result inside the lane's accepted scope is resolved by changing the method or the holder, not by an owner decision. An owner question is owed only where the fixture shows a hold, a wider scope or spend.
