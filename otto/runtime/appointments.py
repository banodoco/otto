"""AP-2 -- the one read-only appointment projection.

One projection, three readers.  ``otto appointments`` (the CLI handler
``otto.cli.appointments``), Pulse and the generated Contact Directory all render
this same payload, so an operator, a widget and a directory entry can never
disagree about who holds a role.

What it joins
-------------

* **Current authority** -- ``<state_dir>/appointments.json`` (the appointment
  records AP-3 will own) and ``<state_dir>/custody/hosts.json`` (the custody
  epoch and holder the launcher already maintains), read as *documents*: no
  store is constructed, no lock is taken and nothing is created.
* **Launch evidence** -- the workspace record's own ``**Field:**`` lines
  (``<workspace>/dev/projects/<name>/plan.md``, then ``projects/``, and
  ``dev/lanes/<name>/`` for a lane scope), which carry the project owner, the
  pending PR, the run state and whatever the record itself declares about a
  session, an attempt, a wake, a lease, a first STATUS, a board delivery or
  cleanup.  An injected ``records`` mapping supplies the same facts without
  touching a filesystem.
* **Independent host observations** -- injected.  Nothing in this module
  reaches a provider: the offline default answers ``unknown`` for every host
  fact, and the live half is the injected read-only inventory adapter
  (``otto.hosts.role_inventory.Rt2Inventory``), which a caller must opt into by
  name.  That adapter is not a protocol of this module's own: it consumes RT-2's
  existing paginated-and-described listing contract
  (``deploy/aws/driver/client.TaskDriver.list_tasks``) and reconciles it to the
  durable operation ledger **in both directions** through
  ``otto.hosts.worker_inventory.reconcile``, so coverage, incomplete pages,
  retained unresolved operations, foreign resources and ambiguous matches are
  read exactly as the retirement policy reads them (RS1.4).

Zero writes, zero provider calls
--------------------------------

The module only reads.  No state directory is created, no lock file is opened
and no store is constructed, so reading a state directory that does not exist is
an empty projection rather than a new one.  Offline (the default) makes **zero
provider calls**: a source that would reach a provider if it were called is
called only when ``live=True`` is passed, and an unavailable or incomplete
source renders ``unknown`` -- never a guess and never a retry that reaches the
network.

Identity, separated
-------------------

One row keeps five identities apart, because AP-3, AP-4 and AP-7 fence
different ones: the **assignment** (workspace, canonical role, scope and its
revision), the **custody generation** (the monotonic holder version), the
**native session**, the **host** and the **attempt**.  A row is keyed by its
opaque slot (``workspace::role::target``); a machine is named by an opaque digest
of its provider identity; the immutable allocation decision is carried as an
opaque reference, never as its payload; and every string is passed through the
credential shapes the launcher already refuses, so a shared read can never
publish a secret.

A machine is joined to a row by that exact identity, never by a plausible
resemblance: the ``(workspace, canonical role, target)`` triple **plus** the
``allocation``/``operation``/``attempt``/``generation`` identity the observation
names.  A field only one side names is not a conflict -- an older or partial
observation still joins by its triple -- but a field both sides name with
different values excludes the machine from the row, and two machines for one slot
stay ``ambiguous`` with neither disappearing (RS1.5).
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Protocol, Sequence, runtime_checkable

from .context import canonical_role
from .launch import (
    APPOINTMENT_SCHEMA_VERSION,
    APPOINTMENTS_FILE,
    CUSTODY_KEY,
    STATE_PENDING,
    STATE_REDEEMED,
    default_state_dir,
    find_credentials,
    parse_stamp,
    slot_key,
)

__all__ = [
    "ABSENT",
    "APPOINTMENT_FIELDS",
    "IDENTITY_FIELDS",
    "INVENTORY_STATES",
    "MACHINE_FIELDS",
    "REDACTED",
    "ROW_FIELDS",
    "SCHEMA",
    "UNKNOWN",
    "VERSION",
    "AppointmentsRefused",
    "HostObservations",
    "NoObservations",
    "appointments_json",
    "inspect_appointment",
    "list_appointments",
    "opaque_reference",
    "parse_appointments_document",
    "parse_custody_document",
    "parse_record",
    "redact",
    "render_inspect",
    "render_list",
]

#: The projection's schema and version.  A reader that finds another version
#: refuses rather than migrating: a newer document is never read as an older one.
SCHEMA = "appointments/1"
VERSION = 1

#: The two ways "nothing is known" is spelled.  ``absent`` is a source that was
#: read and holds no such fact; ``unknown`` is a source that could not be read
#: or did not report.  They are never collapsed: absence from an incomplete
#: provider list proves nothing, and an unread source proves even less.
UNKNOWN = "unknown"
ABSENT = "absent"

#: The complete field set of one projection row.  A reader that finds a key
#: outside this set is reading a newer projection.
ROW_FIELDS = frozenset({
    "slot", "appointment_id", "operation_id", "appointment", "assignment",
    "custody", "session", "host", "attempt", "identity", "permission",
    "first_status", "board", "lease", "next_wake", "cleanup", "project", "state",
    "reason", "blocker", "next_action",
})

#: The complete field set of one appointment view.
APPOINTMENT_FIELDS = frozenset({
    "appointment_id", "schema", "role", "target", "state", "expected_epoch",
    "created_at", "expires_at", "redeemed_at", "authorized_claimant",
    "claim_receipt_id", "backend", "brief_sha256", "release", "lane",
    "allocation",
})

#: The complete field set of one observed machine.
MACHINE_FIELDS = frozenset({
    "reference", "state", "workspace", "role", "scope", "job", "wake",
    "identity", "disposition", "cleanup", "reason", "next_action",
})

#: The identity one machine observation may name.  A field is compared only when
#: both the row and the machine name it, so an observation that names none still
#: joins by its triple and one that names a different value is never attributed
#: to the row (RS1.5).
IDENTITY_FIELDS = ("allocation", "operation", "attempt", "generation")

#: What an inventory walk can conclude.
INVENTORY_STATES = ("known", "unknown")

#: What the projection writes where a credential-shaped string was found.
REDACTED = "[redacted]"

#: Where a workspace keeps its records, most authoritative first.
RECORD_DIRS: Mapping[str, tuple[str, ...]] = {
    "project": ("dev/projects", "projects"),
    "lane": ("dev/lanes", "lanes"),
    "release": ("dev/releases", "releases"),
}

#: The fields of one appointment the projection refuses to read past.
_APPOINTMENT_REQUIRED = ("appointment_id", "workspace", "role", "target",
                         "expected_epoch", "expires_at", "created_at")

#: One ``**Field:** value`` line of a workspace record.
_RECORD_LINE = re.compile(r"^[ \t]*\*\*(?P<name>[A-Za-z][A-Za-z0-9 /_-]*):\*\*[ \t]*(?P<value>\S.*?)?[ \t]*$")

#: The role and scope a declared reference names: ``role@scope_kind:scope_name``.
_DECLARED = re.compile(r"^(?P<role>[A-Za-z][A-Za-z0-9_-]*)@"
                       r"(?P<kind>[A-Za-z][A-Za-z0-9_-]*):(?P<name>\S+)$")

#: A ``owner/repo#N`` board or PR reference, the one shape a record may name.
_BOARD = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9_.-]+#[1-9][0-9]*$")


class AppointmentsRefused(ValueError):
    """State the projection will not read as an appointment.

    Raised for malformed state -- an unreadable or non-JSON document, another
    schema, a record missing a required field, a custody epoch that is not a
    non-negative integer -- and for a reference that names neither an
    appointment nor a declared role.  Nothing follows a refusal: no partial
    row is published and no source is repaired.
    """


# --------------------------------------------------------------------------- #
# the injected host-observation seam
# --------------------------------------------------------------------------- #
@runtime_checkable
class HostObservations(Protocol):
    """The one seam independent host facts arrive through.

    Nothing in this module constructs a provider client.  The offline default is
    :class:`NoObservations`; the live implementation is the read-only RT-2
    adapter (``otto.hosts.role_inventory.Rt2Inventory``, built by the
    composition root), and a caller that injects neither gets ``unknown`` for
    every host fact.
    """

    def observe(self, references: Sequence[str]) -> Mapping[str, Any]:
        """Independent host facts about ``references`` (opaque slots)."""


class NoObservations:
    """The offline default: no host observation source, so every fact is unknown.

    It makes no call of any kind.  ``unknown`` is the honest answer here -- an
    operator reading this row cannot mistake "we did not look" for "there is
    nothing".
    """

    #: Why every host fact is unknown.  Reported on the row, so the reason for
    #: the gap travels with the gap.
    reason = "no host observation source is configured (read offline)"

    #: A source that would reach a provider if it were called.  This one never
    #: does, so an offline read may call it freely (RS1.4).
    live_capable = False

    def __init__(self, reason: str | None = None):
        if reason:
            self.reason = reason

    def observe(self, references: Sequence[str]) -> Mapping[str, Any]:
        return {"state": UNKNOWN, "reason": self.reason, "machines": []}


#: The injected live implementation of :class:`HostObservations` is
#: ``otto.hosts.role_inventory.Rt2Inventory``: it consumes RT-2's existing
#: ``{"tasks", "missing", "pages", "complete"}`` listing contract and reconciles
#: it to the durable operation ledger in both directions.  This module names no
#: provider protocol of its own -- a second one drifted from RT-2 once already
#: (RS1.4) -- it only describes the mapping it reads.


# --------------------------------------------------------------------------- #
# opaque references, timestamps and redaction
# --------------------------------------------------------------------------- #
def opaque_reference(prefix: str, value: Any) -> str:
    """One opaque reference: a digest of the exact identity, never the identity."""
    digest = hashlib.sha256(str(value).encode("utf-8")).hexdigest()[:12]
    return f"{prefix}-{digest}"


#: A restricted identifier becomes an opaque reference; an empty one stays empty.
def _opaque(prefix: str, value: Any) -> str | None:
    """One restricted identifier as an opaque reference (RS1.6)."""
    if value in (None, ""):
        return None
    return opaque_reference(prefix, value)


#: What a status word may look like.  Deliberately short and prose-shaped: a
#: provider identity, a machine name or a token is not a status, and copying one
#: through would publish a restricted value under a public name (RS1.6).
_STATUS = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 ._-]{0,23}$")
#: Values that look like a resource identity rather than a status word.
_IDENTIFIER_LIKE = re.compile(r"^(?:i|vol|snap|ami|eni|sg|subnet|vpc)-[0-9a-f]{8,}$")
#: A value that is already an opaque reference, so normalizing it again leaves it
#: alone: every side of the join compares one form (RS1.5).
_REFERENCE = re.compile(r"^[a-z][a-z_-]*-[0-9a-f]{12}$")


def _status(value: Any) -> str:
    """One validated status word, or ``unknown`` (RS1.6).

    A status is a word from a fixed vocabulary, not arbitrary prose: a value that
    is not one -- or that is shaped like a credential or a resource identity -- is
    reported as ``unknown`` rather than echoed.
    """
    if value in (None, ""):
        return UNKNOWN
    text = str(value)
    if not _STATUS.match(text) or _IDENTIFIER_LIKE.match(text) or find_credentials(text):
        return UNKNOWN
    return text


def redact(value: Any) -> Any:
    """The projection's one redaction pass: credential-shaped text never leaves.

    The shapes are the launcher's own (:func:`otto.runtime.launch.find_credentials`);
    a match is replaced in place rather than refusing the read, so an operator
    still sees the row and sees that something was withheld.
    """
    if isinstance(value, str):
        for match in find_credentials(value):
            value = value.replace(match, REDACTED)
        return value
    if isinstance(value, Mapping):
        return {key: redact(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact(item) for item in value]
    return value


def _stamp(moment: datetime) -> str:
    """``YYYY-MM-DDTHH:MM:SSZ`` -- the one timestamp format this contract emits."""
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _normalise_stamp(value: Any) -> str | None:
    """One timestamp in the contract's format, or ``None`` when it is unreadable.

    Used for prose a record carries: an unreadable line is a missing fact, never
    a refusal of the whole read.  Authority documents use :func:`_required_stamp`.
    """
    if value is None:
        return None
    if isinstance(value, datetime):
        return _stamp(value)
    try:
        return _stamp(parse_stamp(str(value)))
    except (TypeError, ValueError):
        return None


def _required_stamp(value: Any, *, where: str) -> str:
    """One timestamp from an authority document, or a typed refusal."""
    normalised = _normalise_stamp(value)
    if normalised is None:
        # Never echo the offending value: a malformed timestamp is exactly where
        # a credential or a machine identity hides (RS1.6).
        raise AppointmentsRefused(f"{where} carries no readable timestamp")
    return normalised


def _now(value: str | datetime | None) -> datetime:
    return datetime.now(timezone.utc) if value is None else parse_stamp(value)


# --------------------------------------------------------------------------- #
# reading the two authority documents
# --------------------------------------------------------------------------- #
def _read_document(path: Path, *, where: str) -> Any:
    """Read one JSON document, or ``None`` when it is not there.

    A read never creates what it reads: a missing file is an empty projection
    and a file that is not JSON is a typed refusal -- never a silent
    re-initialisation of a state directory this projection does not own.
    """
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise AppointmentsRefused(f"cannot read {where}: {exc}") from exc
    try:
        return json.loads(raw)
    except ValueError as exc:
        raise AppointmentsRefused(f"{where} is not valid JSON: {exc}") from exc


def parse_appointments_document(data: Any, *, where: str) -> dict[str, dict[str, Any]]:
    """One ``appointments.json`` as ``{appointment_id: record}``, or refuse.

    Fail closed: another schema, a non-object ``appointments`` section, a record
    that is not an object, a record missing a required field and a record whose
    own key disagrees with its ``appointment_id`` are each refused, so no
    partial projection is ever published over state that cannot be read.
    """
    if data is None:
        return {}
    if not isinstance(data, Mapping):
        raise AppointmentsRefused(f"{where} must hold a JSON object")
    schema = data.get("schema")
    if schema != APPOINTMENT_SCHEMA_VERSION:
        raise AppointmentsRefused(
            f"{where} is not a schema {APPOINTMENT_SCHEMA_VERSION} document: "
            f"{redact(str(schema))}")
    section = data.get("appointments", {})
    if not isinstance(section, Mapping):
        raise AppointmentsRefused(f"{where}: 'appointments' must be an object")
    parsed: dict[str, dict[str, Any]] = {}
    for key, raw in section.items():
        if not isinstance(raw, Mapping):
            raise AppointmentsRefused(f"{where}: appointment {key!r} must be an object")
        missing = [name for name in _APPOINTMENT_REQUIRED if name not in raw]
        if missing:
            raise AppointmentsRefused(
                f"{where}: appointment {key!r} is missing " + ", ".join(missing))
        if str(raw["appointment_id"]) != str(key):
            raise AppointmentsRefused(
                f"{where}: appointment {key!r} disagrees with its own id "
                f"{raw['appointment_id']!r}")
        epoch = raw["expected_epoch"]
        if not isinstance(epoch, int) or isinstance(epoch, bool) or epoch < 0:
            raise AppointmentsRefused(
                f"{where}: appointment {redact(str(key))} has a non-integer expected_epoch")
        state = raw.get("state", STATE_PENDING)
        if state not in (STATE_PENDING, STATE_REDEEMED):
            raise AppointmentsRefused(
                f"{where}: appointment {redact(str(key))} is in an unknown state "
                f"{_status(state)}")
        for name in ("expires_at", "created_at"):
            _required_stamp(raw[name], where=f"{where}: appointment {key!r} {name}")
        if raw.get("redeemed_at") is not None:
            _required_stamp(raw["redeemed_at"], where=f"{where}: appointment {key!r} redeemed_at")
        parsed[str(key)] = dict(raw)
    return parsed


def parse_custody_document(data: Any, *, where: str) -> dict[str, dict[str, Any]]:
    """The custody section of ``hosts.json`` as ``{slot: {"epoch", "holder"}}``, or refuse.

    Epochs are the monotonic holder version, so an epoch that is not a
    non-negative integer is unreadable state rather than ``0``: guessing here
    would invent a holder version and silently grant or deny authority.
    """
    if data is None:
        return {}
    if not isinstance(data, Mapping):
        raise AppointmentsRefused(f"{where} must hold a JSON object")
    section = data.get(CUSTODY_KEY, {}) or {}
    if not isinstance(section, Mapping):
        raise AppointmentsRefused(f"{where}: {CUSTODY_KEY!r} must be an object")
    parsed: dict[str, dict[str, Any]] = {}
    for slot, entry in section.items():
        if not isinstance(entry, Mapping):
            raise AppointmentsRefused(f"{where}: custody {slot!r} must be an object")
        epoch = entry.get("epoch", 0)
        if not isinstance(epoch, int) or isinstance(epoch, bool) or epoch < 0:
            raise AppointmentsRefused(
                f"{where}: custody {slot!r} has a non-integer epoch {epoch!r}")
        holder = entry.get("holder")
        if holder is not None and not isinstance(holder, Mapping):
            raise AppointmentsRefused(f"{where}: custody {slot!r} holder must be an object")
        history = entry.get("history") or []
        if not isinstance(history, (list, tuple)):
            raise AppointmentsRefused(f"{where}: custody {slot!r} history must be a list")
        parsed[str(slot)] = {"epoch": epoch, "holder": dict(holder) if holder else None,
                             "history": [dict(item) for item in history
                                         if isinstance(item, Mapping)]}
    return parsed


# --------------------------------------------------------------------------- #
# workspace records
# --------------------------------------------------------------------------- #
def parse_record(text: str) -> dict[str, str]:
    """One workspace record's own ``**Field:**`` lines, normalised.

    ``**First status:**`` becomes ``first_status``; a field declared twice keeps
    its first value, because a record that says one thing twice has not said
    which one it means.
    """
    fields: dict[str, str] = {}
    for line in (text or "").splitlines():
        match = _RECORD_LINE.match(line)
        if match is None:
            continue
        name = re.sub(r"[^a-z0-9]+", "_", match.group("name").strip().lower()).strip("_")
        value = (match.group("value") or "").strip()
        if name and value:
            fields.setdefault(name, value)
    return fields


def _record_path(workspace: Path, kind: str, name: str) -> Path | None:
    for root in RECORD_DIRS.get(kind, ()):
        candidate = workspace / root / name / "plan.md"
        if candidate.is_file():
            return candidate
    return None


def _record_facts(workspace: Path | None, kind: str | None, name: str | None) -> dict[str, str]:
    """The record's facts for one scope, or ``{}`` when there is no record here."""
    if workspace is None or not kind or not name:
        return {}
    path = _record_path(workspace, kind, name)
    if path is None:
        return {}
    try:
        return parse_record(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise AppointmentsRefused(f"cannot read the record {path}: {exc}") from exc


def _lookup(mapping: Mapping[str, Any] | None, keys: Iterable[str | None]) -> Mapping[str, Any]:
    """The first injected fact set matching one of ``keys``, or ``{}``."""
    if not mapping:
        return {}
    for key in keys:
        if key is None:
            continue
        found = mapping.get(key)
        if isinstance(found, Mapping):
            return found
    return {}


def _project_view(record: Mapping[str, Any]) -> dict[str, Any]:
    """The pre-appointment facts one row carries: owner, pending PR and run state."""
    pending = record.get("pending_pr")
    return {
        "owner": record.get("owner") or UNKNOWN,
        "pending_pr": pending if isinstance(pending, str) and _BOARD.match(pending) else None,
        "run_state": record.get("run_state") or record.get("status") or UNKNOWN,
    }


# --------------------------------------------------------------------------- #
# the join
# --------------------------------------------------------------------------- #
def _appointment_view(record: Mapping[str, Any], *, where: str) -> dict[str, Any]:
    """One appointment record as the projection publishes it, or refuse.

    The view is an allow-list: a field this module does not name is never
    published, so a forward-compatible extra in the document cannot leak a raw
    prompt, a transcript or a binding into a shared read.
    """
    identity = record["appointment_id"]
    allocation = record.get("allocation")
    return {
        "appointment_id": identity,
        "schema": record.get("schema"),
        "role": record["role"],
        "target": record["target"],
        "state": record.get("state", STATE_PENDING),
        "expected_epoch": record["expected_epoch"],
        "created_at": _required_stamp(record["created_at"], where=f"{where} created_at"),
        "expires_at": _required_stamp(record["expires_at"], where=f"{where} expires_at"),
        "redeemed_at": _normalise_stamp(record.get("redeemed_at")),
        # Restricted identifiers (RS1.6): an immutable claimant and receipt are
        # referenced by digest, never copied into a payload other surfaces read.
        "authorized_claimant": _opaque("claimant", record.get("authorized_claimant")),
        "claim_receipt_id": _opaque("receipt", record.get("claim_receipt_id")),
        "backend": _status(record.get("backend")),
        "brief_sha256": record.get("brief_sha256"),
        "release": record.get("release"),
        "lane": record.get("lane"),
        # Opaque: the frozen decision is referenced by digest, never copied.
        "allocation": ({"state": "frozen",
                        "reference": opaque_reference("alloc", json.dumps(allocation, sort_keys=True))}
                       if allocation is not None else None),
    }


def _permission(appointment: Mapping[str, Any] | None, holder: Mapping[str, Any] | None,
                generation: int | None, *, now: datetime) -> dict[str, Any]:
    """Whether this appointment may act *now*, with the reason when it may not.

    The rules are the launcher's own (:func:`otto.runtime.launch._launch_authority`):
    a pending appointment is fenced by the custody epoch it observed; a redeemed
    holder is fenced by custody (its appointment, its receipt and the successor's
    epoch), never by the clock -- a redemption window closing does not invent a
    holder and never licenses a second one.
    """
    if appointment is None:
        # Local custody evidence is not permission, and a surviving holder is not
        # a vacancy: never recommend a fresh launch over it (RS1.2).
        if holder is not None:
            return {"allowed": False, "reason": "custody_only",
                    "next_action": "custody survives with no appointment; reconcile the "
                                   "current holder before acting or launching"}
        return {"allowed": False, "reason": "no_appointment",
                "next_action": "bind the declared role and launch it, or read "
                               "the record's blocker"}
    expected = int(appointment["expected_epoch"])
    # A slot with no custody entry is at epoch 0 -- the launcher's own default.
    current = 0 if generation is None else int(generation)
    generation = current
    if appointment["state"] == STATE_PENDING:
        if parse_stamp(appointment["expires_at"]) <= now:
            # An expired grant is not a licence to relaunch while a holder
            # survives (RS1.2).
            if holder is not None:
                return {"allowed": False, "reason": "expired_with_holder",
                        "next_action": "the grant expired while a holder survives; "
                                       "reconcile the current holder, do not relaunch"}
            return {"allowed": False, "reason": "appointment_expired",
                    "next_action": "launch a new appointment for this slot"}
        if current != expected:
            return {"allowed": False, "reason": "stale_epoch",
                    "next_action": "a newer holder exists; read the current holder and re-launch"}
        return {"allowed": False, "reason": "unredeemed",
                "next_action": f"otto claim --appointment {appointment['appointment_id']}"}
    if holder is None:
        return {"allowed": False, "reason": "superseded",
                "next_action": "custody holds no holder; reconcile before acting"}
    if holder.get("appointment_id") != appointment["appointment_id"]:
        return {"allowed": False, "reason": "superseded",
                "next_action": "a newer holder exists; read the current holder and reconcile"}
    # A missing receipt on either side must never compare equal to a missing one
    # on the other (RS1.2): no receipt is not a matching receipt.  The comparison
    # is on the published identity, so it holds whether the caller handed us the
    # raw record or its already-opaque view (RS1.6).
    mine, theirs = appointment.get("claim_receipt_id"), _opaque("receipt", holder.get("receipt_id"))
    if not mine or not theirs:
        return {"allowed": False, "reason": "receipt_missing",
                "next_action": "the appointment or the holder carries no receipt id; "
                               "reconcile by operation id"}
    if str(theirs) != str(mine):
        return {"allowed": False, "reason": "receipt_mismatch",
                "next_action": "the holder's receipt is not this appointment's; reconcile by operation id"}
    if current != expected + 1:
        return {"allowed": False, "reason": "stale_epoch",
                "next_action": "the custody generation moved past this holder; read the current holder"}
    return {"allowed": True, "reason": "ok", "next_action": "continue the assignment"}


def _machine_identity(machine: Mapping[str, Any]) -> tuple[str, str, str]:
    """One machine's verified identity: workspace, canonical role and target.

    An empty role matches nothing -- the old ``in ("", role)`` wildcard could
    attribute a different role's machine to this slot (RS1.5).
    """
    return (str(machine.get("workspace") or ""),
            canonical_role(str(machine.get("role") or "")),
            str(machine.get("target") or ""))


def _row_identity(row: Mapping[str, Any]) -> tuple[str, str, str]:
    """The same triple, read off one projection row's assignment."""
    assignment = row.get("assignment") or {}
    return (str(assignment.get("workspace") or ""),
            canonical_role(str(assignment.get("role") or "")),
            str(assignment.get("scope") or ""))


def _identity_value(name: str, value: Any) -> str | None:
    """One identity field in the single form both sides compare, or ``None``.

    There is one form, so the join, the row and the payload can never disagree:
    an ``operation`` and an ``attempt`` compare as the opaque reference the
    projection publishes for a restricted identifier, an ``allocation`` compares
    as the digest reference it publishes for a frozen decision, and a
    ``generation`` compares as its own count.  The normalization is idempotent,
    so a value read back out of a published payload compares like the value it
    was built from.
    """
    if value is None or value == "" or value == {} or value == () or value == []:
        return None
    if name == "allocation" and isinstance(value, (Mapping, list, tuple)):
        return opaque_reference("alloc", json.dumps(value, sort_keys=True, default=str))
    if isinstance(value, (Mapping, list, tuple)):
        return json.dumps(value, sort_keys=True, default=str)
    text = value if isinstance(value, str) else str(value)
    if name in ("operation", "attempt") and not _REFERENCE.match(text):
        return opaque_reference(name, text)
    return text


def _claim(values: Mapping[str, Any]) -> dict[str, str | None]:
    """One side's identity claim: every field it names, in comparable form."""
    return {name: _identity_value(name, values.get(name)) for name in IDENTITY_FIELDS}


def _claim_conflicts(claim: Mapping[str, Any], machine: Mapping[str, Any]) -> bool:
    """True when both sides name one identity field with different values.

    A field only one side names is not a conflict: an observation contract that
    carries no identity still joins by its triple, and so does a row whose record
    declares none.  Two sides that *do* name one field differently are different
    machines -- the resource is not this row's, and it stays visible as
    provider-only evidence instead of being attributed to a plausible-looking
    slot (RS1.5).
    """
    for name in IDENTITY_FIELDS:
        mine = claim.get(name)
        theirs = _identity_value(name, machine.get(name))
        if mine is not None and theirs is not None and str(mine) != theirs:
            return True
    return False


def _identity_view(claim: Mapping[str, Any]) -> dict[str, Any]:
    """The published identity: the claim itself, with a count rendered as a count.

    Every restricted value is already an opaque reference (RS1.6), so the
    published identity is exactly what the join compares -- a reader can check
    the attribution by eye instead of trusting it.
    """
    view: dict[str, Any] = {}
    for name in IDENTITY_FIELDS:
        value = claim.get(name)
        if value is None:
            view[name] = None
        elif name == "generation" and str(value).isdigit():
            view[name] = int(value)
        else:
            view[name] = value
    return view


def _machine_of(machines: Sequence[Mapping[str, Any]], *, workspace: str | None,
                role: str | None, target: str | None,
                claim: Mapping[str, Any] | None = None
                ) -> tuple[Mapping[str, Any] | None, str | None]:
    """``(machine, ambiguity)`` for one slot: exactly one match, or nothing.

    A machine matches when its triple is the slot's **and** no identity field both
    it and the row name disagrees.  Two machines matching one slot is ambiguous
    ownership, not a winner: the row attributes neither, and both stay visible
    (RS1.5).
    """
    wanted = (str(workspace or ""), canonical_role(str(role or "")), str(target or ""))
    claim = claim or {}
    matches = [machine for machine in machines
               if _machine_identity(machine) == wanted and not _claim_conflicts(claim, machine)]
    if not matches:
        return None, None
    if len(matches) > 1:
        return None, "ambiguous"
    return matches[0], None


def _provider_only(observations: Mapping[str, Any],
                   rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Machines no row accounts for, published only from a *complete* listing.

    An incomplete listing is a set that cannot be trusted, so it publishes no
    machine rows at all -- the rows of a partial scan would read as a census.  The
    reason travels in ``inventory`` instead.

    Attribution is on the exact claimed identity, and only when exactly one row
    *and* exactly one machine claim it: a machine that matches two rows, a slot
    two machines match, or a machine whose own identity its row contradicts is
    ambiguous evidence -- none of them is silently given to the first match, and
    every one of them stays visible (RS1.5).
    """
    if observations.get("state") != "known":
        return []
    machines = [dict(machine) for machine in observations.get("machines") or []]
    claims = [(row, _row_identity(row), _row_claim(row)) for row in rows]

    def matched(row_claim: tuple[Any, tuple[str, str, str], Mapping[str, Any]],
                machine: Mapping[str, Any]) -> bool:
        return (_machine_identity(machine) == row_claim[1]
                and not _claim_conflicts(row_claim[2], machine))

    views: list[dict[str, Any]] = []
    for machine in machines:
        owners = [row_claim for row_claim in claims if matched(row_claim, machine)]
        if len(owners) == 1 and sum(1 for other in machines if matched(owners[0], other)) == 1:
            # Exactly one row claims this machine, and this is its only machine.
            continue
        views.append(_machine_view(machine))
    return views


def _row_claim(row: Mapping[str, Any]) -> Mapping[str, Any]:
    """The identity one *published* row names, in the join's own form.

    The published identity is the comparable claim itself, so this read-back is
    exactly what the reverse join compares -- there is no second spelling to drift
    out of step with it (RS1.5).
    """
    return row.get("identity") or {}


def _machine_view(machine: Mapping[str, Any]) -> dict[str, Any]:
    """One observed machine with an opaque reference in place of its identity."""
    job = machine.get("job")
    state = _status(machine.get("state"))
    cleanup = _cleanup_for(job=job, state=state)
    return {
        "reference": opaque_reference("host", machine.get("machine") or ""),
        "state": state,
        "workspace": machine.get("workspace") or UNKNOWN,
        "role": machine.get("role") or UNKNOWN,
        "scope": machine.get("target") or UNKNOWN,
        "job": _status(job) if job is not None else UNKNOWN,
        "wake": _normalise_stamp(machine.get("wake")),
        # The identity the observation named travels with the machine, opaquely,
        # and so does RT-2's own word for how the resource was resolved (RS1.5).
        "identity": _identity_view(_claim(machine)),
        "disposition": _status(machine.get("disposition")) if machine.get("disposition") else UNKNOWN,
        "cleanup": cleanup,
        "reason": cleanup.get("reason"),
        "next_action": cleanup["next_action"] or "no action required",
    }


def _cleanup_block(host: Mapping[str, Any], record: Mapping[str, Any]) -> dict[str, Any]:
    """What is owed for the host: observed evidence first, the record's word second.

    A completed job on a host that is still running is the one case that must
    never be silent, so an observation that says ``pending`` always wins.  When
    it does not, the record's own declared cleanup state is reported; when there
    is neither, the observation's own reading (``none``, ``released`` or
    ``unknown``) stands.
    """
    observed = dict(host["cleanup"])
    if observed["state"] == "pending":
        return observed
    declared = _fact(record, "cleanup")
    if declared["state"] != ABSENT:
        return {"state": declared["state"], "reason": declared["reason"], "next_action": ""}
    return observed


def _cleanup_for(*, job: Any, state: str) -> dict[str, str]:
    """Whether a host is waiting to be returned, and on what evidence.

    A finished job on a host that is still running is the one case that must
    never be silent: the work is done, the machine is not, and the operator owes
    a readback (AP-6).  A host no longer running needs nothing from a reader.
    """
    if state in ("terminated", "gone"):
        return {"state": "released", "reason": f"the host is {state}",
                "next_action": ""}
    if state == "stopped":
        # Stopping retains storage and is not an allocation-release receipt
        # (RS1.5): the reader must not call it released.
        return {"state": "pending",
                "reason": "the host is stopped and its storage is retained",
                "next_action": "confirm the allocation's disposal policy before "
                               "releasing or terminating the host (AP-6)"}
    if _status(job) == "complete":
        return {"state": "pending",
                "reason": "the job is complete and the host is still running",
                "next_action": "read the host back and dispose of it (AP-6) after "
                               "confirming its policy"}
    return {"state": "none", "reason": None, "next_action": ""}


def _fact(record: Mapping[str, Any], name: str, *, reference: str | None = None,
          reasons: tuple[str, str] = ("", "")) -> dict[str, Any]:
    """One record-declared fact as ``{state, reference, reason}``.

    The record's own word is the state (``held``, ``active``, ``1``): the
    workspace record is the authority for these facts, and this projection does
    not re-spell its vocabulary.  ``absent`` and ``unknown`` are kept apart -- a
    record was read and says nothing (``absent``: record it) versus no record was
    read at all (``unknown``: look) -- because those lead to different actions.
    """
    value = record.get(name)
    if value:
        field = reference or f"{name}_reference"
        return {"state": _status(value),
                "reference": _evidence_reference(field, record.get(field)),
                "reason": None}
    wording = name.replace("_", " ")
    if record:
        return {"state": ABSENT, "reference": None,
                "reason": reasons[0] or f"the record declares no {wording}"}
    return {"state": UNKNOWN, "reference": None, "reason": reasons[1] or (
        f"no record was read for this scope, so its {wording} is unknown")}


def _evidence_reference(name: str, value: Any) -> str | None:
    """One record-declared evidence reference, safe to publish (RS1.6).

    A board or pull-request reference is a public fact and stays readable; any
    other evidence value (a session handle, a machine identity, a free-form
    token) is published only as an opaque reference.
    """
    if value in (None, ""):
        return None
    text = str(value)
    if _BOARD.match(text):
        return text
    return opaque_reference(f"ref-{name}", text)


def _wake_block(record: Mapping[str, Any]) -> dict[str, Any]:
    """The next wake: a time when the record names one, else absent or unknown."""
    value = record.get("wake")
    at = _normalise_stamp(value)
    block = _fact(record, "wake")
    if at is not None:
        return {"state": "scheduled", "at": at, "reference": at, "reason": None}
    block["at"] = None
    if value and at is None:
        # Never echo the unreadable value: it can be a credential or an identity.
        block["reason"] = "the record's wake is not a readable timestamp"
    return block


def _row(*, slot: str, appointment_id: str | None, appointment: Mapping[str, Any] | None,
         custody: Mapping[str, Any] | None, record: Mapping[str, Any],
         observations: Mapping[str, Any], now: datetime,
         declared: bool = False) -> dict[str, Any]:
    """One row: the assignment, custody, session, host, attempt and the rest."""
    generation = int(custody["epoch"]) if custody else None
    # A custody entry with an epoch and no holder is readable state, not a crash:
    # the holder version moved and nobody has been installed at it (RS1.2).
    holder = custody.get("holder") if custody else None
    role = (appointment or {}).get("role") or record.get("role")
    target = (appointment or {}).get("target") or record.get("scope_name")
    workspace = record.get("workspace") or (slot.split("::", 1)[0] if slot else None)
    scope_kind = record.get("scope_kind")
    state = appointment["state"] if appointment else "vacant"
    permission = _permission(appointment, holder, generation, now=now)
    machines = list(observations.get("machines") or [])
    inventory_unknown = observations.get("state") != "known"
    # The identity this row can prove for its own machine: the frozen allocation
    # decision the appointment carries, plus the operation, attempt and generation
    # its record declares.  A field the record does not name is not a claim and
    # never a wildcard (RS1.5) -- and the row's *custody* generation is not one of
    # these: it counts holders, while a resource's generation counts launches, so
    # comparing the two fences would refuse a legitimate machine.
    claim = _claim({
        "allocation": ((appointment or {}).get("allocation") or {}).get("reference"),
        "operation": record.get("operation"),
        "attempt": record.get("attempt"),
        "generation": record.get("generation"),
    })
    machine, ambiguity = (None, None) if inventory_unknown else _machine_of(
        machines, workspace=workspace, role=role, target=target, claim=claim)
    host = _host_block(machine, inventory_unknown=inventory_unknown,
                       reason=observations.get("reason"), ambiguity=ambiguity)
    wake = _wake_block(record)
    cleanup = _cleanup_block(host, record)
    row = {
        "slot": slot,
        "appointment_id": appointment_id,
        "operation_id": appointment_id,
        "appointment": appointment,
        "assignment": {
            "workspace": workspace or UNKNOWN,
            "role": canonical_role(role) if role else UNKNOWN,
            "scope": target or UNKNOWN,
            # The declared scope kind travels with the row, so a project and a
            # lane of one name are never conflated (RS1.1).
            "scope_kind": scope_kind or None,
            "revision": record.get("revision") or None,
            # A restricted identifier: referenced, never copied (RS1.6).
            "binding": _opaque("binding", record.get("binding")),
        },
        "custody": ({"generation": generation,
                     "claimant": _opaque("claimant", holder.get("claimant")) if holder else None,
                     "receipt": _opaque("receipt", holder.get("receipt_id")) if holder else None,
                     "claimed_at": _normalise_stamp(holder.get("claimed_at")) if holder else None}
                    if custody else None),
        "session": _fact(record, "session"),
        "host": host,
        "attempt": _fact(record, "attempt"),
        "identity": _identity_view(claim),
        "permission": permission,
        "first_status": {**_fact(record, "first_status"),
                         "at": _normalise_stamp(record.get("first_status_at"))},
        "board": _fact(record, "board_delivery", reference="board", reasons=(
            "the record declares no board delivery",
            "no record was read for this scope, so its board delivery is unknown")),
        "lease": _fact(record, "lease"),
        "next_wake": wake,
        "cleanup": cleanup,
        "project": _project_view(record),
        "state": state,
        "reason": None,
        "blocker": None,
        "next_action": permission["next_action"],
    }
    if appointment is None:
        # Four distinguishable absences, so a reader never mistakes a surviving
        # holder or a bound scope for an unbound declaration (RS1.1).
        if declared and record.get("binding"):
            row["reason"] = "bound-unappointed"
            row["blocker"] = ("a binding holds this declared scope and no appointment "
                              "exists for " + slot)
        elif declared:
            row["reason"] = "declared-unbound"
            row["blocker"] = ("the role is declared for this scope and no binding holds it: "
                              "no appointment exists for " + slot)
        elif custody is not None:
            row["reason"] = "custody-only"
            row["blocker"] = ("custody evidence survives with no appointment or declaration: "
                              "reconcile before acting")
            row["next_action"] = ("reconcile the surviving custody for " + slot +
                                  " before launching anything")
        else:
            row["reason"] = "vacant"
            row["blocker"] = "nothing is declared or appointed for " + slot
        if declared:
            row["next_action"] = ("bind the declared role to this scope, or launch it "
                                  "(otto launch --role <role> --target <scope>)")
    elif permission["allowed"]:
        row["reason"] = "holding"
    else:
        row["reason"] = permission["reason"]
    if cleanup["state"] == "pending":
        row["reason"] = "cleanup-pending"
        row["next_action"] = cleanup["next_action"]
    return row


def _host_block(machine: Mapping[str, Any] | None, *, inventory_unknown: bool,
                reason: str | None, ambiguity: str | None = None) -> dict[str, Any]:
    """The host of one slot: an observed machine, or the reason there is none.

    Absence from an incomplete listing proves nothing, so it is ``unknown`` with
    the inventory's own reason -- never ``absent``.  Two machines for one slot is
    ``ambiguous``: no host is attributed and the next action is reconciliation
    (RS1.5).
    """
    if inventory_unknown:
        return {"state": UNKNOWN, "reference": None, "identity": None,
                "reason": reason or "the host source could not be read",
                "cleanup": {"state": UNKNOWN, "reason": reason, "next_action": ""},
                "next_action": "read the host inventory before acting"}
    if ambiguity == "ambiguous":
        return {"state": "ambiguous", "reference": None, "identity": None,
                "reason": "more than one machine matches this slot",
                "cleanup": {"state": "pending",
                            "reason": "more than one machine matches this slot",
                            "next_action": "reconcile which machine holds this allocation"},
                "next_action": "reconcile the allocation identity before acting"}
    if machine is None:
        return {"state": ABSENT, "reference": None, "identity": None,
                "reason": "no machine is attributable to this slot",
                "cleanup": {"state": "none", "reason": None, "next_action": ""},
                "next_action": "no host is running for this slot"}
    view = _machine_view(machine)
    return {"state": view["state"], "reference": view["reference"],
            "identity": view["identity"], "reason": view["cleanup"]["reason"],
            "cleanup": view["cleanup"], "next_action": view["next_action"]}


def _slot_of(record: Mapping[str, Any]) -> str:
    """The opaque slot one appointment record belongs to, or a typed refusal.

    A stored slot that disagrees with the record's own workspace, role and target
    is inconsistent state: it is rejected rather than trusted, because trusting it
    would let one document claim two identities (RS1.1).
    """
    computed = slot_key(record["workspace"], record["role"], record["target"])
    stored = record.get("slot")
    if stored not in (None, "") and str(stored) != computed:
        raise AppointmentsRefused(
            "an appointment record carries a slot that disagrees with its own "
            "workspace, role and target")
    return computed


def _facts(state_dir: Path | None, workspace: Path | None, *, extra_references: Sequence[str] = (),
           records: Mapping[str, Any] | None = None,
           observations: HostObservations | None = None,
           transport: HostObservations | None = None, live: bool = False) -> dict[str, Any]:
    """Read every source exactly once and return the join inputs (nothing is written).

    ``transport`` is the composition root's read-only inventory adapter (or an
    injected observation source of the same shape), and it is reached on exactly
    one branch: a caller that both injects one and asks for ``live`` observation.
    Every other path -- the offline default included -- makes zero provider calls.
    """
    appointments = parse_appointments_document(
        _read_document(state_dir / APPOINTMENTS_FILE, where=APPOINTMENTS_FILE)
        if state_dir is not None else None, where=APPOINTMENTS_FILE)
    custody = parse_custody_document(
        _read_document(state_dir / "custody" / "hosts.json", where="custody/hosts.json")
        if state_dir is not None else None, where="custody/hosts.json")
    source = _observation_source(observations, transport, live)
    references = [_slot_of(record) for record in appointments.values()] + \
        [str(item) for item in extra_references]
    observed = dict(source.observe(references))
    return {"appointments": appointments, "custody": custody, "references": references,
            "records": records or {}, "observations": observed,
            "state_dir": state_dir, "workspace": workspace}


def _observation_source(observations: HostObservations | None,
                         transport: HostObservations | None,
                         live: bool) -> HostObservations:
    """The one place a host-fact source is chosen (RS1.4).

    The rule is one sentence: a source that would reach a provider if it were
    called is called **only** when the caller asked for live observation.  So an
    offline read makes zero provider calls even when a live-capable adapter is
    handed to it, and ``--live`` with no configured adapter reports an explicit
    ``unknown`` instead of speaking as offline success.
    """
    if live:
        if transport is not None:
            # The configured adapter already speaks the observation seam: it is
            # RT-2's listing, reconciled, not a protocol this module invents.
            return transport
        if observations is not None:
            return observations
        return NoObservations(
            "live observation was requested and no read-only inventory adapter "
            "is configured for this workspace")
    if observations is not None and not getattr(observations, "live_capable", False):
        return observations
    return NoObservations()


def _declared_parts(reference: str, *, where: str = "") -> tuple[str, str, str]:
    """``role@kind:name`` as ``(role, kind, name)``, or a typed refusal.

    A reference this projection cannot read is refused by name: guessing which
    role a caller meant would publish a row for a slot nobody asked about.
    """
    match = _DECLARED.match(reference or "")
    if match is None:
        raise AppointmentsRefused(
            f"{reference!r}{where} is not a declared role reference "
            "(expected role@kind:name, e.g. manager@project:role-appointments)")
    return match.group("role"), match.group("kind"), match.group("name")


def _slot_parts(slot: str) -> tuple[str, str, str]:
    """``(workspace, role, scope)`` out of one ``workspace::role::scope`` slot, or refuse."""
    parts = str(slot).split("::")
    if len(parts) != 3 or not all(parts):
        raise AppointmentsRefused(
            f"{slot!r} is not a slot (expected workspace::role::scope)")
    return parts[0], parts[1], parts[2]


def _declared_slot(name: str, reference: str) -> tuple[str, str, str, str]:
    """``(slot, role, kind, scope_name)`` for one declared reference, or refuse.

    The slot is the workspace, canonical role and the **bare** scope name -- the
    same identity a launch records -- so a declared role and a launched one join
    on one slot.  The scope *kind* is not part of it: it only tells the
    projection which record directory to look in.
    """
    role, kind, scope_name = _declared_parts(reference)
    return slot_key(name, role, scope_name), role, kind, scope_name


def _reference_parts(reference: str) -> tuple[str, str, str] | None:
    """``(role, kind, scope_name)`` for a declared reference, or ``None``."""
    match = _DECLARED.match(reference or "")
    if match is None:
        return None
    return match.group("role"), match.group("kind"), match.group("name")


def _record_for(name: str | None, workspace: Path | None, facts: Mapping[str, Any],
                *, role: str | None = None, kind: str | None = None,
                slot: str | None = None) -> dict[str, Any]:
    """One record: the injected facts when a caller supplied them, else the file.

    An injected record wins over the file, because the caller that injected it
    read it at a moment it can name; the file is the fallback for a reader with
    nothing fresher.
    """
    keys = (slot, f"{role}@{kind}:{name}" if role and kind and name else None,
            f"{kind}:{name}" if kind and name else None, name)
    injected = _lookup(facts["records"], keys)
    if injected:
        return dict(injected)
    return _record_facts(workspace, kind, name)


# --------------------------------------------------------------------------- #
# the projection
# --------------------------------------------------------------------------- #
def _payload(kind: str, *, now: datetime, **rest: Any) -> dict[str, Any]:
    payload = {"schema": SCHEMA, "version": VERSION, "kind": kind,
               "generated_at": _stamp(now)}
    payload.update(rest)
    return redact(payload)


def _workspace_name(workspace: Path | None, explicit: str | None) -> str:
    if explicit:
        return explicit
    return workspace.name if workspace is not None else "local"


def _inventory_block(observations: Mapping[str, Any], *, live: bool) -> dict[str, Any]:
    """What the read concluded about the provider inventory, in one place.

    ``state`` is ``known`` or ``unknown``, ``coverage`` is RT-2's own verdict on
    the listing (``complete``/``incomplete``) and ``reason`` carries the gap when
    there is one -- so a reader of either payload sees the same answer to "can I
    treat an absent machine as absent?" (RS1.4).
    """
    return {"state": observations.get("state", UNKNOWN),
            "coverage": observations.get("coverage"),
            "pages": observations.get("pages", 0),
            "reason": observations.get("reason"),
            "live": bool(live)}


def list_appointments(*, state_dir: Any = None, workspace: Any = None,
                      workspace_name: str | None = None,
                      declared: Sequence[str] = (),
                      observations: HostObservations | None = None,
                      records: Mapping[str, Any] | None = None,
                      transport: HostObservations | None = None,
                      live: bool = False, now: Any = None) -> dict[str, Any]:
    """Every appointment this state directory knows, plus the declared slots.

    Reads only.  ``declared`` names the ``role@kind:name`` references a caller
    wants shown even when no appointment exists, so a declared but unbound role
    renders its blocker rather than an empty holder.  ``transport`` is the
    configured read-only inventory adapter and ``live`` is the only way it is
    ever reached; offline (the default) makes zero provider calls and reports
    every host fact as ``unknown``.
    """
    moment = _now(now)
    state = Path(state_dir).expanduser() if state_dir is not None else default_state_dir()
    root = Path(workspace).expanduser() if workspace is not None else None
    name = _workspace_name(root, workspace_name)
    declared_slots = [_declared_slot(name, reference) for reference in declared]
    facts = _facts(state, root, extra_references=[item[0] for item in declared_slots],
                   records=records, observations=observations, transport=transport, live=live)
    observations_facts = facts["observations"]

    rows: list[dict[str, Any]] = []
    for appointment_id, record in facts["appointments"].items():
        slot = _slot_of(record)
        record_facts = _record_for(record["target"], root, facts, role=record["role"],
                                   kind="project", slot=slot) or \
            _record_for(record["target"], root, facts, role=record["role"], kind="lane", slot=slot)
        rows.append(_row(slot=slot, appointment_id=appointment_id,
                         appointment=_appointment_view(record, where=f"appointment {appointment_id!r}"),
                         custody=facts["custody"].get(slot),
                         record={**record_facts, "workspace": record["workspace"]},
                         observations=observations_facts, now=moment))

    known_slots = {row["slot"] for row in rows}
    for slot, role, kind, scope_name in declared_slots:
        if slot in known_slots:
            continue
        record = _record_for(scope_name, root, facts, role=role, kind=kind, slot=slot)
        rows.append(_row(slot=slot, appointment_id=None, appointment=None,
                         custody=facts["custody"].get(slot),
                         record={**record, "workspace": name, "role": role,
                                 "scope_name": scope_name, "scope_kind": kind},
                         observations=observations_facts, now=moment, declared=True))
        known_slots.add(slot)

    # The union of custody and appointment evidence (RS1.2): a slot custody
    # still holds must never disappear from the ordinary listing just because its
    # appointment document is gone.
    for slot in facts["custody"]:
        if slot in known_slots:
            continue
        slot_workspace, slot_role, slot_scope = _slot_parts(slot)
        record = _record_for(slot_scope, root, facts, role=slot_role, kind="", slot=slot)
        rows.append(_row(slot=slot, appointment_id=None, appointment=None,
                         custody=facts["custody"].get(slot),
                         record={**record, "workspace": slot_workspace, "role": slot_role,
                                 "scope_name": slot_scope},
                         observations=observations_facts, now=moment))
        known_slots.add(slot)

    provider_only = _provider_only(observations_facts, rows)

    held = sum(1 for row in rows if row["permission"]["allowed"])
    if not rows:
        reason, next_action = "no_appointments", ("nothing is appointed here; launch a role "
                                                 "or declare one with otto role add")
    elif not held:
        reason, next_action = "no_permitted_holder", "read the rows' own next action"
    else:
        reason, next_action = None, "none"
    payload = _payload(
        "list", now=moment, count=len(rows), held=held, appointments=rows,
        machines=provider_only,
        inventory=_inventory_block(observations_facts, live=live),
        sources={"appointments": "present" if facts["appointments"] else ABSENT,
                 "custody": "present" if facts["custody"] else ABSENT,
                 "records": "present" if root is not None else UNKNOWN,
                 "state_dir": "present" if state.is_dir() else ABSENT},
        permitted=held, reason=reason, next_action=next_action)
    return payload


def inspect_appointment(reference: str, *, state_dir: Any = None, workspace: Any = None,
                        workspace_name: str | None = None,
                        declared: Sequence[str] = (),
                        observations: HostObservations | None = None,
                        records: Mapping[str, Any] | None = None,
                        transport: HostObservations | None = None,
                        live: bool = False, now: Any = None) -> dict[str, Any]:
    """One row, with its custody history and its siblings on the same slot.

    ``reference`` is an appointment id, a slot (``workspace::role::scope``) or a
    declared role reference (``role@kind:name``).  State that cannot be read is a
    typed refusal; a reference that names nothing at all is a typed refusal too,
    never an empty row an operator could mistake for a vacancy.
    """
    moment = _now(now)
    state = Path(state_dir).expanduser() if state_dir is not None else default_state_dir()
    root = Path(workspace).expanduser() if workspace is not None else None
    name = _workspace_name(root, workspace_name)
    declared_slots = [_declared_slot(name, item) for item in declared]
    facts = _facts(state, root, extra_references=[str(reference)] + [item[0] for item in declared_slots],
                   records=records, observations=observations, transport=transport, live=live)
    observations_facts = facts["observations"]

    appointment_id: str | None = str(reference)
    slot: str | None = None
    declared_reference: tuple[str, str, str] | None = None
    if appointment_id not in facts["appointments"]:
        appointment_id = None
        if "::" in str(reference):
            slot = str(reference)
        else:
            declared_reference = _reference_parts(str(reference))
            if declared_reference is None:
                raise AppointmentsRefused(
                    f"no appointment, slot or declared role matches {reference!r}")
            role, _kind, scope_name = declared_reference
            slot = slot_key(name, role, scope_name)

    siblings = [str(key) for key, record in facts["appointments"].items()
                if _slot_of(record) == slot] if slot else []
    if appointment_id is None and siblings:
        # The winner of the slot: the holder's appointment when there is one,
        # else the most recently created pending appointment.
        holder = (facts["custody"].get(slot) or {}).get("holder") or {}
        winner = next((key for key in siblings
                       if facts["appointments"][key].get("appointment_id") == holder.get("appointment_id")),
                      None)
        appointment_id = winner or max(
            siblings, key=lambda key: _normalise_stamp(facts["appointments"][key]["created_at"]) or "")

    if appointment_id is not None:
        raw = facts["appointments"][appointment_id]
        slot = str(raw.get("slot") or slot_key(raw["workspace"], raw["role"], raw["target"]))
        record = _record_for(raw["target"], root, facts, role=raw["role"], kind="project",
                             slot=slot) or _record_for(raw["target"], root, facts,
                                                       role=raw["role"], kind="lane", slot=slot)
        custody = facts["custody"].get(slot)
        history = [{"generation": item.get("epoch"),
                    "claimant": _opaque("claimant", item.get("claimant")),
                    "appointment_id": item.get("appointment_id"),
                    "receipt": _opaque("receipt", item.get("receipt_id")),
                    "claimed_at": _normalise_stamp(item.get("claimed_at"))}
                   for item in (custody or {}).get("history", [])]
        row = _row(slot=slot, appointment_id=appointment_id,
                   appointment=_appointment_view(raw, where=f"appointment {appointment_id!r}"),
                   custody=custody,
                   record={"workspace": raw["workspace"], **record},
                   observations=observations_facts, now=moment)
    else:
        parts = declared_reference
        if parts is None:
            # A bare slot: read the role and scope out of the slot itself.
            _workspace, role, scope_name = _slot_parts(str(reference))
            kind = ""
        else:
            role, kind, scope_name = parts
        found = _record_for(scope_name, root, facts, role=role, kind=kind, slot=slot)
        custody = facts["custody"].get(slot)
        if parts is None and not found and custody is None:
            # Nothing at all is known about this slot: refuse by name rather than
            # publishing a vacancy an operator could act on.
            raise AppointmentsRefused(
                f"no appointment, slot or declared role matches {reference!r}")
        history = []
        row = _row(slot=slot, appointment_id=None, appointment=None, custody=custody,
                   record={**found, "workspace": name, "role": role, "scope_name": scope_name,
                           "scope_kind": kind or None},
                   observations=observations_facts, now=moment, declared=parts is not None)

    return _payload("inspect", now=moment, reference=str(reference), row=row,
                    history=history, siblings=[key for key in siblings if key != appointment_id],
                    machines=_provider_only(observations_facts, [row]),
                    inventory=_inventory_block(observations_facts, live=live),
                    reason=row["reason"], next_action=row["next_action"])


# --------------------------------------------------------------------------- #
# rendering
# --------------------------------------------------------------------------- #
def _line(label: str, value: Any) -> str:
    """One labelled line of a human rendering; an empty fact reads ``unknown``."""
    return f"  {label}: {value if value not in (None, '') else UNKNOWN}"


def _row_lines(row: Mapping[str, Any]) -> list[str]:
    lines = [f"  {row['slot']}"]
    appointment = row.get("appointment")
    if appointment is None:
        lines.append(f"    appointment: none ({row['reason']})")
        project = row.get("project") or {}
        lines.append(_line("project", f"owner={project.get('owner')} "
                                      f"run={project.get('run_state')} "
                                      f"pending PR={project.get('pending_pr') or 'none'}"))
        lines.append(_line("blocker", row.get("blocker")))
    else:
        lines.append(f"    appointment {appointment['appointment_id']}  state {appointment['state']}"
                     f"  expected epoch {appointment['expected_epoch']}"
                     f"  expires {appointment['expires_at']}")
    assignment = row.get("assignment") or {}
    lines.append(_line("assignment", f"{assignment.get('role')}@{assignment.get('scope')}"
                                     f" (revision {assignment.get('revision') or UNKNOWN})"))
    custody = row.get("custody") or {}
    lines.append(_line("custody", f"generation {custody.get('generation', UNKNOWN)} held by "
                                  f"{custody.get('claimant') or 'nobody'}"
                                  f" receipt {custody.get('receipt') or 'none'}"))
    permission = row.get("permission") or {}
    lines.append(_line("permission", f"{'yes' if permission.get('allowed') else 'no'}"
                                     f" ({permission.get('reason')})"))
    lines.append(_line("session", f"{row['session']['state']}"
                                  f" {row['session'].get('reference') or ''}".rstrip()))
    lines.append(_line("host", f"{row['host']['state']}"
                               f" {row['host'].get('reference') or ''}"
                               f" {row['host'].get('reason') or ''}".rstrip()))
    lines.append(_line("attempt", f"{row['attempt']['state']}"
                                  f" {row['attempt'].get('reference') or ''}".rstrip()))
    status = row.get("first_status") or {}
    lines.append(_line("first STATUS", f"{status.get('state')}"
                                       f" at {status.get('at') or 'n/a'}"
                                       f" {status.get('reference') or ''}".rstrip()))
    board = row.get("board") or {}
    lines.append(_line("board", f"delivery={board.get('state')}"
                                f" reference={board.get('reference') or 'none'}"))
    lease = row.get("lease") or {}
    lines.append(_line("lease", f"{lease.get('state')} {lease.get('reference') or ''}".rstrip()))
    wake = row.get("next_wake") or {}
    lines.append(_line("next wake", f"{wake.get('state')} at {wake.get('at') or 'n/a'}"
                                    f" {wake.get('reason') or ''}".rstrip()))
    cleanup = row.get("cleanup") or {}
    lines.append(_line("cleanup", f"{cleanup.get('state')}"
                                  f" {cleanup.get('reason') or ''}".rstrip()))
    lines.append(_line("next action", row.get("next_action")))
    return lines


def render_list(payload: Mapping[str, Any]) -> str:
    """One text rendering of a list payload: what an operator reads first."""
    lines = [(f"appointments: {payload.get('count', 0)} recorded, "
              f"{payload.get('held', 0)} permitted to act, "
              f"{len(payload.get('machines') or [])} machine(s) observed "
              f"(as of {payload.get('generated_at')})")]
    sources = payload.get("sources") or {}
    lines.append(f"  sources: appointments={sources.get('appointments')} "
                 f"custody={sources.get('custody')} records={sources.get('records')} "
                 f"inventory={payload.get('inventory', {}).get('state')}")
    for row in payload.get("appointments") or []:
        lines.extend(_row_lines(row))
    for machine in payload.get("machines") or []:
        lines.append(f"  {machine['reference']}  state={machine['state']} "
                     f"job={machine['job']}  disposition={machine['disposition']}  "
                     f"{machine['reason'] or ''}".rstrip())
        lines.append(_line("next action", machine["next_action"]))
    if payload.get("reason"):
        lines.append(_line("reason", payload["reason"]))
    lines.append(_line("next action", payload.get("next_action")))
    return "\n".join(lines) + "\n"


def render_inspect(payload: Mapping[str, Any]) -> str:
    """One text rendering of an inspect payload: one row and its history."""
    row = payload["row"]
    lines = [(f"appointment: {payload.get('reference')} "
              f"(as of {payload.get('generated_at')})")]
    lines.extend(_row_lines(row))
    lines.append(_line("revision", (row.get("assignment") or {}).get("revision")))
    for item in payload.get("history") or []:
        lines.append(f"  history: generation {item.get('generation')} "
                     f"{item.get('claimant') or 'nobody'} at {item.get('claimed_at') or 'n/a'}")
    for key in payload.get("siblings") or []:
        lines.append(f"  sibling appointment: {key}")
    for machine in payload.get("machines") or []:
        lines.append(f"  {machine['reference']}  state={machine['state']} "
                     f"job={machine['job']}  disposition={machine['disposition']}  "
                     f"{machine['reason'] or ''}".rstrip())
    lines.append(_line("next action", payload.get("next_action")))
    return "\n".join(lines) + "\n"


def appointments_json(payload: Mapping[str, Any]) -> str:
    """The exact JSON the CLI, Pulse and the directory read, deterministically ordered."""
    return json.dumps(payload, sort_keys=True, indent=2) + "\n"
