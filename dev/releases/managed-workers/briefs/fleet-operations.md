# Fleet operations

<!-- block:delivery-links:start -->
<!-- Generated view: delivery-links-lane-fleet-operations; sources: release, lane and project records. Do not edit. -->
[Strategy](../../../strategy.md) · [Managed workers](../../managed-workers.md) (active) · [AWS worker environment](../../../projects/aws-worker-environment/plan.md) · [Astrid Dev implementation and fleet qualification](../../../projects/fleet-qualification/plan.md) · [Managed worker retirement](../../../projects/managed-worker-retirement/plan.md) · [Managed worker startup](../../../projects/managed-worker-startup/plan.md) · [Session history and recovery](../../../projects/session-history-and-recovery/plan.md) · [Main and subagent log backup](../../../projects/session-log-backup/plan.md) · [Shared GitHub reads](../../../projects/shared-github-reads/plan.md)
<!-- block:delivery-links:end -->

**Lane:** fleet-operations

**Release:** [managed-workers](../../managed-workers.md)

**Status:** active

**Board:** [Fleet operations #422](https://github.com/banodoco/otto/issues/422).

**State:** The [owner handoff](https://github.com/banodoco/otto/issues/174#issuecomment-7782920746) assigned Fleet execution to Cloud on 16 December 2026. The [GH-1 launch](https://github.com/banodoco/otto/issues/422#issuecomment-7783287666) exercised one local author slot. Check the current journal before assigning work.

**Advisor:** The [release advisory lead](../../managed-workers.md), `otto-lead`. Send focused exceptions with evidence and a recommendation. Routine sequencing stays with the orchestrator. Keep independent verdicts separate.

**Orchestrator:** `fleet-orchestrator`, the owner-directed Codex session named in the [owner handoff](https://github.com/banodoco/otto/issues/174#issuecomment-7782920746).

**Dispatcher:** `fleet-dispatcher` on the [Cloud host](https://github.com/banodoco/otto/issues/422#issuecomment-7782963019) for all seven projects. The previous dispatcher [reported zero open effects](https://github.com/banodoco/otto/issues/422#issuecomment-7782343537) and holds no Fleet assignments.

**Default start path:** [Programmatic dispatch](../dispatch.md) for all seven projects by owner decision, 16 December 2026. A grant and named dispatcher are still required. Existing projects outside this lane retain their assignments.

**First handoff:** The [starter ruling](https://github.com/banodoco/otto/issues/174#issuecomment-7773367090) permits read-only, records and authoring assignments while `otto-lead` retains FQ-0 readback. The RPC identity and Fleet reader checks still gate connecting to or controlling a live managed worker. Each author receives a separate grant, reservation, deadline and return channel.

## Separate worker tasks from review stops

Use the project ID with every task ID, especially the repeated R rows. The seven R rows and startup RS1 are independent review stops. Their N route covers evidence collection only. Bind the independent review route from [`model-routing.yaml`](../../../model-routing.yaml) (`review`) for the verdict, record the exact revision and findings, and exclude those eight rows from worker grants. FQ-0 belongs to the release lead. An unassigned role, unavailable dispatcher or unresolved dependency holds the affected work. No implicit manual fallback is allowed.

## Coordination boards

Lead: [#174](https://github.com/banodoco/otto/issues/174). Lane: [#422](https://github.com/banodoco/otto/issues/422).

| Project | Board |
| --- | --- |
| managed-worker-startup | [#423](https://github.com/banodoco/otto/issues/423) |
| shared-github-reads | [#424](https://github.com/banodoco/otto/issues/424) |
| session-log-backup | [#425](https://github.com/banodoco/otto/issues/425) |
| session-history-and-recovery | [#426](https://github.com/banodoco/otto/issues/426) |
| managed-worker-retirement | [#427](https://github.com/banodoco/otto/issues/427) |
| aws-worker-environment | [#428](https://github.com/banodoco/otto/issues/428) |
| fleet-qualification | [#429](https://github.com/banodoco/otto/issues/429) |

These are setup records, not grants. Bind the actual sessions and read cursors before dispatch; a board's existence does not establish a dispatcher wake or reservation.

## How to run it

Start with the [orchestrator handoff and offline drill](../orchestrator.md). Inspect the effective skills and controller before any assignment.

Appoint one orchestrator for the joined demonstration and one dispatcher for the lane. The dispatcher checks the current upstream revisions, accepted scope, capacity, review allowance and exclusive custody before granting work. Use the existing Lead and board procedures when assigned. Record task progress only in the project packs. Publish short evidence links on the board.

The delivery graph declares membership. It does not enforce cross-project prerequisites. At this planning revision Otto dev has no declared dispatch configuration and the local dispatcher guard knows only the incumbent roles. Resolve the supported dispatch path and validate it on a copy before automated grants. Check the installed dispatcher against the actor keys in [#408](https://github.com/banodoco/otto/pull/408) and the separate owner approvals in [#406](https://github.com/banodoco/otto/pull/406). A controller branch may differ from the installed version. Reconcile [#371](https://github.com/banodoco/otto/pull/371) and [#304](https://github.com/banodoco/otto/pull/304) first. Do not invent a parallel scheduler or assign another lane's identity.

## Projects and joins

[Implementation sources and reuse decisions](../reuse.md) identify components to adapt, tests to borrow and boundaries to retain. Verify the installed revision at dispatch. The Astrid implementation is owned by FQ-1 through FQ-1c and FQ-2. A separate consumer release controls landing and rollout.

| Project | Start independently | Required evidence before the join |
| --- | --- | --- |
| [Astrid implementation and qualification](../../../projects/fleet-qualification/tasks.md) | FQ-0 proves dispatch readiness. FQ-1 prepares the real Astrid install and fixture. | FQ-1a needs WS-2 and GH-2. FQ-1b needs WS-3a, LB-3, SR-1a and SR-2. FQ-1c needs SR-3, SR-4 and RT-3. FQ-2 requires the startup, backup and recovery reviews plus the joined Astrid implementation. FQ-3 needs GH-3 and its review. FQ-3a can use the completed FQ-2 fixtures independently of FQ-3 and FQ-4. FQ-4 needs the AW-4 and RT-4 reviews. FQ-5 needs the live trial grant. |
| [Managed worker startup](../../../projects/managed-worker-startup/tasks.md) | WS-1 resolves the cold-start path against a disposable Otto assignment. | WS-1a renders the reviewed assignment. WS-2 verifies the first prompt. WS-3a binds helper grants to the same authority. |
| [Shared GitHub reads](../../../projects/shared-github-reads/tasks.md) | GH-1 reproduces the request burst and maps the bypasses. | GH-2 needs a receiver revision that passes shutdown and same-session resume on the selected host. GH-3 can run against a simulated receiver. |
| [Main and subagent log backup](../../../projects/session-log-backup/tasks.md) | LB-1 inventories existing local and remote capture on both OMP versions. | LB-2 uses the reviewed worker identity. LB-3 and LB-4 use disposable storage. The live S3 restoration test belongs to FQ-5. |
| [Session history and recovery](../../../projects/session-history-and-recovery/tasks.md) | SR-1 maps a sample manifest to an assignment. SR-1a joins LB-2 lifecycle evidence to the WS-3a helper receipt. | SR-2 joins the approved WS-1 identity and LB-3 manifest. SR-3 consumes LB-4 restore evidence, the WS-2 launch receipt and GH-2 original delivery receipt. SR-4 uses the SR-2 checkpoint and GH-2 replay fixture to prepare the next check-in. |
| [Managed worker retirement](../../../projects/managed-worker-retirement/tasks.md) | RT-1 replays synthetic health signals against the [stop policy](../retirement.md). | RT-2 needs WS-3 and the reviewed identity. RT-3 needs GH-2, LB-3 and SR-2. RT-4 uses AW-3 and simulated provider outcomes. |
| [AWS worker environment](../../../projects/aws-worker-environment/tasks.md) | AW-1 prepares the offline [AWS plan](../aws.md). | AW-2 uses the installer fixture from FQ-1. AW-3 consumes the reviewed WS-1 contract. AW-4 needs the RT-3 decision interface. |

Run the independent starts in parallel when capacity permits. Use one worker per substantial outcome, with a separate verifier for joined evidence. Keep the existing DeepSeek receiver experiment as input, record its exact accepted diff and rerun its tests. The experiment has no custody of this lane. Use approved routes at dispatch. Capture usage for later analysis.

**Critical path.** Start the consumer fixture on day one. Join cold launch with the session index for M0. M1 joins verified admission, off-machine logs, a durable work checkpoint, explicit recovery and controlled drain on the real Astrid command path. A slower receiver can hold that join. A shared read service and the first M1 rehearsal need only the board path. Finish the other expensive queries before M2. Keep paid compute off the local path.

## Existing work that stays with its owners

- [Workspace environments](../../../projects/workspace-environments/plan.md) asks what can be prepared after a shell exists. Feed back missing capabilities to WE-1. Reuse the Astrid script now. No generic installer rewrite.
- [Hosts and boards](../../../projects/agent-hosts-and-boards/tasks.md) supplies HB-2 read and delivery, HB-3 host lifetime, HB-4 health, HB-5 usage where available and HB-6 readiness. [Dispatch](../../../projects/task-dispatch-and-flow/tasks.md) owns admission and custody. Preserve [host handover rules](../../../hosts/README.md). [#383](https://github.com/banodoco/otto/pull/383) may change the handover.
- Recheck [worker profiles #388](https://github.com/banodoco/otto/pull/388), [dispatch rules #391](https://github.com/banodoco/otto/pull/391) and [bounded autonomy #287](https://github.com/banodoco/otto/pull/287) before implementing any provider capacity or trigger policy. Remove any covered scope through the amendment procedure. A draft PR is not an installed dependency.
- [Astrid adoption](../../../projects/astrid-dev-adoption/plan.md) and [#389](https://github.com/banodoco/otto/pull/389) govern related consumer changes. Keep HB-9, TD-5b and SW-9 prerequisites intact where applicable. A new lane cannot move an incumbent, repin a workspace or retire an existing dispatcher.

## Assigned cross-release support — `P4-5a` deployment and contention proof (owner assignment, 23 December 2026)

This lane **supports** architecture-consolidation's **Track X** relay/controller sunset ([P4 — headless runtime and relay boundary](../../../projects/p4-headless-runtime-and-relay-boundary/tasks.md)), executed on the [transitions-and-dispatch lane](../../dispatch-mechanism/briefs/transitions-and-dispatch.md) under owner authorization of 23 December 2026.

- **Scope of the support.** Deployment of the **`otto/controller/**`** leaf — `python -m otto.controller` under a `systemd --user` unit on Linux and an observer-only `launchd` agent on macOS — and the **two-host contention proof** on the real `refs/otto/coordination` ref.
- **Where the work is proved.** `P4-5a` (fence) and `P4-6b` (packaging + credentialless shadow) own the proofs; this lane supplies the **hosts and the real deployment surface**, and does not author the fence.
- **Boundary.** No provider caller, IAM policy or capacity change is authorized here beyond what the existing fleet assignments already grant. `deploy/aws/**` remains custodied per-file under this lane; P4's provider-port card is read-only against those files and any edit is a handoff to the owning card.
- **Gate.** The controller holds **zero launch credentials** until `RS4` returns `ACCEPT`. Support work must not create a production slot claim on the shadow host.

## Lane check-in and handoff

At each agreed check-in the orchestrator reconciles reservations with actual holders and provider inventory. Report the last completed milestone, open effects, blockers and next actor. Recheck the relevant board cursors at handoff. Link each project head, proof, remaining claims and rollback. Preserve original IDs across resumes. A task row is the only progress record. Use the [managed worker brief and delegation rules](../dispatch.md) for every launch. Follow the [issue handoff and retrospective accounting rules](../issues.md) for GH-2, SR-1, SR-4 and FQ-1b through FQ-3a.

Use project branches named `project/<project-slug>` from the exact agreed base at dispatch. Astrid implementation and tests stay in banodoco/astrid-dev. Work against a disposable candidate until consumer release authority is recorded. Link the exact change set to this lane. Startup owns the attempt contract, log backup owns the session tree and archive manifest, recovery owns work checkpoints, retirement owns stop decisions and AWS owns the provider calls. Qualification consumes these public interfaces. Reprove the affected joins if a shared interface changes.

## Stop and recovery

Follow the [retirement policy](../retirement.md) and [AWS checklist](../aws.md).

Pause new grants on ambiguous custody, lost coordinator state, unavailable authorization or unverified capacity. Reconcile outstanding effects before retry. A timeout is a health signal. Require confirmed release or transfer, fresh admission and a new generation for a successor. Leave an unknown original receipt unresolved until readback establishes the outcome. Never deliver an old envelope to a successor. Drain and verify shutdown on cancellation.

## Relationships

| Relation | Target | Role |
| --- | --- | --- |
| includes-project | project:managed-worker-startup | included |
| includes-project | project:shared-github-reads | included |
| includes-project | project:session-log-backup | included |
| includes-project | project:session-history-and-recovery | included |
| includes-project | project:managed-worker-retirement | included |
| includes-project | project:aws-worker-environment | included |
| includes-project | project:fleet-qualification | included |
