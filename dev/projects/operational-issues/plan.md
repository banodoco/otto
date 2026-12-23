# Operational issues

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-project-operational-issues; sources: release, lane and project records. Do not edit. -->
[Strategy](../../strategy.md) · No lane declared
<!-- block:delivery-links:end -->

**Project:** Operational issues

**Goal:**
- **One durable work object, apart from transport.** A **GitHub Issue** is the only state for an operational issue. `comms` carries a notice that moves `UNREAD → ACKNOWLEDGED → RESOLVED`; an issue is raised once and lives until its symptom is really fixed, so "the recipient read the notice" can never be mistaken for "the fault is fixed". The pack adds **no transport, no second scanner and no new store**, and folds into no other project.
- **Canonical representation: fixed membership label, validated body fields, append-only events.** Membership is a single pre-provisioned `otto:issue` label. Kind (`symptom | system-bug`), reporter, incident signature, scope and initial owner are **validated structured body fields** parsed by `validate_body_form`. Ownership transfers, waiting (`waiting-on` + `waiting-until`), escalation, evidence and **occurrences** are **append-only, structured, authenticated issue events** (comments). No shared counter in the issue body is ever concurrently rewritten, and no label is created at runtime.
- **Incident identity is separate from occurrence identity.** An **incident** is one normalized error signature plus its scope, deduplicated **by parsed signature within one declared canonical repository**. An **occurrence** is one `(host, stable source-event id)` event, appended, never a body counter. The existing `fault_key(host, error_signature)` ([`otto/boards.py`](../../../otto/boards.py)) keeps its shipped semantics; cross-host equivalence is derived, never assumed.
- **`--as R` is an assertion, never a credential.** On every read it stays a read filter; on every mutation it is validated against authenticated custody and standing permissions, so it can never confer authority. Ownership transfers, escalation, resolution, reopen and orphan reassignment each have an explicit authorization rule, a deterministically ordered ownership event with an `expected-prior-owner` precondition, and exactly **one effective owner** survives replay.
- **Orthogonal state, pure health detection.** `open/closed`, `effective_owner`, `waiting_deadline`, `escalation_visibility`, `last_substantive_progress` and `orphan_status` are derived **independently**. Occurrence spam, automated notices and escalation events never reset `last_substantive_progress`; an expired waiting deadline is stale immediately; escalation routing comes from `Binding.reports_to` with **zero hardcoded role chains**. Detection stays pure (a `stale-issue` signal in `SIGNAL_NAMES`); automatic escalation executes only through an existing authorized execution path.

**Status:** queued

**Owner:** Unassigned

**Estimate:** TBD — size `IS-1` first and re-estimate from its measured floor. Six cards (`IS-1`…`IS-6`) and one verification pass (`RS1-V`).

**Waiting on:** The owner's rulings in [inputs.md](inputs.md#owner-decisions) and a lane opening. `IS-1` — the broker capability proof and the authorization matrix — **explicitly gates `IS-2`…`IS-6`**: no card starts before a real broker is proved to support issue creation, listing, commenting, closing/reopening and application of the pre-existing `otto:issue` membership label, and before the canonical schema and event contract are frozen. Recording this plan authorizes no card and launches no session. It sits above `IS-1`'s broker probe only, and consumes `#630` (`actor-agenda`), `#634` (`momentum-and-stall-visibility`) and `p1-read-model` as **downstream consumers** — it is not a prerequisite of any of them, and none is a prerequisite of it.

## Outcome and scope

Give the organisation one canonical place where an observed symptom or machinery fault becomes a tracked, owned, escalatable work object — readable by every host, deduplicated across hosts, append-only where humans close it, and honest about staleness — without inventing a transport, a scanner, a store or a second source of truth.

**Included:**

1. **The canonical schema and event contract, plus the broker capability proof (`IS-1`).** `otto/issues.py` declares, once: the validated body fields (`kind`, `reporter`, `signature`, `scope`, `owner`, `waiting-on`, `waiting-until`, `fault-key`, `owner-parent`) rendered and parsed through `validate_body_form` ([`otto/boards.py`](../../../otto/boards.py)); the single fixed membership label `otto:issue`; the **event** types (`occurrence`, `ownership-transfer`, `waiting`, `escalation`, `evidence`, `resolution`); the incident identity (`signature = sha256(kind + normalized summary)` + scope) and the occurrence identity (`(host, source-event-id)`); the `derive_state()` rules in which **closed always wins** and a human UI close renders `resolved (human, no evidence)`; and `fault_key(host, error_signature)` retained verbatim. `IS-1` is also the **capability proof**: a single throwaway probe issues, lists, comments on, closes, reopens and label-applies against the declared canonical repository using authenticated custody, and records the result — because **PR/comment permission must never be assumed to imply issue-management permission**. The fixed-label listing path is proved against the core list API (5000/h), never the search API (30/min).

2. **A pure projection with no I/O (`IS-2`).** `otto/issues_projection.py` re-derives, from parsed issue state alone, the role/subtree view (transitive closure of `Binding.reports_to` over the **current** config, zero hardcoded chains), the ownership replay (deterministically ordered, authorized events with `expected-prior-owner`; exactly one effective owner survives, conflicting transitions are rejected), the stale math (`stale_after` high 4h / med 24h / low 72h; an expired `waiting-until` is stale immediately; occurrences, notices and escalations never reset `last_substantive_progress`), and the incident identity and duplicate reconciliation (deterministic canonical redirect for concurrent creates across five hosts — never a promise of atomic uniqueness without a verified serialization mechanism).

3. **The GitHub adapter and the four write verbs (`IS-3`).** `otto issues track | update | resolve | reopen` against a declared canonical repository: `track` lists by the fixed label and reconciles by parsed signature, appending an **occurrence event** for a repeat (never a new issue, never a rewritten counter); `update` appends a note, evidence, waiting, or an ownership-transfer event; `resolve` closes natively with mandatory evidence and `reopen` reopens on regression with an incremented regression epoch. Concurrent writes and the 30-day regression rule are handled deterministically, and an ambiguous delivery reconciles under the same operation marker ([`otto/effects.py`](../../../otto/effects.py)).

4. **The read surface (`IS-4`).** `otto issues show --as R [--json]` renders R's own subtree (own + below + stale), reads paginated fixed-label pages with ETag conditional requests and serves from a **disposable** cache keyed on `updated_at`. The `#735` proof deletes the cache, rebuilds it and loses nothing — a cache accelerates, it never decides truth, and `--offline` serves with a staleness banner.

5. **Escalation over the existing board (`IS-5`).** `otto issues escalate` records an escalation event and posts a wake pointer as the **existing** `REQUEST` or `BLOCKED` board notice carrying the issue reference and the deterministic idempotency key `issue:<repo>#N:L<level>` — **no `ISSUE` type is added to `INTERRUPT_TYPES`**. Escalation moves visibility only; ownership moves only through the authorized transfer event. Visibility is topological along `reports_to`, and terminal escalation and missing-parent handling are explicit. The `stale-issue` signal joins `SIGNAL_NAMES` ([`otto/health.py`](../../../otto/health.py)) as **pure detection**, and any automatic escalation runs through the existing authorized sweep.

6. **Fault ingestion and the consumer contract (`IS-6`).** Posting a `TOOL-FAULT` calls `track(kind=system-bug, fault_key=…)` **behind the existing seam**: the shipped callers, payloads, delivery and acknowledgment are unchanged, ingestion is idempotent, and a failed issue write **never drops the original fault**. A five-host concurrency proof shows one issue with five occurrence events and zero lost updates, and the stable consumer contract for `#630`, `#634` and `p1-read-model` is published read-only.

### Representation contract (Astra Finding 2)

| Datum | Canonical representation |
| --- | --- |
| Membership | Pre-provisioned fixed label `otto:issue` only |
| Kind, reporter, signature, scope, initial owner | Validated structured **body fields** (`validate_body_form` / `@body-fields`) |
| Ownership transfer, waiting, escalation, evidence, occurrences | **Append-only structured issue events** (comments) |
| Resolution | Native GitHub close/reopen plus an evidence event (closed always wins) |
| Optional projection labels (`otto:system-bug`, `otto:waiting`, `otto:escalated`) | Omitted in v1 — projections only, added only for a demonstrated consumer |

Dynamic labels (`otto:sig:<hash12>`, `otto:owner:<role>`, `otto:by:<role>`) are **refused**: an unbounded repository-wide label namespace is not a verified broker capability, and owner/reporter labels create configuration churn for no reader. Arbitrary label creation is never attempted.

### State model (Astra Finding 6)

| Derived field | Source | Rule |
| --- | --- | --- |
| `open` / `closed` | Native issue state + resolution events | **Closed always wins**, including a human UI close with no evidence |
| `effective_owner` | Ownership-transfer event replay | Deterministically ordered; exactly one survives; conflicts rejected |
| `waiting_deadline` | Latest waiting event | Past `waiting-until` ⇒ stale immediately, regardless of any activity |
| `escalation_visibility` | Escalation events | Orthogonal to waiting and to ownership; topological along `reports_to` |
| `last_substantive_progress` | Substantive events only | Occurrences, notices and escalations **never** reset it |
| `orphan_status` | Owner vs current `reports_to` tree | Missing parent ⇒ ORPHANED, surfaced to `owner-parent` and to the reassign path |

**Non-goals (do not absorb):**

- **No new transport, no second scanner, no second store.** No `ISSUE` type in `INTERRUPT_TYPES`; escalation rides the existing `REQUEST`/`BLOCKED` notices and `board_wake`. Detection stays pure; execution uses an existing authorized path.
- **No dynamic labels and no runtime label creation.** One fixed membership label; everything else is body fields or events.
- **No shared body counter.** Occurrences are events; counts and distinct hosts are derived.
- **No authority from a read and no authority from a merge.** `show --as R` is a read filter; a merged PR is evidence, never authority.
- **No prerequisite on consumer projects.** `#630`, `#634` and `p1-read-model` consume a stable projection; none gates this pack and this pack gates none of them.
- **No promise of atomic uniqueness.** Concurrent creates are reconciled deterministically and redirected; atomicity is claimed only where a real serialization lock exists.
- **No momentum, agenda or pulse surface.** `task pulse` rendering, agenda rows and momentum presentation stay with their own packs.

## Existing work and decision

Reuse is the whole design; every piece below is released or already declared, and the only unconfirmed thing is the broker's issue-management capability, which `IS-1` settles first.

- **Issues already have a transport-shaped home, and it must not be confused with one.** [`otto/boards.py`](../../../otto/boards.py) declares `DEFAULT_ISSUE_TYPES`, `DEFAULT_BOARD_TYPES`, `INTERRUPT_TYPES = ("DECISION", "REQUEST", "RULING", "ANSWER", "BLOCKED", "TOOL-FAULT", "NACK")`, `fault_key(host, error_signature)`, the `@body-fields` marker and `validate_body_form`. This pack **reuses** all of it: escalation rides `REQUEST`/`BLOCKED`, faults keep `TOOL-FAULT` and its key, and the canonical issue body is validated by the same `validate_body_form` the board already uses.
- **The one guarded write path already exists.** `post_message` prepares a checked logical board comment with a stable message id and refuses a run/actor/session mismatch ([`otto/boards.py`](../../../otto/boards.py)); the effect carries the operation marker as its identity and reconciles an ambiguous delivery under that marker ([`otto/effects.py`](../../../otto/effects.py)). Every event append goes through it.
- **Escalation routing already exists, and hardcoding is refused.** A binding already carries `reports_to` — "the parent this assignment reports to — the relay's escalation chain" — carried straight onto the generated route ([`otto/config.py`](../../../otto/config.py), [`otto/runtime/schedules.py`](../../../otto/runtime/schedules.py)), with the checked accessor `permissions.escalation_for` ([`otto/permissions.py`](../../../otto/permissions.py)) alongside the comms `validate_escalation`/`escalation_skeleton` shape ([`otto/comms.py`](../../../otto/comms.py)). Routing is derived from this, never from a role literal.
- **Actor identity is not GitHub identity.** Roles are not GitHub users, so assignees are unused; the authenticated actor is resolved through `ExecutionContext` and `Binding`/`BindingStore` ([`otto/runtime/context.py`](../../../otto/runtime/context.py), [`otto/hosts/base.py`](../../../otto/hosts/base.py)) and checked against standing permissions ([`otto/permissions.py`](../../../otto/permissions.py)).
- **Health detection already has one vocabulary.** `SIGNAL_NAMES` ([`otto/health.py`](../../../otto/health.py)) is the single home for signal names; `stale-issue` joins it as a pure detection name, and `TOOL-FAULT` already routes as `tool-fault` in the queue ([`otto/dispatch_queues.py`](../../../otto/dispatch_queues.py)).
- **The consumers already exist and own their own surfaces.** `#630` (`actor-agenda`) turns an open issue with an owner into an obligation; `#634` (`momentum-and-stall-visibility`) reads a stale issue as a signal and a `Finding`; `p1-read-model` reads the same projection. They consume; they do not gate, and their surface changes stay theirs.

**What is missing is the joining seam, and the missing half is deliberate.** Nothing in Otto today gives an observed symptom a durable identity, an authenticated owner and an append-only history that survives concurrency. This pack adds exactly that, and refuses the three temptations its own sense-check named: a dynamic label namespace, a shared body counter, and a fifth interrupt type.

**Decision and challenge.** Two independent frontier reads produced the design through the pack's own first review stop `RS1`. **Claude Opus 5.5** supplied the blueprint (a standalone pack under `operational-control`; GitHub as the only state; six verbs; the one-owner rule; `fault_key` dedup; `waiting`; orphan handling; rate-limit discipline). **Codex GPT-6.3 Astra** returned **`HOLD`** and its findings 2–6 are **all blocking and all adopted**: the canonical representation was replaced (fixed label + body fields + append-only events), incident identity was separated from occurrence identity, `--as` was demoted to a validated assertion with an explicit authorization matrix and a single-owner replay precondition, `ISSUE` was refused in favour of reusing `REQUEST`/`BLOCKED`/`TOOL-FAULT`, and staleness, escalation, orphan status and substantive progress were made orthogonal derived fields with pure detection. The exact texts and dispositions are in [evidence/sense-check-opus-astra.md](evidence/sense-check-opus-astra.md). This pack is deliberately a **standalone project**, not a fold into `comms`, `actor-agenda`, `momentum` or the read model, and it publishes a stable projection all of them consume.

## Sequence and readiness

`IS-1 → IS-2 → {IS-3, IS-4} → IS-5 → IS-6 → RS1-V`.

- **`IS-1` (N)** freezes the canonical schema, the event contract, the two identities, the authorization matrix and the derivation rules — **and proves the broker capability on a real broker**. It is the pack's only gate: nothing downstream starts until the probe is recorded, because every later card depends on a write path that may simply not exist.
- **`IS-2` (N)** is a pure projection with no I/O, so it is the natural place to get identity, replay and stale math right before any adapter exists.
- **`IS-3` (X)** and **`IS-4` (X)** are the two independent halves of that projection: writers and readers. They write **disjoint files** (`otto/issues.py` write verbs vs `otto/issues_show.py`) against `IS-2`'s frozen interface, so they run in parallel without a merge conflict.
- **`IS-5` (X)** joins both: escalation needs the writers and the readers, and it is the card that must prove zero new interrupt types and zero second scanner.
- **`IS-6` (X)** closes the loop with the fault seam and the concurrency proof, and publishes the consumer contract.
- **`RS1-V` (S)** is a **single** verification pass over the revised contract, the broker evidence, the authorization matrix and the concurrency semantics. Per the tightened budget there is **no `RS2`/`RS3`**: implementation evidence is a mandatory task acceptance gate instead, and no separate taste review is taken.

Dependencies and constraints: the declared canonical repository and the fixed `otto:issue` label must exist before `IS-3` writes; `OTTO_GITHUB_TOKEN`-backed reads must stay inside the shared budget with per-repo ETag caching; there is no serialization lock available to core, so uniqueness is reconciled, never promised; and the five-host proof runs against a fixture broker so it costs no live API quota.

## Interfaces and handoff

**Consumes:** the board vocabulary and the checked write path ([`otto/boards.py`](../../../otto/boards.py) `fault_key`, `INTERRUPT_TYPES`, `validate_body_form`, `post_message`; [`otto/effects.py`](../../../otto/effects.py)); the escalation chain (`reports_to` on a binding, [`otto/config.py`](../../../otto/config.py), [`otto/runtime/schedules.py`](../../../otto/runtime/schedules.py); `permissions.escalation_for`, [`otto/permissions.py`](../../../otto/permissions.py)); actor identity and custody ([`otto/runtime/context.py`](../../../otto/runtime/context.py), [`otto/hosts/base.py`](../../../otto/hosts/base.py)); health signal vocabulary ([`otto/health.py`](../../../otto/health.py)); and the fixed-label list API and ETag conditional requests.

**Produces:** the canonical issue schema and event contract with the broker capability proof (`IS-1`); the pure projection — role tree, ownership replay, stale math, incident identity and duplicate reconciliation (`IS-2`); the GitHub adapter and `otto issues track|update|resolve|reopen` (`IS-3`); `otto issues show --as R [--json]` with the disposable-cache rebuild proof (`IS-4`); `otto issues escalate` over the existing `REQUEST`/`BLOCKED` notices with the pure `stale-issue` signal and authorized sweep integration (`IS-5`); and backward-compatible `TOOL-FAULT` ingestion with the five-host concurrency proof and the published consumer contract for `#630`, `#634` and `p1-read-model` (`IS-6`).

A workspace that never tracks an issue keeps today's behaviour exactly: no label is created, no issue is opened, `INTERRUPT_TYPES` is unchanged, and every existing `TOOL-FAULT` caller and payload is delivered as it is now.

## Completion

- **The canonical representation holds (`IS-1`, `IS-3`).** An issue carries the fixed `otto:issue` label and validated body fields; **no dynamic label is ever created**; a repeat occurrence appends an event and a distinct-host count is *derived*; and no shared body counter is concurrently rewritten. The broker probe records real success (or a recorded refusal that HOLDs the pack) for create, list, comment, close, reopen and label-apply — proving issue-management permission independently of PR/comment permission.
- **Identity and concurrency are sound (`IS-2`, `IS-6`).** Five hosts reporting one fault produce **one** issue with five occurrence events, five distinct hosts and **zero lost updates**; two concurrent creates of the same incident reconcile deterministically to one canonical issue with the other redirected; and `fault_key(host, error_signature)` still returns its shipped value for a fixed input.
- **Authority is real, not asserted (`IS-1`, `IS-3`).** `--as R` on a write whose custody or standing permission does not admit R is **refused**, and `show --as R` still works read-only; handoff, escalation, resolution, reopen and orphan reassignment each cite their authorization rule; a merged-PR link is evidence and **never** authority; and replaying the ownership events with a broken `expected-prior-owner` precondition is rejected rather than silently resolved to two owners.
- **State is orthogonal and honest (`IS-2`, `IS-5`).** An occurrence flood, an automated notice and an escalation event each leave `last_substantive_progress` **unchanged**; an expired `waiting-until` reads stale on the next read with no additional event; a role that no longer resolves yields `orphan_status` ORPHANED and surfaces to its parent; escalation routing on a fixture with a renamed `reports_to` chain follows the new chain with **zero** hardcoded role literals; and terminal escalation and missing-parent cases are defined rather than undefined.
- **Transport is reused, detection is pure (`IS-5`, `IS-6`).** `INTERRUPT_TYPES` is byte-identical to today, escalation posts as an existing `REQUEST` or `BLOCKED` notice with the deterministic idempotency key, the `stale-issue` name is a pure filter, automatic escalation runs only through an existing authorized execution path, and a **failed issue write leaves the original `TOOL-FAULT` delivered**.
- **Limits.** Proof runs on fixtures plus one real broker probe in one declared canonical repository; the five-host proof is a fixture harness, not a production fleet; cross-repo behaviour is a recorded redirect rule, not observable global uniqueness; and cache/ETag behaviour is proved against a bounded read count, not a long-lived rate study.
- **Integration boundary.** The pack proves the contract, the projection, the adapter, the read surface, escalation and fault ingestion in Otto dev and in fixtures. It publishes no package, moves no consumer pin, creates no lane, enables no card and changes no board, dispatch or review policy.
