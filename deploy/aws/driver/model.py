"""Provider-facing values for the AWS worker task driver (AW-3).

Three values carry the whole contract:

``LaunchIntent``
    The immutable, identified request for one bounded standalone ECS task. It
    carries the operation identity pinned by WS-1 (operation ID, attempt,
    generation, workspace, run, task) plus the exact RunTask parameters. The
    client token and the request fingerprint are both derived from it, so an
    identical retry produces an identical request and a changed retry is
    detectable without touching the provider.

``TaskView``
    A provider task readback (``RunTask``/``DescribeTasks`` shape), including
    the private resource ID (task ARN) and the provider's own start and stop
    times. Times come from the provider, never from the local clock, so
    retrospective accounting survives a clock skew.

``OperationRecord``
    The durable ledger row: one operation identity per provider resource and
    generation. It keeps the operation ID, the private resource ID and the
    provider start and stop times intact through drain, stop and teardown.

``Status`` holds the provider's ``lastStatus`` values; ``State`` holds the
driver's durable operation states. They are separate namespaces on purpose:
``RUNNING`` the provider status and ``RUNNING`` the operation state are not the
same observation, and conflating them hides a task that is running without
being readable.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence, Tuple

from .errors import InvalidIntent


class Status:
    """ECS task ``lastStatus`` values the driver branches on."""

    ACTIVATING = "ACTIVATING"
    PROVISIONING = "PROVISIONING"
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    DEPROVISIONING = "DEPROVISIONING"
    STOPPING = "STOPPING"
    STOPPED = "STOPPED"
    UNKNOWN = "UNKNOWN"


class State:
    """Durable operation states, persisted in the ledger."""

    INTENT = "intent"  # persisted before the effect; the reply may be lost
    LAUNCHED = "launched"  # a provider resource is recorded, not yet running
    RUNNING = "running"
    DRAINING = "draining"  # closing intake and checkpointing before StopTask
    STOPPING = "stopping"  # StopTask accepted, readback not yet stopped
    STOPPED = "stopped"
    REFUSED = "refused"  # definite provider failure; no resource exists
    UNKNOWN = "unknown"  # lost reply, no readback matched yet

    #: States that still owe the operator a verified outcome.
    UNRESOLVED = frozenset({INTENT, LAUNCHED, RUNNING, DRAINING, STOPPING, UNKNOWN})


# Identity tags stamped on every launch. RunTask has no lookup-by-client-token
# call, so a lost reply is matched by listing the launch and confirming these
# tags: the identity lives on the resource itself, not only in local state.
TAG_OPERATION = "otto:operation-id"
TAG_ATTEMPT = "otto:attempt"
TAG_GENERATION = "otto:generation"


def _token(value: Any, field_name: str) -> str:
    """Return ``value`` as a non-empty whitespace-free token, or refuse."""

    if not isinstance(value, str) or not value or any(ch.isspace() for ch in value):
        raise InvalidIntent(f"{field_name} must be a non-empty token", field=field_name)
    return value


def canonical(payload: Mapping[str, Any]) -> str:
    """Return a stable JSON rendering of ``payload``."""

    return json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)


@dataclass(frozen=True)
class LaunchIntent:
    """One immutable, identified request for a bounded standalone task."""

    operation_id: str
    attempt_id: str
    generation: int
    workspace: str
    task: str
    run: str
    task_definition: str
    launch_type: str = "FARGATE"
    count: int = 1
    started_by: str = ""
    tags: Tuple[Tuple[str, str], ...] = ()
    overrides: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        for name in ("operation_id", "attempt_id", "workspace", "task", "run",
                     "task_definition", "launch_type"):
            _token(getattr(self, name), name)
        if type(self.generation) is not int or self.generation <= 0:
            raise InvalidIntent("generation must be a positive integer",
                                field="generation", value=self.generation)
        # "Use RunTask for a bounded standalone task" (aws.md). One provider
        # resource per operation identity keeps lost-reply reconciliation exact.
        if type(self.count) is not int or self.count != 1:
            raise InvalidIntent("a bounded standalone launch runs exactly one task",
                                field="count", value=self.count)
        if not isinstance(self.overrides, Mapping):
            raise InvalidIntent("overrides must be a mapping", field="overrides")
        # ``started_by`` is the ECS marker ``ListTasks`` filters on and the only
        # provider-side lookup ECS offers, so an empty marker is filled from the
        # operation identity instead of being left blank.
        object.__setattr__(self, "started_by", _token(
            self.started_by or f"otto/{self.workspace}/{self.operation_id}", "started_by"))

    def tag_map(self) -> dict[str, str]:
        """Return the resource tags, with the pinned identity tags last."""

        tags = {str(key): str(value) for key, value in self.tags}
        tags.update({
            TAG_OPERATION: self.operation_id,
            TAG_ATTEMPT: self.attempt_id,
            TAG_GENERATION: str(self.generation),
        })
        return tags

    def fingerprint(self) -> str:
        """Return a stable identity for the exact launch parameters."""

        payload = {
            "operation_id": self.operation_id,
            "attempt_id": self.attempt_id,
            "generation": self.generation,
            "workspace": self.workspace,
            "task": self.task,
            "run": self.run,
            "task_definition": self.task_definition,
            "launch_type": self.launch_type,
            "count": self.count,
            "started_by": self.started_by,
            "tags": sorted((str(key), str(value)) for key, value in self.tags),
            "overrides": self.overrides,
        }
        return hashlib.sha256(canonical(payload).encode("utf-8")).hexdigest()

    def client_token(self) -> str:
        """Return the RunTask client token: one immutable attempt, reused exactly.

        The token binds the attempt identity only. ECS rejects the same token
        with different parameters, and the driver refuses such a retry before it
        reaches the provider, so one token can never cover two attempts.
        """

        material = "\n".join((self.operation_id, self.attempt_id, f"g{self.generation}"))
        digest = hashlib.sha256(material.encode("utf-8")).hexdigest()
        return "ot-" + digest[:40]


@dataclass(frozen=True)
class TaskView:
    """A provider task, parsed from the ECS response shape."""

    resource_id: str
    cluster: str = ""
    task_definition: str = ""
    last_status: str = Status.UNKNOWN
    started_by: str = ""
    created_at: str = ""
    started_at: str = ""
    stopped_at: str = ""
    stop_reason: str = ""
    tags: Mapping[str, str] = field(default_factory=dict)

    @classmethod
    def from_provider(cls, task: Mapping[str, Any]) -> "TaskView":
        tags = {
            str(entry.get("key")): str(entry.get("value"))
            for entry in task.get("tags") or ()
            if isinstance(entry, Mapping)
        }
        return cls(
            resource_id=str(task.get("taskArn") or ""),
            cluster=str(task.get("clusterArn") or ""),
            task_definition=str(task.get("taskDefinitionArn") or ""),
            last_status=str(task.get("lastStatus") or Status.UNKNOWN),
            started_by=str(task.get("startedBy") or ""),
            created_at=str(task.get("createdAt") or ""),
            started_at=str(task.get("startedAt") or ""),
            stopped_at=str(task.get("stoppedAt") or ""),
            stop_reason=str(task.get("stoppedReason") or ""),
            tags=tags,
        )

    def to_dict(self) -> dict[str, Any]:
        """Return the readback as a plain mapping."""

        return {
            "resource_id": self.resource_id,
            "cluster": self.cluster,
            "task_definition": self.task_definition,
            "last_status": self.last_status,
            "started_by": self.started_by,
            "created_at": self.created_at,
            "started_at": self.started_at,
            "stopped_at": self.stopped_at,
            "stop_reason": self.stop_reason,
            "tags": dict(self.tags),
        }


@dataclass
class OperationRecord:
    """One durable operation identity, persisted outside any supervised process."""

    operation_id: str
    attempt_id: str
    generation: int
    workspace: str
    task: str
    run: str
    cluster: str
    task_definition: str
    fingerprint: str
    client_token: str
    started_by: str
    state: str = State.INTENT
    resource_id: str = ""
    created_at: str = ""
    started_at: str = ""
    stopped_at: str = ""
    last_status: str = ""
    stop_reason: str = ""
    checkpoint_ref: str = ""
    failure_reason: str = ""
    failures: Tuple[Mapping[str, Any], ...] = ()
    updated_at: str = ""

    # -- construction ------------------------------------------------------
    @classmethod
    def from_intent(cls, intent: LaunchIntent, *, cluster: str,
                    now: str = "") -> "OperationRecord":
        return cls(
            operation_id=intent.operation_id,
            attempt_id=intent.attempt_id,
            generation=intent.generation,
            workspace=intent.workspace,
            task=intent.task,
            run=intent.run,
            cluster=cluster,
            task_definition=intent.task_definition,
            fingerprint=intent.fingerprint(),
            client_token=intent.client_token(),
            started_by=intent.started_by,
            updated_at=now,
        )

    @property
    def unresolved(self) -> bool:
        """True while this operation still owes the operator an outcome."""

        return self.state in State.UNRESOLVED

    # -- transitions -------------------------------------------------------
    def absorb(self, view: TaskView) -> "OperationRecord":
        """Merge a provider readback, keeping provider times authoritative."""

        if view.resource_id and not self.resource_id:
            self.resource_id = view.resource_id
        if view.created_at and not self.created_at:
            self.created_at = view.created_at
        if view.started_at:
            self.started_at = view.started_at
        if view.stop_reason:
            # The provider's own terminal word is authoritative: ECS echoes the
            # reason StopTask was given, and the EC2 fleet reports the job's
            # outcome (``Success``, ``Failed``, ``TimedOut`` …) and no
            # timestamps at all, so an outcome the fleet did state is never
            # flattened into the request that asked for the stop.
            self.stop_reason = view.stop_reason
        if view.last_status:
            self.last_status = view.last_status
        if view.stopped_at:
            self.stopped_at = view.stopped_at
        if view.stopped_at or view.last_status == Status.STOPPED:
            # A task the provider reports as stopped is stopped, whether or not it
            # also reports a stop time: the EC2 fleet reports a terminal status
            # and no timestamps at all.
            self.state = State.STOPPED
        elif view.last_status == Status.STOPPING:
            self.state = State.STOPPING
        elif self.state in (State.INTENT, State.LAUNCHED, State.UNKNOWN):
            self.state = State.RUNNING if view.last_status == Status.RUNNING else State.LAUNCHED
        return self

    # -- serialisation -----------------------------------------------------
    def to_dict(self) -> dict[str, Any]:
        """Return the ledger row as a plain mapping."""

        return {
            "operation_id": self.operation_id,
            "attempt_id": self.attempt_id,
            "generation": self.generation,
            "workspace": self.workspace,
            "task": self.task,
            "run": self.run,
            "cluster": self.cluster,
            "task_definition": self.task_definition,
            "fingerprint": self.fingerprint,
            "client_token": self.client_token,
            "started_by": self.started_by,
            "state": self.state,
            "resource_id": self.resource_id,
            "created_at": self.created_at,
            "started_at": self.started_at,
            "stopped_at": self.stopped_at,
            "last_status": self.last_status,
            "stop_reason": self.stop_reason,
            "checkpoint_ref": self.checkpoint_ref,
            "failure_reason": self.failure_reason,
            "failures": [dict(entry) for entry in self.failures],
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "OperationRecord":
        raw = dict(data)
        raw["failures"] = tuple(raw.get("failures") or ())
        known = set(cls.__dataclass_fields__)
        return cls(**{key: value for key, value in raw.items() if key in known})

    def as_receipt(self) -> dict[str, Any]:
        """Return the stable operator view retained for retrospective reporting."""

        receipt = self.to_dict()
        receipt["unresolved"] = self.unresolved
        return receipt


def provider_tag(view: TaskView, name: str) -> str:
    """Return a tag value from a provider readback."""

    return str(view.tags.get(name, ""))


def identity_matches(view: TaskView, record: OperationRecord) -> bool:
    """True when ``view`` is the exact provider resource of ``record``."""

    return (
        view.started_by == record.started_by
        and view.task_definition == record.task_definition
        and provider_tag(view, TAG_OPERATION) == record.operation_id
        and provider_tag(view, TAG_ATTEMPT) == record.attempt_id
        and provider_tag(view, TAG_GENERATION) == str(record.generation)
    )


def failure_summary(failures: Sequence[Mapping[str, Any]]) -> str:
    """Render provider ``failures[]`` entries as one operator sentence."""

    parts = []
    for entry in failures:
        reason = str(entry.get("reason") or "")
        detail = str(entry.get("detail") or entry.get("arn") or "")
        parts.append(f"{reason}: {detail}" if detail else reason)
    return "; ".join(part for part in parts if part)
