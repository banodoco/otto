"""Command-line entry point for the Otto AWS EC2 fleet launcher.

Run it as a module from a checkout::

    python3 -m deploy.aws.driver.ec2_cli list
    python3 -m deploy.aws.driver.ec2_cli launch --name otto-a --size g6.xlarge
    python3 -m deploy.aws.driver.ec2_cli start --instance-id i-EXAMPLE
    python3 -m deploy.aws.driver.ec2_cli stop --instance-id i-EXAMPLE
    python3 -m deploy.aws.driver.ec2_cli extend --instance-id i-EXAMPLE --minutes 60 --owner otto-a
    python3 -m deploy.aws.driver.ec2_cli status --instance-id i-EXAMPLE
    python3 -m deploy.aws.driver.ec2_cli run --instance-id i-EXAMPLE \\
        --prompt-file task.md --route X --minutes 30 --workspace /work --tools git,python --detach
    python3 -m deploy.aws.driver.ec2_cli run --instance-id i-EXAMPLE \\
        --prompt-file task.md --model provider/exact-model-id --routing-file ./model-routing.yaml
    python3 -m deploy.aws.driver.ec2_cli messages --job-id 0123...cdef
    python3 -m deploy.aws.driver.ec2_cli result --job-id 0123...cdef --instance-id i-EXAMPLE --command-id 7
    python3 -m deploy.aws.driver.ec2_cli reconcile-branch --repo-url <repo-url> --branch otto/task-1

Every endpoint value comes from a flag or the environment
(``OTTO_AWS_FLEET_FUNCTION``, ``OTTO_AWS_REGION``, ``OTTO_AWS_PROFILE``,
``OTTO_AWS_BEARER_FILE``); nothing is hard-coded, and no model id is either.
``run`` takes exactly one of ``--model`` (a concrete id, or a route/alias name
when a routing file resolves it) and ``--route`` (a route name read from
``model-routing.yaml`` via ``--routing-file``, else ``OTTO_MODEL_ROUTING``,
then the agent directory). ``--workspace`` is the remote target the job runs
in (``home`` or ``astrid``), never a routing search path: for
workspace-specific routing pass ``--routing-file`` or set
``OTTO_MODEL_ROUTING``. Each command prints one JSON object to stdout and
returns ``0`` on success or ``2`` on a launcher refusal.
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import sys
import time
from pathlib import Path
from typing import Any, Mapping, Sequence

from otto.runtime import routing as routing_mod
from otto.runtime import allocation as allocation_mod
from otto.runtime import launch as launch_mod
from .ec2_fleet_transport import (
    DEFAULT_REGION,
    DEFAULT_RETRY_ATTEMPTS,
    DEFAULT_RETRY_BASE_DELAY,
    INSTANCE_TYPES,
    SESSION_PROVIDERS,
    TOOL_MODES,
    WORKSPACES,
    Ec2FleetConfig,
    Ec2FleetTransport,
    FleetError,
    RetryPolicy,
    ValidationError,
    codex_models,
    detect_aws_bin,
    session_provider,
)
from .job_store import JobRecord, JobStore, default_jobs_path

#: Every status the fleet function reports for a finished job; anything else is
#: still running. These are the SSM command states the controller passes through.
TERMINAL_STATES = frozenset(
    {"Success", "Failed", "Cancelled", "TimedOut", "Undeliverable", "Terminated"}
)

#: The margin, in seconds, added to a job's own ``--minutes`` budget when the
#: ``run`` poll deadline is derived from it (H1). The driver must wait past the
#: worker's runtime budget long enough for the worker to upload its output and
#: the fleet to report a terminal status, so a poll never abandons a job whose
#: own budget is still open.
DRAIN_MARGIN_SECONDS = 300.0


def poll_deadline_seconds(minutes: int, timeout: float | None) -> float:
    """The ``run`` poll deadline in seconds: an explicit ``--timeout`` wins (H1).

    Without one the deadline is the job's own ``--minutes`` budget plus
    :data:`DRAIN_MARGIN_SECONDS`, so a long job (``--minutes 90`` = 5400s) is
    never abandoned at a fixed 1800s.
    """

    if timeout is not None:
        return float(timeout)
    return float(minutes) * 60.0 + DRAIN_MARGIN_SECONDS


def _config_parser() -> argparse.ArgumentParser:
    parent = argparse.ArgumentParser(add_help=False)
    parent.add_argument("--function-arn", default=None,
                        help="fleet lambda ARN or name (env OTTO_AWS_FLEET_FUNCTION)")
    parent.add_argument("--region", default=None,
                        help=f"AWS region (env OTTO_AWS_REGION, default {DEFAULT_REGION})")
    parent.add_argument("--profile", default=None, help="AWS profile (env OTTO_AWS_PROFILE)")
    parent.add_argument("--bearer-file", default=None,
                        help="file holding the bearer token (env OTTO_AWS_BEARER_FILE)")
    parent.add_argument("--aws-bin", default=None,
                        help="aws CLI path (auto-detected: ~/.local/opt/omp-aws-cli/aws, "
                             "/snap/bin/aws, aws)")
    parent.add_argument("--retry-attempts", type=int, default=None,
                        help="attempts for a transient Fleet busy refusal "
                             f"(env OTTO_AWS_RETRY_ATTEMPTS, default {DEFAULT_RETRY_ATTEMPTS})")
    parent.add_argument("--no-retry", action="store_true",
                        help="fail on the first transient refusal instead of backing off")
    parent.add_argument("--retry-base-delay", type=float, default=None,
                        help="first backoff in seconds, doubled and jittered each retry "
                             "(env OTTO_AWS_RETRY_BASE_DELAY)")
    return parent


def retry_policy_from_args(args: argparse.Namespace, env: Mapping[str, str] | None = None) -> RetryPolicy:
    """Resolve the transient-refusal retry policy from flags, then the environment.

    The fleet function serialises every action behind one global lock, so 4-5
    parallel project lanes collide by design. Retries are on by default;
    ``--no-retry`` (or ``OTTO_AWS_RETRY_ATTEMPTS=1``) fails on the first refusal.
    """

    environ = os.environ if env is None else env
    if args.no_retry:
        return RetryPolicy(max_attempts=1)
    attempts = args.retry_attempts
    if attempts is None:
        attempts = environ.get("OTTO_AWS_RETRY_ATTEMPTS") or DEFAULT_RETRY_ATTEMPTS
    base = args.retry_base_delay
    if base is None:
        base = environ.get("OTTO_AWS_RETRY_BASE_DELAY") or DEFAULT_RETRY_BASE_DELAY
    try:
        return RetryPolicy(max_attempts=int(attempts), base_delay=float(base))
    except (TypeError, ValueError) as exc:
        raise ValidationError(f"invalid retry configuration: {exc}") from exc


def build_parser() -> argparse.ArgumentParser:
    config = _config_parser()
    parser = argparse.ArgumentParser(
        prog="python3 -m deploy.aws.driver.ec2_cli",
        description="Operate the Otto AWS EC2 fleet through one lambda endpoint.",
    )
    commands = parser.add_subparsers(dest="command", required=True)

    commands.add_parser("list", parents=[config], help="List fleet hosts.")

    launch = commands.add_parser("launch", parents=[config], help="Create and register a host.")
    launch.add_argument("--name", required=True, help="host name to register")
    launch.add_argument("--size", required=True, choices=list(INSTANCE_TYPES),
                        help="instance size, for example t3.large")
    launch.add_argument("--owner", default=None,
                        help="optional owner label to claim the host's lease")

    start = commands.add_parser("start", parents=[config], help="Start a stopped host.")
    start.add_argument("--instance-id", required=True)

    stop = commands.add_parser("stop", parents=[config], help="Stop a running host.")
    stop.add_argument("--instance-id", required=True)

    terminate = commands.add_parser("terminate", parents=[config],
                                    help="Delete a host and its disk, irreversibly.")
    terminate.add_argument("--instance-id", required=True)
    terminate.add_argument("--confirm", required=True, help="repeat the instance id")

    status = commands.add_parser("status", parents=[config], help="Show one host's state.")
    status.add_argument("--instance-id", required=True)

    ready = commands.add_parser("ready", parents=[config],
                                help="Report whether one host can take a job.")
    ready.add_argument("--instance-id", required=True)

    extend = commands.add_parser("extend", parents=[config],
                                 help="Extend one host's lease by up to 8 hours.")
    extend.add_argument("--instance-id", required=True)
    extend.add_argument("--minutes", type=int, required=True,
                        help="lease extension, 10-480")
    extend.add_argument("--owner", default=None,
                        help="optional owner label to claim the host's lease")

    run = commands.add_parser("run", parents=[config], help="Submit one bounded job.")
    run.add_argument("--instance-id", required=True)
    source = run.add_mutually_exclusive_group(required=True)
    source.add_argument("--prompt", help="the job prompt")
    source.add_argument("--prompt-file", help="read the prompt from this file")
    model = run.add_mutually_exclusive_group(required=True)
    model.add_argument("--model", help="a concrete model id, or a route/alias name")
    model.add_argument("--route",
                       help="a route name resolved from model-routing.yaml")
    run.add_argument("--routing-file", default=None,
                     help="an explicit model-routing.yaml (else OTTO_MODEL_ROUTING, "
                          "then the agent directory; --workspace is the remote "
                          "home/astrid target, not a routing search path)")
    run.add_argument("--minutes", type=int, required=True, help="runtime budget, 10-120")
    run.add_argument("--workspace", required=True, choices=list(WORKSPACES),
                     help="where the job runs: operator home or the astrid checkout")
    run.add_argument("--tools", default="on", choices=list(TOOL_MODES),
                     help="whether the job is given tool access")
    run.add_argument("--job-id", default=None, help="32-hex idempotency token")
    run.add_argument("--resume-job", default=None,
                     help="continue the session of this 32-hex job id")
    run.add_argument("--resume-provider", default=None, choices=list(SESSION_PROVIDERS),
                     help="the client family that produced --resume-job's session "
                          "(codex or omp); refused if it differs from this job's")
    run.add_argument("--allow-cross-provider-resume", action="store_true",
                     help="permit resuming a session under a different client family")
    run.add_argument("--jobs-file", default=None,
                     help="local job-metadata store (env OTTO_AWS_JOBS_FILE)")
    run.add_argument("--owner", default=None,
                     help="optional owner label to claim the host's lease")
    run.add_argument("--detach", action="store_true", help="return after submit, do not poll")
    run.add_argument("--command-id", default=None, help="poll with this command id")
    run.add_argument("--interval", type=float, default=15.0, help="poll interval seconds")
    run.add_argument("--timeout", type=float, default=None,
                     help="poll deadline seconds (default: --minutes + 300s drain)")

    messages = commands.add_parser("messages", parents=[config], help="Read a job's messages.")
    messages.add_argument("--job-id", required=True)

    outputs = commands.add_parser("outputs", parents=[config], help="List a job's uploaded files.")
    outputs.add_argument("--job-id", required=True)

    result = commands.add_parser("result", parents=[config], help="Read a job's result.")
    result.add_argument("--job-id", required=True)
    result.add_argument("--instance-id", required=True)
    result.add_argument("--command-id", required=True)

    collect = commands.add_parser(
        "collect", parents=[config],
        help="Fold one job's terminal outcome into the allocation state, once.")
    collect.add_argument("--job-id", required=True)
    collect.add_argument("--instance-id", required=True)
    collect.add_argument("--command-id", required=True)
    collect.add_argument("--billing", required=True,
                         help="the billing rail the job's frozen decision ran on")
    collect.add_argument("--requested", required=True, metavar="MODEL",
                         help="the model the frozen decision requested")
    collect.add_argument("--executor", default=None,
                         help="the executor that ran the job; only its registered "
                              "adapter may classify the captured output (Rule O4)")
    collect.add_argument("--output-file", default=None,
                         help="read the captured executor output here, not from the reply")
    collect.add_argument("--state", default=None,
                         help="the allocation state file (else the operator default)")
    collect.add_argument("--interval", type=float, default=15.0, help="poll interval seconds")
    collect.add_argument("--timeout", type=float, default=1800.0, help="poll deadline seconds")

    reconcile = commands.add_parser(
        "reconcile-branch", parents=[config],
        help="Detect a pushed branch with a read-only git ls-remote.")
    reconcile.add_argument("--repo-url", required=True)
    reconcile.add_argument("--branch", required=True)

    return parser


def config_from_args(args: argparse.Namespace, env: Mapping[str, str] | None = None) -> Ec2FleetConfig:
    """Resolve the configuration from flags, then the environment."""

    environ = os.environ if env is None else env
    return Ec2FleetConfig(
        function_arn=args.function_arn or environ.get("OTTO_AWS_FLEET_FUNCTION"),
        region=args.region or environ.get("OTTO_AWS_REGION") or DEFAULT_REGION,
        profile=args.profile or environ.get("OTTO_AWS_PROFILE") or None,
        bearer_file=args.bearer_file or environ.get("OTTO_AWS_BEARER_FILE") or None,
        aws_bin=args.aws_bin or detect_aws_bin(environ),
    )


def _read_run_prompt(args: argparse.Namespace) -> str:
    if args.prompt is not None:
        return args.prompt
    path = Path(args.prompt_file)
    try:
        return path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ValidationError(f"cannot read prompt file {path}: {exc}") from exc


def _resolve_model(args: argparse.Namespace) -> str:
    """The concrete model id for one job, from ``--route`` or ``--model``.

    ``--route`` always resolves through ``model-routing.yaml`` and fails closed
    when the file or the route is missing. ``--model`` is resolved through the
    same file when it names a route or an alias, and is otherwise passed
    through unchanged — so a concrete ``provider/model`` id needs no file.
    """
    try:
        if args.route:
            return routing_mod.resolve_model(args.route, path=args.routing_file)
        return routing_mod.resolve_model(None, model=args.model, path=args.routing_file)
    except (OSError, ValueError) as exc:
        raise ValidationError(f"cannot resolve the job model: {exc}") from exc


def _job_store(args: argparse.Namespace) -> JobStore:
    """The local job-metadata store named by ``--jobs-file`` or the environment."""

    return JobStore(args.jobs_file or default_jobs_path())


def _guard_resume(args: argparse.Namespace, provider: str, store: JobStore | None) -> None:
    """Refuse a ``--resume-job`` whose session was written by another client.

    ``omp-job`` copies the prior job's ``session.jsonl`` verbatim, and the Oh My
    Pi and Codex clients write different formats, so resuming across families is
    the crash this guard stops. The source family comes from ``--resume-provider``
    when given, else the local store; an unknown job is only a warning, since the
    store speaks only for this operator's own launches.
    """

    record = store.get(args.resume_job) if store is not None else None
    declared = args.resume_provider
    if declared is None and record is not None:
        declared = record.provider
    if declared is None:
        print(f"warning: job {args.resume_job} is not in the local job store, so its "
              f"client family cannot be checked; pass --resume-provider to declare it",
              file=sys.stderr)
        return
    if declared == provider:
        return
    if args.allow_cross_provider_resume:
        print(f"warning: resuming job {args.resume_job} ({declared}) under the {provider} "
              f"client; their session formats are not interchangeable", file=sys.stderr)
        return
    raise ValidationError(
        f"--resume-job {args.resume_job} was launched with the {declared!r} client, but "
        f"this job uses the {provider!r} client; their sessions are not interchangeable. "
        f"Pass --allow-cross-provider-resume to override, or --resume-provider to declare "
        f"the source client."
    )


def _record_job(store: JobStore | None, job: Mapping[str, Any], *, model: str,
                provider: str, args: argparse.Namespace) -> None:
    """Best-effort: remember which client launched ``job`` for a later resume.

    The job is already running by the time this is called, so a store that cannot
    be written is a warning, never a failed launch.
    """

    if store is None:
        return
    job_id = job.get("job_id")
    if not job_id:
        return
    started = datetime.datetime.now(datetime.timezone.utc).isoformat()
    try:
        store.record(JobRecord(job_id=str(job_id), model=model, provider=provider,
                               instance_id=str(args.instance_id),
                               workspace=str(args.workspace), started=started))
    except (OSError, ValueError) as exc:
        print(f"warning: could not record job {job_id} locally: {exc}", file=sys.stderr)


def _run(args: argparse.Namespace, fleet: Ec2FleetTransport,
         store: JobStore | None = None) -> Mapping[str, Any]:
    model = _resolve_model(args)
    provider = session_provider(model, codex=codex_models())
    if args.resume_job is not None:
        _guard_resume(args, provider, store)
    job = fleet.submit_job(
        instance_id=args.instance_id,
        prompt=_read_run_prompt(args),
        model=model,
        minutes=args.minutes,
        workspace=args.workspace,
        tools=args.tools,
        job_id=args.job_id,
        resume_job=args.resume_job,
        owner=args.owner,
    )
    _record_job(store, job, model=model, provider=provider, args=args)
    if args.detach:
        return job
    job_id = job.get("job_id")
    command_id = args.command_id or job.get("command_id")
    if not job_id or command_id is None:
        return job
    deadline = time.monotonic() + poll_deadline_seconds(args.minutes, args.timeout)
    while True:
        result = fleet.poll_result(str(job_id), args.instance_id, str(command_id))
        if result.get("status") in TERMINAL_STATES or time.monotonic() >= deadline:
            return result
        time.sleep(args.interval)


def _captured_output(result: Mapping[str, Any]) -> str:
    """The job's captured executor output as text, when the reply carries it."""
    for key in ("stdout", "output", "messages"):
        value = result.get(key)
        if isinstance(value, str) and value:
            return value
    return ""


def _collect(args: argparse.Namespace, fleet: Ec2FleetTransport) -> Mapping[str, Any]:
    """Fold one job's terminal outcome into the allocation state, once (Rule O2).

    The collector polls to a terminal state and then records the job's outcome
    exactly once, reconciled by ``--job-id``: a repeated collection of the same
    job is a no-op that never extends or re-adds a cooldown. The outcome is
    classified by the *executor's own adapter* (Rule O4); the reply's captured
    output is parsed as data and free text is never a signal.
    """
    deadline = time.monotonic() + args.timeout
    while True:
        result = fleet.poll_result(args.job_id, args.instance_id, args.command_id)
        if result.get("status") in TERMINAL_STATES or time.monotonic() >= deadline:
            break
        time.sleep(args.interval)
    if result.get("status") not in TERMINAL_STATES:
        return {"job_id": args.job_id, "status": result.get("status"),
                "collected": False, "reason": "job is not terminal"}
    if args.output_file:
        try:
            output = Path(args.output_file).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            raise ValidationError(f"cannot read captured output {args.output_file}: {exc}") from exc
    else:
        output = _captured_output(result)
    classification = launch_mod.classify_executor_output(args.executor or "", output)
    try:
        return allocation_mod.collect_outcome(
            args.job_id,
            {"billing": args.billing, "requested_model": args.requested},
            classification=classification.to_dict(),
            state_path=args.state,
        )
    except allocation_mod.AllocationError as exc:
        raise ValidationError(str(exc)) from exc


def _dispatch(args: argparse.Namespace, fleet: Ec2FleetTransport, parser: argparse.ArgumentParser,
              store: JobStore | None = None) -> Mapping[str, Any]:
    command = args.command
    if command == "list":
        return fleet.list_hosts()
    if command == "launch":
        return fleet.launch_host(args.name, args.size, owner=args.owner)
    if command == "start":
        return fleet.start_host(args.instance_id)
    if command == "stop":
        return fleet.stop_host(args.instance_id)
    if command == "extend":
        return fleet.extend_host(args.instance_id, args.minutes, owner=args.owner)
    if command == "terminate":
        return fleet.terminate_host(args.instance_id, args.confirm)
    if command == "status":
        return fleet.status(args.instance_id)
    if command == "ready":
        return fleet.ready(args.instance_id)
    if command == "messages":
        return fleet.messages(args.job_id)
    if command == "outputs":
        return fleet.outputs(args.job_id)
    if command == "result":
        return fleet.poll_result(args.job_id, args.instance_id, args.command_id)
    if command == "reconcile-branch":
        return fleet.reconcile_branch(args.repo_url, args.branch)
    if command == "collect":
        return _collect(args, fleet)
    if command == "run":
        return _run(args, fleet, store)
    parser.error(f"unknown command {command!r}")
    raise AssertionError("unreachable")


def main(
    argv: Sequence[str] | None = None,
    *,
    env: Mapping[str, str] | None = None,
    transport: Ec2FleetTransport | None = None,
) -> int:
    """Run one CLI command; return ``0`` on success, ``2`` on a refusal."""

    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        store = _job_store(args) if args.command == "run" else None
        fleet = transport if transport is not None else Ec2FleetTransport(
            config_from_args(args, env), retry=retry_policy_from_args(args, env))
        result = _dispatch(args, fleet, parser, store=store)
    except FleetError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, sort_keys=True, default=str))
    return 0


if __name__ == "__main__":  # pragma: no cover - exercised through main()
    raise SystemExit(main())
