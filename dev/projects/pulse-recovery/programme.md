# What must happen after a worker stops

[Recovery project](plan.md) · [GitHub efficiency](../pulse-read-performance/plan.md) · [Astrid dispatcher](https://github.com/banodoco/astrid-dev/pull/6612)

A worker can stop and leave useful work behind. Keep that work, identify the next authorized action, and let the supervisor see whether that action produced the intended result. Faster reads should make the same evidence easier to obtain.

## Delivery map

| Track | First handoff | Accountability | Release boundary |
| --- | --- | --- | --- |
| Astrid dispatcher and supervisor hygiene, [#6612](https://github.com/banodoco/astrid-dev/pull/6612) | DH-1 inventories the producer. PRC-1 proposes the fixture independently. DH-3a detects exits. DH-5 exports observed attempt state. | Astrid Initiative Lead routes standalone dev tooling to a named manager. Fixes is a candidate. The fleet operator owns any external supervisor. | Local diagnosis can ship first. Automatic action stays off until both recovery races and authority checks pass. |
| [Pulse recovery](tasks.md) | PRC-2 defines how the consumer interprets the same observations. PRC-7 joins real producer and reader. | Otto Lead names the manager. The workspace holder acts, the direct supervisor checks the outcome and operations owns delivery faults. | One compatible producer and consumer pair plus an independently verified receipt. |
| [Pulse read performance](../pulse-read-performance/tasks.md) | PRP-1 measures the current read. PRP-2 fixes local overhead. Later cards share compatible observations. | Otto Lead names the reader owner. The credential broker operator handles authentication reuse within existing grants. | Independent rollout per optimization. Prove parity against the deployed review schema, then repeat against the recovery candidate before enabling both. |

Preserve previous projects and recorded verdicts. The [initial review project](https://github.com/banodoco/otto/pull/1157), [Shared GitHub reads](../shared-github-reads/inputs.md), [GI-4 attribution](../github-identity-consolidation/tasks.md) and [FQ-2 rehearsal](../fleet-qualification/tasks.md) supply existing components. Use the current test harness. The general agentic regression framework remains deferred.

## Coordination and approval

The owner authorized development and verification of all three tracks on 29 December 2026. The [reliability lane](../../releases/reliability/briefs/reliability.md) has one starter. The accountable Codex session `reliability-20261229` coordinates the [recovery start](inputs.md#owner-decisions), [performance start](../pulse-read-performance/inputs.md#owner-decisions) and [Plan 154](https://github.com/banodoco/astrid-dev/pull/6630). Each project has one independent RS1 and one final R. Preserve the dormant general test framework and existing policy. A planning review never substitutes for the implementation stops.

After authorization, DH-1 source inventory, PRC-1 fixture design and PRP-1 profiling can begin independently. Resolve the fixture identity before DH-5 consumes it. Use one writer per shared symbol. Serialize PRC-3 and PRP-2 for the source collector, PRC-4 and PRC-5 for the writer, PRC-5 then PRC-6 with PRP-6 for CLI integration, and PRP-2 and PRP-5 for the board reader. Work behind isolated fixtures can continue in parallel.

The Otto recovery manager owns the single joint proof. Start as soon as the DH-5 producer and PRC-6 consumer are available. PRC-7 records both exact trees, test commands, fixture digest, source observations and result. DH-6 consumes that same evidence and adds its local pin and cleanup checks. Neither side waits on the other's final verdict. A fleet patch, GI-4 deployment or faster reader is unnecessary for the disposable joint test. Preserve separate live and host-specific gates.

## Planning review

On 29 December 2026 a single independent Astra Max planning reviewer held the first draft. The reviewer rechecked all six findings and accepted the revised three-project design. The changes cover silent exits without a worker post, retry limits across replacement, historical actor verification, machine-readable review limits and proof ownership, measurable savings including unadopted callers, and scheduling of shared writers. This is planning evidence only. Both implementation stops remain unused.

## Design decisions

The independent Astra Max critique found that clearing a local record and releasing a board holder can each succeed while the other still blocks the task. Reconcile both under one operation identity. Prevent concurrent effects for the same attempt. Keep the admission window short enough that a newly ready sibling can start. Do not hold a lane lock for a worker's lifetime.

Astrid and Otto use “resume” differently. Delivering a message needs a live receptive session. A same-holder restart needs a recoverable attempt and supported runtime. Replacement needs authoritative transfer, a fresh admission and a newer generation. Inspect pushed work before choosing any of these. An accepted operation proves a decision. A matching start or proof demonstrates its effect.

### Minimum shared observation

Use an adapter over existing identities. DH-1 and PRC-1 pin one versioned fixture, digest and export example in the Otto test tree. Astrid tests consume the frozen bytes at that revision. Unsupported versions report a gap. No workspace name, provider, lane or host path belongs in core policy.

| Data | Rule |
| --- | --- |
| Identity | Schema version, workspace, canonical run, board run, repository and issue identity, task, attempt, holder and generation. Preserve the prior attempt and operation ID on replacement. Reject ambiguous mappings. |
| Evidence | Observed time, source revision and verifiable references. Separate board ownership, local receipt, relay take or terminal result, process liveness, charge certainty, worktree state, remote head, proof and permission. Omit private paths, secrets and raw logs. |
| Decision | State the next permitted action or hold, reason, responsible role, deadline and success condition. Mark unknown or incomplete facts explicitly. Recheck all mutating preconditions at execution. |
| Outcome | Join actual worker activity or a verified proof to the exact task, attempt and revision, or the explicitly linked successor. An ACK, a new process elsewhere or a busy lane cannot close a task. |
| Transport | Persist the source observation digest and evidence reference with the checked role report through the declared adapter. Resolve it from a clean authorized reader. Missing, stale, unverifiable or edited evidence preserves the open item. Never require supervisor access to a worker's local filesystem. |

### Protect a failed attempt across retries

At the adapter verify canonical run, workspace, task, issue, actual holder and known authoritative generation. Reject mismatched or missing identity. Verify any restored checkpoint against the exact attempt. Require a strictly newer generation on transfer. Serialize same-attempt restart and replacement against one durable predecessor operation ID. Before recording success, reconcile an accepted launch whose acknowledgement was lost. Unknown ownership, charge or launch state holds. Replaying a prior grant must never produce an automatic third worker after its authorized replacement failed.

### When no worker exists

On an independent supervisor clock, inventory eligible tasks and their expected dispatch slots before capacity, schedule, permit or checkout filtering. Join to execution by repository, run, task, stable expectation and current binding. Retain the original due time and first miss across retries and handoffs. Name disabled scheduling, expired permission, a dirty checkout, missed handoff, stale reservation or retained receipt when a trusted read establishes that cause. Missing, stale or partial coverage remains unknown.

An answer can settle the communication duty. Keep the outcome open through changed estimates, acknowledgements, removed receipts, replacement STATUS, unrelated movement and start-only evidence. Require an independent observation of the matching start and subsequent task progress. Review holds on expiry. Keep safe recovery, cleanup and retry authority in the dispatcher. Use the existing managed review and direct supervisor view. No new board or polling service in Pulse.

### When the worker never posts

On the reviewed Astrid main, eight lane bindings and the Lead are declared. Only Steerable Motion declares worker boards. The Astrid manager owns the authorized adapter configuration and attempt export per lane. Declare the observation source and check its actual holder and generation without requiring a worker post. A silent exit must create a scoped `ReviewSpec` with `dispatch=True`, an independently resolved authority reference, a stable task outcome and the responsible assignment. The Otto collector joins `ReviewCustody` and `ReviewEvidence` to that same subject. A missing grant, binding, producer or readable source raises a specific gap. Never infer dispatch permission or a missed duty from absence.

PRC-5 and PRC-7 exercise verifier conformance using isolated readers and simulated broker evidence. Real portable attribution and operator enrollment are separately required at PRC-8. Missing GI-4 blocks that live claim. A synthetic pass can never satisfy it.

### What the next supervisor sees

One row per responsibility shows last managed read, last verified delivery, action with proof, current result, ownership, recheck and gap. Keep stable finding ID and occurrence. Match a decision to its original delivery, revision and actor before applying it. A changed revision opens a new assessment while prior unresolved history remains visible. Keep confirmed historical omissions distinct from today's eligibility. A folded, failed, untrusted or unread pass cannot establish a miss.

Keep the current-slot sender checks strict. Verify historical deliveries separately against their original authenticated assignment and immutable evidence. Preserve a bounded reference to outstanding history on each checked handoff. If the carry would exceed the 60,000-byte writer limit, use a verified compact checkpoint and explicitly mark incomplete coverage until it can be resolved. Preserve current STATUS delivery with a gap if the checkpoint cannot be written. Test a clean host, retired session, missing anchor, legacy v1 and unknown future schema. Never silently omit the backlog or attribute old decisions to a successor.

A holder explains a wait with its gate and checkpoint, names a concrete repair with supporting evidence, commits to a follow-up or escalates to a declared recipient. Revisit at the earlier of a changed ruling, expiry or due check. Preserve the existing hold challenge for idle work and a hold carried twelve hours. Ask what independent work remains possible. An unchanged justified wait needs no repeat answer.

A confirmed omission, overdue decision or contradicted fix surfaces once to the direct supervisor. Preserve it until handled. A missed supervisory duty can move one step higher through a verified route. A possible systemic cause is filterable. Group independently observed examples by mechanism and scope before escalation. A missing sender or read path is an operations gap. An unavailable Chairman route remains visible. No broad reposts or duplicate issues.

## Acceptance tests

Use generated provider responses, a controlled clock, disposable worktrees and a fresh reader with a distinct send store. Record candidate identities, failing control, expected refusal and observed result for each row.

| Case | Required behavior |
| --- | --- |
| [No worker](https://github.com/banodoco/astrid-dev/issues/4871#issuecomment-8198243301) | Replay the missed 142/R1.12 take, selection on the renewed permit, retained receipt, archival, revised ETA and unrelated active 107/R1.6. Read ordinary and managed Pulse with an empty worker inventory and test supervisor visibility. An independent synthetic retry must show both start and progress. Replay the original cutoff after recovery. |
| [Silent exit](https://github.com/peteromallet/2nd-Renaissance-Man/issues/22#issuecomment-8189588306) | A exits at second 27 with no answer. Detect the matching terminal failure on the next poll. The old 2,700-second budget produced a simulated 2,673-second lag. Distinguish an empty successful exit, a late reply, and expiry before take. |
| Concurrent work | Make B eligible only after A releases admission. A second controller must start B while A remains stuck. Allow one authorized replacement for A, refuse duplicate effects and a late result from A's prior generation. Keep unknown charges, dirty work and intentional holds safe. |
| [Steerable Motion](https://github.com/banodoco/astrid-dev/issues/4869#issuecomment-8192958876) and [Agent Green](https://github.com/banodoco/astrid-dev/issues/5140#issuecomment-8194042760) | Stop after local archive only and after board release only. Restart twice. Finish only the missing authorized steps. The [Agent Green follow-up](https://github.com/banodoco/astrid-dev/issues/4418#issuecomment-8194351405) reported corrected state and a deferred pass. Recovery was still unproved. |
| [Portable Generation](https://github.com/banodoco/astrid-dev/issues/5140#issuecomment-8194043862) | Six exited one-shot holders receive no chat resumes. Inspect each head for proof first. Reconcile unfinished work and preserve current holds. A live session still receives exactly one directed reply. |
| Four eligible findings | Explain two with bounded gates, report one fix and omit one. Lose the publication ACK. A second reader sees one post, two waits, one unverified outcome and one verified miss. A linked answer closes the communication duty. Recovery remains open until matching progress arrives. |
| Changed evidence | Replace STATUS, move the source, age beyond the read window and change the holder. A prior miss stays traceable without blaming a successor. Verify a later answer against its original pass. A due wait returns without a new GitHub event. Link explicit supersession and later recurrence. |
| Trust and speed | Repeat with an edited comment, revoked access, unread page, replayed notification, missing sender and shared login on another host. No false clearance, duplicate action or cross-scope leak. Compare optimized and reference results at identical cutoffs. |

## Promotion and rollback

Capture the identities actually loaded on both sides. First run the disposable integration. Then compare read-only evidence on Steerable Motion, Portable Generation, a quiet lane and Otto Lead with a direct report, using current assignments. Never manufacture a live failure. Make missing examples explicit. The supervisor must act on at least one natural exception before claiming operational validation.

Release safe diagnostics, review history and read optimizations independently. Before enabling automatic recovery require an observed attempt bound to the exact approved pair, a usable sender and independent readback. Stop automation on a duplicate, permission mismatch or unsafe release. Reconcile in-flight effects and retain all history. Disable optimized reads on divergence and fall back to authoritative collection. Roll back to the last approved compatible pins and verify both hosts again.
