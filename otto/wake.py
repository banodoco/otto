"""C6: the ephemeral root -- a cold-boot lease and a safe stop for one role.

``otto wake-role`` is the one command a role runs on a machine that has no
history of it: join a lease, read the exact comment that woke it, render the
turn-1 brief, and stop the host only once the work is durably safe. Nothing
here is new machinery. The module is the thin orchestration *seam* over four
primitives that already exist and stay the only implementations of their
contracts:

* GH-2 (``otto/shared_reads.py``) -- the one shared reader, whose signed
  invalidations carry the ``generation`` a wake acts at and whose
  ``verify_event`` enforces the trusted-sender rule on the envelope.
* RT-1 (``otto/hosts/worker_health.py``) -- health from independent,
  timestamped observations. A *live* incumbent is replaced only when RT-1's
  own verdict (``may_terminate``) authorises it; this seam re-derives nothing.
* SR-2 (``otto/hosts/worker_checkpoint.py``) -- the complete checkpoint a
  replacement reads for its brief and must be able to read back before any
  host is stopped.
* #502 (``deploy/aws/driver/ec2_task_driver.py``) -- the EC2 task driver whose
  ``stop`` is the fleet's retirement action for the host that owns one job.

Design rules, in order:

* **The lease is fenced by a generation and it expires by TTL.** The fence is
  a monotonic integer the store hands out; the expiry is a deadline on the
  clock. Neither is derived from the machine that holds it: the record carries
  no process identity and no filesystem identity (see :data:`LEASE_FIELDS`),
  so a recycled process number or a remounted disk can never be mistaken for
  the same holder. A record carrying such a field is refused, not read.
* **Fail-closed.** Every refusal raises :class:`WakeRefused` and nothing
  follows it. An unreadable comment, an untrusted sender, a stale generation,
  an expired lease, a live incumbent without RT-1 evidence, an unacknowledged
  checkpoint and a shared or reassigned host all stop the boot or the stop.
* **One bounded effect.** The only effect this module has is the single
  ``stop`` it issues through the injected driver, reachable only through
  :func:`stop_owned_instance`. It is never issued from a cleanup path, a
  ``finally`` block or an exception handler, so a failed boot cannot stop a
  host and no code path stops one "on the way out".
* **Hooks, not forks.** SR-3, SR-4 and RT-2 to RT-4 stay owned by
  ``fleet-operations``. This seam declares one named hook per contract in
  :data:`FLEET_HOOKS`, calls the implementation its owner supplies, and
  implements -- or imports -- none of them.

Inventory and the focused proof live in ``tests/test_wake.py``.
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import sys
import tempfile
import time
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Any, Mapping, Protocol, Sequence

from . import boards
from .hosts import worker_checkpoint, worker_health
from .shared_reads import EventRejected, verify_event
from .runtime.brief import LAYER_TITLES

#: The lease document's schema, refused when it is anything else.
SCHEMA = 1

#: How long a lease is good for when the workspace says nothing: long enough
#: for one cold boot to read its brief and start its turn, short enough that a
#: machine that died is replaced without an operator.
DEFAULT_TTL_SECONDS = 15 * 60.0
#: The fleet transport's own prompt ceiling, mirrored so a pointer prompt is
#: bounded here before it is ever handed to a launch (``otto/runtime/launch.py``
#: reads the transport's ``PROMPT_LIMIT_BYTES`` and falls back to this value).
PROMPT_LIMIT_BYTES = 3000

#: The complete field set of one lease record. A record carrying any other
#: field -- a process identity, a filesystem identity, a host name -- is
#: refused rather than read, so a "pet" host cannot be smuggled back in
#: through the store and a lease can never be bound to a machine.
LEASE_FIELDS = ("role", "session", "account", "generation", "wake_generation",
                "wake_id", "acquired_at", "ttl_seconds", "released_at",
                "predecessor")

#: The contracts this seam declares and does not implement. Each is owned by
#: ``fleet-operations``; the value names the module that owns it. Nothing in
#: this package implements or imports them.
FLEET_HOOKS = {
    "SR-3": "otto/hosts/worker_recovery.py",
    "SR-4": "otto/hosts/issue_handoff.py",
    "RT-2": "otto/hosts/worker_inventory.py",
    "RT-3": "otto/hosts/worker_drain.py",
    "RT-4": "otto/hosts/worker_retirement.py",
}

#: Exit statuses for ``otto wake-role``: landed, refused, unknown/blocked.
EXIT_OK = 0
EXIT_REFUSED = 1
EXIT_UNKNOWN = 3

#: The #502 refusal codes that leave a stop *unresolved* rather than refused:
#: the request may have reached the fleet and the readback never arrived. Every
#: other driver code is a definite refusal. The codes are #502's own vocabulary
#: (``deploy/aws/driver/errors.py``), read by name so this seam never imports
#: the deploy tree outside the one stop path.
UNRESOLVED_DRIVER_CODES = ("transport-error", "timeout-waiting", "outcome-unknown")

__all__ = [
    "DEFAULT_TTL_SECONDS",
    "EXIT_OK",
    "EXIT_REFUSED",
    "EXIT_UNKNOWN",
    "FLEET_HOOKS",
    "LEASE_FIELDS",
    "PROMPT_LIMIT_BYTES",
    "SCHEMA",
    "UNRESOLVED_DRIVER_CODES",
    "BoardTailEntry",
    "DeclaredHooks",
    "DurableAck",
    "ExclusiveOwnership",
    "HookContext",
    "InstanceStopper",
    "Lease",
    "LeaseStore",
    "TriggerComment",
    "TurnOneBrief",
    "Wake",
    "WakeRefused",
    "WakeRequest",
    "WakeSeam",
    "WakeUnresolved",
    "acknowledge_checkpoint",
    "add_arguments",
    "board_tail",
    "health_from_observations",
    "load_ec2_task_driver",
    "ownership_from_driver",
    "read_trigger_comment",
    "run_wake_command",
    "stop_owned_instance",
]


class WakeRefused(RuntimeError):
    """A boot or a stop the evidence does not authorise. Nothing follows it."""


class WakeUnresolved(RuntimeError):
    """The effect may or may not have happened; reconcile, never retry blind."""


def _text(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise WakeRefused(f"{name} must be nonempty text")
    return value.strip()


def _number(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise WakeRefused(f"{name} must be a number")
    number = float(value)
    if number != number or number in (float("inf"), float("-inf")):
        raise WakeRefused(f"{name} must be finite")
    return number


def _count(value: Any, name: str, *, minimum: int = 1) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise WakeRefused(f"{name} must be an integer >= {minimum}")
    return value


# --- the generation-fenced TTL lease (C6-1) -------------------------------


@dataclass(frozen=True)
class Lease:
    """One holder's claim on one role, fenced by generation and bounded by TTL.

    ``generation`` is the store's monotonic fence: a takeover is the previous
    generation plus one, so a superseded holder can always be told apart from
    its successor. ``wake_generation`` is the GH-2 generation the wake acted
    at, so a wake older than the lease is refused even if it arrives late.
    Neither is a machine identity: the record names a role, a session and an
    account, and nothing else about where the work runs.
    """

    role: str
    session: str
    account: str
    generation: int
    wake_generation: int
    wake_id: str
    acquired_at: float
    ttl_seconds: float = DEFAULT_TTL_SECONDS
    released_at: float | None = None
    predecessor: str = ""

    def __post_init__(self) -> None:
        _text(self.role, "role")
        _text(self.session, "session")
        _text(self.account, "account")
        _text(self.wake_id, "wake_id")
        _count(self.generation, "generation")
        _count(self.wake_generation, "wake_generation")
        _number(self.acquired_at, "acquired_at")
        if _number(self.ttl_seconds, "ttl_seconds") <= 0:
            raise WakeRefused("a lease needs a positive TTL")
        if self.released_at is not None:
            _number(self.released_at, "released_at")

    @property
    def expires_at(self) -> float:
        return self.acquired_at + self.ttl_seconds

    def live(self, now: float) -> bool:
        """True while this lease is unreleased and inside its TTL."""
        return self.released_at is None and now < self.expires_at

    def is_current(self, other: "Lease | None") -> bool:
        """True when ``other`` is the same holder at the same generation."""
        return (other is not None
                and other.generation == self.generation
                and other.session == self.session
                and other.role == self.role
                and other.account == self.account)

    def to_dict(self) -> dict[str, Any]:
        return {name: getattr(self, name) for name in LEASE_FIELDS}

    @classmethod
    def from_dict(cls, data: Any) -> "Lease":
        if not isinstance(data, Mapping):
            raise WakeRefused("a lease record must be a mapping")
        unknown = sorted(set(data) - set(LEASE_FIELDS))
        if unknown:
            raise WakeRefused("a lease record carries fields this seam does not fence: "
                              + ", ".join(unknown))
        missing = [name for name in LEASE_FIELDS
                   if name not in ("released_at", "predecessor", "ttl_seconds")
                   and name not in data]
        if missing:
            raise WakeRefused("a lease record is missing " + ", ".join(missing))
        return cls(**{name: data[name] for name in LEASE_FIELDS if name in data})


class LeaseStore:
    """The one durable record of who holds a role, and at which generation.

    The store is a single JSON document written atomically under an exclusive
    lock. Reads fail closed: a store that cannot be read or parsed refuses the
    boot rather than handing out a fresh generation over an unknown history.
    """

    def __init__(self, path: str | os.PathLike[str]) -> None:
        self.path = Path(path)

    # -- storage ----------------------------------------------------------
    def read(self) -> Lease | None:
        try:
            raw = self.path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return None
        except OSError as exc:
            raise WakeRefused(f"cannot read the lease store {self.path}: {exc}") from exc
        try:
            document = json.loads(raw)
        except ValueError as exc:
            raise WakeRefused(f"the lease store {self.path} is not readable JSON: {exc}") from exc
        if not isinstance(document, Mapping) or document.get("schema") != SCHEMA:
            raise WakeRefused(
                f"the lease store {self.path} is not a schema {SCHEMA} lease document")
        return Lease.from_dict(document.get("lease"))

    def _write(self, lease: Lease) -> Lease:
        document = {"schema": SCHEMA, "lease": lease.to_dict()}
        data = json.dumps(document, indent=2, sort_keys=True).encode("utf-8")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        handle, temporary = tempfile.mkstemp(dir=str(self.path.parent), prefix=".wake-lease-")
        try:
            with os.fdopen(handle, "wb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, self.path)
        except BaseException:
            try:
                os.unlink(temporary)
            except OSError:
                pass
            raise
        return lease

    @contextmanager
    def _locked(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        lock_path = self.path.with_name(self.path.name + ".lock")
        with open(lock_path, "a+", encoding="utf-8") as handle:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)

    # -- the fence --------------------------------------------------------
    def _current_or_refuse(self, lease: Lease) -> Lease:
        current = self.read()
        if not lease.is_current(current):
            held = ("nothing" if current is None
                    else f"generation {current.generation} held by {current.session!r}")
            raise WakeRefused(
                f"lease generation {lease.generation} for {lease.session!r} was superseded by "
                f"{held}; a superseded holder never acts")
        return current

    def authorise(self, lease: Lease, *, now: float) -> Lease:
        """Return the store's current lease, or refuse a stale or expired one."""
        now = _number(now, "now")
        current = self._current_or_refuse(lease)
        if not current.live(now):
            raise WakeRefused(
                f"lease generation {current.generation} ended at {current.expires_at:.0f} "
                f"(now {now:.0f}); an expired holder never acts")
        return current

    # -- joins ------------------------------------------------------------
    def acquire(self, *, role: str, session: str, account: str, wake_id: str, now: float,
                ttl_seconds: float = DEFAULT_TTL_SECONDS, wake_generation: int = 1,
                predecessor_health: Any = None, predecessor: str = "") -> Lease:
        """Join the role's lease, or refuse with the reason.

        The same session re-joining renews at its own generation. A different
        session takes over only when the incumbent's TTL has lapsed, or when
        RT-1's verdict authorises it; either way the new generation is the old
        one plus one, so the superseded holder is fenced out. A wake older
        than the lease is refused outright.
        """
        role = _text(role, "role")
        session = _text(session, "session")
        account = _text(account, "account")
        wake_id = _text(wake_id, "wake_id")
        now = _number(now, "now")
        ttl_seconds = _number(ttl_seconds, "ttl_seconds")
        if ttl_seconds <= 0:
            raise WakeRefused("a lease needs a positive TTL")
        wake_generation = _count(wake_generation, "wake_generation")
        with self._locked():
            current = self.read()
            if current is None:
                return self._write(Lease(
                    role=role, session=session, account=account, generation=1,
                    wake_generation=wake_generation, wake_id=wake_id,
                    acquired_at=now, ttl_seconds=ttl_seconds, predecessor=predecessor))
            if wake_generation < current.wake_generation:
                raise WakeRefused(
                    f"wake generation {wake_generation} is already superseded by "
                    f"{current.wake_generation} on role {current.role!r}")
            if current.session == session:
                if current.role != role or current.account != account:
                    raise WakeRefused(
                        f"session {session!r} holds role {current.role!r} on account "
                        f"{current.account!r}; it is not {role!r} on {account!r}")
                return self._write(replace(
                    current, wake_id=wake_id, wake_generation=wake_generation,
                    acquired_at=now, ttl_seconds=ttl_seconds, released_at=None))
            if not current.live(now):
                return self._write(self._takeover(
                    current, role, session, account, wake_id, wake_generation, now, ttl_seconds))
            verdict = _rt1_verdict(predecessor_health)
            if not verdict.may_terminate:
                raise WakeRefused(
                    f"role {current.role!r} is held by {current.session!r} until "
                    f"{current.expires_at:.0f}, and RT-1 reports {verdict.state.value!r} "
                    f"({verdict.reason}); its verdict does not authorise a takeover")
            return self._write(self._takeover(
                current, role, session, account, wake_id, wake_generation, now, ttl_seconds))

    def _takeover(self, current: Lease, role: str, session: str, account: str,
                  wake_id: str, wake_generation: int, now: float,
                  ttl_seconds: float) -> Lease:
        return Lease(role=role, session=session, account=account,
                     generation=current.generation + 1, wake_generation=wake_generation,
                     wake_id=wake_id, acquired_at=now, ttl_seconds=ttl_seconds,
                     predecessor=current.session)

    def renew(self, lease: Lease, *, now: float,
              ttl_seconds: float | None = None) -> Lease:
        """Extend one live lease, refusing a stale or expired holder."""
        now = _number(now, "now")
        with self._locked():
            current = self._current_or_refuse(lease)
            if not current.live(now):
                raise WakeRefused(
                    f"lease generation {current.generation} ended at {current.expires_at:.0f}; "
                    "re-join rather than renew")
            ttl = current.ttl_seconds if ttl_seconds is None else _number(ttl_seconds, "ttl_seconds")
            if ttl <= 0:
                raise WakeRefused("a lease needs a positive TTL")
            return self._write(replace(current, acquired_at=now, ttl_seconds=ttl))

    def release(self, lease: Lease, *, now: float) -> Lease:
        """Give up one held lease, refusing a superseded holder."""
        now = _number(now, "now")
        with self._locked():
            current = self._current_or_refuse(lease)
            return self._write(replace(current, released_at=now))


def _rt1_verdict(health: Any) -> worker_health.WorkerHealth:
    """Return RT-1's verdict for a takeover, or refuse for want of one."""
    if not isinstance(health, worker_health.WorkerHealth):
        raise WakeRefused(
            "a live incumbent can only be replaced on RT-1's verdict "
            "(otto/hosts/worker_health.py); none was supplied")
    return health


def health_from_observations(observations: Sequence[Mapping[str, Any]], *,
                             now: float) -> worker_health.WorkerHealth:
    """Assess one worker from raw RT-1 observations, for a caller that has them.

    The seam never invents observations; this is the one place a workspace
    turns its own timestamped readings into the verdict
    :meth:`LeaseStore.acquire` gates a takeover on.
    """
    now = _number(now, "now")
    readings = []
    for index, item in enumerate(observations):
        if not isinstance(item, Mapping):
            raise WakeRefused(f"observation {index} must be a mapping")
        source = _text(item.get("source"), f"observation {index} source")
        state = _text(item.get("state"), f"observation {index} state")
        at = _number(item.get("at"), f"observation {index} at")
        event_at = item.get("event_at")
        readings.append(worker_health.Observation(
            source=source, at=at, state=state,
            event_at=None if event_at is None else _number(event_at, "event_at"),
            detail=str(item.get("detail") or "")))
    return worker_health.assess(readings, now=now)


# --- the exact triggering comment and its sender (C6-2) -------------------


@dataclass(frozen=True)
class TriggerComment:
    """Exactly the one comment the wake names, read by its ID."""

    comment_id: int
    repository: str
    author: str
    body: str
    url: str = ""
    updated_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def read_trigger_comment(reader: Any, *, repository: str, comment_id: int) -> TriggerComment:
    """Read the exact triggering comment; never a tail-of-page window.

    The read is one endpoint keyed by the comment ID, so a busy board, a
    deleted neighbour or a re-paged listing cannot substitute another message
    for the one that woke this role. Any transport failure is a refusal, never
    an empty read.
    """
    repository = _text(repository, "repository")
    comment_id = _count(comment_id, "comment_id")
    if not hasattr(reader, "get_json"):
        raise WakeRefused("a wake needs the shared reader (otto/shared_reads.py)")
    endpoint = f"/repos/{repository}/issues/comments/{comment_id}"
    try:
        payload = reader.get_json(endpoint)
    except Exception as exc:  # a failed read is a refusal, never an empty board
        raise WakeRefused(
            f"cannot read comment {comment_id} on {repository}: "
            f"{type(exc).__name__}: {exc}") from exc
    if not isinstance(payload, Mapping):
        raise WakeRefused(f"comment {comment_id} on {repository} is not a comment object")
    if type(payload.get("id")) is not int or payload["id"] != comment_id:
        raise WakeRefused(
            f"the read returned comment {payload.get('id')!r}, not the exact triggering "
            f"comment {comment_id}")
    user = payload.get("user")
    author = user.get("login") if isinstance(user, Mapping) else None
    author = _text(author, "comment author")
    body = payload.get("body")
    return TriggerComment(
        comment_id=comment_id, repository=repository, author=author,
        body=body if isinstance(body, str) else "",
        url=str(payload.get("html_url") or ""),
        updated_at=str(payload.get("updated_at") or ""))


def check_trusted_sender(comment: TriggerComment, *, trusted_senders: Any) -> str:
    """Enforce the strict trusted-sender rule; refuse everything else.

    An empty allowlist is not a permit: a wake with no trusted sender is
    refused. The comparison is the whole login, case-insensitive, and never a
    prefix, a substring or an organisation membership.
    """
    allowed = {str(login).strip().casefold()
               for login in (trusted_senders or ()) if str(login).strip()}
    if not allowed:
        raise WakeRefused("no trusted sender is declared; a wake with no allowlist is refused")
    sender = comment.author.strip().casefold()
    if sender not in allowed:
        raise WakeRefused(
            f"sender {comment.author!r} is not a trusted sender for comment "
            f"{comment.comment_id}")
    return comment.author


@dataclass(frozen=True)
class BoardTailEntry:
    """One already-classified comment in the board tail of a brief."""

    comment_id: int
    author: str
    classification: str
    logical_id: str | None = None
    digest: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def board_tail(reader: Any, *, repository: str, root_issue: int, run: str, role: str,
               session: str = "", limit: int = 10) -> tuple[BoardTailEntry, ...]:
    """The tail of the board this recipient already sees, read-only (GH-2)."""
    limit = _count(limit, "limit", minimum=0)
    repository = _text(repository, "repository")
    root_issue = _count(root_issue, "root_issue")
    run = _text(run, "run")
    if limit == 0:
        return ()
    try:
        result = boards.read_board(
            reader, repository=repository, root_issue=root_issue, run=run,
            recipient_role=_text(role, "role"),
            recipient_session=session or None)
    except Exception as exc:  # a failed read is a refusal, never a silent empty tail
        raise WakeRefused(
            f"cannot read the board tail on {repository}#{root_issue}: "
            f"{type(exc).__name__}: {exc}") from exc
    entries = tuple(BoardTailEntry(
        comment_id=message.comment_id, author=message.author or "",
        classification=message.classification, logical_id=message.logical_id,
        digest=message.digest) for message in result.messages)
    return entries[-limit:]


# --- the durable acknowledgement and the exclusive ownership -------------


@dataclass(frozen=True)
class DurableAck:
    """Proof that the work is safe on disk before any host is stopped."""

    checkpoint_ref: str
    sequence: int
    patch_sha256: str
    next_step: str
    read_at: float

    def __post_init__(self) -> None:
        _text(self.checkpoint_ref, "checkpoint_ref")
        _count(self.sequence, "sequence")
        _text(self.patch_sha256, "patch_sha256")
        _number(self.read_at, "read_at")

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def acknowledge_checkpoint(store: Any, *, attempt_id: str, read_at: float) -> DurableAck:
    """Read back the committed SR-2 checkpoint that must exist before a stop.

    A checkpoint that is absent, incomplete or unreadable is a refusal: the
    stop is withheld rather than risked on work that may not be restorable.
    """
    if store is None:
        raise WakeRefused("a stop needs the SR-2 checkpoint store "
                          "(otto/hosts/worker_checkpoint.py)")
    attempt_id = _text(attempt_id, "attempt_id")
    read_at = _number(read_at, "read_at")
    try:
        result = store.restore(attempt_id)
    except Exception as exc:
        raise WakeRefused(
            f"the checkpoint store refused {attempt_id!r}: "
            f"{type(exc).__name__}: {exc}") from exc
    if not (getattr(result, "found", False) and getattr(result, "complete", False)):
        reason = getattr(result, "reason", "") or "not found"
        raise WakeRefused(f"no durable checkpoint for {attempt_id!r}: {reason}")
    return DurableAck(
        checkpoint_ref=f"manifests/{attempt_id}/{int(result.sequence)}.json",
        sequence=int(result.sequence),
        patch_sha256=hashlib.sha256(result.unpushed_patch).hexdigest(),
        next_step=result.next_step or "",
        read_at=read_at)


@dataclass(frozen=True)
class ExclusiveOwnership:
    """The one instance this wake owns, as #502's own record reports it.

    ``exclusive`` is what a caller asserts about the operation; ``shared`` and
    ``reassigned`` are the two ways a host can be someone else's. All three are
    gate inputs, so a shared or reassigned host refuses the stop even when the
    caller believes it holds the operation.
    """

    operation_id: str
    resource_id: str
    instance_id: str
    generation: int = 1
    exclusive: bool = True
    shared: bool = False
    reassigned: bool = False

    def verify(self) -> None:
        if not self.exclusive:
            raise WakeRefused(f"operation {self.operation_id!r} is not exclusively owned")
        if self.shared:
            raise WakeRefused(f"operation {self.operation_id!r} runs on a shared host")
        if self.reassigned:
            raise WakeRefused(f"operation {self.operation_id!r} was reassigned to another holder")
        _text(self.operation_id, "operation_id")
        _text(self.resource_id, "resource_id")
        _text(self.instance_id, "instance_id")

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class InstanceStopper(Protocol):
    """The only surface this seam uses on #502's driver."""

    def inspect(self, operation_id: str) -> Mapping[str, Any]: ...

    def stop(self, operation_id: str, *, reason: str,
             expected_resource_id: str = "") -> Mapping[str, Any]: ...


def ownership_from_driver(driver: Any, *, operation_id: str,
                          expected_instance: str = "") -> ExclusiveOwnership:
    """Read the ownership #502 already retains, rather than trusting a claim.

    The resource is taken from the driver's own durable operation record, and a
    record that names a different host than this wake claims is reported as
    reassigned, which the stop gate refuses.
    """
    operation_id = _text(operation_id, "operation_id")
    for method in ("inspect", "stop"):
        if not hasattr(driver, method):
            raise WakeRefused(f"a wake needs the #502 task driver (no {method} on {driver!r})")
    try:
        receipt = driver.inspect(operation_id)
    except Exception as exc:
        raise WakeRefused(
            f"no retained operation record for {operation_id!r}: "
            f"{type(exc).__name__}: {exc}") from exc
    if not isinstance(receipt, Mapping):
        raise WakeRefused(f"operation {operation_id!r} has no readable retained record")
    resource_id = str(receipt.get("resource_id") or "")
    instance_id = str(receipt.get("cluster") or "")
    if not resource_id:
        raise WakeRefused(f"operation {operation_id!r} owns no provider resource")
    reassigned = bool(expected_instance) and instance_id != str(expected_instance)
    return ExclusiveOwnership(
        operation_id=operation_id, resource_id=resource_id, instance_id=instance_id,
        generation=int(receipt.get("generation") or 1), exclusive=True, shared=False,
        reassigned=reassigned)


def stop_owned_instance(*, driver: Any, lease_store: LeaseStore, lease: Lease, ack: Any,
                        ownership: ExclusiveOwnership, reason: str,
                        now: float) -> dict[str, Any]:
    """Stop the one host this wake owns. The seam's only effect.

    Ordered gates, all of which must pass: the lease is still current and live
    (a superseded or expired generation never acts), the acknowledgement is a
    durable SR-2 checkpoint, and the ownership is exclusive and not shared or
    reassigned. The driver is then asked to stop exactly the resource its own
    record names, so an identity the caller got wrong refuses there too. A
    caller that never reaches this function never stops a host.

    A definite refusal raises :class:`WakeRefused`; a stop that was *asked for*
    but never read back raises :class:`WakeUnresolved`, so a lost reply is
    reconciled rather than re-sent or reported as a clean stop.
    """
    if not isinstance(ack, DurableAck):
        raise WakeRefused("a stop requires a durable checkpoint acknowledgement")
    reason = _text(reason, "reason")
    now = _number(now, "now")
    lease_store.authorise(lease, now=now)
    ownership.verify()
    try:
        receipt = driver.stop(ownership.operation_id, reason=reason,
                              expected_resource_id=ownership.resource_id)
    except Exception as exc:
        detail = f"{type(exc).__name__}: {exc}"
        if getattr(exc, "code", "") in UNRESOLVED_DRIVER_CODES:
            raise WakeUnresolved(
                f"the stop for {ownership.operation_id!r} was requested but not read back "
                f"({detail}); reconcile the operation, never re-send it blind") from exc
        raise WakeRefused(
            f"the EC2 task driver refused the stop for {ownership.operation_id!r}: "
            f"{detail}") from exc
    if not isinstance(receipt, Mapping):
        raise WakeRefused(
            f"the EC2 task driver returned no record for {ownership.operation_id!r}")
    if receipt.get("unresolved"):
        raise WakeUnresolved(
            f"operation {ownership.operation_id!r} is recorded "
            f"{receipt.get('state')!r}: the stop was requested, but the provider has not "
            "read back stopped")
    return dict(receipt)


# --- hooks declared for fleet-operations, never forked --------------------


@dataclass(frozen=True)
class HookContext:
    """What a declared hook is handed: this wake's identity, and nothing else."""

    role: str
    session: str
    account: str
    generation: int
    wake_id: str
    comment_id: int
    attempt_id: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class Hook(Protocol):
    """One ``fleet-operations`` contract, called with a :class:`HookContext`."""

    def __call__(self, context: HookContext) -> Mapping[str, Any]: ...


@dataclass(frozen=True)
class DeclaredHooks:
    """The five hooks ``fleet-operations`` owns: declared here, implemented there.

    A hook that has no implementation is simply not called, and asking for it
    refuses rather than silently succeeding, so a missing contract is visible
    and can never be mistaken for a satisfied one.
    """

    sr3: Hook | None = None
    sr4: Hook | None = None
    rt2: Hook | None = None
    rt3: Hook | None = None
    rt4: Hook | None = None

    def names(self) -> tuple[str, ...]:
        return tuple(FLEET_HOOKS)

    def owner(self, name: str) -> str:
        try:
            return FLEET_HOOKS[name]
        except KeyError as exc:
            raise WakeRefused(f"{name!r} is not a declared fleet-operations hook") from exc

    def declared(self) -> tuple[str, ...]:
        return tuple(name for name in self.names() if self._hook(name) is not None)

    def _hook(self, name: str) -> Hook | None:
        return getattr(self, name.lower().replace("-", ""), None)

    def call(self, name: str, context: HookContext) -> Mapping[str, Any]:
        owner = self.owner(name)
        hook = self._hook(name)
        if hook is None:
            raise WakeRefused(
                f"{name} is declared for {owner} and has no implementation here; "
                "the seam calls its owner's hook, it never implements it")
        result = hook(context)
        if not isinstance(result, Mapping):
            raise WakeRefused(
                f"the {name} hook returned {type(result).__name__}, not a mapping")
        return dict(result)

    def call_declared(self, context: HookContext) -> dict[str, dict[str, Any]]:
        return {name: dict(self.call(name, context)) for name in self.declared()}


# --- the seam ------------------------------------------------------------


@dataclass(frozen=True)
class WakeRequest:
    """One cold boot's identity: who is waking, from which exact comment."""

    role: str
    session: str
    account: str
    repository: str
    comment_id: int
    wake_id: str = ""
    attempt_id: str = ""
    root_issue: int = 0
    run: str = ""
    tail_limit: int = 10
    ttl_seconds: float = DEFAULT_TTL_SECONDS

    @property
    def identity(self) -> str:
        return self.wake_id or f"{self.repository}#{self.comment_id}"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class TurnOneBrief:
    """Everything a role needs to start, composed from the four primitives."""

    role: str
    session: str
    account: str
    generation: int
    wake_id: str
    trigger: TriggerComment
    board_tail: tuple[BoardTailEntry, ...] = ()
    checkpoint: Mapping[str, Any] = field(default_factory=dict)
    hooks: tuple[str, ...] = ()
    #: The four ``render_brief`` layers (role, scope, envelope, contract) the
    #: workspace rendered for this role, so a session with no native history
    #: reads its scope paths and grant from the brief itself.
    layers: Mapping[str, str] = field(default_factory=dict)
    #: Delivery-journal entries the board read could not resolve (``state`` in
    #: ready/pending/unknown/conflict/unsupported/refused): the prior attempt
    #: that was never acknowledged, read back from canonical state.
    journal: tuple[Mapping[str, Any], ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "role": self.role, "session": self.session, "account": self.account,
            "generation": self.generation, "wake_id": self.wake_id,
            "trigger": self.trigger.to_dict(),
            "board_tail": [entry.to_dict() for entry in self.board_tail],
            "checkpoint": dict(self.checkpoint),
            "hooks": list(self.hooks),
            "layers": dict(self.layers),
            "journal": [dict(entry) for entry in self.journal],
        }

    def render(self) -> str:
        lines = [
            f"role {self.role}  session {self.session}  account {self.account}",
            f"lease generation {self.generation}  wake {self.wake_id}",
            f"trigger: comment {self.trigger.comment_id} by {self.trigger.author}"
            + (f"  {self.trigger.url}" if self.trigger.url else ""),
            "--- triggering comment ---",
            self.trigger.body.rstrip("\n"),
            "--- board tail ---",
        ]
        if self.board_tail:
            lines.extend(
                f"#{entry.comment_id} {entry.author or 'unknown'} "
                f"{entry.classification} {entry.logical_id or '-'}"
                for entry in self.board_tail)
        else:
            lines.append("(no board tail observed)")
        lines.append("--- unacknowledged journal ---")
        if self.journal:
            lines.extend(
                f"{entry.get('key', '-')} {entry.get('state', 'unknown')} "
                f"{entry.get('message_type') or entry.get('classification') or '-'} "
                f"#{entry.get('comment_id', '-')}"
                for entry in self.journal)
        else:
            lines.append("(no unacknowledged journal entries)")
        lines.append("--- checkpoint ---")
        checkpoint = self.checkpoint
        if checkpoint.get("found"):
            lines.append(f"attempt {checkpoint.get('attempt_id')} "
                         f"sequence {checkpoint.get('sequence')} "
                         f"base_revision {checkpoint.get('base_revision')}")
            lines.append(f"next step: {checkpoint.get('next_step') or '(none recorded)'}")
            lines.append(f"unpushed patch sha256: {checkpoint.get('unpushed_patch_sha256')}")
        else:
            lines.append(f"(no complete checkpoint: {checkpoint.get('reason') or 'none'})")
        lines.append("--- brief layers ---")
        if self.layers:
            for name, text in self.layers.items():
                lines.append(f"# {LAYER_TITLES.get(name, name)}")
                lines.append(text.rstrip("\n"))
        else:
            lines.append("(no rendered brief layers)")
        lines.append("--- hooks ---")
        lines.append("fleet-operations hooks declared: "
                     + (", ".join(self.hooks) if self.hooks else "(none)"))
        return "\n".join(lines) + "\n"

    def pointer_prompt(self, limit_bytes: int = PROMPT_LIMIT_BYTES) -> str:
        """The bounded prompt a fresh session is launched with.

        It is the rendered turn-1 brief -- role, the prior exchange, the
        unacknowledged journal, the checkpoint and the rendered layers -- capped
        at ``limit_bytes`` so it never exceeds the fleet transport's own ceiling
        (:data:`PROMPT_LIMIT_BYTES`). A prompt that would exceed the cap is
        truncated on a UTF-8 boundary rather than refused: the canonical sources
        it names stay readable from the workspace.
        """
        text = self.render()
        encoded = text.encode("utf-8")
        if len(encoded) <= limit_bytes:
            return text
        return encoded[:limit_bytes].decode("utf-8", "ignore")


@dataclass(frozen=True)
class Wake:
    """One cold boot's result: its lease, its brief and what the hooks said."""

    lease: Lease
    trigger: TriggerComment
    brief: TurnOneBrief
    event: Mapping[str, Any] | None = None
    hooks: tuple[str, ...] = ()
    hook_results: Mapping[str, Mapping[str, Any]] = field(default_factory=dict)

    @property
    def generation(self) -> int:
        return self.lease.generation

    def render(self) -> str:
        return self.brief.render()

    def to_dict(self) -> dict[str, Any]:
        return {
            "lease": self.lease.to_dict(),
            "trigger": self.trigger.to_dict(),
            "brief": self.brief.to_dict(),
            "event": dict(self.event) if self.event else None,
            "hooks": list(self.hooks),
            "hook_results": {name: dict(value) for name, value in self.hook_results.items()},
            "brief_text": self.render(),
        }


class WakeSeam:
    """Cold-boot one role over the four primitives, and stop it safely.

    The seam holds only injected collaborators: the shared reader (GH-2), the
    lease store, the checkpoint store (SR-2), the trusted senders, the declared
    hooks, and -- when the workspace supplies them -- the brief renderer that
    produces the ``render_brief`` layers and the reader of the board's
    unresolved delivery-journal entries. It opens no network of its own and
    names no repository, workspace or operator path.
    """

    def __init__(self, *, reader: Any, lease_store: LeaseStore, checkpoint_store: Any = None,
                 trusted_senders: Sequence[str] = (), secret: str | bytes | None = None,
                 ttl_seconds: float = DEFAULT_TTL_SECONDS,
                 hooks: DeclaredHooks | None = None, renderer: Any = None,
                 journal_reader: Any = None, clock=time.time) -> None:
        trusted = tuple(str(sender).strip() for sender in (trusted_senders or ())
                        if str(sender).strip())
        if not trusted:
            raise WakeRefused("a wake seam needs at least one trusted sender; "
                              "an empty allowlist is not a permit")
        self.reader = reader
        self.leases = lease_store
        self.checkpoints = checkpoint_store
        self.trusted_senders = trusted
        self.secret = secret
        self.ttl_seconds = _number(ttl_seconds, "ttl_seconds")
        if self.ttl_seconds <= 0:
            raise WakeRefused("a lease needs a positive TTL")
        self.hooks = hooks or DeclaredHooks()
        self.clock = clock
        #: Optional read-only collaborators. ``renderer(request)`` returns a
        #: ``render_brief`` result for this role, so the brief carries the
        #: workspace's own layers; ``journal_reader(request)`` returns the
        #: board's unresolved delivery-journal entries. Both are injected, so
        #: this seam still names no workspace, repository or operator path.
        self.renderer = renderer
        self.journal_reader = journal_reader

    # -- boot -------------------------------------------------------------
    def boot(self, request: WakeRequest, *, envelope: Any = None,
             predecessor_health: Any = None, now: float | None = None) -> Wake:
        """Read everything, then join the lease, then render the brief.

        The order is the invariant: verify the wake envelope, read the exact
        triggering comment, check its sender, read the SR-2 checkpoint and the
        board tail, and only then join the lease. Every step before the join
        is read-only, so a boot that refuses anywhere leaves the role
        unclaimed and the store unwritten.
        """
        now = self._now(now)
        event = self._verify_envelope(envelope)
        trigger = read_trigger_comment(self.reader, repository=request.repository,
                                       comment_id=request.comment_id)
        check_trusted_sender(trigger, trusted_senders=self.trusted_senders)
        checkpoint = self._checkpoint_state(request.attempt_id)
        tail = self._tail(request)
        layers = self._brief_layers(request)
        journal = self._journal(request)
        lease = self.leases.acquire(
            role=request.role, session=request.session, account=request.account,
            wake_id=request.identity,
            wake_generation=int(event["generation"]) if event else 1,
            ttl_seconds=request.ttl_seconds, now=now,
            predecessor_health=predecessor_health)
        context = HookContext(
            role=lease.role, session=lease.session, account=lease.account,
            generation=lease.generation, wake_id=lease.wake_id,
            comment_id=request.comment_id, attempt_id=request.attempt_id)
        hook_results = self.hooks.call_declared(context)
        brief = TurnOneBrief(
            role=lease.role, session=lease.session, account=lease.account,
            generation=lease.generation, wake_id=lease.wake_id, trigger=trigger,
            board_tail=tail, checkpoint=checkpoint, hooks=self.hooks.names(),
            layers=layers, journal=journal)
        return Wake(lease=lease, trigger=trigger, brief=brief, event=event,
                    hooks=self.hooks.declared(), hook_results=hook_results)

    def renew(self, wake: Wake, *, now: float | None = None) -> Wake:
        return replace(wake, lease=self.leases.renew(wake.lease, now=self._now(now)))

    def release(self, wake: Wake, *, now: float | None = None) -> Lease:
        return self.leases.release(wake.lease, now=self._now(now))

    def exit(self, wake: Wake, *, ack: Any, ownership: ExclusiveOwnership, driver: Any,
             reason: str = "wake-role terminal exit", now: float | None = None) -> dict[str, Any]:
        """Stop the one owned instance through #502's driver, or refuse."""
        return stop_owned_instance(driver=driver, lease_store=self.leases, lease=wake.lease,
                                   ack=ack, ownership=ownership, reason=reason,
                                   now=self._now(now))

    # -- internals --------------------------------------------------------
    def _now(self, now: float | None) -> float:
        return _number(self.clock() if now is None else now, "now")

    def _verify_envelope(self, envelope: Any) -> dict[str, Any] | None:
        if envelope is None:
            return None
        if self.secret is None:
            raise WakeRefused("a wake envelope needs the shared secret to verify it")
        try:
            event = verify_event(envelope, secret=self.secret,
                                 trusted_senders=frozenset(self.trusted_senders))
        except EventRejected as exc:
            raise WakeRefused(f"the wake envelope was refused: {exc}") from exc
        return {
            "account": event.account, "endpoint": event.endpoint, "sender": event.sender,
            "delivery_id": event.delivery_id, "generation": event.generation,
            "representation": event.representation,
        }

    def _checkpoint_state(self, attempt_id: str) -> dict[str, Any]:
        if not attempt_id:
            return {"found": False, "reason": "no attempt named"}
        if self.checkpoints is None:
            return {"found": False, "reason": "no checkpoint store configured"}
        try:
            return dict(self.checkpoints.restore(attempt_id).to_dict())
        except Exception as exc:
            raise WakeRefused(
                f"cannot read the checkpoint for {attempt_id!r}: "
                f"{type(exc).__name__}: {exc}") from exc

    def _tail(self, request: WakeRequest) -> tuple[BoardTailEntry, ...]:
        if not request.root_issue:
            return ()
        return board_tail(self.reader, repository=request.repository,
                          root_issue=request.root_issue, run=request.run,
                          role=request.role, session=request.session,
                          limit=request.tail_limit)

    def _brief_layers(self, request: WakeRequest) -> dict[str, str]:
        """The workspace's ``render_brief`` layers for this role, or ``{}``.

        The renderer is a whole replacement for the workspace's declaration:
        it is handed the request and returns a ``render_brief`` result. A
        renderer that refuses (``ok`` false) stops the boot rather than handing
        a fresh session a brief with no scope -- the seam's fail-closed rule.
        """
        if self.renderer is None:
            return {}
        rendered = self.renderer(request)
        if not isinstance(rendered, Mapping):
            raise WakeRefused("the brief renderer returned no render_brief result")
        if not rendered.get("ok"):
            reasons = ", ".join(str(reason) for reason in rendered.get("reasons") or ())
            raise WakeRefused(f"the brief renderer refused: {reasons or 'no reason given'}")
        layers = rendered.get("layers")
        return dict(layers) if isinstance(layers, Mapping) else {}

    def _journal(self, request: WakeRequest) -> tuple[dict[str, Any], ...]:
        """The board's unresolved delivery-journal entries, as plain dicts.

        A reader is optional; when one is supplied its entries are normalised
        (a :class:`~otto.boards.JournalEntry` or a mapping) so the brief is
        JSON-serialisable and carries no live object.
        """
        if self.journal_reader is None:
            return ()
        entries = []
        for entry in self.journal_reader(request) or ():
            if isinstance(entry, Mapping):
                entries.append(dict(entry))
                continue
            to_dict = getattr(entry, "to_dict", None)
            entries.append(dict(to_dict()) if callable(to_dict) else {"key": str(entry)})
        return tuple(entries)


# --- the #502 driver, loaded from the operator's checkout ----------------


def load_ec2_task_driver(*, deploy_root: str | os.PathLike[str], ledger: str | os.PathLike[str],
                         cluster: str, env: Mapping[str, str] | None = None) -> Any:
    """Build #502's ``TaskDriver`` over the EC2 fleet transport.

    The deploy tree is data, not an importable package: it is read from the
    operator's checkout by path, exactly as its own launcher and its tests do.
    Every endpoint value (function, region, profile, bearer file) comes from
    the environment, so no account, ARN or credential is ever written here.
    """
    root = Path(deploy_root)
    aws_root = root / "aws" if (root / "aws" / "driver").is_dir() else root
    if not (aws_root / "driver").is_dir():
        raise WakeRefused(f"no #502 task driver under {root}; pass --deploy-root")
    cluster = _text(cluster, "cluster")
    added = str(aws_root) not in sys.path
    if added:
        sys.path.insert(0, str(aws_root))
    try:
        from driver import (Ec2FleetConfig, Ec2FleetTransport, Ec2TaskDriverTransport,
                            OperationLedger, TaskDriver)
    except Exception as exc:
        raise WakeRefused(f"cannot load the #502 task driver: {type(exc).__name__}: {exc}") from exc
    finally:
        if added:
            sys.path.remove(str(aws_root))
    config = Ec2FleetConfig.from_env(env)
    transport = Ec2TaskDriverTransport(Ec2FleetTransport(config))
    return TaskDriver(transport, OperationLedger(ledger), cluster=cluster)


# --- the command surface -------------------------------------------------


def add_arguments(commands) -> None:
    """Register ``otto wake-role``: one cold boot, and one safe stop."""
    wake = commands.add_parser(
        "wake-role",
        help="cold-boot one role on a host with no history of it (C6)",
        description=("Join a generation-fenced TTL lease, render the turn-1 brief from the "
                     "exact triggering comment, and -- on exit -- stop the one owned EC2 "
                     "instance through the AW-3 driver, only after a durable SR-2 "
                     "acknowledgement. A stale generation, an untrusted sender, an "
                     "unacknowledged checkpoint or a shared/reassigned host refuses."),
        epilog=("Exit status: 0 accepted, 1 refused (nothing was done), 3 unknown. Nothing "
                "here is ever run from a cleanup path: only --exit stops a host, and the "
                "SR-3/SR-4 and RT-2..RT-4 hooks stay owned by fleet-operations."))
    wake.add_argument("--role", required=True, help="role this host is waking as")
    wake.add_argument("--session", required=True, help="the exact session taking the lease")
    wake.add_argument("--account", required=True, help="credential scope of the shared read")
    wake.add_argument("--repo", required=True, help="owner/name of the board repository")
    wake.add_argument("--comment-id", type=int, required=True,
                      help="the exact triggering comment; never a tail window")
    wake.add_argument("--lease-store", type=Path, required=True,
                      help="durable lease document; one writer per role")
    wake.add_argument("--ttl-seconds", type=float, default=DEFAULT_TTL_SECONDS,
                      help=f"lease TTL in seconds (default {DEFAULT_TTL_SECONDS:g})")
    wake.add_argument("--trusted-sender", action="append", default=[], metavar="LOGIN",
                      help="GitHub login allowed to wake this role; repeat for each")
    wake.add_argument("--cache-dir", type=Path, help="conditional-request cache directory")
    wake.add_argument("--board-issue", type=int, default=0,
                      help="root board issue for the brief's tail (0 omits it)")
    wake.add_argument("--run", default="", help="run identity the board tail is read at")
    wake.add_argument("--tail-limit", type=int, default=10, help="board tail length (default 10)")
    wake.add_argument("--manifests", type=Path,
                      help="SR-2 checkpoint store root, for the brief and for --exit")
    wake.add_argument("--attempt-id", default="", help="attempt whose checkpoint is restored")
    wake.add_argument("--envelope", type=Path,
                      help="GH-2 signed invalidation that woke this boot (JSON)")
    wake.add_argument("--event-secret-file", type=Path,
                      help="file holding the GH-2 event secret; never passed in argv")
    wake.add_argument("--health-observations", type=Path,
                      help="RT-1 observations (JSON array) that gate a takeover of a live holder")
    wake.add_argument("--at", help="evaluate the lease and health at this epoch second")
    wake.add_argument("--state-dir", type=Path,
                      help="durable directory for the boot record (--exit reads it back)")
    wake.add_argument("--exit", action="store_true",
                      help="terminal exit: stop the one owned instance after a durable ack")
    wake.add_argument("--operation-id", help="--exit: the #502 operation this wake owns")
    wake.add_argument("--instance-id", help="--exit: the one EC2 instance this wake owns")
    wake.add_argument("--ledger", type=Path, help="--exit: #502 durable operation ledger")
    wake.add_argument("--deploy-root", type=Path,
                      help="--exit: checkout holding deploy/aws/driver (default: this package's)")
    wake.add_argument("--reason", default="wake-role terminal exit",
                      help="--exit: the stop reason recorded on the operation")
    wake.add_argument("--json", action="store_true", help="print the record as JSON")


def _now_from_args(args) -> float:
    if args.at in (None, ""):
        return time.time()
    if isinstance(args.at, str):
        text = args.at.strip()
        try:
            return float(text)
        except ValueError as exc:
            raise WakeRefused(f"--at must be an epoch second, not {text!r}") from exc
    return _number(args.at, "--at")


def _read_json(path: Path, *, what: str) -> Any:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except OSError as exc:
        raise WakeRefused(f"cannot read the {what} at {path}: {exc}") from exc
    except ValueError as exc:
        raise WakeRefused(f"the {what} at {path} is not readable JSON: {exc}") from exc


def _write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(dir=str(path.parent), prefix=".wake-record-")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            json.dump(payload, stream, indent=2, sort_keys=True)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    except BaseException:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


def _event_secret(args) -> str | bytes | None:
    if args.event_secret_file is None:
        return None
    try:
        secret = Path(args.event_secret_file).read_text(encoding="utf-8").strip()
    except OSError as exc:
        raise WakeRefused(f"cannot read the event secret: {exc}") from exc
    return secret or None


def _build_seam(args) -> WakeSeam:
    from .shared_reads import SharedReadCoordinator, shared_board_reader

    reader = shared_board_reader(SharedReadCoordinator(), cache_dir=args.cache_dir,
                                 scope=args.account)
    store = worker_checkpoint.CheckpointStore(args.manifests) if args.manifests else None
    return WakeSeam(reader=reader, lease_store=LeaseStore(args.lease_store),
                    checkpoint_store=store, trusted_senders=args.trusted_sender,
                    secret=_event_secret(args), ttl_seconds=args.ttl_seconds)


def _boot(args) -> int:
    now = _now_from_args(args)
    request = WakeRequest(
        role=args.role, session=args.session, account=args.account, repository=args.repo,
        comment_id=args.comment_id, attempt_id=args.attempt_id, root_issue=args.board_issue,
        run=args.run, tail_limit=args.tail_limit, ttl_seconds=args.ttl_seconds)
    envelope = _read_json(args.envelope, what="wake envelope") if args.envelope else None
    health = None
    if args.health_observations is not None:
        health = health_from_observations(
            _read_json(args.health_observations, what="RT-1 observations"), now=now)
    wake = _build_seam(args).boot(request, envelope=envelope,
                                  predecessor_health=health, now=now)
    if args.state_dir is not None:
        _write_json(Path(args.state_dir) / "boot.json",
                    {"schema": SCHEMA, "request": request.to_dict(), "wake": wake.to_dict()})
    if args.json:
        print(json.dumps(wake.to_dict(), indent=2, sort_keys=True))
    else:
        print(wake.render(), end="")
    return EXIT_OK


def _exit(args) -> int:
    if args.state_dir is None:
        raise WakeRefused("--exit needs --state-dir, where the boot record was written")
    record = _read_json(Path(args.state_dir) / "boot.json", what="boot record")
    if not isinstance(record, Mapping) or record.get("schema") != SCHEMA:
        raise WakeRefused("the boot record is not a schema 1 wake document")
    request = record.get("request")
    written = record.get("wake")
    if not isinstance(request, Mapping) or not isinstance(written, Mapping) \
            or not isinstance(written.get("lease"), Mapping):
        raise WakeRefused("the boot record names no lease to stop for")
    lease = Lease.from_dict(written["lease"])
    attempt_id = args.attempt_id or str(request.get("attempt_id") or "")
    now = _now_from_args(args)
    if not args.operation_id:
        raise WakeRefused("--exit needs --operation-id for the operation this wake owns")
    if not args.ledger:
        raise WakeRefused("--exit needs --ledger, the #502 durable operation store")
    if not args.instance_id:
        raise WakeRefused("--exit needs --instance-id, the one host this wake owns")
    cluster = _text(args.instance_id, "instance_id")
    store = worker_checkpoint.CheckpointStore(args.manifests) if args.manifests else None
    ack = acknowledge_checkpoint(store, attempt_id=attempt_id, read_at=now)
    driver = load_ec2_task_driver(
        deploy_root=args.deploy_root or Path(__file__).resolve().parents[1],
        ledger=args.ledger, cluster=cluster)
    ownership = ownership_from_driver(driver, operation_id=args.operation_id,
                                      expected_instance=cluster)
    receipt = stop_owned_instance(driver=driver, lease_store=LeaseStore(args.lease_store),
                                  lease=lease, ack=ack, ownership=ownership,
                                  reason=args.reason, now=now)
    if args.json:
        print(json.dumps({"ack": ack.to_dict(), "ownership": ownership.to_dict(),
                          "receipt": receipt}, indent=2, sort_keys=True))
    else:
        print(f"acknowledged {ack.checkpoint_ref} at sequence {ack.sequence}; "
              f"stopped {ownership.instance_id} for operation {ownership.operation_id}")
    return EXIT_OK


def run_wake_command(args) -> int:
    """Run one ``otto wake-role``: the cold boot, or the terminal exit.

    Exit 0 accepted, 1 refused (nothing was done), 3 unresolved (the stop was
    requested but never read back; reconcile the operation rather than re-send
    it).
    """
    try:
        if args.exit:
            return _exit(args)
        return _boot(args)
    except WakeUnresolved as unresolved:
        print(f"unresolved: {unresolved}", file=sys.stderr)
        return EXIT_UNKNOWN
    except WakeRefused as refused:
        print(f"refused: {refused}", file=sys.stderr)
        return EXIT_REFUSED
