"""MQ-1: one machine, one slot at every level -- the fixed quota contract.

A project may hold a machine only while one durable *reservation* counts it at
every level its accepted assignment names: portfolio, workspace, release and
lane.  This module is the decision, reservation and release contract, exercised
against a fake provider.  It starts no real machine and carries no live limit.

What is trusted, and what is only claimed
-----------------------------------------

A :class:`QuotaRequest` is a set of claims: who is asking, under which role and
session, for which run and target scope.  None of it grants anything.  The
controller re-reads the accepted assignment and the actor's live role binding
from an injected :class:`AuthorityReader`, under the same lock as the write, and
refuses a claim that disagrees.  The policy lives in the protected store, so two
controllers can never decide under different ceilings.  Role names are policy
data: this module knows levels, never an organisation's job titles.

Usage is counted from reservations, never from requesters
---------------------------------------------------------

A reservation is charged to its *target* scope, so who asked, who holds it now
and how many roles that person has cannot change the count.  Allowances bound a
request; they are never added together.  A lane is keyed by its workspace, not
by its release, because a lane can outlive a release and must not gain a second
allowance by crossing one.

Purchase at most once
---------------------

The slot, the worst-case machine-hours, the storage and the provider token are
durable before the provider is called.  A call whose outcome is unknown stays
counted as ``uncertain``; a retry first asks the provider about the original
token and only then repeats the call *with that token*, on which the provider is
required to be idempotent.  One caller at a time owns the launch step, and no
lock is held across a provider call.

A slot comes back once, on evidence
-----------------------------------

Stopping, draining, expiry and time-outs free nothing.  Only a provider readback
that reports the machine terminated or returned to the pool frees the slot, and
replaying it frees nothing more.  Machine-hours are charged at the full approved
lifetime until the hardware is confirmed gone, then settle to the time actually
held; surviving storage stays charged until its deletion is confirmed.
"""

from __future__ import annotations

import fcntl
import hashlib
import json
import math
import os
import re
import stat
import tempfile
import textwrap
import threading
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime, timezone
from types import MappingProxyType
from typing import Callable, Iterable, Mapping, Protocol


SCHEMA = 1
"""Bumped when the on-disk shape changes incompatibly."""

LEVELS = ("portfolio", "workspace", "release", "lane")
"""Quota levels, broadest first."""

COUNTED_STATES = ("reserved", "booting", "active", "stopped_assigned", "draining", "uncertain")
"""States that hold a slot at every applicable level."""

CLOSED_STATES = ("cancelled_before_launch", "released")
"""States that hold no slot. The record, and any surviving cost, is kept."""

LAUNCH_WINDOW_SECONDS = 300
"""How long one caller owns a launch step before another may recover it."""


# --------------------------------------------------------------------------- #
# Refusals. One table: the class of a refusal and what the operator does next.
# --------------------------------------------------------------------------- #

AUTHORITY, PROJECT, POLICY, CAPACITY, BUDGET, IDENTITY, EVIDENCE, CUSTODY = (
    "authority", "project", "policy", "capacity", "budget", "identity", "evidence", "custody")

_ASK = ("post one addressed REQUEST to {approver} with run {run}, the shortfall, duration, reason "
        "and operation {operation}; {approver} consults {consult}")
_OWNER = "Ask the policy owner for a ruling. Nothing here can raise the limit."
_REAPPOINT = "Reopen the current appointment and retry from the live session, or stop."
_FIX_SCOPE = "Request against the scope in the accepted assignment for run {run}."

REFUSALS: Mapping[str, tuple[str, str]] = MappingProxyType({
    "unknown-actor": (AUTHORITY, "Get an appointment for this actor recorded before retrying."),
    "stale-session": (AUTHORITY, _REAPPOINT),
    "stale-generation": (AUTHORITY, _REAPPOINT),
    "stale-holder-epoch": (AUTHORITY, _REAPPOINT),
    "fabricated-role": (AUTHORITY, "Request under a role this actor is actually appointed to."),
    "outside-role-scope": (AUTHORITY, "Have the role accountable for {scope} make the request."),
    "unknown-role": (POLICY, "Ask the policy owner to map this role at this level, or use a mapped role."),
    "role-zero-allowance": (AUTHORITY, "Use an assigned machine under its existing permit, or have an "
                                       "accountable role request one."),
    "delegation-invalid": (AUTHORITY, "Have the delegating role reissue the delegation."),
    "not-authorised": (AUTHORITY, "Have the current holder, cleanup owner or accountable role do this."),
    "unknown-cleanup-owner": (AUTHORITY, "Name a cleanup owner who holds a live appointment."),
    "unapproved-run": (PROJECT, "Get run {run} accepted and assigned first. A queued project is not approval."),
    "fabricated-scope": (PROJECT, _FIX_SCOPE),
    "direct-work-not-approved": (PROJECT, "Assign the run to a lane, or have direct work approved for it."),
    "project-blocked": (PROJECT, "Clear the project's own blocker, then retry. A machine would not help."),
    "policy-missing": (POLICY, "Ask the policy owner to activate a quota policy."),
    "policy-disabled": (POLICY, "New starts are paused. Ask the policy owner. Cleanup still works."),
    "policy-expired": (POLICY, "Ask the policy owner to renew the policy. Cleanup still works."),
    "missing-ceiling": (POLICY, "Ask the policy owner to set a ceiling for {scope}."),
    "zero-ceiling": (POLICY, _OWNER),
    "scope-incomplete": (POLICY, "Correct the assignment so it names every level this policy limits."),
    "unknown-slot": (POLICY, "Use a slot the policy defines. A new name does not add a machine."),
    "host-class-not-allowed": (POLICY, "Request the approved host class."),
    "lease-too-long": (POLICY, "Request a lease within the policy's limit."),
    "lifetime-too-long": (POLICY, "Request a lifetime within the policy's limit."),
    "ceiling-reached": (CAPACITY, "Wait for a verified release in {scope}, or " + _ASK +
                        ". Then retry with the same operation ID."),
    "role-allowance-reached": (CAPACITY, "Wait for a verified release in {scope}, or " + _ASK +
                               ". Then retry with the same operation ID."),
    "storage-exhausted": (BUDGET, "Have retained storage deleted and confirmed, or " + _ASK + "."),
    "machine-hours-exhausted": (BUDGET, "More machine-hours need the policy owner's approval. To raise it, "
                                + _ASK + "."),
    "operation-conflict": (IDENTITY, "Use a new operation ID for a different run or machine."),
    "attempt-finished": (IDENTITY, "That attempt is closed. If a replacement is intended, use a new attempt ID."),
    "inventory-incomplete": (EVIDENCE, "Restore a complete provider inventory, then retry."),
    "scope-moved": (CUSTODY, "Do not use or launch it for the new scope. Have its cleanup owner release it in "
                             "{scope}, or get an authorised transfer. Then request again."),
    "lifetime-over": (CUSTODY, "Do not launch it again. Have its cleanup owner establish with the provider what "
                               "became of the original launch. The slot and cost stay held until then."),
    "disposition-unverified": (EVIDENCE, "Get a provider readback of the machine's final state. "
                                         "The slot stays held until then."),
    "operation-pending": (EVIDENCE, "Retry the original request to settle the launch first."),
    "unknown-reservation": (IDENTITY, "Check the allocation ID against the current inspection."),
    "wrong-state": (IDENTITY, "Inspect the allocation. This step does not apply to its current state."),
})


class QuotaError(ValueError):
    """Malformed quota input or an unusable quota store."""

    def __init__(self, code: str, detail: str) -> None:
        self.code = code
        self.detail = detail
        super().__init__(f"{code}: {detail}")


class QuotaRefused(QuotaError):
    """A well-formed operation the contract does not allow. Nothing was written."""

    def __init__(self, code: str, detail: str, *, scope: str | None = None) -> None:
        self.kind = REFUSALS[code][0]
        self.scope = scope
        super().__init__(code, detail)


def _require(test: bool, code: str, detail: str) -> None:
    if not test:
        raise QuotaError(code, detail)


def _allow(test: bool, code: str, detail: str, *, scope: str | None = None) -> None:
    if not test:
        raise QuotaRefused(code, detail, scope=scope)


_SAFE_TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]*")


def _token(value: object, name: str) -> str:
    """Return ``value`` as an identity token; it can hold no ``/``, so joins are unambiguous."""

    _require(isinstance(value, str) and _SAFE_TOKEN.fullmatch(value) is not None
             and ".." not in value, "invalid-identity",
             f"{name} must match [A-Za-z0-9][A-Za-z0-9._:-]* with no '..'")
    return value


def _count(value: object, name: str, *, minimum: int = 0) -> int:
    _require(type(value) is int and value >= minimum, "invalid-value",
             f"{name} must be an integer of at least {minimum}")
    return value


def _number(value: object, name: str) -> float:
    _require(isinstance(value, (int, float)) and not isinstance(value, bool)
             and math.isfinite(value) and value >= 0, "invalid-value",
             f"{name} must be a finite non-negative number")
    return float(value)


# --------------------------------------------------------------------------- #
# Scope, demand and policy
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class ScopePath:
    """The target of a machine: the levels that will each be charged one slot.

    A level the workspace does not use is ``None``; a flat team is just
    ``ScopePath(None, "studio")``. Only a role over a whole portfolio has no
    workspace: a machine always belongs to one.
    """

    portfolio: str | None
    workspace: str | None
    release: str | None = None
    lane: str | None = None

    def __post_init__(self) -> None:
        for name in LEVELS:
            value = getattr(self, name)
            if value is not None:
                _token(value, name)
        _require(self.workspace is not None
                 or (self.portfolio is not None and self.release is None and self.lane is None),
                 "invalid-value", "a scope needs a workspace, or a portfolio alone")

    def keys(self) -> dict[str, str]:
        """``{level: scope key}`` for every named level, broadest first."""

        return {level: scope_key(level, getattr(self, level), self.workspace)
                for level in LEVELS if getattr(self, level) is not None}

    @property
    def level(self) -> str:
        """The narrowest named level."""

        return list(self.keys())[-1]

    @property
    def key(self) -> str:
        """The key of the narrowest named level."""

        return self.keys()[self.level]


def scope_key(level: str, name: str, workspace: str | None) -> str:
    """The one spelling of a scope: releases and lanes are qualified by workspace only."""

    if level in ("portfolio", "workspace"):
        return f"{level}:{name}"
    return f"{level}:{workspace}/{name}"


def _split_key(key: object) -> tuple[str, str | None, str]:
    """``(level, workspace or None, name)`` of a canonical scope key."""

    _require(isinstance(key, str), "invalid-policy", "a scope key must be text")
    level, _, rest = key.partition(":")
    parts = rest.split("/")
    _require(level in LEVELS and len(parts) == (1 if level in LEVELS[:2] else 2),
             "invalid-policy", f"{key!r} is not a scope key")
    for part in parts:
        _token(part, "scope key")
    return level, (None if level == "portfolio" else parts[0]), parts[-1]


@dataclass(frozen=True)
class DemandKey:
    """What a machine is *for*. At most one live reservation exists per key."""

    workspace: str
    project_run: str
    slot_name: str = "primary"

    def __post_init__(self) -> None:
        for name in ("workspace", "project_run", "slot_name"):
            _token(getattr(self, name), name)

    def __str__(self) -> str:
        return f"{self.workspace}/{self.project_run}/{self.slot_name}"


@dataclass(frozen=True)
class RoleRule:
    """How many machines may be held in a scope when this role asks for one more.

    The rule is keyed by role *and* level, so one role name used at two levels
    is still two rules. Zero means the role can never provision independently.
    """

    role: str
    level: str
    allowance: int

    def __post_init__(self) -> None:
        _token(self.role, "role")
        _require(self.level in LEVELS, "invalid-policy", f"unknown level {self.level!r}")
        _count(self.allowance, "allowance")


@dataclass(frozen=True)
class CostBounds:
    """The approved spend. ``max_machine_hours`` and ``max_storage_gib`` are totals
    for everything in the store; the lease and lifetime limits are per machine.

    Machine-hours accumulate across released work and never reset by themselves.
    Rates price the display only: admission is decided in hours and GiB.
    """

    host_class: str
    hourly_rate_usd: float
    storage_gib_month_usd: float
    max_machine_hours: float
    max_storage_gib: int
    max_lease_seconds: int
    max_total_lifetime_seconds: int

    def __post_init__(self) -> None:
        _token(self.host_class, "host_class")
        for name in ("hourly_rate_usd", "storage_gib_month_usd", "max_machine_hours"):
            object.__setattr__(self, name, _number(getattr(self, name), name))
        _count(self.max_storage_gib, "max_storage_gib")
        _count(self.max_lease_seconds, "max_lease_seconds", minimum=1)
        _count(self.max_total_lifetime_seconds, "max_total_lifetime_seconds", minimum=1)


@dataclass(frozen=True)
class QuotaPolicy:
    """One immutable, versioned set of ceilings, role rules and cost bounds.

    There are no defaults for any limit. ``approver`` and ``consult`` are display
    names for the manual escalation text; they confer no authority.
    """

    version: int
    enabled: bool
    expires_at: float
    ceilings: Mapping[str, int]
    roles: tuple[RoleRule, ...]
    cost: CostBounds
    approver: str
    consult: str
    slots: tuple[str, ...] = ("primary",)

    def __post_init__(self) -> None:
        _count(self.version, "version", minimum=1)
        _require(type(self.enabled) is bool, "invalid-policy", "enabled must be true or false")
        object.__setattr__(self, "expires_at", _number(self.expires_at, "expires_at"))
        for key, ceiling in self.ceilings.items():
            _split_key(key)
            _count(ceiling, f"ceiling for {key}")
        object.__setattr__(self, "ceilings", MappingProxyType(dict(self.ceilings)))
        object.__setattr__(self, "roles", tuple(self.roles))
        object.__setattr__(self, "slots", tuple(self.slots))
        _require(len({(rule.role, rule.level) for rule in self.roles}) == len(self.roles),
                 "invalid-policy", "a role has two rules at one level")
        _require(bool(self.slots) and len(set(self.slots)) == len(self.slots),
                 "invalid-policy", "slots must be distinct and non-empty")
        for slot in self.slots:
            _token(slot, "slot")
        for name in ("approver", "consult"):
            value = getattr(self, name)
            _require(isinstance(value, str) and bool(value.strip()) and value.isprintable(),
                     "invalid-policy", f"{name} must be a display name")

    def rule(self, role: str, level: str) -> RoleRule | None:
        return next((r for r in self.roles if (r.role, r.level) == (role, level)), None)

    def to_dict(self) -> dict:
        return {"version": self.version, "enabled": self.enabled, "expires_at": self.expires_at,
                "ceilings": dict(self.ceilings), "roles": [asdict(rule) for rule in self.roles],
                "cost": asdict(self.cost), "approver": self.approver, "consult": self.consult,
                "slots": list(self.slots)}

    @classmethod
    def from_dict(cls, data: Mapping) -> "QuotaPolicy":
        return cls(**{**data, "roles": tuple(RoleRule(**rule) for rule in data["roles"]),
                      "cost": CostBounds(**data["cost"]), "slots": tuple(data["slots"])})

    @property
    def digest(self) -> str:
        return hashlib.sha256(_json(self.to_dict()).encode("ascii")).hexdigest()


ILLUSTRATIVE_PILOT_ALLOWANCES = MappingProxyType(
    {"portfolio": 40, "workspace": 24, "release": 16, "lane": 12})
"""The example column of the allocation contract. Unapproved: never a live default."""


def illustrative_pilot_policy(*, portfolio: str, workspace: str, release: str, lanes: Iterable[str],
                              roles: Mapping[str, str], zero_roles: Iterable[str], cost: CostBounds,
                              expires_at: float) -> QuotaPolicy:
    """The contract's example matrix as a test fixture. **It grants no live permission.**

    ``roles`` maps each level to the role that provisions there. ``zero_roles``
    are mapped at lane level with no independent provision. The caller supplies
    the role names, cost and expiry; nothing in Otto calls this to obtain a limit.
    """

    names = {"portfolio": (portfolio,), "workspace": (workspace,), "release": (release,),
             "lane": tuple(lanes)}
    allowances = ILLUSTRATIVE_PILOT_ALLOWANCES
    return QuotaPolicy(
        version=1, enabled=True, expires_at=expires_at, cost=cost,
        ceilings={scope_key(level, name, workspace): allowances[level]
                  for level in LEVELS for name in names[level]},
        roles=(*(RoleRule(roles[level], level, allowances[level]) for level in LEVELS),
               *(RoleRule(role, "lane", 0) for role in zero_roles)),
        approver=roles["portfolio"], consult=roles["release"])


# --------------------------------------------------------------------------- #
# Trusted authority facts, and the port that supplies them
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class ProjectAssignment:
    """The accepted assignment of one project run, as its authority records it.

    ``assigned_lane`` is the lane that owns the project and must equal
    ``scope.lane``: an assignment whose two spellings disagree is refused rather
    than charged to the wider scope. Work with no lane additionally needs
    ``direct_lead_allowed``.
    """

    workspace: str
    project_run: str
    project_slug: str
    scope: ScopePath
    state: str
    blocked_reason: str | None = None
    assigned_lane: str | None = None
    direct_lead_allowed: bool = False

    def __post_init__(self) -> None:
        for name in ("workspace", "project_run", "project_slug"):
            _token(getattr(self, name), name)
        _require(self.state in ("runnable", "waiting_machine", "blocked"), "invalid-value",
                 f"unknown project state {self.state!r}")


@dataclass(frozen=True)
class RoleGrant:
    """One role held over one scope, with the custody epoch of *that* role slot.

    ``delegated_by`` names the actor whose broader grant this one depends on. If
    that actor no longer holds a covering grant, neither does this one.
    """

    role: str
    scope: ScopePath
    holder_epoch: int
    delegated_by: str | None = None

    def __post_init__(self) -> None:
        _token(self.role, "role")
        _count(self.holder_epoch, "holder_epoch", minimum=1)
        if self.delegated_by is not None:
            _token(self.delegated_by, "delegated_by")

    @property
    def slot(self) -> str:
        return f"{self.role}@{self.scope.key}"


@dataclass(frozen=True)
class ActorRoleBinding:
    """An actor's live session and every role it currently holds."""

    actor_id: str
    roles: tuple[RoleGrant, ...]
    session_id: str
    generation: int

    def __post_init__(self) -> None:
        _token(self.actor_id, "actor_id")
        _token(self.session_id, "session_id")
        _count(self.generation, "generation", minimum=1)
        object.__setattr__(self, "roles", tuple(self.roles))


class AuthorityReader(Protocol):
    """The assignment and appointment authority. Read-only; never the caller's own input."""

    def assignment(self, demand: DemandKey) -> ProjectAssignment | None: ...

    def binding(self, actor_id: str) -> ActorRoleBinding | None: ...


# --------------------------------------------------------------------------- #
# Requests and reservations
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class ActorClaim:
    """Who the caller says it is, and which of its roles it is acting in.

    ``level`` separates two roles that share a name. Omitted, the narrowest
    matching role that covers the target is used.
    """

    actor_id: str
    role: str
    session_id: str
    generation: int
    holder_epoch: int
    level: str | None = None

    def __post_init__(self) -> None:
        for name in ("actor_id", "role", "session_id"):
            _token(getattr(self, name), name)
        _count(self.generation, "generation", minimum=1)
        _count(self.holder_epoch, "holder_epoch", minimum=1)
        _require(self.level is None or self.level in LEVELS, "invalid-value",
                 f"unknown level {self.level!r}")


@dataclass(frozen=True)
class MachineAsk:
    """One machine and the most it may cost.

    Machine-hours are derived from the lifetime, not asked for separately, so a
    renewable lease cannot spend more than was reserved.
    """

    host_class: str
    lease_seconds: int
    lifetime_seconds: int
    storage_gib: int

    def __post_init__(self) -> None:
        _token(self.host_class, "host_class")
        _count(self.lease_seconds, "lease_seconds", minimum=1)
        _count(self.lifetime_seconds, "lifetime_seconds", minimum=1)
        _count(self.storage_gib, "storage_gib", minimum=1)
        _require(self.lease_seconds <= self.lifetime_seconds, "invalid-value",
                 "a lease cannot be longer than the machine's lifetime")

    @property
    def machine_hours(self) -> float:
        return self.lifetime_seconds / 3600


@dataclass(frozen=True)
class QuotaRequest:
    """A request for the one machine of one project run. Every field is a claim."""

    demand: DemandKey
    scope: ScopePath
    claim: ActorClaim
    operation_id: str
    attempt_id: str
    ask: MachineAsk
    purpose: str = ""
    cleanup_owner: str | None = None

    def __post_init__(self) -> None:
        _token(self.operation_id, "operation_id")
        _token(self.attempt_id, "attempt_id")
        _require(isinstance(self.purpose, str), "invalid-value", "purpose must be text")
        if self.cleanup_owner is not None:
            _token(self.cleanup_owner, "cleanup_owner")

    @property
    def identity(self) -> str:
        return f"{self.operation_id}/{self.attempt_id}"

    @property
    def key(self) -> str:
        """The ``operation_id/attempt_id/generation`` triple used across the worker path."""

        return f"{self.identity}/{self.claim.generation}"


@dataclass(frozen=True)
class Reservation:
    """One durable machine allocation, from reservation through final cleanup."""

    reservation_id: str
    provider_token: str
    demand: DemandKey
    operation_id: str
    attempt_id: str
    generation: int
    project_slug: str
    scope: ScopePath
    state: str
    requester: str
    requester_role: str
    holder: str
    cleanup_owner: str
    purpose: str
    ask: MachineAsk
    hourly_rate_usd: float
    policy_version: int
    policy_digest: str
    reserved_at: float
    #: Other ``operation/attempt`` identities answered with this allocation. They
    #: close with it, so a late redelivery cannot buy a replacement.
    joined: tuple[str, ...] = ()
    launch_tries: int = 0
    launch_deadline: float | None = None
    host_id: str | None = None
    lease_expires_at: float | None = None
    lifetime_expires_at: float | None = None
    released_at: float | None = None
    disposition: str | None = None
    hardware_gone_at: float | None = None
    retained_storage_gib: int = 0
    #: ``(at, state, actor, note)`` for every transition.
    history: tuple[tuple[float, str, str, str], ...] = ()

    @property
    def identity(self) -> str:
        return f"{self.operation_id}/{self.attempt_id}"

    @property
    def counted(self) -> bool:
        return self.state in COUNTED_STATES

    def charged_seconds(self, now: float) -> float:
        """The full approved lifetime (or a longer overrun) until the hardware is gone."""

        if self.state == "cancelled_before_launch":
            return 0
        if self.hardware_gone_at is not None:
            return max(0, self.hardware_gone_at - self.reserved_at)
        return max(self.ask.lifetime_seconds, now - self.reserved_at)

    @property
    def charged_storage_gib(self) -> int:
        return self.ask.storage_gib if self.counted else self.retained_storage_gib

    def lease_ended(self, now: float) -> bool:
        """True while a slot is held past its lease. Expiry itself frees nothing."""

        return self.counted and self.lease_expires_at is not None and now >= self.lease_expires_at

    def launch_unsettled(self, now: float) -> bool:
        """True when a retry should settle the launch: no other caller currently owns that step."""

        return self.state in ("reserved", "uncertain") or (
            self.state == "booting" and (self.host_id is not None or now >= self.launch_deadline))

    def cleanup_reason(self, now: float) -> str | None:
        """Why someone still has to act on this allocation, or ``None``."""

        if self.state == "uncertain":
            return "launch outcome unknown"
        if self.state == "draining":
            return "draining, release not verified"
        if self.lease_ended(now):
            return "lease expired, machine still held"
        if self.state == "released" and self.retained_storage_gib:
            return f"released, {self.retained_storage_gib} GiB still charged"
        if self.state == "released" and self.hardware_gone_at is None:
            return "released to the pool, machine-hours still charged"
        return None

    @classmethod
    def from_dict(cls, data: Mapping) -> "Reservation":
        made = cls(**{**data, "demand": DemandKey(**data["demand"]), "scope": ScopePath(**data["scope"]),
                      "ask": MachineAsk(**data["ask"]), "joined": tuple(data["joined"]),
                      "history": tuple(tuple(entry) for entry in data["history"])})
        _require(made.state in COUNTED_STATES + CLOSED_STATES, "store-unusable",
                 f"unknown reservation state {made.state!r}")
        return made


def _moved(reservation: Reservation, at: float, actor: str, note: str, *,
           state: str | None = None, **changes) -> Reservation:
    state = state or reservation.state
    return replace(reservation, state=state,
                   history=(*reservation.history, (at, state, actor, note)), **changes)


# --------------------------------------------------------------------------- #
# The durable store
# --------------------------------------------------------------------------- #

def _json(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)


@contextmanager
def _lock(path: str):
    """Hold an exclusive advisory lock on an enduring sibling lock file."""

    fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        st = os.fstat(fd)
        _require(st.st_nlink == 1 and stat.S_ISREG(st.st_mode),
                 "store-unusable", "aliased or non-regular lock file")
        fcntl.flock(fd, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)
    finally:
        os.close(fd)


def _publish(path: str, value: object) -> None:
    """Replace ``path`` atomically and durably with ``value``."""

    directory = os.path.dirname(path)
    fd, name = tempfile.mkstemp(prefix=".quota-", dir=directory)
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


@dataclass
class QuotaState:
    """The store's contents. Changes are published only by :meth:`QuotaReservationStore.transact`."""

    revision: int
    policy: QuotaPolicy | None
    #: ``{actor: [session_id, generation]}`` -- the newest session that has written.
    sessions: dict[str, list]
    #: ``{role slot: [actor, holder_epoch]}`` -- the newest holder that has written.
    holders: dict[str, list]
    reservations: dict[str, Reservation]
    dirty: bool = field(default=False, compare=False)

    def put(self, reservation: Reservation) -> Reservation:
        if self.reservations.get(reservation.reservation_id) != reservation:
            self.reservations[reservation.reservation_id] = reservation
            self.dirty = True
        return reservation

    def fence(self, binding: ActorRoleBinding, grant: RoleGrant) -> None:
        """Record this session and role holder, so any older one is refused from now on. Only advances."""

        for table, key, value in (
                (self.sessions, binding.actor_id, [binding.session_id, binding.generation]),
                (self.holders, grant.slot, [binding.actor_id, grant.holder_epoch])):
            if table.get(key, [None, 0])[1] < value[1]:
                table[key] = value
                self.dirty = True

    def used(self, key: str) -> int:
        return sum(1 for r in self.reservations.values() if r.counted and key in r.scope.keys().values())

    def to_dict(self) -> dict:
        return {"schema": SCHEMA, "revision": self.revision,
                "policy": None if self.policy is None else self.policy.to_dict(),
                "sessions": self.sessions, "holders": self.holders,
                "reservations": {key: asdict(r) for key, r in self.reservations.items()}}


class QuotaReservationStore:
    """One JSON file, one ``flock``, one atomic replace per committed change.

    A missing file is an error, never an empty store: an empty store would
    report every slot free. Create it once with :meth:`provision`.
    """

    def __init__(self, path: str | os.PathLike) -> None:
        self.path = os.path.realpath(os.fspath(path))
        self._lock_path = os.path.join(os.path.dirname(self.path),
                                       f".{os.path.basename(self.path)}.lock")

    @classmethod
    def provision(cls, path: str | os.PathLike, policy: QuotaPolicy | None = None) -> "QuotaReservationStore":
        """Create a new, empty store. Refuses to replace an existing one."""

        store = cls(path)
        with _lock(store._lock_path):
            _require(not os.path.exists(store.path), "store-exists", "refusing to reset a quota store")
            _publish(store.path, QuotaState(1, policy, {}, {}, {}).to_dict())
        return store

    def activate_policy(self, policy: QuotaPolicy) -> None:
        """Protected operation: replace the policy with a newer version.

        Existing reservations keep their slots, even above a lowered ceiling.
        """

        def change(state: QuotaState) -> None:
            if state.policy is not None and state.policy.digest == policy.digest:
                return
            _require(state.policy is None or policy.version > state.policy.version,
                     "stale-policy", "a replacement policy needs a higher version")
            state.policy = policy
            state.dirty = True

        self.transact(change)

    def snapshot(self) -> QuotaState:
        """Read the committed state. Takes no lock and creates no file."""

        try:
            fd = os.open(self.path, os.O_RDONLY | os.O_NOFOLLOW)
        except OSError as error:
            raise QuotaError("store-unusable", f"cannot open the quota store: {error}") from error
        with os.fdopen(fd, "r", encoding="ascii") as source:
            _require(os.fstat(source.fileno()).st_nlink == 1, "store-unusable", "aliased quota store")
            try:
                data = json.load(source)
                _require(data["schema"] == SCHEMA, "store-unusable", "unexpected store schema")
                return QuotaState(
                    _count(data["revision"], "revision", minimum=1),
                    None if data["policy"] is None else QuotaPolicy.from_dict(data["policy"]),
                    data["sessions"], data["holders"],
                    {key: Reservation.from_dict(entry) for key, entry in data["reservations"].items()})
            except (KeyError, TypeError, AttributeError, ValueError) as error:
                raise QuotaError("store-unusable", f"malformed quota store: {error}") from error

    def transact(self, change: Callable[[QuotaState], object]):
        """Run ``change`` under the lock; publish once if it changed anything and did not raise."""

        with _lock(self._lock_path):
            state = self.snapshot()
            result = change(state)
            if state.dirty:
                state.revision += 1
                _publish(self.path, state.to_dict())
            return result


# --------------------------------------------------------------------------- #
# The provider port, its counting fake and a controlled clock
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class ProviderHost:
    """A provider readback. ``state`` is pending, running, stopped, terminated or pooled."""

    token: str
    host_id: str
    host_class: str
    state: str
    storage_gib: int


@dataclass(frozen=True)
class InventoryReading:
    """Every machine the provider can see. ``complete`` is false if any page is missing."""

    complete: bool
    hosts: tuple[ProviderHost, ...]


class LaunchRejected(Exception):
    """The provider definitely started nothing for this call."""


class LostReply(Exception):
    """The call may or may not have taken effect."""


class MachineProvider(Protocol):
    """What the controller needs. ``launch`` must be idempotent on ``token``."""

    def launch(self, token: str, host_class: str, storage_gib: int) -> ProviderHost: ...

    def describe(self, token: str) -> ProviderHost | None: ...

    def inventory(self) -> InventoryReading: ...


class FakeMachineProvider:
    """An in-memory provider that counts effects and injects faults in order.

    ``launch_calls`` counts every launch call; ``purchases`` counts machines
    actually created. Reads are not counted because they have no effect.
    """

    FAULTS = ("fail_before_launch", "crash_after_launch_lost_reply", "lost_before_launch")

    def __init__(self) -> None:
        self.launch_calls = 0
        self.purchases = 0
        self.inventory_complete = True
        self.initial_state = "running"
        self._hosts: dict[str, ProviderHost] = {}
        self._faults: list[str] = []
        self._mutex = threading.Lock()

    def inject(self, *faults: str) -> None:
        """Queue one fault for each of the next launch calls."""

        _require(set(faults) <= set(self.FAULTS), "invalid-value", f"unknown fault in {faults}")
        self._faults.extend(faults)

    def launch(self, token: str, host_class: str, storage_gib: int) -> ProviderHost:
        with self._mutex:
            self.launch_calls += 1
            fault = self._faults.pop(0) if self._faults else None
            if fault == "fail_before_launch":
                raise LaunchRejected("injected: rejected before any effect")
            if fault == "lost_before_launch":
                raise LostReply("injected: request lost before the provider saw it")
            if token not in self._hosts:
                self.purchases += 1
                self._hosts[token] = ProviderHost(token, f"host-{self.purchases}", host_class,
                                                  self.initial_state, storage_gib)
            if fault == "crash_after_launch_lost_reply":
                raise LostReply("injected: machine created, reply lost")
            return self._hosts[token]

    def describe(self, token: str) -> ProviderHost | None:
        with self._mutex:
            return self._hosts.get(token)

    def inventory(self) -> InventoryReading:
        with self._mutex:
            return InventoryReading(self.inventory_complete, tuple(self._hosts.values()))

    def set_state(self, token: str, state: str, *, storage_gib: int | None = None) -> None:
        """Act as the operator's console: move a machine, optionally changing its surviving disk."""

        with self._mutex:
            host = self._hosts[token]
            self._hosts[token] = replace(host, state=state, storage_gib=(
                host.storage_gib if storage_gib is None else storage_gib))


class ControlledClock:
    """A clock that moves only when told to."""

    def __init__(self, now: float) -> None:
        self._now = _number(now, "now")

    def __call__(self) -> float:
        return self._now

    def advance(self, seconds: float) -> None:
        self._now += _number(seconds, "seconds")


# --------------------------------------------------------------------------- #
# Decisions and views
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class QuotaDecision:
    """The answer to one request.

    ``granted``: this call reserved the machine. ``existing``: the run already
    had one, returned unchanged. ``waiting``: valid, but a limit is in the way.
    ``refused``: the request itself cannot proceed. ``launch_failed``: the
    provider rejected it before any effect, and the slot and cost were returned.
    A granted machine may still be ``uncertain``: read ``reservation.state``. A
    ``code`` beside a reservation means the slot is held but the launch was
    withheld for that reason.
    """

    outcome: str
    reservation: Reservation | None = None
    code: str | None = None
    detail: str = ""
    limiting_scope: str | None = None


@dataclass(frozen=True)
class ReleaseResult:
    """``freed`` is true only for the one call that returned the slot."""

    freed: bool
    reservation: Reservation


@dataclass(frozen=True)
class LevelUsage:
    """Machines held in one scope against its ceiling (``None``: no ceiling set)."""

    scope: str
    label: str
    used: int
    limit: int | None

    def __str__(self) -> str:
        return f"{self.label} {self.used}/{'unset' if self.limit is None else self.limit}"


@dataclass(frozen=True)
class CleanupItem:
    reservation_id: str
    owner: str
    reason: str


@dataclass(frozen=True)
class InspectionView:
    """A read-only answer to "may this run have a machine, and if not, what now?"."""

    at: float
    store_revision: int
    policy_version: int | None
    policy_expires_at: float | None
    decision: QuotaDecision | None
    kind: str | None
    request: QuotaRequest | None
    levels: tuple[LevelUsage, ...]
    by_state: Mapping[str, int]
    allocations: tuple[Reservation, ...]
    pending_cleanup: tuple[CleanupItem, ...]
    machine_hours_committed: float
    machine_hours_limit: float | None
    compute_committed_usd: float
    storage_gib_committed: int
    storage_gib_limit: int | None
    storage_month_usd: float | None
    ask_usd: float | None
    #: The next lease expiry among the machines shown: when someone must next look.
    next_wake: float | None
    unmanaged_hosts: int
    inventory_complete: bool
    next_action: str

    @property
    def usage_summary(self) -> str:
        return ", ".join(str(level) for level in self.levels)

    @property
    def limiting_scope(self) -> str | None:
        return self.decision.limiting_scope if self.decision else None

    @property
    def limiting_reason(self) -> str | None:
        return self.decision.code if self.decision else None

    @property
    def current_usage(self) -> LevelUsage | None:
        """Usage of the limiting scope."""

        return next((level for level in self.levels if level.scope == self.limiting_scope), None)


# --------------------------------------------------------------------------- #
# The controller
# --------------------------------------------------------------------------- #

_HOST_STATE = MappingProxyType({"pending": "booting", "running": "active", "stopped": "stopped_assigned"})
_GONE = ("terminated", "pooled")


class QuotaController:
    """Decide, reserve, launch once and release once.

    Any number of controllers may share one store and one provider. They keep no
    state of their own, so a restart loses nothing.
    """

    def __init__(self, store: QuotaReservationStore, provider: MachineProvider,
                 authority: AuthorityReader, clock: Callable[[], float]) -> None:
        self._store = store
        self._provider = provider
        self._authority = authority
        self._clock = clock

    # ----- the decision (pure over its inputs) ---------------------------

    def _grant(self, state: QuotaState, claim: ActorClaim,
               scope: ScopePath) -> tuple[ActorRoleBinding, RoleGrant]:
        """Resolve a claim to one live role over ``scope``, or refuse it.

        The claim is checked against the authority *and* against the newest
        session and holder this store has seen, so a controller whose authority
        view lags still cannot act for a superseded holder.
        """

        binding = self._authority.binding(claim.actor_id)
        _allow(binding is not None and binding.actor_id == claim.actor_id, "unknown-actor",
               f"{claim.actor_id} has no recorded appointment")
        _allow(claim.generation == binding.generation, "stale-generation",
               f"generation {claim.generation} is not {claim.actor_id}'s current one")
        _allow(claim.session_id == binding.session_id, "stale-session",
               f"session {claim.session_id} is not {claim.actor_id}'s current one")
        self._require_current(state, binding)

        held = [g for g in binding.roles if g.role == claim.role and claim.level in (None, g.scope.level)]
        _allow(bool(held), "fabricated-role", f"{claim.actor_id} does not hold {claim.role}"
               + (f" at {claim.level} level" if claim.level else ""))
        covering = [g for g in held if g.scope.key in scope.keys().values()]
        _allow(bool(covering), "outside-role-scope",
               f"{claim.actor_id}'s {claim.role} role does not cover {scope.key}", scope=scope.key)
        grant = max(covering, key=lambda g: LEVELS.index(g.scope.level))
        _allow(claim.holder_epoch == grant.holder_epoch and not self._superseded(state, claim.actor_id, grant),
               "stale-holder-epoch", f"epoch {claim.holder_epoch} no longer holds {grant.slot}")
        return binding, grant

    @staticmethod
    def _require_current(state: QuotaState, binding: ActorRoleBinding) -> None:
        """Refuse a binding older than the newest session this store has served for that actor.

        Applies to everyone a decision relies on: the caller, each delegating
        actor and the recipient of a handover. One newer session retires every
        grant read under the older one, whichever role it acted in.
        """

        seen_session, seen_generation = state.sessions.get(binding.actor_id, [binding.session_id, 0])
        _allow(binding.generation >= seen_generation, "stale-generation",
               f"{binding.actor_id}'s generation {binding.generation} has been replaced by {seen_generation}")
        _allow(binding.generation > seen_generation or binding.session_id == seen_session, "stale-session",
               f"{binding.actor_id}'s session {binding.session_id} is not the one in use")

    @staticmethod
    def _superseded(state: QuotaState, actor_id: str, grant: RoleGrant) -> bool:
        seen_actor, seen_epoch = state.holders.get(grant.slot, [actor_id, 0])
        return grant.holder_epoch < seen_epoch or (grant.holder_epoch == seen_epoch and actor_id != seen_actor)

    def _provisioner(self, state: QuotaState, grant: RoleGrant) -> RoleRule:
        """The rule that lets this role hold machines, with its delegation chain verified."""

        _allow(state.policy is not None, "policy-missing", "no quota policy is active")
        rule = state.policy.rule(grant.role, grant.scope.level)
        _allow(rule is not None, "unknown-role",
               f"the policy has no rule for {grant.role} at {grant.scope.level} level")
        _allow(rule.allowance > 0, "role-zero-allowance", f"{grant.role} may not provision independently")
        if grant.delegated_by is not None:
            sponsor = self._authority.binding(grant.delegated_by)
            if sponsor is not None:
                self._require_current(state, sponsor)
            broader = [g for g in (sponsor.roles if sponsor else ())
                       if LEVELS.index(g.scope.level) < LEVELS.index(grant.scope.level)
                       and g.scope.key in grant.scope.keys().values()
                       and not self._superseded(state, grant.delegated_by, g)
                       and (r := state.policy.rule(g.role, g.scope.level)) is not None and r.allowance > 0]
            _allow(bool(broader), "delegation-invalid",
                   f"{grant.delegated_by} holds no broader role that can delegate {grant.slot}")
            # Each step is strictly broader, so the chain ends within the four levels.
            self._provisioner(state, max(broader, key=lambda g: LEVELS.index(g.scope.level)))
        return rule

    def _authorise(self, state: QuotaState, request: QuotaRequest) -> tuple[
            ProjectAssignment, ActorRoleBinding, RoleGrant, RoleRule]:
        """Who may ask, for which run, against which scope. Everything here is re-read."""

        demand = request.demand
        assignment = self._authority.assignment(demand)
        _allow(assignment is not None
               and (assignment.workspace, assignment.project_run) == (demand.workspace, demand.project_run),
               "unapproved-run", f"run {demand.project_run} has no accepted assignment")
        scope = assignment.scope
        _allow(scope.workspace == demand.workspace and scope.lane == assignment.assigned_lane,
               "fabricated-scope", f"the assignment for {demand.project_run} names lane "
               f"{assignment.assigned_lane} but would charge {scope.key}")
        _allow(request.scope == scope, "fabricated-scope",
               f"requested {request.scope.key}, but {demand.project_run} is assigned to {scope.key}")
        _allow(scope.lane is not None or assignment.direct_lead_allowed, "direct-work-not-approved",
               f"{demand.project_run} has no lane and is not approved as direct work")
        binding, grant = self._grant(state, request.claim, scope)
        return assignment, binding, grant, self._provisioner(state, grant)

    @staticmethod
    def _find(state: QuotaState, request: QuotaRequest) -> Reservation | None:
        """The live allocation for this demand.

        Refuses a closed attempt, a reused operation, and an allocation charged
        to a scope the run has since left. ``request.scope`` is already verified
        against the assignment.
        """

        live, closed = None, False
        for r in state.reservations.values():
            identities = (r.identity, *r.joined)
            if r.demand != request.demand:
                _allow(all(i.partition("/")[0] != request.operation_id for i in identities),
                       "operation-conflict", f"operation {request.operation_id} belongs to {r.demand}")
            elif r.counted:
                live = r
            else:
                closed |= request.attempt_id == r.attempt_id or request.identity in r.joined
        _allow(not closed, "attempt-finished",
               f"attempt {request.identity} for {request.demand} is already closed")
        _allow(live is None or request.identity != live.identity or request.ask == live.ask,
               "operation-conflict", f"{request.identity} was already used for a different machine")
        if live is not None and live.scope != request.scope:
            raise QuotaRefused(
                "scope-moved", f"{live.reservation_id} ({live.state.replace('_', ' ')}) is still charged to "
                f"{' / '.join(map(_place, live.scope.keys().values()))}, but the run is now assigned to "
                f"{' / '.join(map(_place, request.scope.keys().values()))}; held by {live.holder}, "
                f"cleanup by {live.cleanup_owner}", scope=live.scope.key)
        return live

    @staticmethod
    def _effect_allowed(state: QuotaState, assignment: ProjectAssignment, inventory: InventoryReading,
                        now: float, reservation: Reservation | None = None) -> None:
        """What must hold at the moment of any billable call, first or repeated.

        Recording a machine the provider already has is not a billable call and
        needs none of this.
        """

        policy = state.policy
        _allow(reservation is None or now < reservation.lifetime_expires_at, "lifetime-over",
               "the approved lifetime ended before a machine was confirmed")
        _allow(policy.enabled, "policy-disabled", f"policy {policy.version} has new starts disabled")
        _allow(now < policy.expires_at, "policy-expired", f"policy {policy.version} has expired")
        _allow(assignment.state != "blocked", "project-blocked",
               f"{assignment.project_slug} is blocked: {assignment.blocked_reason or 'no reason recorded'}")
        _allow(inventory.complete, "inventory-incomplete", "the provider inventory is incomplete")

    def _admit(self, state: QuotaState, request: QuotaRequest, assignment: ProjectAssignment,
               grant: RoleGrant, rule: RoleRule, inventory: InventoryReading, now: float) -> None:
        """Every condition for one *new* reservation, at every applicable level, or a refusal."""

        self._effect_allowed(state, assignment, inventory, now)
        policy, cost, ask, keys = state.policy, state.policy.cost, request.ask, assignment.scope.keys()
        _allow(request.demand.slot_name in policy.slots, "unknown-slot",
               f"the policy defines no slot {request.demand.slot_name!r}")
        limited = {_split_key(key)[0] for key in policy.ceilings}
        for level in LEVELS[:LEVELS.index(assignment.scope.level)]:
            _allow(level not in limited or level in keys, "scope-incomplete",
                   f"this policy limits each {level}, but the assignment names none")
        for key in keys.values():
            _allow(key in policy.ceilings, "missing-ceiling", f"no ceiling is set for {key}", scope=key)
            _allow(policy.ceilings[key] > 0, "zero-ceiling", f"the ceiling for {key} is zero", scope=key)
        owner = request.cleanup_owner
        _allow(owner is None or self._authority.binding(owner) is not None, "unknown-cleanup-owner",
               f"cleanup owner {owner} has no recorded appointment")
        _allow(ask.host_class == cost.host_class, "host-class-not-allowed",
               f"{ask.host_class} is not the approved class {cost.host_class}")
        _allow(ask.lease_seconds <= cost.max_lease_seconds, "lease-too-long",
               f"a lease may last {_duration(cost.max_lease_seconds)} at most")
        _allow(ask.lifetime_seconds <= cost.max_total_lifetime_seconds, "lifetime-too-long",
               f"a machine may live {_duration(cost.max_total_lifetime_seconds)} at most")

        # The tightest level is the one to report; on a tie the broadest, since
        # freeing room below it would not help.
        used = {key: state.used(key) for key in keys.values()}
        tightest = min(keys.values(), key=lambda key: policy.ceilings[key] - used[key])
        _allow(used[tightest] < policy.ceilings[tightest], "ceiling-reached",
               f"{used[tightest]} of {policy.ceilings[tightest]} machines are held", scope=tightest)
        own = grant.scope.key
        _allow(used[own] < rule.allowance, "role-allowance-reached",
               f"{used[own]} machines are held; {grant.role} may take it to {rule.allowance}", scope=own)

        held = state.reservations.values()
        seconds = sum(r.charged_seconds(now) for r in held)
        _allow(seconds + ask.lifetime_seconds <= cost.max_machine_hours * 3600, "machine-hours-exhausted",
               f"{_hours(seconds)} of {cost.max_machine_hours:g} machine-hours are committed; "
               f"this needs {_hours(ask.lifetime_seconds)}")
        gib = sum(r.charged_storage_gib for r in held)
        _allow(gib + ask.storage_gib <= cost.max_storage_gib, "storage-exhausted",
               f"{gib} of {cost.max_storage_gib} GiB are committed; this needs {ask.storage_gib}")

    # ----- request -------------------------------------------------------

    def request(self, request: QuotaRequest) -> QuotaDecision:
        """Return the run's one machine, reserving and launching it if it has none.

        Safe to repeat after any failure. A refusal writes nothing.
        """

        inventory = self._provider.inventory()

        def reserve(state: QuotaState) -> tuple[str, Reservation]:
            now = self._clock()
            assignment, binding, grant, rule = self._authorise(state, request)
            live = self._find(state, request)
            if live is None:
                self._admit(state, request, assignment, grant, rule, inventory, now)
                live = self._new(state, request, assignment, now)
                outcome = "granted"
            else:
                outcome = "existing"
                if request.identity not in (live.identity, *live.joined):
                    live = replace(live, joined=(*live.joined, request.identity))
            state.fence(binding, grant)
            return outcome, state.put(live)

        try:
            outcome, reservation = self._store.transact(reserve)
        except QuotaRefused as refusal:
            return _refusal(refusal)
        try:
            reservation = self._settle(reservation, request, inventory)
        except QuotaRefused as refusal:
            # The slot is safely held; only the billable step was withheld.
            current = self._store.snapshot().reservations[reservation.reservation_id]
            return QuotaDecision(outcome, current, refusal.code, refusal.detail, refusal.scope)
        if reservation.state == "cancelled_before_launch":
            return QuotaDecision("launch_failed", reservation, detail=reservation.history[-1][3])
        return QuotaDecision(outcome, reservation)

    @staticmethod
    def _new(state: QuotaState, request: QuotaRequest, assignment: ProjectAssignment,
             now: float) -> Reservation:
        digest = hashlib.sha256(f"{request.demand}|{request.key}".encode("ascii")).hexdigest()
        actor = request.claim.actor_id
        return Reservation(
            reservation_id=f"alloc-{digest[:16]}",
            provider_token=hashlib.sha256(f"provider|{digest}".encode("ascii")).hexdigest(),
            demand=request.demand, operation_id=request.operation_id, attempt_id=request.attempt_id,
            generation=request.claim.generation, project_slug=assignment.project_slug,
            scope=assignment.scope, state="reserved", requester=actor, requester_role=request.claim.role,
            holder=actor, cleanup_owner=request.cleanup_owner or actor, purpose=request.purpose,
            ask=request.ask, hourly_rate_usd=state.policy.cost.hourly_rate_usd,
            policy_version=state.policy.version, policy_digest=state.policy.digest, reserved_at=now,
            lifetime_expires_at=now + request.ask.lifetime_seconds,
            history=((now, "reserved", actor, "slot, cost and provider token reserved"),))

    def _settle(self, reservation: Reservation, request: QuotaRequest,
                inventory: InventoryReading) -> Reservation:
        """Bring a reservation to a known provider state, buying at most one machine."""

        rid, token, actor = reservation.reservation_id, reservation.provider_token, request.claim.actor_id
        if not reservation.launch_unsettled(self._clock()):
            return reservation
        if reservation.launch_tries:
            host = self._provider.describe(token)
            if host is not None:
                return self._adopt(rid, host, actor)
            if reservation.host_id is not None:
                return reservation      # A machine that was seen is never bought again.

        def take_step(state: QuotaState) -> tuple[Reservation, bool]:
            current, at = state.reservations[rid], self._clock()
            if (current.state, current.launch_tries) != (reservation.state, reservation.launch_tries):
                return current, False   # Another caller took or finished this step.
            assignment, *_ = self._authorise(state, request)
            self._find(state, request)
            self._effect_allowed(state, assignment, inventory, at, current)
            return state.put(_moved(
                current, at, actor, "launch requested", state="booting",
                launch_tries=current.launch_tries + 1,
                launch_deadline=at + LAUNCH_WINDOW_SECONDS)), True

        current, mine = self._store.transact(take_step)
        if not mine:
            return current
        try:
            host = self._provider.launch(token, current.ask.host_class, current.ask.storage_gib)
        except LaunchRejected as error:
            # Only a first call can prove nothing was bought; an earlier one may still have landed.
            state = "cancelled_before_launch" if current.launch_tries == 1 else "uncertain"
            return self._launch_ended(current, state, actor, f"provider rejected the launch: {error}")
        except Exception as error:      # Any other failure leaves the effect unknown.
            return self._launch_ended(current, "uncertain", actor, f"{type(error).__name__}: {error}")
        return self._adopt(rid, host, actor)

    def _launch_ended(self, mine: Reservation, state_name: str, actor: str, note: str) -> Reservation:
        def change(state: QuotaState) -> Reservation:
            current = state.reservations[mine.reservation_id]
            if (current.state, current.launch_tries) != ("booting", mine.launch_tries) or current.host_id:
                return current          # A later try has taken over.
            return state.put(_moved(current, self._clock(), actor, note, state=state_name,
                                    launch_deadline=None))

        return self._store.transact(change)

    def _adopt(self, rid: str, host: ProviderHost, actor: str) -> Reservation:
        """Record the machine the provider reports for this reservation's token."""

        def change(state: QuotaState) -> Reservation:
            current, now = state.reservations[rid], self._clock()
            if current.state not in ("reserved", "booting", "uncertain"):
                return current
            # A machine found already gone still needs a verified release.
            found = _HOST_STATE.get(host.state, "uncertain")
            if (current.state, current.host_id) == (found, host.host_id):
                return current
            lease = current.lease_expires_at or min(now + current.ask.lease_seconds,
                                                    current.lifetime_expires_at)
            return state.put(_moved(current, now, actor, f"provider reports {host.state}", state=found,
                                    host_id=host.host_id, launch_deadline=None, lease_expires_at=lease))

        return self._store.transact(change)

    # ----- after launch: none of these needs a live policy ----------------

    def _manage(self, claim: ActorClaim, reservation_id: str,
                change: Callable[[QuotaState, Reservation, float], Reservation]) -> Reservation:
        """Run one lifecycle step for the holder, cleanup owner or an accountable role."""

        def step(state: QuotaState) -> Reservation:
            current = state.reservations.get(reservation_id)
            _allow(current is not None, "unknown-reservation", f"no allocation {reservation_id}")
            binding, grant = self._grant(state, claim, current.scope)
            if claim.actor_id not in (current.holder, current.cleanup_owner):
                try:
                    self._provisioner(state, grant)
                except QuotaRefused as refusal:
                    raise QuotaRefused("not-authorised", f"{claim.actor_id} neither holds nor is "
                                       f"accountable for {reservation_id} ({refusal.code})") from refusal
            updated = change(state, current, self._clock())
            if updated != current:
                state.fence(binding, grant)
            return state.put(updated)

        return self._store.transact(step)

    def _readback(self, reservation_id: str) -> ProviderHost | None:
        reservation = self._store.snapshot().reservations.get(reservation_id)
        return None if reservation is None else self._provider.describe(reservation.provider_token)

    def cancel(self, claim: ActorClaim, reservation_id: str) -> Reservation:
        """Withdraw a reservation for which no launch was ever attempted."""

        def change(_state: QuotaState, r: Reservation, now: float) -> Reservation:
            if r.state == "cancelled_before_launch":
                return r
            _allow(r.state == "reserved", "wrong-state",
                   f"{r.reservation_id} is {r.state}; a launch may have taken effect")
            return _moved(r, now, claim.actor_id, "withdrawn before launch", state="cancelled_before_launch")

        return self._manage(claim, reservation_id, change)

    def mark_draining(self, claim: ActorClaim, reservation_id: str) -> Reservation:
        """Record that work is being moved off the machine. The slot stays held."""

        def change(_state: QuotaState, r: Reservation, now: float) -> Reservation:
            _allow(r.state in ("active", "stopped_assigned", "draining"), "wrong-state",
                   f"{r.reservation_id} is {r.state}")
            return r if r.state == "draining" else _moved(r, now, claim.actor_id, "drain started",
                                                          state="draining")

        return self._manage(claim, reservation_id, change)

    def mark_stopped_assigned(self, claim: ActorClaim, reservation_id: str) -> Reservation:
        """Record a confirmed stop. The slot, cost and holder do not change."""

        host = self._readback(reservation_id)

        def change(_state: QuotaState, r: Reservation, now: float) -> Reservation:
            _allow(r.state in ("active", "stopped_assigned", "draining"), "wrong-state",
                   f"{r.reservation_id} is {r.state}")
            _allow(host is not None and host.state == "stopped", "disposition-unverified",
                   "the provider does not report this machine stopped")
            return r if r.state == "stopped_assigned" else _moved(
                r, now, claim.actor_id, "stopped, still assigned", state="stopped_assigned")

        return self._manage(claim, reservation_id, change)

    def hand_over(self, claim: ActorClaim, reservation_id: str, to_actor: str) -> Reservation:
        """Change who holds a machine. It is the same machine, charge and scope."""

        def change(state: QuotaState, r: Reservation, now: float) -> Reservation:
            _allow(r.counted, "wrong-state", f"{r.reservation_id} is {r.state}")
            _allow(r.state in ("active", "stopped_assigned", "draining"), "operation-pending",
                   f"{r.reservation_id} is {r.state}; its launch is not settled")
            recipient = self._authority.binding(to_actor)
            _allow(recipient is not None, "unknown-actor", f"{to_actor} has no recorded appointment")
            self._require_current(state, recipient)
            grants = [g for g in recipient.roles if g.scope.key in r.scope.keys().values()
                      and not self._superseded(state, to_actor, g)]
            _allow(bool(grants), "outside-role-scope",
                   f"{to_actor} holds no role covering {r.scope.key}", scope=r.scope.key)
            if r.holder == to_actor:
                return r
            state.fence(recipient, max(grants, key=lambda g: LEVELS.index(g.scope.level)))
            return _moved(r, now, claim.actor_id, f"handed to {to_actor}", holder=to_actor)

        return self._manage(claim, reservation_id, change)

    def confirm_released(self, claim: ActorClaim, reservation_id: str) -> ReleaseResult:
        """Free the slot once, on a readback that the machine is terminated or back in the pool."""

        host = self._readback(reservation_id)
        freed = False

        def change(_state: QuotaState, r: Reservation, now: float) -> Reservation:
            nonlocal freed
            if r.state == "released":
                return r
            _allow(r.counted, "wrong-state", f"{r.reservation_id} is {r.state}")
            _allow(host is not None and host.state in _GONE and r.host_id in (None, host.host_id),
                   "disposition-unverified", "the provider does not report this machine released")
            freed = True
            return _moved(r, now, claim.actor_id, f"release verified: {host.state}", state="released",
                          host_id=host.host_id, released_at=now, disposition=host.state,
                          launch_deadline=None, retained_storage_gib=host.storage_gib,
                          hardware_gone_at=now if host.state == "terminated" else None)

        reservation = self._manage(claim, reservation_id, change)
        return ReleaseResult(freed, reservation)

    def confirm_storage_cleaned(self, claim: ActorClaim, reservation_id: str) -> Reservation:
        """Stop charging what survived a release, once the provider reports it deleted."""

        host = self._readback(reservation_id)

        def change(_state: QuotaState, r: Reservation, now: float) -> Reservation:
            _allow(r.state == "released", "wrong-state", f"{r.reservation_id} is {r.state}")
            if not r.retained_storage_gib and r.hardware_gone_at is not None:
                return r
            _allow(host is not None and host.state == "terminated" and host.storage_gib == 0,
                   "disposition-unverified", "the provider still reports the machine or its storage")
            return _moved(r, now, claim.actor_id, "machine and storage confirmed deleted",
                          retained_storage_gib=0,
                          hardware_gone_at=now if r.hardware_gone_at is None else r.hardware_gone_at)

        return self._manage(claim, reservation_id, change)

    # ----- inspection: reads only ------------------------------------------

    def inspect(self, request: QuotaRequest | None = None, *, workspace: str | None = None) -> InspectionView:
        """What this request would get now, or just what is held.

        The same decision code as :meth:`request` runs against a snapshot. No
        lock, file, reservation, appointment, message or provider effect results.
        """

        state, inventory, now = self._store.snapshot(), self._provider.inventory(), self._clock()
        policy, decision, code = state.policy, None, None
        if request is not None:
            workspace = request.demand.workspace
            try:
                assignment, _, grant, rule = self._authorise(state, request)
                live = self._find(state, request)
                if live is None:
                    self._admit(state, request, assignment, grant, rule, inventory, now)
                    decision = QuotaDecision("granted")
                else:
                    decision = QuotaDecision("existing", live)
                    try:
                        if (live.launch_unsettled(now) and live.host_id is None
                                and (not live.launch_tries
                                     or self._provider.describe(live.provider_token) is None)):
                            self._effect_allowed(state, assignment, inventory, now, live)
                    except QuotaRefused as refusal:
                        decision = QuotaDecision("existing", live, refusal.code, refusal.detail, refusal.scope)
            except QuotaRefused as refusal:
                decision = _refusal(refusal)
            code = decision.code

        hosts = {host.token: host for host in inventory.hosts}
        mismatches = {key: found for key, r in state.reservations.items()
                      if (found := _mismatch(r, hosts.get(r.provider_token), inventory.complete))}

        def pending(r: Reservation) -> str | None:
            if r.reservation_id not in mismatches:
                return r.cleanup_reason(now)
            return (f"recorded {r.state.replace('_', ' ')}; provider reports {mismatches[r.reservation_id]}. "
                    "Slot held until release is confirmed")

        limiting = decision.limiting_scope if decision else None
        shown = tuple(sorted(
            (r for r in state.reservations.values()
             if (r.counted or pending(r))
             and (workspace in (None, r.scope.workspace) or limiting in r.scope.keys().values())),
            key=lambda r: (r.scope.key, r.reserved_at, r.reservation_id)))
        cleanup = tuple(CleanupItem(r.reservation_id, r.cleanup_owner, reason)
                        for r in shown if (reason := pending(r)))
        by_state = {name: sum(1 for r in shown if r.state == name) for name in COUNTED_STATES}
        everything = state.reservations.values()
        gib = sum(r.charged_storage_gib for r in everything)
        leases = [r.lease_expires_at for r in shown
                  if r.counted and r.lease_expires_at is not None and not r.lease_ended(now)]
        ours = {r.provider_token for r in everything}
        return InspectionView(
            at=now, store_revision=state.revision,
            policy_version=policy.version if policy else None,
            policy_expires_at=policy.expires_at if policy else None,
            decision=decision, kind=REFUSALS[code][0] if code else None, request=request,
            levels=self._levels(state, workspace, request),
            by_state=MappingProxyType({**by_state, "pending_cleanup": len(cleanup)}),
            allocations=shown, pending_cleanup=cleanup,
            machine_hours_committed=sum(r.charged_seconds(now) for r in everything) / 3600,
            machine_hours_limit=policy.cost.max_machine_hours if policy else None,
            compute_committed_usd=sum(r.charged_seconds(now) / 3600 * r.hourly_rate_usd for r in everything),
            storage_gib_committed=gib,
            storage_gib_limit=policy.cost.max_storage_gib if policy else None,
            storage_month_usd=gib * policy.cost.storage_gib_month_usd if policy else None,
            ask_usd=request.ask.machine_hours * policy.cost.hourly_rate_usd if policy and request else None,
            next_wake=min(leases, default=None),
            unmanaged_hosts=sum(1 for h in inventory.hosts
                                if h.token not in ours and h.state != "terminated"),
            inventory_complete=inventory.complete,
            next_action=self._next_action(policy, request, decision, now, mismatches, tuple(
                r for r in shown if pending(r)
                and (limiting is None or (r.counted and limiting in r.scope.keys().values())))))

    @staticmethod
    def _levels(state: QuotaState, workspace: str | None,
                request: QuotaRequest | None) -> tuple[LevelUsage, ...]:
        """Every ceiling that concerns this workspace, plus any the request needs and lacks."""

        ceilings = dict(state.policy.ceilings) if state.policy else {}
        keys = {key for key in ceilings if workspace in (None, _split_key(key)[1])
                or (_split_key(key)[0] == "portfolio"
                    and (request is None or key in request.scope.keys().values()))}
        if request is not None:
            keys |= set(request.scope.keys().values())
        ordered = sorted(keys, key=lambda key: (LEVELS.index(_split_key(key)[0]), key))
        levels = [_split_key(key)[0] for key in ordered]
        return tuple(
            LevelUsage(key, name if level == "lane" else level if levels.count(level) == 1
                       else f"{level} {name}", state.used(key), ceilings.get(key))
            for key in ordered for level, _, name in (_split_key(key),))

    @staticmethod
    def _next_action(policy: QuotaPolicy | None, request: QuotaRequest | None,
                     decision: QuotaDecision | None, now: float, mismatches: Mapping[str, str],
                     cleanup: tuple[Reservation, ...]) -> str:
        """``cleanup`` is the pending work that could make room at the limiting scope."""

        code = decision.code if decision else None
        if code is not None:
            advice = REFUSALS[code][1].format(
                approver=policy.approver if policy else "", consult=policy.consult if policy else "",
                run=request.demand.project_run, operation=request.identity,
                scope=_place(decision.limiting_scope or request.scope.key))
            if REFUSALS[code][0] in (CAPACITY, BUDGET) and cleanup:
                owners = ", ".join(sorted({r.cleanup_owner for r in cleanup}))
                advice = f"Check pending cleanup with {owners} first. {advice}"
            return advice
        if decision is None:
            disputed = [f"{r.reservation_id} ({r.cleanup_owner})" for r in cleanup
                        if r.reservation_id in mismatches]
            if disputed:
                return ("Have each cleanup owner confirm the release with the provider: "
                        f"{', '.join(disputed)}. The slots stay held until then.")
            return "Resolve pending cleanup with its owner." if cleanup else "None."
        if decision.outcome == "existing":
            r = decision.reservation
            reported = mismatches.get(r.reservation_id)
            if reported in ("pending", "running"):
                return (f"Do not start new work. The provider reports this machine {reported}. "
                        f"Ask {r.cleanup_owner} to stop it or confirm its release.")
            if reported is not None:
                return (f"Do not start new work. Ask {r.cleanup_owner} to confirm its release with the "
                        "provider. The slot stays held until then.")
            if r.lease_ended(now):
                return (f"Its lease ended at {_stamp(r.lease_expires_at)}. Do not start new work. "
                        f"Ask {r.cleanup_owner} to settle it.")
            if r.launch_unsettled(now):
                return "Retry the request to settle the launch. It cannot buy a second machine."
            if r.state == "booting":
                return f"The launch is in progress. If it has not settled by {_stamp(r.launch_deadline)}, retry."
            if r.state == "active":
                return f"Use the existing machine. Its holder is {r.holder}."
            return (f"Ask its holder, {r.holder}, whether to keep or release it. "
                    "It holds this run's slot until a verified release.")
        return "Submit the request. The limits are checked again at that moment."


_EXPECTED_HOST = MappingProxyType({
    "reserved": ("pending", "running", "stopped"), "booting": ("pending", "running", "stopped"),
    "uncertain": ("pending", "running", "stopped"), "active": ("running",),
    "stopped_assigned": ("stopped",), "draining": ("running", "stopped")})
"""Provider states consistent with each open record. A retry can settle the unlaunched ones."""


def _mismatch(reservation: Reservation, host: ProviderHost | None, complete: bool) -> str | None:
    """What the provider reports, when it contradicts an open record; otherwise ``None``.

    Absence means something only for a machine that was once seen, in an
    inventory with no pages missing.
    """

    if not reservation.counted:
        return None
    if host is None:
        return "missing" if complete and reservation.host_id is not None else None
    return None if host.state in _EXPECTED_HOST[reservation.state] else host.state


def _refusal(refusal: QuotaRefused) -> QuotaDecision:
    outcome = "waiting" if refusal.kind in (CAPACITY, BUDGET) else "refused"
    return QuotaDecision(outcome, None, refusal.code, refusal.detail, refusal.scope)


# --------------------------------------------------------------------------- #
# Operator text
# --------------------------------------------------------------------------- #

_HEADINGS = MappingProxyType({
    AUTHORITY: "REFUSED: this caller may not make this request",
    PROJECT: "REFUSED: this project run is not eligible for a machine",
    POLICY: "REFUSED: the quota policy does not allow this request",
    CAPACITY: "WAITING FOR CAPACITY",
    BUDGET: "WAITING FOR BUDGET",
    IDENTITY: "REFUSED: this operation ID cannot be used here",
    EVIDENCE: "REFUSED: the current state cannot be verified",
    CUSTODY: "REFUSED: this run's existing allocation must be settled first",
})


def _stamp(at: float | None) -> str:
    return "none" if at is None else datetime.fromtimestamp(at, timezone.utc).strftime("%Y-%m-%d %H:%MZ")


def _duration(seconds: float) -> str:
    hours, minutes = divmod(int(seconds) // 60, 60)
    return f"{hours}h{minutes:02d}m" if hours else f"{minutes}m"


def _hours(seconds: float) -> str:
    return f"{round(seconds / 3600, 1):g}"


def _place(key: str) -> str:
    level, _, name = _split_key(key)
    return f"{level} {name}"


def render_preview(view: InspectionView) -> str:
    """The inspection as operator text: the answer, why, what is held, and what to do."""

    decision, request, lines = view.decision, view.request, []
    if decision is None:
        lines.append("MACHINES HELD")
    elif decision.outcome == "granted":
        lines.append("A MACHINE IS AVAILABLE")
    elif decision.outcome == "existing":
        r = decision.reservation
        lines.append(f"THIS RUN ALREADY HOLDS A SLOT: {r.reservation_id} (recorded {r.state.replace('_', ' ')})")
    else:
        lines.append(_HEADINGS[view.kind])
    lines.append("Preview only. Nothing was reserved, started or sent.")
    if request is not None:
        claim, ask = request.claim, request.ask
        lines.append("")
        lines.append(f"Request     run {request.demand.project_run} in {_place(request.scope.key)}, "
                     f"from {claim.actor_id} as {claim.role}")
        lines.append(f"Operation   {request.identity}")
        if decision.outcome == "existing":
            lines.append("Would cost  nothing more: the existing allocation is already charged")
        else:
            price = "" if view.ask_usd is None else f" (${view.ask_usd:.2f})"
            lines.append(f"Would cost  up to {_hours(ask.lifetime_seconds)} machine-hours{price} and "
                         f"{ask.storage_gib} GiB, on one {ask.host_class} host")
        if decision.code is not None:
            where = f"{_place(decision.limiting_scope)}: " if decision.limiting_scope else ""
            lines.append(f"Reason      {where}{decision.detail} [{decision.code}]")
    lines.append("Next step   " + textwrap.fill(view.next_action, 88, break_long_words=False,
                                                  break_on_hyphens=False).replace("\n", "\n" + " " * 12))
    if decision is not None and decision.outcome == "waiting":
        lines.append("            Nothing retries, upgrades or evicts automatically.")

    lines.append("")
    lines.append(f"Held        {view.usage_summary or 'no ceilings are set'}")
    states = [f"{count} {name.replace('_', ' ')}" for name, count in view.by_state.items()
              if count and name != "pending_cleanup"]
    lines.append(f"By state    {', '.join(states) or 'nothing held'}")
    for r in view.allocations:
        status = r.state.replace("_", " ")
        if not r.counted:
            status = f"released {_stamp(r.released_at)}, holds no slot"
        elif r.lease_expires_at is None:
            status += ", no lease yet"
        elif r.lease_ended(view.at):
            status += f", lease EXPIRED {_stamp(r.lease_expires_at)}"
        else:
            status += f", lease ends {_stamp(r.lease_expires_at)}"
        lines.append(f"  {r.reservation_id}  {_place(r.scope.key)}, run {r.demand.project_run}, {status}")
        asked = "" if r.requester == r.holder else f"requested by {r.requester}, "
        lines.append(f"    {'held' if r.counted else 'last held'} by {r.holder}, {asked}"
                     f"cleanup by {r.cleanup_owner}")
    if view.pending_cleanup:
        lines.append(f"Cleanup     {len(view.pending_cleanup)} pending")
        lines.extend(f"  {c.reservation_id}  {c.reason}; ask {c.owner}" for c in view.pending_cleanup)
    else:
        lines.append("Cleanup     none pending")

    lines.append("")
    if view.machine_hours_limit is not None:
        lines.append(f"Budget      {_hours(view.machine_hours_committed * 3600)} of {view.machine_hours_limit:g} "
                     f"machine-hours committed (${view.compute_committed_usd:.2f})")
        lines.append(f"            {view.storage_gib_committed} of {view.storage_gib_limit} GiB committed "
                     f"(${view.storage_month_usd:.2f} a month)")
    expired = sum(1 for r in view.allocations if r.lease_ended(view.at))
    upcoming = None if view.next_wake is None else f"{_stamp(view.next_wake)}, when the next lease ends"
    if expired:
        now = f"now: {expired} {'lease' if expired == 1 else 'leases'} expired"
        upcoming = now if upcoming is None else f"{now}; then {upcoming}"
    lines.append(f"Next check  {upcoming or 'none'}")
    inventory = "complete" if view.inventory_complete else "INCOMPLETE"
    lines.append(f"Inventory   {inventory}; machines outside this quota: {view.unmanaged_hosts}")
    policy = ("none active" if view.policy_version is None
              else f"version {view.policy_version}, expires {_stamp(view.policy_expires_at)}")
    lines.append(f"Policy      {policy}")
    lines.append(f"As of       {_stamp(view.at)}, store revision {view.store_revision}")
    return "\n".join(lines) + "\n"


__all__ = ["ActorClaim", "ActorRoleBinding", "AuthorityReader", "CLOSED_STATES", "COUNTED_STATES",
           "CleanupItem", "ControlledClock", "CostBounds", "DemandKey", "FakeMachineProvider",
           "ILLUSTRATIVE_PILOT_ALLOWANCES", "InspectionView", "InventoryReading", "LAUNCH_WINDOW_SECONDS",
           "LEVELS", "LaunchRejected", "LevelUsage", "LostReply", "MachineAsk", "MachineProvider",
           "ProjectAssignment", "ProviderHost", "QuotaController", "QuotaDecision", "QuotaError",
           "QuotaPolicy", "QuotaRefused", "QuotaRequest", "QuotaReservationStore", "QuotaState",
           "REFUSALS", "ReleaseResult", "Reservation", "RoleGrant", "RoleRule", "ScopePath",
           "illustrative_pilot_policy", "render_preview", "scope_key"]
