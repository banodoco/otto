---
description: The declared Desloppify sweep protocol - red-first checks, N to X to S escalation, four rolling fences, attempts dossiers, a wide comparison every four merges and governed blind reviews.
---

# The Desloppify sweep protocol

Everything on this page is **declared data and guidance**. Nothing here runs
code, adds a queue, installs a timer, grants a permission or spends anything.
The one obligation (`deslop-sweep-due`) is the Orchestrator's generic
`obligation` primitive; the four fences live in `state/board.toml`, which the
declared tool projects read-only and refuses to write.

## The red-first check set

A finding is not "fixed" before it is **reproduced**. The order is fixed:

| Fence | Guard (must already be true before the move) |
| --- | --- |
| `triaged -> red` | `detector-reproduces-on-pinned-commit` |
| `red -> fixing` | `failing-check-committed-before-production-edit` |
| `fixing -> verified` | `focused-proof-green-on-combined-head` |
| `verified -> landed` | `independent-review-accept` |

An unguarded fence is not a fence: the tool refuses a declared board that
carries one, and a pass may not invent a fifth.

## Four rolling slots

The sweep carries four items at a time — one per fence — and the declared tool
refuses a board with more open items than slots. Capacity is a limit, not a
suggestion: when the slots are full the correct action is to land or return an
item, never to raise the number.

## `N -> X -> S` escalation

When an item resists the ordinary route, escalate one step at a time and write
the step into the dossier:

- **`N`** — the ordinary next action, stated as the command a Worker would run.
- **`X`** — the cross-check that would falsify the current diagnosis. If `N`
  keeps failing, the diagnosis is the thing to doubt, not the effort.
- **`S`** — the smaller scope that is provably finishable now. Narrow the item
  explicitly and in writing; never narrow it silently by dropping the awkward
  part.

## `attempts/<item>.md` dossiers

One dossier per item, holding **linked evidence and never status**:

- the exact command that reproduced the finding, and its observed output;
- the red commit, and the proof run on the combined head;
- each attempt with what it changed and what it proved;
- the `N`/`X`/`S` step currently in force, if any.

Status lives on the card and on the projected board; a dossier that restates
status is a second ledger and will drift.

## A wide comparison every four merges

Every four landed merges, re-measure the **whole** ledger under the same tool
identity and the same policy, and report `objective_score` and `strict_score`
beside the ratchet floor. Comparing runs measured under different scopes is not
a comparison, and a changed scope is an approved measured rebaseline rather than
a silent re-score.

## Governed parallel `investigation_batches` blind reviews

Blind reviews are **governed by Otto alone**. A pack declares checks and
declared data; it never declares or runs `run-batches`, `external-start` or
`external-submission`, and `otto packs check` refuses those three operations by
name. Otto's own `review-start` / `review-verdict` lifecycle governs candidate
rounds, reviewer independence and the allowance; `investigation_batches` may run
in parallel only behind that lifecycle.

## The monotonic `objective_score` ratchet

`objective_score` is the zone-weighted share of findings that are resolved, and
it is **monotonic in the ledger**: resolving a finding can only raise it, and a
new open finding can only lower it. The measured baseline for this pack is 84.0,
recorded in `.otto/ratchet.toml` and re-measurable at any time:

```
python3 packs/desloppify/tools/desloppify scan --root packs/desloppify
```

Raising the floor is free. Lowering it is a floor change and needs the same
host-attested owner approval as any other (`pack.ratchet`, scoped to
`desloppify.objective-score:<from>-><to>`).
