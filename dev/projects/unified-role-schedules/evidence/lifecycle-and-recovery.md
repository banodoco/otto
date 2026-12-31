# Lifecycle, authority and recovery

Detail moved out of [plan.md](../plan.md) so the plan stays a plan. This file states, once, the rules a declaration obeys after it is accepted — who may change what, what happens at a due time, and how a cancelled or failed delivery is seen. It is **proposed policy** until `URS-D3` and `URS-D5` are ruled; nothing here grants authority today.

## Authority

Every command is checked **on submission and on application**, and execution rechecks current authority. No schedule confers permission to start a lane, change a route, bypass an owner hold or spend.

| Actor | Allowed within the existing grant | Not allowed |
| --- | --- | --- |
| Owner | Approve standing policy, routes, caps, retirement and exceptional overrides; pause or cancel any schedule; the **only** issuer of a runtime mutation until [#1222](https://github.com/banodoco/otto/pull/1222) lands | A wake still cannot silently bypass a safety gate |
| Local operator | The same runtime mutations on the domain they hold, from the holder's own host | No cross-workspace authority, no cap change, no second holder |
| Chairman | Manage shared machinery and operational clocks inside approved domains and caps; suspend faulty delivery with a reason and escalation | No product assignment, new spend, cap increase or reversal of an owner hold |
| Lead | Manage permitted clocks and one-shots for assigned active scopes; pause, resume and cancel owned work; propose permanent edits | No cross-workspace authority, no removal of mandatory supervision, no reversal of a higher hold |
| Role | Create, snooze or cancel its own bounded one-shot under its current assignment — **gated on the trusted caller identity behind [#1222](https://github.com/banodoco/otto/pull/1222)** | No recurring clock, no other role, no grant change, no erasure of a source obligation |

**The authority table is not enforceable before `#1222`.** Today the controller cannot verify who issued a runtime command, so `URS-3` permits only the **owner** or a **local operator** on the held domain to issue one; a role-originated command is **refused**, not trusted on its own say-so. The role row above becomes reachable only when the trusted caller identity work lands, and `URS-3`'s proof must show the refusal until it does.

## Launch bounds (proposed; need `URS-D3`)

Self-reminders **5 minutes to 24 hours** ahead; at most **three** outstanding and **four** creations per rolling hour per scoped role; **no recursive rearming** from an automatic self-reminder; one active run per target and one coalesced pending batch per compatible target, with extra reasons individually accountable; the existing **180-second** wake cooldown honoured ([`deploy/aws/controller/intake.py:45`](../../../../deploy/aws/controller/intake.py)); the AWS in-flight cap unchanged at its default of **12** with a ceiling of 16 ([`otto/controller/runner.py:94,97`](../../../../otto/controller/runner.py)) and a new local domain at **1**; and every dynamic wake consuming the domain's existing authorized run/time/cost envelope, with extra paid work **denied** when no allowance exists and budget reserved atomically with admission.

## One clock, one admission path

An occurrence is keyed by **domain/scope incarnation + schedule identity + semantic generation + canonical slot** — never by polling time, host or session. Its minimal contract is `(domain, scope ID + incarnation, role, workstream ID, stable schedule ID, when, optional source condition, latest useful time)`, and `session` is **not** a durable delivery address.

The control path is the one the runner already implements: the elected holder reconciles the declaration, reserves a fenced, generation-keyed slot ([`otto/controller/fence.py:7-13`](../../../../otto/controller/fence.py), [`runner.py:1113`](../../../../otto/controller/runner.py)), admits it under the in-flight cap, launches through the obligation envelope (`OTTO_SLOT_OB`, [`runner.py:740`](../../../../otto/controller/runner.py)) and writes a receipt. Anti-duplication is per slot, not per intent. A runtime command is **input, not a second ledger**: it is appended to one protected logical stream per domain with caller identity, a stable request ID, the expected revision, the operation and an expiry, folded into the holder's durable state, and reported `applied`, `refused` or `too late` — so a replayed command after a crash cannot create a second timer.

**Local parity is part of the contract.** One installation per **domain**, never per timer. A shared domain has one authoritative remote, one holder and one fencing epoch, so a disconnected laptop cannot elect itself from a cached clone, and a command targeting an unreachable domain fails **visibly**. Handoff drains and fences the old executor before rebinding; a sleeping laptop catches up on resume, and only an always-on holder promises wall-clock delivery while it sleeps. Fresh `omp -p` is acceptable because the workstream, scope and reasons are reconstructed from durable records — nothing here may depend on a surviving session (no wake path passes `resume_job` today; [`deploy/aws/driver/ec2_fleet_transport.py:100`](../../../../deploy/aws/driver/ec2_fleet_transport.py)).

## Firing, clearing and recovery

1. **One reason, one delivery.** A due clock emits the same internal reason an interrupt would; neither synthesizes a board message. An already-indexed deadline fires with **no new comment and no changed ETag**.
2. **Cancellation has a cutoff.** The fenced reservation is it: an applied cancel before the fence wins; after it the run reports `in flight`, future occurrences are suppressed and work is rechecked at worker entry. A running worker is **never killed**.
3. **Failures are explicit.** The attempt ID is recorded before transport and reconciled before any retry; an ambiguous send is surfaced rather than launched twice; a failed launch is not a delivered reminder.
4. **Clearing is not falsifying.** A cleared or moved source cancels the old generation, while the source owner keeps owning the obligation; outstanding mandatory oversight stays visible or escalates.
5. **Retirement is proposed, not replayed.** `remove` (the reduced verb set drops `retire`/`cancel`) inhibits future runs through the acknowledged path and proposes removal of the standing declaration; re-enabling requires a new approved generation, not a stale config replay. No user hard-delete of live state or receipts.
6. **Bounded recovery, no catch-up storm.** A pause is a durable scoped inhibit that may name a UTC expiry; a parent lane or project pause dominates every child; resume revalidates the same incarnation and every higher hold; missed recurring slots are skipped and at most **one** still-useful overdue one-shot runs. A verified expiry reads as **missed, not delivered**.
7. **No promise the design cannot keep.** Detection latency is bounded by the source poll interval (5–10 minutes for many boards today); an external state change after the last read means no design can guarantee zero process starts — only that no stale authorized action follows a witnessed clear.
