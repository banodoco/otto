"""MQ-3: the one protected writer that reserves a machine before it is bought.

``otto.core.machine_quotas`` defines the contract against a JSON store and a
fake provider.  This module is the deployable Fleet half: a protected
configuration, a transactional store that several controllers share, a provider
port and the writer that joins them.  Nothing here reaches AWS, and a provider
that is not a declared fixture is refused unless a verified configuration file
enables production.

The boundary between a write and a purchase
-------------------------------------------

No lock is held across a provider call, so every purchase is bracketed by
commits::

    reserve (slot, full cost, provider token) | launch attempt | last look | provision | confirm

A crash before the attempt leaves ``reserved``: nothing can have been bought.
The attempt itself is committed as ``uncertain``, because from then on the
outcome is unknown until the provider answers.  Both hold the slot.  A retry asks
the provider about the saved token first, and repeats the call only with that
token, inside the period for which the provider honours it.

Every purchase, first or repeated, is judged against the configuration and writer
lease in force at that moment. The last look rereads both immediately before the
call. A writer replaced after it can still send that one call, which the saved
token keeps to one machine; ``metadata`` carries the writer's generation so a
provider can refuse it.

Growing a disk spends too, so it reserves its GiB first and is marked submitted
before the provider hears of it. A submitted growth stays charged until the disk
shows it or the provider positively rejected it: silence is not a refund.

:meth:`FleetQuotaStore.pause_starts` stops all of this for every controller of the
store, running or restarted, and leaves cleanup open.

Slots come back on evidence
---------------------------

A stop, a timeout, an expired lease or a caller's word frees nothing.  Only a
provider readback of ``terminated`` or ``pooled`` does, once.  A transferred
allocation also keeps its donor's slot blocked until the appointment authority
reports the donor's custody ended, or the machine is verifiably released.

A release also retires its generation: no request at or below it can hold a
machine for that demand again, whatever attempt it names.

Who may do what
---------------

Operations that spend, destroy or move a charge ask the injected
:class:`AppointmentAuthority` inside the same transaction as the write.
Operations that only record provider or authority evidence need no permission, so
an independent watcher can still settle cleanup when new starts are refused.

The store is one SQLite file on one host's local disk.  Its write-ahead log does
not work over a network filesystem, so controllers on different hosts cannot
share it.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import stat
import threading
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field, replace
from types import MappingProxyType
from typing import Callable, Iterable, Iterator, Mapping, Protocol

from ..core.machine_quotas import (
    COUNTED_STATES,
    CLOSED_STATES,
    LAUNCH_WINDOW_SECONDS,
    LEVELS,
    REFUSALS,
    CostBounds,
    DemandKey,
    InventoryReading,
    LaunchRejected,
    LostReply,
    MachineAsk,
    ProjectAssignment,
    ProviderHost,
    QuotaError,
    ScopePath,
    scope_key,
)
from .worker_limits import LimitRequest


SCHEMA = 1
"""Bumped when the configuration document changes incompatibly."""

STORE_SCHEMA = 3
"""Bumped when the database shape changes. A store of another shape is refused, not migrated."""

APPLICATION_ID = 0x4F54464C
"""Marks a SQLite file as a fleet quota store."""

PROVIDER_CONTRACT = "machine-provider/1"
"""The :class:`MachineProviderPort` version this writer speaks."""

PROVISION_RETRY_SECONDS = 3600
"""How long after the first attempt a saved token may still be used to buy.

The deployed fleet controller stops retrying an unresolved launch after the same
hour. Past it the slot stays held and only a provider readback can settle it.
"""

BUSY_TIMEOUT_SECONDS = 30
"""How long one writer waits for another's transaction."""

RENEWAL_DEMAND_FRESH_SECONDS = 900
"""How old the evidence of demand may be when a lease is renewed early. Evidence dated later than now is never fresh."""


# --------------------------------------------------------------------------- #
# Refusals
# --------------------------------------------------------------------------- #

FLEET_REFUSALS: Mapping[str, tuple[str, str]] = MappingProxyType({
    **REFUSALS,
    "production-disabled": ("policy", "Use a fixture provider. Enabling production needs the owner's approval."),
    "config-unverified": ("policy", "Load the configuration from its protected file with the owner's digest."),
    "config-digest-mismatch": ("policy", "Stop. Restart on the active configuration, or have the owner "
                                         "activate the new one."),
    "config-agent-writable": ("policy", "Move the configuration where no agent can write it."),
    "config-expired": ("policy", "Ask the owner to renew the configuration. Cleanup still works."),
    "starts-paused": ("policy", "New starts are paused. Ask the owner. Cleanup still works."),
    "provider-contract-mismatch": ("policy", "Use a provider that implements the configured contract."),
    "stale-config": ("policy", "Give the replacement configuration a higher policy version."),
    "writer-fenced": ("authority", "Stop this writer. Another writer or generation holds the lease."),
    "version-conflict": ("identity", "Inspect the allocation again and decide on its current version."),
    "provider-token-expired": ("custody", "Do not launch again. Have the cleanup owner establish what the "
                                          "original launch did. The slot stays held until then."),
    "donor-return-pending": ("custody", "Settle the earlier transfer's donor return first."),
    "transfer-outside-workspace": ("project", "Release the machine and request one in the other workspace."),
    "transfer-no-change": ("identity", "The allocation is already charged to that scope."),
    "slot-not-permitted": ("policy", "Use a slot the configuration defines. A new name does not add a machine."),
    "scope-mismatch": ("project", "Request against the scope in the accepted assignment."),
    "direct-lead-disallowed": ("project", "Assign the run to a lane, or have direct work approved for it."),
    "role-ceiling-reached": ("capacity", "Wait for a verified release in this role's scope, or ask the owner."),
    "policy-tightened": ("policy", "Do not launch. The slot and cost stay held until the reservation is settled."),
    "budget-exceeded": ("budget", "Do not launch. The slot and cost stay held until the reservation is settled."),
    "lifetime-exceeded": ("policy", "Do not launch. The slot and cost stay held until the reservation is settled."),
    "generation-terminated": ("identity", "Reopen the work under a higher generation."),
    "role-not-allowed": ("authority", "Present the role and level of an appointment that has an allowance."),
    "lease-expired": ("custody", "Do not start new work. Have the cleanup owner settle this machine."),
    "renewal-mismatch": ("identity", "Renew only the machine, holder, demand and generation the allocation records."),
    "stale-demand": ("custody", "Renew only on demand seen in the last few minutes. Read the work again first."),
    "stop-requested": ("custody", "A stop was requested. Do not renew; let the stop settle."),
    "lease-at-cap": ("policy", "The lease already reaches the approved lifetime. A longer one is the owner's."),
    "growth-pending": ("custody", "Confirm or cancel the disk growth already reserved first."),
    "disk-growth-uncertain": ("custody", "Do not send it again. Confirm it on a provider readback. It stays "
                                         "charged until then."),
    "unknown-growth": ("identity", "Check the growth ID against the allocation's history."),
})
"""``{code: (kind, operator text)}``: the core refusals plus the ones only a deployed writer meets."""


class FleetQuotaRefused(QuotaError):
    """An operation the contract does not allow."""

    def __init__(self, code: str, detail: str, *, scope: str | None = None) -> None:
        self.kind = FLEET_REFUSALS[code][0]
        self.scope = scope
        super().__init__(code, detail)


def _require(test: bool, code: str, detail: str) -> None:
    if not test:
        raise QuotaError(code, detail)


def _allow(test: bool, code: str, detail: str, *, scope: str | None = None) -> None:
    if not test:
        raise FleetQuotaRefused(code, detail, scope=scope)


_SAFE_TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]*")


def _token(value: object, name: str) -> str:
    _require(isinstance(value, str) and _SAFE_TOKEN.fullmatch(value) is not None and ".." not in value,
             "invalid-identity", f"{name} must match [A-Za-z0-9][A-Za-z0-9._:-]* with no '..'")
    return value


def _json(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)


def _level(key: object) -> str:
    """The level of a canonical scope key, or an error."""

    _require(isinstance(key, str), "invalid-config", "a scope key must be text")
    level, _, rest = key.partition(":")
    outer, _, name = rest.rpartition("/")
    _require(level in LEVELS, "invalid-config", f"{key!r} is not a scope key")
    scope = ScopePath(name if level == "portfolio" else None,
                      None if level == "portfolio" else outer or name,
                      **({level: name} if level in ("release", "lane") else {}))
    _require(scope_key(level, name, scope.workspace) == key, "invalid-config", f"{key!r} is not a scope key")
    return level


# --------------------------------------------------------------------------- #
# Protected configuration
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class ProtectedFleetConfig:
    """The owner's limits, usable only once verified against the owner's digest.

    Constructing one directly drafts a configuration: :meth:`to_bytes` is what
    the owner reviews, pins by SHA-256 and installs. :meth:`load` (a protected
    file) and :meth:`verify` (bytes already in hand) return the verified form a
    writer accepts. ``production_enabled`` is off unless the document says
    otherwise, and only a file loaded by :meth:`load` can enable a live provider.

    Machine-hours are not weighted by host class: approving a larger class
    spends the same hours at a higher price.

    ``role_allowances`` maps ``role@level`` (or ``role`` at any level) to how many
    machines may be held in that role's own scope when it asks for one more. They
    bound a request and are never added together: machines count whoever asked
    for them. When any is set, a role without one may not provision, and a caller
    with several roles must say which it is acting in.
    """

    policy_version: int
    expires_at: float
    ceilings: Mapping[str, int]
    cost_bounds: CostBounds
    allowed_host_classes: tuple[str, ...]
    provider_contract_version: str = PROVIDER_CONTRACT
    production_enabled: bool = False
    allowed_slots: tuple[str, ...] = ("primary",)
    role_allowances: Mapping[str, int] = field(default_factory=dict)
    #: SHA-256 of the exact verified document; ``None`` for a draft.
    digest: str | None = field(init=False, default=None)
    source_path: str | None = field(init=False, default=None)
    #: Verified for cleanup and recovery alone; no start is allowed under it.
    cleanup_only: bool = field(init=False, default=False)

    def __post_init__(self) -> None:
        _require(type(self.policy_version) is int and self.policy_version >= 1, "invalid-config",
                 "policy_version must be a positive integer")
        _require(type(self.expires_at) in (int, float) and 0 <= self.expires_at < float("inf"),
                 "invalid-config", "expires_at must be finite epoch seconds")
        _require(type(self.production_enabled) is bool, "invalid-config",
                 "production_enabled must be true or false")
        _require(isinstance(self.cost_bounds, CostBounds), "invalid-config", "cost_bounds is malformed")
        for key, ceiling in self.ceilings.items():
            _level(key)
            _require(type(ceiling) is int and ceiling >= 0, "invalid-config",
                     f"the ceiling for {key} must be a non-negative integer")
        classes = tuple(self.allowed_host_classes)
        _require(bool(classes) and len(set(classes)) == len(classes), "invalid-config",
                 "allowed_host_classes must be distinct and non-empty")
        for name in classes:
            _token(name, "host class")
        _require(self.cost_bounds.host_class in classes, "invalid-config",
                 "the priced host class is not an allowed one")
        _require(isinstance(self.provider_contract_version, str), "invalid-config",
                 "provider_contract_version must be text")
        slots = tuple(self.allowed_slots)
        _require(not isinstance(self.allowed_slots, str) and bool(slots) and len(set(slots)) == len(slots),
                 "invalid-config", "allowed_slots must be distinct and non-empty")
        for name in slots:
            _token(name, "slot")
        for key, allowance in self.role_allowances.items():
            _require(isinstance(key, str), "invalid-config", "a role allowance key must be text")
            role, at, level = key.partition("@")
            _token(role, "role")
            _require(not at or level in LEVELS, "invalid-config", f"{key!r} is not role@level")
            _require(type(allowance) is int and allowance >= 0, "invalid-config",
                     f"the allowance for {key} must be a non-negative integer")
        object.__setattr__(self, "ceilings", MappingProxyType(dict(self.ceilings)))
        object.__setattr__(self, "allowed_host_classes", classes)
        object.__setattr__(self, "allowed_slots", slots)
        object.__setattr__(self, "role_allowances", MappingProxyType(dict(self.role_allowances)))

    def to_bytes(self) -> bytes:
        """The canonical document to review, digest and install.

        The slot and role fields appear only when set, so a document pinned
        before they existed keeps its digest and its meaning.
        """

        optional: dict[str, object] = {}
        if self.allowed_slots != ("primary",):
            optional["allowed_slots"] = list(self.allowed_slots)
        if self.role_allowances:
            optional["role_allowances"] = dict(self.role_allowances)
        return (_json({
            **optional,
            "schema": SCHEMA, "policy_version": self.policy_version, "expires_at": self.expires_at,
            "ceilings": dict(self.ceilings), "cost_bounds": asdict(self.cost_bounds),
            "allowed_host_classes": list(self.allowed_host_classes),
            "provider_contract_version": self.provider_contract_version,
            "production_enabled": self.production_enabled}) + "\n").encode("ascii")

    @classmethod
    def verify(cls, raw: bytes, expected_sha256: str, *, now: float,
               cleanup_only: bool = False) -> "ProtectedFleetConfig":
        """Parse ``raw`` only if it is exactly the document the owner approved.

        An expired document is refused, except with ``cleanup_only``: existing
        machines must stay recoverable after their policy ends.
        """

        _allow(isinstance(expected_sha256, str) and re.fullmatch(r"[0-9a-f]{64}", expected_sha256) is not None,
               "config-unverified", "an expected SHA-256 digest is required")
        digest = hashlib.sha256(raw).hexdigest()
        _allow(digest == expected_sha256, "config-digest-mismatch",
               f"the configuration's digest is {digest}, not the approved one")
        try:
            data = json.loads(raw, object_pairs_hook=_unique_keys)
            _require(data.pop("schema") == SCHEMA, "invalid-config", "unexpected configuration schema")
            config = cls(**{**data, "cost_bounds": CostBounds(**data["cost_bounds"])})
        except (KeyError, TypeError, AttributeError, UnicodeDecodeError, json.JSONDecodeError) as error:
            raise QuotaError("invalid-config", f"malformed configuration: {error}") from error
        _allow(cleanup_only or now < config.expires_at, "config-expired",
               f"policy {config.policy_version} has expired")
        object.__setattr__(config, "digest", digest)
        object.__setattr__(config, "cleanup_only", cleanup_only)
        return config

    @classmethod
    def load(cls, path: str | os.PathLike, expected_sha256: str, *, agent_roots: Iterable[str | os.PathLike],
             now: float, cleanup_only: bool = False) -> "ProtectedFleetConfig":
        """Read and verify a protected file.

        ``agent_roots`` are the directories agents may edit; at least one must be
        named. The file must be outside them, a plain single-link file owned by
        root or this user, and writable by neither this process's user nor any
        group or others. No directory above it may be replaceable by others.
        """

        given = os.fspath(path)
        directory = os.path.realpath(os.path.dirname(given) or ".")
        actual = os.path.join(directory, os.path.basename(given))
        roots = [os.path.realpath(os.fspath(root)) for root in agent_roots]
        _allow(bool(roots), "config-unverified", "name the agent-editable roots to check against")
        for root in roots:
            _allow(os.path.commonpath([root, actual]) != root, "config-agent-writable",
                   f"the configuration is inside the agent-editable root {root}")
        try:
            above = directory
            while True:
                mode = os.stat(above).st_mode
                _allow(not mode & 0o022 or bool(mode & stat.S_ISVTX), "config-agent-writable",
                       f"others can replace files in {above}")
                if above == os.path.dirname(above):
                    break
                above = os.path.dirname(above)
            fd = os.open(actual, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            with os.fdopen(fd, "rb") as source:
                info = os.fstat(source.fileno())
                writable = 0o222 if info.st_uid == os.geteuid() else 0o022
                _allow(stat.S_ISREG(info.st_mode) and info.st_nlink == 1
                       and info.st_uid in (0, os.geteuid()) and not info.st_mode & writable,
                       "config-agent-writable", "the file is linked, writable or owned by another user")
                raw = source.read()
        except OSError as error:
            raise FleetQuotaRefused("config-unverified", f"cannot read the configuration: {error}") from error
        config = cls.verify(raw, expected_sha256, now=now, cleanup_only=cleanup_only)
        object.__setattr__(config, "source_path", actual)
        return config


def _unique_keys(pairs: list[tuple[str, object]]) -> dict:
    data = dict(pairs)
    _require(len(data) == len(pairs), "invalid-config", "the configuration repeats a key")
    return data


# --------------------------------------------------------------------------- #
# Authority and provider ports
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class AuthorityQuery:
    """One question for the appointment authority: may this actor do this, here, now?

    ``action`` is reserve, cancel, stop, release, grow_disk, handover, transfer or renew.
    For a transfer ``scope`` is the destination and ``donor_scope`` the scope
    giving up the machine; the authority must accept both sides. ``assignment``,
    ``role`` and ``role_level`` are the caller's claims: refuse a false one.
    """

    action: str
    actor: str
    authority_token: str = field(repr=False)
    demand: DemandKey
    scope: ScopePath
    allocation_id: str | None = None
    donor_scope: ScopePath | None = None
    assignment: ProjectAssignment | None = None
    role: str | None = None
    role_level: str | None = None


class AppointmentAuthority(Protocol):
    """The appointment side, injected. Every call runs inside the write transaction.

    An authority that also offers the core ``AuthorityReader`` methods,
    ``assignment(demand)`` and ``binding(actor_id)``, is asked for those facts
    directly, and a claim they do not support is refused. ``authorizes`` must
    refuse a ``role`` or ``role_level`` that is not the one the token stands for:
    only it can tell which of an actor's appointments was presented.
    """

    def authorizes(self, query: AuthorityQuery) -> bool: ...

    def donor_custody_ended(self, allocation_id: str, donor_scope: ScopePath) -> bool:
        """True once the donor's holder is fenced and its work is off the machine."""
        ...


@dataclass(frozen=True)
class StorageReading:
    """Every GiB still billed for one host. Unverified means it could not be established."""

    host_id: str
    gib: int
    verified: bool


class MachineProviderPort(Protocol):
    """The provider boundary. It selects and reads machines; it runs no task.

    ``provision`` must return the same host for the same ``client_token`` for at
    least :data:`PROVISION_RETRY_SECONDS`, must raise ``LaunchRejected`` only when
    nothing was bought, and takes the disk size as ``metadata["storage_gib"]``.
    ``describe_by_token`` must keep reporting a terminated host until its release
    is recorded: absence is not evidence. ``fixture`` is true only for a provider
    that cannot spend.
    """

    fixture: bool
    contract_version: str

    def provision(self, client_token: str, host_class: str, lease_seconds: int,
                  metadata: Mapping[str, str]) -> ProviderHost: ...

    def describe_by_token(self, client_token: str) -> ProviderHost | None: ...

    def list_inventory(self) -> InventoryReading: ...

    def stop_host(self, host_id: str) -> None: ...

    def release_host(self, host_id: str) -> None: ...

    def reconcile_storage(self, host_id: str) -> StorageReading: ...


class InjectedCrash(BaseException):
    """A simulated process death. Not an ``Exception``, so no handler can tidy up after it."""


class FaultInjectingCountingProvider:
    """A deterministic provider that counts effects and fails where told to.

    Pass :meth:`checkpoint` as the writer's ``checkpoint`` to let the write
    boundaries fail too. ``purchases`` counts machines created and ``charges``
    counts billing records opened; ``provision_calls`` counts every attempt.
    """

    fixture = True
    contract_version = PROVIDER_CONTRACT

    #: Boundaries at which the *writer* dies.
    CRASHES = ("fail_before_reserve_write", "fail_after_reserve_before_launch",
               "fail_after_attempt_before_launch", "fail_during_confirm_write",
               "fail_during_release_write", "fail_during_transfer_write")
    #: Outcomes of the paid call itself.
    REPLIES = ("fail_after_launch_before_persist", "lost_before_launch", "reject_launch")

    def __init__(self) -> None:
        self.provision_calls = self.purchases = self.charges = 0
        self.stop_calls = self.release_calls = 0
        self.inventory_complete = True
        self.storage_verified = True
        self.initial_state = "running"
        #: Disk left behind by :meth:`release_host`.
        self.surviving_storage_gib = 0
        self._hosts: dict[str, ProviderHost] = {}
        self._faults: list[str] = []
        self._mutex = threading.Lock()

    def inject(self, *faults: str) -> None:
        """Arm each fault once."""

        _require(set(faults) <= {*self.CRASHES, *self.REPLIES}, "invalid-value", f"unknown fault in {faults}")
        with self._mutex:
            self._faults.extend(faults)

    def _fires(self, fault: str) -> bool:
        if fault not in self._faults:
            return False
        self._faults.remove(fault)
        return True

    def checkpoint(self, boundary: str) -> None:
        with self._mutex:
            if self._fires(boundary):
                raise InjectedCrash(boundary)

    def provision(self, client_token: str, host_class: str, lease_seconds: int,
                  metadata: Mapping[str, str]) -> ProviderHost:
        with self._mutex:
            self.provision_calls += 1
            if self._fires("reject_launch"):
                raise LaunchRejected("injected: rejected before any effect")
            if self._fires("lost_before_launch"):
                raise LostReply("injected: request lost before the provider saw it")
            if client_token not in self._hosts:
                self.purchases += 1
                self.charges += 1
                self._hosts[client_token] = ProviderHost(
                    client_token, f"host-{self.purchases}", host_class, self.initial_state,
                    int(metadata["storage_gib"]))
            if self._fires("fail_after_launch_before_persist"):
                raise LostReply("injected: machine bought, reply lost")
            return self._hosts[client_token]

    def describe_by_token(self, client_token: str) -> ProviderHost | None:
        with self._mutex:
            return self._hosts.get(client_token)

    def list_inventory(self) -> InventoryReading:
        with self._mutex:
            return InventoryReading(self.inventory_complete, tuple(self._hosts.values()))

    def stop_host(self, host_id: str) -> None:
        with self._mutex:
            self.stop_calls += 1
            self._change(host_id, state="stopped")

    def release_host(self, host_id: str) -> None:
        with self._mutex:
            self.release_calls += 1
            self._change(host_id, state="terminated", storage_gib=self.surviving_storage_gib)

    def reconcile_storage(self, host_id: str) -> StorageReading:
        with self._mutex:
            return StorageReading(host_id, self._host(host_id).storage_gib, self.storage_verified)

    def set_host(self, host_id: str, **changes) -> None:
        """Act as the operator's console: change one host's ``state`` or ``storage_gib``."""

        with self._mutex:
            self._change(host_id, **changes)

    def _host(self, host_id: str) -> ProviderHost:
        return next(host for host in self._hosts.values() if host.host_id == host_id)

    def _change(self, host_id: str, **changes) -> None:
        host = self._host(host_id)
        if host.state != "terminated" or "state" not in changes:
            self._hosts[host.token] = replace(host, **changes)


@dataclass(frozen=True)
class PortMapping:
    """How one port method reaches the EC2 fleet transport, and what is still missing."""

    port_method: str
    transport_method: str | None
    gap: str | None


@dataclass(frozen=True)
class Ec2TransportAdapterSpec:
    """The mapping an EC2 adapter must implement. A specification, not a provider.

    No adapter is supplied because the deployed fleet function cannot honour the
    port: each ``gap`` is a promise it does not keep. Fleet Operations owns the
    function, so it owns closing them.
    """

    transport: str = "deploy.aws.driver.ec2_fleet_transport.Ec2FleetTransport"
    contract_version: str = PROVIDER_CONTRACT
    mappings: tuple[PortMapping, ...] = (
        PortMapping("provision", "launch_host",
                    "the function mints its own client token and accepts no caller token, lease or disk size"),
        PortMapping("describe_by_token", "list_hosts",
                    "replies omit the client token, and a terminating host disappears from them"),
        PortMapping("list_inventory", "list_hosts",
                    "no completeness flag or disk size, and listing can write the function's own table"),
        PortMapping("stop_host", "stop_host", None),
        PortMapping("release_host", "terminate_host",
                    "the host is forgotten at shutting-down, before termination can be read back"),
        PortMapping("reconcile_storage", None,
                    "the transport reports no volumes, and the host broker lists attached ones only"),
    )

    @property
    def gaps(self) -> tuple[PortMapping, ...]:
        return tuple(mapping for mapping in self.mappings if mapping.gap is not None)


# --------------------------------------------------------------------------- #
# Requests, allocations and results
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class WriterIdentity:
    """The one logical writer. Controllers that share it share its generation."""

    writer_id: str
    generation: int

    def __post_init__(self) -> None:
        _token(self.writer_id, "writer_id")
        _require(type(self.generation) is int and self.generation >= 1, "invalid-value",
                 "a writer generation must be a positive integer")


@dataclass(frozen=True)
class FleetRequest:
    """A request for the one machine of one demand key."""

    demand: DemandKey
    scope: ScopePath
    identity: LimitRequest
    ask: MachineAsk
    requester: str
    holder: str
    cleanup_owner: str
    authority_token: str = field(repr=False)
    #: Claims, used only where the authority cannot supply the fact itself.
    assignment: ProjectAssignment | None = None
    requester_role: str | None = None
    requester_level: str | None = None

    def __post_init__(self) -> None:
        for name in ("requester", "holder", "cleanup_owner"):
            _token(getattr(self, name), name)
        if self.requester_role is not None:
            _token(self.requester_role, "requester_role")
        _require(self.requester_level in (None, *LEVELS), "invalid-value", "unknown requester level")
        _require(self.scope.workspace == self.demand.workspace, "invalid-value",
                 "the demand and its scope name different workspaces")


@dataclass(frozen=True)
class TransferRequest:
    """An authorised reassignment of one inspected allocation to another scope.

    ``expected_version`` is the allocation version the decision was made on.
    """

    allocation_id: str
    operation_id: str
    expected_version: int
    donor_scope: ScopePath
    target_scope: ScopePath
    new_holder: str
    new_cleanup_owner: str
    authorized_by: str
    authority_token: str = field(repr=False)
    #: The role ``authorized_by`` acts in. Needed when it holds more than one.
    requester_role: str | None = None
    requester_level: str | None = None

    def __post_init__(self) -> None:
        for name in ("operation_id", "new_holder", "new_cleanup_owner", "authorized_by"):
            _token(getattr(self, name), name)
        if self.requester_role is not None:
            _token(self.requester_role, "requester_role")
        _require(self.requester_level in (None, *LEVELS), "invalid-value", "unknown requester level")


@dataclass(frozen=True)
class RenewalRequest:
    """An early renewal of one inspected allocation's lease, at the version it was inspected at.

    ``demand_observed_at`` dates the caller's evidence that the work is still wanted.
    ``provider_host_id``, ``holder``, ``demand`` and ``identity`` must be the ones the allocation records.
    """

    allocation_id: str
    expected_version: int
    demand: DemandKey
    identity: LimitRequest
    provider_host_id: str
    holder: str
    requester: str
    demand_observed_at: float
    authority_token: str = field(repr=False)
    requester_role: str | None = None
    requester_level: str | None = None

    def __post_init__(self) -> None:
        for name in ("allocation_id", "provider_host_id", "holder", "requester"):
            _token(getattr(self, name), name)
        if self.requester_role is not None:
            _token(self.requester_role, "requester_role")
        _require(self.requester_level in (None, *LEVELS), "invalid-value", "unknown requester level")
        _require(type(self.expected_version) is int and self.expected_version >= 1, "invalid-value",
                 "expected_version must be a positive integer")
        _require(type(self.demand_observed_at) in (int, float) and 0 <= self.demand_observed_at < float("inf"),
                 "invalid-value", "demand_observed_at must be finite epoch seconds")


@dataclass(frozen=True)
class LeaseRenewal:
    """The allocation as read back after the one write that renewed it. ``previous_expires_at`` is the old lease end."""

    allocation: FleetAllocation
    previous_expires_at: float


@dataclass(frozen=True)
class FleetAllocation:
    """One durable machine allocation at one version."""

    allocation_id: str
    demand: DemandKey
    identity: LimitRequest
    scope: ScopePath
    state: str
    provider_token: str
    provider_host_id: str | None
    requester: str
    holder: str
    cleanup_owner: str
    ask: MachineAsk
    storage_gib_reserved: int
    retained_storage_gib: int
    launch_tries: int
    first_launch_at: float | None
    launch_deadline: float | None
    lease_expires_at: float | None
    lifetime_expires_at: float
    released_at: float | None
    hardware_gone_at: float | None
    disposition: str | None
    donor_scope: ScopePath | None
    donor_returned: bool
    transfer_operation_id: str | None
    policy_version: int
    config_digest: str
    version: int
    created_at: float
    updated_at: float

    @property
    def counted(self) -> bool:
        return self.state in COUNTED_STATES

    @property
    def donor_blocked(self) -> bool:
        return self.donor_scope is not None and not self.donor_returned

    @property
    def charged_keys(self) -> frozenset[str]:
        """Every scope this machine uses a slot in. A shared parent is one slot, not two."""

        if not self.counted:
            return frozenset()
        donor = self.donor_scope.keys().values() if self.donor_blocked else ()
        return frozenset((*self.scope.keys().values(), *donor))


@dataclass(frozen=True)
class FleetDecision:
    """``outcome`` is granted, existing, waiting, refused or launch_failed.

    A ``code`` beside an allocation means the slot is held but the launch was
    withheld. Read ``allocation.state``: a granted machine may be ``uncertain``.
    """

    outcome: str
    allocation: FleetAllocation | None = None
    code: str | None = None
    detail: str = ""
    limiting_scope: str | None = None


@dataclass(frozen=True)
class FleetRelease:
    """``freed`` is true only for the one call that returned the slot."""

    freed: bool
    allocation: FleetAllocation


@dataclass(frozen=True)
class TransferResult:
    """A refused transfer is recorded, and leaves the allocation exactly as it was."""

    committed: bool
    allocation: FleetAllocation
    code: str | None = None
    detail: str = ""
    limiting_scope: str | None = None


@dataclass(frozen=True)
class DiskGrowth:
    """GiB charged before a disk is grown.

    ``target_gib`` is the total to grow to. ``state`` is reserved; submitted once
    the provider may have been asked, so the effect is unknown; then confirmed,
    cancelled, or closed when the machine was released first.
    """

    growth_id: str
    allocation_id: str
    extra_gib: int
    target_gib: int
    state: str


@dataclass(frozen=True)
class HistoryEvent:
    """One line of the append-only record."""

    sequence: int
    at: float
    allocation_id: str
    event: str
    actor: str
    writer: WriterIdentity
    provider_token: str
    provider_host_id: str | None
    detail: Mapping[str, object]


# --------------------------------------------------------------------------- #
# The durable store
# --------------------------------------------------------------------------- #

def _sql_list(values: Iterable[str]) -> str:
    return "(" + ", ".join(f"'{value}'" for value in values) + ")"


_COUNTED = _sql_list(COUNTED_STATES)

_TABLES = f"""
CREATE TABLE reservations (
    allocation_id TEXT PRIMARY KEY,
    demand_key TEXT NOT NULL,
    operation_id TEXT NOT NULL,
    attempt_id TEXT NOT NULL,
    generation INTEGER NOT NULL,
    scope_json TEXT NOT NULL,
    state TEXT NOT NULL CHECK (state IN {_sql_list(COUNTED_STATES + CLOSED_STATES)}),
    provider_token TEXT NOT NULL UNIQUE,
    provider_host_id TEXT,
    requester TEXT NOT NULL,
    holder TEXT NOT NULL,
    cleanup_owner TEXT NOT NULL,
    host_class TEXT NOT NULL,
    lease_seconds INTEGER NOT NULL,
    lifetime_seconds INTEGER NOT NULL,
    storage_gib_asked INTEGER NOT NULL,
    machine_hours_reserved REAL GENERATED ALWAYS AS (lifetime_seconds / 3600.0) VIRTUAL,
    storage_gib_reserved INTEGER NOT NULL,
    retained_storage_gib INTEGER NOT NULL DEFAULT 0,
    launch_tries INTEGER NOT NULL DEFAULT 0,
    first_launch_at REAL,
    launch_deadline REAL,
    lease_expires_at REAL,
    lifetime_expires_at REAL NOT NULL,
    released_at REAL,
    hardware_gone_at REAL,
    disposition TEXT,
    donor_scope_json TEXT,
    donor_returned INTEGER NOT NULL DEFAULT 0,
    transfer_operation_id TEXT,
    policy_version INTEGER NOT NULL,
    config_digest TEXT NOT NULL,
    version INTEGER NOT NULL,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE UNIQUE INDEX one_live_machine_per_demand ON reservations (demand_key) WHERE state IN {_COUNTED};
CREATE UNIQUE INDEX one_live_allocation_per_host ON reservations (provider_host_id)
    WHERE provider_host_id IS NOT NULL AND state IN {_COUNTED};
CREATE TABLE request_identities (
    operation_id TEXT NOT NULL,
    attempt_id TEXT NOT NULL,
    allocation_id TEXT NOT NULL REFERENCES reservations (allocation_id),
    generation INTEGER NOT NULL,
    PRIMARY KEY (operation_id, attempt_id)
);
CREATE TABLE terminated_generations (
    demand_key TEXT PRIMARY KEY,
    max_terminated_generation INTEGER NOT NULL,
    terminated_allocation_id TEXT NOT NULL REFERENCES reservations (allocation_id),
    terminated_at REAL NOT NULL
);
CREATE TABLE disk_growths (
    growth_id TEXT PRIMARY KEY,
    allocation_id TEXT NOT NULL REFERENCES reservations (allocation_id),
    extra_gib INTEGER NOT NULL CHECK (extra_gib > 0),
    target_gib INTEGER NOT NULL,
    state TEXT NOT NULL CHECK (state IN ('reserved', 'submitted', 'confirmed', 'cancelled', 'closed')),
    updated_at REAL NOT NULL
);
CREATE UNIQUE INDEX one_unsettled_growth_per_allocation ON disk_growths (allocation_id)
    WHERE state IN ('reserved', 'submitted');
CREATE TABLE provider_history (
    sequence INTEGER PRIMARY KEY AUTOINCREMENT,
    at REAL NOT NULL,
    allocation_id TEXT NOT NULL REFERENCES reservations (allocation_id),
    event TEXT NOT NULL,
    actor TEXT NOT NULL,
    writer_id TEXT NOT NULL,
    writer_generation INTEGER NOT NULL,
    provider_token TEXT NOT NULL,
    provider_host_id TEXT,
    detail_json TEXT NOT NULL
);
CREATE TABLE writer_lease (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    writer_id TEXT NOT NULL,
    generation INTEGER NOT NULL,
    policy_version INTEGER NOT NULL,
    config_digest TEXT NOT NULL,
    granted_at REAL NOT NULL,
    starts_paused INTEGER NOT NULL DEFAULT 0 CHECK (starts_paused IN (0, 1)),
    pause_reason TEXT,
    paused_at REAL,
    paused_by TEXT
);
CREATE TABLE fenced_writers (
    writer_id TEXT NOT NULL,
    generation INTEGER NOT NULL,
    reason TEXT NOT NULL,
    fenced_at REAL NOT NULL,
    PRIMARY KEY (writer_id, generation)
);
CREATE TRIGGER history_is_never_edited BEFORE UPDATE ON provider_history
    BEGIN SELECT RAISE(ABORT, 'provider history is append-only'); END;
CREATE TRIGGER history_is_never_deleted BEFORE DELETE ON provider_history
    BEGIN SELECT RAISE(ABORT, 'provider history is append-only'); END;
CREATE TRIGGER reservations_are_never_deleted BEFORE DELETE ON reservations
    BEGIN SELECT RAISE(ABORT, 'reservations are closed, never deleted'); END;
CREATE TRIGGER terminations_are_never_deleted BEFORE DELETE ON terminated_generations
    BEGIN SELECT RAISE(ABORT, 'a terminated generation stays terminated'); END;
CREATE TRIGGER terminations_never_go_back BEFORE UPDATE ON terminated_generations
    WHEN NEW.max_terminated_generation < OLD.max_terminated_generation OR NEW.demand_key != OLD.demand_key
    BEGIN SELECT RAISE(ABORT, 'a terminated generation stays terminated'); END;
PRAGMA application_id = {APPLICATION_ID};
PRAGMA user_version = {STORE_SCHEMA};
"""


def _terminated_generation(db: sqlite3.Connection, demand: DemandKey) -> int:
    row = db.execute("SELECT max_terminated_generation FROM terminated_generations WHERE demand_key = ?",
                     (str(demand),)).fetchone()
    return -1 if row is None else row[0]


def _growth(db: sqlite3.Connection, growth_id: str) -> DiskGrowth | None:
    row = db.execute("SELECT growth_id, allocation_id, extra_gib, target_gib, state FROM disk_growths "
                     "WHERE growth_id = ?", (growth_id,)).fetchone()
    return None if row is None else DiskGrowth(*row)


def _scope_json(scope: ScopePath) -> str:
    return _json(asdict(scope))


def _allocation(row: sqlite3.Row) -> FleetAllocation:
    donor = row["donor_scope_json"]
    same_name = ("allocation_id", "state", "provider_token", "provider_host_id", "requester", "holder",
                 "cleanup_owner", "storage_gib_reserved", "retained_storage_gib", "launch_tries",
                 "first_launch_at", "launch_deadline", "lease_expires_at", "lifetime_expires_at",
                 "released_at", "hardware_gone_at", "disposition", "transfer_operation_id",
                 "policy_version", "config_digest", "version", "created_at", "updated_at")
    return FleetAllocation(
        demand=DemandKey(*row["demand_key"].split("/")),
        identity=LimitRequest(row["operation_id"], row["attempt_id"], row["generation"]),
        scope=ScopePath(**json.loads(row["scope_json"])),
        ask=MachineAsk(row["host_class"], row["lease_seconds"], row["lifetime_seconds"],
                       row["storage_gib_asked"]),
        donor_scope=None if donor is None else ScopePath(**json.loads(donor)),
        donor_returned=bool(row["donor_returned"]), **{name: row[name] for name in same_name})


class FleetTransaction:
    """One ``BEGIN IMMEDIATE`` transaction: every read here is current until commit."""

    def __init__(self, connection: sqlite3.Connection, writer: WriterIdentity) -> None:
        self._db = connection
        self._writer = writer

    def require(self, allocation_id: str) -> FleetAllocation:
        row = self._db.execute("SELECT * FROM reservations WHERE allocation_id = ?", (allocation_id,)).fetchone()
        _allow(row is not None, "unknown-reservation", f"no allocation {allocation_id}")
        return _allocation(row)

    def live(self) -> list[FleetAllocation]:
        return [_allocation(row) for row in
                self._db.execute(f"SELECT * FROM reservations WHERE state IN {_COUNTED}")]

    def live_for(self, demand: DemandKey) -> FleetAllocation | None:
        row = self._db.execute(f"SELECT * FROM reservations WHERE demand_key = ? AND state IN {_COUNTED}",
                               (str(demand),)).fetchone()
        return None if row is None else _allocation(row)

    def answered(self, operation_id: str) -> dict[str, FleetAllocation]:
        """``{attempt_id: allocation}`` for every request already answered under this operation."""

        return {row["answered_attempt"]: _allocation(row) for row in self._db.execute(
            "SELECT r.*, i.attempt_id AS answered_attempt FROM request_identities i "
            "JOIN reservations r USING (allocation_id) WHERE i.operation_id = ?", (operation_id,))}

    def attempt_closed(self, demand: DemandKey, attempt_id: str) -> bool:
        return self._db.execute(
            f"SELECT 1 FROM reservations WHERE demand_key = ? AND attempt_id = ? AND state NOT IN {_COUNTED}",
            (str(demand), attempt_id)).fetchone() is not None

    def committed(self, now: float) -> tuple[float, int]:
        """``(machine seconds, GiB)`` committed by every allocation ever made.

        A machine costs its whole approved lifetime, or longer if it overran,
        until its hardware is confirmed gone; then the time it was held.
        """

        seconds, gib = self._db.execute(f"""
            SELECT COALESCE(SUM(CASE
                       WHEN state = 'cancelled_before_launch' THEN 0
                       WHEN hardware_gone_at IS NOT NULL THEN MAX(0, hardware_gone_at - created_at)
                       ELSE MAX(lifetime_seconds, ? - created_at) END), 0),
                   COALESCE(SUM(CASE WHEN state IN {_COUNTED} THEN storage_gib_reserved
                                     ELSE retained_storage_gib END), 0)
            FROM reservations""", (now,)).fetchone()
        return seconds, gib

    def charged_machines(self) -> frozenset[str]:
        """The token and host id of every machine this store charges for, held or released.

        A withdrawn reservation charges nothing, so a machine found under its token is not here.
        """

        return frozenset(value for row in self._db.execute(
            "SELECT provider_token, provider_host_id FROM reservations WHERE state != 'cancelled_before_launch'")
            for value in row if value is not None)

    def pause(self) -> str | None:
        """Who paused new starts and why, or ``None``."""

        row = self._db.execute("SELECT paused_by, pause_reason FROM writer_lease WHERE starts_paused").fetchone()
        return None if row is None else f"new starts were paused by {row[0]}: {row[1]}"

    def insert(self, **columns) -> FleetAllocation:
        self._db.execute(f"INSERT INTO reservations ({', '.join(columns)}, version) "
                         f"VALUES ({', '.join('?' * len(columns))}, 1)", tuple(columns.values()))
        allocation = self.require(columns["allocation_id"])
        self.answer(allocation.identity, allocation.allocation_id)
        return allocation

    def answer(self, identity: LimitRequest, allocation_id: str) -> None:
        """Remember that this request was answered with this allocation, at its highest generation."""

        self._db.execute(
            "INSERT INTO request_identities (operation_id, attempt_id, allocation_id, generation) "
            "VALUES (?, ?, ?, ?) ON CONFLICT (operation_id, attempt_id) DO UPDATE "
            "SET generation = excluded.generation WHERE excluded.generation > generation",
            (identity.operation_id, identity.attempt_id, allocation_id, identity.generation))

    def terminated_generation(self, demand: DemandKey) -> int:
        return _terminated_generation(self._db, demand)

    def terminate(self, allocation: FleetAllocation, now: float) -> None:
        """Retire every generation that used this allocation."""

        self._db.execute(
            "INSERT INTO terminated_generations SELECT ?, MAX(generation), allocation_id, ? "
            "FROM request_identities WHERE allocation_id = ? "
            "ON CONFLICT (demand_key) DO UPDATE SET max_terminated_generation = excluded.max_terminated_generation, "
            "terminated_allocation_id = excluded.terminated_allocation_id, terminated_at = excluded.terminated_at "
            "WHERE excluded.max_terminated_generation > max_terminated_generation",
            (str(allocation.demand), now, allocation.allocation_id))

    def last_event(self, allocation_id: str, event: str) -> tuple[WriterIdentity, dict] | None:
        """``(writer, detail)`` of the newest such event."""

        row = self._db.execute("SELECT writer_id, writer_generation, detail_json FROM provider_history "
                               "WHERE allocation_id = ? AND event = ? ORDER BY sequence DESC LIMIT 1",
                               (allocation_id, event)).fetchone()
        return None if row is None else (WriterIdentity(row[0], row[1]), json.loads(row[2]))

    def growth(self, growth_id: str) -> DiskGrowth | None:
        return _growth(self._db, growth_id)

    def growth_count(self, allocation_id: str) -> int:
        return self._db.execute("SELECT COUNT(*) FROM disk_growths WHERE allocation_id = ?",
                                (allocation_id,)).fetchone()[0]

    def unsettled_growth(self, allocation_id: str) -> DiskGrowth | None:
        row = self._db.execute("SELECT growth_id FROM disk_growths WHERE allocation_id = ? "
                               "AND state IN ('reserved', 'submitted')", (allocation_id,)).fetchone()
        return None if row is None else self.growth(row[0])

    def add_growth(self, growth: DiskGrowth, now: float) -> None:
        self._db.execute("INSERT INTO disk_growths VALUES (?, ?, ?, ?, ?, ?)",
                         (growth.growth_id, growth.allocation_id, growth.extra_gib, growth.target_gib,
                          growth.state, now))

    def settle_growths(self, allocation_id: str, state: str, now: float) -> None:
        """Move this allocation's one unsettled growth, if it has one, to ``state``."""

        self._db.execute("UPDATE disk_growths SET state = ?, updated_at = ? WHERE allocation_id = ? "
                         "AND state IN ('reserved', 'submitted')", (state, now, allocation_id))

    def update(self, allocation_id: str, expected_version: int, now: float, **columns) -> FleetAllocation:
        """Change one allocation if it is still at ``expected_version``."""

        changed = self._db.execute(
            f"UPDATE reservations SET {', '.join(f'{name} = ?' for name in columns)}, updated_at = ?, "
            "version = version + 1 WHERE allocation_id = ? AND version = ?",
            (*columns.values(), now, allocation_id, expected_version)).rowcount
        _allow(changed == 1, "version-conflict", f"{allocation_id} is no longer at version {expected_version}")
        return self.require(allocation_id)

    def append(self, allocation: FleetAllocation, event: str, actor: str, now: float, **detail) -> None:
        self._db.execute(
            "INSERT INTO provider_history (at, allocation_id, event, actor, writer_id, writer_generation, "
            "provider_token, provider_host_id, detail_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (now, allocation.allocation_id, event, actor, self._writer.writer_id, self._writer.generation,
             allocation.provider_token, allocation.provider_host_id, _json(detail)))


class FleetQuotaStore:
    """One SQLite file. Each transaction opens its own connection, so any thread or process may use it.

    A missing file is an error, never an empty store, which would report every
    slot free. :meth:`provision`, :meth:`activate`, :meth:`fence`,
    :meth:`pause_starts` and :meth:`resume_starts` are protected operations: file
    access is what authorises them.
    """

    def __init__(self, path: str | os.PathLike) -> None:
        self.path = os.path.realpath(os.fspath(path))

    @classmethod
    def provision(cls, path: str | os.PathLike, config: ProtectedFleetConfig, writer: WriterIdentity,
                  now: float) -> "FleetQuotaStore":
        """Create a new store under one verified configuration and writer. Never replaces one."""

        _allow(config.digest is not None, "config-unverified", "the configuration was not verified")
        store = cls(path)
        try:
            os.close(os.open(store.path, os.O_CREAT | os.O_EXCL | os.O_RDWR | os.O_NOFOLLOW, 0o600))
        except FileExistsError as error:
            raise QuotaError("store-exists", "refusing to reset a quota store") from error
        with store._connect(new=True) as db:
            mode = db.execute("PRAGMA journal_mode = WAL").fetchone()[0]
            _require(mode == "wal", "store-unusable", "this filesystem does not support the store's log")
            db.executescript("BEGIN IMMEDIATE;" + _TABLES)
            db.execute("INSERT INTO writer_lease (id, writer_id, generation, policy_version, config_digest, "
                       "granted_at) VALUES (1, ?, ?, ?, ?, ?)",
                       (writer.writer_id, writer.generation, config.policy_version, config.digest, now))
            db.execute("COMMIT")
        return store

    @contextmanager
    def _connect(self, *, new: bool = False) -> Iterator[sqlite3.Connection]:
        try:
            info = os.lstat(self.path)
        except OSError as error:
            raise QuotaError("store-unusable", f"cannot open the quota store: {error}") from error
        _require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, "store-unusable", "aliased quota store")
        try:
            db = sqlite3.connect(self.path, timeout=BUSY_TIMEOUT_SECONDS, isolation_level=None)
            try:
                db.row_factory = sqlite3.Row
                # A provider token must survive power loss before it is spent.
                db.execute("PRAGMA synchronous = FULL")
                db.execute("PRAGMA foreign_keys = ON")
                _require(new or (db.execute("PRAGMA application_id").fetchone()[0] == APPLICATION_ID
                                 and db.execute("PRAGMA user_version").fetchone()[0] == STORE_SCHEMA),
                         "store-unusable", "not a fleet quota store of this schema")
                yield db
            finally:
                db.close()      # Rolls back anything uncommitted.
        except sqlite3.Error as error:
            raise QuotaError("store-unusable", f"quota store failure: {error}") from error

    @contextmanager
    def transaction(self, writer: WriterIdentity, config_digest: str) -> Iterator[FleetTransaction]:
        """Commit on success. Any exception, including process death, leaves no trace."""

        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            lease = db.execute("SELECT * FROM writer_lease").fetchone()
            _allow((lease["writer_id"], lease["generation"]) == (writer.writer_id, writer.generation)
                   and not self._is_fenced(db, writer), "writer-fenced",
                   f"{writer.writer_id} generation {writer.generation} does not hold the writer lease")
            _allow(lease["config_digest"] == config_digest, "config-digest-mismatch",
                   f"the store is under policy {lease['policy_version']}, not this writer's configuration")
            yield FleetTransaction(db, writer)
            db.execute("COMMIT")

    @staticmethod
    def _is_fenced(db: sqlite3.Connection, writer: WriterIdentity) -> bool:
        return db.execute("SELECT 1 FROM fenced_writers WHERE writer_id = ? AND generation >= ?",
                          (writer.writer_id, writer.generation)).fetchone() is not None

    def activate(self, config: ProtectedFleetConfig, writer: WriterIdentity, now: float) -> None:
        """Protected operation: install a newer configuration, a newer writer, or both.

        Every process still running under the replaced pair is refused from its
        next transaction on. Existing allocations keep their slots, and a pause
        stays in force.
        """

        _allow(config.digest is not None, "config-unverified", "the configuration was not verified")
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            lease = db.execute("SELECT * FROM writer_lease").fetchone()
            old = WriterIdentity(lease["writer_id"], lease["generation"])
            _allow(writer == old or writer.generation > old.generation, "writer-fenced",
                   f"a replacement writer needs a generation above {old.generation}")
            _allow(not self._is_fenced(db, writer), "writer-fenced", f"{writer.writer_id} is fenced")
            _allow(config.digest == lease["config_digest"] or config.policy_version > lease["policy_version"],
                   "stale-config", f"policy {lease['policy_version']} is already active")
            if writer != old:
                self._fence(db, old, f"replaced by {writer.writer_id} generation {writer.generation}", now)
            db.execute("UPDATE writer_lease SET writer_id = ?, generation = ?, policy_version = ?, "
                       "config_digest = ?, granted_at = ?", (writer.writer_id, writer.generation,
                                                             config.policy_version, config.digest, now))
            db.execute("COMMIT")

    def fence(self, writer: WriterIdentity, reason: str, now: float) -> None:
        """Protected operation: refuse ``writer`` up to its generation from now on.

        Fencing the current holder stops all writes until :meth:`activate`
        installs a successor.
        """

        with self._connect() as db:
            self._fence(db, writer, reason, now)

    @staticmethod
    def _fence(db: sqlite3.Connection, writer: WriterIdentity, reason: str, now: float) -> None:
        db.execute("INSERT OR IGNORE INTO fenced_writers VALUES (?, ?, ?, ?)",
                   (writer.writer_id, writer.generation, reason, now))

    def pause_starts(self, *, reason: str, actor: str, now: float) -> None:
        """Protected operation: refuse every new purchase, growth and transfer from now on.

        It binds every controller of this store, already running or started later,
        until :meth:`resume_starts`. Stops, releases and evidence are unaffected.
        Pausing again keeps the first record.
        """

        _token(actor, "actor")
        _require(isinstance(reason, str) and bool(reason.strip()) and reason.isprintable(), "invalid-value",
                 "a pause needs a printable reason")
        with self._connect() as db:
            db.execute("UPDATE writer_lease SET starts_paused = 1, pause_reason = ?, paused_at = ?, paused_by = ? "
                       "WHERE starts_paused = 0", (reason, now, actor))

    def resume_starts(self) -> None:
        """Protected operation: allow new starts again, under whatever configuration is active."""

        with self._connect() as db:
            db.execute("UPDATE writer_lease SET starts_paused = 0, pause_reason = NULL, paused_at = NULL, "
                       "paused_by = NULL")

    # ----- reads: no writer lease needed ------------------------------------

    def starts_paused(self) -> bool:
        with self._connect() as db:
            return bool(db.execute("SELECT starts_paused FROM writer_lease").fetchone()[0])

    def allocations(self) -> tuple[FleetAllocation, ...]:
        with self._connect() as db:
            return tuple(_allocation(row) for row in
                         db.execute("SELECT * FROM reservations ORDER BY created_at, allocation_id"))

    def allocation(self, allocation_id: str) -> FleetAllocation:
        with self._connect() as db:
            return FleetTransaction(db, None).require(allocation_id)

    def terminated_generation(self, demand: DemandKey) -> int:
        """The highest generation retired for this demand, or -1. A reopen needs a higher one."""

        with self._connect() as db:
            return _terminated_generation(db, demand)

    def disk_growth(self, growth_id: str) -> DiskGrowth:
        with self._connect() as db:
            growth = _growth(db, growth_id)
        _allow(growth is not None, "unknown-growth", f"no disk growth {growth_id}")
        return growth

    def history(self, allocation_id: str) -> tuple[HistoryEvent, ...]:
        with self._connect() as db:
            return tuple(HistoryEvent(
                row["sequence"], row["at"], row["allocation_id"], row["event"], row["actor"],
                WriterIdentity(row["writer_id"], row["writer_generation"]), row["provider_token"],
                row["provider_host_id"], json.loads(row["detail_json"]))
                for row in db.execute("SELECT * FROM provider_history WHERE allocation_id = ? "
                                      "ORDER BY sequence", (allocation_id,)))


# --------------------------------------------------------------------------- #
# The writer
# --------------------------------------------------------------------------- #

_HOST_STATE = MappingProxyType({"pending": "booting", "running": "active", "stopped": "stopped_assigned"})
_GONE = ("terminated", "pooled")
_UNSETTLED = ("reserved", "booting", "uncertain")

_TIGHTENED = MappingProxyType({
    **dict.fromkeys(("missing-ceiling", "zero-ceiling", "scope-incomplete", "slot-not-permitted",
                     "host-class-not-allowed", "ceiling-reached", "role-ceiling-reached",
                     "role-not-allowed"), "policy-tightened"),
    **dict.fromkeys(("machine-hours-exhausted", "storage-exhausted"), "budget-exceeded"),
    **dict.fromkeys(("lease-too-long", "lifetime-too-long"), "lifetime-exceeded")})
"""How an admission refusal reads when it stops the purchase for a slot that is already held."""


def _require_unexpired(allocation: FleetAllocation, now: float) -> None:
    """Refuse to hand out a machine past its time. It stays charged until it is cleaned up."""

    if allocation.provider_host_id is None:
        return
    for code, what, end in (("lifetime-over", "approved lifetime", allocation.lifetime_expires_at),
                            ("lease-expired", "lease", allocation.lease_expires_at)):
        _allow(end is None or now < end, code, f"{allocation.allocation_id}'s {what} has ended; "
               f"{allocation.cleanup_owner} must settle it")


def _same_step(current: FleetAllocation, seen: FleetAllocation) -> bool:
    """True while nobody has moved the launch on. Other changes, such as a handover, do not matter."""

    return ((current.state, current.launch_tries, current.launch_deadline, current.provider_host_id)
            == (seen.state, seen.launch_tries, seen.launch_deadline, seen.provider_host_id))


class FleetQuotaWriter:
    """Reserve, launch once, transfer and release once.

    Any number of controllers may share one store, provider and writer identity.
    They keep no state, so a restart loses nothing. ``checkpoint`` is called with
    the name of each write boundary; tests use it to crash there.
    """

    def __init__(self, *, config: ProtectedFleetConfig, store: FleetQuotaStore, provider: MachineProviderPort,
                 authority: AppointmentAuthority, writer: WriterIdentity, clock: Callable[[], float],
                 checkpoint: Callable[[str], None] = lambda boundary: None) -> None:
        _allow(config.digest is not None, "config-unverified", "the configuration was not verified")
        # Anything that does not declare itself a fixture is presumed able to spend.
        if getattr(provider, "fixture", False) is not True:
            _allow(config.production_enabled, "production-disabled",
                   "this configuration does not allow a live provider")
            _allow(config.source_path is not None, "config-unverified",
                   "a live provider needs a configuration loaded from its protected file")
        offered = getattr(provider, "contract_version", None)
        _allow(offered == config.provider_contract_version == PROVIDER_CONTRACT, "provider-contract-mismatch",
               f"provider {offered}, configuration {config.provider_contract_version}, writer {PROVIDER_CONTRACT}")
        self._config = config
        self._store = store
        self._provider = provider
        self._authority = authority
        self._writer = writer
        self._clock = clock
        self._checkpoint = checkpoint

    def _transaction(self):
        return self._store.transaction(self._writer, self._config.digest)

    def _authorise(self, query: AuthorityQuery) -> None:
        _allow(bool(query.authority_token) and self._authority.authorizes(query) is True, "not-authorised",
               f"{query.actor} may not {query.action} at {query.scope.key}", scope=query.scope.key)

    # ----- reserve and launch -------------------------------------------------

    def reserve_and_launch(self, request: FleetRequest) -> FleetDecision:
        """Return this demand's one machine, reserving and buying it if it has none.

        Repeat it with the same identity after any failure. A refusal reserves nothing.
        A machine whose lease or lifetime has ended is refused, never returned for reuse.
        """

        inventory = self._provider.list_inventory()
        try:
            with self._transaction() as tx:
                outcome, allocation = self._reserve(tx, request, inventory)
        except FleetQuotaRefused as refusal:
            return self._refused(refusal)
        self._checkpoint("fail_after_reserve_before_launch")
        try:
            allocation = self._settle(allocation, request, inventory)
        except FleetQuotaRefused as refusal:
            # The slot is safely held; only the billable step was withheld.
            return FleetDecision(outcome, self._store.allocation(allocation.allocation_id), refusal.code,
                                 refusal.detail, refusal.scope)
        if allocation.state == "cancelled_before_launch":
            return FleetDecision("launch_failed", allocation, detail="rejected or withdrawn; nothing was bought")
        try:
            # Settling may have found the original machine only after its time was up.
            _require_unexpired(allocation, self._clock())
        except FleetQuotaRefused as refusal:
            return self._refused(refusal)
        return FleetDecision(outcome, allocation)

    @staticmethod
    def _refused(refusal: FleetQuotaRefused) -> FleetDecision:
        waiting = refusal.kind in ("capacity", "budget")
        return FleetDecision("waiting" if waiting else "refused", None, refusal.code, refusal.detail,
                             refusal.scope)

    def _authorise_reserve(self, request: FleetRequest) -> None:
        """The caller may ask, and asks for the scope the run was actually assigned to."""

        demand, scope = request.demand, request.scope
        role, level = self._presented_role(request.requester, request.requester_role, request.requester_level)
        self._authorise(AuthorityQuery(
            "reserve", request.requester, request.authority_token, demand, scope, assignment=request.assignment,
            role=role, role_level=level))
        assignment = self._assignment(request)
        if assignment is None:
            _allow(scope.lane is not None, "direct-lead-disallowed",
                   "work outside a lane needs an assignment that allows it", scope=scope.key)
            return
        _allow((assignment.workspace, assignment.project_run) == (demand.workspace, demand.project_run),
               "unapproved-run", f"the assignment is for {assignment.project_run}, not {demand.project_run}")
        lane = assignment.assigned_lane
        if scope.lane is None:
            _allow(lane is None, "fabricated-scope",
                   f"{demand.project_run} belongs to lane {lane} and cannot be charged as direct work",
                   scope=scope.key)
            _allow(assignment.direct_lead_allowed, "direct-lead-disallowed",
                   f"{demand.project_run} is not approved as direct work", scope=scope.key)
        _allow(scope.lane == lane and scope == assignment.scope, "scope-mismatch",
               f"requested {scope.key}, but {demand.project_run} is assigned to lane {lane} at "
               f"{assignment.scope.key}", scope=scope.key)

    def _assignment(self, request: FleetRequest) -> ProjectAssignment | None:
        """The authority's record of the run; failing that, the claim ``authorizes`` accepted."""

        read = getattr(self._authority, "assignment", None)
        if read is None:
            return request.assignment
        assignment = read(request.demand)
        _allow(assignment is not None, "unapproved-run", f"{request.demand} has no accepted assignment")
        return assignment

    def _reserve(self, tx: FleetTransaction, request: FleetRequest,
                 inventory: InventoryReading) -> tuple[str, FleetAllocation]:
        now, identity, ask = self._clock(), request.identity, request.ask
        self._authorise_reserve(request)
        existing = self._find(tx, request)
        if existing is not None:
            _require_unexpired(existing, now)
            tx.answer(identity, existing.allocation_id)
            return "existing", existing
        self._within_policy(tx, request, inventory, now)

        digest = hashlib.sha256(f"{request.demand}|{identity.key}".encode("ascii")).hexdigest()
        allocation = tx.insert(
            allocation_id=f"alloc-{digest[:16]}", demand_key=str(request.demand),
            operation_id=identity.operation_id, attempt_id=identity.attempt_id, generation=identity.generation,
            scope_json=_scope_json(request.scope), state="reserved",
            provider_token=hashlib.sha256(f"provider|{digest}".encode("ascii")).hexdigest(),
            requester=request.requester, holder=request.holder, cleanup_owner=request.cleanup_owner,
            host_class=ask.host_class, lease_seconds=ask.lease_seconds, lifetime_seconds=ask.lifetime_seconds,
            storage_gib_asked=ask.storage_gib, storage_gib_reserved=ask.storage_gib,
            lifetime_expires_at=now + ask.lifetime_seconds, policy_version=self._config.policy_version,
            config_digest=self._config.digest, created_at=now, updated_at=now)
        tx.append(allocation, "reserve", request.requester, now, scope=request.scope.key,
                  machine_hours=ask.machine_hours, storage_gib=ask.storage_gib)
        self._checkpoint("fail_before_reserve_write")
        return "granted", allocation

    @staticmethod
    def _find(tx: FleetTransaction, request: FleetRequest) -> FleetAllocation | None:
        """This demand's live allocation. Refuses a closed attempt, a retired generation and a moved scope."""

        demand, identity = request.demand, request.identity
        answers = tx.answered(identity.operation_id)
        for other in answers.values():
            _allow(other.demand == demand, "operation-conflict",
                   f"operation {identity.operation_id} belongs to {other.demand}")
        answer = answers.get(identity.attempt_id)
        _allow((answer is None or answer.counted) and not tx.attempt_closed(demand, identity.attempt_id),
               "attempt-finished", f"attempt {identity.attempt_id} for {demand} is already closed")
        retired = tx.terminated_generation(demand)
        _allow(identity.generation > retired, "generation-terminated",
               f"generation {identity.generation} of {demand} is retired; {retired} was the last to be released")
        live = tx.live_for(demand)
        if live is None:
            return None
        original = (live.identity.operation_id, live.identity.attempt_id)
        _allow(original != (identity.operation_id, identity.attempt_id) or live.ask == request.ask,
               "operation-conflict", f"{identity.key} was already used for a different machine")
        _allow(live.scope == request.scope, "scope-moved",
               f"{live.allocation_id} is charged to {live.scope.key}, not {request.scope.key}; held by "
               f"{live.holder}, cleanup by {live.cleanup_owner}", scope=live.scope.key)
        return live

    def _spending_allowed(self, tx: FleetTransaction, now: float) -> None:
        config, pause = self._config, tx.pause()
        _allow(pause is None, "starts-paused", pause or "")
        _allow(not config.cleanup_only, "starts-paused", "this writer was started for cleanup only")
        _allow(now < config.expires_at, "config-expired", f"policy {config.policy_version} has expired")

    def _start_allowed(self, tx: FleetTransaction, scope: ScopePath, inventory: InventoryReading,
                       now: float) -> None:
        self._spending_allowed(tx, now)
        config = self._config
        for key in scope.keys().values():
            _allow(key in config.ceilings, "missing-ceiling", f"no ceiling is set for {key}", scope=key)
            _allow(config.ceilings[key] > 0, "zero-ceiling", f"the ceiling for {key} is zero", scope=key)
        _allow(inventory.complete is True, "inventory-incomplete", "the provider inventory is incomplete")

    def _scope_complete(self, scope: ScopePath) -> None:
        """A scope may not omit a broader level this configuration limits."""

        limited, keys = {_level(key) for key in self._config.ceilings}, scope.keys()
        for level in LEVELS[:LEVELS.index(scope.level)]:
            _allow(level not in limited or level in keys, "scope-incomplete",
                   f"this configuration limits each {level}, but the scope names none")

    def _room(self, others: list[FleetAllocation], keys: Iterable[str]) -> None:
        """One machine must fit beside ``others`` at every key. Reports the tightest; on a tie, the broadest."""

        ceilings, tightest = self._config.ceilings, None
        for key in keys:
            used = sum(1 for allocation in others if key in allocation.charged_keys)
            if tightest is None or ceilings[key] - used < tightest[0]:
                tightest = (ceilings[key] - used, key, used)
        if tightest is not None and tightest[0] <= 0:
            _, key, used = tightest
            raise FleetQuotaRefused("ceiling-reached", f"{used} of {ceilings[key]} machines are held", scope=key)

    def _presented_role(self, actor: str, role: str | None, level: str | None) -> tuple[str | None, str | None]:
        """The ``(role, level)`` the caller acts in, so the authority can check it against the token.

        What the caller omits is filled in only when everything it holds leaves one
        answer. A caller with several roles is never given one of them.
        """

        read = getattr(self._authority, "binding", None)
        if read is None or not self._config.role_allowances:
            return role, level
        binding = read(actor)
        held = {(grant.role, grant.scope.level) for grant in (binding.roles if binding else ())
                if role in (None, grant.role) and level in (None, grant.scope.level)}
        return held.pop() if len(held) == 1 else (role, level)

    def _role_room(self, others: list[FleetAllocation], actor: str, role: str | None, level: str | None,
                   scope: ScopePath, charged: frozenset[str] = frozenset()) -> None:
        """One machine must also fit within what the presented role may hold in its own scope."""

        allowances, keys = self._config.role_allowances, scope.keys()
        if not allowances:
            return
        role, level = self._presented_role(actor, role, level)
        _allow(role is not None and level is not None, "role-not-allowed",
               f"{actor} must name the role and level it is acting in")
        key, read = keys.get(level), getattr(self._authority, "binding", None)
        if read is not None:
            binding = read(actor)
            _allow(any((grant.role, grant.scope.level, grant.scope.key) == (role, level, key)
                       for grant in (binding.roles if binding else ())), "role-not-allowed",
                   f"{actor} does not hold {role} at {level} level over {scope.key}")
        allowance = allowances.get(f"{role}@{level}", allowances.get(role, 0))
        _allow(key is not None and allowance > 0, "role-not-allowed",
               f"{role} at {level} level may not provision {scope.key}")
        used = sum(1 for allocation in others if key in allocation.charged_keys)
        _allow(key in charged or used < allowance, "role-ceiling-reached",
               f"{used} machines are held; {role} may take it to {allowance}", scope=key)

    def _affordable(self, tx: FleetTransaction, now: float, inventory: InventoryReading, seconds: int = 0,
                    gib: int = 0) -> None:
        """Whole seconds are compared, so a request that exactly fills the budget is exact."""

        limit, (used, _) = self._config.cost_bounds.max_machine_hours, tx.committed(now)
        _allow(used + seconds <= limit * 3600, "machine-hours-exhausted",
               f"{used / 3600:g} of {limit:g} machine-hours are committed; this needs {seconds / 3600:g}")
        self._storage_affordable(tx, now, inventory, gib)

    def _storage_affordable(self, tx: FleetTransaction, now: float, inventory: InventoryReading,
                            gib: int = 0) -> None:
        """Machines outside this quota share the storage limit. They are counted, and never adopted."""

        limit, (_, used), ours = self._config.cost_bounds.max_storage_gib, tx.committed(now), tx.charged_machines()
        outside = sum(getattr(host, "storage_gib", None) or 0 for host in inventory.hosts
                      if host.token not in ours and host.host_id not in ours)
        _allow(used + outside + gib <= limit, "storage-exhausted",
               f"{used} of {limit} GiB are committed and {outside} more are on machines outside this quota; "
               f"this needs {gib}")

    def _host_class_allowed(self, host_class: str) -> None:
        _allow(host_class in self._config.allowed_host_classes, "host-class-not-allowed",
               f"{host_class} is not an approved host class")

    def _within_policy(self, tx: FleetTransaction, request: FleetRequest, inventory: InventoryReading,
                       now: float, held: FleetAllocation | None = None) -> None:
        """Everything this configuration asks of one purchase.

        ``held`` is the reservation the purchase would fill. Its slot and cost are
        already in the totals, so it must fit as it stands.
        """

        ask, cost = held.ask if held else request.ask, self._config.cost_bounds
        slot, assignment = request.demand.slot_name, self._assignment(request)
        self._start_allowed(tx, request.scope, inventory, now)
        _allow(assignment is None or assignment.state != "blocked", "project-blocked",
               f"{request.demand.project_run} is blocked")
        self._scope_complete(request.scope)
        _allow(slot in self._config.allowed_slots, "slot-not-permitted",
               f"the configuration defines no slot {slot!r}")
        self._host_class_allowed(ask.host_class)
        _allow(ask.lease_seconds <= cost.max_lease_seconds, "lease-too-long",
               f"a lease may last {cost.max_lease_seconds} seconds at most")
        _allow(ask.lifetime_seconds <= cost.max_total_lifetime_seconds, "lifetime-too-long",
               f"a machine may live {cost.max_total_lifetime_seconds} seconds at most")
        others = [other for other in tx.live() if held is None or other.allocation_id != held.allocation_id]
        self._room(others, request.scope.keys().values())
        self._role_room(others, request.requester, request.requester_role, request.requester_level,
                        request.scope)
        if held is None:
            self._affordable(tx, now, inventory, ask.lifetime_seconds, ask.storage_gib)
        else:
            self._affordable(tx, now, inventory)

    def _purchase_allowed(self, tx: FleetTransaction, current: FleetAllocation, request: FleetRequest,
                          inventory: InventoryReading, now: float) -> None:
        """Judge the billable call for a held slot against what is in force now. Adoption never asks this."""

        self._authorise_reserve(request)
        _allow(now < current.lifetime_expires_at, "lifetime-over",
               "the approved lifetime ended before a machine was confirmed")
        _allow(current.first_launch_at is None or now < current.first_launch_at + PROVISION_RETRY_SECONDS,
               "provider-token-expired", "the provider may no longer recognise the saved token")
        try:
            self._within_policy(tx, request, inventory, now, current)
        except FleetQuotaRefused as refusal:
            code = _TIGHTENED.get(refusal.code)
            if code is None:
                raise
            raise FleetQuotaRefused(code, f"{refusal.detail} [{refusal.code}]", scope=refusal.scope) from refusal

    def _settle(self, allocation: FleetAllocation, request: FleetRequest,
                inventory: InventoryReading) -> FleetAllocation:
        """Bring an allocation to a known provider state, buying at most one machine."""

        if allocation.state not in _UNSETTLED:
            return allocation
        if allocation.launch_tries:
            host = self._provider.describe_by_token(allocation.provider_token)
            if host is not None:
                return self._record_host(allocation.allocation_id, host, request.requester)
            if allocation.provider_host_id is not None:
                return allocation       # A machine that was seen is never bought again.

        with self._transaction() as tx:
            now, current = self._clock(), tx.require(allocation.allocation_id)
            if not _same_step(current, allocation):
                return current          # Another caller took or finished this step.
            if current.launch_deadline is not None and now < current.launch_deadline:
                # That launch may be in flight, unless its writer has since been fenced.
                if tx.last_event(current.allocation_id, "launch_attempt")[0] == self._writer:
                    return current
            self._purchase_allowed(tx, current, request, inventory, now)
            attempt = tx.update(
                current.allocation_id, current.version, now, state="uncertain",
                launch_tries=current.launch_tries + 1, launch_deadline=now + LAUNCH_WINDOW_SECONDS,
                first_launch_at=now if current.first_launch_at is None else current.first_launch_at)
            tx.append(attempt, "launch_attempt", request.requester, now, attempt=attempt.launch_tries)
        self._checkpoint("fail_after_attempt_before_launch")
        with self._transaction() as tx:
            current = tx.require(attempt.allocation_id)
            if not _same_step(current, attempt):
                return current
            self._purchase_allowed(tx, current, request, inventory, self._clock())
        try:
            host = self._provider.provision(
                client_token=attempt.provider_token, host_class=attempt.ask.host_class,
                lease_seconds=attempt.ask.lease_seconds,
                metadata=MappingProxyType({
                    "allocation_id": attempt.allocation_id, "demand_key": str(attempt.demand),
                    "operation_id": attempt.identity.operation_id, "attempt_id": attempt.identity.attempt_id,
                    "generation": str(attempt.identity.generation),
                    "writer_id": self._writer.writer_id, "writer_generation": str(self._writer.generation),
                    "storage_gib": str(attempt.ask.storage_gib)}))
        except LaunchRejected:
            # Only a first call can prove nothing was bought; an earlier one may still have landed.
            state = "cancelled_before_launch" if attempt.launch_tries == 1 else "uncertain"
            return self._launch_ended(attempt, state, "launch_rejected", request.requester, "LaunchRejected")
        except Exception as error:      # Any other failure leaves the effect unknown.
            return self._launch_ended(attempt, "uncertain", "launch_uncertain", request.requester,
                                      type(error).__name__)
        return self._record_host(attempt.allocation_id, host, request.requester)

    def _launch_ended(self, attempt: FleetAllocation, state: str, event: str, actor: str,
                      error: str) -> FleetAllocation:
        """Give up the launch step. The provider's own text stays out of the record."""

        with self._transaction() as tx:
            current, now = tx.require(attempt.allocation_id), self._clock()
            if not _same_step(current, attempt):
                return current          # A later caller has taken over.
            ended = tx.update(current.allocation_id, current.version, now, state=state, launch_deadline=None)
            tx.append(ended, event, actor, now, error=error)
            return ended

    def _record_host(self, allocation_id: str, host: ProviderHost, actor: str) -> FleetAllocation:
        """Adopt the machine the provider reports for this allocation's token. Buys nothing."""

        with self._transaction() as tx:
            current, now = tx.require(allocation_id), self._clock()
            if current.state not in _UNSETTLED:
                return current
            _require(host.token == current.provider_token and host.host_class == current.ask.host_class
                     and current.provider_host_id in (None, host.host_id), "provider-contract-violation",
                     f"the provider returned a different machine for {allocation_id}; its slot stays held")
            # A machine found already gone still needs a verified release.
            state = _HOST_STATE.get(host.state, "uncertain")
            if (current.state, current.provider_host_id) == (state, host.host_id):
                return current
            lease = current.lease_expires_at or min(now + current.ask.lease_seconds, current.lifetime_expires_at)
            found = tx.update(allocation_id, current.version, now, state=state, provider_host_id=host.host_id,
                              launch_deadline=None, lease_expires_at=lease,
                              storage_gib_reserved=max(current.storage_gib_reserved, host.storage_gib))
            tx.append(found, "launch_confirmed" if current.provider_host_id is None else "host_observed", actor,
                      now, provider_state=host.state)
            self._checkpoint("fail_during_confirm_write")
            return found

    def cancel_before_launch(self, allocation_id: str, *, actor: str, authority_token: str) -> FleetAllocation:
        """Withdraw a reservation for which no launch was ever attempted."""

        with self._transaction() as tx:
            current, now = self._guarded(tx, "cancel", allocation_id, actor, authority_token), self._clock()
            if current.state == "cancelled_before_launch":
                return current
            _allow(current.state == "reserved", "wrong-state",
                   f"{allocation_id} is {current.state}; a launch may have taken effect")
            cancelled = tx.update(allocation_id, current.version, now, state="cancelled_before_launch")
            tx.append(cancelled, "cancelled", actor, now)
            return cancelled

    # ----- guarded host operations ----------------------------------------------

    def _guarded(self, tx: FleetTransaction, action: str, allocation_id: str, actor: str,
                 authority_token: str) -> FleetAllocation:
        _token(actor, "actor")
        current = tx.require(allocation_id)
        self._authorise(AuthorityQuery(action, actor, authority_token, current.demand, current.scope,
                                       allocation_id))
        return current

    def stop_host(self, allocation_id: str, *, actor: str, authority_token: str) -> FleetAllocation:
        """Ask the provider to stop the whole host. The slot stays held; see :meth:`mark_stopped`."""

        with self._transaction() as tx:
            current = self._guarded(tx, "stop", allocation_id, actor, authority_token)
            _allow(current.state in ("active", "stopped_assigned"), "wrong-state",
                   f"{allocation_id} is {current.state}")
            tx.append(current, "stop_requested", actor, self._clock())
        self._provider.stop_host(current.provider_host_id)
        return current

    def release_host(self, allocation_id: str, *, actor: str, authority_token: str) -> FleetAllocation:
        """Ask the provider to destroy the host or return it to the pool.

        The allocation is draining from here on, which blocks a transfer. The slot
        stays held until :meth:`confirm_released` reads the result back.
        """

        with self._transaction() as tx:
            current, now = self._guarded(tx, "release", allocation_id, actor, authority_token), self._clock()
            _allow(current.state in ("active", "stopped_assigned", "draining"), "wrong-state",
                   f"{allocation_id} is {current.state}")
            if current.state != "draining":
                current = tx.update(allocation_id, current.version, now, state="draining")
            tx.append(current, "release_requested", actor, now)
        self._provider.release_host(current.provider_host_id)
        return current

    def renew_lease(self, request: RenewalRequest) -> LeaseRenewal:
        """Extend one machine's lease before it ends, and never past its approved lifetime.

        The new end is ``min(now + lease_seconds, lifetime_expires_at)``: the approved
        lifetime is fixed when the slot is reserved, and the machine-seconds it commits
        never change, so a renewal adds no time or cost beyond that signed cap. It needs
        fresh demand, the same machine, holder, demand and generation, no requested stop,
        an authority that still allows it, and one write at the inspected version. Any
        refusal, an expired lease included, changes nothing: the slot stays held and
        only a verified release frees it.
        """

        inventory = self._provider.list_inventory()
        with self._transaction() as tx:
            current, now = tx.require(request.allocation_id), self._clock()
            ends = self._renewal_allowed(tx, current, request, inventory, now)
            renewed = tx.update(current.allocation_id, request.expected_version, now, lease_expires_at=ends)
            tx.append(renewed, "lease_renewed", request.requester, now, previous=current.lease_expires_at,
                      renewed_until=ends, demand_observed_at=request.demand_observed_at)
        read = self._store.allocation(request.allocation_id)
        _require(read.lease_expires_at == ends and read.version == renewed.version, "store-unusable",
                 f"the renewal of {request.allocation_id} did not read back")
        return LeaseRenewal(read, current.lease_expires_at)

    def _renewal_allowed(self, tx: FleetTransaction, current: FleetAllocation, request: RenewalRequest,
                         inventory: InventoryReading, now: float) -> float:
        """Every condition of an early renewal. Returns the new lease end."""

        role, level = self._presented_role(request.requester, request.requester_role, request.requester_level)
        self._authorise(AuthorityQuery(
            "renew", request.requester, request.authority_token, current.demand, current.scope,
            current.allocation_id, role=role, role_level=level))
        _allow(current.version == request.expected_version, "version-conflict",
               f"{current.allocation_id} is at version {current.version}, not {request.expected_version}")
        identity = request.identity
        _allow(request.demand == current.demand and request.provider_host_id == current.provider_host_id
               and request.holder == current.holder
               and (identity.operation_id, identity.attempt_id) == (current.identity.operation_id,
                                                                    current.identity.attempt_id)
               and identity.generation >= current.identity.generation, "renewal-mismatch",
               f"{current.allocation_id} is held by {current.holder} on {current.provider_host_id} for "
               f"{current.demand}, not as presented")
        retired = tx.terminated_generation(current.demand)
        _allow(identity.generation > retired, "generation-terminated",
               f"generation {identity.generation} of {current.demand} is retired; {retired} was the last to be released")
        _allow(current.state == "active", "wrong-state", f"{current.allocation_id} is {current.state}")
        _allow(tx.last_event(current.allocation_id, "stop_requested") is None, "stop-requested",
               f"a stop of {current.allocation_id} was requested")
        _allow(now < current.lifetime_expires_at, "lifetime-over",
               f"{current.allocation_id}'s approved lifetime has ended; {current.cleanup_owner} must settle it")
        _allow(current.lease_expires_at is not None and now < current.lease_expires_at, "lease-expired",
               f"{current.allocation_id}'s lease has ended; {current.cleanup_owner} must settle it")
        age = now - request.demand_observed_at
        _allow(0 <= age <= RENEWAL_DEMAND_FRESH_SECONDS, "stale-demand",
               f"demand was seen {age:g}s ago; it must be at most {RENEWAL_DEMAND_FRESH_SECONDS}s old and not ahead")
        self._start_allowed(tx, current.scope, inventory, now)
        cost = self._config.cost_bounds
        _allow(current.ask.lease_seconds <= cost.max_lease_seconds, "lease-too-long",
               f"a lease may last {cost.max_lease_seconds} seconds at most")
        _allow(current.ask.lifetime_seconds <= cost.max_total_lifetime_seconds, "lifetime-too-long",
               f"a machine may live {cost.max_total_lifetime_seconds} seconds at most")
        self._affordable(tx, now, inventory)
        ends = min(now + current.ask.lease_seconds, current.lifetime_expires_at)
        _allow(ends > current.lease_expires_at, "lease-at-cap",
               f"{current.allocation_id}'s lease already ends at its approved lifetime")
        return ends

    # ----- custody and disk growth ------------------------------------------------

    def record_handover(self, allocation_id: str, *, new_holder: str, authority_token: str,
                        appointment_id: str = "", holder_epoch: int = 0, actor: str | None = None,
                        now: float | None = None) -> FleetAllocation:
        """Record who holds a machine now. Same machine, scope, slot and cost; no provider call.

        ``actor`` presents the token; by default it is ``new_holder``, whose newly
        redeemed appointment proves the handover. Replaying one changes nothing.
        ``now`` dates the record.
        """

        _token(new_holder, "new_holder")
        if appointment_id:
            _token(appointment_id, "appointment_id")
        _require(type(holder_epoch) is int and holder_epoch >= 0, "invalid-value",
                 "holder_epoch must be a non-negative integer")
        with self._transaction() as tx:
            actor, at = actor or new_holder, self._clock() if now is None else now
            current = self._guarded(tx, "handover", allocation_id, actor, authority_token)
            _allow(current.counted, "wrong-state", f"{allocation_id} is {current.state}")
            last = tx.last_event(allocation_id, "handover")
            if current.holder == new_holder and (
                    last is not None and (last[1]["appointment_id"], last[1]["holder_epoch"])
                    == (appointment_id, holder_epoch)):
                return current
            handed = tx.update(allocation_id, current.version, at, holder=new_holder)
            tx.append(handed, "handover", actor, at, old_holder=current.holder, new_holder=new_holder,
                      appointment_id=appointment_id, holder_epoch=holder_epoch)
            return handed

    def reserve_disk_growth(self, allocation_id: str, extra_gib: int, authority_token: str, *,
                            actor: str | None = None, growth_id: str | None = None,
                            now: float | None = None) -> DiskGrowth:
        """Charge ``extra_gib`` before the disk is grown.

        Then call :meth:`mark_disk_growth_submitted`, and only then ask the provider
        to grow it to ``target_gib``. ``actor`` defaults to the current holder. One
        growth may be unsettled per allocation; name ``growth_id`` to make a retry
        return the original, which is refused while it is unsent and no longer
        allowed. The limits are judged at the writer's own time; ``now`` only dates
        the record.
        """

        _require(type(extra_gib) is int and extra_gib >= 1, "invalid-value",
                 "extra_gib must be a positive integer")
        if growth_id is not None:
            _token(growth_id, "growth_id")
        inventory = self._provider.list_inventory()
        with self._transaction() as tx:
            clock = self._clock()
            at = clock if now is None else now
            actor = actor or tx.require(allocation_id).holder
            current = self._guarded(tx, "grow_disk", allocation_id, actor, authority_token)
            known = None if growth_id is None else tx.growth(growth_id)
            if known is not None:
                _allow((known.allocation_id, known.extra_gib) == (allocation_id, extra_gib),
                       "operation-conflict", f"{growth_id} was already used for a different growth")
                if known.state == "reserved":
                    self._growth_allowed(tx, current, inventory, clock)
                return known
            _allow(tx.unsettled_growth(allocation_id) is None, "growth-pending",
                   f"{allocation_id} has an unsettled disk growth")
            self._growth_allowed(tx, current, inventory, clock, extra_gib)
            target = current.storage_gib_reserved + extra_gib
            growth = DiskGrowth(growth_id or f"{allocation_id}-disk-{tx.growth_count(allocation_id) + 1}",
                                allocation_id, extra_gib, target, "reserved")
            grown = tx.update(allocation_id, current.version, at, storage_gib_reserved=target)
            tx.add_growth(growth, at)
            tx.append(grown, "disk_growth_reserved", actor, at, growth_id=growth.growth_id, extra_gib=extra_gib,
                      target_gib=target)
            return growth

    def _growth_allowed(self, tx: FleetTransaction, current: FleetAllocation, inventory: InventoryReading,
                        now: float, extra_gib: int = 0) -> None:
        """What must hold for a growth not yet sent. One already reserved is in the totals: pass no ``extra_gib``."""

        _allow(current.state in ("active", "stopped_assigned"), "wrong-state",
               f"{current.allocation_id} is {current.state}")
        self._spending_allowed(tx, now)
        _allow(now < current.lifetime_expires_at, "lifetime-over", "the machine's approved lifetime has ended")
        _allow(inventory.complete is True, "inventory-incomplete", "the provider inventory is incomplete")
        self._storage_affordable(tx, now, inventory, extra_gib)

    def mark_disk_growth_submitted(self, growth_id: str, *, now: float | None = None) -> DiskGrowth:
        """Record that the provider is about to be asked. Send the call once, and only after this returns.

        It is the last look before the spend, so it rechecks the writer lease, any
        pause and the budget. A second call is refused: the first may have been
        sent, so the growth must be read back and not repeated.
        """

        inventory = self._provider.list_inventory()
        with self._transaction() as tx:
            clock, growth = self._clock(), tx.growth(growth_id)
            at = clock if now is None else now
            _allow(growth is not None, "unknown-growth", f"no disk growth {growth_id}")
            _allow(growth.state != "submitted", "disk-growth-uncertain", f"{growth_id} may already have been sent")
            _allow(growth.state == "reserved", "wrong-state", f"{growth_id} is {growth.state}")
            current = tx.require(growth.allocation_id)
            self._growth_allowed(tx, current, inventory, clock)
            tx.settle_growths(current.allocation_id, "submitted", at)
            tx.append(current, "disk_growth_submitted", self._writer.writer_id, at, growth_id=growth_id,
                      target_gib=growth.target_gib)
            return replace(growth, state="submitted")

    def confirm_disk_growth(self, growth_id: str, *, now: float | None = None) -> DiskGrowth:
        """Settle a growth the provider verifiably shows. The charge stays."""

        reading = self._growth_reading(growth_id)
        with self._transaction() as tx:
            at, growth = self._clock() if now is None else now, tx.growth(growth_id)
            if growth.state == "confirmed":
                return growth
            _allow(growth.state in ("reserved", "submitted"), "wrong-state", f"{growth_id} is {growth.state}")
            _allow(reading.verified is True and reading.gib >= growth.target_gib, "disposition-unverified",
                   f"the provider does not show a {growth.target_gib} GiB disk")
            current = tx.require(growth.allocation_id)
            changes = ({"storage_gib_reserved": max(current.storage_gib_reserved, reading.gib)}
                       if current.counted else {"retained_storage_gib": reading.gib})
            settled = tx.update(current.allocation_id, current.version, at, **changes)
            tx.settle_growths(current.allocation_id, "confirmed", at)
            tx.append(settled, "disk_growth_confirmed", self._writer.writer_id, at, growth_id=growth_id,
                      observed_gib=reading.gib)
            return replace(growth, state="confirmed")

    def cancel_disk_growth(self, growth_id: str, authority_token: str, *, actor: str | None = None,
                           provider_confirmed_not_applied: bool = False,
                           now: float | None = None) -> DiskGrowth:
        """Return the GiB of a growth that will not happen. The disk must verifiably read ungrown.

        That reading alone never refunds a submitted growth, which may still land.
        Pass ``provider_confirmed_not_applied`` only when the provider positively
        rejected the call before accepting it. A timeout or a lost reply is not that.
        """

        reading = self._growth_reading(growth_id)
        with self._transaction() as tx:
            at, growth = self._clock() if now is None else now, tx.growth(growth_id)
            actor = actor or tx.require(growth.allocation_id).holder
            current = self._guarded(tx, "grow_disk", growth.allocation_id, actor, authority_token)
            if growth.state == "cancelled":
                return growth
            _allow(growth.state in ("reserved", "submitted"), "wrong-state", f"{growth_id} is {growth.state}")
            _allow(growth.state == "reserved" or provider_confirmed_not_applied is True, "disk-growth-uncertain",
                   f"{growth_id} was sent and may still take effect")
            before = growth.target_gib - growth.extra_gib
            _allow(reading.verified is True and reading.gib <= before, "disposition-unverified",
                   f"the provider does not show the disk still at {before} GiB")
            changes = ({"storage_gib_reserved": current.storage_gib_reserved - growth.extra_gib}
                       if current.counted else {"retained_storage_gib": reading.gib})
            returned = tx.update(current.allocation_id, current.version, at, **changes)
            tx.settle_growths(current.allocation_id, "cancelled", at)
            tx.append(returned, "disk_growth_cancelled", actor, at, growth_id=growth_id,
                      extra_gib=growth.extra_gib, was=growth.state)
            return replace(growth, state="cancelled")

    @staticmethod
    def _surviving_gib(tx: FleetTransaction, allocation_id: str, gib: int, verified: bool, now: float) -> int:
        """What to charge after release. A growth that may still land on a surviving disk stays charged."""

        growth = tx.unsettled_growth(allocation_id)
        if (growth is not None and growth.state == "submitted"
                and not (verified and (gib == 0 or gib >= growth.target_gib))):
            return max(gib, growth.target_gib)
        tx.settle_growths(allocation_id, "closed", now)
        return gib

    def _growth_reading(self, growth_id: str) -> StorageReading:
        allocation = self._store.allocation(self._store.disk_growth(growth_id).allocation_id)
        return self._provider.reconcile_storage(allocation.provider_host_id)

    # ----- evidence: open to any watcher ------------------------------------------

    def _readback(self, allocation_id: str) -> ProviderHost | None:
        return self._provider.describe_by_token(self._store.allocation(allocation_id).provider_token)

    def recover(self, allocation_id: str) -> FleetAllocation:
        """Record the machine an unsettled launch produced, if the provider has one. Buys nothing."""

        host = self._readback(allocation_id)
        if host is None:
            return self._store.allocation(allocation_id)
        return self._record_host(allocation_id, host, self._writer.writer_id)

    def mark_stopped(self, allocation_id: str) -> FleetAllocation:
        """Record a stop the provider confirms. Slot, cost and holder do not change."""

        host = self._readback(allocation_id)
        with self._transaction() as tx:
            current, now = tx.require(allocation_id), self._clock()
            if current.state in ("stopped_assigned", "draining"):
                return current
            _allow(current.state == "active", "wrong-state", f"{allocation_id} is {current.state}")
            _allow(host is not None and host.state == "stopped", "disposition-unverified",
                   "the provider does not report this machine stopped")
            stopped = tx.update(allocation_id, current.version, now, state="stopped_assigned")
            tx.append(stopped, "stop", self._writer.writer_id, now, provider_state=host.state)
            return stopped

    def confirm_released(self, allocation_id: str, *, verified_by_provider: bool) -> FleetRelease:
        """Free the slot once, on a readback that the machine is terminated or pooled.

        ``verified_by_provider`` states that the caller expects provider evidence.
        It is not itself evidence: the provider is always read, and ``False`` is
        refused.
        """

        _allow(verified_by_provider is True, "disposition-unverified",
               "a release needs provider evidence, not a caller's statement")
        host = self._readback(allocation_id)
        storage = self._provider.reconcile_storage(host.host_id) if host and host.state in _GONE else None
        with self._transaction() as tx:
            current, now = tx.require(allocation_id), self._clock()
            if current.state == "released":
                return FleetRelease(False, current)
            _allow(current.counted, "wrong-state", f"{allocation_id} is {current.state}")
            _allow(storage is not None and current.provider_host_id in (None, host.host_id),
                   "disposition-unverified", "the provider does not report this machine released")
            # Unread storage is charged as if all of it survived.
            retained = self._surviving_gib(
                tx, allocation_id, storage.gib if storage.verified is True
                else max(current.storage_gib_reserved, host.storage_gib), storage.verified is True, now)
            released = tx.update(
                allocation_id, current.version, now, state="released", provider_host_id=host.host_id,
                released_at=now, disposition=host.state, launch_deadline=None, retained_storage_gib=retained,
                hardware_gone_at=now if host.state == "terminated" else None,
                donor_returned=current.donor_scope is not None)
            tx.append(released, "release", self._writer.writer_id, now, disposition=host.state,
                      retained_storage_gib=retained, storage_verified=storage.verified is True)
            if current.donor_blocked:
                tx.append(released, "donor_returned", self._writer.writer_id, now, evidence="verified release")
            tx.terminate(released, now)
            self._checkpoint("fail_during_release_write")
            return FleetRelease(True, released)

    def reconcile_storage(self, allocation_id: str) -> FleetAllocation:
        """Charge what the provider verifiably still bills for.

        While the slot is held a grown disk raises the charge and a smaller reading
        never lowers it. After release the charge follows the reading down to zero.
        """

        current = self._store.allocation(allocation_id)
        _allow(current.provider_host_id is not None and (current.counted or current.state == "released"),
               "wrong-state", f"{allocation_id} is {current.state} with no recorded machine")
        host = self._readback(allocation_id)
        reading = self._provider.reconcile_storage(current.provider_host_id)
        with self._transaction() as tx:
            current, now = tx.require(allocation_id), self._clock()
            _allow(reading.verified is True and reading.host_id == current.provider_host_id,
                   "disposition-unverified", "the provider could not establish the surviving storage")
            changes: dict[str, object] = {}
            if current.counted:
                if reading.gib > current.storage_gib_reserved:
                    changes["storage_gib_reserved"] = reading.gib
            else:
                retained = self._surviving_gib(tx, allocation_id, reading.gib, True, now)
                if retained != current.retained_storage_gib:
                    changes["retained_storage_gib"] = retained
                if current.hardware_gone_at is None and host is not None and host.state == "terminated":
                    changes["hardware_gone_at"] = now
            if not changes:
                return current
            settled = tx.update(allocation_id, current.version, now, **changes)
            tx.append(settled, "storage_reconciled", self._writer.writer_id, now, observed_gib=reading.gib,
                      **changes)
            return settled

    # ----- transfer -----------------------------------------------------------------

    def transfer_allocation(self, transfer: TransferRequest) -> TransferResult:
        """Move the charge to another scope in one write, or change nothing but the history.

        On success the destination is charged and the donor's slot stays blocked
        until :meth:`confirm_donor_returned` or a verified release.
        """

        with self._transaction() as tx:
            now, current = self._clock(), tx.require(transfer.allocation_id)
            if (current.transfer_operation_id == transfer.operation_id
                    and (current.donor_scope, current.scope) == (transfer.donor_scope, transfer.target_scope)):
                return TransferResult(True, current)
            route = {"operation_id": transfer.operation_id, "donor": transfer.donor_scope.key,
                     "target": transfer.target_scope.key}
            tx.append(current, "transfer_attempt", transfer.authorized_by, now, **route)
            try:
                self._transfer_allowed(tx, current, transfer, now)
            except FleetQuotaRefused as refusal:
                tx.append(current, "transfer_rejected", transfer.authorized_by, now, code=refusal.code,
                          limiting_scope=refusal.scope, **route)
                return TransferResult(False, current, refusal.code, refusal.detail, refusal.scope)
            moved = tx.update(
                current.allocation_id, transfer.expected_version, now,
                scope_json=_scope_json(transfer.target_scope), donor_scope_json=_scope_json(current.scope),
                donor_returned=False, transfer_operation_id=transfer.operation_id,
                holder=transfer.new_holder, cleanup_owner=transfer.new_cleanup_owner)
            tx.append(moved, "transfer_committed", transfer.authorized_by, now, holder=moved.holder, **route)
            self._checkpoint("fail_during_transfer_write")
            return TransferResult(True, moved)

    def _transfer_allowed(self, tx: FleetTransaction, current: FleetAllocation, transfer: TransferRequest,
                          now: float) -> None:
        target = transfer.target_scope
        role, level = self._presented_role(transfer.authorized_by, transfer.requester_role,
                                           transfer.requester_level)
        self._authorise(AuthorityQuery("transfer", transfer.authorized_by, transfer.authority_token,
                                       current.demand, target, current.allocation_id, transfer.donor_scope,
                                       role=role, role_level=level))
        _allow(current.version == transfer.expected_version, "version-conflict",
               f"{current.allocation_id} is at version {current.version}, not {transfer.expected_version}")
        _allow(current.state not in _UNSETTLED, "operation-pending",
               f"{current.allocation_id} is {current.state}; its launch is not settled")
        _allow(current.state in ("active", "stopped_assigned"), "wrong-state",
               f"{current.allocation_id} is {current.state}")
        _allow(current.scope == transfer.donor_scope, "scope-moved",
               f"{current.allocation_id} is charged to {current.scope.key}", scope=current.scope.key)
        _allow(target != current.scope, "transfer-no-change", f"already charged to {target.key}")
        _allow(target.workspace == current.scope.workspace, "transfer-outside-workspace",
               "a demand key belongs to one workspace")
        _allow(not current.donor_blocked, "donor-return-pending",
               f"{current.donor_scope.key if current.donor_scope else ''} has not had its slot returned")
        _allow(now < current.lifetime_expires_at, "lifetime-over", "the machine's approved lifetime has ended")
        # A transfer buys nothing, so the inventory does not bear on it.
        no_reading = InventoryReading(True, ())
        self._start_allowed(tx, target, no_reading, now)
        self._scope_complete(target)
        self._host_class_allowed(current.ask.host_class)
        # A level both paths share already counts this machine.
        others = [other for other in tx.live() if other.allocation_id != current.allocation_id]
        self._room(others, [key for key in target.keys().values() if key not in current.charged_keys])
        self._role_room(others, transfer.authorized_by, role, level, target, current.charged_keys)
        self._affordable(tx, now, no_reading)

    def confirm_donor_returned(self, allocation_id: str) -> FleetAllocation:
        """Unblock the donor's slot once the appointment authority reports its custody ended."""

        with self._transaction() as tx:
            current, now = tx.require(allocation_id), self._clock()
            _allow(current.donor_scope is not None, "wrong-state", f"{allocation_id} was never transferred")
            if current.donor_returned:
                return current
            _allow(self._authority.donor_custody_ended(allocation_id, current.donor_scope) is True,
                   "disposition-unverified", f"{current.donor_scope.key} may still be using this machine",
                   scope=current.donor_scope.key)
            returned = tx.update(allocation_id, current.version, now, donor_returned=True)
            tx.append(returned, "donor_returned", self._writer.writer_id, now, evidence="appointment authority",
                      donor=current.donor_scope.key)
            return returned


__all__ = ["AppointmentAuthority", "AuthorityQuery", "DiskGrowth", "Ec2TransportAdapterSpec", "FLEET_REFUSALS",
           "FaultInjectingCountingProvider", "FleetAllocation", "FleetDecision", "FleetQuotaRefused",
           "FleetQuotaStore", "FleetQuotaWriter", "FleetRelease", "FleetRequest", "FleetTransaction",
           "HistoryEvent", "InjectedCrash", "LeaseRenewal", "MachineProviderPort", "PROVIDER_CONTRACT",
           "PROVISION_RETRY_SECONDS", "PortMapping", "ProtectedFleetConfig", "RENEWAL_DEMAND_FRESH_SECONDS",
           "RenewalRequest", "StorageReading", "TransferRequest", "TransferResult", "WriterIdentity"]
