# Stateless role jobs

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-project-stateless-role-jobs; sources: release, lane and project records. Do not edit. -->
[Strategy](../../strategy.md) · No lane declared
<!-- block:delivery-links:end -->

**Project:** stateless-role-jobs

**Goal:** Make a scheduled role a *job* rather than a host — a role's work is admitted, fenced and receipted by contract, so any healthy host in the right pool can run it, and no host, session or local store is ever the record of what happened.

**Status:** queued

**Owner:** TBD (manager, under the Controller lane orchestrator)

**Estimate:** TBD

**Waiting on:** `P4-4` (the AWS provider port) for any production placement; the owner's Controller-lane placement decision; `RS1`.

## Governing principle

> **Stateless execution, durable custody, deliberately non-fungible authority.**

* **Stateless execution.** Nothing about *how* a job runs is load-bearing: not the host, not the session, not the worktree, not a local file. A role job is admitted, fenced and receipted by contract, and any healthy host in the right pool can run it — or none can, and the job says so.
* **Durable custody.** What *must* survive is the obligation: the occurrence, the accepted effect and the receipt. Custody is held in Git (`GitHubBackedAuthority` is the sole durable authority), never in a process's memory or a host's filesystem. If the transcript vanished at every job boundary, only time and tokens would be lost.
* **Deliberately non-fungible authority.** Execution is interchangeable; *authority is not*. A Lead's approval authority, a worker's capability scope and an orchestrator's placement right are distinct and stay distinct. Pooling must never turn one role's credentials into another's, and the cheapest way to guarantee that is to make the authority boundary physical and small rather than dynamic and global.

The three clauses pull against each other on purpose. "Stateless execution" alone would let one shared identity run everything; "durable custody" alone would keep a warm host holding the lock. Only where all three hold is a role both movable and safe to move.

## Outcome and scope

A **role job** is the unit of scheduled work. Its contract is fixed and small:

| Field | Meaning | Notes |
| --- | --- | --- |
| `trigger` | What caused this occurrence: a schedule slot, a GitHub event, or a message id | The schedule slot is the fenced `(schedule_id, canonical_utc_slot)` pair (`otto/controller/fence.py:1-30`), not a wall-clock guess |
| `inputs` | Repository, commit SHA, issue/PR refs, brief path | Enough to hydrate a turn with no inherited session — see the **session test** below |
| `capability_scope` | A *reference* to a permission rule owned elsewhere plus the broker role it resolves to | Never an inline grant; `standing-permissions` owns the rules, this pack only names them |
| `expected_output` | A GitHub-checkable predicate (a merged SHA, an accepted dispatch, a review verdict, a no-work receipt) — or an explicit declaration that there is none | An output that cannot be checked is not a contract; `RJ-1` flags any enabled schedule that has neither |
| `deadline` | Absolute UTC instant after which the occurrence is overdue | Pairs with `expected_output` to give supervision one question to ask |
| `cache_class` | Optional placement hint (warm git/uv cache for a lockfile or image digest) | A miss costs only time; *never* correctness |

Derived, and deliberately **not** part of the same identity:

| Derived field | Meaning |
| --- | --- |
| `occurrence` | The immutable unit of work, identified by `job_id = hash(role, trigger)`. Immutable: a retry is never a second occurrence. |
| `attempt` | A single execution try of an occurrence. Ambiguous attempts are reconciled, not retried. |
| `accepted_effect` | The observation that satisfies `expected_output`. Only an accepted effect closes the occurrence. |
| `serial_key` | The exclusion identity — the role, or the role plus branch for writers. Distinct `job_id`s that must not overlap share a `serial_key`. |

`serial_key` carries real weight. Today a host lock is what stops a role's **clock** and its **board-wake canary** from overlapping. Pooling without a role-level serial identity would run both, and the double-run would look like ordinary progress. `serial_key` is therefore not an optimisation; it is the thing that makes pooling safe to attempt at all.

**Included:**

- The `RoleJob` contract above and the **4-state actionability predicate** that decides whether a job may wake at all.
- **Dedicated, replaceable per-Lead pools** — one small exclusive pool per Lead identity, provisioned through EC2 instance profiles. **No dynamic STS issuer.**
- **Pooled capability hosts** for `worker` and `proof` (and orchestrators), with isolated writable homes, credentials and clean worktrees **from the first pooled job**.
- **Fence-respecting reconciliation**: only proven non-launch retries, ambiguous launches reconcile and fence their prior effects, and exclusion is distributed Git CAS rather than a local filesystem lock.
- **Idempotent durable child admission** through the existing authorized dispatcher — no second starter.
- **Offline integration behind `P4-4`**, with live migration strictly after `RS4 ACCEPT` and an authorized `P4-6` handover.

**Not included:** the AWS transport itself (P4-4), the permission rules (`standing-permissions`), the pack/composition layer (`interoperable-packs`), the CLI executor process contract (`pluggable-cli-executors`), and peripheral deletion (P5).

## Existing work and decision

The pieces that make a stateless role safe already exist in the framework, which is why this is a *contract* project rather than a runtime project. Wake leases are keyed by **role**, not host (`otto/wake.py:83`), and a dedication record already **refuses** a host id, a process identity or a filesystem identity (`otto/dedication.py:72-73`, `DEDICATION_FIELDS`) so "a pet host cannot be smuggled back in through the store". Each `(schedule_id, canonical_utc_slot)` can be spent only once, fenced by Git CAS over `refs/otto/coordination/schedules/<schedule_id>` with `git push --force-with-lease` as the atomic step (`otto/controller/fence.py:1-30`). The actionability gate already exists as a pure, model-free decision (`otto/ready.py`), and its fail-closed rule — "a read that failed or is stale returns `unknown` — never `sleep`" — is exactly the rule this pack's predicate reuses. Transport is already abstracted behind `AW3_CALLS = ("run_task", "describe_tasks", "list_tasks", "stop_task")` (`otto/dedication.py:79-83`), which refuses any transport offering more.

**The decision this pack records is therefore:** keep those primitives and stop letting the *host* be the unit of custody. The two things the existing code does **not** yet provide are (a) an `expected_output` obligation that supervision can check, and (b) placement that is genuinely independent of a filesystem lock — `wake.py:262-265,314` and `dedication.py:243,301` take *local* locks, and a local lock on two hosts with no shared filesystem excludes nothing. `RJ-1` and `RJ-3` own those two gaps. Every other part of the design is reuse, and the exploration's own evidence map already recorded the rest as "already stateless."

## The RoleJob contract and why the three identities are separate

The single most dangerous simplification is to treat "the job is running again" as one fact. Three facts must stay separate, because each can be true while the others are not:

* an **occurrence** can be retried without a new occurrence existing;
* an **attempt** can be ambiguous (the transport did not say whether the process started) without the occurrence being satisfied;
* an **accepted effect** can be observed from a *different* attempt than the one that produced the output that eventually merged.

Collapsing these is what makes "the deadline passed, so retry once" look safe. It is not: a retry of an occurrence whose earlier attempt may have launched is a second launch, not a second chance. That is exactly what `otto/controller/fence.py:5-35` refuses — a `reserved`, `dispatched`, `completed` or `ambiguous` slot is spent **for ever**, and only a `deferred_no_launch` slot carrying explicit `no_launch_evidence` may be retried, "because only then is there proof that nothing ran."

The job contract therefore *derives* placement and supervision from these identities rather than inventing a parallel lifecycle:

1. Claim `job_id` (the occurrence), then acquire the `serial_key` exclusion.
2. Select a free healthy host in the job's pool, preferring a matching `cache_class`.
3. If none is free, launch within the pool cap or queue. **Never skip** — a skipped occurrence is a silent loss.
4. At the deadline, kill the process tree, upload outputs and release the host; then ask the one supervision question below.

**The session test:** delete the transcript at any job boundary. If anything but time and tokens is lost, a checkpoint is missing and the contract is wrong.

## Dedicated Lead pools, and no dynamic STS issuer

*Astra finding 1 (BLOCKING) — dedicated Lead pools win decisively.*

The tempting design is a dynamic STS issuer: one service mints a short-lived session per job, so authority follows the job rather than the host. It is rejected, and the reason is structural, not cosmetic.

* **The template already generates the safe shape.** `deploy/aws/github_lead_broker/template.yaml:411-468` produces EC2-only trust, broker-only invocation permissions and **distinct instance profiles** per Lead. The broker already normalises the session name away and matches on role, and reserves quota per role (`index.mjs:375-383,469-471,1130-1179`). Nothing about job isolation is improved by minting sessions dynamically.
* **A dynamic issuer concentrates cross-Lead authority.** One issuer that may act for *every* Lead is a strictly larger blast radius than N small pools, each of which can only ever be one Lead. This is the "deliberately non-fungible authority" clause doing real work.
* **Chained sessions have a one-hour ceiling.** Role-chained STS sessions last at most one hour, while jobs demonstrably run for two. A design whose credential lifetime is shorter than its job lifetime either fails late or forces a refresh path that is itself a second authority.

**The rule.** Keep one small, replaceable, exclusive pool per Lead identity. Pool the workers and orchestrators **first**, separated by capability. Then:

* Restrict `iam:PassRole` and profile association to trusted provisioning only.
* **Never execute worker code, untrusted PR scripts or arbitrary setup on a Lead host.** A Lead host's job is to hold approval authority, not to run code from the thing it is approving.
* Require **immutable replacement** — replace the instance, never mutate it — alongside **broker-side stale-generation rejection**: stopping an EC2 instance does not instantly invalidate credentials already issued, so the broker must refuse a stale generation rather than trust that a stopped host is a forgotten one.

## Pools, isolation, and what pooling costs

*Astra finding 6 (non-blocking) — cache affinity stays optional; isolation does not.*

Pools are `worker`, `proof` (browser and heavy tests), orchestrator, and the exclusive per-Lead pools above. Size them from **peak concurrency measured in shadow mode**, not from a guess.

The non-negotiable part is isolation, and it applies **from the first pooled job**, not later:

* each job gets its own writable home, its own credentials and its own clean worktree;
* a warm git/uv cache is a **read-only** cache keyed by lockfile or image digest;
* cache affinity is an optional placement hint whose miss costs only time.

Two jobs sharing a writable home is not a performance question; it is a custody question, because the second job can read and overwrite the first job's credentials. Within one host and one user, same-user processes can read each other's credentials, so the isolation that matters is the one enforced *before* two jobs are placed on the same host — the pool's exclusivity, the clean worktree, and the scoped credential — not a promise afterwards.

## Fence-respecting reconciliation

*Astra finding 2 (BLOCKING) — the proposed retry violates the existing fence.*

The exploration proposed "deadline missed → fence the old attempt, retry once". That is unsafe against `otto/controller/fence.py:5-35`, which spends reserved, dispatched and ambiguous slots **for ever** and permits retry only where non-launch is *proven*. The pack adopts the rules the fence already enforces:

| Fenced state | May the `(schedule_id, canonical_utc_slot)` run again? |
| --- | --- |
| `reserved` | No — the slot is spent; dispatch may yet happen |
| `dispatched` | No |
| `completed` | No |
| `deferred_no_launch` | Only with explicit `no_launch_evidence` |
| `ambiguous` | No — fail closed pending reconciliation |

* **Only proven non-launch permits retry.** `no_launch_evidence` is the licence; a missed deadline is not.
* **An ambiguous launch reconciles and fences its prior effects first.** `reconcile_ambiguous` returns `REQUIRES_RECONCILIATION` and never launches — an ambiguous crash outcome is a human decision, not a retry. The occurrence is re-opened only after its prior effects are fenced, and the new attempt is authorized, never assumed.
* **Exclusion is distributed Git CAS, not a local lock.** `wake.py:262-265,314` and `dedication.py:243,301` take *filesystem* locks. A shared schema is not distributed exclusion: two hosts with no shared filesystem are not mutually excluded by either. The pack reuses the controller's Git CAS (`refs/otto/coordination/...` with `git push --force-with-lease` as the atomic step), so the read-validate-write is linearisable with no lock and a lost race changes nothing.
* **Clock and canary deduplicate at the obligation level.** Serialising them is not enough; two triggers that observe the same obligation must resolve to **one** occurrence. That is what `job_id = hash(role, trigger)` plus an obligation-level dedup key buys.

## 4-state actionability

*Astra finding 3 (BLOCKING) — expected output must depend on demonstrated actionability.*

A receipt that a role "checked in" is not evidence that anything happened. `STATUS did=0` proves nothing — the Chairman's dead-role rule exists only in a prompt (`aws_tick.py:583-585`) and triggers nothing in code. The predicate is therefore built from evidence, reusing `otto/ready.py:12-13,43-49` and `otto/adherence.py:18-26` rather than inventing a parallel gate:

| Observed state | Required evidence | Consequence |
| --- | --- | --- |
| **Actionable** | A new authoritative transition against the triggering revision: a PR head SHA, an accepted dispatch, a review verdict or a decision | A turn is worth spending |
| **Gated** | A verified unresolved dependency, the responsible actor, the observed revision and a recheck deadline | **No wake.** A declared-gate lane is healthy in this state |
| **Idle** | A fresh, complete, *negative* readiness read | **No model wake.** Idleness must cost nothing |
| **Unknown** | The read failed or is stale | Escalates **separately**; **never counts as idle** |

Two clauses carry the weight:

* **`Idle` needs no model wake.** Reusing `otto/ready.py`'s fail-closed rule, an unreadable lane is `unknown` and is escalated — `sleep` is deliberately not a returnable decision. An unreadable lane mistaken for an idle one is the single failure mode that makes a fleet look calm while nothing runs.
* **`Gated` is a healthy state, not a stall.** A lane waiting on a declared upstream gate — R20 waiting on R19 is the canonical example — is healthy *until* its justification expires or its dependency advances. Treating it as stalled would produce exactly the churn this pack exists to remove.
* **Missing-tick detection is preserved independently.** It is not subsumed by the predicate: a schedule that never fires produces no observation at all, and no amount of reasoning about observations can recover a tick that did not happen.

## Durable child admission

*Astra finding 4 (BLOCKING) — detached children require durable dispatch, not waiting.*

A wake that exits while its workers keep running is the root cause of keep-warm, host pinning, and manual `extend` leases of 10–480 minutes (`deploy/aws/driver/README.md:98-104`). Under the job model a parent must not *wait* to hold those children in existence.

Introduce **idempotent durable child admission through the existing authorized dispatcher**:

* the **parent occurrence** and its **task reservation**;
* the **permit epoch**, the **immutable brief and SHA**;
* **independent placement** for the child (its own pool, its own `serial_key`);
* a **durable receipt** that survives the parent.

The parent is **released after acknowledged custody transfer** — the receipt, not the parent's liveness, is what keeps the child's obligation alive. Children are then **reconciled independently**: a child that never started is an overdue occurrence with its own deadline, and a child that started ambiguously is reconciled against the fence, not against the dead parent's memory.

Two invariants keep this from growing a second fleet:

* **No second starter.** `dev/releases/managed-workers/dispatch.md:5-10` already names the dispatcher; this pack adds admission semantics to it, never a parallel launcher.
* **Bounded helpers stay within their worker.** The delegation interface (`PD-19`, landed as WS-3a) keeps the parent as sole submitter, gives each helper a scoped brief, and refuses recursive grants. Admission must not become a way to re-parent work around that boundary.

Relay currently selects between programmatic and direct-worktree contracts (`personal-relay/otto_tools/aws_tick.py:1249-1275,1301-1321`), and programmatic dispatch uses permits, local memory limits and `--detach` where **local PIDs are not fleet job IDs** (`:246-263`). Exactly which live lane binds to which contract could not be established from these checkouts; `RJ-4` must establish it at the pinned SHA rather than assume.

## Integration, and why production waits for P4-4

*Astra finding 5 (BLOCKING) — wait for P4-4 for production placement.*

C8 is the existing transport; it is not permission to bypass P4.

* Build **offline** against P4-4's four-call interface — `AW3_CALLS = ("run_task", "describe_tasks", "list_tasks", "stop_task")` (`otto/dedication.py:79-83`) — and refuse any transport that offers more, so there is one launcher and it is not this module.
* **Integrate behind P4-4.** Placement sits behind the provider port; this pack adds no second launcher and no direct `deploy/aws` reach.
* **Live migration is strictly after `RS4 ACCEPT` and an authorized `P4-6` handover** (`dev/projects/p4-headless-runtime-and-relay-boundary/tasks.md:16-23`). If live authority is withheld, `P4-6` records `pending` and this pack stays offline.

## Sequence and readiness

Shortest path: freeze the contract and the predicate → prove the overdue-output check in shadow → earn placement for one read-only role over distributed Git CAS with isolation from the first pooled job → make children durable → `RS1` → pooled worker/orchestrator canary → dedicated Lead pools with broker fencing → `RS2` → staged rollout and legacy deletion. Details in [tasks.md](tasks.md).

**Readiness:** nothing starts until `RS1` is unused and the owner records the placement decision (`RJ-D1`) and the dependency decision (`RJ-D2`). `RJ-1` and `RJ-2` are offline and can begin as soon as a manager is named. `RJ-3` reaches production **only** through `P4-4`; until then it proves itself offline or on a throwaway branch. `RJ-5` and `RJ-6` are gated on `RS1`; `RJ-7` is gated on `RS2` **and** `P4-7`. No task in this pack authorizes a live credential, a live host change or a real `iam:PassRole`.

## Migration order and rollback

**Migration order:** read-only roles → lane orchestrators → workers and reviewers → one Lead → remaining Leads and Chairman.

For each class: **shadow**, then **switch one role**, then **switch the class**. Rollback restores the class's old schedule entry. The role lease must cover **both** paths, or a rollback can double-run a role.

## Convergence

*Every row is a seam this pack consumes or contributes to; none is a re-implementation.*

| Project / artifact | Seam | What this pack does |
| --- | --- | --- |
| **P4** headless runtime and relay boundary | P4-2 owns the tick port; **P4-4 owns the AWS provider port**; P4-6 is the authorized live handover; P4-7 the real relay migration | Placement sits **behind P4-4**; the pack adds **no second launcher**. Offline work starts now against the four-call interface |
| **interoperable-packs** | PK-11a/b own obligations and due rules | Contributes `expected_output`, which has no equivalent in code today |
| **pluggable-cli-executors** | Runs the process inside a job | Its `[capabilities]` are **CLI features, not permissions** — no capability scope is read from it |
| **standing-permissions** | SP-1 owns the rules | `capability_scope` only **references** them; this pack defines no permission of its own |
| **operational-issues** | Currently a manifest entry only | Contributes `expected_output`; an overdue output may later open an issue. **Do not depend on it** |
| **Lead Broker** (`#688`) | Landed: EC2-only trust, broker-only invocation, per-role quota | Keeps its checks and adds **job id to its audit**; stale-generation rejection is the new clause |

Also reused: `actor-agenda` triggers, `aws-worker-environment`, `managed-worker-startup` and `managed-worker-retirement` lifecycle primitives (Fleet Operations supplies host lifecycle, this pack supplies job semantics).

**Joins, in prose rather than graph edges** (the workspace declares only `bridges-gap`, `has-lane` and `includes-project`, and none of these is a lane or gap link): production placement sits behind `P4-4` (`p4-headless-runtime-and-relay-boundary`); `capability_scope` resolves to the rules `standing-permissions` owns; the obligation shape `expected_output` is contributed to `interoperable-packs`; the process that runs *inside* a job is `pluggable-cli-executors`' executor, and its `[capabilities]` are CLI features, **not** permissions; and `otto-controller` holds host wake/stop authority while this pack holds job semantics, so neither may become the other's owner.

## Interfaces and handoff

**Consumes:** `P4-4`'s four-call provider port (`AW3_CALLS`, `otto/dedication.py:79-83`) for any production placement; `standing-permissions`' rules for `capability_scope`; `pluggable-cli-executors`' executor for the process that runs inside a job; `interoperable-packs`' obligation and due-rule shapes; the existing dispatcher (`dev/releases/managed-workers/dispatch.md:5-10`) for child admission; and Fleet Operations' host lifecycle primitives (start, stop, replace, capacity/limit accounting).

**Produces:** the frozen `RoleJob` contract with its occurrence / attempt / accepted-effect / serial-key identities; the 4-state actionability predicate with its declared-gate exemption and independent missing-tick read; the shadow overdue-output check and its comparison against today's silence alerts; distributed Git CAS placement with per-job isolation; idempotent durable child admission with a durable receipt and independent reconciliation; the per-Lead pool definitions with their security invariants; and the broker audit field carrying the job id. `P5` consumes none of this — it disposes of `deploy/aws`, not of job semantics.

## Completion

1. The `RoleJob` contract, its three separated identities and the 4-state predicate are frozen, and every enabled schedule either maps to a checkable `expected_output` or is **flagged for deletion**.
2. The overdue-output check runs **in shadow** and its findings are compared against today's silence alerts with **no host changes**.
3. One read-only role runs on **any** healthy host in its pool, under distributed Git CAS exclusion, with its own home, credentials and worktree.
4. Children are admitted durably through the existing dispatcher; a parent can be released without losing a child's obligation; lanes whose hosts can stop move and keep running.
5. A pooled `worker`/orchestrator canary passes, and dedicated Lead pools are provisioned with immutable replacement, restricted `iam:PassRole` and broker stale-generation rejection.
6. The pins, keep-warm behaviour and silence paging are removed; one schedule format remains and the old path is **deleted**, not disabled.

**Exit proof**

- Killing a host mid-job yields **one** accepted output, from another host.
- A clock and a canary firing together run **one** job.
- A failed host setup reroutes rather than alerting and stalling.
- Deleting a session loses **no** work.
- No enabled schedule contains an instance ID.
- An `ambiguous` launch never produces a second launch, and a `deferred_no_launch` retry only ever carries `no_launch_evidence`.

**Limit:** this pack proves job semantics, placement and authority boundaries. It does not prove the runtime boundary or relay protocol (P4), pack composition (interoperable-packs) or peripheral deletion (P5).

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| bridges-gap | gap:agents-reached-by-hand | primary |
| bridges-gap | gap:operational-state-reflects-reality | supporting |
