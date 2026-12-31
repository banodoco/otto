# Observe Astrid dispatch from a supervisor pass

Run this observer on the assigned host independently of the dispatch timers.
Use a clean observer checkout at current Astrid main with its pinned Python
environment, the actual dispatcher checkout and shared state directory, and
the host's actual permit and schedule configuration. The schedule input uses
Otto Controller's schedules JSON with one explicit Boolean enabled flag per
selected schedule. Use a separate native schedule ID when the host assigns a
different timer to native X or S work.

Astrid's board-backed readiness reader supplies the eligible frontier before
capacity and transport shortlist allocation. The observer follows the lane's
active authority, the explicit and grant-ready card grants, existing board
holders, local attempt receipts, native take deadlines, time bounds on the
permit, and checkout status. It reads a missing first-pass state directory only
when its parent is present on the assigned host. A source failure emits an
incomplete snapshot. Launch, recovery, permit renewal and receipt changes remain
with the dispatcher.

The run ID identifies the same dispatch run across retries and permit renewal.
The initial start allowance applies from the first observed eligibility unless
Astrid already has a dated native take deadline. The recorder preserves the
original expectation on repeated observations. Use the managed run from pulse-reviews.toml and the lane’s accountable
orchestrator. The carried board run r18-steerable-motion routes mailbox
messages. The release-19 review assignment is steerable-motion-orchestrator
on #4869. The task worker board is #4871. The dispatcher permit names
steerable-motion-deployer.

Create an operator-owned mode 0700 directory outside the checkouts for the observation
recorder. In that directory put source.json with the resolved workspace path,
authorized independent verifier and path to the execution report it produces.

    {
      "workspace": "/srv/astrid-observer",
      "verifier": "astrid-execution-monitor",
      "execution": "/var/lib/otto-verifier/astrid-execution.json"
    }

Run the observer with Astrid's Python, and the recorder with the Otto build
that contains the dispatch expectations command.

    export OTTO_PULSE_EXPECTED_DIR=/var/lib/otto-expected/astrid
    /srv/astrid-observer/.venv/bin/python examples/dispatch-observer/astrid.py \
      --astrid-checkout /srv/astrid-observer \
      --dispatch-checkout /srv/astrid-dispatch \
      --state-dir /srv/astrid-state/dispatch \
      --permit /srv/astrid-state/steerable-motion-permit.json \
      --schedules /srv/astrid-state/controller-schedules.json \
      --schedule-id sm-lane-dispatch \
      --native-schedule-id sm-native-parent \
      --lane steerable-motion --run release-19 \
      --dispatcher steerable-motion-orchestrator \
      --start-within 600 --valid-for 300 > "$PRIVATE_PASS"

The observer outputs one JSON snapshot. The independent execution verifier
provides start and progress for the same task, run, repository and holder.
A dispatch reservation, acknowledgement or handoff receipt alone supplies
none of that verification.

## Sample execution independently, then record

After collecting eligibility, sample the actual workers and task outcomes.
The independent monitor must cover the inventory timestamp. Bind its file
in source.json and atomically replace it only after a complete sample.
It must live outside the checkout, be root or operator owned and protected
from the dispatcher, workers and other writers. The host operator is the
trust boundary. This interface cannot authenticate a shared OS identity.
Keep the observer, recorder and independent exporter in their own trusted
contexts. A worker-controlled feed is unsuitable.

To report the dispatcher host's worker tooling beside the dispatch inventory, add
`--controller-status /path/to/status.json` (the controller's published status,
at most 15 minutes old), optionally `--controller-schedule NAME` (default
`--schedule-id`) and `--host-state running|unreachable|stopped|unknown` (your own reading
of that host; left out, it is `unknown` and never assumed running). The snapshot then carries a `host` observation with the
controller's `tool_readiness` for that schedule exactly as published. An
unreadable or stale status omits `host`; the recorder then keeps a tooling
failure it already holds, and only a strictly newer, fresh `ready` record for the
same host clears it.

One example of the export schema follows. Times and evidence below are
synthetic. Use references the observer verified for that specific attempt.
A wake, claim, new ETA, release, progress on a sibling or exit zero alone
does not qualify.

    {
      "complete": true,
      "through": "2026-12-29T20:20:00Z",
      "events": [
        {
          "expectation_id": "steerable-motion/142/R1.12",
          "scope": "task:142/R1.12", "run": "release-19",
          "repo": "banodoco/astrid-dev", "binding": "steerable-motion-142-R1.12-2",
          "kind": "start", "observed_at": "2026-12-29T20:12:20Z",
          "ref": "fixture:holder-2/observed-worker-start"
        },
        {
          "expectation_id": "steerable-motion/142/R1.12",
          "scope": "task:142/R1.12", "run": "release-19",
          "repo": "banodoco/astrid-dev", "binding": "steerable-motion-142-R1.12-2",
          "kind": "progress", "observed_at": "2026-12-29T20:18:00Z",
          "ref": "fixture:holder-2/task-specific-result"
        }
      ]
    }

A same-holder retry appends :recovery:N to its binding. The obligation ID
survives that retry. Use a fresh ID for a genuinely new occurrence after
verified recovery. An empty events list on a complete export means no
execution observed. Unavailable, stale or partial exports mean unknown.

    python3 -m otto.dispatch_expectations record --root /srv/astrid-observer < "$PRIVATE_PASS"

For several lanes in the same workspace, submit one JSON array containing a
snapshot from every enrolled lane at the same tick, after sampling execution
through the latest inventory time. Include an incomplete snapshot on read
failure. The recorder accepts one chronological transaction per tick.
It retains overdue items across omitted cards and records the first miss.
An already active worker without a reliable original deadline updates a
known obligation only. Historical reads use the last record at the cutoff.
Monitor the private database size and preserve history during backup.
A report larger than 8 MiB is refused. No telemetry leaves this host.

## Check the consumer

Set the same OTTO_PULSE_EXPECTED_DIR for Pulse on the observer workspace.
Inspect `otto pulse --full`, the managed slot and the direct supervisor's
`--reviews pending`. A separately provisioned supervisor must receive the
same verified snapshot in its own protected source. GitHub STATUS alone
does not replicate execution evidence. With no enrollment the extra read
is disabled. A configured source that cannot be read reports unknown.
Do not declare rollout until the execution exporter, current bindings,
independent schedule and supervisor readback have been verified on the host.

Run the offline checks from Otto's root with
`PYTHONPATH=tests python3 -m unittest test_dispatch_observer_astrid test_dispatch_expectations test_pulse_expected test_pulse_expected_integration`.

If the supervisor has the exact most recent detached pass log and its
schedule identity, supply `--latest-pass FILE --pass-schedule-id ID`.
Only a fresh, matching lane log with a structured admission-busy result
can explain the first named card without a holder on that schedule.
Keep the obligation open if that diagnostic expires. Never select a log
by lane name alone when multiple transports share the directory.

## Read a guarded native attempt

Use `--include-attempts` only with an operator-authorized checkout that
provides Astrid's `task_dispatch.observe_attempt`. The optional
`native_attempts` batch contains redacted observations and their SHA-256
digests. The expected-work recorder consumes the ordinary inventory. It
does not authenticate or publish this batch. Keep the batch separately
in the operator's checked observation store. No attempt data travels
through a worker comment.

An absent inspector, incomplete board walk, ambiguous operation, missing
generation or changed receipt leaves the batch unavailable or incomplete.
This cannot remove an eligible task from the ordinary inventory. A recorded
native terminal exit can show a failure before the worker posts anything.
An answer alone cannot establish task progress.

A trusted reader resolves the current binding, original duty, immutable
reference and digest independently. It calls
`otto.pulse_review_dispatch.resolve_attempt_export` for each registered
source before returning rows to Pulse. Missing bytes, a stale registration
or a mismatched digest must remain a coverage gap. Keep independent custody
and execution observations separate. The offline compatibility check uses
[the same synthetic exit](../../tests/fixtures/pulse_recovery/native-exit-v1.json)
as Astrid. It grants no authority to recover or start a worker.
