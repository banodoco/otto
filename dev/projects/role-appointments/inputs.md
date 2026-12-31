# Inputs — Role appointments across local and AWS hosts

[Plan](plan.md) · [Tasks](tasks.md)

## Planning evidence

**Scope decision:** The owner requested an Otto project for one way to appoint, launch, inspect and retire a role locally or on AWS, with independent Astra Max critique. Keep a laptop sufficient for local work. Leave continuing coverage, deployment, release assignment and live spend to their existing authorities.

**Scope amendment, 31 December 2026.** Declaration belongs with appointment: one **declared role plus scoped binding** generalises the four fixture roles, and `AP-3a` owns the idempotent declaration and board join (`otto board ensure`). The effective *schedule* stays out — inherited defaults, frequency, message and evidence belong to [`unified-role-schedules`](https://github.com/banodoco/otto/pull/1348) on Organisations → Runtime and allocation ([#590](https://github.com/banodoco/otto/issues/590)). The project therefore adds **no scheduler, no second declaration system and no parallel `appointments` command family**. It does close finding **B2**: `otto launch` still dispatches on five hardcoded `--role` names (`otto/bootstrap/command_tree.py:933-934`, `otto/runtime/launch.py`) and the guidance pack records the gap as "no scheduled card owns closing it" (`otto/packs/guidance/pack.toml:62-67`); `AP-5` takes ownership of that closure.

**Prior art:** [Launch and claim](https://github.com/banodoco/otto/blob/e266ab7da39897bc18d661953dbb761f4ae76012/otto/runtime/launch.py) store a single-use grant and a per-role ownership version in one controller directory. Two unrelated directories cannot enforce one winner. A replay can combine an earlier receipt with the current holder. The [fleet snapshot](https://github.com/banodoco/otto/blob/e266ab7da39897bc18d661953dbb761f4ae76012/deploy/aws/fleet-baseline/controller/index.py) allows a different owner on run or extend. It is historical evidence. Verify the deployed provider contract before relying on it. The [EC2 task driver](https://github.com/banodoco/otto/blob/e266ab7da39897bc18d661953dbb761f4ae76012/deploy/aws/driver/ec2_task_driver.py) distinguishes task and host observations even though both can report stopped.

**Approach:** Extend the existing shared Git authority. Store a small versioned appointment record with the role claim in one conditional update, following the [sibling document pattern](https://github.com/banodoco/otto/blob/e266ab7da39897bc18d661953dbb761f4ae76012/otto/runtime/quick_chat_open.py). Existing controllers remain responsible for their work. Issue comments alone cannot arbitrate simultaneous claims. A second database would introduce another writer. Keeping only the local receipt cannot tell a second machine who holds the role. The smallest useful first delivery is read-only inspection.

**Challenge:** Independent GPT-6.3 Astra at maximum effort returned HOLD on the first draft (`ff8bfffe`). After the [six corrections](#planning-review), the same reviewer returned ACCEPT on the revised plan (`1490cc43`). All four blocking findings and both advisory findings were resolved. The reviewer also checked the owner-only PR example, held it for the distinction between ownership and activation, then accepted the corrected example and AP-8 fixture at `b5c67915`. These are planning verdicts. **The 31 December 2026 scope amendment above and `AP-3a` are outside that verdict** and need their own read before either starts; the amendment changes no owner decision, stop or consumed round.

**Taste / UX check:** At AP-2 use the T route to check whether an operator can distinguish assigned, working, sleeping, stale and cleanup pending, and identify the next safe action. Presentation only. No delivery review round.

**Proof and limits:** Require the [completion scenario](plan.md#completion) and the [named failure cases](#adversarial-cases). The declaration and board join are proved idempotent offline: two concurrent requests and a lost create reply leave one declaration and one issue, or an explicit hold. An offline provider proves the protocol. Live AWS safety requires its own approved qualification, including proof that all mutating paths honor the allocation generation.

**Review rounds:** One independent RS1 on ownership and one independent R on the integrated candidate, limited to one round each on the review route. [Registration #1247](https://github.com/banodoco/otto/pull/1247) uses the [standing approval for equivalent registrations](https://github.com/banodoco/otto/pull/1215). The planning critique consumes neither.

**Run start:** `AP-D1` **approved** (owner, 30 December 2026, [`#174/8206695931`](https://github.com/banodoco/otto/issues/174#issuecomment-8206695931)): home and run authorized — one dedicated, time-bounded `t3.medium` EC2 Codex manager to start `AP-1`, within fleet limits, off base `origin/main@4fa1e789` — **awaiting the operator-host `omp-fleet` launch receipt before the `AP-1` claim**. `#175` tracks the lease and the Lead owns cleanup follow-through (verify state, reconcile work/ownership and preserve recoverable work before any reuse or replacement, tracked through completion). No local `AP-1` worker starts on `#175`'s host. `AP-D2` and production rollout stay **held**. **Activated 31 December 2026** ([`#174/8246032658`](https://github.com/banodoco/otto/issues/174#issuecomment-8246032658)): `AP-1` is delivered ([#1309](https://github.com/banodoco/otto/pull/1309), `a0ecb3cb`, host `i-0d9b41d46ac814d84` terminated), `role-appointments` runs on Transitions and dispatch under `transitions-dispatch-orchestrator`, and `AP-2` is dispatched with its claim on `refs/otto/tasks/role-appointments`.

**Placement is settled.** The project runs on [Transitions and dispatch](../../releases/dispatch-mechanism/briefs/transitions-and-dispatch.md) (board [#175](https://github.com/banodoco/otto/issues/175), merged #1248, cross-release placement recorded at `transitions-and-dispatch.md:105-112`) and stays there. No lane change is requested; only the stale "waiting on placement" reading is corrected.

**Phase:** planning

## Dependencies and ownership

Read the task evidence and latest ruling alongside the project header. This snapshot covers Otto main at `e266ab7da39897bc18d661953dbb761f4ae76012`. Recheck before assignment.

| Work | Current evidence | Boundary |
| --- | --- | --- |
| [Shared coordination](../workspace-runtime-and-coordination/tasks.md) and [P4](../p4-headless-runtime-and-relay-boundary/tasks.md) | WR-2 and [P4-2a](https://github.com/banodoco/otto/pull/1199) landed. P4-2b and P4-4 remain open in the task record. | Use the one Git writer. Agree migration and file ownership with P4 before changing runtime callers. Consume its provider port. Preserve the RS4 and P4-6 gates for live controller transfer. |
| [Startup](../managed-worker-startup/tasks.md), [recovery](../session-history-and-recovery/tasks.md) and [retirement](../managed-worker-retirement/tasks.md) | WS-2, SR-2 and RT-3/4 have implementations. The [Fleet check-in](https://github.com/banodoco/otto/issues/422#issuecomment-8202276862) reports a parked lane. The [startup](https://github.com/banodoco/otto/issues/423#issuecomment-7962881287) and [retirement](https://github.com/banodoco/otto/issues/427#issuecomment-7962978256) reviews recorded HOLD on earlier revisions. | Reuse launch, checkpoint, drain and readback. Reconcile holds against accepted fixes. Fleet retains `deploy/aws/`, provider enforcement and [paid qualification](../fleet-qualification/tasks.md). Unsupported host operations stay disabled. |
| [Controller proposal](../otto-controller/plan.md) | Its header still says queued. [P4-5a and P4-6b](../p4-headless-runtime-and-relay-boundary/tasks.md) already cover CT-1/2/4. [Communications](../comms-lines-and-cli/inputs.md) records where CT-3/7 moved. | Work with [the controller owner](https://github.com/banodoco/otto/issues/175) through P4’s versioned process interface. Preserve the isolated controller and its schedule fence. Use a fixture for missing events pending an agreed extension. Do not revive the old loop. |
| [Stateless role jobs](../stateless-role-jobs/plan.md) | Queued and unallocated in the [Operational control proposal](../../releases/operational-control.md). | Consume occurrence, attempt, placement and accepted-effect IDs when approved. Bind them to the appointment across jobs. Preserve capability isolation and dedicated Lead pools. |
| [`unified-role-schedules`](https://github.com/banodoco/otto/pull/1348) ([#590](https://github.com/banodoco/otto/issues/590)) | Draft pack, queued and unallocated; not yet on the Lead's approved ordered list (`dev/strategy.md:52-58`). | Owns the effective schedule: inherited defaults, frequency, message and evidence. `AP-5` closes the custom-role launch gap against the agreed binding contract **without waiting for `URS-2`**; `AP-7` consumes URS reason identifiers instead of defining a second vocabulary. Reconcile `WR-4` (`../../releases/organisations/briefs/runtime-and-allocation.md:50`) and `otto-hub-chat` `HC-4b.5` (`../otto-hub-chat/tasks.md:25`, files `otto/wake.py`, `otto/runtime/schedules.py`) before either writer edits those files. |
| Hand-edited board copies (`dev/hosts/boards.json`) | Read today by the provisioning path and `dev/dispatch_rules.py:279`. Live keys: `release:reliability`, `lane:reliability`, `project:pulse-read-performance`, `project:pulse-recovery`, `lane:workspace-practices`, `project:workspace-operating-practices`. | `AP-8` migrates every consumer to the declaration and retires the hand-edited copy, with a proved rollback. No second scope→board map survives. |
| [Dispatch](../task-dispatch-and-flow/plan.md) and [Astrid adoption](../astrid-dev-adoption/plan.md) | Astrid uses a marked [MERGED comment](https://github.com/banodoco/astrid-dev/blob/baa5ad71d18f4a499f8c42a20ad144030a7df4e4/scripts/otto_dev.py#L3768-L3786) for an individual card. Otto dev uses task events. | Consume verified outcomes from each workspace. The Astrid plan-complete transition, or an authorized standalone completion, controls project closure. Keep Astrid changes and release placement in that workspace. |

## Path reservations

Until each holder merges, these files stay with their current owner ([placement direction](https://github.com/banodoco/otto/issues/175#issuecomment-8204858881)):

- `#1222` retains exclusive custody of `otto/cli/__init__.py`, `otto/runtime/quick_chat.py`, `otto/wake.py` and `tests/test_unified_thread_contract.py`.
- `P3-F1o` holds `otto/config.py`, `otto/checks.py`, `otto/__init__.py` and `tests/test_strata_dag.py` while in flight.
- `#422` (`fleet-operations`) retains `deploy/aws/**`.
- `#590` (`runtime-and-allocation`) and `otto-hub-chat` `HC-4b.5` share `otto/wake.py` and `otto/runtime/schedules.py`; reconcile custody at a revision before either writer edits them. This project's own writers stay out of those two files.
- `AP-3a` reuses the existing board-provisioning path (`otto board ensure`) and publishes into the workspace's own declaration and board map; it introduces no second scope→board store.

`AP-1` is a read-only specification and fixture card, and `AP-3a` adds one declaration and one board through the existing provisioning path; both collide with none of these. `AP-D2` rollout, production changes, live AWS qualification and other release openings stay held.

## Operating contract

- Declare the role once and bind it once. A declaration names the role, its guidance, its permitted workstreams and its effective check-ins; a binding supplies the concrete scope, the board or an explicit boardless mode, the wake owner, the session and the resource policy. The four fixture roles are instances, not the vocabulary. Applying a declaration and joining its board is idempotent: one declaration, one issue created or adopted, one published resolved target. No declaration confers an appointment, a child privilege or recursive delegation, and a workspace that needs no board stays valid.
- Identify the role by stable workspace identity, canonical role and qualified scope. One active holder at a time. Bind each appointment to its run and holder, including a monotonically increasing version. Validate the assignment on every consequential action. Distinguish the launch grant, active appointment, occurrence, attempt and machine allocation. Preserve original receipts on replay.
- Store the managed slot, reservation, holder version, allocation references, operations and immutable receipts in one versioned `appointments.json` in the existing coordination tree. Compare the expected head and replace that document in a single tree update per transition while preserving siblings. One authority owns each fact. Keep task leases and schedule slots separate. Recheck appointment and allocation versions at the point of execution, including a delayed wake. Expiry never confers a role.
- Require a tested private remote with conditional writes and protected history. Bind managed readers to an initialized identity and trusted history. Missing, rewound, conflicting or unprovable state suspends admission until reconciliation. No fallback to a local claim. Before switching, inventory and resolve legacy claims, fence earlier writers and verify the imported holders. Reversal pauses admission and reconciles live allocations before restoring one writer. Standalone local work remains available outside shared scope.
- Record intent before provisioning, staging or disposal. Persist accepted command IDs immediately. On uncertain outcomes reconcile the same operation before retry. Require fleet enforcement against reassignment during drain. Capture recoverable evidence off-host. Read back the host independently. Stop retains storage. Terminate only an exclusively leased, explicitly disposable host.
- Keep exact identifiers, commands, private evidence and provider bindings in restricted storage. Put opaque references, reasons, timestamps and evidence digests in shared history. Never copy credentials, raw prompts or transcripts onto a board. Preserve the existing broker. Bind the release-lead alias, initiative guidance, scope checks and board policy in the selected pack. Follow [Build on Otto](https://github.com/banodoco/otto/blob/e266ab7da39897bc18d661953dbb761f4ae76012/guidance/workstreams/building-on-otto.md) and the [layer boundary](../../technical-philosophy.md).

## Adversarial cases

Each case is a refusal or a single-effect proof for `AP-3a` (declaration and board join), `AP-5` (custom-role launch) and `AP-6` (pause/transfer/retire). Run them offline first; none may spend, provision or post to a live board.

| Case | Injected condition | Required observation |
| --- | --- | --- |
| Concurrent declaration and launch | Two operators submit the same declaration and launch together | One declaration, one issue and one reservation; the loser is shown the holder and the next action with zero spend |
| Lost board-create reply | The create succeeds and the reply is lost | A re-run reconciles by the recorded operation identity and creates no second issue; an unreconciled outcome is an explicit hold, never a retry |
| Reused operation identity | A different request reuses a completed operation ID | Refused as a conflict; the original receipt is returned unchanged |
| Declared role with no binding | A role is declared and nothing binds it | The launch stops and names the missing binding; inspection reports the blocker rather than an empty holder |
| Custom role launch | A role outside the four fixtures is declared and launched | `AP-5` resolves it through the selected role capability with no Core role-name branch |
| Boardless local team | No selected workstream requires a board | The join creates and adopts nothing, and the launch still succeeds |
| Child privilege escalation | A child assignment tries to inherit the parent's authority or delegate recursively | Refused: neither follows from a declaration |
| Pause and transfer under one generation | A transfer interrupts a pause, or the predecessor's cleanup arrives after transfer | One generation; the prior holder's command cannot target the successor; no shared host is stopped and no shared or adopted board is closed |
| Retirement with a live child | The parent retires while a child still holds work | The child is surfaced for reconciliation, and rollback resurrects no child, board or holder |

## Planning review

| Finding on the initial draft | Disposition |
| --- | --- |
| 1. Blocking. The controller assignment could duplicate retired CT work. | Adopted. AP-7 integrates at P4’s process boundary. The dependencies above name the owner, shadow limits and transfer gate. |
| 2. Blocking. [Separate writes and expiry](https://github.com/banodoco/otto/blob/e266ab7da39897bc18d661953dbb761f4ae76012/otto/runtime/github_authority.py) can lose custody. | Adopted. AP-3 uses one document and tests missing history, interrupted writes and stale admission across the [separate schedule ref](https://github.com/banodoco/otto/blob/e266ab7da39897bc18d661953dbb761f4ae76012/otto/controller/fence.py). |
| 3. Blocking. [Stopping a task](https://github.com/banodoco/otto/blob/e266ab7da39897bc18d661953dbb761f4ae76012/deploy/aws/driver/ec2_task_driver.py) can power down the entire host. | Adopted. AP-4 and AP-6 exercise the actual adapter with a counting transport and protect [the four-call task interface](https://github.com/banodoco/otto/blob/e266ab7da39897bc18d661953dbb761f4ae76012/otto/dedication.py). |
| 4. Blocking. The [parser](https://github.com/banodoco/otto/blob/e266ab7da39897bc18d661953dbb761f4ae76012/otto/bootstrap/command_tree.py) omits initiative lead. [Scope resolution](https://github.com/banodoco/otto/blob/e266ab7da39897bc18d661953dbb761f4ae76012/otto/runtime/launch.py) treats a manager target as a lane. | Adopted. AP-1 and AP-5 require explicit pack and parser coverage for all four roles, including standalone projects. |
| 5. Advisory. The successor’s lifetime was ambiguous. | Adopted. The completion scenario separates stale actions, verified same-run close and reopening. |
| 6. Advisory. Missing inventory and late cleanup could be hidden. | Adopted. AP-2 reconciles both directions. AP-7 confirms cleanup after a closed board without reposting. |
| 7. Amendment, 31 December 2026. Declaration and board join are the same identity question as the appointment, and B2 (custom-role launch) had no owning card. | Adopted. `AP-1`/`AP-2` generalise to a declared role plus scoped binding; `AP-3a` owns the idempotent declaration and board join; `AP-5` closes B2 without waiting for `URS-2`. Not covered by the ACCEPT above; read separately before `AP-3a` starts. |

## Agent workflow and consolidation

A separate Astra Max walk-through and six independent DeepSeek reviews examined filing, ownership, custody, visibility, fleet operations and the agent interface. A disposable checkout using the dev pin reproduced these cases.

- `otto new project` created the three local records and refreshed navigation. The review checker still required a manifest entry. The workspace listed task acceptance, claim and release transitions. The [optional project claim template](https://github.com/banodoco/otto/blob/e266ab7da39897bc18d661953dbb761f4ae76012/templates/dispatch/project-claim.toml) was absent from that list.
- One controller accepted the first claimant, returned the same receipt on replay and refused a competitor for that grant. A second clean controller accepted a different claimant at version one for the same role. A manual dry run also left a pending grant. No remote or live host was involved.
- [Generated briefs](https://github.com/banodoco/otto/blob/e266ab7da39897bc18d661953dbb761f4ae76012/otto/runtime/brief.py) say redemption posts a marker. [Session instructions](https://github.com/banodoco/otto/blob/e266ab7da39897bc18d661953dbb761f4ae76012/guidance/workstreams/start-session.md) tell the recipient to post the receipt. The [claim command](https://github.com/banodoco/otto/blob/e266ab7da39897bc18d661953dbb761f4ae76012/otto/cli/__init__.py) prints or saves it. AP-5 and AP-7 must converge on one sender and consistent guidance.
- The same checkout run showed the declaration path is the gap: `otto launch --role` accepts five hardcoded names and `otto/bootstrap/command_tree.py:933-934` is the dispatch that carries them, while the guidance pack already declares the role vocabulary and its cadence (`otto/packs/guidance/pack.toml:91-181`). `AP-1` previews a declaration and `AP-5` closes the launch gap; neither adds a second declaration store.

| Fact | Authoritative source | Consumer |
| --- | --- | --- |
| Project owner and activation | Accepted workspace records and run authority | The launcher checks the exact revision and holds. |
| Current holder and right to act | One managed appointment update at the shared Git ref | AP-2, [Pulse](https://github.com/banodoco/otto/blob/e266ab7da39897bc18d661953dbb761f4ae76012/docs/pulse.md) and [the directory](https://github.com/banodoco/otto/blob/e266ab7da39897bc18d661953dbb761f4ae76012/otto/runtime/directory.py) read the same projection. An old receipt alone confers no permission. |
| Declared role and its binding | The workspace declaration and the binding that instantiates it | `AP-1`/`AP-2`/`AP-3a` read the same resolution. A declaration alone confers no appointment and no child privilege. |
| Scheduled work and machine | Schedule occurrence and Fleet allocation, each with its own generation | Join by reference. Never use a wake lease as the role appointment. The provider reports host exit independently. |
| Publication | Verified PR or board message ID | Reconcile an unknown response using that ID and expected author or content. A failed post stays pending. |

**Filing proposal for the contribution adapter.** One future command such as `otto project submit 42 --kind owner --json` could check eligibility, prepare the minimal owner diff, open or reuse the PR and return the URL, state and next action. For new project records it could sequence the registration and records PRs where required. Keep this proposal with [contribution automation](../contribution-automation/inputs.md). It is outside this project's appointment writer and is not required for local use.

## Size resolution and evidence

Reuse [the AWS size resolver](https://github.com/banodoco/otto/blob/10d7576daf7456b7251f69cef63068ad625eea8f/otto/runtime/launch.py#L1364-L1397), [the lead default](https://github.com/banodoco/otto/blob/10d7576daf7456b7251f69cef63068ad625eea8f/otto/runtime/brief.py#L1014-L1015) and [the fleet’s allowed types](https://github.com/banodoco/otto/blob/10d7576daf7456b7251f69cef63068ad625eea8f/deploy/aws/driver/ec2_fleet_transport.py#L114-L115). Keep policy in the operator’s host profile. No machine binding belongs in the project PR.

1. For a fresh role launch, an explicit `--size` wins. Otherwise use the role recommendation where present. Resolve the class through `[backends.aws.sizes]` in `~/.otto/host-profile.toml` or the profile selected with `--profile`. Built-ins map `small` to `t3.small`, `medium` to `t3.medium`, `large` to `t3.large` and `compute` to `t3.xlarge`.
2. With no selected class, use `[backends.aws].instance_type`, falling back to `t3.medium`. Refuse a disallowed or over-budget type before spend. An approved profile can map a class to `t3.2xlarge`. Standalone `otto-ec2 launch` takes an explicit fleet instance type.
3. Keep `--host` and `--fresh` mutually exclusive. Inspect an attached host’s actual type, readiness and eligibility. Reject an incompatible size request without replacing the machine. Preserve explicit operator retention and block destructive operations on a shared, active or reassigned host.

Seven offline previews of the unpublished trial confirmed the three defaults, a large orchestrator, a compute lead, a profile default of `t3.large` and a remapped compute class of `t3.2xlarge`. Those previews did not allocate capacity. The existing-host path still needs verified staging for briefs larger than the fleet prompt limit. Use the same staging and receipt checks on both paths to preserve the entire assignment.

## Owner decisions

- [x] [actor: owner, blocks: project:role-appointments, status: resolved] AP-D1 — **Approved** ([`#174/8206695931`](https://github.com/banodoco/otto/issues/174#issuecomment-8206695931), 30 December 2026): home and run authorized — one dedicated, time-bounded `t3.medium` EC2 Codex manager to start `AP-1` within fleet limits, awaiting the operator-host `omp-fleet` launch receipt before the `AP-1` claim. `#175` tracks the lease; the Lead owns cleanup follow-through. Integration stays alongside P4 and Stateless role jobs under the existing controller owner; the parked Fleet lane and historical Controller proposal are unchanged.
- [ ] [actor: owner, blocks: phase:rollout, status: open] AP-D2 — Decide the first enabled workspace, approved private remote, disposable pool, cost ceiling and automatic termination policy. Recommend local rehearsal, manual retirement, then preview verified close events before enabling a dedicated pool.

## Source identities

The baseline is [Otto main](https://github.com/banodoco/otto/tree/e266ab7da39897bc18d661953dbb761f4ae76012) with [the dev pin](https://github.com/banodoco/otto/tree/fb38a210786d5c8293cb13bed00c1dfb4333950e). The intended destination for this planning record is Otto main. Record the accepted implementation base separately at run start.

The earlier [Astrid PR 6630](https://github.com/banodoco/astrid-dev/pull/6630) trial at `baa5ad71d18f4a499f8c42a20ad144030a7df4e4` used Otto `22f3d7493498bfac91f616be558d1e223836cf3c`. A separate unpublished launcher trial at `94357460` on the `b9795dcd` baseline verified one isolated EC2 orchestrator through first STATUS. Both test hosts were explicitly terminated. Treat those observations as design inputs. Reproduce from reachable sources before relying on them. No recurring coverage, production lane, initiative launch or automatic retirement was demonstrated.

## References

[Operational state reflects reality](../../gaps/operational-state-reflects-reality.md) · [Agents reached by hand](../../gaps/agents-reached-by-hand.md) · [Fleet retirement contract](../../releases/managed-workers/retirement.md) · [Routing](../../model-routing.yaml)
