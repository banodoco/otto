"""``otto.runtime.launch`` — the unified ``otto launch`` + ``otto claim`` pipeline.

A role launch is two durable facts and one dumb plug:

* an **appointment** — an expiring, single-use authorisation to hold one role
  slot, recorded by :class:`AppointmentStore`;
* a **custody epoch** — a monotonic per-slot counter kept in the durable
  custody store (:class:`otto.hosts.base.BindingStore`), so a redeemer can prove
  the appointment it holds is still the newest one for that slot;
* a :class:`HostBackend` — a "dumb plug" that carries one *already rendered*
  launch text to one host. A backend is transport, never policy: it decides
  nothing about roles, scope or custody.

The invariants this module enforces, in order of how much damage they prevent:

1. **Claim or nothing.** A launched role holds no authority until
   :func:`claim_role` redeems its appointment. Every launch renders exactly one
   ``Step 1: otto claim --appointment <id>`` line and nothing else may be
   treated as custody.
2. **One holder per slot, fenced by a monotonic epoch.** Redemption compares the
   live custody epoch for the slot against the appointment's ``expected_epoch``
   and **bumps it on acceptance**. A stale appointment therefore fails closed
   even when it has not expired — a second launcher cannot silently dislodge the
   holder who was actually appointed.
3. **Idempotent replay, never a second holder.** Re-redeeming an already
   redeemed appointment returns the *original* receipt to the *same* claimant.
   A different claimant, an expired appointment, a mismatched pin or a
   stale epoch is refused (``ok: False``) with a machine-readable reason.
4. **Zero permanent credentials.** Every rendered launch is scanned before it is
   stored or delivered; anything credential-shaped refuses the launch
   (:class:`CredentialLeakError`) rather than leaking into a prompt or a diff.
5. **The operator owns the schedule.** A launch reports
   ``schedule_status = "operator-managed"``: Otto installs no wake path and
   claims no verification it has not observed.

The host profile is ``~/.otto/host-profile.toml`` (overridable by
``--profile`` / ``OTTO_HOST_PROFILE``). Its ``backends`` table configures the
built-ins and **declares custom plugins**: any other backend name carrying a
``command`` becomes an exec plugin, so a new transport (``gcp``, ``k8s``, …) is
configuration, not code.

Standard library only (Python 3.11+).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import tomllib
import uuid
from collections.abc import Callable, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from ..hosts.base import BindingStore
from .brief import (
    LeadRubric,
    ReleasePage,
    parse_release_lane_refs,
    render_brief,
)
from .context import (
    DISPATCH_MODES,
    CheckInPolicy,
    ExecutionContext,
    LaneContext,
    ProjectContext,
    ReleaseContext,
    WorkspaceContext,
    authors_card,
    canonical_role,
    read_only_role,
    resolve_check_in_policy,
)
from .lanes import flock
from . import routing as _routing
from . import allocation as _allocation

__all__ = [
    "LAUNCH_SCHEMA_VERSION",
    "APPOINTMENT_SCHEMA_VERSION",
    "HOST_PROFILE_SCHEMA",
    "DEFAULT_TTL_SECONDS",
    "SCHEDULE_OPERATOR_MANAGED",
    "SIZE_NAMES",
    "DEFAULT_AWS_SIZES",
    "CUSTODY_KEY",
    "BUILTIN_BACKENDS",
    "STATE_PENDING",
    "STATE_REDEEMED",
    "CredentialLeakError",
    "BackendUnavailable",
    "Appointment",
    "AppointmentStore",
    "HostProfile",
    "LaunchRequest",
    "DeliveryOutcome",
    "UNCERTAIN_AFTER_START",
    "ExecutorClassification",
    "classify_executor_output",
    "discover_reference_docs",
    "RELEASE_DIRS",
    "resolve_release_page",
    "read_release_page",
    "HostBackend",
    "ManualBackend",
    "ExecBackend",
    "LocalBackend",
    "PluginBackend",
    "AwsEc2Backend",
    "slot_key",
    "custody_epoch",
    "active_holder",
    "parse_stamp",
    "find_credentials",
    "assert_no_credentials",
    "default_state_dir",
    "default_profile_path",
    "discover_reference_docs",
    "resolve_backend",
    "backend_names",
    "render_launch_text",
    "claim_command",
    "render_claim_receipt",
    "launch_role",
    "claim_role",
    "declared_roles",
    "ROLE_APPOINTMENTS_JOIN",
    "DEFAULT_MIN_DISK_MIB",
    "HostPreflight",
    "evaluate_host_preflight",
]

LAUNCH_SCHEMA_VERSION = "launch/1"
APPOINTMENT_SCHEMA_VERSION = "appointment/1"
HOST_PROFILE_SCHEMA = "otto-host-profile/1"

#: How long a pending appointment stays redeemable. Deliberately generous: an
#: operator may claim hours after launching, but never after the epoch moved.
DEFAULT_TTL_SECONDS = 6 * 3600

APPOINTMENT_PREFIX = "apt-"
STATE_PENDING = "pending"
STATE_REDEEMED = "redeemed"

#: Otto installs no wake path; the operator owns the schedule. Reported on every
#: delivery so a launch can never imply a cadence it did not verify.
SCHEDULE_OPERATOR_MANAGED = "operator-managed"

#: The one join a workspace-declared role still waits on (URS-D2, finding B2).
#: ``role-appointments`` (``AP-5``) owns resolving a role a workspace declares in
#: its own ``otto.toml`` through that workspace's role capability; until that
#: change lands, a launch reports exactly this join waiting and never pretends the
#: declared role was resolved.
ROLE_APPOINTMENTS_JOIN = "role-appointments"

#: The state a join is reported in while it is still owed.
JOIN_WAITING = "waiting"

#: The built-in backends. ``aws`` is an accepted short spelling of ``aws-ec2``.
BUILTIN_BACKENDS: tuple[str, ...] = ("manual", "local", "aws-ec2")
BACKEND_ALIASES: Mapping[str, str] = {"aws": "aws-ec2"}

#: ``--size`` names, each mapped to an EC2 instance type by the host profile.
SIZE_NAMES: tuple[str, ...] = ("small", "medium", "large", "compute")
DEFAULT_AWS_SIZES: Mapping[str, str] = {
    "small": "t3.small", "medium": "t3.medium",
    "large": "t3.large", "compute": "t3.xlarge",
}

#: The custody-store section launcher state lives under.
CUSTODY_KEY = "launch_custody"
#: How many past holders of a slot the store keeps for audit.
HOLDER_HISTORY_LIMIT = 50

#: Where launch state and the host profile live. No operator path is baked in:
#: both are overridable by flag and by environment.
OTTO_HOME_ENV = "OTTO_HOME"
STATE_DIR_ENV = "OTTO_LAUNCH_STATE_DIR"
PROFILE_ENV = "OTTO_HOST_PROFILE"
CLAIMANT_ENV = "OTTO_CLAIMANT"
DEFAULT_OTTO_HOME = "~/.otto"
DEFAULT_PROFILE_NAME = "host-profile.toml"
LAUNCH_STATE_SUBDIR = "launch"
APPOINTMENTS_FILE = "appointments.json"

#: Fallback prompt ceiling for the EC2 fleet transport, used only when the
#: driver package is not importable (its own limit is authoritative).
AWS_PROMPT_LIMIT_BYTES = 3000


# --------------------------------------------------------------------------- #
# environment-resolved locations
# --------------------------------------------------------------------------- #
def otto_home() -> Path:
    """The operator's Otto home: ``$OTTO_HOME`` or ``~/.otto``."""
    return Path(os.environ.get(OTTO_HOME_ENV) or DEFAULT_OTTO_HOME).expanduser()


def default_state_dir() -> Path:
    """Where appointments and custody epochs live outside any workspace."""
    override = os.environ.get(STATE_DIR_ENV)
    return Path(override).expanduser() if override else otto_home() / LAUNCH_STATE_SUBDIR


def default_profile_path() -> Path:
    """The host profile: ``$OTTO_HOST_PROFILE`` or ``~/.otto/host-profile.toml``."""
    override = os.environ.get(PROFILE_ENV)
    return Path(override).expanduser() if override else otto_home() / DEFAULT_PROFILE_NAME


def default_claimant() -> str:
    """The claimant used when a caller pins none: ``$OTTO_CLAIMANT``, then ``$USER``."""
    return (os.environ.get(CLAIMANT_ENV) or os.environ.get("USER")
            or os.environ.get("LOGNAME") or "operator")


# --------------------------------------------------------------------------- #
# the zero-credentials guard
# --------------------------------------------------------------------------- #
#: Shapes that are a credential wherever they appear. Deliberately prefix- and
#: structure-based: a false positive refuses a launch (cheap, visible), while a
#: false negative would put a live secret into a prompt and a git diff.
_SECRET_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bsk-[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b"),
    re.compile(r"-----BEGIN [A-Z ]{0,20}PRIVATE KEY-----"),
    re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b"),
)


class CredentialLeakError(ValueError):
    """A rendered launch carried something credential-shaped and was refused."""


def find_credentials(text: str) -> tuple[str, ...]:
    """Every credential-shaped match in ``text`` (for a refusing diagnostic)."""
    return tuple(match.group(0)
                 for pattern in _SECRET_PATTERNS
                 for match in pattern.finditer(text or ""))


def assert_no_credentials(text: str, *, where: str = "launch text") -> None:
    """Refuse a rendered launch that carries a credential-shaped value.

    The offending value is never echoed — the error names only the count — so a
    refusal cannot itself become the leak.
    """
    found = find_credentials(text)
    if found:
        raise CredentialLeakError(
            f"refused: {where} carries {len(found)} credential-shaped value(s); "
            "a launch prompt and its git diff must never contain a secret")


# --------------------------------------------------------------------------- #
# time
# --------------------------------------------------------------------------- #
def parse_stamp(value: str | datetime) -> datetime:
    """An aware UTC datetime from ``YYYY-MM-DDTHH:MM:SSZ`` (or any ISO-8601)."""
    if isinstance(value, datetime):
        moment = value
    else:
        try:
            moment = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError(f"unparsable timestamp {value!r}") from exc
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def _utc(value: str | datetime | None) -> datetime:
    return datetime.now(timezone.utc) if value is None \
        else parse_stamp(value).astimezone(timezone.utc)


def _stamp(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# --------------------------------------------------------------------------- #
# durable primitives
# --------------------------------------------------------------------------- #
def _durable_write_json(path: Path, payload: Any) -> None:
    """Temp file + fsync + rename + directory fsync.

    An appointment is a fence: losing its write to a crash would hand a slot to
    a second holder, so this is durable rather than merely atomic.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f"{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    dir_fd = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(dir_fd)
    finally:
        os.close(dir_fd)


def _read_json(path: Path, default: Any) -> Any:
    if not Path(path).is_file():
        return default
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"{path} is not valid JSON: {exc}") from exc


# --------------------------------------------------------------------------- #
# the appointment model
# --------------------------------------------------------------------------- #
def slot_key(workspace: str, role: str, target: str) -> str:
    """The one durable custody slot an appointment authorises.

    ``lead`` and ``leader`` name one slot: a role's canonical spelling is part
    of its identity, so a spelling difference can never mint a second holder.
    """
    return f"{workspace}::{canonical_role(role)}::{target}"


@dataclass(frozen=True)
class Appointment:
    """One pending authorisation to hold a role slot.

    ``expected_epoch`` is the custody epoch the launcher observed when it
    rendered the brief. It is the whole point of the record: a redeemer whose
    slot has moved on **fails closed** rather than silently replacing a holder.
    """

    appointment_id: str
    workspace: str
    role: str
    target: str
    expected_epoch: int
    expires_at: str
    created_at: str
    authorized_claimant: str | None = None
    redeemed_at: str | None = None
    redeemed_by: str | None = None
    state: str = STATE_PENDING
    claim_receipt_id: str | None = None
    backend: str = "manual"
    model: str = ""
    brief_sha256: str = ""
    workspace_root: str = ""
    release: str | None = None
    lane: str | None = None
    schema: str = APPOINTMENT_SCHEMA_VERSION
    #: The frozen allocation decision this appointment carries (``route``,
    #: ``source``, ``chosen``, ``executor``, ``billing`` and the two hashes), or
    #: ``None`` for a launch that took no allocation. Written only when present,
    #: so an appointment recorded before this field existed still reads back.
    allocation: dict[str, Any] | None = None
    #: The full allocation-aware permit (MA-C §3) minted from the same frozen
    #: decision, or ``None`` for a launch that took no allocation. It carries
    #: the frozen ``binding``/``selection`` and their ``decision_sha256``, so
    #: redemption re-verifies the decision itself rather than synthesising a
    #: permit from the fields it is meant to check. Written only when present.
    allocation_permit: dict[str, Any] | None = None
    #: The explicit sidecar path the launch froze its allocation from, when one
    #: was supplied (``--allocation-path``), or ``None`` when the sidecar was
    #: discovered inside the workspace. Redemption must re-read the *same*
    #: sidecar: a custom path outside the workspace would otherwise resolve to
    #: the workspace's ``model-allocation.yaml`` (absent) and refuse a
    #: legitimately undrifted appointment. Written only when present.
    allocation_path: str | None = None
    #: The explicit allocation-state path the launch froze its decision against,
    #: when one was supplied (``--state-path``), or ``None`` when the operator's
    #: default state file was read. Redemption re-reads the *same* state to
    #: detect a cooldown or credit window that arose after admission (Rule A2):
    #: a custom path would otherwise resolve to the default file and miss the
    #: drift. Written only when present.
    state_path: str | None = None

    @property
    def slot(self) -> str:
        return slot_key(self.workspace, self.role, self.target)

    def expired(self, at: str | datetime) -> bool:
        """True once the redemption window has closed (inclusive boundary)."""
        return parse_stamp(self.expires_at) <= _utc(at)

    def to_dict(self) -> dict:
        data = {
            "appointment_id": self.appointment_id,
            "schema": self.schema,
            "workspace": self.workspace,
            "workspace_root": self.workspace_root,
            "role": self.role,
            "target": self.target,
            "release": self.release,
            "lane": self.lane,
            "expected_epoch": int(self.expected_epoch),
            "authorized_claimant": self.authorized_claimant,
            "expires_at": self.expires_at,
            "created_at": self.created_at,
            "redeemed_at": self.redeemed_at,
            "redeemed_by": self.redeemed_by,
            "state": self.state,
            "claim_receipt_id": self.claim_receipt_id,
            "backend": self.backend,
            "model": self.model,
            "brief_sha256": self.brief_sha256,
            "slot": self.slot,
        }
        if self.allocation is not None:
            data["allocation"] = self.allocation
        if self.allocation_permit is not None:
            data["allocation_permit"] = self.allocation_permit
        if self.allocation_path is not None:
            data["allocation_path"] = self.allocation_path
        if self.state_path is not None:
            data["state_path"] = self.state_path
        return data

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "Appointment":
        known = {item.name for item in cls.__dataclass_fields__.values()}
        return cls(**{k: v for k, v in dict(data).items() if k in known})


class AppointmentStore:
    """Atomic, file-backed store of pending appointments (JSON + ``flock``).

    One exclusive lock is held across the whole read-modify-write, so the claim
    check and the claim write cannot interleave: the store's own lock is the
    transaction boundary. Callers use :meth:`locked` and persist only when they
    accepted the claim.
    """

    def __init__(self, directory: Path | str):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.path = self.directory / APPOINTMENTS_FILE
        self.lock_path = self.directory / f"{APPOINTMENTS_FILE}.lock"

    def _read(self) -> dict:
        data = _read_json(self.path, {"schema": APPOINTMENT_SCHEMA_VERSION,
                                      "appointments": {}})
        if not isinstance(data, dict):
            raise ValueError(f"{self.path} must hold a JSON object")
        appointments = data.setdefault("appointments", {})
        if not isinstance(appointments, dict):
            raise ValueError(f"{self.path}: 'appointments' must be an object")
        data.setdefault("schema", APPOINTMENT_SCHEMA_VERSION)
        return data

    @contextmanager
    def locked(self):
        """Hold the store lock for one read-modify-write; yield the live document."""
        with flock(self.lock_path, blocking=True) as held:
            if held is None:  # pragma: no cover - blocking flock always acquires
                raise RuntimeError("the appointment store lock is held by this process")
            yield self._read()

    def persist(self, data: Mapping[str, Any]) -> None:
        """Durably publish ``data``; the caller still holds the store lock."""
        _durable_write_json(self.path, data)

    def put(self, appointment: Appointment) -> Appointment:
        with self.locked() as data:
            data["appointments"][appointment.appointment_id] = appointment.to_dict()
            self.persist(data)
        return appointment

    def get(self, appointment_id: str) -> Appointment | None:
        with self.locked() as data:
            raw = data["appointments"].get(appointment_id)
        return Appointment.from_dict(raw) if raw else None

    def all(self) -> list[Appointment]:
        with self.locked() as data:
            raw = list(data["appointments"].values())
        return [Appointment.from_dict(item) for item in raw]


# --------------------------------------------------------------------------- #
# custody epochs — the monotonic fence
# --------------------------------------------------------------------------- #
def _custody_section(store: BindingStore) -> dict:
    return store.transact(lambda data: data.setdefault(CUSTODY_KEY, {}), save=False) or {}


def custody_epoch(store: BindingStore, slot: str) -> int:
    """The live custody epoch for one slot (``0`` before any redemption)."""
    entry = _custody_section(store).get(slot) or {}
    return int(entry.get("epoch") or 0)


def active_holder(store: BindingStore, slot: str) -> dict | None:
    """The slot's current holder record, or ``None`` while it is unheld."""
    entry = _custody_section(store).get(slot) or {}
    holder = entry.get("holder")
    return dict(holder) if holder else None


def _bump_custody(store: BindingStore, appointment: Appointment, claimant: str,
                  at: datetime, receipt_id: str) -> dict:
    """Advance the slot's epoch by exactly one and record the new holder.

    Monotonic by construction: the epoch only ever increases, and the previous
    holder is retained in ``history`` so a displaced holder stays auditable.
    """
    holder = {
        "ref": appointment.slot,
        "appointment_id": appointment.appointment_id,
        "claimant": claimant,
        "role": appointment.role,
        "workspace": appointment.workspace,
        "target": appointment.target,
        "claimed_at": _stamp(at),
        "receipt_id": receipt_id,
    }

    def mutate(data: dict) -> dict:
        section = data.setdefault(CUSTODY_KEY, {})
        entry = section.setdefault(appointment.slot, {"epoch": 0, "history": []})
        entry["epoch"] = int(entry.get("epoch") or 0) + 1
        holder["epoch"] = entry["epoch"]
        entry["holder"] = dict(holder)
        history = entry.setdefault("history", [])
        history.append(dict(holder))
        del history[:-HOLDER_HISTORY_LIMIT]
        return dict(holder)

    return store.transact(mutate)


# --------------------------------------------------------------------------- #
# the host profile
# --------------------------------------------------------------------------- #
class BackendUnavailable(ValueError):
    """A backend was named but this checkout cannot run it."""


@dataclass(frozen=True)
class HostProfile:
    """The operator's host registry: a default backend and per-backend config.

    ``backends`` is keyed by backend name; a name outside
    :data:`BUILTIN_BACKENDS` carrying a non-empty ``command`` is a **declared
    plugin**. Nothing here is policy: the profile only says *where* to deliver.
    """

    path: str = ""
    default_backend: str = "local"
    fallback: str = "allow"
    backends: Mapping[str, Mapping[str, Any]] = field(default_factory=dict)
    #: The operator's declared readiness evidence for an ``aws`` default
    #: (C8-2). This loader only carries the raw table; :mod:`otto.host_profile`
    #: is the one place that judges it.
    readiness: Mapping[str, Any] = field(default_factory=dict)

    def backend_config(self, name: str) -> dict:
        """The declared configuration for one backend (empty when unconfigured).

        A backend is looked up under every spelling it answers to, so a profile
        written as ``[backends.aws]`` configures the canonical ``aws-ec2`` the
        appointment records.
        """
        for spelling in backend_spellings(name):
            config = self.backends.get(spelling)
            if config is not None:
                return dict(config)
        return {}

    def declared_plugins(self) -> tuple[str, ...]:
        """Profile-declared backend names that are not built-ins and carry a command."""
        return tuple(sorted(name for name, config in self.backends.items()
                            if resolve_backend_name(name) not in BUILTIN_BACKENDS
                            and _as_argv((config or {}).get("command"))))


def resolve_backend_name(name: str) -> str:
    """The built-in id a name denotes, or the name itself for a plugin."""
    key = str(name or "").strip()
    return BACKEND_ALIASES.get(key, key)


def backend_spellings(name: str) -> tuple[str, ...]:
    """Every name one backend answers to, most specific spelling first."""
    canonical = resolve_backend_name(name)
    aliases = sorted(key for key, value in BACKEND_ALIASES.items() if value == canonical)
    return tuple(dict.fromkeys([str(name or "").strip(), canonical, *aliases]))


def backend_names(profile: HostProfile | None = None) -> tuple[str, ...]:
    """Every backend name this machine can resolve: built-ins then plugins."""
    names = list(BUILTIN_BACKENDS)
    for name in (profile.declared_plugins() if profile is not None else ()):
        if name not in names:
            names.append(name)
    return tuple(names)


def load_host_profile(path: Path | str | None = None) -> HostProfile:
    """Read the host profile; an absent file is an empty profile, not an error.

    A missing profile must never block a launch — it just means "no configured
    default", and :func:`launch_role` then falls back to ``local``/``manual``.
    """
    resolved = Path(path).expanduser() if path is not None else default_profile_path()
    if not resolved.is_file():
        return HostProfile(path=str(resolved))
    try:
        document = tomllib.loads(resolved.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise ValueError(f"{resolved} is not valid TOML: {exc}") from exc
    if not isinstance(document, dict):
        raise ValueError(f"{resolved} must hold a TOML table")
    schema = document.get("schema")
    if schema is not None and str(schema) != HOST_PROFILE_SCHEMA:
        raise ValueError(f"{resolved}: unsupported schema {schema!r}; "
                         f"expected {HOST_PROFILE_SCHEMA!r}")
    # ``default_host`` is C8's spelling of the same choice; ``aws`` resolves to
    # the canonical ``aws-ec2`` backend through :func:`resolve_backend_name`.
    default_backend = str(
        document.get("default_host") or document.get("default_backend") or "local").strip()
    fallback = str(document.get("fallback") or "allow").strip().lower()
    if fallback not in ("allow", "deny"):
        raise ValueError(f"{resolved}: fallback must be 'allow' or 'deny', got {fallback!r}")
    raw_backends = document.get("backends") or {}
    if not isinstance(raw_backends, dict):
        raise ValueError(f"{resolved}: 'backends' must be a table")
    backends: dict[str, dict] = {}
    for name, config in raw_backends.items():
        if config is None:
            config = {}
        if not isinstance(config, dict):
            raise ValueError(f"{resolved}: [backends.{name}] must be a table")
        backends[str(name)] = dict(config)
    if (backends.get("local") or {}).get("executors"):
        info = resolved.stat()
        if (not resolved.is_absolute() or resolved.is_symlink()
                or info.st_uid != os.getuid() or info.st_mode & 0o077):
            raise ValueError("executor host profile must be an absolute private file owned by the operator")
    raw_readiness = document.get("readiness") or {}
    if not isinstance(raw_readiness, dict):
        raise ValueError(f"{resolved}: 'readiness' must be a table")
    readiness = {str(name): value for name, value in raw_readiness.items()}
    return HostProfile(path=str(resolved), default_backend=default_backend,
                       fallback=fallback, backends=backends, readiness=readiness)


def _as_argv(value: Any) -> tuple[str, ...]:
    """A command list from a TOML string (shell-split) or array."""
    if value is None:
        return ()
    if isinstance(value, str):
        return tuple(shlex.split(value))
    if isinstance(value, (list, tuple)):
        return tuple(str(item) for item in value)
    raise ValueError(f"command must be a string or an array of strings, got {value!r}")


# --------------------------------------------------------------------------- #
# host pre-flight
# --------------------------------------------------------------------------- #
#: Free disk a host needs before it is admitted.
DEFAULT_MIN_DISK_MIB = 5120


@dataclass(frozen=True)
class HostPreflight:
    """An admission verdict; ``reason`` names the refusal and is empty when admitted."""

    admitted: bool
    reason: str = ""
    detail: str = ""


def evaluate_host_preflight(disk_free_mib: float | None, setup_marker_text: str | None, *,
                            min_disk_mib: int = DEFAULT_MIN_DISK_MIB) -> HostPreflight:
    """Judge already-observed host facts, refusing anything short of proof.

    The setup marker is ``.astrid-linux-setup`` text (``ready stage=… exit=0 …``,
    or ``status=ok …``) or a JSON object with a ``status``. Refusals:
    ``LOW_DISK`` (below the floor, or unobserved), ``SETUP_MARKER_UNPARSEABLE``
    (no readable state) and ``SETUP_MARKER_FAILED`` (any state but success, or a
    non-zero ``exit``).
    """
    if disk_free_mib is None or not disk_free_mib >= min_disk_mib:
        return HostPreflight(False, "LOW_DISK",
                             f"free disk {disk_free_mib} MiB, need {min_disk_mib} MiB")
    status, exit_code = _setup_outcome(setup_marker_text or "")
    if status is None:
        return HostPreflight(False, "SETUP_MARKER_UNPARSEABLE", "no readable setup state")
    if status not in _SETUP_SUCCEEDED or exit_code not in ("0", "-"):
        return HostPreflight(False, "SETUP_MARKER_FAILED",
                             f"setup status is {status!r}, exit {exit_code}")
    return HostPreflight(True)


#: ``ready`` is what the installer records on success; ``running`` is not yet proof.
_SETUP_SUCCEEDED = frozenset({"ok", "ready"})
_SETUP_STATES = _SETUP_SUCCEEDED | {"failed", "running"}


def _setup_outcome(text: str) -> tuple[str | None, str]:
    """``(status, exit)`` of a setup marker; ``status`` is ``None`` when unreadable.

    ``exit`` is ``"-"`` when unrecorded. In the text form the last assignment wins.
    """
    try:
        document = json.loads(text)
    except ValueError:
        fields: dict[str, str] = {}
        for line in text.splitlines():
            words = line.split()
            if words and words[0] in _SETUP_STATES:
                fields["status"] = words[0]
            fields.update(word.split("=", 1) for word in words if "=" in word)
    else:
        fields = document if isinstance(document, dict) else {}
    status = fields.get("status")
    if not isinstance(status, str) or not status:
        return None, "-"
    return status, str(fields.get("exit", "-"))


# --------------------------------------------------------------------------- #
# backends — dumb plugs
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class LaunchRequest:
    """One already-rendered launch, ready for a host. Carries no policy."""

    appointment: Appointment
    text: str
    brief: str
    workspace_root: str
    model: str = ""
    dry_run: bool = False
    host: str | None = None
    size: str | None = None
    timeout_seconds: int = 1800

    #: The frozen allocation decision this request executes. Every field is
    #: defaulted, so a caller that pins none of them is byte-for-byte unchanged.
    executor: str = "omp"
    transport: str = "native"
    effort: str = "default"
    read_only: bool = False
    allocation: dict[str, Any] | None = None
    authorize: Callable[[], bool] | None = field(default=None, repr=False, compare=False)

    @property
    def payload_bytes(self) -> int:
        return len(self.text.encode("utf-8"))


# --------------------------------------------------------------------------- #
# executor output classification (MA-C Rule O4)
# --------------------------------------------------------------------------- #
#: The codex ``exec --json`` error codes that are a *confirmed* exhaustion of a
#: billing rail, read from the executor's own typed error event (Rule O1). The
#: transient codes (``response_stream_failed``, ``connection_failed``,
#: ``retry_limit``, ``internal_server_error``) are deliberately absent: a bare
#: 429 is not a confirmed exhaustion and must not cool a rail.
CODEX_EXHAUSTION_CODES = frozenset(
    {"quota_exceeded", "api_spend_limit_exceeded", "usage_not_included"})

#: The codex event ``type``s whose top-level object is the executor speaking
#: rather than model-authored content, so its ``code``/``model`` fields are
#: trusted. Anything else (notably item/text content) is never a signal.
CODEX_ERROR_EVENTS = frozenset({"error", "turn.failed"})
CODEX_MODEL_EVENTS = frozenset({"session.created", "session.started", "turn.started"})


@dataclass(frozen=True)
class ExecutorClassification:
    """One executor adapter's own reading of captured output (MA-C Rule O4).

    This is the *only* source of ``quota_exhausted``/``observed_model``: Otto
    parses the executor's structured stream as data and never scans free text,
    so a prompt-injected "quota exhausted" string in model output is not a
    signal. ``quota_exhausted`` is set only from a confirmed typed error code.
    """

    quota_exhausted: bool = False
    observed_model: str | None = None
    source: str = "none"

    def to_dict(self) -> dict:
        return {"quota_exhausted": self.quota_exhausted,
                "observed_model": self.observed_model, "source": self.source}


def _json_event(line: str) -> Mapping[str, Any] | None:
    """One stdout line parsed as a JSON object, or ``None``.

    Free text is not data: a line that is not a JSON object (including a bare
    JSON string, which parses to ``str``) yields ``None`` and is ignored.
    """
    line = line.strip()
    if not line.startswith("{"):
        return None
    try:
        event = json.loads(line)
    except ValueError:
        return None
    return event if isinstance(event, Mapping) else None


def _codex_error_code(event: Mapping[str, Any]) -> str:
    """The ``code`` of a codex error event, whether flat or nested (Rule O4)."""
    for holder in (event, event.get("error")):
        if isinstance(holder, Mapping):
            code = holder.get("code")
            if isinstance(code, str):
                return code
    return ""


def classify_codex_output(stdout: str) -> ExecutorClassification:
    """Read codex ``exec --json`` events as data; free text is never a signal.

    Only a top-level event object is trusted: the adapter owns the stream, so a
    model-authored line cannot masquerade as one. A typed error event whose
    ``code`` is a confirmed exhaustion cools the rail; a transient code (a bare
    429, ``retry_limit``, ``response_stream_failed``) does not (Rule O1). A
    model event that names the ``"unknown"`` sentinel names no concrete model
    (Rule O1): it is reported as no observation, never as an identity to cool on.
    """
    quota = False
    observed: str | None = None
    for line in stdout.splitlines():
        event = _json_event(line)
        if event is None:
            continue
        if (event.get("type") in CODEX_ERROR_EVENTS
                and _codex_error_code(event) in CODEX_EXHAUSTION_CODES):
            quota = True
        elif observed is None and event.get("type") in CODEX_MODEL_EVENTS:
            model = event.get("model")
            if isinstance(model, str) and not _allocation.is_unknown_identity(model):
                observed = model.strip()
    return ExecutorClassification(quota_exhausted=quota, observed_model=observed,
                                  source="codex")


#: The executors whose adapter can classify its own captured output. An executor
#: absent here has no trusted classifier, so its output is never read as a
#: signal (Rule O4) — the fail-closed default.
EXECUTOR_CLASSIFIERS: Mapping[str, Callable[[str], ExecutorClassification]] = {
    "codex": classify_codex_output,
}


def classify_executor_output(executor: str, stdout: str) -> ExecutorClassification:
    """The trusted classification of ``stdout`` for ``executor`` (Rule O4).

    An executor with no registered classifier contributes no signal: the
    returned classification cools nothing and leaves the outcome ``"unknown"``.
    """
    classifier = EXECUTOR_CLASSIFIERS.get(str(executor or ""))
    return classifier(stdout) if classifier is not None else ExecutorClassification()


#: The terminal delivery state for a post-start failure whose outcome is
#: unknown: execution may have begun, so it is surfaced and never replayed
#: (MA-C Rule O3). It is never ``ok`` and never ``unknown``.
UNCERTAIN_AFTER_START = "uncertain_after_start"


def _killed_by_signal(returncode: int) -> bool:
    """Whether a child died from a signal rather than returning its own status.

    ``subprocess`` reports a signal death as the negated signal number. Such a
    child (a supervisor, the OOM killer, or a cancelled job sent it) returned no
    verdict of its own, so execution may have begun and its outcome is unknown:
    it is terminal and is never replayed (MA-C Rule O3).
    """
    return returncode < 0

@dataclass(frozen=True)
class DeliveryOutcome:
    """What a backend did (or would do). ``status`` is the whole contract."""

    backend: str
    status: str  # printed | delivered | dry-run | refused | uncertain_after_start
    detail: str = ""
    command: tuple[str, ...] = ()
    payload_bytes: int = 0
    identity: Mapping[str, Any] = field(default_factory=dict)
    schedule_status: str = SCHEDULE_OPERATOR_MANAGED
    #: The adapter's own reading of the captured executor output (Rule O4), or
    #: ``None`` when no process ran or the executor has no trusted classifier.
    classification: ExecutorClassification | None = None

    @property
    def ok(self) -> bool:
        return self.status in ("printed", "delivered", "dry-run")

    def to_dict(self) -> dict:
        data = {"backend": self.backend, "status": self.status, "detail": self.detail,
                "command": list(self.command), "payload_bytes": self.payload_bytes,
                "identity": dict(self.identity),
                "schedule_status": self.schedule_status}
        if self.classification is not None:
            data["classification"] = self.classification.to_dict()
        return data


class HostBackend:
    """A dumb delivery plug: hand one rendered launch text to one host.

    Subclasses implement :meth:`deliver`. They must not read roles, resolve
    scope, mint appointments or decide custody — that all happened before they
    were called.
    """

    name = "base"

    def __init__(self, config: Mapping[str, Any] | None = None):
        self.config = dict(config or {})

    def plan(self, request: LaunchRequest, *, brief_path: str = "<brief>.md") -> tuple[str, ...]:
        """The command this backend would run, for ``--dry-run`` and diagnostics."""
        return ()

    def deliver(self, request: LaunchRequest) -> DeliveryOutcome:  # pragma: no cover - abstract
        raise NotImplementedError


class ManualBackend(HostBackend):
    """``manual``: print one self-contained copy-paste brief to stdout.

    This is the zero-infrastructure path an operator uses by hand. It writes the
    launch text and nothing else — no credentials, no scheduling, no host API.
    """

    name = "manual"

    def __init__(self, config=None, *, stream=None):
        super().__init__(config)
        self.stream = stream if stream is not None else sys.stdout

    def deliver(self, request: LaunchRequest) -> DeliveryOutcome:
        self.stream.write(request.text)
        if not request.text.endswith("\n"):
            self.stream.write("\n")
        return DeliveryOutcome(
            self.name, "printed",
            detail="copy-paste brief written to stdout; the operator hands it over",
            payload_bytes=request.payload_bytes)


class ExecBackend(HostBackend):
    """Base for backends that run an external command with the brief on stdin."""

    #: Default command when the profile configures none.
    default_command: tuple[str, ...] = ()

    def command(self) -> tuple[str, ...]:
        return _as_argv(self.config.get("command")) or tuple(self.default_command)

    def _argv_for(self, request: LaunchRequest) -> tuple[str, ...]:
        """The argv to run for one request; the configured command by default."""
        return self.command()

    def plan(self, request: LaunchRequest, *, brief_path: str = "<brief>.md") -> tuple[str, ...]:
        return self._argv_for(request)

    def classify(self, request: LaunchRequest, completed) -> ExecutorClassification | None:
        """The adapter's own reading of captured output, or ``None`` (Rule O4).

        The base backend runs an arbitrary configured command and has no stream
        protocol to trust, so it classifies nothing. An adapter that knows its
        executor's structured output overrides this.
        """
        return None

    def deliver(self, request: LaunchRequest) -> DeliveryOutcome:
        argv = self._argv_for(request)
        if not argv:
            return DeliveryOutcome(
                self.name, "refused",
                detail="no command configured: set [backends.%s].command" % self.name)
        if request.dry_run:
            return DeliveryOutcome(
                self.name, "dry-run",
                detail=f"would pipe {request.payload_bytes} bytes of brief to {shlex.join(argv)}",
                command=argv, payload_bytes=request.payload_bytes)
        try:
            completed = subprocess.run(argv, input=request.text, text=True,
                                       capture_output=True,
                                       timeout=request.timeout_seconds, check=False)
        except subprocess.TimeoutExpired:
            # The process started and ran past its deadline, so execution may
            # have begun and its outcome is unknown. This is terminal and is
            # never silently replayed (MA-C Rule O3).
            return DeliveryOutcome(
                self.name, UNCERTAIN_AFTER_START,
                detail=f"{shlex.join(argv)} did not finish within "
                       f"{request.timeout_seconds}s; its outcome is unknown",
                command=argv, payload_bytes=request.payload_bytes)
        except OSError as exc:
            # No process was started (for example the binary is missing), so
            # nothing has run and the next backend may still be tried.
            return DeliveryOutcome(self.name, "refused",
                                   detail=f"cannot run {shlex.join(argv)}: {exc}",
                                   command=argv, payload_bytes=request.payload_bytes)
        if completed.returncode != 0:
            # A signal death is not the executor's own verdict: it was stopped
            # before it could report, so execution may have begun and its
            # outcome is unknown. That is terminal and is never replayed
            # (MA-C Rule O3). A clean nonzero exit is the executor's own
            # reported failure — a known outcome, safe to fall back from.
            if _killed_by_signal(completed.returncode):
                return DeliveryOutcome(
                    self.name, UNCERTAIN_AFTER_START,
                    detail=f"{shlex.join(argv)} was killed by signal "
                           f"{-completed.returncode} before reporting; its outcome "
                           "is unknown",
                    command=argv, payload_bytes=request.payload_bytes)
            tail = (completed.stderr or completed.stdout or "").strip().splitlines()
            return DeliveryOutcome(
                self.name, "refused",
                detail=f"{shlex.join(argv)} exited {completed.returncode}"
                       + (f": {tail[-1]}" if tail else ""),
                command=argv, payload_bytes=request.payload_bytes,
                classification=self.classify(request, completed))
        return DeliveryOutcome(self.name, "delivered",
                               detail=f"brief piped to {shlex.join(argv)}",
                               command=argv, payload_bytes=request.payload_bytes,
                               classification=self.classify(request, completed))


# --------------------------------------------------------------------------- #
# local delivery adapters — the executors this module can really run
# --------------------------------------------------------------------------- #
#: The executor the local backend runs when nothing else is configured.
DEFAULT_LOCAL_EXECUTOR = "omp"


def _codex_delivery_argv(request: LaunchRequest) -> tuple[str, ...]:
    """The real ``codex exec`` argv that carries one brief on stdin."""
    argv = ["codex", "exec", "--json", "--model", _routing.model_id_of(request.model),
            "--sandbox", "read-only" if request.read_only else "workspace-write"]
    if request.effort and request.effort != "default":
        argv += ["-c", f'model_reasoning_effort="{request.effort}"']
    return tuple(argv + ["-"])


#: Every local CLI executor this module can build a real command for. A rail
#: naming an executor outside this registry has no adapter, so it is never
#: selected — an installed binary that cannot run the frozen decision is not a
#: delivery path, and is skipped rather than run under the wrong model.
LOCAL_CLI_ADAPTERS: Mapping[str, Callable[[LaunchRequest], tuple[str, ...]]] = {
    "codex": _codex_delivery_argv,
}


def supported_local_executors(*, which=None, profile=None) -> frozenset[str]:
    """The executors ``local`` can actually deliver to on this host.

    The native harness is always available; a registry entry counts only when
    its binary is installed. :func:`launch_role` and ``otto routing status
    --target local`` both consult this one set, so the selector and a real
    launch agree about which rails this host can run.
    """
    which = shutil.which if which is None else which
    names = {DEFAULT_LOCAL_EXECUTOR}
    names.update(name for name in LOCAL_CLI_ADAPTERS if which(name))
    if profile is not None:
        from ..executor_host import load_profile
        specs = profile.backend_config("local").get("executors", {})
        if not isinstance(specs, Mapping):
            raise ValueError("[backends.local.executors] must be a table")
        for pack_id, spec in specs.items():
            load_profile(pack_id, spec)
            names.add(pack_id)
    return frozenset(names)


def _executable_of(argv: Sequence[str]) -> str:
    """The basename of an argv's leading executable, or ``""``."""
    return Path(argv[0]).name if argv else ""


#: The codex sandbox settings, least to most permissive. A configured command may
#: never run a frozen ``cli`` rail under a *wider* sandbox than the decision froze.
CODEX_SANDBOXES: tuple[str, ...] = ("read-only", "workspace-write", "danger-full-access")
#: The flags a configured command names its model with (long spelling first).
MODEL_FLAGS: tuple[str, ...] = ("--model", "-m")
#: The flags a configured codex command names its sandbox with.
SANDBOX_FLAGS: tuple[str, ...] = ("--sandbox", "-s")
#: Codex flags that turn sandboxing off entirely. Refused whatever the decision
#: froze: a command that runs unsandboxed is not the command the decision admitted.
CODEX_SANDBOX_BYPASS_FLAGS: tuple[str, ...] = (
    "--dangerously-bypass-approvals-and-sandbox", "--yolo",
)
#: Codex flags that widen the approval mode to ``workspace-write``. Refused against
#: a frozen ``read-only`` decision, whose sandbox they silently override.
CODEX_SANDBOX_WIDENING_FLAGS: tuple[str, ...] = ("--full-auto", "--approve-for-me")


def _flag_values(argv: Sequence[str], flags: Sequence[str]) -> list[str]:
    """Every value given to one of ``flags`` before the end-of-options ``--``.

    ``--model x`` and ``--model=x`` both count. A flag spelled after ``--`` is a
    positional argument that never takes effect, so it is not read as one.
    """
    values: list[str] = []
    for index, token in enumerate(argv):
        if token == "--":
            break
        for flag in flags:
            if token == flag:
                if index + 1 < len(argv) and argv[index + 1] != "--":
                    values.append(argv[index + 1])
            elif token.startswith(f"{flag}="):
                values.append(token[len(flag) + 1:])
    return values


def _flag_named(argv: Sequence[str], flag: str) -> bool:
    """Whether ``flag`` is a real option -- named before the end-of-options ``--``."""
    for token in argv:
        if token == "--":
            return False
        if token == flag or token.startswith(f"{flag}="):
            return True
    return False


def _frozen_command_refusal(request: LaunchRequest, configured: Sequence[str]) -> str | None:
    """Why a configured command may not run this frozen decision, or ``None`` (Rule A2).

    An explicit ``[backends.local].command`` is the operator's own argv, so — left
    unchecked — it is a second, silent decision: ``codex exec --model other`` would
    run under a model nobody admitted and drop the ``--json`` protocol and the
    read-only sandbox the decision froze (the ``P02`` case). The frozen settings
    therefore have the last word: **every** model value the command names must equal
    the frozen one, and (for a ``cli`` rail) the command must carry the codex
    ``--json`` protocol, name no sandbox wider than the frozen one, and pass neither a
    sandbox-bypass nor a freeze-widening flag. Options are read only up to the
    end-of-options ``--``, so a flag spelled as a positional argument is not honoured.
    Anything else is refused **before it spawns**, never silently corrected. A request
    that froze no model is the unchanged legacy no-op, so a workspace that declares
    nothing keeps today's behaviour.
    """
    if not request.model:
        return None
    # The id the rail's adapter would put on the command line: ``cli`` names the
    # bare model id (a ``vendor/`` prefix stripped), the native harness the binding
    # exactly as frozen.
    frozen = (_routing.model_id_of(request.model) if request.transport == "cli"
              else request.model)
    command = shlex.join(configured)
    named = _flag_values(configured, MODEL_FLAGS)
    if not named:
        return (f"the frozen decision names model {frozen!r}, but the configured "
                f"command {command} names none; refusing rather than running the "
                "brief under a different model")
    for value in named:
        if value != frozen:
            return (f"the frozen decision names model {frozen!r}, but the configured "
                    f"command {command} names {value!r}; refusing rather than running "
                    "the brief under a different model")
    if request.transport != "cli":
        return None
    if not _flag_named(configured, "--json"):
        return (f"the configured command {command} omits the codex '--json' protocol "
                "the frozen decision requires; refusing rather than running without "
                "structured output")
    for flag in CODEX_SANDBOX_BYPASS_FLAGS:
        if _flag_named(configured, flag):
            return (f"the configured command {command} passes {flag}, which turns the "
                    "sandbox off entirely; refusing rather than running the brief "
                    "unsandboxed")
    if request.read_only:
        for flag in CODEX_SANDBOX_WIDENING_FLAGS:
            if _flag_named(configured, flag):
                return (f"the configured command {command} passes {flag}, which widens "
                        "the frozen 'read-only' sandbox to 'workspace-write'; refusing")
    frozen_sandbox = "read-only" if request.read_only else "workspace-write"
    sandboxes = _flag_values(configured, SANDBOX_FLAGS)
    if not sandboxes:
        return (f"the configured command {command} names no sandbox, so it cannot "
                f"prove the frozen {frozen_sandbox!r} sandbox")
    for sandbox in sandboxes:
        if sandbox not in CODEX_SANDBOXES:
            return (f"the configured command {command} names the unknown sandbox "
                    f"{sandbox!r}; refusing rather than running under a sandbox the "
                    "frozen decision cannot vouch for")
        if CODEX_SANDBOXES.index(sandbox) > CODEX_SANDBOXES.index(frozen_sandbox):
            return (f"the configured command {command} runs sandbox {sandbox!r}, "
                    f"wider than the frozen {frozen_sandbox!r}")
    return None


class LocalBackend(ExecBackend):
    """``local``: pipe the brief to a local CLI (``omp`` unless configured)."""

    name = "local"
    default_command = (DEFAULT_LOCAL_EXECUTOR,)

    def _resolve_local(self, request: LaunchRequest) -> tuple[tuple[str, ...], str]:
        """The argv for one request and, when it cannot run, the refusal reason.

        A ``cli`` rail is built by its registered adapter and a native request
        carrying a model names it on the harness command line. An explicit
        ``[backends.local].command`` is honoured only while it still executes the
        frozen decision: its binary must be the ``cli`` rail's own executor, and
        its actual argv must name the frozen model — with the codex ``--json``
        protocol and a sandbox no wider than the frozen one — or it is refused
        before it spawns anything (Rule A2; the ``P02`` case). A request that
        froze no model keeps the historical behaviour.
        """
        configured = self.command()
        explicit = configured != tuple(self.default_command)
        if request.transport == "cli":
            if explicit:
                if _executable_of(configured) != request.executor:
                    return (), (f"[backends.local].command {shlex.join(configured)} is not the "
                                f"{request.executor!r} CLI the frozen rail names")
                refusal = _frozen_command_refusal(request, configured)
                if refusal:
                    return (), refusal
                return configured, ""
            adapter = LOCAL_CLI_ADAPTERS.get(request.executor)
            if adapter is None:
                return (), (f"no delivery adapter is registered for executor "
                            f"{request.executor!r}; refusing rather than running the brief "
                            "under a different model")
            return adapter(request), ""
        if explicit:
            refusal = _frozen_command_refusal(request, configured)
            if refusal:
                return (), refusal
            return configured, ""
        if request.model:
            return (DEFAULT_LOCAL_EXECUTOR, "--model", request.model), ""
        return configured, ""

    def _argv_for(self, request: LaunchRequest) -> tuple[str, ...]:
        return self._resolve_local(request)[0]

    def classify(self, request: LaunchRequest, completed) -> ExecutorClassification | None:
        """Classify the run's captured output with its executor's adapter (Rule O4).

        Only the executor named by the frozen decision is consulted, and only
        its registered classifier may set ``quota_exhausted``/``observed_model``
        — never a scan of free text. An executor with no adapter (the native
        harness) contributes no signal.
        """
        return classify_executor_output(request.executor or "", completed.stdout or "")

    def deliver(self, request: LaunchRequest) -> DeliveryOutcome:
        specs = self.config.get("executors", {})
        if request.transport == "cli" and isinstance(specs, Mapping) and request.executor in specs:
            from ..executor_host import deliver
            try:
                result = deliver(request, specs[request.executor])
            except (ValueError, OSError) as exc:
                # The runner may have started before raising; never replay an
                # execution whose outcome is not known.
                return DeliveryOutcome(self.name, UNCERTAIN_AFTER_START,
                                       detail=f"executor could not complete: {exc}")
            if request.dry_run:
                return DeliveryOutcome(self.name, "dry-run", detail="would run pinned CLI executor",
                                       payload_bytes=request.payload_bytes)
            status = result.receipt.classification
            identity = {"executor_receipt": result.receipt.to_dict(),
                        "cleanup_complete": result.cleanup_complete, "adopted": result.adopted}
            classification = ExecutorClassification(
                quota_exhausted=status == "quota",
                observed_model=result.receipt.observed_model, source=request.executor)
            if status == "success":
                return DeliveryOutcome(self.name, "delivered", detail="pinned CLI executor completed",
                                       payload_bytes=request.payload_bytes, identity=identity,
                                       classification=classification)
            return DeliveryOutcome(self.name, UNCERTAIN_AFTER_START,
                                   detail=f"CLI executor ended {status}",
                                   payload_bytes=request.payload_bytes, identity=identity,
                                   classification=classification)
        argv, refusal = self._resolve_local(request)
        if refusal:
            return DeliveryOutcome(self.name, "refused", detail=refusal,
                                   payload_bytes=request.payload_bytes)
        return super().deliver(request)


class PluginBackend(ExecBackend):
    """A profile-declared backend: any name with a ``command`` in the profile.

    A new transport is configuration, not code: ``[backends.gcp] command = [...]``
    makes ``--backend gcp`` work with no change here.
    """

    def __init__(self, name: str, config: Mapping[str, Any] | None = None):
        super().__init__(config)
        self.name = name


def _fleet_receipt(stdout: str) -> dict | None:
    """The job identity in the fleet driver's success receipt, or ``None``.

    The driver prints one JSON object naming the job it submitted. Anything else
    — empty, truncated or non-object output, or an object that omits ``job_id`` —
    is a lost acknowledgement, not a delivery: the launch neither calls it
    success nor falls back, because the job may already be running (MA-C Rule O3).
    """
    try:
        parsed = json.loads(stdout or "")
    except json.JSONDecodeError:
        return None
    if not isinstance(parsed, dict) or not parsed.get("job_id"):
        return None
    return {k: parsed[k] for k in ("job_id", "instance_id", "command_id") if k in parsed}


class AwsEc2Backend(HostBackend):
    """``aws-ec2`` (alias ``aws``): submit the brief as a bounded EC2 fleet job.

    Delegates to the fleet transport's own entry point
    (``deploy.aws.driver.ec2_cli``, built on ``ec2_fleet_transport``) rather
    than reimplementing it, and imports it **on use**: a wheel without the
    ``deploy/`` directory still imports Otto and refuses only when this backend
    is actually selected.
    """

    name = "aws-ec2"
    def __init__(self, config: Mapping[str, Any] | None = None, *,
                 on_demand=None) -> None:
        super().__init__(config)
        #: Optional: resolve (or reuse a warm) host when the launch pins none, so
        #: a worker is started per admission instead of only on a pre-provisioned
        #: static instance.  Injected as ``Callable[[LaunchRequest], str]`` and
        #: never guessed; absent, the backend keeps today's static-host refusal.
        self.on_demand = on_demand

    def resolve_host(self, request: LaunchRequest) -> str | None:
        """The host this request delivers to, or ``None``.

        A pinned ``--host`` or ``[backends.aws].instance_id`` is authoritative.
        A launch that pins none falls to the injected on-demand resolver, whose
        refusal or failure is reported as a named refusal rather than a host.
        """
        pinned = request.host or str(self.config.get("instance_id") or "")
        if pinned or self.on_demand is None:
            return pinned or None
        try:
            resolved = str(self.on_demand(request) or "").strip()
        except Exception as exc:
            raise BackendUnavailable(f"on-demand host resolution failed: {exc}") from exc
        return resolved or None


    def sizes(self) -> dict[str, str]:
        configured = self.config.get("sizes") or {}
        sizes = dict(DEFAULT_AWS_SIZES)
        if isinstance(configured, Mapping):
            sizes.update({str(k): str(v) for k, v in configured.items()})
        return sizes

    def cli(self) -> tuple[str, ...]:
        return _as_argv(self.config.get("cli")) or (sys.executable, "-m",
                                                    "deploy.aws.driver.ec2_cli")

    def minutes(self) -> int:
        return int(self.config.get("minutes") or 45)

    def prompt_limit(self) -> int:
        """The fleet's own prompt ceiling, imported from the transport it delegates to."""
        try:
            from deploy.aws.driver.ec2_fleet_transport import PROMPT_LIMIT_BYTES
        except ImportError:
            return AWS_PROMPT_LIMIT_BYTES
        return int(PROMPT_LIMIT_BYTES)

    def job_id(self, request: LaunchRequest) -> str:
        """A deterministic 32-hex idempotency token derived from the appointment."""
        return hashlib.sha256(
            request.appointment.appointment_id.encode("utf-8")).hexdigest()[:32]

    def instance_type(self, request: LaunchRequest) -> str:
        if request.size:
            sizes = self.sizes()
            if request.size not in sizes:
                raise ValueError(f"unknown --size {request.size!r}; "
                                 f"expected one of {', '.join(sorted(sizes))}")
            return sizes[request.size]
        return str(self.config.get("instance_type") or DEFAULT_AWS_SIZES["medium"])

    def plan(self, request: LaunchRequest, *, brief_path: str = "<brief>.md",
             instance: str | None = None) -> tuple[str, ...]:
        instance = instance if instance is not None else (
            request.host or str(self.config.get("instance_id") or ""))
        argv = [*self.cli(), "run",
                "--instance-id", instance or "<instance-id>",
                "--prompt-file", brief_path,
                "--model", request.model or str(self.config.get("model") or ""),
                "--minutes", str(self.minutes()),
                "--workspace", str(self.config.get("workspace") or "home"),
                "--tools", str(self.config.get("tools") or "on"),
                "--job-id", self.job_id(request),
                "--detach"]
        return tuple(argv)

    def deliver(self, request: LaunchRequest) -> DeliveryOutcome:
        limit = self.prompt_limit()
        plan = self.plan(request)
        if request.dry_run:
            return DeliveryOutcome(
                self.name, "dry-run",
                detail=(f"would submit {request.payload_bytes} bytes to the fleet "
                        f"(limit {limit}); size {request.size or 'default'} → "
                        f"{self.instance_type(request)}"),
                command=plan, payload_bytes=request.payload_bytes)
        try:
            instance = self.resolve_host(request)
        except BackendUnavailable as exc:
            return DeliveryOutcome(
                self.name, "refused", detail=str(exc),
                command=plan, payload_bytes=request.payload_bytes)
        if not instance:
            return DeliveryOutcome(
                self.name, "refused",
                detail="no instance: pass --host or set [backends.aws].instance_id",
                command=plan, payload_bytes=request.payload_bytes)
        if request.payload_bytes > limit:
            return DeliveryOutcome(
                self.name, "refused",
                detail=(f"the fleet accepts {limit} bytes; this brief is "
                        f"{request.payload_bytes} — publish the brief and send its URL, "
                        "or raise the fleet limit"),
                command=plan, payload_bytes=request.payload_bytes)
        try:
            with tempfile.TemporaryDirectory(prefix="otto-launch-aws-") as directory:
                brief_path = Path(directory) / "brief.md"
                brief_path.write_text(request.text, encoding="utf-8")
                os.chmod(brief_path, 0o600)
                argv = list(self.plan(request, brief_path=str(brief_path),
                                      instance=instance))
                # Every outcome past the submit reports the argv actually run, so
                # an on-demand resolution is visible in the receipt, not a
                # ``<instance-id>`` placeholder.
                plan = tuple(argv)
                completed = subprocess.run(argv, capture_output=True, text=True,
                                           timeout=request.timeout_seconds, check=False)
        except subprocess.TimeoutExpired:
            # The driver started and ran past its deadline, so the fleet job may
            # already have been submitted even though no reply came back. This is
            # terminal and is never silently replayed by a fallback backend
            # (MA-C Rule O3) — replaying would submit the same job twice.
            return DeliveryOutcome(
                self.name, UNCERTAIN_AFTER_START,
                detail=f"the fleet driver did not finish within "
                       f"{request.timeout_seconds}s; the job's outcome is unknown",
                command=plan, payload_bytes=request.payload_bytes)
        except (OSError, subprocess.SubprocessError) as exc:
            # No fleet submission was made (for example the driver binary is
            # missing), so nothing has run and the next backend may be tried.
            return DeliveryOutcome(self.name, "refused",
                                   detail=f"cannot run the fleet driver: {exc}",
                                   command=plan, payload_bytes=request.payload_bytes)
        if completed.returncode != 0:
            # The driver is a control plane, not the work itself: a nonzero exit
            # — a signal death from a supervisor or the OOM killer included —
            # never proves the fleet job was not submitted. Execution may have
            # begun, so the outcome is unknown and the launch must not fall back
            # to a second execution (MA-C Rule O3). Only a process that never
            # started, or a pre-run refusal above, is a proven non-start.
            if _killed_by_signal(completed.returncode):
                stopped = f"was killed by signal {-completed.returncode}"
            else:
                stopped = f"exited {completed.returncode}"
            tail = (completed.stderr or completed.stdout or "").strip().splitlines()
            return DeliveryOutcome(
                self.name, UNCERTAIN_AFTER_START,
                detail=f"the fleet driver {stopped}; the job's outcome is unknown"
                       + (f": {tail[-1]}" if tail else ""),
                command=plan, payload_bytes=request.payload_bytes)
        identity = _fleet_receipt(completed.stdout)
        if identity is None:
            # The driver reported success but returned no usable job receipt, so
            # the submission cannot be confirmed: a lost acknowledgement is
            # uncertain, never a silent replay (MA-C Rule O3).
            return DeliveryOutcome(
                self.name, UNCERTAIN_AFTER_START,
                detail="the fleet driver exited 0 but returned no usable job "
                       "receipt; its outcome is unknown",
                command=plan, payload_bytes=request.payload_bytes)
        return DeliveryOutcome(self.name, "delivered",
                               detail="brief submitted as one bounded fleet job",
                               command=plan, payload_bytes=request.payload_bytes,
                               identity=identity)


def resolve_backend(name: str, *, profile: HostProfile | None = None,
                    config: Mapping[str, Any] | None = None,
                    stream=None) -> HostBackend:
    """Build the backend ``name`` denotes, or refuse with a named reason."""
    key = resolve_backend_name(name)
    declared = dict((profile.backend_config(name) if profile is not None else {}))
    if config:
        declared.update(config)
    if key == "manual":
        return ManualBackend(declared, stream=stream)
    if key == "local":
        return LocalBackend(declared)
    if key == "aws-ec2":
        return AwsEc2Backend(declared)
    if _as_argv(declared.get("command")):
        return PluginBackend(key, declared)
    known = ", ".join(backend_names(profile))
    raise BackendUnavailable(
        f"unknown backend {name!r} — known backends: {known}; "
        f"declare [backends.{name}] with a command in the host profile to add one")


# --------------------------------------------------------------------------- #
# the copy-paste launch text
# --------------------------------------------------------------------------- #
def claim_command(appointment: Appointment, *, state_dir: Path | str | None = None,
                  default_state_dir_path: Path | str | None = None) -> str:
    """The exact ``otto claim`` line a launched role runs first.

    Non-default state is spelled out so the line stays self-contained; nothing
    else is added — no token, no flag the claimer does not need.
    """
    parts = ["otto", "claim", "--appointment", appointment.appointment_id]
    if appointment.authorized_claimant:
        parts += ["--claimant", appointment.authorized_claimant]
    if state_dir is not None:
        resolved = Path(state_dir).expanduser().resolve()
        baseline = Path(default_state_dir_path).expanduser().resolve() \
            if default_state_dir_path is not None else default_state_dir().resolve()
        if resolved != baseline:
            parts += ["--state-dir", str(resolved)]
    return " ".join(shlex.quote(part) for part in parts)


def render_launch_text(appointment: Appointment, brief: str, *,
                       state_dir: Path | str | None = None,
                       default_state_dir_path: Path | str | None = None,
                       board: str | None = None,
                       release: str | None = None,
                       lane: str | None = None,
                       rubric: LeadRubric | None = None) -> str:
    """The ONE self-contained block an operator pastes into a new session.

    Deliberately plain markdown: the header states the appointment facts (and,
    for a Lead, its machine class and canonical overall brief), Step 1 is the
    single custody act, and the rendered four-layer brief follows verbatim. The
    text carries no credential and no schedule claim.
    """
    claim = claim_command(appointment, state_dir=state_dir,
                          default_state_dir_path=default_state_dir_path)
    header = [
        "=" * 78,
        "OTTO LAUNCH — copy all of this block into one new agent session",
        "=" * 78,
        f"Role:        {appointment.role}",
        f"Workspace:   {appointment.workspace}  ({appointment.workspace_root or '—'})",
        f"Target:      {appointment.target}",
    ]
    if release:
        header.append(f"Release:     {release}")
    if lane:
        header.append(f"Lane:        {lane}")
    if board:
        header.append(f"Board:       {board}")
    if rubric is not None:
        header += [
            f"Machine:     {rubric.machine_class} — `{rubric.machine_type}`; "
            f"{rubric.machine_running}, {rubric.machine_stopped}, "
            f"{rubric.machine_wake} wake",
            "Brief:       "
            + (rubric.brief_path or "(no release page resolved for this target)"),
        ]
    header += [
        f"Model:       {appointment.model or '—'}",
        f"Appointment: {appointment.appointment_id}",
        f"Expires:     {appointment.expires_at}",
        f"Custody:     epoch {appointment.expected_epoch} for `{appointment.slot}`",
        f"Schedule:    {SCHEDULE_OPERATOR_MANAGED} — the operator owns the wake path; "
        "Otto installs none",
        "",
        "Step 1 — claim this appointment (this is the only custody act):",
        f"    {claim}",
        "",
        "Step 2 — read the brief below and work it. Nothing above Step 1 grants",
        "authority; if the claim is refused, stop and report the refusal.",
        "-" * 78,
    ]
    return "\n".join(header) + "\n" + brief.rstrip("\n") + "\n"


def render_claim_receipt(appointment: Appointment, claimant: str, holder: Mapping[str, Any]) -> str:
    """The board-ready redemption record a successful claim posts.

    Its first line is the machine-readable marker ``<!-- otto:claim:<id> -->``
    the board parsers read; the ``- key: value`` record below it carries the
    appointment facts and renders **no** standalone ``CLAIM`` prose — a
    redemption is a record, not a message type of its own.
    """
    return "\n".join([
        f"<!-- otto:claim:{appointment.appointment_id} -->",
        f"- appointment: `{appointment.appointment_id}`",
        f"- role: `{appointment.role}`",
        f"- workspace: `{appointment.workspace}`",
        f"- target: `{appointment.target}`",
        f"- claimant: `{claimant}`",
        f"- holder: `{holder.get('ref')}`",
        f"- epoch: `{holder.get('epoch')}` (was `{appointment.expected_epoch}`)",
        f"- redeemed_at: `{holder.get('claimed_at')}`",
        f"- receipt: `{holder.get('receipt_id')}`",
        f"- model: `{appointment.model or '—'}`",
        f"- state: `{STATE_REDEEMED}`",
    ]) + "\n"


def render_launch_summary(record: Appointment, delivery: DeliveryOutcome,
                          fallbacks: Sequence[Mapping[str, Any]],
                          next_command: str) -> str:
    """The one-screen human result of ``otto launch`` (the launcher's own view).

    Rendered here rather than in the CLI so the human line and the ``--json``
    payload can never disagree about what was minted and delivered.
    """
    lines = [
        f"appointment: {record.appointment_id} "
        f"({record.state}, expires {record.expires_at})",
        f"slot: {record.slot} at epoch {record.expected_epoch}",
        f"backend: {delivery.backend} — {delivery.status}: {delivery.detail}",
    ]
    for skipped in fallbacks:
        lines.append(f"  fell back from {skipped['backend']} "
                     f"({skipped['status']}): {skipped['detail']}")
    lines.append(f"schedule: {SCHEDULE_OPERATOR_MANAGED}")
    lines.append(f"next: {next_command}")
    return "\n".join(lines) + "\n"


def render_claim_summary(record: Appointment, claimant: str,
                         holder: Mapping[str, Any], *, idempotent: bool) -> str:
    """The one-screen human result of ``otto claim``."""
    replay = " (idempotent replay)" if idempotent else ""
    lines = [
        f"claim: redeemed{replay}",
        f"appointment: {record.appointment_id}",
        f"claimant: {claimant}",
        f"slot: {record.slot} at epoch {holder.get('epoch')} "
        f"(was {record.expected_epoch})",
        f"receipt: {record.claim_receipt_id}",
    ]
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------- #
# scope resolution
# --------------------------------------------------------------------------- #
#: The conventional workspace directories a project pack lives under, tried in
#: order when the workspace declares no ``project`` record-kind folder of its own.
PROJECT_DIRS: tuple[str, ...] = ("dev/projects", "projects")


def _card_scoped_role(role: str) -> bool:
    """Whether ``role`` works one card of one project (a ``worker``/``reviewer``).

    Read from the declared ladder (``authors``/``read_only``) rather than a Core
    role literal, so a workspace that renames or drops one of these roles keeps
    the same card-scoped behaviour.
    """
    return authors_card(role) or read_only_role(role)


def _card_project(role: str, project: str | None, projects: Sequence[str],
                  task: str | None) -> tuple[str | None, str | None]:
    """``(project, refusal_reason)`` for a card-scoped launch's single project.

    A card-scoped role works exactly one card (``task``) of exactly one project,
    so ``task`` needs exactly one ``project``: none is an incomplete scope and
    several is ambiguous, and each refuses rather than silently guessing. Naming
    a project for such a role without its card refuses too, rather than
    rendering a scope that quietly drops the project. A role that coordinates a
    lane is returned unchanged.
    """
    if not _card_scoped_role(role):
        return project, None
    named = list(dict.fromkeys(
        str(p) for p in (*((project,) if project else ()), *projects) if p))
    if task is None:
        if named:
            return None, (f"a card-scoped role needs --task: --project {named[0]!r} "
                          "names a scope with no card to work")
        return project, None
    if not named:
        return None, "card scope needs exactly one --project naming the card's project"
    if len(named) > 1:
        return None, ("card scope is ambiguous: " + ", ".join(repr(p) for p in named)
                      + " name several projects for one card")
    return named[0], None


def _projects_root(root: Path) -> Path:
    """The workspace directory project packs live under.

    A workspace declares the folder its ``project`` record kind lives in; a
    workspace that declares none falls back to the two conventional layouts
    (``dev/projects``, then ``projects``), returning the first that exists and
    the last as the not-found path the brief renderer refuses against.
    """
    if (root / "otto.toml").is_file():
        try:
            from ..config import load_workspace
            declared = load_workspace(root, validate_registrations=False)
        except (OSError, ValueError):
            declared = None
        if declared is not None and declared.paths.get("kinds.project") is not None:
            return Path(declared.paths["kinds.project"])
    for relative in PROJECT_DIRS:
        candidate = root / relative
        if candidate.is_dir():
            return candidate
    return root / PROJECT_DIRS[-1]


def _workspace_declaration(root: Path | str):
    """The resolved declaration at ``root``, or ``None`` when there is none.

    A launch outside a workspace, and one whose declaration cannot be read, both
    read as ``None``: the shipped role ladder stays the whole vocabulary, and the
    readers that must refuse a malformed declaration (the permission block, the
    brief) still do, with their own location.
    """
    if not (Path(root) / "otto.toml").is_file():
        return None
    from ..config import load_workspace
    try:
        return load_workspace(root, validate_registrations=False).config
    except (OSError, ValueError):
        return None


def _from_ladder(role: str) -> bool:
    """Whether the shipped role ladder carries ``role`` (URS-D2, finding B2)."""
    from .context import BRIEF_ROLES

    return role in BRIEF_ROLES


def _declared_roles(declaration) -> frozenset[str]:
    """The shipped role ladder plus the roles one declaration declares."""
    from .context import BRIEF_ROLES

    roles = set(BRIEF_ROLES)
    if declaration is not None:
        roles.update(binding.role for binding in declaration.comms.bindings.values())
        roles.update(declaration.comms.lines)
    return frozenset(roles)


def declared_roles(root: Path | str) -> frozenset[str]:
    """Every role id a launch at ``root`` may name (URS-1, finding B2).

    The shipped role ladder, plus every ``[role.<id>]`` the workspace declares in
    its own ``otto.toml``. A role nobody declares is therefore refused at
    validation rather than rendered as the **default** role's brief, and a
    workspace that declares no role of its own keeps exactly the ladder it has.
    """
    return _declared_roles(_workspace_declaration(root))


def _clock_text(clock) -> str:
    """One declared clock as a brief writes it — ``cron 5 * * * *``, or ``none``."""
    return f"{clock.kind} {clock.value}" if clock is not None else "none"


def _declared_role_text(declaration, role: str) -> str:
    """The Layer-1 prose for a role the shipped ladder does not carry (URS-D2).

    A workspace declares its own role in ``otto.toml``; the shipped ladder holds no
    prose for it, and the ladder's fallback prose is the **default** role's
    instructions. The declaration is therefore rendered as that role's own posture —
    the role it names, the assignments that bind it and every check-in it declares —
    so a custom-role brief states its own duties and never borrows a sibling's.
    """
    bindings = sorted(name for name, binding in declaration.comms.bindings.items()
                      if binding.role == role)
    rows = sorted((row for row in declaration.schedules.resolved.values()
                   if row.binding in bindings), key=lambda row: (row.binding, row.id))
    lines = [f"# Role `{role}`", "",
             f"This workspace declares the role `{role}` in its own `otto.toml`"
             + (", bound by " + ", ".join(f"`{name}`" for name in bindings) + "."
                if bindings else "."),
             ""]
    if rows:
        lines += ["## Declared check-ins", "",
                  "| check-in | binding | workstream | message | clock | enabled |",
                  "| --- | --- | --- | --- | --- | --- |"]
        lines += [f"| `{row.id}` | `{row.binding}` | `{row.workstream}` | `{row.message}` "
                  f"| `{_clock_text(row.clock)}` | {'yes' if row.enabled else 'no'} |"
                  for row in rows]
        lines.append("")
    return "\n".join(lines)


def _unmet_joins(role: str) -> dict[str, dict[str, str]]:
    """The joins ``role`` still waits on, by name (URS-D2, finding B2).

    A role the shipped ladder carries is resolved by the launcher itself, so
    nothing waits and the mapping is empty. A role the workspace declares in its own
    ``otto.toml`` is resolved through that workspace's own role capability — the
    outcome ``role-appointments`` (``AP-5``, finding B2) owns and has not landed —
    so exactly that one join is reported ``waiting``, with its reason, and no other
    claim is made about it.
    """
    if _from_ladder(role):
        return {}
    return {ROLE_APPOINTMENTS_JOIN: {
        "state": JOIN_WAITING,
        "reason": f"role {role!r} is declared by this workspace, not by the shipped "
                  "ladder: resolving a declared role through the workspace's own role "
                  "capability is role-appointments' outcome (AP-5, finding B2) and has "
                  "not landed"}}


def _primary_scope(role: str, target: str, release: str | None,
                   lane: str | None) -> tuple[str | None, str | None]:
    """Map ``--target`` onto the right scope for the role, honouring overrides.

    ``--target`` is the object the role is accountable for: a release for a
    lead, a lane for an orchestrator or manager. An explicit ``--release`` /
    ``--lane`` always wins, and ``--target`` then just names the work.
    """
    canonical = canonical_role(role)
    if canonical == "leader":
        return release or target, lane
    if canonical in ("orchestrator", "manager"):
        return release, lane or target
    return release, lane


def discover_reference_docs(workspace_root: Path | str, *, release: str | None = None,
                            lane: str | None = None) -> tuple[str, ...]:
    """Existing workspace-relative docs a lane-less coordinating brief reads.

    Only paths that exist are returned, so a brief never points at a document a
    reader would have to invent. ``releases/<name>`` is the workspace's own
    release convention, not an operator path.
    """
    root = Path(workspace_root)
    found: list[str] = []

    def add(relative: str) -> None:
        if relative not in found and (root / relative).is_file():
            found.append(relative)

    if release:
        add(f"releases/{release}.md")
        add(f"releases/{release}/README.md")
        briefs = root / "releases" / str(release) / "briefs"
        if briefs.is_dir():
            for path in sorted(briefs.glob("*.md")):
                add(f"releases/{release}/briefs/{path.name}")
        if lane:
            add(f"releases/{release}/briefs/{lane}.md")
    for relative in ("vision.md", "strategy.md", "README.md"):
        add(relative)
    return tuple(found)


#: Where a release page may live, relative to the workspace root. A workspace
#: keeps its releases either at the top level (``releases/``) or under ``dev/``;
#: both are tried, in this order, and only an existing file is ever returned.
RELEASE_DIRS: tuple[str, ...] = ("releases", "dev/releases")


def resolve_release_page(workspace_root: Path | str, release: str | None
                         ) -> tuple[str, Path] | None:
    """The workspace-relative path of one release page, or ``None``.

    ``--target``/``--release`` names a release, and this is the single place
    that decides which document that is: an explicit ``*.md`` path wins, then
    the workspace's ``releases/<name>.md``, then ``dev/releases/<name>.md``.
    """
    if not release:
        return None
    root = Path(workspace_root)
    name = str(release).strip()
    candidates = [name] if name.endswith(".md") else []
    candidates += [f"{directory}/{name}.md" for directory in RELEASE_DIRS]
    for relative in candidates:
        candidate = root / relative
        if candidate.is_file():
            return relative, candidate
    return None


def read_release_page(workspace_root: Path | str, release: str | None
                      ) -> ReleasePage | None:
    """Read a release page and the lane briefs it links, or ``None``.

    A lane whose brief is linked but missing keeps its path and gets no text, so
    the rubric never claims to have read a document that is not there.
    """
    found = resolve_release_page(workspace_root, release)
    if found is None:
        return None
    relative, path = found
    root = Path(workspace_root)
    parent = Path(relative).parent
    directory = "" if parent == Path(".") else parent.as_posix()
    page = ReleasePage(path=relative, text=path.read_text(encoding="utf-8"),
                       directory=directory)
    lane_briefs: dict[str, str] = {}
    lane_texts: dict[str, str] = {}
    for ref in parse_release_lane_refs(page.text):
        location = (Path(directory) / ref.brief).as_posix() \
            if ref.brief and directory else ref.brief
        if not location:
            continue
        lane_briefs[ref.lane] = location
        brief_file = root / location
        if brief_file.is_file():
            lane_texts[ref.lane] = brief_file.read_text(encoding="utf-8")
    return replace(page, lane_briefs=lane_briefs, lane_texts=lane_texts)


def build_context(*, role: str, workspace_name: str, release: str | None, lane: str | None,
                  lane_mode: str, projects: Sequence[str],
                  project_modes: Mapping[str, str], assignment: str | None,
                  dispatcher_command: str | None, cadence: str | None,
                  project_templates: Mapping[str, str] | None = None,
                  project_branches: Mapping[str, str] | None = None,
                  project_bases: Mapping[str, str] | None = None,
                  holds: Sequence[str] = ()) -> ExecutionContext:
    """The scoped :class:`ExecutionContext` a launch renders its policy under."""
    modes = dict(project_modes or {})
    templates = dict(project_templates or {})
    branches = dict(project_branches or {})
    bases = dict(project_bases or {})
    return ExecutionContext(
        workspace=WorkspaceContext(name=workspace_name, check_in_cadence=cadence,
                                   holds=tuple(holds)),
        release=ReleaseContext(name=release, check_in_cadence=cadence) if release else None,
        lane=(LaneContext(name=lane, dispatch_mode=lane_mode, check_in_cadence=cadence)
              if lane else None),
        projects={pid: ProjectContext(name=pid, dispatch_mode=modes.get(pid, "manual"),
                                      template=templates.get(pid),
                                      branch_policy=branches.get(pid),
                                      pr_base=bases.get(pid))
                  for pid in dict.fromkeys(projects)},
        assignment=assignment or f"{role} on {release or lane or workspace_name}",
        dispatcher_command=dispatcher_command,
        schedule_verified=False,
    )


def _parse_mode_pairs(pairs: Sequence[str], *, flag: str) -> dict[str, str]:
    parsed: dict[str, str] = {}
    for raw in pairs or ():
        name, sep, mode = str(raw).partition("=")
        if not sep or not name.strip():
            raise ValueError(f"{flag} expects ID=MODE, got {raw!r}")
        mode = mode.strip()
        if mode not in DISPATCH_MODES:
            raise ValueError(f"{flag}: unknown dispatch_mode {mode!r}; "
                             f"expected one of {', '.join(DISPATCH_MODES)}")
        parsed[name.strip()] = mode
    return parsed


def _allocation_target(backend: str) -> str:
    """The allocation target one backend executes on (``aws-ec2`` → ``ec2``)."""
    canonical = resolve_backend_name(backend)
    return "ec2" if canonical == "aws-ec2" else canonical


def _allocation_decision(*, role: str, route: str | None, model: str | None,
                         root: Path, target: str,
                         allocation_path: Path | str | None,
                         state_path: Path | str | None,
                         project: str | None = None,
                         supported_executors: Sequence[str] | None = None,
                         capabilities=None) -> dict | None:
    """Freeze one allocation decision before the brief is rendered, or ``None``.

    A routing document is never invented here: with none discoverable and no
    explicit ``allocation_path``, the launch keeps its historical behaviour and
    :func:`otto.runtime.brief.render_brief` alone resolves the route.
    ``supported_executors`` is the set this host can actually deliver to, so a
    rail naming an executor with no adapter is never frozen into a decision.
    """
    from . import allocation as allocation_runtime

    table = _routing.optional_routing(workspace=root)
    if table is None and allocation_path is None:
        return None
    return allocation_runtime.select_route(
        route, role=role, model=model, routing=table,
        routing_path=(table or {}).get("path"), workspace=root,
        allocation_path=allocation_path, state_path=state_path, target=target,
        project=project, supported_executors=supported_executors,
        capabilities=capabilities)


def _frozen_allocation_refusal(appointment: Appointment, backend: str,
                               now: str | datetime | None = None) -> str | None:
    """The drift reason that refuses this claim, or ``None`` when it verifies.

    The appointment's stored allocation-aware permit (MA-C §3) is re-verified
    against the workspace as it is *now*, so redemption is where the pin is
    re-checked: a routing or sidecar change since admission, a tampered
    ``binding``/``selection`` (the permit's ``decision_sha256`` no longer
    matches its own carried decision), an unknown version, a target other than
    the one frozen at admission, or a cooldown/credit-window that arose *after*
    admission refuses the claim outright. Rules ``A2`` and ``A3`` forbid
    re-selecting the route to suit the new workspace, so this reports the drift
    rather than falling back to the canonical binding.

    The sidecar is re-read from the path frozen at launch
    (``Appointment.allocation_path``) when one was supplied, else from the
    workspace, so a custom ``--allocation-path`` outside the workspace is
    verified against the same file it was admitted from. The allocation *state*
    is re-read the same way from ``Appointment.state_path`` (else the
    operator's default), so a cooldown or window that appeared since admission
    is seen here rather than missed.

    Fail closed: an appointment that froze an allocation must present a permit
    that verifies here, so a workspace that has vanished, a routing, sidecar or
    state file that cannot be read and a corrupt permit all refuse rather than
    pass. Only an appointment with no frozen allocation at all is the legacy
    no-op.
    """
    if appointment.allocation is None and appointment.allocation_permit is None:
        return None  # no frozen allocation: nothing to re-check
    permit = appointment.allocation_permit
    if not isinstance(permit, Mapping):
        return ("the appointment froze an allocation but carries no permit to "
                "verify it; re-launch to mint one")
    if appointment.allocation is not None \
            and appointment.allocation != permit.get("selection"):
        return ("the appointment's frozen selection disagrees with its permit; "
                "refusing rather than trusting either")

    from otto import managed_models as managed_models_mod
    from . import allocation as allocation_runtime

    root = Path(appointment.workspace_root).expanduser() \
        if appointment.workspace_root else None
    if root is None or not root.is_dir():
        return (f"the workspace {appointment.workspace_root or '(unset)'!r} is not "
                f"present here, so the frozen allocation cannot be verified")
    allocation_path = appointment.allocation_path
    if allocation_path is not None and not isinstance(allocation_path, str):
        # A tampered appointments.json must refuse, not crash: a non-string
        # path would raise TypeError inside Path() before any check ran.
        return (f"the appointment records a non-string allocation_path "
                f"{allocation_path!r}, so the frozen allocation cannot be verified")
    try:
        routing = _routing.optional_routing(workspace=root)
        sidecar = allocation_runtime.load_allocation(
            path=allocation_path, routing=routing, workspace=root)
        routing_sha256 = (routing or {}).get("sha256")
        if not routing_sha256:
            return ("the workspace declares no model-routing.yaml, so the frozen "
                    "allocation cannot be verified")
        state = allocation_runtime.load_state(state_path=appointment.state_path)
        scoped = state["scopes"].get(allocation_runtime.scope_key(routing)) or {}
        managed_models_mod.verify_permit(
            permit, routing_sha256=routing_sha256,
            allocation_sha256=(sidecar or {}).get("sha256"),
            target=_allocation_target(backend),
            cooldowns=state["cooldowns"], windows=scoped.get("windows") or {},
            now=_utc(now) if now is not None else None)
    except (TypeError, ValueError, OSError) as exc:
        # PermitError and the routing/allocation parse errors are ValueErrors; a
        # non-path-like carries a TypeError; an unreadable routing or sidecar
        # file is an OSError. Every one is drift the claim must report as a
        # refusal, never an uncaught crash.
        return str(exc)
    return None


def _permission_block(root, role, resolver=None):
    """SP-2: the Turn-1 ``GO / ACT+FLAG / ESCALATE / NO-GO`` block, or ``None``.

    An **unenrolled** workspace (no top-level ``permissions`` key) declares no
    ledger, so it renders no block and its envelope is byte-identical; a role
    outside the ledger's vocabulary renders none either. An **enrolled**
    workspace whose declared ledger is missing, malformed or unreadable is
    refused (``otto.permissions.PermissionError``), never defaulted.

    ``resolver`` is the comms side's own resolver (``resolve_declared_line``),
    supplied by the caller because this module and ``otto/permissions.py`` are
    both below the comms stratum: the ledger stores no addressee and the join is
    one-directional.
    """
    from .. import permissions as permissions_module
    from ..config import load_workspace

    if role not in permissions_module.ROLES:
        return None
    if not (Path(root) / "otto.toml").is_file():
        # A launch rooted outside a declared workspace has no ledger to read and
        # no declaration to enrol one, so there is no block to render.
        return None
    comms = load_workspace(root, validate_registrations=False).config.comms
    return permissions_module.permission_block_for(root, actor=role, config=comms,
                                                   resolve=resolver)


def _refused_launch(role: str, target: str, reasons: Sequence[str]) -> dict:
    """A launch refused before any appointment existed: nothing was written.

    ``joins`` is empty: a refusal taken before the role was accepted claims
    nothing about a join either way.
    """
    return {"ok": False, "refused": True, "schema": LAUNCH_SCHEMA_VERSION,
            "role": role, "target": target, "reasons": list(reasons),
            "execution_context": None, "lead_rubric": None, "delivery": None,
            "appointment": None, "launch_text": None, "allocation": None,
            "joins": {}, "schedule_status": SCHEDULE_OPERATOR_MANAGED}


# --------------------------------------------------------------------------- #
# launch
# --------------------------------------------------------------------------- #
def launch_role(*, role: str, target: str, workspace: Path | str = ".",
                workspace_name: str | None = None, backend: str | None = None,
                fallback: str | None = None, profile_path: Path | str | None = None,
                state_dir: Path | str | None = None,
                allocation_path: Path | str | None = None,
                state_path: Path | str | None = None, release: str | None = None,
                lane: str | None = None, projects: Sequence[str] = (),
                project: str | None = None, task: str | None = None,
                project_modes: Sequence[str] = (), lane_mode: str = "manual",
                dispatcher_command: str | None = None, assignment: str | None = None,
                cadence: str | None = None, claimant: str | None = None,
                ttl_seconds: int = DEFAULT_TTL_SECONDS, route: str | None = None,
                model: str | None = None, board: str | None = None,
                lead_board: str | None = None, repo: str | None = None,
                test_cmd: str | None = None, focus: Sequence[str] = (),
                owner_holds: Sequence[str] = (), role_guidance: Sequence[str] = (),
                reference_docs: Sequence[str] | None = None,
                role_text: str | None = None, posture_text: str | None = None,
                customization_files: Sequence = (),
                permission_resolver=None,
                size: str | None = None, host: str | None = None,
                run_id: str | None = None, dry_run: bool = False,
                now: str | datetime | None = None, stream=None) -> dict:
    """Render one role brief, mint its pending appointment and deliver it.

    The appointment is written **before** delivery, so a delivery failure never
    loses the authorisation: the operator still holds a claimable id and can
    retry by hand. Delivery falls back along
    ``profile.default_backend`` → ``local`` → ``manual`` unless the profile sets
    ``fallback = "deny"``.

    A card-scoped role (``worker``/``reviewer``) works one card: ``task`` names
    it and its single project is resolved from ``project``/``projects``, so the
    brief renders the card's scope rather than a bare reference list. An
    incomplete (no project named) or ambiguous (several named) card scope
    refuses rather than guessing.
    """
    root = Path(workspace).expanduser().resolve()
    name = workspace_name or root.name
    profile = load_host_profile(profile_path)
    fallback_policy = (fallback or profile.fallback or "allow").strip().lower()
    if fallback_policy not in ("allow", "deny"):
        raise ValueError(f"fallback must be 'allow' or 'deny', got {fallback_policy!r}")

    # One role decision, taken once, before anything is rendered or written: a role
    # this workspace does not declare is refused here, never rendered as the
    # default role's brief (URS-1).
    declaration = _workspace_declaration(root)
    declared = _declared_roles(declaration)
    if role not in declared:
        return _refused_launch(role, target, [
            f"otto.toml: role {role!r} is not declared — declare it as [role.{role}] "
            "with its guidance and bind it, or name a role this workspace declares ("
            + ", ".join(sorted(declared)) + ")"])
    if role_text is None and declaration is not None and not _from_ladder(role):
        role_text = _declared_role_text(declaration, role)

    # One decision, taken once, before the brief is rendered: the brief, the
    # appointment and the request must all name the same model, executor and
    # transport. A pin that cannot be honoured is a refusal, never a substitution.
    from . import allocation as allocation_runtime

    primary_backend = resolve_backend_name(backend or profile.default_backend)
    try:
        local_profile = profile if primary_backend == "local" else None
        supported = supported_local_executors(profile=local_profile)
        specs = local_profile.backend_config("local").get("executors", {}) if local_profile else {}
        # Explicit profiles have already validated the absolute artifact. Legacy
        # adapters in supported have already been checked with which().
        capabilities = (allocation_runtime.TargetCapabilities(
            "local", supported, frozenset(allocation_runtime.TRANSPORTS))
            if specs else None)
        decision = _allocation_decision(
            role=role, route=route, model=model, root=root,
            target=_allocation_target(primary_backend),
            allocation_path=allocation_path, state_path=state_path, project=project,
            supported_executors=supported, capabilities=capabilities)
    except (allocation_runtime.AllocationError, ValueError, OSError) as exc:
        return _refused_launch(role, target, [str(exc)])
    effective_model = decision["binding"]["model"] if decision is not None else model
    allocation_selection = decision["selection"] if decision is not None else None
    allocation_permit = None
    if decision is not None:
        from otto import managed_models as managed_models_mod
        try:
            allocation_permit = managed_models_mod.frozen_permit(
                routing_sha256=allocation_selection.get("routing_sha256"),
                managed_profile=name, binding=decision["binding"],
                selection=allocation_selection)
        except managed_models_mod.PermitError as exc:
            return _refused_launch(role, target,
                                   [f"cannot freeze the admission permit: {exc}"])

    resolved_release, resolved_lane = _primary_scope(role, target, release, lane)
    # A card-scoped role works exactly one card of one project: resolve that one
    # project here, refusing an incomplete or ambiguous scope rather than
    # silently guessing. The brief renderer then reads the card fail-closed.
    card_project, scope_reason = _card_project(role, project, projects, task)
    if scope_reason is not None:
        return _refused_launch(role, target, [scope_reason])
    projects_root = (_projects_root(root)
                     if task is not None and card_project is not None else None)
    modes = _parse_mode_pairs(project_modes, flag="--project-mode")
    context = build_context(
        role=role, workspace_name=name, release=resolved_release, lane=resolved_lane,
        lane_mode=lane_mode, projects=projects, project_modes=modes,
        assignment=assignment, dispatcher_command=dispatcher_command, cadence=cadence,
        holds=owner_holds)
    policy: CheckInPolicy | None = resolve_check_in_policy(role, context)

    docs = None
    if resolved_lane is None:
        docs = tuple(reference_docs) if reference_docs is not None \
            else discover_reference_docs(root, release=resolved_release)
    # A Lead launch derives its Launch Rubric from the release record itself, so
    # the scope, its lanes and its conditions come from the workspace, never
    # from this module. A non-lead role reads no release page at all.
    release_page = read_release_page(root, resolved_release) \
        if canonical_role(role) == "leader" else None
    # The brief renders straight from the frozen decision, so its route, model
    # and effort are exactly the ones the appointment and the command carry.
    brief_route = decision["selection"]["route"] if decision is not None else route
    from .. import permissions as permissions_module
    try:
        permission_block = _permission_block(root, role, resolver=permission_resolver)
    except permissions_module.PermissionError as exc:
        return _refused_launch(role, target, [f"standing-permission ledger: {exc}"])
    rendered = render_brief(
        role=role, lane=resolved_lane, release=resolved_release, role_text=role_text,
        posture_text=posture_text, customization_files=tuple(customization_files),
        projects=tuple(projects), focus=tuple(focus), owner_holds=tuple(owner_holds),
        project=card_project, task=task, projects_root=projects_root,
        role_guidance=tuple(role_guidance), context=context,
        reference_docs=docs, worktree=root, board=board, lead_board=lead_board,
        repo=repo, test_cmd=test_cmd, run_id=run_id, route=brief_route,
        model=effective_model, binding=(decision["binding"] if decision is not None else None),
        otto_dir=name, release_page=release_page, cadence=cadence,
        permission_block=permission_block,
    )
    if not rendered.get("ok"):
        return {"ok": False, "refused": True, "schema": LAUNCH_SCHEMA_VERSION,
                "role": role, "target": target, "reasons": list(rendered.get("reasons") or []),
                "execution_context": rendered.get("execution_context"),
                "lead_rubric": None, "allocation": None,
                "delivery": None, "appointment": None, "launch_text": None,
                "joins": _unmet_joins(role),
                "schedule_status": SCHEDULE_OPERATOR_MANAGED}

    store = BindingStore(_state_directory(state_dir) / "custody")
    slot = slot_key(name, role, target)
    epoch = custody_epoch(store, slot)
    at = _utc(now)
    appointment = Appointment(
        appointment_id=f"{APPOINTMENT_PREFIX}{uuid.uuid4().hex[:12]}",
        workspace=name, workspace_root=str(root), role=role, target=target,
        expected_epoch=epoch, authorized_claimant=claimant,
        expires_at=_stamp(at + timedelta(seconds=max(int(ttl_seconds), 1))),
        created_at=_stamp(at), backend=resolve_backend_name(backend or profile.default_backend),
        model=rendered["model"], brief_sha256=rendered["brief_sha256"],
        release=resolved_release, lane=resolved_lane, allocation=allocation_selection,
        allocation_permit=allocation_permit,
        allocation_path=(str(Path(allocation_path).expanduser().resolve())
                         if allocation_path is not None else None),
        state_path=(str(Path(state_path).expanduser().resolve())
                    if state_path is not None else None))
    # A pinned executor has a private HOME and does not inherit OTTO_HOME.
    selected_profile = specs.get((allocation_selection or {}).get("executor"))
    child_default = (Path(selected_profile["home"]) / ".otto" / LAUNCH_STATE_SUBDIR
                     if selected_profile else None)
    launch_text = render_launch_text(
        appointment, rendered["brief"], state_dir=_state_directory(state_dir),
        default_state_dir_path=child_default,
        board=board, release=resolved_release, lane=resolved_lane,
        rubric=rendered.get("lead_rubric"))
    # Invariant 4: nothing credential-shaped reaches a store, a prompt or a diff.
    assert_no_credentials(rendered["brief"], where="rendered brief")
    assert_no_credentials(launch_text, where="rendered launch text")

    # A dry run plans the delivery and mints nothing: the appointment is only
    # written when a real delivery is attempted, so a ``--dry-run`` never leaks
    # a pending appointment into the state directory (and needs no authority,
    # which the executor host already skips under ``request.dry_run``).
    if not dry_run:
        AppointmentStore(_state_directory(state_dir)).put(appointment)

    # A Lead supervises rather than computes, so its launch defaults to the
    # class the rubric recommends (the smallest the host profile maps) unless
    # the caller pinned one. Other roles keep whatever they asked for.
    rubric = rendered.get("lead_rubric")
    binding = decision["binding"] if decision is not None else None
    request = LaunchRequest(
        appointment=appointment, text=launch_text, brief=rendered["brief"],
        workspace_root=str(root), model=rendered["model"], dry_run=dry_run, host=host,
        size=size or (rubric.machine_class if rubric else None),
        executor=(allocation_selection or {}).get("executor", "omp"),
        transport=binding["transport"] if binding else "native",
        effort=binding["effort"] if binding else "default",
        read_only=bool(binding["read_only"]) if binding else False,
        allocation=allocation_selection,
        authorize=_launch_authority(appointment, _state_directory(state_dir)))
    attempts = _backend_attempts(appointment.backend, profile, fallback_policy)
    delivery, fallbacks = _deliver(request, attempts, profile, stream=stream)
    next_command = claim_command(appointment, state_dir=_state_directory(state_dir),
                                 default_state_dir_path=child_default)
    return {
        "ok": delivery.ok,
        "refused": not delivery.ok,
        "schema": LAUNCH_SCHEMA_VERSION,
        "role": role,
        "target": target,
        "workspace": {"name": name, "root": str(root)},
        "release": resolved_release,
        "lane": resolved_lane,
        "route": rendered["route"],
        "model": rendered["model"],
        "allocation": allocation_selection,
        "brief_sha256": rendered["brief_sha256"],
        "appointment": appointment.to_dict(),
        "joins": _unmet_joins(role),
        "execution_context": rendered.get("execution_context"),
        "lead_rubric": (rendered["lead_rubric"].summary()
                        if rendered.get("lead_rubric") is not None else None),
        "check_in": ({"role": policy.role, "cadence": policy.cadence,
                      "schedule_verified": policy.schedule_verified}
                     if policy is not None else None),
        "delivery": delivery.to_dict(),
        "fallbacks": fallbacks,
        "next": next_command,
        "summary": render_launch_summary(appointment, delivery, fallbacks, next_command),
        "launch_text": launch_text,
        "schedule_status": SCHEDULE_OPERATOR_MANAGED,
        "credentials_found": len(find_credentials(launch_text)),
        "reasons": [] if delivery.ok else [delivery.detail],
    }


def _state_directory(state_dir: Path | str | None) -> Path:
    return Path(state_dir).expanduser().resolve() if state_dir is not None \
        else default_state_dir().resolve()


def _launch_authority(appointment: Appointment, state: Path) -> Callable[[], bool]:
    """Recheck the original appointment, custody fence and allocation permit."""
    def authorize() -> bool:
        try:
            appointments = AppointmentStore(state)
            bindings = BindingStore(state / "custody")
            with appointments.locked() as data:
                raw = data["appointments"].get(appointment.appointment_id)
                if not isinstance(raw, Mapping):
                    return False
                current = Appointment.from_dict(raw)
                # Compare immutable fields, allowing only the redemption fields to change.
                baseline = replace(current, state=appointment.state, redeemed_at=appointment.redeemed_at,
                                   redeemed_by=appointment.redeemed_by,
                                   claim_receipt_id=appointment.claim_receipt_id)
                if baseline != appointment or current.expired(_utc(None)):
                    return False
                if _frozen_allocation_refusal(current, current.backend) is not None:
                    return False
                epoch = custody_epoch(bindings, current.slot)
                if current.state == STATE_PENDING:
                    return epoch == current.expected_epoch
                holder = active_holder(bindings, current.slot)
                return (current.state == STATE_REDEEMED and holder is not None
                        and holder.get("appointment_id") == current.appointment_id
                        and holder.get("receipt_id") == current.claim_receipt_id
                        and epoch == current.expected_epoch + 1)
        except (ValueError, OSError, TypeError, KeyError):
            return False
    return authorize


def _backend_attempts(primary: str, profile: HostProfile, fallback_policy: str) -> list[str]:
    """The delivery order: the chosen backend, then ``local`` and ``manual``."""
    order = [primary]
    if fallback_policy != "deny":
        order += [candidate for candidate in ("local", "manual") if candidate != primary]
    return list(dict.fromkeys(order))


def _fallback_entry(name: str, outcome: DeliveryOutcome) -> dict:
    """One failed backend, carrying the classification it reached, if any (Rule O4).

    A backend that classified its own captured output must not lose that reading
    when a later backend succeeds: the caller folds cooldowns from it, so a
    ``LocalBackend``'s confirmed exhaustion is never silently discarded just
    because delivery then fell through to ``manual`` (or another backend).
    """
    entry = {"backend": name, "status": outcome.status, "detail": outcome.detail}
    if outcome.classification is not None:
        entry["classification"] = outcome.classification.to_dict()
    return entry


def _execution_target_refusal(request: LaunchRequest, canonical: str) -> str | None:
    """Why ``canonical`` may not deliver this launch, or ``None`` (Rule A2 / N08).

    A frozen decision names exactly one execution target, taken from the backend
    the operator chose when it was admitted (:func:`_allocation_target`). The
    fallback chain may only reach a backend that executes on *that* target: a
    backend which would run the brief somewhere else — the ``local`` rail behind
    an ``ec2`` decision whose fleet has no instance — is refused **before it
    spawns anything**, so the target never drifts by falling back (MA-C Rule A2;
    the ``N08`` case). An appointment that froze no allocation is the legacy
    no-op, so a workspace that declares nothing keeps the chain it has today.
    Only the admitted backend can therefore ever deliver, so the claim-side
    :func:`_frozen_allocation_refusal` re-check reads exactly the target the
    decision was admitted for and refuses a tampered permit.
    """
    frozen = str((request.allocation or {}).get("target") or "")
    if not frozen:
        return None
    executing = _allocation_target(canonical)
    if executing == frozen:
        return None
    return (f"this launch was admitted for target {frozen!r}; backend "
            f"{canonical!r} executes on {executing!r}, so it is refused rather "
            "than running the brief on a different target")


def _deliver(request: LaunchRequest, attempts: Sequence[str], profile: HostProfile,
             *, stream=None) -> tuple[DeliveryOutcome, list[dict]]:
    """Try each backend in order; report exactly what was skipped and why."""
    fallbacks: list[dict] = []
    last: DeliveryOutcome | None = None
    for name in attempts:
        canonical = resolve_backend_name(name)
        target_refusal = _execution_target_refusal(request, canonical)
        if target_refusal is not None:
            fallbacks.append({"backend": name, "status": "incompatible",
                              "detail": target_refusal})
            last = DeliveryOutcome(name, "refused", detail=target_refusal)
            continue
        if request.transport == "cli" and canonical == "aws-ec2":
            detail = "backend aws-ec2 cannot execute frozen cli/codex decision"
            fallbacks.append({"backend": name, "status": "incompatible", "detail": detail})
            last = DeliveryOutcome(name, "refused", detail=detail)
            continue
        try:
            backend = resolve_backend(name, profile=profile, stream=stream)
        except BackendUnavailable as exc:
            fallbacks.append({"backend": name, "status": "unavailable", "detail": str(exc)})
            last = DeliveryOutcome(name, "refused", detail=str(exc))
            continue
        outcome = backend.deliver(request)
        if outcome.status == UNCERTAIN_AFTER_START:
            # Execution may have begun and its outcome is unknown: surface the
            # terminal state and never fall back to another backend, which would
            # silently replay the job (MA-C Rule O3).
            fallbacks.append(_fallback_entry(name, outcome))
            return outcome, fallbacks
        if outcome.ok:
            return outcome, fallbacks
        fallbacks.append(_fallback_entry(name, outcome))
        last = outcome
    return last or DeliveryOutcome(request.appointment.backend, "refused",
                                   detail="no backend available"), fallbacks


# --------------------------------------------------------------------------- #
# claim
# --------------------------------------------------------------------------- #
def claim_role(*, appointment_id: str, claimant: str, state_dir: Path | str | None = None,
               now: str | datetime | None = None,
               receipt_path: Path | str | None = None) -> dict:
    """Redeem one pending appointment into custody, fenced by the slot epoch.

    The store's lock is held across the check **and** the write, and the epoch
    is bumped inside it, so two concurrent claimers cannot both succeed: the
    first advances the epoch and the second sees ``stale_epoch``.

    Returns a payload whose ``state`` is ``"redeemed"`` or ``"refused"``.
    Idempotent replay by the same claimant returns the *original* receipt.
    """
    state = _state_directory(state_dir)
    appointments = AppointmentStore(state)
    bindings = BindingStore(state / "custody")
    at = _utc(now)

    with appointments.locked() as data:
        raw = data["appointments"].get(appointment_id)
        if raw is None:
            return _refusal(appointment_id, claimant, "unknown_appointment",
                            f"no appointment {appointment_id!r} in {appointments.path}")
        appointment = Appointment.from_dict(raw)

        if appointment.state == STATE_REDEEMED:
            if appointment.redeemed_by == claimant:
                holder = active_holder(bindings, appointment.slot) or {}
                return _redeemed(appointment, claimant, holder, idempotent=True)
            return _refusal(
                appointment_id, claimant, "appointment_already_redeemed",
                f"already redeemed by {appointment.redeemed_by!r}; "
                f"the holder of {appointment.slot!r} is not displaced by a second claim")

        if appointment.expired(at):
            return _refusal(appointment_id, claimant, "appointment_expired",
                            f"expired at {appointment.expires_at}; launch a new appointment")

        if appointment.authorized_claimant and appointment.authorized_claimant != claimant:
            return _refusal(
                appointment_id, claimant, "claimant_mismatch",
                f"pinned to claimant {appointment.authorized_claimant!r}")

        current = custody_epoch(bindings, appointment.slot)
        if current != appointment.expected_epoch:
            return _refusal(
                appointment_id, claimant, "stale_epoch",
                f"{appointment.slot!r} is at epoch {current}, "
                f"this appointment expects {appointment.expected_epoch}; "
                "a newer holder exists — fail closed and re-launch")

        drift = _frozen_allocation_refusal(appointment, appointment.backend, at)
        if drift is not None:
            return _refusal(appointment_id, claimant, "allocation_drift", drift)

        receipt_id = f"claim-{uuid.uuid4().hex[:12]}"
        holder = _bump_custody(bindings, appointment, claimant, at, receipt_id)
        redeemed = replace(appointment, state=STATE_REDEEMED, redeemed_at=holder["claimed_at"],
                           redeemed_by=claimant, claim_receipt_id=receipt_id)
        data["appointments"][appointment_id] = redeemed.to_dict()
        appointments.persist(data)
        payload = _redeemed(redeemed, claimant, holder, idempotent=False)

    if receipt_path is not None:
        destination = Path(receipt_path).expanduser()
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(payload["receipt_markdown"], encoding="utf-8")
        payload["receipt_path"] = str(destination)
    return payload


def _redeemed(appointment: Appointment, claimant: str, holder: Mapping[str, Any],
              *, idempotent: bool) -> dict:
    receipt = render_claim_receipt(appointment, claimant, holder)
    assert_no_credentials(receipt, where="claim receipt")
    return {
        "ok": True,
        "schema": LAUNCH_SCHEMA_VERSION,
        "state": STATE_REDEEMED,
        "appointment_id": appointment.appointment_id,
        "claimant": claimant,
        "role": appointment.role,
        "workspace": appointment.workspace,
        "target": appointment.target,
        "slot": appointment.slot,
        "epoch": int(holder.get("epoch") or appointment.expected_epoch),
        "previous_epoch": int(appointment.expected_epoch),
        "holder": dict(holder),
        "receipt_id": appointment.claim_receipt_id,
        "receipt_markdown": receipt,
        "idempotent": idempotent,
        "redeemed_at": appointment.redeemed_at,
        "summary": render_claim_summary(appointment, claimant, holder,
                                        idempotent=idempotent),
        "schedule_status": SCHEDULE_OPERATOR_MANAGED,
        "reasons": [],
    }


def _refusal(appointment_id: str, claimant: str, reason: str, detail: str) -> dict:
    return {
        "ok": False,
        "schema": LAUNCH_SCHEMA_VERSION,
        "state": "refused",
        "appointment_id": appointment_id,
        "claimant": claimant,
        "reason": reason,
        "detail": detail,
        "receipt_id": None,
        "receipt_markdown": None,
        "idempotent": False,
        "schedule_status": SCHEDULE_OPERATOR_MANAGED,
        "reasons": [reason],
    }
