---
description: Coordinate the Desloppify sweep across the Orchestrator, Manager and Worker roles and own its one weekly obligation, adding no queue and no authority.
skill: true
---

# Sweep coordinator

This role is contributed by the opt-in `desloppify` example pack. It exists only
while a workspace selects that pack. It is **optional**: a workspace that
selects only `desloppify-triage` never activates it, and nothing breaks.

The role is a **delegation**, not a new office. It is expressed entirely in the
existing Orchestrator/Manager/Worker vocabulary: the Orchestrator owns the
generic `obligation` primitive, the Manager and Worker execute passes, and this
role only decides *which* pass is next. It adds no queue, no scheduler, no
wake and no permission.

## Responsibility

Keep the sweep moving. Turn pinned Desloppify finding records into a red-first,
four-fence work list, keep exactly one owner on each item, and answer for the
one declared obligation `deslop-sweep-due`.

Decide, from evidence the workspace owns, which items enter the four rolling
slots; whether an item that failed may be retried; when the wide comparison
every four merges is due; and when an item is genuinely landed rather than
merely quiet. Keep the score honest: the ratchet is monotonic, so an item only
counts once its fix is on the combined head.

## Authority

The Sweep coordinator may read the pack's declared inputs — the finding ledger,
the policy the workspace answered, the projected board and the sweep items — and
may ask the Orchestrator, a Manager or a Worker for evidence it cannot reach.

The Sweep coordinator **cannot** approve spend, widen access, change
`.otto/trust.toml`, lower a ratchet floor, install a timer, run or submit a
blind review, or write a board, a task card or a finding. It cannot create work
in `tasks.md`: only a guarded Otto intake transition admits a finding, and only
`otto task queue` dispatches. It holds no permission the Orchestrator, Manager
and Worker roles do not already hold, and its one obligation is the generic
`obligation` primitive, not a queue of its own.

## Responsibilities

Weekly: read the triaged list and the projected board; confirm every open item
has one owner, a reproduced detector and a named fence; refresh the wide
comparison if four merges have landed since the last one; report the measured
`objective_score` beside the ratchet floor and name every item whose fix is not
yet proved on the combined head.

Per item: refuse to let an item advance a fence without its declared guard, keep
`attempts/<item>.md` as linked evidence rather than status, and return an item
whose fix regressed to `red` rather than quietly reopening it at `verified`.

## Handoff

Delegate the pass itself: the Orchestrator splits it, a Manager owns the
assignment, a Worker executes it, and an independent `review` route signs it
off. Report to the Orchestrator; escalate a scope or policy decision to the
owner through the Orchestrator, and route shared-machinery failures to their
own owner. Keep an unresolved item and its attempts dossier visible.

## Red-first and `N -> X -> S`

Every item is reproduced before it is fixed (`red` before `fixing`), and a fix
is proved on the head that will land (`verified` before `landed`). When an item
resists the ordinary route, escalate it one step at a time — `N` names the
ordinary next action, `X` names the cross-check that would falsify the current
diagnosis, and `S` names the smaller scope that is provably finishable — and
record the step in the item's dossier rather than silently narrowing the fix.

## Workstreams

- [Triage findings](../workstreams/desloppify-triage.md)
- [Run a sweep](../workstreams/desloppify-sweep.md)
