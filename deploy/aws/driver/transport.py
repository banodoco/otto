"""Provider transport seam for the AWS worker task driver (AW-3).

The driver never talks to AWS directly. It takes an injected transport whose
surface is exactly the four ECS calls a bounded standalone worker attempt
needs: ``RunTask``, ``DescribeTasks``, ``ListTasks`` and ``StopTask``. There is
deliberately no pricing, cost, budget, account-attribute or export call: launch
through verified shutdown must work with **no billing permission**
(``dev/releases/managed-workers/aws.md``), and a driver that could ask for a
price could block a stop on an accounting answer.

``SimulatedEcsTransport`` reproduces the provider behaviour the checklist calls
out, so the driver's handling of it is provable offline:

- client-token idempotency: the same token with the same parameters returns the
  same task; the same token with different parameters is refused the way ECS
  refuses it;
- eventual consistency: a freshly created task is absent from readback until it
  becomes visible, and its ``lastStatus`` advances
  ``PROVISIONING`` → ``PENDING`` → ``RUNNING`` over successive reads;
- paged listings with opaque ``nextToken`` markers, plus ``failures[]`` entries
  for identities that cannot be described;
- delayed stop settlement, so ``StopTask`` can be accepted before the task
  reads back as ``STOPPED``;
- fault injection for a lost ``RunTask`` reply, provider ``failures[]``, and
  failed reads or stops.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any, Callable, Mapping, Protocol, Sequence, runtime_checkable

from .errors import ProviderError, TransportError
from .model import Status

RUN_TASK = "RunTask"
DESCRIBE_TASKS = "DescribeTasks"
LIST_TASKS = "ListTasks"
STOP_TASK = "StopTask"

# The complete provider surface a worker attempt may use. Anything outside this
# set is a boundary violation, including every billing or pricing API.
ALLOWED_CALLS = frozenset({RUN_TASK, DESCRIBE_TASKS, LIST_TASKS, STOP_TASK})

_STEPWISE = (Status.PROVISIONING, Status.PENDING, Status.RUNNING)


def iso_now() -> str:
    """Return the current UTC time in the ISO-8601 shape ECS reports."""

    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@runtime_checkable
class EcsTransport(Protocol):
    """The four provider calls the driver is allowed to make."""

    def run_task(self, *, cluster: str, task_definition: str, client_token: str, count: int,
                 launch_type: str, started_by: str, tags: Mapping[str, str],
                 overrides: Mapping[str, Any]) -> Mapping[str, Any]:
        """Start one bounded standalone task. Reusing a token returns its task."""

    def describe_tasks(self, *, cluster: str, tasks: Sequence[str]) -> Mapping[str, Any]:
        """Read tasks back by identity; unreadable identities appear in ``failures``."""

    def list_tasks(self, *, cluster: str, started_by: str = "", next_token: str = "",
                   max_results: int = 0) -> Mapping[str, Any]:
        """Page through task identities, optionally filtered by ``startedBy``."""

    def stop_task(self, *, cluster: str, task: str, reason: str) -> Mapping[str, Any]:
        """Request a stop for exactly one task identity."""


class SimulatedEcsTransport:
    """An in-memory ECS task API with scriptable faults.

    The simulator stands in for the provider, not for the driver: it keeps its
    own state, enforces client-token uniqueness and answers with the response
    shapes the real API returns.
    """

    def __init__(self, *, region: str = "eu-central-1", account: str = "123456789012",
                 page_size: int = 2, visibility_delay_polls: int = 0,
                 transition_polls: int = 1, stop_settles_after_polls: int = 0,
                 clock: Callable[[], str] | None = None) -> None:
        self.region = region
        self.account = account
        self.page_size = page_size
        self.visibility_delay_polls = visibility_delay_polls
        self.transition_polls = max(1, transition_polls)
        self.stop_settles_after_polls = stop_settles_after_polls
        #: Every provider call, in order, by API name.
        self.calls: list[str] = []
        #: Every client token presented to RunTask, in order.
        self.tokens_seen: list[str] = []
        #: Fault injection: identities a listing reports but cannot describe.
        self.stale_listing_arns: list[str] = []
        #: Fault injection: the next RunTask creates its task, then loses the reply.
        self.lose_next_run_task_reply = False
        #: Fault injection: the next RunTask returns these ``failures[]`` entries.
        self.run_task_failures: list[dict[str, Any]] | None = None
        self.describe_failures_remaining = 0
        self.list_failures_remaining = 0
        self.stop_failures_remaining = 0
        self._clock = clock or iso_now
        self._tasks: dict[str, dict[str, Any]] = {}
        self._requests: dict[str, str] = {}
        self._tokens: dict[str, str] = {}
        self._polls = 0

    # -- provider calls ----------------------------------------------------
    def run_task(self, *, cluster: str, task_definition: str, client_token: str, count: int,
                 launch_type: str, started_by: str, tags: Mapping[str, str],
                 overrides: Mapping[str, Any]) -> Mapping[str, Any]:
        self._tick()
        self.calls.append(RUN_TASK)
        self.tokens_seen.append(client_token)
        request = _canonical({
            "cluster": cluster, "task_definition": task_definition, "count": count,
            "launch_type": launch_type, "started_by": started_by,
            "tags": {str(key): str(value) for key, value in tags.items()},
            "overrides": dict(overrides),
        })
        known = self._tokens.get(client_token)
        if known is not None:
            if self._requests[client_token] != request:
                raise ProviderError(
                    f"client token {client_token} is already bound to other launch parameters",
                    provider_code="ClientException", client_token=client_token)
            return {"tasks": [self._project(self._tasks[known])], "failures": []}
        if self.run_task_failures is not None:
            failures, self.run_task_failures = self.run_task_failures, None
            return {"tasks": [], "failures": [dict(entry) for entry in failures]}

        arn = f"arn:aws:ecs:{self.region}:{self.account}:task/{cluster}/{uuid.uuid4().hex[:12]}"
        self._tasks[arn] = {
            "taskArn": arn,
            "clusterName": cluster,
            "taskDefinitionArn": task_definition,
            "launchType": launch_type,
            "startedBy": started_by,
            "createdAt": self._clock(),
            "tags": [{"key": key, "value": value} for key, value in sorted(tags.items())],
            "status": Status.PROVISIONING,
            "startedAt": "",
            "stoppedAt": "",
            "stoppedReason": "",
            "stopping": False,
            "stop_polls": 0,
            "visible_after": self._polls + self.visibility_delay_polls,
        }
        self._tokens[client_token] = arn
        self._requests[client_token] = request
        if self.lose_next_run_task_reply:
            self.lose_next_run_task_reply = False
            raise TransportError("RunTask reply lost after the request was accepted",
                                 client_token=client_token)
        return {"tasks": [self._project(self._tasks[arn])], "failures": []}

    def describe_tasks(self, *, cluster: str, tasks: Sequence[str]) -> Mapping[str, Any]:
        self._tick()
        self.calls.append(DESCRIBE_TASKS)
        if self.describe_failures_remaining > 0:
            self.describe_failures_remaining -= 1
            raise TransportError(f"DescribeTasks read failed for {cluster}", cluster=cluster)
        found: list[dict[str, Any]] = []
        failures: list[dict[str, Any]] = []
        for arn in tasks:
            state = self._tasks.get(str(arn))
            if state is None or not self._visible(state):
                failures.append({"arn": str(arn), "reason": "MISSING"})
            else:
                found.append(self._project(state))
        return {"tasks": found, "failures": failures}

    def list_tasks(self, *, cluster: str, started_by: str = "", next_token: str = "",
                   max_results: int = 0) -> Mapping[str, Any]:
        self._tick()
        self.calls.append(LIST_TASKS)
        if self.list_failures_remaining > 0:
            self.list_failures_remaining -= 1
            raise TransportError(f"ListTasks read failed for {cluster}", cluster=cluster)
        arns = sorted(
            arn for arn, state in self._tasks.items()
            if state["clusterName"] == cluster
            and (not started_by or state["startedBy"] == started_by)
            and self._visible(state)
        )
        if not next_token and self.stale_listing_arns:
            # A task the listing saw but that is no longer describable inside the
            # same window: a paginated read must surface it, not drop it.
            stale, self.stale_listing_arns = self.stale_listing_arns, []
            arns.extend(str(arn) for arn in reversed(stale))
        offset = int(next_token or 0)
        size = max_results or self.page_size
        page = arns[offset:offset + size]
        following = offset + size
        return {"taskArns": page, "nextToken": str(following) if following < len(arns) else ""}

    def stop_task(self, *, cluster: str, task: str, reason: str) -> Mapping[str, Any]:
        self._tick()
        self.calls.append(STOP_TASK)
        if self.stop_failures_remaining > 0:
            self.stop_failures_remaining -= 1
            raise TransportError(f"StopTask reply lost for {task}", task=task)
        state = self._tasks.get(str(task))
        if state is None:
            raise ProviderError(f"task {task} is not known in {cluster}",
                                provider_code="InvalidParameterException", task=task)
        if state["status"] != Status.STOPPED:
            state["stopping"] = True
            state["stoppedReason"] = reason
            state["stop_polls"] = 0
        return {"task": self._project(state)}

    # -- observability -----------------------------------------------------
    def resource_for_token(self, client_token: str) -> str:
        """Return the task ARN a client token is bound to, or ""."""

        return self._tokens.get(client_token, "")

    def task_status(self, arn: str) -> str:
        """Return the last status the provider reports for ``arn``."""

        state = self._tasks.get(str(arn))
        return state["status"] if state else Status.UNKNOWN

    def running_tasks(self) -> list[str]:
        """Return every task the provider still considers active."""

        return sorted(arn for arn, state in self._tasks.items() if state["status"] != Status.STOPPED)

    def inject_foreign_task(self, *, cluster: str, started_by: str, task_definition: str,
                            status: str = Status.RUNNING,
                            tags: Mapping[str, str] | None = None) -> str:
        """Create a task this driver did not launch, for refusal checks."""

        arn = f"arn:aws:ecs:{self.region}:{self.account}:task/{cluster}/{uuid.uuid4().hex[:12]}"
        self._tasks[arn] = {
            "taskArn": arn,
            "clusterName": cluster,
            "taskDefinitionArn": task_definition,
            "launchType": "FARGATE",
            "startedBy": started_by,
            "createdAt": self._clock(),
            "tags": [{"key": key, "value": value} for key, value in sorted((tags or {}).items())],
            "status": status,
            "startedAt": self._clock() if status == Status.RUNNING else "",
            "stoppedAt": "",
            "stoppedReason": "",
            "stopping": False,
            "stop_polls": 0,
            "visible_after": self._polls,
        }
        return arn

    # -- internals ---------------------------------------------------------
    def _tick(self) -> None:
        self._polls += 1

    def _visible(self, state: Mapping[str, Any]) -> bool:
        return self._polls >= state["visible_after"]

    def _project(self, state: dict[str, Any]) -> dict[str, Any]:
        """Advance and render one task in the DescribeTasks response shape."""

        if state["stopping"]:
            state["stop_polls"] += 1
            if state["stop_polls"] > self.stop_settles_after_polls:
                state["status"] = Status.STOPPED
                state["stoppedAt"] = state["stoppedAt"] or self._clock()
            else:
                state["status"] = Status.STOPPING
        elif state["status"] != Status.STOPPED:
            steps = (self._polls - state["visible_after"]) // self.transition_polls
            state["status"] = _STEPWISE[min(max(steps, 0), len(_STEPWISE) - 1)]
            if state["status"] == Status.RUNNING and not state["startedAt"]:
                state["startedAt"] = self._clock()
        return {
            "taskArn": state["taskArn"],
            "clusterArn": (f"arn:aws:ecs:{self.region}:{self.account}"
                           f":cluster/{state['clusterName']}"),
            "taskDefinitionArn": state["taskDefinitionArn"],
            "lastStatus": state["status"],
            "desiredStatus": "STOPPED" if state["stopping"] else "RUNNING",
            "launchType": state["launchType"],
            "startedBy": state["startedBy"],
            "createdAt": state["createdAt"],
            "startedAt": state["startedAt"],
            "stoppedAt": state["stoppedAt"],
            "stoppedReason": state["stoppedReason"],
            "tags": [dict(entry) for entry in state["tags"]],
        }


def _canonical(payload: Mapping[str, Any]) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
