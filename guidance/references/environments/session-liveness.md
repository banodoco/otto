---
description: Recognize the host-specific wake and urgency mechanisms used by coordination.
---

# Session liveness mechanics

Use these mechanisms only through the actual supported host and the [check-in procedure](../../workstreams/check-in.md#prove-resume). A Claude cloud session also keeps a keep-awake loop; `send_message` is a Claude-to-Claude doorbell for what cannot wait until the next check-in. ChatGPT sessions post BLOCKED instead. Separate Codex Cloud sessions have the [mailbox and wake limits](../../workstreams/boards.md#check-ins-and-liveness); a comment or timer alone does not wake them. A verified capability is required, not just a tool name.
