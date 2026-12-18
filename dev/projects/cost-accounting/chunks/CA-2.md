# CA-2 — Origin-lineage session-tree reader, OMP shape guard, `lanes.py` unification, `observe` breaker

[Plan](../plan.md) · [Tasks](../tasks.md) · [Inputs](../inputs.md#owner-decisions)

Route `X`. Depends on `RS1`. Consumed by `CA-3`, `CA-5` and `CA-7`.

## Deliverables

- `otto/accounting/session_reader.py` — one origin-lineage session-tree reader.
- `otto/runtime/lanes.py` — unified lane spend, with the breaker in `observe` mode.
- `otto/cli.py` — the stdlib/CLI boundary: `otto accounting ingest-local` and `otto accounting session-usage`.
- `tests/accounting/test_session_reader.py`, `tests/test_runtime_extract.py`.

## Session-tree reader

- Walks the root JSONL plus the nested `<ISO>_<uuid>/<AgentId>.jsonl` subagent files plus the `__advisor[.<slug>].jsonl` advisors, so a lane's spend covers its children (today all three `parse_session_usage` copies read only the single root file).
- Ignore `TaskToolDetails.usage`: the aggregated subagent usage attached to the parent's `tool_result` payload (TRAP A) double-counts a nested JSONL that is already read.
- Dedupe a fork or branch deep-copy on `(entry_id, timestamp)` across files in the same root session (TRAP B), and quarantine a divergent collision rather than summing it.
- The transcript fields read per assistant message are `id`, `parentId`, `timestamp`, `message.api`, `message.provider`, `message.model`, `message.stopReason`, `message.responseId`, `message.duration`, `message.ttft`, and `message.usage = {input, output, cacheRead, cacheWrite, totalTokens, reasoningTokens?, cttl?, server?, orchestration?, premiumRequests?, cost: {input, output, cacheRead, cacheWrite, total}}`.

## OMP 17.4.0 shape guard

- Pin the JSONL shape against OMP `17.4.0` (`@oh-my-pi/pi-coding-agent@17.4.0`, `@oh-my-pi/omp-stats@17.4.0`).
- An unknown schema refuses loudly; it never silently reads zero rows.
- Extension/hook lifecycle events (`session_start`, `turn_end`, `message_end`, `agent_end`, `session_shutdown` with its 2-second hard timeout, `pi.appendEntry`) are recognised but never counted as usage.

## Missing-reader policy (D5a)

- If the reader dependency is missing, the lane fails safe: `loud-unknown` plus an alert on an unpriced child, and `pause-lane` rather than continuing with an under-count.
- A missing or unreadable session file is reported as unknown, never as `$0.00`.

## `observe`-mode breaker

- `DEFAULT_BUDGET = {usd_per_hour: 3.0, repeat_fail_limit: 3}` is preserved, but the breaker first ships in a 1-week `observe` mode that only logs `would_have_paused` and `unpriced_share`.
- The `observe` clock starts only after `CA-5` seeds the rates (Round 6 refinement 4), so the first week is not measured with Bedrock still at `$0`.
- It writes/reads `control/lane-status.json`, which `otto/runtime/lead_digest.py` and `personal-relay/otto_tools/lead_digest.py` consume.

## Negative tests

- Fixture: root plus 3 subagents plus 1 advisor plus a reverse-ordered fork plus an unrelated-host collision plus a retry plus a `TaskToolDetails.usage` payload plus an unknown OMP shape.
- Exact single-count totals (no double-count from the child JSONLs or the `tool_result.details.usage`).
- A divergent-collision fixture is quarantined, not summed.
- An unknown OMP shape refuses loudly.
- A missing reader yields `loud-unknown` and a paused lane, never `$0.00`.
- The `observe` logs report accurate rolling-hour spend with `would_have_paused` and `unpriced_share`.

## Proof

The fixture above proves exact single-count totals, loud unknown-shape refusal, accurate `observe`-mode rolling-hour logs and fail-closed missing-reader handling.
