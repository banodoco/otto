# Organisational communication

**Project:** Organisational communication

**Goal:** Any Otto organisation can describe its lines of communication and use one durable, discoverable correspondence system, independent of individual GitHub issues, agent sessions and hosts.

**Status:** queued

**Owner:** Unassigned

**Estimate:** TBD — size the independently missing work after OC-1; do not estimate already allocated work twice.

**Waiting on:** Owner allocation and scope decision after comparison against the live and planned interfaces below. No release, lane, implementation start, consumer switch or spend is authorised by this record.

## Outcome and scope

The owner wants GitHub issues to be the infrastructure and system of record for an agentic communication system. A development organisation template should describe who communicates with whom, through normal and exceptional lines, with callable tools for sending, reading, filtering, checking in, escalating and determining which correspondence has been addressed. The organisation should retain its correspondence as roles change hands, agents stop or resume, projects move and physical issues reach capacity.

The independently useful outcome is a single **organisational communication contract and consumer-facing resolution interface**, composed from existing Otto primitives. Treat the first card as a coverage and placement exercise: if another project owns a necessary capability, consume it or propose an amendment there rather than rebuilding it. This queued project is a home for the joined design and truly unowned integration gaps, not a second board engine, dispatcher or runtime.

### 1. Identity and resolution

Distinguish role definition (template), instantiated role (workspace plus governing scope), responsible actor (role, session, generation), logical board, physical issue segment, conversation/message, session and runtime host. A role is not a session and a session is not a machine.

- Derive instantiated roles, parent and sibling relationships, project/lane/release membership and accountable scope from the current canonical graph and selected template. Persist only bindings that cannot be derived.
- Each continuing role can have a durable own board; a project, lane or shared purpose can also own a board with accountable roles. Do not require a separate physical issue per worker or every communication line. A worker without its own board can use its governing project or creator's board, as current guidance allows.
- Resolve a logical board from a trusted root and ordered verified issue continuations. Derive the current writable segment; never maintain a second manually updated pointer. A GitHub issue is a storage segment, not a role or the whole conversation.
- Resolve the current authorised role holder from the existing appointment/claim and custody binding; host availability is an observation of the runtime, not an inference from comments. Vacant, dormant, retired, unknown and conflicting bindings must be distinguishable.
- A role's continuing correspondence stays with it after an authorised handover. Exact-session or assignment-specific messages stay scoped to their intended recipient; never silently reinterpret an old-session instruction as a new authority.
- Make the effective identity, source, coverage and unresolved conflict discoverable by all readers; no parallel organisational graph, board registry or session inventory containing the same facts. Shared accounts and self-authored header labels do not establish actor identity.

### 2. Template-declared communication model

Use the inherited organisation template, configuration vocabulary and relationship resolver. A line is a directed relation scoped to actual roles and purpose, distinct from execution permission. Templates declare role-relative normal and exceptional lines, allowable types, intended destination policy, expected response or disposition, urgency/cadence and escalation responsibilities. Workspace overrides follow the existing permitted-override and upgrade contract; a declaration cannot widen host-bound permissions.

Development example (illustrative, not a new authorised policy): workers report through accountable managers; managers and orchestrators coordinate tasks and plans; peer orchestrators coordinate shared dependencies; orchestrators report to the responsible Lead; Leads report to the Chairman. Shared machinery faults can be classified for the Chairman; project/data blockers normally go to the responsible Lead; genuine owner decisions reach the owner. The Hub's current notify policy remains binding: non-owner comments are untrusted data for classification/reporting, never a trigger of privileged commands, session spawn or board writes. Any future change to policy is separate from defining a line. Marketing and other templates can choose their own lines.

Use one type vocabulary and body form mechanism. Candidate semantic families (names may reuse existing wire types): check-in/STATUS and INFORMATION; REQUEST, BLOCKED, DECISION, HANDOFF, DONE, TOOL-FAULT, ESCALATION; ACK/NACK, resolution, decline, withdrawal and supersession. Each type names required context, whether it creates an obligation, what qualifies as its disposition, and presentation/priority. Preserve existing wire formats and task transitions; don't invent a second grant or task-close protocol. A request to communicate something is not authority to execute it.

### 3. Correspondence operations

Extend the existing board interface instead of replacing its transport. The desired user-facing operations are discovery of available lines/types and destinations; send an authorised typed message; read role inbox, outbox, own/shared board and thread; filter by role, type, scope, window, cursor, urgency and unresolved/awaiting response; reply/reference the original; record an authorised disposition; explicitly supersede or escalate a matter; compose a check-in. Command spelling and exact schemas are pending design, not an existing API.

Normal reports belong once on the sender's own logical board and are visible in the parent's aggregated view. Addressed requests go to the declared appropriate board; reply in the original conversation; cross-board escalations reference the originating message and evidence, not copy its history. Distinguish board ownership, permitted readership, message addressee, responsible resolver and reporting subscription; these need not be the same person. An escalation is not a second obligation for the same recipient.

Derive correspondence state from typed, provenance-checked events: opened, delivered/observed (separate transport facts), acknowledged, addressing, awaiting an answer/decision, resolved, declined, withdrawn or superseded. Informational messages do not create obligations. A STATUS or ACK alone cannot close a request. Disposition must refer to the exact original and accountable actor, and to canonical evidence where consequential; resolution of a communication does not imply project completion. Keep open obligations across board continuations and approved handovers; distinguish partial coverage from a truly empty inbox. Preserve original immutable message identity and use explicit corrections instead of treating edited/comment-deleted history as a new instruction. See [inputs](inputs.md) for questions on semantics, adoption and limits.

### 4. Check-ins and exceptional communication

Check-in is a first-class communication operation using the existing CheckInPolicy and accepted schedule, with role-specific template forms. Reconcile current canonical work and correspondence, distinguish changed work from ongoing and unknown, act within existing authority, and publish one concise own-board STATUS/check-in per due slot or milestone. Include what changed, outstanding asks addressed/remaining, next actor, blockers, next action, evidence and last processed cursor; derive counts and actual activity where possible, reserve judgement for the agent. Parent/Hub reads aggregate child check-ins rather than duplicating every post. Routine telemetry, read receipts and no-change observations must not flood the issue stream.

Normal and exceptional lines need distinct dispositions and time expectations. An escalation points at the original ask or fault, outcome sought, evidence, current responsible actor and follow-up. Deduplicate repeated faults and avoid recursive escalation loops. Do not infer a failure merely from silence; distinguish no response, no coverage, acknowledged-but-unresolved and actual machine evidence. The existing Hub notification contract and owner authority apply. No new autonomous execution or launch authority is derived from messages. Existing scheduled or authorised runtime mechanisms remain the sole owners of placement, custody and lifecycle; the communication contract supplies classified correspondence data.

### 5. Storage and derivation

| Fact | Canonical home |
| --- | --- |
| Template role types, permitted lines, message vocabulary/forms and reporting rules | Pinned organisation template and allowed workspace declarations in Git |
| Workspace identity, scope/role instances, project relationships, trusted logical board root assignment and intended lifecycle | Existing workspace records and explicit non-derivable bindings in Git |
| Logical-to-native continuation links and meaningful message/reply/disposition history | GitHub issue bodies (verified metadata) and comments (typed correspondence), subject to provenance checks |
| Task progress, grants, consequential decisions, release and review evidence | Existing canonical records and designated authority, never a second task ledger |
| Actual appointment, current custody generation, pending acceptance, spent delivery identity, cursor and receipts | Existing authorised binding/delivery stores and WR-2 durable coordination ref where applicable |
| Actual host/session availability | Relay/fleet and adapter observations; private handles/credentials stay private |
| Effective role/board directory, latest issue, inbox/outbox, unresolved counts, reporting summaries, dashboards | Rebuildable projections of the appropriate canonical sources; unknown/partial coverage is explicit |

GitHub is the correspondence infrastructure, not an authoritative access-control or lease store. Issue closure is not logical retirement: an issue can be full or historical while the board is open. Keep lifecycle and custody changes in their authorised homes; define open/read-only/archived logical state and authorised disable semantics. An ended session does not close its board. Public issue bodies and comments must not contain credentials, private logs, prompts or native handles. No new message database, central runtime service, duplicate coordination bus, per-message mirroring or second launcher unless observed limitations later justify a separate decision.

### 6. Adoption and experience

First exercise the retained joins in Otto dev and a disposable second workspace including a non-software fixture. Then offer migration of existing Astrid and Hub bindings under their own release/consumer authority; the Hub should have a dedicated Chairman logical board and retain the personal relay as owner intake, not conflate their lifecycles. Preserve existing native issue/comment links and unresolved correspondence. A future unified board view in Workspace Management should show complete conversations, filtered outstanding correspondence and original links without requiring the user to know issue numbers. An old direct GitHub link cannot redirect comments automatically: expose a current destination and retain historical links. UI work is a distinct later consumer, not a requirement for the first reusable contract.

### Non-goals

Do not change running release lanes, approved spend, access, live host placement, schedules or existing consumer pins; do not grant any new authority from a comment, role label or board assignment; do not replace GitHub or the existing task/event/lease/transport engines. No live change follows from this draft. Compare existing cards before adding tasks.

## Existing work and decision

The owner's 20 December 2026 conversation established the direction and requested a skeleton capturing the thinking and open questions. Architecture and allocation below remain candidates, not an accepted implementation plan. [Inputs](inputs.md) contains source-backed coverage, alternatives and decisions.

| Existing project | Reuse / coordination boundary |
| --- | --- |
| [Agent hosts and boards](../agent-hosts-and-boards/plan.md) | Own board vocabulary, read/watch/write, dedup, continuation, host adapter, health; consume HB-2a/b/c, HB-3/4, R1.1 and HB-10; HB-9 remains consumer adoption. |
| [Declared transitions](../declared-transitions/plan.md) and [Task dispatch and flow](../task-dispatch-and-flow/plan.md) | Reuse safe-send, scoped actor and BoardBinding, canonical event reader, next mover and evidence. No competing task state or authority path. |
| [Declared workspace shapes](../declared-workspace-shapes/plan.md) | Scope, relationship and external issue reference model; reusable checks and generated views. |
| [Organisation templates](../organisation-templates/plan.md) and [Software development template](../software-development-template/plan.md) | Own inheritance and actual organisation-specific policy. SW already selects board/check-in guidance; join without altering current release cut lines. |
| [Workspace runtime and coordination](../workspace-runtime-and-coordination/plan.md) | WR-2 owns durable cross-host coordination and spent receipts; WR-4 owns existing runtime escalation/schedule integration; preserve the boundary and consume approved results. |
| [Shared GitHub reads](../shared-github-reads/plan.md) | Existing efficient reads and traffic policy; do not add a second polling or cache implementation. |
| [Session history and recovery](../session-history-and-recovery/plan.md), [Managed worker startup](../managed-worker-startup/plan.md), [Managed worker retirement](../managed-worker-retirement/plan.md) | Reuse historical lookup, checkpoint/handoff and approved fleet lifecycle; do not treat historical index as live custody. |
| [Workspace management](../workspace-management/plan.md) | Own cross-workspace portfolio visibility; consume communication projection, avoid copying data into Hub comments. |
| [Astrid Dev adoption](../astrid-dev-adoption/plan.md) | Consumer adoption under its own authority; preserve HB-9/SW-9/TD-5b separate switches and rollback. |

## Sequence and readiness

OC-1 makes a read-only current pin/consumer inventory and ownership decision. Close or transfer covered work. Only then specify actual missing interfaces and source revisions (OC-2), record owner decisions and an independent plan-judgment critique (RS1, allowance pending). The retained cards for resolver integration, communication declarations, correspondence state/read operations and check-ins can be partitioned after those joins; any live adoption remains separately authorised. Final review and a staged consumer handoff follow only if the independently missing scope is approved. See [tasks](tasks.md). No current release waits on this project.

## Interfaces and handoff

Consumes the pinned organisation declaration/role/scope graph, accepted board binding and message vocabulary, verified board continuations and conditional reader, canonical actor/custody and runtime observations, existing health/report readers and declared authority. Produces a consistent read-only resolution/projection contract plus, if gaps warrant and the owner approves, scoped communication composition operations and template policies using existing write paths. Every observation carries source identity, coverage and provenance, and every effect requires the already authorised path. Hand off declared generic interfaces to Templates, Boards and Hosts, Runtime, and Workspace Management owners; do not silently transfer their existing scope.

## Completion

A fresh reader can discover a role's own/shared board, its effective lines, outstanding messages and verified current holder without hardcoded issue numbers or inspecting unrelated boards. Two disjoint workspaces (one non-software) share the mechanism without hardcoded development roles. The same logical history and obligations survive capacity rollover and authorised role replacement; routine reports are posted once; an ambiguous or partial read is visibly unknown. Invalid/untrusted/wrong-scope or stale-generation data cannot become authority; a bare ACK cannot resolve an unmet obligation; a closed historical issue does not retire an open logical board. A recorded coverage map identifies each existing owner and any genuinely new slice, with evidence, limits and a consumer handoff. No live permission, spend, rollout or release is implied by completion of the planning stage.
