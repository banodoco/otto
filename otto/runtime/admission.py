"""HC-4b.4 -- bounded on-demand worker admission, live-holder queueing and
fenced takeover.

``otto.wake.LaunchOnWake`` decides *whether* one board message may start a
worker at all; this module decides *which worker*, and it is the one place a
running holder is ever displaced.  It composes four seams that already exist and
re-implements none of them:

* ``otto.wake.JobObservation`` (HC-4b.1's ``FleetJobObserver``) -- who holds the
  route's slot right now, or ``unknown`` when that cannot be seen;
* ``otto.runtime.store.RuntimeAuthority`` (HC-4b.2's ``GitHubBackedAuthority``)
  -- the durable generation fence and its compare-and-swap takeover;
* ``otto.hosts.worker_limits.ProviderLimits`` (WS-3) -- the bounded provider
  pool, so a host starts a worker only while it holds a live access grant with a
  free slot.  There is no unbounded path: admission *is* the bound;
* ``otto.hosts.worker_health`` (RT-1) and ``otto.hosts.worker_drain`` (RT-3) --
  the only evidence that may authorise displacing a live holder, injected here
  (the verdict and the stop) exactly as ``otto/runtime/quick_chat.py`` injects
  its reader, state source, authority and stop.

Five outcomes, one per situation the card names:

* ``QUEUE``    -- a holder already runs this route: the message is delivered to
  it, never to a second worker.
* ``WAIT``     -- the fleet cannot be observed (``JOB_UNKNOWN``): a second
  holder is never started; the next mover is named with the explanation.
* ``LAUNCH``   -- the slot is free and the provider pool admits one bounded
  on-demand worker for this exact operation identity.
* ``TAKEOVER`` -- a holder is provably terminable (RT-1 ``may_terminate``)
  *and* has been drained to a confirmed stop (RT-3) for its exact identity;
  only then is the coordination generation bumped by compare-and-swap and the
  freed provider slot re-admitted for the successor.
* ``REFUSED``  -- the pool is full, the access grant lapsed, the health evidence
  is insufficient or the drain is unresolved: nothing is started.

The order is the card's own sentence -- *health check and drain before any
generation bump* -- so a stale holder can never write as its successor: the
predecessor is stopped and its identity re-checked first, the fence moves second,
and only a fenced successor is admitted third.
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Mapping, Protocol, runtime_checkable

from ..wake import JOB_ABSENT, JOB_RUNNING, JOB_UNKNOWN, NEXT_MOVER

__all__ = [
    "LAUNCH",
    "QUEUE",
    "REFUSED",
    "TAKEOVER",
    "WAIT",
    "AdmissionDecision",
    "HolderStopper",
    "NEXT_MOVER",
    "SlotIdentity",
    "WorkerAdmission",
    "stop_outcome",
]

#: The five admission outcomes.  ``launch`` and ``takeover`` are the only two
#: that start a worker; everything else leaves the fleet exactly as it was.
LAUNCH = "launch"
QUEUE = "queue"
TAKEOVER = "takeover"
WAIT = "wait"
REFUSED = "refused"

ACTIONS = (LAUNCH, QUEUE, TAKEOVER, WAIT, REFUSED)

#: The RT-3 drain outcome that means the predecessor's provider resource was
#: read back as stopped.  Named here as a literal so this module imports no part
#: of the ``deploy`` tree; ``otto.hosts.worker_drain.Outcome.STOPPED`` is the
#: value it must equal.
STOPPED = "stopped"


def _text(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be non-empty text")
    return value


def _positive(value: Any, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ValueError(f"{name} must be a positive integer")
    return value


@dataclass(frozen=True)
class SlotIdentity:
    """The exact, provider-stable identity of one managed-worker attempt.

    The ``operation_id`` / ``attempt_id`` / ``generation`` triple is the identity
    the rest of the managed-worker path already stamps on every launch, so one
    admission, one provider slot and one drain target name the same thing.
    """

    operation_id: str
    attempt_id: str
    generation: int

    def __post_init__(self) -> None:
        _text(self.operation_id, "operation_id")
        _text(self.attempt_id, "attempt_id")
        _positive(self.generation, "generation")

    @property
    def key(self) -> str:
        """The pool/drain key: one row per exact attempt."""
        return f"{self.operation_id}/{self.attempt_id}/g{self.generation}"

    def to_dict(self) -> dict[str, Any]:
        return {"operation_id": self.operation_id, "attempt_id": self.attempt_id,
                "generation": self.generation}


@dataclass(frozen=True)
class AdmissionDecision:
    """The one evidenced decision for a route's next worker.

    ``action`` is the whole contract; every other field explains it.  ``holder``
    is the live job a ``queue`` delivers to; ``generation`` is the coordination
    fence a ``launch``/``takeover`` proceeds under; ``occupancy`` is the provider
    pool's occupancy after the act; ``next_mover`` is named on ``wait``/``refused``
    so a blocked wake always says who moves it on.
    """

    action: str
    reason: str
    holder: str = ""
    generation: int = 0
    occupancy: int = 0
    next_mover: str = ""
    identity: str = ""

    def __post_init__(self) -> None:
        if self.action not in ACTIONS:
            raise ValueError(f"unknown admission action {self.action!r}")

    @property
    def starts_worker(self) -> bool:
        """True only for the two outcomes that start a bounded worker."""
        return self.action in (LAUNCH, TAKEOVER)

    def to_dict(self) -> dict[str, Any]:
        return {"action": self.action, "reason": self.reason, "holder": self.holder,
                "generation": self.generation, "occupancy": self.occupancy,
                "next_mover": self.next_mover, "identity": self.identity}


@runtime_checkable
class HolderStopper(Protocol):
    """RT-3's drained, identity-rechecked stop for one predecessor.

    The caller wires ``otto.hosts.worker_drain`` (the ``DrainCoordinator`` over
    one ``StopDriver``) behind this protocol; the returned receipt's ``outcome``
    is ``stopped`` only when the provider read the *exact* resource back as gone.
    A ``checkpoint-lost``, ``pending-delivery``, ``live-child`` or ``replaced``
    receipt is not a stop, so it never authorises a replacement.
    """

    def stop(self, identity: SlotIdentity, *, reason: str, requested_by: str) -> Any:
        """Return a receipt whose ``outcome`` is ``stopped`` iff the stop is confirmed."""


def stop_outcome(receipt: Any) -> str:
    """The ``outcome`` a stop receipt reports, or ``""`` for an unusable one."""
    value = getattr(receipt, "outcome", None)
    return value if isinstance(value, str) else ""


class WorkerAdmission:
    """Bounded on-demand admission for one route, over injected seams.

    ``observation`` answers who holds the slot (``otto.wake.JobObservation``);
    ``authority`` is the durable generation fence (``GitHubBackedAuthority``);
    ``limits`` is the bounded provider pool (``ProviderLimits``); ``stopper`` is
    RT-3's fenced stop.  ``clock`` supplies ``now`` so a decision is
    deterministic under test.
    """

    def __init__(self, *, observation: Any, authority: Any, limits: Any,
                 stopper: HolderStopper, holder_label: str = "",
                 next_mover: str = NEXT_MOVER, clock=time.time) -> None:
        for name, value in (("observation", observation), ("authority", authority),
                            ("limits", limits)):
            if value is None:
                raise ValueError(f"a worker admission needs a {name}")
        if not callable(getattr(stopper, "stop", None)):
            raise ValueError("a worker admission needs a holder stopper")
        self.observation = observation
        self.authority = authority
        self.limits = limits
        self.stopper = stopper
        self.holder_label = holder_label
        self.next_mover = next_mover
        self.clock = clock

    # -- the two admission acts -------------------------------------------
    def decide(self, route: Any, *, operation: SlotIdentity) -> AdmissionDecision:
        """Queue on a live holder, wait on an unobservable fleet, or admit one worker.

        A render-free decision: it reads the fleet and the provider pool and
        starts nothing, so a caller may plan and report before any effect.
        """
        running = self._running(route)
        if running == JOB_UNKNOWN:
            return AdmissionDecision(
                WAIT,
                reason=(f"the job holding {self._route_label(route)} cannot be "
                        "observed, so a second holder is never started"),
                next_mover=self.next_mover)
        if running:
            return AdmissionDecision(
                QUEUE,
                reason=(f"a holder already runs {self._route_label(route)}; the "
                        "message is delivered to it, never to a second worker"),
                holder=running)
        return self._admit(operation,
                           reason=f"admitted one bounded on-demand worker for "
                                  f"{self._route_label(route)}")

    def takeover(self, route: Any, *, key: str, operation: SlotIdentity,
                 predecessor: SlotIdentity, health: Any, reason: str,
                 requested_by: str) -> AdmissionDecision:
        """Displace a live holder, fenced by RT-1 health and an RT-3 stop.

        The predecessor is stopped and read back (RT-3) *before* the coordination
        generation moves (CAS ``allow_takeover``); only a fenced successor is then
        admitted into the slot the stop confirmed free.  Anything short of a
        confirmed stop is a ``wait`` or a ``refusal``: the generation is never
        bumped on weaker evidence, so a stale holder can never write as its
        successor.
        """
        running = self._running(route)
        if running == JOB_UNKNOWN:
            return AdmissionDecision(
                WAIT,
                reason=(f"the job holding {self._route_label(route)} cannot be "
                        "observed, so it is never displaced"),
                next_mover=self.next_mover)
        if not running:
            # Nothing to displace: this is an ordinary admission.
            return self._admit(operation,
                               reason=f"{self._route_label(route)} is unheld; "
                                      "admitted a fresh worker")
        if health is None or not getattr(health, "may_terminate", False):
            detail = getattr(health, "reason", "") if health is not None else "no health verdict"
            return AdmissionDecision(
                REFUSED,
                reason=(f"the holder of {self._route_label(route)} is not provably "
                        f"terminable ({detail or 'no evidence'}), so it is never "
                        "displaced"),
                holder=running, next_mover=self.next_mover)
        receipt = self.stopper.stop(predecessor, reason=reason, requested_by=requested_by)
        outcome = stop_outcome(receipt)
        if outcome != STOPPED:
            return AdmissionDecision(
                WAIT,
                reason=(f"the drain of {predecessor.key} is "
                        f"{outcome or 'unresolved'}, not stopped; the generation is "
                        "never bumped before a confirmed stop"),
                holder=running, next_mover=self.next_mover)
        lease = self._claim(key, operation)
        if lease is None:
            return AdmissionDecision(
                REFUSED,
                reason=(f"the coordination fence for {key} refused the takeover; "
                        f"the holder {running} was stopped but not replaced"),
                holder=running, next_mover=self.next_mover)
        self._free(predecessor)
        return self._admit(operation, reason=f"took over {self._route_label(route)} "
                                             f"from {predecessor.key} at generation "
                                             f"{lease.generation}",
                           action=TAKEOVER, generation=lease.generation)

    # -- internals ---------------------------------------------------------
    def _now(self) -> float:
        return float(self.clock())

    def _running(self, route: Any) -> str | None:
        """The fleet's answer, normalised: a job id, ``None``, or ``JOB_UNKNOWN``."""
        try:
            running = self.observation.running_job(route)
        except Exception:
            # A watcher that cannot reach the fleet is ``unknown``, never idle.
            return JOB_UNKNOWN
        if running == JOB_UNKNOWN:
            return JOB_UNKNOWN
        if running is None or running == JOB_ABSENT:
            return None
        return running if isinstance(running, str) and running else JOB_UNKNOWN

    def _admit(self, operation: SlotIdentity, *, reason: str,
               action: str = LAUNCH, generation: int = 0) -> AdmissionDecision:
        """Take one bounded provider slot, or refuse with the pool's own reason."""
        request = self._limit_request(operation)
        try:
            admitted = self.limits.admit(request, now=self._now())
        except Exception as exc:  # capacity-full, access-expired, invalid-identity, ...
            return AdmissionDecision(
                REFUSED,
                reason=f"the provider pool refuses this worker: {exc}",
                next_mover=self.next_mover, identity=operation.key)
        return AdmissionDecision(
            action, reason=reason,
            generation=generation or operation.generation,
            occupancy=int(getattr(admitted, "occupancy", 0) or 0),
            identity=operation.key)

    def _claim(self, key: str, operation: SlotIdentity) -> Any:
        """Bump the coordination generation by compare-and-swap takeover, or ``None``."""
        try:
            generation = self.authority.generation(key)
            return self.authority.claim(
                key, self.holder_label or operation.operation_id,
                operation.operation_id, expected_generation=generation,
                allow_takeover=True, now=self._now())
        except Exception:
            return None

    def _free(self, predecessor: SlotIdentity) -> None:
        """Release the stopped predecessor's provider slot, if the pool knows it."""
        try:
            self.limits.confirm_stopped(self._limit_request(predecessor), now=self._now())
        except Exception:
            # The stop is already confirmed by the drain; a pool that never held
            # this identity has no slot to free, and that is not a failure.
            pass

    def _limit_request(self, operation: SlotIdentity) -> Any:
        """The ``LimitRequest`` for one identity, built from the pool's own module."""
        from ..hosts.worker_limits import LimitRequest

        return LimitRequest(operation_id=operation.operation_id,
                            attempt_id=operation.attempt_id,
                            generation=operation.generation)

    @staticmethod
    def _route_label(route: Any) -> str:
        """A short, stable label for a route's slot (never a machine identity)."""
        for name in ("identity", "binding_id"):
            value = getattr(route, name, None)
            if isinstance(value, str) and value:
                return value
        return "the route"
