"""C8-3: one lane's dedication over disposable cattle.

A lane is a *logical* thing: ``(workspace_id, project_id, lane_id)``. A host is
a *disposable* thing. This module is the join the C8 contract names — it binds
the logical triple to exactly one fenced lease and resolves that lease to
exactly one host through the **single** transport every other AWS mechanism in
this package already uses, ``deploy/aws/driver/ec2_task_driver.py`` (AW-3).

It adds no launcher, no scheduler and no store of its own:

* **One transport, four calls.** The host is read back through AW-3's own
  four-call seam (``run_task``/``describe_tasks``/``list_tasks``/``stop_task``).
  A transport that offers anything beyond those four is refused, so no second
  launcher path can be introduced here and ``personal-relay`` keeps none
  (:func:`assert_single_transport`).
* **The lease is fenced by a generation and bounded by a TTL.** The fence is a
  monotonic integer the store hands out; a takeover is the previous generation
  plus one, so a superseded holder is always told apart from its successor. The
  record carries no process identity, no filesystem identity and no host id — a
  record carrying such a field is refused, never read — so a recycled process
  number or a remounted disk can never be mistaken for the same holder.
* **Hooks, not forks.** The DynamoDB lease, the five-minute EventBridge
  reconciler and the eight-hour host fuse stay owned by ``fleet-operations``
  (AW-4). This module declares one named hook per contract in
  :data:`AW4_HOOKS`, calls the implementation its owner supplies, and
  implements — or imports — none of them.

Fail-closed: every refusal raises :class:`DedicationRefused` and nothing
follows it. Inventory and the focused proof live in ``tests/test_dedication.py``.
"""

from __future__ import annotations

import fcntl
import json
import os
import re
import tempfile
from contextlib import contextmanager
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any, Mapping, Protocol

__all__ = [
    "SCHEMA",
    "DEDICATION_FIELDS",
    "DEFAULT_TTL_SECONDS",
    "AW3_CALLS",
    "AW4_HOOKS",
    "HANDLE_PREFIX",
    "DedicationRefused",
    "LaneIdentity",
    "Dedication",
    "DedicationStore",
    "assert_single_transport",
    "resolve_dedicated_host",
    "HookContext",
    "Hook",
    "DeclaredHooks",
]

#: The dedication document's schema, refused when it is anything else.
SCHEMA = 1

#: How long a dedication is good for when the caller says nothing: long enough
#: to carry one lane pass, short enough that a machine which died is replaced
#: without an operator. The *forced* retirement deadline is the host fuse, which
#: stays owned by ``fleet-operations`` (AW-4).
DEFAULT_TTL_SECONDS = 45 * 60.0

#: The complete field set of one dedication record. A record carrying any other
#: field — a host id, a process identity, a filesystem identity — is refused
#: rather than read, so a "pet" host cannot be smuggled back in through the
#: store and a dedication can never be bound to a machine.
DEDICATION_FIELDS = ("workspace_id", "project_id", "lane_id", "generation", "holder",
                     "operation_id", "acquired_at", "ttl_seconds", "released_at",
                     "predecessor")

#: AW-3's own four-call surface (``deploy/aws/driver/transport.py``). The
#: dedication resolves a host through exactly these and refuses any transport
#: that offers more, so there is one launcher and it is not this module.
AW3_CALLS = ("run_task", "describe_tasks", "list_tasks", "stop_task")

#: The resource-id prefix AW-3's adapter stamps on every handle it hands out.
HANDLE_PREFIX = "otto-ec2"

#: The contracts this module declares and does not implement. Each is owned by
#: ``fleet-operations`` (AW-4); the value names the mechanism that owns it.
#: Nothing in this package implements or imports them.
AW4_HOOKS = {
    "reconciler": "fleet-operations (AW-4): the 5-minute EventBridge reconciler that "
                  "re-drives a lane whose host vanished",
    "fuse": "fleet-operations (AW-4): the 8-hour host fuse that force-retires cattle a "
            "lease still names",
}

#: A lane part is a non-empty token with no whitespace and no ``/`` (the one
#: separator :attr:`LaneIdentity.key` uses), so the logical name is stable and
#: unambiguous anywhere it is read.
_LANE_PART = re.compile(r"^[^\s/]+$")


class DedicationRefused(RuntimeError):
    """A dedication the evidence does not authorise. Nothing follows it."""


def _text(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise DedicationRefused(f"{name} must be nonempty text")
    return value.strip()


def _number(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise DedicationRefused(f"{name} must be a number")
    number = float(value)
    if number != number or number in (float("inf"), float("-inf")):
        raise DedicationRefused(f"{name} must be finite")
    return number


def _count(value: Any, name: str, *, minimum: int = 1) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise DedicationRefused(f"{name} must be an integer >= {minimum}")
    return value


# --- the logical lane identity --------------------------------------------


@dataclass(frozen=True)
class LaneIdentity:
    """The logical triple a lane *is*: ``(workspace_id, project_id, lane_id)``.

    Every part is a portable token, so ``key`` — the workspace-qualified lane
    name — is stable across hosts. No part names a machine: a dedication is
    resolved to a host, but it is never identified by one.
    """

    workspace_id: str
    project_id: str
    lane_id: str

    def __post_init__(self) -> None:
        for name in ("workspace_id", "project_id", "lane_id"):
            value = _text(getattr(self, name), name)
            if not _LANE_PART.match(value):
                raise DedicationRefused(
                    f"{name} {value!r} is not a portable token "
                    "(no whitespace, no '/')")

    @property
    def key(self) -> str:
        """The one logical name of this lane: ``workspace/project/lane``."""
        return f"{self.workspace_id}/{self.project_id}/{self.lane_id}"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# --- the generation-fenced TTL lease --------------------------------------


@dataclass(frozen=True)
class Dedication:
    """One holder's claim on one lane, fenced by generation and bounded by TTL.

    ``generation`` is the store's monotonic fence: a takeover is the previous
    generation plus one, so a superseded holder can always be told apart from
    its successor. ``operation_id`` names the AW-3 operation the host is cattle
    behind — it is the *operation's* identity, never a host id, and the host
    itself stays disposable behind AW-3.
    """

    workspace_id: str
    project_id: str
    lane_id: str
    holder: str
    operation_id: str
    generation: int
    acquired_at: float
    ttl_seconds: float = DEFAULT_TTL_SECONDS
    released_at: float | None = None
    predecessor: str = ""

    def __post_init__(self) -> None:
        for name in ("workspace_id", "project_id", "lane_id"):
            value = _text(getattr(self, name), name)
            if not _LANE_PART.match(value):
                raise DedicationRefused(f"{name} {value!r} is not a portable token")
        _text(self.holder, "holder")
        _text(self.operation_id, "operation_id")
        _count(self.generation, "generation")
        _number(self.acquired_at, "acquired_at")
        if _number(self.ttl_seconds, "ttl_seconds") <= 0:
            raise DedicationRefused("a dedication needs a positive TTL")
        if self.released_at is not None:
            _number(self.released_at, "released_at")

    @property
    def identity(self) -> LaneIdentity:
        return LaneIdentity(self.workspace_id, self.project_id, self.lane_id)

    @property
    def key(self) -> str:
        return self.identity.key

    @property
    def expires_at(self) -> float:
        return self.acquired_at + self.ttl_seconds

    def live(self, now: float) -> bool:
        """True while this dedication is unreleased and inside its TTL."""
        return self.released_at is None and now < self.expires_at

    def is_current(self, other: "Dedication | None") -> bool:
        """True when ``other`` is the same holder at the same generation."""
        return (other is not None
                and other.generation == self.generation
                and other.holder == self.holder
                and other.key == self.key)

    def to_dict(self) -> dict[str, Any]:
        return {name: getattr(self, name) for name in DEDICATION_FIELDS}

    @classmethod
    def from_dict(cls, data: Any) -> "Dedication":
        if not isinstance(data, Mapping):
            raise DedicationRefused("a dedication record must be a mapping")
        unknown = sorted(set(data) - set(DEDICATION_FIELDS))
        if unknown:
            raise DedicationRefused("a dedication record carries fields this contract does not "
                                    "fence (a host is disposable, never named): "
                                    + ", ".join(str(name) for name in unknown))
        missing = [name for name in DEDICATION_FIELDS
                   if name not in ("released_at", "predecessor", "ttl_seconds")
                   and name not in data]
        if missing:
            raise DedicationRefused("a dedication record is missing " + ", ".join(missing))
        return cls(**{name: data[name] for name in DEDICATION_FIELDS if name in data})


class DedicationStore:
    """The one durable record of which holder a lane is dedicated to.

    The store is a single JSON document written atomically under an exclusive
    lock. Reads fail closed: a store that cannot be read or parsed refuses the
    join rather than handing out a fresh generation over an unknown history.

    This is the *local* form — one writer, on the operator's own machine. The
    DynamoDB-backed lease stays owned by ``fleet-operations`` (AW-4) and is
    reached through the same three calls (:meth:`read`, :meth:`authorise`,
    :meth:`acquire`), which is why they are the whole surface a substitute needs.
    """

    def __init__(self, path: str | os.PathLike[str]) -> None:
        self.path = Path(path)

    # -- storage ----------------------------------------------------------
    def read(self) -> Dedication | None:
        try:
            raw = self.path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return None
        except OSError as exc:
            raise DedicationRefused(f"cannot read the dedication store {self.path}: {exc}") from exc
        try:
            document = json.loads(raw)
        except ValueError as exc:
            raise DedicationRefused(
                f"the dedication store {self.path} is not readable JSON: {exc}") from exc
        if not isinstance(document, Mapping) or document.get("schema") != SCHEMA:
            raise DedicationRefused(
                f"the dedication store {self.path} is not a schema {SCHEMA} dedication document")
        return Dedication.from_dict(document.get("dedication"))

    def _write(self, dedication: Dedication) -> Dedication:
        document = {"schema": SCHEMA, "dedication": dedication.to_dict()}
        data = json.dumps(document, indent=2, sort_keys=True).encode("utf-8")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        handle, temporary = tempfile.mkstemp(dir=str(self.path.parent), prefix=".dedication-")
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
        return dedication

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
    def _current_or_refuse(self, dedication: Dedication) -> Dedication:
        current = self.read()
        if not dedication.is_current(current):
            held = ("nothing" if current is None
                    else f"generation {current.generation} held by {current.holder!r}")
            raise DedicationRefused(
                f"dedication generation {dedication.generation} for {dedication.holder!r} was "
                f"superseded by {held}; a superseded holder never acts")
        return current

    def authorise(self, dedication: Dedication, *, now: float) -> Dedication:
        """Return the store's current dedication, or refuse a stale or expired one."""
        now = _number(now, "now")
        current = self._current_or_refuse(dedication)
        if not current.live(now):
            raise DedicationRefused(
                f"dedication generation {current.generation} ended at {current.expires_at:.0f} "
                f"(now {now:.0f}); an expired holder never acts")
        return current

    # -- joins ------------------------------------------------------------
    def acquire(self, identity: LaneIdentity, *, holder: str, operation_id: str, now: float,
                ttl_seconds: float = DEFAULT_TTL_SECONDS) -> Dedication:
        """Join the lane's dedication, or refuse with the reason.

        The same holder re-joining renews at its own generation. A different
        holder takes over only when the incumbent's TTL has lapsed; either way
        the new generation is the old one plus one, so the superseded holder is
        fenced out. A holder that is still live is refused: replacing a live
        holder is a *forced* retirement, which is AW-4's reconciler or fuse to
        order, never this module's to assume.
        """
        if not isinstance(identity, LaneIdentity):
            raise DedicationRefused("a dedication joins one LaneIdentity")
        holder = _text(holder, "holder")
        operation_id = _text(operation_id, "operation_id")
        now = _number(now, "now")
        ttl_seconds = _number(ttl_seconds, "ttl_seconds")
        if ttl_seconds <= 0:
            raise DedicationRefused("a dedication needs a positive TTL")
        with self._locked():
            current = self.read()
            if current is None:
                return self._write(self._new(identity, holder, operation_id, now, ttl_seconds))
            if current.key != identity.key:
                raise DedicationRefused(
                    f"the store holds a dedication for {current.key!r}, not {identity.key!r}; "
                    "a store names exactly one lane")
            if current.holder == holder:
                if current.operation_id != operation_id:
                    raise DedicationRefused(
                        f"holder {holder!r} already owns operation {current.operation_id!r} on "
                        f"{current.key!r}; it is not {operation_id!r}")
                return self._write(replace(
                    current, acquired_at=now, ttl_seconds=ttl_seconds, released_at=None))
            if current.live(now):
                raise DedicationRefused(
                    f"lane {current.key!r} is dedicated to {current.holder!r} until "
                    f"{current.expires_at:.0f} (generation {current.generation}); a live holder "
                    "is only replaced by AW-4's reconciler or fuse, never assumed here")
            return self._write(self._takeover(current, identity, holder, operation_id,
                                              now, ttl_seconds))

    @staticmethod
    def _new(identity: LaneIdentity, holder: str, operation_id: str, now: float,
             ttl_seconds: float) -> Dedication:
        return Dedication(workspace_id=identity.workspace_id, project_id=identity.project_id,
                          lane_id=identity.lane_id, holder=holder, operation_id=operation_id,
                          generation=1, acquired_at=now, ttl_seconds=ttl_seconds)

    @staticmethod
    def _takeover(current: Dedication, identity: LaneIdentity, holder: str, operation_id: str,
                  now: float, ttl_seconds: float) -> Dedication:
        return Dedication(workspace_id=identity.workspace_id, project_id=identity.project_id,
                          lane_id=identity.lane_id, holder=holder, operation_id=operation_id,
                          generation=current.generation + 1, acquired_at=now,
                          ttl_seconds=ttl_seconds, predecessor=current.holder)

    def renew(self, dedication: Dedication, *, now: float,
              ttl_seconds: float | None = None) -> Dedication:
        """Extend one live dedication, refusing a stale or expired holder."""
        now = _number(now, "now")
        with self._locked():
            current = self._current_or_refuse(dedication)
            if not current.live(now):
                raise DedicationRefused(
                    f"dedication generation {current.generation} ended at {current.expires_at:.0f}; "
                    "re-join rather than renew")
            ttl = current.ttl_seconds if ttl_seconds is None else _number(ttl_seconds, "ttl_seconds")
            if ttl <= 0:
                raise DedicationRefused("a dedication needs a positive TTL")
            return self._write(replace(current, acquired_at=now, ttl_seconds=ttl))

    def release(self, dedication: Dedication, *, now: float) -> Dedication:
        """Give up one held dedication, refusing a superseded holder."""
        now = _number(now, "now")
        with self._locked():
            current = self._current_or_refuse(dedication)
            return self._write(replace(current, released_at=now))


# --- the single AW-3 transport, and the one host it reports ---------------


def assert_single_transport(transport: Any) -> None:
    """Refuse any transport that is not AW-3's four-call seam.

    A dedication resolves its host through ``deploy/aws/driver/transport.py``'s
    four calls and nothing else. A transport offering any other public call is a
    *second launcher path*; it is refused here rather than used, so no code in
    this module can start a host outside the one launcher.
    """
    missing = [name for name in AW3_CALLS if not callable(getattr(transport, name, None))]
    if missing:
        raise DedicationRefused(
            "a dedication needs AW-3's task transport (deploy/aws/driver/transport.py); "
            f"it exposes no {', '.join(missing)}")
    extra = sorted(
        name for name in dir(transport)
        if not name.startswith("_")
        and name not in AW3_CALLS
        and callable(getattr(transport, name, None)))
    if extra:
        raise DedicationRefused(
            "this transport offers calls beyond AW-3's four, so it is a second launcher path: "
            + ", ".join(extra))


def resolve_dedicated_host(transport: Any, *, cluster: str) -> str:
    """The one host AW-3 reports for a lane's cluster, or a refusal.

    Exactly one host is required: more than one means the lane is not dedicated,
    and none means the fleet has no cattle for it — both are refusals, never a
    silent pick. The value returned is the host handle AW-3 hands out, which is
    the operation's cattle, not an identity this module stores.
    """
    assert_single_transport(transport)
    cluster = _text(cluster, "cluster")
    try:
        reply = transport.list_tasks(cluster=cluster)
    except Exception as exc:
        raise DedicationRefused(
            f"AW-3 could not list the fleet for {cluster!r}: {type(exc).__name__}: {exc}") from exc
    if not isinstance(reply, Mapping):
        raise DedicationRefused(f"AW-3 returned {type(reply).__name__}, not a listing")
    hosts = sorted({
        _instance_of(str(handle)) for handle in (reply.get("taskArns") or ())
    } - {""})
    if not hosts:
        raise DedicationRefused(f"the fleet reports no host for {cluster!r}")
    if len(hosts) > 1:
        raise DedicationRefused(
            f"the fleet reports {len(hosts)} hosts for {cluster!r}; a lane is dedicated to "
            "exactly one")
    return hosts[0]


def _instance_of(handle: str) -> str:
    """The bare instance id inside one AW-3 handle, or ``""`` for a foreign shape."""
    parts = handle.split("/")
    return parts[1] if len(parts) >= 2 and parts[0] == HANDLE_PREFIX else ""


# --- hooks declared for fleet-operations, never forked --------------------


@dataclass(frozen=True)
class HookContext:
    """What a declared hook is handed: this lane's identity, and nothing else."""

    workspace_id: str
    project_id: str
    lane_id: str
    holder: str
    operation_id: str
    generation: int

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class Hook(Protocol):
    """One ``fleet-operations`` contract, called with a :class:`HookContext`."""

    def __call__(self, context: HookContext) -> Mapping[str, Any]: ...


@dataclass(frozen=True)
class DeclaredHooks:
    """The two hooks ``fleet-operations`` owns: declared here, implemented there.

    A hook that has no implementation is simply not called, and asking for it
    refuses rather than silently succeeding, so a missing contract is visible
    and can never be mistaken for a satisfied one.
    """

    reconciler: Hook | None = None
    fuse: Hook | None = None

    def names(self) -> tuple[str, ...]:
        return tuple(AW4_HOOKS)

    def owner(self, name: str) -> str:
        try:
            return AW4_HOOKS[name]
        except KeyError as exc:
            raise DedicationRefused(f"{name!r} is not a declared fleet-operations hook") from exc

    def declared(self) -> tuple[str, ...]:
        return tuple(name for name in self.names() if self._hook(name) is not None)

    def _hook(self, name: str) -> Hook | None:
        return getattr(self, name, None)

    def call(self, name: str, context: HookContext) -> Mapping[str, Any]:
        owner = self.owner(name)
        hook = self._hook(name)
        if hook is None:
            raise DedicationRefused(
                f"{name} is declared for fleet-operations ({owner}) and has no implementation "
                "here; the seam calls its owner's hook, it never implements it")
        result = hook(context)
        if not isinstance(result, Mapping):
            raise DedicationRefused(
                f"the {name} hook returned {type(result).__name__}, not a mapping")
        return dict(result)

    def call_declared(self, context: HookContext) -> dict[str, dict[str, Any]]:
        return {name: dict(self.call(name, context)) for name in self.declared()}
