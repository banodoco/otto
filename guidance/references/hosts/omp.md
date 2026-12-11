---
description: Oh My Pi scheduler instructions for session liveness.
---

# Oh My Pi

Use a six-field cron for an exact minute or an interval when it does not:

```text
/schedule prompt cron 0 0 52 * * * :: <one-line pointer>
/schedule prompt every 1h :: <one-line pointer>
```

`/schedules`, `/schedules history` and `/schedule-cancel <id>` manage tasks. Prove the wake with `/schedule notify once 1m :: Scheduler proof for <sign-off>` and observe it. Keep a scheduler-enabled OMP process running. See the [scheduler contract](https://github.com/jl1990/pi-scheduler#readme).
