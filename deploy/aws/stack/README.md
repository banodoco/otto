# AWS worker stack (AW-4)

Provisioning and teardown for the managed worker AWS environment. It reconciles
the [AW-1 deployment manifest](../plan/README.md) against an injected provider
and enforces the [AWS deployment and removal checklist](../../../dev/releases/managed-workers/aws.md)
offline.

This is the AW-4 deliverable: *provision and remove the stack*. It performs no
AWS calls, opens no sockets and imports no AWS SDK. Live account identity and
quota are confirmed separately at the live preflight gate; the paid exercise is
FQ-5/M3.

| Module | Purpose |
| --- | --- |
| `provisioner.py` | `StackProvisioner` (plan, apply, teardown, remaining) and `ExpiryHandler` |
| `simulator.py` | `SimulatedStack`, the offline three-call provider used by the proof |
| `model.py` | `Resource`, `StackState`, `ApplyResult`, `TeardownReport` |
| `errors.py` | `PlanRefused`, `ForeignResource`, `UnknownDeployment`, `TeardownBusy` |

## The transport seam

The provisioner only ever makes three provider calls, injected at construction:
`create(resource, deployment_id)`, `delete(resource_id)` and `list()`. A live
deployment supplies a real transport at the M3 gate; the proof supplies
`SimulatedStack`.

## Guarantees

- **Apply twice reconciles.** The first pass creates each missing owned
  resource; a second pass over the same manifest creates nothing
  (`plan_fingerprint` binds the pass to one plan).
- **Partial apply stays owed.** A create that fails — or is applied and then
  loses its reply — is reconciled by identity: a lost reply is *present* and is
  never launched twice, a definite failure stays in `remaining` and the next
  pass creates only what is missing. Shared resources are never created or
  removed by this deployment.
- **Teardown preserves.** Only owned, `delete_on_teardown`, non
  `persist_at_zero` resources are removed. Shared network/storage and retained
  evidence (persistent log groups) survive, a foreign deployment's resources
  are itemised (never deleted), and `owned_running` must be empty for a clean
  removal.
- **Coordinator-free expiry.** `ExpiryHandler` reads only the retained state
  file — the deadline and the resource inventory — so an independent scheduled
  job removes an expired deployment while the coordinator is down. It returns
  `None` before the deadline.
- **One winner.** Apply, teardown and expiry serialize on an exclusive `flock`
  plus an in-process reentrant lock, so two concurrent teardowns cannot
  double-delete.

## Usage

```sh
python3 deploy/aws/stack/provisioner.py plan manifest.json
python3 deploy/aws/stack/provisioner.py plan manifest.toml --json
```

The `plan` command exits `0` and prints the AW-1 preview, or exits `2` and
prints every rejection code to stderr. Apply, teardown and expiry are driven
programmatically with an injected transport:

```python
from stack import StackProvisioner, ExpiryHandler, SimulatedStack

provider = SimulatedStack()
provisioner = StackProvisioner(provider, "/var/lib/otto/stack/aw-dev-0001.json")
result = provisioner.apply(manifest)          # idempotent
report = provisioner.teardown(manifest, actor="fleet-ops")

# The scheduled expiry lambda:
ExpiryHandler(provider, "/var/lib/otto/stack/aw-dev-0001.json").run()
```

## Offline guarantee

`MODE == "offline"`. The package imports only the standard library and never
calls AWS. The focused proof in `tests/aws/test_cleanup.py` blocks sockets and
asserts the module sources contain no `boto3`/`botocore` reference.

## Out of scope

Live account identity and quota, the real `RunTask`/`StopTask` calls (AW-3) and
the paid two-worker M3 trial belong to the live gate. This package only plans,
applies and removes a stack against an injected provider.
