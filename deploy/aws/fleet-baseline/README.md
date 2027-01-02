# Live fleet baseline (read-only snapshot)

An immutable, sanitized snapshot of the **live** Astrid fleet in the
`omp-mycelial` account (`us-east-1`), captured so the production baseline is
recorded in git before any future template or Lambda edit. Nothing here is
deployed from this directory; it is evidence, not a template.

Capture commands (read-only, `AWS_PROFILE=omp-mycelial AWS_REGION=us-east-1`):

```sh
aws lambda get-function --function-name omp-astrid-fleet-Controller-FIQhu78227C6
aws lambda get-function-configuration --function-name omp-astrid-fleet-Controller-FIQhu78227C6
aws cloudformation get-template --stack-name omp-astrid
aws cloudformation get-template --stack-name omp-astrid-fleet
aws ec2 describe-launch-template-versions --launch-template-id lt-01eb94a7c0265cd89 --versions 1
```

| File | What it is |
| --- | --- |
| `controller/index.py` | The **live** Fleet Controller Lambda source (`omp-astrid-fleet-Controller-FIQhu78227C6`), copied verbatim from the deployed package. |
| `controller/function-config.sanitized.json` | The live function's runtime/handler/memory/timeout/architectures and environment **names** plus their non-secret values. The execution-role ARN is redacted. |
| `controller/launch-template-hosttemplate.v1.json` | Live `HostTemplate` (`lt-01eb94a7c0265cd89`, name `HostTemplate_3UA6TuSrlevi`), version 1 only. |
| `templates/omp-astrid.yaml` | Live CloudFormation template for stack `omp-astrid` (`Storage`, `HostRole`, `HostProfile`, `NoIngress`, `HostTemplate`). |
| `templates/omp-astrid-fleet.yaml` | Live CloudFormation template for stack `omp-astrid-fleet` (`Registry`, `JobDocument`, `JobDocumentV2`, `ControllerRole`, `Controller`, `InvokePolicy`). |

What a **new** host must come up with — credit specification, lane launcher
shape and board sender — is in [`../HOST-PROVISIONING.md`](../HOST-PROVISIONING.md).

## Confirmed production baseline

* **Slot cap: 50.** The live controller refuses the 51st host: `count + len(hosts)
  - len(visible) >= 50` → `"Fifty slots in use, including stopped and unconfirmed
  machines"` (`controller/index.py:257`). Jobs/outputs are likewise capped at 50
  entries (`index.py:155,166`).
* **Launch template:** `lt-01eb94a7c0265cd89`, name `HostTemplate_3UA6TuSrlevi`,
  **version 1 only** (default = latest = 1). `ControllerRole` in the fleet stack
  pins `aws:ec2launchtemplate:version = '1'`.
* **`HostTemplate` v1 disk: `DiskGiB = 50`** — `/dev/sda1`, `gp3`, encrypted,
  `DeleteOnTermination: true`. This is the `50 → 100 → 150 GiB` growth baseline
  the `otto-host-ops` broker expands from.
* **Instance types:** `t3.small … t3.2xlarge`; default `t3.medium`.
* **Lease fields already live:** the controller records `owner` and
  `lease_until` per host and supports `extend`. Stewardship (`steward` /
  `retire_after`) is intentionally **separate** from the lease `owner` — see
  `../host-ops/handler.py`.

## Reviewed change ahead of the live stack (recorded, not deployed)

`templates/omp-astrid-fleet.yaml` carries one reviewed edit that the live
`omp-astrid-fleet` stack does not have yet: `JobDocumentV2` derives one job
deadline (`Minutes × 60` less a 300 s drain margin), exports it to `omp-job` as
`OMP_JOB_TIMEOUT`/`OMP_JOB_DEADLINE_EPOCH`, fails closed when nothing is left, and
ends every run, failed or not, with a redacted `OMP_JOB_RECEIPT` line. It pairs
with `../driver/omp-job.py`; see `../driver/README.md`. Until a stack update and
the separately authorized `omp-setup.sh` promotion happen, live hosts run the
old behaviour. `JobDocument` (v1) is unchanged.

## Drift warning (recorded, not fixed here)

The **deployed** `omp-astrid` Lambda source carries the **50-slot** cap, but the
inline `Code.ZipFile` still stored in the `omp-astrid-fleet` CloudFormation
template carries the older **8-slot** cap (`"Eight slots in use…"`). The live
function has therefore been updated out of band relative to its own stack
template. Re-applying the fleet stack without first folding the live code back
into `Code.ZipFile` would **regress the fleet from 50 slots to 8**. Capture the
live `index.py` (this directory) into the template before any redeploy.

## Volume-tag precondition for `otto-host-ops`

The `otto-host-ops` broker's IAM policy conditions `ec2:ModifyVolume` on
`ec2:ResourceTag/OmpFleet = astrid`. The live `HostTemplate` (v1) currently
tags **only the instance** — its `TagSpecifications` has `ResourceType:
instance` and no `volume` entry — so the host's root EBS volume carries no
`OmpFleet` tag yet. **This is an owner decision, not applied here:** until the
launch template also tags the volume, a tag-conditioned `ModifyVolume` will
fail `UnauthorizedOperation`.

The one-line fix, for the `omp-astrid` stack's `HostTemplate` when the owner
approves it, is to add a volume tagging specification:

```yaml
      TagSpecifications:
        - ResourceType: instance
          Tags: [{Key: OmpFleet, Value: astrid}]
        - ResourceType: volume          # <-- add this
          Tags: [{Key: OmpFleet, Value: astrid}]
```

Because it lives in a launch template, it only affects hosts launched
afterwards; existing hosts keep untagged volumes until replaced. Recorded here
so the precondition is visible in git before either change is made.

## Sanitization

Verified with a credential scan: no account IDs, ARNs, access keys, session
tokens, private keys or API tokens are present. The only matches for
secret-shaped strings are the redaction regexes **inside** the controller code
itself (`index.py:117`), which exist to withhold sensitive command output.
