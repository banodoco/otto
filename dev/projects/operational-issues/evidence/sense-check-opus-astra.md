# Evidence — Opus 5.5's blueprint and Astra's sense-check

[Plan](../plan.md) · [Inputs](../inputs.md) · [Tasks](../tasks.md)

Two independent frontier reads produced this project: **Claude Opus 5.5** supplied the architecture, and **Codex GPT-6.3 Astra** sense-checked the folded design and returned **`HOLD`** with **five blocking findings (2–6)** and one non-blocking finding. **Every finding is adopted**, and the design reflected in [plan.md](../plan.md) is the corrected result. This record is the pack's `RS1` (`plan_judgment`) stop; `RS1-V` is the single verification pass that reads the revised contract.

Both reads were taken against `banodoco/otto@40cfa0e`. Requests and replies are quoted verbatim where they were supplied; the surrounding prose is the record of disposition.

## Check 1 — Claude Opus 5.5 (architecture and elegance)

**Route:** `aws/us.anthropic.claude-opus-5-5`, read-only. **Verdict:** the blueprint below; its placement, lifecycle and refusals are adopted.

### Blueprint, verbatim

```
# Otto `issues`: design

## 1. Where it fits: a new standalone project pack

Create a new pack, **`operational-issues`**, under the `operational-control` release. Do not fold it into another project.

- **`comms`** is transport: mail moving through `UNREAD→ACKNOWLEDGED→RESOLVED`. An issue is a durable work object that outlives any message about it. Folding issues into comms would mix up "I read the notice" with "the symptom is fixed".
- **`actor-agenda` (#630)** consumes obligations; it does not define them. An open issue with an owner is one source of obligations. `issues` should ship first, so `#630` gets a real trigger source instead of a speculative one.
- **`TOOL-FAULT`** becomes one way issues get created. A fault is tracked as a `system-bug` issue keyed by `fault_key`.
- **`momentum` (#634)** and **`p1-read-model`** read stale issues as a signal (`STALE ISSUE`) and as a `Finding`. They don't own any of it.

`issues` depends on `boards.py` (body form, notices), `Binding.reports_to`, and the escalation-chain derivation. It adds no new transport and no new scanner.

## 2. GitHub representation: (C) Hybrid, with strict roles

**Winner: (C).** The **GitHub Issue is the only state.** A board comment is only a wake pointer and never holds state.

- **(A) alone** needs a new watcher to wake roles, which breaks the no-second-scanner rule.
- **(B)** fails in several ways: board threads can't be closed or label-searched; dedup across hosts and repos is poor; it overloads the mail lifecycle with work lifecycle.
- **(C)** uses native close/reopen, label search, and cross-repo links. It wakes through the existing `board_wake`.

**Issue shape:**
- **Title:** `[otto-issue] <summary>`.
- **Body header**, validated by `validate_body_form` with `@body-fields`: `reporter, owner, kind, severity, scope, evidence, waiting-on, waiting-until, fault-key, signature, hosts, occurrences, owner-parent`.
- **Labels:** `otto:issue`, `otto:kind:{symptom|system-bug}`, `otto:owner:<role>` (exactly one), `otto:by:<role>`, `otto:state:{waiting|escalated}`, `otto:sig:<hash12>`.
- **Comments** are updates. **Close** means resolved.

Assignees are not used, because roles are not GitHub users.

## 3. CLI and lifecycle contract

Six verbs. `respond` is cut, because it is `update --reply <comment-id>`.

| Verb | Contract |
|---|---|
| `track "<summary>" --as R [--kind symptom\|system-bug] [--severity low\|med\|high] [--evidence X]… [--repo O/R] [--fault-key K]` | Checks for a duplicate first; a duplicate gets an occurrence added instead of a new issue. Prints `OI <repo>#N`. |
| `update N --as R [--note T] [--evidence X] [--reply C] [--waiting-on T --until TS] [--handoff R2]` | Adds detail or a response, sets or clears waiting, or transfers ownership atomically (one label swap). |
| `escalate N --as R [--reason T]` | Moves visibility one level up the chain. Ownership does not change. |
| `resolve N --as R --evidence <PR\|commit\|run URL>` | Closes the issue; evidence is mandatory. |
| `reopen N --as R --evidence X` | Reopens on regression; increments `regressions`. |
| `show [--as R] [--mine] [--stale] [--since 7d] [--json]` | Shows own issues plus the subtree below R. |

**States** are derived from the issue, never stored in a separate field: `open → waiting → escalated → resolved`. "Investigating" is cut; activity is simply the last-update timestamp. Closed always wins over any label.

**How `show` works:** descendants of R are the transitive closure of `reports_to` over the current config; one label listing per configured repo; issues whose owner or reporter is R or in R's subtree; an issue is stale when `now − last_activity > stale_after` (high = 4h, med = 24h, low = 72h); `waiting` suspends the stale clock until `waiting-until`; output is sorted STALE, then ESCALATED, then ORPHANED, then by tree depth.

## 4. Communication and escalation

- **One owner, always.** A `symptom` is owned by its reporter; a `system-bug` is owned by Chairman at `track` time with the reporter as a watcher; `escalate` adds visibility only, matching `escalated_from` semantics, and only `--handoff` moves ownership.
- **Wake notices.** Each escalation level posts one new interrupt type, `ISSUE`, to the target role's board, carrying the idempotency key `issue:<repo>#N:L<level>`, and `board_wake` handles the wake.
- **Stale auto-escalation.** A new `stale-issue` signal in `SIGNAL_NAMES` runs inside the existing health sweep and escalates at most one level per stale window along the authority chain.
- **TOOL-FAULT unification.** Posting a `TOOL-FAULT` calls `track(kind=system-bug, fault_key=…)`, so `fault_key` is the dedup key; a repeat occurrence edits the `occurrences/hosts` header in place and posts a comment only for a new host.

## 5. Edge cases and rules

1. Same symptom on 5 hosts — dedup on `fault_key`, otherwise on `signature`; result: one issue with N hosts.
2. Cross-repo — the issue lives in the repo that owns the fix; the originating context gets a cross-link comment.
3. Unilateral resolution — only the owner or an ancestor may resolve, and evidence is required.
4. Stale but blocked on something external — `waiting` must name a trigger and a deadline.
5. `reports_to` changes or a role retires — the tree is computed at read time; an owner whose role is gone makes the issue ORPHANED.
6. Rate limits — the core list API filtered by label (5000/h), not search (30/min); ETag conditional requests; a disposable cache keyed on `updated_at`; `--offline` serves from the cache with a staleness banner.
7. Regression — a `track` matching a signature closed within 30 days reopens that issue.
8. Human closes or reopens in the UI — GitHub is truth; `show` displays `resolved (human, no evidence)`.
9. Conflicting owner labels — the latest label event wins; the others are stripped on the next write.

## 6. Implementation DAG

IS-1 Model → IS-2 Role tree → IS-3 Write verbs → IS-4 `show` → IS-5 Escalation → IS-6 TOOL-FAULT ingest → IS-7 Integration seams, with review stops RS1 (after IS-1/IS-2), RS2 (after IS-4/IS-5), RS3 (after IS-6) and T.

Next step: hand this to `astra` for the RS1 `plan_judgment` sense-check, then open the project PR with `tasks.md` and `inputs.md` declaring the RS1–RS3 stops.
```

### What survives, and what changed

| # | Opus call | Disposition |
| --- | --- | --- |
| O1 | Standalone pack under `operational-control`; GitHub is the only state; a board comment is a wake pointer only | **Adopted verbatim.** |
| O2 | Six-verb lifecycle (`track`, `update`, `escalate`, `resolve`, `reopen`, `show`); `respond` cut | **Adopted.** `--as` semantics tightened by Astra 4. |
| O3 | One owner always; `escalate` moves visibility only; only `--handoff` moves ownership | **Adopted**, and made replay-safe with an `expected-prior-owner` precondition (Astra 4). |
| O4 | States derived, not stored; closed always wins | **Adopted**, and split into six orthogonal derived fields (Astra 6). |
| O5 | `TOOL-FAULT` creates a `system-bug` keyed by `fault_key` | **Adopted**, with occurrence identity separated from incident identity (Astra 3). |
| O6 | `waiting` must name a trigger and a deadline | **Adopted**, with staleness immediate past the deadline (Astra 6). |
| O7 | Rate-limit discipline: fixed-label list API, ETag, disposable cache, `--offline` banner | **Adopted verbatim** (`IS-4`'s `#735` proof). |
| O8 | Orphan handling when `reports_to` changes or a role retires | **Adopted.** |
| O9 | **Dynamic label scheme** (`otto:kind:*`, `otto:owner:*`, `otto:by:*`, `otto:state:*`, `otto:sig:<hash12>`) | **Rejected — Astra 2.** Replaced by the fixed `otto:issue` label plus validated body fields and append-only events. |
| O10 | Repeat occurrence **edits the `occurrences/hosts` header in place** | **Rejected — Astra 3.** Concurrent in-place rewrites of a shared counter lose updates; occurrences become append-only events and counts are derived. |
| O11 | A **new `ISSUE` interrupt type** for wake notices | **Rejected — Astra 5.** Escalation reuses the existing `REQUEST`/`BLOCKED` notices; `INTERRUPT_TYPES` is unchanged. |
| O12 | Sequential `open → waiting → escalated → resolved` state machine | **Rejected — Astra 6.** Waiting and escalation are orthogonal, derived independently. |
| O13 | `escalate` adds `otto:state:escalated` and `escalated-to: <role>` | **Rejected — Astra 2/6.** Visibility comes from a derived `escalation_visibility` field, not from labels. |
| O14 | Hardcoded authority chains (`Orchestrator → Release Lead → Initiative Lead → Owner`; machinery: `Chairman`) | **Rejected — Astra 6.** Routing is derived from `Binding.reports_to` with zero hardcoded chains. |
| O15 | Three review stops plus a taste round (`RS1`, `RS2`, `RS3`, `T`) | **Replaced — Astra's tightened budget.** `RS1` this round plus **one** `RS1-V` verification pass; implementation evidence becomes a mandatory per-card acceptance gate. |

## Check 2 — Codex GPT-6.3 Astra, `plan_judgment` — `HOLD`

**Route:** `plan_judgment` (Astra, read-only, independent). **Baseline:** `banodoco/otto@40cfa0e`. **Verdict:** `HOLD`.

### Response, verbatim

```
# HOLD — `operational-issues` architectural sense-check

**Keep the standalone project pack under `operational-control`. Do not greenlight the proposed implementation unchanged.** The distinction between durable obligations and communications is correct. The GitHub representation, authorization model, and escalation mechanics need tightening before execution.

Assessment based strictly on the supplied verified repository facts and proposal.

## Findings

### 1. NON-BLOCKING — Standalone project is the right boundary

`comms` owns message delivery; `issues` owns work lifecycle; `actor-agenda` consumes obligations; `momentum` consumes signals. Preserve those boundaries.

Do not make completion of `#630`, `#634`, or the read-model project prerequisites. Publish a stable issue projection they can consume independently. Coordinate the notice contract with active `#176`; do not independently redesign its transport.

### 2. BLOCKING — Dynamic labels are the wrong storage model

`otto:sig:<hash12>` creates an unbounded repository-wide label namespace. Owner and reporter labels create unnecessary configuration churn. Arbitrary label creation is not a verified broker capability.

**Commit this representation instead:**

| Datum | Canonical representation |
|---|---|
| Operational issue membership | Pre-provisioned `otto:issue` label |
| Kind, reporter, signature, scope | Validated structured body fields |
| Initial owner | Structured body field |
| Ownership transfers, waiting, escalation | Structured, authenticated issue events |
| Resolution | Native GitHub close/reopen plus evidence event |
| Occurrences | Append-only, uniquely identified events |

Optional fixed labels (`otto:system-bug`, `otto:waiting`, `otto:escalated`) are projections only. Omit them initially unless there is a demonstrated consumer.

Verify broker support for issue creation, listing, commenting, closing/reopening, and applying the pre-existing membership label **before implementation**. Do not assume PR/comment permissions imply issue-management permissions.

### 3. BLOCKING — Deduplication and concurrent mutation are unsound

[INFERENCE] Five hosts independently reading and rewriting `occurrences/hosts` can overwrite one another. Search-before-create also cannot guarantee uniqueness under concurrent creation.

More importantly, the verified `fault_key(host, error_signature)` includes a host argument. Cross-host equivalence is not established.

Specify:

- Separate **incident identity** (normalized error signature and relevant scope) from **occurrence identity** (host plus stable source-event identifier).
- Preserve existing `fault_key` semantics for compatibility.
- Append occurrence events; derive counts and distinct hosts. Never increment a shared body counter.
- Deduplicate within a declared canonical repository, using the fixed-label listing and parsed signatures.
- Define deterministic duplicate reconciliation and canonical redirects for concurrent creates. Do not promise atomic uniqueness without a verified serialization mechanism.

A disposable cache accelerates this; it never decides truth.

### 4. BLOCKING — Actor identity and ownership transitions

`--as R` cannot confer write authority. Resolve the actor through authenticated custody/binding and enforce standing permissions on **every mutation**. A supplied role is an assertion to validate, not an identity source. Read-only `show --as R` remains valid.

Define explicit authorization for handoff, escalation, resolution, reopening, and orphan reassignment. A merged PR is evidence, **not authority**.

Use deterministically ordered, authorized ownership events with an expected-prior-owner/version precondition. Reject conflicting transitions during projection. Exactly one effective owner must survive replay.

### 5. BLOCKING — Reuse transport; preserve `TOOL-FAULT`

Do not introduce `ISSUE` into `INTERRUPT_TYPES`.

Use existing `REQUEST` for actionable escalation, `BLOCKED` where appropriate, and retain `TOOL-FAULT` for fault reporting. Carry the issue reference and deterministic notice identity through the existing board path.

Preserve existing `TOOL-FAULT` callers, payloads, delivery, and acknowledgment behavior. Add idempotent issue ingestion behind that seam. A failed issue write must not silently discard or suppress the original fault. Reconciliation must use existing execution paths, not another watcher.

### 6. BLOCKING — Staleness and escalation need independent semantics

Waiting and escalation are orthogonal, not sequential states. Derive separately:

- Open/closed.
- Effective owner.
- Waiting deadline.
- Current escalation visibility.
- Last substantive progress.
- Orphan status.

Occurrence spam, automated notices, and escalation events must not reset substantive progress. Expired waiting becomes stale immediately. Derive routing from `reports_to`, not hardcoded role chains. Define terminal escalation behavior, missing-parent handling, and regression epochs for notice idempotency.

[INFERENCE] `SIGNAL_NAMES` alone does not establish that health evaluation is an authorized mutation surface. Keep detection pure; use an existing authorized execution path for automatic escalation.

## Tightened execution DAG

| Task | Deliverable | Depends on |
|---|---|---|
| **IS-1** | Broker capability proof, authenticated actor/permission matrix, canonical schema and event contract | — |
| **IS-2** | Pure projection, role tree, ownership replay, stale math, incident identity and duplicate reconciliation | IS-1 |
| **IS-3** | GitHub adapter; `track/update/resolve/reopen`; concurrent-write and regression handling | IS-2 |
| **IS-4** | `show --json`, subtree visibility, paginated fixed-label reads, disposable cache and rebuild proof | IS-2 |
| **IS-5** | Authorized escalation, existing-board notices, health signal, existing-sweep integration | IS-3, IS-4 |
| **IS-6** | Backward-compatible `TOOL-FAULT` ingestion, five-host concurrency proof, consumer contract and documentation | IS-5 |

Leave `task pulse`, agenda rendering, and momentum presentation to their respective consumer projects.

## Review budget

- **RS1 — `plan_judgment`: this round.**
- **RS1-V — one verification pass:** revised contract, broker evidence, authorization matrix, concurrency semantics, and acceptance criteria.

No RS2/RS3 sense-check rounds. Make implementation evidence mandatory task acceptance gates instead. A separate taste review is unnecessary for this scope.

**Clear HOLD when findings 2–6 are addressed in `tasks.md` and `inputs.md`, with broker capability verification explicitly gating implementation.**
```

### Findings and dispositions

| # | Blocking | Where | Smallest fix | Disposition |
| --- | --- | --- | --- | --- |
| A1 | no | boundary and consumers ([`dev/projects/`](../../), [`#176`](https://github.com/banodoco/otto/issues/176)) | Keep the pack standalone; make `#630`, `#634` and the read model consumers, never prerequisites; coordinate the notice contract with the active boards lane instead of redesigning transport | **Adopted in full.** [plan.md](../plan.md#outcome-and-scope) non-goals bar a prerequisite on any consumer; `IS-5` carries escalation through the existing `REQUEST`/`BLOCKED` path and adds no transport. |
| A2 | **yes** | representation ([`otto/boards.py`](../../../../otto/boards.py) `validate_body_form`, `@body-fields`) | Fixed pre-provisioned `otto:issue` label; validated structured body fields for kind/reporter/signature/scope/owner; append-only authenticated events for transfers, waiting and escalation; native close/reopen plus an evidence event; optional fixed labels omitted in v1; **verify broker support before implementation** | **Adopted in full, and it gates the pack.** [plan.md](../plan.md#representation-contract-astra-finding-2) is the representation contract; dynamic labels are explicitly refused; `IS-1` is the **broker capability proof** and gates `IS-2`…`IS-6`. |
| A3 | **yes** | identity and concurrency ([`otto/boards.py`](../../../../otto/boards.py) `fault_key`) | Separate incident identity from occurrence identity; preserve `fault_key` semantics; append occurrence events and derive counts; deduplicate within one declared canonical repository by fixed-label listing plus parsed signatures; define deterministic reconciliation and canonical redirects; promise no atomic uniqueness | **Adopted in full.** `IS-1` freezes both identities; `IS-2` owns deterministic reconciliation; `IS-6` proves five hosts ⇒ one issue, five events, zero lost updates; the cache is stated to accelerate and never to decide truth. |
| A4 | **yes** | authority ([`otto/runtime/context.py`](../../../../otto/runtime/context.py), [`otto/hosts/base.py`](../../../../otto/hosts/base.py), [`otto/permissions.py`](../../../../otto/permissions.py)) | `--as R` is an assertion validated against authenticated custody/binding and standing permissions on every mutation; read-only `show --as R` stays valid; explicit authorization for handoff, escalation, resolution, reopen and orphan reassignment; a merged PR is evidence, not authority; ordered ownership events with an expected-prior-owner precondition | **Adopted in full.** `IS-1` freezes the authorization matrix; `IS-2` owns the replay and the single-survivor rule; `IS-3`'s proof includes a refused write and an evidence-only merged PR. |
| A5 | **yes** | transport and faults ([`otto/boards.py`](../../../../otto/boards.py) `INTERRUPT_TYPES`, `FAULT_MESSAGE_TYPE`) | Do not add `ISSUE`; use existing `REQUEST` and `BLOCKED`; retain `TOOL-FAULT` unchanged and add idempotent ingestion behind the seam; reconcile through existing execution paths, not another watcher | **Adopted in full.** [plan.md](../plan.md#outcome-and-scope) non-goals forbid a new interrupt type and a second scanner; `IS-5`'s proof is an unchanged `INTERRUPT_TYPES`; `IS-6` proves a delivered fault despite a failed issue write. |
| A6 | **yes** | state model ([`otto/health.py`](../../../../otto/health.py) `SIGNAL_NAMES`, binding `reports_to`) | Derive the six fields independently; substantive progress is not reset by occurrences, notices or escalations; expired waiting is stale immediately; routing from `reports_to` with zero hardcoded chains; define terminal escalation, missing-parent handling and regression epochs; keep detection pure and execute only through an authorized path | **Adopted in full.** [plan.md](../plan.md#state-model-astra-finding-6) is the state table; `IS-2` owns the derivation and the stale math; `IS-5` owns pure detection with an authorized sweep and the regression-epoch idempotency key. |

## Convergence

Two independent reads converge on the same boundary and the same refusals, and the corrected design is the one recorded in [plan.md](../plan.md). Opus 5.5 supplied the shape — a standalone pack, GitHub as the only state, six verbs, one owner always, `fault_key` dedup, waiting with a deadline, orphan handling, and the rate-limit discipline. Astra supplied the guards that make it safe — a fixed label with validated body fields and append-only events instead of a dynamic label namespace and a mutable body counter, incident identity separated from occurrence identity, `--as` demoted to a validated assertion with an explicit authorization matrix and a single-survivor replay, escalation carried by the existing `REQUEST`/`BLOCKED` notices and `TOOL-FAULT` preserved untouched, and six orthogonal derived state fields with pure detection. Its tightened DAG is the pack's DAG, and its tightened budget is the pack's budget: `RS1` this round, one `RS1-V` verification pass, and implementation evidence as a mandatory per-card acceptance gate.
