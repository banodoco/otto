"""The EC2 fleet behind the AW-3 task-driver seam.

``TaskDriver`` makes no AWS call of its own: it acts on an injected transport
whose surface is exactly four ECS task calls (``transport.EcsTransport``). This
module presents the deployed OMP EC2 fleet — one lambda endpoint answering
``list``, ``status``, ``run``, ``stop`` and ``result`` — through that same
surface, so one ``TaskDriver`` drives an ECS Fargate task and a live EC2
``omp-fleet`` job with no second interface and no second ledger:

| shared call | fleet action | what it means here |
| --- | --- | --- |
| ``run_task`` | ``run`` | submit one bounded job to the host the driver calls its cluster |
| ``describe_tasks`` | ``result``, ``status`` | read one job, or one host, back by its handle |
| ``list_tasks`` | ``list`` | the cluster host, the only resource the fleet lists |
| ``stop_task`` | ``stop`` | stop the host that owns the job, keeping its disk |

The job's parameters ride in the launch intent's ``overrides``, which is the
only field the shared ``RunTask`` call leaves for them: ``model``, ``prompt`` and
``minutes`` are required, ``workspace`` defaults to ``home`` (its own work
directory per job), ``tools`` to ``off``, and ``instance_id`` to the cluster. A
caller who overrides any of them changes the intent fingerprint, so a retry with
different parameters is refused by the driver instead of reaching the fleet.

Three provider facts shape the adapter, and none of them is smoothed over:

- **The job id is the idempotency key.** ``RunTask``'s client token is hashed
  into the 32-hex ``job_id`` the fleet accepts, so a retry reuses one creature's
  identity instead of starting a second job.
- **The fleet lists hosts, not jobs, and has no task-level stop.** ``list_tasks``
  therefore reports the cluster's host; a launch whose reply was lost cannot be
  named by listing, so the driver keeps the outcome unresolved
  (``errors.OutcomeUnknown``) rather than stopping a job it cannot name, and
  recovers on the next ``launch`` of the same operation, which re-sends the
  identical job id. ``stop_task`` stops the host, the fleet's retirement action.
- **The fleet reports no timestamps.** A terminal command is what "the job has
  ended" looks like, so the driver's stopped state follows the provider's
  ``STOPPED`` status rather than a stop time the fleet never sends; the provider's
  own terminal state (``Success``, ``Failed``, ``TimedOut`` …) is kept as the
  record's stop reason instead of being flattened away.

The identity the driver stores is this adapter's handle —
``otto-ec2/<instance-id>/<job-id>/<command-id>`` — decoded from the job's
coordinates, never a committed ARN. The adapter carries no account identifier,
credential, endpoint or secret of its own; ``Ec2FleetTransport`` reads every
runtime value from the environment.
"""

from __future__ import annotations

import hashlib
from typing import Any, Mapping, Sequence

from .ec2_fleet_transport import (
    INSTANCE_ID_PATTERN,
    ConfigError,
    Ec2FleetTransport,
    FleetRefused,
    InvocationError,
    ValidationError,
    compute_remaining_job_timeout,
)
from .errors import InvalidIntent, ProviderError, TransportError
from .model import Status

#: The prefix of every resource id this adapter hands the driver.
HANDLE_PREFIX = "otto-ec2"

#: What a fleet job cannot be submitted without, and the conservative values the
#: adapter supplies when the intent says nothing: a job gets its own home
#: directory and no tool access unless the override asks for more.
REQUIRED_OVERRIDES = ("model", "prompt", "minutes")
DEFAULT_WORKSPACE = "home"
DEFAULT_TOOLS = "off"

#: The SSM command states the fleet reports for a job, and the EC2 states it
#: reports for a host, mapped onto the ``lastStatus`` values the driver branches
#: on. A terminal command is a stopped task.
JOB_STATUS: Mapping[str, str] = {
    "Pending": Status.PENDING,
    "Delayed": Status.PENDING,
    "InProgress": Status.RUNNING,
    "Cancelling": Status.STOPPING,
    "Success": Status.STOPPED,
    "Cancelled": Status.STOPPED,
    "TimedOut": Status.STOPPED,
    "Failed": Status.STOPPED,
    "Undeliverable": Status.STOPPED,
    "Terminated": Status.STOPPED,
}
HOST_STATUS: Mapping[str, str] = {
    "pending": Status.PENDING,
    "unconfirmed": Status.PENDING,
    "running": Status.RUNNING,
    "stopping": Status.STOPPING,
    "stopped": Status.STOPPED,
    "terminated": Status.STOPPED,
}

__all__ = [
    "DEFAULT_TOOLS",
    "DEFAULT_WORKSPACE",
    "Ec2TaskDriverTransport",
    "HANDLE_PREFIX",
    "HOST_STATUS",
    "JOB_STATUS",
    "REQUIRED_OVERRIDES",
    "build_handle",
    "job_id_for",
    "parse_handle",
]


def job_id_for(client_token: str) -> str:
    """Return the fleet job id that binds one launch's client token to one job.

    The mapping is a pure function of the token the driver already persists, so a
    retry after a crash or a lost reply names the same job rather than a new one.
    """

    material = f"{HANDLE_PREFIX}/{client_token}".encode("utf-8")
    return hashlib.sha256(material).hexdigest()[:32]


def build_handle(instance_id: str, job_id: str = "", command_id: str = "") -> str:
    """Return this adapter's resource id for one fleet job or host."""

    return "/".join((HANDLE_PREFIX, str(instance_id), str(job_id), str(command_id)))


def parse_handle(handle: str) -> tuple[str, str, str]:
    """Return ``(instance_id, job_id, command_id)`` for one resource id."""

    parts = str(handle).split("/")
    if len(parts) != 4 or parts[0] != HANDLE_PREFIX:
        raise InvalidIntent(f"{handle!r} is not an EC2 fleet resource id",
                            field="resource_id")
    if not INSTANCE_ID_PATTERN.match(parts[1]):
        raise InvalidIntent(f"{handle!r} does not name an EC2 instance",
                            field="resource_id")
    return parts[1], parts[2], parts[3]


def _status(table: Mapping[str, str], value: Any) -> str:
    """Return the ECS status for one provider state, or ``UNKNOWN``."""

    return table.get(str(value or ""), Status.UNKNOWN)


class Ec2TaskDriverTransport:
    """Present one EC2 fleet endpoint as the four-call ECS task transport."""

    def __init__(self, transport: Ec2FleetTransport) -> None:
        self.transport = transport

    # -- the four shared task calls ----------------------------------------
    def run_task(self, *, cluster: str, task_definition: str, client_token: str, count: int,
                 launch_type: str, started_by: str, tags: Mapping[str, str],
                 overrides: Mapping[str, Any]) -> Mapping[str, Any]:
        """Submit one bounded fleet job and report it in ``RunTask``'s shape."""

        instance_id, request = self._job_request(cluster, overrides)
        job_id = job_id_for(client_token)
        try:
            reply = self.transport.submit_job(instance_id=instance_id, job_id=job_id, **request)
        except FleetRefused as refused:
            # A definite refusal: the fleet created nothing, so it is reported the
            # way ``RunTask`` reports ``failures[]`` and the driver turns it into
            # ``LaunchFailed`` with the operator sentence.
            return {"tasks": [], "failures": [_failure(refused)]}
        except InvocationError as error:
            # The request may have reached the fleet. The driver reads the
            # provider back instead of deciding, and never sends a second launch.
            raise TransportError(f"lost RunTask reply for {started_by}: {error}",
                                 started_by=started_by, job_id=job_id) from error
        except (ConfigError, ValidationError) as error:
            raise InvalidIntent(f"the fleet refused this launch before any call: {error}",
                                field="overrides") from error

        command_id = str(reply.get("command_id") or "")
        if not command_id:
            raise TransportError("the fleet accepted the job without a command id to read it by",
                                 started_by=started_by, job_id=job_id)
        task = self._job_view(build_handle(instance_id, job_id, command_id), cluster,
                              task_definition, started_by, reply)
        return {"tasks": [task], "failures": []}

    def describe_tasks(self, *, cluster: str, tasks: Sequence[str]) -> Mapping[str, Any]:
        """Read jobs and hosts back by handle; unreadable handles appear in ``failures``."""

        found: list[dict[str, Any]] = []
        failures: list[dict[str, Any]] = []
        for raw in tasks:
            handle = str(raw)
            try:
                instance_id, job_id, command_id = self._coordinates(handle, cluster)
            except InvalidIntent as error:
                failures.append({"arn": handle, "reason": "INVALID", "detail": str(error)})
                continue
            try:
                if job_id:
                    reply = self.transport.poll_result(job_id, instance_id, command_id)
                    found.append(self._job_view(handle, cluster, "", "", reply))
                else:
                    found.append(self._host_view(handle, cluster,
                                                 self.transport.status(instance_id)))
            except FleetRefused as refused:
                # ``DescribeTasks`` reports identities it cannot describe rather
                # than failing the whole read.
                failures.append({"arn": handle, "reason": refused.reason_code or "refused",
                                 "detail": str(refused)})
            except InvocationError as error:
                raise TransportError(f"lost DescribeTasks reply for {handle}: {error}",
                                     resource_id=handle) from error
        return {"tasks": found, "failures": failures}

    def list_tasks(self, *, cluster: str, started_by: str = "", next_token: str = "",
                   max_results: int = 0) -> Mapping[str, Any]:
        """Report the fleet's host for this cluster, the only resource it lists.

        The fleet answers ``list`` with hosts and has no job listing, so a
        listing can never name a job: a launch whose reply was lost reconciles
        through ``launch`` again, which re-sends the identical job id. The
        listing is complete in one call, so ``next_token`` and ``max_results``
        have nothing to page.
        """

        try:
            reply = self.transport.list_hosts()
        except FleetRefused as refused:
            raise ProviderError(str(refused), provider_code=refused.reason_code or "refused",
                                cluster=cluster) from refused
        except InvocationError as error:
            raise TransportError(f"lost ListTasks reply for {cluster}: {error}",
                                 cluster=cluster) from error

        arns = [
            build_handle(str(row["instance_id"]))
            for row in reply.get("instances") or ()
            if isinstance(row, Mapping) and str(row.get("instance_id") or "") == str(cluster)
        ]
        return {"taskArns": arns, "nextToken": ""}

    def stop_task(self, *, cluster: str, task: str, reason: str) -> Mapping[str, Any]:
        """Stop the host that owns this job; the fleet has no task-level stop."""

        instance_id, _, _ = self._coordinates(str(task), cluster)
        try:
            return self.transport.stop_host(instance_id)
        except FleetRefused as refused:
            # ``StopTask`` has no ``failures[]`` to report into, so a refusal is
            # raised: the driver must not record a stop the provider did not take.
            raise ProviderError(str(refused), provider_code=refused.reason_code or "refused",
                                resource_id=str(task)) from refused
        except InvocationError as error:
            raise TransportError(f"lost StopTask reply for {task}: {error}",
                                 resource_id=str(task)) from error
        except (ConfigError, ValidationError) as error:
            raise InvalidIntent(f"the fleet refused this stop before any call: {error}",
                                field="resource_id") from error

    # -- request and provider shapes ---------------------------------------
    def _job_request(self, cluster: str, overrides: Mapping[str, Any]) -> tuple[str, dict[str, Any]]:
        """Return the target host and the fleet ``run`` parameters of one launch."""

        if not isinstance(overrides, Mapping):
            raise InvalidIntent("a fleet job's parameters must be a mapping",
                                field="overrides", value=type(overrides).__name__)
        missing = [name for name in REQUIRED_OVERRIDES if not overrides.get(name)]
        if missing:
            raise InvalidIntent(
                f"an EC2 fleet job needs {', '.join(missing)} in the launch overrides",
                field="overrides", missing=missing)
        if "setup_elapsed" in overrides or "inner_timeout" in overrides:
            try:
                compute_remaining_job_timeout(
                    overrides["minutes"],
                    overrides.get("setup_elapsed", 0.0),
                    requested_timeout=overrides.get("inner_timeout"),
                )
            except ValidationError as error:
                raise InvalidIntent(
                    f"the fleet refused this launch before any call: {error}",
                    field="overrides",
                ) from error
        return str(overrides.get("instance_id") or cluster), {
            "model": str(overrides["model"]),
            "prompt": str(overrides["prompt"]),
            "minutes": overrides["minutes"],
            "workspace": str(overrides.get("workspace") or DEFAULT_WORKSPACE),
            "tools": str(overrides.get("tools") or DEFAULT_TOOLS),
        }

    def _coordinates(self, handle: str, cluster: str) -> tuple[str, str, str]:
        """Decode one handle, refusing a resource that belongs to another host."""

        instance_id, job_id, command_id = parse_handle(handle)
        if instance_id != str(cluster):
            raise InvalidIntent(
                f"resource {handle} belongs to {instance_id}, not {cluster}",
                field="resource_id")
        return instance_id, job_id, command_id

    @staticmethod
    def _job_view(handle: str, cluster: str, task_definition: str, started_by: str,
                  reply: Mapping[str, Any]) -> dict[str, Any]:
        """Render one fleet job in the ``DescribeTasks`` response shape.

        The fleet reports no task definition, no launch tags and no timestamps,
        so none is invented: the readback carries the handle the driver owns and
        the status the provider reported.
        """

        raw = str(reply.get("status") or "")
        status = _status(JOB_STATUS, raw)
        view: dict[str, Any] = {
            "taskArn": handle,
            "clusterArn": cluster,
            "taskDefinitionArn": task_definition,
            "lastStatus": status,
            "startedBy": started_by,
            "createdAt": "",
            "startedAt": "",
            "stoppedAt": "",
            "stoppedReason": raw if status == Status.STOPPED else "",
            "tags": [],
        }
        if "remaining_budget_s" in reply and reply["remaining_budget_s"] is not None:
            view["remainingBudgetSeconds"] = float(reply["remaining_budget_s"])
        return view

    @staticmethod
    def _host_view(handle: str, cluster: str, reply: Mapping[str, Any]) -> dict[str, Any]:
        """Render one fleet host in the ``DescribeTasks`` response shape."""

        row = reply.get("instance") if isinstance(reply, Mapping) else None
        row = row if isinstance(row, Mapping) else {}
        return {
            "taskArn": handle,
            "clusterArn": cluster,
            "taskDefinitionArn": "",
            "lastStatus": _status(HOST_STATUS, row.get("state")),
            "startedBy": "",
            "createdAt": "",
            "startedAt": "",
            "stoppedAt": "",
            "stoppedReason": "",
            "tags": [],
        }


def _failure(refused: FleetRefused) -> dict[str, str]:
    """Render a fleet refusal as one provider ``failures[]`` entry."""

    return {"reason": str(refused.reason_code or "refused"), "detail": str(refused)}
