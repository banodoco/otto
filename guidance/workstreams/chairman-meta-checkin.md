---
description: Run the portfolio adherence pass from machine evidence, fix shared machinery at source and bring only owner decisions upward.
parent: otto:workstreams/coordination
applies_to: chairman
---

# Chairman meta check-in

This page is the **canonical spec** for the Chairman's scheduled pass. A compact prompt may
carry its own short body, but every question, board, repository, escalation line and
disposition below is answered here — the compact body points at this document and never
restates it.

## When to use

At the [check-in cadence](../settings.md#check-in-cadence), and on any day a Lead reports an Otto, dispatch, host or AWS machinery failure. This is one pass over every Lead and lane, not one pass per lane.

## Outcome

Every Lead's and lane's claim is reconciled against machine evidence, each shared-machinery bug has a fix at its one authoritative home, and the owner holds only the decisions that are actually theirs.

## Inputs

The lane grants and accepted briefs, repository and branch heads, pull-request and check states, board cursors, dispatcher receipts, host and fleet telemetry, and the previous meta check-in.

## Portfolio boards and repositories

The pass reads these boards, in this fixed order:

| Board | Address | What it carries |
| --- | --- | --- |
| Otto Lead board | `github.com/banodoco/otto/issues/174` | Otto releases and machinery |
| Astrid Lead board | `github.com/banodoco/astrid-dev/issues/4341` | R18 |
| Astrid Lead board | `github.com/banodoco/astrid-dev/issues/5140` | R19 |
| Astrid Initiative board | `github.com/banodoco/astrid-dev/issues/5476` | Astrid initiative |
| Astrid Lead board | `github.com/banodoco/astrid-dev/issues/5819` | R20 |
| Portfolio board | `github.com/peteromallet/otto-hub/issues/1` | shared machinery, `TOOL-FAULT`, cross-organisation adherence |
| Deep Dive log | `github.com/peteromallet/otto-hub/issues/4` | the `type: DEEP` records — **Pass 2 only** |
| Owner inbox | `github.com/peteromallet/2nd-Renaissance-Man/issues/1` | what the owner wants to do |

Repositories whose flow is scanned and **never written**: `banodoco/otto`,
`banodoco/astrid-dev`, `banodoco/astrid-agent`, `banodoco/astrid-app`,
`banodoco/astrid-runtime`, `banodoco/VibeComfy`, `banodoco/Steerable-Motion`,
`peteromallet/otto-hub`, `peteromallet/2nd-Renaissance-Man`. Machinery pull requests may
touch `banodoco/otto` and `personal-relay` only. A repository the pass cannot read is
recorded `Conflict / Unknown`, never counted as compliant.

## Scout questions (Q1–Q7)

The pass answers **seven** falsifiable questions, split across three cheap read-only route
`N` scouts. Each answer carries a **number, a timestamp and a link**, or the literal
`UNKNOWN` — never a summary.

**Scout A — machinery.**

- **Q1.** Which enabled schedules have a last due slot without a launch, and what differs
  between desired and live state — and, in the other direction, which schedules launched
  **more than once** for one due slot, or woke a role that had no due slot at all
  (duplicate launches and duplicate wakes, counted from the launch record, never from the
  role's own report)?
- **Q2.** How many broker or canary calls failed in 3h, by error code, and how many lanes
  share the top one?
- **Q4.** For each role, does the declared host match the host of its last real job? Give
  state and lease minutes left, **plus the host's disk headroom** — free space per host, and
  any host whose free space is falling across the window — since a host that fills its disk
  stops waking and looks exactly like a silent role.
- **Q7.** Which `otto` or `personal-relay` pull requests are red, what is the first failing
  check, and which single cause explains the most RED adherence rows?

**Scout B — Leads.**

- **Q3.** How many pull requests became READY versus merged over 3h and 24h? For each Lead,
  what was the last successful write, and what is the oldest green, qualified pull request it
  cannot merge? **Count the drafts too:** a pull request that is **approved but blocked** —
  including one whose only obstacle is a **cancelled CI** run — and any **draft opened after
  its plan was `ACCEPT`ed** belong to the Lead that owns the release, so an approved PR with no
  merge and no recorded reason is the finding this question exists to surface.
- **Q6.** Which `RULING`, `REQUEST` or **`TOOL-FAULT`** has no resulting commit, merge or
  dispatch after two of the recipient's cadences? A `TOOL-FAULT` counts here like any other
  ask: an unanswered fault is an open loop on the sender, and the pass names the sender, the
  route that should have carried it and the missing reply.

**Scout C — lanes.**

- **Q5.** Which roles are silent beyond 2× their own cadence with no live job, and which
  posts are on the wrong board?

`FEED`/`DRAIN` is **computed from Q3**, using the thresholds in
[settings](../settings.md#feeds-and-drains) — never asked as a separate question.

The seven questions are asked whether the pass runs as a Fast Pulse or a Deep Dive; only the
record differs. Every question is scoped to **one fixed window**, and a scout returns partial
results with explicit `UNKNOWN`s rather than a guess.

## Own vs. Peter-only

Read the destination from the decision's **kind**, never from the sender's altitude. There is no proxy seat between them.

| Chairman owns | → Peter only: the five owner-only classes |
| --- | --- |
| Waking silent roles | 1. New spend, capacity and fleet ceilings beyond the single bounded `otto-host-ops` standing grant in the [Chairman role](../roles/chairman.md#authority) |
| One `REQUEST` per Lead | 2. IAM, secrets (Stage-B broker attach included), GitHub App access, Rulesets, `CODEOWNERS` and merge-gate code, and a merge outside the normal review path |
| Machinery pull requests, including the open red ones | 3. Release freeze, cut and publication, and irreversible deletion |
| Schedule and host changes inside caps that need no deploy | 4. A scope cut that changes a user-visible release highlight |
| Commissioning the deploy, restart or converge apply of a merged machinery fix | 5. Mandate and [owner-hold](../settings.md#owner-holds) changes, and tightening or reverting a standing rule |

**This table is the one home of the owner-only classes.** They are the only owner *decisions*; the packaged permission ledger (`otto/permissions.py`) enforces `owner_only` for every actor on `spend.*` and `billing.*` (class 1), `security.*` (2), `publication.*` and `deletion.*` (3) and `flag.*` (5), and the [operating contract](../operating-contract.md#who-decides-what) reserves class 4 and the hold and mandate part of class 5 to the owner, where no ledger action exists. A notification — an outage alert, a stated uncertainty, a Lead's relayed escalation — is never a sixth class, grants nothing and decides nothing. A packaged ledger `go` is a resolver result, not an effective grant: the selected workspace's narrower rule and the bounded actuator actually available always bind, so the Chairman never does what the workspace withholds from it, and never what no separately authorized actuator performs.

**Owning a machinery fix** means commissioning the repair, adopting it through an authorized external mechanism and confirming real recovery, under [the common rule](check-in.md#own-the-outcome-delegate-the-engineering). Owning it grants no new actuator: the Chairman never deploys `personal-relay` itself, and where no authorized mechanism can deploy, restart, start a host or keep a lease, that step is one decision for the owner.

**Escalation format.** Every escalation upward is one block, in this exact field order:

```text
REQUEST id | ask | evidence | undo | reply-by | default-if-silent
```

`undo` is the exact revert (an `otto-ec2` command, a SHA to redeploy, a comment URL to
supersede); a line without an exact `undo` is not an escalation, it is a report. `reply-by`
is a time, never `none`. `default-if-silent` names the safe, reversible action that runs if
nobody answers — silence may select only among already-authorized actions, and never confers
new authority.

## Procedure

1. **Collect the machine facts first.** For each Lead and lane, read what changed since the last pass: commits, branch heads, opened and landed pull requests, check results, board cursors and dispatch receipts. Start from the artifacts, not from the reports. Start with `otto --root <hub> pulse portfolio --for chairman`, which reads every workspace the Hub declares deduplicated in one pass. Run `otto --root <workspace> pulse --for chairman --full` only for a workspace whose stall is folded or `UNREAD`. [Act on what it shows](check-in.md#act-on-what-the-pulse-shows) within step 4's missed-cycle rule. An `INTERVENTION` records one of your three actions; it is not a fourth.

2. **Reconcile, and name the state — from the output delta, not the post.** *Moving* is a machine fact showing new commits, a merged pull request or an advancing task row. *Quiet* is no movement with a proven wake path and a next due result. *Stalled* is no movement and no proven wake path. *Blocked* is the same failure repeated. An unsupported claim of progress is a finding, not progress. **A role that posts on cadence but advances nothing is not alive:** a `STATUS` with `did=0` for **two consecutive cycles reads as `STALLED`**, however punctually it posts — the "silent-but-posting" false liveness a silence metric misses. The one exemption is a lane with a **declared external gate** — for example R20 waiting on the R19 publish — which reads as `QUIET`, and the gate is named when the lane is scored so a real wait is never counted as a stall.

3. **Check the two operational invariants.** **Merged = Scheduled or Parked:** a merged plan PR whose host carries **no schedule** is a finding unless it has an explicit park record — merged work never sits unscheduled without a recorded decision. **Scheduled = Running & Renewed:** a scheduled host that is **stopped**, or **within 4 hours of lease expiry with no renewal**, is a finding — the slot-reserve trap is caught at source. Read both from the schedule binding and the lease clock, never from a report that claims them.

4. **Act on a lane only after its Lead has missed one full cycle.** The Chairman equips the **first Lead with authority**; it does not take the lane. A single quiet tick is never a reason to act, and the one exception is a stall that blocks recovery, where the cycle is the **ceiling**, not a gate — act at once and record why ([Lead-missed-cycle rule](../settings.md#check-in-cadence)).

5. **Check the portfolio's standing PR queue.** Read the open-PR queue across the configured repositories — the `READY` set, anything in `NEEDS-DECISION` past 48 hours, non-trunk bases, and the open-PR WIP cap. When PRs accumulate systematically, fix the shared PR-spawning or CI machinery at [its one home](improve.md) instead of sweeping the queue by hand; route a stalled active-release PR to its owning Lead as one next action, leaving that Lead the merge or close.

6. **Decide flow (`FEED` / `DRAIN`) from Q3.** Straight after the queue read, decide whether each lane is fed or drained, from the [starting thresholds](../settings.md#feeds-and-drains) and the facts the pass just gathered. One open `FLOW` request per Lead at a time, and its reply-by is a time, never `none`. A flow check is exempt from the *"productive only when a pattern has recurred"* clause below: it fires on the state the pass measures, not on a recurrence.

    Send it as a structured `REQUEST`, never a silent `NOTE` — a message the Lead is not asked to answer is not a prompt:

    ```text
    type: REQUEST
    FLOW: FEED|DRAIN | evidence=<runway, slots, drain time, refs> | ask=<choose accepted work, or finish queue first> | reply-by=<time>
    ```

    `evidence` carries the measured runway, the idle approved slots, the drain time and the raw references behind them. `ask` is one of two things and never a ranking: **feed** asks the Lead to choose which accepted, dependency-free pack to start, and **drain** asks it to finish the queue before accepting more. A `FEED` lists the eligible packs **unranked** so the Lead makes the choice ([flow prompts stop at the lane boundary](../roles/chairman.md#authority)); a `DRAIN` is a recommendation the Lead may decline, never a hold. Two limits keep prompts from becoming a reporting tax: **one open `FLOW` request per Lead**, and a **24h cooldown** before re-prompting the same Lead **unless the lane's state flips** (a `FEED` lane that turns `DRAIN`, or the reverse).

7. **Prove the automation on Day 1 and after every change.** Confirm that each programmatic dispatcher launches, wakes, reconciles and lands work, and that its schedule fires, from a receipt rather than from its configuration. A dispatcher that was configured and never observed running is red ([programmatic dispatch](../settings.md#programmatic-dispatch), [check-ins and liveness](boards.md#check-ins-and-liveness)). A **desired-versus-live** diff, an idle **last due slot**, and a **converge drift** surviving two ticks are all red here, not a note — these are Q1 and Q2.

8. **Route each finding to one owner.** A bug in Otto core, dispatch, a host adapter, the AWS fleet or a shared workstream is a machinery fix, so the Chairman has the cause fixed at [the one authoritative home](improve.md) under [the common rule](check-in.md#own-the-outcome-delegate-the-engineering) and confirms the next run. A bug inside one Lead's own codebase or release is the Lead's, so it becomes one next action in that Lead's scope. Never accept a local patch of shared machinery as a fix.

9. **Do not run the lanes.** Read their boards and their evidence; send one next action through the board they already read. Only take custody of a lane when the accepted brief grants it and the current holder cannot write ([resume and replace](release-lane-delivery.md#resume-and-replace)).

10. **Funnel.** Bring the owner only what is not yours — the table above names which is which. The five owner-only classes are **Peter-only**; a merged `personal-relay` SHA that needs deploying, a controller restart, an existing-host start and a lease keepalive are the Chairman's to commission through an authorized external mechanism, and the owner's to decide where none exists; everything else is a machinery fix or a Lead's next action. One decision each, with a recommendation and the evidence behind it. **Challenge every open `Owner-HOLD` this pass:** re-test its stated reason against the raw record, and if that dependency does not actually block the held project, surface the hold to the Owner for release — a stale hold that quietly parks unrelated work is itself a finding, not a reason to wait.

## Fast Pulse and Deep Dive

The Chairman keeps the same [two depths](../settings.md#check-in-cadence) as every other continuing role and follows the same [check-in](check-in.md) procedure. The two depths report differently: a Fast Pulse posts only on a change or an exception and stays silent otherwise, while only the scheduled Deep Dive produces a `DEEP` record.

**Fast Pulse** — the cheap, event-driven pass, posting only on a change or an exception:

- **Dead or overdue agents** — no proven wake path, a missed slot, or a session that has stopped writing.
- **The standing queue** — open pull requests, their `READY`/`NEEDS-DECISION` state and the open-PR WIP cap.
- **The Owner funnel** — what is genuinely waiting on a decision that is the Owner's.

**Deep Dive** — the scheduled pass, due on the packaged check-in cadence for the role (a workspace narrows the default in `otto.toml`), on its own scheduled pointer and never a soft clause inside a pulse, and productive only when a pattern has recurred. The Chairman's own interval is distinct from the Behaviour Improver's own cadence; the two are different obligations with different owners and never a second name for each other:

- **Systemic failures** — one machinery fault recurring across two or more Leads or lanes, not a single-lane bug.
- **False claims** — sample one claim on an independent model family and check it against raw Git/GitHub evidence.
- **Fresh eyes** — the [fresh-eyes pattern](check-in.md#fast-pulse-and-deep-dive): each dive is its own scheduled top-level route `T` session, given only its brief, directing its own cheap read-only route `N` (`default_route`) scouts and judging for itself. The scouts partition by population — **Scout A machinery**, **Scout B Leads**, **Scout C lanes** — and the route `T` session then verifies two claims itself and runs up to two targeted follow-up scouts. The seven questions above are **split across those same three scouts**, and the scouts answer them in **two ordered passes**, never one ([two-pass order](#two-pass-scout-order)).
- **Rules to promote or delete** — each rule either becomes a check in code or leaves the page.

The dive is also a **behavioral conformance and responsibility-chain meta-audit**, scoring behaviour and not only state, under one set of rules:

- **Score against the rules in force.** Judge a role only against the rules live at the moment of the action it took; a rule written afterwards is never applied retrospectively.
- **One bucket per finding.** Every finding is exactly one of **`Adherence`** (the behaviour diverged from a contract that was clear), **`Design gap`** (following the written contract still produced theatre, starvation or a bottleneck), or **`Conflict / Unknown`** (contradictory briefs or rules, or a source that cannot be read).
- **Stop at the first edge that could act — and only on *downward* nudges.** Blame the first edge **below** the pass that had both the information and the authority to act and did not — `Release/Initiative Lead → Orchestrator`, `Orchestrator → Project/Worker`, `Chairman → Shared Machinery` — then route a product or lane finding to that Lead alone, never to a project card. The rule is a downward rule: a skip-level contact arriving at the Chairman is a **read or a ruling**, or at most one equipping `REQUEST` to the first Lead with authority, always copying the level it skipped; it is never a channel that lets the Owner or a Lead command a lane *through* the Chairman, because a skip-level contact moves information and equipment, not silent control ([the Chairman's altitude guardrail](../roles/chairman.md#responsibilities)).
- **Close the loop or repair the mechanism.** Record the root cause and one observable outcome for the next pass; a second consecutive miss on the same item triggers a wake or a machinery repair, never another passive comment. **Two misses on one item means the mechanism changes** — a third nudge is never the answer.
- **Split the write authority.** This pass unblocks, routes and repairs broken machinery, capped at **three actions, including carry-overs**, and never edits a role or workstream rule. A `Design gap` candidate, or a rule the dive would promote to a check or delete, is forwarded with its evidence to the [24h Behaviour Improver](../settings.md#check-in-cadence) — **its own `24h` cadence, not the Chairman's** — the sole owner of rule changes.

### The Deep Dive record's one home

The Chairman writes its `DEEP` records to the **same single declared home** as every other role ([the rule](check-in.md#deep-dive-record)): one `type: DEEP` comment on its **portfolio hub's `"Deep Dive log — <workspace>"` issue**, never scattered onto a role board, posted with `otto comms dive-record` (the address comes from `[boards] deep_dive_log`, and the verb writes nowhere else). A `Design gap` forwarded to the Behaviour Improver, or any escalation, is **not** a second record: it is one `type: REQUEST` sent to the recipient's own board **linking the dive comment**, so the record stays at its one address. Each Deep Dive posts **exactly one** `DEEP` comment carrying `window`, `model`, `dead_roles`, `pattern`, `evidence`, `change made` and `escalation` as `field: value` lines ([check-in](check-in.md#deep-dive-record)).

### Two-pass scout order

The scouts ask the seven questions above as **falsifiable** questions — each one names the fact, the window and the raw source that would settle it, so an answer is `TRUE`, `FALSE` or `UNREADABLE` and never a summary. They answer them in two ordered passes, and the order is the point: **Pass 1 is blind**. A scout that has already read the last `DEEP` record, or a prior ruling on the same lane, will report that prior view back instead of what it just measured, so **no scout opens a past ruling or a prior `DEEP` record during Pass 1**. The provisional facts are written down **before** history is read; the route `T` session enforces this order and a scout that has already consulted history reports that it did.

**Pass 1 — blind raw facts.** Q1–Q7, answered from Git, GitHub, EC2 and board events alone; no past rulings, no prior `DEEP` records, no decision lines. The pass ends by **saving the provisional per-role and per-lane state** — one row per role — which Pass 2 then tests.

**Pass 2 — history overlay.** Only now does a scout open the Deep Dive log, the Git `decision=` lines, and the live portfolio handoff and `PASSIVE-FLAG` ledger, and test the provisional state it saved. The comparison is recorded as changes to the provisional state, never as a rewrite of it. The margins are **max three actions**: wake a silent role; one `REQUEST` to the **first Lead with authority**; one machinery pull request. The Chairman never performs a relay deploy or restart itself; it commissions one through an authorized external mechanism.

A run that opens the Deep Dive log or a prior `DEEP` or decision line before Pass 1 is written is itself a finding.

### Memory without anchoring

The overlay turns each decision line into a checkable disposition, so a ruling written months ago is re-tested rather than obeyed. Read a line's finding from Pass 2 and apply exactly one row:

| Finding on the decision line | Disposition |
| --- | --- |
| `unblock_when` is **`False` before `review_by`** | **Respect it.** The line is doing its job: leave the delay in place and do not re-open it early. |
| `unblock_when` is **now `True`** | **Ask the ruling's authority to release it** — the authority that wrote the line, never the scout — so the release is a recorded ruling rather than a silent expiry. |
| **`review_by` has passed** | **Recheck, and renew only on new evidence.** A passed `review_by` is not itself a release; renew once with the evidence that moved, and a **second renewal goes to the authority** as a keep-or-release decision. |
| **`because` is disproved** | **Reopen even if the trigger is `False`.** A line whose stated reason no longer holds is stale whatever its condition says, and the authority re-rules it. |
| **`Unreadable`** | **Keep it and assign a testable rewrite.** An unreadable trigger is a defect in the line: keep the line live and replace the vague trigger with one naming a PR, check, count or date. |

A **cleared trigger never silently lifts an `owner_only` hold**: where the line is `owner_only`, the Chairman reports the cleared trigger to the Owner and the hold stands until the Owner lifts it ([owner holds](../settings.md#owner-holds)).

**A routine `review_by` recheck is logged in the `DEEP` comment, never as a Git edit.** Applying a row above — respecting the line, rechecking a passed `review_by`, keeping an unreadable one live — is recorded **inside the dive's single `DEEP` comment** at its one home ([the rule](check-in.md#deep-dive-record)); the Git `decision=` line is edited **only when the ruling or one of its dates actually changes** (a release, a renewed `review_by`, a superseding line). Re-touching the line on every recheck churns pull requests for no state change: a recheck that leaves the ruling and its dates intact is a `DEEP` finding, not a commit ([the one-line decision](coordination.md#the-one-line-decision)).

## Intake

A Lead reports a machinery bug as one board message: the failing command or check, the exact revision, the raw result and the smallest reproduction. A workaround while the fix is pending names the Otto issue it depends on and is removed at the next pin bump, so the shared machinery keeps one owner.

## Completion

The pass records, per Lead and lane, the machine evidence, the reconciliation and state, the machinery fix with its proof, the next action and its owner, and the owner decisions still open. A finding with no owner and no next action is not closed.
