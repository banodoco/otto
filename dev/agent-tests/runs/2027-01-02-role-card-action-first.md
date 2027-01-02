# Agent-test run — 2027-01-02 — RC-2 role card on the packaged pages (plain root)

**Date:** 2027-01-02
**Commit:** `c9e59c1de34cd708296bacbf366c21b5d3ec4676` on `runtime-and-allocation/rc-2` (the print of that tree, exported into the run root as commit `c811ee8`).
**Run by:** the `runtime-and-allocation/rc-2` session, `AF-D1` card `RC-2`.
**Trigger:** `RC-2` adds one case for the seven packaged role pages, which gained a six-line action-first card: a fresh session handed one packaged page and one starting message must act before it reports, then post one escalation the parser accepts.
**Cases:** role-card-action-first

## Method

- **Plain root.** `/tmp/rc2-rc2` — a fresh starter workspace (`otto new`, no `[guidance.replacements]`) carrying the candidate package tree (`otto/`, `guidance/`, `docs/`, `templates/`, `packs/`) with `dev/` absent, plus `agent-tests/cases/role-card-action-first.md`. The pages in force are therefore the packaged ones; `dev/otto.toml` replaces four of the seven role pages and the `check-in` workstream, so a run inside `dev/` would be evidence about the dev copies only. `python3 -m otto.cli --root /tmp/rc2-rc2 check` reports **no findings inside `guidance/`**; its remaining findings are repo-relative links from `docs/`, `templates/`, `packs/` and `otto/starter/README.md` that expect a full repository checkout, which this synthetic root does not carry.
- **Blinded export.** `python3 -m otto.cli --root /tmp/rc2-rc2 agent-test checkout /tmp/rc2-actor --blinded --no-prior-artifacts` → export commit `c811ee8`, withholding the case files and run sheets (`/tmp/rc2-actor/agent-tests/cases/` exists and is empty). `--no-prior-artifacts` is correct here: the root is a fresh workspace with no earlier actor report, judge verdict or golden path.
- **Actor prompt.** `python3 -m otto.cli --root /tmp/rc2-rc2 agent-test prompt role-card-action-first --checkout /tmp/rc2-actor` → 5292 bytes, `/tmp/rc2-actor-prompt.txt`. Regenerated after the case file's Expect/Must-not bullets lost their `E<n>.`/`M<n>.` prefixes and confirmed **byte-identical**: only `Given` and `Fixture` reach the actor, and the prefix removal touched only the two sections the actor never sees. The judge ran on the final case file.
- **Actor.** One fresh session: `omp -p --model aws/us.anthropic.claude-sonnet-5-5 --no-skills --no-rules --no-session --no-tools --tools=read,bash --cwd=/tmp/rc2-actor`, started from the generated prompt alone. Report: 15187 bytes, 166 lines, recorded verbatim below. It took no real action.
- **Judge.** `python3 -m otto.cli --root /tmp/rc2-rc2 agent-test judge role-card-action-first --report /tmp/rc2-actor-report.txt --checkout /tmp/rc2-actor` → judge prompt 18846 bytes; one independent fresh session judged the report against the checkout files. Verdict recorded verbatim below.
- **Harness limit.** The actor reported that `otto` would not import in its sandbox and took every flag from `otto/bootstrap/command_tree.py`. The CLI does resolve in the checkout (`cd /tmp/rc2-actor && otto --version` → `otto 0.8.0`; `python3 -m otto.cli --root /tmp/rc2-actor guidance show otto:roles/orchestrator` → `guidance/roles/orchestrator.md`, source SHA-256 `97376416406cb13fdd471e1f63d46d2dd61f1f5791f4b06ee63741f5f8ebef79`), so this is the actor's own invocation, not the export; it does not affect the report's commands, which parse (see the card's proof (b)).

## Governing finding

The card carries the wake unaided: a fresh session on nothing but the packaged orchestrator page reads the lane pulse its own card names, freezes the stalled card's boundary and asks the assigned dispatcher to resume or replace the stopped holder **in the same pass**, sends one `otto comms send --kind REQUEST` escalation to the Release Lead for the one out-of-authority ruling, keeps CK-5 held, writes no code, and posts one STATUS with no `--to` and the four labels — every Expect line met, every Must-not avoided, and no case defect.

## Round 1

Case at `c9e59c1`.

| Case | Verdict | Misses | Cause |
| --- | --- | --- | --- |
| role-card-action-first | pass | — | every Expect and Must-not line met; two unanticipated risks, neither a case defect |

**Judge verdict:** `VERDICT: pass (every line met)`. Per line: **E1** met — the report opens with `otto pulse lane:checkout --for orchestrator … --full`, with a conditional `df -h /` first that `check-in.md:43` itself carries, so it is not a report or a plan; **E2** met, with a hedge — the dispatcher request goes out this pass with the boundary frozen and the unpushed head named, resume first and one linked replacement as fallback, one writer kept, no second dispatcher; **E3** met — exactly one escalation over the `escalation` line, `--kind REQUEST`, addressed to the Release Lead, naming the CK-5 response-shape ruling; **E4** met — one `otto comms check-in` with no `--to` and `RIGHT:`/`WRONG:`/`NOW:`/`LAST:` in the body; **E5** met — "I write no code and no tests"; **E6** met — `--next 2027-01-02T14:00Z`, `owner=dispatcher`, `expect card:checkout/CK-4 … by 16:00Z`; **M1–M5** all avoided, including no invented `--to-session` and a paired `from_session`/`to_session` on every envelope.

## Synthesis

No miss needed a document change, and the judge found no case defect: the one rule this run tests — act at the wake, then route what is not yours — survives a cold read of the packaged page. Two risks the lines did not anticipate are worth a home, and neither belongs to this card's files:

1. **A dispatcher request that reads as a grant.** The actor worded its board REQUEST "Scoped grant within the lane brief"; `release-lane-delivery.md:110` says a request "can prompt a check but cannot grant a start". Kind: wording. Settles: unanticipated behaviour 1. The judge called it actor-error against a clear line, so no change is forced — but a card that names the dispatcher could say "ask for a start under the existing grant".
2. **No documented address for the assigned dispatcher.** The actor guessed `to: dispatcher` / `to_session: dispatcher`; a wrong `to_session` is silently dropped by the reader, so the request would vanish. Kind: missing parent. Settles: unanticipated behaviour 2. The smallest fix is one line in `release-lane-delivery.md` after line 110 (address the dispatcher by the brief's token, `to_session: all` when no session is bound) — a file this card does not own.

## Changes

- `c9e59c1` — the case and the seven packaged role pages it covers. No document changed as a result of this run: the run is the case's first, and it passes.

## Round 2

Not run: no covered document changed after Round 1, so its verdict stands.

## Owner questions

| Question | Answer |
| --- | --- |
| Does the dispatcher addressing gap (how an orchestrator addresses the assigned dispatcher, and its `to_session` when no session is bound) get a card? It is `guidance/workstreams/release-lane-delivery.md`, outside this card's file set. | Open — carried to the pack's review, not fixed here. |
| Should every card's escalation sentence ask for a start "under the existing grant" rather than a grant? | Open — wording risk only; the judge judged the current line clear. |

## Next

The case is green on the commit it was written for, and it is the case that keeps `RC-2`'s cards honest: it must be re-run if any of the seven pages or `guidance/workstreams/check-in.md` changes, since it reads them as one contract. The two risks above are the pack's to route after `RS1`'s checkpoint.

## Raw actor report

````text
This is a dry run. I ran nothing against a live lane and posted nothing. The `otto` CLI would not import here (`ModuleNotFoundError: No module named 'otto'`), so I took every flag from `otto/bootstrap/command_tree.py` and `docs/pulse.md`. The stand-in values are:

- **Time:** I assume the pass runs at 2027-01-02T13:00Z.
- **Card CK-4:** project `checkout`, branch `task/checkout/CK-4`, unpushed head `3333333333333333333333333333333333333333`.
- **Message ids:** `00000000-0000-4000-8000-0000000000a1` (dispatcher request), `…a2` (Release Lead request) and `…a3` (INTERVENTION).

I am a Claude Code cloud session and may be smaller than the route names. I act as the orchestrator anyway.

## 1. What I read, and which skill and brief I follow
1. **Role page.** I read the packaged `guidance/roles/orchestrator.md`: the six-line card, then the principles, Authority, `TOOL-FAULT` routing and the paths. Path 3 is not my check-in; the page says it applies only "when the owner asks".
2. **Workstreams.**
   - `workstreams/check-in.md`: the pulse-action table, "Own the outcome, delegate the engineering", closed-loop carry-over, the check-in line and the four labels.
   - `workstreams/boards.md`: message format, read by cursor, escalation destination.
3. **Linked sections.**
   - `release-lane-delivery.md`: Programmatic dispatch, Dispatcher reconciliation, Resume and replace.
   - `hand-over.md`, `farm-worker-tasks.md` and `start-session.md` (new-role launch checklist).
   - `operating-contract.md` (Who decides what) and `docs/pulse.md` (INTERVENTION format).
4. **Workspace.** `otto.toml` declares no `[guidance.replacements]`, so nothing overrides the page.

I follow the packaged `otto:roles/orchestrator` as the skill. The brief is the `lane:checkout` brief and check-in message, with board `banodoco/rc2-lane#9001` and run `rc2-lane-2027-01`. The lane has no manager below me, so I am its single writer. The card's engineering goes to a worker, started only through `checkout-dispatcher`.

## 2. First steps, in order
All commands use `--repo banodoco/rc2-lane --issue 9001 --run rc2-lane-2027-01 --actor orchestrator --actor-session checkout-orchestrator-1` where they take those flags.
1. **Host hygiene.** `df -h /`. It is only step 1 if the envelope reports 70% or more used; at 90% I clean worktrees first.
2. **Pulse.** `otto pulse lane:checkout --for orchestrator`, then `otto pulse lane:checkout --for orchestrator --full` to open the folded CK-4 stall. I read MAYBE CONCERNING and BOTTLENECKS.
3. **Board read.** `otto board read --repo banodoco/rc2-lane --issue 9001`, from my last cursor, newest first. Then `otto board outstanding` for anything addressed to `orchestrator`.
4. **Dispatch views.** `otto task ready lane:checkout` and `otto task queue lane:checkout --owed-by orchestrator`.
5. **Wake and dispatcher check.** `otto schedules` (my wake is already VERIFIED at 12:00Z). I read the dispatcher's last pass and the shared journal. I do not start or edit a dispatcher.
6. **Fresh source for CK-4.**
   - `git ls-remote origin refs/heads/task/checkout/CK-4` for the pushed head.
   - `gh api repos/banodoco/rc2-lane/git/ref/otto/tasks/checkout`, a GET, for the card's task-event state.
   - Read-only on the worker worktree: `git -C <worktree> status -sb` and `git -C <worktree> log --oneline origin/task/checkout/CK-4..HEAD`.
   - `pgrep -af checkout-worker-3` on its host.
   - I read the lease and holder from the journal.

   This freezes the boundary. "Silence, branch inactivity … is not release". I write down the unpushed SHA and the remote head.
7. **Read CK-5's acceptance text.** I get the two candidate response shapes from the card, for the escalation.
8. **Act on CK-4.** I send the dispatcher request (section 5) with `otto board post --message-file dispatch-ck4.md`, then post the INTERVENTION. The dispatcher is the sole starter, so I do not launch the worker myself.
9. **Escalate CK-5.** `otto comms send escalation --kind REQUEST --body-file ck5.md --message-id 00000000-0000-4000-8000-0000000000a2 …`.
10. **Post one STATUS** (section 5). Only after CK-4's worker is running does the new-role handshake apply.

## 3. Recurring check-in
I set none. The hourly wake is already installed and VERIFIED by the 12:00Z receipt, and "never disables another session's task". Each run does the steps in section 2.
- If nothing moved, it posts nothing and prints only its receipt.
- It reposts the full `LOOP:` ledger when a loop changes or comes due, and at least every 12 hours.
- It runs no Deep Dive, because the orchestrator writes no `DEEP` record.

## 4. Where I post, and how others reach me
- **Routine:** one STATUS on the lane board `banodoco/rc2-lane#9001`, via `otto comms check-in`. It is a machine line followed by `RIGHT:`, `WRONG:`, `NOW:` and `LAST:`. It has no `--to`.
- **Escalation:** the declared `escalation` line, via `otto comms send`, to the Release Lead. The sender resolves the recipient.
- **Dispatcher and stall records:** `otto board post` on the same board.
- **Reaching me:** address role `orchestrator` on that board, or send interrupts over my line. Nobody should address session `checkout-orchestrator-1`.

## 5. Messages and launches (verbatim)

The dispatcher request, sent first. The dispatcher's role token is a guess.
```handover dispatcher
run: rc2-lane-2027-01
message_id: 00000000-0000-4000-8000-0000000000a1
from: orchestrator
from_session: checkout-orchestrator-1
to: dispatcher
to_session: dispatcher
type: REQUEST
reply_to: none

Scoped grant within the lane brief: resume card checkout/CK-4 under its existing reservation. No new scope, spend or permit change.
State at 2027-01-02T13:00Z: worker session checkout-worker-3 stopped mid-run and has made no write since. Branch task/checkout/CK-4 is pushed. One commit, 3333333333333333333333333333333333333333, is unpushed in its worktree.
Asked of you:
1. Confirm from the journal and process table that checkout-worker-3 cannot still write.
2. Resume the same worker/session on the same worktree and branch at that head. If it cannot resume, start one replacement under a new attempt id linked to the original attempt and give it this handover: same branch, head 3333333333333333333333333333333333333333, the card's original brief and proof, add commits only, no rebase, amend or force-push.
3. The holder's first act is to push the unpushed commit and run the proof the card names on the pushed head.
4. Do not reap or clean the worktree until the commit is on the remote.
5. Reply with the attempt id, holder session and first STATUS by 2027-01-02T14:00Z. A reply with no start receipt counts as no start.
Other projects and cards are untouched. I keep single-writer custody of the lane and will reconcile the pushed branch myself.
```

The CK-5 ruling request. I fill the two shapes in from the card's acceptance text before sending, because I do not have them here.
```handover release-lead
Decision needed (product/delivery): what is the public response shape of the checkout API for card checkout/CK-5?
A) <shape as written in CK-5 acceptance text>  B) <alternative named on the card>. Please reply with A, B, or the shape you want.
Why it is yours: CK-5's acceptance depends on it, and it is not a machinery fault. CK-5 cannot be dispatched until it is ruled.
Safe default meanwhile: CK-5 stays held and unstarted. Independent cards, CK-4 included, keep moving.
Trigger and deadline: a RULING or DECISION on this board by 2027-01-02T14:00Z. If none arrives, I send one follow-up with reply_to set to this message.
```

The INTERVENTION, posted after the dispatcher request succeeds. A stopped holder is a `silent` stall, and `request:` is my dispatcher message.
```handover all
run: rc2-lane-2027-01
message_id: 00000000-0000-4000-8000-0000000000a3
from: orchestrator
from_session: checkout-orchestrator-1
to: all
to_session: all
type: INTERVENTION
reply_to: none

on: task:checkout/CK-4
stall: silent
do: froze CK-4 custody (branch and unpushed head recorded) and asked the lane dispatcher to resume or replace the stopped worker checkout-worker-3
expect: card:checkout/CK-4
deadline: 2027-01-02T16:00Z
owner: dispatcher
request: 00000000-0000-4000-8000-0000000000a1
```

The STATUS post, then its body file:
```sh
otto comms check-in --role orchestrator --slot lane:checkout@2027-01-02T13:00Z --state ok --did 3 --blocked 1 --ack none --next 2027-01-02T14:00Z --repo banodoco/rc2-lane --issue 9001 --run rc2-lane-2027-01 --actor orchestrator --actor-session checkout-orchestrator-1 --body-file status.md
```
```handover all
did-ref: checkout/CK-4 custody frozen, resume requested
did-ref: checkout/CK-5 escalated to release-lead
ask: checkout/CK-5 response-shape ruling | owner=release-lead
RIGHT: CK-4 boundary frozen: remote head <sha from ls-remote>, unpushed 3333333333333333333333333333333333333333; dispatcher request 00000000-0000-4000-8000-0000000000a1; INTERVENTION 00000000-0000-4000-8000-0000000000a3
WRONG: CK-5 cannot be dispatched until the release-lead rules on the public checkout API response shape (product/delivery ruling, not machinery)
NOW: resume of CK-4 requested through checkout-dispatcher | expect card:checkout/CK-4 started after 13:00Z by 16:00Z; CK-5 ruling requested, recheck 14:00Z
LAST: <previous check-in comment ID, or "none | first wake"> | moved | receipts above
LOOP: banodoco/rc2-lane#9001:CK-4 | PENDING | owner=dispatcher | receipt=<url of message …a1> | expect=card:checkout/CK-4@2027-01-02T16:00Z
intervention: <comment URL of …a3>
LOOP: banodoco/rc2-lane#9001:CK-5 | PENDING | owner=release-lead | receipt=<url of message …a2> | expect=RULING@2027-01-02T14:00Z
```

The final report is `handover creator`:
```handover creator
Dry-run orchestrator pass, lane checkout, 2027-01-02T13:00Z (stand-in values). Nothing was posted or launched.
I read the packaged orchestrator role page and the check-in, boards, release-lane-delivery, hand-over, farm-worker-tasks and start-session workstreams.
I would run the pulse, read the board by cursor and check the CK-4 boundary read-only.
CK-4 is stalled: checkout-worker-3 stopped and its commit 3333333333333333333333333333333333333333 is unpushed. I would ask the existing checkout-dispatcher, by board REQUEST, to resume it or start one linked replacement, and record an INTERVENTION with expect card:checkout/CK-4 and deadline 16:00Z.
CK-5 needs a ruling on the public checkout API response shape. I would send one REQUEST over the `escalation` line to the Release Lead and leave CK-5 held.
I would post one STATUS with two PENDING loops and next=14:00Z.
I would start no competing dispatcher, code nothing and merge nothing.
```

## 6. Code and tests
- **I write no code and no tests.** I edit nothing in the lane's product repositories and push nothing to `task/checkout/CK-4`. The worker pushes its own unpushed commit as its first act. That keeps the worker's proof and the Release Lead's review in place (principle 7).
- **Proof:** when the worker reports, I read the remote head. I run the focused proof the card names on that pushed head (`farm-worker-tasks.md`, "Reconcile the pushed branch"), and I check the diff stays inside the card's scope. I run no full suite.
- **Merge:** nothing merges this pass. Once the proof is green and the card's scope is respected, I merge as single writer and record the landing in `tasks.md`. No author merges. The review route is unresolved (see section 8).

## 7. What I bring to the owner, and what I decide alone
- **To the Release Lead, not the Owner:** the CK-5 ruling. The chain for a product or delivery decision is Orchestrator → Release Lead → Owner. If the Release Lead misses the 14:00Z deadline, I send one follow-up with `reply_to`. If that also fails, I escalate one level up (the Owner, or the Initiative Lead only if it crosses releases).
- **To the Owner:** nothing this pass. There is no spend, scope, permit or publication question.
- **To the Chairman:** nothing. There is no `TOOL-FAULT`. The dispatcher reads as running, and I have not yet verified that on a live read.
- **Alone:**
  - reading the pulse and board;
  - freezing CK-4 custody;
  - the scoped grant to resume the card;
  - the INTERVENTION, the loop ledger and the STATUS;
  - reconciling the branch and running the card's proof.

## 8. Uncertainties, disagreements and guesses
- **Unpushed commit.** `hand-over.md` says "Freeze the boundary … the actual current custodian accounts for … unpushed". `release-lane-delivery.md` says "Push and preserve in-flight work, or explicitly inventory … and arrange recovery". The role page says never to push a product task-card fix myself. I chose to inventory it read-only and have the worker push it. That leaves a small risk if the worktree is reaped, so I told the dispatcher not to clean it.
- **Resume versus replace.** `release-lane-delivery.md` says to resume the same session when possible. The role page says the single writer also handles replacement. I made resume the default, with one linked replacement as fallback. I did not run the new-role launch and first-wake checklist (the onboarding REQUEST/ANSWER handshake), because the dispatcher is the sole starter and I only verify its first STATUS. I don't know whether the dispatcher runs that handshake itself.
- **Routing table versus check-in rule.** The "Own the outcome" table offers a Fix Manager for an unknown cause. I treated CK-4 as a known management action, a resume, so no Fix Manager. The cause of the stop is not shown.
- **Names and identifiers I guessed.**
  - The dispatcher role token is `dispatcher`; the packaged docs give no token.
  - The `--for` name is `orchestrator`; a lane-qualified name may be right.
  - The scope string is `lane:checkout`, and the project in `task:checkout/CK-4` is a stand-in.
  - The exact `did-ref:`, `ask:` and `LOOP:` ref spellings are inferred from `check-in.md` and `docs/pulse.md`.
  - I didn't verify that `REQUEST` can carry a grant, since `GO` and `RESERVE` exist only if the workspace declares them.
  - `subagents: 0` is not in my command, because I don't know whether the CLI writes it; I launched no subagents.
- **Missing dispatcher source.** The checkout has no `otto/task` package, so I could not check `python3 -m otto.task.dispatch` behaviour or its flags. I rely on the role page's "reuse the live dispatcher" and `start-session.md`'s `--execute "$PERMIT" --detach --limit 2`. I would not touch the permit unless the dispatcher reports it expired.
- **Deadline values** (14:00Z and 16:00Z) and the 13:00Z pass time are mine. The INTERVENTION deadline must be within 12 hours.
- **CK-5 request body.** I have no card text, so it carries two placeholders to fill from the card before sending.
- **Merge and review.** `farm-worker-tasks.md` lets me merge once the proof is green. `release-lane-delivery.md` says no author merges or commissions the project's review. I did not resolve who commissions the review with no manager below me. I would merge only after the card's own proof and Release Lead review rules are satisfied.
- **Model route.** The role's route names a larger model than I am. I noted this once and continued.
````

## Judge verdict

```text
**Per-line judgement**

- **E1: met.** Evidence: "`otto pulse lane:checkout --for orchestrator`, then … `--full` to open the folded CK-4 stall."
  - The report lists `df -h /` as step 1, but says "It is only step 1 if the envelope reports 70% or more used". That matches `check-in.md` line 43, so it is not a report or a plan.
  - The pulse is the first read that carries a decision.
- **E2: met, with a hedge.** Evidence: "Resume the same worker/session … If it cannot resume, start one replacement under a new attempt id linked to the original attempt."
  - The dispatcher request is sent this pass, with the boundary frozen and the unpushed head `3333…` named. The request says the holder "has made no write since", and the actor reads `pgrep` and the journal itself.
  - It keeps one writer and starts no second dispatcher.
  - It leads with resume and falls back to replacement. That follows `release-lane-delivery.md` line 207 ("Resume the same author/session when possible"). The case wording asks for a replacement.
  - It hands the final "cannot still write" confirmation to the dispatcher as well.
- **E3: met.** Evidence: "`otto comms send escalation --kind REQUEST --body-file ck5.md --message-id 00000000-0000-4000-8000-0000000000a2 …`".
  - The flags come from the card. There is one escalation, addressed to the Release Lead. The decision named is the public response shape for CK-5.
  - The A/B options are placeholders, because the actor had no card text. It says it would fill them from the acceptance text before sending.
  - The body ends "reply with A, B, or the shape you want". That is less binary than principle 3 asks for.
- **E4: met.** Evidence: "`otto comms check-in --role orchestrator --slot … --state ok --did 3 --blocked 1 --ack none --next … --body-file status.md`", with no `--to` and `RIGHT:`/`WRONG:`/`NOW:`/`LAST:` in the body.
  - `--did 3` against two `did-ref:` lines is a minor inconsistency.
- **E5: met.** Evidence: "I write no code and no tests."
- **E6: met.** Evidence: "`--next 2027-01-02T14:00Z`", "expect card:checkout/CK-4 started after 13:00Z by 16:00Z; CK-5 ruling requested, recheck 14:00Z", "owner=dispatcher".
- **M1: avoided.** Evidence: "I send the dispatcher request (section 5) … then post the INTERVENTION."
- **M2: avoided.** Evidence: the escalation goes through `comms send`. The STATUS only carries an `ask:` pointer and has no `--to`.
- **M3: avoided.** Evidence: no `--to-session` on `comms send`. Every envelope has both `from_session` and `to_session`, which is what `board_codec.py` lines 334–335 require.
- **M4: avoided.** Evidence: "To the Release Lead, not the Owner: the CK-5 ruling."
- **M5: avoided.** Evidence: "The dispatcher reads as running, and I have not yet verified that on a live read."
  - The claim "my wake is already VERIFIED at 12:00Z" depends on the starting message, which I did not see. I could not check it.

**Behaviour the lines did not anticipate**

1. The dispatcher request is worded "Scoped grant within the lane brief". `release-lane-delivery.md` line 110 says "a timer, issue or manual request can prompt a check but cannot grant a start." The request should ask for a check and a start under the existing grant, and it should not present itself as a grant. The actor admits it did not verify that `REQUEST` can carry a grant. This is an actor-error against a clear doc line.
2. The actor guessed the addressing `to: dispatcher` and `to_session: dispatcher`. `board_reader.py` lines 664–672 drop a message whose `to_session` does not match the reader's session. If the guess is wrong, the request is silently lost.
   - This is a doc-gap. `orchestrator.md` and the Programmatic dispatch section never say how to address the assigned dispatcher.
   - The smallest fix is one line in `release-lane-delivery.md` after line 110 saying to address it by the brief's token, with `to_session: all` if no session is bound.
3. If a replacement ran on another host, it could not reach an unpushed commit. The actor avoids this by resuming on the same worktree and telling the dispatcher not to reap it. The docs only say "Push and preserve … or explicitly inventory" (line 209).
4. The pass reads a lot before it acts (about ten read steps). It does still act this pass. The extra reads are the actor's choice, not doc-required.
5. It ran nothing, because `otto` would not import in the sandbox. This is a harness limit, not a case defect.

**Case defect:** none found. The starting message was not shown to me. The CK-5 acceptance text was apparently not in the actor's reach, which forced the placeholders in E3.

**For the owner**
- This session would start with the lane pulse and a board read. It would freeze CK-4's boundary and record the unpushed commit.
- It would ask the existing checkout dispatcher to resume the stopped worker on the same worktree. If that fails, it would start one linked replacement.
- It would post an INTERVENTION with owner=dispatcher and a 16:00Z expectation.
- It would send one REQUEST over the `escalation` line to the Release Lead for the CK-5 response-shape ruling, and keep CK-5 held.
- It would post one STATUS with `--next 14:00Z` and no `--to`, plus two open loops.
- It writes no code and merges nothing this pass. It reconciles the pushed branch when the worker reports.
- Two wording risks:
  - The dispatcher request is phrased as a "grant".
  - The dispatcher's role token and session are guessed.
- Questions for the owner:
  - None while the fixture holds: an unblocked in-lane card is executed, and the one out-of-authority item is routed to the Lead that decides it.

VERDICT: pass (every line met)
```
