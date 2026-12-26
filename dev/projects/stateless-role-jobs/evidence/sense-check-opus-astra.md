# Sense-check evidence — Opus 5.6 exploration, Astra 6.3 rulings

[Plan](../plan.md) · [Inputs](../inputs.md) · [Tasks](../tasks.md)

Compact, verbatim-sourced record of the two reviews this pack is built on. **Opus 5.6** produced the exploration; **Astra 6.3** returned `HOLD` on its execution plan while accepting the architectural direction, with five BLOCKING findings and one non-blocking. Both are reproduced here in summary form (agent names as attributed by the exploration itself — `O` = otto, `R` = personal-relay), followed by how each was absorbed.

## Part 1 — Opus 5.6: the exploration

**Verdict:** "The question holds, but Otto has mostly answered it already. Scheduled roles start fresh sessions, and Otto refuses host IDs. Personal-relay bypasses that design. The cause is **detached children**: a wake exits while its workers keep running, so its host can't be stopped or shared." The exploration read repo files only, not live AWS.

**Evidence map (as found).**

| Coupling | Evidence |
| --- | --- |
| **Host = role.** 42 of 47 schedules pin `--host`, across 24 hosts | `R/deploy/default-schedules.json:24,213-680` |
| **Detached children keep hosts warm** | `R/otto_tools/aws_tick.py:24-32,2038` |
| **Lock keyed by host, not role.** A busy host skips the wake | `aws_tick.py:49-55,2316-2327` |
| **Manual leases.** `extend` runs 10–480 min; no auto-extend found | `O/deploy/aws/driver/README.md:98-104` |
| **IAM = host.** Lead roles trust only EC2 | `O/deploy/aws/github_lead_broker/template.yaml:419-425` |
| **Setup failure alerts but never reroutes** | `R/otto_tools/host_setup_alerts.py:28`; `aws_tick.py:2463-2472` |
| **Shared per-host checkout** | `R/deploy/tick-prelude.sh:296-341` |
| **Supervision checks cadence, not output** | `R/relay/supervisor.py:107-109,245` |
| **Session treated as truth** (relayed chats) | `R/ARCHITECTURE.md:69` |
| **Rival schedule formats** | `R/relay/scheduler.py:680`; `O/otto/runtime/schedules.py:44-56` |
| **Two Chairman clocks** (Mac and AWS) | `default-schedules.json:49-55` |

**Already stateless:** wake leases are keyed by role (`O/otto/wake.py:83`); dedication records refuse host ids (`O/otto/dedication.py:72-73`); each schedule slot can be spent only once (`O/otto/controller/fence.py:1-30`); C6 and C8 have landed (`O/dev/projects/live-improvement-loop/tasks.md:35,38`), though no relay use of the C8 driver was found.

**Premises the exploration itself corrected:** `did=0` triggers nothing in code — it is only recorded, and the Chairman's dead-role rule exists only in a prompt (`aws_tick.py:583-585`); the 50-slot cap, the 21 GB of job directories and the December setup failures could not be confirmed from these files; whether stopped hosts consume quota is unresolved (docs say yes, `R/ARCHITECTURE.md:36`; Otto's limiter frees the slot once a stop is confirmed, `O/otto/hosts/worker_limits.py:32-38`).

**Where state is genuine (exploration's own table).** Lead merge authority → a short-lived session per job; credential isolation → one Lead job per host on a near-powerless base role; per-Lead limits → one IAM role per Lead; single writer → a lease per role or branch plus the expected head SHA, never a host lock; warm git/uv caches → read-only cache keyed by lockfile or image digest plus a clean worktree per job; session continuity → helps human chat, hurts recurring roles.

**Target architecture (exploration).** The `RoleJob` contract with `trigger`, `inputs`, `capability_scope`, `expected_output`, `deadline`, `cache_class`, derived `job_id = hash(role, trigger)` and `serial_key = role or branch`. Placement: claim `job_id`, then the `serial_key` lease; pick a free healthy host preferring a matching cache; if none is free, launch within the cap or queue — never skip; at the deadline kill the process tree, upload outputs and release the host. Children become jobs. Pools: `worker`, `lead` (exclusive occupancy), `proof`. Supervision asks one question: *is the deadline past and the output missing?* Migration order: read-only roles → lane orchestrators → workers and reviewers → one Lead → remaining Leads and Chairman. Exit proof: killing a mid-job host yields one accepted output from another host; a clock and canary firing together run one job; a failed setup reroutes; deleting a session loses no work; no enabled schedule contains an instance ID.

**The exploration's own three questions for Astra:** (1) Who may issue Lead sessions, when that issuer concentrates authority and role-chained sessions last at most one hour while jobs can run for two? (2) Can every role's output be checked without rewarding empty check-ins? (3) Should the placement card wait for P4-4, or ship first through the existing C8 driver — "I'd ship first"?

## Part 2 — Astra 6.3: the six rulings

**Headline:** "Accept the architectural direction; **reject the proposed execution plan**. Stateless roles are correct. Interchangeable hosts are conditional on authority, custody and isolation. Opus conflates all three." Governing principle returned: **"Stateless execution, durable custody, deliberately non-fungible authority."**

### Finding 1 — BLOCKING: dedicated Lead pools win decisively

"Keep one small, replaceable, exclusive pool per Lead identity. **No dynamic STS issuer.** Pool workers and orchestrators first, separated by capability." The template already generates EC2-only trust, broker-only invocation permissions and distinct instance profiles (`deploy/aws/github_lead_broker/template.yaml:411–468`); the broker normalizes away session identity and reserves quota per role (`index.mjs:375–383,469–471,1130–1179`). "A dynamic issuer concentrates cross-Lead authority, introduces the one-hour chaining ceiling and buys no broker-enforced job isolation." Restrict `iam:PassRole` and profile association to trusted provisioning; never execute worker code, untrusted PR scripts or arbitrary setup on Lead hosts; require immutable replacement and broker-side stale-generation rejection, "since stopping EC2 does not instantly invalidate issued credentials."

### Finding 2 — BLOCKING: the proposed retry violates the existing fence

`otto/controller/fence.py:5–35` "explicitly spends reserved, dispatched and ambiguous slots for ever. Only proven non-launch permits retry. 'Deadline missed → retry once' is unsafe." Separate immutable occurrence, execution attempt and accepted effect; reconcile ambiguous launches and authorize replacement only after fencing prior effects; clock and canary need **obligation-level deduplication**, not merely serialization. "Moreover, `wake.py:262–265,314` and `dedication.py:243,301` use filesystem locks. Host-independent schemas are **not distributed exclusion**. Reuse controller Git CAS."

### Finding 3 — BLOCKING: expected output must depend on demonstrated actionability

Reuse `otto/ready.py:12–13,43–49` and `otto/adherence.py:18–26`; C5a and C10 already address substantial portions (`dev/projects/live-improvement-loop/tasks.md:33,40`).

| Observed state | Required evidence |
| --- | --- |
| Actionable | New authoritative transition against the triggering revision: PR SHA, accepted dispatch, review or decision |
| Gated | Verified unresolved dependency, responsible actor, observed revision and recheck deadline |
| Idle | Fresh complete negative readiness read; **no model wake required** |
| Unknown | Failed/stale observation escalates separately; **never counts as idle** |

"R20 waiting on R19 is healthy until its justification expires or R19 advances. `STATUS did=0` proves nothing. Preserve missing-tick detection independently."

### Finding 4 — BLOCKING: detached children require durable dispatch, not waiting

Relay selects programmatic versus direct-worktree contracts (`personal-relay/otto_tools/aws_tick.py:1249–1275,1301–1321`); programmatic dispatch uses permits, local memory limits and `--detach`, and "local PIDs are not fleet job IDs (`:246–263`)". Otto direct-worktree passes need no child. "I could not establish every live Astrid lane's binding from these checkouts." Introduce **idempotent durable child admission** through the existing authorized dispatcher: parent occurrence, task reservation, permit epoch, immutable brief/SHA, independent placement and durable receipt. Release the parent after **acknowledged custody transfer**; reconcile children independently. Preserve bounded helpers within their worker. **No second starter** (`dev/releases/managed-workers/dispatch.md:5–10`).

### Finding 5 — BLOCKING: wait for P4-4 for production placement

"C8 is the existing transport, not permission to bypass P4." Build offline against its four-call interface (`otto/dedication.py:79–83`); integrate behind P4-4. Live migration requires `RS4` acceptance and an authorized `P4-6` handover (`dev/projects/p4-headless-runtime-and-relay-boundary/tasks.md:16–23`).

### Finding 6 — NON-BLOCKING: keep cache affinity optional

"Isolate writable homes, credentials and worktrees from the first pooled job, not RJ-4."

### Astra's tightened pack DAG

Home: `dev/projects/stateless-role-jobs/` → `dev/releases/operational-control.md`, proposed **Controller** lane, owner-gated. Fleet Operations supplies lifecycle primitives. Rows: `RJ-1` occurrence/obligation/custody/predicate contracts; `RJ-2` (← RJ-1) shadow output supervision; `RJ-3` (← RJ-1) offline CAS placement and isolation, P4-4 integration; `RJ-4` (← RJ-3) durable child admission and crash reconciliation; `RS1` (← RJ-2–4) independent `S` review of duplicates, ambiguity and stale effects; `RJ-5` (← RS1 + authorized P4 handover) pooled worker/orchestrator canary; `RJ-6` (← RS1) dedicated Lead provisioning and broker fencing; `RS2` (← RJ-5–6) independent `S` security and reversal review; `RJ-7` (← RS2 + P4-7) staged rollout and legacy deletion. "**One round per review stop; HOLD requires remediation before progression.**"

## Part 3 — How each ruling was absorbed

| # | Astra ruling | Where it landed | Shape of the absorption |
| --- | --- | --- | --- |
| 1 | Dedicated Lead pools, no dynamic STS issuer; restricted `iam:PassRole`; no worker code on Lead hosts; immutable replacement; broker stale-generation rejection | **plan.md** §"Dedicated Lead pools, and no dynamic STS issuer"; `RJ-6`; `RJ-D3` | The exploration's "short-lived session per job" is **replaced** by a per-Lead instance profile. The template's existing trust shape is reused rather than extended, so the pack adds isolation clauses to a design that already had the boundary right. |
| 2 | Fence-respecting reconciliation: only proven non-launch retries, ambiguous launches reconciled, distributed Git CAS, obligation-level dedup | **plan.md** §"The RoleJob contract…" and §"Fence-respecting reconciliation"; `RJ-1`, `RJ-3`, `RJ-4` | The occurrence / attempt / accepted-effect split is now the contract's spine rather than a derived note, and the fenced-state table is copied from `fence.py`'s own docstring. `serial_key` is kept but demoted to exclusion only: it no longer pretends to be the retry licence. |
| 3 | 4-state predicate; `Idle` needs no wake; `Gated` exempts declared-gate lanes; `Unknown` escalates; independent missing-tick detection | **plan.md** §"4-state actionability"; `RJ-1`, `RJ-2` | Replaces the exploration's single "is the deadline past and the output missing?" question, which could not distinguish a declared gate from a stall. R20/R19 is named as the canonical healthy `Gated` lane. |
| 4 | Idempotent durable child admission through the existing dispatcher; parent released after acknowledged custody transfer; no second starter; bounded helpers inside the worker | **plan.md** §"Durable child admission"; `RJ-4` | The exploration's "a parent waits for its children **or** submits them as separate RoleJobs" is resolved to the stronger branch only: submission, never waiting. The parent's liveness stops being load-bearing. |
| 5 | Wait for `P4-4`; build offline against the four-call interface; integrate behind it; live migration after `RS4` + authorized `P4-6` | **plan.md** §"Integration, and why production waits for P4-4"; `RJ-3`, `RJ-5`, `RJ-D2` | **Reverses the exploration's own recommendation** ("I'd ship first" through C8). Recorded as a proposal for the owner in `RJ-D2`, since it decides whether any real host changes in this release. |
| 6 | Cache affinity optional; isolate homes, credentials and worktrees from the **first** pooled job | **plan.md** §"Pools, isolation, and what pooling costs"; `RJ-3` | The exploration deferred isolation to the child-admission card; it is now an `RJ-3` assertion, so no pooled job ever runs un-isolated. |

**Net effect.** The exploration's contract, pools, migration order and exit proofs survive intact. Its **issuer** (finding 1), **retry rule** (2), **supervision question** (3), **parent model** (4), **sequencing** (5) and **isolation timing** (6) are all replaced. Nothing in the exploration's evidence map was discarded; the two premises it flagged as unverified (the 50-slot cap and the quota behaviour of stopped hosts) remain open and are cited as open in the plan rather than resolved by assertion.
