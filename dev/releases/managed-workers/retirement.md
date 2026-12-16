# When to retire a worker

[Project](../../projects/managed-worker-retirement/plan.md) · [Cards](../../projects/managed-worker-retirement/tasks.md) · [Lane](briefs/fleet-operations.md)

## Decisions

Observe each assignment attempt independently. Record the age and source of each observation. Compare controller heartbeats, current task and child state, log or checkpoint progress, tool activity, model usage, pending deliveries, provider status and the admission ledger. Missing telemetry is unknown. A repeated log line alone cannot keep a stuck machine alive indefinitely.

| Observation | Action | Stop authority |
| --- | --- | --- |
| Quiet parent with an active child, long tool, valid wait or scheduled wake | Preserve the worker until its authorized deadline. Show what it is waiting on. | None from silence. |
| Missed heartbeats plus stale progress over the configured interval | Mark suspect, withhold new assignments and probe the exact host and provider. Recover if fresh evidence arrives. | Suspicion alone never permits a kill. |
| Provider unavailable, partial list, unclear owner or conflicting generation | Mark unknown, preserve the capacity hold, retry with backoff and escalate by the cleanup deadline. | No speculative stop or reassignment. |
| Task finished, cancelled or confirmed idle beyond grace | Close intake for this attempt. Verify child exit, final log backup, receipts, pending effects and handover. Hold ordinary idle cleanup if backup fails. Recheck under the lifecycle lock. | A previously authorized ordinary drain for this exact resource. |
| Confirmed orphan, including a lost launch reply | Match the provider resource against durable launch intent and scoped ownership. Recover a valid assignment or drain after grace. Quarantine unmatched resources. | Only a verified owned resource under the orphan policy. |
| Lifetime reaches its warning threshold | Stop taking new work, checkpoint and begin a bounded drain. Allow time to stop in-flight jobs. | The launch policy sets the warning interval. |
| Absolute cancellation deadline arrives | The independent expiry handler rechecks identity and the latest deadline. Fence writes, record any missing work or ambiguous delivery, and stop the authorized disposable task even if its process is wedged. | Requires explicit cancellation terms at launch. A worker cannot extend its own deadline. |
| Provider confirms stopped | Persist readback, verify child and remote jobs, save observed durations and list retained resources. | Exit alone never releases task custody. |

## Operating contract

Use one durable operation identity per provider resource and generation. Store intent before the effect. On a lost response read the provider first. A stale cancellation cannot follow a new binding. A sweep on startup and a scheduled sweep compare the ledger against all inventory pages in both directions. Run the independent deadline handler outside the coordinator. Keep the hard deadline immutable for an attempt unless the authorized controller explicitly revises it with an audited version change.

For local tests, use a fake clock with a 30-second heartbeat, suspicion after three misses and no other progress, a 60-second sweep, a two-minute idle grace and a ten-minute cancellation deadline. These numbers accelerate testing. Select live thresholds from measured workload durations, shutdown latency and acceptable recovery loss.

Measure idle seconds, delay from eligibility to provider exit, peak concurrency, cleanup failures, false stops and unrecovered checkpoints. A failed cleanup stays visible until reconciled by the named owner. Keep resource identifiers and time intervals for [later accounting](issues.md). No billing reply is needed to stop or release confirmed capacity.
