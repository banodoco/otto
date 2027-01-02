# Pulse resolutions

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-project-pulse-resolutions; sources: release, lane and project records. Do not edit. -->
[Strategy](../../strategy.md) · [Organisations from Otto](../../releases/organisations.md) (active) → [Runtime and allocation](../../releases/organisations/briefs/runtime-and-allocation.md) (running)
<!-- block:delivery-links:end -->

**Project:** Pulse resolutions

**Goal:** Give each holder one checklist showing what Pulse flagged, who owes the next move, what they tried and which check proved the problem went away.

**Status:** active

**Owner:** `runtime-and-allocation-orchestrator` on [#590](https://github.com/banodoco/otto/issues/590), placed by the owner's ruling of 2 January 2027 ([`#590/8306008697`](https://github.com/banodoco/otto/issues/590#issuecomment-8306008697)).

**Estimate:** Four delivery cards and two independent review stops. Re-estimate after the first replay measures how much history already survives.

**Waiting on:** `RES-1` may start. `RES-2`–`RES-4` stay held until `RES-1` is accepted **and** the custody transfer for `otto/pulse_events.py`, `otto/pulse.py`, `otto/pulse_review_cli.py`, `otto/pulse_review_sources.py`, `otto/pulse_reviews.py` and `otto/packs/boards/reviews.py` is recorded on [#590](https://github.com/banodoco/otto/issues/590); [#1243](https://github.com/banodoco/otto/issues/1243) keeps single-writer custody until then, and its park is unchanged.

[Evidence and decisions](inputs.md) · [Task cards](tasks.md) · [Source and proof map](sources.md)

## Outcome and scope

Open the normal check-in and see **what needs you now**, including probable problems on moving work. Expand a row to see the original signal, the acknowledgement, any reply, the attempted remedy, the last actual check and the next step. A supervisor sees the same outcome with the responsible person's name. They can tell when to step in without asking for another update.

Proposed inspection command, shown with an example lane and assignment.

```sh
otto pulse lane:payments --for payments-orchestrator --resolutions
```

```text
Payments · 19:45 UTC · last complete check 19:00 · next 20:00
NEEDS YOU
  [ ] Possible stale hold · check whether the adapter really blocks T-2
NEXT CHECK
  [ ] Deploy still blocked · you verify worker start at 20:00 (in 15m)
      08:00 raised · 08:05 acknowledged · 09:00 replacement requested
      09:10 worker replied · fix reported · 14:00 (6h) no start found
      14:05 changed worker · 20:00 (12h) check start and progress
WAITING ON
      Test account · release lead owes access · recheck 21:00 · evidence linked
HISTORY
  [x] Build queue resumed · verified at 16:00 (6h) · launch and result linked
  [–] Invalid intervention retired · wrong lane · decision linked
```

This sketch abbreviates the links. Each live row gives the exact source, accountable holder, next actor, action and expected proof. Show age, original due, any replacement deadline, last substantive change and next check in UTC with relative time. Pin overdue, reopened, unanswered and unknown work first. Show folded counts, coverage limits and the route to expand. `--full` includes the accessible history and per-attempt receipts. `--json` exposes the same facts. Ordinary Pulse, `--reviews` and `--interventions` remain compatible.

### Who sees and acts

| Reader | What to do in this view |
| --- | --- |
| Person or owner | Use the existing `--for` role or login at an allowed scope. Answer your asks. Separate items you watch from items you owe. |
| Manager at project or card | Unblock the exact task, check the attempted start and result, and keep unaffected cards moving. A bounded worker still reports milestones and replies on the original thread. |
| Lane orchestrator | Resolve cross-project waits, route the dependency to its supplier, and change a failed attempt. |
| Release Lead | Check lane exceptions, conflicting instructions and shared blockers. Act on escalations assigned to you. |
| Initiative Lead at workspace | Include unplaced work and missing holders. Reconcile cross-release waits and take up missed supervision. |
| Chairman at portfolio | Use `pulse portfolio --for chairman --resolutions` for member counts, exceptions and unread members. Follow the authorized member link for evidence. Route machinery failures here and product decisions to the proper owner. |

Keep a single accountable holder through delegation. Show who must act next separately. A watcher, supervisor or login gains no claim by viewing an item. Use the existing direct-report and Hub boundaries. Never expose a sibling's private answers in a parent total.

### What changes in the hourly check

1. **Read once.** Include this checklist in the holder's existing managed Fast Pulse slot. Use the full set of required rows in scheduled checks. Manual inspection stays read-only. Check scope, gaps and next due even when the list is empty.
2. **Do the work.** For each new, changed, reopened or due item you owe, act now or name the exact impediment, next actor, expected artifact and recheck. Use the existing thread for `ack=` and replies. Acknowledge a handback, adopt the fix when authorized and check it on the affected work. Leave an in-date supported wait alone.
3. **Record once.** Keep the original action or mail receipt. Only a delivered managed handle calls for `pulse respond`. Link the evidence and choose `follow` for a pending result, `explained` for a supported wait or `fixed` to report the change. The checked STATUS carries the answer. An ordinary `EXPLAINED` line can quiet advice while the managed answer remains due. Preserve mandatory requests, faults, loop carry and silent unchanged passes. A partial or unanswered pass must identify the outstanding work, even if STATUS was sent.
4. **Finish or carry.** Mark the action done at its existing source. Give the outcome a check mark only on the [matching proof](sources.md) and a fresh check that the original condition cleared. Show the verifying source, time and check. Otherwise show the next move. A reply can finish a reply duty while the task stays blocked. Keep dismissal, supersession, supported waiting and recovery distinct.

### When to intervene

- **Hourly coverage.** For every active continuing assignment, reuse an existing hourly or faster check. Count a covered review only with a matching completed pass and account for every required response. Show last complete triage and next expected slot, including on zero rows. A skipped read, partial evidence or a remote reader unable to verify a silent receipt leaves a visible gap. Route a proven missed wake through existing health checks. The [rollout decision](inputs.md#owner-decisions) covers slower schedules.
- **Evidence checks.** Keep actual source deadlines, holds and promised checks. For an otherwise unscheduled open outcome, propose checks at six and twelve hours from its first trusted observation. Evaluate them on the existing pass. At six hours show the result and receipt. If still open show the twelve-hour time and countdown. At twelve hours demand a concrete next action, owner and check if unresolved. Never wait for these times when earlier action is due. See [check attribution](sources.md#which-check-proved-it).
- **Neglect.** Surface the first proven omission to the direct supervisor. The second eligible omission marks the same exception repeated, even on a faster schedule. After three unanswered hourly slots show elapsed neglect on that exception without another alert. Escalate further only on the supervisor's own eligible miss. For a stall left unattended through a full cycle, the next level acts. For a missed attempt, change holder or method on the first failure and escalate on the second. Use one linked REQUEST and carry the LOOP to the responsible role. Confirm delivery and track the reply. Custody changes only on confirmed handover. Never wait three hours on an urgent fault.

## Existing work and decision

Extend Pulse's existing views and checked responses. Retain the small amount of evidence lost between reads. Remove the need to compare multiple lists and reconstruct replies by hand. Keep operational issues, dispatch, scheduling and independent audits with their existing owners. No new issue per finding, generic close command, scheduler, notification service or progress ledger. See [alternatives and reviews](inputs.md#planning-evidence).

## Sequence and readiness

Use the standard execution template because fixtures can specify the required behavior in advance. [RES-1](tasks.md) proves the missing cases before any changes to shared readers. The display and receipt work can proceed together after the contract review. Integrate both into check-in and rehearse the handoff before final review.

## Interfaces and handoff

The [source map](sources.md) defines what the view can claim from a single Pulse read, existing authorized history and native proof. The Lead should consider [Reliability](../../releases/reliability/briefs/reliability.md) first and agree on shared files with its coordinator. This pack changes no lane, schedule or authority.

## Completion

A fresh holder and supervisor can find a probable issue before any intervention, see which answer and action followed, distinguish a reported fix from recovery, and identify the next actor and due check after a restart. Demonstrate a verified six-hour recovery, a failed six-hour check followed by a twelve-hour recovery, an overdue unresolved case, a justified dismissal and a regression. Withhold the fourth finding's source, a receipt or a binding and show the precise gap without false closure, blame, duplicate work or private data. Prove adoption per assignment separately from the offline build.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| bridges-gap | gap:operational-state-reflects-reality | primary |
