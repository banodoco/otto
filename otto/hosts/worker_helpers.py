"""``otto.hosts.worker_helpers`` — bound helper work under one parent grant (WS-3a).

The managed-worker path already lets a root worker start bounded *helpers*: an
OMP ``task`` call can spawn several children, each on its own route.  This module
is the production half of ``managed-worker-startup`` ``WS-3a``: it joins the
approved helper interface (``programmatic-dispatch`` ``PD-19``) with those OMP
task launches, so a helper can never outrun the parent grant that authorizes it.

What it guarantees
------------------
* **One parent, recorded before the start.** Every helper launch names its
  immediate parent, the root worker and the parent's native session, and the
  immutable intent is fsynced *before* any effect, so a child that never
  produces a transcript is still linked to its parent.
* **Siblings of one call share a call id.** A single ``task`` call may spawn
  several helpers; each gets its own slot and launch id but keeps the same
  ``tool_call_id``, so the parent-child edges are complete even when one call
  fans out.
* **The default route is the helper route.** A request with no route uses the
  route the parent binding names in ``delegate_to`` (``N``).  Naming a different
  route (``X``/``S``) is allowed only when the grant approves that route *and*
  the request records a reason, so a reason can never widen a grant.
* **Capacity is charged, and only the grant's slots.** The shared
  :class:`otto.hosts.worker_limits.ProviderLimits` pool is consulted before the
  start, so concurrent helpers cannot exceed the parent grant's last slot and a
  lapse in the parent grant refuses every helper.  One capacity key
  (``{root}/{name}/{generation}``) names one live launch: two siblings that
  would share it, or a distinct launch that would land on a key another helper
  already holds, are refused before anything is charged.
* **Evidence only.** A helper returns a scoped candidate and nothing else: the
  module has no submit, merge, verdict or recursive-grant path.  The parent
  stays the sole submitter.

The module is offline and stdlib-only: it reads no network, starts no process
and spends nothing.  The live provider readback and the real controller
``start`` are the join this contract consumes, not something it invents.
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import math
import os
import re
import stat
import time
from contextlib import contextmanager
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from typing import Mapping, Sequence

from .worker_limits import LimitError, LimitRequest, ProviderLimits
from ..worker_brief import WorkerBrief, render_brief

__all__ = [
    "HELPER_POLICY",
    "HelperError",
    "HelperHost",
    "HelperLaunch",
    "HelperLauncher",
    "HelperRequest",
    "HelperStore",
    "ParentGrant",
    "helper_route",
    "launch_id_for",
]

#: The fixed helper policy every scoped brief carries.  It is the PD-19
#: prohibition set in one place: helpers return evidence only and never write an
#: independent branch, record a verdict or grant further helpers.
HELPER_POLICY = (
    "Return evidence only. Do not push, merge or open a pull request: the parent "
    "is the sole submitter. Do not record a review verdict. Do not start helpers "
    "of your own."
)


class HelperError(ValueError):
    """A helper cannot be bound under this parent grant."""


def _require(test: bool, code: str, detail: str) -> None:
    if not test:
        raise HelperError(f"{code}: {detail}")


def _nonempty(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


#: The identity spelling of one helper launch: a non-empty, path-safe token.
#: :func:`launch_id_for` yields a 64-char hex digest, but a caller may supply
#: any token, so the store revalidates before it names a file — an unconstrained
#: id could escape ``store.root`` (``..``) or land outside it (a separator).
_SAFE_LAUNCH_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]*")


def _moment(value: object, name: str) -> float:
    """Return ``value`` as a finite, non-negative number of epoch seconds."""

    # ``bool`` is an ``int``; reject it so ``True`` cannot mean one second past
    # the epoch and ``False`` an already-expired grant.
    _require(isinstance(value, (int, float)) and not isinstance(value, bool)
             and math.isfinite(value) and value >= 0, "invalid-time",
             f"{name} must be a finite non-negative number of epoch seconds")
    return float(value)


def helper_route(binding: Mapping) -> str | None:
    """The helper route a parent binding names in ``delegate_to``.

    ``None`` when the binding declares no ``delegate_to``: that parent may not
    delegate at all, however many helpers it would like.
    """

    route = binding.get("delegate_to")
    return route if _nonempty(route) else None


@dataclass(frozen=True)
class ParentGrant:
    """The bounded grant one parent worker delegates helpers under.

    ``helper_route`` is the route the parent binding names in ``delegate_to`` —
    the default every helper uses.  ``approved_routes`` is the exact set of
    *other* routes the grant permits an escalated helper to name; a route
    outside it is refused however good the reason.  ``scope`` is the exact set
    of repository paths the parent grant covers; a helper's allowed paths must
    stay inside it.
    """

    parent_id: str
    root_id: str
    session: str
    route: str
    helper_route: str | None
    scope: tuple[str, ...]
    expires_at: float
    approved_routes: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        _require(_nonempty(self.parent_id), "invalid-grant", "parent_id is required")
        _require(_nonempty(self.root_id), "invalid-grant", "root_id is required")
        _require(_nonempty(self.session), "invalid-grant", "session is required")
        _require(_nonempty(self.route), "invalid-grant", "route is required")
        if self.helper_route is not None:
            _require(_nonempty(self.helper_route), "invalid-grant",
                     "helper_route is empty; use None to refuse delegation")
        object.__setattr__(self, "expires_at", _moment(self.expires_at, "expires_at"))
        object.__setattr__(self, "scope", tuple(self.scope))
        object.__setattr__(self, "approved_routes", tuple(self.approved_routes))
        for route in self.approved_routes:
            _require(_nonempty(route), "invalid-grant",
                     "approved_routes entries must be non-empty route names")

    @property
    def is_root(self) -> bool:
        """True only for the root worker: a helper may not delegate further."""

        return self.parent_id == self.root_id

    def expired(self, now: float) -> bool:
        """True once ``now`` has reached the parent grant's expiry."""

        return _moment(now, "now") >= self.expires_at

    def approves(self, route: str) -> bool:
        """True when the grant lets a helper run on ``route``.

        The declared helper route is always approved; every other route must be
        named in ``approved_routes``, so an escalation can never reach a route
        the grant never granted.
        """

        return route == self.helper_route or route in self.approved_routes

    @classmethod
    def from_binding(cls, binding: Mapping, *, parent_id: str, root_id: str,
                     session: str, scope: Sequence[str], expires_at: float,
                     approved_routes: Sequence[str] = ()) -> "ParentGrant":
        """Resolve one parent binding (``role`` + ``delegate_to``) into a grant.

        ``approved_routes`` names the routes the grant permits a helper to
        escalate to; when the caller supplies none, the binding's own
        ``approved_routes`` (as the dispatcher resolved the permit) is used.
        """

        return cls(parent_id=parent_id, root_id=root_id, session=session,
                   route=binding.get("role") or "", helper_route=helper_route(binding),
                   scope=tuple(scope), expires_at=expires_at,
                   approved_routes=tuple(approved_routes
                                         or binding.get("approved_routes") or ()))


@dataclass(frozen=True)
class HelperHost:
    """The host's advertised ability to start OMP task children for one binding.

    A host that does not evidence ``supports_helpers`` starts nothing: a missing
    capability is a refusal, never a silent downgrade to running helpers inline.
    """

    host_id: str
    supports_helpers: bool
    detail: str = ""


@dataclass(frozen=True)
class HelperRequest:
    """One scoped helper outcome requested within a single OMP task call.

    ``route`` empty means the parent grant's ``helper_route``.  ``reason`` is
    required when ``route`` names a different route, so an escalated helper
    (``X`` for a specific hard problem) always carries why.
    """

    name: str
    outcome: str
    route: str = ""
    reason: str = ""
    allowed_paths: tuple[str, ...] = ()
    excluded_paths: tuple[str, ...] = ()
    proof: tuple[str, ...] = ()
    generation: int = 1

    def __post_init__(self) -> None:
        _require(_nonempty(self.name), "invalid-helper", "name is required")
        _require(_nonempty(self.outcome), "invalid-helper", "outcome is required")
        object.__setattr__(self, "allowed_paths", tuple(self.allowed_paths))
        object.__setattr__(self, "excluded_paths", tuple(self.excluded_paths))
        object.__setattr__(self, "proof", tuple(self.proof))
        _require(isinstance(self.generation, int) and not isinstance(self.generation, bool)
                 and self.generation >= 1, "invalid-helper",
                 "generation must be a positive integer")


@dataclass(frozen=True)
class HelperLaunch:
    """The one immutable launch record for one helper attempt.

    ``evidence_only`` is always True: the record has no field that could let a
    helper submit, merge or record a verdict.  ``tool_call_id`` is shared by
    every sibling spawned in the same OMP ``task`` call; ``slot`` distinguishes
    them.
    """

    launch_id: str
    parent_id: str
    root_id: str
    session: str
    tool_call_id: str
    slot: int
    name: str
    route: str
    requested_route: str
    reason: str
    brief_sha256: str
    allowed_paths: tuple[str, ...]
    capacity_key: str
    generation: int
    evidence_only: bool = True

    def __post_init__(self) -> None:
        object.__setattr__(self, "allowed_paths", tuple(self.allowed_paths))

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Mapping) -> "HelperLaunch":
        known = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in data.items() if k in known})


def launch_id_for(parent_id: str, tool_call_id: str, slot: int) -> str:
    """The stable identity of one helper attempt within one task call."""

    blob = json.dumps([parent_id, tool_call_id, slot], separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


# --------------------------------------------------------------------------- #
# Durable store: one immutable helper intent per slot, linked to its parent.
# --------------------------------------------------------------------------- #

#: The enduring lock file that serializes this store's publish and rollback.
#: One critical section spans the store-conflict check, the capacity charge and
#: the intent write, so two overlapping calls on one task call can never
#: interleave and roll back a sibling the other call already returned. The lock
#: is a fixed sibling of the intents, never an intent file itself.
_HELPER_LOCK = ".delegate.lock"


@contextmanager
def _lock(path: Path):
    """Hold an exclusive advisory lock on an enduring sibling lock file.

    The lock file is opened ``O_NOFOLLOW`` and verified a single-link regular
    file, so an aliased or non-regular file is refused rather than locked; the
    intent files are created atomically and are never locked themselves.
    """
    fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        info = os.fstat(fd)
        if info.st_nlink != 1 or not stat.S_ISREG(info.st_mode):
            raise HelperError("helper-store-lock-unusable: aliased or non-regular lock file")
        fcntl.flock(fd, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)
    finally:
        os.close(fd)


def _write_once(path: Path, payload: dict) -> bool:
    """Create ``path`` exclusively with ``payload``; ``False`` if it existed.

    The bytes are fsynced before the caller proceeds, so a helper intent can
    never be lost to a crash after the effect it authorizes — the record is the
    only thing that links a child back to its parent.
    """

    blob = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return False
    try:
        os.write(fd, blob.encode("utf-8"))
        os.fsync(fd)
    finally:
        os.close(fd)
    return True


def _read_json(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text())
    except FileNotFoundError:
        return None


class HelperStore:
    """A private, append-only directory of helper launch intents.

    One file per attempt, named by its :func:`launch_id_for` identity, so the
    parent-child edges and the same-call sibling set can always be rebuilt from
    the record — even after the parent or a helper is gone.
    """

    def __init__(self, root: Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def lock_path(self) -> Path:
        """The enduring lock file this store's publish and rollback serialize on."""
        return self.root / _HELPER_LOCK

    def _path(self, launch_id: str) -> Path:
        _require(_nonempty(launch_id)
                 and _SAFE_LAUNCH_ID.fullmatch(launch_id) is not None
                 and ".." not in launch_id, "invalid-launch-id",
                 f"launch id {launch_id!r} must be a path-safe token")
        path = self.root / f"{launch_id}.json"
        _require(os.path.realpath(path.parent) == os.path.realpath(self.root),
                 "invalid-launch-id",
                 f"launch id {launch_id!r} escapes the store root")
        return path

    def record(self, launch: HelperLaunch) -> HelperLaunch:
        """Persist the intent, idempotently.

        A repeated identical request (a lost reply) returns the recorded intent;
        a request that differs in any field is refused as a conflict, so one
        attempt is never described two ways.
        """

        path = self._path(launch.launch_id)
        if not _write_once(path, launch.to_dict()):
            if HelperLaunch.from_dict(_read_json(path)) != launch:
                raise HelperError("conflicting helper launch")
        return launch

    def read(self, launch_id: str) -> HelperLaunch | None:
        raw = _read_json(self._path(launch_id))
        return HelperLaunch.from_dict(raw) if raw is not None else None

    def _all(self) -> tuple[HelperLaunch, ...]:
        launches = []
        for path in sorted(self.root.glob("*.json")):
            raw = _read_json(path)
            if raw is not None:
                launches.append(HelperLaunch.from_dict(raw))
        return tuple(launches)

    def children(self, parent_id: str) -> tuple[HelperLaunch, ...]:
        """Every helper launch linked to ``parent_id``, in call and slot order."""

        return tuple(sorted((l for l in self._all() if l.parent_id == parent_id),
                            key=lambda l: (l.tool_call_id, l.slot)))

    def siblings(self, tool_call_id: str) -> tuple[HelperLaunch, ...]:
        """Every helper spawned by one OMP task call, in slot order."""

        return tuple(sorted((l for l in self._all() if l.tool_call_id == tool_call_id),
                            key=lambda l: l.slot))


# --------------------------------------------------------------------------- #
# The launcher: resolve the grant, render the scoped brief, charge the slot.
# --------------------------------------------------------------------------- #

class HelperLauncher:
    """Choose, scope and charge the helpers one parent grant may start.

    ``limits`` is the shared :class:`ProviderLimits` pool the parent's own
    launches are charged against, so helpers and the parent draw the last slot
    from one store.  ``brief`` supplies the fixed renderer inputs (role/lane
    text, repository, base, branch, creator, reply destination); each request
    overrides only its outcome, allowed paths, proof and reply destination.
    """

    def __init__(self, *, store: HelperStore, limits: ProviderLimits,
                 grant: ParentGrant, host: HelperHost, brief: Mapping,
                 clock=time.time):
        self._store = store
        self._limits = limits
        self._grant = grant
        self._host = host
        self._brief = dict(brief)
        self._clock = clock

    # ----- reads ---------------------------------------------------------

    @property
    def store(self) -> HelperStore:
        return self._store

    @property
    def limits(self) -> ProviderLimits:
        return self._limits

    # ----- planning ------------------------------------------------------

    def _resolve_route(self, request: HelperRequest) -> str:
        default = self._grant.helper_route
        if not _nonempty(request.route):
            return default
        if request.route == default:
            return default
        _require(self._grant.approves(request.route), "helper-route-not-approved",
                 f"route {request.route!r} is not among the routes the grant for "
                 f"{self._grant.parent_id!r} approves "
                 f"({', '.join(self._grant.approved_routes) or 'none'})")
        _require(_nonempty(request.reason), "helper-route-justification-required",
                 f"route {request.route!r} is not the helper route {default!r}; "
                 "record a reason")
        return request.route

    def _check_scope(self, request: HelperRequest) -> None:
        scope = set(self._grant.scope)
        outside = [path for path in request.allowed_paths if path not in scope]
        _require(not outside, "scope-exceeds-grant",
                 f"helper paths outside the parent grant: {', '.join(outside)}")

    def _render(self, request: HelperRequest) -> WorkerBrief:
        # The parent's own exclusions are never dropped: the helper's brief
        # carries the union, so a scoped child can only ever be narrower than
        # the grant it was delegated under.
        excluded = tuple(dict.fromkeys(
            (*self._brief.get("excluded_paths", ()), *request.excluded_paths)))
        return render_brief(
            **{**self._brief,
               "outcome": request.outcome,
               "proof": request.proof or self._brief.get("proof", ()),
               "allowed_paths": request.allowed_paths,
               "excluded_paths": excluded,
               "helper_policy": HELPER_POLICY})

    def _capacity(self, request: HelperRequest) -> LimitRequest:
        return LimitRequest(operation_id=self._grant.root_id, attempt_id=request.name,
                            generation=request.generation)

    @staticmethod
    def _capacity_of(launch: HelperLaunch) -> LimitRequest:
        return LimitRequest(operation_id=launch.root_id, attempt_id=launch.name,
                            generation=launch.generation)

    def _rollback(self, launches: Sequence[HelperLaunch], *, now: float) -> None:
        """Release every slot this call charged, so a refusal leaks none."""

        for launch in launches:
            self._limits.confirm_stopped(self._capacity_of(launch), now=now)

    # ----- the launch ----------------------------------------------------

    def delegate(self, requests: Sequence[HelperRequest], *,
                 tool_call: str) -> tuple[HelperLaunch, ...]:
        """Bind one OMP task call's helpers, charging the shared parent grant.

        Refuses before any effect when the parent grant has lapsed
        (``parent-expired``), when the granter is itself a helper
        (``recursive-grant-refused``), when the parent binding names no helper
        route (``delegation-not-permitted``), when the host does not evidence
        helper starts (``host-capability-missing``), when a non-default route is
        not among the routes the grant approves (``helper-route-not-approved``)
        or carries no reason (``helper-route-justification-required``), when two
        helpers in one call share one capacity identity
        (``duplicate-helper-identity``), when a helper's paths leave the parent
        grant (``scope-exceeds-grant``), when the pool has no free slot
        (``capacity-full``), when a helper identity is already recorded with
        different content (``conflicting-launch``) or when a distinct launch id
        lands on a live capacity key (``capacity-key-reused``).  A call is
        atomic: if any helper cannot be charged or recorded, the slots already
        charged in this call are released, so no slot outlives the refusal.
        """

        now = self._clock()
        _require(not self._grant.expired(now), "parent-expired",
                 f"parent grant for {self._grant.parent_id!r} has lapsed")
        _require(self._grant.is_root, "recursive-grant-refused",
                 f"{self._grant.parent_id!r} is a helper; helpers may not delegate")
        _require(self._grant.helper_route is not None, "delegation-not-permitted",
                 f"route {self._grant.route!r} names no helper; it may not delegate")
        _require(self._host.supports_helpers, "host-capability-missing",
                 self._host.detail or f"host {self._host.host_id!r} cannot start helpers")
        _require(_nonempty(tool_call), "invalid-helper", "tool_call is required")
        requests = tuple(requests)
        _require(bool(requests), "invalid-helper", "a task call has no helpers")

        planned = []
        identities = set()
        for slot, request in enumerate(requests):
            route = self._resolve_route(request)
            self._check_scope(request)
            # One capacity key is `{root}/{name}/{generation}`: two siblings that
            # share it would silently share one slot, so the call is refused
            # before anything is charged.
            identity = (request.name, request.generation)
            _require(identity not in identities, "duplicate-helper-identity",
                     f"two helpers in one call share the capacity identity "
                     f"{self._capacity(request).key!r}; give each a distinct name")
            identities.add(identity)
            planned.append((slot, request, route, self._render(request)))

        launches = []
        for slot, request, route, brief in planned:
            launches.append(HelperLaunch(
                launch_id=launch_id_for(self._grant.parent_id, tool_call, slot),
                parent_id=self._grant.parent_id, root_id=self._grant.root_id,
                session=self._grant.session, tool_call_id=tool_call, slot=slot,
                name=request.name, route=route, requested_route=request.route,
                reason=request.reason, brief_sha256=brief.sha256,
                allowed_paths=request.allowed_paths,
                capacity_key=self._capacity(request).key,
                generation=request.generation))

        # One critical section per store: the store-conflict check, the charge
        # and the record must be atomic, or two overlapping calls on one task
        # call can publish half of a sibling set and roll back a launch the
        # other call already returned. The lock is a fixed sibling file in the
        # store root, so every writer of this directory serializes here.
        with _lock(self._store.lock_path()):
            # Refuse a store conflict before any slot is charged: an
            # already-recorded launch that differs in content is a different
            # attempt reusing one identity, and charging it first would leak a
            # slot this call never completes.
            for launch in launches:
                recorded = self._store.read(launch.launch_id)
                _require(recorded is None or recorded == launch, "conflicting-launch",
                         f"helper launch {launch.launch_id!r} is already recorded "
                         "with different content")

            charged = []
            try:
                for launch in launches:
                    admission = self._limits.admit(self._capacity_of(launch), now=now)
                    if not admission.reused:
                        charged.append(launch)
                        continue
                    # A reused admission is this attempt's own lost-reply replay
                    # and nothing else. A distinct launch id that lands on a live
                    # capacity key would share another helper's slot, so it is
                    # refused and every slot this call charged is released.
                    _require(self._store.read(launch.launch_id) is not None,
                             "capacity-key-reused",
                             f"capacity key {admission.key!r} is already held by another "
                             f"helper; {launch.launch_id!r} cannot share it")
            except (LimitError, HelperError) as error:
                self._rollback(charged, now=now)
                raise HelperError(str(error)) from error

            try:
                for launch in launches:
                    self._store.record(launch)
            except Exception as error:
                # The store names the start; a failed write releases every slot
                # this call charged, so a refusal leaves no orphan behind.
                self._rollback(charged, now=now)
                raise HelperError(str(error)) from error
        return tuple(launches)

    # ----- release -------------------------------------------------------

    def stop(self, launch: HelperLaunch, *, now: float) -> None:
        """Record a stop request for a helper; the slot is released on readback."""

        self._limits.request_stop(self._request(launch), now=now)

    def release(self, launch: HelperLaunch, *, now: float) -> bool:
        """Free a helper's slot after a provider readback; true exactly once."""

        return self._limits.confirm_stopped(self._request(launch), now=now).released

    def orphans(self) -> tuple[str, ...]:
        """Owned helpers whose stop is requested but not confirmed."""

        return self._limits.orphans()

    @staticmethod
    def _request(launch: HelperLaunch) -> LimitRequest:
        return LimitRequest(operation_id=launch.root_id, attempt_id=launch.name,
                            generation=launch.generation)
