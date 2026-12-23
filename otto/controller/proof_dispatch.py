"""Delegated proof-dispatch contract: schema, admission and audit (Astra §4).

A release Lead may ask the controller to run *proof* for an already-approved
candidate. That request is a **privilege boundary**, not a convenience API: the
controller — never the caller — owns execution authority, and this module fixes
the shape of a permitted request so no caller can smuggle a command in.

What this module is:

* the **request schema** — :class:`ProofDispatchRequest` — an authenticated
  ``lead_role``, a replay-resistant ``request_id``, a fixed numeric ``repo_id``,
  a protected ``ref``, an immutable 40-hex ``sha``, an enumerated
  ``proof_template``, typed ``splits``/``group`` shard parameters and a bounded
  ``lease_minutes``. A caller-supplied ``shell``, ``command``, ``env``,
  ``prompt`` or ``host_id`` is **refused**: the controller selects the isolated
  proof pool, so there is no field in which one could travel; and
* the **admission decision** — :func:`validate_and_admit` — a pure function over
  a :class:`ProofPoolPolicy`, the prior :class:`ProofDispatchAuditRecord`\\ s and
  the current UTC instant. It refuses a replayed ``request_id``, a request over
  the pool's concurrency ceiling, and a request whose projected spend crosses the
  daily ceiling, and it admits otherwise.

What this module is **not**: it executes nothing. There is no subprocess, no
network call, no file write and no host contact. Execution authority waits for
``P4-5a``; until then this is a contract an execution layer can be built behind,
and every rule here is proved by ``tests/test_proof_dispatch_contract.py``.

The module is part of the ``otto.controller`` leaf, so it imports the standard
library and nothing from ``otto.runtime`` or ``otto.cli``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from types import MappingProxyType
from typing import Any, Mapping

__all__ = [
    "DAILY_SPEND_MICROS_MAX",
    "DEFAULT_POOL_POLICY",
    "LEASE_MINUTES_MAX",
    "LEASE_MINUTES_MIN",
    "MAX_SPLITS",
    "MIN_SPLITS",
    "PROTECTED_REF_PATTERN",
    "PROOF_TEMPLATES",
    "ProofDispatchAuditRecord",
    "ProofDispatchRefused",
    "ProofDispatchRequest",
    "ProofPoolPolicy",
    "SHA_PATTERN",
    "TERMINAL_STATUSES",
    "refusal_code",
    "validate_and_admit",
]

#: The proof templates that may be requested, by name. A request names one of
#: these; the template — not the caller — decides what runs, in what image,
#: under what network policy.
PROOF_TEMPLATES = (
    "astrid-agent-unit",
    "astrid-agent-integration",
    "astrid-agent-opt-in",
    "vibecomfy-sweep",
)

#: A protected ref is a release line's ``main``; an unprotected branch (a topic
#: branch, ``main`` itself, or a tag) needs an explicit ``protected`` marker.
PROTECTED_REF_PATTERN = re.compile(r"\Arelease/\d+/main\Z")

#: A commit, exactly: 40 lowercase hexadecimal characters.
SHA_PATTERN = re.compile(r"\A[0-9a-f]{40}\Z")

#: A request identity, exactly: 32 lowercase hexadecimal characters (uuid4 hex).
#: Replay resistance is this identity plus admission's dedupe below.
REQUEST_ID_PATTERN = re.compile(r"\A[0-9a-f]{32}\Z")

#: A role reference: ``role:<workspace>/<name>``.
ROLE_REF_PATTERN = re.compile(r"\Arole:[A-Za-z0-9._-]+/[A-Za-z0-9._-]+\Z")

#: Shard bounds: at least one split, at most :data:`MAX_SPLITS`, ``group`` in
#: ``1..splits``.
MIN_SPLITS = 1
MAX_SPLITS = 32

#: Lease bounds, in minutes: a proof run is short, so a lease is bounded at both
#: ends and can never hold a proof host indefinitely.
LEASE_MINUTES_MIN = 10
LEASE_MINUTES_MAX = 120

#: The largest daily pool spend, in micro-USD, a policy may declare. Micro-USD
#: keeps money in exact integers: no float rounding can admit a request a whole
#: cent over the ceiling, and no binary fraction can hide one under it.
DAILY_SPEND_MICROS_MAX = 1_000_000_000  # $1,000.00

#: Audit states that still occupy a proof slot. A slot is freed by any other
#: state, so a dequeued, failed or retired attempt never wedges the pool.
ACTIVE_STATUSES = frozenset({"ADMITTED", "DISPATCHED", "RUNNING"})

#: Audit states that close an attempt for good.
TERMINAL_STATUSES = frozenset({"COMPLETED", "FAILED", "SETUP_FAILED", "RETIRED", "REFUSED"})

#: The exact refusal codes :func:`validate_and_admit` (and the request
#: validator) raise, so a caller can branch on a stable token rather than on
#: message text. ``refusal_code`` returns the code from any refusal.
_REFUSAL_CODES = (
    "caller_authority_refused",
    "unknown_lead_role",
    "replayed_request",
    "concurrency_ceiling",
    "daily_spend_ceiling",
    "invalid_policy",
)


class ProofDispatchRefused(ValueError):
    """A proof-dispatch request, policy or admission state is refused.

    ``code`` is one of a small closed set, so a caller branches on the token
    and never on the message; ``detail`` names the field or the reason.
    """

    def __init__(self, code: str, detail: str) -> None:
        self.code = code
        self.detail = detail
        super().__init__(f"{code}: {detail}")


def refusal_code(error: BaseException) -> str | None:
    """The refusal code carried by ``error``, or ``None`` if it is not one."""

    code = getattr(error, "code", None)
    return code if isinstance(code, str) and code in _REFUSAL_CODES else None


def _refuse(code: str, detail: str) -> None:
    raise ProofDispatchRefused(code, detail)


def _exact_int(value: Any, name: str, *, minimum: int, maximum: int | None = None) -> int:
    """An exact ``int`` (never a ``bool``, never a ``float``) inside bounds."""

    if isinstance(value, bool) or not isinstance(value, int):
        _refuse("invalid_policy", f"{name} must be an integer, not {type(value).__name__}")
    if value < minimum or (maximum is not None and value > maximum):
        bound = f"{minimum}..{maximum}" if maximum is not None else f">= {minimum}"
        _refuse("invalid_policy", f"{name} must be {bound}, got {value}")
    return value


def _utc(value: Any, name: str) -> datetime:
    """An explicit UTC instant, or a refusal (a naive or offset clock is refused)."""

    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            _refuse("invalid_policy", f"{name} must be an ISO-8601 UTC instant")
    if not isinstance(value, datetime) or value.utcoffset() != timezone.utc.utcoffset(value) \
            or value.utcoffset().total_seconds() != 0:
        _refuse("invalid_policy", f"{name} must carry an explicit UTC offset")
    return value.astimezone(timezone.utc)


@dataclass(frozen=True)
class ProofDispatchRequest:
    """One delegated proof-dispatch request, already authorised by a Lead.

    Every field is validated in :meth:`__post_init__`; constructing a request
    with a bad field **is** the refusal, and no field exists through which a
    caller could name a ``shell``, ``command``, ``env``, ``prompt`` or
    ``host_id`` — those are not par at all. The ``lead_role`` must be in the
    policy's ``allowed_lead_roles``; admission, which holds the policy, checks
    that rather than this schema, because a role allowlist is policy, not shape.
    """

    lead_role: str
    request_id: str
    repo_id: int
    ref: str
    sha: str
    proof_template: str
    splits: int = 1
    group: int = 1
    lease_minutes: int = 30
    protected: bool = False
    #: A caller MAY annotate a request, but never with execution fields; the
    #: values travel in the audit record only and never reach a worker.
    metadata: Mapping[str, str] = field(default_factory=lambda: MappingProxyType({}))

    def __post_init__(self) -> None:
        self._check_caller_authority()
        self._check_lead_role()
        self._check_request_id()
        self._check_repo_id()
        self._check_ref()
        self._check_sha()
        self._check_template()
        self._check_shard()
        self._check_lease()
        self._check_metadata()

    # -- field checks ------------------------------------------------------
    def _check_caller_authority(self) -> None:
        # This module has no ``shell``/``command``/``env``/``prompt``/``host_id``
        # field at all, so a caller cannot supply one: the controller selects the
        # isolated proof pool. A future field with one of these names is refused
        # here, at the seam, rather than reaching a worker.
        for forbidden in ("shell", "command", "env", "prompt", "host_id"):
            if hasattr(self, forbidden):
                _refuse("caller_authority_refused",
                        f"a caller may not supply {forbidden!r}; the controller selects the pool")

    def _check_lead_role(self) -> None:
        if not isinstance(self.lead_role, str) or not ROLE_REF_PATTERN.match(self.lead_role):
            _refuse("unknown_lead_role",
                    f"lead_role must be role:<workspace>/<name>, got {self.lead_role!r}")

    def _check_request_id(self) -> None:
        if not isinstance(self.request_id, str) or not REQUEST_ID_PATTERN.match(self.request_id):
            _refuse("invalid_policy",
                    "request_id must be 32 lowercase hexadecimal characters")

    def _check_repo_id(self) -> None:
        if isinstance(self.repo_id, bool) or not isinstance(self.repo_id, int) or self.repo_id < 1:
            _refuse("invalid_policy", "repo_id must be a fixed positive integer")

    def _check_ref(self) -> None:
        if not isinstance(self.ref, str) or not self.ref:
            _refuse("invalid_policy", "ref must be a non-empty string")
        if self.protected and not PROTECTED_REF_PATTERN.match(self.ref):
            _refuse("invalid_policy",
                    f"protected ref must match release/<N>/main, got {self.ref!r}")

    def _check_sha(self) -> None:
        if not isinstance(self.sha, str) or not SHA_PATTERN.match(self.sha):
            _refuse("invalid_policy",
                    "sha must be exactly 40 lowercase hexadecimal characters")

    def _check_template(self) -> None:
        if self.proof_template not in PROOF_TEMPLATES:
            _refuse("invalid_policy",
                    f"proof_template must be one of {', '.join(PROOF_TEMPLATES)}, "
                    f"got {self.proof_template!r}")

    def _check_shard(self) -> None:
        for name in ("splits", "group"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int):
                _refuse("invalid_policy", f"{name} must be an integer")
        if not MIN_SPLITS <= self.splits <= MAX_SPLITS:
            _refuse("invalid_policy", f"splits must be {MIN_SPLITS}..{MAX_SPLITS}, got {self.splits}")
        if not 1 <= self.group <= self.splits:
            _refuse("invalid_policy", f"group must be 1..splits ({self.splits}), got {self.group}")

    def _check_lease(self) -> None:
        if isinstance(self.lease_minutes, bool) or not isinstance(self.lease_minutes, int):
            _refuse("invalid_policy", "lease_minutes must be an integer")
        if not LEASE_MINUTES_MIN <= self.lease_minutes <= LEASE_MINUTES_MAX:
            _refuse("invalid_policy",
                    f"lease_minutes must be {LEASE_MINUTES_MIN}..{LEASE_MINUTES_MAX}, "
                    f"got {self.lease_minutes}")

    def _check_metadata(self) -> None:
        if not isinstance(self.metadata, Mapping):
            _refuse("invalid_policy", "metadata must be a mapping of strings")
        for key, value in self.metadata.items():
            if not isinstance(key, str) or not isinstance(value, str):
                _refuse("invalid_policy", "metadata keys and values must be strings")
            if key in ("shell", "command", "env", "prompt", "host_id"):
                _refuse("caller_authority_refused",
                        f"metadata may not carry {key!r}; the controller selects the pool")
        object.__setattr__(self, "metadata", MappingProxyType(dict(self.metadata)))

    # -- projection --------------------------------------------------------
    def canonical(self) -> dict[str, Any]:
        """The request as a plain, deterministic mapping (for digests and audit)."""

        return {
            "lead_role": self.lead_role,
            "request_id": self.request_id,
            "repo_id": self.repo_id,
            "ref": self.ref,
            "sha": self.sha,
            "proof_template": self.proof_template,
            "splits": self.splits,
            "group": self.group,
            "lease_minutes": self.lease_minutes,
            "protected": self.protected,
            "metadata": dict(self.metadata),
        }


@dataclass(frozen=True)
class ProofPoolPolicy:
    """The controller's pool policy; the ceiling every admission is judged by.

    ``allowed_lead_roles`` is the authentication *and* authorisation list: a
    ``lead_role`` outside it is refused at admission. ``max_concurrency`` bounds
    how many proof slots may be occupied at once, ``max_daily_spend_micros`` the
    day's spend, ``one_writer_per_host`` forces a single job per host at a time,
    and ``auto_retire_idle_minutes`` retires a host with no active job after
    that idle window.
    """

    allowed_lead_roles: frozenset[str]
    max_concurrency: int
    max_daily_spend_micros: int
    one_writer_per_host: bool = True
    auto_retire_idle_minutes: int = 30

    def __post_init__(self) -> None:
        if not isinstance(self.allowed_lead_roles, frozenset) or not self.allowed_lead_roles:
            _refuse("invalid_policy", "allowed_lead_roles must be a non-empty frozenset")
        for role in self.allowed_lead_roles:
            if not isinstance(role, str) or not ROLE_REF_PATTERN.match(role):
                _refuse("invalid_policy", f"allowed_lead_roles holds a non-role {role!r}")
        _exact_int(self.max_concurrency, "max_concurrency", minimum=1, maximum=1024)
        _exact_int(self.max_daily_spend_micros, "max_daily_spend_micros",
                   minimum=1, maximum=DAILY_SPEND_MICROS_MAX)
        if not isinstance(self.one_writer_per_host, bool):
            _refuse("invalid_policy", "one_writer_per_host must be a boolean")
        _exact_int(self.auto_retire_idle_minutes, "auto_retire_idle_minutes",
                   minimum=1, maximum=24 * 60)

    def authorises(self, lead_role: str) -> bool:
        """Whether ``lead_role`` is an allowlisted, authenticated Lead here."""

        return lead_role in self.allowed_lead_roles


#: The shape of a policy this repository ships for a small proof pool. It names
#: no role that is not ``role:<workspace>/<name>``, and a caller must supply its
#: own allowlist; this default is a shape, not an authority grant.
DEFAULT_POOL_POLICY = ProofPoolPolicy(
    allowed_lead_roles=frozenset({"role:otto-dev/leader"}),
    max_concurrency=4,
    max_daily_spend_micros=200_000_000,  # $200.00
    one_writer_per_host=True,
    auto_retire_idle_minutes=30,
)


@dataclass(frozen=True)
class ProofDispatchAuditRecord:
    """One admitted or refused proof-dispatch attempt, for the audit trail.

    ``host_id`` is written by the **controller** after it selects a host; a
    request never carries one. ``estimated_micros`` is the request's projected
    spend, and ``status`` walks ``ADMITTED`` → ``DISPATCHED`` → ``RUNNING`` →
    ``COMPLETED``/``FAILED``/``SETUP_FAILED``, or ``RETIRED`` when a host is
    retired, or ``REFUSED`` when admission was declined.
    """

    request_id: str
    lead_role: str
    repo_id: int
    ref: str
    sha: str
    proof_template: str
    splits: int
    group: int
    lease_minutes: int
    estimated_micros: int
    status: str
    admitted_at: datetime
    host_id: str | None = None
    refusal_code: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.request_id, str) or not REQUEST_ID_PATTERN.match(self.request_id):
            _refuse("invalid_policy", "audit request_id must be 32 lowercase hexadecimal characters")
        if self.status not in ACTIVE_STATUSES and self.status not in TERMINAL_STATUSES:
            _refuse("invalid_policy", f"unknown audit status {self.status!r}")
        if self.host_id is not None and not isinstance(self.host_id, str):
            _refuse("invalid_policy", "host_id must be a string or None")
        object.__setattr__(self, "admitted_at", _utc(self.admitted_at, "admitted_at"))
        _exact_int(self.estimated_micros, "estimated_micros", minimum=0)

    @property
    def occupies_slot(self) -> bool:
        """Whether this attempt still holds a proof slot."""

        return self.status in ACTIVE_STATUSES


@dataclass(frozen=True)
class ProofDispatchDecision:
    """The pure result of admission: admitted, or refused with a stable code."""

    admitted: bool
    code: str
    detail: str
    request_id: str
    projected_micros: int = 0
    occupied: int = 0

    def as_record_fields(self) -> dict[str, Any]:
        return {"status": "ADMITTED" if self.admitted else "REFUSED",
                "refusal_code": None if self.admitted else self.code}


def _same_day(instant: datetime, now: datetime) -> bool:
    """Whether ``instant`` and ``now`` fall on the same UTC calendar day."""

    return (instant.year, instant.month, instant.day) == (now.year, now.month, now.day)


def _spend_today(records: tuple[ProofDispatchAuditRecord, ...], now: datetime) -> int:
    """Committed spend so far today: every non-refused attempt admitted today."""

    return sum(record.estimated_micros for record in records
               if record.status != "REFUSED" and _same_day(record.admitted_at, now))


def _occupied_slots(records: tuple[ProofDispatchAuditRecord, ...], *, ref: str | None = None) -> int:
    """How many proof slots are held right now, optionally for one host."""

    return sum(1 for record in records if record.occupies_slot
               and (ref is None or record.host_id == ref))


def validate_and_admit(
    request: ProofDispatchRequest,
    policy: ProofPoolPolicy,
    audit: tuple[ProofDispatchAuditRecord, ...] | list[ProofDispatchAuditRecord],
    *,
    now: datetime,
    estimated_micros: int = 0,
    host_id: str | None = None,
    pool_capacity: int | None = None,
) -> ProofDispatchDecision:
    """Decide whether one request may occupy a proof slot, purely.

    The decision reads only its arguments — no clock, no store, no network — so
    the same request, policy, audit trail and instant always decide the same
    way. It refuses, in order:

    * an unauthorised ``lead_role`` (``unknown_lead_role``);
    * a ``request_id`` already present in the audit trail (``replayed_request``
      — replay resistance is the identity plus this check, and it holds even for
      a refused attempt, so a replay cannot be laundered through a retry);
    * a pool already at ``max_concurrency`` (``concurrency_ceiling``), where
      ``pool_capacity`` overrides the policy's ceiling for one call;
    * a request whose spend would push the day past
      ``max_daily_spend_micros`` (``daily_spend_ceiling``).

    ``host_id`` is the controller's own choice of host (never the caller's); when
    ``one_writer_per_host`` is set, a host already holding a slot refuses the
    request, and admission never invents a host that is in use.
    """

    if not isinstance(request, ProofDispatchRequest):
        _refuse("invalid_policy", "request must be a ProofDispatchRequest")
    if not isinstance(policy, ProofPoolPolicy):
        _refuse("invalid_policy", "policy must be a ProofPoolPolicy")
    instant = _utc(now, "now")
    records = tuple(audit)
    for record in records:
        if not isinstance(record, ProofDispatchAuditRecord):
            _refuse("invalid_policy", "audit must hold only ProofDispatchAuditRecord values")

    if not policy.authorises(request.lead_role):
        return ProofDispatchDecision(False, "unknown_lead_role",
                                     f"lead_role {request.lead_role!r} is not allowed",
                                     request.request_id, estimated_micros)

    if any(record.request_id == request.request_id for record in records):
        return ProofDispatchDecision(False, "replayed_request",
                                     f"request_id {request.request_id} was already seen",
                                     request.request_id, estimated_micros)

    ceiling = policy.max_concurrency if pool_capacity is None else pool_capacity
    if pool_capacity is not None:
        _exact_int(pool_capacity, "pool_capacity", minimum=1, maximum=1024)
    occupied = _occupied_slots(records)
    if occupied >= ceiling:
        return ProofDispatchDecision(False, "concurrency_ceiling",
                                     f"{occupied} of {ceiling} proof slots are occupied",
                                     request.request_id, estimated_micros, occupied)

    if host_id is not None and policy.one_writer_per_host and _occupied_slots(records, ref=host_id):
        return ProofDispatchDecision(False, "concurrency_ceiling",
                                     f"host {host_id} already has a writer",
                                     request.request_id, estimated_micros, occupied)

    projected = _spend_today(records, instant) + estimated_micros
    if estimated_micros < 0:
        _refuse("invalid_policy", "estimated_micros must not be negative")
    if projected > policy.max_daily_spend_micros:
        return ProofDispatchDecision(False, "daily_spend_ceiling",
                                     f"${projected / 1e6:.2f} would exceed the "
                                     f"${policy.max_daily_spend_micros / 1e6:.2f} daily ceiling",
                                     request.request_id, projected, occupied)

    return ProofDispatchDecision(True, "admitted",
                                 f"{request.proof_template} shard {request.group}/{request.splits}",
                                 request.request_id, projected, occupied)
