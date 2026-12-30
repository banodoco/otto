"""MQ-4: one allocation for the Lead, its lane and every later session.

Two authorities already exist and neither knows the other.  The appointment side
(:mod:`otto.runtime.launch`) says *who holds a role slot*: an expiring, single-use
appointment, redeemed by :func:`~otto.runtime.launch.claim_role`, fenced by a
monotonic custody epoch.  The Fleet side (:mod:`otto.hosts.fleet_quota_writer`)
says *whether a machine may be bought*: one durable reservation per demand key,
one purchase, one charge.  This composition root joins them without changing
either:

* :class:`LaunchAppointmentAuthority` is the live ``AppointmentAuthority`` the
  Fleet writer asks inside its own transaction.  It answers from the appointment
  store, the custody store and the trusted permission ledger
  (:class:`~otto.engine.quota_authority.QuotaAuthorityResolver`), so a session
  that was displaced is refused *before the provider is called*.
* :class:`QuotaLaunchCoordinator` runs one start end to end, and every step
  after the reservation is a resumable, idempotent effect: reserve, appoint the
  lane, stage and deliver the brief, publish the reply.  Retrying any of them
  never buys a second machine, mints a second lane appointment or posts a second
  reply.

What is derived and what is recorded
------------------------------------

*Who holds* a lane or an allocation is never stored.  It is read from the
custody store, so a holder change (Lead to orchestrator) or a displacement
(handover) is visible to every session at once and cannot be forgotten by one.
What is recorded, in :class:`LaunchLedger`, is only what no other store owns:
the accepted project assignments, who issued each appointment and what
cross-release authority it declares, one launch record per demand key (allocation
id, brief digest and staged reference, delivery, pending reply), the lane
appointment per slot, approved dispatchers and the donor holder of each move.

A token authorises nothing
--------------------------------

The ``authority_token`` a session presents names the appointment it claims to
hold and the epoch it believes that slot is at.  The authority re-reads both; a
token whose appointment was claimed by someone else (``stale-holder``) or whose
slot has moved on (``stale-epoch``) is refused.  Lane appointments span as many
projects as the lane has; closing one project never touches the lane's
appointment or its holder.

The lock order is fixed: the coordinator never calls the Fleet writer while it
holds a ledger or appointment lock, because the writer calls back into the
authority, which takes those same locks.
"""

from __future__ import annotations

import hashlib
import os
import re
import stat
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Protocol

from ..core import machine_quotas as mq
from ..engine import quota_authority as qa
from ..hosts.base import BindingStore
from ..hosts.fleet_quota_writer import (
    AuthorityQuery,
    FleetAllocation,
    FleetQuotaRefused,
    FleetQuotaStore,
    FleetQuotaWriter,
    FleetRequest,
    TransferRequest,
)
from ..hosts.worker_limits import LimitRequest
from ..runtime.launch import (
    AWS_PROMPT_LIMIT_BYTES,
    DEFAULT_TTL_SECONDS,
    STATE_PENDING,
    STATE_REDEEMED,
    Appointment,
    AppointmentStore,
    active_holder,
    claim_role,
    custody_epoch,
    find_credentials,
    render_launch_text,
    slot_key,
)
from ..worker_brief import WorkerBrief

__all__ = [
    "AppointResult", "BoardPostError", "BoardPublisher", "ClaimResult", "DispatcherResult", "HolderClaim",
    "LaunchAppointmentAuthority", "LaunchIntegrityError", "LaunchLedger", "LaunchPayload", "LaunchResult",
    "LaunchState", "LaunchTransport", "MODES", "MoveResult", "QuotaLaunchCoordinator", "StagedBrief",
    "StartRequest", "Verdict", "WakeStatus", "authority_token", "mint_appointment", "read_staged_brief",
    "stage_private_brief", "verify_custody", "wake_status"]

MODES = ("fleet", "local", "existing_host")
"""``fleet`` buys or reuses an allocation. The others use a machine that is already assigned and never touch Fleet."""

PROMPT_LIMIT_BYTES = AWS_PROMPT_LIMIT_BYTES
"""The most one launch payload may carry. A larger brief is staged and sent as a pointer."""

LEDGER_SECTION = "quota_launch"
STAGING_DIRECTORY = "briefs"

#: The resolver judges who may ask and where, never how large. It never reads the ask.
_PROBE_ASK = mq.MachineAsk(host_class="probe", lease_seconds=1, lifetime_seconds=1, storage_gib=1)

_DIGEST = re.compile(r"[0-9a-f]{64}")
_READY_STATES = ("booting", "active")


class LaunchIntegrityError(ValueError):
    """A staged brief is not exactly the brief that was recorded."""


class BoardPostError(RuntimeError):
    """What a publisher raises when a board reply was not confirmed. The reply may or may not exist."""


# --------------------------------------------------------------------------- #
# Ports
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class LaunchPayload:
    """One launch, ready for a transport: the text, where it goes and what it stands for."""

    mode: str
    host_id: str | None
    text: str
    appointment_id: str
    allocation_id: str | None
    brief_sha256: str
    staged_ref: str | None

    @property
    def payload_bytes(self) -> int:
        return len(self.text.encode("utf-8"))


class LaunchTransport(Protocol):
    """A dumb plug. It carries one payload to one host and returns its own receipt id, or raises."""

    def deliver(self, payload: LaunchPayload) -> str: ...


class BoardPublisher(Protocol):
    """Posts one reply. It must be idempotent on ``intent_id``: a replay is never a second comment."""

    def publish_receipt(self, intent_id: str, text: str) -> str: ...


# --------------------------------------------------------------------------- #
# Private brief staging
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class StagedBrief:
    """One brief held privately. The name is its digest, so a swapped file cannot keep its name."""

    ref: str
    path: str
    sha256: str
    size: int


def _staging_ref(sha256: str) -> str:
    return f"staged://{sha256}"


def _private(path: Path, *, directory: bool) -> os.stat_result:
    """``lstat`` of a private file or directory owned by this user, or a refusal."""

    try:
        info = os.lstat(path)
    except OSError as error:
        raise LaunchIntegrityError(f"the staged brief is unreadable: {error}") from error
    wanted = stat.S_ISDIR if directory else stat.S_ISREG
    if not wanted(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o077:
        raise LaunchIntegrityError(f"{path.name} is not a private {'directory' if directory else 'file'}")
    if not directory and info.st_nlink != 1:
        raise LaunchIntegrityError(f"{path.name} is linked elsewhere")
    return info


def read_staged_brief(staged: StagedBrief | str | os.PathLike, expected_sha256: str | None = None) -> str:
    """The staged text, only if it is private and hashes to the digest recorded for it."""

    path = Path(staged.path if isinstance(staged, StagedBrief) else staged)
    expected = expected_sha256 or (staged.sha256 if isinstance(staged, StagedBrief) else None)
    if expected is None or _DIGEST.fullmatch(expected) is None:
        raise LaunchIntegrityError("an expected SHA-256 digest is required to read a staged brief")
    _private(path.parent, directory=True)
    _private(path, directory=False)
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as source:
        raw = source.read()
    actual = hashlib.sha256(raw).hexdigest()
    if actual != expected:
        raise LaunchIntegrityError(f"{path.name} hashes to {actual}, not the recorded {expected}")
    return raw.decode("utf-8")


def stage_private_brief(directory: str | os.PathLike, text: str) -> StagedBrief:
    """Write ``text`` where only this user can read it, named by its SHA-256. Idempotent and verifying."""

    raw = text.encode("utf-8")
    digest = hashlib.sha256(raw).hexdigest()
    folder = Path(directory)
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(folder, 0o700)
    path = folder / f"{digest}.brief"
    staged = StagedBrief(_staging_ref(digest), str(path), digest, len(raw))
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    except FileExistsError:
        read_staged_brief(staged)       # Already there: it must be exactly this brief.
        return staged
    try:
        with os.fdopen(fd, "wb") as target:
            target.write(raw)
            target.flush()
            os.fsync(target.fileno())
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    return staged


def _pointer(brief: WorkerBrief) -> str:
    size = len(brief.text.encode("utf-8"))
    return "\n".join([
        f"Brief staged privately: its {size} bytes would take this launch past {PROMPT_LIMIT_BYTES}.",
        f"brief-ref: {_staging_ref(brief.sha256)}",
        f"brief-sha256: {brief.sha256}",
        f"brief-bytes: {size}",
        "Fetch the brief by its ref after the claim and verify its SHA-256. Refuse any mismatch.",
    ]) + "\n"


# --------------------------------------------------------------------------- #
# The durable launch ledger
# --------------------------------------------------------------------------- #

_SECTIONS: Mapping[str, type] = {"projects": dict, "launches": dict, "archive": list, "lanes": dict,
                                 "declarations": dict, "dispatchers": dict, "bindings": dict}


class LaunchLedger:
    """What no other store owns, in the custody store's own durable, locked, atomic file.

    Every method is one short transaction that never calls out, so the ledger lock
    is never held while another lock is taken.
    """

    def __init__(self, directory: str | os.PathLike) -> None:
        self._store = BindingStore(Path(directory) / "quota-launch")

    def _run(self, mutate: Callable[[dict], Any], *, save: bool) -> Any:
        def apply(data: dict) -> Any:
            section = data.setdefault(LEDGER_SECTION, {})
            for name, kind in _SECTIONS.items():
                section.setdefault(name, kind())
            return mutate(section)
        return self._store.transact(apply, save=save)

    def read(self) -> dict:
        return self._run(lambda section: section, save=False)

    def update(self, mutate: Callable[[dict], Any]) -> Any:
        return self._run(mutate, save=True)

    # ----- accepted assignments (written by the assignment authority) -------------

    def assign(self, assignment: mq.ProjectAssignment) -> None:
        self.update(lambda section: section["projects"].__setitem__(
            f"{assignment.workspace}/{assignment.project_run}", asdict(assignment)))

    def assignment(self, demand: mq.DemandKey) -> mq.ProjectAssignment | None:
        raw = self.read()["projects"].get(f"{demand.workspace}/{demand.project_run}")
        return None if raw is None else mq.ProjectAssignment(**{**raw, "scope": mq.ScopePath(**raw["scope"])})

    # ----- what each appointment declares ------------------------------------------

    def declare(self, appointment_id: str, *, issued_by: str | None, cross_release: tuple[str, ...] = ()) -> None:
        """Record who issued an appointment and the releases it may act in beyond its own."""

        self.update(lambda section: section["declarations"].setdefault(
            appointment_id, {"issued_by": issued_by, "cross_release": sorted(set(cross_release))}))

    # ----- launch records -------------------------------------------------------------

    def launch(self, demand: mq.DemandKey | str) -> dict | None:
        return self.read()["launches"].get(str(demand))

    def launch_for_allocation(self, allocation_id: str) -> dict | None:
        return next((record for record in self.read()["launches"].values()
                     if record["allocation_id"] == allocation_id), None)


# --------------------------------------------------------------------------- #
# Live custody
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class HolderClaim:
    """What a session presents: who it is, the appointment it holds and the epoch it believes it is at."""

    actor: str
    appointment_id: str
    epoch: int

    @property
    def token(self) -> str:
        return authority_token(self.appointment_id, self.epoch)

    @classmethod
    def from_payload(cls, payload: Mapping[str, Any]) -> "HolderClaim":
        """The claim a redeemed :func:`~otto.runtime.launch.claim_role` payload entitles its claimant to."""

        return cls(payload["claimant"], payload["appointment_id"], int(payload["epoch"]))


def authority_token(appointment_id: str, epoch: int) -> str:
    return f"{appointment_id}:{epoch}"


def _parse_token(token: object) -> tuple[str, int] | None:
    if not isinstance(token, str):
        return None
    appointment_id, _, epoch = token.rpartition(":")
    return (appointment_id, int(epoch)) if appointment_id and epoch.isdigit() else None


@dataclass(frozen=True)
class Verdict:
    """One authority answer. ``code`` is machine-readable; ``detail`` says what to do about it."""

    allowed: bool
    code: str | None = None
    detail: str = ""
    appointment: Appointment | None = field(default=None, repr=False)
    holder: Mapping[str, Any] | None = field(default=None, repr=False)

    @property
    def epoch(self) -> int:
        return int((self.holder or {}).get("epoch") or 0)


def verify_custody(appointments: AppointmentStore, custody: BindingStore, appointment_id: str, actor: str,
                   epoch: int) -> Verdict:
    """Is ``actor`` still the live holder of ``appointment_id``'s slot at ``epoch``? Reads only.

    ``stale-holder``: someone else holds the slot now. ``stale-epoch``: the same
    actor holds it, but at a newer epoch than the session believes.
    """

    appointment = appointments.get(appointment_id)
    if appointment is None:
        return Verdict(False, "unknown-appointment", f"no appointment {appointment_id}")
    if appointment.state != STATE_REDEEMED:
        return Verdict(False, "unclaimed-appointment",
                       f"{appointment_id} is {appointment.state}; it grants nothing until claimed")
    if appointment.redeemed_by != actor:
        return Verdict(False, "actor-mismatch", f"{appointment_id} was claimed by another actor")
    holder = active_holder(custody, appointment.slot)
    live = custody_epoch(custody, appointment.slot)
    if (holder is None or holder.get("appointment_id") != appointment_id
            or holder.get("receipt_id") != appointment.claim_receipt_id):
        same = holder is not None and holder.get("claimant") == actor
        return Verdict(False, "stale-epoch" if same else "stale-holder",
                       f"{appointment.slot} is held by "
                       f"{(holder or {}).get('claimant', 'no one')} at epoch {live}, "
                       f"not {actor}'s appointment {appointment_id}")
    if live != int(holder.get("epoch") or 0) or epoch != live:
        return Verdict(False, "stale-epoch", f"{appointment.slot} is at epoch {live}, not {epoch}")
    return Verdict(True, appointment=appointment, holder=holder)


class LaunchState:
    """The stores one session reads, all rooted at one state directory. Opening it writes nothing."""

    def __init__(self, directory: str | os.PathLike, workspace: str) -> None:
        self.directory = Path(directory).expanduser().resolve()
        self.workspace = workspace
        self.appointments = AppointmentStore(self.directory)
        self.custody = BindingStore(self.directory / "custody")
        self.ledger = LaunchLedger(self.directory)
        self.staging = self.directory / STAGING_DIRECTORY

    def lane_slot(self, lane: str) -> str:
        return slot_key(self.workspace, "orchestrator", lane)

    def verify(self, claim: HolderClaim) -> Verdict:
        return verify_custody(self.appointments, self.custody, claim.appointment_id, claim.actor, claim.epoch)

    def holder_of(self, record: Mapping[str, Any]) -> dict | None:
        """The live holder of one launch: its lane's holder if the lane is held, else its starter if it still is."""

        slot = record.get("lane_slot")
        held = active_holder(self.custody, slot) if slot else None
        if held:
            return {"actor": held["claimant"], "appointment_id": held["appointment_id"], "slot": slot,
                    "epoch": int(held["epoch"])}
        starter = record.get("starter")
        if starter and self.verify(HolderClaim(starter["actor"], starter["appointment_id"],
                                               int(starter["epoch"]))).allowed:
            return dict(starter)
        return None


# --------------------------------------------------------------------------- #
# Appointments
# --------------------------------------------------------------------------- #

def _stamp(at: float) -> str:
    return datetime.fromtimestamp(at, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def mint_appointment(state: LaunchState, *, workspace_root: str, role: str, target: str, at: float,
                     release: str | None = None, lane: str | None = None, claimant: str | None = None,
                     brief_sha256: str = "", backend: str = "aws-ec2",
                     ttl_seconds: int = DEFAULT_TTL_SECONDS, appointment_id: str | None = None) -> Appointment:
    """Record one pending appointment at the slot's live epoch. Replaying an id returns the stored one."""

    appointment_id = appointment_id or f"apt-{uuid.uuid4().hex[:12]}"
    existing = state.appointments.get(appointment_id)
    if existing is not None:
        return existing
    slot = slot_key(state.workspace, role, target)
    return state.appointments.put(Appointment(
        appointment_id=appointment_id, workspace=state.workspace, workspace_root=workspace_root, role=role,
        target=target, expected_epoch=custody_epoch(state.custody, slot), authorized_claimant=claimant,
        expires_at=_stamp(at + max(int(ttl_seconds), 1)), created_at=_stamp(at), backend=backend,
        brief_sha256=brief_sha256, release=release, lane=lane))


# --------------------------------------------------------------------------- #
# The live AppointmentAuthority
# --------------------------------------------------------------------------- #

class LaunchAppointmentAuthority:
    """The Fleet writer's appointment authority, answering from live appointments and the trusted ledger.

    It is also the :class:`~otto.core.machine_quotas.AuthorityReader` the
    resolver reads, so one set of facts answers both questions. Every answer is
    recomputed; nothing is cached, so a displaced holder is refused at the very
    next call.
    """

    def __init__(self, *, state: LaunchState, portfolio: str, trusted: qa.TrustedLedger,
                 pinned_commit: str | None, clock: Callable[[], float],
                 role_map: qa.RoleMap | None = None) -> None:
        self.state, self.portfolio, self.trusted = state, portfolio, trusted
        self.pinned_commit, self._clock = pinned_commit, clock
        self.role_map = role_map or qa.RoleMap.for_vocabulary(trusted.ledger.vocabulary)

    # ----- the AuthorityReader -----------------------------------------------------

    def assignment(self, demand: mq.DemandKey) -> mq.ProjectAssignment | None:
        return self.state.ledger.assignment(demand)

    def _scope(self, appointment: Appointment) -> mq.ScopePath:
        return mq.ScopePath(self.portfolio, appointment.workspace, appointment.release, appointment.lane)

    def _live(self) -> list[tuple[Appointment, mq.RoleGrant, Mapping[str, Any]]]:
        """Every redeemed appointment of this workspace whose holder is still the slot's live holder."""

        declarations = self.state.ledger.read()["declarations"]
        live = []
        for appointment in self.state.appointments.all():
            if appointment.workspace != self.state.workspace or appointment.state != STATE_REDEEMED:
                continue
            holder = active_holder(self.state.custody, appointment.slot)
            if (holder is None or holder.get("appointment_id") != appointment.appointment_id
                    or holder.get("receipt_id") != appointment.claim_receipt_id):
                continue
            issuer = declarations.get(appointment.appointment_id, {}).get("issued_by")
            live.append((appointment, mq.RoleGrant(appointment.role, self._scope(appointment),
                                                   int(holder["epoch"]), issuer), holder))
        return live

    def binding(self, actor_id: str) -> mq.ActorRoleBinding | None:
        mine = [(grant, holder) for appointment, grant, holder in self._live()
                if appointment.redeemed_by == actor_id]
        if not mine:
            return None
        newest = max(mine, key=lambda pair: pair[0].holder_epoch)
        return mq.ActorRoleBinding(actor_id, tuple(grant for grant, _ in mine), newest[1]["receipt_id"],
                                   newest[0].holder_epoch)

    def resolver(self) -> qa.QuotaAuthorityResolver:
        """The resolver over current facts, fed the cross-release authority live appointments declare."""

        declarations = self.state.ledger.read()["declarations"]
        cross = {grant.slot: tuple(declarations[appointment.appointment_id]["cross_release"])
                 for appointment, grant, _ in self._live()
                 if declarations.get(appointment.appointment_id, {}).get("cross_release")}
        return qa.QuotaAuthorityResolver(
            self, self.trusted, self.role_map, pinned_commit=self.pinned_commit, cross_release=cross,
            clock=lambda: datetime.fromtimestamp(self._clock(), timezone.utc))

    # ----- the decision ----------------------------------------------------------------

    def check(self, query: AuthorityQuery, *, provisioning: bool = True) -> Verdict:
        """May this actor do this here, now? Reads only; a refusal changes nothing.

        ``provisioning`` is false for a machine already assigned: the session must
        still be the live holder and cover the scope, but the ledger's allocation
        eligibility is not asked.
        """

        try:
            return self._check(query, provisioning)
        except (OSError, ValueError, KeyError, TypeError) as error:
            return Verdict(False, "authority-unreadable", f"the appointment record could not be read: "
                                                         f"{type(error).__name__}")

    def _check(self, query: AuthorityQuery, provisioning: bool) -> Verdict:
        parsed = _parse_token(query.authority_token)
        if parsed is None:
            return Verdict(False, "missing-authority", "present the appointment id and epoch you hold")
        custody = verify_custody(self.state.appointments, self.state.custody, parsed[0], query.actor, parsed[1])
        if not custody.allowed:
            return custody
        appointment = custody.appointment
        grant = mq.RoleGrant(appointment.role, self._scope(appointment), custody.epoch)
        if query.action not in ("reserve", "transfer"):
            return self._covers(custody, grant, query.scope)
        refused = self._project(query.demand, query.scope)
        if refused is not None:
            return refused
        sides = (query.scope, query.donor_scope) if query.action == "transfer" else (query.scope,)
        for scope in sides:
            if scope is None:
                return Verdict(False, "out-of-scope", "a transfer names its donor")
            verdict = self._eligible(custody, grant, query, scope) if provisioning \
                else self._covers(custody, grant, scope)
            if not verdict.allowed:
                return verdict
        return custody

    def _project(self, demand: mq.DemandKey, scope: mq.ScopePath) -> Verdict | None:
        assignment = self.assignment(demand)
        if assignment is None:
            return Verdict(False, "unapproved-run", f"no accepted assignment for {demand}")
        if assignment.state == "blocked":
            return Verdict(False, "project-blocked", assignment.blocked_reason or "the project is blocked")
        if assignment.scope != scope:
            return Verdict(False, "fabricated-scope", f"{demand} is assigned to {assignment.scope.key}, "
                                                      f"not {scope.key}")
        return None

    @staticmethod
    def _covers(custody: Verdict, grant: mq.RoleGrant, scope: mq.ScopePath) -> Verdict:
        if grant.scope.key in scope.keys().values():
            return custody
        return Verdict(False, "out-of-scope", f"{grant.slot} does not cover {scope.key}")

    def _eligible(self, custody: Verdict, grant: mq.RoleGrant, query: AuthorityQuery,
                  scope: mq.ScopePath) -> Verdict:
        claim = mq.ActorClaim(query.actor, custody.appointment.role, custody.holder["receipt_id"],
                              custody.epoch, custody.epoch, grant.scope.level)
        found = self.resolver().authorize(mq.QuotaRequest(
            demand=query.demand, scope=scope, claim=claim, operation_id="authority-check",
            attempt_id="check", ask=_PROBE_ASK))
        return custody if found.eligible else Verdict(False, found.code, found.detail)

    # ----- AppointmentAuthority (called by the Fleet writer, inside its transaction) --------

    def authorizes(self, query: AuthorityQuery) -> bool:
        return self.check(query).allowed

    def donor_custody_ended(self, allocation_id: str, donor_scope: mq.ScopePath) -> bool:
        """True once the donor's holder no longer holds the allocation. Fails closed on any doubt."""

        try:
            record = self.state.ledger.launch_for_allocation(allocation_id)
            moves = [move for move in (record or {}).get("moves", ()) if move["donor_scope"] == donor_scope.key]
            if not moves:
                return False
            holder = self.state.holder_of(record)
            return holder is None or holder["appointment_id"] != moves[-1]["donor_holder"]["appointment_id"]
        except (OSError, ValueError, KeyError, TypeError):
            return False


# --------------------------------------------------------------------------- #
# Requests and results
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class StartRequest:
    """One project run's start. ``lane_claimant`` is who the lane's appointment is pinned to."""

    demand: mq.DemandKey
    scope: mq.ScopePath
    operation_id: str
    attempt_id: str
    ask: mq.MachineAsk
    brief: WorkerBrief
    mode: str = "fleet"
    host: str | None = None
    generation: int = 1
    lane_claimant: str | None = None
    cleanup_owner: str | None = None


@dataclass(frozen=True)
class LaunchResult:
    """``status``: started, reused, closed, pending, waiting or refused. ``code`` says why unless it succeeded."""

    status: str
    code: str | None = None
    detail: str = ""
    mode: str = "fleet"
    outcome: str | None = None
    allocation: FleetAllocation | None = None
    appointment_id: str | None = None
    holder: Mapping[str, Any] | None = None
    brief_sha256: str | None = None
    staged_ref: str | None = None
    payload_bytes: int = 0
    publication: str | None = None

    @property
    def ok(self) -> bool:
        return self.status in ("started", "reused", "closed")


@dataclass(frozen=True)
class AppointResult:
    appointment: Appointment | None
    code: str | None = None
    detail: str = ""


@dataclass(frozen=True)
class ClaimResult:
    redeemed: bool
    code: str | None
    detail: str
    claim: HolderClaim | None
    receipt_id: str | None
    allocations: tuple[str, ...]
    payload: Mapping[str, Any]


@dataclass(frozen=True)
class MoveResult:
    committed: bool
    code: str | None = None
    detail: str = ""
    allocation: FleetAllocation | None = None


@dataclass(frozen=True)
class DispatcherResult:
    ok: bool
    code: str | None = None
    detail: str = ""
    allocation_id: str | None = None
    appointment_id: str | None = None


@dataclass(frozen=True)
class WakeStatus:
    """What a watcher needs to decide whether to wake, read without changing anything."""

    demand: str
    mode: str | None
    holder: Mapping[str, Any] | None
    custody_epoch: int
    lane_slot: str | None
    lane_appointment_id: str | None
    lane_appointment_state: str | None
    allocation_id: str | None
    allocation_state: str | None
    brief_sha256: str | None
    brief_staged: bool
    brief_intact: bool | None
    delivered: bool
    publication: str | None
    pending: tuple[str, ...]


def wake_status(state: LaunchState, store: FleetQuotaStore | None, demand: mq.DemandKey,
                *, now: float) -> WakeStatus:
    """The current holder, epoch, allocation, brief and pending work of one demand. Writes nothing.

    It needs no writer, transport or publisher: a watcher with only the stores can ask.
    """

    record = state.ledger.launch(demand)
    if record is None:
        return WakeStatus(str(demand), None, None, 0, None, None, None, None, None, None, False, None, False,
                          None, ("no-launch-record",))
    slot = record["lane_slot"] or (record["starter"] or {}).get("slot")
    lane = state.appointments.get(record["lane_appointment_id"]) if record["lane_appointment_id"] else None
    allocation = store.allocation(record["allocation_id"]) if store and record["allocation_id"] else None
    intact = None
    if record["staged"]:
        try:
            read_staged_brief(Path(state.staging) / f"{record['brief_sha256']}.brief", record["brief_sha256"])
            intact = True
        except (LaunchIntegrityError, OSError):
            intact = False
    pending: list[str] = []
    if not record["delivery"]["state"] == "delivered":
        pending.append("delivery")
    if record["publication"]["state"] == "pending":
        pending.append("publication")
    if intact is False:
        pending.append("brief-integrity")
    if allocation is not None:
        if allocation.donor_blocked:
            pending.append("donor-return")
        if allocation.state in ("uncertain", "draining"):
            pending.append(f"settle-{allocation.state}")
        if allocation.counted and allocation.lease_expires_at is not None and now >= allocation.lease_expires_at:
            pending.append("lease-ended")
    return WakeStatus(
        demand=str(demand), mode=record["mode"], holder=state.holder_of(record),
        custody_epoch=custody_epoch(state.custody, slot) if slot else 0, lane_slot=record["lane_slot"],
        lane_appointment_id=record["lane_appointment_id"], lane_appointment_state=lane.state if lane else None,
        allocation_id=record["allocation_id"], allocation_state=allocation.state if allocation else None,
        brief_sha256=record["brief_sha256"], brief_staged=bool(record["staged"]), brief_intact=intact,
        delivered=record["delivery"]["state"] == "delivered", publication=record["publication"]["state"],
        pending=tuple(pending))


# --------------------------------------------------------------------------- #
# The coordinator
# --------------------------------------------------------------------------- #

class QuotaLaunchCoordinator:
    """Start, reuse, hand over, move and close one lane's project runs against one allocation each.

    One instance is one session. Instances share nothing in memory: two built
    over the same state directory and Fleet store agree because every fact they
    use is read from those stores.
    """

    def __init__(self, *, state: LaunchState, authority: LaunchAppointmentAuthority, fleet: FleetQuotaWriter,
                 store: FleetQuotaStore, transport: LaunchTransport, publisher: BoardPublisher | None,
                 clock: Callable[[], float], workspace_root: str) -> None:
        self._state, self._authority, self._fleet, self._store = state, authority, fleet, store
        self._transport, self._publisher, self._clock = transport, publisher, clock
        self._root = workspace_root

    @property
    def state(self) -> LaunchState:
        return self._state

    # ----- start ------------------------------------------------------------------------------

    def start(self, claim: HolderClaim | None, request: StartRequest) -> LaunchResult:
        """Start, or resume, one project run. Any retry or second session reuses the same allocation."""

        refused = self._gate(claim, request)
        if refused is not None:
            return refused
        allocation, outcome, withheld = None, None, None
        if request.mode == "fleet":
            decision = self._fleet.reserve_and_launch(FleetRequest(
                demand=request.demand, scope=request.scope,
                identity=LimitRequest(request.operation_id, request.attempt_id, request.generation),
                ask=request.ask, requester=claim.actor, holder=claim.actor,
                cleanup_owner=request.cleanup_owner or claim.actor, authority_token=claim.token))
            if decision.allocation is None or decision.outcome == "launch_failed":
                status = "waiting" if decision.outcome == "waiting" else "refused"
                return LaunchResult(status, decision.code or decision.outcome, decision.detail, request.mode,
                                    decision.outcome)
            allocation, outcome, withheld = decision.allocation, decision.outcome, decision.code
        return self._advance(claim, request, allocation, outcome, withheld)

    def _gate(self, claim: HolderClaim | None, request: StartRequest) -> LaunchResult | None:
        """Every refusal that may precede an effect. Passing it writes nothing."""

        def refuse(code: str, detail: str) -> LaunchResult:
            return LaunchResult("refused", code, detail, request.mode, brief_sha256=request.brief.sha256)

        if claim is None or not claim.appointment_id:
            return refuse("missing-authority", "present the appointment you hold")
        if request.mode not in MODES:
            return refuse("unknown-mode", f"mode must be one of {', '.join(MODES)}")
        if request.mode == "existing_host" and not request.host:
            return refuse("host-required", "an existing-host start names the pinned host")
        verdict = self._authority.check(AuthorityQuery(
            "reserve", claim.actor, claim.token, request.demand, request.scope), provisioning=request.mode == "fleet")
        if not verdict.allowed:
            return refuse(verdict.code, verdict.detail)
        if find_credentials(request.brief.text):
            return refuse("credential-in-brief", "a brief carries no credential-shaped value")
        record = self._state.ledger.launch(request.demand)
        if record is not None and record["closed"] is None:
            if record["mode"] != request.mode:
                return refuse("mode-conflict", f"{request.demand} already started as {record['mode']}")
            if record["brief_sha256"] != request.brief.sha256:
                return refuse("brief-conflict", f"{request.demand} was started with a different brief")
        if request.mode == "fleet" and request.demand.workspace != self._state.workspace:
            return refuse("out-of-scope", "a start belongs to this workspace")
        try:
            self._render(self._draft(request), request.brief, stage=False)
        except ValueError as error:
            return refuse("payload-too-large", str(error))
        return None

    def _draft(self, request: StartRequest) -> Appointment:
        """A stand-in with an appointment's real shape, for sizing a payload before anything exists."""

        return Appointment(
            appointment_id="apt-000000000000", workspace=self._state.workspace, workspace_root=self._root,
            role="orchestrator", target=request.scope.lane or request.scope.release or request.scope.workspace,
            expected_epoch=0, expires_at=_stamp(self._clock()), created_at=_stamp(self._clock()),
            authorized_claimant=request.lane_claimant, backend="aws-ec2", brief_sha256=request.brief.sha256,
            release=request.scope.release, lane=request.scope.lane)

    def _render(self, appointment: Appointment, brief: WorkerBrief, *, stage: bool) -> tuple[str, bool]:
        """``(launch text, staged)``: the brief inline if it fits, else only a pointer to its private copy."""

        def text(body: str) -> str:
            return render_launch_text(appointment, body, state_dir=self._state.directory,
                                      release=appointment.release, lane=appointment.lane)

        inline = text(brief.text)
        if len(inline.encode("utf-8")) <= PROMPT_LIMIT_BYTES:
            return inline, False
        pointer = text(_pointer(brief))
        if len(pointer.encode("utf-8")) > PROMPT_LIMIT_BYTES:
            raise ValueError(f"even the pointer is {len(pointer.encode('utf-8'))} bytes, over {PROMPT_LIMIT_BYTES}")
        if stage:
            stage_private_brief(self._state.staging, brief.text)
        return pointer, True

    # ----- the resumable steps after the reservation ------------------------------------------------

    def _advance(self, claim: HolderClaim, request: StartRequest, allocation: FleetAllocation | None,
                 outcome: str | None, withheld: str | None) -> LaunchResult:
        lane_id = self._ensure_lane(claim, request)
        starter = self._state.verify(claim)
        key, now = str(request.demand), self._clock()

        def begin(section: dict) -> dict:
            record = section["launches"].get(key)
            if record is not None and record["closed"] is not None:
                section["archive"].append(record)
                record = None
            if record is None:
                record = section["launches"][key] = {
                    "demand": key, "scope": asdict(request.scope), "mode": request.mode, "host": request.host,
                    "operation_id": request.operation_id, "attempt_id": request.attempt_id,
                    "allocation_id": None, "lane_slot": self._state.lane_slot(request.scope.lane)
                    if request.scope.lane else None, "lane_appointment_id": lane_id,
                    "starter": {"actor": claim.actor, "appointment_id": claim.appointment_id,
                                "slot": starter.appointment.slot, "epoch": claim.epoch},
                    "brief_sha256": request.brief.sha256, "staged": False, "payload_bytes": 0,
                    "delivery": {"state": "pending", "receipt": None, "attempts": 0, "last_error": None},
                    "publication": {"state": "none", "intent_id": None, "text": None, "post": None,
                                    "attempts": 0, "last_error": None},
                    "closed": None, "moves": [], "claims": [], "created_at": now}
            if allocation is not None:
                record["allocation_id"] = allocation.allocation_id
            return record

        record = self._state.ledger.update(begin)
        if allocation is not None and (withheld or allocation.provider_host_id is None
                                       or allocation.state not in _READY_STATES):
            return self._result(request, record, "pending", withheld or "host-pending",
                                "the machine is held but not ready; retry to settle it", outcome)
        if record["delivery"]["state"] == "delivered":
            self._publish(key)
            return self._result(request, self._state.ledger.launch(key), "reused", None, "", outcome)
        return self._deliver(claim, request, record, allocation, outcome)

    def _ensure_lane(self, claim: HolderClaim, request: StartRequest) -> str | None:
        """The one live appointment of the request's lane: reused if usable, minted once if not."""

        lane = request.scope.lane
        if lane is None:
            return None
        slot, now = self._state.lane_slot(lane), self._clock()
        seen = self._state.ledger.read()["lanes"].get(slot)
        if seen is not None and self._usable(slot, seen, now):
            if self._state.appointments.get(seen["appointment_id"]) is None:
                self._put_lane(seen)        # Decided but never written: finish it.
            return seen["appointment_id"]
        return self._install_lane(claim, slot, seen, request.scope, request.lane_claimant,
                                  request.brief.sha256)["appointment_id"]

    def _usable(self, slot: str, entry: Mapping[str, Any], now: float) -> bool:
        appointment = self._state.appointments.get(entry["appointment_id"])
        if appointment is None:
            return entry["expires_at"] > now
        if appointment.state == STATE_PENDING:
            return not appointment.expired(_stamp(now)) and appointment.expected_epoch == custody_epoch(
                self._state.custody, slot)
        holder = active_holder(self._state.custody, slot)
        return appointment.state == STATE_REDEEMED and holder is not None and holder.get(
            "appointment_id") == appointment.appointment_id

    def _install_lane(self, claim: HolderClaim, slot: str, seen: Mapping[str, Any] | None,
                      scope: mq.ScopePath, claimant: str | None, brief_sha256: str,
                      cross_release: tuple[str, ...] = ()) -> dict:
        """Make one appointment the lane's, once: the entry is decided first, then the appointment is written."""

        now = self._clock()
        fresh = {"appointment_id": f"apt-{uuid.uuid4().hex[:12]}", "release": scope.release, "lane": scope.lane,
                 "claimant": claimant, "brief_sha256": brief_sha256, "expires_at": now + DEFAULT_TTL_SECONDS,
                 "issued_by": claim.actor, "cross_release": list(cross_release)}

        def install(section: dict) -> dict:
            if section["lanes"].get(slot) != seen:
                return section["lanes"][slot]       # Another session installed one first: adopt it.
            section["lanes"][slot] = fresh
            return fresh

        entry = self._state.ledger.update(install)
        self._put_lane(entry)
        return entry

    def _put_lane(self, entry: Mapping[str, Any]) -> None:
        """Write the appointment an entry describes if it is not there yet. Safe to repeat."""

        mint_appointment(
            self._state, workspace_root=self._root, role="orchestrator", target=entry["lane"], at=self._clock(),
            release=entry["release"], lane=entry["lane"], claimant=entry["claimant"],
            brief_sha256=entry["brief_sha256"], appointment_id=entry["appointment_id"])
        self._state.ledger.declare(entry["appointment_id"], issued_by=entry["issued_by"],
                                   cross_release=tuple(entry["cross_release"]))

    def appoint_lane(self, claim: HolderClaim | None, scope: mq.ScopePath, *, claimant: str,
                     brief: WorkerBrief | None = None, cross_release: tuple[str, ...] = ()) -> AppointResult:
        """Replace a lane's appointment (a handover, or a lane moving into a release)."""

        if scope.lane is None or claim is None:
            return AppointResult(None, "missing-authority" if claim is None else "out-of-scope",
                                 "a lane appointment needs a lane and the appointment you hold")
        verdict = self._authority.check(AuthorityQuery(
            "approve", claim.actor, claim.token, mq.DemandKey(scope.workspace, "lane-appointment"), scope))
        if not verdict.allowed:
            return AppointResult(None, verdict.code, verdict.detail)
        slot = self._state.lane_slot(scope.lane)
        seen = self._state.ledger.read()["lanes"].get(slot)
        entry = self._install_lane(claim, slot, seen, scope, claimant, brief.sha256 if brief else "",
                                   cross_release)
        return AppointResult(self._state.appointments.get(entry["appointment_id"]))

    def _deliver(self, claim: HolderClaim, request: StartRequest, record: dict, allocation: FleetAllocation | None,
                 outcome: str | None) -> LaunchResult:
        key = record["demand"]
        appointment = self._state.appointments.get(record["lane_appointment_id"] or claim.appointment_id)
        try:
            text, staged = self._render(appointment, request.brief, stage=True)
        except (ValueError, OSError) as error:
            return self._result(request, record, "pending", "payload-too-large", str(error), outcome)
        payload = LaunchPayload(
            request.mode, request.host if request.mode == "existing_host" else
            (allocation.provider_host_id if allocation else None), text, appointment.appointment_id,
            allocation.allocation_id if allocation else None, request.brief.sha256,
            _staging_ref(request.brief.sha256) if staged else None)
        try:
            receipt = self._transport.deliver(payload)
        except Exception as error:       # A transport's failure is unknown to us; the retry sends again, never buys again.
            self._state.ledger.update(lambda section: section["launches"][key]["delivery"].update(
                attempts=section["launches"][key]["delivery"]["attempts"] + 1, last_error=type(error).__name__))
            return self._result(request, self._state.ledger.launch(key), "pending", "delivery-failed",
                                f"the launch was not delivered ({type(error).__name__}); retry resends it only",
                                outcome)

        def delivered(section: dict) -> None:
            current = section["launches"][key]
            current.update(staged=staged, payload_bytes=payload.payload_bytes)
            current["delivery"].update(state="delivered", receipt=receipt,
                                       attempts=current["delivery"]["attempts"] + 1, last_error=None)
            if self._publisher is not None:
                intent = "pub-" + hashlib.sha256(
                    f"{key}|{current['allocation_id']}|{appointment.appointment_id}".encode()).hexdigest()[:12]
                current["publication"].update(
                    state="pending", intent_id=intent, text=self._reply_text(current, appointment, intent))

        self._state.ledger.update(delivered)
        self._publish(key)
        return self._result(request, self._state.ledger.launch(key), "started", None, "", outcome)

    @staticmethod
    def _reply_text(record: Mapping[str, Any], appointment: Appointment, intent: str) -> str:
        return "\n".join([
            f"<!-- otto:launch:{intent} -->", f"- demand: `{record['demand']}`", f"- mode: `{record['mode']}`",
            f"- allocation: `{record['allocation_id'] or 'none'}`", f"- appointment: `{appointment.appointment_id}`",
            f"- brief: `{record['brief_sha256']}` ({'staged' if record['staged'] else 'inline'})"]) + "\n"

    # ----- decoupled publication ----------------------------------------------------------------------

    def _publish(self, key: str) -> None:
        record = self._state.ledger.launch(key)
        publication = record["publication"] if record else None
        if publication is None or publication["state"] != "pending" or self._publisher is None:
            return
        try:
            post = self._publisher.publish_receipt(publication["intent_id"], publication["text"])
        except Exception as error:      # The reply is a record; losing it must never undo or repeat a launch.
            self._state.ledger.update(lambda section: section["launches"][key]["publication"].update(
                attempts=section["launches"][key]["publication"]["attempts"] + 1,
                last_error=type(error).__name__))
            return
        self._state.ledger.update(lambda section: section["launches"][key]["publication"].update(
            state="published", post=post, last_error=None))

    def publish_pending(self) -> tuple[str, ...]:
        """Retry every unpublished reply and nothing else. Never launches, reserves or delivers."""

        keys = [key for key, record in self._state.ledger.read()["launches"].items()
                if record["publication"]["state"] == "pending"]
        for key in keys:
            self._publish(key)
        return tuple(key for key in keys if self._state.ledger.launch(key)["publication"]["state"] == "published")

    def _result(self, request: StartRequest, record: Mapping[str, Any], status: str, code: str | None,
                detail: str, outcome: str | None) -> LaunchResult:
        allocation = self._store.allocation(record["allocation_id"]) if record["allocation_id"] else None
        return LaunchResult(
            status, code, detail, record["mode"], outcome, allocation,
            record["lane_appointment_id"] or record["starter"]["appointment_id"], self._state.holder_of(record),
            record["brief_sha256"], f"staged://{record['brief_sha256']}" if record["staged"] else None,
            record["payload_bytes"], record["publication"]["state"])

    # ----- claim -----------------------------------------------------------------------------------------------

    def claim(self, appointment_id: str, claimant: str) -> ClaimResult:
        """Redeem one appointment with the real :func:`claim_role`, after checking its staged brief is intact."""

        linked = [record for record in self._state.ledger.read()["launches"].values()
                  if appointment_id in (record["lane_appointment_id"], record["starter"]["appointment_id"])
                  and record["closed"] is None]
        for record in linked:
            if record["staged"]:
                try:
                    read_staged_brief(self._state.staging / f"{record['brief_sha256']}.brief",
                                      record["brief_sha256"])
                except (LaunchIntegrityError, OSError) as error:
                    return ClaimResult(False, "brief-tampered", str(error), None, None, (), {})
        payload = claim_role(appointment_id=appointment_id, claimant=claimant, state_dir=self._state.directory,
                             now=_stamp(self._clock()))
        if not payload["ok"]:
            return ClaimResult(False, payload["reason"], payload["detail"], None, None, (), payload)
        claim, receipt = HolderClaim.from_payload(payload), payload["receipt_id"]
        slot = payload["slot"]
        link = {"appointment_id": appointment_id, "receipt_id": receipt, "epoch": claim.epoch, "claimant": claimant}

        def record_claim(section: dict) -> tuple[str, ...]:
            held = []
            for current in section["launches"].values():
                if current["lane_slot"] == slot and current["closed"] is None:
                    if all(entry["receipt_id"] != receipt for entry in current["claims"]):
                        current["claims"].append(dict(link))
                    held.append(current["allocation_id"])
            return tuple(item for item in held if item)

        return ClaimResult(True, None, "", claim, receipt, self._state.ledger.update(record_claim), payload)

    # ----- dispatchers -----------------------------------------------------------------------------------------

    def approve_dispatcher(self, claim: HolderClaim | None, dispatcher_id: str,
                           demand: mq.DemandKey) -> DispatcherResult:
        """Record that ``dispatcher_id`` may use this run's allocation. Provisions nothing."""

        record = self._state.ledger.launch(demand)
        if claim is None or record is None or record["closed"] is not None:
            return DispatcherResult(False, "dispatcher-unbound" if claim else "missing-authority",
                                    "there is no open launch to approve a dispatcher for")
        verdict = self._authority.check(AuthorityQuery(
            "approve", claim.actor, claim.token, demand, mq.ScopePath(**record["scope"])))
        if not verdict.allowed:
            return DispatcherResult(False, verdict.code, verdict.detail)
        entry = {"demand": str(demand), "allocation_id": record["allocation_id"], "approved_by": claim.actor}
        self._state.ledger.update(lambda section: section["dispatchers"].setdefault(dispatcher_id, entry))
        return DispatcherResult(True, allocation_id=record["allocation_id"])

    def bind_dispatcher(self, dispatcher_id: str, demand: mq.DemandKey) -> DispatcherResult:
        """Bind an approved dispatcher to the run's existing allocation and live holder. Never provisions."""

        ledger = self._state.ledger.read()
        approval = ledger["dispatchers"].get(dispatcher_id)
        if approval is None or approval["demand"] != str(demand):
            return DispatcherResult(False, "dispatcher-unapproved", f"{dispatcher_id} is not approved for {demand}")
        record = ledger["launches"].get(str(demand))
        if record is None or record["closed"] is not None or record["allocation_id"] != approval["allocation_id"]:
            return DispatcherResult(False, "dispatcher-unbound", f"{demand} has no open allocation to bind to")
        if record["mode"] == "fleet":
            allocation = self._store.allocation(record["allocation_id"])
            if not allocation.counted or allocation.provider_host_id is None:
                return DispatcherResult(False, "dispatcher-unbound", f"{allocation.allocation_id} is "
                                                                     f"{allocation.state}")
        holder = self._state.holder_of(record)
        if holder is None:
            return DispatcherResult(False, "stale-holder", f"no live holder holds {demand}")
        bound = {"demand": str(demand), "allocation_id": record["allocation_id"],
                 "appointment_id": holder["appointment_id"], "epoch": holder["epoch"]}
        self._state.ledger.update(lambda section: section["bindings"].__setitem__(dispatcher_id, bound))
        return DispatcherResult(True, allocation_id=record["allocation_id"], appointment_id=holder["appointment_id"])

    # ----- moves across scopes and releases ----------------------------------------------------------------------

    def move_allocation(self, claim: HolderClaim | None, demand: mq.DemandKey, target: mq.ScopePath, *,
                        operation_id: str, new_holder: str, new_cleanup_owner: str | None = None) -> MoveResult:
        """Move one allocation's charge. The donor's slot stays held until :meth:`confirm_donor_returned`."""

        record = self._state.ledger.launch(demand)
        if claim is None or record is None or record["allocation_id"] is None or record["closed"] is not None:
            return MoveResult(False, "missing-authority" if claim is None else "unknown-allocation",
                              f"{demand} has no open allocation to move")
        allocation = self._store.allocation(record["allocation_id"])
        verdict = self._authority.check(AuthorityQuery(
            "transfer", claim.actor, claim.token, demand, target, allocation.allocation_id, allocation.scope))
        if not verdict.allowed:
            return MoveResult(False, verdict.code, verdict.detail, allocation)
        holder = self._state.holder_of(record)
        intent = {"operation_id": operation_id, "donor_scope": allocation.scope.key, "target": target.key,
                  "donor_holder": holder or record["starter"]}

        def intend(section: dict) -> None:
            moves = section["launches"][str(demand)]["moves"]
            if all(move["operation_id"] != operation_id for move in moves):
                moves.append(intent)

        # The donor holder is written before the writer commits, so a crash cannot lose what proves its return.
        self._state.ledger.update(intend)
        result = self._fleet.transfer_allocation(TransferRequest(
            allocation_id=allocation.allocation_id, operation_id=operation_id, expected_version=allocation.version,
            donor_scope=allocation.scope, target_scope=target, new_holder=new_holder,
            new_cleanup_owner=new_cleanup_owner or new_holder, authorized_by=claim.actor,
            authority_token=claim.token))

        def settle(section: dict) -> None:
            current = section["launches"][str(demand)]
            if result.committed:
                current["scope"] = asdict(target)
                if target.lane:
                    current["lane_slot"] = self._state.lane_slot(target.lane)
            else:
                current["moves"] = [move for move in current["moves"] if move["operation_id"] != operation_id]

        self._state.ledger.update(settle)
        return MoveResult(result.committed, result.code, result.detail, result.allocation)

    def confirm_donor_returned(self, allocation_id: str) -> MoveResult:
        """Free the donor's slot once the appointment authority reports its custody ended."""

        try:
            allocation = self._fleet.confirm_donor_returned(allocation_id)
        except FleetQuotaRefused as refusal:
            return MoveResult(False, refusal.code, refusal.detail, self._store.allocation(allocation_id))
        return MoveResult(True, allocation=allocation)

    # ----- close ------------------------------------------------------------------------------------------------------------

    def close_project(self, claim: HolderClaim | None, demand: mq.DemandKey) -> LaunchResult:
        """Release one run's machine on provider evidence. Its lane's appointment and holder are untouched."""

        record = self._state.ledger.launch(demand)
        if claim is None or record is None or record["closed"] is not None:
            return LaunchResult("refused", "missing-authority" if claim is None else "unknown-allocation",
                                f"{demand} has no open launch", brief_sha256=(record or {}).get("brief_sha256"))
        scope = mq.ScopePath(**record["scope"])
        verdict = self._authority.check(AuthorityQuery("release", claim.actor, claim.token, demand, scope,
                                                       record["allocation_id"]))
        if not verdict.allowed:
            return LaunchResult("refused", verdict.code, verdict.detail, record["mode"])
        disposition = "not-a-fleet-machine"
        if record["mode"] == "fleet":
            try:
                self._fleet.release_host(record["allocation_id"], actor=claim.actor, authority_token=claim.token)
                release = self._fleet.confirm_released(record["allocation_id"], verified_by_provider=True)
            except FleetQuotaRefused as refusal:
                return LaunchResult("pending", refusal.code, refusal.detail, record["mode"],
                                    allocation=self._store.allocation(record["allocation_id"]))
            disposition = release.allocation.disposition
        closed = {"at": self._clock(), "disposition": disposition, "by": claim.actor}
        self._state.ledger.update(lambda section: section["launches"][str(demand)].update(closed=closed))
        allocation = self._store.allocation(record["allocation_id"]) if record["allocation_id"] else None
        return LaunchResult("closed", None, "closed", record["mode"], allocation=allocation,
                            appointment_id=record["lane_appointment_id"], holder=self._state.holder_of(record))

    # ----- status -----------------------------------------------------------------------------------------------------------

    def wake_status(self, demand: mq.DemandKey) -> WakeStatus:
        return wake_status(self._state, self._store, demand, now=self._clock())
