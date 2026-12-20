# Workspace runtime and coordination

**Project:** Workspace runtime and coordination

**Goal:**
- One declared home for the facts a workspace and its fleet both need — the repositories it spans and the runtime that prepares them — so a controller, relay or driver reads them from `otto.toml` instead of hardcoding `PR_REPOS`, `REPOSITORIES` or a bare `python3`.
- Coordination state that survives a host move: live renewable claims, 60-minute Lead **custody leases** (`holder`, `expires_at`) and spent delivery receipts are durable and written with conditional updates (compare-and-swap), so silence alone never reclaims an active GPU or CI job and an expired lease reverts custody instead of stalling a run, while `tasks.md` stays the authoritative record of planned work.
- The distribution of responsibility stated once and kept true: **Git owns intent and durable decisions · Otto owns execution invariants · Relay owns fleet discovery and placement.**

**Status:** queued

**Owner:** Unassigned

**Estimate:** TBD — size WR-1 first and re-estimate from its measured floor.

**Waiting on:** Lane launch and assignment. Start after the [lane brief](../../releases/organisations/briefs/multi-repo-delivery.md) records a holder. A card may rely on a command or check only after verifying it in the installed pin.

## Outcome and scope

Deliver one small, workspace-neutral seam that stops the same facts from being re-declared in every consumer and stops a live job from being silently reclaimed. A workspace declares its repositories and its runtime setup once; controllers, relays and drivers consume that declaration and verify it before they start. Live claims, Lead custody leases and spent delivery receipts live on a durable coordination ref independent of protected `main`, so a host that moves does not lose custody of a running job, an expired lease hands custody to the fallback Lead, and a quiet job is never mistaken for a dead one.

**Included:**

1. **A schema-validated workspace repository declaration and runtime preflight (WR-1).** Add a clean `repos` / `[[repos]]` declaration to `otto/config.py` (`otto.toml`), pair it with the existing `[runtime].setup_cmd` (`otto/config.py:400-411`) and a preflight verification, and refuse an undeclared repository or an unverified runtime before any controller writes.
2. **A durable Git coordination ref for live claims, Lead custody leases and spent receipts (WR-2).** Keep `tasks.md` authoritative for planned work; store live renewable `LeaseStore` claims (holder generation, TTL, heartbeat renewal), 60-minute Lead **custody leases** (`holder`, `expires_at`, renewed by heartbeat, taken and released by CAS conditional push) and durable spent delivery IDs on a dedicated writable coordination ref updated by conditional push (compare-and-swap), independent of PR-protected `main`. When an interactive Lead's 60-minute lease expires, the sweep auto-reverts custody and renders a handoff through [`otto/hosts/issue_handoff.py`](../../../otto/hosts/issue_handoff.py) for the 24/7 fallback Lead, so custody moves on evidence, never on silence. The boundary is explicit: leases, heartbeats and the derived per-tick `READY` counters stay on the ref; GitHub Issue comments carry only human-readable signal — `BLOCKED`, `DECISION`, `ACK`/`NACK`, deduplicated `TOOL-FAULT` and the rare Chairman `STATUS`.
3. **Canonical review-record accounting across all active projects (WR-3).** Replace the six hardcoded `PROJECTS` in `scripts/check_review_limits.py` with manifest-driven discovery across active projects, and require every `HOLD` / request-changes review to record a canonical review entry through the review entrypoint, so an off-book review loop cannot bypass finite round caps.
4. **Native schedule consumption, event-driven wakes and board escalation (WR-4).** Wire fleet controllers to consume `#572`/`#578` (`otto schedules`, built on [`otto/runtime/brief.py`](../../../otto/runtime/brief.py) and [`otto/hosts/schedule.py::plan_schedule`](../../../otto/hosts/schedule.py)), rejecting overlapping same-host schedules and retired lanes statically while runtime leases enforce mutual exclusion. Add the tiny [`otto/boards.py`](../../../otto/boards.py) vocabulary this needs — workspace types `TOOL-FAULT`, `ACK`, `NACK` and two header fields, `fault_key: sha256(host + error_signature)` and `expect: <checkable outcome>` on `DECISION` — and the four lightweight checks the 10-minute sweep runs: (i) deduplicate `TOOL-FAULT` by `fault_key`, routing typed machinery faults straight to the Chairman while data/holder `BLOCKED` stalls go to the Lead board; (ii) time out expired 60-minute Lead custody leases and hand back to the fallback Lead; (iii) verify 1-tick `ACK`/`NACK` receipts (`reply_to: <decision_message_id>`) on the next sweep and auto-escalate on a `NACK` or silence, so the Lead's attention stays O(1); and (iv) trigger event-driven Lead wakes on new `BLOCKED` posts and post one outcome-based Chairman `STATUS` **only** when `READY=0` for 2+ consecutive ticks with no open ruling or receipt, replacing the noisy per-tick `RED` beacons.

**Branch policy:** `project-branch`. Every card lands on `project/workspace-runtime-and-coordination` and is integrated from there; no card writes `main` directly.

The work is four cards and two review stops in one dependency graph. Recording this plan authorizes none of them.

**Non-goals (do not absorb):**

- **No new distributed ledger.** No S3 (or other object-store) coordination ledger. The durable ref is Git, written conditionally, and `tasks.md` stays authoritative for planned work.
- **No cursor database before API scale warrants it.** Board cursors, watermarks and receipts stay in the existing files and stores; a database is a later decision with its own evidence.
- **No second coordination bus and no board-as-ledger.** Leases, heartbeats and the derived per-tick `READY` counters stay on the Git coordination ref; GitHub Issue comments carry human-readable signal only — `BLOCKED`, `DECISION`, `ACK`/`NACK`, deduplicated `TOOL-FAULT` and the rare Chairman `STATUS` — and are never the source of truth for custody, delivery or counts.
- **No separate launcher ecosystem.** Nothing here duplicates `[runtime].setup_cmd`; a second launcher is exactly the duplication this project removes.
- **No hardcoded Astrid, workspace or AWS-account names in Otto core.** Repository identities, account ids and environment names come from the workspace's own declaration; Otto core stays workspace-neutral, and no account id or secret is committed.
- The worker `AgentAdapter` and replay/record behaviour stay in the [Fleet Operations lane](../../releases/managed-workers/briefs/fleet-operations.md); this project consumes host identity, it does not extend it.
- Auto-merge policy stays in the [transitions-and-dispatch lane](../../releases/dispatch-mechanism/briefs/transitions-and-dispatch.md).
- Weighted and sharded CI selection stays in [change-aware validation](../change-aware-validation/plan.md); this project consumes its selector.

## Existing work and decision

Reuse Otto's existing machinery rather than a parallel one: the one configuration loader in [`otto/config.py`](../../../otto/config.py) (which already declares `[runtime]` and every record kind), the generation-fenced TTL lease already in [`otto/wake.py`](../../../otto/wake.py) (`Lease` / `LeaseStore`, C6-1), the safe-send and operation-identity helper in [`otto/send.py`](../../../otto/send.py), the schedules projection already landed in [`otto/runtime/schedules.py`](../../../otto/runtime/schedules.py) and [`otto/runtime/brief.py`](../../../otto/runtime/brief.py), the one schedule planner in [`otto/hosts/schedule.py::plan_schedule`](../../../otto/hosts/schedule.py), the review-budget guard in [`scripts/check_review_limits.py`](../../../scripts/check_review_limits.py), the transport-independent issue vocabulary and board-message contract in [`otto/boards.py`](../../../otto/boards.py), and the handoff renderer in [`otto/hosts/issue_handoff.py`](../../../otto/hosts/issue_handoff.py). WR-1's repository declaration is a new field on the existing config, not a new record kind; WR-2's coordination ref is a new ref, not a new store; WR-4 adds three message types and two header fields to the existing board contract, not a second bus.

The decision this round is the **sweet-spot architecture** validated with an Astra review: three owners, no overlap. **Git owns intent and durable decisions** (plans, records, reviews — readable, protected, reviewable). **Otto owns execution invariants** (schema, preflight, lease fencing, schedule exclusion — generic, workspace-neutral, in the package). **Relay owns fleet discovery and placement** (which host, which repo, which slot — the placement and discovery layer). Duplicating any one of these three in a second place is the defect the project exists to remove. The divided-where-it-counts rule is made explicit: durable execution state — leases, heartbeats and the derived per-tick `READY` counters — stays on the Git coordination ref, while GitHub Issue comments carry only the human-readable escalation signal (`BLOCKED`, `DECISION`, `ACK`/`NACK`, deduplicated `TOOL-FAULT`, rare Chairman `STATUS`). The rejected alternatives — a distributed S3 ledger, a cursor database, a second launcher beside `[runtime].setup_cmd`, a second coordination bus with the board as its ledger, and Astrid/AWS-account names baked into Otto core — are recorded as non-goals above. Full detail is in [inputs.md](inputs.md#planning-evidence).

## Sequence and readiness

WR-1 → RS1 → WR-2 → R, with WR-3 in parallel from the start. WR-1 is the declaration every other card reads, so it goes first and RS1 reviews its contract before anything consumes it. WR-3 is the review-budget guard and its manifest-driven discovery in `scripts/check_review_limits.py` — disjoint from the repository/runtime declaration — so it is independent of RS1 and runs at once, beside WR-1 and WR-2. WR-2 is the ordering- and concurrency-sensitive card and can run beside WR-3 but not before the declaration it names, and WR-4's custody-timeout check consumes the WR-2 ref, so WR-4 runs beside WR-2 after RS1 and integrates after that ref exists. R is the final review before integration and depends on WR-2, WR-3 and WR-4. The critical path is WR-1 → RS1 → WR-2 → R; WR-3 and WR-4 do not hold R. Integration requires the lane's launch and a recorded holder per card. See the [cards and checks](tasks.md).

## Interfaces and handoff

**Consumes:** the pinned Otto package (exact tag recorded in `dev/otto.toml`); the one configuration loader in `otto/config.py` including `[runtime].setup_cmd`; the `Lease`/`LeaseStore` contract in `otto/wake.py`; the schedules projection (`#572`/`#578`, `otto/runtime/schedules.py`, `otto/hosts/schedule.py::plan_schedule`); the board-message contract and its write/read transport in `otto/boards.py`; the issue-handoff renderer `otto/hosts/issue_handoff.py`; the review-budget guard `scripts/check_review_limits.py`; the check registry and its `exit` contract.

**Produces:** a schema-validated `repos` / `[[repos]]` declaration in `otto/config.py` with a runtime preflight; `otto/coordination.py` (or the narrowest existing seam) backing the durable Git coordination ref for claims, 60-minute Lead custody leases and spent receipts; the `TOOL-FAULT`/`ACK`/`NACK` types and the `fault_key`/`expect` header fields in `otto/boards.py` with the four-check 10-minute sweep (fault dedup, custody timeout, receipt verification, event-driven wake and outcome-based Chairman `STATUS`); manifest-driven discovery in `scripts/check_review_limits.py` plus the canonical review-entry requirement; native schedule consumption and host-overlap exclusion in the fleet controller path.

The next consumer is any workspace whose fleet spans more than one repository, and any relay, controller or driver that currently hardcodes the facts this project declares. A single-repository workspace that declares nothing keeps today's behaviour.

## Completion

- **Observable result:** a fleet controller starts from the workspace's declared repositories and runtime alone — no `PR_REPOS`, `REPOSITORIES` or bare `python3` in the consumer path — and refuses a repository or runtime it cannot verify; a live claim survives a host move without being reclaimed, an expired Lead custody lease reverts to the fallback Lead with a rendered handoff, and a spent delivery is recorded once on the coordination ref independent of protected `main`.
- **Evidence:** WR-1's declared-repository preflight test; WR-2's coordination-ref run showing generation fencing, TTL renewal, conditional-push conflict refusal, a re-read spent receipt and a 60-minute custody lease that expires and reverts to the fallback Lead through `otto/hosts/issue_handoff.py`; WR-3's manifest-driven discovery over every active project plus a refused off-book review; WR-4's overlapping-schedule and retired-lane refusals from the real brief plus the sweep's `fault_key` dedup, `ACK`/`NACK` receipt timeout and single `READY=0`-for-2-ticks Chairman `STATUS`; and the R review record.
- **Negative cases:** an undeclared repository, an unverified runtime, a stale generation, a lost-push conflict, an off-book review, an overlapping same-host schedule, an expired Lead custody lease (reverted, never stalled), a duplicate `TOOL-FAULT` (deduplicated by `fault_key`) and a silent or `NACK` receipt (auto-escalated) are each refused, reverted or escalated and named.
- **Limits:** the coordination ref is Git, not a distributed store; the proofs use fixtures and the workshop's own active projects, not a production multi-tenant fleet. A distributed ledger and a cursor database are separate future decisions with their own evidence.
- **Integration boundary:** this proves the seam in Otto dev and its consumers; it does not publish a package, move a pin or authorize any consumer change.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| bridges-gap | gap:workspaces-carry-generic-code | primary |
| bridges-gap | gap:operational-state-reflects-reality | supporting |
