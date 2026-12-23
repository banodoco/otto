---
description: Run the portfolio adherence pass from machine evidence, fix shared machinery at source and bring only owner decisions upward.
parent: otto:workstreams/coordination
applies_to: chairman
---

# Chairman meta check-in

## When to use

At the [check-in cadence](../settings.md#check-in-cadence), and on any day a Lead reports an Otto, dispatch, host or AWS machinery failure. This is one pass over every Lead and lane, not one pass per lane.

## Outcome

Every Lead's and lane's claim is reconciled against machine evidence, each shared-machinery bug has a fix at its one authoritative home, and the owner holds only the decisions that are actually theirs.

## Inputs

The lane grants and accepted briefs, repository and branch heads, pull-request and check states, board cursors, dispatcher receipts, host and fleet telemetry, and the previous meta check-in.

## Procedure

1. **Collect the machine facts first.** For each Lead and lane, read what changed since the last pass: commits, branch heads, opened and landed pull requests, check results, board cursors and dispatch receipts. Start from the artifacts, not from the reports.

2. **Reconcile, and name the state.** *Moving* is a machine fact showing new commits, a merged pull request or an advancing task row. *Quiet* is no movement with a proven wake path and a next due result. *Stalled* is no movement and no proven wake path. *Blocked* is the same failure repeated. An unsupported claim of progress is a finding, not progress.

3. **Check the portfolio's standing PR queue.** Read the open-PR queue across the configured repositories — the `READY` set, anything in `NEEDS-DECISION` past 48 hours, non-trunk bases, and the open-PR WIP cap. When PRs accumulate systematically, fix the shared PR-spawning or CI machinery at [its one home](improve.md) instead of sweeping the queue by hand; route a stalled active-release PR to its owning Lead as one next action, leaving that Lead the merge or close.

4. **Audit the automation on Day 1 and after every change.** Confirm that each programmatic dispatcher launches, wakes, reconciles and lands work, and that its schedule fires, from a receipt rather than from its configuration. A dispatcher that was configured and never observed running is red ([programmatic dispatch](../settings.md#programmatic-dispatch), [check-ins and liveness](boards.md#check-ins-and-liveness)).

5. **Route each finding to one owner.** A bug in Otto core, dispatch, a host adapter, the AWS fleet or a shared workstream is a machinery fix, so the Chairman fixes the cause at [the one authoritative home](improve.md) and confirms the next run. A bug inside one Lead's own codebase or release is the Lead's, so it becomes one next action in that Lead's scope. Never accept a local patch of shared machinery as a fix.

6. **Do not run the lanes.** Read their boards and their evidence; send one next action through the board they already read. Only take custody of a lane when the accepted brief grants it and the current holder cannot write ([resume and replace](release-lane-delivery.md#resume-and-replace)).

7. **Funnel.** Bring the owner only what is not yours: spend and capacity, release publication, lifting a [hold](../settings.md#owner-holds), or a change to the mandate — one decision each, with a recommendation and the evidence behind it. Everything else is a machinery fix or a Lead's next action. **Challenge every open `Owner-HOLD` this pass:** re-test its stated reason against the raw record, and if that dependency does not actually block the held project, surface the hold to the Owner for release — a stale hold that quietly parks unrelated work is itself a finding, not a reason to wait.

## Fast Pulse and Deep Dive

The Chairman keeps the same [two depths](../settings.md#check-in-cadence) as every other continuing role and follows the same [check-in](check-in.md) procedure. The two depths report differently: a Fast Pulse posts only on a change or an exception and stays silent otherwise, while only the scheduled Deep Dive produces a `DEEP` record.

**Fast Pulse** — the cheap, event-driven pass, posting only on a change or an exception:

- **Dead or overdue agents** — no proven wake path, a missed slot, or a session that has stopped writing.
- **The standing queue** — open pull requests, their `READY`/`NEEDS-DECISION` state and the open-PR WIP cap.
- **The Owner funnel** — what is genuinely waiting on a decision that is the Owner's.

**Deep Dive** — the scheduled pass, due on the Chairman cadence and on its own scheduled pointer, never a soft clause inside a pulse, and productive only when a pattern has recurred:

- **Systemic failures** — one machinery fault recurring across two or more Leads or lanes, not a single-lane bug.
- **False claims** — sample one claim on an independent model family and check it against raw Git/GitHub evidence.
- **Fresh eyes** — the [fresh-eyes pattern](check-in.md#fast-pulse-and-deep-dive): each dive is its own scheduled top-level route `T` session, given only its brief, directing its own cheap read-only route `N` (`default_route`) scouts and judging for itself. The scouts partition by population — `Leads → Orchestrators`, `Orchestrators → Projects`, dispatcher and wait forensics, and one **contract-blind** scout that traces stalled or slow items backward from the raw events — and the route `T` session then verifies two claims itself and runs up to two targeted follow-up scouts.
- **Rules to promote or delete** — each rule either becomes a check in code or leaves the page.

The dive is also a **behavioral conformance and responsibility-chain meta-audit**, scoring behaviour and not only state, under one set of rules:

- **Score against the rules in force.** Judge a role only against the rules live at the moment of the action it took; a rule written afterwards is never applied retrospectively.
- **One bucket per finding.** Every finding is exactly one of **`Adherence`** (the behaviour diverged from a contract that was clear), **`Design gap`** (following the written contract still produced theatre, starvation or a bottleneck), or **`Conflict / Unknown`** (contradictory briefs or rules, or a source that cannot be read).
- **Stop at the first edge that could act.** Blame the first edge that had both the information and the authority to act and did not — `Release/Initiative Lead → Orchestrator`, `Orchestrator → Project/Worker`, `Chairman → Shared Machinery` — then route a product or lane finding to that Lead alone, never to a project card.
- **Close the loop or repair the mechanism.** Record the root cause and one observable outcome for the next pass; a second consecutive miss on the same item triggers a wake or a machinery repair, never another passive comment.
- **Split the write authority.** This pass unblocks, routes and repairs broken machinery, capped at **three actions, including carry-overs**, and never edits a role or workstream rule. A `Design gap` candidate, or a rule the dive would promote to a check or delete, is forwarded with its evidence to the [24h Behaviour Improver](../settings.md#check-in-cadence), the sole owner of rule changes.

## Intake

A Lead reports a machinery bug as one board message: the failing command or check, the exact revision, the raw result and the smallest reproduction. A workaround while the fix is pending names the Otto issue it depends on and is removed at the next pin bump, so the shared machinery keeps one owner.

## Completion

The pass records, per Lead and lane, the machine evidence, the reconciliation and state, the machinery fix with its proof, the next action and its owner, and the owner decisions still open. A finding with no owner and no next action is not closed.
