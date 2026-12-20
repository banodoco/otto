# Evidence — Opus 5.5 architecture and Astra's formal sense-check

[Plan](../plan.md) · [Inputs](../inputs.md) · [Tasks](../tasks.md)

Two independent frontier checks judged this project's first draft, read-only, against `banodoco/otto@5f9bea9`. **Claude Opus 5.5** returned the local-machine and AWS EC2 architecture. **Codex GPT-6.3 Astra** then judged the folded draft as a formal sense-check and returned `HOLD` — three blocking findings and one non-blocking finding. Every finding is **adopted**; the design in [plan.md](../plan.md) is the folded result and no residue of the first draft survives.

For readability every request and reply is quoted verbatim inside a fenced block; the surrounding prose is the record of disposition.

## Check 1 — Claude Opus 5.5 (local-machine and AWS EC2 architecture)

**Route:** `aws/us.anthropic.claude-opus-5-5`, read-only architecture check. **Baseline:** `banodoco/otto@5f9bea9`. **Deliverable:** one host-agnostic controller design that runs unchanged on the owner's Mac or Linux host and on AWS EC2.

### Request, verbatim

```
You are Claude Opus 5.5. Design ONE new banodoco/otto project — "Otto Controller" (dev/projects/otto-controller/) — that turns a workspace's declared schedule into runs, on the owner's machine AND on AWS EC2, without a second engine and without credentials or machine bindings in git.

Inspect in /Users/peteromalley/Documents/Otto-Development/dispatch-1213/otto:
- otto/runtime/schedules.py (derive_slots, otto schedules verb), otto/runtime/supervisor.py (Supervisor.run_once, LaneRun), otto/runtime/lanes.py (acquire_flock, select_lanes)
- otto/adherence.py (C10 per-tick record), otto/hosts/schedule.py (plan_schedule), otto/hosts/linux_scheduler.py (systemd --user / cron), otto/hosts/base.py
- otto/runtime/launch.py (HostBackend, LocalBackend, ExecBackend, AwsEc2Backend, resolve_backend), otto/host_profile.py, otto/wake.py (WakeSeam.boot, stop_owned_instance, DurableAck)
- dev/projects/workspace-runtime-and-coordination/tasks.md (WR-1..WR-9), dev/projects/live-improvement-loop/chunks/C10..C12, dev/projects/aws-worker-environment/tasks.md (AW-2..AW-4), deploy/aws/
- guidance/operating-contract.md, guidance/workstreams/review.md

RETURN, in <=700 words:
1. The ONE loop: exact entry points, where due work is selected, and exactly which existing callable it feeds. No second supervisor, wake engine, scheduler registry or coordination store.
2. The local Mac path and the local Linux path: exact writer, exact backend, and the evidence that zero AWS SDK/account/credential is involved.
3. The AWS EC2 path: exact backend, the thin IaC surface, and the offline witness versus the live witness and its gate.
4. The authority boundary: precisely what a repository may declare and what must stay host-local.
5. A 6-8 card DAG with review stops, naming each card's exact paths and focused proof.
6. The placement, status and owner for an unallocated pack, plus the single biggest way the first draft of this idea could be wrong.
```

### Response, verbatim

```
**Claude Opus 5.5 — Otto Controller architecture, against banodoco/otto@5f9bea9.**

**1. The one loop.** Two verbs, one pass: `otto controller tick` is one idempotent pass; `otto controller run` is `tick` on a declared sleep plus jitter, so a slow pass and a fast pass converge on the same next-due computation and neither drifts. `tick` selects due work from the brief-derived slot table only — `derive_slots` (otto/runtime/schedules.py:207), reachable today as `otto schedules`, is the one producer of the {role, run, binding_id, generation, session, timezone, due_minutes, check_in, resource_policy} rows. There is no second registry: the loop normalizes nothing itself and holds no table of its own.

It then feeds each due lane into the supervisor the workspace already runs — `Supervisor.run_once` (otto/runtime/supervisor.py:165-235, and `_run_lane` at 245-267) — through the constructor's existing `launch` callback (otto/runtime/supervisor.py:134-146), which returns the observed `LaneRun`. The loop passes `running_by_lane`, `free_disk_gib`, `now` and `resume` exactly as any other caller does. It never calls a worker directly, never renders a brief itself and never writes a status document: `run_once` publishes the pass, runs the lanes, records the adherence ticks and returns the document. A pass that loses the writer lock returns `state: "locked"` and records a lock skip for every enabled lane — that is C10 invariant (a), already implemented (otto/runtime/supervisor.py:183-190).

Board-triggered wakes stay where they are: `WR-6`/`WR-7` add one adapter in otto/wake.py, and the wake's read order is already the invariant — verify the envelope, read the exact triggering comment, check the sender, read the SR-2 checkpoint and the board tail, and only then join the lease (`WakeSeam.boot`, otto/wake.py:934-953). Warm expiry is `WR-9`'s configurable window, not a controller feature.

**2. Local Mac and local Linux.** Same loop, different writer, both with zero AWS. On Linux, `otto/hosts/linux_scheduler.py` already installs a private, root-free, flock-wrapped `systemd --user` service+timer or a managed `# otto-sched:<slug>` crontab block, with one JSON manifest at mode 0600 and `Persistent=false` precisely so a woken host does not fire an overdue catch-up beside the controller. On macOS the same manifest contract needs a `launchd` writer — `resolve_backend("launchd", …)` is refused today, so this is genuinely new code, not a rename. Both run through the `Local` or `Exec` `HostBackend` (otto/runtime/launch.py:749, 851) chosen by `resolve_backend` (otto/runtime/launch.py:1037). The evidence is mechanical: the process's module list contains no AWS SDK, the environment carries no account or credential, and a test asserts that a local tick succeeds with every AWS variable unset.

**3. AWS EC2.** The identical loop with the `AwsEc2` `HostBackend` (otto/runtime/launch.py:909) and a thin `deploy/aws/controller/` tree that only describes the host: no image, driver, lease, reconciler or teardown logic — the AWS worker environment (AW-2..AW-4) already owns every one of those, and this project consumes AW-3's task-driver seam. Two witnesses: an offline, mocked-provider CI witness that drives the real adapter through an injected invoker with no `aws` process, account, credential or socket (the shape tests/aws/test_ec2_task_driver.py already proves), and a live witness on a bounded run. The live half is gated on the AWS `R` review landing AND a dated owner spend authorization — the operating contract is explicit that a plan, an inferred status or a relayed approval is not authority to execute.

**4. The authority boundary.** A repository may hold symbolic declarations only: lanes, briefs, `otto-schedule` fences and task text — the *what*. It may NOT hold a `controller.toml`, an instance id, an `owner_login`, a credential, a spend ceiling or a notifier secret — the *where*, *who* and *how much*. Those live in a host-local `~/.config/otto/controller.toml`, mode 0600, unknown keys fatal, with any authority key found in a git tree a hard refusal at load. This is the one rule that makes the same loop safe on a laptop and a rented host.

**5. The DAG.** CT-1 (X, —) config.py + store.py: the strict host-local schema and the durable ScheduleStore over `derive_slots` with crash-safe occurrence claims. CT-2 (S, CT-1, C10) loop.py: feed due lanes into `run_once` via the `LaneRun` callback, claim the occurrence before entry, and gate stopping on current lease + durable checkpoint acknowledgement + exclusive ownership, reconciling a lost reply. CT-3 (N, CT-1) intake.py + notify.py: the read-only GitHub-issue intake adapter, an adherence rollup and pluggable notifiers that never block a tick. RS1 (S, CT-2, CT-3) one independent round on that contract. CT-4 (N, RS1, WR-4) cli.py + the macOS launchd writer + the Linux integration, with a local Mac and Linux witness. CT-5 (X, RS1, AW-4) the AwsEc2 binding and thin IaC, with the mocked EC2 CI witness beside CT-4 and the live witness gated. RS2 (S, CT-4, CT-5) one round joining both witnesses. CT-6 (X, RS2) the owner-authorized dev cutover: 48h effect-free shadow against personal-relay, rollback drill, single-writer switch, then the owner lands the removal of relay/daemon.py, relay/scheduler.py and otto_tools/aws_tick.py. R (S, CT-6) strictly independent, read-only, evidence only.

**6. Placement.** Status: queued, Owner: Unassigned. Recommend the runtime-and-allocation lane (#590), with fleet-operations supplying the AWS capacity it already qualifies, recorded as an owner decision — the pack consumes WR-1/WR-4 and AW-2..AW-4 and should ride their owners.

**The biggest way the first draft is wrong:** it builds a *second* engine. A new supervisor loop, a new slot registry and a new wake path feel cleaner than threading a launch callback through the existing supervisor, and they silently fork the one thing that must stay single — the writer lock, the adherence record and the lease. If two engines can each decide a lane is due, a duplicate (lane, window) record is one bug away and C10 reads RED for a reason nobody can reproduce. Thread the existing seams; add nothing that can decide on its own.
```

### Architecture as adopted

| # | Opus call | Where it lands | Disposition |
| --- | --- | --- | --- |
| O1 | Two verbs over one pass: `otto controller tick` is one idempotent pass, `otto controller run` is `tick` on a declared sleep plus jitter | [plan.md](../plan.md) §Outcome and scope 1; [tasks.md](../tasks.md) CT-2, CT-4 | **Adopted.** CT-2 owns the pass; CT-4 owns the verbs. |
| O2 | Due work comes only from `derive_slots`; zero second registry | CT-1 (`store.py` consumes the table), CT-2 | **Adopted.** The store consumes `derive_slots` and holds no table of its own. |
| O3 | Feed each due lane into `Supervisor.run_once` through its existing `launch` callback returning `LaneRun`; never render a brief, write a status document or call a worker directly | CT-2 | **Adopted.** `run_once` remains the only publisher and recorder. |
| O4 | Board wakes stay `WR-6`/`WR-7`; warm expiry stays `WR-9` | CT-2 scope and non-goals | **Adopted.** Neither is rebuilt here. |
| O5 | Linux writer is the existing root-free `systemd --user`/`cron` scheduler; macOS needs a real `launchd` writer because `resolve_backend("launchd", …)` is refused today | CT-4 | **Adopted.** CT-4 names `launchd` as new code, not a rename. |
| O6 | Local path proves zero AWS by module list and environment, not by comment | CT-4 focused proof | **Adopted.** The witness asserts it mechanically. |
| O7 | EC2 is the same loop with the `AwsEc2` backend and a thin IaC tree that describes only the host | CT-5 | **Adopted.** Image, driver, lease, reconciler and teardown stay with AW-2–AW-4. |
| O8 | Offline mocked-provider witness in CI; live witness gated on the AWS `R` review and a dated owner spend authorization | CT-5, `CT-D4` | **Adopted.** The gate is stated in the card, not assumed. |
| O9 | Repository holds symbolic declarations only; authority and machine bindings host-local at 0600 with unknown keys fatal, authority keys in git refused at load | CT-1, `CT-D2` | **Adopted**, and hardened further by Astra B3. |
| O10 | The nine-row DAG and the review stops | [tasks.md](../tasks.md) | **Adopted.** `RS1` after CT-2/CT-3, `RS2` after CT-4/CT-5, `R` after CT-6. |
| O11 | Status `queued`, Owner `Unassigned`, recommend the `runtime-and-allocation` lane with fleet-operations supplying AWS | [inputs.md](../inputs.md#owner-decisions) `CT-D1` | **Adopted as a recommendation only.** No lane relation is added by this pack. |
| O12 | The first draft's real failure mode is a second engine, one bug away from a duplicate `(lane, window)` record | Astra B1 and B2; CT-2 | **Adopted.** Any second decider is refused by the card's scope line. |

## Check 2 — Codex GPT-6.3 Astra (formal sense-check)

**Route:** `plan_judgment` (Astra, read-only, independent). **Baseline:** the Opus-folded draft at `banodoco/otto@5f9bea9`. **Verdict:** `HOLD` — three blocking findings, one non-blocking finding.

### Request, verbatim

```
You are GPT-6.3 Astra sense-checking a proposed new banodoco/otto project: "Otto Controller" (dev/projects/otto-controller/), after folding in Claude Opus 5.5's local-machine + AWS EC2 architecture. Read-only. Baseline banodoco/otto@5f9bea9.

THE FOLDED PROPOSAL
1. One loop: `otto controller tick` (one idempotent pass) and `otto controller run` (tick on sleep + jitter) select due work from derive_slots (otto/runtime/schedules.py:207) and feed due lanes into the existing Supervisor.run_once (otto/runtime/supervisor.py:165-235,245-267) via its launch callback returning observed LaneRun results.
2. Each scheduled occurrence is durably claimed before entry, so overlapping passes record lock skips and never trigger duplicate C10 windows (otto/adherence.py:420-422).
3. Board-triggered wakes reuse WR-6/WR-7 (WakeSeam.boot requires a trusted triggering comment, otto/wake.py:934-953); warm expiry reuses WR-9. Stopping a host never triggers on idle alone — it requires a current lease, a durable checkpoint acknowledgement and exclusive ownership (otto/wake.py:689-703,975-978), reconciling lost replies.
4. Local Mac (launchd writer) and Linux (otto/hosts/linux_scheduler.py systemd --user / cron) run with Local / Exec HostBackend and zero AWS SDK, account or credentials.
5. AWS EC2 runs the same loop via AwsEc2 HostBackend + AW-4 + thin deploy/aws/controller/.
6. Repos (otto-hub, workspaces) hold only symbolic declarations (lanes, briefs, otto-schedule fences) — controller.toml, instance IDs, owner_login, credentials, spend ceilings and notifier secrets are host-local only.
7. CT-3: read-only GitHub-issue intake adapter, adherence rollup beacon, pluggable notifiers (stdout, desktop, webhook) where a failing notifier never blocks a tick.
8. DAG: CT-1 → CT-2 ∥ CT-3 → RS1 → CT-4 ∥ CT-5 → RS2 → CT-6 → R, Status: queued, Owner: Unassigned.

RETURN <=450 WORDS: Verdict ACCEPT or HOLD; a numbered list of findings, each labelled BLOCKING or NON-BLOCKING, each citing exact files/lines in banodoco/otto; and for each, the smallest fix. Answer 3 blocking + 1 non-blocking.
```

### Response, verbatim

```
**Verdict: HOLD** — three blocking findings. The architecture is right; the draft is still loose in three places where looseness is expensive. Reviewed banodoco/otto@5f9bea9.

**1. BLOCKING — one engine, proved by construction, not by intention.** The draft says "no second engine" and then keeps a supervisor loop of its own that decides what is due and calls a worker. It must instead select from `derive_slots` (otto/runtime/schedules.py:207) and feed each due lane into `Supervisor.run_once` (otto/runtime/supervisor.py:165-235) through the constructor's existing `launch` callback (otto/runtime/supervisor.py:134-146), returning the `LaneRun` the supervisor already reads (otto/runtime/supervisor.py:245-267). Nothing in the controller may render a brief, publish a status document, hold a slot registry or walk a board. Board wakes stay WR-6/WR-7 behind `WakeSeam.boot`'s read order (otto/wake.py:934-953) and warm expiry stays WR-9. Smallest fix: delete the loop's own registry and decider; keep one pass, one callback, one publisher.

**2. BLOCKING — claim before entry, or C10 reads RED.** "Durably claim each occurrence before entry" is not optional decoration. If the claim happens after the supervisor is entered, or if a replay is not idempotent on the claim, two passes can each launch and each write a tick, and the duplicate `(lane, window)` is exactly what otto/adherence.py:420-422 reports as RED — with no reproducible cause. The claim must be taken and read back before the pass joins `run_once`, an overlapping pass must be recorded as a lock skip (otto/runtime/lanes.py:118 `acquire_flock`, and the `locked` record at otto/runtime/supervisor.py:183-190), and a replay of a finished occurrence must launch nothing while still returning the same observed result. Smallest fix: one claimed-occurrence record per (lane, window), taken before entry, with the focused proof stating "replay yields exactly one launch and exactly one adherence record".

**3. BLOCKING — the authority boundary must be enforced by the loader, not by the reviewer.** Item 6 is stated as a convention and nothing rejects a violation. As long as a repository *can* carry `controller.toml`, an instance id, an `owner_login`, a spend ceiling or a notifier secret, one will. The load must refuse any authority key found in a git tree as a hard error, and the host-local `~/.config/otto/controller.toml` must be mode 0600 with unknown keys fatal. Related: name the one board authority precisely. CT-3's intake must be a **read-only GitHub-issue adapter** that verifies the GitHub API actor equals the host-local `owner_login` and that the repository is in the host allowlist — it is NOT otto/broker.py, which owns pull-request and branch custody (C12). A comment's claimed author is data, never identity. Smallest fix: loader-level refusal plus one named read-only adapter; no write path in the controller at all.

**4. NON-BLOCKING — settle the graph and the stops.** Nine ordered rows, not a prose list: CT-1 → CT-2 ∥ CT-3 → RS1 → CT-4 ∥ CT-5 → RS2 → CT-6 → R, with CT-2 depending on C10, CT-4 on WR-4 and CT-5 on AW-4. Record the stops as RS1, RS2 and R with no counted rounds (a consumed stop carries its own canonical linked entry), and gate the live AWS witness on the AWS R review plus the owner's spend authorization rather than leaving it "later". Also state plainly that a plan authorizes no run. Smallest fix: publish the table and the stops; nothing else changes.
```

### Findings and dispositions

| # | Blocking | Where | Smallest fix | Disposition |
| --- | --- | --- | --- | --- |
| A1 | **yes** | the loop's own decider and registry ([`otto/runtime/schedules.py`](../../../../otto/runtime/schedules.py), [`otto/runtime/supervisor.py`](../../../../otto/runtime/supervisor.py), [`otto/wake.py`](../../../../otto/wake.py)) | Select from `derive_slots` and feed each due lane into `Supervisor.run_once` through its existing `launch` callback returning `LaneRun`; render no brief, publish no status document, hold no registry; board wakes stay `WR-6`/`WR-7` behind `WakeSeam.boot` and warm expiry stays `WR-9` | **Adopted.** [tasks.md](../tasks.md) CT-2's scope says "consumes `Supervisor.run_once`, the slot table and the wake seam; no second supervisor, wake engine or registry", and [plan.md](../plan.md) §Outcome and scope 1 names the callback as the only join. |
| A2 | **yes** | occurrence claim versus the adherence record ([`otto/adherence.py`](../../../../otto/adherence.py), [`otto/runtime/lanes.py`](../../../../otto/runtime/lanes.py), [`otto/runtime/supervisor.py`](../../../../otto/runtime/supervisor.py)) | Take and read back one claimed-occurrence record per `(lane, window)` before the pass joins `run_once`; record an overlapping pass as a lock skip; make a replay launch nothing while returning the same observed result | **Adopted.** CT-2's focused proof states "two passes over one occurrence produce exactly one launch and exactly one adherence record, with the second recorded as a lock skip" and "a replay of a finished occurrence launches nothing"; CT-1 owns the crash-safe claim. |
| A3 | **yes** | authority boundary as convention rather than enforced load; CT-3's intake identity ([`otto/broker.py`](../../../../otto/broker.py), [`otto/wake.py`](../../../../otto/wake.py)) | Refuse any authority key found in a git tree at load; host-local `~/.config/otto/controller.toml` at mode `0600` with unknown keys fatal; name CT-3's one board authority as a read-only GitHub-issue adapter verifying the API actor equals the host-local `owner_login` and the repository is in the host allowlist, never `otto/broker.py` | **Adopted.** CT-1's proof refuses a committed `controller.toml` or authority key and an unknown host-local key by name and line; CT-3 is read-only with "no broker path and no write"; CT-D2 records the boundary as a decision, and [inputs.md](../inputs.md#source-identities) lists the host-local facts that never enter git. |
| A4 | no | graph, stops and the live-witness gate ([`scripts/review-stops.toml`](../../../../scripts/review-stops.toml), [tasks.md](../tasks.md)) | Publish nine ordered rows `CT-1 → CT-2 ∥ CT-3 → RS1 → CT-4 ∥ CT-5 → RS2 → CT-6 → R` that name the external prerequisites `C10`, `WR-4` and `AW-4`; record `RS1`/`RS2`/`R` with no counted rounds; gate the live AWS witness on the AWS `R` review plus the owner's spend authorization; state that a plan authorizes no run | **Adopted.** The table is published; the pack's task contract admits only in-project IDs in the `Depends on` cell, so each external prerequisite is named inside its card (CT-2 waits on `C10`, CT-4 on `WR-4`, CT-5 on `AW-4`) and in [plan.md](../plan.md) §Sequence and readiness. The stops are recorded uncounted and the pack is declared exempt until the owner sets the allowance (`CT-D3`); CT-5 states the live-witness gate and `CT-D4` records it; §Run start and §Sequence and readiness both say a plan authorizes no run. |

## Convergence

Opus supplied the architecture — the two verbs over one pass, the callback into `Supervisor.run_once` as the only join, the split local writer, the thin EC2 binding, the host-local authority rule, and the warning that the first draft's real failure mode is a second engine. Astra supplied the three enforcements that turn that architecture from an intention into a property: the engine must be one *by construction* (A1), the occurrence claim must precede entry or the adherence record reads `RED` for an unreproducible reason (A2), and the authority boundary must be refused by the loader rather than trusted to reviewers, with CT-3's one board authority named as a read-only issue adapter and kept clear of `C12`'s pull-request custody (A3). Astra's non-blocking finding settled the graph, the stops and the live-witness gate (A4).

All four findings are adopted and nothing from the first draft survives: [plan.md](../plan.md) is the folded design, [tasks.md](../tasks.md) the nine ordered rows, and the decisions that still need the owner are in [inputs.md](../inputs.md#owner-decisions).
