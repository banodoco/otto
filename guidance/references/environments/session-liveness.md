---
description: Recognize the host-specific wake and urgency mechanisms used by coordination.
---

# Session liveness mechanics

Use these mechanisms only through the actual supported host and the [check-in procedure](../../workstreams/check-in.md#prove-resume). A Claude cloud session also keeps a keep-awake loop; `send_message` is a Claude-to-Claude doorbell for what cannot wait until the next check-in. ChatGPT sessions post BLOCKED instead. Separate Codex Cloud sessions have the [mailbox and wake limits](../../workstreams/boards.md#check-ins-and-liveness); a comment or timer alone does not wake them. A verified capability is required, not just a tool name.

## Scheduled check-ins

The master document owns cadence and the one-line scheduled pointer. Use one session-scoped recurring task per depth; never copy scheduler state between machines. Prove a one-off wake and observe the first scheduled run before relying on recurrence.

### Claude Code

Use `/loop 1h <one-line pointer>` when the minute does not matter. For exact minutes, use `CronCreate` with a five-field cron: `52 * * * *` for one slot or `2,32 * * * *` for two. Prove the wake with `in 1 minute, confirm the scheduler for <sign-off>` and observe it.

Recurring tasks fire only while the session is running and idle, may jitter, do not catch up missed fires and expire after 30 days in the current contract. Resume restores eligible `CronCreate` tasks, but rerun a self-paced `/loop`; never infer that a missed run happened. See the [scheduled-task contract](https://code.claude.com/docs/en/scheduled-tasks).

### Oh My Pi

Use a six-field cron for an exact minute or an interval when it does not:

```text
/schedule prompt cron 0 0 52 * * * :: <one-line pointer>
/schedule prompt every 1h :: <one-line pointer>
```

`/schedules`, `/schedules history` and `/schedule-cancel <id>` manage tasks. Prove the wake with `/schedule notify once 1m :: Scheduler proof for <sign-off>` and observe it. Keep a scheduler-enabled OMP process running. See the [scheduler contract](https://github.com/jl1990/pi-scheduler#readme).

### Codex app and Antigravity

A Codex-app automation uses `rrule=FREQ=HOURLY;BYMINUTE=<a>,<b>;BYSECOND=0`. Antigravity uses cron `<a>,<b> * * * *`. Prove the wake on the actual host. A late tick performs the current check-in once; it does not wait for a later slot.
