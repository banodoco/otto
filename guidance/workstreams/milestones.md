---
description: Track material delivery points as declared milestone tables and read readiness on a frozen explicit as-of date.
parent: otto:workstreams/coordination
---

# Milestones

## When to use

A record has significant time-bound outcomes or delivery gates that people and agents must be able to inspect in one place: what is ready, what is waiting, what is blocked, and what is due. Use milestones only for those material delivery points, never as a second task ledger; the owning record's tasks and progress stay authoritative.

## Outcome

Milestones are one declared table on their owning record, read through Otto's located table selector. Readiness is derived from the authored rows, never stored as a second state: a milestone whose prerequisites are all done is **ready**, one with an unfinished prerequisite is **waiting**, and its own declared state otherwise gives **blocked**, **cancelled** or **done**. Due and overdue are judged against an explicit as-of date supplied by the reader, on the one normalized chronological axis Otto uses everywhere else.

## Inputs

The owning record, its declared milestone table (see the [milestone template](../../templates/project/milestones.md)), the workspace's declared state words and categories, and the explicit as-of date or datetime for the reading. There is no wall-clock reading anywhere in this mechanism.

## Procedure

1. **Author one row per material outcome.** Give each milestone a stable key, a human-readable outcome, a type (start, delivery, review, approval, publication or deadline, or the workspace's declared vocabulary), a state word from the declared categories, its due value and its prerequisites. Record completion evidence in the evidence cell or the owning record; evidence never makes a milestone ready by itself.
2. **Name prerequisites exactly.** A bare key names a milestone in the same table; `owner-id:key` names one owned by another record; `kind:owner-id:key` names it by its full typed owner. Unknown, ambiguous and cyclic references are refused at the referring row, so a broken chain fails loudly instead of reading as waiting.
3. **Keep states honest.** Readiness derives only from prerequisites and declared state: a blocked milestone stays blocked even when its prerequisites are done, a cancelled milestone is cancelled, and a cancelled or blocked prerequisite never satisfies a dependent. Readiness is information, not authority — a ready milestone authorizes no work by itself.
4. **Read at a frozen as-of.** Supply the as-of date or zoned datetime with every assessment and generated milestone view. Zoned values compare by absolute instant and date-only values by calendar date on the shared chronological axis, so lexical order can never invert due or overdue. Repeated reading at the same as-of is byte-identical; tomorrow's judgement is a new explicit as-of, not a silent drift.
5. **Leave undated honestly.** Where no date is agreed, write the declared unset word (for example `TBD`). An undated milestone is discoverable, ordered after dated ones, still derives readiness from its prerequisites and state, and is never due or overdue at any as-of.

## Completion

Every material outcome appears once, unknown references and cycles refuse at their rows, ready, waiting, blocked and cancelled milestones read back exactly from the authored table at the stated as-of, and no readiness or calendar claim rests on the current date unless that date was supplied explicitly.
