---
description: Reproduce what one role actually saw before editing its documents or blaming the model.
---

# Diagnose role behaviour

Use with [improve](../improve.md) when one role or workstream missed, and before you edit its documents or blame the model. Reproduce what the agent actually saw: the rendered start or wake prompt in exact bytes, and the tool and digest outputs it actually saw. A miss you cannot reproduce is a guess about a document no one read.

Run these five checks in order, and stop at the first that fails:

1. **What arrived.** Render the start or wake prompt and count its bytes. Look for a truncated or clamped prompt and for missing envelope fields — role, session, run, board, cursor.
2. **Which documents loaded.** Confirm the exact role and workstream files that resolved, with no silent fallback to a generic or wrong role.
3. **Whether the data was visible.** Confirm the check-in digests, board tails and repository allowlists actually surface the items the agent was expected to act on.
4. **Host, tooling and broker boundaries.** Check the CLI wrappers, credentials and permissions the task needed (`pr create`, `merge`) and the runtime it ran under (`uv`, venv, tokens).
5. **Model route strength.** Only once 1–4 are clean, ask whether the task exceeded the [execution route](../../settings.md#default-execution-route) it was given.

Then classify the cause — **doc-gap**, **tool-fault** (the machinery, not the text or the actor, failed) or **actor-error** — fix it at its one authoritative home via [improve](../improve.md), and lock it with a behavioural regression case (a case under `dev/agent-tests/cases/`, or a unit test on the rendered prompt) so the next run proves it.
