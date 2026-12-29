"""GH-2: one shared conditional GitHub reader, with signed invalidations and
deduplicated wakes.

`otto/boards.py` already revalidates each exact page through a scoped ETag
cache, but every reader revalidates for itself: fifty workers on one page
still send fifty conditional GETs (GH-1 measured exactly that). This module
adds the missing layer behind ``ConditionalBoardReader``:

* ``SharedReadCoordinator`` performs one upstream fetch per simultaneous
  equal request (single flight). It partitions observations by effective
  access, exact request, representation and page, and orders refreshes
  against invalidations, so a response observed before an invalidation is
  rejected rather than installed.
* ``sign_event`` / ``verify_event`` carry those invalidations as HMAC-SHA256
  envelopes, so a forged or tampered sender is refused.
* ``SharedBoardReceiver`` serves every session on one account from a single
  shared read while keeping a separate delivery state per binding, and wakes
  a logical message at most once for the account, even across a session
  handover. Wrong recipients, stale holders, informational STATUS traffic and
  duplicates consume the observation without spending a turn.

Nothing here polls GitHub on a schedule or holds a host adapter: a dropped
event is reconciled by the caller's staggered sweep, exactly like
``watch_board`` reconciles a pending delivery.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import math
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from .packs.boards.boards import ACTIONABLE, INFORMATIONAL, BoardDeliveryState, BoardReadError, ConditionalBoardReader, NoBoardAdapter, WatchResult, _DELIVERED_STATES, initial_delivery_state, watch_board


# The one representation `ConditionalBoardReader` requests; it is part of the
# partition key because a different media type is a different observation.
REPRESENTATION = "application/vnd.github+json"


@dataclass(frozen=True)
class ReadKey:
    """One exact observation: effective access, request, representation, page.

    ``scope`` is the credential-context fingerprint, ``endpoint`` is the
    exact REST path including ``per_page`` and ``page``. Two consumers share
    a read only when all three agree.
    """

    scope: str
    endpoint: str
    representation: str = REPRESENTATION

    def __post_init__(self) -> None:
        for name in ("scope", "endpoint", "representation"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value:
                raise BoardReadError(f"shared read key needs a nonempty {name}")


class StaleRead(BoardReadError):
    """A response observed before an invalidation arrived after it; rejected.

    The value is never served or installed: the caller must read again at the
    current generation.
    """


class _Flight:
    """One in-process fetch shared by every caller of one observation stamp."""

    __slots__ = ("stamp", "done", "value", "error", "stale")

    def __init__(self, stamp: tuple[int, int]):
        self.stamp = stamp
        self.done = threading.Event()
        self.value: Any = None
        self.error: BaseException | None = None
        self.stale = False


class SharedReadCoordinator:
    """Throttle and order reads that several consumers issue at once.

    * Single flight: simultaneous callers of one exact key share one fetch,
      so fifty equal cold requests cost one upstream request.
    * Generations: an invalidation strictly advances one key's generation and
      drops its cached value. A read is served only by a value fetched at the
      key's current stamp, so an invalidation always forces a fresh
      conditional GET.
    * Sweeps: ``reconcile`` advances a scope's epoch, so a staggered
      revalidation observes a change whose event was dropped. A sweep costs
      one conditional GET per page, never a body download.
    * Ordering: a fetch that began before an invalidation and finished after
      it is rejected (``StaleRead``), never installed over the newer read.
    """

    def __init__(self, *, wait_timeout: float = 60.0):
        self._lock = threading.RLock()
        self._generation: dict[ReadKey, int] = {}
        self._epoch: dict[str, int] = {}
        self._cache: dict[ReadKey, tuple[tuple[int, int], object]] = {}
        self._inflight: dict[ReadKey, _Flight] = {}
        self._wait_timeout = wait_timeout
        self._page_deadlines: dict[ReadKey, float] = {}
        self._eviction: threading.Timer | None = None
        self.fetches = 0
        self.invalidations = 0
        self.sweeps = 0
        self.coalesced = 0

    def _stamp(self, key: ReadKey) -> tuple[int, int]:
        return (self._generation.get(key, 0), self._epoch.get(key.scope, 0))

    def generation(self, scope: str, endpoint: str,
                   representation: str = REPRESENTATION) -> int:
        return self._generation.get(ReadKey(scope, endpoint, representation), 0)

    def epoch(self, scope: str) -> int:
        return self._epoch.get(scope, 0)

    def invalidate(self, scope: str, endpoint: str,
                   representation: str = REPRESENTATION) -> int:
        """Advance one exact key's generation; the next read must refetch."""
        key = ReadKey(scope, endpoint, representation)
        with self._lock:
            generation = self._generation.get(key, 0) + 1
            self._generation[key] = generation
            self._cache.pop(key, None)
            self._page_deadlines.pop(key, None)
            self.invalidations += 1
            return generation

    def expire(self, scope, endpoint, representation, observed):
        """Drop only this expired fill, preserving the source generation."""
        key = ReadKey(scope, endpoint, representation)
        with self._lock:
            entry = self._cache.get(key)
            if entry is not None and entry[1] is observed:
                # Match timer eviction. Elapsed cache lifetime requires a
                # refetch, but only a real change hint advances the generation
                # that fences every page of an in-progress board walk.
                self._cache.pop(key, None)
                self._page_deadlines.pop(key, None)

    def reconcile(self, scope: str) -> int:
        """Staggered sweep: revalidate every read this scope has cached."""
        with self._lock:
            epoch = self._epoch.get(scope, 0) + 1
            self._epoch[scope] = epoch
            for key in [cached for cached in self._cache if cached.scope == scope]:
                del self._cache[key]
                self._page_deadlines.pop(key, None)
            self.sweeps += 1
            return epoch

    def read(self, scope: str, endpoint: str, fetch: Callable[[int], object], *,
             representation: str = REPRESENTATION) -> object:
        """Return one shared value, fetching at most once per observation stamp."""
        key = ReadKey(scope, endpoint, representation)
        deadline = time.monotonic() + self._wait_timeout
        while True:
            with self._lock:
                stamp = self._stamp(key)
                cached = self._cache.get(key)
                if cached is not None and cached[0] == stamp:
                    return cached[1]
                flight = self._inflight.get(key)
                if flight is not None and flight.stamp == stamp:
                    self.coalesced += 1
                    owner = False
                else:
                    flight = _Flight(stamp)
                    self._inflight[key] = flight
                    owner = True
            if owner:
                return self._complete(key, flight, fetch)
            if not flight.done.wait(max(0.0, deadline - time.monotonic())):
                raise BoardReadError("shared read timed out, coverage unknown")
            if flight.stale:
                if time.monotonic() >= deadline:
                    raise BoardReadError("shared read timed out, coverage unknown")
                continue  # an invalidation superseded it; retry at the new stamp
            if flight.error is not None:
                raise BoardReadError("shared read failed, coverage unknown")
            return flight.value

    def _complete(self, key: ReadKey, flight: _Flight,
                  fetch: Callable[[int], object]) -> object:
        try:
            with self._lock:
                self.fetches += 1
            value = fetch(flight.stamp[0])
        except BaseException:
            with self._lock:
                self._retire(key, flight)
            # Only the owner sees transport diagnostics. The leader may be a
            # different principal from any of its waiting readers.
            flight.error = BoardReadError("shared read unavailable")
            flight.done.set()
            raise
        with self._lock:
            self._retire(key, flight)
            superseded = self._stamp(key) != flight.stamp
            if superseded:
                flight.stale = True
                flight.error = StaleRead(
                    f"read of {key.endpoint!r} at stamp {flight.stamp} was rejected: "
                    f"an invalidation advanced it to {self._stamp(key)}")
            else:
                if isinstance(value, PageObservation):
                    self._retain_page(key, flight.stamp, value)
                else:
                    self._cache[key] = (flight.stamp, value)
                flight.value = value
            flight.done.set()
            error = flight.error
        if superseded:
            raise error
        return value

    def _retain_page(self, key, stamp, page):
        """Keep bounded broker data even if a revoked partition is never read again."""
        if len(self._page_deadlines) >= 128:
            oldest = min(self._page_deadlines, key=self._page_deadlines.get)
            self._cache.pop(oldest, None)
            del self._page_deadlines[oldest]
        self._page_deadlines[key] = page.discard_at
        self._cache[key] = (stamp, page)
        self._schedule_expiry()

    def _schedule_expiry(self):
        if not self._page_deadlines:
            return
        earliest = min(self._page_deadlines.values())
        if self._eviction is not None:
            if earliest >= self._scheduled_at:
                return
            self._eviction.cancel()
        self._scheduled_at = earliest
        self._eviction = threading.Timer(max(0, earliest - time.monotonic()), self._evict)
        self._eviction.daemon = True
        try:
            self._eviction.start()
        except RuntimeError:
            # Delivery can still proceed without caching when threads are scarce.
            for key in self._page_deadlines:
                self._cache.pop(key, None)
            self._page_deadlines.clear()
            self._eviction = None

    def _evict(self):
        with self._lock:
            if threading.current_thread() is not self._eviction:
                return
            self._eviction = None
            now = time.monotonic()
            for key, deadline in tuple(self._page_deadlines.items()):
                if deadline <= now:
                    self._cache.pop(key, None)
                    del self._page_deadlines[key]
            self._schedule_expiry()

    def _retire(self, key: ReadKey, flight: _Flight) -> None:
        if self._inflight.get(key) is flight:
            del self._inflight[key]




@dataclass(frozen=True)
class PageAccess:
    """An authenticated broker decision for one caller and one exact GET.

    Only the broker resolves this value. Never infer it from a role label,
    bearer string, client-supplied group or a host's default gh context.
    Access and charge identity are different. Rotating a token can leave
    both stable, but a change of visibility must change the revision.
    """

    principal: str
    visibility: str
    revision: str
    quota_owner: str
    expires_at: float

    def validate(self, now: float) -> None:
        for value in (self.principal, self.visibility, self.revision, self.quota_owner):
            if (not isinstance(value, str) or not value.strip() or value != value.strip()
                    or value.startswith("ctx-") or value.lower() in {"unknown", "anonymous"}):
                raise BoardReadError("unverified shared-read identity")
        if (type(self.expires_at) not in (int, float) or not math.isfinite(self.expires_at)
                or not math.isfinite(now) or now >= self.expires_at):
            raise BoardReadError("expired shared-read authority")

    def partition(self) -> str:
        # Exact endpoint and API representation are separate ReadKey fields.
        fields = ["otto-github-page/1", self.visibility, self.revision, self.quota_owner]
        return hashlib.sha256(json.dumps(fields, separators=(",", ":")).encode()).hexdigest()


@dataclass(frozen=True)
class UpstreamPage:
    """Evidence from the authenticated GitHub adapter for one exact page."""
    status: int
    complete: bool
    collected_at: float
    body: list | dict


@dataclass(frozen=True)
class PageObservation:
    observed_at: float
    body: bytes
    discard_at: float


@dataclass(frozen=True)
class PageDelivery:
    observed_at: float
    value: list | dict


class AuthorizedPages:
    """Read-only broker boundary. Authenticated transport and grants are supplied
    by the broker. Keep writes, approval checks and readback on their direct path.
    """

    def __init__(self, *, authorize, fetch=None, fetch_authorized=None, coordinator=None,
                 clock=time.time, max_age=60, max_bytes=4 * 1024 * 1024):
        if type(max_age) not in (int, float) or not math.isfinite(max_age) or not 0 < max_age <= 900:
            raise ValueError("invalid maximum observation age")
        if type(max_bytes) is not int or not 0 < max_bytes <= 4 * 1024 * 1024:
            raise ValueError("invalid maximum observation size")
        self.coordinator = coordinator or SharedReadCoordinator()
        self._authorize = authorize
        self._fetch = fetch
        self._fetch_authorized = fetch_authorized
        self._clock = clock
        self._max_age = max_age
        self._max_bytes = max_bytes

    @property
    def max_age(self):
        return self._max_age

    def grant(self, endpoint, representation=REPRESENTATION):
        """Verify current scope without disclosing transport diagnostics."""
        try:
            return self._grant(endpoint, representation)
        except Exception:
            pass
        raise BoardReadError("authorized page unavailable, coverage unknown")

    def _grant(self, endpoint, representation):
        grant = self._authorize(endpoint, representation)
        if not isinstance(grant, PageAccess):
            raise BoardReadError("page access unavailable")
        grant.validate(self._clock())
        return grant

    def read(self, endpoint, *, representation=REPRESENTATION):
        return self.observe(endpoint, representation=representation).value

    def observe(self, endpoint, *, representation=REPRESENTATION):
        """No upstream diagnostics or partial bodies cross the broker boundary."""
        return self._deliver(endpoint, representation, control=False)

    def control(self, endpoint, *, representation=REPRESENTATION):
        """A trusted caller's independent, authorized control read."""
        return self._deliver(endpoint, representation, control=True)

    def _deliver(self, endpoint, representation, *, control):
        try:
            return self._observe(endpoint, representation, control=control)
        except StaleRead:
            stale = True
        except Exception:
            stale = False
        # Raise outside the handler so a caller cannot inspect a chained error.
        if stale:
            raise StaleRead("page superseded, coverage unknown")
        raise BoardReadError("authorized page unavailable, coverage unknown")

    def _observe(self, endpoint, representation, *, control):
        grant = self._grant(endpoint, representation)
        scope = grant.partition()

        def current():
            if self._grant(endpoint, representation) != grant:
                raise BoardReadError("page access changed during read")

        def stamp():
            return (self.coordinator.generation(scope, endpoint, representation),
                    self.coordinator.epoch(scope))

        def collect(_generation):
            current()
            started = self._clock()
            if self._fetch_authorized is not None:
                reply = self._fetch_authorized(endpoint, representation, grant, current, control)
            elif not control:
                reply = self._fetch(endpoint, representation, grant.quota_owner)
            else:
                raise BoardReadError("authorized control transport unavailable")
            current()
            if (not isinstance(reply, UpstreamPage) or reply.status != 200
                    or reply.complete is not True or not isinstance(reply.body, (list, dict))
                    or type(reply.collected_at) not in (float, int)
                    or not math.isfinite(reply.collected_at)
                    or reply.collected_at > self._clock()):
                raise BoardReadError("incomplete upstream page")
            body = reply.body
            if isinstance(body, dict) and (
                    "message" in body or "error" in body or body.get("errors")
                    or body.get("incomplete_results") or body.get("truncated")):
                raise BoardReadError("upstream error or incomplete page")
            observed = min(started, reply.collected_at)
            data = json.dumps(body, allow_nan=False, separators=(",", ":")).encode()
            current()
            now = self._clock()
            age = now - observed
            if len(data) > self._max_bytes or not 0 <= age < self._max_age:
                raise BoardReadError("unusable observation")
            lifetime = min(self._max_age - age, grant.expires_at - now)
            return PageObservation(observed, data, time.monotonic() + lifetime)

        def decode(page):
            if not isinstance(page, PageObservation) or len(page.body) > self._max_bytes:
                raise BoardReadError("shared page incomplete")
            value = json.loads(page.body)
            current()
            if (0 <= self._clock() - page.observed_at < self._max_age
                    and time.monotonic() < page.discard_at):
                return PageDelivery(page.observed_at, value)
            return None

        if control:
            delivery = decode(collect(0))
            if delivery is None:
                raise StaleRead("no fresh authorized observation")
            return delivery

        for _ in range(2):
            current()
            before = stamp()
            try:
                page = self.coordinator.read(scope, endpoint, collect, representation=representation)
            finally:
                current()
            delivery = decode(page)
            if stamp() != before:
                raise StaleRead("page invalidated during delivery")
            if delivery is not None:
                return delivery
            self.coordinator.expire(scope, endpoint, representation, page)
        raise StaleRead("no fresh authorized observation")


# --- Signed invalidations -------------------------------------------------

EVENT_FIELDS = ("account", "endpoint", "representation", "sender", "delivery_id",
                "generation")


class EventRejected(BoardReadError):
    """An event envelope failed verification; it is never trusted."""


@dataclass(frozen=True)
class BoardEvent:
    """A verified invalidation: this account's exact read has changed."""

    account: str
    endpoint: str
    sender: str
    delivery_id: str
    generation: int
    representation: str = REPRESENTATION


def _event_bytes(secret: str | bytes) -> bytes:
    if isinstance(secret, bytes):
        if not secret:
            raise EventRejected("an event needs a nonempty signing secret")
        return secret
    if not isinstance(secret, str) or not secret:
        raise EventRejected("an event needs a nonempty signing secret")
    return secret.encode("utf-8")


def _canonical(fields: Mapping[str, object]) -> bytes:
    return json.dumps(fields, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _event_fields(account, endpoint, sender, delivery_id, generation, representation):
    if not isinstance(generation, int) or isinstance(generation, bool) or generation < 1:
        raise EventRejected("an event needs a positive integer generation")
    for name, value in (("account", account), ("endpoint", endpoint),
                        ("sender", sender), ("delivery_id", delivery_id),
                        ("representation", representation)):
        if not isinstance(value, str) or not value:
            raise EventRejected(f"an event needs a nonempty {name}")
    return {"account": account, "endpoint": endpoint, "representation": representation,
            "sender": sender, "delivery_id": delivery_id, "generation": generation}


def _signature(secret: str | bytes, fields: Mapping[str, object]) -> str:
    return hmac.new(_event_bytes(secret), _canonical(fields), hashlib.sha256).hexdigest()


def sign_event(secret: str | bytes, *, account: str, endpoint: str, sender: str,
               delivery_id: str, generation: int,
               representation: str = REPRESENTATION) -> dict:
    """Sign one invalidation with the shared secret (HMAC-SHA256)."""
    fields = _event_fields(account, endpoint, sender, delivery_id, generation,
                           representation)
    return {**fields, "signature": _signature(secret, fields)}


def verify_event(envelope: object, *, secret: str | bytes,
                 trusted_senders: frozenset[str] | set[str] | None = None) -> BoardEvent:
    """Return the verified event, or refuse the envelope.

    A forged or tampered sender fails the HMAC comparison and is refused
    before any sender allowlist is consulted; a valid signature from a sender
    outside ``trusted_senders`` is refused too.
    """
    if not isinstance(envelope, dict) or set(envelope) != set(EVENT_FIELDS) | {"signature"}:
        raise EventRejected("event envelope has unexpected or missing fields")
    fields = _event_fields(envelope["account"], envelope["endpoint"], envelope["sender"],
                           envelope["delivery_id"], envelope["generation"],
                           envelope["representation"])
    signature = envelope["signature"]
    if not isinstance(signature, str) or not signature:
        raise EventRejected(f"event {envelope['delivery_id']!r} has no signature")
    if not hmac.compare_digest(signature, _signature(secret, fields)):
        raise EventRejected(
            f"event {envelope['delivery_id']!r} from sender {envelope['sender']!r} "
            f"has a forged or tampered signature")
    if trusted_senders is not None and envelope["sender"] not in trusted_senders:
        raise EventRejected(
            f"event sender {envelope['sender']!r} is not trusted")
    return BoardEvent(**fields)


# --- The shared receiver --------------------------------------------------

@dataclass(frozen=True)
class PollResult:
    """One binding's outcome for one poll of the shared read."""

    session: str
    turns: int
    delivered: tuple[str, ...]
    scan: Mapping[int, int]
    stale: bool = False
    reason: str | None = None
    watch: WatchResult | None = None


class SharedBoardReceiver:
    """One account's shared read with a separate delivery state per binding.

    Every session on the account reads through the same coordinated reader,
    so simultaneous equal pages cost one upstream fetch. Each binding keeps
    its own journal and cursor, and a logical message wakes the account at
    most once: an identity already woken is offered to a sibling (or
    successor) binding as a duplicate, never as a second turn.
    """

    def __init__(self, reader: ConditionalBoardReader, *, account: str,
                 repository: str, root_issue: int, run: str,
                 logical_board: str | None = None,
                 extra_types: Mapping[str, str] | None = None,
                 actionable_types=None, informational_types=None,
                 trusted_authors=None, secret: str | bytes | None = None,
                 trusted_senders=None):
        if reader.scope != account:
            raise BoardReadError("a shared receiver's account must match its reader scope")
        self.reader = reader
        self.account = account
        self.repository = repository
        self.root_issue = root_issue
        self.run = run
        self.logical_board = logical_board
        self.extra_types = extra_types
        self.actionable_types = actionable_types
        self.informational_types = informational_types
        self.trusted_authors = trusted_authors
        self.secret = secret
        self.trusted_senders = (frozenset(trusted_senders) if trusted_senders is not None
                                else None)
        if secret is None and self.trusted_senders:
            raise BoardReadError("trusted senders need an event signing secret")
        self._bindings: dict[str, BoardDeliveryState] = {}
        self._holders: dict[str, int] = {}
        # Identities this account has already handled, kept beyond any single
        # binding so a successor never re-wakes the predecessor's envelope.
        self._woken: dict[str, str] = {}
        self._seen_events: set[str] = set()
        self.turns = 0
        self.events: list[BoardEvent] = []
        self.refused: list[str] = []

    # -- bindings ---------------------------------------------------------
    def bind(self, session: str, *, role: str, generation: int | None = None) -> int:
        """Create (or replace) the delivery binding for one session."""
        generation = self._holders.get(session, 1) if generation is None else generation
        state = initial_delivery_state(
            repository=self.repository, root_issue=self.root_issue, run=self.run,
            recipient_role=role, recipient_session=session,
            logical_board=self.logical_board, binding_generation=generation)
        self._holders[session] = generation
        self._bindings[session] = state
        return generation

    def handover(self, session: str) -> int:
        """Retire this session's binding; the successor starts at the next generation."""
        generation = self._holders.get(session, 1) + 1
        self._holders[session] = generation
        return generation

    def generation(self, session: str) -> int:
        return self._holders[session]

    def cursor(self, session: str) -> dict[int, int]:
        return dict(self._bindings[session].scan)

    def binding(self, session: str) -> BoardDeliveryState:
        return self._bindings[session]

    # -- signed invalidations ---------------------------------------------
    def consume(self, envelope: object) -> BoardEvent:
        """Verify one event and invalidate the read it names, exactly once."""
        if self.secret is None:
            raise BoardReadError("a shared receiver needs an event signing secret")
        try:
            event = verify_event(envelope, secret=self.secret,
                                 trusted_senders=self.trusted_senders)
        except EventRejected as exc:
            self.refused.append(str(exc))
            raise
        if event.account != self.account:
            reason = (f"event {event.delivery_id!r} is for account {event.account!r}, "
                      f"not {self.account!r}")
            self.refused.append(reason)
            raise EventRejected(reason)
        if event.delivery_id in self._seen_events:
            return event  # a replayed envelope changes nothing
        self._seen_events.add(event.delivery_id)
        self.reader.invalidate_endpoint(event.endpoint)
        self.events.append(event)
        return event

    # -- polls -------------------------------------------------------------
    def reconcile(self) -> int:
        """One staggered sweep: revalidate every read this account observes.

        A signed event covers a change the sender announced. A sweep is what
        covers a change whose event was dropped: it costs one conditional GET
        per observed page, and the shared read is rebuilt for every binding.
        """
        self.reader.forget_observed()
        return self.reader.coordinator.reconcile(self.account)

    def _woken_logical(self) -> dict[str, str]:
        """Logical identities already woken for this account, from every binding."""
        woken = dict(self._woken)
        for state in self._bindings.values():
            for entry in state.journal:
                if entry.logical_id and entry.classification in (ACTIONABLE, INFORMATIONAL):
                    woken.setdefault(entry.logical_id, entry.digest)
        return woken

    def poll(self, session: str, *, adapter=None, reconcile: bool = False) -> PollResult:
        """Read once and wake this binding for anything the account has not seen.

        A binding whose generation is no longer the session's current holder
        is stale: it is never signalled, and it never advances the successor's
        cursor. Polls share one observation until an event invalidates it or a
        caller asks for a sweep (`reconcile=True`).
        """
        if session not in self._bindings:
            raise BoardReadError(f"no delivery binding for session {session!r}")
        state = self._bindings[session]
        holder = self._holders[session]
        if state.binding_generation != holder:
            return PollResult(
                session=session, turns=0, delivered=(), scan=dict(state.scan),
                stale=True,
                reason=(f"binding generation {state.binding_generation} is stale; "
                        f"session {session!r} is held at generation {holder}"))
        before = {e.key for e in state.journal if e.state in _DELIVERED_STATES}
        if reconcile:
            self.reconcile()
        # A poll is one observation: this command's memo must not hide a
        # change. The shared read still serves it unless an event or a sweep
        # superseded the value, so an unchanged board costs nothing.
        self.reader.forget_observed()
        result = watch_board(
            self.reader, state, adapter=adapter or NoBoardAdapter(),
            extra_types=self.extra_types, actionable_types=self.actionable_types,
            informational_types=self.informational_types,
            trusted_authors=self.trusted_authors, known_logical=self._woken_logical())
        self._bindings[session] = result.state
        for entry in result.state.journal:
            if entry.logical_id and entry.classification in (ACTIONABLE, INFORMATIONAL):
                self._woken.setdefault(entry.logical_id, entry.digest)
        delivered = tuple(e.logical_id for e in result.state.journal
                          if e.state in _DELIVERED_STATES and e.logical_id
                          and e.key not in before)
        self.turns += len(delivered)
        return PollResult(session=session, turns=len(delivered), delivered=delivered,
                          scan=dict(result.state.scan), watch=result)


def shared_board_reader(coordinator: SharedReadCoordinator, *,
                        cache_dir=None, scope: str | None = None,
                        repository: str | None = None, cwd=None,
                        ) -> ConditionalBoardReader:
    """The production `gh`-backed reader, sharing and ordering its fetches.

    One coordinator is shared by every reader (and every session) on one
    account; the returned reader is the same `ConditionalBoardReader` every
    caller already uses.
    """
    from .packs.boards.boards import default_board_reader
    return default_board_reader(cache_dir=cache_dir, scope=scope,
                                coordinator=coordinator,
                                repository=repository, cwd=cwd)
