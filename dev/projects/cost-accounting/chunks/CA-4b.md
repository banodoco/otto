# CA-4b — Isolated EC2 3-ring capture, `ingest-s3`, host-boot/EBS clock, teardown, joined E2E replay

[Plan](../plan.md) · [Tasks](../tasks.md) · [Inputs](../inputs.md#owner-decisions)

Route `X`. Depends on `RS2`, `CA-2`, `CA-5` and `CA-7`. Gated on D4. Reviewed at `R2` before any live deploy.

## Deliverables

- `otto/accounting/ingest_s3.py`, `otto/accounting/host_clock.py`, `otto/accounting/teardown.py`.
- `deploy/aws/driver/{ec2_cli,ec2_task_driver,ec2_fleet_transport}.py` and `personal-relay/relay/fleet.py` for the pre-submit `job_id` bindings.
- The staged maintained-infra patches (D4): IAM, `JobDocument` v2, the Lambda v2 drain/refusal/override, and `omp-setup.sh` capture.
- `tests/accounting/test_{ingest_s3,host_clock,teardown,e2e_join}.py`, `tests/aws/test_{ec2_fleet_transport,ec2_parity,ec2_task_driver}.py`.

## 3-ring capture

- `omp-setup.sh` captures OMP, `omp-vertex`, and both ephemeral Codex JSON streams, preserving final-reply semantics; today `omp-job` runs `omp --model <m> --no-session --no-title --no-extensions -p` (and `codex exec --ephemeral`), which destroys all OMP session telemetry on EC2.
- A 30-second, split-UTF-8-safe uploader and a `try/finally` manifest flush; only `messages.jsonl` and `$OMP_OUT/*` are uploaded today, with no usage flush.
- A pre-cap best-effort drain that leaves the hard `poweroff` timers untouched (`omp-autostop.timer` `OnBootSec=120min` and `omp-limit-<job>.timer`); the drain must never extend the cap.

## Readers and clock

- `ingest_s3.py` pulls job-bound write-once chunks from the isolated non-`workspace/*` prefix and tolerates split UTF-8, concurrent 30-second and final flushes, duplicate pulls and a missing final receipt.
- `host_clock.py` reads back the post-removal host and EBS state and charges once per boot, across restart, idle, stopped-EBS and delayed-termination.
- `teardown.py` reconciles teardown without blocking emergency stop and without reaping a foreign host: `personal-relay/relay/fleet.py` manages only hosts with `managed_by=personal-relay` (idle reaper `auto_stop_idle_minutes=30`, `auto_terminate_stopped_hours=24`, terminate opt-in default off) and stays blind to `omp-fleet`/`ec2_cli` hosts it does not own.
- The D7 policy applies: refuse a manual `terminate` of an unreconciled `stopped` host unless `--allow-unreconciled` is passed, recording an `unreconciled_disk_deleted` gap.

## Joined E2E replay

- A lost `ec2_cli` reply, a lost Relay reply, and an unattributed bypass all replay into `report` with the correct totals.

## Negative tests

- Simulated S3/SSM/direct-Lambda tests prove 50 user outputs under `workspace/jobs/` are untouched, and forged IDs, overwrites and stale manifests are rejected.
- Split UTF-8 lines, concurrent flushes, duplicate pulls and a missing final receipt are handled.
- OMP, Vertex and both Codex final-reply paths, plus a missing usage, are handled.
- A pre-cap drain does not extend the hard poweroff.
- Direct Lambda and client stop/terminate do not block emergency stop and do not reap foreign hosts.
- Post-removal readback is correct across restart, idle, stopped-EBS and delayed termination (once per boot).
- Zero billing IAM calls are made.

## Proof

Simulated S3/SSM/direct-Lambda plus E2E tests prove 50 user outputs untouched, forged IDs, overwrites and stale manifests rejected, split UTF-8, concurrent flush, duplicate pull, missing final, Vertex and both-Codex final-reply handling, a pre-cap drain that does not extend the hard poweroff, direct Lambda and client stop/terminate without blocking emergency stop or reaping foreign hosts, post-removal readback across restart, idle, stopped-EBS and delayed termination, a joined lost-reply/bypass replay into `report`, and zero billing IAM calls.
