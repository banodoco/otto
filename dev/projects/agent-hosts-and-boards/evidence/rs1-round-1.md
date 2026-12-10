# RS1 round 1 — Agent hosts and boards

**Verdict: ACCEPT.** No blocking finding. Finding 1 is a nonblocking clarification of an existing delivery invariant; it does not require another design decision or implementation before this contract can be accepted.

## Review identity and scope

| Item | Exact review boundary |
| --- | --- |
| Reviewer | `boards-and-hosts-RS1-1`; independent of HB-1's author and this project's work |
| Review | RS1, round 1 of the maximum 1 |
| Repository | `banodoco/otto` |
| Base | `737ceadf7a0b139d3eed51942d23de548d83f7f8` |
| Candidate | `project/agent-hosts-and-boards` at `a4bc26c2b2f8c15a92935cb34b16fdb2aa6419a6` |
| Reviewed change | Only `dev/projects/agent-hosts-and-boards/evidence/hb-1.md`: 348 added lines, no deletions |
| Report branch | `review/agent-hosts-and-boards/RS1`, cut from the candidate above |
| Authority | The user's review assignment, the manager's [start ACK](https://github.com/banodoco/otto/issues/132#issuecomment-7573797504), and the [RS1 review dispatch](https://github.com/banodoco/otto/issues/132#issuecomment-7573751991), through the Otto execution bootstrap |

This review asks whether HB-1 supplies a sound contract and complete inventory for the [project outcome and Completion](https://github.com/banodoco/otto/blob/a4bc26c2b2f8c15a92935cb34b16fdb2aa6419a6/dev/projects/agent-hosts-and-boards/plan.md), including the HB-1 criterion: disposition every Plan 119 BD card and map every named Astrid script to Otto or product/local policy. It is not the final review of implemented delivery, installed adapters or consumer adoption.

I followed the research/review-chat and sense-check procedures at astrid-dev `16146226611552b125b227b1c8d9b9d4ae3624bc`, through [Otto's execution bindings](https://github.com/banodoco/otto/blob/5cf9fdd115b9f716c8a00609d71c6873e25b14b4/dev/releases/organisations/references/astrid-execution.md). I read the actual active [dispatch-mechanism lane brief](https://github.com/banodoco/otto/blob/5cf9fdd115b9f716c8a00609d71c6873e25b14b4/dev/releases/dispatch-mechanism/briefs/boards-and-hosts.md); the board continues to use the instructed `otto-organisations-2026-12` run identifier.

## Evidence and method

I read the plan's outcome and Completion, the task rows and HB-1's claim and evidence, then the exact candidate diff. The [author handoff](https://github.com/banodoco/otto/issues/132#issuecomment-7573389079) and [manager MERGED receipt](https://github.com/banodoco/otto/issues/132#issuecomment-7573474976) identify the submitted and integrated candidates. The comparison has two commits: author commit `3c3082509fa2e4f6b0121f3908927f914dec4d2c`, whose sole parent is the review base, and merge commit `a4bc26c2b2f8c15a92935cb34b16fdb2aa6419a6`, whose parents are that base and author commit. The entire added-file patch reconstructs the exact reviewed document.

Three bounded, read-only helpers checked separate questions:

- Plan 119 dispositions, all named scripts, directory completeness and source descriptions.
- Current host evidence, adapter choice, D1, lifecycle, schedule/lateness and guidance placement.
- Delivery/acceptance, checked writes, conditional reads/continuation, health, usage and readiness.

Their results were evidence for my judgment, not separate review verdicts. I read the full contract myself, checked the original BD task table and Plan 119 completion, the cited live host receipts, the DT/TD interfaces, Foundation board rules and the reused source-inspection boundary. I retained the verdict and the report.

All work was through the GitHub connector. No Otto or astrid-dev command, host probe, test run or workflow dispatch was performed. The manager's recorded installed/source `otto check` results establish its document-validation receipt; they are not a substitute for the contract judgment below.

## HB-1 criterion: Plan 119 dispositions

The five rows in [HB-1 §4](https://github.com/banodoco/otto/blob/a4bc26c2b2f8c15a92935cb34b16fdb2aa6419a6/dev/projects/agent-hosts-and-boards/evidence/hb-1.md#L69-L93) correspond to the [original BD task table](https://github.com/banodoco/astrid-dev/blob/01f781b2c9154b354cdaf1b26e63c85056bf7782/plans/119-board-message-delivery/tasks.md#L9-L17). Each has an explicit disposition, reason and destination.

| Original card | Disposition | Independent assessment |
| --- | --- | --- |
| BD-1 — Board read and delivery boundary | KEEP | Retains exact binding, pre-launch watermark, per-recipient state, journal before signalling, explicit acceptance and reconciliation. It reuses the parser and authenticated reader without coupling polling to the transition engine. |
| BD-2 — Codex adapters | DEFER | Defers the native CLI and desktop production ports because they are not the first currently evidenced two-workspace route. Keeps owned-runtime interruption and queue/acceptance/wake distinctions in the common contract. |
| BD-3 — Claude proxy reader | DEFER | Moves generic reading into HB-2a; keeps any legacy formatting/filter compatibility inside the optional cloud adapter. It correctly distinguishes six fixtures from the still-unproved live proxy round trip. |
| BD-4 — Registration, handover and pin | KEEP | Preserves the launch-to-STATUS interval, resume continuity and retirement before replacement. Generic binding belongs to HB-3; the Astrid switch remains HB-9 and retains its release, handoff and owner gates. |
| BD-5 — Supported-host round trip | KEEP, with an explicit supported-host limit | Requires live installed-candidate delivery/wake and handover for the supported route, including failure cases. It does not claim every historical host is supported or require those deferred ports before the selected pilot can ship. |

These cuts are within the current HB plan's explicit instruction that Plan 119's proposed guarantees are a starting list, not inherited requirements. The old plan remains queued and unimplemented; HB-1 does not present its prototype or historical scope acceptance as shipped behavior. Its treatment of alias routing, the launch gap and lost acceptance follows the [original scope findings](https://github.com/banodoco/astrid-dev/blob/01f781b2c9154b354cdaf1b26e63c85056bf7782/plans/119-board-message-delivery/evidence/sense-check.md).

## HB-1 criterion: every named script

The inventory helper fetched every script at `01f781b2c9154b354cdaf1b26e63c85056bf7782`, checked its returned blob against HB-1, and independently listed the cloud directory. The directory has the five shell scripts below plus `manager-brief.md`. [HB-1 §10](https://github.com/banodoco/otto/blob/a4bc26c2b2f8c15a92935cb34b16fdb2aa6419a6/dev/projects/agent-hosts-and-boards/evidence/hb-1.md#L248-L277) covers all ten required scripts and the extra archived donors.

| Named Astrid script | Otto destination | Policy or product boundary preserved |
| --- | --- | --- |
| `agent/shared/run-contract/inbox.py` | HB-2a reader/watch inputs | Astrid command binding is temporary; the source's numeric cursor is not represented as a durable acceptance cursor. |
| `scripts/boards.py` | HB-2a discovery/read interfaces, HB-4 roster; HB-2b checked writes | Board-title, numbered-release and legacy role/layout conventions stay in workspace configuration. The old source is not falsely credited with later post/read/watch work. |
| `scripts/board_health.py` | HB-4's six shared signals | Role schedules, thresholds, review/close forms and carry syntax remain declared policy. Extra historical heuristics are expressly deferred. |
| `scripts/model_usage.py` | HB-5 private event ledger and summary | Workspace route choices stay local; exact provider/model details stay private. A supplied receipt is not falsely treated as authenticated runtime evidence. |
| `scripts/run_prepare.py` | HB-6 readiness wrapper and source observations | Numeric plans, Astrid record layouts and decision prose stay local. The donor's warnings and lack of immutable check-start comparison are acknowledged. |
| `agent/shared/workstreams/codex-in-claude-cloud/board-read.sh` | HB-2a shared reader; optional cloud compatibility formatter | Role aliases and latest-own-post conventions cannot establish authority or acknowledge an instruction. |
| `agent/shared/workstreams/codex-in-claude-cloud/codex-runner.sh` | Optional cloud adapter's owned-process lifecycle | RunPod balance/pod polling and GPU rental/cleanup instructions remain product-only. |
| `agent/shared/workstreams/codex-in-claude-cloud/codex-hold.sh` | Optional cloud waiter/supervision | Host receipts remain adapter-specific. First-arm skipping and early cursor advancement must be replaced before qualification. |
| `agent/shared/workstreams/codex-in-claude-cloud/codex-hold-daemon.sh` | Optional detached supervisor | Host-hook setup remains optional. A process-local restart counter and a daemon that cannot wake its host are not claimed as durable liveness. |
| `agent/shared/workstreams/codex-in-claude-cloud/fetch-artifacts.sh` | Optional artifact capability | Product artifact expectations remain configuration. The first-100 listing is not complete-enumeration proof. |

The five prototype executables have individual dispositions as well. The adjacent cloud workstream and manager brief are split between adapter mechanics and local Astrid policy; the contract does not install a long-running supervisor on ordinary one-task workers. Supporting `contribution_api.py` and `workspace.py` behavior is also mapped to existing Otto transport/configuration rather than copied as another stack.

## Contract judgment

### Adapter choice and D1

The first OMP/browser-relay choice is supported by actual use in both workspaces. The [Otto dispatcher receipt](https://github.com/banodoco/otto/issues/176#issuecomment-7572917173) records OMP, the lane sentinel, an installed schedule and an observed one-off wake. The [Astrid delivery receipt](https://github.com/banodoco/astrid-dev/issues/3191#issuecomment-7570869320) records a relay RESUME to an exact chat and its on-page response. They justify selecting this route; neither proves the future Otto adapter or a recurring reliability bound.

The plan explicitly delegates selection from the hosts running at HB-1. [D1](https://github.com/banodoco/otto/blob/a4bc26c2b2f8c15a92935cb34b16fdb2aa6419a6/dev/projects/agent-hosts-and-boards/inputs.md#owner-decisions) fixes the cloud adapter's location inside Otto as an optional module. HB-1 preserves that location and says the first-adapter change does not remove the optional cloud work. The acknowledged HB-3 title reconciliation remains a manager action before its GO; it is not an unrecorded scope deletion or an HB-1 edit outside the allowed file. [HB-1 §§1 and 6.1](https://github.com/banodoco/otto/blob/a4bc26c2b2f8c15a92935cb34b16fdb2aa6419a6/dev/projects/agent-hosts-and-boards/evidence/hb-1.md#L7-L16)

### Delivery, acceptance and checked writes

The contract distinguishes a board create, native queue acceptance, target-history acceptance, activation of a turn and receiver processing. It retains separate scan and accepted frontiers, pending holes and receiver acknowledgements. A launch watermark precedes launch, and first STATUS cannot reset it. Failed pagination is incomplete coverage, not an empty healthy mailbox. Unknown submission pauses for native reconciliation; absence of a readable target is not evidence that no send happened. Replacement accounts for the old writer and pending work before activating a new binding. [HB-1 §§5.1–5.2](https://github.com/banodoco/otto/blob/a4bc26c2b2f8c15a92935cb34b16fdb2aa6419a6/dev/projects/agent-hosts-and-boards/evidence/hb-1.md#L99-L126)

These choices satisfy the plan's recovery boundary while remaining consistent with Foundation's at-least-once mailbox processing. They do not promise exactly-once business actions. Finding 1 below asks only for a more explicit statement of the logical delivery key.

Writes validate the envelope, registered body form, destination/run, actor binding and operation identity before network mutation. Same identity with changed content or target refuses. A confirmed native create identity establishes success; ambiguous creation reconciles or remains unresolved without a fresh identity as an escape. HB-2b consumes DT-3b after its main landing, while read/watch stays independent. The workspace owns message forms; TD owns consuming task-event/state semantics. This respects the [DT safe-send boundary](https://github.com/banodoco/otto/blob/5cf9fdd115b9f716c8a00609d71c6873e25b14b4/dev/projects/declared-transitions/plan.md) and avoids introducing another transition engine. [HB-1 §5.3](https://github.com/banodoco/otto/blob/a4bc26c2b2f8c15a92935cb34b16fdb2aa6419a6/dev/projects/agent-hosts-and-boards/evidence/hb-1.md#L128-L136)

### Cheap reads and board continuation

HB-1 reuses `otto/gh.py` and explicitly assigns the missing requester-context isolation and per-invocation memoization to HB-2a. It does not overclaim that ETag reads eliminate network work. Authentication, rate or page failure remains visible, and a 304 needs the matching cached representation.

The continuation contract handles the issue cap separately from pagination: one verified logical-board chain, safe successor creation, recorded successor identity, discovery even when the previous issue is full, and refusal of cycles or foreign run/repository jumps. HB-2a can read a pre-existing chain without waiting for DT-3b; HB-2b owns safe rollover creation. [HB-1 §5.4](https://github.com/banodoco/otto/blob/a4bc26c2b2f8c15a92935cb34b16fdb2aa6419a6/dev/projects/agent-hosts-and-boards/evidence/hb-1.md#L138-L144)

### Host capability, liveness and scheduling

Capabilities are evidenced per binding and host version, and controller identity is distinct from the target. Missing stop, wake, schedule, proof or artifact support cannot become success. A heartbeat proves the supervisor is alive, not that the target progressed. Restart budgets survive the supervised process and are not reset by a supervisor restart; exhausted caps or unconfirmed stop produce BLOCKED. The document accurately labels those as future qualification requirements rather than donor properties. [HB-1 §§6.1–6.3](https://github.com/banodoco/otto/blob/a4bc26c2b2f8c15a92935cb34b16fdb2aa6419a6/dev/projects/agent-hosts-and-boards/evidence/hb-1.md#L146-L190)

The relay contract addresses the source receipt's reused-tab hazard and preserves custody before navigation or closure. Plausible send followed by a failed verification read reconciles or becomes unknown; it is not automatically resent.

Schedules and launch cadence come from one slot-table entry, with a recorded version and installed-schedule read-back. Configuration drift and actual host lateness are separate. Lateness observations require paired due/start timestamps, a sample window and count; the expectation is pinned per slot, so later samples cannot erase a miss. A late tick serves its own slot once, and unknown scheduling coverage cannot count as healthy. The historical Antigravity delay is not repurposed as an OMP bound. [HB-1 §6.4](https://github.com/banodoco/otto/blob/a4bc26c2b2f8c15a92935cb34b16fdb2aa6419a6/dev/projects/agent-hosts-and-boards/evidence/hb-1.md#L192-L204)

### Roster, health, usage and readiness

All six required health signals have a contract: quiet, unanswered asks, load, merges without accepting review, closed lines and moved dependencies. Coverage, evidence, threshold source, responsible role and next action accompany the signal. Supersession belongs to the original asker; a different role's reply cannot discharge the Lead's decision. Declared sessions with no activity remain visible. Basic HB-4 health does not depend on TD-4; later shared holder/load state is consumed without building a competing state engine. [HB-1 §7](https://github.com/banodoco/otto/blob/a4bc26c2b2f8c15a92935cb34b16fdb2aa6419a6/dev/projects/agent-hosts-and-boards/evidence/hb-1.md#L206-L221)

Usage separates observed from self-reported evidence, keeps exact provider details private, deduplicates invocation retries and appends corrections. Missing/truncated data cannot become complete coverage or zero usage. HB-5 remains optional and does not accidentally become an HB-8/R prerequisite. [HB-1 §8](https://github.com/banodoco/otto/blob/a4bc26c2b2f8c15a92935cb34b16fdb2aa6419a6/dev/projects/agent-hosts-and-boards/evidence/hb-1.md#L223-L229)

Readiness is a read-only comparison against configured trusted repository/ref and exact source/policy/run identity. It reuses existing inspection and named checks, refuses missing or unverifiable required identity, separates owner decisions from technical gates, and never grants launch authority or quietly repins a moving ref. The existing source-inspection helper is actually read-only with respect to the selected repository/ref; the contract does not call mutating setup as preparation. [HB-1 §9](https://github.com/banodoco/otto/blob/a4bc26c2b2f8c15a92935cb34b16fdb2aa6419a6/dev/projects/agent-hosts-and-boards/evidence/hb-1.md#L231-L246)

## Finding 1. Make logical-message delivery deduplication explicit

**Classification: nonblocking clarification.**

**Evidence and impact.** [HB-1 lines 103–110](https://github.com/banodoco/otto/blob/a4bc26c2b2f8c15a92935cb34b16fdb2aa6419a6/dev/projects/agent-hosts-and-boards/evidence/hb-1.md#L103-L110) put both native issue/comment identity and logical `message_id` in the Message record, then describe Delivery using “message identity.” [Lines 121–126](https://github.com/banodoco/otto/blob/a4bc26c2b2f8c15a92935cb34b16fdb2aa6419a6/dev/projects/agent-hosts-and-boards/evidence/hb-1.md#L121-L126) require pre-send journaling, reconciliation and message-ID deduplication, but do not expressly say that two native comments carrying the same logical message and payload reuse one controller delivery entry. The retained [Plan 119 completion invariant](https://github.com/banodoco/astrid-dev/blob/01f781b2c9154b354cdaf1b26e63c85056bf7782/plans/119-board-message-delivery/plan.md#completion) is that a confirmed logical message is not delivered twice.

The intended behavior is already supported by the logical-identity conflict rule, native reconciliation, receiver deduplication and the retained duplicate proof case. This is not a finding of an implemented duplicate or a missing architecture. Making the key explicit would prevent a follow-on implementer from treating separate native comments as separate host signals and relying only on the receiver to suppress repeat work.

- **Outcome:** State one logical-message delivery identity per binding generation, with native comment IDs retained as observations of that identity; reuse its confirmed receipt, and refuse a conflicting payload under the same logical identity.
- **Route:** N. This is a bounded clarification of the existing invariant, not new design.
- **Scope:** `dev/projects/agent-hosts-and-boards/evidence/hb-1.md`, §§5.1–5.2 and a small worked example only. No code, task-state, adapter-choice or authority change.
- **Depends on:** HB-1.
- **Focused proof:** Read back two distinct native comment IDs carrying one logical ID and identical payload: one existing delivery receipt and no second host signal. With the same logical ID and changed payload, the result is conflict. No runtime proof is required for this documentation clarification; HB-2a retains the implementation case.
- **Blocks or not:** **Does not block RS1 acceptance.** The manager may adopt this small clarification or record why the existing wording suffices.

## Remaining implementation and adoption proof

ACCEPT closes this contract question only. The existing follow-on boundaries are sufficient and remain unchanged:

- HB-2a/HB-2b prove cursor, acceptance/recovery, checked-write, cache and rollover behavior; HB-2b still waits for main-landed DT-3b.
- Before HB-3 GO, reconcile its old title with the selected OMP pilot while preserving D1 and the explicitly retained optional cloud scope.
- HB-3/HB-8 qualify actual operations, real delivery plus wake, durable cap/BLOCKED behavior and paired recurring schedule samples on the exact candidate. A one-off wake or send receipt cannot stand for those.
- HB-4 proves each required signal and incomplete-coverage behavior. HB-6 proves pinned-source/run-record refusal, including missing required evidence.
- HB-7 moves host mechanics beside adapters while retaining common authority, custody and proof laws.
- HB-9 keeps its owner, release and SW-9 handoff gates, full-day family shadow, explained differences, tested revert and real handoff before script retirement.

These are the existing [follow-on acceptance obligations](https://github.com/banodoco/otto/blob/a4bc26c2b2f8c15a92935cb34b16fdb2aa6419a6/dev/projects/agent-hosts-and-boards/evidence/hb-1.md#L279-L307), not new findings or a claim that implementation has passed. The review found no other blocking or nonblocking defect within the requested contract scope.

The manager owns the report merge, the finding's disposition, the RS1 record and subsequent GOs. This reviewer changes only this report and opens no pull request.
