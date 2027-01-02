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

## The reporting contract

The one contract, stated here and repeated verbatim in [coordination](coordination.md#message-routing), [boards](boards.md#check-ins-and-liveness) and the dev workstream check-in:

**One reporting rule.** An unchanged pulse is **silent** and prints its **receipt**; a scheduled `DEEP` is **never** suppressed for lack of change; an **idle** wake records an **idle line**; a **mandatory interrupt always goes through**; counts are **nonnegative integers**; and evidence attaches **below the line**, so a line that carries none still parses and reads as **incomplete coverage**, never as invented evidence.

The `check-in:` grammar (`otto/checkin.py`, the authority for the line) carries no evidence field, so a legacy line with nothing below it parses unchanged and its coverage reads **incomplete** — a reader never invents the missing evidence. The clauses are elaborated below: silence in [Fast Pulse and Deep Dive](#fast-pulse-and-deep-dive), the idle line in [Labeled-line rules](#labeled-line-rules), and counts and evidence in [Where STATUS is written](#where-status-is-written-and-how-the-four-labels-read).

## The result you owe

You are done when you have seen the result working where it is used. Merged, deployed and exit 0 don't count. If you can't check it, it isn't proven.

If your result, or one owed by the level directly below you, is missing when due, act before you post: change the method or the holder, and keep the original due time. On a second miss, the level above takes it over. You hold it until they accept.

Each role's own line is on its page: [Worker](../roles/worker.md), [Manager](../roles/manager.md), [Orchestrator](../roles/orchestrator.md), [Lead](../roles/leader.md), [Initiative Lead](../roles/initiative-lead.md), [Chairman](../roles/chairman.md), [Backstop](../roles/mr-backstop.md).

## Report by role

Leads, orchestrators, managers and the [Chairman](../roles/chairman.md) post one STATUS on their own board at their [check-in cadence](../settings.md#check-in-cadence) when something changed, within the [status size](../settings.md#status-size); an unchanged Fast Pulse posts nothing — with a loop open it reposts the ledger only when a loop changes or comes due, or the 12-hour repost is owed ([closed-loop carry-over](#closed-loop-carry-over)). It lists what was acted on since the last update, replacing standalone ACKs. Packets and bounded workers post only milestones: early STATUS, READY-*, BLOCKED and DONE as applicable to their assignment. Post each message once under [routing](coordination.md#message-routing). For packet status fields follow [boards](boards.md#check-ins-and-liveness). The Chairman's own board carries its flow decisions and machinery findings, not a lane's delivery; the [meta check-in](chairman-meta-checkin.md) is the pass, this report is its record.

## Host-disk hygiene

A wake reads its host before starting new work. When the runtime envelope (`otto/runtime/brief.py`, layer 3) reports host disk **at or above 70% used**, its compact summary — `df -h /`, the largest directories/worktrees, and each worktree's clean/merged vs dirty/unpushed status — is **step 1 of the check-in**: clean finished or merged worktrees and push or resolve dead branches **before** starting new work. Never delete rebuildable caches (`node_modules`, `.remotion`, virtualenvs) on an **active live-test worktree** on a timer; keep those warm and make the waking role responsible for its own host.

At or above **90% used** this becomes **emergency-cleanup-first mode**: do **not** start new feature work — clean finished or merged worktrees and re-measure `df -h /` first, and only if it is still at or above 90% after cleanup post one `TOOL-FAULT` for the host and stop, rather than running into `ENOSPC`. The gate is never allowed to block the cleanup it is asking for, so a full disk cannot dead-end a wake that is trying to free space. The durable rule and thresholds live once in `otto/runtime/context.py` (`DISK_HYGIENE_STEPS`), so the rendered check-in contract and this page cannot drift.

## The check-in line

Every role writes **one** machine-readable line at the top of the message body; the outer envelope (`run`, `message_id`, `from`, `to`, `type`, `reply_to`) is unchanged:

```text
check-in: ok | slot=timeline-fit@2026-12-22T18:10Z | did=3 | blocked=1 | ack=7889332493,7889332501 | next=2026-12-22T19:10Z
```

- **state** — `ok` (progress), `idle` (healthy, nothing changed), `blocked` or `failed`.
- **slot** — the obligation it answers; a worker names its `job:<id>`.
- **did** / **blocked** — nonnegative integer counts; zero is a valid answer, and a negative or non-integer value does not parse.
- **ack** — every ask it handled, as comma-separated integer comment ids, or `none`.
- **next** — when it will next report, or `none` when finished.

**Liveness is the output delta, never the post.** `did` is the delta since the last report, so a role that posts on cadence but advances nothing is **not** alive: a `STATUS` with `did=0` for **two consecutive cycles reads as `STALLED`**, however tidy the posts are. `idle` is honest only for a genuinely unchanged pass; repeating `did=0` is not. The one exemption is a lane with a **declared external gate** — for example R20 waiting on the R19 publish — which is `QUIET` by contract: the gate is named in the line, so a real wait is neither scored as a stall nor used to excuse one. A reader (the Chairman's [meta check-in](#report-by-role)) counts the delta, never the number of comments.

**Two operational invariants ride on the same line.** **Merged = Scheduled or Parked** — a merged plan PR whose host carries no schedule is a finding until it has an explicit **park record**; merged work is never left unscheduled without a recorded decision. **Scheduled = Running & Renewed** — a scheduled host that is stopped, or **within 4 hours of lease expiry with no renewal**, is a finding; a host held but not running is the slot-reserve trap, caught at source rather than after the expiry. Both read from the schedule binding and the lease clock, never from a report that claims them.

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

### Read the facts, never re-derive them

Every depth reads its facts from the same one command, at the depth's own scope, **for the role that is reading it**: `otto pulse [scope] --for <role> [--window <duration | d,d,d>] [--full] [--json]`, over output, flow, cause and effort at all five zooms — initiative, release, lane, project and card. `--for` names the viewer — `owner`, `chairman`, an initiative, release or lane lead, a project manager or `@login` — so the read is personal: a row whose open ask is the viewer's reads **`NEEDS YOU`** and every other row reads **`WAITING ON`** its own owner. `--window` takes one duration or a comma-separated list and defaults to `1h,3h,24h`, `--full` keeps every row the compact layout folds away, and `--json` emits the same document (`otto.pulse/2`) a parser reads. Run it as `otto pulse …` or `python3 -m otto pulse …`; both are the same command. A Fast Pulse reads the scope it owns; a Deep Dive reads one level down and takes the reports already reduced in `children` instead of re-reading the boards below. Card execution state — claims, ticks, holds, evidence — is the plan's append-only task event ref, read with `otto task-events show --plan <plan>`; a status never needs a pull request to exist.

Read **MAYBE CONCERNING** before declaring the scope idle. Check new, reopened and overdue findings against the cited evidence. Identify the next step the hold actually prevents and keep independent work moving. Repair stale gates and loop records in the same pass. For an intentional wait, cite specific evidence and a recheck within 24 hours. See [Accountability and concerns](../../docs/pulse.md#accountability-and-concerns) for the exact pulse fields and `EXPLAINED:` line.

For a **hold review**, identify the exact step that has to wait and what can proceed safely. Check the latest ruling and verify any promised start. Start authorized independent work, or name the conflict, responsible party, evidence and next check. Use the existing managed response when available. A decision to split the work still needs follow-up. Keep review, deployment and live-use restrictions in force.

The Lead owns gaps outside any lane. Check **ACCOUNTABILITY** for missing projects or holders, challenge unsupported explanations and correct conflicting instructions, including your own. After a full missed cycle, take over or escalate one level. Sample explained waits against raw evidence during the scheduled Deep Dive.

A scope that could not be read shows `UNKNOWN`, and `GAPS` names what is missing. Report a gap once, to whoever can repair it, and again only when it changes. Never fill one with an estimate or paste the board instead. Full command reference: [Read the pulse](../../docs/pulse.md).

### Act on what the pulse shows

This is the only home of these rules. They apply to managers, orchestrators, Leads and the Chairman. Bounded workers do not read the pulse or post an `INTERVENTION`.

Keep the default windows: a narrower `--window` also hides older asks and interventions. For each line, use the first row that fits.

| The pulse shows | Do this |
| --- | --- |
| `NEEDS YOU` with an ask | Do it or answer it first. |
| `UNKNOWN`, `unread` or `acting: unknown`, or the command fails | Treat it as neither stalled nor healthy. Repair the read, or report it once as a `TOOL-FAULT`, and continue from your board. |
| An action that is still `due` | Someone is on it. Leave it alone. |
| `SILENT`, `DARK`, `JAMMED` or an open block, with `NO RECORDED ACTION` | If it is yours, [route the repair](#own-the-outcome-delegate-the-engineering) in this pass. An action you finish now needs no post; if the repair will outlast this pass, launch it, then post one `INTERVENTION`. |
| `LATE`, or `fix landed … still …`, for the first time | If it is yours, change what is being done or who does it, then replace the record. |
| The same after a replacement | The level above takes it over. |
| `STALE WAIT` | Correct the record it names, **yourself and in this pass** — a one-line `plan.md` fix is a tiny records pull request you open, never a request bounced to the owner. |
| Your own `expect` has newly expired without proof, even if the scope is moving | Change holder or method and keep the original due time; on a second miss the level above takes it over ([the result you owe](#the-result-you-owe)). Only if the new action is launched, outlasts this pass, has a supported proof (`pr:`, `closed:`, or `card:`) and has no current intervention, post one `INTERVENTION` (one record per distinct action, full `owner/repo#N` for PRs, keep the 12h intervention deadline distinct from longer loop promises) and link it below `LOOP:`. Otherwise carry or replace the existing record. |
| A loud `BOTTLENECKS` line | It is advice, not a stall, and the scope above it may read `MOVING` — [act on the entry it names](#act-on-a-bottleneck) if the move is yours. |
| `MOVING`, `IDLE`, `QUIET`, `GATED`, `DRY` or `WORKED` | Post no `INTERVENTION`, unless the same row lists a loud `BOTTLENECKS` entry you own — then [act on that bottleneck](#act-on-a-bottleneck). Dispatch ready work as usual. |

**Fresh source.** Before telling another role or the owner that work is open, missing or unstarted, read it from freshly fetched `origin/main` or the GitHub API and cite the SHA. A local checkout is not proof.

**Correct a `STALE WAIT` in the same pass.** A `STALE WAIT` names the record — usually a project's `plan.md` — whose `**Waiting on:**` line still names a pull request that has already merged. The correction is one line inside your own authority, so make it here: open the **tiny records pull request** that rewrites the line, and treat its merge as the receipt. Bouncing a one-line record fix to the owner, or carrying it as an open loop, spends the owner's attention on an edit the reader already told you how to make, and the next read reports the same stale wait until it is fixed.

**Write what is still awaited first.** The reader finds a wait by its **wording**, never by its position, and it needs the word adjacent to the reference it qualifies: a wait word such as `waits on`, `waiting on`, `merge of`, `review of`, `awaiting`, `until`, `after`, `pending` or `blocked on` in the 40 characters of prose immediately before it, containing no `.`, `;`, `,` or `#`, or `to merge`, `to land`, `merges` or `lands` within 30 characters after it. Prose between the wait word and the reference — the habitual list of what has already landed — breaks that adjacency, and the live wait then reads as **no wait at all**: silent, not merely imprecise. So lead with what is still awaited and keep the word beside its reference, then append the completed context: write "`Waiting on:` #456 to land; #123 merged 27 Dec", never "`Waiting on:` #123 merged 27 Dec, and then #456".

**Whose stall it is.** A jammed or blocked scope belongs to its own holder. A silent or dark one belongs to the level above, because its holder is not there to act. The level above also takes a stall its holder has left unrecorded or late for a full check-in cycle. Anyone further up leaves it alone.

**Post** only after the action is launched. Name what you did in `do:`, the pull request or card that will prove it in `expect:`, and a `deadline:` within 12 hours. If another role must act, send the `REQUEST` first and put its id in `request:`. Address the record `to: all`, on the stalled scope's own board. If no pull request or card can prove it, post no `INTERVENTION`; carry a `LOOP:` line instead. [Format and command](../../docs/pulse.md#stalls-and-what-is-being-done-about-them).

**Replace** a record on the same board with the same `run:`, the first attempt's URL in `origin:`, and a different `do:` or `owner:`. Never edit one: an edited record reads as unknown.

**Escalate** with one `REQUEST` that links the record, sent one level up, or to the Chairman for machinery. Add a `LOOP:` line with `owner=` that role. The `LOOP:` line is what puts it under their `NEEDS YOU`; a `REQUEST` alone does not. They take over by replacing the record.

**Moved deadlines.** The original due time is never moved or replaced: it stays on record beside every later one ([fixed time](#own-the-outcome-delegate-the-engineering)). A new attempt's own deadline needs new evidence, a new holder or a new method. Setting a second one without any of them is a second miss: write `RE_STALLED` and the level above takes the work over ([the result you owe](#the-result-you-owe)). Set `expect` after the holder's next wake, with time to do the work.

Never post another `INTERVENTION` to say one is still running or has worked. The pulse shows both.

**Retire an invalid intervention.** If the premise for a recorded intervention was wrong, the original human author in the same role or a human explicitly trusted as the workspace owner can post a separate `DECISION` on the same board and run. Use `to: all` and `reply_to: none`. Give the exact comment URL and the original set of scopes. The body has three lines.

```text
void-intervention: <full URL of the current intervention comment>
on: <original scopes>
reason: <why the premise was wrong>
```

Leave both posts unedited. A shared bot identity cannot authorize retirement. When carrying a record older than the read window, carry the retirement URL on its own `intervention:` line alongside the original. Check the next read. Retiring the exact record leaves any newer attempt, open loop, missed start or independent request in force. Only evidence from the work can establish recovery.

#### Own the outcome, delegate the engineering

When the pulse exposes a stall that is yours, you own the outcome until it recovers. The engineering goes to whoever can do it properly. Take the first row that fits; a reserved action or a [hold](../settings.md#owner-holds) overrides every other row for the part it covers.

| The repair | Route |
| --- | --- |
| A known, authorized management action with an existing procedure and immediate readback | Do it now. No Fix Manager. |
| A known, bounded engineering fix with a clear cause and proof | Dispatch it directly through [Iterate](iterate.md). |
| Unknown cause, repeated failure, uncertain ownership or a consequential choice of repair | Assign **one** bounded Fix Manager through the existing holder or dispatcher, never as a competing writer. Route `X` by default; `S` where a wrong call is expensive or crosses systems; `N` helpers for separate fact-finding; `plan_judgment` only for a genuinely consequential choice. |
| A new shared contract, coordinated deliveries or changed scope | Route it to the existing project, else propose one. Keep containment separate from that work. |
| Reserved authority, or a hold in the way | Send [its authority](../operating-contract.md#authority-and-permission) one specific decision with a recommendation and a safe default. |

**A Fix Manager is a bounded assignment, not a role.** It may commission read-only scouts, choose the lowest repair level that works, request an independent [sense check](sense-check.md), commission isolated implementation and verification, and return an exact candidate with adoption targets, rollback and the recovery readback. It must not take lane custody, create a competing dispatcher, edit the live supervising machinery, controller, scheduler or credentials, approve its own work or declare the originating obligation closed.

1. **Show it is being worked on.** The assigning holder posts one `INTERVENTION` naming the assignment in `do:`, with the proof in `expect:`, a `deadline:` and the launch `receipt:`, so the pulse reads `ACTING` and nobody starts a second one. Where no `pr:`, `closed:` or `card:` can prove it, carry the same facts on a `LOOP:` line instead.
2. **Investigate, then act or sense-check.** Bounded route `N` scouts gather context. Where the cause and minimal fix are clear and inside the assignment, implement and prove it. Where the fix is consequential, risky or crosses systems, sense-check it before building.
3. **Send shared causes home.** If the root cause is Otto core, shared machinery or fleet infrastructure outside the assignment, return any safe local containment and raise a `TOOL-FAULT` or `REQUEST` to the Chairman, or bring the owner what is theirs, with the evidence and any tested candidate, so it is fixed at source and not stranded in one lane.
4. **Hand back and be acknowledged.** The Fix Manager ends with one handback, `stage: handed-back` or `stage: escalated`, which the assigning holder acknowledges (`ack=` or `ACK`). For `handed-back` it carries out the authorized adoption; for `escalated` it follows the routed request. Either way the obligation stays open until the recovery readback is real.
5. **Work inside a fixed time.** The assignment's deadline is set when it is assigned: the `INTERVENTION`'s `deadline:`, or, on a `LOOP:`-only assignment, the UTC time in that line's `expect=`. It is never moved. A timeout or inconclusive return is a miss: the first changes holder or approach, and that next attempt gets its own deadline; the second moves custody one level up through [hand over](hand-over.md). Keep the original due time on record beside each later one — the first `INTERVENTION`, which its replacement links in `origin:`, or an `original_due=<UTC>` field on the `LOOP:` line.

**Report by stage.** This is the only home of the Fix Manager's `stage:` vocabulary. It is progress on one bounded assignment, never a project status: those stay in `otto/core/lifecycle.py` and no `stage:` value is one. Each Fix Manager `STATUS` names its assignment and carries one `stage:` line. When an `INTERVENTION` exists, name it with `intervention: <comment URL>`. Otherwise never invent one: write `assignment: <repo#N> | deadline=<UTC>`, with the originating `LOOP:` line's ref and the assignment's fixed deadline. Do not start that line with `LOOP:`, which would open a ledger of the Fix Manager's own.

- `stage: investigating` — working hypothesis and repair level (one-off repair, scoped bugfix, rule or machinery fix, or project or owner gate), posted at intake so readers see it is being worked and what is thought wrong.
- `stage: attempting` — the exact repair, pull request or command in progress, with its receipt.
- `stage: validated` — the targeted proof passed on the candidate. This is not recovery.
- `stage: handed-back` — receipt, adoption targets, rollback and the exact machine readback that will prove recovery.
- `stage: escalated` — the other handback, used instead of `handed-back` when the cause is systemic or out of scope: who it was routed to, with the evidence and any safe containment. It is not a step every assignment passes through after `validated`.

**Closure.** `WORKED` is derived, never supplied by the Fix Manager: the required proof is met **and** the original stall is gone on a real machine readback. The **current accountable holder** verifies it: the assigning holder, or, after a confirmed custody transfer, the holder that received custody. A former holder hands over its evidence and has no authority to settle. An acknowledgement, a revised deadline, `stage: validated` or unrelated progress is never recovery.

### Act on a bottleneck

Movement can hide the one thing everything queues behind, so the read carries a
`BOTTLENECKS` section beside the verdict: a lane can merge all day and still have
every card waiting on one head. Each entry is advice, **not** a stall — no entry
makes a scope stalled, and the scope above one may read `MOVING` — and each has
one id, `<kind>:<subject>`, the same at every zoom: `CARD` and `SERIAL` computed
at project zoom, `READY` and `REVIEW` at lane zoom, `BASE` and `GATE` at release
zoom. Act only on a **loud** entry at **your own** zoom; a quiet one says why it
is held back and asks for nothing.

Read the move the line names, then take the first of these that fits:

- **Act, in this pass.** If the head, the review queue or the base is yours, make
  the move — staff or split a `CARD`, reorder or overlap a `SERIAL`, add takers or
  find the gate behind a `READY`, review or delegate a `REVIEW`. If the fix
  outlasts this pass, launch it and post **one** `INTERVENTION` whose `stall:`
  names the exact entry — `stall: bottleneck card:task:interoperable-packs/PK-15`
  — with `on:` naming the scope the entry belongs to, the proof in `expect:` and a
  `deadline:` inside 12 hours. A `bottleneck` record is judged against that entry
  alone — present while the read lists that id, cleared once it stops listing it,
  unread when the bottleneck could not be computed — so it holds **while the scope
  reads `MOVING`**. That is the one exception to posting no intervention on a
  moving scope, and it is only for an entry the read itself calls loud by name.
- **Declare the order, if it is intentional.** A single-writer phase is a
  decision, not a fault: write `**Serial:** <head-id> — <reason>` in the plan's
  own `plan.md`, naming one head with a nonempty reason. It retires when that head
  closes and shows at project zoom as a quiet entry rather than an alarm. Never
  use it to mute an unrelated fan-out, another kind, or work you have simply not
  started.
- **Escalate a `GATE` or a `BASE`.** A `BASE` is a red base with the pull requests
  behind it: repair the base first, and read `also red on base` as where a failure
  was seen and never whose it is — head CI is not merge eligibility. A `GATE` is
  two or more lanes' latest check-ins naming one `gate:` key: the key is an
  **advisory correlation, not a proven cause**, so route it to whoever owns the
  shared prerequisite — a shared gate across N lanes points at one owner, instead
  of editing one lane; if the prerequisite is yours, publish it as a `gate:` line
  in your own check-in.

Whichever you take, cite the entry's id, so the next read can tell your move apart
from someone else's. [Entry kinds and thresholds](../../docs/pulse.md#moving-but-bottlenecked).

### Deep Dive — the fresh-eyes pattern

- **Fresh top-level session.** Launch a fresh, read-only route `T` session given **only its structured brief** — its scope and its operational boards, rendered by `otto comms dive-brief --pass 1`. The brief **carries no prior `DEEP` records and no curated summary**: the audited role prepares no dossier, and a summary would pass that role's blind spots straight through. The workspace **Deep Dive log** is named in the brief as a **"Pass 2 only"** link — never opened in Pass 1, and `--pass 1` refuses the log address outright — and Pass 1 skips any older dive comments still sitting on its operational boards.
- **Two passes, raw facts before history.** The dive reads in two ordered passes so the record it is auditing cannot anchor it: **Pass 1 collects the blind raw facts from the scope and operational boards alone and writes them down**, and **only in Pass 2 does the session open the workspace Deep Dive log — the prior `DEEP` records — and the decision lines**. A dive that opens the Deep Dive log first is not independent — it reports the previous view back as if it had measured it — so the provisional facts are saved before any history is opened, and the [Chairman meta check-in](chairman-meta-checkin.md#two-pass-scout-order) carries its seven scout questions (Q1–Q7) in that order.
- **It investigates for itself.** The route `T` session decides what to look at, selects and directs its own cheap, read-only route `N` (`default_route`) `scout` helpers to map the lay of the land, follows anomalies on its own, and makes its own calls. It never grades the audited role inline from that role's own session.
- **Verify and record.** After Pass 1's provisional facts are saved and Pass 2 has overlaid the history, it verifies **one random claim** against the raw Git/GitHub record before accepting the rest, posts one `DEEP` record to [its declared home](#deep-dive-record) in the fixed format below, and escalates only the one decision that is not its own.

### Fast Pulse and Deep Dive by role

Every continuing role reads the same two depths; only its window differs. No interval is repeated here — read it from [settings](../settings.md#check-in-cadence).

Your role page has your exact command. `--for` takes the name you post in `from:`. Asks match that exact name, so a generic `lead` or `project-manager` finds none of yours.

**Orchestrator** — the lane's cross-project flow:

- Fast Pulse: reconcile lane flow, dispatch and lane friction on a real wake, act on a stalled card in the same pass, and post nothing if nothing moved.
- Deep Dive: none. An orchestrator runs **no Deep Dive of its own** and writes no `DEEP` record ([orchestrator](../roles/orchestrator.md)); the Release Lead's dive covers its lane, and the orchestrator's obligation is the Fast Pulse and the loop ledger repost.

**Release Lead** — one release's lanes:

- Fast Pulse: reconcile lane handoffs, base drift and failing CI on a real wake, act in the same pass, and post nothing if nothing moved.
- Deep Dive: dive the lanes below you from raw machine evidence (their boards, `otto pulse --full`, Git and GitHub) — lanes write no `DEEP` records to read — verify one random claim, and name the structural cause of any cross-lane bottleneck. Your own result is one `DEEP` record in the [five-field format](#deep-dive-record).

**Initiative Lead** — the workspace, above one or more Release Leads:

- Fast Pulse: reconcile release and workspace throughput on a real wake, act in the same pass, and post nothing if nothing moved.
- Deep Dive: dive the Release Leads below you — in Pass 2 only, read their `DEEP` records from the Deep Dive log, verify one random claim against raw evidence, and name the structural cause of any cross-release conflict. Your own result is one `DEEP` record in the [five-field format](#deep-dive-record).

**Chairman** — the portfolio, above every Lead (`--for chairman`):

- Fast Pulse (`3h`): dead roles, machinery faults and `FEED`/`DRAIN`; **act on a lane only after its Lead has missed one full cycle** — the cycle is the gate, except where a stall blocks recovery, where one cycle is the ceiling ([Lead-missed-cycle rule](../settings.md#check-in-cadence)).
- Deep Dive (`24h`): the systemic cross-org pass, scoring conformance and the responsibility chain from machine evidence ([Chairman meta check-in](chairman-meta-checkin.md#fast-pulse-and-deep-dive)).

## Cascade and honesty

Each level dives the level below it from raw machine evidence, never a verbal roll-up. Where that level writes a `DEEP` record (the Release Lead, the Initiative Lead and the Chairman), it reads the record in **Pass 2 only**, from the Deep Dive log; a level that writes none is read from its boards and the Git/GitHub record alone. On every dive, pick **one random claim** and check it against the raw Git/GitHub record. A claim that does not survive is a finding, not progress, and the level that reported it corrects its `DEEP` record at its one authoritative home.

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

Its wire format above is unchanged and is the exact spelling `otto/checkin.py` accepts: `next` is a **minute-precision** UTC instant `YYYY-MM-DDTHH:MMZ`, or `none`. A seconds-bearing `next=` is refused by the parser rather than read as a promise, so no spelling drifts between the board copy and the `omp-send` copy.

Below the machine line each check-in answers **four labels**, in this fixed order, as terse prose — one short line apiece, never a second serialization:

```text
check-in: blocked | slot=<assigned> | did=1 | blocked=1 | ack=none | next=2026-12-24T00:30Z
RIGHT: <a verified result + its receipt>
WRONG: <the blocker + the responsible role + the cause>
NOW: <the completed intervention + receipt> | expect <observable result>
LAST: <previous check-in comment ID> | moved / flat / worse | <evidence>
```

- **RIGHT** — one result you actually verified, named with its receipt (a commit, PR, check run or board id). It reports what moved; never a re-summary of the machine line.
- **WRONG** — the single live blocker, the role responsible for it, and its cause. Write `none` when nothing blocks.
- **NOW** — the one intervention you completed this wake with its receipt, **or** the next action with the observable result to expect. Keep it to the single most useful item.
- **LAST** — continuity with your **previous check-in comment ID**, then one [closed-loop carry-over line](#closed-loop-carry-over) per open loop, or `none | no open loop`.

### Closed-loop carry-over

Every unblock you launched is **your loop to carry until an artifact proves it closed** — the carry-over is the closed-loop record, and `LAST` is where it lives. Replace the bare `moved` / `flat` / `worse` verdict with one `LOOP:` line per open loop, in exactly this form. If the loop has an `INTERVENTION`, add the second line:

```text
LOOP: <repo#N> | VERIFIED_MOVING|PENDING|RE_STALLED | owner=<role> | receipt=<url> | expect=<artifact>@<UTC>
intervention: <full comment URL of the newest attempt>
```

Start each on its own line, with no bullet or label before it, or the pulse cannot read it. The `intervention:` line keeps a record older than 24 hours in view, so never repost one to keep it visible.

- **`<repo#N>`** — the card, pull request or blocker the loop was opened against.
- **state** — `PENDING` (launched, and someone must still act), `VERIFIED_MOVING` (a raw artifact shows real movement, with **no unfulfilled external ask**) or `RE_STALLED` (an `expect` was missed).
- **`owner`** — the role that must act, even when it is not you.
- **`receipt`** — the artifact that proves the current state, never a nudge.
- **`expect`** — the **one artifact** whose existence closes the loop, and the UTC time it is due.

**`PENDING` while another actor still has to act.** A Lead, the Chairman, the owner or a named reviewer who must merge a green pull request, answer a question or approve a record is an **unfulfilled external ask**, so the loop stays `PENDING` until their action lands. `VERIFIED_MOVING` is reserved for work **actively progressing with nothing outstanding outside yourself** — the pull request is moving through review, the card is being built, the check is running — and it is not an optimistic word for "a merged pull request is waiting on someone". The distinction is mechanical, not a matter of degree: `otto/pulse_events.py` keeps exactly `PENDING` and `RE_STALLED` in its open set, so a loop written `VERIFIED_MOVING` **stops being an ask** — it leaves every `NEEDS YOU` row, and a later `STATUS` that drops it is not counted as `DROPPED`. That exemption lasts only as far as the `expect` you wrote: once its deadline passes, a `VERIFIED_MOVING` loop reads as an ask again — and it was never a licence to leave the line out, because the loop is still yours to carry. Marking an owner's pending action `VERIFIED_MOVING` therefore hides the ask the loop was opened to carry. If anyone still owes you an action, write `PENDING`.

**The four closed-loop rules.**

1. **The launcher carries the loop.** The role that launched the unblock carries it **even when someone else must act** — a loop is never handed off by naming a different holder in `owner`. Only a confirmed custody transfer moves it, and then the new holder carries it.
2. **Only the `expect` artifact closes it.** Partial movement stays `PENDING` with a **new** `expect`; a nudge, a re-ping or a promise is **never** a receipt and never closes a loop.
3. **First missed `expect` → change holder or mechanism, keeping the original due time. Second missed `expect` → the level above takes it over.** A third nudge on the same loop is never the answer; the state becomes `RE_STALLED` and the change or the takeover is recorded in the same line ([the result you owe](#the-result-you-owe)).
4. **Omitting an open loop from a ledger you repost counts as `DROPPED`.** A loop you opened and left out of the next full ledger is read as abandoned, not as closed — an unreported loop is a finding against you, and the reader counts loops from the lines, never from the prose.

**Repost cadence.** Repost the **full** `LOOP:` ledger — every open loop in one post, with a `resolved:` line for each one closed — **when a loop changes or comes due, and at least every 12 hours while any loop is open**. A `STATUS` that carries `LOOP:` lines is your whole ledger for that run on that board; a `STATUS` that carries none (an hourly heartbeat, a check-in with nothing to add) leaves the ledger as last posted: it neither closes a loop nor reads as dropping one, each loop keeps its first due time, and an overdue loop stays loud as `LATE` on every read. Pulse reads ledgers up to 24 hours old, so reposting at least every 12 hours means one missed slot never lets a live loop fall out of the read.

**Closing a loop: write the `resolved:` line.** A loop lives in its `LOOP:` line, so a loop whose work is done and which is then dropped from the next ledger you post is indistinguishable from one you walked away from. Close it explicitly, on its own line in the same post, with no bullet or label before it:

```text
resolved: <repo#N>
```

`otto/pulse_events.py` reads that line with `^\W{0,4}resolved:\s*(.+)$`, case-insensitively, taking the ref up to the first `|` exactly as it does on a `LOOP:` line, and canonicalises the ref it captures exactly as it canonicalises a `LOOP:` ref, so the spelling matters:

- **Write the ref exactly as the `LOOP:` line carried it.** A loop opened against a topic keeps the topic: `resolved: my-org/app#41:deploy` closes `LOOP: my-org/app#41:deploy | …`, while `resolved: my-org/app#41` closes nothing, because the two refs canonicalise to different keys.
- **Write it full enough to canonicalise back.** A bare `app#41` resolves to the one declared repository so named; where more than one could match, name the repository yourself (`my-org/app#41`).
- **Keep the full ref, including spaces.** The first `|` ends the ref, just as on a `LOOP:` line. For `LOOP: my-org/app#41:ship today | …`, write `resolved: my-org/app#41:ship today | verified`. A final receipt URL separated by whitespace is also allowed. Other prose before the first `|` becomes part of the ref and can leave the loop open.

**What the parser does is not authoritative closure.** Pulse clears the ref for every ledger on a `resolved:` line that no confirmed custody transfer has outdated, checking no proof; once the board shows a handover the successor acknowledged, only the holder of record's line (role, session and generation together) clears it, and a former holder's or a stale session's is only a request to verify. A loop cleared this way stops being an ask and is no longer reported when a later ledger omits it. The line is only a request for verification. Closure is the current accountable holder's, under [the closure rule](#own-the-outcome-delegate-the-engineering): it checks the `expect` artifact itself, a `resolved:` from a former holder after custody has moved is only a request for it to check, and if the artifact is not there it carries the `LOOP:` line again. Without the line, a `STATUS` that carries a new `LOOP:` ledger and leaves an open loop out of it reads `loop DROPPED: <role> left N unresolved out of its ledger: …` in `GAPS`, unless the pull request the loop named has since merged and its `expect` asked for nothing past that merge. A `STATUS` carrying no `LOOP:` line at all is not read as a ledger: it closes nothing, and the loop stays open as an ask. As the current accountable holder, write `resolved:` whenever you drop a line whose artifact you have verified.

**Spam control.** An open loop does not make an unchanged pulse speak: post the ledger only on the [repost cadence](#closed-loop-carry-over) — when a loop changes or comes due, and at least every 12 hours while any loop is open. With **zero** open loops **and** nothing changed, post nothing.

### Labeled-line rules

- **Previous-comment continuity.** `LAST` names the comment ID of the previous completed same-role, same-board check-in — excluding the current slot, CLAIMs, unrelated authors and quoted examples. On your **first wake** write `LAST: none | first wake`. When the previous ID genuinely cannot be read, write `LAST: unknown | <reason>` — a specific cause such as `board unreadable` or `comment history truncated`. **Never invent continuity:** a fabricated ID is worse than an honest `unknown`.
- **Duplicate-free `did`.** Count each distinct action once. A receipt repeated under both `RIGHT` and `NOW` counts **once**, not twice; `did` never inflates with re-statements of the same work.
- **`flat` on an actionable blocker, never on a legitimate wait.** `flat` is honest when an **actionable** blocker was left unresolved — it should have moved and did not, and two consecutive `flat` windows on the same actionable blocker force a redirect or an escalation rather than a third flat line. A **legitimate dependency wait** (an accepted item genuinely blocked on a person, an event or another role's delivery, with no action inside your authority) is progress on the plan, not a stall, and is reported `worse`-only when its condition degrades — never as `flat`.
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
