# Otto Controller

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-project-otto-controller; sources: release, lane and project records. Do not edit. -->
[Strategy](../../strategy.md) · No lane declared
<!-- block:delivery-links:end -->

**Project:** Otto Controller

**Goal:**
- One controller loop, entered as `otto controller tick` (one idempotent pass) or `otto controller run` (`tick` on a declared sleep plus jitter), selects the due work from the brief-derived slot table and feeds the due lanes into the supervisor the workspace already runs. The same loop runs on the owner's local Mac or Linux host and on AWS EC2, with no forked path and no second engine.
- A repository holds only symbolic declarations — lanes, briefs, `otto-schedule` fences. Every machine binding, account name, login, credential, ceiling and notifier secret stays in a host-local file outside git.

**Status:** queued

**Owner:** Unassigned

**Estimate:** TBD — size CT-1 and CT-2 first, then re-estimate from their measured floor. CT-2 and CT-5 carry the ordering and provider risk, so their floor is the honest one.

**Waiting on:** A lane allocation and the owner's decisions CT-D1 to CT-D5 in [inputs.md](inputs.md#owner-decisions). A lane brief must record the holder before any card starts. Recording this plan authorizes no implementation.

## Outcome and scope

Deliver one host-agnostic controller loop for Otto, owned by Otto dev, that turns the schedule the workspace already declares into runs, and does so identically on a laptop and on a rented host.

1. **One host-agnostic loop (CT-2).** `otto controller tick` is one idempotent pass and `otto controller run` is `tick` on a sleep plus jitter. Due work is selected from `derive_slots` ([`otto/runtime/schedules.py`](../../../otto/runtime/schedules.py), the HB-3 slot table, zero second registry) and each due lane is fed into the existing `Supervisor.run_once` ([`otto/runtime/supervisor.py`](../../../otto/runtime/supervisor.py)) through its `launch` callback, which returns the observed `LaneRun` the supervisor already reads. Board-triggered wakes reuse `WR-6`/`WR-7` ([`otto/wake.py`](../../../otto/wake.py) `WakeSeam.boot`) and warm expiry reuses `WR-9`. One pass carries one strict stage sequence — `IDLE → STARTING → WAIT_SSM → DISPATCHING → RUNNING → DRAINING → ACKED`, each stage read back from disk, with any failure entering `RETRY_WAIT` to reconcile — and every host kind maps the transport-wait stage onto its own mechanism, so a herd of interrupts arriving during a boot costs one boot and drops nothing. No second supervisor, wake engine, scheduler or registry is built.
2. **A durable occurrence claim (CT-2).** Every scheduled occurrence is claimed durably before the loop enters, so an overlapping pass records a lock skip (`otto/runtime/lanes.py::acquire_flock`) instead of launching a second run, and a replay of one occurrence yields exactly one launch and exactly one adherence record. A duplicate `(lane, window)` reads `RED` today ([`otto/adherence.py`](../../../otto/adherence.py)); the claim is what keeps it unrepresentable.
3. **Safe stop gating (CT-2).** Stopping a host never happens on idleness alone. It requires a current lease, a durable checkpoint acknowledgement and exclusive ownership, through the existing `stop_owned_instance` path ([`otto/wake.py`](../../../otto/wake.py)), and a lost stop reply is reconciled rather than re-sent or reported as clean.
4. **A strict host-local authority boundary (CT-1, CT-3).** Repositories hold symbolic declarations only — lanes, briefs, schedule fences, task text. The controller's authority and machine bindings live in a host-local `~/.config/otto/controller.toml` at mode `0600` with unknown keys fatal. Any authority key found in git is a hard refusal at load, not a warning. The one board authority is a read-only GitHub-issue intake adapter that verifies the GitHub API actor equals the host-local `owner_login` and that the repository is in the host's allowlist; pull-request and branch custody stays where it already is (`C12`, [`otto/broker.py`](../../../otto/broker.py)). Intake makes one ETag-conditional read per repository (`GET /repos/<owner>/<repo>/issues/comments?since=`), one poll per repository per minute, and fans the new comments out locally to the subscribed roles, so a hundred boards on a handful of repositories cost the reads of one; jitter is added and `Retry-After` is obeyed. What it reads lands in one durable SQLite WAL inbox keyed `(repo, issue, comment_id)` whose **ingestion cursor** and **delivery ACK** are separate columns, so a re-read never re-delivers and an unacknowledged message is never lost — a store that stays correct on Linux and EC2, on a Mac that slept or was App-Napped mid-write, and on Windows, where a POSIX `flock` and an atomic JSON rename are not safe primitives.
5. **Local and AWS are the same loop, not two (CT-4, CT-5).** A local Mac or Linux host runs the loop with the `Local` or `Exec` host backend ([`otto/runtime/launch.py`](../../../otto/runtime/launch.py)) and zero AWS SDK, account or credentials: macOS through a `launchd` writer beside the existing Linux `systemd --user`/`cron` writer ([`otto/hosts/linux_scheduler.py`](../../../otto/hosts/linux_scheduler.py)). AWS EC2 runs the same loop through the `AwsEc2` backend plus a thin `deploy/aws/controller/` tree, and the live witness is gated on the AWS `R` review landing and the owner's dated spend authorization ([operating contract](../../../guidance/operating-contract.md)).
6. **A cutover that can be reversed (CT-6).** After all three witnesses are reviewed, one owner-authorized dev cutover runs a 48-hour effect-free shadow comparing the slots the controller fires against the slots `personal-relay` fires today, drills the rollback, then switches the single writer and lets the owner land the removal of the replaced relay pieces.
7. **One sender-facing delivery state and one interrupt rule (CT-7).** The sender sees a recipient state derived at read time — `LIVE_INTERRUPT`, `SCHEDULED_CHECKIN`, `STOPPED_WAKEABLE`, `PAUSED`/`UNSCHEDULED`, `COMPLETED`/`ARCHIVED` — from the intent git already declares plus the controller's liveness observation and its `@age`, and an unavailable read degrades to `UNKNOWN` rather than guessing. Urgency is derived from the envelope's `type:`, never chosen by the sender: `DECISION`, `REQUEST`, `TOOL-FAULT` and `BLOCKED` interrupt, while `STATUS`, `CLAIM`, `RECEIPT`, `NOTE` and any `to: all` check in; `--no-wake` is always available and `--interrupt` requires `--reason` and a rate limit. Three refusals make a retry loop unrepresentable: a `PAUSED` recipient's interrupt reroutes once to the accountable Lead as `rerouted-from: <role>` with exit 0 and `status: rerouted`, a `COMPLETED` recipient is never woken and is answered with one copy-paste command for its successor or a non-waking `retro` thread, and a `STOPPED` recipient holds a check-in as FYI without booting the host.

**Out of scope (owned elsewhere, do not absorb):**

- The supervisor, the slot table and the adherence record stay with the live improvement loop ([`C10`](../live-improvement-loop/chunks/C10-fail-loud-adherence-invariants.md)) and the boards and hosts work. This project consumes them.
- The workspace repository/runtime declaration and schedule consumption stay with [Workspace runtime and coordination](../workspace-runtime-and-coordination/tasks.md) (`WR-1`, `WR-4`); this project consumes them.
- Pull-request and branch custody stays with [`C12`](../live-improvement-loop/chunks/C12-server-side-broker-custody-and-leases.md) in [`otto/broker.py`](../../../otto/broker.py).
- The AWS worker runtime — image, task-driver seam, leases, reconciler, teardown — stays with the [AWS worker environment](../aws-worker-environment/tasks.md) (`AW-2`–`AW-4`) and the [fleet operations lane](../../releases/managed-workers/briefs/fleet-operations.md).
- The polled read, its `since` window and the board envelope stay with the optional [`integrations/issue-channel`](../../../integrations/issue-channel/README.md) transport, and the outstanding-mail view stays with [Organisational communication](../organisational-communication/plan.md) (`OC-3`, [`otto/correspondence.py`](../../../otto/correspondence.py)). This project reads both and owns neither.
- No new dependency, no second ledger or message bus, and no change to a consumer's pin.

## Store contract and invariants

**CT-3's SQLite WAL inbox is a disposable read and dedupe cache, never the truth.** GitHub comments and their links remain the sole record; the inbox keeps only what a reader can rebuild — read cursors, `since`/ETag watermarks, occurrence claims and delivery dedupe — so deleting the database loses only speed. A mid-run delete-and-rebuild must lose no ask and no resolution: the next pass re-derives every row from the repository comments it was derived from, and any fact that would not survive the delete is a Git fact instead.

## Existing work and decision

Reuse is the whole design. The pieces exist and are proven in-repo: the brief-derived slot table and its `otto schedules` verb; the single-writer supervisor with its writer lock, circuit breaker and per-tick adherence record; the host-backend plug with `Local`, `Exec` and `AwsEc2` implementations; the Linux durable scheduler with `systemd --user` and `cron`; and the wake seam whose boot order verifies the envelope and the trusted triggering comment before it joins a lease, with a stop that refuses without a durable acknowledgement and exclusive ownership.

What is missing is the join between them: nothing today turns the declared schedule into runs on a host the owner actually leaves running, and the only such logic lives outside the package in `personal-relay` (`relay/daemon.py`, `relay/scheduler.py`, `otto_tools/aws_tick.py`), which is a second home for one idea. This project adds the join in the package and retires the copy.

The first draft of this project was sense-checked by Claude Opus 5.5 (architecture) and Codex GPT-6.3 Astra (formal check), both read-only, against `banodoco/otto@5f9bea9`. Opus returned the local-machine plus EC2 architecture; Astra returned `HOLD` with three blocking findings and one non-blocking finding. Every finding is adopted; the smallest sound approach is the folded one, and the alternatives Astra rejected (a second supervisor, a repo-declared `controller.toml`, and a write-capable broker path for intake) are recorded with their reasons in [inputs.md](inputs.md#planning-evidence) and in the [sense-check record](evidence/sense-check-opus-astra.md). A later read-only round folded two more contracts into the same cards: Claude Opus 5.5 on the sender-facing delivery states and the interrupt-versus-check-in rule, which is CT-7, and Codex GPT-6.3 Astra on the per-repository poller, the durable inbox and the cold-boot stage sequence, which harden CT-3 and CT-2. Both are recorded with their reasons in [inputs.md](inputs.md#planning-evidence).

## Sequence and readiness

`CT-1 → CT-2 ∥ CT-3 → RS1 → CT-4 ∥ CT-5 ∥ CT-7 → RS2 → CT-6 → R`. The critical path is CT-1 → CT-2 → RS1 → CT-5 → RS2 → CT-6 → R; CT-3 runs beside CT-2 after CT-1, and CT-4, CT-5 and CT-7 run beside one another after RS1, all three feeding RS2. See the [cards and checks](tasks.md).

Real constraints: CT-2 consumes `C10`; CT-4 consumes `WR-4`; CT-5 consumes `AW-4` and its live half waits on the AWS `R` review. The live AWS witness additionally needs the owner's dated spend authorization, because the operating contract makes a plan, an inferred status and a relayed approval no authority to execute. CT-6 needs an owner-recorded cutover authorization and a rehearsed rollback. Recording this plan authorizes no run.

## Interfaces and handoff

**Consumes:** the brief-derived slot table (`derive_slots`, the `otto schedules` verb); `Supervisor.run_once` and its `launch` callback contract returning `LaneRun`; the adherence record contract; the host-backend plug (`Local`, `Exec`, `AwsEc2`) and the host profile; the Linux durable-scheduler manifest contract; the wake seam's boot, lease and stop contract; `WR-1`/`WR-4`'s declarations; the optional issue transport's `since`-windowed comments read and its `to:`/`type:` envelope ([`integrations/issue-channel`](../../../integrations/issue-channel/README.md)); the host vocabulary that already names capabilities and liveness ([`otto/hosts/base.py`](../../../otto/hosts/base.py)); and the read-only outstanding-mail view ([`otto/correspondence.py`](../../../otto/correspondence.py), `OC-3`).

**Produces:** `otto/controller/config.py` and `otto/controller/store.py` (CT-1); `otto/controller/loop.py` (CT-2); `otto/controller/intake.py`, `otto/controller/inbox.py` and `otto/controller/notify.py` (CT-3); the `otto controller run|tick|install` verbs with a macOS `launchd` writer beside the Linux writer (CT-4); an `AwsEc2` controller binding with a thin `deploy/aws/controller/` tree (CT-5); `otto/controller/delivery.py` with the one `send` verb it adds to that CLI (CT-7); and a recorded dev cutover with its shadow comparison, rollback drill and the owner-landed removal of the superseded relay pieces (CT-6).

The next consumer is any workspace that wants its declared schedule to run somewhere other than the owner's open terminal. A workspace that declares nothing keeps today's behaviour and selects nothing.

## Completion

- A host runs `otto controller tick` twice over one occurrence and produces exactly one launch and exactly one adherence record; an overlapping pass records a lock skip and launches nothing; a host is never stopped without a current lease, a durable checkpoint acknowledgement and exclusive ownership, and a lost stop reply is reconciled.
- The same loop passes on a local Mac or Linux host with zero AWS environment, import or credential, and on EC2 through the `AwsEc2` binding behind a thin IaC tree. The offline EC2 witness is a mocked provider, not a live account.
- The load refuses a `controller.toml` (or any authority key) found in git, and refuses an unknown key in the host-local file.
- The cutover shadow shows zero slot divergence over 48 hours, the rollback drill returns the previous writer, and the owner lands the removal of `relay/daemon.py`, `relay/scheduler.py` and `otto_tools/aws_tick.py`.
- One repository is read once per minute and an unchanged read re-delivers nothing, so a hundred boards on a handful of repositories cost the reads of one; a comment read twice is delivered once, and a comment never acknowledged is still there after a kill.
- The five recipient states are derived from declared intent and a liveness observation, an unavailable read produces `UNKNOWN`, and a `PAUSED`, `COMPLETED` or `STOPPED` recipient is never woken into a retry loop.
- Limits: the local witness is the owner's own machines; the live AWS witness is a bounded, owner-authorized run, not a standing deployment; and every consumer pin moves only by that consumer owner's decision.
