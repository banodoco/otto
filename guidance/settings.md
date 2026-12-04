---
description: Read stable defaults and the actual run choices that may override them.
---

# Settings

These are Otto defaults, not a run's binding record. An accepted run can choose a supported alternative within its authority; a workspace value overrides the matching anchor, never a law. An unavailable tool or model is not made available by a setting.

## Check-in cadence
<!-- applies_to: leader, orchestrator, manager -->
Hourly. Continuing roles use the agreed cadence in [check-in](workstreams/check-in.md#report-by-role); a worker reports milestones instead.

## Status size
<!-- applies_to: leader, orchestrator, manager -->
At most ten lines for routine STATUS; "no change" may be one line. See [check-in](workstreams/check-in.md#report-by-role).

## Scheduler offset
<!-- applies_to: leader, orchestrator, manager -->
A minute other than :30, unless the governing run binds an explicit schedule. Verify the actual wake path in [check-in](workstreams/check-in.md#prove-resume).

## Route model families

These capability bands, not exact model identities, have one family table. Use the newest available model of that family through the run's actual bindings; see [resolve bindings](workstreams/start-session.md#resolve-bindings).

Default model for each route, using the newest available model of that family:

| Route | Work | Claude | Codex |
| --- | --- | --- | --- |
| `N` | Everything below very hard, including ordinary hard work: research, reading, running checks, most changes and fixes | Haiku | Luna |
| `X` | Very hard: intricate changes, subtle bugs, coupled or non-obvious reasoning | Sonnet | Terra |
| `S` | Super hard: deep design, or correctness that needs the deepest reasoning | Opus | Sol |
| `T` | Taste: small, editorial refinement of something that already exists, such as user-facing copy, error and refusal messages, names, a screen's layout or a doc's voice | Opus | Astra |

When workers are on Codex, `T` work may run on the Codex taste family; Claude is recommended. The family choices here and under [judgment bindings](#judgment-bindings) are the sole live definitions; history records are exempt.

## Default execution route
<!-- applies_to: manager, orchestrator -->
`N` absent a harder accepted card or brief choice. Use `N` for everything below very hard, including ordinary hard work; `X` for very hard work with coupled or non-obvious reasoning; `S` for super-hard work where deeper reasoning materially improves correctness; and `T` for taste work, small editorial refinement of an existing surface. See [select and escalate route](workstreams/iterate.md#select-and-escalate-route).

## Judgment bindings
<!-- applies_to: leader, manager, orchestrator -->
Reviews, plan judgment and advice use a separate high-judgment role: Opus (Claude) or Astra (Codex); configure it in the run's bindings as `completion_reviewer`, `plan_judgment` and `advisor`. Choose these separately from execution routes. The actual run names the model, flags and permissions; [review evidence](workstreams/review.md#choose-review-evidence) governs verdicts.

## ChatGPT session modes
<!-- applies_to: manager, orchestrator, worker -->
For ChatGPT web task/packet sessions only:

| Route | ChatGPT mode |
| --- | --- |
| `N` | High |
| `X` | Extra High |
| `S` | Pro |

`T` follows the run's brief; this table sets nothing for it. A Codex manager or worker run by `codex exec` uses the actual run bindings instead. [Check session mode](workstreams/start-session.md#check-session-mode) before proceeding.

## Manager escalation
<!-- applies_to: manager -->
Two misses or twenty minutes without progress, or returned work wrong in a way a better brief would not fix. Apply [route escalation](workstreams/iterate.md#select-and-escalate-route) one step at a time; this is not the worker stop.

## Worker stop
<!-- applies_to: worker -->
Three attempts or 45 minutes without progress on one failure. Return the raw output, what you tried and your best guess to the manager, as in [route escalation](workstreams/iterate.md#select-and-escalate-route).

## Same-signature limit
<!-- applies_to: manager, worker -->
Two failures with the same signature. Diagnose or change the cause, fixture, environment or input before another unchanged attempt; see [diagnose and repair](workstreams/green.md#diagnose-and-repair).

## Review-round guidance
<!-- applies_to: manager, orchestrator -->
Recommend zero rounds for a simple bounded project where ordinary PR review is enough; one for meaningful complexity; two or three only for cross-repository, multi-project delivery, security or data work. The accepted project inputs record the actual agreed allowance; this recommendation never adds a round. See [choose review stops](workstreams/plan.md#choose-review-stops).
