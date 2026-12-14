# Inputs — Task dispatch and flow

[Plan](plan.md) · [Tasks](tasks.md)

## Planning evidence

**Scope decision:** Requested by the owner on 7 December 2026 to astrid-dev's release lead, as a skeleton project "unless it fits into one of the existing ones". Fit was checked against agent hosts and boards, release-lane delivery and workspace management (see the [plan](plan.md#existing-work-and-decision)); none covers admission or task flow.

**Prior art:** In astrid-dev, at the commits inventoried by TD-1a and pinned by TD-1b:
- [Plan 127, task deployer](https://github.com/banodoco/astrid-dev/tree/379d61682c0dcaa710fa494f2bd4dafb3a8e419a/plans/127-task-deployer);
- `agent/roles/deployer.md`, `agent/roles/deployer/chatgpt.md`, `agent/shared/workstreams/switch-to-deployer.md`;
- `scripts/otto_dev.py`: `task ready --held` and `--free`, `task claim --holder`, `task accept`, `task release`;
- `scripts/task_flow.py`: `task flow` and `task pulse` ([#3411](https://github.com/banodoco/astrid-dev/pull/3411));
- the shared account limit and "blocked is not open" change ([#3380](https://github.com/banodoco/astrid-dev/pull/3380));
- the lane cadence: fixed staggered 30-minute ticks and 3 new starts per tick ([#3392](https://github.com/banodoco/astrid-dev/pull/3392));
- the card check ("cards are ready by default"; [#3388](https://github.com/banodoco/astrid-dev/pull/3388)) and its readiness pass over 169 open cards (`releases/17/readiness/`).

**Live faults, 7 December 2026:** each was a status or command rule hard-coded wrong, fixed in astrid-dev with a test that failed on main. They are TD-7's and TD-3's fixtures:
- [#3385](https://github.com/banodoco/astrid-dev/pull/3385): a link in a row read as a second repository, hiding the card from admission;
- [#3386](https://github.com/banodoco/astrid-dev/pull/3386): a late `delivered:` ACK hid the holder's next stop;
- [#3396](https://github.com/banodoco/astrid-dev/pull/3396): a task closed on its board read as open until its record tick landed;
- [#3405](https://github.com/banodoco/astrid-dev/pull/3405): accept refused a red run whose failures all also fail on the base;
- [#3408](https://github.com/banodoco/astrid-dev/pull/3408): a reservation for a removed row could not be released;
- [#3409](https://github.com/banodoco/astrid-dev/pull/3409): a holder's own start ACK was never read.

**Live faults, 8 December 2026:** the first day with all three astrid-dev lanes on dispatchers. Each fault was fixed with a test that failed on main:
- [#3598](https://github.com/banodoco/astrid-dev/pull/3598): accept refused a proof written under an earlier holder, and a run on the orchestrator's forward-merge;
- [#3603](https://github.com/banodoco/astrid-dev/pull/3603): a board RELEASE of main's holder did not free the card for `task ready`, `--free` or `task claim`;
- [#3605](https://github.com/banodoco/astrid-dev/pull/3605): a row that runs on the owner's computer was offered to a dispatcher that cannot run it;
- [#3606](https://github.com/banodoco/astrid-dev/pull/3606): a landing refused for lack of permission was handed to another session instead of stopping at READY-PROOF;
- [#3618](https://github.com/banodoco/astrid-dev/pull/3618): a card held for two slots with the orchestrator's move pending kept its slot, and a role that missed two of its slots read as healthy for two hours;
- [#3631](https://github.com/banodoco/astrid-dev/pull/3631): accept refused a red proof that the orchestrator's forward-merge had since repaired, so four finished cards waited.

**Principles from Release 17's first week of lanes (5–8 December 2026).** astrid-dev made 176 changes to its task tooling and lane guidance in six days. Each principle names its evidence and where it lands in this plan:

1. **Fix the post, not the reader.** About 25 of the 176 taught a reader another spelling of the same fact:
   - a READY-PROOF continued on later lines ([#3252](https://github.com/banodoco/astrid-dev/pull/3252), [#3341](https://github.com/banodoco/astrid-dev/pull/3341));
   - a SHA ending its sentence ([#3516](https://github.com/banodoco/astrid-dev/pull/3516));
   - a card id in lower case ([#3321](https://github.com/banodoco/astrid-dev/pull/3321));
   - a client's appended footer ([#3230](https://github.com/banodoco/astrid-dev/pull/3230));
   - a range in a Depends cell ([#3575](https://github.com/banodoco/astrid-dev/pull/3575)), and a full stop after the last id ([#3564](https://github.com/banodoco/astrid-dev/pull/3564));
   - a repository's short name ([#3466](https://github.com/banodoco/astrid-dev/pull/3466)).

   Each tolerance stood in for a contract missing at write time. Item 1: typed posts are checked when they are written, and readers stay strict.
2. **Custody is the core state, and the useful question is whose move it is.** Holders were the largest group of fixes:
   - release and re-claim ([#3528](https://github.com/banodoco/astrid-dev/pull/3528));
   - an orchestrator as its own holder ([#3455](https://github.com/banodoco/astrid-dev/pull/3455));
   - a recorded hold or wait that is not ready ([#3370](https://github.com/banodoco/astrid-dev/pull/3370), [#3116](https://github.com/banodoco/astrid-dev/pull/3116));
   - a card closed on main that holds no writer ([#3461](https://github.com/banodoco/astrid-dev/pull/3461));
   - #3603, #3605 and #3618 above.

   Items 4 and 8: every holder state names its next mover, and admission and role queues read that one field.
3. **Capacity belongs to the account and the route, not the lane, and it fails in two ways.**
   - One account limit applies across lanes ([#3380](https://github.com/banodoco/astrid-dev/pull/3380)).
   - A temporary limit waits a tick ([#3442](https://github.com/banodoco/astrid-dev/pull/3442), [#3521](https://github.com/banodoco/astrid-dev/pull/3521)), and a chat limited two ticks running is replaced ([#3544](https://github.com/banodoco/astrid-dev/pull/3544)).
   - A route held for its quota until a stated time stops new starts on that route. Near-done cards finish on another route ([#3597](https://github.com/banodoco/astrid-dev/pull/3597)), and a review moves to another high-judgment route ([#3590](https://github.com/banodoco/astrid-dev/pull/3590)).

   Item 5.
4. **Time is declared slots, and fixed slots beat adaptive cadence.** Adaptive cadence ([#3182](https://github.com/banodoco/astrid-dev/pull/3182), [#3389](https://github.com/banodoco/astrid-dev/pull/3389)) gave way to fixed staggered 30-minute slots with nothing in between ([#3392](https://github.com/banodoco/astrid-dev/pull/3392), [#3616](https://github.com/banodoco/astrid-dev/pull/3616)):
   - faster ticks competed for the one browser and the one account;
   - launch prompts written by hand drifted from the slot table, and one dispatcher ran every 10 minutes.

   Quiet is now measured in missed slots (#3618). A slot belongs to the tick that serves it, however late the host starts it. Antigravity starts ticks about 10 minutes late, and a dispatcher that read its slot as a clock window skipped every tick ([#3645](https://github.com/banodoco/astrid-dev/pull/3645)). Item 5, with HB-3 and HB-4.
5. **Acceptance is evidence about an exact commit against a named base, by test id.** The bar is no new failures, never all green ([#2920](https://github.com/banodoco/astrid-dev/pull/2920), [#3405](https://github.com/banodoco/astrid-dev/pull/3405)). The proof may come from:
   - an earlier holder, or a forward-merge (#3598, #3631);
   - one proof per repository ([#3310](https://github.com/banodoco/astrid-dev/pull/3310));
   - a hosted run when the worker has no git ([#3522](https://github.com/banodoco/astrid-dev/pull/3522)).

   Item 6.
6. **Authority does not travel.**
   - A decision goes to the lowest role that can own it ([#3440](https://github.com/banodoco/astrid-dev/pull/3440), [#2914](https://github.com/banodoco/astrid-dev/pull/2914)).
   - A relayed owner instruction is not the owner's decision.
   - A refusal for permission stops where it is, at READY-PROOF, and goes to the role that decides (#3606).

   Item 8, and declared transitions' decision refusals.
7. **Shared tables contend; events don't.**
   - Parallel lanes editing one `tasks.md` needed a merge rule for disjoint rows ([#3602](https://github.com/banodoco/astrid-dev/pull/3602)) and a records-only CI path ([#3591](https://github.com/banodoco/astrid-dev/pull/3591)).
   - A cell length limit pushed notes onto posts ([#3343](https://github.com/banodoco/astrid-dev/pull/3343), [#3262](https://github.com/banodoco/astrid-dev/pull/3262)).

   Item 1: board events are the source, and table cells are generated output, as declared transitions' state reader already says.
8. **The tool-fix loop kept the lanes moving, and its size is the cost of principles 1 and 7.** The rule "any refusal for a tool reason: fix the tool, not the records" kept the records honest, at nearly 30 changes a day. TD-1a sorts each change into a declared rule, a fixture, or a form check at write time, so Otto's copy starts from the contract rather than from the patches.

**Approach:** Build on TD-1a's inventory at the exact task base. TD-1b specifies the [single snapshot and typed event/decision contracts](contract.md), [final card scopes and focused proof](cards.md), [worked fixtures](evidence/td-1b-fixtures.json) and [exhaustive test inventory](evidence/td-1b-tests.md). DT owns the guard/effect engine; HB owns transport, schedules and health; TD owns task state, admission, command composition, views and queues. Shared files have explicit symbol reservations in the cards. RS1 reviews this candidate before TD-7.

**Challenge:** Readiness, admission, pulse and role queues consume one event/state reader and one canonical actor resolver. The contract handles late delivery, uncertain observations, scoped decisions, concurrent admission, terminal events ahead of record ticks, and known-red ownership/expiry explicitly. Cross-reader agreement belongs to integrated R, not circular per-card proofs. External joins remain DT-2 and HB-2a/HB-2b on main before TD-7, HB-3 before TD-2a and HB-4 before TD-4.

**Proof and limits:** Each build card runs its exact named test modules from [cards](cards.md), with real domain components and fake external ports. R executes J01–J04 for readiness/admission/pulse agreement, matching writer counts, known-red acceptance and expiry routing, and one base owner per signal. TD-5a records real authorized lane receipts and schedule evidence; TD-5b shadows each family for a full day of configured slots, with every difference ruled and a tested revert before deletion. TD-1b performs source/document checks only; its [evidence record](evidence/td-1b.md) leaves installed/source `otto check` on the task and merged heads to the dispatcher. No runtime, review, adoption or migration pass is inferred from this contract.

**Review rounds:** At most one read-only RS1 round after TD-1b and one integrated R round before TD-5a (owner-directed planning update, 9 December 2026). RS1 is consumed 1 of 1: the independent review of TD-1b's mechanism contract is HOLD at [READY-REPORT](https://github.com/banodoco/otto/issues/177#issuecomment-7576392389) (report `evidence/rs1-round-1.md`, route S, Pro), with six blocking findings and five non-blocking. There is no second round. Dispositions (orchestrator, 10 December 2026): all eleven findings are accepted and kept as rows; none declined, none deferred. Each is a bounded amendment to this project's own contract, cards or evidence. RS1.1 to RS1.4 block TD-7 and are added to its dependencies. RS1.5 is added to TD-2a, TD-2b and TD-3. RS1.6 is added to TD-2a. RS1.7 is added to TD-2b, whose admission enforces the resume rule it tightens; RS1.8 is added to TD-4. RS1.9 follows RS1.1 and RS1.2, because it expands fixtures whose shapes they change. RS1.10 is independent. RS1.11 is added to TD-5a. One finding needs another project: RS1.4 depends on an answer from agent hosts and boards about how a board read reports an edited message. That answer is requested from the Lead and is not yet recorded; no TD-7 GO is given until it is. No finding changes astrid-dev, a package pin or publication, so none needs an owner ruling. R is consumed 1 of 1: the integrated review ran on the project tip `02bca77` and returned HOLD with four blocking findings, recorded as R.1 to R.4 in the task table.

**Run start:** Running — the [transitions-and-dispatch lane brief](../../releases/dispatch-mechanism/briefs/transitions-and-dispatch.md) of the [dispatch mechanism release](../../releases/dispatch-mechanism.md), launched on 10 December 2026 by the owner's launch message. Accountable manager: `transitions-dispatch-manager` (dispatcher; board [#177](https://github.com/banodoco/otto/issues/177)), an OMP session on the owner's computer, which exposes no public session URL; it launches every task worker. Advisor: `transitions-dispatch-orchestrator` (lane board [#175](https://github.com/banodoco/otto/issues/175)), which launches none. Branch `project/task-dispatch-and-flow` at `737cead`. Current card TD-1a (route N, a Muse Ember worker the dispatcher starts), under [GO TD-1a](https://github.com/banodoco/otto/issues/177#issuecomment-7571345851). No tag, publication or consumer pin is granted by this line.

**Design causes, 8 December 2026:** the later faults of the same day were not one wrong rule each. Each shows a design cause that this project's items 1, 4, 6, 7 and 8 now remove, not patch:
- **Readers disagree on a state.** `task ready <plan>` printed a card with an unconfirmed prose condition as `READY (check by hand: …)`, while `--free` and `task pulse` kept only bare `READY` lines. The orchestrator saw work and the pulse saw an empty queue, so Plan 67 CS-4 sat startable for 15 hours ([astrid-dev#3685](https://github.com/banodoco/astrid-dev/pull/3685)). The dispatcher also counted an orchestrator's own chat-less cards as open writers, while the pulse did not. One state reader (item 1), with an unresolved clause as an obligation (item 8), removes the class.
- **No single notion of who.** A holder is sometimes a mailbox name and sometimes a session id, and each check compared whichever it had, so an orchestrator holding its own card could never be accepted ([astrid-dev#3684](https://github.com/banodoco/astrid-dev/pull/3684)). Item 4's next mover needs an actor as (role, session), resolved in one place. Declared transitions' holder gate has the same gap.
- **Gates refuse where a recorded decision should satisfy them.** A forward-merge run ruled to stand for the proof, and a second repository's forward-merge, each needed new code (#3684). An always-red check was waived card by card for a week while it was catching a real install bug (astrid-agent [#712](https://github.com/banodoco/astrid-agent/pull/712) to [#767](https://github.com/banodoco/astrid-agent/pull/767)). The project needs a register of known-red checks, each with an owner and an expiry that becomes an obligation, and recorded decisions that satisfy named gates.
- **Signals without a route.** Pulse flags named no role, so they repeated for hours. A TOOL-FAULT to the Lead was not an "ask" to the Lead's sweep and sat two hours (#3685). An included plan stayed `queued` for four days (Plan 107). Item 8's obligations need to cover flags, faults and plan holds, each with a role and a due time.

## Owner decisions

- [x] D1 — Separate project or part of agent hosts and boards: a separate project, because admission and flow concern tasks, while agent hosts and boards concerns sessions; the two meet at HB-4's load signal. Decided (owner, 7 December 2026, in the astrid-dev Release 17 Lead session, session_011EzfVzwqZJRctZ5jAQnQc9, directing that task dispatch and flow be integrated into the upcoming lanes).
- [x] D2 — When it starts: in the organisations release's mechanism lane, which became the [transitions-and-dispatch lane](../../releases/dispatch-mechanism/briefs/transitions-and-dispatch.md) of the dispatch mechanism release (owner, 8 December 2026). TD-1a, the read-only inventory, starts at the lane's launch alongside DT-1, HB-1 and DS-1. TD-1b and RS1 fix the contract before TD-7; implementation then waits on the exact DT-2 and HB-2a/2b main-landed joins rather than astrid-dev's free-text parsing. Decided (owner, 7 December 2026, in the same session).

## Source identities

TD-1b's authoritative [source identity table](contract.md#1-authority-evidence-and-source-identities) records repository, path family and full immutable SHA for every relied-on Git source. The task branch is cut from `66c24796f87bf6aac7ce0e798e975ac4ed599faf`; guidance/current task records were observed on main at `1929c585245598720f87d140cc37ccb0dfde43a7`. TD-1a's astrid-dev pin `379d61682c0dcaa710fa494f2bd4dafb3a8e419a` was re-read rather than silently replaced by moving main. DT-1 at `d43f9cd16d60a4f0b2a7d6f7b6f959bb258746ca` and HB-1 at `a4bc26c2b2f8c15a92935cb34b16fdb2aa6419a6` are **project-branch specifications**, not evidence that DT-2/HB joins landed. Worker procedure remains at `16146226611552b125b227b1c8d9b9d4ae3624bc`. Installed checks remain the existing v0.4.0 pin `6587318bf07f201d215f6ca859b29c3777e3d076`; no package pin changes here.

Before each later GO, the dispatcher records the exact current project base and main-landed prerequisite SHAs. A material interface change is a recorded ruling, not an unreviewed assumption. Board authority uses the exact GO/RESERVE/MERGED comment identities in the contract and proof record; a board comment is not a Git source and is not assigned a fictitious commit SHA.

## TD-1b design decisions within the existing outcome

- **One source of task state:** typed events plus verified terminal/source facts, one invocation-local reader, and canonical actor keys. Delivery observations cannot erase a later stop. Progress remains a generated projection. Owner: TD-7.
- **Capacity:** resumes precede starts; lane, route and pool limits plus persisted per-slot start counts are checked by one serialized pool coordinator. A preview is not an allocation, and an unknown effect is not a free slot. Owner: TD-2b, consuming TD-2a/HB-3.
- **Decisions (RS1.1):** closed subjects per kind, exact task/gate and verified authority/evidence; no generic force flag. TD-7 owns the common decision-kind declaration boundary and preclaim condition stamps over exact condition/card/source, checker and bounded validity (no reservation or command dependency). TD-3 owns no-new-failures, forward proof, holder-chain and carried-claim decisions with exact proof/custody binding. TD-6a retains known-red. TD-4 consumes TD-7's readiness result without TD-3. All use DT-2's registered reader boundary.
- **Known-red stewardship:** one canonical register, exact subject bindings, repair owner and expiry, with a named steward for invalid/unowned entries. TD-6a owns validation; TD-3 consumes it; TD-6b owns queue projection. The Otto-dev witness steward is transitions-dispatch-orchestrator; no live waiver is created here.
- **Scope corrections:** task queue is new work, blocked holders are not open writers, Plan 38/125 continuation rules stay local, and NO CLOSE routes to the lead under the accepted plan. Source differences and all historical tests are retained in the inventory; TD-5b must rule differences before switching a family.
- **Review and authority:** the existing RS1/R stops and one-round budgets remain; no review performed here. Every later card retains its existing dependencies, and TD-5b retains the owner landing hold. These are in-scope design choices, not new owner approvals.

## References

- [Declared transitions](../declared-transitions/plan.md)
- [Agent hosts and boards](../agent-hosts-and-boards/plan.md), HB-4

## Astrid dispatch comparison

14 December 2026. The owner requested a plan for full adoption while Astrid retains its working dispatcher. The [worker amendment](https://github.com/banodoco/otto/pull/388) builds on [the draft runtime](https://github.com/banodoco/otto/pull/304). [Independent candidate verification](https://github.com/banodoco/otto/pull/336) can supply additional evidence. Require supported behavior in the installed package before live use.

At Otto `44aa131` and the Astrid planning snapshot `b91dae6`, project previews read four projects and 50 distinct rows. The workspace record batch exposed zero lanes. The lane preview failed. A read-only adapter using the existing brief and task tables recovered all four projects and ten cross-project references, retaining 15 rows with evidence conditions. These counts describe the fixture only. No live parity, acceptance or migration was demonstrated. Keep the source rows and actual evidence inside the consumer. Use an anonymized equivalent for upstream tests.

The independent design check favored one authoritative graph, a shared admission pass and profile-bound grants. Retaining separate provider subprocess loops would leave two recovery owners. Replacing the whole consumer at once would lose the per-family rollback boundary. Keep current assignments, grants, reviews and all existing switch conditions. The [release handoff](../../releases/dispatch-mechanism.md#worker-execution-and-records) owns reconciliation.
