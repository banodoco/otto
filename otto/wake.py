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
  host and no code path stops one "on the way out". A workspace may declare
  ``[runtime].warm_minutes``: :class:`WarmWindow` is then the one comparison
  that withholds that stop while an idle host is still inside the declared
  window, so the next wake reuses it. The window is read through the one
  configuration loader (``otto/config.py``, never a second one), it never
  chooses a host, and a workspace that declares nothing keeps today's
  behaviour exactly.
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
import re
import sys
import tempfile
import time
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Protocol, Sequence

from .packs.boards import boards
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
    "JOB_ABSENT",
    "JOB_RUNNING",
    "JOB_STATES",
    "JOB_UNKNOWN",
    "LEASE_FIELDS",
    "NEXT_MOVER",
    "PROMPT_LIMIT_BYTES",
    "ROUTE_FIELDS",
    "SCHEMA",
    "UNRESOLVED_DRIVER_CODES",
    "BoardTailEntry",
    "DeclaredHooks",
    "DurableAck",
    "ExclusiveOwnership",
    "HookContext",
    "InstanceStopper",
    "JobObservation",
    "LaunchOnWake",
    "Lease",
    "LeaseStore",
    "TriggerComment",
    "TurnOneBrief",
    "UnobservedJobs",
    "Wake",
    "WakeRefused",
    "WakeRequest",
    "WakeRoute",
    "WakeSeam",
    "WakeTarget",
    "WakeUnresolved",
    "WarmWindow",
    "acknowledge_checkpoint",
    "add_arguments",
    "board_tail",
    "health_from_observations",
    "load_ec2_task_driver",
    "ownership_from_driver",
    "plan_acquire",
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
        than the lease is refused outright. The rule lives in
        :func:`plan_acquire`, so this store and the durable Git coordination
        ref (:mod:`otto.coordination`) share one home.
        """
        with self._locked():
            return self._write(plan_acquire(
                self.read(), role=role, session=session, account=account, wake_id=wake_id,
                now=now, ttl_seconds=ttl_seconds, wake_generation=wake_generation,
                predecessor_health=predecessor_health, predecessor=predecessor))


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


def plan_acquire(current: "Lease | None", *, role: str, session: str, account: str,
                 wake_id: str, now: float, ttl_seconds: float = DEFAULT_TTL_SECONDS,
                 wake_generation: int = 1, predecessor_health: Any = None,
                 predecessor: str = "") -> Lease:
    """The one lease-acquire rule: what the store holds after this join.

    ``current`` is the store's record for the role, or ``None``. Shared by
    :class:`LeaseStore` (one file per role) and the durable Git coordination ref
    (:mod:`otto.coordination`), so the generation fence and the takeover gate
    have a single home. Validates its inputs and refuses with
    :class:`WakeRefused`; it never writes anything.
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
    if current is None:
        return Lease(role=role, session=session, account=account, generation=1,
                     wake_generation=wake_generation, wake_id=wake_id,
                     acquired_at=now, ttl_seconds=ttl_seconds, predecessor=predecessor)
    if wake_generation < current.wake_generation:
        raise WakeRefused(
            f"wake generation {wake_generation} is already superseded by "
            f"{current.wake_generation} on role {current.role!r}")
    if current.session == session:
        if current.role != role or current.account != account:
            raise WakeRefused(
                f"session {session!r} holds role {current.role!r} on account "
                f"{current.account!r}; it is not {role!r} on {account!r}")
        return replace(current, wake_id=wake_id, wake_generation=wake_generation,
                       acquired_at=now, ttl_seconds=ttl_seconds, released_at=None)
    if not current.live(now):
        return _leased_takeover(current, role, session, account, wake_id, wake_generation,
                                now, ttl_seconds)
    verdict = _rt1_verdict(predecessor_health)
    if not verdict.may_terminate:
        raise WakeRefused(
            f"role {current.role!r} is held by {current.session!r} until "
            f"{current.expires_at:.0f}, and RT-1 reports {verdict.state.value!r} "
            f"({verdict.reason}); its verdict does not authorise a takeover")
    return _leased_takeover(current, role, session, account, wake_id, wake_generation,
                            now, ttl_seconds)


def _leased_takeover(current: Lease, role: str, session: str, account: str,
                     wake_id: str, wake_generation: int, now: float,
                     ttl_seconds: float) -> Lease:
    return Lease(role=role, session=session, account=account,
                 generation=current.generation + 1, wake_generation=wake_generation,
                 wake_id=wake_id, acquired_at=now, ttl_seconds=ttl_seconds,
                 predecessor=current.session)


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


#: The signed target an invalidation names is an exact REST path of the form
#: ``/repos/{owner}/{name}[/...]``. The repository is the first two segments;
#: the rest binds an issue (``/issues/{N}`` or ``/issues/{N}/comments``) or a
#: comment (``/issues/comments/{id}``). Anything else -- a path that names no
#: repository, an empty, ``.`` or ``..`` segment, a query string or a fragment --
#: is refused rather than trusted.
@dataclass(frozen=True)
class WakeTarget:
    """The repository, issue and comment a signed target names.

    ``issue`` and ``comment_id`` are ``None`` when the target does not name one
    (a bare repository, or a clean subpath this seam does not bind), so a bind
    holds a request to exactly what the signature proves and never invents the
    rest.
    """

    repository: str
    issue: int | None = None
    comment_id: int | None = None


def _target_number(rest: list[str], text: str) -> int:
    if len(rest) != 1 or not rest[0].isdigit() or int(rest[0]) < 1:
        raise WakeRefused(f"the wake envelope names an unknown target: {text!r}")
    return int(rest[0])


def _parse_target(endpoint: Any) -> WakeTarget:
    """Parse the signed target, or refuse anything a request cannot be bound to.

    The path must be a clean ``/repos/{owner}/{name}[/...]`` REST path: no query
    string, no fragment, and no empty, ``.`` or ``..`` segment. ``..`` in
    particular is refused because ``/repos/o/n/../evil/...`` would otherwise
    resolve its repository by prefix and smuggle a second path past the bind.
    """
    text = _text(endpoint, "endpoint")
    if "?" in text or "#" in text:
        raise WakeRefused(
            f"the wake envelope names a target with a query or fragment: {text!r}")
    segments = text.split("/")
    if segments[0] != "" or segments[1:2] != ["repos"] or len(segments) < 4:
        raise WakeRefused(f"the wake envelope names no repository target: {text!r}")
    for segment in segments[2:]:
        if segment in ("", ".", ".."):
            raise WakeRefused(
                f"the wake envelope names a target with an empty or traversal "
                f"segment: {text!r}")
    rest = segments[4:]
    issue: int | None = None
    comment_id: int | None = None
    if rest[:1] == ["issues"]:
        if rest[1:2] == ["comments"]:
            comment_id = _target_number(rest[2:], text)
        elif rest[1:2] and rest[1].isdigit():
            issue = int(rest[1])
            tail = rest[2:]
            if tail == ["comments"]:
                pass
            elif tail[:1] == ["comments"]:
                comment_id = _target_number(tail[1:], text)
            elif tail:
                raise WakeRefused(f"the wake envelope names an unknown target: {text!r}")
        else:
            raise WakeRefused(f"the wake envelope names an unknown target: {text!r}")
    return WakeTarget(repository=f"{segments[2]}/{segments[3]}", issue=issue,
                      comment_id=comment_id)


#: The issue a comment's HTML URL names, so a signed ``/issues/{N}`` can be
#: confirmed against the comment actually read (``.../issues/{N}#issuecomment-...``).
_URL_ISSUE = re.compile(r"/issues/(?P<issue>[0-9]+)(?:[#/?]|$)")


def _issue_of(url: Any) -> int | None:
    match = _URL_ISSUE.search(str(url or ""))
    return int(match.group("issue")) if match else None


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


@dataclass(frozen=True)
class WarmWindow:
    """The workspace's declared reuse window for an idle host (WR-9).

    One declaration -- ``[runtime].warm_minutes``, read by the one loader in
    ``otto/config.py`` -- and one comparison, which is the whole of the
    decision: a host whose last activity is still inside the window is left
    running so the next wake reuses it, and a host whose window has elapsed
    stops through the path that already exists.

    ``None`` is a workspace that declared nothing. It never covers a host, so a
    caller that passes no declared window keeps today's behaviour exactly: the
    stop is issued. A negative window is refused rather than read, so no
    declaration can run backwards.
    """

    minutes: float | None = None

    def __post_init__(self) -> None:
        if self.minutes is None:
            return
        if _number(self.minutes, "warm_minutes") < 0:
            raise WakeRefused("a warm window cannot be negative")

    @property
    def seconds(self) -> float:
        """The window in seconds; a workspace that declared none has none."""

        return 0.0 if self.minutes is None else self.minutes * 60.0

    def covers(self, *, idle_since: float, now: float) -> bool:
        """True while an idle host is still inside the declared window.

        ``idle_since`` is the instant the host was last handed work -- the wake
        that took its lease, or that lease's last renewal -- so the window runs
        from the last wake the host served. Total over its inputs: nothing
        declared is never inside, so the caller stops.
        """

        if self.minutes is None:
            return False
        return _number(now, "now") - _number(idle_since, "idle_since") < self.seconds


def stop_owned_instance(*, driver: Any, lease_store: LeaseStore, lease: Lease, ack: Any,
                        ownership: ExclusiveOwnership, reason: str,
                        now: float, warm: WarmWindow | None = None) -> dict[str, Any]:
    """Stop the one host this wake owns. The seam's only effect.

    Ordered gates, all of which must pass: the lease is still current and live
    (a superseded or expired generation never acts), the acknowledgement is a
    durable SR-2 checkpoint, and the ownership is exclusive and not shared or
    reassigned. The driver is then asked to stop exactly the resource its own
    record names, so an identity the caller got wrong refuses there too. A
    caller that never reaches this function never stops a host.

    A workspace that declared ``[runtime].warm_minutes`` passes that window as
    ``warm``. The gates run first and unchanged, and the window then decides
    only *whether* the stop is issued for the idle host this caller already
    owns: inside the window the driver is not touched at all and the host is
    left warm for the next wake to reuse, and at or past the window the stop
    above runs. The window never names a host, never widens what may be acted
    on, and -- in the ``None`` a workspace that declared nothing passes -- is
    no window at all, so that caller keeps today's behaviour exactly.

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
    if warm is not None and warm.covers(idle_since=lease.acquired_at, now=now):
        return {"kept_warm": True, "operation_id": ownership.operation_id,
                "instance_id": ownership.instance_id,
                "warm_until": lease.acquired_at + warm.seconds}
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
    #: The role's reachability directory (Opus 5.5 invariant 3): the declared
    #: recipients a fresh session may message, drawn from structured rows.
    directory: tuple[Mapping[str, Any], ...] = ()
    #: Held ``STATUS``/``CLAIM`` check-ins, deduplicated by
    #: ``(repo, issue, comment_id)``, surfaced to the recipient on wake.
    held_check_ins: tuple[Mapping[str, Any], ...] = ()
    #: The Turn-1 inbox block (CL-3), the *same* text the brief's envelope layer
    #: carries, so what a session is woken with and what it then reads agree.
    inbox: str = ""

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
            "directory": [dict(entry) for entry in self.directory],
            "held_check_ins": [dict(entry) for entry in self.held_check_ins],
            "inbox": self.inbox,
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
        lines.append("--- turn-1 inbox ---")
        lines.append(self.inbox.rstrip("\n") if self.inbox
                     else "(no inbox rendered)")
        lines.append("--- who you can message ---")
        if self.directory:
            for recipient in self.directory:
                detail = (f"{recipient.get('role', '?')}  "
                          f"wake_owner {recipient.get('wake_owner') or 'relay'}  "
                          f"state {recipient.get('state') or 'UNKNOWN'}")
                board = recipient.get("board")
                lines.append(f"{detail}  {board}" if board else detail)
        else:
            lines.append("(no declared directory)")
        lines.append("--- held check-ins (deduped by repo, issue, comment_id) ---")
        if self.held_check_ins:
            for entry in self.held_check_ins:
                lines.append(
                    f"{entry.get('repo', '')}#{entry.get('issue', '')} "
                    f"comment {entry.get('comment_id', '-')} "
                    f"{entry.get('type') or entry.get('message_type') or 'STATUS'}")
        else:
            lines.append("(none held)")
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
                 journal_reader: Any = None, warm_minutes: float | None = None,
                 clock=time.time) -> None:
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
        #: The workspace's declared ``[runtime].warm_minutes``, resolved by the
        #: one configuration loader; absent, the window is empty and ``exit``
        #: stops the host exactly as it always has.
        self.warm = WarmWindow(warm_minutes)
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
        target = self._bind_envelope(event, request)

        trigger = read_trigger_comment(self.reader, repository=request.repository,
                                       comment_id=request.comment_id)
        self._bind_trigger_issue(target, request, trigger)
        check_trusted_sender(trigger, trusted_senders=self.trusted_senders)
        checkpoint = self._checkpoint_state(request.attempt_id)
        tail = self._tail(request)
        rendered = self._brief_render(request)
        layers = dict(rendered.get("layers") or {})
        directory = tuple(rendered.get("directory") or ())
        held_check_ins = tuple(rendered.get("held_check_ins") or ())
        inbox = str(rendered.get("inbox") or "")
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
            layers=layers, journal=journal,
            directory=directory, held_check_ins=held_check_ins, inbox=inbox)
        return Wake(lease=lease, trigger=trigger, brief=brief, event=event,
                    hooks=self.hooks.declared(), hook_results=hook_results)

    def renew(self, wake: Wake, *, now: float | None = None) -> Wake:
        return replace(wake, lease=self.leases.renew(wake.lease, now=self._now(now)))

    def release(self, wake: Wake, *, now: float | None = None) -> Lease:
        return self.leases.release(wake.lease, now=self._now(now))

    def exit(self, wake: Wake, *, ack: Any, ownership: ExclusiveOwnership, driver: Any,
             reason: str = "wake-role terminal exit", now: float | None = None) -> dict[str, Any]:
        """Stop the one owned instance through #502's driver, or keep it warm.

        The declared warm window is the only thing this seam reads into the
        stop: inside it the host is left running for the next wake to reuse and
        the driver is never touched, and at or past it the stop runs with every
        gate unchanged. A seam built without a declared window stops exactly as
        it did before.
        """
        return stop_owned_instance(driver=driver, lease_store=self.leases, lease=wake.lease,
                                   ack=ack, ownership=ownership, reason=reason,
                                   now=self._now(now), warm=self.warm)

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

    def _bind_envelope(self, event: dict[str, Any] | None,
                       request: WakeRequest) -> WakeTarget | None:
        """Bind a verified event to the dispatch it authorises, or refuse.

        A verified envelope proves *an* event was signed by a trusted sender;
        it does not prove the request the caller supplied is the one that
        event was issued for. The signed account, repository and comment must
        therefore match the request's -- and the signed issue too, whenever the
        request names one -- or a valid event for one dispatch could be
        replayed with a request naming another and a different trusted comment.
        Every one of these checks runs before any read and before the lease is
        joined, so a mismatch leaves the role unclaimed and the store unwritten.

        The target is returned so ``boot`` can confirm a signed issue the
        request did not name against the comment actually read (see
        :meth:`_bind_trigger_issue`) -- still before the lease is joined.

        No envelope is no binding: a caller that carried no signed
        invalidation is already treated as generation 1 by ``boot``.
        """
        if event is None:
            return None
        if event["account"] != request.account:
            raise WakeRefused(
                f"the wake envelope is signed for account {event['account']!r}, "
                f"not the request's {request.account!r}")
        target = _parse_target(event["endpoint"])
        if target.repository != request.repository:
            raise WakeRefused(
                f"the wake envelope names target {target.repository!r}, "
                f"not the request's {request.repository!r}")
        if target.comment_id is not None and target.comment_id != request.comment_id:
            raise WakeRefused(
                f"the wake envelope names comment {target.comment_id}, "
                f"not the request's {request.comment_id}")
        if target.issue is not None and request.root_issue and target.issue != request.root_issue:
            raise WakeRefused(
                f"the wake envelope names issue {target.issue}, "
                f"not the request's root issue {request.root_issue}")
        return target

    def _bind_trigger_issue(self, target: WakeTarget | None, request: WakeRequest,
                            trigger: TriggerComment) -> None:
        """Confirm a signed ``/issues/{N}`` against the comment actually read.

        Whatever ``root_issue`` the request carries, the fetched trigger
        comment's own URL must name the signed issue -- or the boot refuses,
        still before the lease is joined, so nothing is claimed. Confirming it
        even when ``root_issue`` already matches is what closes a cross-issue
        replay: a signed event for one issue must not dispatch a request that
        wakes on a comment belonging to another.
        """
        if target is None or target.issue is None:
            return
        issue = _issue_of(trigger.url)
        if issue is None:
            raise WakeRefused(
                f"the wake envelope names issue {target.issue}, but the triggering "
                f"comment names no issue to confirm it")
        if issue != target.issue:
            raise WakeRefused(
                f"the wake envelope names issue {target.issue}, but the triggering "
                f"comment is on issue {issue}")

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

    def _brief_render(self, request: WakeRequest) -> dict[str, Any]:
        """The workspace's ``render_brief`` result for this role, or ``{}``.

        The renderer is a whole replacement for the workspace's declaration:
        it is handed the request and returns a ``render_brief`` result. A
        renderer that refuses (``ok`` false) stops the boot rather than handing
        a fresh session a brief with no scope -- the seam's fail-closed rule.
        ``boot`` reads the four layers and the reachability rows (the role
        directory and the held check-ins) from the one result.
        """
        if self.renderer is None:
            return {}
        rendered = self.renderer(request)
        if not isinstance(rendered, Mapping):
            raise WakeRefused("the brief renderer returned no render_brief result")
        if not rendered.get("ok"):
            reasons = ", ".join(str(reason) for reason in rendered.get("reasons") or ())
            raise WakeRefused(f"the brief renderer refused: {reasons or 'no reason given'}")
        return dict(rendered)

    def _journal(self, request: WakeRequest) -> tuple[dict[str, Any], ...]:
        """The board's unresolved delivery-journal entries, as plain dicts.

        A reader is optional; when one is supplied its entries are normalised
        (a :class:`~otto.packs.boards.boards.JournalEntry` or a mapping) so the brief is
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

# --- WR-6: one board message launches a fresh session, headless -----------
#
# ``WakeSeam`` boots a role that is already on a host; this adapter is what
# puts one there. It is the ``watch_board_file`` adapter (``deliver_one`` /
# ``reconcile``) for one assignment route, and it owns no native session: the
# only session identity it names is the route's mailbox label, never an EC2
# instance id, so a role stays reachable across process, session and host
# lifetimes.
#
# Determinism is the point. The appointment id is derived from the exact
# message identity, so the fleet job id ``AwsEc2Backend`` derives from that
# appointment is the same on a replay and an ambiguous entry is settled by
# that id instead of being re-baselined into a second holder. The brief comes
# from an injected ``renderer`` -- exactly as ``WakeSeam`` takes one -- so this
# seam names no workspace, repository or operator path of its own.

#: A route's ``session`` is a mailbox label -- the name a board message
#: addresses -- and never one machine. An EC2 instance id is refused, because
#: binding a role to an instance is the pet host this card removes.
_INSTANCE_ID = re.compile(r"^i-[0-9a-f]{8,}$")

#: ``owner/repo#issue``: the one board a route's messages arrive on.
_BOARD_REF = re.compile(r"^(?P<repository>[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9_.-]+)"
                        r"#(?P<issue>[1-9][0-9]*)$")

#: What an observation of the fleet says about one job. ``unknown`` is a real
#: answer: a watcher that cannot see the running job must never start a second
#: holder, so it blocks and names the next mover instead.
JOB_RUNNING = "running"
JOB_ABSENT = "absent"
JOB_UNKNOWN = "unknown"
JOB_STATES = (JOB_RUNNING, JOB_ABSENT, JOB_UNKNOWN)

#: Who moves next whenever the watcher blocks. Named in every blocked receipt.
NEXT_MOVER = "the operator or the dispatcher reconciles the fleet job and retries"

#: Every field :func:`otto.runtime.schedules.derive_routes` puts on one route row:
#: (``board``, ``trusted``, ``wake``, ``wake_owner``, ``reports_to``), the static
#: ``host`` a same-host refusal reads, plus the immutable ``repo_id`` a Quick-chat
#: thread keys its identity by. A row carrying anything
#: else is refused rather than read, so a second declaration cannot be smuggled
#: in beside the first -- and a machine identity is not a route field at all.
ROUTE_FIELDS = frozenset({"source", "role", "run", "binding_id", "generation",
                          "session", "timezone", "recurrence", "due_minutes",
                          "check_in", "scope", "resource_policy",
                          "board", "host", "trusted", "wake", "wake_owner",
                          "reports_to", "repo_id", "session_aliases", "scheduled"})

_ROUTE_REQUIRED = ("role", "run", "binding_id", "generation", "session", "board")

#: The facts a brief's ``otto-schedule`` block always declares and a hand-built
#: route never does. Their presence marks a route whose canonical
#: ``**State:**`` lives in Git and can flip after the adapter is built, so a
#: launch cannot be confirmed without re-reading a projection.
_SCHEDULE_FIELDS = ("timezone", "recurrence", "due_minutes")


def _route_text(value: Any, name: str) -> str:
    if (not isinstance(value, str) or not value or value != value.strip()
            or not value.isprintable()):
        raise WakeRefused(f"a route's {name} must be one nonempty line")
    return value


def _launch_module() -> Any:
    """``otto.runtime.launch``, imported on use.

    A watcher that never launches (and a wheel without the fleet tree) still
    imports this seam; the launch module is reached only from a delivery.
    """
    from .runtime import launch as launch_runtime
    return launch_runtime


@dataclass(frozen=True)
class WakeRoute:
    """One running assignment's reachability, exactly as ``derive_routes`` emits it.

    A route is the mailbox (``session``), the trust set and the board of one
    ``binding_id``+``generation``, plus -- for a Quick-chat thread -- the
    immutable ``repo_id`` its identity is keyed by. It carries no account or
    credential and its ``session`` is never an instance id. A controller-owned
    route may additionally list ``session_aliases``: the EC2 instance ids of the
    machines that serve it, accepted as *addresses* of the same mailbox (an agent
    that writes ``to_session: i-...`` reaches the owning route). An alias is an
    inbound address only; it never identifies the route and never launches there.
    """

    role: str
    run: str
    binding_id: str
    generation: int
    session: str
    board: str
    trusted: tuple[str, ...] = ()
    wake: bool = True
    wake_owner: str = "relay"
    #: The repository's immutable numeric id, when the route names one. A
    #: Quick-chat thread resolves by ``(repo_id, issue)``, so ``#12`` in one
    #: repository can never bind to ``#12`` in another; a role route that names
    #: none is not a Quick-chat thread.
    repo_id: int | None = None
    #: EC2 instance ids that also address this route's mailbox. Never the
    #: route's identity (``identity`` ignores them) and never a wildcard: an id
    #: not listed here matches no route.
    session_aliases: tuple[str, ...] = ()
    #: ``True`` when the row was projected from a brief's ``otto-schedule`` block
    #: (the derivation always declares the schedule facts). A scheduled route's
    #: eligibility is the brief's canonical ``**State:**``, which can flip after
    #: construction, so a launch without an injected projection fails closed
    #: rather than assuming the brief still runs.
    scheduled: bool = False

    def __post_init__(self) -> None:
        for name in ("role", "run", "binding_id", "session"):
            _route_text(getattr(self, name), name)
        if _INSTANCE_ID.match(self.session):
            raise WakeRefused("a route's session is a mailbox label, never the "
                              f"instance id {self.session!r}")
        aliases = self.session_aliases
        if isinstance(aliases, (str, bytes)) or not isinstance(aliases, (list, tuple)):
            raise WakeRefused("a route's session_aliases must be a list of instance ids")
        aliases = tuple(aliases)
        if not isinstance(self.scheduled, bool):
            raise WakeRefused("a route's scheduled flag must be true or false")
        for alias in aliases:
            if not isinstance(alias, str) or not _INSTANCE_ID.match(alias):
                raise WakeRefused(f"a route's session alias must be an EC2 instance id, not {alias!r}")
        if len(set(aliases)) != len(aliases):
            raise WakeRefused("a route's session_aliases must not repeat an instance id")
        object.__setattr__(self, "session_aliases", aliases)
        if type(self.generation) is not int or self.generation < 1:
            raise WakeRefused("a route's generation must be an integer >= 1")
        if not isinstance(self.wake, bool):
            raise WakeRefused("a route's wake must be true or false")
        if self.wake_owner not in ("relay", "controller", "manual"):
            raise WakeRefused("a route's wake_owner must be 'relay', 'controller' or 'manual'")
        if self.wake_owner == "manual" and self.wake:
            # A manual owner is a human's act; nothing may derive an automatic
            # wake for it, so the contradiction fails closed rather than waking.
            raise WakeRefused("a manual wake owner is never an automatic wake; "
                              "declare wake = false")
        if not isinstance(self.board, str) or not _BOARD_REF.match(self.board):
            raise WakeRefused(f"a route's board must read owner/repo#issue, not {self.board!r}")
        if self.repo_id is not None and (type(self.repo_id) is not int or self.repo_id < 1):
            raise WakeRefused("a route's repo_id must be a positive integer")
        trusted = tuple(_route_text(login, "trusted login")
                        for login in (self.trusted or ()))
        if self.wake and not trusted:
            # The same rule the wake seam applies to its own allowlist: an
            # empty trust set is not a permit, so a message from anyone could
            # start a holder.
            raise WakeRefused("a wake-eligible route needs at least one trusted author; "
                              "an empty allowlist is not a permit")
        object.__setattr__(self, "trusted", trusted)

    @classmethod
    def from_route(cls, route: Mapping[str, Any]) -> "WakeRoute":
        """One ``derive_routes`` row, validated. Anything else refuses."""
        if not isinstance(route, Mapping):
            raise WakeRefused("a route must be a mapping")
        unknown = sorted(str(field) for field in set(route) - ROUTE_FIELDS)
        if unknown:
            raise WakeRefused("a route carries no field this adapter reads: "
                              + ", ".join(unknown))
        missing = [name for name in _ROUTE_REQUIRED if name not in route]
        if missing:
            raise WakeRefused("a route is missing " + ", ".join(missing))
        scheduled = route.get("scheduled")
        if scheduled is None:
            scheduled = any(field_name in route for field_name in _SCHEDULE_FIELDS)
        return cls(role=route["role"], run=route["run"], binding_id=route["binding_id"],
                   generation=route["generation"], session=route["session"],
                   board=route["board"], trusted=tuple(route.get("trusted") or ()),
                   wake=route.get("wake", True),
                   wake_owner=str(route.get("wake_owner") or "relay"),
                   repo_id=route.get("repo_id"),
                   session_aliases=route.get("session_aliases") or (),
                   scheduled=scheduled)

    @property
    def repository(self) -> str:
        return _BOARD_REF.match(self.board).group("repository")

    @property
    def issue(self) -> int:
        return int(_BOARD_REF.match(self.board).group("issue"))

    @property
    def target(self) -> str:
        """The launch target. One assignment is one custody slot, so the slot is
        keyed by ``binding_id`` and never by a machine."""
        return self.binding_id

    @property
    def identity(self) -> tuple[str, int, str]:
        return (self.binding_id, self.generation, self.session)

    @property
    def addresses(self) -> tuple[str, ...]:
        """Every ``to_session`` / ``from_session`` value that names this route."""
        return (self.session, *self.session_aliases)

    def to_dict(self) -> dict[str, Any]:
        row = {"role": self.role, "run": self.run, "binding_id": self.binding_id,
               "generation": self.generation, "session": self.session,
               "board": self.board, "trusted": list(self.trusted),
               "wake": self.wake, "repo_id": self.repo_id}
        if self.session_aliases:
            row["session_aliases"] = list(self.session_aliases)
        if self.scheduled:
            row["scheduled"] = self.scheduled
        return row


class JobObservation(Protocol):
    """What the watcher may ask the fleet. Injected, never guessed."""

    def running_job(self, route: WakeRoute) -> str | None:
        """The job id holding this route's slot now, ``None`` if unheld, or
        :data:`JOB_UNKNOWN` when the state cannot be observed."""

    def job_state(self, job_id: str) -> str:
        """One job's observed state: running, absent or unknown."""


class UnobservedJobs:
    """The honest default with no fleet observation: nothing may be launched.

    A watcher that cannot see whether a job already runs must never start a
    second holder, so both answers are ``unknown`` and the route blocks with a
    named next mover rather than beginning work.
    """

    def running_job(self, route: WakeRoute) -> str:
        return JOB_UNKNOWN

    def job_state(self, job_id: str) -> str:
        return JOB_UNKNOWN


class LaunchOnWake:
    """WR-6: one eligible board message launches one fresh session, or queues to the running one.

    The adapter implements the ``watch_board_file`` contract for one route.
    ``deliver_one`` admits one logical message at a time -- boards' own rule,
    so a partial batch can never lend one message's receipt to another -- and
    ``reconcile`` settles an ambiguous entry by its deterministic job id.
    ``watch`` runs one durable poll whose only session identity is the route's
    mailbox label.

    The brief is rendered by an injected ``renderer`` (a ``render_brief``
    result for this role), exactly as :class:`WakeSeam` takes one, so this seam
    names no workspace, repository or operator path of its own.
    """

    def __init__(self, *, route: WakeRoute | Mapping[str, Any], workspace: Path | str,
                 renderer: Any, jobs: JobObservation | None = None, backend: Any = None,
                 routes: Any = None, state_dir: Path | str | None = None,
                 ttl_seconds: int | None = None, clock=time.time) -> None:
        self.route = route if isinstance(route, WakeRoute) else WakeRoute.from_route(route)
        self.workspace = Path(workspace).expanduser().resolve()
        if not callable(renderer):
            raise WakeRefused("a launch-on-wake adapter needs a brief renderer")
        if state_dir is None:
            raise WakeRefused("a launch-on-wake adapter needs a durable state directory")
        self.renderer = renderer
        self.jobs = jobs or UnobservedJobs()
        self.state_dir = Path(state_dir).expanduser().resolve()
        #: Optional: a fresh ``derive_routes`` projection, re-read before every
        #: launch so a route paused mid-batch launches nothing.
        self.routes = routes
        self._backend = backend
        launch = _launch_module()
        self.ttl_seconds = _number(
            launch.DEFAULT_TTL_SECONDS if ttl_seconds is None else ttl_seconds, "ttl_seconds")
        if self.ttl_seconds <= 0:
            raise WakeRefused("an appointment needs a positive TTL")
        self.clock = clock

    # -- identity ---------------------------------------------------------
    def launch_key(self, logical_id: Any, digest: Any) -> str:
        """The one key a message's launch is derived from: the binding, its
        generation and the exact logical identity, so a replay can only
        reproduce the same appointment."""
        material = json.dumps([self.route.binding_id, self.route.generation,
                               str(logical_id or ""), str(digest or "")],
                              separators=(",", ":"))
        return hashlib.sha256(material.encode("utf-8")).hexdigest()

    def appointment_id(self, logical_id: Any, digest: Any) -> str:
        """The deterministic appointment this exact message mints."""
        return _launch_module().APPOINTMENT_PREFIX + self.launch_key(logical_id, digest)[:12]

    def job_id(self, logical_id: Any, digest: Any) -> str:
        """The fleet job id for one message: exactly what ``AwsEc2Backend``
        derives from the appointment it is handed."""
        return self._backend_instance().job_id(
            self._stub_request(self.appointment_id(logical_id, digest)))

    # -- the ``watch_board_file`` adapter contract ------------------------
    def deliver_one(self, comment: Any) -> "boards.DeliveryOutcome":
        """Admit one actionable message: queue it on the running job, or launch one.

        The one interrupt decision is read from the post's own persisted
        ``@line``/``@interrupt`` witness (:meth:`interrupt_decision`), never the
        board type: a post whose line queued its kind -- or one carrying no
        witness at all -- is delivered without a wake, so two lines to one
        recipient that disagree on urgency cannot falsely wake.
        """
        refusal = self._eligibility_refusal()
        if refusal is not None:
            return boards.DeliveryOutcome("refused", reason=refusal)
        interrupting, reason = self.interrupt_decision(comment)
        if not interrupting:
            # A delivered-but-not-woken post is a ``queued`` outcome; boards
            # requires a nonempty receipt on a delivered state, so the post's
            # own stable identity is the evidence that it reached the queue.
            receipt = getattr(comment, "logical_id", None) or getattr(
                comment, "comment_id", "")
            return boards.DeliveryOutcome("queued", receipt=str(receipt or ""),
                                          reason=reason)
        running = self.jobs.running_job(self.route)
        if running == JOB_UNKNOWN:
            return boards.DeliveryOutcome(
                "unknown",
                reason=(f"the job holding {self.route.binding_id} generation "
                        f"{self.route.generation} cannot be observed, so a second "
                        f"holder is never started — {NEXT_MOVER}"))
        if running:
            return boards.DeliveryOutcome("queued", receipt=str(running))
        return self._launch(comment)

    def interrupt_decision(self, comment: Any) -> tuple[bool, str]:
        """The one interrupt decision for a delivered post, from its own persisted
        ``@line``/``@interrupt`` witness and never the board type (CL-2).

        ``otto.packs.boards.comms.plan_send`` prepends that witness to the post body, so this
        reads it back through :func:`otto.packs.boards.comms.parse_witness` and fails closed:
        a body with no witness, or an absent, unknown or malformed decision,
        reads as ``queue`` -- delivered, never woken. The recipient's own
        :func:`otto.packs.boards.boards.wake_decision` may only downgrade this further.
        """
        from .packs.boards import comms as comms_module

        body = getattr(getattr(comment, "message", None), "body", None)
        if not body:
            body = getattr(comment, "body", "") or ""
        line, decision = comms_module.parse_witness(body)
        if comms_module.effective_wake(decision):
            return True, f"line {line or '-'} persisted {comms_module.INTERRUPT}"
        return False, (f"line {line or '-'} persisted {comms_module.QUEUE}: "
                       "delivered, no wake")

    def reconcile(self, entry: Any) -> "boards.DeliveryOutcome":
        """Settle one ambiguous entry by its deterministic job id, never a re-baseline.

        A local appointment file is *not* evidence of delivery: minting is
        persisted before the brief is rendered and the job submitted, so an
        appointment that was never redeemed (``STATE_REDEEMED`` /
        ``redeemed_at``) means no holder ever took custody. Only a redeemed
        appointment settles as ``woken``; a minted-but-unredeemed one refuses so
        the next poll retries it.
        """
        job_id = self.job_id(entry.logical_id, entry.digest)
        state = self.jobs.job_state(job_id)
        if state == JOB_RUNNING:
            return boards.DeliveryOutcome("queued", receipt=job_id)
        if state == JOB_ABSENT:
            appointment = self._appointment(entry.logical_id, entry.digest)
            if appointment is None:
                return boards.DeliveryOutcome(
                    "refused", reason="no appointment was ever minted for this message; "
                                      "it will be delivered on the next poll")
            if appointment.state == _launch_module().STATE_REDEEMED:
                return boards.DeliveryOutcome("woken", receipt=job_id)
            return boards.DeliveryOutcome(
                "refused",
                reason=("the appointment for this message was minted but never "
                        f"redeemed, so no job ever held {self.route.binding_id} "
                        f"generation {self.route.generation}; it will be delivered on "
                        "the next poll"))
        return boards.DeliveryOutcome(
            "unknown", reason=f"the job {job_id} cannot be observed — {NEXT_MOVER}")

    def watch(self, reader: Any, path: Path | str, *, capture: bool = False,
              **watch_options: Any) -> "boards.WatchResult":
        """One durable poll, bound to the route's mailbox label and nothing else."""
        initial = boards.initial_delivery_state(
            repository=self.route.repository, root_issue=self.route.issue,
            run=self.route.run, recipient_role=self.route.role,
            recipient_session=self.route.session,
            binding_generation=self.route.generation)
        options: dict[str, Any] = {
            "adapter": self, "trusted_authors": frozenset(self.route.trusted)}
        options.update(watch_options)
        return boards.watch_board_file(reader, path, initial, capture=capture, **options)

    # -- internals --------------------------------------------------------
    def _backend_instance(self) -> Any:
        if self._backend is None:
            self._backend = _launch_module().AwsEc2Backend()
        return self._backend

    def _stub_request(self, appointment_id: str) -> Any:
        """A ``LaunchRequest`` carrying only the appointment identity, for the
        backend's own deterministic ``job_id`` derivation."""
        launch = _launch_module()
        appointment = launch.Appointment(
            appointment_id=appointment_id, workspace=self.workspace.name,
            workspace_root=str(self.workspace), role=self.route.role,
            target=self.route.target, expected_epoch=0, expires_at="", created_at="")
        return launch.LaunchRequest(appointment=appointment, text="", brief="",
                                    workspace_root=str(self.workspace))

    def _appointment(self, logical_id: Any, digest: Any) -> Any:
        launch = _launch_module()
        return launch.AppointmentStore(self.state_dir).get(
            self.appointment_id(logical_id, digest))

    def _eligibility_refusal(self) -> str | None:
        """Why this route may not be launched right now, or ``None``.

        The route's own ``wake`` flag is the first fence; an injected
        ``routes`` projection re-reads the brief's canonical state as the
        second, so a route paused after the poll began launches nothing. A
        *scheduled* route (one projected from a brief's ``otto-schedule`` block)
        has no canonical state without that projection, so its absence fails
        closed rather than assuming the brief still runs; a hand-built route with
        no declared schedule legitimately has nothing to re-read.
        """
        if not self.route.wake:
            return (f"route {self.route.binding_id} generation {self.route.generation} "
                    "declares wake = false")
        if self.routes is None:
            if self.route.scheduled:
                return (f"route {self.route.binding_id} generation "
                        f"{self.route.generation} is declared in a brief but no "
                        "canonical-state projection was injected, so its wake "
                        "eligibility cannot be confirmed and the launch fails closed")
            return None
        live = {WakeRoute.from_route(row).identity for row in
                (self.routes() or {}).get("routes", [])}
        if self.route.identity not in live:
            return (f"route {self.route.binding_id} generation {self.route.generation} "
                    "is not wake-eligible in the brief's canonical state")
        return None

    def _render(self, comment: Any) -> Mapping[str, Any]:
        """The workspace's brief for this launch, or a refusal."""
        request = WakeRequest(
            role=self.route.role, session=self.route.session, account="",
            repository=self.route.repository,
            comment_id=int(getattr(comment, "comment_id", 0) or 0),
            root_issue=self.route.issue, run=self.route.run,
            ttl_seconds=float(self.ttl_seconds))
        rendered = self.renderer(request)
        if not isinstance(rendered, Mapping):
            raise WakeRefused("the brief renderer returned no render_brief result")
        if not rendered.get("ok"):
            reasons = ", ".join(str(reason) for reason in rendered.get("reasons") or ())
            raise WakeRefused(f"the brief renderer refused: {reasons or 'no reason given'}")
        brief = rendered.get("brief")
        if not isinstance(brief, str) or not brief.strip():
            raise WakeRefused("the brief renderer returned no brief text")
        return rendered

    def _mint(self, launch: Any, appointment_id: str, rendered: Mapping[str, Any]) -> Any:
        """The deterministic appointment for one message, minted once."""
        store = launch.BindingStore(self.state_dir / "custody")
        now = datetime.now(timezone.utc)
        return launch.Appointment(
            appointment_id=appointment_id, workspace=self.workspace.name,
            workspace_root=str(self.workspace), role=self.route.role,
            target=self.route.target,
            expected_epoch=launch.custody_epoch(
                store, launch.slot_key(self.workspace.name, self.route.role,
                                       self.route.target)),
            expires_at=(now + timedelta(seconds=int(self.ttl_seconds)))
            .strftime("%Y-%m-%dT%H:%M:%SZ"),
            created_at=now.strftime("%Y-%m-%dT%H:%M:%SZ"),
            backend=launch.resolve_backend_name("aws-ec2"),
            model=str(rendered.get("model") or ""),
            brief_sha256=str(rendered.get("brief_sha256") or ""))

    def _launch(self, comment: Any) -> "boards.DeliveryOutcome":
        """Mint the one appointment for this message and submit its one job."""
        launch = _launch_module()
        logical_id = getattr(comment, "logical_id", None)
        digest = getattr(comment, "digest", "")
        appointment_id = self.appointment_id(logical_id, digest)
        job_id = self.job_id(logical_id, digest)
        appointments = launch.AppointmentStore(self.state_dir)
        appointment = appointments.get(appointment_id)
        if appointment is not None and self.jobs.job_state(job_id) == JOB_RUNNING:
            # A replay whose job already runs: same appointment, same job id,
            # and no second launch.
            return boards.DeliveryOutcome("woken", receipt=job_id)
        rendered = self._render(comment)
        if appointment is None:
            appointment = self._mint(launch, appointment_id, rendered)
            appointments.put(appointment)
        text = launch.render_launch_text(appointment, rendered["brief"],
                                        state_dir=self.state_dir, board=self.route.board)
        launch.assert_no_credentials(text, where="rendered launch text")
        request = launch.LaunchRequest(
            appointment=appointment, text=text, brief=rendered["brief"],
            workspace_root=str(self.workspace), model=str(rendered.get("model") or ""))
        delivery = self._backend_instance().deliver(request)
        if delivery.ok:
            return boards.DeliveryOutcome("woken", receipt=job_id)
        status = "unknown" if delivery.status == launch.UNCERTAIN_AFTER_START else "refused"
        return boards.DeliveryOutcome(
            status, reason=f"the {delivery.backend} backend {delivery.status}: {delivery.detail}")


# --- the one wake path: an eligible role chat and a Quick chat ------------


def wake_path(route: WakeRoute | Mapping[str, Any], *, workspace: Path | str,
              renderer: Any, state_dir: Path | str,
              jobs: JobObservation | None = None, backend: Any = None, routes: Any = None,
              ttl_seconds: int | None = None, clock=time.time,
              thread: Any = None, fence: Any = None, bot_logins: Iterable[str] = (),
              stop: Any = None) -> Any:
    """HC-4b.5: the single wake path a role chat and a Quick chat both run on.

    A role's board and a Quick-chat thread are the same boarding act -- one
    trusted message, one bounded on-demand worker and one durable queue -- so
    both are built here over *one* :class:`LaunchOnWake`, sharing the same
    injected observer (``jobs``), backend, route projection and state directory.
    A Quick-chat thread (named by ``thread``) is returned wrapped in its
    archive/reopen guard (:class:`otto.runtime.quick_chat.QuickChatWake`); a role
    route is returned as the bare adapter. The choice is data -- a binding or a
    fence, never a second code path -- so two wake paths cannot drift apart.
    """
    adapter = LaunchOnWake(
        route=route, workspace=workspace, renderer=renderer, jobs=jobs,
        backend=backend, routes=routes, state_dir=state_dir,
        ttl_seconds=ttl_seconds, clock=clock)
    if thread is None and fence is None:
        return adapter
    # Imported on use, exactly as ``_launch_module`` reaches ``launch``: a wheel
    # that never wakes a Quick chat never imports the thread module.
    from .runtime import quick_chat
    if thread is None:
        raise WakeRefused("a Quick-chat wake path needs its thread binding")
    if fence is None:
        raise WakeRefused("a Quick-chat wake path needs its archive/reopen fence")
    return quick_chat.QuickChatWake(thread, adapter=adapter, fence=fence,
                                    bot_logins=bot_logins, stop=stop, clock=clock)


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


def declared_warm_window(root: Path) -> WarmWindow:
    """The ``[runtime].warm_minutes`` the workspace at ``root`` declares, if any.

    Read through the one configuration loader, and only for a root that
    declares a workspace at all: a directory with no ``otto.toml`` declares no
    window, so ``--exit`` keeps the behaviour it has today. The loader is
    imported on use, so the seam above still imports no workspace.
    """

    declaration = Path(root) / "otto.toml"
    if not declaration.is_file():
        return WarmWindow()
    from .config import load_workspace

    workspace = load_workspace(Path(root), validate_registrations=False)
    return WarmWindow(workspace.runtime.warm_minutes)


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

    # The cache scope is the host's own credential context, never the caller's
    # ``--account`` label: a scope taken from the request would let two tokens
    # claiming one account share a cache. ``default_board_reader`` derives it
    # from ``board_credential_scope()`` and refuses a host with no context.
    reader = shared_board_reader(SharedReadCoordinator(), cache_dir=args.cache_dir)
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
                                  reason=args.reason, now=now,
                                  warm=declared_warm_window(args.root))
    if args.json:
        print(json.dumps({"ack": ack.to_dict(), "ownership": ownership.to_dict(),
                          "receipt": receipt}, indent=2, sort_keys=True))
    elif receipt.get("kept_warm"):
        print(f"acknowledged {ack.checkpoint_ref} at sequence {ack.sequence}; "
              f"kept {ownership.instance_id} warm for operation {ownership.operation_id} "
              f"until {receipt['warm_until']:.0f}")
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
