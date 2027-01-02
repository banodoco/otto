"""The bounded, non-secret ``tool_readiness`` wire contract.

A host being reachable, and a job launching with ``exit 0``, both say only that
something ran. Neither says the worker *tooling* on that host was usable: the
executable may be absent, the workspace root missing, the sender unconfigured or
the host pinned to a different revision than the one declared. This module is the
one home for that separate question, so the controller, the observation adapter
and Pulse all read one vocabulary:

``status``
    ``ready`` | ``failed`` | ``unknown``. An unrecognised status is ``unknown``;
    nothing here ever promotes a record to ``ready``.
``host`` / ``slot``
    The instance that reported and the slot or timestamp it reported for.
``declared_pin`` / ``observed_pin``
    The revision the fleet declared and the one the host actually has. A
    disagreement is a fault, not a pass.
``executable`` / ``workspace_root``
    Bounded paths, never secrets.
``sender_ready``
    ``True`` | ``False`` | ``None``. ``False`` is a fault on its own.
``fault``
    A bounded, non-secret code or reason, never stdout and never a token.
``otto_skills_revision`` / ``astrid_skills_revision``
    The checkout revision each skills sync last installed on the host (its stamp),
    which is not the checkout's HEAD when a sync was skipped. ``None`` = not stamped.
``omp_job_sha256``
    The SHA-256 of the worker-side ``omp-job`` the host holds. ``None`` = not present.
    These three are *evidence of what the wake ran on*: a value that is not a
    lowercase hex revision or digest is dropped to ``None``, never published, and
    none of them ever changes a record's status. Workers that predate them omit them.
``checked_at``
    An ISO-8601 UTC instant. A record older than the cadence, or from the
    future, is *stale* and therefore ``unknown``.

Two rules carry the whole point of the module:

* **Missing is never healthy.** :func:`classify` answers ``unknown`` for a
  missing, malformed, future or stale record — never ``ready``.
* **Only proof clears a failure.** :func:`merge` keeps a ``failed`` record
  (or ``sender_ready is False``) against any later record that is not itself a
  dated, fresh, strictly newer ready proof bound to the same host
  (:func:`recovers`), so a green launch, a reordered older record or another
  host's health cannot wash a broken toolchain away.

It is a *leaf*: standard library only, importing nothing from the wider ``otto``
package, exactly like :mod:`otto.core.git_cas` beside it.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, fields
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable, Mapping

__all__ = [
    "FIELDS",
    "MAX_FAULT",
    "MAX_TEXT",
    "RUN_ON_FIELDS",
    "STATUSES",
    "TOOL_READINESS_MAX_AGE",
    "ToolReadiness",
    "classify",
    "digest",
    "fault_message",
    "fault_reason",
    "is_failed",
    "is_ready",
    "merge",
    "missing",
    "pin_conflict",
    "record",
    "recovers",
    "sanitize",
    "summarize",
]

STATUSES = ("ready", "failed", "unknown")
#: Every string in the contract is bounded to this many characters.
MAX_TEXT = 200
#: The generated fault sentence is bounded too, so one call site can print it.
MAX_FAULT = 200
#: A proof older than the slowest scheduled cadence no longer speaks for *now*.
TOOL_READINESS_MAX_AGE = timedelta(hours=1)
#: What the wake ran on: two skills revisions and the worker-side ``omp-job`` digest.
RUN_ON_FIELDS = ("otto_skills_revision", "astrid_skills_revision", "omp_job_sha256")
#: The wire contract, in order. Nothing outside this tuple is carried.
FIELDS = ("status", "host", "slot", "declared_pin", "observed_pin", "executable",
          "workspace_root", "sender_ready", "fault", "checked_at", *RUN_ON_FIELDS)

_PIN = re.compile(r"[0-9a-f]{40}")
#: A git revision (SHA-1 or SHA-256 object name) or a SHA-256 file digest.
_DIGEST = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
#: Anything that looks like a credential is dropped rather than published.
_SECRET = re.compile(
    r"(?:gh[pousr]_[A-Za-z0-9]{8,}|github_pat_[A-Za-z0-9_]{8,}|xox[abprs]-[A-Za-z0-9-]{8,}"
    r"|AKIA[0-9A-Z]{12,}|ASIA[0-9A-Z]{12,}|sk-[A-Za-z0-9_-]{16,}"
    r"|-----BEGIN [A-Z ]*PRIVATE KEY-----|eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.)")
_ISO = "%Y-%m-%dT%H:%M:%SZ"


def _text(value: Any, limit: int = MAX_TEXT) -> str | None:
    """A bounded, single-line, secret-free string, or ``None``."""
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text or _SECRET.search(text) or any(ord(character) < 32 for character in text):
        return None
    return text[:limit]


def _pin(value: Any) -> str | None:
    text = value.strip().lower() if isinstance(value, str) else ""
    return text if _PIN.fullmatch(text) else None


def digest(value: Any) -> str | None:
    """A lowercase 40- or 64-hex revision or digest, or ``None`` for anything else."""
    text = value.strip().lower() if isinstance(value, str) and len(value) <= 128 else ""
    return text if _DIGEST.fullmatch(text) else None


def _boolean(value: Any) -> bool | None:
    return value if isinstance(value, bool) else None


def _moment(value: Any) -> datetime | None:
    """A timezone-aware instant from a ``datetime`` or an ISO-8601 string."""
    if isinstance(value, str):
        text = value.strip()
        text = f"{text[:-1]}+00:00" if text.endswith("Z") else text
        try:
            value = datetime.fromisoformat(text)
        except ValueError:
            return None
    if not isinstance(value, datetime) or value.utcoffset() is None:
        return None
    return value.astimezone(timezone.utc)


def _stamp(value: Any) -> str | None:
    moment = _moment(value)
    return None if moment is None else moment.strftime(_ISO)


def record(*, status: Any = "unknown", host: Any = None, slot: Any = None,
           declared_pin: Any = None, observed_pin: Any = None, executable: Any = None,
           workspace_root: Any = None, sender_ready: Any = None, fault: Any = None,
           checked_at: Any = None, otto_skills_revision: Any = None,
           astrid_skills_revision: Any = None, omp_job_sha256: Any = None) -> dict[str, Any]:
    """The canonical bounded record. An unrecognised status reads ``unknown``."""
    clean = _text(status, 16)
    return {
        "status": clean if clean in STATUSES else "unknown",
        "host": _text(host),
        "slot": _text(slot),
        "declared_pin": _pin(declared_pin),
        "observed_pin": _pin(observed_pin),
        "executable": _text(executable),
        "workspace_root": _text(workspace_root),
        "sender_ready": _boolean(sender_ready),
        "fault": _text(fault),
        "checked_at": _stamp(checked_at),
        "otto_skills_revision": digest(otto_skills_revision),
        "astrid_skills_revision": digest(astrid_skills_revision),
        "omp_job_sha256": digest(omp_job_sha256),
    }


def sanitize(value: Any, *, host: Any = None, slot: Any = None,
             checked_at: Any = None) -> dict[str, Any]:
    """Bound and de-secret one record, keeping the caller's identity defaults.

    Never raises: unknown keys are dropped, an invalid field is bounded away, and
    an unrecognised ``status`` becomes ``unknown`` rather than ``ready``.
    """
    if isinstance(value, ToolReadiness):
        value = value.as_dict()
    source = value if isinstance(value, Mapping) else {}
    return record(
        status=source.get("status"),
        host=source.get("host") if source.get("host") is not None else host,
        slot=source.get("slot") if source.get("slot") is not None else slot,
        declared_pin=source.get("declared_pin"),
        observed_pin=source.get("observed_pin"),
        executable=source.get("executable"),
        workspace_root=source.get("workspace_root"),
        sender_ready=source.get("sender_ready"),
        fault=source.get("fault"),
        checked_at=source.get("checked_at") if source.get("checked_at") is not None else checked_at,
        otto_skills_revision=source.get("otto_skills_revision"),
        astrid_skills_revision=source.get("astrid_skills_revision"),
        omp_job_sha256=source.get("omp_job_sha256"))


def missing(*, host: Any = None, slot: Any = None, checked_at: Any = None,
            fault: str = "no_tool_readiness_reported") -> dict[str, Any]:
    """An explicit unknown: the caller had no readiness to report."""
    return record(status="unknown", host=host, slot=slot, checked_at=checked_at, fault=fault)


def pin_conflict(value: Any) -> bool:
    """A declared pin and an observed pin that disagree (one side unknown counts)."""
    clean = sanitize(value)
    return clean["declared_pin"] != clean["observed_pin"]


def is_ready(value: Any) -> bool:
    """``True`` only for a ready record with a ready sender and no pin conflict."""
    clean = sanitize(value)
    return (clean["status"] == "ready" and clean["sender_ready"] is not False
            and not pin_conflict(clean))


def is_failed(value: Any) -> bool:
    """``True`` for an explicit failure: ``failed``, ``sender_ready`` false, or a pin conflict."""
    clean = sanitize(value)
    return clean["status"] == "failed" or clean["sender_ready"] is False or pin_conflict(clean)


def fault_reason(value: Any) -> str:
    """The bounded code naming why a record is not ready."""
    clean = sanitize(value)
    if clean["declared_pin"] != clean["observed_pin"]:
        return "pin_mismatch"
    if clean["sender_ready"] is False:
        return clean["fault"] or "sender_not_ready"
    if clean["status"] == "failed":
        return clean["fault"] or "tool_readiness_failed"
    return clean["fault"] or "unknown_tool_readiness"


def fault_message(value: Any, *, host: Any = None) -> str | None:
    """One bounded, actionable sentence for a failed record, else ``None``."""
    clean = sanitize(value, host=host)
    if not is_failed(clean):
        return None
    where = clean["host"] or _text(host) or "an unnamed host"
    when = clean["checked_at"] or "an unknown time"
    return _text(f"worker tooling is not ready on {where}: {fault_reason(clean)} "
                 f"(checked {when})", MAX_FAULT)


def classify(value: Any, *, end: Any = None,
             max_age: timedelta = TOOL_READINESS_MAX_AGE) -> str:
    """``ready``, ``failed`` or ``unknown`` for one record at ``end``.

    A failure is never masked by age; a ready record that is stale, future-dated
    or undated is ``unknown``. ``end=None`` skips the age test entirely.
    """
    clean = sanitize(value)
    if is_failed(clean):
        return "failed"
    if not is_ready(clean):
        return "unknown"
    if end is None:
        return "ready"
    moment, at = _moment(clean["checked_at"]), _moment(end)
    if moment is None or at is None or moment > at or at - moment > max_age:
        return "unknown"
    return "ready"


def recovers(failure: Any, proof: Any, *, end: Any = None,
             max_age: timedelta = TOOL_READINESS_MAX_AGE) -> bool:
    """Whether ``proof`` may clear the held ``failure``.

    Only a *ready* record that is all of: dated (an undated record is never given
    a time on its way in), strictly newer than the failure it would clear (a
    reordered or replayed older proof proves nothing about *now*), fresh at
    ``end`` within ``max_age`` (``end=None`` skips only this age test) and bound
    to the same host as the failure (another host being ready says nothing about
    this one). A failure that never named its host is cleared by any named host.
    """
    held, new = sanitize(failure), sanitize(proof)
    stamp = _moment(new["checked_at"])
    if not is_ready(new) or stamp is None or new["host"] is None:
        return False
    if end is not None and classify(new, end=end, max_age=max_age) != "ready":
        return False
    if held["host"] is not None and new["host"] != held["host"]:
        return False
    since = _moment(held["checked_at"])
    return since is None or stamp > since


def _older(new: dict[str, Any], old: dict[str, Any]) -> bool:
    """Whether ``new`` is a record the held ``old`` already supersedes.

    A record dated strictly before the one held, or an undated one against a dated
    one, says nothing about *now*: a delayed failure must not displace a newer
    failure (nor the newer proof that cleared it), and an undated failure must not
    reopen the loophole that any dated ``ready`` clears a failure with no time.
    """
    held = _moment(old["checked_at"])
    if held is None:
        return False
    at = _moment(new["checked_at"])
    return at is None or at < held


def merge(previous: Any, incoming: Any, *, end: Any = None,
          max_age: timedelta = TOOL_READINESS_MAX_AGE) -> dict[str, Any] | None:
    """The record a later launch leaves behind.

    A failure already held survives anything that is not itself a *recovery*
    (see :func:`recovers`), so a green launch, an adoption poll that reports
    nothing, or an old, undated or other-host ``ready`` cannot clear it. Records
    held keep the newest ``checked_at``: a delayed, older record of any status
    (a failure from 11:30 arriving after one from 12:00) never replaces it.
    """
    new = None if incoming is None else sanitize(incoming)
    old = None if previous is None else sanitize(previous)
    if new is None:
        return old
    if old is not None and _older(new, old):
        return old
    if old is not None and is_failed(old) and not is_failed(new) \
            and not recovers(old, new, end=end, max_age=max_age):
        return old
    return new


def summarize(records: Mapping[str, Any] | Iterable[Any], *, end: Any = None,
              max_age: timedelta = TOOL_READINESS_MAX_AGE, limit: int = 20) -> dict[str, Any]:
    """One bounded adherence block: the worst status, and every actionable fault."""
    items = records.items() if isinstance(records, Mapping) else enumerate(records)
    states: list[str] = []
    faults: list[dict[str, Any]] = []
    for name, value in items:
        clean = sanitize(value)
        state = classify(clean, end=end, max_age=max_age)
        states.append(state)
        if state == "failed":
            faults.append({"schedule_id": _text(name, 128), "host": clean["host"], "slot": clean["slot"],
                           "fault": fault_reason(clean), "checked_at": clean["checked_at"]})
    overall = ("failed" if "failed" in states
               else "ready" if states and all(state == "ready" for state in states)
               else "unknown")
    return {"status": overall, "checked": len(states), "faults": faults[:limit]}


@dataclass(frozen=True)
class ToolReadiness:
    """The typed form of the same contract, for readers that want one.

    Its fields are already bounded, so ``__post_init__`` refuses anything that
    could not have come off the wire.
    """

    status: str = "unknown"
    host: str | None = None
    slot: str | None = None
    declared_pin: str | None = None
    observed_pin: str | None = None
    executable: str | None = None
    workspace_root: str | None = None
    sender_ready: bool | None = None
    fault: str | None = None
    checked_at: datetime | None = None
    otto_skills_revision: str | None = None
    astrid_skills_revision: str | None = None
    omp_job_sha256: str | None = None

    def __post_init__(self):
        if self.status not in STATUSES:
            raise ValueError("expected a ready, failed or unknown tool readiness")
        if self.checked_at is not None and self.checked_at.utcoffset() is None:
            raise ValueError("expected a timezone-aware readiness check time")
        for field in fields(self):
            value = getattr(self, field.name)
            if isinstance(value, str) and (len(value) > MAX_TEXT or not value
                                           or _SECRET.search(value)
                                           or any(ord(character) < 32 for character in value)):
                raise ValueError(f"expected a bounded, non-secret {field.name}")

    @classmethod
    def from_dict(cls, value: Any) -> "ToolReadiness":
        """Read one wire record, classifying anything unusable as ``unknown``."""
        clean = sanitize(value)
        return cls(
            status=clean["status"], host=clean["host"], slot=clean["slot"],
            declared_pin=clean["declared_pin"], observed_pin=clean["observed_pin"],
            executable=clean["executable"], workspace_root=clean["workspace_root"],
            sender_ready=clean["sender_ready"], fault=clean["fault"],
            checked_at=_moment(clean["checked_at"]),
            otto_skills_revision=clean["otto_skills_revision"],
            astrid_skills_revision=clean["astrid_skills_revision"],
            omp_job_sha256=clean["omp_job_sha256"])

    def as_dict(self) -> dict[str, Any]:
        return record(**{field.name: getattr(self, field.name) for field in fields(self)})
