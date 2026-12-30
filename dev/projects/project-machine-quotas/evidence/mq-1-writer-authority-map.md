# MQ-1 — Who writes machine assignments, leases and spend

**Card:** [MQ-1](../tasks.md). **Read at:** `1e33681c` plus the MQ-1 change. **Method:** static reading only. No provider, AWS account or live store was contacted, so nothing here proves what is deployed.

**Finding.** No existing writer can enforce the [allocation contract](../allocation.md). Appointments know the role but not the machine. The fleet controller buys the machine but knows no run, lane or lifetime. MQ-1 defines the missing decision between them in `otto/core/machine_quotas.py`, against a fake provider. It is wired to nothing and creates no live authority.

## Who owns which fact

| Fact | Owner | What MQ-1 does with it |
| --- | --- | --- |
| Accepted run, lane and project state | The project's assignment records | Reads it through `AuthorityReader.assignment`. Never writes it |
| Role holder, session, generation and custody epoch | Role Appointments: `AppointmentStore` and `_bump_custody` in `otto/runtime/launch.py` | Reads it through `AuthorityReader.binding`. The store keeps only the newest session and holder it has served, to refuse older ones |
| What a role may ask for | Standing Permissions. MQ-2 connects it | Represented by role rules in the protected policy |
| Ceilings, slots and approved spend | The owner, through protected Fleet configuration | Held in the quota store. `activate_policy` accepts only a newer version |
| Slot, reserved cost, provider token and machine lifecycle | Fleet | `QuotaReservationStore` is the offline model. MQ-3 must provide the deployed equivalent |
| Which worker runs which task on a machine | Dispatch admission and job permits | Unchanged. A machine grants no task permit |

The [P4-1 inventory](../../p4-headless-runtime-and-relay-boundary/evidence/p4-1-authority-inventory.md) lists 49 durable writers in `otto/`. Its generator still resolves all 49 citations here. It also finds five independent authorities for custody: the coordination ref, the `GitHubBackedAuthority` document, `LeaseStore`, `DedicationStore` and the `launch_custody` epoch in `hosts.json`. MQ-1 adds no sixth. MQ-4 must bind `AuthorityReader` to the one authority P4 leaves in place. The inventory scans `otto/` only, so it does not cover the `deploy/` writers below.

## Existing writers

| Writer | What it durably controls | What it cannot answer | Disposition |
| --- | --- | --- | --- |
| `AppointmentStore.put` (`otto/runtime/launch.py:471`) and `_bump_custody` (`:508`) | One pending appointment per ID, and a rising epoch per role slot | Whether a machine exists or is paid for | **Keep** as assignment authority. MQ-4 joins it by operation ID |
| `AwsEc2Backend` (`otto/runtime/launch.py:1326`) | Nothing. It submits a job to a pinned host, or to one from an injected `on_demand` resolver | Whether that host is reserved for this run | **Gate in MQ-4.** The resolver may return only a reserved machine. No resolver is wired in `otto/` or `deploy/` today |
| `ProviderLimits` (`otto/hosts/worker_limits.py:387`, `:435`) | Slots in one flat pool, freed once on a confirmed stop | Scope, role, run or cost. It frees on a confirmed *stop*, while a machine quota must not | **Keep** for provider use on a host. MQ-1 mirrors its lock, atomic replace and identity triple |
| `CapacityStore` (`otto/packs/delivery/dispatch_capacity.py:1805`, `:1822`) | Worker admission receipts per pool, tied to task custody | Machines. Its slots are concurrent workers | **Keep** separate. Never add the two counts |
| Fleet controller (`deploy/aws/fleet-baseline/controller/index.py:206`, `:266`, `:317`, `:323`) | The only `RunInstances` and `TerminateInstances` caller here, apart from its older copy in the stack template, a client token saved before launch, and a 50-host cap | Run, lane, role, budget or total lifetime | **Extend or replace in MQ-3, fence in MQ-7** |
| Fleet client and CLI (`deploy/aws/driver/ec2_fleet_transport.py:893`, `:911`, `:929`, `:934`, `:939`; `ec2_cli.py:684`) | Nothing. They call the fleet controller | Whether the caller is entitled to the machine | **Gate in MQ-3** at the controller. A client-side check can be bypassed |
| Calibration (`otto/calibration/ec2.py:367`, `:389`) | Its own checkpoints. It adopts a calibration host or launches one | Any quota. It passes no owner, run or lane | **Gate or disable in MQ-7** for managed capacity |
| Scheduled tick (`deploy/aws/controller/tick.py:969`, `:1106`) | Its own intents. It starts and can stop allowed hosts | Whether the host still belongs to the run | **Gate in MQ-3.** Restart must pass the same admission |
| Task driver (`deploy/aws/driver/ec2_task_driver.py:248`) | Stops the whole host to stop one task | Whether another role still uses the host | **Protect in MQ-5** |
| Host broker (`deploy/aws/host-ops/handler.py:723`, `:789`) | Root disk growth and one orphan stop a day, with receipts | Slots. Growth changes storage cost outside any reservation | **Reconcile in MQ-3.** Count grown disks. Its stop frees no slot |
| AWS console or direct API, and the controller stack's own instance (`deploy/aws/controller/template.yaml:242`) | Whatever the operator's AWS access allows | Everything above | **Standalone.** Share physical and cost limits. Never treat as managed without an import |

## Gaps the fleet controller leaves for MQ-3

1. **The lease has no total limit.** `run` and `extend` each move `lease_until` up to 24 hours ahead (`index.py:297`, `:307`) with no lifetime check. MQ-1 reserves the whole approved lifetime at the start.
2. **The owner label is not custody.** `launch`, `run` and `extend` overwrite `owner` with a caller-supplied value (`:262`, `:301`, `:311`). Counting by that label loses the accountable owner.
3. **History disappears.** A host leaves the map once it is terminating (`:234`, `:325`). MQ-1 keeps the record and any surviving storage charge.
4. **Listing can write.** `list` reconciles and saves before it answers (`:241`), so it cannot back a read-only preview.
5. **The name is the identity.** A retry under a new host name buys a second machine. MQ-1 keys on workspace, run and slot.
6. **Source and deployment disagree.** The [baseline README](../../../../deploy/aws/fleet-baseline/README.md) records a live 50-slot cap and an 8-slot stack template. Redeploying the template would change the cap.

## What MQ-3 must supply

- **One conditional write** covering the policy, session and holder fences, demand key, all scope counts and the full cost. The file lock here works on one host only.
- **A provider that is idempotent on the saved token** for as long as an outcome can remain unknown. EC2 client tokens have a limited life, so MQ-3 must bound recovery or keep the slot held.
- **Positive release evidence.** An absent host is not a released one. An unknown launch stays counted until the provider shows it.
- **An activation path only the owner can use.** `activate_policy` checks version order, not the caller.

MQ-7 must import known hosts and fence every gated writer before enabling this path. Until then the preview reports machines it does not recognise as outside the quota and does not count them.

## Assumptions for RS1 to challenge

- Machine-hours are one total for the whole store. They accumulate and never reset. A larger total needs a new policy version.
- A released machine settles to the hours it was held once termination is confirmed. A pooled machine stays charged at its full lifetime or longer until it is deleted.
- A run reassigned to another lane or release gets no machine until its old allocation is released. The old scope keeps the charge. Transfer belongs to MQ-3 and MQ-4.
- An unresolved launch is never repeated after its approved lifetime ends or while the provider inventory is incomplete. It stays charged.
- Storage is limited in GiB. Dollar figures are for display and use the configured rates.
- If a delegating actor loses the broader role, grants that depend on it stop allowing new machines. Existing machines are unaffected.
- Lease renewal, reuse of pooled machines, transfer between scopes and lending are not implemented. They belong to MQ-3 to MQ-5.
