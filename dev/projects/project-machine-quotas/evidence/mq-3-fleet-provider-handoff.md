# MQ-3 — Fleet writer and provider handoff

**Card:** [MQ-3](../tasks.md). **Built on:** `536275c8`. **For:** Fleet Operations ([#422](https://github.com/banodoco/otto/issues/422)), before MQ-7. **Method:** offline tests against a counting provider. No AWS account, live store or deployed function was contacted.

**Finding.** `otto/hosts/fleet_quota_writer.py` reserves the slot, the full cost and the provider token before it buys anything. It is wired to nothing, and production is off. It cannot drive the deployed fleet function yet: that function does not accept the saved token and forgets hosts as they terminate. Fleet Operations must close the [gaps below](#provider-port-to-ec2-transport) first.

## Interface

`FleetQuotaWriter(config, store, provider, authority, writer, clock)`. Controllers keep no state. All of them share one store and one writer identity.

| Call | Effect | Who may call |
| --- | --- | --- |
| `reserve_and_launch(request)` | Returns the demand's one machine, buying it if there is none. Repeat it with the same identity after any failure | An actor the authority accepts |
| `transfer_allocation(transfer)` | Moves the charge in one write, or records the refusal and changes nothing else | An actor the authority accepts for both scopes |
| `stop_host`, `release_host` | Ask the provider to stop or dispose of the whole host. The slot stays held | An actor the authority accepts |
| `cancel_before_launch` | Withdraws a reservation that never reached a launch attempt | An actor the authority accepts |
| `recover`, `mark_stopped`, `confirm_released`, `reconcile_storage`, `confirm_donor_returned` | Record evidence read from the provider or the authority | Any process running as the current writer |

`FleetQuotaStore.provision`, `activate` and `fence` are protected operations. Access to the store file is what authorises them.

**States between a write and a purchase.** `reserved` means no launch was attempted. The attempt is saved as `uncertain` before the paid call and stays so until the provider answers. A retry reads the provider by the saved token first. It buys again only with that token, within one hour of the first attempt, inside the approved lifetime and with a complete inventory. Otherwise the slot stays held.

**Release.** Only a provider readback of `terminated` or `pooled` frees a slot. `verified_by_provider=True` is required but is not evidence, because the writer always reads the provider itself.

**Transfer.** The donor's slot stays blocked after the move. It returns when the authority reports the donor's custody ended, or on verified release of the machine. A parent both lanes share counts the machine once.

## Protected configuration

One JSON document, drafted with `ProtectedFleetConfig(...).to_bytes()`:

| Field | Meaning |
| --- | --- |
| `schema` | `1` |
| `policy_version` | Must rise with every change |
| `expires_at` | Epoch seconds. New starts stop then. Cleanup continues |
| `ceilings` | `{"workspace:studio": 4, "release:studio/r1": 3, "lane:studio/A": 2}`. Every level a request names needs one. Zero pauses a scope |
| `cost_bounds` | `max_machine_hours`, `max_storage_gib`, `max_lease_seconds`, `max_total_lifetime_seconds`, plus `host_class` and two display rates |
| `allowed_host_classes` | Hours are not weighted by class, so list one class for the pilot |
| `provider_contract_version` | `machine-provider/1` |
| `production_enabled` | `false` when absent |

The owner reviews the exact bytes and supplies their SHA-256 separately from the file. `load(path, expected_sha256, agent_roots=..., now=...)` refuses:

- a different digest (`config-digest-mismatch`)
- a file inside an agent-editable root, writable by the running user, group or others, or in a replaceable directory (`config-agent-writable`)
- an expired document (`config-expired`), unless loaded with `cleanup_only=True`

The store records the active digest. A controller holding any other configuration is refused at its next write, so two controllers cannot decide under different ceilings.

**Live providers.** Any provider not marked `fixture = True` is refused with `production-disabled` when the writer is created. Enabling one takes both `production_enabled: true` and a configuration loaded from its protected file. That is an owner decision for MQ-7, not part of this handoff.

## Provider port to EC2 transport

The port follows P4-4: it selects and reads machines and runs no task. `Ec2TransportAdapterSpec` holds this mapping onto `deploy/aws/driver/ec2_fleet_transport.py`. No adapter is supplied.

| Port method | Transport today | Missing |
| --- | --- | --- |
| `provision` | `launch_host`. The allocation ID is a valid host name | The function creates its own token (`fleet-baseline/controller/index.py`). It accepts no caller token, lease or disk size |
| `describe_by_token` | `list_hosts` | Replies omit the token. Terminating hosts disappear |
| `list_inventory` | `list_hosts` | No completeness flag or disk size. Listing can write the function's table |
| `stop_host` | `stop_host` | None |
| `release_host` | `terminate_host` | The host is forgotten at `shutting-down`, before `terminated` can be read |
| `reconcile_storage` | None | Host-ops `inventory` lists attached volumes only, and reports an EC2 read failure as an empty fleet |

**AP-4 separation.** Host operations stay on this port. AW-3's `run_task`, `describe_tasks`, `list_tasks` and `stop_task` are unchanged, and a test pins their signatures. AW-3's `stop_task` can still stop a whole host without asking this writer. MQ-5 owns that protection.

## What Fleet Operations must deliver before MQ-7

1. **Confirm the deployed writer.** Record the live function revision, table, IAM role, deployment source and rollback owner. The baseline README records a live 50-slot cap beside an 8-slot stack template.
2. **Choose where the writer runs.** The SQLite store needs one host with a local disk. Its log does not work on EFS or any network filesystem. Controllers on several hosts, or in Lambda, need the same transactions ported to DynamoDB and the race tests rerun against it.
3. **Close the provider gaps.** Accept and return the caller's `ClientToken`. Accept the lease and disk size. Return complete, read-only inventory. Keep a terminated host readable until its release is recorded. Report every surviving volume.
4. **Confirm the token period.** The writer assumes EC2 honours a repeated token for one hour (`PROVISION_RETRY_SECONDS`). Lower it if the provider guarantees less.
5. **Install the configuration.** Use a root-owned file outside every checkout, with the digest supplied through reviewed deployment settings.
6. **Remove the other buyers.** The store's fence stops only writers that use this store. Withdraw `RunInstances`, `StartInstances` and `TerminateInstances` from every other managed role. Route or disable calibration launches, operator starts, the scheduled tick's restarts and direct CLI launches. The port has no start call, so a restart has no admission path yet.
7. **Back up the store** and test a restore. A restored older copy can miss a purchase, so compare it with the full inventory before allowing starts.

## Left to later cards

- **MQ-4** supplies `AppointmentAuthority`. Both of its calls run inside the write transaction, so it must answer quickly. No implementation here grants anything.
- **MQ-5** fences work on a host before it is stopped or released. A stop authorised just before a transfer can still arrive after it.
- **MQ-7** imports known hosts. Until then, machines the store does not recognise are not counted.
- Lease renewal, pooled-machine reuse and transfers between workspaces are not implemented.

## Proof

```bash
python3 -B -m unittest tests/test_fleet_quota_writer.py tests/test_worker_limits.py tests/test_strata_dag.py
```

| Obligation | Test class |
| --- | --- |
| Last lane, release and workspace slot, exact budget, three separate processes | `TwoControllersRace` |
| Replay, lost reply, original token, late redelivery | `ReplayAndIdentity` |
| A crash at each launch write, and during release and transfer | `FaultsAtEveryBoundary` |
| Stopped and uncertain stay counted, release once, storage and history | `SlotsReturnOnEvidence` |
| Donor blocked until return, full destination changes neither side | `Transfers` |
| Production off, digest and file checks | `ProtectedConfiguration` |
| One writer, stale configuration, fencing | `OneProtectedWriter` |
| AW-3 signatures and transport methods | `DeployedInterfaces` |
