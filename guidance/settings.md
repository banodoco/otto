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

For new managed runs in a workspace with `managed-models.toml`, select its default profile unless the owner chose another. Resolve N, X, S and the independent completion reviewer before admission. Freeze the choice in the accepted run. Keep accepted assignments intact. A missing or incompatible selected binding is a hold. See [resolve bindings](workstreams/start-session.md#resolve-bindings).

For routes outside a managed profile use this family table through the run's actual bindings.

Default model for each route, using the newest available model of that family:

Choose the [execution route](#default-execution-route) first. Then look up its configured family.

| Route | Claude | Codex |
| --- | --- | --- |
| `N` | Haiku | Luna |
| `X` | Sonnet | Terra |
| `S` | Opus | Sol |
| `T` | Opus | Astra |

When workers are on Codex, `T` work may run on the Codex taste family; Claude is recommended. The family choices here and under [judgment bindings](#judgment-bindings) are the sole live definitions; history records are exempt.

## Default execution route
<!-- applies_to: manager, orchestrator -->
Use this rubric for new and changed tasks. Rate the reasoning needed to produce a correct result. Preserve accepted assignments until the authorised decision maker changes them. Name the reason for a non-default route in the task.

| Route | Choose it when | Example |
| --- | --- | --- |
| `N` · default | The expected behaviour and proof are clear, including ordinary hard work, research, wiring, tests, documentation and fixes with known causes. | Show an already resolved list of children on a page. |
| `X` · very hard | Correctness depends on difficult ordering, concurrency, crash recovery, an unknown cause, a non-obvious algorithm or a cross-module invariant without a test. Name the specific difficulty. | Keep one holder when two parents retry after losing an acknowledgement. |
| `S` · original design | Later work depends on a new design whose wrong assumptions could survive this task's own proof. State the decision and the downstream failure. | Decide how inherited replacements compose when two readers can each pass locally yet disagree on authority. |
| `T` · taste | Refine a small existing surface against stated editorial intent. Split out any new behaviour. | Shorten an existing refusal while preserving the remedy. |

Split large work or isolate its difficult part. Importance, sensitivity, unfamiliarity and size alone do not raise a route. Address consequences through explicit scope, tests, [proposal challenge](workstreams/plan.md#challenge-a-proposal) and the agreed [review allowance](workstreams/review.md#select-review-stop). Check the [run binding](workstreams/start-session.md#resolve-bindings) supports the chosen route. During execution use [route escalation](workstreams/iterate.md#select-and-escalate-route).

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

## Programmatic dispatch
<!-- applies_to: orchestrator, manager; when: lane.dispatch_mode=programmatic -->
This lane is driven programmatically: hand every eligible READY card to its one trusted dispatcher entrypoint in the same pass. Never hand-pick a single card per wake, and read the dispatcher command from the run's bindings, never from lane or project prose. See [programmatic dispatch](workstreams/release-lane-delivery.md#programmatic-dispatch).

## Loop projects
<!-- applies_to: orchestrator, manager; when: project.template=loop -->
A `loop` project advances on its own declared cadence and keeps its owner-visible loop intact. Do not convert it to one-shot delivery or start a competing pass; reconcile its next fire before any other action.

## Owner holds
<!-- applies_to: leader, orchestrator, manager; when: workspace.holds=* -->
While the run carries an owner hold, prepare the exact decision needed and route it to the owner with a recommendation. Open no GO, worker, PR or migration for the held scope, and do not re-litigate the hold.
