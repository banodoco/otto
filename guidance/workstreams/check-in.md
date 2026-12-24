---
description: Reconcile active assignments and report progress at the agreed cadence or milestone.
parent: otto:workstreams/coordination
applies_to: chairman, leader, orchestrator, manager, worker
---

# Check in

## When to use

At an authorized continuing role's scheduled check-in, or a worker's handoff milestone; check the board on resume and before waiting.

## Outcome

The next action, actual blocker, evidence, and cursor are visible to the accountable receiver. Continuing roles have a proven wake path or an explicit manual receiver.

## Inputs

The accepted run, board, previous cursor and status, current task/branch evidence, [cadence](../settings.md#check-in-cadence), [status size](../settings.md#status-size), and actual host capabilities.

## Procedure

Read by [cursor](boards.md#read-by-cursor), reconcile active work against canonical records and the last report, then [report by role](#report-by-role). For continuing roles [prove resume](#prove-resume); use [hand over](hand-over.md) when custody changes. Continue independently authorized work when a decision blocks another path.

## Completion

The addressed STATUS or milestone names what changed, next action, blockers and cursor, with no claimed wake or progress unsupported by evidence.

## Report by role

Leads, orchestrators, managers and the [Chairman](../roles/chairman.md) post one STATUS on their own board at their [check-in cadence](../settings.md#check-in-cadence) when something changed, within the [status size](../settings.md#status-size); an unchanged Fast Pulse posts nothing. It lists what was acted on since the last update, replacing standalone ACKs. Packets and bounded workers post only milestones: early STATUS, READY-*, BLOCKED and DONE as applicable to their assignment. Post each message once under [routing](coordination.md#message-routing). For packet status fields follow [boards](boards.md#check-ins-and-liveness). The Chairman's own board carries its flow decisions and machinery findings, not a lane's delivery; the [meta check-in](chairman-meta-checkin.md) is the pass, this report is its record.

## The check-in line

Every role writes **one** machine-readable line at the top of the message body; the outer envelope (`run`, `message_id`, `from`, `to`, `type`, `reply_to`) is unchanged:

```text
check-in: ok | slot=timeline-fit@2026-12-22T18:10Z | did=3 | blocked=1 | ack=7889332493,7889332501 | next=2026-12-22T19:10Z
```

- **state** — `ok` (progress), `idle` (healthy, nothing changed), `blocked` or `failed`.
- **slot** — the obligation it answers; a worker names its `job:<id>`.
- **did** / **blocked** — counts, and zero is a valid answer.
- **ack** — every ask it handled, comma-separated, or `none`.
- **next** — when it will next report, or `none` when finished.

**Liveness is the output delta, never the post.** `did` is the delta since the last report, so a role that posts on cadence but advances nothing is **not** alive: a `STATUS` with `did=0` for **two consecutive cycles reads as `STALLED`**, however tidy the posts are. `idle` is honest only for a genuinely unchanged pass; repeating `did=0` is not. The one exemption is a lane with a **declared external gate** — for example R20 waiting on the R19 publish — which is `QUIET` by contract: the gate is named in the line, so a real wait is neither scored as a stall nor used to excuse one. A reader (the Chairman's [meta check-in](#report-by-role)) counts the delta, never the number of comments.

**Two operational invariants ride on the same line.** **Merged = Scheduled or Parked** — a merged plan PR whose host carries no schedule is a finding until it has an explicit **park record**; merged work is never left unscheduled without a recorded decision. **Scheduled = Running & Renewed** — a scheduled host that is stopped, or **within 30 minutes of lease expiry with no renewal**, is a finding; a host held but not running is the slot-reserve trap, caught at source rather than after the expiry. Both read from the schedule binding and the lease clock, never from a report that claims them.

It is a plain field, not an `@` marker: `@line` and `@interrupt` are values the system writes, this one is written by the sender, and an `@word` in a GitHub comment can notify a real user. It goes at the **top of the body**, never in the header, where the parser rejects it as an unknown field. `next` becomes the next slot, capped at the role's cadence, so a role with no cron row still promises its next report; `next=none` is refused while its assignment is still active. Below the line, [what each role adds](#report-by-role) and the existing `DEEP` and `PASSIVE-FLAG` records are unchanged, and the line is the one the relay reads, so the board copy and the `omp-send` copy parse identically. A pulse with nothing changed posts no board message but still sends the line (`idle`) as its own `omp-send`, so "alive with nothing to say" looks different from "dead". This is the only home of the line and its grammar.

### The subagent block

A wake that farmed work out lists **every subagent it launched**, so a sibling that silently ran on the wrong model is visible on the board and not only in a host log. Write one line per subagent directly below the `check-in:` line:

```text
subagents: 2
- role=scout check=ok route=N observed=<provider>/<model>
- role=reviewer check=ok route=N observed=<provider>/<model>
```

A wake that launched no subagent writes `subagents: 0` and no bullets — an unstated list is never read as "none". The fields are the ones the wake record carries in `otto/adherence.py` (its `Subagent` record, schema `adherence/1`): `role` is the subagent's name, `route` is the model route it was **required** to run on, `observed` is the provider/model read from that subagent's own session file, and `check` is the verdict of comparing the two — one of `ok`, `mismatch` or `unknown`. **Only `ok` passes:** a `mismatch`, or an `unknown` whose session file could not be read, makes the wake record read `RED`, so the same failure that turns the record red is what the board shows. A subagent line that omits `observed`, or names no `route`, is itself a failure rather than a blank field.

### Handoff — the relay launch fix (P4-5a / P4-7a)

This block is the **Otto-repo half** of "make Personal Relay launch a new role with the right model, the right brief and working GitHub access, or refuse to start". The host-side half — the wake prelude syncing `task`/`smol`/`slow`/`designer` from `model-routing.yaml` and refusing to start when a role does not resolve — stays with the Chairman. The two controller cards **consume this schema**: a migrated schedule's wake record (`P4-5a`'s `otto/controller/**`, `P4-7a`'s relay migration) must list its subagents with the same `check` and `observed` fields, and `P4-7a`'s deletion of the overlapping relay reimplementations must not drop the check.

## Fast Pulse and Deep Dive

Two depths govern every continuing role; their intervals and the four override sources live in one place, [settings](../settings.md#check-in-cadence). Each depth acts in its pass, but only an unchanged Fast Pulse stays silent: every completed scheduled Deep Dive produces one `DEEP` record, including when it finds no recurring pattern or corrective action, since a missing `DEEP` record is itself a finding.

A **Fast Pulse** is cheap and event-driven: it reads only what changed since the last cursor, acts on anything unblocked inside its authority in that same pass, and **posts nothing when nothing changed** — a pulse with no delta is never a re-summary dressed as STATUS.

A **Deep Dive** is a fresh, independent look at the level below, run only when its cadence makes it due and on its **own scheduled pointer or trigger**, never a soft clause buried inside a pulse, so it fires on schedule and is never skipped by a busy pulse tick.

### Deep Dive — the fresh-eyes pattern

- **Fresh top-level session.** Launch a fresh, read-only route `T` session given **only its structured brief** — its scope and its operational boards, rendered by `otto comms dive-brief --pass 1`. The brief **carries no prior `DEEP` records and no curated summary**: the audited role prepares no dossier, and a summary would pass that role's blind spots straight through. The workspace **Deep Dive log** is named in the brief as a **"Pass 2 only"** link — never opened in Pass 1, and `--pass 1` refuses the log address outright — and Pass 1 skips any older dive comments still sitting on its operational boards.
- **Two passes, raw facts before history.** The dive reads in two ordered passes so the record it is auditing cannot anchor it: **Pass 1 collects the blind raw facts from the scope and operational boards alone and writes them down**, and **only in Pass 2 does the session open the workspace Deep Dive log — the prior `DEEP` records — and the decision lines**. A dive that opens the Deep Dive log first is not independent — it reports the previous view back as if it had measured it — so the provisional facts are saved before any history is opened, and the [Chairman meta check-in](chairman-meta-checkin.md#two-pass-scout-order) carries its seven scout questions (Q1–Q7) in that order.
- **It investigates for itself.** The route `T` session decides what to look at, selects and directs its own cheap, read-only route `N` (`default_route`) `scout` helpers to map the lay of the land, follows anomalies on its own, and makes its own calls. It never grades the audited role inline from that role's own session.
- **Verify and record.** After Pass 1's provisional facts are saved and Pass 2 has overlaid the history, it verifies **one random claim** against the raw Git/GitHub record before accepting the rest, posts one `DEEP` record to [its declared home](#deep-dive-record) in the fixed format below, and escalates only the one decision that is not its own.

### Fast Pulse and Deep Dive by role

Every continuing role reads the same two depths; only its window differs. No interval is repeated here — read it from [settings](../settings.md#check-in-cadence).

**Orchestrator** — the lane's cross-project flow:

- Fast Pulse: reconcile lane flow, dispatch and lane friction on a real wake, act on a stalled card in the same pass, and post nothing if nothing moved.
- Deep Dive: dive the project managers below you — read their `DEEP` records, verify one random claim against raw evidence, and name the structural cause of any recurring lane friction.

**Release Lead** — one release's lanes:

- Fast Pulse: reconcile lane handoffs, base drift and failing CI on a real wake, act in the same pass, and post nothing if nothing moved.
- Deep Dive: dive the lanes below you — read their `DEEP` records, verify one random claim against raw evidence, and name the structural cause of any cross-lane bottleneck.

**Initiative Lead** — the workspace, above one or more Release Leads:

- Fast Pulse: reconcile release and workspace throughput on a real wake, act in the same pass, and post nothing if nothing moved.
- Deep Dive: dive the Release Leads below you — read their `DEEP` records, verify one random claim against raw evidence, and name the structural cause of any cross-release conflict.

**Chairman** — the portfolio, above every Lead:

- Fast Pulse (`3h`): dead roles, machinery faults and `FEED`/`DRAIN`; **act on a lane only after its Lead has missed one full cycle** — the cycle is the gate, except where a stall blocks recovery, where one cycle is the ceiling ([Lead-missed-cycle rule](../settings.md#check-in-cadence)).
- Deep Dive (`24h`): the systemic cross-org pass, scoring conformance and the responsibility chain from machine evidence ([Chairman meta check-in](chairman-meta-checkin.md#fast-pulse-and-deep-dive)).

## Cascade and honesty

Each level reads only the `DEEP` records of the level below it, never a verbal roll-up, and re-derives the level above from raw machine evidence: on every dive, pick **one random claim** and check it against the raw Git/GitHub record. A claim that does not survive is a finding, not progress, and the level that reported it corrects its `DEEP` record at its one authoritative home.

## Deep Dive record

Every Deep Dive posts **exactly one `type: DEEP` comment** to the workspace's open **`"Deep Dive log — <workspace>"` issue** — its single declared home, written once in `[boards] deep_dive_log = "owner/repo#N"` — and **never to a role board**. The log is the one place the records accumulate, so a dive is read by its next reader at one address instead of being scattered across the boards the dive audited. Post it with `otto comms dive-record`: the verb reads the address from config and refuses to write anywhere else (there is no `--repo`/`--issue`), so a record cannot be scattered onto a role board.

Write the five fields as `field: value` lines, in this order, one record per Deep Dive, at most ten lines:

```text
window: <period>
pattern: <what recurred>
evidence: <raw machine reference>
change made: <smallest durable correction>
escalation: <owner and decision, or none>
```

- **window** — the period this dive covers.
- **pattern** — what recurred, named as a pattern rather than a list of events.
- **evidence** — the raw machine reference (commit, pull request, check run) you verified.
- **change made** — the smallest durable correction at its one authoritative home.
- **escalation** — the single decision routed upward, with its owner, or `none`.

An **escalation is not part of the log entry's routing**: send it separately to the recipient's own board as a `type: REQUEST` that **links the dive comment**, so the record stays at its one home and the ask still reaches the role that must answer it. The "Deep Dive log — `<workspace>`" issue is a per-workspace convention, not a role board; the [Chairman](chairman-meta-checkin.md#fast-pulse-and-deep-dive) posts to its portfolio hub's Deep Dive log.

## Where STATUS is written and how the four labels read

Final STATUS is the check-in's **settlement**, not its reservation. Keep the two distinct:

- A **CLAIM** is immediate **occupancy evidence only** — proof the wake arrived and picked up its slot. It settles no obligation and no CLAIM may be read as a completed check-in. A role may still CLAIM early to reserve its slot before it has anything to report.
- The **terminal `check-in:` line is final STATUS**, written once, at the top of the message body, as [The check-in line](#the-check-in-line) fixes it. An obligation is settled **only** by that terminal STATUS; a CLAIM alone, or a missing terminal line, leaves it open. For continuing roles the terminal STATUS is a scheduled reply; a `failed` check-in **settles the reporting obligation** but **never marks execution healthy**.

Its wire format above is unchanged. The one addition is that `next` may also carry **optional seconds**, `next=<YYYY-MM-DDTHH:MM:SSZ>`, alongside the existing minute form and `none`.

Below the machine line each check-in answers **four labels**, in this fixed order, as terse prose — one short line apiece, never a second serialization:

```text
check-in: blocked | slot=<assigned> | did=1 | blocked=1 | ack=none | next=2026-12-24T00:30Z
RIGHT: <a verified result + its receipt>
WRONG: <the blocker + the responsible role + the cause>
NOW: <the item> | expect <UTC artifact> | <the unblock you completed, with its link>
LAST: <item> | VERIFIED_MOVING | PENDING | RE_STALLED | <its receipt or cause>
```

- **RIGHT** — one result you actually verified, named with its receipt (a commit, PR, check run or board id). It reports what moved; never a re-summary of the machine line.
- **WRONG** — the single live blocker, the role responsible for it, and its cause. Write `none` when nothing blocks.
- **NOW** — the one item you moved this wake, named by its stable id, the unblock you completed with its link, and the **`expect`** artifact you promise by a UTC instant. Keep it to the single most useful item; a bare re-statement is not a `NOW`.
- **LAST** — every item your **previous `NOW`** tracked — plus anything it left `PENDING` or `RE_STALLED` — settled into one of three **mechanical** states with its receipt or cause: `VERIFIED_MOVING`, `PENDING`, `RE_STALLED`. `LAST` is the carry-over, not a comment-id echo.

### The three carry-over states (mechanical)

The states are decided by [`carry_over(prev, cur)`](../../otto/checkin.py) — a **pure function over the two board comments**, run by the reader (Chairman / Mr. Backstop) and the relay alike. There is **no second database**: the board is the only store, and missing prior history yields an **unknown**, never an inferred misconduct.

- **`VERIFIED_MOVING`** — the item carries a **receipt newer than the previous post**: a merge, a commit, a card close (or a landed SHA). A **comment or a nudge is not movement**; a line whose only evidence is a comment id or a `nudged`/`pinged`/`bumped` verb is refused and read as `RE_STALLED`.
- **`PENDING`** — the item is honestly in flight and its **`expect`** instant has **not** passed. A `PENDING` item is valid **only before `expect`**: once `expect` is at or before the current time the item is **automatically promoted to `RE_STALLED`** — a promise kept past its deadline is a stall, not a pending.
- **`RE_STALLED`** — the item is stalled: marked so, a `PENDING` item whose `expect` elapsed, or a claim of movement offered with no receipt. **`RE_STALLED` changes the holder or the mechanism, never a re-nudge** — repeating the same ask is how a stall becomes a silent one.
- **`DROPPED`** — the item is **missing from the current check-in** entirely (not just re-stated). It is the carry-over gap the reviewer escalates through the [course-correction ladder](#course-correction-ladder); it is never imputed when the prior history is unreadable.

### Course-correction ladder

A **miss** is any one of: an **unparseable** `check-in:` line, a **`DROPPED`** item, a **false `VERIFIED_MOVING`** (a claim with no receipt), a **repeated blocker with no new action**, or **`blocked>0` with no linked action**. It is **not** a miss for honest `idle`, a `PENDING` item still inside its `expect`, or a **lost wake** — a wake that never ran is an **infrastructure fault for the Chairman**, never a Lead's miss.

| Consecutive misses | Action | Who acts |
| --- | --- | --- |
| **1** | **One `REQUEST`** naming the item, the missing line and a reply-by of the next slot | Initiative Lead for a Release Lead; Chairman for the Otto/Astrid Initiative Leads |
| **2** | **No second nudge.** Fix the **cause**: the brief or the parser, the wake or host binding, or the **item's holder**. A **mechanism or holder change**, not an automatic session reset — only if those are sound does the session reset with its open items handed over | Chairman (deploys/restarts go to the Owner Proxy) |
| **3** | **Propose replacing the role holder**, with a recommended default, to the **Owner** | Chairman → Owner |

**Two clean check-ins reset the count.** A lost wake is never counted as a miss and never resets the count either — it is routed to the Chairman as a machinery fault. If the responsible role skips its own ladder step, that skip is its own miss.

### Park and Continue

A blocked item **parks alone**: it names **one** card, its **owner**, a **safe default** and the next **independent** card, and all other independent work **continues**. The **4h default** applies **only** to explicitly delegated, **reversible $0** choices — where a decision is genuinely delegated and costs nothing to reverse, the recommended default is taken after 4h so a single parked item never freezes a lane. **Spend, security and publication never take a default**: those park and wait for their owner however long that takes.

### Labeled-line rules

- **Previous-comment continuity.** `LAST` carries each item your previous `NOW` tracked, settled by `carry_over` into `VERIFIED_MOVING`, `PENDING` or `RE_STALLED` — never a bare comment-id echo. When the prior history genuinely cannot be read the settlement is **unknown**, not an inferred drop: name the cause (`board unreadable`, `comment history truncated`) and **never invent continuity** — a fabricated settlement is worse than an honest `unknown`. On your **first wake** write `LAST: none | first wake`.
- **Duplicate-free `did`.** Count each distinct action once. A receipt repeated under both `RIGHT` and `NOW` counts **once**, not twice; `did` never inflates with re-statements of the same work.
- **`RE_STALLED` on an actionable blocker, never on a legitimate wait.** `RE_STALLED` is honest when an **actionable** blocker was left unresolved — it should have moved and did not — and it **changes the holder or the mechanism rather than repeating the nudge**. A **legitimate dependency wait** (an accepted item genuinely blocked on a person, an event or another role's delivery, with no action inside your authority) is a `PENDING` item inside its `expect`, not a stall, and becomes `RE_STALLED` only once its `expect` elapses.
- **Healthy idle ≠ failed.** A wake with nothing to move and no actionable item is **healthy idle** (`state: idle`), not a failure: the fleet's fault, not the role's, is a **failed wake** (`state: failed`), which is a **missed or killed wake** — the scheduled wake did not run, did not post, or died — never honest idle. Never pad an idle wake into four paragraphs of filler; one machine line and four terse answers carry it.
- **Failed-wake handling.** A `failed` wake settles the reporting obligation **for liveness only**: it names the cause (missed schedule, killed process, unreadable board) and sets the next promise, but it never marks execution or delivery healthy, and a `failed` STATUS is a finding to route, not a green result.

## Anti-amplification guardrail

The anti-amplification guardrail keeps the cascade from becoming a reporting tax: default to Fast Pulse; a fresh adoption never triggers a catch-up `DEEP`; run a `DEEP` only when the cadence makes it due; never displace active delivery work with a dive — keep shipping and record the skipped window as a `pattern`; and a pulse with no change posts nothing.

## Act on current instructions

Before launching, resuming or promoting work, reconcile the latest applicable decisions with the current assignment and holder. Repeat after any long wait. An unread decision can supersede an earlier instruction. Report the last message actually read on each relevant board. If delivery is uncertain, look for the original message ID before retrying.

Keep long checks observable while other authorized work proceeds. Track the candidate, command, running process, output and eventual exit. A timed-out wrapper can leave its child running. Verify who is still writing the log before retrying. Keep checking in on schedule and report the last pushed head, last tested head and destination that actually received it.

When a blocker recurs, ask **which rule, instruction or missing capability made this happen again?** Check the evidence. If a policy caused the stop, identify its owner and the smallest correction. Fix what is delegated, test the failure case and record the result at the rule's source. Route only the unresolved decision to its owner. An intentional permission boundary still applies.

## Recover a quiet session

A missed post is a reason to check the session, its worker processes, recent progress and outstanding writes. Do not start a second resume as a probe. Confirm release or stopped state, account for pending actions and [transfer custody](hand-over.md#procedure) to one successor. Where concurrent wakes are possible, reserve that successor exclusively before starting it. Reject further launches or writes from stale holders.

## Prove resume

Every continuing manager and continuing role establishes its own supported scheduled task at start-up using the [scheduler offset](../settings.md#scheduler-offset), checks that it fires, and never disables another session's task. Use the [host mechanics](../references/environments/session-liveness.md) only where verified and authorized. If a host cannot wake, name the manual receiver instead. A task session without a supported wake posts BLOCKED rather than claiming an unsupported wake.
