---
description: Claude Code scheduling and keep-awake instructions for session liveness.
---

# Claude Code

A Claude cloud session also keeps a keep-awake loop; `send_message` is a Claude-to-Claude doorbell for what cannot wait until the next check-in.

Use `/loop 1h <one-line pointer>` when the minute does not matter. For exact minutes, use `CronCreate` with a five-field cron: `52 * * * *` for one slot or `2,32 * * * *` for two. Prove the wake with `in 1 minute, confirm the scheduler for <sign-off>` and observe it.

Recurring tasks fire only while the session is running and idle, may jitter, do not catch up missed fires and expire after 30 days in the current contract. Resume restores eligible `CronCreate` tasks, but rerun a self-paced `/loop`; never infer that a missed run happened. See the [scheduled-task contract](https://code.claude.com/docs/en/scheduled-tasks).
