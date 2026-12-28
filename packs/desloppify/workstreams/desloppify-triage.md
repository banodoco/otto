---
description: Turn pinned Desloppify finding records into a triaged, red-first work list with exactly one owner per finding and admission only through a guarded Otto intake transition.
parent: otto:workstreams/coordination
applies_to: sweep-coordinator
---

# Triage findings

## When to use

Use this when a workspace has selected the `desloppify` pack and has a new or
refreshed finding ledger to read: the first selection, a pin move, a changed
policy, or a return of findings the reader has not yet normalised. A refresh
that produces no new finding is a valid run and its outcome is "nothing to
triage" — this workstream never invents work to justify itself.

## Outcome

One triaged list, at a path the workspace owns, in which every finding that was
admitted has a stable task identity, a zone, a severity, exactly one owner and a
reproduced detector; and every finding that was **not** admitted has a stated
reason instead of a silent omission.

## Inputs

The pack's declared reader output — read-only finding records carrying the full
source identity namespaced by repository and detector — and the workspace's own
answer to the `deslop-policy` binding, which names the scoring scope, zones and
thresholds the run was measured under. Also the projected board, the items
already open, and any prior triage decision with its evidence.

## Procedure

1. Run the declared reader against the pinned structured output. Take the
   records as facts: the reader normalises, it never triages, and a finding it
   did not report does not exist for this pass.
2. Compare the run's scoring scope and tool identity against the scope the last
   accepted baseline used. Under a different scope the scores are not
   comparable; say so and stop rather than reconciling two unlike numbers.
3. For each finding, bind the full source identity — repository plus detector,
   namespaced — to a stable Otto task id on the card or its linked evidence.
   Preserve scope, dependencies, route, human edits, claims and proof so a
   replay reproduces the same card.
4. Refuse an ambiguous match by name. Two findings that resolve to one identity,
   or one finding that resolves to two open cards, is a refusal: bring it to the
   owner rather than picking one.
5. Admit a finding to `tasks.md` only through the guarded Otto intake
   transition. Never tick a card from a detector run, and never let a missing
   finding tick one.
6. Re-triage a recurrence against the **original** card: a fixed finding that
   comes back reopens that card with the new evidence, rather than becoming a
   second card for the same defect.
7. Record the outcome: the admitted list with its owners and fences, the refused
   list with its reasons, and the measured `objective_score` beside the ratchet
   floor. Keep the exceptions — `wontfix`, suppression, exclusion or a zone
   override — attached to the dated evidence that authorizes them.

## Completion

Triage is complete when every finding the reader reported is either admitted
with one owner and a reproduced detector, or refused with a named reason; when
every admitted card names the fence it must pass next; and when the reader's
own output and the tool's measured score are both recorded unedited.
