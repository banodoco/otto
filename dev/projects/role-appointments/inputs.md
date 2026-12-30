# Inputs — Role appointments across local and AWS hosts

[Plan](plan.md) · [Tasks](tasks.md)

## Planning evidence

**Scope decision:** The owner requested an Otto project for one way to appoint, launch, inspect and retire a role locally or on AWS, with independent Astra Max critique. Keep a laptop sufficient for local work. Leave continuing coverage, deployment, release assignment and live spend to their existing authorities.

**Prior art:** [Launch and claim](https://github.com/banodoco/otto/blob/e266ab7da39897bc18d661953dbb761f4ae76012/otto/runtime/launch.py) store a single-use grant and a per-role ownership version in one controller directory. Two unrelated directories cannot enforce one winner. A replay can combine an earlier receipt with the current holder. The [fleet snapshot](https://github.com/banodoco/otto/blob/e266ab7da39897bc18d661953dbb761f4ae76012/deploy/aws/fleet-baseline/controller/index.py) allows a different owner on run or extend. It is historical evidence. Verify the deployed provider contract before relying on it. The [EC2 task driver](https://github.com/banodoco/otto/blob/e266ab7da39897bc18d661953dbb761f4ae76012/deploy/aws/driver/ec2_task_driver.py) distinguishes task and host observations even though both can report stopped.

**Approach:** Extend the existing shared Git authority. Store a small versioned appointment record with the role claim in one conditional update, following the [sibling document pattern](https://github.com/banodoco/otto/blob/e266ab7da39897bc18d661953dbb761f4ae76012/otto/runtime/quick_chat_open.py). Existing controllers remain responsible for their work. Issue comments alone cannot arbitrate simultaneous claims. A second database would introduce another writer. Keeping only the local receipt cannot tell a second machine who holds the role. The smallest useful first delivery is read-only inspection.

**Challenge:** Independent GPT-6.3 Astra at maximum effort returned HOLD on the first draft (`ff8bfffe`). After the [six corrections](#planning-review), the same reviewer returned ACCEPT on the revised plan (`1490cc43`). All four blocking findings and both advisory findings were resolved. The reviewer also checked the owner-only PR example, held it for the distinction between ownership and activation, then accepted the corrected example and AP-8 fixture at `b5c67915`. These are planning verdicts.

**Taste / UX check:** At AP-2 use the T route to check whether an operator can distinguish assigned, working, sleeping, stale and cleanup pending, and identify the next safe action. Presentation only. No delivery review round.

**Proof and limits:** Require the [completion scenario](plan.md#completion) and named failure cases. An offline provider proves the protocol. Live AWS safety requires its own approved qualification, including proof that all mutating paths honor the allocation generation.

**Review rounds:** One independent RS1 on ownership and one independent R on the integrated candidate, limited to one round each on the review route. [Registration #1247](https://github.com/banodoco/otto/pull/1247) uses the [standing approval for equivalent registrations](https://github.com/banodoco/otto/pull/1215). The planning critique consumes neither.

**Run start:** `AP-D1` **approved** (owner, 30 December 2026, [`#174/8206695931`](https://github.com/banodoco/otto/issues/174#issuecomment-8206695931)): home and run authorized — one dedicated, time-bounded `t3.medium` EC2 Codex manager to start `AP-1`, within fleet limits, off base `origin/main@4fa1e789` — **awaiting the operator-host `omp-fleet` launch receipt before the `AP-1` claim**. `#175` tracks the lease and the Lead owns cleanup follow-through (verify state, reconcile work/ownership and preserve recoverable work before any reuse or replacement, tracked through completion). No local `AP-1` worker starts on `#175`'s host. `AP-D2` and production rollout stay **held**.

**Phase:** planning

## Dependencies and ownership

Read the task evidence and latest ruling alongside the project header. This snapshot covers Otto main at `e266ab7da39897bc18d661953dbb761f4ae76012`. Recheck before assignment.

| Work | Current evidence | Boundary |
| --- | --- | --- |
| [Shared coordination](../workspace-runtime-and-coordination/tasks.md) and [P4](../p4-headless-runtime-and-relay-boundary/tasks.md) | WR-2 and [P4-2a](https://github.com/banodoco/otto/pull/1199) landed. P4-2b and P4-4 remain open in the task record. | Use the one Git writer. Agree migration and file ownership with P4 before changing runtime callers. Consume its provider port. Preserve the RS4 and P4-6 gates for live controller transfer. |
| [Startup](../managed-worker-startup/tasks.md), [recovery](../session-history-and-recovery/tasks.md) and [retirement](../managed-worker-retirement/tasks.md) | WS-2, SR-2 and RT-3/4 have implementations. The [Fleet check-in](https://github.com/banodoco/otto/issues/422#issuecomment-8202276862) reports a parked lane. The [startup](https://github.com/banodoco/otto/issues/423#issuecomment-7962881287) and [retirement](https://github.com/banodoco/otto/issues/427#issuecomment-7962978256) reviews recorded HOLD on earlier revisions. | Reuse launch, checkpoint, drain and readback. Reconcile holds against accepted fixes. Fleet retains `deploy/aws/`, provider enforcement and [paid qualification](../fleet-qualification/tasks.md). Unsupported host operations stay disabled. |
| [Controller proposal](../otto-controller/plan.md) | Its header still says queued. [P4-5a and P4-6b](../p4-headless-runtime-and-relay-boundary/tasks.md) already cover CT-1/2/4. [Communications](../comms-lines-and-cli/inputs.md) records where CT-3/7 moved. | Work with [the controller owner](https://github.com/banodoco/otto/issues/175) through P4’s versioned process interface. Preserve the isolated controller and its schedule fence. Use a fixture for missing events pending an agreed extension. Do not revive the old loop. |
| [Stateless role jobs](../stateless-role-jobs/plan.md) | Queued and unallocated in the [Operational control proposal](../../releases/operational-control.md). | Consume occurrence, attempt, placement and accepted-effect IDs when approved. Bind them to the appointment across jobs. Preserve capability isolation and dedicated Lead pools. |
| [Dispatch](../task-dispatch-and-flow/plan.md) and [Astrid adoption](../astrid-dev-adoption/plan.md) | Astrid uses a marked [MERGED comment](https://github.com/banodoco/astrid-dev/blob/baa5ad71d18f4a499f8c42a20ad144030a7df4e4/scripts/otto_dev.py#L3768-L3786) for an individual card. Otto dev uses task events. | Consume verified outcomes from each workspace. The Astrid plan-complete transition, or an authorized standalone completion, controls project closure. Keep Astrid changes and release placement in that workspace. |

## Path reservations

Until each holder merges, these files stay with their current owner ([placement direction](https://github.com/banodoco/otto/issues/175#issuecomment-8204858881)):

- `#1222` retains exclusive custody of `otto/cli/__init__.py`, `otto/runtime/quick_chat.py`, `otto/wake.py` and `tests/test_unified_thread_contract.py`.
- `P3-F1o` holds `otto/config.py`, `otto/checks.py`, `otto/__init__.py` and `tests/test_strata_dag.py` while in flight.
- `#422` (`fleet-operations`) retains `deploy/aws/**`.

`AP-1` is a read-only specification and fixture card and collides with none of these. `AP-D2` rollout, production changes, live AWS qualification and other release openings stay held.

## Operating contract

- Identify the role by stable workspace identity, canonical role and qualified scope. One active holder at a time. Bind each appointment to its run and holder, including a monotonically increasing version. Validate the assignment on every consequential action. Distinguish the launch grant, active appointment, occurrence, attempt and machine allocation. Preserve original receipts on replay.
- Store the managed slot, reservation, holder version, allocation references, operations and immutable receipts in one versioned `appointments.json` in the existing coordination tree. Compare the expected head and replace that document in a single tree update per transition while preserving siblings. One authority owns each fact. Keep task leases and schedule slots separate. Recheck appointment and allocation versions at the point of execution, including a delayed wake. Expiry never confers a role.
- Require a tested private remote with conditional writes and protected history. Bind managed readers to an initialized identity and trusted history. Missing, rewound, conflicting or unprovable state suspends admission until reconciliation. No fallback to a local claim. Before switching, inventory and resolve legacy claims, fence earlier writers and verify the imported holders. Reversal pauses admission and reconciles live allocations before restoring one writer. Standalone local work remains available outside shared scope.
- Record intent before provisioning, staging or disposal. Persist accepted command IDs immediately. On uncertain outcomes reconcile the same operation before retry. Require fleet enforcement against reassignment during drain. Capture recoverable evidence off-host. Read back the host independently. Stop retains storage. Terminate only an exclusively leased, explicitly disposable host.
- Keep exact identifiers, commands, private evidence and provider bindings in restricted storage. Put opaque references, reasons, timestamps and evidence digests in shared history. Never copy credentials, raw prompts or transcripts onto a board. Preserve the existing broker. Bind the release-lead alias, initiative guidance, scope checks and board policy in the selected pack. Follow [Build on Otto](https://github.com/banodoco/otto/blob/e266ab7da39897bc18d661953dbb761f4ae76012/guidance/workstreams/building-on-otto.md) and the [layer boundary](../../technical-philosophy.md).

## Planning review

| Finding on the initial draft | Disposition |
| --- | --- |
| 1. Blocking. The controller assignment could duplicate retired CT work. | Adopted. AP-7 integrates at P4’s process boundary. The dependencies above name the owner, shadow limits and transfer gate. |
| 2. Blocking. [Separate writes and expiry](https://github.com/banodoco/otto/blob/e266ab7da39897bc18d661953dbb761f4ae76012/otto/runtime/github_authority.py) can lose custody. | Adopted. AP-3 uses one document and tests missing history, interrupted writes and stale admission across the [separate schedule ref](https://github.com/banodoco/otto/blob/e266ab7da39897bc18d661953dbb761f4ae76012/otto/controller/fence.py). |
| 3. Blocking. [Stopping a task](https://github.com/banodoco/otto/blob/e266ab7da39897bc18d661953dbb761f4ae76012/deploy/aws/driver/ec2_task_driver.py) can power down the entire host. | Adopted. AP-4 and AP-6 exercise the actual adapter with a counting transport and protect [the four-call task interface](https://github.com/banodoco/otto/blob/e266ab7da39897bc18d661953dbb761f4ae76012/otto/dedication.py). |
| 4. Blocking. The [parser](https://github.com/banodoco/otto/blob/e266ab7da39897bc18d661953dbb761f4ae76012/otto/bootstrap/command_tree.py) omits initiative lead. [Scope resolution](https://github.com/banodoco/otto/blob/e266ab7da39897bc18d661953dbb761f4ae76012/otto/runtime/launch.py) treats a manager target as a lane. | Adopted. AP-1 and AP-5 require explicit pack and parser coverage for all four roles, including standalone projects. |
| 5. Advisory. The successor’s lifetime was ambiguous. | Adopted. The completion scenario separates stale actions, verified same-run close and reopening. |
| 6. Advisory. Missing inventory and late cleanup could be hidden. | Adopted. AP-2 reconciles both directions. AP-7 confirms cleanup after a closed board without reposting. |

## Agent workflow and consolidation

A separate Astra Max walk-through and six independent DeepSeek reviews examined filing, ownership, custody, visibility, fleet operations and the agent interface. A disposable checkout using the dev pin reproduced these cases.

- `otto new project` created the three local records and refreshed navigation. The review checker still required a manifest entry. The workspace listed task acceptance, claim and release transitions. The [optional project claim template](https://github.com/banodoco/otto/blob/e266ab7da39897bc18d661953dbb761f4ae76012/templates/dispatch/project-claim.toml) was absent from that list.
- One controller accepted the first claimant, returned the same receipt on replay and refused a competitor for that grant. A second clean controller accepted a different claimant at version one for the same role. A manual dry run also left a pending grant. No remote or live host was involved.
- [Generated briefs](https://github.com/banodoco/otto/blob/e266ab7da39897bc18d661953dbb761f4ae76012/otto/runtime/brief.py) say redemption posts a marker. [Session instructions](https://github.com/banodoco/otto/blob/e266ab7da39897bc18d661953dbb761f4ae76012/guidance/workstreams/start-session.md) tell the recipient to post the receipt. The [claim command](https://github.com/banodoco/otto/blob/e266ab7da39897bc18d661953dbb761f4ae76012/otto/cli/__init__.py) prints or saves it. AP-5 and AP-7 must converge on one sender and consistent guidance.

| Fact | Authoritative source | Consumer |
| --- | --- | --- |
| Project owner and activation | Accepted workspace records and run authority | The launcher checks the exact revision and holds. |
| Current holder and right to act | One managed appointment update at the shared Git ref | AP-2, [Pulse](https://github.com/banodoco/otto/blob/e266ab7da39897bc18d661953dbb761f4ae76012/docs/pulse.md) and [the directory](https://github.com/banodoco/otto/blob/e266ab7da39897bc18d661953dbb761f4ae76012/otto/runtime/directory.py) read the same projection. An old receipt alone confers no permission. |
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
