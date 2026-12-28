---
description: The declared projection of card and claim state over the four rolling fences, read-only by construction and never a writable tracker.
---

# The deslop-board view

This is the `views.deslop-board` contribution. It **projects** card and claim
state — which item is in which fence, how many rolling slots are free, and what
guard the next move needs. It is a rendering of facts other surfaces own, not a
second place where those facts live.

## What it projects

- the four rolling fences and the guard each one requires
  (`state/board.toml`, this pack's own declaration);
- the declared statuses, in order, with exactly one terminal status `landed`;
- the items currently inside the slots, and the free-slot count;
- nothing else. No priority, no owner assignment, no score and no claim.

## Why it is not a tracker

A writable board is a second ledger: two places record one fact, and they drift.
So the pack declares `writable = false`, and the declared tool **refuses** a
board that does not, refuses a fence with no guard, refuses a progression that
is not one contiguous guarded chain, and refuses more open items than there are
rolling slots. Those four refusals are the whole contract of the view.

## Where the real state lives

Status lives on the card and on the sweep item; claim state lives on the
assignment; proof lives in the attempt dossier (`attempts/<item>.md`) and in the
guarded transition that admitted the move. The view only reads them.

## What it must never do

- Never write, tick or advance anything — not even to "fix" a stale projection.
- Never invent a fifth fence or a second terminal status.
- Never carry an item past a fence whose guard has not been proved.
- Never show a score without the policy identity it was measured under.
