"""WS-3: bound provider use with durable runtime limits.

A worker host may start a provider resource only while it holds a live,
time-bounded *access* to that resource's pool and the pool still has a free
slot.  This module is the runtime limit the host consults immediately before it
takes an effect and again when it releases one.  It reuses the identity
convention the rest of the managed-worker path already shares -- the
``operation_id`` / ``attempt_id`` / ``generation`` triple stamped on every
launch (``deploy/aws/driver/model.py``) -- so one slot, one launch record and
one provider resource name the same thing.

Nothing here asks a provider for a price
----------------------------------------

Access is bounded by a wall-clock ``expires_at`` and a slot count, never by a
billing, budget, account-attribute or export call.  The AWS checklist
(``dev/releases/managed-workers/aws.md``) requires launch through verified
shutdown with no billing permission, and a limiter that could ask for a price
could block a stop on an accounting answer.  ``Access`` therefore carries no
price or cost field, and admission is decided entirely from the durable local
store.

Why the store is durable and process-safe
-----------------------------------------

Two hosts, or a host and its own restart, can race for the last slot.  A
check-then-write in one process would let both through.  Each pool is a single
JSON file guarded by an exclusive ``flock`` on an enduring sibling lock file;
the payload is published atomically, so a reader sees either the old occupancy
or the new one.  Fifty callers racing for one slot produce exactly one winner.

An owned resource keeps its slot until the stop is *confirmed*
-------------------------------------------------------------

A stop request is not an exit.  Between ``request_stop`` and a provider
readback that reports the resource absent, the resource is an *orphan*: still
owned, still running, still counted.  Only ``confirm_stopped``, fed the
provider readback, frees the slot -- and it frees it exactly once, so replaying
the confirmation after a restart releases nothing twice.
"""

from __future__ import annotations

import fcntl
import json
import math
import os
import re
import stat
import tempfile
import time
from contextlib import contextmanager
from dataclasses import dataclass


SCHEMA = 1
"""Bumped when the on-disk shape changes incompatibly."""


class LimitError(ValueError):
    """A refused admission, a refused release or a malformed limits store."""


def _require(test: bool, code: str, detail: str) -> None:
    if not test:
        raise LimitError(f"{code}: {detail}")


_SAFE_TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]*")
"""The identity spelling shared by a pool name and each limb of a request key.

A token may not be empty, may not contain whitespace or a path separator, may
not start with a dot and may not contain ``..``.  ``pool`` names the store's own
files (``<root>/<pool>.json`` and ``.<pool>.lock``) and the request key joins
its limbs with ``/``, so an unconstrained value could escape ``root`` or make
two different identities collide on one key.
"""


def _token(value: object, name: str) -> str:
    """Return ``value`` as a non-empty, path-safe identity token."""

    _require(isinstance(value, str) and bool(value)
             and value.isprintable()
             and _SAFE_TOKEN.fullmatch(value) is not None
             and ".." not in value, "invalid-identity",
             f"{name} must be a non-empty token matching "
             "[A-Za-z0-9][A-Za-z0-9._:-]* with no '..'")
    return value


def _key(value: object, name: str) -> str:
    """Return ``value`` as a composed ``operation_id/attempt_id/generation`` key.

    A stored key is the three validated identity limbs joined by ``/``, so it is
    checked limb-by-limb: each is a token, and the fixed separator count keeps
    ``"a/b"`` + ``"c"`` from colliding with ``"a"`` + ``"b/c"``.
    """

    parts = value.split("/") if isinstance(value, str) else []
    _require(len(parts) == 3, "invalid-identity",
             f"{name} must be an operation_id/attempt_id/generation key")
    for part in parts:
        _token(part, name)
    return value


def _moment(value: object, name: str) -> float:
    """Return ``value`` as a finite, non-negative number of epoch seconds."""

    # ``bool`` is an ``int``; reject it so ``True`` cannot mean one second past
    # the epoch and ``False`` cannot mean an already-expired grant.
    _require(isinstance(value, (int, float)) and not isinstance(value, bool)
             and math.isfinite(value) and value >= 0, "invalid-time",
             f"{name} must be a finite non-negative number of epoch seconds")
    return float(value)


def _count(value: object, name: str) -> int:
    _require(isinstance(value, int) and not isinstance(value, bool) and value >= 0,
             "invalid-slots", f"{name} must be a non-negative integer")
    return value


@dataclass(frozen=True)
class Access:
    """One time-bounded provider access grant.

    ``slots`` is the maximum number of owned, not-yet-confirmed-stopped
    resources the pool may hold at once; ``expires_at`` is the epoch second
    after which no further admission is allowed.  There is deliberately no
    price, cost or currency field: admission never waits on an accounting
    answer.
    """

    pool: str
    slots: int
    expires_at: float

    def __post_init__(self) -> None:
        _token(self.pool, "pool")
        _count(self.slots, "slots")
        object.__setattr__(self, "expires_at", _moment(self.expires_at, "expires_at"))

    def expired(self, now: float) -> bool:
        """True once ``now`` has reached the grant's expiry."""

        return _moment(now, "now") >= self.expires_at


@dataclass(frozen=True)
class LimitRequest:
    """The exact identity of one owned provider resource.

    The triple matches the tags stamped on every launch, so a slot, a launch
    record and a provider resource resolve to the same key.
    """

    operation_id: str
    attempt_id: str
    generation: int

    def __post_init__(self) -> None:
        _token(self.operation_id, "operation_id")
        _token(self.attempt_id, "attempt_id")
        _count(self.generation, "generation")

    @property
    def key(self) -> str:
        return f"{self.operation_id}/{self.attempt_id}/{self.generation}"


@dataclass(frozen=True)
class Resource:
    """One durable pool occupant, as rebuilt from the store."""

    key: str
    admitted_at: float
    stop_requested: bool
    confirmed_stopped: bool
    stopped_at: float | None

    @property
    def occupied(self) -> bool:
        """True while the resource still holds its slot."""

        return not self.confirmed_stopped

    @property
    def orphan(self) -> bool:
        """True for an owned resource whose stop is requested, not confirmed."""

        return self.stop_requested and not self.confirmed_stopped


@dataclass(frozen=True)
class Admission:
    """The result of a successful admission."""

    key: str
    admitted_at: float
    occupancy: int
    reused: bool


@dataclass(frozen=True)
class Released:
    """The result of confirming a stop.

    ``released`` is True only on the call that actually freed the slot; every
    later call reports the same occupancy with ``released`` False, so capacity
    is freed exactly once however often the confirmation is replayed.
    """

    key: str
    released: bool
    occupancy: int


def _json(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True, allow_nan=False)


@contextmanager
def _lock(path: str):
    """Hold an exclusive advisory lock on an enduring sibling lock file."""

    fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        st = os.fstat(fd)
        _require(st.st_nlink == 1 and stat.S_ISREG(st.st_mode),
                 "limits-store-unusable", "aliased or non-regular lock file")
        fcntl.flock(fd, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)
    finally:
        os.close(fd)


def _publish(path: str, value: object) -> None:
    """Replace ``path`` atomically and durably with ``value``."""

    directory = os.path.dirname(path) or "."
    fd, name = tempfile.mkstemp(prefix=".limits-", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="ascii") as output:
            output.write(_json(value) + "\n")
            output.flush()
            os.fsync(output.fileno())
        os.replace(name, path)
        dfd = os.open(directory, os.O_RDONLY)
        try:
            os.fsync(dfd)
        finally:
            os.close(dfd)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def _read_file(path: str) -> dict:
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(fd, "r", encoding="ascii") as source:
        _require(os.fstat(source.fileno()).st_nlink == 1,
                 "limits-store-unusable", "aliased limits file")
        try:
            return json.load(source)
        except json.JSONDecodeError as error:
            raise LimitError(f"limits-store-unusable: malformed store: {error}") from error


def _resource(entry: object) -> Resource:
    _require(isinstance(entry, dict), "limits-store-unusable", "resource entry is not an object")
    stopped_at = entry.get("stopped_at")
    confirmed = bool(entry.get("confirmed_stopped"))
    return Resource(
        key=_key(entry.get("key"), "key"),
        admitted_at=_moment(entry.get("admitted_at"), "admitted_at"),
        stop_requested=bool(entry.get("stop_requested")),
        confirmed_stopped=confirmed,
        stopped_at=None if stopped_at is None else _moment(stopped_at, "stopped_at"),
    )


class ProviderLimits:
    """A durable, process-safe slot limiter for one provider pool.

    ``root`` is a coordinator-owned directory shared by every writer; ``access``
    is the grant the pool was provisioned under.  Reopening the store with a
    different grant is refused, so a changed slot count or expiry needs an
    explicit reconciliation rather than silently widening the pool.
    """

    def __init__(self, root: str, access: Access) -> None:
        self._root = os.path.realpath(root)
        self._access = access
        self._path = os.path.join(self._root, f"{access.pool}.json")
        self._lock_path = os.path.join(self._root, f".{access.pool}.lock")
        _require(os.path.dirname(self._path) == self._root
                 and os.path.dirname(self._lock_path) == self._root,
                 "invalid-identity", f"pool {access.pool!r} escapes the store root")
        os.makedirs(self._root, exist_ok=True)
        with _lock(self._lock_path):
            if os.path.exists(self._path):
                self._header = self._read_header()
                self._verify_access(self._header)
            else:
                self._header = {"schema": SCHEMA, "pool": access.pool,
                                "slots": access.slots, "expires_at": access.expires_at,
                                "resources": {}}
                _publish(self._path, self._header)

    # ----- internals -----------------------------------------------------

    def _read_header(self) -> dict:
        header = _read_file(self._path)
        _require(isinstance(header, dict) and header.get("schema") == SCHEMA,
                 "limits-store-unusable", "unexpected store schema")
        _require(isinstance(header.get("resources"), dict),
                 "limits-store-unusable", "resources is not an object")
        return header

    def _verify_access(self, header: dict) -> None:
        same = (header.get("pool") == self._access.pool
                and header.get("slots") == self._access.slots
                and header.get("expires_at") == self._access.expires_at)
        _require(same, "access-changed",
                 "store was provisioned under a different access grant")

    def _resources(self, header: dict) -> dict[str, Resource]:
        return {key: _resource({"key": key, **entry})
                for key, entry in header["resources"].items()}

    def _occupancy(self, resources: dict[str, Resource]) -> int:
        return sum(1 for resource in resources.values() if resource.occupied)

    def _load(self) -> dict:
        self._header = self._read_header()
        self._verify_access(self._header)
        return self._header

    @staticmethod
    def _entry(resource: Resource) -> dict:
        return {"admitted_at": resource.admitted_at,
                "stop_requested": resource.stop_requested,
                "confirmed_stopped": resource.confirmed_stopped,
                "stopped_at": resource.stopped_at}

    # ----- reads ---------------------------------------------------------

    def resources(self) -> dict[str, Resource]:
        """A snapshot of every resource the store knows, keyed by identity."""

        with _lock(self._lock_path):
            return self._resources(self._load())

    def occupancy(self) -> int:
        """The number of owned resources still holding a slot."""

        with _lock(self._lock_path):
            return self._occupancy(self._resources(self._load()))

    def orphans(self) -> tuple[str, ...]:
        """Keys of owned resources whose stop is requested but not confirmed."""

        with _lock(self._lock_path):
            resources = self._resources(self._load())
            return tuple(sorted(key for key, resource in resources.items() if resource.orphan))

    def render(self, *, now: float | None = None) -> str:
        """A short operator line: pool, slots, occupancy and orphan count."""

        moment = time.time() if now is None else _moment(now, "now")
        with _lock(self._lock_path):
            resources = self._resources(self._load())
            occupied = self._occupancy(resources)
            orphans = sum(1 for resource in resources.values() if resource.orphan)
            expiry = "expired" if self._access.expired(moment) else "live"
            return (f"{self._access.pool}: {occupied}/{self._access.slots} slots, "
                    f"{orphans} orphan(s), access {expiry}")

    # ----- writes --------------------------------------------------------

    def admit(self, request: LimitRequest, *, now: float) -> Admission:
        """Take a slot for ``request`` or refuse.

        Refuses with ``access-expired`` once the grant has lapsed and with
        ``capacity-full`` when every slot is taken.  Re-admitting an identity
        that already holds a slot is idempotent (``reused`` True); re-admitting
        one that has already been confirmed stopped is a conflict.
        """

        now = _moment(now, "now")
        with _lock(self._lock_path):
            resources = self._resources(self._load())
            _require(not self._access.expired(now), "access-expired",
                     f"provider pool {self._access.pool!r} access has lapsed")
            existing = resources.get(request.key)
            if existing is not None:
                _require(existing.occupied, "attempt-finished",
                         f"{request.key} was already confirmed stopped")
                return Admission(request.key, existing.admitted_at,
                                 self._occupancy(resources), reused=True)
            occupied = self._occupancy(resources)
            _require(occupied < self._access.slots, "capacity-full",
                     f"pool {self._access.pool!r} holds {occupied}/{self._access.slots} slots")
            resource = Resource(request.key, now, False, False, None)
            self._header["resources"][request.key] = self._entry(resource)
            _publish(self._path, self._header)
            return Admission(request.key, now, occupied + 1, reused=False)

    def request_stop(self, request: LimitRequest, *, now: float) -> Resource:
        """Record that a stop was sent. The resource keeps its slot.

        This is the orphan step: the stop is a request, not an exit, so the
        resource stays counted until ``confirm_stopped`` sees the readback.
        """

        now = _moment(now, "now")
        with _lock(self._lock_path):
            resources = self._resources(self._load())
            resource = resources.get(request.key)
            _require(resource is not None, "unknown-resource",
                     f"{request.key} holds no slot")
            if resource.confirmed_stopped or resource.stop_requested:
                return resource
            updated = Resource(resource.key, resource.admitted_at, True, False, None)
            self._header["resources"][request.key] = self._entry(updated)
            _publish(self._path, self._header)
            return updated

    def confirm_stopped(self, request: LimitRequest, *, now: float) -> Released:
        """Free the slot after a provider readback confirms the resource gone.

        The first confirmation frees the slot (``released`` True); every later
        call, including one replayed after a restart, is a no-op, so capacity
        is released exactly once.
        """

        now = _moment(now, "now")
        with _lock(self._lock_path):
            resources = self._resources(self._load())
            resource = resources.get(request.key)
            _require(resource is not None, "unknown-resource",
                     f"{request.key} holds no slot")
            if resource.confirmed_stopped:
                return Released(request.key, False, self._occupancy(resources))
            updated = Resource(resource.key, resource.admitted_at,
                               resource.stop_requested, True, now)
            self._header["resources"][request.key] = self._entry(updated)
            _publish(self._path, self._header)
            return Released(request.key, True, self._occupancy(self._resources(self._header)))


__all__ = ["Access", "Admission", "LimitError", "LimitRequest", "ProviderLimits",
           "Released", "Resource"]
