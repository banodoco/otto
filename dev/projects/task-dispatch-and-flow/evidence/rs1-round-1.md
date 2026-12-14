# RS1 round 1 — Task dispatch and flow

**Verdict: HOLD.** Findings 1–6 block acceptance of this mechanism contract. Findings 7–11 are bounded, nonblocking clarifications or proof repairs. The six blockers concern inputs and ownership that the first implementation cards must agree on, or contradictory normative outputs; they are not objections to the absence of the later implementation.

**Reviewer:** transitions-dispatch-TD-RS1. **Run:** `otto-organisations-2026-12`. **Route:** S. **Date:** 10 December 2026. **Independence:** this reviewer wrote none of the project work. Read-only helpers gathered and challenged evidence; this reviewer checked their claims and owns this verdict.

**Exact review range:** `banodoco/otto`, `project/task-dispatch-and-flow`, from `66c24796f87bf6aac7ce0e798e975ac4ed599faf` to `242e1c89681bf5d5c2d83af1fef377efa9631200`. **Report branch:** `review/task-dispatch-and-flow/RS1`, cut from that head. **Authority:** the [manager's REVIEW][review-post] and [orchestrator's GO][go-post], matching the user's start message. The project ref matched the authorized head when checked. The comparison is one commit ahead, zero behind, with the exact base as merge base and precisely the seven reported document/fixture paths. [Exact comparison][compare]

**Review allowance:** this is the one authorized RS1 round, round 1 of 1. The dispatcher owns recording the consumed round, dispositions and any `RS1.<n>` rows. This report does not authorize another round, start TD-7, alter task progress, or change any external landing or owner hold. Unresolved blockers go to the orchestrator under the existing final-round rule.

## Evidence and method

I read the pinned research/review and sense-check procedures at astrid-dev `16146226611552b125b227b1c8d9b9d4ae3624bc`, through Otto's execution bootstrap and lane brief. I read the plan's Outcome and Completion, task claims and TD-1a/TD-1b evidence before assessing the diff. I reviewed the full contract, cards, worked cases and test inventory, and the pinned DT/HB proposals, not merely their summaries. Main was observed separately at `d917f97d4de4ae0fa287729096cb254d108f571c`; its DT-2 and HB implementation rows still recorded outstanding work. Those proposals and records do not substitute for the required main-landed interfaces.

The connector check was first: `banodoco/otto` reported pull and push access, and `banodoco/astrid-dev` reported pull access. No astrid-dev command was run. No repository Python, contributor audit script, Otto runtime, host action or live migration was executed. Local checks used reviewer-written standard-library code to inspect text, JSON, AST and exact Git-tree metadata only.

Independent static results:

- The pinned source test blob is `c94ef074884349bed8d9fc5e225067ce445bc0b4`. Its AST has **231** test methods; all **231** inventory identities are unique and have the correct source line. There are **129** proposed imported-behavior targets and **102** explicit local/upstream dispositions. These are identity/coverage checks, not 231 passing runtime tests. [Inventory:7–27][tests]; [source corpus][source-tests]
- The JSON has **60 unique cases**, with owner counts TD-7 12, TD-2a 5, TD-2b 8, TD-3 13, TD-6a 6, TD-4 5, TD-6b 7 and R 4. The original Completion bullet list is unchanged. No hidden formatting-control characters were found in the seven changed documents.
- The V01 arithmetic is coherent: three starts, two proofs, one acceptance, one block, one answer and one release; the accepted task contributes two 20-minute duration samples. The unaccepted task's proof age is 70 minutes. The source's accepted-task sampling convention explains why that unaccepted task is absent from the duration samples. [Contract:262–268][contract]; [inventory:181][tests]
- Named existing seam test files and the flat-module/template packaging surfaces exist at the candidate. New module names and tests are explicitly prospective deliverables, not fabricated claims of current execution. [Cards:5–13][cards]; [package configuration:17–24,36–42][packaging]; [candidate test tree][test-tree]
- The dispatcher's existing receipt records source checks and pinned-source P checks at the reviewed head, and honestly distinguishes the older global 0.3.1 failure. I treat that as the dispatcher's evidence, not as a test I ran. [MERGED receipt][merged-post]
- The published audit has a reproducibility defect independently established from the exact tree; see Finding 10. Consequently I do not repeat its blanket success claim as my own.

## Coverage of the accepted scope

All nine outcomes have named implementation owners. The following is a coverage assessment, not an implementation pass:

| Plan outcome | Assigned evidence and owners | Assessment |
| --- | --- | --- |
| 1. One typed event reader and generated projections | TD-7; E01–E12; J04 | Substantial causal/unknown rules are present. Scope-level ingress, immutable evidence on a fresh read and capacity observations need Findings 2–4. |
| 2. Declared task statuses | TD-7/TD-2a; E01–E06, H01 | Late delivery, self-start, terminal precedence and old-attempt release are specified. The released-task mover contradicts H01; Finding 6. |
| 3. Scope tree | TD-7; E09, E12 | Set-union rollups, unassigned projects and ambiguous operational ownership are explicit. Scope-level messages still need Finding 2. |
| 4. Holder states and next mover | TD-7/TD-2a; H01–H05 | Blocked/chatless charges and conservative unknown charges are specified. Findings 3 and 6 are blocking; Findings 7–8 clarify resumption and time units. |
| 5. Capacity and cadence | TD-2a/TD-2b; A01–A08 | Ordinary same-pool last-slot race, resume priority, budgets and late ticks are covered. Pending receipt visibility and supported pool topology need Findings 3 and 5. |
| 6. Claim, accept and release | TD-3/TD-6a; D/C/K | Exact proof identity, all-ref preflight, partial results and retry are explicit. Preclaim decision subjects/ownership need Finding 1. |
| 7. Flow, pulse and readiness | TD-4; V01–V05; J01/J04 | Counts/windows/unknowns are clear. Real stamped readiness and shared pending counts need Findings 1 and 3. |
| 8. Role queues and known red | TD-6a/TD-6b; K/Q; J02/J03 | Exact known-red binding, steward fallback, expiry and escalation identity are sound on paper. Non-task input and released-task mover need Findings 2 and 6. |
| 9. Adoption and migration | TD-5a/TD-5b | Three family shadows, authorized differences, revert and owner landing hold are retained. The installed adoption venue needs Finding 11 before its GO. |

Every existing Completion case was checked against its assigned oracle:

| Completion case | Evidence checked / material qualification |
| --- | --- |
| Historical status faults: late delivery, holder self-start, board close before tick, removed row, board RELEASE and historical main close | E01–E06, C02/C04 and imported source cases. No new parser fallback is needed. Finding 6 corrects the released-task mover. |
| Wrong-type write refused at the post | E07 and HB form boundary. Finding 9 asks for complete positive-form examples as well. |
| Shared-cap refusal and blocked holder free of writer charge | A01–A03/A07/A08, H01/H02. Findings 3 and 5 address gaps beyond the ordinary single-pool fixture. |
| Hand-counted flow/pulse counts, durations, event timeline and flags | V01/V02/V04 and imported flow/pulse cases; arithmetic checked. |
| Role queue equals hand reading; overdue item visible one level up | Q01–Q07 and J03; base ownership versus escalation copies is explicit. Findings 2 and 8 concern ingress and deadline units. |
| Released holder frees its card | E04/E05, C02/C04; Finding 6 keeps the open task's next mover. |
| Repaired forward proof accepted on an orchestrator ruling | D02 and TD-3 imported forward/repaired cases; exact repository/head/run and ancestry remain required. |
| Owner-computer row never admitted | H02, A06, J01; no worker slot is inferred from a role label. |
| Held route admits no start | H03, A04; existing active/unknown work is not silently declared stopped. |
| Schedules generated from one slot table | H04/H05, HB-3 dependency and TD-5a live receipt; no claim that a synthetic digest proves live installation. |
| Readiness/admission/pulse agree, including CHECK and stamped READY | D05, V03, J01/J04; Finding 1 is necessary for the early real reader. |
| Orchestrator self-holder accepted; mailbox/session aliases equal | E08 and the two exact imported self-holder tests; binding generation and scope remain required. |
| One forward proof per repository and repaired merge proof | D02, C05 and imported per-repository/repaired-proof cases; partial promotion is recorded honestly. |
| Owned, unexpired known red satisfies its gate; expiry enters owner's queue | K01–K06, Q03/Q07, J02; exact expiry refuses, unknown owner routes to steward, red remains red. |
| Every pulse flag, tool fault and queued project has one queue owner | V02, Q01/Q02/Q07, J03; Finding 2 supplies the missing real input path for non-task messages. |
| Dispatcher and pulse count the same open writers | H/A, J01; Finding 3 adds pending allocations not yet visible as board events. |

The later-card check covers all eleven specifications, including both review rows. Existing waits remain waits, not findings caused merely by unfinished prerequisites. [Tasks:9–27][tasks]; [cards][cards]

| Card | Review assessment of scope and focused proof |
| --- | --- |
| RS1 | Exact report-only scope and one-round budget are appropriate; this report is its result. |
| TD-7 | FIX Findings 1–4 before its contract is fixed. Retain DT-2/HB-2a/HB-2b main-landing gates; event/state/config modules are appropriate focused proof. |
| TD-2a | FIX H01 per Finding 6; clarify Finding 8. Retain HB-3 dependency and holder/config proof. |
| TD-2b | FIX Findings 3 and 5. Admission/config/CLI proof is focused; no live account coordinator belongs in its unit tests. |
| TD-6a | Register/matcher ownership and known-red/config proof are coherent; no live waiver is authorized. |
| TD-3 | FIX the readiness-decision ownership split in Finding 1. Command/decision/config proof and fake external ports are otherwise scoped. |
| TD-4 | Consume the corrected early readiness/capacity inputs; retain HB-4 and the named delivery-guard/CLI seams. No hidden TD-3 dependency. |
| TD-6b | Consume Finding 2's typed scope signals. Lazy authoring of the R join harness avoids a new TD-3 dependency. |
| R | Execute the real joined components after all four predecessors. J01 must include pending capacity; J03 must start from a real normalized non-task observation. The one-round budget remains. |
| TD-5a | Real admission/acceptance/release/schedule receipts and dispatcher-held actions are appropriate. Resolve Finding 11's installed venue first. |
| TD-5b | Preserve owner landing hold, exact future source pin, selected families, approved assertion differences, full slot-day shadows and tested revert. No legacy queue parity is claimed. |

## Finding 1. Make condition confirmations valid and available before a reservation exists

**What is wrong.** The common decision schema requires an exact TaskRef plus a reservation attempt or holder chain, repository and candidate/run identity. A condition confirmation is needed to make an **unheld** card ready before that reservation exists. D05 omits those subjects and expects READY; J01 explicitly makes the stamped card unheld. At the same time, TD-7 owns baseline readiness and TD-4 must prove stamped READY, but `dispatch_decisions.py`, `parse_decision_kinds`, condition-stamp ownership and D05 belong to downstream TD-3. DT supplies a generic registry, not the missing condition validator. [Contract:217–224,266][contract]; [fixtures:1572–1603,2827–2833][fixtures]; [cards:31,67–83][cards]; [inputs:114][inputs]; [DT:104–112][dt]

**Impact.** A valid preclaim stamp either fails an impossible subject requirement, is trusted without the promised verification, or forces an early card to add a hidden dependency/second implementation. This does not turn on omitted boilerplate in D05: J01 explicitly makes the stamped task unheld, so no reservation exists to supply the common schema's required attempt. A fake valid-stamp boolean in V03 cannot establish the production boundary.

**Smallest change.** Define closed subjects per decision kind. The readiness kind binds TaskRef, condition ID/digest, relevant card/source digest, checker/authority, validity and evidence without inventing a reservation. Assign its minimal reader/registration and D05 to TD-7's readiness boundary; keep proof/forward/holder-chain/residual-claim decisions with TD-3. Update matching inventory and ownership text together.

- **Outcome:** The first real readiness reader validates exact condition evidence for an unheld card, with no downstream command dependency.
- **Route:** X — shared subject and dependency boundary.
- **Scope:** `contract.md` §§3/6/8/9, TD-7/TD-3/TD-4 entries in `cards.md`, `inputs.md` ownership, D05/J01 and `evidence/td-1b-tests.md`; all beneath this project. No upstream code or task-progress edit is implied.
- **Depends on:** TD-1b and the dispatcher's RS1 disposition; no new dependency on TD-3.
- **Focused proof:** Read back a complete preclaim D05 and acyclic owner graph. Valid unheld stamp becomes READY; wrong task/gate/source/checker, changed clause, missing evidence and expired validity remain CHECK. TD-7's existing state/config test commands must exercise the real early validator; TD-4 consumes that result without importing TD-3.
- **Blocks:** **Yes**, before TD-7 and contract acceptance.

## Finding 2. Give non-task asks and tool faults an input to the shared reader

**What is wrong.** Every typed dispatch event requires a fully qualified task and reservation attempt, and the listed moving kinds are task/attempt events. The snapshot exposes those validated events, not a second raw-message stream. Yet Completion requires an addressed TOOL-FAULT and asks at lead/release/project scope to enter a queue. Q02 starts with already-constructed items and ad hoc `authorized-answer` events without task/attempt identity. TD-6b cannot repair event ingestion in its allotted files. [Contract:111–122,136–159,282–295][contract]; [plan:73,135][plan]; [fixtures:2579–2627][fixtures]; [cards:89–93][cards]

**Impact.** An ordinary Lead-board fault concerning release tooling has no task reservation. The strict input form cannot represent it, so a correct queue implementation can pass Q02 while the actual board message never reaches it. Inventing a task or parsing HB messages again would violate the contract.

**Smallest change.** Specify a closed scope-level event/signal variant for asks, faults and their exact-subject resolutions. Use canonical scope plus native/logical subject identity, with actor/authority and causal rules; make task/attempt requirements specific to task events. TD-7 owns normalization into the shared snapshot, and TD-6b consumes that typed result.

- **Outcome:** A non-task ask or fault reaches exactly one responsible queue through the same canonical board read.
- **Route:** X — event shape and queue-input boundary.
- **Scope:** `contract.md` §§3–4/8/9; TD-7/TD-6b scope and interface text in `cards.md`; Q02/J03/J04, a new ingress case and their inventory assignments.
- **Depends on:** TD-1b and the recorded RS1 disposition; existing HB observation/form join.
- **Focused proof:** Trace fake native Lead-board REQUEST and TOOL-FAULT messages without a task through real form normalization, snapshot and queue. ACK leaves them open; an exact authorized answer/repair clears only its subject; wrong scope/actor/subject does not. Require one reader call and one base owner. Assign early event proof to TD-7 and full join proof to R's existing module.
- **Blocks:** **Yes**, before TD-7 and contract acceptance.

## Finding 3. Include pending capacity receipts in the canonical snapshot and assign the hook

**What is wrong.** The capacity store records an allocation before HB posts its reservation, retaining its charge on an unknown result. Views and admission must show the same active, reserved and unknown-charge components. However, the snapshot contract names no capacity observation/revision/pending-receipt interface; pure `evaluate_admission(snapshot, slot, scope)` has no other input. TD-2b's scope cannot change the shared reader/types/ports, and TD-4 explicitly works from TD-7's state before admission lands. The eventual input path is left unassigned. [Contract:111–122,181,197,203–209][contract]; [cards:27–31,49–53,79–83][cards]

**Impact.** With a cap of one, allocation is durably recorded but its board POST is unknown and not visible. A fresh board-derived snapshot sees no reservation, while the store retains one charge. The preview and pulse can report free capacity that the commit path must refuse. A08's isolated unknown-charge expectation does not prove that the shared reader can obtain it.

**Smallest change.** Define a read-only capacity observation in TD-7's public port/snapshot contract: store identity and revision, pending/unknown receipt identities, relevant coverage and reconciliation with eventual event/allocation IDs. Explicitly give TD-2b its implementation/registration hook. This need not add a second task-state parser or make TD-7 depend on TD-2b.

- **Outcome:** All consumers derive one count including committed allocations whose board event is not yet visible.
- **Route:** X — shared state across independently delivered cards.
- **Scope:** Snapshot/charge/capacity sections of `contract.md`; named TD-7/TD-2b interface ownership in `cards.md`; A08/J01 and test inventory. Reserve the future port implementation seam explicitly.
- **Depends on:** TD-1b and RS1 disposition; fix the interface before TD-7, implementation remains with TD-2b.
- **Focused proof:** Specify an unknown POST with no visible reservation, then a fresh real snapshot. Admission preview, flow and pulse all show charge one and another cap-one allocation refuses. Reconciliation of the original operation neither drops nor double-counts it. Test the interface with a fake store in TD-7; run the actual store/reader/view join at R.
- **Blocks:** **Yes**, before TD-7 and contract acceptance.

## Finding 4. Define how a fresh reader detects edited authoritative messages

**What is wrong.** The contract promises that an edit never replaces earlier authoritative evidence, but its snapshot is invocation-local and E10 supplies both original and changed digests in one input. The HB proposal promises conflict detection too, yet its durable journal is for eligible deliveries and safe-send operations; it does not specify original-content evidence for every native state message, provider edit metadata, or a fresh-reader refusal rule. TD-7 is forbidden to add its own HB journal. [Contract:27,111,138–142,302][contract]; [fixtures:767–794][fixtures]; [cards:29][cards]; [HB:108–124,130–136][hb]

**Impact.** A newly started reader may first observe a comment after an ordinary corrective or accidental edit. One current body is not enough to compare with the original. E10 proves conflicting observations are rejected when both are supplied, not the promised behavior when the original is absent.

**Smallest change.** Agree the exact HB/TD evidence boundary before TD-7: either verify an immutable original receipt covering every authoritative event, or require reliable edit/revision metadata and refuse authoritative reduction when original content cannot be verified. An all-event history store is not mandatory if explicit edit refusal suffices. Corrections can remain new, referenced events.

- **Outcome:** A fresh reader does not treat an edited task/decision message as original evidence.
- **Route:** X — source provenance at the HB join.
- **Scope:** HB consumer requirements and refusal semantics in `contract.md`/`cards.md`, E10 and its inventory. Any actual HB change belongs to its owner under a separate reserved scope; this finding does not authorize TD to edit HB internals.
- **Depends on:** TD-1b, RS1 disposition and a recorded HB source-contract answer before TD-7.
- **Focused proof:** Two fixtures: original then edited observation; and a fresh reader receiving only an already-edited observation. Both must avoid authoritative replacement, using the chosen explicit evidence rule. Verify an append-only correction referencing the original still follows normal authority/causal checks. Include absent/unverifiable edit provenance as an unknown.
- **Blocks:** **Yes**, before TD-7 and contract acceptance.

## Finding 5. Bound the pool topology that one lock per pool can enforce

**What is wrong.** Routes have their own limits; pools list routes and have separate stores/coordinators. There is no stated unique pool membership or common serialization requirement for overlapping route/lane/start-budget constraints. Commit serialization and revisions are per pool, while the contract promises all applicable limits hold simultaneously. A03 exercises one pool only. [Contract:64–65,197,203–211][contract]; [inventory:377][tests]

**Impact.** A configuration can place the same constrained route in two pools with independent coordinator stores. Both can preview the route's last capacity and commit against different pool revisions before the other's pending reservation is visible. The same-pool race proof does not establish the route-wide invariant for that accepted configuration.

**Smallest change.** Bound the initial implementation instead of adding distributed coordination: reject overlapping constrained pools, or require every shared constraint to use the same verified serialized domain and revision. State whether lane/start limits are per pool or global and validate that choice. Include custody serialization for a same-task claim that could otherwise choose different routes.

- **Outcome:** Every configuration accepted by version 1 has a serialization domain sufficient for every advertised capacity/custody constraint.
- **Route:** X — simultaneous constraints and concurrency.
- **Scope:** Pool/route schema and commit invariants in `contract.md`; TD-2a/TD-2b/TD-3 ownership text in `cards.md`; configuration boundary tests, A03 and C03 variants in the worked inventory.
- **Depends on:** TD-1b and RS1 disposition; coordinate the pending-receipt interface with Finding 3.
- **Focused proof:** Present two overlapping pools with independent stores. The documented validator must refuse them, or the common-domain concurrency oracle must allow only one final-slot commitment. Also show disjoint pools remain independently usable and same-task cross-route claims create one custody attempt. These belong to the existing admission/config/command proof modules.
- **Blocks:** **Yes**, as an unresolved supported-configuration invariant; settle before TD-2a/TD-2b and contract acceptance.

## Finding 6. Preserve the open task's next mover after releasing its holder

**What is wrong.** The contract assigns unheld/released work to the dispatcher or an explicit owner/outside gate. H01 instead gives `released.next_mover = null`, exactly as it does terminal `done`. The same contract later groups released/done as having no worker, without naming a separate task-mover field. The plan makes queues and admission consume one substantive next mover. [Contract:165–181,254][contract]; [fixtures:947–955][fixtures]; [plan:31–35][plan]

**Impact.** A safely released but still-open task loses the declared role that should act next. Implementers following the immutable H01 oracle and implementers following the prose can disagree about who owns the newly free work.

**Smallest change.** Distinguish ending the old holder's custody from ending the task. An open released task has the dispatcher or its explicit gate owner as next mover and charge zero. A terminal task may have no substantive mover. If holder-mover and task-mover are intentionally different fields, define both and use each consistently.

- **Outcome:** Release frees old custody and capacity while preserving the open task's owner and readiness.
- **Route:** N — bounded oracle correction to the already stated rule.
- **Scope:** `contract.md` §4.3, H01, a release-to-readiness/queue join case and matching inventory.
- **Depends on:** TD-1b and RS1 disposition.
- **Focused proof:** Open eligible task: active to released gives no old custody, charge zero, dispatcher next mover and READY when other gates pass. An owner-only task retains its owner mover; done is not startable. TD-2a's holder test and R's real admission/queue projections must agree.
- **Blocks:** **Yes**, before TD-2a adopts H01 and before contract acceptance.

## Finding 7. Separate observed activity from permission to resume after a stop

**What is unclear.** A `progress` event may clear an ordinary stop under its declared rule, but the row does not say whether a fresh admission ticket is needed. Answers requiring worker action explicitly queue for admission. Imported source behavior 218 becomes active on a holder STATUS after BLOCKED, while behavior 216 waits for admission. The general no-capacity-waiver invariant exists, so I am not claiming that the design explicitly authorizes exceeding it; the unchosen moving rule needs to connect those statements. [Contract:150,153–154,209][contract]; [inventory:73,85][tests]

**Impact and smallest change.** If the blocked worker's freed slot is now occupied, unsolicited progress must neither silently authorize a second allocation nor leave actual possible work invisible. Specify the current-ticket requirement for permitted resumption, and separately count/flag observed activity that lacks it until custody is resolved.

- **Outcome:** Zero-charge stopped work returns to permitted worker action only through the defined admission rule, while observed unauthorized/uncertain activity remains visible.
- **Route:** X — distinction between observation and authorization.
- **Scope:** Progress/resume rule, imported behavior 218's disposition, and E/H/A cases in the contract/fixture inventory.
- **Depends on:** TD-1b; align with Finding 3's charge projection.
- **Focused proof:** Cap one, first worker blocked, another worker occupying the slot: compare progress with no ticket, stale/wrong-attempt ticket and valid current admission. No second permitted allocation is inferred; any observed possible writer is conservatively counted with the appropriate finding.
- **Blocks:** **No.** This tightens an already stated capacity invariant rather than demonstrating a contrary normative result.

## Finding 8. Name elapsed scheduled opportunities separately from served ticks

**What is unclear.** `due` offers `seconds` or `served_slots`, whereas the two-slot obligation and H05 count elapsed scheduled opportunities after the latest expected start. Those differ when the host never serves a tick. The correct elapsed-opportunity example already exists; the schema does not clearly distinguish that deadline measure from served-slot counters used for rate-limit streaks and start budgets. [Contract:73,189–193,286–293][contract]; H05/Q05 in the [fixtures][fixtures]

**Impact and smallest change.** A literal served-tick implementation can postpone an obligation indefinitely precisely because the responsible session missed every tick. Define the deadline unit explicitly, preferably with a distinct elapsed-opportunity field/name, and reserve served-slot counters for evidence that an invocation actually occurred. Keep the HB slot table as the single source.

- **Outcome:** Missed work becomes due from elapsed schedule evidence without inventing served ticks or double-counting late ones.
- **Route:** N — reconcile terminology with the existing H05 oracle; escalate only if an actual HB interface change is required.
- **Scope:** Due schema and timing terms in `contract.md`, H05/Q05 and relevant config/holder/queue inventory entries.
- **Depends on:** TD-1b and the existing HB-3/HB-4 slot-evidence contract.
- **Focused proof:** Two opportunities elapsed with zero served ticks; one late served tick; a duplicate receipt; two actually served limited ticks. State which counter advances in each case and which obligation/route consequence follows.
- **Blocks:** **No.** H05 already establishes the intended ordinary result; make the declarative vocabulary match it.

## Finding 9. Specify the expansion of abbreviated success fixtures and correct their references

**What is unclear.** Fixtures are called normalized typed events, but some success cases omit evidence named in the form contract: E01's resume has empty `data`, its delivery observation has no content digest, and E04's repository/head records omit the branch required by release. A fake port could supply some facts, but the fixture context does not define that expansion. E07 checks a wrong type, not a complete successful form roundtrip. There are also reference slips: contract line 230 describes D03 as the actor-alias example although D03 is the earlier-holder transfer fixture; E08 is the alias case. Contract line 295 calls Q01 the same-card overdue-proof plus permission-request example, but Q01 contains seven independent flag signals and no permission request. [Contract:136–155,157,230,254,295][contract]; [fixtures:123,198–202,2517–2577, E04, D03, E08][fixtures]

**Impact and smallest change.** A later author may fill the gaps differently or test an already-approved object while the actual strict writer rejects the supposed success example. Either fully instantiate each success form or document deterministic fake-port defaults/expansions and which facts are separately verified. Correct fixture references. Do not weaken the required production fields to fit abbreviated examples.

- **Outcome:** Each worked success example has one reproducible relationship to the actual typed form and its evidence inputs.
- **Route:** N.
- **Scope:** `evidence/td-1b-fixtures.json` context/cases, corresponding contract references and `evidence/td-1b-tests.md` positive-form proof requirements.
- **Depends on:** TD-1b; update affected shapes after Findings 1–2 are disposed.
- **Focused proof:** For each event kind, expand one success example through the actual form validator and normalized-reader interface in future TD-7 proof; remove required digest/subject/reason/branch evidence and obtain a located refusal. Verify every narrative fixture reference names the intended JSON case.
- **Blocks:** **No.** The fixtures explicitly model fake normalized ports, so omitted expansion details are not evidence of a shipped validator failure.

## Finding 10. Make the published audit work on the candidate checkout it names

**What is wrong.** The reproduction instruction takes a complete candidate checkout root. The script then asserts that **all files** under the project equal only the seven changed files. The exact candidate also contains unchanged `tasks.md` and `evidence/td-1a.md`, so that assertion fails before its fixture/source checks. This was verified by comparing the documented set with the exact Git tree, without running contributor code. [Evidence:61,79–84][evidence]; [candidate project tree][project-tree]

**Impact and smallest change.** The author's staging-layout audit may have passed, but the published command cannot reproduce it on the promised input. Read the seven named documents explicitly, or require them as a subset. Separately establish changed-path exclusivity with the exact base-to-head diff; do not delete unchanged source documents to satisfy the audit.

- **Outcome:** A reviewer can reproduce the documented static audit on the full candidate tree.
- **Route:** N.
- **Scope:** `evidence/td-1b.md` reproduction instruction and audit block only.
- **Depends on:** None; preserve the pinned source blob and base identity.
- **Focused proof:** The revised read-only audit accepts a complete candidate checkout containing both unchanged files and the exact A test source. A changed-path check still rejects an unexpected repository edit. This does not execute Otto or astrid-dev code.
- **Blocks:** **No.** The inventory counts and preservation claims were independently checked; the defect is in the published reproduction procedure.

## Finding 11. Give TD-5a an installed candidate that understands its new configuration

**What is wrong.** Common later-card proof names installed P; P is frozen to v0.4.0 at `6587318bf07f201d215f6ca859b29c3777e3d076`. TD-5a adds `[dispatch]` to `dev/otto.toml`, excludes package-pin edits, and still requires installed/source checks. P's closed top-level schema has no `dispatch` key. The release's D2 publication follows TD-5a, so publication cannot simply be presumed as its prerequisite. [Cards:11,103–105][cards]; [contract:19][contract]; [P config:983–989][p-config]; [release:112–117][release]

**Impact and smallest change.** Source can support the adoption configuration while the prescribed installed baseline necessarily rejects it. Distinguish baseline-P checks from the pilot's installed **candidate** proof. Name an isolated source-candidate/wheel installation, exact SHA/package digest, dispatcher owner and rollback venue. Preserve the separate authority for publication and consumer pins.

- **Outcome:** TD-5a has a concrete installed proof venue without depending circularly on D2 publication.
- **Route:** N.
- **Scope:** Common proof and TD-5a venue text in `cards.md`, matching contract/evidence references only. No package pin, live account or external publication change in this repair.
- **Depends on:** R's exact accepted candidate and the dispatcher's actual adoption ruling before the trial.
- **Focused proof:** Record the candidate installation's source/package digest, then check the adopted `dev/` configuration with that isolated installation and source. Report baseline P's expected incompatibility separately; preserve rollback and live admission/accept/release/schedule receipts.
- **Blocks:** **No for this RS1 gate.** Resolve the proof venue before TD-5a is dispatched; this finding grants no publication or pin authority.

## Boundaries retained and remaining claims

The known-red design correctly requires exact bindings, a repair owner, authorized expiry and a steward for unowned entries. It keeps a waived test red, refuses a missing run or unrelated failure, and routes expiry to the same entry's owner. The permission-refusal/relay boundary and multi-repository partial-result behavior are also explicit. These are design conclusions from the cited contract and fixtures, not runtime passes. [Contract:217–256][contract]

I did not elevate a speculative decision-expiry race into another blocker: pinned DT already requires live preconditions to be rechecked at effect application. Likewise, current missing implementations and the required DT/HB main-landing waits are not defects in TD-1b. The required implementation, integrated R, live adoption, migration shadows and package qualification remain with their existing owners and stages. [DT:161,181–185][dt]; [cards:95–115][cards]

The report changes only this file. The dispatcher must verify and dispose of each finding, preserve the current review allowance, and route any cross-project requirement to its actual owner. The reviewed implementation target remains `242e1c89681bf5d5c2d83af1fef377efa9631200`; no product, test, task-row, package-pin or owner-decision change accompanies this verdict.

[review-post]: https://github.com/banodoco/otto/issues/177#issuecomment-7575817499
[go-post]: https://github.com/banodoco/otto/issues/177#issuecomment-7575717092
[merged-post]: https://github.com/banodoco/otto/issues/177#issuecomment-7574832834
[compare]: https://github.com/banodoco/otto/compare/66c24796f87bf6aac7ce0e798e975ac4ed599faf...242e1c89681bf5d5c2d83af1fef377efa9631200
[project-tree]: https://github.com/banodoco/otto/tree/242e1c89681bf5d5c2d83af1fef377efa9631200/dev/projects/task-dispatch-and-flow
[contract]: https://github.com/banodoco/otto/blob/242e1c89681bf5d5c2d83af1fef377efa9631200/dev/projects/task-dispatch-and-flow/contract.md
[cards]: https://github.com/banodoco/otto/blob/242e1c89681bf5d5c2d83af1fef377efa9631200/dev/projects/task-dispatch-and-flow/cards.md
[plan]: https://github.com/banodoco/otto/blob/242e1c89681bf5d5c2d83af1fef377efa9631200/dev/projects/task-dispatch-and-flow/plan.md
[inputs]: https://github.com/banodoco/otto/blob/242e1c89681bf5d5c2d83af1fef377efa9631200/dev/projects/task-dispatch-and-flow/inputs.md
[tasks]: https://github.com/banodoco/otto/blob/242e1c89681bf5d5c2d83af1fef377efa9631200/dev/projects/task-dispatch-and-flow/tasks.md
[fixtures]: https://github.com/banodoco/otto/blob/242e1c89681bf5d5c2d83af1fef377efa9631200/dev/projects/task-dispatch-and-flow/evidence/td-1b-fixtures.json
[tests]: https://github.com/banodoco/otto/blob/242e1c89681bf5d5c2d83af1fef377efa9631200/dev/projects/task-dispatch-and-flow/evidence/td-1b-tests.md
[evidence]: https://github.com/banodoco/otto/blob/242e1c89681bf5d5c2d83af1fef377efa9631200/dev/projects/task-dispatch-and-flow/evidence/td-1b.md
[source-tests]: https://github.com/banodoco/astrid-dev/blob/379d61682c0dcaa710fa494f2bd4dafb3a8e419a/scripts/test_dev_transitions.py
[dt]: https://github.com/banodoco/otto/blob/d43f9cd16d60a4f0b2a7d6f7b6f959bb258746ca/dev/projects/declared-transitions/contract.md
[hb]: https://github.com/banodoco/otto/blob/a4bc26c2b2f8c15a92935cb34b16fdb2aa6419a6/dev/projects/agent-hosts-and-boards/evidence/hb-1.md
[p-config]: https://github.com/banodoco/otto/blob/6587318bf07f201d215f6ca859b29c3777e3d076/otto/config.py
[release]: https://github.com/banodoco/otto/blob/d917f97d4de4ae0fa287729096cb254d108f571c/dev/releases/dispatch-mechanism.md
[packaging]: https://github.com/banodoco/otto/blob/242e1c89681bf5d5c2d83af1fef377efa9631200/pyproject.toml
[test-tree]: https://github.com/banodoco/otto/tree/242e1c89681bf5d5c2d83af1fef377efa9631200/tests
