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
import random
import re
import shutil
import subprocess
import tempfile
import time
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

#: The fraction of an outer lease a worker-side job must keep in reserve for its
#: own finalization (flush the session, upload ``$OMP_OUT``, report a terminal
#: status). Astra §1: the inner deadline is derived from the **actual outer
#: lease, including setup time**, and reserving a fixed ten minutes breaks a
#: ten-minute job — so the reserve is a fraction with a cap.
INNER_RESERVE_FRACTION = 0.15

#: The largest reserve, in seconds, the inner-deadline derivation will hold
#: back: ``min(INNER_MAX_RESERVE_SECONDS, 15% of the lease)``, so a 10-minute
#: job reserves 90s and never 600s.
INNER_MAX_RESERVE_SECONDS = 600

#: The smallest remaining worker budget, in seconds, a bounded job will accept
#: after setup delay and drain reserve are deducted (``#646``). Below this floor
#: the launcher refuses or hands off early rather than rounding up past the
#: supervisor deadline.
MIN_SAFE_WORKER_SECONDS = 60.0

#: The workspaces a ``ready`` probe may report on: the operator home or the
#: astrid checkout. A host that predates workspace-aware readiness answers
#: ``UNKNOWN`` for either without requiring a Lambda or CloudFormation change.
READINESS_WORKSPACES = ("home", "astrid")

#: The workspace-readiness verdicts. ``READY`` and ``NOT_READY`` are evidence a
#: host supplied; ``UNKNOWN`` is the honest answer when no evidence is
#: available (a legacy host, an unprovisioned workspace, an older function).
READINESS_STATES = ("READY", "NOT_READY", "UNKNOWN")

#: A readiness verdict normalised from a host's reply, however it spells it. The
#: first token that matches a known state wins, so ``READY``, ``ready`` and
#: ``workspace-ready`` all read as ``READY``.
_READINESS_TOKENS = {
    "ready": "READY",
    "not_ready": "NOT_READY",
    "notready": "NOT_READY",
    "not-ready": "NOT_READY",
    "unknown": "UNKNOWN",
}

#: The bounded extension window, in minutes, an ``extend`` call may request.
MAX_EXTEND_MINUTES = 480

#: A job identity is 32 lowercase hexadecimal characters (``uuid4().hex``).
JOB_ID_PATTERN = re.compile(r"\A[0-9a-f]{32}\Z")

#: The prompt directive, on its own first line, that continues an earlier job.
RESUME_JOB_HEADER = "RESUME_JOB: "

#: An EC2 instance id, as the fleet function reports and accepts it.
INSTANCE_ID_PATTERN = re.compile(r"\Ai-[0-9a-f]{17}\Z")

#: An SSM command id, the fleet function's handle on one job run.
COMMAND_ID_PATTERN = re.compile(r"\A[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\Z")

#: A fleet host name: a lowercase letter then up to 39 ``[a-z0-9-]``.
NAME_PATTERN = re.compile(r"\A[a-z][a-z0-9-]{0,39}\Z")

#: An owner label: a lowercase letter then up to 39 ``[a-z0-9-]``.
OWNER_PATTERN = re.compile(r"\A[a-z][a-z0-9-]{0,39}\Z")

#: A caller's idempotency token for one launch (at most 64 ASCII characters).
CLIENT_TOKEN_PATTERN = re.compile(r"\A[A-Za-z0-9._:-]{1,64}\Z")

#: The quota allocation a launched host is charged to.
ALLOCATION_ID_PATTERN = re.compile(r"\A[A-Za-z0-9._:-]{1,128}\Z")

#: The instance sizes the fleet function will launch, smallest first.
INSTANCE_TYPES = ("t3.small", "t3.medium", "t3.large", "t3.xlarge", "t3.2xlarge")

#: The workspaces a job may run in: the operator home or the astrid checkout.
WORKSPACES = ("home", "astrid")

#: Whether a submitted job is given tool access.
TOOL_MODES = ("on", "off")

#: The ``aws`` binary is looked for here, in order, before falling back to PATH.
AWS_BIN_CANDIDATES = (
    "~/.local/opt/omp-aws-cli/aws",
    "/snap/bin/aws",
    "aws",
)

#: Mode for the temporary request body: owner read/write only.
PAYLOAD_FILE_MODE = 0o600


#: The fleet function's own words for a transient serialization collision: one
#: global DynamoDB lock guards every action, so 4-5 parallel project lanes meet
#: it by design. Nothing happened before the refusal, so it is safe to retry.
BUSY_MESSAGE = "Fleet busy. Retry shortly"

#: Reason codes that name the same transient collision, however a backend spells
#: them; ``conditionalcheckfailed`` is DynamoDB's own word for the lost lock.
TRANSIENT_REASON_CODES = frozenset({
    "busy",
    "fleet-busy",
    "conditionalcheckfailed",
    "conditionalcheckfailedexception",
    "throttling",
    "throttlingexception",
    "toomanyrequests",
    "requestlimitexceeded",
})

#: Lower-cased substrings that mark a refusal as transient. The fleet function
#: appends ``Retry shortly``/``retry after`` to every recoverable refusal.
TRANSIENT_MESSAGE_MARKERS = (
    "fleet busy",
    "retry shortly",
    "retry after",
    "conditional check failed",
    "throttl",
    "too many requests",
    "rate exceeded",
)

#: Automatic retry defaults for a transient refusal (``--no-retry`` disables).
DEFAULT_RETRY_ATTEMPTS = 5
DEFAULT_RETRY_BASE_DELAY = 1.0
DEFAULT_RETRY_MAX_DELAY = 30.0
DEFAULT_RETRY_JITTER = 0.5

#: The worker models this checkout knows to run through a Codex client, whose
#: on-disk ``session.jsonl`` is Codex's rollout format and not Oh My Pi's.
#: ``omp-job`` keys the same decision off its own fixed list, so the two agree;
#: extend the set (comma-separated) through :data:`CODEX_MODELS_ENV_VAR` if the
#: worker ever grows one.
CODEX_MODELS = frozenset({"codex-modal", "codex-bedrock", "codex-astra"})

#: Environment variable extending :data:`CODEX_MODELS`, never replacing it.
CODEX_MODELS_ENV_VAR = "OTTO_AWS_CODEX_MODELS"

#: The client families whose sessions are not interchangeable.
SESSION_PROVIDERS = ("codex", "omp")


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

    @property
    def transient(self) -> bool:
        """Whether this refusal is a recoverable collision, safe to retry.

        One global DynamoDB lock serialises every fleet action, so a refusal in
        the fleet function's ``Fleet busy`` words (or its ``busy`` code) is a
        lost race, not a defect: the request changed nothing and may be retried.
        """

        return _is_transient(self.reason_code, self.message)


def _infer_reason_code(message: str) -> str | None:
    """The reason code for a bare-string refusal message, or ``None``.

    The fleet function answers a lost DynamoDB lock with a plain
    ``Fleet busy. Retry shortly`` string, not a structured code, so the driver
    recognises its own transient refusals by their words.
    """

    text = message.lower()
    if any(marker in text for marker in TRANSIENT_MESSAGE_MARKERS):
        return "fleet-busy"
    return None


def _is_transient(reason_code: str | None, message: str) -> bool:
    """Whether a refusal is a recoverable collision rather than a real refusal."""

    if isinstance(reason_code, str) and reason_code.lower() in TRANSIENT_REASON_CODES:
        return True
    text = str(message or "").lower()
    return any(marker in text for marker in TRANSIENT_MESSAGE_MARKERS)


@dataclass(frozen=True)
class RetryPolicy:
    """Bounded, jittered retry of a transient (``Fleet busy``) refusal.

    One global DynamoDB lock serialises every fleet action, so 4-5 parallel
    project lanes collide by design. ``max_attempts`` counts the first try, so
    ``1`` disables retries (the ``--no-retry`` flag); each wait doubles up to
    ``max_delay`` and is jittered by ``jitter`` so the lanes do not resynchronise
    on the same instant.
    """

    max_attempts: int = DEFAULT_RETRY_ATTEMPTS
    base_delay: float = DEFAULT_RETRY_BASE_DELAY
    max_delay: float = DEFAULT_RETRY_MAX_DELAY
    jitter: float = DEFAULT_RETRY_JITTER

    def __post_init__(self) -> None:
        if isinstance(self.max_attempts, bool) or not isinstance(self.max_attempts, int) \
                or self.max_attempts < 1:
            raise ValidationError("max_attempts must be an integer of at least 1",
                                  field="max_attempts")
        for name in ("base_delay", "max_delay", "jitter"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
                raise ValidationError(f"{name} must be a non-negative number", field=name)
        if self.max_delay < self.base_delay:
            raise ValidationError("max_delay must be at least base_delay", field="max_delay")

    @property
    def enabled(self) -> bool:
        """Whether any automatic retry is configured."""

        return self.max_attempts > 1

    def delay(self, attempt: int, rng: Callable[[], float]) -> float:
        """The seconds to wait before retry ``attempt`` (0-based), jittered."""

        ceiling = min(self.max_delay, self.base_delay * (2 ** attempt))
        spread = ceiling * self.jitter
        return max(0.0, ceiling - spread + rng() * spread * 2)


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


def _bounded_extend_minutes(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValidationError(
            f"minutes must be an integer between {MIN_MINUTES} and {MAX_EXTEND_MINUTES}",
            field="minutes",
        )
    if not MIN_MINUTES <= value <= MAX_EXTEND_MINUTES:
        raise ValidationError(
            f"minutes must be between {MIN_MINUTES} and {MAX_EXTEND_MINUTES}", field="minutes"
        )
    return value


def compute_inner_job_timeout(lease_minutes: int, requested_timeout: float | None = None) -> float:
    """The inner job deadline (seconds), derived from the **outer** lease (Astra §1).

    The outer lease covers setup time as well as the job, so a worker-side
    deadline that equals the lease leaves nothing for finalization and a job is
    killed mid-upload. The inner deadline holds back a reserve of
    ``min(INNER_MAX_RESERVE_SECONDS, INNER_RESERVE_FRACTION * lease_seconds)`` —
    ``90`` seconds of a 10-minute lease, never a fixed ``600`` — and is
    ``lease_seconds - reserve``.

    ``requested_timeout`` is an explicit worker-side budget; when it is shorter
    than the derived deadline it wins, so a caller can always ask for less (but
    never quietly for more than the lease allows).
    """

    if isinstance(lease_minutes, bool) or not isinstance(lease_minutes, int):
        raise ValidationError("lease_minutes must be an integer", field="lease_minutes")
    if not MIN_MINUTES <= lease_minutes <= MAX_MINUTES:
        raise ValidationError(
            f"lease_minutes must be between {MIN_MINUTES} and {MAX_MINUTES}",
            field="lease_minutes",
        )
    lease_seconds = float(lease_minutes) * 60.0
    reserve = min(float(INNER_MAX_RESERVE_SECONDS), lease_seconds * INNER_RESERVE_FRACTION)
    derived = lease_seconds - reserve
    if requested_timeout is None:
        return derived
    if isinstance(requested_timeout, bool) or not isinstance(requested_timeout, (int, float)):
        raise ValidationError("requested_timeout must be a number of seconds",
                              field="requested_timeout")
    if requested_timeout <= 0:
        raise ValidationError("requested_timeout must be positive", field="requested_timeout")
    return min(derived, float(requested_timeout))


def compute_remaining_job_timeout(
    lease_minutes: int,
    setup_elapsed_seconds: float = 0.0,
    *,
    min_safe_seconds: float = MIN_SAFE_WORKER_SECONDS,
    requested_timeout: float | None = None,
) -> float:
    """Remaining worker budget (seconds) after setup wait and drain reserve (``#646``).

    Derived strictly from the outer supervisor lease minus ``setup_elapsed_seconds``
    and the finalization reserve from :func:`compute_inner_job_timeout`. When
    setup delay leaves less than ``min_safe_seconds`` the call raises
    :class:`ValidationError` — refusing early instead of rounding up past the
    supervisor deadline.
    """

    derived_without_setup = compute_inner_job_timeout(lease_minutes)
    if isinstance(setup_elapsed_seconds, bool) or not isinstance(setup_elapsed_seconds, (int, float)):
        raise ValidationError("setup_elapsed_seconds must be a non-negative number",
                              field="setup_elapsed_seconds")
    if setup_elapsed_seconds < 0:
        raise ValidationError("setup_elapsed_seconds must be non-negative",
                              field="setup_elapsed_seconds")
    if isinstance(min_safe_seconds, bool) or not isinstance(min_safe_seconds, (int, float)):
        raise ValidationError("min_safe_seconds must be a positive number",
                              field="min_safe_seconds")
    if min_safe_seconds <= 0:
        raise ValidationError("min_safe_seconds must be positive", field="min_safe_seconds")
    available = derived_without_setup - float(setup_elapsed_seconds)
    if available < float(min_safe_seconds):
        raise ValidationError(
            f"remaining worker budget ({available:.1f}s) after {setup_elapsed_seconds:.1f}s "
            f"setup wait is below minimum safe worker time ({min_safe_seconds:.1f}s); "
            f"refuse or hand off early rather than exceeding the supervisor deadline",
            field="setup_elapsed_seconds",
            remaining_seconds=available,
            min_safe_seconds=float(min_safe_seconds),
        )
    if requested_timeout is None:
        return available
    if isinstance(requested_timeout, bool) or not isinstance(requested_timeout, (int, float)):
        raise ValidationError("requested_timeout must be a number of seconds",
                              field="requested_timeout")
    if requested_timeout <= 0:
        raise ValidationError("requested_timeout must be positive", field="requested_timeout")
    return min(available, float(requested_timeout))


def worker_deadline_env(
    lease_minutes: int,
    *,
    started_epoch: float,
    setup_elapsed_seconds: float = 0.0,
    min_safe_seconds: float = MIN_SAFE_WORKER_SECONDS,
    requested_timeout: float | None = None,
) -> dict[str, str]:
    """Environment variables a supervisor/wrapper exports into ``omp-job`` (``#646``).

    Exports the actual remaining worker timeout and deadline epochs computed
    after setup wait and drain reserve, so ``omp-job`` finalizes and uploads
    ``$OMP_OUT`` before the outer process-group ``SIGTERM`` fires.
    """

    if isinstance(started_epoch, bool) or not isinstance(started_epoch, (int, float)):
        raise ValidationError("started_epoch must be a unix timestamp", field="started_epoch")
    remaining = compute_remaining_job_timeout(
        lease_minutes,
        setup_elapsed_seconds,
        min_safe_seconds=min_safe_seconds,
        requested_timeout=requested_timeout,
    )
    outer_deadline = int(float(started_epoch) + float(lease_minutes) * 60.0)
    worker_deadline = int(float(started_epoch) + float(setup_elapsed_seconds) + remaining)
    # Never round up to or past the outer deadline.
    if worker_deadline >= outer_deadline:
        worker_deadline = outer_deadline - 1
    return {
        "OMP_JOB_TIMEOUT": str(int(remaining)),
        "OMP_JOB_DEADLINE_EPOCH": str(worker_deadline),
        "OMP_JOB_OUTER_DEADLINE_EPOCH": str(outer_deadline),
    }


def check_pre_proof_budget(
    remaining_seconds: float,
    estimated_proof_seconds: float,
    *,
    drain_reserve_seconds: float = 0.0,
    checkpoint_ref: str = "",
) -> dict[str, Any]:
    """Gate a long proof behind a durable checkpoint and remaining supervisor time (``#646``)."""

    for name, val in (
        ("remaining_seconds", remaining_seconds),
        ("estimated_proof_seconds", estimated_proof_seconds),
        ("drain_reserve_seconds", drain_reserve_seconds),
    ):
        if isinstance(val, bool) or not isinstance(val, (int, float)) or val < 0:
            raise ValidationError(f"{name} must be a non-negative number", field=name)
    required = float(estimated_proof_seconds) + float(drain_reserve_seconds)
    ref = str(checkpoint_ref or "").strip()
    if not ref:
        return {
            "action": "checkpoint_required",
            "proceed": False,
            "reason": "durable pre-proof checkpoint required before starting proof",
            "remaining_seconds": float(remaining_seconds),
            "required_seconds": required,
            "checkpoint_ref": "",
        }
    if float(remaining_seconds) < required:
        return {
            "action": "handoff",
            "proceed": False,
            "reason": "remaining supervisor budget is insufficient for proof plus drain reserve",
            "remaining_seconds": float(remaining_seconds),
            "required_seconds": required,
            "checkpoint_ref": ref,
        }
    return {
        "action": "proceed",
        "proceed": True,
        "reason": "pre-proof checkpoint persisted and remaining budget covers proof plus drain",
        "remaining_seconds": float(remaining_seconds),
        "required_seconds": required,
        "checkpoint_ref": ref,
    }


def workspace_readiness(instance_id: str, workspace: str, reply: Mapping[str, Any] | None) -> dict[str, Any]:
    """A workspace-aware readiness verdict from one host's ``ready`` reply.

    The transport ``ready`` probe is unchanged: this reads whatever evidential
    fields the host supplied — ``workspace``, ``workspaces``, ``readiness`` or a
    top-level ``ready`` — and reports ``READY`` / ``NOT_READY`` / ``UNKNOWN``.
    A **legacy host** that predates workspace-aware probing supplies none of
    them and answers ``UNKNOWN`` honestly, so no Lambda or CloudFormation
    redeploy is required to start reporting.
    """

    instance = _instance_id(instance_id)
    name = _choice(workspace, READINESS_WORKSPACES, "workspace")
    result: dict[str, Any] = {"instance_id": instance, "workspace": name, "state": "UNKNOWN"}
    if not isinstance(reply, Mapping):
        return result
    raw: Any = None
    known = reply.get("workspaces")
    if isinstance(known, Mapping):
        # A host that reports per-workspace evidence: this workspace's entry is
        # the evidence, and a missing entry is no evidence at all.
        raw = known.get(name)
    elif reply.get("workspace") in (None, name) and "readiness" in reply:
        # A host that reports one workspace's readiness directly. A bare
        # top-level ``ready`` is *transport* readiness — whether the host can
        # take a job at all — and is never workspace evidence.
        raw = reply.get("readiness")
    state = _readiness_state(raw)
    if state is not None:
        result["state"] = state
        if isinstance(raw, Mapping):
            for key in ("detail", "stage", "reason"):
                if key in raw:
                    result[key] = raw[key]
        elif isinstance(raw, str) and raw.strip() and raw.strip().lower() not in _READINESS_TOKENS:
            result["detail"] = raw.strip()
    return result


def _readiness_state(raw: Any) -> str | None:
    """Normalise a host's readiness evidence to a known state, or ``None``."""

    if isinstance(raw, bool):
        return "READY" if raw else "NOT_READY"
    if isinstance(raw, Mapping):
        raw = raw.get("state", raw.get("status"))
    if not isinstance(raw, str) or not raw.strip():
        return None
    token = raw.strip().lower().replace(" ", "_")
    if token in _READINESS_TOKENS:
        return _READINESS_TOKENS[token]
    for part in re.split(r"[^a-z]+", token):
        if part in _READINESS_TOKENS:
            return _READINESS_TOKENS[part]
    return None


def _job_id(value: Any) -> str:
    if value is None:
        return uuid.uuid4().hex
    if not isinstance(value, str) or not JOB_ID_PATTERN.match(value):
        raise ValidationError(
            "job_id must be 32 lowercase hexadecimal characters", field="job_id"
        )
    return value



def _matching(value: Any, pattern: re.Pattern[str], field_name: str, expectation: str) -> str:
    if not isinstance(value, str) or not pattern.match(value):
        raise ValidationError(f"{field_name} must be {expectation}", field=field_name)
    return value


def _resume_job(value: Any) -> str:
    """The 32-hex id of the job whose session this job continues."""

    return _matching(value, JOB_ID_PATTERN, "resume_job",
                     "32 lowercase hexadecimal characters")


def codex_models(env: Mapping[str, str] | None = None) -> frozenset[str]:
    """The worker models treated as the Codex client family.

    :data:`CODEX_MODELS` is the built-in set; ``OTTO_AWS_CODEX_MODELS`` adds to
    it (comma-separated) so the driver stays data-driven if the worker grows a
    Codex-backed model this checkout does not yet name.
    """

    environ = os.environ if env is None else env
    named = environ.get(CODEX_MODELS_ENV_VAR)
    if not named:
        return CODEX_MODELS
    return CODEX_MODELS | {item.strip() for item in named.split(",") if item.strip()}


def session_provider(model: str, *, codex: frozenset[str] | set[str] | None = None) -> str:
    """The client family that will write a job's ``session.jsonl``.

    ``omp-job`` runs a Codex client for :data:`CODEX_MODELS` and an Oh My Pi
    client otherwise, and the two write different session formats. A
    ``--resume-job`` copies the prior job's session file verbatim, so this is
    recorded alongside each job and compared before a resume is sent.
    """

    return "codex" if model in (CODEX_MODELS if codex is None else codex) else "omp"


def _instance_id(value: Any) -> str:
    return _matching(value, INSTANCE_ID_PATTERN, "instance_id", "an EC2 instance id such as i-0123456789abcdef0")


def _command_id(value: Any) -> str:
    return _matching(value, COMMAND_ID_PATTERN, "command_id", "an SSM command id")


def _name(value: Any) -> str:
    return _matching(
        value, NAME_PATTERN, "name",
        "1-40 lowercase letters, digits or hyphens, starting with a letter",
    )


def _owner(value: Any) -> str:
    return _matching(
        value, OWNER_PATTERN, "owner",
        "1-40 lowercase letters, digits or hyphens, starting with a letter",
    )


def _client_token(value: Any) -> str:
    return _matching(value, CLIENT_TOKEN_PATTERN, "client_token", "1-64 letters, digits or . _ : -")


def _allocation_id(value: Any) -> str:
    return _matching(value, ALLOCATION_ID_PATTERN, "allocation_id", "1-128 letters, digits or . _ : -")


def _writer_generation(value: Any) -> str:
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 999_999_999:
        raise ValidationError("writer_generation must be a non-negative integer", field="writer_generation")
    return str(value)


def _choice(value: Any, allowed: Sequence[str], field_name: str) -> str:
    if value not in allowed:
        raise ValidationError(
            f"{field_name} must be one of {', '.join(allowed)}", field=field_name
        )
    return str(value)


def _instance_type(value: Any) -> str:
    return _choice(value, INSTANCE_TYPES, "instance_type")


def _workspace(value: Any) -> str:
    return _choice(value, WORKSPACES, "workspace")


def _tool_mode(value: Any) -> str:
    return _choice(value, TOOL_MODES, "tools")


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
        retry: RetryPolicy | None = None,
        sleeper: Callable[[float], None] | None = None,
        random_source: Callable[[], float] | None = None,
    ) -> None:
        self.config = config
        self._base_env = dict(os.environ if env is None else env)
        self._invoker = invoker if invoker is not None else self._invoke_aws
        self._git_runner = git_runner if git_runner is not None else self._run_git
        self._git_bin = git_bin
        if retry is None:
            retry = RetryPolicy()
        if not isinstance(retry, RetryPolicy):
            raise ConfigError("retry must be a RetryPolicy")
        self.retry = retry
        self._sleeper = sleeper if sleeper is not None else time.sleep
        self._random = random_source if random_source is not None else random.random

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
        """Invoke one action, retrying a transient ``Fleet busy`` refusal.

        The fleet function serialises every action behind one global lock, so a
        lost race is expected when several lanes run at once. A transient
        refusal changed nothing, so the identical payload (same ``job_id``, so
        still idempotent) is retried on a bounded, jittered backoff.
        """

        payload: dict[str, Any] = {"action": action}
        payload.update(fields)
        bearer = self._read_bearer()
        attempt = 0
        while True:
            try:
                with tempfile.TemporaryDirectory(prefix="otto-ec2-fleet-") as directory:
                    invocation = build_invocation(self.config, payload, directory, bearer=bearer)
                    response = self._invoker(invocation)
                return self._unwrap(response)
            except FleetRefused as exc:
                if attempt + 1 >= self.retry.max_attempts or not exc.transient:
                    raise
                self._sleeper(self.retry.delay(attempt, self._random))
                attempt += 1

    @staticmethod
    def _unwrap(response: Any) -> Mapping[str, Any]:
        if not isinstance(response, Mapping):
            raise InvocationError("fleet function returned a non-object response")
        error = response.get("error")
        if error:
            if isinstance(error, Mapping):
                message = str(error.get("message") or "fleet function refused the request")
                code = error.get("code")
                reason_code = code if isinstance(code, str) and code else _infer_reason_code(message)
                raise FleetRefused(message, reason_code=reason_code)
            text = str(error)
            raise FleetRefused(text, reason_code=_infer_reason_code(text))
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

        return self._call("list")

    def launch_host(
        self,
        name: str,
        instance_type: str,
        *,
        owner: str | None = None,
        client_token: str | None = None,
        allocation_id: str | None = None,
        writer_generation: int | None = None,
    ) -> Mapping[str, Any]:
        """Create a worker host of ``instance_type`` and register it as ``name``.

        A name is stable: launching one that is already tracked reuses its
        instance, so retrying after a timeout never creates a second host. When
        ``owner`` is given the new host's lease is claimed for it; omitting it
        leaves the request byte-for-byte as before.

        ``client_token`` makes the launch idempotent on the caller's own token: the
        function buys at most one machine per token, answers a replay with that
        machine (``reused``) even after it has been terminated, and tags it so
        :meth:`describe_by_token` can find it. ``allocation_id`` and
        ``writer_generation`` are recorded with it and need a ``client_token``.
        """

        if client_token is None and (allocation_id is not None or writer_generation is not None):
            raise ValidationError(
                "allocation_id and writer_generation need a client_token", field="client_token"
            )
        extra: dict[str, Any] = {}
        if owner is not None:
            extra["owner"] = _owner(owner)
        if client_token is not None:
            extra["client_token"] = _client_token(client_token)
        if allocation_id is not None:
            extra["allocation_id"] = _allocation_id(allocation_id)
        if writer_generation is not None:
            extra["writer_generation"] = _writer_generation(writer_generation)
        return self._call(
            "launch",
            name=_name(name),
            instance_type=_instance_type(instance_type),
            **extra,
        )

    def describe_by_token(self, client_token: str) -> Mapping[str, Any]:
        """Find the host a launch token bought, running or long terminated.

        Replies ``{"found": False}`` or ``{"found": True, "instance": {...}}`` with the
        instance id, state, disk GiB and the token's allocation. A terminated host stays
        findable after EC2 stops listing it.
        """

        return self._call("describe_by_token", client_token=_client_token(client_token))

    def reconcile_storage(self, instance_id: str) -> Mapping[str, Any]:
        """Report the EBS GiB one host still bills, and whether the function could verify it."""

        return self._call("reconcile_storage", instance_id=_instance_id(instance_id))

    def extend_host(
        self, instance_id: str, minutes: int, *, owner: str | None = None
    ) -> Mapping[str, Any]:
        """Extend one running host's lease, optionally claiming it for ``owner``.

        ``minutes`` is bounded to ``10``–``480``. The function refuses a host it
        cannot see or that is not ``running``, and never lets a lease run more
        than 24 hours from now, so a heartbeat can only ever add time within
        that ceiling.
        """

        return self._call(
            "extend",
            instance_id=_instance_id(instance_id),
            minutes=str(_bounded_extend_minutes(minutes)),
            **({"owner": _owner(owner)} if owner is not None else {}),
        )

    def start_host(self, instance_id: str) -> Mapping[str, Any]:
        """Start a stopped worker host."""

        return self._call("start", instance_id=_instance_id(instance_id))

    def stop_host(self, instance_id: str) -> Mapping[str, Any]:
        """Stop a running worker host, keeping its disk."""

        return self._call("stop", instance_id=_instance_id(instance_id))

    def terminate_host(self, instance_id: str, confirm: str) -> Mapping[str, Any]:
        """Terminate a worker host, deleting its disk.

        Termination is irreversible, so ``confirm`` must repeat ``instance_id``
        exactly; a mismatch is refused before any request leaves the machine. The
        function itself re-checks the confirmation, so it travels with the call.
        """

        instance = _instance_id(instance_id)
        if confirm != instance:
            raise ValidationError(
                "confirm must repeat the instance id exactly", field="confirm"
            )
        return self._call("terminate", instance_id=instance, confirm=instance)

    def status(self, instance_id: str) -> Mapping[str, Any]:
        """Return the provider and agent state for one host."""

        return self._call("status", instance_id=_instance_id(instance_id))

    def ready(self, instance_id: str) -> Mapping[str, Any]:
        """Report whether one host is reachable and idle enough for a job.

        This is **transport readiness** and is unchanged: whether the host can
        take a job at all. Workspace readiness (is the *astrid* checkout
        present and current on this host?) is a separate probe — see
        :meth:`ready_workspace` — and never narrows this one.
        """

        return self._call("ready", instance_id=_instance_id(instance_id))

    def ready_workspace(self, instance_id: str, workspace: str) -> dict[str, Any]:
        """Report one host's readiness for ``workspace`` (``home`` or ``astrid``).

        The transport ``ready`` probe is called unchanged; its reply is read for
        whatever workspace evidence the host supplies and normalised to
        ``READY`` / ``NOT_READY`` / ``UNKNOWN``. A legacy host supplies none and
        reports ``UNKNOWN`` — no Lambda or CloudFormation redeploy is required
        to start reporting, and an unavailable workspace is never reported as
        ready.
        """

        name = _choice(workspace, READINESS_WORKSPACES, "workspace")
        reply = self.ready(instance_id)
        return workspace_readiness(instance_id, name, reply)

    # -- job operations ----------------------------------------------------
    def submit_job(
        self,
        *,
        instance_id: str,
        prompt: str,
        model: str,
        minutes: int,
        workspace: str,
        tools: str = "on",
        job_id: str | None = None,
        owner: str | None = None,
        resume_job: str | None = None,
    ) -> Mapping[str, Any]:
        """Submit one bounded job and return its identity.

        The prompt is bounded to :data:`PROMPT_LIMIT_BYTES` UTF-8 bytes, the
        runtime to ``10``–``120`` minutes and the job identity to a 32-hex
        token, so a retry with the same ``job_id`` is idempotent. ``workspace``
        selects one of :data:`WORKSPACES`; ``tools`` selects one of
        :data:`TOOL_MODES`. ``owner``, when given, claims the host's lease for
        that label and is otherwise left off the request entirely. ``resume_job``,
        when given, prepends a ``RESUME_JOB: <id>`` first line so the worker's
        ``omp-job`` continues that earlier job's session; the directive counts
        against :data:`PROMPT_LIMIT_BYTES`.
        """

        instance = _instance_id(instance_id)
        text = _require_text(prompt, "prompt")
        if resume_job is not None:
            text = f"{RESUME_JOB_HEADER}{_resume_job(resume_job)}\n{text}"
        encoded = text.encode("utf-8")
        if len(encoded) > PROMPT_LIMIT_BYTES:
            raise ValidationError(
                f"prompt is {len(encoded)} bytes; the limit is {PROMPT_LIMIT_BYTES}",
                field="prompt",
            )
        identity = _job_id(job_id)
        result = self._call(
            "run",
            instance_id=instance,
            job_id=identity,
            model=_require_text(model, "model"),
            prompt=text,
            minutes=str(_bounded_minutes(minutes)),
            workspace=_workspace(workspace),
            tools=_tool_mode(tools),
            **({"owner": _owner(owner)} if owner is not None else {}),
        )
        # The identity is what makes a retry idempotent, so it is always
        # reported even when the function's own reply omits it.
        return {**result, "job_id": result.get("job_id", identity)}

    def poll_result(self, job_id: str, instance_id: str, command_id: str) -> Mapping[str, Any]:
        """Read the current result of a submitted job."""

        return self._call(
            "result",
            instance_id=_instance_id(instance_id),
            job_id=_job_id(job_id),
            command_id=_command_id(command_id),
        )

    def lookup_result(self, job_id: str, instance_id: str) -> Mapping[str, Any]:
        """Resolve a lost submit reply without sending a run request.

        Only the fleet's explicit, identity-bound negative answer proves absence.
        A reservation without a command may already have reached SSM.
        """
        _matching(job_id, JOB_ID_PATTERN, "job_id", "32 lowercase hexadecimal characters")
        result = self._call("result", instance_id=_instance_id(instance_id), job_id=job_id)
        state = result.get("lookup")
        if (result.get("ok") is not True or result.get("job_id") != job_id
                or result.get("instance_id") != instance_id
                or state not in ("absent", "unconfirmed", "in_progress", "terminal")):
            raise InvocationError("unverified fleet result lookup")
        if state in ("absent", "unconfirmed"):
            if result.get("command_id") is not None or result.get("status") is not None:
                raise InvocationError("conflicting fleet result lookup")
        else:
            _command_id(result.get("command_id"))
        return result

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
    "BUSY_MESSAGE",
    "CODEX_MODELS",
    "CODEX_MODELS_ENV_VAR",
    "COMMAND_ID_PATTERN",
    "ConfigError",
    "DEFAULT_REGION",
    "DEFAULT_RETRY_ATTEMPTS",
    "DEFAULT_RETRY_BASE_DELAY",
    "DEFAULT_RETRY_JITTER",
    "DEFAULT_RETRY_MAX_DELAY",
    "Ec2FleetConfig",
    "Ec2FleetTransport",
    "FleetError",
    "FleetRefused",
    "INNER_MAX_RESERVE_SECONDS",
    "INNER_RESERVE_FRACTION",
    "INSTANCE_ID_PATTERN",
    "INSTANCE_TYPES",
    "Invocation",
    "InvocationError",
    "JOB_ID_PATTERN",
    "MAX_EXTEND_MINUTES",
    "MAX_MINUTES",
    "MIN_MINUTES",
    "MIN_SAFE_WORKER_SECONDS",
    "NAME_PATTERN",
    "OWNER_PATTERN",
    "PAYLOAD_FILE_MODE",
    "PROMPT_LIMIT_BYTES",
    "READINESS_STATES",
    "READINESS_WORKSPACES",
    "RESUME_JOB_HEADER",
    "RetryPolicy",
    "SESSION_PROVIDERS",
    "TOOL_MODES",
    "TRANSIENT_MESSAGE_MARKERS",
    "TRANSIENT_REASON_CODES",
    "ValidationError",
    "WORKSPACES",
    "build_invocation",
    "canonical_payload",
    "check_pre_proof_budget",
    "codex_models",
    "compute_inner_job_timeout",
    "compute_remaining_job_timeout",
    "detect_aws_bin",
    "session_provider",
    "worker_deadline_env",
    "workspace_readiness",
]
