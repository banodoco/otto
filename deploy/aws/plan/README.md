# AWS worker deployment plan (AW-1)

Offline planner for the managed worker AWS environment. It turns an explicit
*deployment manifest* into a **resource and lifetime preview** and refuses a
manifest that breaks the [AWS deployment and removal checklist](../../../dev/releases/managed-workers/aws.md).

This is the AW-1 deliverable: *describe the deployment*. It performs no AWS
calls, opens no sockets and imports no AWS SDK. Live account identity, quota
and connectivity are confirmed separately at the live preflight gate. The
preview exists so an operator can review and refuse a plan before any account
is touched.

## Usage

```sh
python3 deploy/aws/plan/preview.py manifest.json
python3 deploy/aws/plan/preview.py manifest.toml --json
```

The command exits `0` and prints the preview for a valid manifest, or exits `2`
and prints every rejection to stderr for an invalid one. `--json` emits the
structured preview used by tooling.

## Manifest schema

A manifest is a plain JSON or TOML mapping. Fields mirror the checklist's
"Before apply" list.

| Field | Meaning |
| --- | --- |
| `deployment_id` | Stable identity for this deployment |
| `account.id`, `account.name` | Target account; the name must not be blank |
| `region` | Target region; must be in the approved set |
| `pool_owner` | Who owns the worker pool |
| `cleanup_owner` | Who owns teardown |
| `escalation_owner` | Who receives escalations |
| `stop_authority` | Who may stop a running task |
| `permitted_repositories` | Repositories the worker may read |
| `image.repository`, `image.digest` | Immutable image identity |
| `task.vcpu`, `task.memory_mib`, `task.max_parallelism` | Task shape and bound |
| `quota.available_vcpu`, `quota.available_memory_mib` | Live quota readback |
| `network.vpc_id`, `network.subnets[]`, `network.egress` | Approved networking |
| `network.endpoints`, `network.cross_region_transfer`, `network.public_addresses` | Previewed network effects |
| `lifetime.max_seconds` | Bounded attempt lifetime |
| `lifetime.cleanup_deadline_seconds` | Cleanup deadline |
| `lifetime.expiry_handler` | Independent expiry handler |
| `model_routes` | Selected model routes |
| `attempt_limits.max_attempts` | Attempt bound |
| `resources[]` | Inventory of owned vs shared resources |

Each `resources[]` entry is `{id, kind, ownership, persist_at_zero, delete_on_teardown}`,
where `ownership` is `owned` or `shared`.

## Checklist mapping

The planner rejects a manifest that:

- leaves the account **unnamed** (`account.unnamed`);
- targets a **wrong region** (`region.unapproved`);
- has **no cleanup owner** (`cleanup_owner.missing`);
- has **insufficient subnet** free addresses for the parallelism
  (`subnet.insufficient`) or **insufficient quota** for the task shape
  (`quota.insufficient`);
- has an **unbounded lifetime** — missing, non-positive or above the planning
  ceiling (`lifetime.unbounded`);
- has **no stop authority** (`stop_authority.missing`);
- marks a **shared resource for deletion** (`resource.shared_deletion`).

It also refuses a missing required field, an unidentified account, an
unapproved egress choice, an unknown resource ownership, a missing image
digest, missing model routes or an unbounded attempt limit.

## Preview contents

The preview lists the deployment identity, owners, task shape, network effects
and the resource inventory split into `owned` and `shared`, plus the
`persistent_at_zero` set (what survives teardown) and the bounded `lifetime`.
`plan_fingerprint` is a stable SHA-256 of the canonical manifest, so applying
the same plan twice reconciles by identity.

## Offline guarantee

`MODE == "offline"`. The module imports only the standard library and never
calls AWS. The focused proof in `tests/aws/test_plan.py` blocks sockets and
asserts the module source contains no `boto3`/`botocore` reference.

## Out of scope

Live preflight, provisioning, `RunTask`/`StopTask`, image build and teardown
belong to AW-2 through AW-4 and the paid M3 exercise. This planner only
describes and refuses.
