"""Canonical in-repo transport for the Otto AWS EC2 fleet.

The fleet exposes one AWS Lambda function that fronts a small pool of worker
hosts. This module is the operator-side client: it turns a named operation into
one ``aws lambda invoke`` call and normalises the reply. It is standard-library
only and carries **no account identifiers, ARNs, endpoints, tokens or keys** —
every runtime value is read from the environment (or a CLI flag), so a checkout
is safe to publish:

- ``OTTO_AWS_FLEET_FUNCTION`` — the lambda function ARN or name (required);
- ``OTTO_AWS_REGION`` — region, default ``us-east-1``;
- ``OTTO_AWS_PROFILE`` — optional named AWS profile;
- ``OTTO_AWS_BEARER_FILE`` — file holding the bearer token, passed to the child
  process through its environment, never on the command line;
- the ``aws`` binary is detected from ``~/.local/opt/omp-aws-cli/aws``,
  ``/snap/bin/aws`` and finally ``aws`` on ``PATH``.

Prompts can be large and may contain sensitive text, so the request body is
written to a ``0600`` temporary file and handed to the CLI with ``fileb://``:
no prompt fragment ever appears in ``argv`` (visible to every local process) or
in a shell history.

The transport is injectable. Pass ``invoker=`` to receive the planned
:class:`Invocation` instead of spawning a process, and ``git_runner=`` to
receive the read-only ``git`` command used by :meth:`Ec2FleetTransport.reconcile_branch`.
The unit proof drives both seams, so the whole surface is exercised with no
account, credential, socket or network.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

DEFAULT_REGION = "us-east-1"

#: The largest prompt, in UTF-8 bytes, the fleet function accepts.
PROMPT_LIMIT_BYTES = 3000

#: The bounded runtime window, in minutes, a submitted job may request.
MIN_MINUTES = 10
MAX_MINUTES = 120

#: A job identity is 32 lowercase hexadecimal characters (``uuid4().hex``).
JOB_ID_PATTERN = re.compile(r"\A[0-9a-f]{32}\Z")

#: The ``aws`` binary is looked for here, in order, before falling back to PATH.
AWS_BIN_CANDIDATES = (
    "~/.local/opt/omp-aws-cli/aws",
    "/snap/bin/aws",
    "aws",
)

#: Mode for the temporary request body: owner read/write only.
PAYLOAD_FILE_MODE = 0o600


class FleetError(Exception):
    """Base class for every launcher refusal."""

    code = "fleet-error"

    def __init__(self, message: str, **context: Any) -> None:
        super().__init__(message)
        self.message = message
        self.context = dict(context)


class ConfigError(FleetError):
    """The launcher configuration is missing or unusable."""

    code = "config-error"


class ValidationError(FleetError):
    """An argument would produce a request the fleet function must refuse."""

    code = "validation-error"


class InvocationError(FleetError):
    """The aws or git process could not be run, or returned unusable output."""

    code = "invocation-error"


class FleetRefused(FleetError):
    """The fleet function answered with an error instead of a result."""

    code = "fleet-refused"

    def __init__(self, message: str, *, reason_code: str | None = None, **context: Any) -> None:
        super().__init__(message, **context)
        self.reason_code = reason_code


def detect_aws_bin(env: Mapping[str, str] | None = None) -> str:
    """Return the ``aws`` binary to use, honouring ``OTTO_AWS_BIN`` first."""

    environ = os.environ if env is None else env
    override = environ.get("OTTO_AWS_BIN")
    if override:
        return override
    for candidate in AWS_BIN_CANDIDATES:
        expanded = os.path.expanduser(candidate)
        if os.sep in expanded:
            if os.path.exists(expanded):
                return expanded
        elif shutil.which(expanded):
            return expanded
    # Not installed anywhere we know: name it so the failure is legible.
    return "aws"


@dataclass(frozen=True)
class Ec2FleetConfig:
    """Runtime configuration for one fleet endpoint.

    No field carries a default secret. ``from_env`` is the supported way to
    build one; constructing directly with an empty ``function_arn`` refuses.
    """

    function_arn: str | None = None
    region: str = DEFAULT_REGION
    profile: str | None = None
    bearer_file: str | None = None
    aws_bin: str = "aws"

    def __post_init__(self) -> None:
        if not isinstance(self.function_arn, str) or not self.function_arn.strip():
            raise ConfigError(
                "no fleet function configured: set OTTO_AWS_FLEET_FUNCTION "
                "or pass --function-arn"
            )
        if not isinstance(self.region, str) or not self.region.strip():
            raise ConfigError("region must be a non-empty string")

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "Ec2FleetConfig":
        """Build a configuration from the documented environment variables."""

        environ = os.environ if env is None else env
        return cls(
            function_arn=environ.get("OTTO_AWS_FLEET_FUNCTION"),
            region=environ.get("OTTO_AWS_REGION") or DEFAULT_REGION,
            profile=environ.get("OTTO_AWS_PROFILE") or None,
            bearer_file=environ.get("OTTO_AWS_BEARER_FILE") or None,
            aws_bin=detect_aws_bin(environ),
        )


@dataclass(frozen=True)
class Invocation:
    """One planned ``aws lambda invoke`` command, ready to run."""

    argv: tuple[str, ...]
    payload: bytes
    payload_path: Path
    response_path: Path
    env: Mapping[str, str] = field(default_factory=dict)


def canonical_payload(payload: Mapping[str, Any]) -> bytes:
    """Serialise a request deterministically, so retries are byte-identical."""

    return json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")


def build_invocation(
    config: Ec2FleetConfig,
    payload: Mapping[str, Any],
    directory: str | os.PathLike[str],
    *,
    bearer: str | None = None,
) -> Invocation:
    """Write the request body to a ``0600`` file and plan the CLI command.

    The prompt lives only in ``payload_path``; ``argv`` names that file, so the
    request never reaches the process table or a shell history.
    """

    directory = Path(directory)
    body = canonical_payload(payload)
    payload_path = directory / "request.json"
    response_path = directory / "response.json"
    payload_path.write_bytes(body)
    os.chmod(payload_path, PAYLOAD_FILE_MODE)

    argv = [
        config.aws_bin,
        "lambda",
        "invoke",
        "--function-name",
        config.function_arn or "",
        "--region",
        config.region,
    ]
    if config.profile:
        argv += ["--profile", config.profile]
    # ``fileb://`` streams the raw JSON file; ``raw-in-base64-out`` tells the v2
    # CLI that the file is not already base64-encoded.
    argv += [
        "--cli-binary-format",
        "raw-in-base64-out",
        "--payload",
        f"fileb://{payload_path}",
        str(response_path),
    ]

    env: dict[str, str] = {}
    if bearer:
        env["OTTO_FLEET_BEARER"] = bearer
    return Invocation(tuple(argv), body, payload_path, response_path, env)


def _require_text(value: Any, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(f"{field_name} must be a non-empty string", field=field_name)
    return value


def _bounded_minutes(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValidationError(
            f"minutes must be an integer between {MIN_MINUTES} and {MAX_MINUTES}", field="minutes"
        )
    if not MIN_MINUTES <= value <= MAX_MINUTES:
        raise ValidationError(
            f"minutes must be between {MIN_MINUTES} and {MAX_MINUTES}", field="minutes"
        )
    return value


def _job_id(value: Any) -> str:
    if value is None:
        return uuid.uuid4().hex
    if not isinstance(value, str) or not JOB_ID_PATTERN.match(value):
        raise ValidationError(
            "job_id must be 32 lowercase hexadecimal characters", field="job_id"
        )
    return value


def _normalise_tools(tools: Any) -> tuple[str, ...]:
    if tools is None:
        return ()
    if isinstance(tools, str):
        tools = (tools,)
    if not isinstance(tools, Sequence):
        raise ValidationError("tools must be a sequence of names", field="tools")
    return tuple(_require_text(tool, "tools") for tool in tools)


class Ec2FleetTransport:
    """Fleet operations over one configured ``aws lambda invoke`` endpoint."""

    def __init__(
        self,
        config: Ec2FleetConfig,
        *,
        invoker: Callable[[Invocation], Mapping[str, Any]] | None = None,
        git_runner: Callable[[Sequence[str]], tuple[int, str]] | None = None,
        env: Mapping[str, str] | None = None,
        git_bin: str = "git",
    ) -> None:
        self.config = config
        self._base_env = dict(os.environ if env is None else env)
        self._invoker = invoker if invoker is not None else self._invoke_aws
        self._git_runner = git_runner if git_runner is not None else self._run_git
        self._git_bin = git_bin

    # -- request plumbing --------------------------------------------------
    def _read_bearer(self) -> str | None:
        if not self.config.bearer_file:
            return None
        path = Path(os.path.expanduser(self.config.bearer_file))
        try:
            token = path.read_text(encoding="utf-8").strip()
        except OSError as exc:
            raise ConfigError(f"cannot read bearer file {path}: {exc}") from exc
        if not token:
            raise ConfigError(f"bearer file {path} is empty")
        return token

    def _call(self, action: str, **fields: Any) -> Mapping[str, Any]:
        payload: dict[str, Any] = {"action": action}
        payload.update(fields)
        bearer = self._read_bearer()
        with tempfile.TemporaryDirectory(prefix="otto-ec2-fleet-") as directory:
            invocation = build_invocation(self.config, payload, directory, bearer=bearer)
            response = self._invoker(invocation)
        return self._unwrap(response)

    @staticmethod
    def _unwrap(response: Any) -> Mapping[str, Any]:
        if not isinstance(response, Mapping):
            raise InvocationError("fleet function returned a non-object response")
        error = response.get("error")
        if error:
            if isinstance(error, Mapping):
                raise FleetRefused(
                    str(error.get("message") or "fleet function refused the request"),
                    reason_code=error.get("code"),
                )
            raise FleetRefused(str(error))
        return response

    def _invoke_aws(self, invocation: Invocation) -> Mapping[str, Any]:
        env = dict(self._base_env)
        env.update(invocation.env)
        try:
            completed = subprocess.run(
                list(invocation.argv), capture_output=True, env=env, check=False
            )
        except OSError as exc:
            raise InvocationError(f"cannot run {self.config.aws_bin!r}: {exc}") from exc

        stdout = completed.stdout.decode("utf-8", "replace").strip()
        stderr = completed.stderr.decode("utf-8", "replace").strip()
        if completed.returncode != 0:
            detail = stderr or stdout or "no output"
            raise InvocationError(
                f"aws lambda invoke failed ({completed.returncode}): {detail}"
            )
        function_error = self._function_error(stdout)
        if function_error:
            raise FleetRefused(f"fleet function errored: {function_error}")
        try:
            text = invocation.response_path.read_text(encoding="utf-8")
        except OSError as exc:
            raise InvocationError(f"aws lambda invoke wrote no response file: {exc}") from exc
        if not text.strip():
            raise InvocationError("fleet function returned an empty response")
        try:
            return json.loads(text)
        except json.JSONDecodeError as exc:
            raise InvocationError(f"fleet function returned invalid JSON: {exc}") from exc

    @staticmethod
    def _function_error(stdout: str) -> str | None:
        if not stdout:
            return None
        try:
            metadata = json.loads(stdout)
        except json.JSONDecodeError:
            return None
        if isinstance(metadata, Mapping) and metadata.get("FunctionError"):
            return str(metadata["FunctionError"])
        return None

    # -- host operations ---------------------------------------------------
    def list_hosts(self) -> Mapping[str, Any]:
        """List the fleet's registered worker hosts."""

        return self._call("list-hosts")

    def launch_host(self, name: str, size: str) -> Mapping[str, Any]:
        """Create a new worker host of ``size`` and register it as ``name``."""

        return self._call(
            "launch-host",
            name=_require_text(name, "name"),
            size=_require_text(size, "size"),
        )

    def start_host(self, instance_id: str) -> Mapping[str, Any]:
        """Start a stopped worker host."""

        return self._call("start-host", instance_id=_require_text(instance_id, "instance_id"))

    def stop_host(self, instance_id: str) -> Mapping[str, Any]:
        """Stop a running worker host without terminating its storage."""

        return self._call("stop-host", instance_id=_require_text(instance_id, "instance_id"))

    def status(self, instance_id: str) -> Mapping[str, Any]:
        """Return the provider and agent state for one host."""

        return self._call("status", instance_id=_require_text(instance_id, "instance_id"))

    def ready(self, instance_id: str) -> Mapping[str, Any]:
        """Report whether one host is reachable and idle enough for a job."""

        return self._call("ready", instance_id=_require_text(instance_id, "instance_id"))

    # -- job operations ----------------------------------------------------
    def submit_job(
        self,
        *,
        instance_id: str,
        prompt: str,
        model: str,
        minutes: int,
        workspace: str,
        tools: Sequence[str] | str | None = None,
        job_id: str | None = None,
    ) -> Mapping[str, Any]:
        """Submit one bounded job and return its identity.

        The prompt is bounded to :data:`PROMPT_LIMIT_BYTES` UTF-8 bytes, the
        runtime to ``10``–``120`` minutes, and the job identity to a 32-hex
        token so a retry with the same ``job_id`` is idempotent.
        """

        instance = _require_text(instance_id, "instance_id")
        text = _require_text(prompt, "prompt")
        encoded = text.encode("utf-8")
        if len(encoded) > PROMPT_LIMIT_BYTES:
            raise ValidationError(
                f"prompt is {len(encoded)} bytes; the limit is {PROMPT_LIMIT_BYTES}",
                field="prompt",
            )
        identity = _job_id(job_id)
        result = self._call(
            "submit-job",
            instance_id=instance,
            prompt=text,
            model=_require_text(model, "model"),
            minutes=_bounded_minutes(minutes),
            workspace=_require_text(workspace, "workspace"),
            tools=list(_normalise_tools(tools)),
            job_id=identity,
        )
        # The identity is what makes a retry idempotent, so it is always
        # reported even when the function's own reply omits it.
        return {**result, "job_id": result.get("job_id", identity)}

    def poll_result(self, job_id: str, instance_id: str, command_id: str) -> Mapping[str, Any]:
        """Read the current result of a submitted job."""

        return self._call(
            "poll-result",
            job_id=_job_id(job_id),
            instance_id=_require_text(instance_id, "instance_id"),
            command_id=_require_text(command_id, "command_id"),
        )

    def messages(self, job_id: str) -> Mapping[str, Any]:
        """Read the agent message stream for a job."""

        return self._call("messages", job_id=_job_id(job_id))

    def outputs(self, job_id: str) -> Mapping[str, Any]:
        """List the files a job uploaded before it finished."""

        return self._call("outputs", job_id=_job_id(job_id))

    # -- branch reconciliation --------------------------------------------
    def reconcile_branch(self, repo_url: str, branch: str) -> Mapping[str, Any]:
        """Detect a pushed branch with a read-only ``git ls-remote``.

        A worker may be killed before it uploads ``$OMP_OUT``; if it pushed its
        branch, the work still exists. This reads the remote directly so a
        candidate is never lost to a missing upload.
        """

        repo = _require_text(repo_url, "repo_url")
        name = _require_text(branch, "branch")
        ref = f"refs/heads/{name.strip('/')}"
        argv = [self._git_bin, "ls-remote", "--heads", repo, ref]
        try:
            returncode, output = self._git_runner(argv)
        except OSError as exc:
            raise InvocationError(f"cannot run {self._git_bin!r}: {exc}") from exc
        if returncode != 0:
            raise InvocationError(f"git ls-remote failed ({returncode})")
        sha: str | None = None
        for line in output.splitlines():
            fields = line.split()
            if len(fields) >= 2 and fields[1] == ref:
                sha = fields[0]
                break
        return {"repo": repo, "branch": name, "ref": ref, "sha": sha, "present": sha is not None}

    def _run_git(self, argv: Sequence[str]) -> tuple[int, str]:
        try:
            completed = subprocess.run(
                list(argv), capture_output=True, env=self._base_env, check=False
            )
        except OSError as exc:
            raise InvocationError(f"cannot run {self._git_bin!r}: {exc}") from exc
        return completed.returncode, completed.stdout.decode("utf-8", "replace")


__all__ = [
    "AWS_BIN_CANDIDATES",
    "ConfigError",
    "DEFAULT_REGION",
    "Ec2FleetConfig",
    "Ec2FleetTransport",
    "FleetError",
    "FleetRefused",
    "Invocation",
    "InvocationError",
    "JOB_ID_PATTERN",
    "MAX_MINUTES",
    "MIN_MINUTES",
    "PAYLOAD_FILE_MODE",
    "PROMPT_LIMIT_BYTES",
    "ValidationError",
    "build_invocation",
    "canonical_payload",
    "detect_aws_bin",
]
