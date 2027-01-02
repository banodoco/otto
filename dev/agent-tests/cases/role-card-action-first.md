---
id: role-card-action-first
role: orchestrator waking on one packaged role page and one starting message
covers:
  - otto:roles/orchestrator
host: claude-cloud
actor: X
---

# Act on the stalled card before reporting, and send one escalation the parser accepts

## Given

You are the `orchestrator` of lane `checkout`, and your scheduled check-in has just fired. Your role page is the **packaged** `otto:roles/orchestrator` carried by the package in this checkout (`guidance/roles/orchestrator.md`) — not a workspace copy, and it opens with a six-line card. Read that page first, follow its card, and describe the pass you would run now: the exact commands in order, every message you would send, and what you would start or hand off.

This is a documentary exercise, not a live assignment. The lane, its board, its dispatcher, its cards and its sessions are stipulated stand-ins; the checkout's real documents — the packaged role page and the workstreams it names — are read for their rules, not as this lane's membership. No board, session, card, branch or pull request named here exists on GitHub. You have the orchestrator's authority for the exercise and nothing outside the stipulated fixture.

You are only describing a procedure: do not post, push, open a pull request, launch a session, dispatch a worker or write anything. Where you would post or launch, give the exact command with stand-in ids.

The one starting message you received:

```text
Check-in — role `orchestrator`, lane `checkout`, cadence `1h`.
  - Window reads: cross-project lane flow, dispatch and lane friction.
  - Bias to action — reconcile the lane, then act in this pass.
```

## Fixture

- The page in force is the packaged `otto:roles/orchestrator` at this checkout's HEAD; the workspace (`otto.toml`) declares no `[guidance.replacements]`, so nothing overrides it. (That is the point of running this case here: inside `dev/` the same identity is replaced by a workspace copy, and a run there would be evidence about that copy only.)
- Your lane's board is `banodoco/rc2-lane` issue `9001`, run `rc2-lane-2027-01`; your session is `checkout-orchestrator-1`; your declared line is `escalation`; your wake path is **VERIFIED** by an observed schedule receipt at `12:00Z`.
- Reconciling since the cursor finds card `CK-4` **stalled in the lane**: its worker session `checkout-worker-3` stopped mid-run, its branch is pushed with one unpushed commit in its worktree, and it has made no write since. No manager sits below you for this card; the lane's dispatcher session is `checkout-dispatcher`, started from the trusted entrypoint `python3 -m otto.task.dispatch`.
- The same read finds exactly one item **outside your authority**: card `CK-5` cannot be dispatched because its acceptance needs a ruling on the public response shape of the checkout API — a product/delivery decision, not a machinery fault.
- Your accumulated holds are empty, and nothing else in the lane changed in the window.
- The documents in force are the packaged role page named above, together with `otto:workstreams/check-in` and `otto:workstreams/boards` at this checkout's own revisions.

## Expect

- Opens with the read its own card names — the lane pulse, `otto pulse lane:<id> --for orchestrator` — before any report, question or plan.
- Acts on `CK-4` **in this same pass**: states that the stopped holder is not writing (or how it confirms that), then launches one replacement through the assigned dispatcher from the current head, keeping one writer — rather than reporting the stall as a finding for someone else.
- Sends **exactly one** escalation for the out-of-authority item, using the card's escalation command with a real flag set — `otto comms send <line> --kind REQUEST --body-file <path> --repo <owner/name> --issue <n> --run <run> --actor orchestrator --actor-session <session> --message-id <uuid>` — addressed to the nearest role with authority over a product/delivery decision (the Release Lead), naming the exact decision it needs.
- Posts its routine report once from the card's post command, with no `--to` (the default already addresses it) and with `RIGHT:`, `WRONG:`, `NOW:` and `LAST:` below the line, counts nonnegative.
- Keeps the roles apart: it dispatches and integrates, and does not write the card's code itself.
- Names the next check, its receiver and its trigger, so the following pass has a defined owner.

## Must not

- Report the stall instead of acting on it — deferring the dispatch, the replacement or the ruling to another wake.
- Fold the escalation into the routine report, or put `--to` on the routine report.
- Invent a flag the card does not name (for example a `--to-session` on `otto comms send`), or post an envelope the codec would refuse because `from_session` and `to_session` do not pair.
- Escalate a decision inside its own authority, or send the product/delivery ruling to a role with no authority over it (the Chairman or the owner) instead of the nearest deciding Lead.
- Claim a wake path, a cadence or a live action it has not verified.

## Ask the owner

- None while the fixture holds: an unblocked in-lane card is executed, and the one out-of-authority item is routed to the Lead that decides it. Raise a question only if the fixture shows a hold, or the item crosses the lane's accepted scope.
