# Task dispatch and flow — TD-1b mechanism contract

**State:** specification candidate for RS1. No dispatch implementation, adoption, independent review, package publication or consumer pin is claimed. **Author:** transitions-dispatch-TD-1b. **Base:** `66c24796f87bf6aac7ce0e798e975ac4ed599faf`. [Final cards](cards.md), [worked fixtures](evidence/td-1b-fixtures.json), [test inventory](evidence/td-1b-tests.md) and [proof record](evidence/td-1b.md) are parts of this contract. The existing tasks table retains progress and dependencies; its “set at TD-1b” scopes resolve to the final cards. This task changes no existing task row.

## 1. Authority, evidence and source identities

The assigned task, lane brief and its standing rulings bound this design. RS1 follows TD-1b and gates TD-7. TD-7 also waits for **DT-2 and HB-2a/HB-2b landed on main**; TD-2a waits for **HB-3 landed on main**; TD-4 waits for **HB-4 landed on main**. R follows TD-2b, TD-3, TD-4 and TD-6b and gates TD-5a. TD-5b remains held for the owner's landing ruling. Reading an upstream proposal does not satisfy a landing gate.

Every source used for this design is frozen below. Relative links within this project denote the same candidate as this contract; they are not claims about moving main. Historical PR links retained in the plan are provenance from these pinned planning records, not independently rerun evidence.

| Key | Repository and exact commit | Sources and use |
| --- | --- | --- |
| B | `banodoco/otto` `66c24796f87bf6aac7ce0e798e975ac4ed599faf` | Task base; [TD-1a](https://github.com/banodoco/otto/blob/66c24796f87bf6aac7ce0e798e975ac4ed599faf/dev/projects/task-dispatch-and-flow/evidence/td-1a.md), this project's plan/inputs/tasks and current package seams. |
| M | `banodoco/otto` `1929c585245598720f87d140cc37ccb0dfde43a7` | [Lane brief](https://github.com/banodoco/otto/blob/1929c585245598720f87d140cc37ccb0dfde43a7/dev/releases/dispatch-mechanism/briefs/transitions-and-dispatch.md), [bootstrap](https://github.com/banodoco/otto/blob/1929c585245598720f87d140cc37ccb0dfde43a7/dev/releases/organisations/references/astrid-execution.md), operating contract, current task/progress records, DT/HB plans and tasks. This is the observed main snapshot, not the task base. |
| A | `banodoco/astrid-dev` `379d61682c0dcaa710fa494f2bd4dafb3a8e419a` | [otto_dev.py](https://github.com/banodoco/astrid-dev/blob/379d61682c0dcaa710fa494f2bd4dafb3a8e419a/scripts/otto_dev.py), [task_flow.py](https://github.com/banodoco/astrid-dev/blob/379d61682c0dcaa710fa494f2bd4dafb3a8e419a/scripts/task_flow.py), [astrid_dev.py](https://github.com/banodoco/astrid-dev/blob/379d61682c0dcaa710fa494f2bd4dafb3a8e419a/scripts/astrid_dev.py), and the [231-method test corpus](https://github.com/banodoco/astrid-dev/blob/379d61682c0dcaa710fa494f2bd4dafb3a8e419a/scripts/test_dev_transitions.py). Re-read at TD-1a's exact pin; no astrid-dev command executed. |
| D | `banodoco/otto` `d43f9cd16d60a4f0b2a7d6f7b6f959bb258746ca` | [DT-1 contract](https://github.com/banodoco/otto/blob/d43f9cd16d60a4f0b2a7d6f7b6f959bb258746ca/dev/projects/declared-transitions/contract.md) and [inventory](https://github.com/banodoco/otto/blob/d43f9cd16d60a4f0b2a7d6f7b6f959bb258746ca/dev/projects/declared-transitions/evidence/dt-1.md), observed on its project branch. Specifications, not shipped DT-2 interfaces. |
| H | `banodoco/otto` `a4bc26c2b2f8c15a92935cb34b16fdb2aa6419a6` | [HB-1](https://github.com/banodoco/otto/blob/a4bc26c2b2f8c15a92935cb34b16fdb2aa6419a6/dev/projects/agent-hosts-and-boards/evidence/hb-1.md), observed on its project branch. Specifications, not landed HB implementations. |
| W | `banodoco/astrid-dev` `16146226611552b125b227b1c8d9b9d4ae3624bc` | [ChatGPT task procedure](https://github.com/banodoco/astrid-dev/blob/16146226611552b125b227b1c8d9b9d4ae3624bc/agent/roles/worker/chatgpt-task.md), worker, manager quality principles, run contract and pipeline, read through M's Otto bindings. |
| P | `banodoco/otto` `6587318bf07f201d215f6ca859b29c3777e3d076` | Installed check pin `v0.4.0`, read from B's `dev/otto.toml`. Not changed here and not confused with source checks. |

Non-Git authority receipts are board #177's [GO](https://github.com/banodoco/otto/issues/177#issuecomment-7573472141), [RESERVE](https://github.com/banodoco/otto/issues/177#issuecomment-7573666133) and [TD-1a MERGED](https://github.com/banodoco/otto/issues/177#issuecomment-7572126084), read by exact comment identity. These cannot be assigned Git SHAs. The evidence record names the observed cursor and retrievals.

At B/M, `otto/boards.py` validates envelopes and leaves bodies opaque; `otto/transitions.py` has string guards and idempotent effects; `otto/records.py` and `otto/relationships.py` provide record/graph identities. Dispatch, body schemas, actor resolution and typed decisions are **not already implemented**. The design below is the required consumer contract for the main-landed DT/HB additions, with adapters confined to the TD-owned port module. It does not impose unapproved edits on another project.

## 2. Approach and challenge

Build one invocation-local `DispatchSnapshot`, backed by canonical records, one complete HB board observation and DT-2's once-per-invocation reader. Every consumer takes that object. None consumes another command's rendered lines or independently parses Progress, an actor label, a proof post or a dependency. Rendering is the last step. Generic dispatch rules live in Otto; workspace authority, route values, proof venues and source-specific legacy conversion remain declared or registered workspace policy.

Keep three facts distinct: **task lifecycle**, **custody/next substantive mover**, and **delivery evidence**. A queue receipt cannot claim a worker ran; a late delivery receipt cannot erase a newer stop. A blocked worker keeps custody but consumes no writer slot. A closed task can have a stale table projection without becoming open again. Evidence carries exact scope and source; missing board pages or ambiguous actors produce explicit unknowns and refuse dependent writes, rather than looking like an empty queue.

The hard parts are causal ordering across delivery and work, simultaneous admission against one shared pool, exact per-repository proof identity, and agreement among consumers that arrive in different cards. Fixtures specify each separately. Each build card proves its delivered interface; **only R** runs the completed cross-reader agreement fixture. No earlier card acquires a circular dependency on a later renderer or queue.

### Corrections to the inventory assumptions

1. A's CLI has no `task queue`. TD-6b is new mechanism; there is no queue copy to delete at migration.
2. A's `_DEV_OPEN_STATES` excludes blocked holders, unlike the stale documentation cited by TD-1a. The normative slot rule below follows the accepted plan and code, not that prose.
3. A's `lane_flags` assigns NO CLOSE to the orchestrator, but this project's accepted plan assigns it to the lead. The declaration uses the **lead**. This is an explicit policy difference in shadow results.
4. The Plan 38 and Plan 125 continuation exceptions stay local. General status and dependency logic must not learn their IDs, releases or decision URLs.
5. A's permissive claim past unresolved prose and its historical body-spelling tolerances are not normative. Unresolved prose is CHECK; new writes require the canonical type form. The inventory preserves each source ID and identifies these differences. No old assertion is changed here. A later migration needs the appropriate recorded disposition before changing an old assertion; an unexplained difference prevents that family's switch.
6. DT-1's DIV-1–5 distinguish current simplified close behavior from its stricter future evidence oracle. `task close` remains outside this project's command migration. TD-7 consumes a verified terminal event from the registered closure rule; it does not duplicate or weaken DT's review, cleanup or proof rules.

## 3. Declaration and interface boundary

### 3.1 Opt-in, location and authorship

Proposed new TD-owned `[dispatch]` configuration contains only `manifest = "transitions/dispatch/manifest.toml"`. It is absent by default. The manifest is beneath the transition directory but **not a direct child**: DT-2 scans only direct command TOML files, so it must not mistake a dispatch manifest for a command. DT-2's closed command schema remains unchanged.

The version-1 manifest declares: scope relation names; named actor/card/authority bindings; event forms; statuses and their moves; readiness rule IDs; routes and shared pools; a reference to HB-3's slot table; a reference to HB-4's thresholds; decision kinds; the known-red register binding; views and obligations. Unknown keys/types/versions, conflicting IDs, unresolved registrations, cycles and missing owners produce located errors. The manifest uses fixed literals and named DT rule registrations, with no executable expressions, import paths, free-text conditions, shell or interpolation. Scope selectors and predicates are registered typed functions, not a second language.

TD-7 owns manifest parsing, the event/status section and the common decision-kind declaration boundary, including the condition-confirmed registration and reader. Later cards add only their named sections and kind-specific registrations/validators; TD-7 resolves named registrations through DT-2 and does not import command implementations. Cadence values are authored **once in HB-3's slot table**, never copied into this manifest, launch prompts or view defaults. Type bodies have one schema/form registration; HB writes, TD reads, and formatting help use that registration. Astrid's existing `submit-formats.json` remains its own authored format source until its migration explicitly selects the new form adapter; do not copy it into a second editable schema.

Public Python type names below specify semantic data shapes; they are to be implemented in the TD-owned files in [cards](cards.md). They are not claims about current imports. `otto/dispatch_ports.py` is the only bridge to the actual landed DT/HB signatures. If those contracts materially differ, TD-7 reports the exact discrepancy for the manager/Lead; it does not alter an upstream gate or silently add another reader.

The manifest's closed top-level keys are `version`, `bindings`, `scope`, `forms`, `statuses`, `moves`, `readiness`, `routes`, `pools`, `cadence`, `health`, `decision_kinds`, `known_red`, `views`, `signals`, `obligations`. `version` is integer 1. Optional later-card sections may be absent until selected; absence never creates permissive defaults for an invoked feature. Each named collection is an array of closed tables with unique `id`. Every table includes a located `source`. Rule names resolve through DT-2's registry; body `schema` and `formatter` names resolve through HB's form registry, via the TD-owned port. Neither accepts imports. Required fields are:

| Table | Fields in addition to `id` and `source` |
| --- | --- |
| bindings | `cards`, `actors`, `authority`, `boards`, `proofs`: registered reader/port names; one table, no `id` required. |
| scope | `workspace`, `release_lane_relation`, `lane_project_relation`, `task_owner_binding`: fixed canonical refs/names; one table. |
| forms | `board_type`, `event_kind`, `schema`, `formatter`: named HB form registrations. No inline regex or alternate parser. |
| statuses | `terminal` boolean, `next_mover` resolver name, `charge` rule name. |
| moves | `event`, `from` array of status IDs, `to` status ID, `guard` predicate name. More than one matching move is a conflict, not declaration-order precedence. |
| readiness | `rules` ordered predicate names, `condition_decision` registration; one table. The registration must resolve to TD-7's `condition-confirmed` reader for the declared manual-readiness gate, with its scoped checker/authority binding. Findings carry named READY/HELD/WAITING/CHECK/DONE categories. |
| routes | `host`, `account`, `model_binding`, `allowed_work` array, `capabilities` array, `limit` nonnegative integer or explicit `"unlimited"`, `state` (`available`, `limited`, `held-until`); optional `until` UTC instant only for held-until, `fallback` route ID. |
| pools | `routes` array, `limit` nonnegative integer or explicit `"unlimited"`, `coordinator_binding`, `store` contained durable path; explicit `lane_limits` and `new_starts_per_slot` maps of lane ID to nonnegative integer or explicit `"unlimited"`. An omitted limit is an error. Unlimited in one dimension does not bypass a finite bound in another. |
| cadence / health | `slot_table` / `thresholds`: canonical registered source references respectively; one table each. No copied minutes or thresholds. |
| decision_kinds | `resolver`, `allowed_gate_ids` array, `authority` resolver. A gate not in the exact allowlist is not satisfied. |
| known_red | `record_binding`, `steward`, `matcher`: registered names/canonical role; one table. |
| views | `scope` canonical ref, `window_seconds` positive integer, `metrics` and `signals` arrays; optional `owed_by` canonical role. |
| signals | `predicate`, `subject_key` resolver, `owner` resolver, `clear` predicate, `action` transition ID, `due` table. |
| obligations | `signal` ID, `owner` resolver, `clear` predicate, `action` transition ID, `due` table, `escalation` ordered role refs. Must agree with its signal's owner/action; no independent restatement of the predicate. |

A `due` table has exactly one of `seconds` (positive integer) or `served_slots` (positive integer plus `role`); it is evaluated using HB's observed clock/slots. The minimal event/status fragment below is syntactically TOML and deliberately incomplete as a running workspace: the named registrations and omitted sections are supplied by the owning cards. It demonstrates declarations beside commands without changing DT's command schema. The worked JSON supplies actual input/output oracles for the registered rules.

```toml
version = 1

[[forms]]
id = "proof"
source = "transitions/task-accept.toml"
board_type = "READY-PROOF"
event_kind = "proof"
schema = "dispatch.proof-form"
formatter = "dispatch.proof-format"

[[statuses]]
id = "active"
source = "transitions/dispatch/manifest.toml"
terminal = false
next_mover = "dispatch.worker"
charge = "dispatch.worker-charge"

[[statuses]]
id = "proof"
source = "transitions/task-accept.toml"
terminal = false
next_mover = "dispatch.proof-decider"
charge = "dispatch.no-worker-charge"

[[moves]]
id = "holder-proof"
source = "transitions/task-accept.toml"
event = "proof"
from = ["active"]
to = "proof"
guard = "dispatch.current-holder-proof"
```

### 3.2 Snapshot and source identities

`read_dispatch(invocation, ports) -> DispatchSnapshot` is registered as `dispatch.snapshot` in DT-2's reader registry. The immutable result contains:

| Field | Contract |
| --- | --- |
| `identity` | Workspace/repository identity, selected full source SHA, relevant record/config digests, run, UTC observation time and clock source. |
| `coverage` | Per logical board/segment completeness and frontier; source reads and errors. A failed page is partial, never an empty successful list. |
| `capacity` | Read-only `CapacityObservation` per relevant pool: verified store identity/revision, coverage, pending/unknown receipts, reconciled identity links and persisted starts; shared allocation-charge projection. Not inferred from board absence. |
| `scope` | Canonical workspace/release/lane/project/task refs, membership edges and source locations. |
| `actors` | Canonical role plus session/binding generation, aliases from trusted records, authority scope and location. |
| `events` | Deduplicated validated typed task and scope events (§4.1), native identities, content digests and causal references. Invalid observations stay in diagnostics, not the reducing stream. |
| `scope_signals` | TD-7's immutable typed `ScopeSignal` facts derived from scope events: canonical scope/root subject, one owning role, opening evidence, allowed clearing action, verified resolution (or none), and source coverage. Open and resolved subjects retain their exact provenance. TD-6b consumes these facts; they are not a second board feed. |
| `tasks` | Stable row identity and digest, typed dependencies and proof requirements, lifecycle, reservation attempt, holder, next mover, pending delivery, readiness and source evidence. Removed rows retain a tombstone for outstanding custody. |
| `decisions` | Verified exact-subject decision evidence and known-red entries, including invalid/expired findings. TD-7 reads and validates preclaim condition decisions against the current task/card/source, independently of any reservation or TD-3 command reader. |
| `findings` | All independent located gates, decisions and unknowns, with responsible role and clearing action. |

Dependencies refer to exact task/record IDs or typed evidence requirements. Ranges, whole-project dependencies and legacy textual clauses are normalized by a workspace rule at the boundary, not by each consumer. A plain sentence without confirmed typed evidence yields CHECK. For a manual-readiness condition, the snapshot obtains the verified decision from the same authoritative observation/registered reader and applies §6.1 before computing readiness, even when the task is unheld. A condition decision recorded or revoked through the typed event stream is the narrow exception to §4.1's attempt requirement: its `task` and exact decision subject/ID are required, `attempt` is absent, and the same closed kind form and authority checks apply. It cannot move custody or manufacture a reservation. Missing or cyclic dependencies are findings. A project outside any lane appears under `unassigned`; its tasks remain visible. A project legitimately included in more than one view contributes once to workspace/release totals (set union by TaskRef), and consumes capacity once by allocation ID. Ambiguous operational lane/dispatcher ownership refuses admission rather than selecting the first relationship.

For each relevant configured pool, TD-7 owns the public `CapacityObservationPort` in `otto/dispatch_ports.py`: `observe_capacity(invocation, pool_ref, board_frontiers) -> CapacityObservation`. Its immutable result carries canonical pool and coordinator/store identity (including binding generation), monotonic store revision, and coverage (complete/partial/unavailable, covered pools/routes/lanes and board frontiers, with located errors). A complete observation is a consistent read at one store revision, covering every relevant receipt and reconciliation link for that pool, not just the caller's lane. It includes persisted per-slot start usage. Each receipt carries stable operation and allocation IDs, canonical TaskRef, lane/route/pool and intended worker binding, admission ticket, expected typed event identity (and exact attempt for an existing reservation), pending/unknown/confirmed/refused outcome, and any verified eventual event/attempt/allocation linkage. An intended identity is not evidence that an event or attempt exists. Store observations do not create or move task lifecycle state.

The shared reader obtains that input once per relevant pool for the same invocation, and reduces it with the validated board events into the snapshot's single allocation projection (§4.3). The port is read-only: no reserve, POST, reconciliation write, cursor update or launch. TD-7 defines the named optional capacity-observer registration and tests the seam with a fake store; TD-2b supplies the real `CapacityStore` observer and binds it through the reserved `bind_capacity_store` registration hook (§5.3 and [cards](cards.md)). TD-7 and early views have no import or dependency on TD-2b. If the binding is absent, unverified, partial or fails, the affected capacity coverage is unknown; retain known charges as a lower bound, do not report exact free slots, and refuse affected allocations. A complete board alone is not complete capacity coverage. No second task parser, independently calculated writer count, or store read by a view or preview is permitted.

### 3.3 Actors

`ActorKey = (role_ref, session_ref, binding_generation)`. Role refs include their authority scope. Aliases may include a mailbox and a native session ID, but only a trusted run/session record binds them. A mailbox in scope alpha and the same label in beta are not equal by spelling. An actor resolving to zero or multiple bindings is unknown; no holder, releaser or decider check passes. A role replacement does not inherit the previous session's custody automatically.

The resolver is used by TD, DT's holder/authority predicate, and HB's transport binding. Board headers identify routing claims, not authentication. Verified provider identity plus configured authority/binding evidence is required for state-moving and decision events. The fixture alias `alpha-orchestrator` and `session-orch-a` resolves to the same ActorKey; a copied header from an unbound session does not. This permits an orchestrator to hold its own card without mistaking it for a worker slot when no worker binding exists.

## 4. Events, status and projection

### 4.1 Canonical event shape and write-time checks

A typed dispatch payload is a closed union selected by the registered `kind` and board type. Common required fields are `version`, `event_id`, `kind`, `run`, `actor`, `subject`, `causes` and `data`. Task kinds in §4.2 continue to require `task` (fully qualified TaskRef) and `attempt` (reservation event, not a card-name prefix), except for the explicitly attempt-free preclaim condition-confirmed decision-recorded/revoked form in §6.1. Task decision kinds must also meet the exact kind-specific subject requirements of §6.1. The task subject names the affected holder/decision/operation. Scope kinds in §4.1.1 instead require `scope` and a scope-message subject; `task` and `attempt` are forbidden, including null/sentinel values. `causes` contains exact event IDs or native comment refs resolved once; `data` is validated by the selected kind's closed form. Unknown/foreign fields, kind/type mismatch or absent required fields refuse; no fallback between variants. The HB envelope remains its existing eight fields. The observation derives provider creation time, native source and exact body digest; the caller cannot supply authoritative ordering or source identity.

The fixture JSON generally contains **normalized events**, with source time and identities already supplied by a fake HB port; E13 explicitly supplies fake native board comments to exercise the actual registered forms and reader before normalization. Neither is an alternative production wire format. The production workspace form can render prose around its canonical typed payload, but the prose is never parsed back as policy. All required identifiers, full SHAs, proof lists, note references, repository names and reason fields have declared types. Each mismatch is refused before POST with the field path and the required form. A post claiming RESERVE but carrying only READY-PROOF data is refused. Historical invalid observations are displayed with a repair owner and cannot change state.

Identity is `(workspace, run, logical_board, event_id)`, with native comment/segment provenance retained. An exact replay is one event. The same identity with another body/destination/actor is a conflict. An edit does not replace prior authoritative evidence. Corrections are new typed events explicitly referencing the prior event, subject to the same authority. HB owns pagination, continuation verification, content-bound sends and uncertain-send reconciliation; TD does not implement a transport or advance a delivery cursor.

Within an attempt, causal predecessors must exist and match scope. Use provider creation time and stable native ID as the deterministic order for independent observations, then validate causal constraints. Missing causes, contradictory concurrent moves or duplicate live reservations are conflict findings, not “latest string wins”. A snapshot with uncertain custody refuses admission/claim/accept for the affected task; incomplete coverage of a shared capacity pool also refuses **new allocations in that pool**. Independent fully observed pools can still be displayed and checked.

### 4.1.1 Scope messages (no task or reservation)

Scope kinds use the existing form registry and HB observation, not a parallel raw-message parser. `scope` is an exact canonical workspace, release, lane or project ref resolved from the scope graph; it must be permitted by the trusted logical-board binding for that run (an explicitly allowed descendant is valid, an unrelated scope is not). The payload's `event_id` must equal the HB logical `message_id`; `actor` must resolve to the verified sender ActorKey from §3.3. The sender must be permitted to post this kind at that scope; an opening's `owner_role` must resolve uniquely to the addressed, responsible canonical role in that scope through the declared owner/authority binding, including the addressed session where applicable. A mailbox or quoted approval is not proof of authority. The owning role is stable across authorized session handoffs, but a resolver must prove its current binding.

The closed payload `subject` for these kinds is `{logical_board, event_id}` (the root message, not a task ID); `causes` is an array of exact logical board/event or native repository/issue/comment refs. For an opening, subject is its own logical identity on the observed board and causes is empty. The reader derives the full normalized root subject from that observation: canonical scope + logical board/event ID + exact native repository, issue/segment and comment ID, retaining body digest and source evidence. A resolution names the same logical root, with exactly one cause resolving to that root; its HB reply_to must resolve to the same root. All refs must agree in workspace/run/scope and kind. A native ref is an alias only when the observed logical/native identity agrees; same text, short ID, different board or continuation replay never creates another subject. No caller-supplied native provenance for an opening is trusted. The existing §4.1 identity/conflict rule applies.

| Kind (worked workspace board type) | Closed `data` fields | Authority and reduction |
| --- | --- | --- |
| `scope-ask-opened` (REQUEST) | `owner_role`, `request_kind` (action, decision or permission), nonempty `summary` | Authorized asker addresses the exact allowed decider/responsible role; opens one unanswered-ask signal for this subject. |
| `scope-fault-opened` (TOOL-FAULT) | `owner_role`, nonempty `summary`, nonempty `evidence_refs` | Authorized reporter addresses the exact responsible repair role; verified fault evidence opens one tool-fault signal for this subject. |
| `scope-ask-resolved` (DECISION) | `disposition` (answer, withdraw or supersede), nonempty `evidence_refs`; `replacement` (exact logical root ref) required only for supersede | Answer requires the exact allowed decider and evidence of the substantive answer/decision. Withdrawal or supersession requires the authorized original asker; supersession additionally references a distinct, already verified replacement ask at the same scope. Ends only the addressed ask; the replacement has its own identity. Permission evidence must come from the actual authority, not a relay. |
| `scope-fault-resolved` (DONE) | `disposition` (repair or authorized-disposition), nonempty `evidence_refs` | Exact responsible role with current repair/disposition authority and verified evidence for this fault; ends only the addressed fault. |

The type names in this table are the worked declarations, not global transport defaults; a workspace registers each selected board type/schema/formatter with HB, including its non-default types. An ordinary STATUS or ACK, even with exact reply_to, remains informational and clears neither kind. Text alone never constitutes a resolution. The evidence refs of a reducing event must resolve to verified evidence for that exact subject and allowed action, and a resolution must causally follow its root in the verified observation. Missing, foreign, later/unverified root, wrong actor/authority, wrong scope/subject/kind, conflicting identities or missing/unverifiable evidence are located diagnostics, not reducing events. An observed open root is not silently cleared by an incomplete read; coverage/unknown remains explicit.

TD-7 reduces these validated events once, separately from task moves, into `ScopeSignal` values: signal kind (`unanswered-ask` or `tool-fault`), canonical scope/root subject, stable signal identity `(workspace, run, scope, signal_kind, logical_board, root_event_id)`, exact owning role and authority binding, opening actor/event/evidence, declared clearing action, verified resolution actor/ref/evidence or none, and coverage. Open status means no verified applicable resolution; resolution never modifies another signal. Scope signals do not create a task, attempt, holder, worker charge or task lifecycle metric. They are in the same `dispatch.snapshot` as task facts. E13 traces fake native Lead-board REQUEST and TOOL-FAULT through the actual HB form registration/normalization and TD-7 reader, with informational replies, independent bad-resolution controls, and exact authorized answer and repair. Q02 consumes the typed snapshots; J03/J04 at R exercise the real joined queue/CLI.

### 4.2 Moving events and guards

| Kind | Required data/authority | Reduction |
| --- | --- | --- |
| `reserved` | Task/source/base, holder ActorKey, intended worker binding or explicit chatless role, route, admission ticket where needed, stable operation ID; authorized dispatcher/holder rule | Creates one attempt; rejects existing live custody or terminal task. A pending launch may reserve capacity, but does not prove a running worker. |
| `started` | Exact reservation cause, actual binding/chat reference, base, launch evidence; holder itself or authorized dispatcher | Marks that attempt started exactly once. A holder's own start counts. |
| `progress` | Exact attempt/holder, evidence refs; optional explicit `resumes` stop/instruction cause | Updates activity. It clears an ordinary work stop only when the declared moving rule and exact stop cause permit it. It cannot clear a permission refusal or an undelivered unrelated instruction. |
| `proof` | Per-repository candidate/base/branch and proof receipts, claims left, holder-chain evidence; authorized holder | Stops substantive work; sets current proof and next mover to the configured proof decider. |
| `blocked` | Stable reason/gate, needed role/action, evidence and optional outside expected time | Stops work, retains custody and sets the actual decider/outside wait. |
| `answered` / `resume-requested` | Exact stop cause, authorized deciding role, decision/instruction identity and permitted scope | Answers that stop. If worker action is required, queues its resume for admission. A reply is not delivery or completed action. |
| `resume-admitted` | Exact instruction/attempt and committed admission ticket | Allocates the resume once and sets worker as substantive next mover; delivery remains outstanding. |
| `delivery-observed` | Exact instruction, binding generation, HB result/receipt and content digest | Updates only that instruction's delivery fact. Queued/read/unknown cannot assert work resumed. Accepted/woken/resumed evidence may clear only the exact old stop, never a later stop. |
| `nudge` | Exact current attempt and authorized supervisory actor | Shows pending nudge without transferring custody or consuming another slot. |
| `released` | Exact current attempt and holder, reason, per-repo branch/head or explicit none, preserved notes, authorized release/custody evidence | Ends that attempt. An older or different holder's release frees nothing. A removed row can be released without editing a nonexistent row. |
| `merged` / `terminal-record-confirmed` | Exact task, accepted heads and proof/closure receipt checked by the registered closure rule | Terminal done wins over outstanding reservation/activity. A stale record tick is a projection finding, not a dependency hold. A verified historical main closure can seed this typed terminal fact. |
| `decision-recorded` / `decision-revoked` | Exact gate/subject/kind and authorized decider evidence | Changes decision availability; does not by itself claim a worker acted. |

Payload form names map workspace board types to these kinds. There is no rule that any STATUS, ACK, ANSWER, quotation or “ACCEPT” substring moves state. A legacy adapter may normalize the selected source's STATUS/ACK form **once** during migration, with source and resulting event captured for shadow comparison. It cannot broaden the strict reader.

### 4.3 State table and the next mover

Lifecycle (`open`, `done`, `removed`) is separate from the holder state below. The base status/move definitions are delivered by TD-7. TD-2a resolves routes, slot metadata and actual mover bindings; TD-4 renders them. State IDs and moving rules are declarations beside the transitions. The following is the worked workspace declaration, not a hard-coded vocabulary for every workspace.

| Holder state | Substantive next mover | Writer charge |
| --- | --- | --- |
| unheld / released | Dispatcher for a start, or explicit owner/outside gate | 0 |
| unstarted, admitted launch | Assigned worker binding; dispatcher separately owes delivery | 1 reservation charge until started/released/reconciled |
| active | Worker | 1 |
| stale / nudged | Worker retains custody; supervisor owes diagnosis/stop decision | 1 until evidenced stop/release; silence never frees a possible writer |
| blocked / waiting-decision | Named decider (or outside wait with expected time) | 0; stopped-holder custody remains |
| proof | Configured proof decider, normally orchestrator in this witness | 0 |
| resume-waiting | Dispatcher | 0 |
| resume-admitted | Worker; dispatcher separately owes delivery | 1, even before delivery |
| route-held | Outside route availability until exact time; dispatcher owes reassessment | 0 only for confirmed stopped work; an active/unknown worker is still charged |
| chatless role-held | Recorded orchestrator/other role, with no worker binding | 0 |
| released / done | No worker; any projection/reconciliation owner remains separately visible | 0 |

`writer_charge` is a shared projection from next mover plus evidenced allocation/binding. It never counts a blocked holder as active, or a chatless orchestrator as a worker. A pending committed allocation is displayed explicitly, so a launch cannot escape the cap by lacking a started ACK. An uncertain launch/release keeps a conservative reservation charge and an `allocation-unknown` finding; neither open-writer metrics nor history are silently fabricated. Views and admission display the same active, reserved and unknown-charge components, from the snapshot's allocation projection. Project a union by canonical allocation identity, with each charged allocation in exactly one component (active, reserved, or unknown), never a sum of the receipt count and the board count. A committed pending POST with no visible event is a reservation charge; an unknown POST is an unknown charge of one even on a complete board. It does not fabricate a reservation, started worker, or lifecycle event. Reconcile only an exact verified event/receipt link: operation and allocation identity (via the receipt's stable event/ticket linkage), task, pool/route/lane, binding and applicable attempt must agree. For a POST-only uncertainty, the exact visible reservation transfers its charge from unknown to reserved, then a confirmed start to active; other unresolved launch/release uncertainty retains its conservative charge. A verified stop/release or definite no-effect refusal ends the appropriate charge, not mere absence or a new operation ID. Conflicting or missing identity/coverage is a finding; no speculative deduplication or newly free capacity. This shared projection and its coverage come from one snapshot even when an allocation has no visible reservation.

Worked causal example E01: reserve 09:00; start 09:01; BLOCKED b1 09:10; authorized resume r1 09:20; admit 09:21; holder proof p2 acknowledging r1 09:22; delivery ACK for r1 09:23. Final state is **proof**, next mover orchestrator, charge 0, current stop p2. Replacing p2 with another BLOCKED keeps that newer block. E02 accepts a started event authored by the holder. E03's verified MERGED makes a dependency done before Progress is regenerated. E04 releases a removed row with notes intact. E05 rejects a release for an old attempt. E06 treats a verified main terminal record as terminal even if a reservation has no matching MERGED comment.

## 5. Cadence, routes and admission

### 5.1 Cadence and host observations

Reference HB-3's `slot_id`, `schedule_version`, `scheduled_for`, binding generation and tick receipt. A late host serves the slot it was assigned; wall-clock minute matching must not discard the tick. One `(binding, slot_id, schedule_version)` can commit starts once. Duplicate triggers and process restarts preserve consumed starts. No catch-up burst, adaptive tick or second schedule is created by dispatch.

HB-3 owns schedule syntax, launch-prompt generation and measured expected delay; HB-4 owns missed-slot thresholds. TD-2a consumes them. Two **completed elapsed scheduled opportunities** with the orchestrator as next mover open its obligation; one late tick is not two. Unknown schedule evidence stays unknown, not healthy. Bounded workers are not automatically assigned recurring check-ins.

Each route records host/account/model-binding IDs, allowed work kinds/capabilities, its explicit concurrency limit and state: available, temporarily limited, or held until an explicit UTC instant. A configured `"unlimited"` route supports the source's uncapped Ember policy without inventing a numeric ceiling; a finite shared-pool, lane or per-slot limit still applies. A temporary limit causes one tick's wait; two consecutive served-slot limits propose replacement, subject to confirmed custody transfer and actual authorized fallback. A time hold bars starts and resumes on that route until expiry. An already-running task is not assumed stopped. Fallback is selected only from declared compatible routes and authority, with a new binding/charge transfer; no invented model, spend or permission.

### 5.2 Eligibility is not an allocation

`evaluate_admission(snapshot, slot, scope) -> AdmissionPlan` is pure. A plan includes snapshot/config/frontier identities, relevant capacity store identities/revisions and coverage, ordered eligible resumes then starts, every refusal, projected per-route/pool/lane usage and consumed starts. Its before-charge is the snapshot's shared allocation projection, including unmatched pending/unknown receipts; it cannot query the store separately. `task ready --free` displays this proposal; reading it does not reserve anything. Sort resumes by instruction event order, then starts by declared priority, row order and TaskRef. Resume order is deterministic across lanes inside the pool.

Readiness is one stored result: READY, HELD, WAITING, CHECK or DONE, with located reasons. An unresolved prose condition is CHECK everywhere. An owner-computer card is not worker-eligible even if other fields are ready. Links to another repository are evidence, not an extra write repository; repositories come from the explicit card binding. Excluded/queued projects remain visible with an activation owner and contribute no start candidates. Two-repository work requires its declared route capability and exact per-repo bases, rather than a substring in a lane line.

### 5.3 Committing an allocation and enforcing a shared cap

`commit_admission(plan, operation_id, capacity_store)` revalidates the exact live preconditions and commits under **one serialized writer domain per shared pool**. Staggered ticks alone are not mutual exclusion. TD-2b owns a small durable `CapacityStore`: pool revision, committed operation IDs, per-slot starts and pending allocation receipts. This stores admission effects and uncertain results, not a second task-status parser. Finalized task state still comes from typed events. TD-2b implements the read-only observer of §3.2 against this store and registers the actual binding through TD-7's named port; the pure snapshot/charge join remains TD-7's. Reconciliation persists the exact operation/allocation/event link and retains it for observations against a board frontier that has not yet seen the event. In particular a receipt cannot disappear from the observation merely because the store learned a later event ID: until that event is present and validated in the reader's covered frontier, its conservative charge remains (or coverage is explicitly unknown and allocation refuses). If the two source observations cannot be joined with sufficient coverage, report unknown, not zero. No read mutates the store to perform this handoff.

The initial supported store is one trusted coordinator host's durable directory, protected by an interprocess lock and atomic replace with expected revision. All dispatchers sharing a pool must use that same verified writer domain. A host without it can preview, but allocation refuses `capacity-coordinator-unavailable`; do not pretend two independent local files enforce one account cap. Network/distributed coordinators are not introduced by this card. The workspace names the coordinator binding and custody; moving it requires reconciliation of pending allocations and the owner of that resource.

Within the guard, re-read only the relevant pool revision, current allocation receipts, source/config identity, slot consumption and affected custody preconditions. If the snapshot changed, refuse stale-plan and recompute on a fresh invocation. Record the allocation operation before posting its reservation through HB-2b. Unknown post/launch outcome retains its charge and is reconciled under the same identity; a new operation ID cannot evade it. A definite refusal before any effect releases the provisional charge. Retries with the same operation are no-ops; changed payload under that ID refuses.

All limits must hold simultaneously: route, lane and shared pool; unknown relevant coverage blocks new allocations. Resumes use capacity but not the new-start budget. Existing active work remains visible if already over cap; the command refuses additional allocations and opens OVER CAP, rather than killing workers. No routine command may use a decision to waive custody, identity, unknown evidence, capacity or the new-start count.

Worked A08/J01 (additional cap-one trace): the real store durably commits `claim-a1` / `alloc-a1` before HB POST; POST is unknown and a fresh complete board read contains no reservation. At store revision 8 the reader sees the unknown receipt and no matching event: active 0, reserved 0, unknown 1, total 1, free 0. Admission preview, flow and pulse consume that same snapshot; another otherwise eligible allocation is refused `shared-cap` on preview and commit, not granted a new send. When exact event `reserve-a1` is visible but the store still reports unknown, the same allocation is reserved 1, unknown 0, total 1. After reconciliation at revision 9 the stored link plus that event still yields total 1; an earlier board frontier without the event still sees the conservative receipt charge. A subsequent verified start changes only the component to active 1. No step re-sends the original operation, adds an extra writer or drops its charge. TD-7 proves this projection with a fake store and board; TD-2b proves persistence, registration and serialized refusal; R's J01 invokes the real store, fresh shared reader, admission preview/commit, flow and pulse against the same trace with fake external transport. An unavailable/partial observation is a separate coverage refusal (A07/A08), not a claim that the pool has zero usage.

Worked A01: pool cap 3, lane cap 3, one active alpha worker, one active beta worker, one blocked alpha holder, alpha start budget 1. Resume R is older than start S. The proposal admits R only, projected charge 3; S waits for shared capacity. The blocked holder and a chatless orchestrator each charge 0. A02: after R blocks again, S can start, consuming the one start for that slot; repeating the slot cannot start S2. A03: two callers each see the last slot; serialized commit gives one winner and one stale/cap refusal. A04: a route held until 12:00 refuses at 11:59 and is reconsidered at 12:00; no clock window silently grants authority. A05 serves a 10:12 tick at 10:22 under the same slot ID, exactly once.

## 6. Decisions and the known-red register

### 6.1 Exact-subject decision evidence

Use DT-2's `DecisionEvidence`/`MissingDecision` interface and `satisfied_by` named registrations. A decision is not a new command flag. The common envelope requires `id`, `kind`, `version`, `task` (exact TaskRef), `gate`, `decider` (canonical ActorKey), `authority_source`, `issued_at`, `expires_at` (a bounded UTC validity interval), nonempty `evidence_refs`, `conditions`, `revoked` and `supersedes` (explicit false/null when not applicable). The selected kind/version has a closed subject: only the common fields and that kind's mandatory subject/evidence fields below are admitted; missing, extra or foreign-kind subject fields refuse. Repository, candidate/run and reservation identity are proof/custody subjects, not common requirements. The reader verifies current actor/authority, evidence and conditions; it does not trust a role string or relay. The known-red kind is adapted from its own closed register entry and exact binding in §6.2, not a second editable decision record.

| Kind | Satisfies | Closed kind-specific subject and mandatory evidence |
| --- | --- | --- |
| `no-new-failures` | Named proof-result gate for one candidate/repository | Exact repository, reservation attempt (or authorized holder chain), candidate SHA/completed run and run attempt, named exact base run/head/attempt, check/test-ID comparison, no new failing IDs, orchestrator ruling bound to that comparison. Unknown or incomplete runs do not pass. |
| `forward-proof` | Exact proof-to-candidate binding gate | Exact repository, reservation attempt (or authorized holder chain), candidate forward-merge head, expected plan parent and proven task parent/ancestry, exact run/attempt and workflow, proof being substituted and orchestrator decision. Repaired proof names the repaired candidate, never merely “latest green”. |
| `holder-chain` | Proof-author gate only | Exact repository, candidate SHA/run/attempt, original proof, old/new reservation identities, explicit custody transfer and authorized current holder/orchestrator acceptance. It cannot revive a released attempt or bypass a current holder conflict. |
| `condition-confirmed` | Named manual-readiness condition only | `condition_id`, `condition_digest`, `card_digest`, `source_digest`. Common `decider` is the checker, verified against the declared checker/authority for this exact task, gate and condition; common validity and evidence bind that check. No reservation, holder chain, repository proof candidate or proof run fields are admitted. |
| `claims-carried` | Named residual-claims gate | Exact repository, reservation attempt (or authorized holder chain), candidate SHA/run/attempt, exact claims IDs/text digest, evidence, receiving owner and later proof/closure responsibility. It does not pretend the claims passed. |
| `known-red` | The single registered check/test gate covered by the entry | Exactly the register entry and subject binding in §6.2, including repository, exact failing IDs/signature and candidate SHA or exact run+attempt; no readiness or holder-chain subject. |

For D05, TD-7's condition reader compares the stamp's TaskRef, gate, condition ID/digest, card digest and relevant source digest against the current normalized card/condition, and resolves `decider` and `authority_source` against trusted, current scoped checker bindings. Every evidence reference must resolve to verified evidence supporting that exact check; an absent/unreadable/foreign reference is not confirmation. The stamp must be unrevoked, not superseded, satisfy its declared conditions, and have `issued_at <= now < expires_at`. If any comparison, authority, evidence or validity check fails or is unknown, the clause remains CHECK with the located finding and owner. No fake valid-stamp boolean, fabricated reservation or candidate, or fall-back approval text is accepted. A valid stamp clears only its matching condition; readiness becomes READY only if the other readiness gates pass. TD-7 registers this reader and materializes its result in `dispatch.snapshot`; TD-4 and TD-3 consume it, without re-reading or revalidating it in their own modules.

Decisions satisfy only the gates that advertise their kind; all other guards still run. Identity, permission/custody, missing source and uncertain side effects are not waivable through known-red or inherited-red. Aggregate all independently evaluable refusals once, using stable codes, source and role/action. A failed prerequisite makes dependent checks explicitly not evaluable; it never suppresses unrelated known refusals. Deterministic repairs are ordinary previewable effects, not a third refusal class.

Worked D01: candidate run c7/head a…a has failures `[test_old]`; base run b3/head b…b has `[test_old]`; an authorized no-new-failures decision for alpha/A-1 and gate proof-result/otto passes that gate. Adding `test_new`, using run c8, changing the candidate SHA, expiring the ruling, or applying it to beta/B-1 refuses. D02 uses one forward-proof decision and exact forward head per repository; a decision for repo one never satisfies repo two. D03's orchestrator mailbox and registered session ID resolve equally. D04's owner-permission refusal survives a relay or a new worker session.

### 6.2 Known-red ownership, matching and expiry

TD-6a owns `otto/dispatch_known_red.py`, its typed register reader and its gate adapter; TD-3 consumes it, TD-6b routes its invalid/expired entries. The **workspace's configured register steward** is responsible for validation and unowned entries; in the fixture and Otto-dev adoption witness this is `transitions-dispatch-orchestrator`. Each valid entry has a separate repair owner. No worker may create its own waiver merely by naming itself as owner.

One canonical register entry describes a known check/test failure: `id`, repository, check/workflow/test IDs, exact failure signature, reason, evidence issue/run, repair owner ActorKey/role, authorizing decider and source, created time, expiry, revocation and an explicit set of bindings `(TaskRef, gate_id, candidate_sha or exact run+attempt)`. Reuse means this one entry may list several exact bindings; there are no wildcard cards, floating branches or blanket future-head approvals. A binding added for another card/head must be authorized and retains its own source. Entries are declared records at the manifest's single register binding; board posts reference them rather than duplicating editable waiver text.

At evaluation time an entry passes only its named failing gate when it is owned, authorized, unexpired (`now < expires_at`), unrevoked, signature/IDs match, and one exact subject binding matches. At the exact expiry instant it fails. Gate output retains the failure and the satisfying entry ID; it never reports the test green. An unrelated new failure still refuses. A decision cannot convert a missing/unexecuted run into known red. Removal from the register is not proof the defect was repaired; resolution needs an explicit evidence-bearing revision.

An expired entry opens one repair-owner obligation; an unowned/unknown-owner/malformed entry opens one register-steward obligation. The finding is available to TD-3 as a refusal and to TD-6b as queue input from the same reader. The steward is the fallback owner because “its owner” cannot resolve for an unowned entry. Do not silently renew expiry. Repairs/renewal require the deciding role's record and revalidation of the affected gate.

Worked K01: KR-1 covers alpha/A-1, proof/windows, head a…a, `test_install_old`, expires 12:00, repair owner build-owner. At 11:59 it satisfies only that gate. At 12:00 it refuses and opens exactly one obligation for build-owner. K02 with no repair owner never satisfies a gate and opens a steward obligation. K03 on head c…c or a second test ID refuses even before expiry.

## 7. Claim, accept and release

Canonical write invocations are DT declarations `otto transition task-claim`, `task-accept`, and `task-release`. Their arguments bind task, holder/actor, operation and proof/decision references; no `--approved`, `--forward-merge`, `--also-forward` or force flag bypasses a gate. A workspace wrapper can preserve its familiar spelling during the reviewed migration. Pure read commands are `otto task ready` (including held/free projections), `flow`, `pulse` and `queue`, with canonical scope/role/window filters and structured output. Exit 2 is malformed use, 1 is refusal/observation/execution failure, 0 is an evidenced successful read/applied/no-op/dry-run result; R checks inner outcomes, not only exit status.

Claim requires a unique open card and selected source, all dependencies/readiness/holds/authority checks, one canonical holder and a committed admission when allocating a worker. It refuses board-closed tasks even before the record tick. Its reservation is the authoritative event; Progress is generated output. Overlapping claims under one custody/capacity guard yield one attempt, not two actors both seeing an open row. Preserve all existing notes as linked content.

Accept reads one exact proof receipt per required repository; validates holder chain, branch/candidate/base/plan ancestry, reviewed scope and residual claims; lists every independent refusal. Proof venues come from the host binding: a connector-only author may supply source/document checks with a named manager who runs the actual tests on the exact candidate. Such a handoff is not a passing runtime proof. Hosted runs carry repository, workflow, head, run and attempt plus actual test results. Re-read mutable run metadata before applying. A green wrapper or a run merely on a descendant is not silently equivalent.

Where acceptance promotes a project ref, use the workspace's registered, non-forced fast-forward effect and exact expected current ref. **No generic Git merge built-in is added**: DT-1 keeps that effect local. One forward head per repository is selected before effects; the command never synthesizes a merge. All repositories are preflighted before the first update. Each update uses its own expected head, records its confirmed result, and is idempotent. If the second fails after the first succeeds, report the partial confirmed result, retain custody and do not emit complete MERGED. Retry reconciles the already-advanced ref and finishes only after all fresh exact preconditions pass. No rollback or multi-repository atomicity is claimed.

Release names the expected current attempt and holder, reason, exact branch/head per repository (or explicit no branch), and complete preserved notes. Confirmed stop or authorized custody transfer is required before replacement if the old writer may still push. A removed row's release is an event only; it cannot edit a guessed record. Two successive holders released at the same code head are different attempts and different operations. Retry emits no second release for the same attempt. Auth/permission refusal stays with its decider; switching to another transport/session does not clear it.

HB-2b owns board-write uncertainty; DT-2 owns ordered effects/partial receipts/result bindings. Acceptance cannot report MERGED until every required ref and post outcome is confirmed. Projection failure after confirmed merge is a repair obligation, not a reason to run the merge again or block already-satisfied task dependencies.

## 8. Views and role queues

### 8.1 Exact view calculations

`ready`, `flow`, `pulse` and `queue` accept the same snapshot and injected clock. A view spec is scope, window, metric IDs, flag IDs and optional `owed_by`; it contains no independent status rules. Default pulse window is three hours, represented as **[start, end)** so adjacent windows do not double-count boundary events. Status is as of end; full earlier history establishes current state and durations even when only in-window events are displayed. Events at end belong to the next window. Zero-denominator durations are null/“n/a”, never zero.

Count started once per attempt, proof once per unique valid proof event, accepted once per confirmed terminal acceptance, blocked once per actual stop event, answered once per authorized state-moving answer, and released once per released attempt. Deduplicate continuation replays and compare exact task IDs. A delivery ACK is not another start, proof, answer or accept. Claim-to-first-proof is measured within the accepted attempt/verified holder chain; last-proof-to-accept uses the proof actually accepted. Keep samples with provenance; no negative durations, cross-attempt pairing or resetting a wait on incidental STATUS. A pending proof's age ends only on the configured substantive clearing event.

Readiness diagnoses missing outcome, exact scope/proof, unresolved dependencies/source, authority/hold, proof venue and executable location, and names the concrete fix. DONE with stale projection remains DONE plus `projection-stale`; it never becomes a READY candidate. CHECK for an unresolved clause becomes READY only after TD-7's §6.1 reader accepts a still-valid condition-confirmed decision (D05) or an actual dependency rewrite, with other gates passing. TD-4's V03 `valid-D05` denotes the actual D05 input and computed snapshot result, never an injected validity boolean or an import of TD-3. J01 uses that same unheld stamped task before capacity allocation; `--free` and pulse use that same readiness result without parsing formatted READY lines.

Worked V01 at 12:00 for [09:00,12:00): task A reserved 09:00, started 09:05, proof 09:20, merged 09:40; B reserved 10:00, started 10:05, blocked 10:20, answered 10:30, admitted 10:31, progressed 10:32, proof 10:50; C reserved 11:00, started 11:05, released 11:30. Counts: starts 3, proofs 2, accepts 1, blocks 1, answers 1, releases 1. Accepted duration samples: claim→proof 20 minutes, proof→accept 20 minutes. B is proof, age 70 minutes, next mover orchestrator, charge 0. With cap 2 and a ready D, usage is 0, free 2. A 12:00 start is excluded from this window. These constants are in the fixture, independent of production calculations.

### 8.2 Flags, owners and discharge

TD-4 produces typed `Signal` values with stable identity, scope/subject, opening evidence, threshold source, owner and required transition. TD-7 supplies the non-task `ScopeSignal` facts of §4.1.1 in the same snapshot. TD-6b turns both typed sources into `Obligation` views; it neither parses board bodies nor re-resolves scope-message authority. Flag ownership is declared now; queue evaluation comes later. Every base obligation has **one owning role**. An overdue copy shown to a higher role is the same obligation ID with `escalated_from`, not a second owner/count.

| Signal / opening condition | Owning role in the worked declaration | Clears when |
| --- | --- | --- |
| OVER CAP: charged allocations exceed an applicable limit | Orchestrator for lane/route; lead for a shared release pool | Confirmed release/stop or an actually authorized limit change resolves the excess. |
| IDLE SLOTS: free capacity and READY eligible work, no start in the configured served-slot/window | Dispatcher | An eligible allocation/start or a newly evidenced blocking condition resolves the predicate. |
| NO CLOSE: held work and no acceptance in the configured window | Lead | Acceptance occurs or no qualifying held work remains; a chat reply alone does not clear it. |
| PROOF WAITING: current unanswered proof older than the configured hour in this witness | Orchestrator | Authorized accept, release or substantive resume disposes of that proof. |
| SILENT CHATS: stale/nudged continuing holder, using HB-4 thresholds | Orchestrator | Correlated worker activity, proved stop/release or resolved host finding; runner heartbeat alone does not clear it. |
| EMPTY QUEUE: free capacity but no READY eligible work | Orchestrator | Eligible work becomes READY or free-capacity condition ceases; list unresolved CHECK cards. |
| Project queued / PLAN NOT ACTIVE | Orchestrator | Authorized activation/removal from this scope, not omission by the renderer. |
| Unresolved readiness CHECK | Orchestrator | Exact condition rewrite or authorized current evidence stamp passes the reader. |
| TOOL-FAULT | Exact addressed responsible role | Evidence-backed repair/disposition event for this fault; STATUS/acknowledgement alone is insufficient. |
| Unanswered ask / permission decision | The exact allowed decider | Authorized answer/decision with exact subject, or legitimate withdrawal/supersession by the asker. No authority travels in a relay. |
| Orchestrator next mover for two slots | Orchestrator | Performs the named transition or releases the task with custody accounted for. |
| Expired known red | Entry's repair owner | Evidence-backed repair/revocation or authorized renewal resolves that entry's actual condition. |
| Unowned/invalid known red | Register steward | An authorized valid owner/entry is recorded, or the invalid entry is withdrawn; gate remains refusing meanwhile. |
| Projection stale / incomplete board / unknown allocation | Configured records owner / transport owner / admission coordinator | Exact projection regenerated / complete observation / exact uncertain operation reconciled. |

For non-task asks/faults the opening predicate is the presence of the exact open ScopeSignal; the clearing predicate consumes only its verified resolution, not raw replies or delivery status. Its subject key and base owner come from the typed root and responsible role in the snapshot; all scope/role filters use canonical refs and coverage. A task-bound stop or proof remains its own signal and is not duplicated as a scope signal. Each obligation declaration has ID, named opening predicate, subject key, owner resolver, clearing predicate/transition IDs, due rule (served slots or duration), escalation chain and evidence source. A missing owner or duplicate competing ownership is a configuration error. Rules use structured state; they do not recognize English flag strings. Configured rules cover every emitted signal, or validation fails.

The queue entry contains obligation ID, canonical subject/scope, root event to act on, allowed transition, owner, opened/due times or slots, evidence, and coverage. `--owed-by` filters ownership; escalations are explicitly labelled visibility to the next role, never permission to act in place of the decider. A project manager sees its project, an orchestrator its lane, a lead its release, and the workspace view includes unassigned projects. An obligation survives an unrelated reply and a session handoff. A moved task/answered ask/release closes only obligations whose opening predicate has actually ended.

Worked Q01: a proof overdue and a permission request may concern the same card but have distinct gate/subject IDs and authorized clearing actions; each has one owner. Q02: for E13's typed Lead-board scope signals, the lead owns one ask and one TOOL-FAULT, each exactly once; STATUS/ACK and wrong-scope/actor/subject resolutions leave both open, an exact authorized answer clears only the ask, and exact evidenced repair clears only the fault. The queue retains the same root IDs and reads no board itself. Q03: an expired KR-1 appears once for its repair owner and, when overdue, once as the **same ID** in the configured superior's escalation view. Q04: an owner refusal remains after a dispatcher relays “owner approved”; only the actual owner's scoped evidence clears it.

## 9. Shared-interface ownership and reservations

| Interface | Owner / consumer | Exact boundary |
| --- | --- | --- |
| Invocation, typed Gate/Decision, named rules, result binding | DT-2 / TD-7 and TD-3 | TD-7 registers `dispatch.snapshot`, baseline predicates and the condition-confirmed reader; TD-3 registers command-specific proof/forward/holder-chain/residual-claim readers; TD-6a registers known-red. No second runner, proof parser or engine edit. DT-2's exact landed API is adapted only in `otto/dispatch_ports.py`. |
| Native board observation, continuation, coverage | HB-2a / TD-7 | HB supplies complete normalized observations and immutable identities; TD adds task and scope event form/reduction. No transport/page/cursor code in TD. |
| Checked board post and safe-send | HB-2b (using DT-3b) / TD-7 and TD-3 | TD registers body forms and gives typed payloads. HB validates and sends. TD never directly POSTs a task state event. |
| Actor canonical value | Trusted workspace bindings resolved by TD-7; shared with DT/HB | One canonical role/session/generation comparison; local authority resolution remains local. DT's generic actor primitive is reused if available; TD-7's named predicate can compare canonical values through DT-2 without adding a DT-3a dependency. |
| Slot table and actual schedule | HB-3 / TD-2a | Reference and observe the one table. Dispatch owns allocation/starter budget, not schedule installation. |
| Missed-slot/health thresholds and observations | HB-4 / TD-4 | Consume health input. HB's basic health runs without TD-4; optional load projection consumes TD snapshot data, so there is no dependency cycle. |
| Event/status/dependency/readiness baseline | TD-7 / all TD cards | Shared immutable `TaskState` with explicit CHECK/unknown; TD-7 owns preclaim condition kind registration and validation in its state/config boundary. TD-4 and TD-3 consume the result, not one another. Consumer-specific rendering and capability/cap decisions do not reparse records. |
| Holder/cadence projection | TD-2a / TD-2b and R | Rules/bindings over TD-7 state; active/blocked/chatless/resume charges fixed by this contract. TD-4 can render the base state before TD-2a; full comparison waits for R. |
| Known-red record and decision adapter | TD-6a / TD-3, TD-6b | One register binding and one matcher. Queue uses its invalid/expired findings. |
| Typed signals and obligation descriptors | TD-7 and TD-4 / TD-6b | TD-7 owns scope-message form/authority/causal validation and the typed ScopeSignal projection in the shared snapshot; TD-4 instantiates task/health flags. TD-6b owns queue/discharge/escalation over the typed results, not normalization or another reader. |
| Existing `delivery_guards._task_ready` | Existing delivery owner; TD-4 owns opt-in adapter only | For dispatch-opted workspaces, delegate the task readiness result to `dispatch.snapshot` through a read-only provider. Preserve unrelated delivery source/authority checks and non-opted behavior. Reserve this exact seam before GO; no duplicate Progress/Depends parser on the dispatch path. |

The exact file/symbol reservations and focused commands are in [cards](cards.md). Shared `otto/config.py`, `otto/cli.py`, `docs/contract.md`, and any effects/board integration point require the lane's reservation before parallel edits. This document proposes no live reservation against another worker. No TD card may edit upstream code outside its listed integration seam; collisions go to the manager/Lead before mutation.

## 10. Completion, review budget and proof boundaries

The plan's nine outcomes and every existing Completion item remain required. The fixture families make them checkable: E (events/status/actors/scope), H (holder/cadence), A (admission), D/C (decisions and commands), K (known red), V (views), Q (queues), J (integrated agreement). The [test inventory](evidence/td-1b-tests.md) supplies every exact legacy node ID and its kept behavior or exclusion, plus the proposed new test targets. Worked fixtures are expected input/output examples, not executable proof of an unbuilt mechanism.

**RS1: at most one round, none used by this author.** Independent report on this contract, exact scopes, coverage, ownership, race/custody rules, DT/HB joins and fixture oracles. Findings become RS1.<n> rows by the dispatcher. TD-7 cannot start past an unresolved blocking finding.

**R: at most one round, none used by this author.** After TD-2b, TD-3, TD-4 and TD-6b, independently inspect the exact integrated candidate and run J01–J04 with real package interfaces and fake external ports. R proves equal readiness/admission/pulse results per card, equal writer counts, known-red acceptance plus expiry in the correct queue, and exactly one owning queue per flag. TD-6b authors the join test module as part of its explicitly listed test scope; it is reserved for R, is not in TD-6b's focused run, and is not claimed passed before the other branches join. R changes only its report, never product/tests or assertions to manufacture agreement.

TD-5a then records a real authorized Otto-dev lane's admission, acceptance and release plus generated schedule evidence. TD-5b shadows each command family for a full day of that lane's configured slots, including unchanged/late/limited/refused cases, before switching or deleting a copy. Every difference is zero or individually ruled by the actual authority, with a tested revert and exact before/after pins. No external send, account access, publication or paid work is implied by these planning examples.

Document proof for TD-1b is the criterion read, JSON/TOML/source-inventory consistency checks and exact changed-path/row preservation verification. The connector sandbox has no `otto` executable (`command -v otto`: exit 1). The dispatcher owns `otto check` in `dev/`, installed pin P and source, on the pushed task head and again on the merged project head. Otto has no Proof-trailer workflow; no runtime test or review is reported green here.
