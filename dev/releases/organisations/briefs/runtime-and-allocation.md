# Lane brief — Runtime and allocation

**Lane:** runtime-and-allocation

**Release:** [organisations](../../organisations.md)

**Status:** running

**State:** running — launched 19 December 2026 on the owner's authorization below. `MA-C`, `MA-2` and `MA-3` start at once, in parallel. [`WR-2`](#projects-and-order) and `WR-3` start when [PR #583](https://github.com/banodoco/otto/pull/583) merges. `MA-5` waits for the fleet-operations [RT-3 slice, #581](https://github.com/banodoco/otto/pull/581); `WR-1` and `WR-4` wait for the live-improvement-loop landings [C11-1, #585](https://github.com/banodoco/otto/pull/585) and [C9-2, #578](https://github.com/banodoco/otto/pull/578). No package is published, no consumer pin moves and no host is created by this launch.

**Go:** the owner's authorization of 19 December 2026 (`@peteromallet`: create the lane for `model-allocation-and-transfer` and `workspace-runtime-and-coordination`, and start cooking). It covers both projects, the owner decisions recorded in each project's `inputs.md`, and their reserved review rounds. Merging accepted cards to `main` is delegated to the Lead on green CI and recorded proof.

**Orchestrator:** `runtime-and-allocation-orchestrator` on [#590](https://github.com/banodoco/otto/issues/590), accountable for both projects.

**Dispatcher:** `runtime-and-allocation-dispatcher` on [#590](https://github.com/banodoco/otto/issues/590). The dispatcher alone launches workers; the orchestrator creates none.

**Reviewer:** a fresh Codex Astra session, independent of the authors, for the reserved `RS1` and `R` rounds only. One round per project.

**Board:** [#590](https://github.com/banodoco/otto/issues/590). The [Lead](https://github.com/banodoco/otto/issues/174) coordinates all lanes. Use run `otto-organisations-2026-12` and preserve signed handoffs.

**Host and schedule:** one `t3.medium` AWS worker host, `cron 45 * * * *`, a 25-minute pass each hour at `:45` (that is, `:45`–`:10`). It never overlaps the `:15` lanes, which own their own minute. The relay binds the actual session; this brief names no account, host ID or credential.

This brief is the orchestrator's master document: current state only. The [release master](../../organisations.md) owns scope, joins, milestones and qualification; each project pack owns its scope, decisions and cards. Procedure is in the [bootstrap](../references/astrid-execution.md).

## Outcome

A workspace declares its models, rails and task types once, in data, and every reader — programmatic dispatcher, rendered brief and semantic guidance — agrees on one frozen, admitted decision that fails closed when a rail is unavailable or a hash disagrees. The same workspace declares its repositories and runtime setup once, and its fleet controllers, relays and sweeps consume those declarations instead of hardcoding them. Live claims, spent receipts and 60-minute Lead custody leases live in one durable Git coordination ref that a host move or a lost push cannot silently reclaim; every `HOLD` is accounted for; and each host consumes one declared schedule instead of a hand-maintained slot table.

Two projects deliver this. **[Model allocation and cross-workspace transfer](../../../projects/model-allocation-and-transfer/plan.md)** replaces the static prose rubric with one declarative inventory and a frozen admission contract that transfers cleanly into new workspaces. **[Workspace runtime and coordination](../../../projects/workspace-runtime-and-coordination/plan.md)** gives the runtime a declared repository/setup contract, a durable Git coordination ref and canonical review accounting. A workspace that declares nothing keeps today's behaviour and selects nothing.

## Projects and order

| Project | Starts when | Branch |
| --- | --- | --- |
| [Model allocation and cross-workspace transfer](../../../projects/model-allocation-and-transfer/plan.md) · [tasks](../../../projects/model-allocation-and-transfer/tasks.md) | **At launch, in parallel:** `MA-C` (the versioned frozen admission/outcome contract), `MA-2` (wheel-packaged neutral sidecar plus the `allocation-valid` check) and `MA-3` (retire the prose rubric in `guidance/settings.md` plus the `@video_qa` conformance fixture). `MA-5` waits for the fleet-operations [RT-3 slice, #581](https://github.com/banodoco/otto/pull/581) to land `otto/runtime/launch.py`. `MA-4`, `RS1`, `MA-6`, `MA-7a`, `MA-7b` and `R` follow their pack's DAG. | `runtime-and-allocation/<card>` from main |
| [Workspace runtime and coordination](../../../projects/workspace-runtime-and-coordination/plan.md) · [tasks](../../../projects/workspace-runtime-and-coordination/tasks.md) | **Once [PR #583](https://github.com/banodoco/otto/pull/583) merges:** `WR-2` (durable CAS Git coordination ref for claims, spent receipts and 60-minute Lead custody leases) and `WR-3` (canonical review-record accounting across all active projects — its `scripts/check_review_limits.py` guard is disjoint from the repository/runtime declaration, so it carries no dependency on `RS1` and starts at once, in parallel with `WR-1` and `WR-2`). `WR-1` waits for the live-improvement-loop [C11-1, #585](https://github.com/banodoco/otto/pull/585); `WR-4` waits for [C9-2, #578](https://github.com/banodoco/otto/pull/578). `RS1` and `R` follow the pack's critical path. | `runtime-and-allocation/<card>` from main |

**Branch policy:** `direct-to-main` — each card opens its own PR to `main` from an isolated `runtime-and-allocation/<card>` branch, cut from current `main`. A card writes no other branch. Integration takes each accepted, reviewed card from its PR.

**Sequence guards.** Card scope narrows, never widens, the owning project pack:

- **`MA-5` waits for fleet-operations `RT-3` ([#581](https://github.com/banodoco/otto/pull/581)).** Both change the attempt lifecycle on `otto/runtime/launch.py`; `MA-5`'s structured outcome capture and replay refusal must build on the landed drain/fence rather than race it. Hold the `MA-5` `GO` until `#581` is merged.
- **Expect a clean rebase on `otto/templates.py`.** `MA-2` packages the neutral sidecar through `otto/templates.py`; the templates lane's [TM R1.4 follow-on, #580](https://github.com/banodoco/otto/pull/580), also changes `otto/cli.py` and `otto/templates.py`. Reserve the exact functions on the board and rebase `MA-2` on current `main` once `#580` lands.
- **`WR-1` and `WR-4` wait for the live-improvement-loop de-dup landings.** `WR-1`'s `repos`/`[[repos]]` declaration must build on [C11-1, #585](https://github.com/banodoco/otto/pull/585) (the workspace repository registry in `otto/repos.py`) rather than declaring a second registry; `WR-4` consumes `otto schedules` from [C9-2, #578](https://github.com/banodoco/otto/pull/578) rather than re-deriving it. Let both merge first, then cut `WR-1` and `WR-4` from the new `main`. That is the zero-duplicate-work boundary: this lane consumes those landings and adds none of their scope.

Keep unrelated concerns out of this lane. Pricing, billing dashboards and credential-bearing endpoints stay out of the YAML; multi-machine shared cooldown storage stays deferred until centralized dispatch proves insufficient. Weighted CI shards stay in [change-aware validation](../../../projects/change-aware-validation/plan.md); auto-merge stays in [transitions-and-dispatch](../../dispatch-mechanism/briefs/transitions-and-dispatch.md).

## Queue

The cards in each project's tasks table are the queue. Do not copy them here.
- [Model allocation and cross-workspace transfer tasks](../../../projects/model-allocation-and-transfer/tasks.md)
- [Workspace runtime and coordination tasks](../../../projects/workspace-runtime-and-coordination/tasks.md)

## Changing a plan

Use [Amend an existing plan](../../../../guidance/workstreams/amend-plan.md) on the current source. After a change lands, address the Runtime and allocation orchestrator once on [#590](https://github.com/banodoco/otto/issues/590) with the revision, affected IDs, changed waits and action due. At the next check-in reconcile each card branch against current `main` and report remaining discrepancies, who can clear each and what can proceed. The Lead verifies the result.

Before each grant, check the [difficulty reason](../../../../guidance/settings.md#default-execution-route), the current holder, the sequence guards above and the allowed paths. Preserve existing routes until an authorised decision changes them. Verify the task prerequisites and permitted scope against the installed controller. Never widen a card's scope without the owner's decision.

## How it runs

One orchestrator and one dispatcher serve both projects. No per-card managers, ChatGPT chats, browser relay or cloud workers for this lane.

| Role | Check-in minutes each hour | Responsibility |
| --- | --- | --- |
| `runtime-and-allocation-orchestrator` | `:45` | Read [#174](https://github.com/banodoco/otto/issues/174), [#590](https://github.com/banodoco/otto/issues/590) and both project boards. Recheck the sequence guards and permitted edits, reserve exact paths, issue one `GO` per card, resolve questions and prepare accepted slices as PRs. |
| `runtime-and-allocation-dispatcher` | `:45` | Reconcile decisions, confirm custody, launch at most one author per card, verify the task and merged heads, dispose of findings and integrate accepted work. |
| [release lead](../../organisations.md) | `:52` | Resolve cross-lane collisions and merge the qualified cards to `main`. |

Reconcile each card branch against current `main` before `GO`. Retain the original evidence and the spent review round. Preserve the existing holder on an interrupted attempt. Report pushed, tested and landed heads separately.

The lane's host and `:45` window are declared once, above. Reading this brief or changing a plan schedules nothing; the relay owns the session binding.

## Context

- **Decisions:** each project's owner decisions in its `inputs.md` — [model allocation](../../../projects/model-allocation-and-transfer/inputs.md#owner-decisions) and [workspace runtime](../../../projects/workspace-runtime-and-coordination/inputs.md). The model-allocation project carries a recorded Astra `plan_judgment` sense-check and its eleven dispositions; reuse them.
- **Reuse:** Otto's existing readers and seams — `otto/runtime/routing.py`, `otto/runtime/allocation.py`, `otto/runtime/brief.py`, `otto/runtime/launch.py`, `otto/managed_models.py`, `otto/config.py`, `otto/templates.py`, `otto/checks.py`, `otto/hosts/schedule.py` and the review-limit guard. No card adds a second runner, registry, ledger, message bus or approval.
- **Gaps this lane bridges:** [operational state reflects reality](../../../gaps/operational-state-reflects-reality.md), [workspaces carry generic code](../../../gaps/workspaces-carry-generic-code.md) and [a new organisation needs a copy](../../../gaps/new-organisation-needs-a-copy.md).
- **Procedure source:** the [bootstrap](../references/astrid-execution.md) until Otto's release and lane delivery are released.

## Cut line and coordination

- **Never slips:** the frozen admission/outcome contract (`MA-C`); the wheel-packaged opt-in transfer with its `allocation-valid` check (`MA-2`); the durable coordination ref for claims, custody leases and spent receipts (`WR-2`); canonical review-record accounting (`WR-3`).
- **Slips first:** the cross-repo consumer integrations (`MA-6`, `MA-7b`) and the calibration provenance split (`MA-7a`).
- **Shared files:** `otto/runtime/launch.py`, `otto/cli.py`, `otto/templates.py` and `otto/config.py`. Other lanes change these too — reserve exact functions on [#590](https://github.com/banodoco/otto/issues/590) and take collisions to the Lead. The sequence guards above name the known overlaps with [fleet-operations](../../managed-workers/briefs/fleet-operations.md), the templates lane and the live-improvement-loop landings.
- **A declared-nothing workspace observes no change:** both projects are opt-in. A workspace that selects nothing keeps today's behaviour.
- **CI:** shared with the other lanes. Stagger full runs; run targeted suites plus `otto --root dev check` on each card.

## Owner only

- The owner's go on this brief. It delegates merging accepted cards and project PRs to `main` to the Lead, on green CI and recorded proof.
- Owner decisions listed in each project's `inputs.md`.
- Turning auto-merge on for any repository.
- Package publication, consumer pins, and any change to `personal-relay` or `astrid-dev` (their owners land their own adoption PRs).
- Creating, resizing or retiring an AWS host, and any new spending, credential or permission.
- Scope or completion changes.

## Launch

1. Reuse [#590](https://github.com/banodoco/otto/issues/590). The Lead records the verified local OMP sessions, the coordinator checkout and the dispatcher binding. Verify exactly one session schedule for each role.
2. Fetch `main` and inspect both project branches. Confirm [`model-allocation-and-transfer`](../../../projects/model-allocation-and-transfer/plan.md) is on `main` (landed with [PR #569](https://github.com/banodoco/otto/pull/569)) and that [`workspace-runtime-and-coordination`](../../../projects/workspace-runtime-and-coordination/plan.md) has landed through [PR #583](https://github.com/banodoco/otto/pull/583). Verify task branches and existing holders before dispatch. Advance an unchanged ancestor by fast-forward only after the setup lands; preserve any divergent work and contact the Lead.
3. Post preflight evidence on [#590](https://github.com/banodoco/otto/issues/590). The orchestrator posts one scoped `GO` per card with the actual base SHA, route, evidence location, source pins and proof. The dispatcher [checks freshness and identity](../references/astrid-execution.md#dispatch-mechanism-launch-checks) immediately before each launch. Record worker identity and actual start separately from `GO`.
4. For recovery, reconcile existing sessions, processes, logs, remote pushes and any review receipt before retrying. Do not use a new session to reset an allowance. Escalate an unresolved binding to the Lead.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| includes-project | project:model-allocation-and-transfer | included |
| includes-project | project:workspace-runtime-and-coordination | included |
