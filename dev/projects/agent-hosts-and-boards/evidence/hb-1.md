# HB-1 — Hosts and boards: contracts and source inventory

**Author:** boards-and-hosts-HB-1-1. **Card:** HB-1, route S. **Status:** contract candidate for the manager's criterion check and RS1; no implementation or live qualification is claimed.

**Repository and base:** `banodoco/otto`, `task/agent-hosts-and-boards/HB-1`, cut from `project/agent-hosts-and-boards` at `737ceadf7a0b139d3eed51942d23de548d83f7f8`. This document is the only repository change. It neither changes the running releases nor authorizes a consumer switch.

## 1. Decisions

1. Keep one board vocabulary and reader, durable per-recipient delivery state, exact binding, launch watermark, journal before signalling, explicit acceptance and reconciliation of uncertainty. A board write, a queued message, a running turn and an acted-on instruction are different facts.
2. Select the **local OMP/browser-relay route** as the first operational adapter: proposed module `otto/hosts/omp_relay.py`, behind a small common interface in `otto/hosts/base.py`. Keep it optional. The controller session and its ChatGPT target are separate bindings. Both Otto dev and astrid-dev are using the relay route now; there is no evidence that every astrid-dev conversational host has become OMP.
3. Preserve owner decision D1: the **Codex-in-Claude-cloud adapter belongs inside the Otto repository as an optional module**, proposed `otto/hosts/codex_claude_cloud.py`. It is not the first live pilot merely because it was the plan's original default. Its host-specific reference belongs beside adapter guidance, not in common operating laws. Its old scripts are donors, not qualified Otto code.
4. Reuse the current `otto/gh.py` conditional GET path, `otto/boards.py` parser/formatter, Foundation identity/custody guidance and release-lane delivery's source checks. HB-2b consumes DT-3b's safe-send helper after it lands on main. Read/watch does not depend on the transition engine or DT-3b.
5. Generate schedules and launch pointers from the declared slot table. Record actual trigger lateness. A late tick serves its slot once; health uses its latest expected start, never an arbitrary wall-clock browser window.
6. Put generic health, usage and readiness in Otto. Keep Astrid record conventions, role policy, proof/close rules and product resource operations in the consumer's configuration or named rules. HB-5 remains optional at the release cut; this does not change the required shape if it ships.

The first-adapter selection is the judgment delegated to HB-1 by the [project plan][hb-plan]. D1 fixes the cloud adapter's location; it does not require that obsolete host choice to lead the pilot. The manager must reconcile HB-3's old title with this selection before its GO. This document does not edit that row, remove the optional cloud work, or claim a new host's capabilities without proof. Authority and scope remain with the [lane brief][lane] and [owner decisions][hb-inputs].

## 2. Source identities and dispatch observations

The GitHub connector reported read access to both repositories and push access to Otto. Creating the task branch and reading its ref back demonstrated that push path. The project head matched the requested base. These observations are dispatch evidence, not migration bases for a later adoption.

| Source | Exact identity and use |
| --- | --- |
| Otto task/project base | `737ceadf7a0b139d3eed51942d23de548d83f7f8`; base tree `e567ea8bdc6776ed6d98c62f688bff338d03e732`. No merge of later main is part of HB-1. |
| Otto main observed at dispatch | `5cf9fdd115b9f716c8a00609d71c6873e25b14b4`; current plan, inputs, tasks, lane, bootstrap and Foundation read at this snapshot. |
| astrid-dev historical evidence | `01f781b2c9154b354cdaf1b26e63c85056bf7782`; Plan 119 and every script inventoried below. Commit identity resolved, not inferred from the short prefix. |
| astrid-dev role procedure | `16146226611552b125b227b1c8d9b9d4ae3624bc`; worker and ChatGPT-task procedure, interpreted through Otto's bootstrap. No astrid-dev command was run. |
| astrid-dev relay procedure | `dc0a698d00043d9a840d2cb8f57550f1fc1ca68d`, the bootstrap's explicit newer pin for relay and deployer ChatGPT pages. |
| astrid-dev main observed at dispatch | `c261c5ab845b490e96a41ac0b8f6780bef8e020a`; used only to corroborate current hosts and procedure drift, not substituted for the historical script pin. |
| Old Otto planning snapshot | `84fa9828fe0eaa00b9e6d4792fffac311449f3ac`; used solely to read the requested historical `guidance/run-contract.md`. |

**Source-path correction.** `guidance/run-contract.md` exists at the old planning snapshot, blob `1aa6dc6c0abfce3a9f52ad4d1f6af87b432ae07c`, but is absent from the current exact Otto tree. Its governing material is now [operating-contract.md][operating], settings and the Foundation workstreams. Follow those current documents; do not restore a duplicate contract or treat the stale link as authority. The historical [run contract][old-contract] remains evidence.

Useful blob identities for checking this reading:

| File at the indicated snapshot | Blob SHA |
| --- | --- |
| Otto HB plan / inputs / tasks | `1cd7f039583c833d28265eacb5f8f7d05f4bb345` / `b67a7a0e426b1ca08000e257da0600d25876414a` / `6aed7beef0a0301e17d249bd29338c74b4364560` |
| Otto lane brief / execution bootstrap | `1a72fcd43a89b97779063dd291b53c014789565f` / `5efc6fcea5b5bb326f35ab62455dbd38644d0b2b` |
| Otto `otto/boards.py` / `otto/gh.py` | `35ca4d8fa29d5b410a2def629f190862a488053a` / `84950473b70af6ae78932b1ba20f918112ceea49` |
| Otto operating contract / session-liveness | `33c9a62107b16c37b91baef085da1cc40fc1654c` / `73f030bfb9388aeab2035e249b18850ab5025296` |
| Astrid Plan 119 plan / inputs / tasks | `c90bb68964a497e15ac573debf875954419d76dc` / `b496b6def83d4ca314b7af573002b6a90bcc1eda` / `eb04a3bd9a2a7e9fb1f7afdc32b8de7aa259c4b9` |
| Astrid relay page, both newer pins above | `0d4c1a675af44ce68ccc32a59a8bc602fe5e0105` |

### Current hosts: evidence, not defaults

| Witness | Observation | What it establishes, and what remains unproved |
| --- | --- | --- |
| Otto dev | The owner's 10 December lane launch makes the orchestrator local OMP and assigns every task worker to the dispatcher. The manager's [relaunch preflight][otto-host-receipt] records local OMP, the lane sentinel adopted, the existing GO/RESERVE state preserved and a one-minute wake observed at `02:31:36 UTC`. The [Lead's sentinel confirmation][sentinel-receipt] permits the already-GO'd chats to launch. The manager's [HB-1 launch ACK][hb1-launch] then records a fresh-tab delivery check and the canonical author chat URL at `02:45:34 UTC`. | A real OMP controller and relay route; a successful one-off wake and confirmed launch of this author. It is not proof of durable recurrence through process death, measured recurring lateness, or an Otto adapter implementation. |
| astrid-dev | The core deployer's [10 December delivery receipt][astrid-host-receipt] records the OMP relay preflight and sentinel, and a RESUME sent into the recorded XC-4 chat at `00:41 UTC`, with an on-page holder response. | Actual use of the same relay route. The post does not identify every lane's conversational host and does not qualify every relay operation. |
| Current operational limitation | That Astrid receipt also reports that a supposed new page reused an existing owner tab, and reports read failures. The pinned [relay procedure][relay] requires exact targets, one writer per tab and bounded recovery. | The adapter must verify tab identity/custody before navigation or closure. A successful send-time response is evidence for that operation, not a blanket healthy-host claim or a substitute for the required durable delivery check. |
| Historical alternatives | The HB plan describes the 8 December move to Codex-app/Antigravity dispatch. Current Astrid brief identity lines also move orchestrators to local sessions while some older launch paragraphs still say cloud. | Do not pick the cloud adapter, or assume all roles are still cloud, from those stale paragraphs. Codex-app, Antigravity and native Codex CLI remain distinct capability profiles until qualified. |

The owner's [dispatcher correction][dispatcher-correction] and the lane brief outrank the bootstrap's residual initial-Claude-worker text. These are source discrepancies resolved for this card, not permission to repair unrelated records.

## 3. What is implemented at the evidence pins

| Evidence | Implemented behavior | Missing behavior relevant to HB |
| --- | --- | --- |
| [Plan 119][a119-plan] and its prototype | Plan status queued, owner unassigned, Run start pending; all BD rows and RS1 unchecked. Archived prototype reports CLI/desktop trials on one Mac and six cloud fixtures. | No shipped Plan 119 delivery system. Live cloud-proxy round trip, arbitrary crash recovery and exact run/session qualification remain open. |
| [Production inbox][inbox] | Read-only paginated comments, numeric `--after`, sorted IDs, bounded wait, JSON output; fetch/parse error exits nonzero. | No persistent delivery cursor, trust/binding checks, journal, wake or sends. |
| [Pinned boards.py][a-boards] | Board discovery, roster and health CLI. | No post/read/watch transport, checked body forms, conditional cache or continuation board. Later fixes cited by the HB plan must not be attributed to this older snapshot. |
| [Otto boards.py][o-boards] | Transport-independent vocabulary, strict headers, parser and formatter; workspace types are additive; body is opaque. | No authentication, session authentication, deduplication, transport or type-specific body validation. |
| [Otto gh.py][o-gh] | Authenticated conditional REST GET using ETag, cached body on 304, failures surfaced; separate batched PR-check reader. | Not a board delivery controller. HB must add per-invocation read reuse, board paging/continuation and delivery state; reuse this transport rather than add another HTTP stack. |
| [Cloud scripts][cloud-workstream] | A hosted Codex runner, two keep-alive layers, simple board polling and artifact retrieval. | Their counters are process-local, their daemon cannot wake its host, and their cursor behavior is not acceptance-based. No generic confirmed stop interface. |

Foundation already requires exact source and custody, observed host capability, a real wake path or named manual receiver, and durable mailbox processing. It explicitly describes mailbox delivery as **at least once**. This contract keeps that law separate from the project's single-create board-write guarantee. Sources: [start-session][start], [boards, lines 65–91][board-guidance], [hand-over][handover].

## 4. Plan 119: disposition of every BD card

Each disposition below applies to the old card as written. Retained subcontracts and deferred execution have explicit destinations; this is not a claim that the old rows are done. The [source tasks table][a119-tasks] supplies the five original rows, and its [scope review][a119-review] explains the launch-gap, alias, lost-acknowledgement and ordering failures.

| Card and original outcome | Disposition | Reason and destination |
| --- | --- | --- |
| **BD-1 — Otto board read and delivery boundary** | **KEEP** | Both workspaces have addressed boards, shared accounts and replaced sessions. Keep parser reuse, trusted source, exact binding, pre-launch watermark, per-recipient cursor, journal and acceptance/reconciliation boundary in HB-2a plus HB-3. Use current HB dependencies, not the historical Plan 117 graph. Polling/supervision stays out of parser, transition engine and `otto check`. |
| **BD-2 — Codex adapters** | **DEFER** | Native supervised CLI and daemon/desktop production ports are not the first currently evidenced two-workspace route. Keep their result distinctions and the rule that interruption may target only an owned, confirmed runtime in the common adapter contract. Preserve prototype donors for a later qualified adapter; HB-3 first implements the selected local OMP/relay route. No arbitrary process discovery or signalling an unattached CLI. |
| **BD-3 — Otto Claude proxy reader** | **DEFER** | Historical cloud use and six fixtures do not establish today's second live witness or a successful live proxy delivery. Its read functionality moves to Otto's generic reader now; legacy stdout/exit/quiet-filter compatibility remains inside the optional cloud adapter if needed. Exact trust/run/session checks are mandatory whenever delivery is enabled. D1's repository location remains decided. |
| **BD-4 — Astrid registration, handover and pin** | **KEEP** | Launch watermark before start, runtime binding after start, first STATUS without cursor reset, resume continuity and retirement before replacement solve failures common to both witnesses. Generic binding is HB-3; actual Astrid installation, pin and script retirement wait for HB-9's release, SW-9 receipt and owner landing ruling. No Astrid change in HB-1. |
| **BD-5 — Round trip across the supported hosts** | **KEEP** | HB-8 and HB-9 need installed, exact-revision live delivery/wake and real handover evidence for the hosts they actually support. Include wrong recipient/run, old binding, duplicate, lost acknowledgement and capped restart. Drop the old requirement to qualify every historical host before the selected route can ship; unsupported hosts stay explicitly unknown, never silently counted as passed. |

### Disposition of the proposed guarantees

| Proposed guarantee | Contract decision and two-witness reason |
| --- | --- |
| Trusted author plus exact repository, issue, run, recipient and native binding | **Keep.** Both witnesses share GitHub accounts across sessions. Account identity is necessary evidence but is not session authentication; accepted run/custody records must also match. |
| Pre-launch watermark | **Keep.** Both launch a target and confirm it later; capturing the cursor at first STATUS loses messages in that gap. |
| Journal before signalling; advance only after acceptance | **Keep.** Either host controller can die after submitting a message. Replaying a read is safe; blindly repeating a host side effect is not. |
| Separate queue, interruption/resume, proxy-read and unknown results | **Keep the distinctions.** Implement only the selected host's evidenced operations. A proxy read or queue receipt cannot claim a running target. |
| Wrong-recipient and lost-acknowledgement controls | **Keep.** Exact recipients and reconciliation are needed by both witnesses, independent of host brand. |
| Retire old binding before replacement custody | **Keep.** Both replace controllers/workers. Silence alone is not release. Preserve pending work and the old evidence. |
| Interrupt every supported Codex active turn by default | **Defer as host policy.** Plan 119's owner policy concerns its owned Codex sessions, with queue-only opt-out. It is not a default for ChatGPT browser targets or every host. No new urgent field. |
| Legacy aliases, latest-own-post as acknowledgement, or unconditional wake within a minute | **Drop from generic guarantees.** Aliases are ambiguous, own posts do not acknowledge a particular instruction, and a polling interval cannot prove host wake latency. Compatibility reads may expose old data without authorizing delivery. |
| Independent Codex Cloud/ChatGPT wake and a new always-on service (Plan 119 exclusions, not proposed guarantees) | **Keep excluded.** Plan 119 excludes these, including a GitHub App. The current two-witness route does not justify adding them. No independent webhook daemon, scheduler service, product GPU machinery or session-authentication system is introduced. |

## 5. Board transport and delivery contract

These are requirements for the follow-on cards. Names in the tables describe interface fields, not changes already made to the package.

### 5.1 Identity and custody

Use the existing board envelope: `run`, `message_id`, `from`, `from_session`, `to`, `to_session`, `type`, `reply_to`. New delivery-capable posts supply both session fields; an explicit `none` is appropriate for a missing reply, not an inferred target. The current parser permits the session pair to be absent for general messages; HB does not invalidate historical records by rewriting them. Such a record is not eligible for automatic exact-session wake until a trusted explicit binding resolves it.

| Record | Required identity and evidence |
| --- | --- |
| Logical board | Trusted repository identity, stable logical-board identity, configured root issue, run, ordered continuation segments. Never follow an arbitrary link in comment text as a new board. |
| Actor | Role/mailbox and the session acting in it, resolved from the run's actual role/session records. Do not compare a mailbox string directly with a native session ID. |
| Binding | Binding ID/generation, logical board and allowed native issues, run, exact recipient actor, adapter ID/version, controller host/session, target native runtime reference, custody state, pre-launch watermark, proof venue and capability evidence. Native handles stay private; public records use stable references. |
| Message | Repository + native issue/comment ID, logical `message_id`, exact body digest, authenticated account, envelope and observation time. Native comment IDs are observations of the logical message, not separate delivery identities. An edited or changed payload under the same logical identity is a conflict, not a fresh instruction. |
| Delivery | One logical-message delivery identity per binding generation: binding generation + logical `message_id` + exact payload digest, with journal state, receipt/reference, timestamps and any reconciliation result. Distinct native comment IDs carrying the same logical ID and identical payload digest attach to that one delivery entry as observations and reuse its one delivery receipt. One sender/controller owns mutation for that binding. |
| Cursors | A per-binding/per-segment scan watermark, a contiguous accepted-delivery frontier, and separate receiver processing acknowledgements, with durable pending entries for holes. An observation cursor is never represented as acknowledgement. |

An allowlisted account does not prove which shared-account agent sent a post. Match trusted repository/run/actor records, scope and actual authority before taking action. Board headers are routing labels, not credentials. The receiving agent still decides whether the requested work is authorized; the transport grants no permission. Untrusted, wrong-run, wrong-recipient, stale-generation and malformed posts are recorded as filtered/refused and cause no signal. Broadcast STATUS/ACK traffic does not interrupt anyone. [Foundation's explicit boundary][board-guidance] remains intact.

### 5.2 Read/watch and the acceptance boundary

`board read` is read-only transport: return comments/messages, classifications and a proposed scan position; do not acknowledge, launch or mutate an accepted cursor. `board watch` combines that same reader with the private binding journal and selected host adapter. It does not execute workflow transitions. A single poll produces at most one ordered actionable batch per recipient; unrelated recipients keep their own progress.

1. Before authorized launch, save the board watermark and intended recipient binding. After the launch receipt, bind the exact native target. First STATUS confirms that binding without resetting the watermark. For a resumed session, preserve its generation and pending state.
2. Read every page/segment required for the batch, including comments from the same GitHub account. Classify all comments in order. A failed page means an incomplete observation, not an empty healthy board; do not move the frontier past unseen comments.
3. Filter action from information using the declared type semantics and exact recipient. STATUS/ACK-only and broadcast-only batches remain visible to reads and health but do not wake. A known actionable type must also satisfy its form and binding checks; unknown type is never wake-worthy by default.
4. Under the binding's single-writer guard, durably record eligible delivery identities **before** calling the adapter. The delivery identity is the binding generation, logical `message_id` and exact payload digest from §5.1, not the native comment ID. Before signalling, look up that identity: if an entry already exists with the same logical ID and identical payload, attach the new native comment ID as another observation of that entry, reuse its existing delivery receipt, and emit no second host signal; only a new identity creates a pending entry. A changed payload under that logical ID is a conflict: record the conflicting observation against the existing entry, reuse no receipt for the changed payload, emit no host signal for it, and leave it for the named next mover under step 6 rather than treating it as a fresh instruction. Record a pending side-effect state before submission, so a crash cannot leave a message looking unsent.
5. Save the adapter's evidenced result. Advance the delivery frontier only over accepted or deliberately filtered entries with durable records. A queue receipt advances only the explicitly labelled queue-acceptance state; it does not advance a processed/acted-on frontier. The receiver acknowledges logical IDs separately after authorized idempotent work.
6. On restart, recover the journal and reconcile every pending/unknown side effect using that exact target and operation identity. Native acceptance found: attach its receipt without sending again. Affirmative evidence of no submission/acceptance: retry the same identity within the permitted policy. Insufficient evidence: pause that recipient's batch and report the next mover. Never convert “cannot read” into “not sent”.
7. Replacement requires confirmed stop/release or an actual transfer confirmed by the governing custody owner, with the old writer and local changes accounted for; then retire the old binding before a new generation becomes active. Refuse replacement while the prior holder might still push or its changes are unaccounted for. Carry pending work and receipts forward explicitly; messages addressed to the retired generation are not automatically retargeted to a new agent.

**Worked example — logical-message deduplication.** On binding generation `g3`, a poll observes native comment `9001` carrying logical ID `msg-demo-1` with payload digest `d1`. The journal creates the one delivery entry for `g3 + msg-demo-1 + d1`, signals the host once, and stores receipt `r1` against that entry. A later poll (or a second segment) observes native comment `9002` — a distinct native comment ID — carrying the same logical ID `msg-demo-1` with the identical payload digest `d1`. Step 4 finds the existing entry, attaches `9002` as a second observation of it, and reuses receipt `r1`: two distinct native comment IDs with one logical ID and identical payload reuse one delivery receipt and emit no second host signal. If instead `9002` carried logical ID `msg-demo-1` with a changed payload digest `d2`, it is a conflict under that logical ID: no receipt is reused for `d2`, no host signal is emitted for it, and the conflict is recorded for the named next mover.

Mailbox reads may replay, and receiver processing is at least once with message-ID deduplication. No exactly-once business action is claimed. Pausing an ambiguous signal can sacrifice automatic progress to preserve the no-blind-duplicate boundary; a named manager/manual receiver resolves it. The [Plan 119 review][a119-review] is the concrete reason for that tradeoff.

### 5.3 Checked writes and safe sends

`board post` validates **before any network mutation**: envelope, declared type, that type's registered body form, permitted target/run, actor binding and one stable operation identity. A refusal names the mismatching fields and renders the form required by that type. No fallback spelling or guessed fields. The generic parser remains transport-independent; the body-form registry belongs to the declared workspace message vocabulary, with task dispatch consuming the same typed result.

For example, the workspace's RESERVE form identifies task, holder and base; READY-PROOF identifies repository, branch, exact head/base, proof results and remaining claims; MERGED identifies accepted head, its evidence and required close fields. These forms come from the workspace declaration and shared task-event contract. HB must not hard-code Astrid plan numbers, proof trailers or release-close prose into Otto. Historical malformed posts may be shown with diagnostics; they cannot be silently promoted into valid state events. [Task dispatch's event contract][dispatch-plan] owns the consuming state semantics.

HB-2b uses DT-3b's [safe-send contract][transitions-plan]: operation identity binds exact content and destination; a single writer or provider idempotency protects submission; a returned native identity confirms creation. The same identity with different content/target refuses. A lost create reply reconciles by the recorded identity and exact payload; only affirmative not-created evidence permits another attempt. Unknown means stop automatic resend. A changed operation ID is not a retry escape hatch. Store the confirmed comment/issue ID and URL before publishing a success receipt. This is the project's **exactly-once board write by operation identity**: one confirmed logical create or an explicit unresolved outcome, not a promise that GitHub and local storage form one transaction.

Read/watch, parsing and health do not acquire a DT-3b dependency merely because writes do. Reconciliation reuses the same reader and credentials; authentication failure never falls through to a weaker unauthenticated transport.

### 5.4 Cheap reads and continuation

Reuse [Otto's conditional reader][o-gh]. “Unchanged reads cost nothing” means successful authenticated conditional GET/304 avoids additional primary REST quota consumption; it does not mean zero network work. Cache each exact endpoint/page and representation, scoped to the requester/repository trust context. Within one command, memoize each endpoint once so roster, health and message filtering share the same observation. Do not use a previous account's cache after a credential-context change. A 304 is usable only with a valid matching cached body; an authentication/rate/page failure remains visible. Report coverage and cache hit/request counts without payloads or credentials. If the current helper's endpoint-only cache namespace cannot provide that isolation, HB-2a must supply a scoped wrapper rather than duplicate its HTTP implementation.

Use bounded polling at the configured interval/backoff; do not add tight per-board or per-check watchers. Keep complete pagination and exact watermark semantics. A cache entry is not authority, delivery acceptance or a freshness stamp for a run's source.

GitHub's 2,500-comment cap requires a **continuation board**, not merely more pages. Before the current segment fills, the single board writer prepares a successor with the same logical board/run and predecessor identity, using the safe-send operation ID. Persist the verified successor identity and continuation receipt before routing writes there; link back/forward where the provider allows. If the old issue is already full, the durable continuation registry must still make the successor discoverable from the configured logical board. Readers traverse that verified chain and carry per-segment cursors; they reject cycles, cross-repository/run jumps and unverified replacements. Two writers cannot create competing successors. A timeout during rollover is reconciled, not answered by creating another issue. HB-2a proves reads across an existing chain; HB-2b supplies safe creation/rollover writes after DT-3b.

## 6. Host adapter contract

### 6.1 Location and capability model

The common interface belongs in `otto/hosts/base.py`; optional implementations and their dependencies are loaded only when selected. The first is `otto/hosts/omp_relay.py`. The cloud donor's intended location is `otto/hosts/codex_claude_cloud.py`, preserving D1. Host instructions move to `guidance/references/hosts/<adapter>.md`; the common start/check-in/hand-over pages retain only capability requirements and links. These are proposed locations for HB-3/HB-7, not new files in HB-1.

Each adapter exposes `capabilities`, `start`, `deliver`, `reconcile`, `schedule`, `observe`, `stop` and `artifacts` operations as applicable. A missing operation returns unsupported/unknown; it must not simulate success. Capabilities are per actual binding and host version, with evidence timestamp/reference, not a global boolean inferred from an executable name.

| Capability | Evidence the adapter must advertise |
| --- | --- |
| Start | Native target identity, source/assignment binding and launch receipt; prepared or queued launch is not running. |
| Queue | Durable queue receipt/identity, target and reconciliation method; queue acceptance does not prove wake. |
| Wake / resume / interrupt | Which idle or active states are supported; exact target and observed running-turn receipt; interrupt only an owned/confirmed turn, with queue-only policy where declared. |
| Stop | Explicit target, owned-process/host boundary and confirmed stopped receipt; a disappeared relay tab or missing heartbeat is insufficient. |
| Observe / keep alive | Separate controller/supervisor heartbeat, target activity, last completed tick and final outcome. Explain what survives a turn/process/machine restart. |
| Proof venue | Git/shell/local proof availability, or named hosted/manager proof owner and exact-head receipt path. This ChatGPT author is connector-only; the dispatcher owns `otto check`. |
| Schedule | Supported syntax, timezone, scheduler process requirement, task identity, one-off wake and first scheduled-fire receipt, missed-fire/expiry behavior and measured lateness. |
| Browser | Shared-account/resource identity, sentinel and exact tab custody, permitted tick access and read/send verification method. Browser access grants no worker admission. |
| Artifacts | Exact provider repository/run/artifact identities, destination boundary and retrieval receipt; absence is unknown, not a passing proof. |

A host without an adapter appears as **unknown**, with its unavailable capability and next mover. A registered manual receiver is a valid fallback for supervision, but cannot be reported as automatic wake. No adapter admits tasks, changes scope, invents owner consent, chooses a new model route, or spends money.

### 6.2 Delivery result vocabulary

| Result | Meaning and required evidence |
| --- | --- |
| `read` | Provider/board/proxy data was read. No target acceptance or wake claim. |
| `queued` | The exact target accepted a durable queue item with native evidence. Target may still be busy or idle. |
| `accepted` | The exact message is durably observable in the intended target's history/input boundary. Record the operation/message match and target identity. |
| `woken` | Acceptance plus observed activation of the target turn. A later agent ACK/response may prove this when correlated to the message. |
| `resumed` | A new turn in the same recorded native session accepted the message. Add `interrupted` only when the adapter actually confirmed interruption of its owned active turn. |
| `refused` / `unsupported` | Confirmed non-submission or lack of a supported capability, with reason and next action. |
| `unknown` | Submission/acceptance cannot be resolved. Preserve journal and target; no automatic second send or replacement. |

These are delivery facts, not task statuses. The task dispatch reader decides what an accepted instruction does to holder state. A desktop queue, CLI resume, cloud proxy read and web relay send cannot be flattened into `delivered=true`.

For the first relay adapter, verify the recorded conversation URL and target ownership before sending. Journal a stable message marker/digest, send once, then perform the role's fresh-tab/history check before ACK. If that read fails after a plausible send, reconcile or report unknown; do not import the older “unverified means resend next tick” wording as a safe automatic retry rule. An on-page reply is useful wake evidence but the adapter must identify which message it answers. A purported new page is not disposable until identity/custody is proved: the [live tab-reuse failure][astrid-host-receipt] forbids relying on `newPage` alone. Releasing a driver is different from closing a writer. Bounded relay recovery preserves live writers and cannot create a second manager.

### 6.3 Liveness, terminal outcomes and restart limits

Separate `prepared`, `starting`, `running`, `waiting`, `done`, `blocked`, `stopped` and `unknown` observations. Preserve raw native evidence privately. A runner heartbeat proves a runner is alive; it does not prove agent progress, message acceptance or task completion. A declared final status line can establish a reported terminal outcome, with its source receipt, but is not automatically independent proof.

For adapters that restart, persist the configured budget and consumed attempts per binding/run outside the supervised process. An exhausted cap or an unconfirmed stop produces BLOCKED with the exact next mover. A supervisor restart must not silently reset the cap. A deliberate resume from waiting and an automatic crash restart are distinct events. Counters, backoff and stop conditions are settings and are recorded with the binding.

The cloud donors do less: the runner defaults to six non-WAITING resumes per process; hold allows three restarts per invocation; daemon allows three per daemon lifetime; WAITING resumes do not consume the runner cap. The daemon explicitly cannot wake the host. A durable per-binding cap, stop receipt and acceptance-based cursor are new qualification requirements, not properties of these scripts. [Runner][runner], [hold][hold], [daemon][daemon].

### 6.4 Slot table, schedule generation and measured lateness

The workspace's declared slot table is the only cadence source. Each role entry identifies timezone, due minutes/recurrence, active scope, session binding, one-line check-in pointer and any shared browser/resource policy. Generate both the host schedule and launch-prompt cadence from the same entry and record its digest/version with the native scheduler ID. Reconcile the installed schedule against that digest; a drifted cron is a configuration fault, not measured host lateness. Task admission remains task dispatch's job.

Current Otto values are the [release slot table][release]: transitions orchestrator `:02/:32`, its dispatcher `:12/:42`, boards/hosts orchestrator `:17/:47`, its dispatcher `:27/:57`, Lead `:52` hourly. These are a worked witness, not hard-coded defaults. Adapters translate semantic due times to their actual supported scheduler syntax and read the installed schedule back; the Foundation reference and live preflight use different host syntax forms, so blindly copying cron strings is insufficient. One session-scoped schedule is owned by that session; handover must account for disabling/rebinding it, never copy another session's automation.

Record each tick as `slot_id`, `schedule_version`, `scheduled_for`, `host_fired_at` when available, `tick_started_at`, `tick_finished_at`, `binding_id`, and source of observation. `lateness = tick_started_at - scheduled_for`; keep scheduler firing delay separate from any later browser work. Preserve unknown timestamps as unknown. Report sample count/window and observed distribution/max, alongside a configured latest-expected-start delay justified by those samples. Pin that expectation for each slot; later samples cannot retroactively erase a missed slot.

The HB plan records Antigravity starting a `0,30` schedule roughly **10 minutes late**, causing two hours of skipped work when a deployer interpreted its slot as a clock window. This is historical measured behavior, not an OMP latency bound. Otto's one-minute wake receipt has no paired scheduled-for timestamp here, so no numerical OMP lateness distribution can honestly be computed from it. The Astrid receipt's offset cron and later browser-work window must be recorded as configuration/timing evidence, not silently turned into a host SLA. HB-3/HB-8 collect paired recurring samples on the actual candidate. [Plan host requirements][hb-plan], [Foundation liveness][liveness].

A late tick still owns the slot it serves: process due deliveries and admitted starts once, then finish. Do not skip because the wall minute has moved, advance the schedule artificially, or run catch-up bursts. Serialize duplicate triggers for the same binding/slot. Keep one writer per browser tab and the existing run's resource rules; lateness never authorizes taking a peer's tab or overlapping another writer.

Health counts a slot as missed only after its recorded latest expected start and with no matching tick-start/receipt. Quiet defaults to two missed declared slots, with thresholds supplied by workspace settings. Unknown scheduler capability/latency produces an explicit unknown-coverage finding, not healthy or conclusively quiet. Example fixture: `:00/:30`, evidenced expected delay 10 minutes; at `00:09` no first miss, a `00:10` tick serves `:00`, and at `00:41` two absent ticks justify quiet. Completion delay and a running-but-stuck tick remain separate signals.

## 7. Roster and health contract

The roster joins declared actors, active/retired bindings, host capabilities, slot schedules and normalized board activity. It reports role/session, run/board, binding generation, custody state, host, last post, last target activity, last tick, next/latest expected tick, waiting-on/next mover and evidence/coverage. No guessed `session_...` regex and no retirement inferred from a long silence. A declared session with no activity is visible rather than omitted.

Each finding has `signal`, `subject/actor`, `scope`, observed time/window, threshold/config source, severity, evidence references, coverage (`complete`, `partial`, `unknown`), responsible role and next action. Health is read-only; a finding is not authority to replace, merge or admit. When task dispatch's shared state is available, consume it for load/holder states; do not parse another command's printed text or create a competing task-state engine. HB-4's basic board health must not form a dependency cycle with TD-4, which consumes HB-4.

| Required signal | Contract |
| --- | --- |
| Quiet sessions | Declared continuing role misses its configured number of slots after lateness-adjusted deadlines. Bounded workers report at milestones unless assigned a schedule. Controller heartbeat does not clear a missing target tick. |
| Unanswered asks | Track exact ask ID, required answering actor/role, scope and due rule. An explicit supersession by the original asker resolves the old ask and links the replacement; incidental quotation or STATUS does not. An ask to the Lead stays open until the Lead answers or a legitimate explicit withdrawal/supersession resolves it. A relay or another role's answer cannot discharge the Lead's decision. |
| Load | Counts/window and scope are settings. Publish underlying observations and optional shared-state counts. It does not enforce capacity or equate every BLOCKED message with an open worker. |
| Merges without accepting review | Where the declared workflow requires acceptance, match reviewer authority, task/candidate/head and valid review receipt. A body merely containing ACCEPT does not suffice. Missing evidence is reported, not invented or used to repair records. |
| Closed lines | Validate the workspace's declared MERGED/close form and its required fields; also identify historical posts that fail it. A health read never ticks a task or synthesizes acceptance. |
| Moved dependencies | Use canonical record/relationship/task readers to show exact dependencies moved to another release/state or changed pin, with affected consumer and next mover. Product-specific carry syntax remains a named rule. |

Keep the six signals above because both witnesses coordinate these events. The pinned extra `flags-line`, historical `silence`, `output` and `no-output` heuristics are **deferred as generic signals** until a second concrete use justifies them; a workspace may retain its own report. The pinned implementation's fixed two-hour/12-hour windows, arbitrary-citation answer clearing and omission of old quiet sessions are not the intended contract. [Health source][a-health].

## 8. Model-usage record contract

HB-5, if shipped, records one append-only private event per meaningful invocation: stable invocation ID, run/actor/host binding, observed time, route, work role, task, reasoning effort (or unknown), basis, evidence receipt/reference and optional token counts; provider/model/override details stay in the private record. Preserve the existing `runtime-observed` versus `self-reported` distinction. Runtime-observed requires actual host evidence tied to the invocation, not merely a caller supplying that string. Planned route/model settings do not prove execution.

Use a private append-only store with a declared single writer or safe append mechanism. Corrections append a superseding event; do not overwrite history. Retry with the same invocation ID must not inflate counts. Preserve malformed/truncated records as errors with location and coverage instead of silently reporting a complete ledger. Unknown usage is unknown, not zero. No token, credential, prompt payload or raw runtime record is exported.

The public review summary groups work by route/role/task and basis, counts observed and reported entries separately, states missing coverage and excludes exact model/provider identities. It must not infer cost or tokens from route. The existing [model_usage.py][a-usage] already validates a receipt for runtime-observed entries, appends private JSONL and omits provider/model IDs from summary; it does not authenticate caller claims or establish multiwriter durability. Reuse its small behavior with the current [provenance law][operating] and [handover guidance][handover]. HB-5 does not gate HB-8 or R.

## 9. Readiness contract

`run prepare` and `run check-start` are **read-only checks**, never launch, approval, pin update, record repair or provider effects. Both take the configured trusted repository/ref and an exact resolved source identity; main is not hard-coded. `prepare` explains the candidate and all blockers/decisions. `check-start` re-observes the selected source and compares the supplied run/assignment record immediately before dispatch.

| Check | Reuse and required outcome |
| --- | --- |
| Repository/ref/source identity | Reuse configured planning trust and release-lane delivery's `inspect_current_delivery` / source observation. Validate advertised ref resolves to the full selected SHA and the selected records/policy bytes match. Do not silently repin when the ref moves. |
| Run and custody | Reuse Foundation start-session bindings: actual accountable actor, accepted governing brief/go, source and destination, scope, reservation, dependencies, limits, route and current sole writer. A prepared launch is not a running session. |
| Host and proof | Match required capabilities to this binding's evidenced capabilities. Connector-only authors are valid when a named capable proof owner/venue will verify the exact head. Unknown required wake, source or proof capability is a blocker/decision, not a warning that passes. |
| Scope and local rules | Invoke existing named workspace checks against one source observation; use canonical record readers. Astrid numbered plans, release layouts, closed-line and owner-decision prose stay in local declarations/rules. No second Markdown/role parser. |
| Record comparison | Match repository, source/ref/SHA, record/config digests, task/base, permitted paths, actor/session, custody generation, dependency pins, route/host/proof venue and relevant schedule binding. Missing, stale, conflicting or uncheckable required identity refuses start. |
| Authority | Report outstanding owner decisions separately, with the deciding role, evidence and exact clearing step. A green report cannot create the owner's go; a board relay cannot lift an authority refusal. |

Reuse Foundation's procedure and [release-lane delivery's existing inspection][delivery-guards]; do not call its mutating setup merely to prepare. Registered checks remain named trusted code, not arbitrary imports/shell in run records. The wrapper reports all checkable problems in one pass as gates/decisions (compatible with DT's refusal contract), plus informational diagnostics and uncheckable evidence. Suggested command status: zero only when all required checks pass, nonzero on refusal or observation failure, with structured reason/role/evidence. No false pass from an empty history, failed query or missing adapter.

The pinned [run_prepare.py][a-prepare] is a source donor for conservative observations, not the completed HB-6 implementation: it exposes `run(root, number)`, compares three Astrid records to live trusted main, and prints INFO/WARNING/BLOCKER. Missing source identities and unavailable scope history can be warnings there; no immutable `check-start` record check is implemented in that file. HB-6 must enforce the stronger required-identity refusal above. A ref that moved between preparation and start requires a new reviewed observation/assignment, not a quiet update.

## 10. Exhaustive named-script mapping

All Astrid paths in this section are at `01f781b2c9154b354cdaf1b26e63c85056bf7782`. “Product” means the consumer workspace's policy or product integration; it does not mean moving workflow scripts into Astrid Runtime/App. Mechanism promotion is conditional on the two witnesses and exact proof. HB-9 retires generic copies only after parity and a real handoff; retaining a temporary wrapper is not a claim that retirement is complete.

| Named script | Otto destination | Product/local remainder or exclusion | Source evidence |
| --- | --- | --- | --- |
| `agent/shared/run-contract/inbox.py` | HB-2a read/watch: authenticated pagination, ordered comments, bounded wait and caller cursor input. | Astrid command binding during migration only; replace and retire after parity. Its `--after` is not a durable acceptance cursor. | [Lines 13–42][inbox]; blob `4360416237366af9522c4a8620e353eed12bd0d0`. |
| `scripts/boards.py` | HB-2a/HB-4 transport, board discovery interface and roster projection; HB-2b adds checked writes, absent at this pin. | Board-title spellings, numbered releases, lane paths and legacy roster conventions become workspace configuration. | [Lines 27–166][a-boards]; blob `af13a20a449bbbf1dee83fb0c1a2aac0860b8e57`. |
| `scripts/board_health.py` | HB-4 six shared signals over normalized messages and canonical task/relationship readers. | Role schedules, thresholds, required reviews/close form and carry syntax remain declared policy. Defer extra heuristics as explained above. | [Lines 33–62, 114–225, 228–306, 396–462][a-health]; blob `d4e6990db8ab1648dcc592117d1e77d7f8590c85`. |
| `scripts/model_usage.py` | HB-5 private append-only events and provenance-aware summary. | Workspace route/model choices and role vocabulary; private provider details stay private. | [Lines 22–96][a-usage]; blob `fd0d5127bd40c948dbfd09ad08f0e37568fb3a57`. |
| `scripts/run_prepare.py` | HB-6 wrapper over Foundation, delivery source guards and registered scope checks. | Astrid aliases, numeric plans/releases, exact decision prose and branch/layout rules. No wholesale port of its parsers. | [Lines 304–405, 413–583, 587–706][a-prepare]; blob `8bac95326d4eb2889d5db4d79584faa627aa65df`. |
| `agent/shared/workstreams/codex-in-claude-cloud/board-read.sh` | HB-2a shared reader; optional adapter compatibility formatter for `new`/`last-from`. | Historical role aliases and latest-own-post convention are not authorization or acknowledgement. | [Lines 1–51][cloud-reader]; blob `a96e8d93ad0501ad13e5c3d39cd3c226cfe8a3c1`. |
| `agent/shared/workstreams/codex-in-claude-cloud/codex-runner.sh` | Optional cloud adapter's owned process start/resume, heartbeat, final-status parsing and bounded recovery. | **Product:** `money()` RunPod balance/pod polling (46–52) and GPU rental/cleanup prompts (62–63, 79). Exclude these from generic Otto. | [Lines 19–44, 46–56, 66–102][runner]; blob `58f556274b5a5d651a333d7f26c311163599c642`. |
| `agent/shared/workstreams/codex-in-claude-cloud/codex-hold.sh` | Optional cloud adapter's in-turn waiter and supervision, calling the common reader. | Host/receipt format remains adapter-specific; roles come from the run binding. Replace first-arm/early cursor advancement before claiming delivery safety. | [Lines 1–53][hold]; blob `2954b1eddf38c80b1f8d743412adcfc5fdfd3ba2`. |
| `agent/shared/workstreams/codex-in-claude-cloud/codex-hold-daemon.sh` | Optional cloud adapter's detached supervisor and evidence, with durable cap semantics added before qualification. | Host hook installation is optional host setup. Do not copy it into core guidance or claim it wakes a stopped host. | [Lines 1–45][daemon]; blob `65ee08ba68e4790cc6829b9e179535837640be94`. |
| `agent/shared/workstreams/codex-in-claude-cloud/fetch-artifacts.sh` | Optional artifact-retrieval capability using repository/run/artifact identities and a bounded destination; reuse GitHub transport. | Product-specific artifact expectations/filter choices stay consumer configuration. First-100 listing is not proof of complete enumeration. | [Lines 1–20][artifacts]; blob `f3f48ee82e3f4f3f7f3667e506bb87d780c1e526`. |

The cloud directory contains those five executable shell scripts and `manager-brief.md`. The latter and adjacent `codex-in-claude-cloud.md` split the same way: host mechanics into adapter reference; Astrid roles, release branches/paths, commands, policies and product actions remain local. The workstream itself says ordinary one-task workers need no long-running manager runner/keep-alive. Do not install that architecture on every worker.

For completeness, Plan 119's archived executable donors also have a disposition. They are evidence only, not a second implementation to install:

| Donor under `plans/119-board-message-delivery/evidence/prototype/` | Destination/disposition |
| --- | --- |
| `board_watch.py` | Otto delivery-controller ideas; replace incomplete crash/identity behavior with the HB contract. |
| `github_board.py` | Otto common authenticated reader/parser; do not port its first-12-lines regex/alias authorization. |
| `codex_exec_delivery.py` | Deferred optional native CLI adapter (BD-2); preserve owned-process and same-runtime evidence. |
| `codex_app_server.py` | Deferred optional daemon/desktop adapter (BD-2); native queue evidence stays distinct from a running turn. |
| `board-read.sh` | Deferred optional cloud compatibility wrapper (BD-3), never the core output/authority format. |

Direct dependencies do not justify copying another stack: `scripts/contribution_api.py`'s plain GET is superseded here by Otto's conditional reader; `scripts/workspace.py`'s repository normalization/source trust maps to existing Otto configuration and delivery guards. Their remaining Astrid registration/contribution policy stays product-local. Prototype trial limitations are recorded in its [README][prototype].

## 11. Follow-on boundaries, acceptance and proof

This inventory makes the later work reviewable without starting it or editing its cards:

| Card | Contract it implements or proves |
| --- | --- |
| RS1 | Independent judgment of this document, including first adapter, BD dispositions and named-script split; one declared round. These research helpers are not that review. |
| HB-2a | Common read/watch, strict routing, per-recipient state/journal, conditional reads and existing continuation-chain traversal. Use a fixture adapter seam; no DT-3b dependency. |
| HB-2b | Type-checked writes, operation-identity single-create/reconciliation and safe continuation creation, after DT-3b lands on main. |
| HB-3 | Adapter boundary, selected local OMP/relay implementation and schedule generation; keep the cloud adapter's approved optional location/scope explicit. Qualify capability by operation, not host name. |
| HB-4 | Roster and six health signals, settings, lateness-adjusted missed slots and coverage; later consume shared holder/load state without circular dependency. |
| HB-5 | Optional private usage ledger/summary; never a prerequisite for HB-8/R. |
| HB-6 | Read-only prepare/check-start using existing source and readiness machinery, refusing missing/stale required identity. |
| HB-7 | Move host mechanics beside adapters; preserve common authority/custody/proof laws. |
| HB-8 / R | Otto-dev installed pilot on exact candidate, delivered message and actual wake, measured schedules, health, capped recovery/BLOCKED, then the declared review and owner publication. |
| HB-9 | Owner-gated Astrid adoption after R and SW-9 receipt: one command family at a time; board post and health together; full-day slot shadow, recorded parity, tested revert and real handover before retirement/Plan 119 supersession. |

Minimum follow-on failure cases: two recipients on one issue; self-account traffic; wrong run/session/author; edited logical message; launch-to-STATUS gap; two watchers; crash before send and after acceptance; lost ACK; incomplete page; cached unchanged read; full-board rollover; unknown relay send; reused/foreign tab; retired binding; duplicate tick; late tick; schedule drift; exhausted restart cap; Lead ask versus unrelated reply; explicit supersession; missing accepting review; missing close fields; moved dependency; private observed/reported usage; moved source ref, mismatched run record and unavailable required evidence. These are future implementation acceptance cases, not tests run for this document.

### HB-1 criterion check

- BD-1, BD-2, BD-3, BD-4 and BD-5 each have one explicit keep/defer disposition with a reason; the retained and dropped subrequirements are separately named.
- Every named Astrid script is mapped in section 10, including all five scripts in the cloud directory. Generic mechanisms and product-only RunPod operations have separate destinations.
- Delivery/wake, checked writes, cheap reads, host location/current choice, measured lateness/slots, roster/health, model usage and readiness each have a contract and evidence limitations.
- Source observations are pinned; proposed behavior is distinguished from existing code. Three bounded research helpers supplied readings/inventories; the author made the contract decisions.

### Validation boundary

The author can read/push through the GitHub connector and run local document checks. The sandbox has Python and git, but no Otto executable/module or repository checkout. No astrid-dev command, live host probe, paid service or product test was run. HB-1 does not require implementation/runtime proof. The manager reads this artifact against its criterion and runs pinned/source `otto check` on the submitted task head and merged project head in its own checkout. Otto has no Proof-trailer workflow; no hosted test pass is implied by a task push.

The handoff records the executed local coverage/format check and remote parent/path/blob verification with their results. Manager criterion acceptance and `otto check` remain outstanding until that handoff is accepted. No merge, tasks tick, other record change, PR or consumer retirement is part of this candidate.

## Source links

[lane]: https://github.com/banodoco/otto/blob/5cf9fdd115b9f716c8a00609d71c6873e25b14b4/dev/releases/dispatch-mechanism/briefs/boards-and-hosts.md
[hb-plan]: https://github.com/banodoco/otto/blob/5cf9fdd115b9f716c8a00609d71c6873e25b14b4/dev/projects/agent-hosts-and-boards/plan.md
[hb-inputs]: https://github.com/banodoco/otto/blob/5cf9fdd115b9f716c8a00609d71c6873e25b14b4/dev/projects/agent-hosts-and-boards/inputs.md
[release]: https://github.com/banodoco/otto/blob/5cf9fdd115b9f716c8a00609d71c6873e25b14b4/dev/releases/dispatch-mechanism.md
[operating]: https://github.com/banodoco/otto/blob/5cf9fdd115b9f716c8a00609d71c6873e25b14b4/guidance/operating-contract.md
[old-contract]: https://github.com/banodoco/otto/blob/84fa9828fe0eaa00b9e6d4792fffac311449f3ac/guidance/run-contract.md
[o-boards]: https://github.com/banodoco/otto/blob/5cf9fdd115b9f716c8a00609d71c6873e25b14b4/otto/boards.py
[o-gh]: https://github.com/banodoco/otto/blob/5cf9fdd115b9f716c8a00609d71c6873e25b14b4/otto/gh.py
[start]: https://github.com/banodoco/otto/blob/5cf9fdd115b9f716c8a00609d71c6873e25b14b4/guidance/workstreams/start-session.md
[board-guidance]: https://github.com/banodoco/otto/blob/5cf9fdd115b9f716c8a00609d71c6873e25b14b4/guidance/workstreams/boards.md#L65-L91
[handover]: https://github.com/banodoco/otto/blob/5cf9fdd115b9f716c8a00609d71c6873e25b14b4/guidance/workstreams/hand-over.md
[liveness]: https://github.com/banodoco/otto/blob/5cf9fdd115b9f716c8a00609d71c6873e25b14b4/guidance/references/environments/session-liveness.md
[delivery-guards]: https://github.com/banodoco/otto/blob/5cf9fdd115b9f716c8a00609d71c6873e25b14b4/otto/delivery_guards.py#L257-L474
[transitions-plan]: https://github.com/banodoco/otto/blob/5cf9fdd115b9f716c8a00609d71c6873e25b14b4/dev/projects/declared-transitions/plan.md
[dispatch-plan]: https://github.com/banodoco/otto/blob/5cf9fdd115b9f716c8a00609d71c6873e25b14b4/dev/projects/task-dispatch-and-flow/plan.md
[otto-host-receipt]: https://github.com/banodoco/otto/issues/176#issuecomment-7572917173
[sentinel-receipt]: https://github.com/banodoco/otto/issues/176#issuecomment-7572925544
[hb1-launch]: https://github.com/banodoco/otto/issues/132#issuecomment-7573160906
[dispatcher-correction]: https://github.com/banodoco/otto/issues/176#issuecomment-7571300160
[astrid-host-receipt]: https://github.com/banodoco/astrid-dev/issues/3191#issuecomment-7570869320
[relay]: https://github.com/banodoco/astrid-dev/blob/dc0a698d00043d9a840d2cb8f57550f1fc1ca68d/agent/shared/workstreams/chatgpt-browser-relay.md
[a119-plan]: https://github.com/banodoco/astrid-dev/blob/01f781b2c9154b354cdaf1b26e63c85056bf7782/plans/119-board-message-delivery/plan.md#L7-L54
[a119-tasks]: https://github.com/banodoco/astrid-dev/blob/01f781b2c9154b354cdaf1b26e63c85056bf7782/plans/119-board-message-delivery/tasks.md#L9-L17
[a119-review]: https://github.com/banodoco/astrid-dev/blob/01f781b2c9154b354cdaf1b26e63c85056bf7782/plans/119-board-message-delivery/evidence/sense-check.md#L7-L12
[prototype]: https://github.com/banodoco/astrid-dev/blob/01f781b2c9154b354cdaf1b26e63c85056bf7782/plans/119-board-message-delivery/evidence/prototype/README.md
[inbox]: https://github.com/banodoco/astrid-dev/blob/01f781b2c9154b354cdaf1b26e63c85056bf7782/agent/shared/run-contract/inbox.py
[a-boards]: https://github.com/banodoco/astrid-dev/blob/01f781b2c9154b354cdaf1b26e63c85056bf7782/scripts/boards.py
[a-health]: https://github.com/banodoco/astrid-dev/blob/01f781b2c9154b354cdaf1b26e63c85056bf7782/scripts/board_health.py
[a-usage]: https://github.com/banodoco/astrid-dev/blob/01f781b2c9154b354cdaf1b26e63c85056bf7782/scripts/model_usage.py
[a-prepare]: https://github.com/banodoco/astrid-dev/blob/01f781b2c9154b354cdaf1b26e63c85056bf7782/scripts/run_prepare.py
[cloud-workstream]: https://github.com/banodoco/astrid-dev/blob/01f781b2c9154b354cdaf1b26e63c85056bf7782/agent/shared/workstreams/codex-in-claude-cloud.md
[cloud-reader]: https://github.com/banodoco/astrid-dev/blob/01f781b2c9154b354cdaf1b26e63c85056bf7782/agent/shared/workstreams/codex-in-claude-cloud/board-read.sh
[runner]: https://github.com/banodoco/astrid-dev/blob/01f781b2c9154b354cdaf1b26e63c85056bf7782/agent/shared/workstreams/codex-in-claude-cloud/codex-runner.sh
[hold]: https://github.com/banodoco/astrid-dev/blob/01f781b2c9154b354cdaf1b26e63c85056bf7782/agent/shared/workstreams/codex-in-claude-cloud/codex-hold.sh
[daemon]: https://github.com/banodoco/astrid-dev/blob/01f781b2c9154b354cdaf1b26e63c85056bf7782/agent/shared/workstreams/codex-in-claude-cloud/codex-hold-daemon.sh
[artifacts]: https://github.com/banodoco/astrid-dev/blob/01f781b2c9154b354cdaf1b26e63c85056bf7782/agent/shared/workstreams/codex-in-claude-cloud/fetch-artifacts.sh
