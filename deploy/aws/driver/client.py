"""Task operations for the AWS worker environment (AW-3).

The driver is the only place that turns an admitted worker attempt into a
provider task. It performs six operations, all provable offline:

``launch``
    Persist intent, then ``RunTask`` with the intent's client token. A repeated
    launch with identical inputs returns the original task; a retry that changes
    the immutable parameters is refused without touching the provider. A lost
    reply is reconciled by readback, never by sending a second launch.
``reconcile``
    Read the provider first and adopt the task matching the operation's
    ``startedBy`` marker and pinned identity tags.
``list_tasks``
    Walk every listing page, batch-describing each page, so the operator sees
    the remaining tasks and unreadable identities instead of a truncated view.
``wait_for_status``
    Bounded polling across the delayed ``PROVISIONING`` → ``PENDING`` →
    ``RUNNING`` progression and delayed stop settlement.
``drain``
    Record the checkpoint that must precede ``StopTask``.
``stop`` / ``teardown``
    Stop exactly the private resource this operation owns, then retain the
    operation ID, the private resource ID and the provider start and stop times.

Every refusal is a ``DriverError`` subclass; nothing is swallowed, and an
unresolved outcome stays visible instead of being reported as a clean stop.
"""

from __future__ import annotations

import time
from typing import Any, Callable, Iterable

from .errors import (
    AmbiguousResource,
    ConflictingRetry,
    DriverError,
    InvalidIntent,
    LaunchFailed,
    NotOwner,
    OutcomeUnknown,
    TimeoutWaiting,
    TransportError,
    UnknownOperation,
)
from .ledger import OperationLedger
from .model import (
    LaunchIntent,
    OperationRecord,
    State,
    Status,
    TaskView,
    failure_summary,
    identity_matches,
)
from .transport import EcsTransport, iso_now

# The driver never constructs a provider client of its own, so with an injected
# simulator it cannot reach a live account. The flag is asserted by the proof.
MODE = "offline"

DEFAULT_POLL_INTERVAL = 2.0
DEFAULT_MAX_POLLS = 10


def _require_text(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise DriverError(f"{field} must be a non-empty string", field=field)
    return value


class TaskDriver:
    """Provider task operations for one cluster, behind an injected transport."""

    def __init__(self, transport: EcsTransport, ledger: OperationLedger, *, cluster: str,
                 poll_interval: float = DEFAULT_POLL_INTERVAL,
                 max_polls: int = DEFAULT_MAX_POLLS,
                 sleep: Callable[[float], None] = time.sleep,
                 now: Callable[[], str] = iso_now) -> None:
        if not isinstance(transport, EcsTransport):
            raise DriverError("a transport implementing the four ECS task calls is required")
        self.transport = transport
        self.ledger = ledger
        self.cluster = _require_text(cluster, "cluster")
        self.poll_interval = poll_interval
        self.max_polls = max_polls
        self._sleep = sleep
        self._now = now

    # -- launch ------------------------------------------------------------
    def launch(self, intent: LaunchIntent) -> dict[str, Any]:
        """Start one bounded standalone task, or return the task already started."""

        if not isinstance(intent, LaunchIntent):
            raise InvalidIntent("launch requires a launch intent")
        fingerprint = intent.fingerprint()
        record = self.ledger.get(intent.operation_id)
        if record is not None:
            if record.fingerprint != fingerprint or record.cluster != self.cluster:
                raise ConflictingRetry(
                    f"operation {intent.operation_id} is already bound to another launch request",
                    operation_id=intent.operation_id, cluster=record.cluster,
                    recorded=record.fingerprint, requested=fingerprint)
            if record.resource_id:
                # Duplicate start: one operation identity, one provider resource.
                return record.as_receipt()
        else:
            record = OperationRecord.from_intent(intent, cluster=self.cluster, now=self._now())

        # Store intent before the effect. The token is on the row, so a retry
        # after a crash reuses the original client token and exact parameters,
        # and a lost reply can be reconciled rather than repeated.
        record.state = State.INTENT
        record.failure_reason = ""
        record.failures = ()
        record.updated_at = self._now()
        self.ledger.put(record)

        try:
            response = self.transport.run_task(
                cluster=self.cluster,
                task_definition=intent.task_definition,
                client_token=intent.client_token(),
                count=intent.count,
                launch_type=intent.launch_type,
                started_by=intent.started_by,
                tags=intent.tag_map(),
                overrides=dict(intent.overrides),
            )
        except TransportError as error:
            # The request may have reached the provider. Read it back instead of
            # deciding, and never send a second launch.
            return self._recover_lost_reply(record, error)

        tasks = tuple(response.get("tasks") or ())
        failures = tuple(response.get("failures") or ())
        if not tasks:
            record.state = State.REFUSED
            record.failures = failures
            record.failure_reason = failure_summary(failures) or "provider returned no task"
            record.updated_at = self._now()
            self.ledger.put(record)
            raise LaunchFailed(record.failure_reason, operation_id=record.operation_id,
                               failures=list(failures))
        if len(tasks) > 1:
            raise AmbiguousResource(
                f"operation {record.operation_id} asked for one task and received {len(tasks)}",
                operation_id=record.operation_id,
                resources=[task.get("taskArn") for task in tasks])

        record.failures = failures
        record.absorb(TaskView.from_provider(tasks[0]))
        record.updated_at = self._now()
        self.ledger.put(record)
        return record.as_receipt()

    def _recover_lost_reply(self, record: OperationRecord, error: Exception) -> dict[str, Any]:
        """Read the provider before deciding whether the lost launch happened."""

        for attempt in range(self.max_polls):
            view = self._find_by_identity(record)
            if view is not None:
                record.absorb(view)
                record.failure_reason = ""
                record.updated_at = self._now()
                self.ledger.put(record)
                return record.as_receipt()
            if attempt + 1 < self.max_polls:
                self._sleep(self.poll_interval)
        record.state = State.UNKNOWN
        record.failure_reason = (f"lost RunTask reply ({error}); no readable task for "
                                 f"{record.started_by}")
        record.updated_at = self._now()
        self.ledger.put(record)
        raise OutcomeUnknown(record.failure_reason, operation_id=record.operation_id,
                             client_token=record.client_token)

    # -- readback ----------------------------------------------------------
    def reconcile(self, operation_id: str) -> dict[str, Any]:
        """Reconcile one operation against the provider, reading before deciding."""

        record = self._require(operation_id)
        view = (self._describe_one(record) if record.resource_id
                else self._find_by_identity(record))
        if view is not None:
            record.absorb(view)
        record.updated_at = self._now()
        self.ledger.put(record)
        return record.as_receipt()

    def inspect(self, operation_id: str) -> dict[str, Any]:
        """Return the retained record without contacting the provider."""

        return self._require(operation_id).as_receipt()

    def list_operations(self) -> list[dict[str, Any]]:
        """Return every retained operation record, ordered by operation ID."""

        return [record.as_receipt() for record in self.ledger.rows()]

    def list_tasks(self, *, started_by: str = "", max_pages: int = 0) -> dict[str, Any]:
        """Walk every listing page and batch-describe it."""

        tasks: list[TaskView] = []
        missing: list[str] = []
        token = ""
        pages = 0
        complete = True
        while True:
            response = self.transport.list_tasks(
                cluster=self.cluster, started_by=started_by, next_token=token, max_results=0)
            pages += 1
            arns = [str(arn) for arn in response.get("taskArns") or ()]
            if arns:
                described = self.transport.describe_tasks(cluster=self.cluster, tasks=arns)
                tasks.extend(TaskView.from_provider(task)
                             for task in described.get("tasks") or ())
                missing.extend(str(entry.get("arn") or "")
                               for entry in described.get("failures") or ())
            token = str(response.get("nextToken") or "")
            if not token:
                break
            if max_pages and pages >= max_pages:
                complete = False
                break
        tasks.sort(key=lambda task: task.resource_id)
        return {"tasks": tasks, "missing": sorted(missing), "pages": pages,
                "complete": complete, "next_token": token}

    def wait_for_status(self, operation_id: str, statuses: str | Iterable[str], *,
                        max_polls: int = 0) -> dict[str, Any]:
        """Poll the exact resource until it reports one of ``statuses``."""

        record = self._require(operation_id)
        if not record.resource_id:
            raise UnknownOperation(
                f"operation {operation_id} has no provider resource to read",
                operation_id=operation_id)
        wanted = {statuses} if isinstance(statuses, str) else set(statuses)
        limit = max_polls or self.max_polls
        for attempt in range(limit):
            view = self._describe_one(record)
            if view is not None:
                record.absorb(view)
                record.updated_at = self._now()
                self.ledger.put(record)
                if view.last_status in wanted:
                    return record.as_receipt()
            if attempt + 1 < limit:
                self._sleep(self.poll_interval)
        raise TimeoutWaiting(
            f"task {record.resource_id} never reached {sorted(wanted)}; "
            f"last status {record.last_status or 'unknown'}",
            operation_id=operation_id, last_status=record.last_status)

    # -- drain, stop and teardown ------------------------------------------
    def drain(self, operation_id: str, *, checkpoint_ref: str) -> dict[str, Any]:
        """Record the checkpoint that must precede StopTask for this attempt."""

        _require_text(checkpoint_ref, "checkpoint reference")
        record = self._require(operation_id)
        if not record.resource_id:
            raise UnknownOperation(
                f"operation {operation_id} has no provider resource to drain",
                operation_id=operation_id)
        record.checkpoint_ref = checkpoint_ref
        if record.state not in (State.STOPPING, State.STOPPED):
            record.state = State.DRAINING
        record.updated_at = self._now()
        self.ledger.put(record)
        return record.as_receipt()

    def stop(self, operation_id: str, *, reason: str,
             expected_resource_id: str = "") -> dict[str, Any]:
        """Stop the one task this operation owns, then read the result back."""

        _require_text(reason, "stop reason")
        record = self._require(operation_id)
        if not record.resource_id:
            raise UnknownOperation(
                f"operation {operation_id} has no provider resource to stop",
                operation_id=operation_id)
        if expected_resource_id and expected_resource_id != record.resource_id:
            # A caller holding a stale or successor identity must never redirect
            # the stop at a different task: no action targets the replacement
            # (dev/releases/managed-workers/retirement.md).
            raise NotOwner(
                f"operation {operation_id} owns {record.resource_id}, not {expected_resource_id}",
                operation_id=operation_id, owner=record.resource_id,
                requested=expected_resource_id)
        if record.state == State.STOPPED:
            # Idempotent stop: the provider is not asked a second time.
            record.updated_at = self._now()
            self.ledger.put(record)
            return record.as_receipt()

        record.stop_reason = reason
        record.failure_reason = ""
        record.state = State.STOPPING
        record.updated_at = self._now()
        self.ledger.put(record)
        try:
            self.transport.stop_task(cluster=record.cluster, task=record.resource_id, reason=reason)
        except TransportError as error:
            # The stop was requested but not acknowledged. Keep the durable
            # intent and leave the outcome unresolved for readback.
            record.failure_reason = f"lost StopTask reply ({error})"
            record.updated_at = self._now()
            self.ledger.put(record)
            raise

        view = self._describe_one(record)
        if view is not None:
            record.absorb(view)
        if record.last_status != Status.STOPPED:
            # Readback decides: a stop the provider has not read back as stopped
            # leaves the outcome visible instead of being reported as a clean stop.
            record.state = State.STOPPING
        record.updated_at = self._now()
        self.ledger.put(record)
        return record.as_receipt()

    def teardown(self, operation_id: str) -> dict[str, Any]:
        """Retain the retrospective record for a removed task, deleting nothing."""

        record = self._require(operation_id)
        record.updated_at = self._now()
        self.ledger.put(record)
        return record.as_receipt()

    # -- internals ---------------------------------------------------------
    def _require(self, operation_id: str) -> OperationRecord:
        _require_text(operation_id, "operation ID")
        record = self.ledger.get(operation_id)
        if record is None:
            raise UnknownOperation(f"no operation record for {operation_id}",
                                   operation_id=operation_id)
        return record

    def _describe_one(self, record: OperationRecord) -> TaskView | None:
        response = self.transport.describe_tasks(cluster=record.cluster,
                                                 tasks=[record.resource_id])
        tasks = tuple(response.get("tasks") or ())
        return TaskView.from_provider(tasks[0]) if tasks else None

    def _find_by_identity(self, record: OperationRecord) -> TaskView | None:
        """Find the provider task whose identity tags match this operation.

        ``ListTasks`` can filter by the ``startedBy`` marker, so the listing is
        bounded to this attempt before the identity tags are confirmed.
        """

        listing = self.list_tasks(started_by=record.started_by)
        matches = [task for task in listing["tasks"] if identity_matches(task, record)]
        if not matches:
            return None
        if len(matches) > 1:
            raise AmbiguousResource(
                f"operation {record.operation_id} matches {len(matches)} provider resources",
                operation_id=record.operation_id,
                resources=[task.resource_id for task in matches])
        return matches[0]
