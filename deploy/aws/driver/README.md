# AWS worker driver

Provider-side operations for the managed worker AWS environment, plus the
operator client for the EC2 fleet. Standard library only; no credentials,
account identifiers, ARNs or endpoints are stored in this repository.

| Module | Purpose |
| --- | --- |
| `client.py` / `transport.py` / `ledger.py` / `model.py` / `errors.py` | AW-3 task operations behind an injected ECS transport (`MODE == "offline"`) |
| `ec2_fleet_transport.py` | Operator client for the EC2 fleet behind one lambda endpoint |
| `ec2_task_driver.py` | Presents the EC2 fleet through the same four-call AW-3 transport seam |
| `ec2_cli.py` | Command line for the same operations |

## Configuration

Every runtime value comes from the environment (or a flag); nothing is
hard-coded, so a checkout is safe to publish.

```sh
export OTTO_AWS_FLEET_FUNCTION='arn:<partition>:lambda:<region>:<account-id>:function:<fleet-function>'
export OTTO_AWS_REGION='<region>'            # default: us-east-1
export OTTO_AWS_PROFILE='<profile>'          # optional
export OTTO_AWS_BEARER_FILE="$HOME/.config/otto/fleet-bearer"   # optional, chmod 600
```

Replace each `<...>` placeholder with your own value. The `aws` binary is
auto-detected from `~/.local/opt/omp-aws-cli/aws`, `/snap/bin/aws`, then `aws`
on `PATH`; override with `--aws-bin` or `OTTO_AWS_BIN`.

## Command line

```sh
python3 -m deploy.aws.driver.ec2_cli list
python3 -m deploy.aws.driver.ec2_cli launch --name otto-loop-mgr --size t3.large
python3 -m deploy.aws.driver.ec2_cli start  --instance-id i-EXAMPLE
python3 -m deploy.aws.driver.ec2_cli stop   --instance-id i-EXAMPLE
python3 -m deploy.aws.driver.ec2_cli terminate --instance-id i-EXAMPLE --confirm i-EXAMPLE
python3 -m deploy.aws.driver.ec2_cli status --instance-id i-EXAMPLE
python3 -m deploy.aws.driver.ec2_cli ready  --instance-id i-EXAMPLE
python3 -m deploy.aws.driver.ec2_cli extend --instance-id i-EXAMPLE --minutes 60 --owner otto-a
python3 -m deploy.aws.driver.ec2_cli run --instance-id i-EXAMPLE \
    --prompt-file task.md --route X --minutes 30 \
    --workspace home --tools on --detach
python3 -m deploy.aws.driver.ec2_cli run --instance-id i-EXAMPLE \
    --prompt-file task.md --model <provider>/<model> \
    --routing-file ./model-routing.yaml --minutes 30 --workspace home --detach
python3 -m deploy.aws.driver.ec2_cli run --instance-id i-EXAMPLE \
    --prompt-file followup.md --model codex-astra --minutes 30 \
    --workspace home --resume-job 0123456789abcdef0123456789abcdef --detach
python3 -m deploy.aws.driver.ec2_cli messages --job-id 0123456789abcdef0123456789abcdef
python3 -m deploy.aws.driver.ec2_cli outputs  --job-id 0123456789abcdef0123456789abcdef
python3 -m deploy.aws.driver.ec2_cli result --job-id 0123456789abcdef0123456789abcdef \
    --instance-id i-EXAMPLE --command-id 1a2b3c4d-5e6f-4a7b-8c9d-0e1f2a3b4c5d
python3 -m deploy.aws.driver.ec2_cli reconcile-branch --repo-url <repo-url> --branch otto/task-1
```

Each command maps to one action on the fleet function: `list`, `launch`,
`start`, `stop`, `terminate`, `status`, `ready`, `extend`, `run`, `messages`,
`outputs` and `result`. A job's `--workspace` is one of `home` or `astrid`, and
`--tools` is one of `on` or `off`; instance sizes come from the same closed set
the function accepts.

Each host-level command (`launch`, `run`, `extend`) also takes an optional
`--owner <label>` (1-40 lowercase letters, digits or hyphens, starting with a
letter) that claims the host's lease for that label; omitting it leaves the
request exactly as before. `extend` adds `--minutes` (10-480) to an already
`running` host's lease, capped by the function at 24 hours from now.

`run` takes exactly one of `--model` and `--route`. `--route` names a route in
`model-routing.yaml` and is resolved through `otto.runtime.routing` — an
unknown route, or no routing file at all, is refused instead of guessed.
`--model` is a concrete `provider/model` id and needs no routing file; when a
file is available it also accepts a route or alias name there. The file is
found through `--routing-file`, then `OTTO_MODEL_ROUTING`, then
`<workspace>/model-routing.yaml`, then `~/.omp/agent/model-routing.yaml`.
Routes, models and efforts are data: edit that YAML, never this driver.

`--resume-job <32-hex>` continues an earlier job's session instead of starting
empty: `run` prepends a `RESUME_JOB: <id>` first line to the prompt, and the
worker copies that job's stored session into the new one, so the model resumes
the exact prior conversation. The directive counts against the 3000-byte prompt
limit, and a malformed id is refused before any request leaves the machine. A
worker model such as `codex-astra` is named with `--model` like any other id.

Each command prints one JSON object and exits `0` on success or `2` on a
launcher refusal.

## Job budgets, Vertex segments and continuation safety

`--minutes` is the job's runtime budget and travels with the request: `run`
validates it to the fleet's `10`–`120` window and sends it as the `minutes`
field the worker's `omp-job` reads, so the driver, the host and the worker all
agree on one number (H1). The budget is bounded by the **remaining host and job
timers**, so a request that would outlive the host lease is refused rather than
silently shortened. The launcher's own wait derives from the same number:
without an explicit `--timeout`, `run` polls for `--minutes` × 60s plus a 300s
drain margin, so a long job (`--minutes 90` = 5400s) is never abandoned at a
fixed 1800s. Pass `--timeout` to wait for an exact deadline instead.

**Vertex segments (H5 interim).** A Vertex OAuth token is minted with a finite
lifetime and this driver does not refresh it in process. Until in-process
refresh is demonstrated, bound each Vertex-backed segment to **≤55 minutes from
a fresh mint**, checkpoint the job before the token can expire, then **resume
serially under a valid lease with freshly minted credentials**. Never run two
segments at once on one host.

**Continuation safety (`#609`).** Resume needs **reconciled paid-call
receipts**. `--resume-job` continues a session; it is **not exactly-once
spend**, so a job that may have settled a paid call is reconciled before it is
resumed, and an **unknown settlement stops the run** rather than retrying it.

**Where to change the worker side.** The driver-side budget lives here; the
worker-side `omp-job` that enforces it at runtime is provisioned by
`omp-setup.sh`. Review and version that change on `otto` `main`;
**promotion of `omp-setup.sh` to the live S3 object is separately authorized**
(with rollback and fresh-worker verification), so this repository never writes
the live setup script on its own.

## Driving the fleet through the AW-3 seam

`ec2_task_driver.Ec2TaskDriverTransport` presents one fleet endpoint through the
same four-call surface `TaskDriver` already drives — `run` for `RunTask`,
`result`/`status` for `DescribeTasks`, `list` for `ListTasks` and `stop` for
`StopTask` — so one driver, one operation ledger and one refusal vocabulary
cover both providers:

- a job's parameters ride in `LaunchIntent.overrides`: `model`, `prompt` and
  `minutes` are required, `workspace` defaults to `home`, `tools` to `off` and
  `instance_id` to the driver's cluster;
- the client token is hashed into the fleet's 32-hex job id, so a retry names
  the same job instead of starting a second one;
- the identity the ledger keeps is
  `otto-ec2/<instance-id>/<job-id>/<command-id>`, decoded from the job's
  coordinates — never a committed ARN;
- `stop` stops the host that owns the job, the fleet's own retirement action,
  and the provider's terminal word (`Success`, `Failed`, `TimedOut` …) is what
  the record reports as its stop reason, not the request that asked for it;
- the fleet lists hosts and has no task-level stop, so a launch whose reply was
  lost cannot be named by listing: the driver keeps it unresolved rather than
  stopping a job it cannot name, and a retry re-sends the identical job id.

## Safety properties

- **No prompt in `argv`.** `submit_job` writes the request body to a `0600`
  temporary file and passes it with `fileb://`, so a prompt never reaches the
  process table or a shell history.
- **Bearer token through the environment.** `OTTO_AWS_BEARER_FILE` is read and
  passed to the child process as `OTTO_FLEET_BEARER`, never on the command line.
- **Bounded requests.** Prompts are limited to 3000 UTF-8 bytes, runtimes to
  10–120 minutes, lease extensions to 10–480 minutes, workspaces and tool modes
  to closed sets, owner labels to a 1-40 character lowercase token, and job
  identities to a 32-hex token, so a retry with the same `job_id` is
  idempotent. The `run` poll deadline is derived from `--minutes` plus a 300s
  drain margin unless `--timeout` names an exact deadline.
- **Guarded termination.** `terminate` requires `--confirm` to repeat the
  instance id exactly, so a destructive call cannot be a typo.
- **Read-only reconciliation.** `reconcile_branch` runs `git ls-remote` so a
  pushed branch is found even if the worker died before uploading `$OMP_OUT`.
- **Injectable seams.** Pass `invoker=` and `git_runner=` to exercise the whole
  surface offline; see `tests/aws/test_ec2_fleet_transport.py`.

## Proof

The seam, the launcher and the shared driver each have a focused proof:

```sh
cd tests/aws
python3 -m unittest test_ec2_task_driver.py test_ec2_fleet_transport.py test_driver.py
```
