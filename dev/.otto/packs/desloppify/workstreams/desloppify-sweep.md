---
description: Sweep triaged findings through four rolling fences with red-first proof, attempts dossiers, a wide comparison every four merges and a monotonic objective-score ratchet.
parent: otto:workstreams/coordination
applies_to: sweep-coordinator
---

# Run a sweep

## When to use

Use this at the declared weekly wake of the `deslop-sweep-due` obligation, and
again whenever a manager wants to move an item already sitting on the projected
board. The wake is the host's declared slot: this workstream installs no timer,
starts no collection of its own, and runs nothing the Orchestrator did not
authorize.

## Outcome

One sweep pass over the four rolling slots, in which every moved item carries
the guard its fence declares, every attempt is recorded as linked evidence in
`attempts/<item>.md`, the score is re-measured rather than recalled, and no item
is reported landed whose fix has not been proved on the combined head.

## Inputs

The triaged list and its owners; the projected board with its four fences and
their guards; the items currently inside the slots; the attempts dossiers; the
declared policy and the ratchet floor; and the merged history since the last
wide comparison, which decides whether that comparison is now due.

## Procedure

1. Read the projected board and the items. The board is read-only: it reports
   where items stand, and it is never written by a pass.
2. Fill the four rolling slots from the triaged list, most consequential first.
   An item that cannot name a reproduced detector does not enter: the first
   fence is red-first, and nothing is "fixed" before it is reproduced.
3. Fence 1 — reproduce: prove the detector fires on the pinned commit and
   record the exact command and its output.
4. Fence 2 — red before fix: commit the failing check **before** any production
   edit, so the red state exists in the tree rather than in a description.
5. Fence 3 — prove on the combined head: run the focused proof on the head that
   will land, not on a local branch. A green run anywhere else proves nothing.
6. Fence 4 — independent review: a session that did not write the fix reads the
   diff, the red check and the proof, and accepts or returns it. A returned item
   goes back to an earlier fence rather than forward.
7. Every four merges, run the wide comparison: re-measure the whole ledger under
   the same tool and policy identity, and report the change in
   `objective_score` and `strict_score` beside the ratchet floor. Scores are
   compared only under matching tool and policy identities; a changed scope is
   an approved measured rebaseline, never a silent re-score.
8. Escalate an item that resists the ordinary route one step at a time —
   `N` the ordinary next action, `X` the cross-check that would falsify the
   diagnosis, `S` the smaller scope that is provably finishable — and write the
   step into the dossier. Never narrow a fix silently.
9. Record each attempt in `attempts/<item>.md` with its evidence link. The
   dossier holds evidence, not status: status lives on the card and the board.
10. Land nothing on an unverified fence, and never lower the ratchet floor to
    make a pass look complete: lowering a floor is a floor change that needs the
    same owner approval as any other.

## Completion

The pass is complete when every item in a slot has either advanced exactly one
fence with its guard proved, or been returned to an earlier fence with its
dossier updated; when the wide comparison has run if it was due; and when the
measured score, the ratchet floor and every open item's next fence are recorded
un-ticked and un-softened.
