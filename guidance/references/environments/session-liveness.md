---
description: Recognize the host-specific wake and urgency mechanisms used by coordination.
---

# Session liveness mechanics

Use these mechanisms only through the actual supported host and the [check-in procedure](../../workstreams/check-in.md#prove-resume). A verified capability is required, not just a tool name.

## Scheduled check-ins

The master document owns cadence and the one-line scheduled pointer. Use one session-scoped recurring task per depth; never copy scheduler state between machines. Prove a one-off wake and observe the first scheduled run before relying on recurrence.

Host references:

- [Claude Code](../hosts/claude-code.md)
- [Oh My Pi](../hosts/omp.md)
- [Codex app and Antigravity](../hosts/codex-app.md)
- [ChatGPT](../hosts/chatgpt.md)
- [Codex Cloud](../hosts/codex-cloud.md)
