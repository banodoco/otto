"""One shared GitHub rate budget for every dashboard read.

Every session on a machine reads GitHub with one token, so the REST core
quota, the search quota and the GraphQL point budget are shared between all of
them. The dashboard callers — task flow, pulse, readiness and the pull-request
checks rollup — issue overlapping reads; without one coordinator each of them
retries on its own, each of them drains the same bucket, and a routine refresh
can exhaust the capacity a write readback or an admission decision needs.

This module is that coordinator. GitHub meters its quotas per credential, so
the coordinator is partitioned per credential (``for_credential``): one
thread-safe object per process *and* per token, never shared between two
tokens. Each one:

* follows the three budgets apart (``core``, ``search`` and ``graphql``),
  because GitHub meters them separately: a search exhaustion waits on its own
  per-minute window and must not pause a core read;
* reserves control capacity, so routine dashboard reads stop at the reserve
  and leave the last slice for an explicit control read;
* bounds retries, honouring ``Retry-After`` for secondary throttling and
  ``X-RateLimit-Reset`` for a primary exhaustion; the waits of one read add up
  to less than one bound, and a throttle that asks for longer is reported at
  once rather than slept through;
* reports a read it could not complete as ``unknown``, never as an empty
  result, so a caller never mistakes a throttled read for "nothing found".

The transport is a caller-supplied callable returning a :class:`Reply`; this
module never opens a connection itself, which keeps every test offline.
"""
from __future__ import annotations

import math
import re
import threading
import time
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Callable, Mapping

CORE = "core"
SEARCH = "search"
GRAPHQL = "graphql"
BUDGETS = (CORE, SEARCH, GRAPHQL)

# GitHub's authenticated ceilings. Core and GraphQL are per hour; search is a
# separate, much smaller per-minute bucket. They are tracked apart because a
# wait on one window must not pause the others.
DEFAULT_LIMITS = MappingProxyType({CORE: 5000, SEARCH: 30, GRAPHQL: 5000})
# Capacity a routine dashboard read may never spend. The reserve frames the
# slice that stays for a control read (a write readback, an admission or a
# reconciliation); it is a floor, not a bucket of its own.
DEFAULT_RESERVE = MappingProxyType({CORE: 100, SEARCH: 2, GRAPHQL: 100})
_BROKER_ROUTINE_CONCURRENCY = 7
_BROKER_CONTROL_CONCURRENCY = 1

# The dashboard operations the reserve protects, and the budget each spends.
# Task flow, pulse and readiness pages are REST core reads; the pull-request
# checks rollup is one GraphQL point spend; a code or issue search is its own
# metered bucket.
OPERATION_BUDGET = MappingProxyType({
    "task-flow": CORE,
    "pulse": CORE,
    "ready": CORE,
    "pr-checks": GRAPHQL,
    "branch-tips": GRAPHQL,
    "pulse-graphql": GRAPHQL,
    "search": SEARCH,
})

# A read's terminal states.
OK = "ok"
UNKNOWN = "unknown"

# One reply's disposition, from GitHub's status plus its rate-limit signal.
THROTTLED = "throttled"   # secondary rate limit / abuse detection
EXHAUSTED = "exhausted"   # primary rate limit
TRANSIENT = "transient"   # a 5xx that may clear on its own
REFUSED = "refused"       # a definite client refusal; never retried

_SECONDARY = re.compile(r"secondary rate limit|abuse detection", re.IGNORECASE)
_RATE = re.compile(r"rate limit", re.IGNORECASE)


class GitHubBudgetError(RuntimeError):
    """A read was refused, or the budget was built with an unusable limit.

    A refusal is a definite condition (a bad credential or a missing
    resource), distinct from the ``unknown`` outcome of a read the budget
    could not spend; neither is ever an empty result.
    """


@dataclass(frozen=True)
class Reply:
    """One GitHub reply: HTTP status, rate-limit headers and parsed body.

    Built by the caller's transport. Header names are matched
    case-insensitively; ``remaining``, ``reset_at`` and ``retry_after`` read
    the three signals GitHub meters a request by. ``message`` exposes the
    provider's own text (never used as authority, only to tell a secondary
    throttle from a plain refusal).
    """
    status: int
    headers: Mapping[str, str] = field(default_factory=dict)
    payload: object = None

    def header(self, name: str) -> str | None:
        want = name.lower()
        for key, value in self.headers.items():
            if key.lower() == want:
                return value
        return None

    @property
    def remaining(self) -> int | None:
        return _integer(self.header("x-ratelimit-remaining"))

    @property
    def reset_at(self) -> float | None:
        return _number(self.header("x-ratelimit-reset"))

    @property
    def retry_after(self) -> float | None:
        return _number(self.header("retry-after"))

    @property
    def message(self) -> str:
        payload = self.payload
        if isinstance(payload, dict) and isinstance(payload.get("message"), str):
            return payload["message"]
        return self.header("x-github-message") or ""


@dataclass(frozen=True)
class Outcome:
    """A read's result: a payload, or ``unknown`` with the reason it is missing."""
    status: str
    payload: object = None
    reason: str | None = None
    attempts: int = 0

    @property
    def known(self) -> bool:
        return self.status == OK


def _integer(value):
    if isinstance(value, bool) or value is None:
        return None
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return None


def _number(value):
    if value is None:
        return None
    try:
        number = float(str(value).strip())
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _positive(value, label):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
        raise GitHubBudgetError(f"{label} must be a positive finite number")
    return float(value)


def _positive_int(value, label):
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise GitHubBudgetError(f"{label} must be a positive integer")
    return value


def classify(reply: Reply) -> str:
    """One reply's disposition from its status and rate-limit signal.

    A 403 is a primary exhaustion when the remaining count is zero and a
    secondary throttle when the message says so; a 429 is always a throttle.
    Authentication, not-found and unprocessable replies are refusals, and a
    5xx is transient. Anything else is treated as a refusal, so an
    unrecognised status is never retried on a hunch.
    """
    status = reply.status
    if status in (200, 304):
        return OK
    if status == 429:
        return THROTTLED
    if status == 403:
        if reply.remaining == 0:
            return EXHAUSTED
        if reply.retry_after is not None or _SECONDARY.search(reply.message):
            return THROTTLED
        return EXHAUSTED if _RATE.search(reply.message) else REFUSED
    if status in (401, 404, 410, 422):
        return REFUSED
    if status >= 500:
        return TRANSIENT
    return REFUSED


class GitHubBudget:
    """One shared coordinator for the three GitHub read budgets.

    ``read`` admits a caller against the budget for ``kind`` and bounds its
    retries. Admission counts both the last observed remaining and the reads
    already in flight, so concurrent callers cannot together spend past the
    reserve. ``control`` callers may use the reserve; routine callers stop just
    above it. ``sleep``, ``clock`` and the seed ``remaining`` mapping are
    injected so tests never wait on or reach the network.
    """

    def __init__(self, *, limits: Mapping[str, int] | None = None,
                 reserve: Mapping[str, int] | None = None, max_attempts: int = 3,
                 max_wait: float = 60.0, secondary_backoff: float = 60.0,
                 transient_backoff: float = 2.0,
                 remaining: Mapping[str, int] | None = None,
                 sleep: Callable[[float], None] = time.sleep,
                 clock: Callable[[], float] = time.time, broker: bool = False):
        limits = dict(DEFAULT_LIMITS if limits is None else limits)
        reserve = dict(DEFAULT_RESERVE if reserve is None else reserve)
        if set(limits) != set(BUDGETS) or set(reserve) != set(BUDGETS):
            raise GitHubBudgetError("limits and reserve must name exactly the three budgets")
        for kind in BUDGETS:
            if (isinstance(limits[kind], bool) or not isinstance(limits[kind], int)
                    or limits[kind] < 1):
                raise GitHubBudgetError(f"{kind} limit must be a positive integer")
            if (isinstance(reserve[kind], bool) or not isinstance(reserve[kind], int)
                    or reserve[kind] < 0 or reserve[kind] >= limits[kind]):
                raise GitHubBudgetError(f"{kind} reserve must be within its limit")
        self.limits = limits
        self.reserve = reserve
        self.max_attempts = _positive_int(max_attempts, "max_attempts")
        self.max_wait = _positive(max_wait, "max_wait")
        self.secondary_backoff = _positive(secondary_backoff, "secondary_backoff")
        self.transient_backoff = _positive(transient_backoff, "transient_backoff")
        self._sleep = sleep
        self._clock = clock
        self._lock = threading.Lock()
        self._remaining: dict[str, int | None] = {kind: None for kind in BUDGETS}
        self._reset: dict[str, float | None] = {kind: None for kind in BUDGETS}
        self._inflight = {kind: 0 for kind in BUDGETS}
        self._control_inflight = {kind: 0 for kind in BUDGETS}
        self._probing = {kind: False for kind in BUDGETS}
        self._probe_after = {kind: 0.0 for kind in BUDGETS}
        self._cooldown_until = {kind: 0.0 for kind in BUDGETS}
        self._broker = broker
        if remaining is not None:
            for kind, value in remaining.items():
                if kind not in BUDGETS:
                    raise GitHubBudgetError(f"unknown budget {kind!r} in seed")
                if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                    raise GitHubBudgetError(f"{kind} seed must be a non-negative integer")
                self._remaining[kind] = value

    def read(self, kind: str, request: Callable[[], Reply], *, control: bool = False,
             pages: int = 1, after_attempt: Callable[[], None] | None = None,
             deadline: float | None = None) -> Outcome:
        """One bounded read for ``kind``; ``control`` may spend the reserve.

        Returns a known outcome with the payload, an ``unknown`` outcome with
        the disposition as its reason when the budget or the bounded retries
        ran out, or raises :class:`GitHubBudgetError` on a definite refusal.
        """
        kind = self._kind(kind)
        if not callable(request):
            raise GitHubBudgetError("request must be a callable returning a Reply")
        pages = _positive_int(pages, "pages")
        attempts, waited = 0, 0.0
        while True:
            # Retry is a fresh admission. Do not retain capacity while asleep
            # or let simultaneous waiters all spend the first post-reset call.
            reason, probe = self._admit(kind, control, pages)
            if reason is not None:
                return Outcome(UNKNOWN, reason=reason, attempts=attempts)
            try:
                attempts += 1
                reply = request()
                if not isinstance(reply, Reply):
                    raise GitHubBudgetError("request returned something other than a Reply")
                self._observe(kind, reply, probe=probe, pages=pages)
                if after_attempt is not None:
                    after_attempt()
            finally:
                self._release(kind, pages, control=control, probe=probe)
            disposition = classify(reply)
            if disposition == OK:
                return Outcome(OK, payload=reply.payload, attempts=attempts)
            if disposition == REFUSED:
                raise GitHubBudgetError(f"{kind} read refused (HTTP {reply.status})")
            if probe or pages > 1 or attempts >= self.max_attempts:
                return Outcome(UNKNOWN, reason=disposition, attempts=attempts)
            wait = self._wait(kind, disposition, reply)
            if (wait is None or waited + wait >= self.max_wait
                    or deadline is not None and time.monotonic() + wait >= deadline):
                return Outcome(UNKNOWN, reason=disposition, attempts=attempts)
            self._sleep(wait)
            waited += wait

    def snapshot(self) -> dict[str, dict[str, object]]:
        """The last observed remaining and reset per budget, for telemetry."""
        with self._lock:
            return {kind: {"remaining": self._remaining[kind], "reset_at": self._reset[kind],
                           "inflight": self._inflight[kind]} for kind in BUDGETS}

    def _kind(self, kind):
        if kind not in BUDGETS:
            raise GitHubBudgetError(f"unknown budget {kind!r}")
        return kind

    def _admit(self, kind, control, pages):
        """One single-page request may probe a depleted window after reset."""
        with self._lock:
            remaining = self._remaining[kind]
            reset = self._reset[kind]
            active = self._inflight[kind]
            if self._probing[kind]:
                return EXHAUSTED, False
            now = self._clock()
            if self._broker:
                if now < self._cooldown_until[kind]:
                    return THROTTLED, False
                active_control = self._control_inflight[kind]
                if control:
                    if active_control + pages > _BROKER_CONTROL_CONCURRENCY:
                        return "control-busy", False
                elif active - active_control + pages > _BROKER_ROUTINE_CONCURRENCY:
                    return "routine-busy", False
            available = (self.limits[kind] if remaining is None else remaining) - active
            floor = 0 if control else self.reserve[kind]
            probe = False
            if available - pages < floor:
                if (pages != 1 or self._inflight[kind] or reset is None
                        or now < max(reset, self._probe_after[kind])):
                    return (EXHAUSTED if available < pages else "reserve"), False
                # A failed or unmetered probe cannot cause a retry storm.
                self._probe_after[kind] = now + self.secondary_backoff
                self._probing[kind] = True
                probe = True
            self._inflight[kind] += pages
            if control:
                self._control_inflight[kind] += pages
            return None, probe

    def _observe(self, kind, reply, *, probe=False, pages=1):
        with self._lock:
            if self._broker and classify(reply) == THROTTLED:
                until = self._clock() + self._wait(kind, THROTTLED, reply)
                self._cooldown_until[kind] = max(until, self._cooldown_until[kind])
            reset, remaining = reply.reset_at, reply.remaining
            epoch, prior = self._reset[kind], self._remaining[kind]
            if epoch is not None and reset is not None:
                if reset < epoch:
                    return
                if self._broker and reset > epoch and (
                        not epoch <= self._clock() < reset or remaining is None
                        or remaining < 0 or classify(reply) != OK):
                    # An unexpected future window must not postpone the
                    # original probe or seed a larger remaining balance.
                    reset = None
            if reset is not None and reset >= 0:
                self._reset[kind] = reset
            if remaining is None or remaining < 0:
                if self._broker and reply.status != 304:
                    available = self.limits[kind] if prior is None else prior
                    self._remaining[kind] = max(0, available - pages)
                return
            # A late reply in this window may only lower the estimate. A new
            # window or an isolated successful reset probe can replenish it.
            renewed = (epoch is not None and reset is not None and reset > epoch
                       and self._clock() >= epoch)
            if renewed or prior is None:
                self._remaining[kind] = remaining
            elif probe and reply.reset_at is None and classify(reply) == OK:
                self._remaining[kind] = remaining
                self._reset[kind] = None
            else:
                self._remaining[kind] = min(prior, remaining)

    def _release(self, kind, pages, *, control, probe):
        with self._lock:
            self._inflight[kind] -= pages
            if control:
                self._control_inflight[kind] -= pages
            if probe:
                self._probing[kind] = False

    def _wait(self, kind, disposition, reply):
        if disposition == THROTTLED:
            retry_after = reply.retry_after
            return (retry_after if retry_after is not None and retry_after >= 0
                    else self.secondary_backoff)
        if disposition == EXHAUSTED:
            reset = reply.reset_at
            if reset is None:
                reset = self._reset[kind]
            if reset is None:
                return None
            return max(0.0, reset - self._clock())
        if disposition == TRANSIENT:
            # A 5xx clears on its own far sooner than a throttle lifts.
            return self.transient_backoff
        return None


_SHARED: GitHubBudget | None = None
_SHARED_LOCK = threading.Lock()


def shared() -> GitHubBudget:
    """The one process-wide budget for callers with no credential label.

    Production callers that hold a credential use :func:`for_credential`, so
    this is the unscoped default for a bare process-wide coordinator; two
    credentials never reach it.
    """
    global _SHARED
    with _SHARED_LOCK:
        if _SHARED is None:
            _SHARED = GitHubBudget()
        return _SHARED


def budget_for(operation: str) -> str:
    """The budget a named dashboard operation spends; refuses an unknown name."""
    try:
        return OPERATION_BUDGET[operation]
    except KeyError:
        raise GitHubBudgetError(f"unknown dashboard operation {operation!r}") from None


# --- Credential partition --------------------------------------------------
#
# GitHub meters its three quotas per credential, so two tokens on one host are
# two independent buckets: a read under one token must never be admitted
# against — or spend — another's. The partition key is the caller's credential
# scope, the same stable label `otto/boards.py::board_credential_scope` gives a
# board reader and `otto/shared_reads.py::ReadKey.scope` gives a shared
# observation, so a host that already keeps two credentials' cached bodies
# apart keeps their budgets apart too. This module never derives, reads or
# stores a token itself; it keys only on the label the caller already holds.


class CredentialBudget:
    """One credential's budget plus per-operation request accounting.

    ``read`` names the dashboard operation (task flow, pulse, readiness, the
    pull-request checks rollup or a search), admits the read against that
    operation's budget on this credential, and counts the operation's reads and
    upstream requests. Those counts are a delta source for telemetry, not a
    rate meter: the budget, not the counter, bounds the spend, so a caller that
    never reads its deltas still cannot overspend.
    """

    def __init__(self, scope: str, *, budget: GitHubBudget | None = None):
        if not isinstance(scope, str) or not scope:
            raise GitHubBudgetError("a credential scope must be a nonempty string")
        self.scope = scope
        self.budget = budget if budget is not None else GitHubBudget()
        self._lock = threading.Lock()
        self._reads: dict[str, int] = {name: 0 for name in OPERATION_BUDGET}
        self._requests: dict[str, int] = {name: 0 for name in OPERATION_BUDGET}

    def read(self, operation: str, request: Callable[[], Reply], *, control: bool = False,
             pages: int = 1, after_attempt: Callable[[], None] | None = None,
             deadline: float | None = None) -> Outcome:
        """One dashboard operation's bounded read on this credential."""
        kind = budget_for(operation)
        outcome = self.budget.read(kind, request, control=control, pages=pages,
                                   after_attempt=after_attempt, deadline=deadline)
        with self._lock:
            self._reads[operation] += 1
            self._requests[operation] += outcome.attempts * pages
        return outcome

    def deltas(self) -> dict[str, dict[str, int]]:
        """Per-operation ``reads`` and upstream ``requests`` since construction."""
        with self._lock:
            return {operation: {"reads": self._reads[operation],
                                "requests": self._requests[operation]}
                    for operation in OPERATION_BUDGET}

    def snapshot(self) -> dict:
        """One credential's budgets and per-operation deltas, for telemetry."""
        return {"scope": self.scope, "budget": self.budget.snapshot(),
                "operations": self.deltas()}


_CREDENTIALS: dict[str, CredentialBudget] = {}
_QUOTA_OWNERS: dict[str, CredentialBudget] = {}
_CREDENTIALS_LOCK = threading.Lock()


def for_credential(scope: str) -> CredentialBudget:
    """The one budget for one credential context, created on first use.

    Two scopes never share a budget, mirroring the way two tokens never share a
    GitHub quota. ``scope`` is a credential fingerprint, never a token, so the
    returned object is safe to keep in a process-wide registry.
    """
    if not isinstance(scope, str) or not scope:
        raise GitHubBudgetError("a credential scope must be a nonempty string")
    with _CREDENTIALS_LOCK:
        ledger = _CREDENTIALS.get(scope)
        if ledger is None:
            ledger = CredentialBudget(scope)
            _CREDENTIALS[scope] = ledger
        return ledger


def for_quota_owner(owner: str) -> CredentialBudget:
    """Budget for an authenticated provider installation or account.

    Only the broker supplies this opaque identity. Visibility partitions
    remain separate even if rate accounting belongs to the same owner.
    """
    if (not isinstance(owner, str) or not owner.strip() or owner != owner.strip()
            or owner.startswith("ctx-") or owner.lower() in {"unknown", "anonymous"}):
        raise GitHubBudgetError("an independently verified quota owner is required")
    with _CREDENTIALS_LOCK:
        ledger = _QUOTA_OWNERS.get(owner)
        if ledger is None:
            ledger = CredentialBudget("provider-owner:" + owner, budget=GitHubBudget(broker=True))
            _QUOTA_OWNERS[owner] = ledger
        return ledger
