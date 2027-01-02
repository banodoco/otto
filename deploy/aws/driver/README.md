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
python3 -m deploy.aws.driver.ec2_cli ready  --instance-id i-EXAMPLE --workspace astrid
python3 -m deploy.aws.driver.ec2_cli extend --instance-id i-EXAMPLE --minutes 60 --owner otto-a
python3 -m deploy.aws.driver.ec2_cli run --instance-id i-EXAMPLE \
    --prompt-file task.md --route X --minutes 30 \
    --workspace home --tools on --detach --detach-wait 10
python3 -m deploy.aws.driver.ec2_cli run --instance-id i-EXAMPLE \
    --prompt-file task.md --model <provider>/<model> \
    --routing-file ./model-routing.yaml --minutes 30 --workspace home --detach
python3 -m deploy.aws.driver.ec2_cli run --instance-id i-EXAMPLE \
    --prompt-file followup.md --model codex-astra --minutes 30 \
    --workspace home --resume-job 0123456789abcdef0123456789abcdef \
    --resume-provider codex --detach
python3 -m deploy.aws.driver.ec2_cli list --retry-attempts 8
python3 -m deploy.aws.driver.ec2_cli status --instance-id i-EXAMPLE --no-retry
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

### Sessions: fresh on disk, or resumed

A job starts with an empty session on the worker: `omp-job` creates a fresh
`session.jsonl` and hands it to the client. `--resume-job <32-hex>` continues an
earlier job instead — `run` prepends a `RESUME_JOB: <id>` first line to the
prompt, and the worker copies that job's stored session file over the new one,
so the model resumes the exact prior conversation. The directive counts against
the 3000-byte prompt limit, and a malformed id is refused before any request
leaves the machine. A worker model such as `codex-astra` is named with `--model`
like any other id.

A session is **client-specific**: `omp-job` runs a Codex client for
`codex-modal`, `codex-bedrock` and `codex-astra`, and an Oh My Pi client
otherwise, and the two write `session.jsonl` in different formats. Resuming one
client's session under the other is the silent cross-provider parse crash this
driver now prevents: every `run` records the client family of the job it
launched in a local store (`--jobs-file`, else `OTTO_AWS_JOBS_FILE`, else
`~/.local/state/otto-aws/jobs.json`), and a `--resume-job` whose recorded family
differs from the new job's is **refused** before any request leaves the machine.
Declare the source client with `--resume-provider codex|omp` when the job was
launched from another machine, and override deliberately with
`--allow-cross-provider-resume`, which warns and proceeds.

Each command prints one JSON object and exits `0` on success or `2` on a
launcher refusal.

### `run --detach`: an `ACCEPTED` receipt, never a false "failed"

Submission and the worker's setup are distinct, and a `--detach` that returned
before the worker acknowledged the job could be read as a failure. `run
--detach` therefore waits **at most** `--detach-wait` seconds (default `10`, `0`
to skip) for a receipt:

- `ACCEPTED`, `STARTED` or `WAITING_FOR_SETUP` — the job exists on the worker;
  the reply carries `"receipt"` with that state and exits `0`;
- `SETUP_FAILED` — a hard, terminal failure; the command **exits `2`** and the
  error names the exact stage. Submission is never retried;
- the window elapsing with no proof either way — the reply carries the
  `job_id` **and** `"receipt": "UNCONFIRMED"` and exits `0`. This is **not** a
  failed submission: poll with `result`/`messages`. The driver never implies
  failure and never auto-resubmits.

### `ready --workspace <home|astrid>`: workspace readiness beside transport readiness

A host can be reachable and idle (`ready`) while the *astrid* checkout is
missing or stale. `ready` keeps its transport meaning unchanged; adding
`--workspace` reports a second verdict, `workspace_readiness.state`, of:

- `READY` — the host supplied evidence this workspace is present;
- `NOT_READY` — the host supplied evidence it is not;
- `UNKNOWN` — no evidence either way. A **legacy host** (or an older fleet
  function) supplies none and answers `UNKNOWN`, so workspace readiness starts
  reporting **without a Lambda or CloudFormation redeploy**, and an unavailable
  workspace is never reported as ready.

## Concurrency: several lanes and `Fleet busy`

The fleet function serialises **every** action behind one global DynamoDB lock.
When 4-5 project lanes run at once they collide by design, and a lost race is
answered with `Fleet busy. Retry shortly`. A refusal changed nothing — the lock
is taken before any work — so the transport retries it automatically: up to
`--retry-attempts` attempts (default 5, env `OTTO_AWS_RETRY_ATTEMPTS`) on an
exponential backoff that starts at `--retry-base-delay` seconds (default 1, env
`OTTO_AWS_RETRY_BASE_DELAY`), doubles each attempt, is capped at 30s and is
jittered by half so the lanes do not resynchronise on the same instant. The
retried request is byte-identical, so a retry can never start a second job.

Pass `--no-retry` (or set `OTTO_AWS_RETRY_ATTEMPTS=1`) to fail on the first
refusal instead. Only a transient refusal is retried — `Fleet busy`, a `busy`
reason code, or a bare `Retry shortly`/`retry after EC2 propagation` message; a
real refusal (bad arguments, an unknown job, a reserved name) is returned at
once.

## Worker-side promotion (`omp-job.py`, H1/H2/H7)

The worker-side `omp-job` that enforces the runtime budget, uploads `$OMP_OUT`
and reports a failed run's diagnostics is one heredoc inside the published
`omp-setup.sh`. Its reviewed source is [`omp-job.py`](omp-job.py), versioned on
`otto` `main`. `python3 -m driver.omp_setup PUBLISHED_OMP_SETUP.sh` replaces that
one heredoc in a copy of the published script and changes nothing else.
**Promotion of the result to the live S3 object is separately authorized** (with
rollback and fresh-worker verification): this repository never writes the live
setup script. Diff the rendered script against the live object first; if they
differ outside the `omp-job` heredoc, re-render from the live object.

- **H1 — one authorized deadline.** `JobDocumentV2` gives `omp-job` the budget
  `Minutes × 60 − 300 s` as `OMP_JOB_TIMEOUT`, with `OMP_JOB_DEADLINE_EPOCH`
  (and `OMP_JOB_OUTER_DEADLINE_EPOCH` for the kill). `omp-job` runs for the
  shorter of the two, so time spent waiting for setup is not lent to the job, and
  never for more than 7400 s. A budget under 60 s fails closed in both the
  document (exit `75`, outcome `budget`) and `omp-job`: no hard-coded timeout.
  The 300 s margin is what lets `omp-job` finalize and upload before the
  document kills the process group at the outer deadline.
- **H2 — upload `$OMP_OUT` on every exit path.** The session and up to 50
  artifacts upload in the runner's `finally`, so a job that times out or exits
  non-zero still uploads what it made.
- **H2 — legible failure.** A non-zero exit returns the real exit code (not a
  collapsed `1`) and sends a redacted stderr tail to the message stream and to
  stderr. On **every** exit, including failures and timeouts, `JobDocumentV2`
  ends its output with one `OMP_JOB_RECEIPT {...}` line: exit code, outcome
  (`ok`, `failed`, `timeout`, `budget`, `invalid`, `error`), the deadline it
  derived, elapsed seconds, a redacted stderr tail when the exit is non-zero, and
  the names, count and size of the files the job left in `$OMP_OUT`. Read it with
  `aws ssm get-command-invocation`: the fleet controller still returns `stdout`
  only for a successful run.
- **H7 — a live mid-run surface** is not part of this source yet: the control
  plane's `outputs` stays empty while a job is `InProgress`.

## Job budgets, Vertex segments and continuation safety

`--minutes` is the job's runtime budget and travels with the request: `run`
validates it to the fleet's `10`–`120` window and sends it as the `minutes`
field the SSM document turns into the host's boot timer, so the host is never
powered off before the job's own budget is spent. The worker-side `omp-job`
subprocess timeout is wired from the same number through `OMP_JOB_TIMEOUT` (see
the promotion section above). The launcher's own wait derives from the same
number: without an explicit `--timeout`, `run` polls for `--minutes` × 60s plus
a 300s drain margin, so a long job (`--minutes 90` = 5400s) is never abandoned
at a fixed 1800s. Pass `--timeout` to wait for an exact deadline instead.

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

**Where to change the worker side.** The driver-side budget and the resume guard
live here; the worker-side `omp-job` is reviewed in `omp-job.py` and provisioned by
`omp-setup.sh` — see the promotion section above.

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
- **A leased inner deadline.** `compute_inner_job_timeout(lease_minutes,
  requested_timeout=None)` derives the worker-side deadline from the **outer
  lease**, reserving `min(600s, 15% of the lease)` for finalization — `90s` of a
  10-minute lease, never a fixed `600s` — and honours an explicit shorter
  `--inner-timeout`. The outer lease funds setup *and* the job, so the reserve
  is a fraction, not a constant.
- **No false failure on detach.** `run --detach` waits at most `--detach-wait`
  seconds for an `ACCEPTED` receipt, exits non-zero only on `SETUP_FAILED`
  (naming the stage), and otherwise returns the `job_id` with
  `"receipt": "UNCONFIRMED"`. It never implies submission failed and never
  resubmits.
- **Honest workspace readiness.** `ready --workspace` reports `READY` /
  `NOT_READY` / `UNKNOWN` and never treats transport readiness as proof a
  workspace exists; a legacy host answers `UNKNOWN` with no redeploy.
- **Guarded termination.** `terminate` requires `--confirm` to repeat the
  instance id exactly, so a destructive call cannot be a typo.
- **Read-only reconciliation.** `reconcile_branch` runs `git ls-remote` so a
  pushed branch is found even if the worker died before uploading `$OMP_OUT`.
- **Guarded resume.** A `--resume-job` whose recorded client family differs from
  the new job's is refused before any request is sent, so a cross-provider
  session is never handed to the wrong client.
- **Bounded, jittered retry.** Only a transient `Fleet busy` refusal is retried,
  up to a bounded number of attempts; the re-sent request is byte-identical, so
  a retry can never start a second job.
- **Injectable seams.** Pass `invoker=` and `git_runner=` to exercise the whole
  surface offline; see `tests/aws/test_ec2_fleet_transport.py`.

## Proof

The seam, the launcher and the shared driver each have a focused proof:

```sh
cd tests/aws
python3 -m unittest test_ec2_task_driver.py test_ec2_fleet_transport.py test_driver.py
```
