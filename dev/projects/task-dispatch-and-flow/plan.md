# Task dispatch and flow

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-project-task-dispatch-and-flow; sources: release, lane and project records. Do not edit. -->
[Strategy](../../strategy.md) · [Dispatch mechanism](../../releases/dispatch-mechanism.md) (active) → [Transitions and dispatch](../../releases/dispatch-mechanism/briefs/transitions-and-dispatch.md) (active)
<!-- block:delivery-links:end -->

**Project:** Task dispatch and flow

**Goal:** Any Otto workspace can run a lane's tasks through one dispatcher session that admits work under a shared capacity limit. Anyone can see the lane's flow: what is waiting, held, blocked and done, and how long each step takes. Each role, at any level, can see what is waiting on it next.

**Status:** active

**Owner:** `transitions-dispatch-manager`, the transitions-and-dispatch lane's manager, under `transitions-dispatch-orchestrator`

**Estimate:** 35 task-days for the remaining build/adoption cards; TD-1b contract allocation 3 task-days. RS1 and R retain at most one round each, estimated at 1 and 2 reviewer days. TD-5b also needs a full shadow day of configured slots per family. [Per-card estimates and proof](cards.md). These are planning estimates, not measured elapsed work.

**Waiting on:** astrid-dev's Release 18 / 19 Lead landing TD-5b inside astrid-dev as an astrid-dev pull request, per the owner's 20 December 2026 ruling ([#628](https://github.com/banodoco/otto/pull/628)); no astrid-dev release holds these rows any more — `release-18-lead` released Release 18 custody of all four lane rows on 26 December 2026 ([astrid-dev#6098/8085010442](https://github.com/banodoco/astrid-dev/issues/6098#issuecomment-8085010442), Option (2) formal deferral: no R18 PR, holder or ETA, and no silent transfer to Release 19) and R19 declined, so `TD-5b` now waits on [astrid-dev#5476](https://github.com/banodoco/astrid-dev/issues/5476) (`SW-9`/`AD-1`) or [astrid-dev#6069](https://github.com/banodoco/astrid-dev/issues/6069) for a post-R18 pickup, pending a fresh `@peteromallet` Owner scheduling decision. RS1 on the [TD-1b contract](contract.md) is closed and its findings RS1.1–RS1.12, TD-7, its dependants and every other Otto-side build row are merged, so no build card waits on a DT/HB join. Task progress remains in [tasks](tasks.md) and dispatch authority in the [lane brief](../../releases/dispatch-mechanism/briefs/transitions-and-dispatch.md); this document does not start a later card.

## Outcome and scope

astrid-dev runs lanes on a *dispatcher*: one session per lane that claims cards, admits worker chats, accepts their proofs and releases dead ones, in place of one manager session per project ([astrid-dev Plan 127](https://github.com/banodoco/astrid-dev/tree/379d61682c0dcaa710fa494f2bd4dafb3a8e419a/plans/127-task-deployer)). The commands live in astrid-dev's `scripts/otto_dev.py`. This project makes the general parts Otto mechanism.

1. **Events.** Each typed board post becomes one event: its time, its scope (the plan board it is on), the task, the holder and the kind (claimed, started, proof, blocked, answered, merged, released). Every reader below works from this one stream. In astrid-dev the parsing lives in two places that drifted apart (`_dev_holder_states` and `task flow`'s `flow_stats`).
   - **Checked when written.** A post is checked against its type when it is written. A post that does not match is refused at the post, with the form it should take; readers stay strict and never learn another spelling. About 25 of astrid-dev's 176 tooling changes from 5 to 8 December taught a reader another spelling of the same fact ([inputs](inputs.md#planning-evidence), principle 1).
   - **One reader for every view.** Readiness, admission, claim, pulse and the role queues all ask the same reader the same question and get the same answer; none of them parses another command's printed output. On 8 December 2026 `task ready <plan>` showed a card as ready with a prose condition to check by hand, while `--free` and `task pulse` kept only bare `READY` lines, so Plan 67 CS-4 sat startable for 15 hours under an `EMPTY QUEUE` flag ([astrid-dev#3685](https://github.com/banodoco/astrid-dev/pull/3685); [inputs](inputs.md#planning-evidence)).
   - **Tables are output.** Progress cells are generated from events, never typed in, as declared transitions' state reader says. Parallel lanes editing one `tasks.md` were astrid-dev's main source of merge conflicts (principle 7).
2. **Declared task statuses.** The workspace declares its statuses and the events that move a task between them, beside the transitions that post those events, instead of hard-coding them in a reader. astrid-dev's faults of 7 December 2026 are the fixtures, each one rule that was wrong in code:
   - a `delivered:` ACK posted after the holder had already answered its RESUME hid the holder's next stop ([#3386](https://github.com/banodoco/astrid-dev/pull/3386));
   - a start ACK the holder posted itself, as a manager-lane chat did, was never read, so the chat read as unstarted ([#3409](https://github.com/banodoco/astrid-dev/pull/3409));
   - a task closed on its board (the tool's MERGED post) read as open until its record tick reached main, so its dependents waited ([#3396](https://github.com/banodoco/astrid-dev/pull/3396));
   - a reservation for a task whose row was removed (split into two cards) held a slot that nothing could free ([#3408](https://github.com/banodoco/astrid-dev/pull/3408));
   - a board RELEASE of a card's holder did not free the card ([#3603](https://github.com/banodoco/astrid-dev/pull/3603));
   - a card closed on main still read as held by a writer ([#3461](https://github.com/banodoco/astrid-dev/pull/3461)).
3. **Scope tree.** Workspace, release, lane, project, task, read from the workspace's existing relationships (`includes-project`) and the lane briefs. Every count, status and flag rolls up along it, and a project in no lane is shown as such rather than left out.
4. **Holder states and the next mover.** Each held task is in one state read from its board: unstarted, active, blocked, stale, nudged, proof, resume waiting, resume admitted, waiting on a decision, held for a route's quota, or released.
   - **Actors.** Every holder, author, sender and next mover is an actor: a role plus the session acting in it, resolved in one place from the workspace's role and session records. Every check that compares two of them (holder against author, holder against releaser, sender against addressee) compares actors through that resolver, never a mailbox name against a session id. astrid-dev compared whichever it had, so an orchestrator holding its own card could never have its proof accepted ([astrid-dev#3684](https://github.com/banodoco/astrid-dev/pull/3684)). Declared transitions' holder gate takes the same actor (see [Interfaces](#interfaces-and-handoff)).
   - **Next mover.** Each state names who moves next: the worker, the dispatcher, the orchestrator, the lead, the owner, or an outside wait with its expected time. Admission (item 5) and role queues (item 8) both read this one field. Custody was astrid-dev's largest group of fixes (principle 2).
   - **Slots.** Only a state whose next mover is the worker occupies a slot. A blocked chat that is waiting on an answer does not.
   - **Next move with the orchestrator.** When the orchestrator has been the next mover for two of its slots, the card becomes its obligation: finish it in the next slot or release it ([#3618](https://github.com/banodoco/astrid-dev/pull/3618)).
   - **Where it runs.** A row that runs where no dispatcher's worker can, such as on the owner's computer, has the owner as its next mover from the start and is never admitted ([#3605](https://github.com/banodoco/astrid-dev/pull/3605)).
5. **Admission under a capacity limit, on a fixed cadence.** A lane's dispatcher line sets its open-worker limit and new starts per tick. A workspace may set one limit shared across lanes that draw on the same account. Resumes are admitted before new starts. The cadence is configuration too: each role's fixed tick and its slot, staggered across the hour so lanes take turns at the shared limit (astrid-dev's lane cadence, [#3392](https://github.com/banodoco/astrid-dev/pull/3392): every 30 minutes, at most 3 new starts per tick).
   - **Open writers, one count.** The admission count and every view count open writers from the same holder states (item 4): a card whose next mover is the orchestrator and that has no worker session takes no worker slot. On 8 December the dispatcher counted an orchestrator's chat-less cards as open writers while the pulse did not, so the two disagreed about whether a slot was free.
   - **Routes.** Capacity is counted per route: an account and a model on a host. A route is in one of three states:
     - available;
     - temporarily limited: wait one tick, and replace a chat that is limited two ticks running;
     - held until a stated time: no new start goes on it.

     A workspace may name a fallback route for a kind of work, such as a review on another high-judgment route. Near-done cards finish on the fallback while the main route is held (principle 3).
   - **Fixed slots, one source.** One tick per slot, and nothing in between. The slot table is the only source: the host adapter sets each session's schedule and launch prompt from it (agent hosts and boards, HB-3), and health counts quiet in missed slots (HB-4). astrid-dev tried adaptive cadence and went back to fixed slots, for two reasons (principle 4):
     - faster ticks competed for the shared browser and account;
     - schedules written by hand into launch prompts drifted from the table.
6. **Dispatch commands.** Claim for a holder, accept a proof mechanically (listing every refusal in one pass), and release a held task with a reason, carrying its notes. Three cases came from live use:
   - **Inherited red.** Accept takes a completed red run when the orchestrator's ruling on the proof says no test fails that does not also fail on a named base run: the bar is no new failures by test id ([#3405](https://github.com/banodoco/astrid-dev/pull/3405)).
   - **Removed row.** Release frees an open reservation whose task row no longer exists; it posts the release and edits no record ([#3408](https://github.com/banodoco/astrid-dev/pull/3408)).
   - **Closed on the board.** Claim refuses a task its board shows closed, and readiness reports the missing record tick as a check, not a hold ([#3396](https://github.com/banodoco/astrid-dev/pull/3396)).

   Three more cases came on 8 December 2026 (principle 5):
   - **Proof across holders and merges.** Accept takes a proof written under an earlier holder, and a run on the orchestrator's forward-merge ([#3598](https://github.com/banodoco/astrid-dev/pull/3598)). It also takes a red proof that the forward-merge has since repaired, when the orchestrator's ruling names that merge ([#3631](https://github.com/banodoco/astrid-dev/pull/3631)).
   - **Proof venue.** A two-repository card needs one proof per repository ([#3310](https://github.com/banodoco/astrid-dev/pull/3310)). A worker with no git proves by a hosted run ([#3522](https://github.com/banodoco/astrid-dev/pull/3522)). Which venue applies comes from the host adapter's capabilities.
   - **Released.** A board RELEASE frees the card for readiness, admission and claim ([#3603](https://github.com/banodoco/astrid-dev/pull/3603)).

   Each of these cases was new code for one more exception, and the same day needed two more: a second repository's forward-merge, and a proof on a merge the orchestrator had already repaired (#3684). So the commands take them as one rule instead (principle 5):
   - **Recorded decisions satisfy named gates.** A gate (declared transitions' term) can name the decisions that satisfy it: a ruling of no new failures by id against a base run, a ruling that a forward-merge's run stands for the proof, per repository on a multi-repository card, and a known-red waiver (item 8). The command reads the recorded decision, checks that it names this card, this gate and this commit or run, and passes the gate. A new kind of exception is a new declared decision, not a new parser.
7. **Views.** A view is a scope, a window, metrics and flags, read from the events and statuses; nothing new is typed in.
   - **Flow:** held by state, admitted against the limit, time since the last start, and claim-to-proof and proof-to-accept durations.
   - **Pulse:** what happened in a window (default 3 hours) at release, lane and project level: counts of starts, proofs, accepts, blocks, answers and releases, each held task's state, and each project's event timeline, with flags (astrid-dev `task pulse`, [#3411](https://github.com/banodoco/astrid-dev/pull/3411)). The flags are `OVER CAP`, `IDLE SLOTS` (a free slot and a ready task, nothing started), `NO CLOSE` (tasks held, none accepted), `PROOF WAITING` (a proof unanswered over an hour), `SILENT CHATS` (stale or nudged holders) and `EMPTY QUEUE` (a free slot, no ready task). Every flag prints its owner and the step it owes (item 8); `EMPTY QUEUE` also names any card that waits only on a check by hand.
   - **Readiness:** the card check over open rows ("could a capable stranger pick this up now and finish it without asking anyone?"): done is clear and testable, it can start now, it is the holder's to decide, and it runs where the holder works. A row that fails is flagged with the fix, so cards are ready by default.
     - **One definition of ready.** A card is ready, held or waiting on a check; there is no "ready, but check by hand". A condition the reader cannot resolve into card ids or records makes the card `CHECK`, which is the orchestrator's obligation (item 8): rewrite the condition into card ids, or confirm it with a stamp naming who checked, when and on what evidence. A stamped card is ready to every reader alike (astrid-dev's `checked by hand (<name>, <date>: <evidence>)`, #3685).
8. **Role queues.** One view, at every level, of what is waiting on whom.
   - **Obligations.** The workspace declares obligations next to its transitions. Each names the record or board state that opens it (a BLOCKED with no ruling, an unanswered READY-PROOF, an idle slot beside a ready task, a row the reader can't classify, an ask addressed to a role), the role that owes the next step, the transitions that discharge it, and how long until it is overdue.
   - **Discharge.** An obligation ends when its state moves, not when someone replies to the post.
   - **Scope.** A role's queue covers its span in the workspace: one project (manager), a lane's projects (orchestrator), or all lanes of a release (lead). `--owed-by` narrows any view to one role.
   - **Items.** Each one names the post to act on and the transition to run, and only the role that transition allows sees it as its own; that settles who accepts which proof.
   - **Escalation.** An overdue item is also shown to the next role up the workspace's escalation chain (dispatcher, orchestrator, lead, owner), so the lead's queue is mostly what is overdue anywhere.
   - **Authority stays with the decider.** A refusal for permission opens an obligation for the role that decides. It is never discharged by handing the work to another session, and never by a relayed instruction. The work stops where it is, at its proof ([#3606](https://github.com/banodoco/astrid-dev/pull/3606), principle 6).
   - **Admission.** The dispatcher's admission (item 5) is its own queue under the capacity limit.
   - **Every signal has a route.** Besides asks and flags, a tool fault reported to a role, a check the reader cannot resolve (item 7) and an included project still queued are obligations too, each with its owner and due time. On 8 December a TOOL-FAULT to the Lead was not counted as an ask and sat two hours (#3685), and an included plan stayed queued for four days.
   - **Known-red register.** A check or test known to fail is recorded once, with its id, the reason, an owner and an expiry, instead of being waived card by card. Accept reads the register as a recorded decision (item 6), and an expired or unowned entry is its owner's obligation. In astrid-dev an always-red Windows install check was waived on each card for a week while it was catching a real install fault (astrid-agent [#712](https://github.com/banodoco/astrid-agent/pull/712) to [#767](https://github.com/banodoco/astrid-agent/pull/767)).
   - **Flags are obligations.** Each pulse flag is declared as an obligation with its owner: `IDLE SLOTS` the dispatcher's, `EMPTY QUEUE` and `PROOF WAITING` the orchestrator's, `NO CLOSE` the lead's. So a check-in acts on its queue rather than reading boards.
9. **Adoption and migration.** Otto dev's lanes can run on it, and astrid-dev moves onto Otto's commands and deletes its own copies of:
   - holder states (`_dev_holder_states`) and `task ready --held`;
   - admission: `task ready --free`, the lane Dispatcher line's limits and the shared account limit, with blocked chats not counted as open;
   - `task claim --holder`, `task accept` and `task release`;
   - `task flow` and `task pulse`;
   - the fixes listed in items 2 and 6, which become declared rules and their fixtures;
   - the holder and author comparisons in `task accept` and `task claim` (`_dev_author`), the `checked by hand` stamp and the `--forward-merge` and `--also-forward` options, which become actors, declared decisions and the known-red register;
   - new `task queue` scope/role views under item 8. TD-1a found no queue command at the exact astrid-dev source pin; TD-6b builds it, so there is no old queue implementation to delete or claim parity with;
   - their tests in `scripts/test_dev_transitions.py`, which carry over as Otto's behavioural cases.

   The dispatcher role and tick pages stay in astrid-dev as local guidance and point at the Otto commands.

Out of scope: opening worker chats (a host adapter's job), reviews, and the worker's own procedure.

### Proposed TD-5b consumer cases

Use the [Release 17 handover](https://github.com/banodoco/astrid-dev/issues/2696#issuecomment-7630765706) as historical test input for the [views family](cards.md#td-5b--astrid-dev-migration). During adoption, compare `task queue --owed-by` against independently assigned expected actions. The old workspace has no equivalent command. Astrid declares who owns each step and what proves it. Otto routes those declarations. These cases propose no change to the current build, review stops or landing authority.

| Replay | Evidence to look for |
| --- | --- |
| Zero ready tasks, Plan 122 Dev records merged, Agent landing missing | A fresh dispatcher sees no new start. The orchestrator sees the missing landing PR. Once a PR needs the Lead's decision, the Lead sees that decision. A reply alone clears neither action. |
| Plan 38 work accepted, dependent lane still waiting | Trace one accountable role per outstanding action from release branch ancestry through the matching downstream pin to installed qualification. A merged upstream PR cannot prove a consumer updated its pin. Missing evidence stays visible without commissioning another writer. |
| Replace the orchestrator with a proof overdue | From the current records and referenced evidence, the successor identifies the same item, due time, decision and clearing condition. The Lead sees the same overdue item without acquiring decision authority. Replaying a late acknowledgement leaves the item open. |

Record expected and observed owners, actions and evidence in the existing shadow report. If the reader cannot represent a case, record the missing input and ask the Lead to separate generic gaps from Astrid policy. Pair the handoff with the [HB-9 cases](../agent-hosts-and-boards/plan.md#proposed-hb-9-consumer-cases).

## Approach

TD-1b's [mechanism contract](contract.md) fixes one immutable dispatch snapshot for events, actors, status, dependencies, readiness and source coverage. Typed write forms are shared with HB; DT supplies invocation, guards, decisions and ordered effects. Delivery facts, custody and task progress remain distinct. Admission commits under a shared pool's serialized coordinator, and views consume the same state and writer-charge projection. The [final card specifications](cards.md) fill every later row's scope, named interfaces, focused proof and estimate without changing its progress or dependency cells.

## Challenge

Late delivery must not overwrite a newer stop; aliases must identify the same scoped actor; an incomplete board must not look empty; simultaneous dispatchers must not take the same remaining slot. Each proof/waiver must bind the exact card, gate, repository and candidate. The [60 worked fixtures](evidence/td-1b-fixtures.json) make these boundaries concrete, and the [231-method source inventory](evidence/td-1b-tests.md) names every retained behavior or local/upstream exclusion. Cross-reader agreement is R's proof after the required branches join; unit cards prove their own delivered interfaces without circular dependencies.

## Existing work and decision

Built and in daily use in astrid-dev (see [inputs](inputs.md#planning-evidence)). It rests on [declared transitions](../declared-transitions/plan.md) for guarded commands and its shared state reader, and on [agent hosts and boards](../agent-hosts-and-boards/plan.md) for board reading (HB-2a/HB-2b) and health signals (HB-4).

Not folded into an existing project:
- [Agent hosts and boards](../agent-hosts-and-boards/plan.md) covers sessions, delivery and health, not which task a session works on or admission.
- [Release-lane delivery](../release-lane-delivery/plan.md) puts a scheduler out of scope.
- [Workspace management](../workspace-management/plan.md) reads activity from Git history across workspaces; this project's flow comes from boards within a lane. Its day page can later read this flow view.

The owner decided both open questions on 7 December 2026 ([inputs](inputs.md#owner-decisions)): D1, a separate project; D2, it runs in the organisations release's mechanism lane.

## Sequence and readiness

1. **TD-1a, inventory.** Read-only at launch. TD-1b then sets the mechanism contract, final cards and test inventory; RS1 reviews them.
2. **TD-7** waits for RS1 plus main-landed DT-2 and HB-2a/HB-2b, then builds the event stream, declared statuses and scope tree.
3. **TD-2a/2b** add holder states, cadence and admission after TD-7 and HB-3. **TD-4** builds views independently after TD-7 and HB-4. **TD-6a** owns the known-red register; TD-3 consumes it with admission, and TD-6b consumes it with TD-4's flags.
4. **R** proves the integrated reader contracts before adoption. **TD-5a** runs one Otto-dev lane; **TD-5b** then moves astrid-dev one command family at a time, shadow then switch ([release page](../../releases/dispatch-mechanism.md#adoption), [otto#168](https://github.com/banodoco/otto/issues/168)): `task ready --held/--free`, `task claim/accept/release`, and `task pulse/flow` with the new `task queue` views.

The placement is the owner's D2; the [transitions-and-dispatch lane brief](../../releases/dispatch-mechanism/briefs/transitions-and-dispatch.md) says when each card starts, and [tasks](tasks.md) holds the cards.

## Interfaces and handoff

Consumes HB-2a/2b's board reader and writes, declared transitions' DT-2 state reader and guarded commands, HB-3's host schedules and HB-4's settings for thresholds. Declared transitions' holder gate compares actors (item 4) rather than labels, and its gates accept the decisions this project declares (item 6); both are asks of that project, recorded in its plan. Produces the event stream, declared statuses, holder states, admission, the flow, pulse and readiness views and role queues as commands; statuses and obligations are declared beside the transitions that post and discharge them; HB-4 may read the flow view for its load signal.

## Completion

The [contract](contract.md), [final cards](cards.md) and [test inventory](evidence/td-1b-tests.md) specify the following unchanged completion obligations. E/H/A/D/C/K/V/Q fixtures prove individual interfaces; J01–J04 at R prove their join. At minimum: each status fixture in item 2 reads as a hand reading of its board does; a fixture lane where the flow and pulse views' counts, durations and events match a hand count of its board posts, admission refuses a start over a shared limit, and a blocked holder does not occupy a slot. A fixture release where each role's queue lists exactly the obligations a hand reading assigns it, and an overdue one also appears one level up. And the 8 December cases:
- a post that does not match its type is refused when it is written;
- a released holder frees its card;
- a proof repaired by a forward-merge is accepted on the orchestrator's ruling;
- a row that runs on the owner's computer is never admitted;
- a route held until a time admits no start;
- each session's schedule is generated from the slot table;
- readiness, admission and pulse give the same answer for every card on a fixture plan, including one with an unconfirmed prose condition (`CHECK`, the orchestrator's obligation) and one with a confirm stamp (ready);
- an orchestrator holding its own card has its proof accepted, and a mailbox name and a session id for the same actor compare equal;
- a two-repository card is accepted on one forward-merge per repository, and a proof on a merge the orchestrator has repaired, each through a recorded decision rather than a command option;
- a known-red check with an owner and an unexpired entry does not refuse accept, and an expired one appears in its owner's queue;
- each pulse flag, a tool fault to a role and an included project still queued each appear in exactly one role's queue;
- the dispatcher and the pulse count the same open writers.



## Contract and review stops

RS1 follows TD-1b and gates TD-7; **at most one round**. TD-7 also requires DT-2 and HB-2a/HB-2b on main. TD-2a requires HB-3 on main, and TD-4 requires HB-4 on main. R follows TD-2b, TD-3, TD-4 and TD-6b and gates TD-5a; **at most one round**. Blocking findings are handled by the dispatcher under the existing review procedure; this author spends no review round. TD-5b remains subject to the owner's consumer landing ruling. [Contract completion and exact proof boundary](contract.md#10-completion-review-budget-and-proof-boundaries).
