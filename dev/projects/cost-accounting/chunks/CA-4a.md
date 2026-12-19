# CA-4a — AWS EC2 accounting contract (`aws_contract.md`)

[Plan](../plan.md) · [Tasks](../tasks.md) · [Inputs](../inputs.md#owner-decisions)

Route `S`. Depends on `CA-1a`. Gated on D4 (the maintained IaC repository). Reviewed at `RS2` before `CA-4b`.

## Deliverables

- `otto/accounting/aws_contract.md` — the versioned contract.
- `otto/accounting/schema.py` — the shared schema additions the contract binds to.

## Contract contents

- **Versioned IAM delta:** least privilege for an isolated private S3 prefix outside `workspace/*` (`accounting-private/`), job-bound write-once chunks, and a usage-only projection that excludes prompts and secrets. Zero billing IAM permissions (no Cost Explorer, no Pricing API), preserving the AW-3 boundary in `otto/deploy/aws/driver/transport.py` whose `ALLOWED_CALLS` is `{RunTask, DescribeTasks, ListTasks, StopTask}`.
- **Versioned `JobDocument` v2:** bounded flush and bounded read, with the job id bound to its chunks.
- **Controller v2:** a pre-cap drain, refusal of an out-of-contract write, and an explicit override, alongside v1 rollback.
- **Post-removal host/volume clock:** the schema for charging a host and its EBS volume after removal, once per boot.
- **Isolation boundary:** the S3 prefix lives outside `workspace/*`, so user outputs under `workspace/jobs/<job_id>/` are never overwritten.

## Coverage

The contract must cover:

- Every submitter: `ec2_cli.py`, `ec2_task_driver.py`, `ec2_fleet_transport.py`, `personal-relay/relay/fleet.py`.
- The stop/terminate bypass paths, including the Lambda controller (`lambda-code/index.py`) and the SSM `JobDocument`.
- The S3 isolation boundary and the v1 rollback.

## Negative tests

- The contract names every submitter and every stop/terminate path.
- The isolation prefix is outside `workspace/*`.
- The projection excludes prompts and secrets.
- A v1 rollback leaves the live stack unchanged.
- `RS2` records a route `review` `ACCEPT` in [inputs.md](../inputs.md#owner-decisions) before `CA-4b`.

## Proof

The contract covers every submitter, the stop/terminate bypass, the S3 isolation boundary and the v1 rollback cleanly for `RS2`.
