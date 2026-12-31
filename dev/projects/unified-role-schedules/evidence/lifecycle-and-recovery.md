# Lifecycle, authority and recovery

Detail moved out of [plan.md](../plan.md) so the plan stays a plan. This file states, once, the rules a declaration obeys after it is accepted — who may change what, what happens at a due time, how a cancelled or failed delivery is seen, and which writer deletes which producer. It is **proposed policy** until `URS-D3` and `URS-D5` are ruled; nothing here grants authority today.

## Reconciliation with the source proposal

The [reminders design](astra-max-unified-reminders-design.md) is retained **as written**. One of its statements is deliberately narrowed here, and the narrowing is operational and tested rather than editorial:

- **Design §5** lets a role create, snooze and cancel its **own** bounded one-shot reminder.
- **This pack's rule:** role-originated self-reminders are **target behaviour, disabled by default**. Until authenticated role authority exists — [`#1222`](https://github.com/banodoco/otto/pull/1222)'s trusted caller identity, or an explicitly accepted equivalent — **only the owner or a local operator on the held domain may issue a runtime mutation**, and a role-originated command is **refused**. A requester label, a comment author, a claimed role name or a session's own say-so is never sufficient evidence of authority.
- `URS-3`'s proof includes that refusal, and `URS-D3` records the ruling. The `Role` row in the table below becomes reachable only when the identity gate lands; until then it describes the target, not the present.

## Authority

Every command is checked **on submission and on application**, and execution rechecks current authority. No schedule confers permission to start a lane, change a route, bypass an owner hold or spend.

| Actor | Allowed within the existing grant | Not allowed |
| --- | --- | --- |
| Owner | Approve standing policy, routes, caps, retirement and exceptional overrides; pause or cancel any schedule; the **only** issuer of a runtime mutation until [#1222](https://github.com/banodoco/otto/pull/1222) lands | A wake still cannot silently bypass a safety gate |
| Local operator | The same runtime mutations on the domain they hold, from the holder's own host | No cross-workspace authority, no cap change, no second holder |
| Chairman | Manage shared machinery and operational clocks inside approved domains and caps; suspend faulty delivery with a reason and escalation | No product assignment, new spend, cap increase or reversal of an owner hold |
| Lead | Manage permitted clocks and one-shots for assigned active scopes; pause, resume and cancel owned work; propose permanent edits | No cross-workspace authority, no removal of mandatory supervision, no reversal of a higher hold |
| Role (**target — gated on `#1222`**) | Create, snooze or cancel its own bounded one-shot under its current assignment | No recurring clock, no other role, no grant change, no erasure of a source obligation |

**The authority table is not enforceable before `#1222`.** Today the controller cannot verify who issued a runtime command, so `URS-3` permits only the **owner** or a **local operator** on the held domain to issue one; a role-originated command is **refused**, not trusted on its own say-so. The role row becomes reachable only when the trusted caller identity work lands, and `URS-3`'s proof must show the refusal until it does.

## Identity: one fact, one writer

| Fact | Owner | Type |
| --- | --- | --- |
| The enduring assignment of a role to a scope | The workspace declaration — `[bindings.<id>]`, one stable assignment ID | `(workspace, binding_id)` |
| The authorized holder right now | The existing fenced coordination (decision), realized host-side by `BindingStore` | `(binding_id, custody_generation)` |
| One job's execution | The admitted occurrence and its receipt — distinct from both of the above | its own occurrence/attempt ID |
| Where it ran | Typed observations, kept apart: `host_id`, provider instance ID, native `session_id`, job ID | separate fields, never aliases |

**An EC2 instance ID is never a session credential.** A session binds to a holder through an authenticated claim/receipt, not by equating IDs. Scope closure or recreation invalidates old intents; a normal holder transfer keeps the assignment's obligations and fences the outgoing holder; a one-use expiring appointment authorizes a **claim**, and is not the tenure of the holder or a machine TTL; cron edits appoint nobody and a new process does not advance custody by itself. A stale local store can cause a **refusal**, never override the holder. Where a generation-1 `otto-lead` UUID conflicts with an observed EC2 identity, resolve it from live custody and handoff evidence (**`C1`**) or report **unresolved** — never pick the newest file — and resolve it before any identity-dependent dispatch.

## Launch bounds (proposed; need `URS-D3`)

Self-reminders **5 minutes to 24 hours** ahead; at most **three** outstanding and **four** creations per rolling hour per scoped role; **no recursive rearming** from an automatic self-reminder; one active run per target and one coalesced pending batch per compatible target, with extra reasons individually accountable; the existing **180-second** wake cooldown honoured (`deploy/aws/controller/intake.py:45`); the AWS in-flight cap unchanged at its default of **12** with a ceiling of 16 ([`otto/controller/runner.py:94,97`](../../../../otto/controller/runner.py)) and a new local domain at **1**; and every dynamic wake consuming the domain's existing authorized run/time/cost envelope, with extra paid work **denied** when no allowance exists and budget reserved atomically with admission. Every machine-acquiring path — cold wake and replacement included — goes through the one quota admission (`otto/bootstrap/quota_launch.py`); a job reusing already-charged capacity references that charge rather than buying the same machine twice.

## One clock, one admission path

An occurrence is keyed by **domain/scope incarnation + schedule identity + semantic generation + canonical slot** — never by polling time, host or session. Its minimal contract is `(domain, scope ID + incarnation, role, workstream ID, stable schedule ID, when, optional source condition, latest useful time)`, and `session` is **not** a durable delivery address.

The control path is the one the runner already implements: the elected holder reconciles the declaration, reserves a fenced, generation-keyed slot ([`otto/controller/fence.py:7-13`](../../../../otto/controller/fence.py), [`runner.py:1113`](../../../../otto/controller/runner.py)), admits it under the in-flight cap, launches through the obligation envelope (`OTTO_SLOT_OB`, [`runner.py:740`](../../../../otto/controller/runner.py)) and writes a receipt. Anti-duplication is per slot, not per intent. A runtime command is **input, not a second ledger**: it is appended to one protected logical stream per domain with caller identity, a stable request ID, the expected revision, the operation and an expiry, folded into the holder's durable state, and reported `applied`, `refused` or `too late` — so a replayed command after a crash cannot create a second timer.

**Local parity is part of the contract.** One installation per **domain**, never per timer. A shared domain has one authoritative remote, one holder and one fencing epoch, so a disconnected laptop cannot elect itself from a cached clone, and a command targeting an unreachable domain fails **visibly**. Handoff drains and fences the old executor before rebinding; a sleeping laptop catches up on resume, and only an always-on holder promises wall-clock delivery while it sleeps. Fresh `omp -p` is acceptable because the workstream, scope and reasons are reconstructed from durable records — nothing here may depend on a surviving session (no wake path passes `resume_job` today; `deploy/aws/driver/ec2_fleet_transport.py:100`).

## Firing, clearing and recovery

1. **One reason, one delivery.** A due clock emits the same internal reason an interrupt would; neither synthesizes a board message. An already-indexed deadline fires with **no new comment and no changed ETag**.
2. **Cancellation has a cutoff.** The fenced reservation is it: an applied cancel before the fence wins; after it the run reports `in flight`, future occurrences are suppressed and work is rechecked at worker entry. A running worker is **never killed**.
3. **Failures are explicit.** The attempt ID is recorded before transport and reconciled before any retry; an ambiguous send is surfaced rather than launched twice; a failed launch is not a delivered reminder. A provider failure after board creation leaves one reusable board and a visible blocked binding, never a false success.
4. **Clearing is not falsifying.** A cleared or moved source cancels the old generation, while the source owner keeps owning the obligation; outstanding mandatory oversight stays visible or escalates.
5. **Pause, transfer and retire are one outcome.** **Pause** inhibits new appointments, due wakes, retries and child admissions without killing an active holder, preserving open work and source obligations, and resumes only after fresh authorization and readback — never as a backlog burst. **Transfer** fences the outgoing generation, reconciles in-flight and retained work, then permits exactly one successor, reusing the board and clocks. **Retire** installs an acknowledged inhibit **before** removing intent, drains or hands off obligations, cancels future occurrences, revokes grants, detaches the backend, releases quota only on provider evidence, reconciles every old producer, and verifies no route or timer remains; a running, unknown or unreachable owned machine means **retirement pending**, not freed. `remove` (the reduced verb set drops `retire`/`cancel`) inhibits through the acknowledged path and proposes removal of the standing declaration; re-enabling requires a new approved generation, not a stale config replay. No user hard-delete of live state or receipts.
6. **Bounded recovery, no catch-up storm.** A pause is a durable scoped inhibit that may name a UTC expiry; a parent lane or project pause dominates every child; resume revalidates the same incarnation and every higher hold; missed recurring slots are skipped and at most **one** still-useful overdue one-shot runs. A verified expiry reads as **missed, not delivered**.
7. **No promise the design cannot keep.** Detection latency is bounded by the source poll interval (5–10 minutes for many boards today); an external state change after the last read means no design can guarantee zero process starts — only that no stale authorized action follows a witnessed clear.

## Deletion and cutover ownership

| Producer or record | Owner | Rule |
| --- | --- | --- |
| `otto/cadence.py` grammar, `otto/runtime/schedules.py` normalization | **This pack (`URS-4`)** | Merge to **one** parser/normalizer; extend `projection_drift` to detect a **missing** required projection, not only a differing one |
| Hand-authored `dev/hosts/slots.json` and `otto host schedule --slot-table` | **This pack (`URS-4`)** | Removed only after their readers move (including `dev/dispatch_rules.py:279`); derived facts come from the same revision |
| Legacy fence dialects, executable fences, leftover OS timers | **This pack (`URS-4`)** | Import both dialects once, refuse unmappable rows, then retire the producers; fix the links the cutover invalidates (`dev/hosts/README.md`) |
| `boards.json` reader migration, managed board join, holder join | [`role-appointments`](../../role-appointments/plan.md) | Its outcome, not this pack's; this pack consumes resolved bindings |
| `otto/runtime/role_spec.py` | The **named identity/launch writer** | Deleted only after its digest/generation checks and `GI-4`'s Chairman-isolation tests are preserved; change GI-4's target rather than dropping policy |

**Migration rule, in order:** inventory → explicit match or refusal → shadow comparison → fence/drain the old producer → enable **one** replacement → read back → remove the obsolete input and reader. Never dual-run clocks. An exported JSON file or a corrected README is **not** proof of retirement, and no `URS-4` step is taken before `RS1` and the owner's per-step authorization.
