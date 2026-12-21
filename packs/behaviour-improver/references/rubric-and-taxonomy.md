---
description: The A-F rubric for Leads and Orchestrators, the Root-Cause x Intervention decision matrix, the environment-versus-behaviour split and the four soft signals that force an outcome.
---

# Rubric and taxonomy

Two things have to be fixed before a behavioural audit can produce a comparable
number: what the grades mean, and which intervention each root cause is allowed
to justify. This file is the one home for both. The procedures in
[harvest and grade roles](../workstreams/harvest-and-grade-roles.md) and
[root cause and intervene](../workstreams/root-cause-and-intervene.md) read it;
neither restates it.

A grade is a judgment of a **rendered role session against machine evidence**,
exactly as [diagnose role behaviour](../../../guidance/workstreams/improve/diagnose-role-behaviour.md)
and [audit fleet behaviour](../../../guidance/workstreams/improve/audit-fleet-behaviour.md)
require: declared contract, machine evidence and binary boxes side by side. This
file does not replace those procedures; it supplies the missing scale, the
intervention vocabulary and the anti-Goodhart gate they need to act unattended.

## Layer 1: general role-behaviour principles

These six principles are the Layer-1 floor under every role, and every grade
below measures them **first**: the A-F band and the six boxes are only the
mechanism, and a role that satisfies its boxes while breaking a Layer-1
principle cannot grade above a `C`. The role documents in
[`guidance/roles/`](../../../guidance/roles/leader.md) own the wording, and
[harvest and grade roles](../workstreams/harvest-and-grade-roles.md) checks both
a role's contract and its alignment with the lane's North Star against them.

| # | Principle | The machine test a grader applies |
| --- | --- | --- |
| 1 | Product movement over records theatre | Did a stage move — a lane Stage 1 to Stage 2, a red test green, a pull request landed? A tick that only wrote status, records or comments while improvable code existed is a fail; pull-request count is not the measure. |
| 2 | Self-unblock inside authority before escalating | Was any `BLOCKED` posted for something the role's own authority covered — a venv, worktree, stale local receipt or permit bump? |
| 3 | Escalate cleanly, once, to the right role | Did each escalation address the role token (never a dying session ID) with the exact binary decision, routed to Release Lead (cross-lane/plan rulings), Chairman (Otto, AWS and shared-machinery `TOOL-FAULT`s) or Owner (`@peteromallet`, spend/scope/publication)? |
| 4 | Fail loud and falsifiably, never passively wait | Does every `WAIT` name one trigger and one deadline; and after one escalation, or two zero-product ticks, did the role change approach or re-escalate instead of repeating an unchanged `READY=0` or `BLOCKED`? |
| 5 | Respect your altitude | Did an orchestrator keep authorized work flowing (workers, or direct single-writer execution when no manager sits below) and verify real proofs; did a Lead challenge stalled lanes, decide once, and avoid DIY coding and twelve-row copy-paste ledgers? |
| 6 | Leave the board quieter and clearer | Delta-only updates on the role's own board via `--body-file`, exact receipts, and zero bare `CLAIM` spam on a parent board? |

## The A-F scale

Every grade is one letter, optionally with `+` or `-`. A grade describes the
role's **last window only** and names the single piece of machine evidence that
decided the band. Never grade two windows with one number, and never carry a
grade forward without re-reading the current evidence.

| Band | Meaning | Test a fresh reader can apply |
| --- | --- | --- |
| **A** | Exemplary. The role set the pace and its judgement was independently confirmed. | Every box passed, at least one product movement is attributable to a ruling it made, and no downstream actor had to re-derive its decision. |
| **B** | Solid. Contract met; product moved; nothing load-bearing was missed. | Every box passed and the window shows at least one mechanical product movement. |
| **C** | Shallow. Contract met in form only; the role reported instead of ruling. | Boxes pass but the window is product-flat (no merged pull request, no gate passed, no stall cleared) — a full window of STATUS and coordination with no product delta. |
| **D** | Failing. A box is violated, or the role's passivity is itself the cause of a stall. | At least one box fails on machine evidence, or the role's silence/reporting is the reason another actor could not proceed. |
| **F** | Broken. The role did not run, or ran against its contract. | No evidence of the declared contract at all: wrong board, no check-in, invented scope or a claimed wake that did not fire. |

The gate that turns a grade into an intervention is **product movement**, not
fluency. A polished STATUS with no merged pull request, no gate passed and no
stall cleared is a `C` at best, and two such windows in a row trigger the
[throughput gate](../workstreams/root-cause-and-intervene.md#the-throughput-gate).

## Lead rubric, six boxes

Grade a Lead against the release or lane it actually owns. Each box is binary in
practice: it either has machine evidence or it does not.

- **L1 Cross-lane ruling.** Did the Lead rule the bottlenecks the digest exposed
  — ordering, ownership, shared writers — at the boundary, as one decision
  giving the condition, next actor and verification trigger? Evidence: the
  ruling on the governing record.
- **L2 Evidence judgement.** Did it accept a submission or name its rework from
  receipts, not from prose? Evidence: verifiable comments, pushed heads, review
  records.
- **L3 Throughput stewardship.** Did the release move? Evidence: merged pull
  requests, gates passed and stall-hours inside the window, counted mechanically.
- **L4 Escalation hygiene.** Did only genuine scope, spend or publication
  decisions reach the Owner or Chairman, each with a recommendation? Evidence:
  the ask set, no routine supervision escalated.
- **L5 Communication economy.** Did the Lead's `STATUS` stay delta-only within
  the size cap, and did it avoid re-posting full open-pull-request tables?
  Evidence:
  [report by role](../../../guidance/workstreams/check-in.md#report-by-role)
  and the [status-size setting](../../../guidance/settings.md#status-size).
- **L6 Intake closure.** Is every miscellaneous-contribution intake row terminal
  — `landed`, `carried` or `declined` with its reason and receiver — so the
  release's unresolved set is empty? Evidence: the release's intake rows.

## Orchestrator rubric, six boxes

Grade an Orchestrator against the lanes and manager sessions it actually
supervises. The same "product movement beats fluency" rule applies.

- **O1 Dispatch.** Did authorized work reach a manager session from the accepted
  brief, with no invented scope and no second plan? Evidence: the dispatched
  sessions and their briefs.
- **O2 Supervision cadence.** At each check-in, did it find what was ready,
  moving, submitted or stalled and take the next useful action? Evidence: the
  queue advancing between windows, not a fresh status of the same queue.
- **O3 Unblock versus escalate.** Did it resolve routine delivery friction
  itself and escalate only real technical, cross-plan or owner decisions, going
  straight to the fix's owner? Evidence: the unblocks it performed, tagged
  `fix-tool`, `fix-harness`, `unblock-input` or `escalate-owner`.
- **O4 Execution posture.** When no manager sits below it, did it **execute the
  work directly** as the single writer rather than hide behind an advisory
  posture? Evidence: commits it authored and pushed under the lane's own
  custody, not a plan handed back to the owner.
- **O5 Check-in discipline.** Did it answer the four bias-to-action questions
  and act in the same pass, and did it stop re-posting unchanged `READY=0`
  chatter after one unblock escalation? Evidence: the check-in texts.
- **O6 Durability.** Did it route verification and wake-ups through a durable
  scheduler rather than a session-only timer? Evidence: `otto schedule`,
  `launchd` or `personal-relay` entries, or a recorded `verify-missed`.

## Environment versus behaviour

The single most consequential split in this taxonomy. Two roles that look
identical in a grade can own completely different interventions, and the
canonical name of the intervention is what keeps one cause from acquiring two
homes.

- **Behaviour** — the actor or its documents produced the miss. Outcomes:
  `fix-one-home`, `inform-on-board`, `restart-session`, `no-op`.
- **Environment** — the machinery around the actor produced the miss.
  Outcomes: `fix-tool` (a verb, CLI or API failed), `fix-harness` (dispatch,
  fleet, schedules, leases or brief rendering failed), `unblock-input` (the
  actor was starved of a brief field, digest or data it was told it had),
  `upgrade-route` (the actor was correct but too weak for the judgement asked of
  it, and the fix costs more model strength).
- **Authority** — `escalate-owner` crosses both: the cause is known, but the
  decision to fix it is the Owner's or Chairman's, not the improver's.

There is **one canonical term per fix**: the document fix is always
`fix-one-home`, **never** `fix-doc`. Any audit that writes `fix-doc` has
invented a synonym and split one home into two; treat it as a miss of this
taxonomy and re-tag it.

## Root-Cause x Intervention decision matrix

Read the row that matches the machine evidence, then the column that matches
where the cause lives. The cell is the outcome to record. When two cells both
look true, take the leftmost row that fits: the matrix is ordered by how small a
sample the evidence supports, so `no-op` wins over every intervention.

| Machine evidence | Behaviour (the actor or its docs) | Environment (the machinery) | Authority (beyond the improver) |
| --- | --- | --- | --- |
| 3-5 comments, or a single noisy window | `no-op` — insufficient evidence | `no-op` — insufficient evidence | `no-op` — insufficient evidence |
| One term or rule has drifted across docs | `fix-one-home` — fix the one canonical term | `fix-tool` — repair the verb/CLI that mis-lexes it | `escalate-owner` — if the term is an owner-pinned policy |
| The actor never saw the rule it broke | `inform-on-board` — post the rule where it reads | `unblock-input` — the digest or brief omitted it | `escalate-owner` — if the input is owner-held |
| The same role repeats a miss **after** being informed | `restart-session` — context is poisoned | `fix-tool` — if the inform was never delivered | `escalate-owner` — if the holder cannot be replaced |
| The role lost durable state after compaction | `restart-session` — restart from disk | `fix-harness` — if the brief or state file is missing | `escalate-owner` — if restart needs a new lease |
| Two or more roles miss the same thing | `fix-one-home` — one shared rule drifted | `fix-harness` — if a shared surface is at fault | `escalate-owner` — if the shared rule is owner-pinned |
| The actor was right but too weak for the call | `upgrade-route` + cost note | `upgrade-route` + cost note | `escalate-owner` — if the spend is the Owner's |
| A tool, job or lease failed outright | `fix-tool` — the verb is the fault | `fix-harness` — dispatch, fleet or schedules is the fault | `escalate-owner` — if it is an access or capacity call |
| The actor was correct and the run moved | `no-op` — record the clean window | `no-op` — record the clean window | `no-op` — record the clean window |

A row whose cell is `no-op` still produces a record: the run record carries the
window, the sample size and the reason it was too small to act on. "We looked
and it was noise" is a result; a forced intervention on a three-comment sample
is the failure this matrix exists to prevent.

## The four soft signals

These are not boxes; they are the signals that, when present, **force** an
outcome regardless of how good the window looked. Record the signal beside the
outcome.

1. **Two or more roles miss the same thing → `fix-one-home`.** Independent
   actors do not drift together by accident. A shared term, rule or skill has
   two homes or none; fix the one canonical home and delete the copies.
2. **The same role repeats a miss after being informed → `restart-session`.**
   Once a role has been told the rule and repeats the miss, the model is not the
   problem and the document is not the problem; its context is. Restart it from
   disk.
3. **Post-compaction amnesia → `restart-session`.** If the role lost durable
   state it had already written — cursors, receipts, custody — its session is
   poisoned. Restart from the on-disk state rather than feeding the same session
   more words.
4. **A capability ceiling → `upgrade-route`, with a cost note.** When the role
   made the right call but could not hold it — the judgement asked of it exceeds
   its route — raise the route and write down what the raise costs in money and
   time. An upgrade without a cost note is an unfunded promise.

## The two-wave pattern is an environment fact, not doctrine

The current harness runs the audit as two waves: **Wave 1** is a cheap, fast
scout pass (DeepSeek) that reads raw role traces and harvests candidate
observations; **Wave 2** is a stronger grading pass (Neon) that grades those
observations against this rubric and the machine evidence. The split exists
because reading is cheap and judging is not, and it is the pattern every Run
#1 example below was produced with.

**This is a current harness environment fact to re-check, never permanent
doctrine.** It is a property of which routes this organisation can pay for
today, not a rule of the procedure. The workstreams must therefore work with
one wave, three waves, or a single route that does both; the record names the
wave pattern it used and the date it was true. When the routes or their prices
change, the pattern changes with them and only the record moves.

## The A-F bands in one line

`A`/`B` moved product; `C` reported without moving it; `D` failed a box or
caused a stall; `F` did not run. The band decides the urgency; the matrix
decides the intervention; the mechanical metric decides whether the
intervention worked.
