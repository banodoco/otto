---
description: Move one reviewed Otto SHA onto every fleet surface and read each one back.
applies_to: chairman
skill: true
---

# Deploy the Otto fleet

**The Chairman is the only operator.** This page moves code every workspace stands on, and it grants nothing: stack, IAM, configuration and spending changes stay with the owner, and the `OMP_RELEASE_PREFIX` change in step 3 is a configuration change that needs its own exception. Release-specific SHAs live in the release record, never here.

## When to use

An owner-approved release names a reviewed, green Otto `main` commit that must reach the fleet — the Lambdas, the controller and every worker slot — and the surfaces currently run something else.

## Outcome

Every live surface runs the one chosen SHA, read back from the surface itself: the fleet Lambda's `CodeSha256`, the release the running controller actually loaded, and each worker's pin, skills and `omp-job` hash. 24/24 workers verified, or every exception named with its owner and due time.

## Inputs

The reviewed commit and the release record naming it; host-local AWS access through the authorized operator role; the fleet host list; and the consumer pin-bump workflows of the workspaces being moved.

## Procedure

1. **Choose one SHA.** List what is live against it — the fleet Lambda `CodeSha256`, the controller's loaded release, each workspace pin — and skip every surface that already matches.
2. **Update the AWS code.** Do an owner-approved stack or `omp-setup.sh` change first. Then deploy the fleet Lambda with `deploy/aws/controller/deploy_fleet_lambda.py`, and the lead broker and host-ops Lambdas with `deploy-aws.yml`. If the worker-side `omp-job` changed, update **one** existing host, check it, then do the rest. Read every live hash back.
3. **Replace the controller.** Upload the release. Let running jobs finish, then stop the service. Point `OMP_RELEASE_PREFIX` at the new release, run `deploy/aws/controller/install.sh` and start the service. Confirm the release the service actually loaded.
4. **Move the workspace pins.** Use the pin-bump workflow for the consumer workspaces and an ordinary reviewed pull request for `dev/otto.toml`. Workers refresh their own Otto environment and skills on their next wake.
5. **Check all 24 workers.** After each worker's next real wake, read its pin, its skills, its `omp-job` hash and a delivered post. Finish at 24/24, or name each exception with an owner and a due time. Roll back on the first bad result.

## Completion

Every surface in step 1's list either already matched the chosen SHA or was read back running it, with the fleet at 24/24 or each exception carried by name, owner and due time.

## Traps

- `deploy-aws.yml` covers **two** Lambdas. It deploys neither the fleet Lambda nor the controller.
- Running `install.sh` under a live service mixes old and new code, and it checks that `OMP_RELEASE_PREFIX` is **set**, not that it is right. A wrong value makes wakes fail the prelude hash check.
- The fleet Lambda always submits SSM document version `1`. An in-place document update creates version `2`, which is never used.
- After its first deployment, `deploy_fleet_lambda.py` needs the current live hash in `--expect-live-sha256`.
- Giving a pin bump an exact SHA also **holds** the pin there. Run it with `latest` to release the hold.
- A new `omp-setup.sh` does not update existing hosts.
- One healthy worker does not prove the other 23.
