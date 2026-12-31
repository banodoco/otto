# Declarable roles, check-ins and reminders

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-project-unified-role-schedules; sources: release, lane and project records. Do not edit. -->
[Strategy](../../strategy.md) · No lane declared
<!-- block:delivery-links:end -->

**Project:** unified-role-schedules

**Goal:**
- **A workspace declares its own roles and clocks.** One role block, one binding and one schedule row in `otto.toml` are enough for any workspace — including one that has never seen this fleet — to declare a role, its check-ins and its reminders.
- **What a person writes is three concepts.** A role, a binding and a schedule. Domains, incarnations, generations, command streams, fences and journals are the implementation, never the surface.
- **One clock and one execution path.** The fenced controller stays the only clock, and a wake is delivered through the **existing `HostBackend` contract** ([`otto/runtime/launch.py:918`](../../../otto/runtime/launch.py)), **extended** through [`P4-4`](../p4-headless-runtime-and-relay-boundary/tasks.md) rather than duplicated — so local, AWS and any third provider run the same loop.
- **Enforcement is refusal.** `otto check` **and** the controller refuse an unknown role, a missing guidance file, an unknown workstream, an incomplete binding, an unknown key or a bad cadence, naming the file and the field.
- **Five reversible steps, each provable on its own:** declare and check, run through the shared host backend, add one-shot reminders, take one independent read, then cut over one role and delete the old producer.

**Status:** queued

**Owner:** Unassigned

**Estimate:** TBD — four ordered cards (`URS-1` … `URS-4`) with one read-only review stop (`RS1`) between the third and the fourth, plus one uncounted taste read (`T`). No card is startable: this pack is **queued and unallocated**, and nothing begins before the owner rules `URS-D1`–`URS-D5` in [inputs.md](inputs.md#owner-decisions) and a lane brief names a holder. Planning estimates, not measured elapsed work.

**Waiting on:** the owner's five rulings and a lane. The pack is a **design**, not a measurement: its source is Astra Max's 31 December 2026 proposal, retained verbatim in [evidence](evidence/astra-max-unified-reminders-design.md), and the prior-art trace in [inputs.md](inputs.md#planning-evidence) read the current behaviour rather than assuming it. Three findings bound the work: the 30-second controller **refuses a changed schedule set** (`otto/controller/service.py:193`), so there is no runtime mutation path today; a due timestamp (`expect=…@UTC`, `INTERVENTION.deadline`, `reply_within`, `verify_after`, a lease expiry) is **read on the next periodic pass and arms no timer**; and `otto/controller/**` still reaches `deploy.aws` by module name (`runner.py:365,378`, `service.py:85,425`), which is the coupling `URS-2` removes. No live cutover, deployment, spend or credential follows from this plan.

## What a workspace writes

```toml
[role.release-auditor]
lines = []
guidance = "agent/roles/release-auditor.md"

[bindings.release-auditor]
role = "release-auditor"
board = "acme/app#12"

[[schedules]]
id = "daily-audit"
binding = "release-auditor"
workstream = "check-in"
cron = "0 9 * * *"
```

**Three concepts, and nothing else on the surface.** The **role** says what this workspace runs and what it may do (`[role.*]` and its `lines`, `guidance`, validated today in [`otto/config.py`](../../../otto/config.py)); the **binding** says where it works (`[bindings.*]`: the board, the session or wake owner, the permitted repositories); the **schedule** says when it wakes. A second check-in is a second row; a reminder is one `at`. Everything the design calls a domain, an incarnation, a generation, a command stream, a fence or a journal stays inside the implementation — a workspace never writes one.

**Today versus proposed, stated plainly.** `[role.*]`, `[bindings.*]` and the `otto-schedule`/`otto-host` fence vocabulary already exist and are validated ([`otto/config.py:312,2002-2008`](../../../otto/config.py), [`otto/runtime/role_spec.py:7-15,55-60`](../../../otto/runtime/role_spec.py)); the `[[schedules]]` row and the check that compiles it into one clock are what `URS-1` lands. `otto schedule`'s **verbs today** are `add`, `list`, `enable`, `disable`, `remove`, `doctor` over host-local OS timers ([`otto/cli/schedule.py:66-84`](../../../otto/cli/schedule.py)), read beside `otto schedules`' read-only table ([`otto/cli/__init__.py:452-453`](../../../otto/cli/__init__.py)); the pack proposes the smaller surface `add`, `list`, `show`, `pause`, `resume`, `run`, `remove`, `doctor`, and folds the two verbs into one owner through [`P4-5b`](../p4-headless-runtime-and-relay-boundary/tasks.md).

## Outcome and scope

A role wakes for one of two reasons: **its clock says so**, or **something happened**. Otto has one clock (a fenced controller loop on one holder) and one event path (trusted, unedited, addressed board traffic through `intake`), and today the clock is a frozen 36-row document rendered offline: a workspace cannot declare a role's check-in and have it run, and a runtime change such as "re-check this at 14:00" lives in a session that dies.

This project delivers the smallest end state in which **a workspace's own declaration is the clock**: `otto.toml` declares roles, bindings and schedules; `otto check` and the controller refuse a declaration they cannot honour; the controller compiles the declaration into the same typed occurrence the running loop already admits, reserves and receipts; and delivery goes through **one shared host backend** — the existing `HostBackend` contract, extended once — so local and AWS are two extensions of the same loop rather than two clocks.

**Included:** the `[[schedules]]` declaration and its validator, with the refusals in [tasks.md](tasks.md) `URS-1`; the compilation of a declaration (including a pack's `[[contributes.obligations]]` rows and an `otto-host` block's `cadence_cron`) into one typed occurrence with a stable identity; the shadow next-slot comparison against today's rendered rows; the shared `HostBackend` extension and its conformance suite (`URS-2`); the one-shot reminder lifecycle and the reduced verb set (`URS-3`); one scoped cutover and the deletion of the producer it replaces (`URS-4`).

**Deliberately not included:** a second executor or scheduler (the port is `HostBackend`, extended); the **due-obligation and event join** — projecting `LOOP.expect`, `INTERVENTION.deadline`, `reply_by` and `verify_after` into the same queue — which is handed to its own follow-up pack, `due-obligation-join` (proposed, not yet declared, and not started here); a new store (no S3 queue, no database, no second bus); broadened interrupt eligibility (`STATUS`, `ACK` and `INTERVENTION` stay non-waking); synthesis of board messages by the scheduler; any change to `pi-scheduler`; new spend, cap increases, route changes or lane starts; the identity and custody work owned by [`github-identity-consolidation`](../github-identity-consolidation/plan.md) and [`#1222`](https://github.com/banodoco/otto/pull/1222); the job/host-generation fence owned by [`stateless-role-jobs`](../stateless-role-jobs/tasks.md) `RJ-6`; and the AWS provider port and the CLI-verb merge themselves, which [`P4-4`](../p4-headless-runtime-and-relay-boundary/tasks.md) and [`P4-5b`](../p4-headless-runtime-and-relay-boundary/tasks.md) own — this pack **consumes** them. The retired `otto-controller` pack is **not** a live owner: `P4-6b` absorbed `CT-1`/`CT-2`/`CT-4` and that pack's remaining substance is homed on P4 and `comms-lines-and-cli`.

## Existing work and decision

The direction is Astra Max's proposal, restated in [evidence](evidence/astra-max-unified-reminders-design.md) and checked against the current source in [inputs.md](inputs.md#planning-evidence). Its central judgment — **Git declares standing intent; a protected command stream carries runtime commands; source records decide liveness; one fenced journal decides whether delivery happened** — is adopted, together with its three rejections: **GitHub issues or comments as timers** (evidence of a human obligation, never a transactional queue), **Git-CAS refs for everything** (a ref per timer forces discovery, cleanup and races), and **reviewed Git config alone for runtime operations** (a pull request, frozen handoff and restart for a 20-minute follow-up is useless).

**Why this is the smallest sound approach.** The failure this project removes is *two clocks racing for one role*: a declaration nobody can add to, beside host crontabs and systemd timers no controller knows about, with the runtime change path living in a session that dies. The minimum that removes it is not a new scheduler. It is the **existing admission path** — fence, `HostLock`, in-flight cap, prompt loader, receipt — plus (a) a declarable role and clock, (b) the refusals that make a declaration trustworthy, (c) one durable authorized way to say "wake this role then", and (d) **one** host-backend contract that local, AWS and a third provider all satisfy. The alternative of building a second executor port was rejected: `HostBackend` already exists, `P4-4` already owns cutting its AWS reach, and a second port is exactly the third-runtime failure `P4`'s own `RS4` warns about.

**Reuse over reinvention.** The pack consumes and extends: the controller loop, fence and journal ([`otto/controller/*`](../../../otto/controller)), the obligation envelope and launcher ([`otto/controller/runner.py:740,1113`](../../../otto/controller/runner.py)), the schedule vocabulary and its one relay projection ([`otto/runtime/schedules.py:102-119,788`](../../../otto/runtime/schedules.py)), the role/host spec ([`otto/runtime/role_spec.py`](../../../otto/runtime/role_spec.py)), the existing executor contract ([`otto/executor_manifest.py`](../../../otto/executor_manifest.py), `executor_runner.py`, `executor_host.py` under [`pluggable-cli-executors`](../pluggable-cli-executors/plan.md)), the pack contribution kinds ([`otto/inventory.py:389-415`](../../../otto/inventory.py), [`otto/pack_cli.py:757-759`](../../../otto/pack_cli.py)), and the AWS transport with its operator-only resume ([`deploy/aws/driver/ec2_fleet_transport.py:100`](../../../deploy/aws/driver/ec2_fleet_transport.py)). It defines no second contract, no second launcher and no new authority.

## Sequence and readiness

| Step | Deliverable | Stop condition |
| --- | --- | --- |
| **`URS-1` Declare and check** | The `[[schedules]]` row and its validator, one declaration compiling to one typed occurrence with a stable identity, the pack-obligation and `otto-host` compilation paths, `otto/config.py` role rendering, `otto launch --role` validation, and a **shadow next-slot comparison** against today's rendered rows. Live driver untouched. | Every refusal in [tasks.md](tasks.md) `URS-1` fires with file and field; standard cron weekdays (`0` and `7` = Sunday, `1` = Monday) produce the **same next slot in every parser and backend**; **no switch with an unexplained difference**. |
| **`URS-2` Run through the shared host backend** | `HostBackend` extended through `P4-4` with `submit(key, payload) -> handle`, `observe(handle) -> state` and an optional `stop`, in a dependency-free Core module (because `otto.controller` sits in the `adapters` stratum and may not import `otto.runtime` — [`tests/test_strata_dag.py:148-156`](../../../tests/test_strata_dag.py)); provider settings stay in the **host profile**; local, AWS and a **third test provider** pass one conformance suite. | Zero `deploy.aws` references and zero EC2-ID rules remain in `otto/controller/**`; the third provider is added by **changing zero files under `otto/`**; no second lease store. |
| **`URS-3` One-shot reminders** | The runtime command path on the durable stream, the one-shot lifecycle and the reduced verb set (`add`, `list`, `show`, `pause`, `resume`, `run`, `remove`, `doctor`), with replay safety and the launch bounds. | Cancel-versus-claim, replay after a crash, two holders, a stale ref and an exhausted budget each behave as recorded; **until `#1222` lands, only the owner or a local operator may issue a runtime mutation**. |
| **`RS1` One independent read** | Read-only route `review` over `URS-1`–`URS-3` as one artifact, before any cutover. | An independent `ACCEPT` or `HOLD` with numbered findings; a `HOLD` requires remediation. |
| **`URS-4` Cut over and delete** | One scoped role switched under a frozen handoff; then deletion of the producer it replaces. | One real clock observed in each approved venue; with the new producer disabled **nothing wakes**; rollback fences the new holder and hands the watermark back — never both producers. |

Authority, lifecycle, launch bounds and the firing/clearing/cancellation rules are stated once in [evidence/lifecycle-and-recovery.md](evidence/lifecycle-and-recovery.md), so this plan stays a plan.

## Interfaces and handoff

The consumed contracts are the workspace declaration and its validator (`otto/config.py`, `otto/runtime/schedules.py`, `otto/runtime/role_spec.py`), the pack contribution kinds (`otto/inventory.py`, `otto/pack_cli.py`), the controller's loop, fence and journal (`otto/controller/*`), the host-backend contract ([`otto/runtime/launch.py:918`](../../../otto/runtime/launch.py)) and the host profile (`otto-host-profile/1`, `launch.py:144,555-601`). Cross-pack ownership is explicit: **`P4-4`** owns the AWS provider port this pack consumes, **`P4-5b`** owns merging `otto schedule` and `otto schedules`, **`pluggable-cli-executors`** owns the CLI-executor contract, and the identity work behind **`#1222`** gates role-originated runtime mutations. Each card states the revision it read; the pack's trace is recorded in [inputs.md](inputs.md#source-identities) against `banodoco/otto@e29d23c` (the revision these amendments were re-read at) and `@93a263b` (the revision the records were first drafted at) — a line number is only true at the SHA it names.

The artifact produced is **one declarable role/clock surface, its refusal set, one extended host backend with a conformance suite, one durable runtime-command path, and a migration report** — plus the records and evidence that show each behaved as stated. A consumer workspace adopts by pinning an Otto that ships the declaration; **no consumer pin moves in this pack**.

## Completion

The outcome is observable when: a workspace declares a role with two check-ins and a reminder in its own `otto.toml` and `otto check` accepts it; a bad declaration is **refused with its file and field** and never becomes an empty export; the same declaration produces the same next slot whether it is read by the workspace, the reconciler or the controller; the role's clock fires **once** for one occurrence with one receipt, locally and on the AWS fixture, through the shared `HostBackend`; a third provider is added by changing nothing under `otto/`; and one scoped cutover is reversible by fencing the new holder and restoring the old producer's watermark.

The proof's limits are stated up front: detection latency is bounded by the source poll interval, an external state change after the last read means no design can guarantee zero process starts, and the pack proves its contract on fixtures plus **one** scoped role. A **negative case** is part of acceptance: with the replacement disabled, nothing wakes — the honest failure is a visible gap, not a silent launch. Registration grants no run, no spend and no authority.
