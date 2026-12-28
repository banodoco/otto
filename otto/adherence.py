"""``otto.adherence`` — fail-loud per-tick adherence records for scheduled lanes.

A tick that never happened may no longer read as healthy. Every scheduled
window writes exactly **one** durable record — including a window that refuses
or a pass that skips on the writer lock — so a missing record, a ``(lane,
window)`` gap or a duplicate all read ``MISSED`` rather than a silent pass. Each
record carries the resolved ``model_id``, the ``prompt_sha256`` and
``prompt_bytes`` of the exact prompt sent, and the required layer markers from
:func:`otto.runtime.brief.render_brief`; a mismatch fails the tick instead of
warning. Every subagent the wake launched is listed alongside it — the
provider/model read back from that subagent's own session file and the verdict
of the route check over it — and a subagent whose check is not ``ok`` (a
different route, or an unreadable session file) fails the whole record ``MISSED``
rather than passing silently. Each subagent also carries the instants it ran,
and the tick carries the largest number that ran at once
(:func:`max_concurrency`), so a record shows *whether workers ran together*
rather than only how many were sent — three workers sent one after another
report ``1``, three sent in one call report ``3``. Artifact age is advisory:
a served slot says nothing about whether a deliverable advanced.

Core owns the record and its invariants and names no repository, workspace,
model or operator path: the writer consumes the lane name, the window, the
outcome, the routing/brief facts the caller already holds, and a record path.
A workspace supplies its own lane windows and its own artifact source.

Standard library only (Python 3.11+). Focused proof: ``tests/test_adherence.py``.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .runtime.brief import LAYERS

__all__ = [
    "ADHERENCE_NAME",
    "EXECUTED",
    "SERVED",
    "OUTCOMES",
    "PASSING_SUBAGENT_CHECK",
    "MISSED",
    "REQUIRED_MARKERS",
    "SCHEMA_VERSION",
    "SUBAGENT_CHECKS",
    "Subagent",
    "Tick",
    "UNKNOWN",
    "append_tick",
    "build_tick",
    "due_windows",
    "evaluate",
    "max_concurrency",
    "missing_markers",
    "parse_stamp",
    "prompt_fingerprint",
    "read_ticks",
    "record_path",
    "window_key",
    "window_start",
]

#: The report contract written under the ``kind`` key.
SCHEMA_VERSION = "adherence/2"

#: The one record the supervisor appends to, beside ``lane-status.json``.
ADHERENCE_NAME = "adherence.jsonl"

#: The four layer markers ``render_brief`` emits, in render order.
REQUIRED_MARKERS: tuple[str, ...] = tuple(LAYERS)

#: Outcomes that executed a worker, so they must carry prompt integrity.
EXECUTED: frozenset[str] = frozenset({"ran", "failed"})

#: Every outcome a record may carry.
OUTCOMES: frozenset[str] = frozenset(
    {"ran", "failed", "refused", "deferred", "locked", "unknown"})

SERVED = "SERVED"
MISSED = "MISSED"
UNKNOWN = "UNKNOWN"

#: Every verdict a wake's subagent check may carry. ``ok`` is the only passing
#: verdict: ``mismatch`` means the subagent's session file showed a
#: provider/model other than the route it was required to run on, and
#: ``unknown`` means that session file could not be read.
SUBAGENT_CHECKS: tuple[str, ...] = ("ok", "mismatch", "unknown")

#: The one passing subagent verdict; any other value fails the whole record.
PASSING_SUBAGENT_CHECK = "ok"

_SHA256 = re.compile(r"^[0-9a-f]{64}$")
"""A prompt digest is exactly a lowercase SHA-256 hex string."""


# --------------------------------------------------------------------------- #
# time and windows
# --------------------------------------------------------------------------- #
def _stamp(moment: datetime) -> str:
    """``YYYY-MM-DDTHH:MM:SSZ`` (UTC); naive input is read as UTC."""
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_stamp(text: str) -> datetime:
    """Parse a ``…Z``/``+00:00`` stamp; naive input is read as UTC, as written."""
    moment = datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    return moment if moment.tzinfo is not None else moment.replace(tzinfo=timezone.utc)


def window_start(moment: datetime, *, width_seconds: int) -> datetime:
    """Floor ``moment`` to the start of its ``width_seconds``-wide UTC window.

    Naive input is read as UTC, matching :func:`_stamp`, so a host in another
    timezone cannot drift the window grid away from the stamps it is compared to.
    """
    if not isinstance(width_seconds, int) or isinstance(width_seconds, bool):
        raise TypeError("width_seconds must be an int")
    if width_seconds <= 0:
        raise ValueError("width_seconds must be positive")
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    base = moment.astimezone(timezone.utc)
    epoch = datetime(1970, 1, 1, tzinfo=timezone.utc)
    elapsed = int((base - epoch).total_seconds())
    return epoch + timedelta(seconds=elapsed - (elapsed % width_seconds))


def window_key(start: datetime) -> str:
    """The canonical identity of a window: the stamp of its start instant."""
    return _stamp(start)


def due_windows(start: datetime, end: datetime, *, width_seconds: int) -> list[str]:
    """Keys of the windows lying wholly inside ``[start, end)``, oldest first.

    Only a completed window is due, so one still open at ``end`` is never missed.
    """
    boundary = window_start(end, width_seconds=width_seconds)
    keys = []
    while boundary > start:
        boundary -= timedelta(seconds=width_seconds)
        if boundary >= start:
            keys.append(window_key(boundary))
    return keys[::-1]


# --------------------------------------------------------------------------- #
# prompt integrity
# --------------------------------------------------------------------------- #
def prompt_fingerprint(prompt: str | bytes) -> tuple[str, int]:
    """The ``(sha256, bytes)`` of the exact prompt sent — one byte changes both."""
    if isinstance(prompt, str):
        data = prompt.encode("utf-8")
    elif isinstance(prompt, (bytes, bytearray)):
        data = bytes(prompt)
    else:
        raise TypeError(f"prompt must be str or bytes, not {type(prompt).__name__}")
    return hashlib.sha256(data).hexdigest(), len(data)


def missing_markers(markers: Iterable[str]) -> list[str]:
    """The required layer markers absent from ``markers``, in render order."""
    seen = {str(marker) for marker in markers}
    return [marker for marker in REQUIRED_MARKERS if marker not in seen]


# --------------------------------------------------------------------------- #
# the record
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class Subagent:
    """One subagent a wake launched, and the conformance check over it.

    ``route`` is the model route the subagent was required to run on;
    ``observed`` is the provider/model read back from the subagent's own session
    file (``"unknown"`` when that file could not be read); ``check`` is the
    verdict of comparing the two, one of :data:`SUBAGENT_CHECKS`. Only ``ok``
    passes: a ``mismatch`` or ``unknown`` check fails the whole tick ``MISSED``, so
    a subagent that silently ran on the wrong model can never read ``SERVED``.

    ``started`` and ``ended`` are the instants that worker ran, as the wake read
    them back (``None`` when the wake could not place it in time). Both, when
    present, must parse as stamps and must not run backwards, and together they
    are what lets a record show whether workers ran *together* rather than only
    how many were sent — see :func:`max_concurrency`.
    """

    role: str
    route: str
    observed: str
    check: str = PASSING_SUBAGENT_CHECK
    started: str | None = None
    ended: str | None = None

    def as_dict(self) -> dict[str, Any]:
        record: dict[str, Any] = {"role": self.role, "route": self.route,
                                  "observed": self.observed, "check": self.check}
        # A worker the wake could not place in time writes no stamp at all, so a
        # record that predates this field reads back exactly as it was written.
        for name in ("started", "ended"):
            value = getattr(self, name)
            if value is not None:
                record[name] = value
        return record

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "Subagent":
        """Rebuild one subagent record; a field it omits stays empty, never guessed."""
        data = data if isinstance(data, Mapping) else {}
        check = data.get("check")
        return cls(
            role=str(data.get("role") or ""),
            route=str(data.get("route") or ""),
            observed=str(data.get("observed") or ""),
            check=check if isinstance(check, str) else "",
            started=(data.get("started")
                     if isinstance(data.get("started"), str) else None),
            ended=(data.get("ended")
                   if isinstance(data.get("ended"), str) else None),
        )

    def interval(self) -> tuple[datetime, datetime] | None:
        """The ``(started, ended)`` instants, or ``None`` when unplaceable.

        A worker missing either stamp, or carrying one that does not parse, has
        no interval: it is left out of :func:`max_concurrency` rather than
        guessed at, and its malformed stamp is named by the tick's invariants.
        """
        start = _instant_or_none(self.started)
        end = _instant_or_none(self.ended)
        if start is None or end is None:
            return None
        return start, end


def _instant_or_none(text: str | None) -> datetime | None:
    """The instant ``text`` names, or ``None`` when it is not a stamp."""
    if text is None:
        return None
    try:
        return parse_stamp(text)
    except (TypeError, ValueError):
        return None


def max_concurrency(subagents: Iterable[Subagent]) -> int | None:
    """The largest number of workers running at once, or ``None`` when unplaceable.

    Only workers whose ``started`` and ``ended`` both parse contribute: one the
    record cannot place in time is left out rather than guessed at, and a wake
    that placed *no* worker in time reports ``None`` — unknown — rather than a
    comforting ``1``.

    Intervals are half-open, so a worker that ended at the instant another
    started did not run *with* it: three workers sent one after another report
    ``1``, three sent in one call report ``3``.
    """
    # An event is ``(instant, order, delta)``: at one instant a release sorts
    # before every start (order 0), so back-to-back workers never overlap, and a
    # coincident pair's release sorts after every start (order 2), so a worker
    # that began and ended at one instant is still counted as running then.
    events: list[tuple[datetime, int, int]] = []
    placed = 0
    for subagent in subagents:
        interval = subagent.interval()
        if interval is None:
            continue
        start, end = interval
        placed += 1
        events.append((start, 1, 1))
        events.append((end, 2 if start == end else 0, -1))
    if not placed:
        return None
    events.sort()
    running = peak = 0
    for _, _, delta in events:
        running += delta
        peak = max(peak, running)
    return peak


def _subagent_records(values: Iterable[Any] | None) -> tuple[Subagent, ...]:
    """Normalize a wake's subagent observations into records.

    A :class:`Subagent` is kept as-is and a mapping is read through
    :meth:`Subagent.from_dict`; an entry of any other shape becomes an empty
    record that fails the invariants, so a malformed observation reads ``MISSED``
    rather than being silently dropped from the list.
    """
    records: list[Subagent] = []
    for item in values or ():
        if isinstance(item, Subagent):
            records.append(item)
        elif isinstance(item, Mapping):
            records.append(Subagent.from_dict(item))
        else:
            records.append(Subagent(role="", route="", observed="", check=""))
    return tuple(records)


@dataclass(frozen=True)
class Tick:
    """One ``(lane, window)`` tick, exactly as the writer observed it."""

    lane: str
    window: str
    outcome: str
    at: str
    model_id: str | None = None
    prompt_sha256: str | None = None
    prompt_bytes: int | None = None
    markers: tuple[str, ...] = ()
    subagents: tuple[Subagent, ...] = ()
    max_concurrency: int | None = None
    ok: bool = True
    reasons: tuple[str, ...] = ()
    artifact_at: str | None = None
    detail: str | None = None
    cost_usd: float | None = None

    def __post_init__(self):
        if self.cost_usd is not None and (type(self.cost_usd) not in (int, float)
                                         or not math.isfinite(self.cost_usd) or self.cost_usd < 0):
            object.__setattr__(self, "cost_usd", None)

    def as_dict(self) -> dict[str, Any]:
        record: dict[str, Any] = {
            "lane": self.lane,
            "window": self.window,
            "outcome": self.outcome,
            "at": self.at,
            "ok": self.ok,
            "reasons": list(self.reasons),
            "markers": list(self.markers),
            "subagents": [subagent.as_dict() for subagent in self.subagents],
        }
        for name in ("model_id", "prompt_sha256", "prompt_bytes", "artifact_at",
                     "detail", "max_concurrency", "cost_usd"):
            value = getattr(self, name)
            if value is not None:
                record[name] = value
        return record

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "Tick":
        """Rebuild a tick from its record, re-checking every field it carries.

        A field the record omits is ``None``/empty, never a guessed default: an
        ``ok`` that is missing or not a boolean fails rather than defaulting to
        ``True``, and an executed outcome is re-validated for its model id, prompt
        digest, byte count and layer markers, so a record edited to drop a field
        can no longer read ``SERVED`` on its own word.
        """
        markers = data.get("markers")
        reasons = data.get("reasons")
        recorded_ok = data.get("ok")
        raw_subagents = data.get("subagents")
        raw_concurrency = data.get("max_concurrency")
        subagents = (_subagent_records(raw_subagents)
                     if isinstance(raw_subagents, list) else ())
        # A field the record omits is ``None``/empty, never a guessed default: a
        # missing, non-string or empty ``outcome`` stays empty and fails the
        # outcome invariant rather than becoming a benign ``"unknown"``.
        raw_outcome = data.get("outcome")
        tick = cls(
            lane=str(data.get("lane") or ""),
            window=str(data.get("window") or ""),
            outcome=raw_outcome if isinstance(raw_outcome, str) else "",
            at=str(data.get("at") or ""),
            model_id=data.get("model_id") if isinstance(data.get("model_id"), str) else None,
            prompt_sha256=(data.get("prompt_sha256")
                           if isinstance(data.get("prompt_sha256"), str) else None),
            prompt_bytes=(data.get("prompt_bytes")
                          if isinstance(data.get("prompt_bytes"), int)
                          and not isinstance(data.get("prompt_bytes"), bool) else None),
            markers=tuple(str(m) for m in markers) if isinstance(markers, list) else (),
            subagents=subagents,
            max_concurrency=(raw_concurrency
                             if isinstance(raw_concurrency, int)
                             and not isinstance(raw_concurrency, bool)
                             and raw_concurrency >= 0 else None),
            ok=recorded_ok is True,
            reasons=tuple(str(r) for r in reasons) if isinstance(reasons, list) else (),
            artifact_at=(data.get("artifact_at")
                         if isinstance(data.get("artifact_at"), str) else None),
            detail=data.get("detail") if isinstance(data.get("detail"), str) else None,
            cost_usd=data.get("cost_usd"),
        )
        problems = list(tick.reasons)
        if recorded_ok is not True and recorded_ok is not False:
            problems.append("ok_invalid")
        elif recorded_ok is False and not problems:
            problems.append("ok_false")
        if raw_subagents is not None and not isinstance(raw_subagents, list):
            # A present-but-unreadable subagent list is a failure, not a field to
            # silently drop: dropping it would hide every subagent this wake ran.
            problems.append("subagents_invalid")
        raw_artifact = data.get("artifact_at")
        if raw_artifact is not None and not isinstance(raw_artifact, str):
            # A present-but-unreadable artifact fact is a failure, not a field to
            # silently drop: dropping it would let another tick's fresh artifact
            # hide this one.
            problems.append("artifact_at_invalid")
        # The peak is derived from the workers' own intervals, so read-back
        # re-derives it: a record edited to a flattering count, one that drops a
        # count its workers imply, and one that keeps a count it cannot place all
        # read MISSED instead of being trusted on their word.
        derived_concurrency = max_concurrency(tick.subagents)
        if raw_concurrency is not None and tick.max_concurrency is None:
            problems.append("max_concurrency_invalid")
        elif derived_concurrency is not None and raw_concurrency is None:
            problems.append("max_concurrency_missing")
        elif derived_concurrency != raw_concurrency:
            problems.append("max_concurrency_mismatch")
        problems.extend(_invariant_problems(
            lane=tick.lane, outcome=tick.outcome, at=tick.at, model_id=tick.model_id,
            prompt_sha256=tick.prompt_sha256, prompt_bytes=tick.prompt_bytes,
            markers=tick.markers, subagents=tick.subagents))
        deduped = tuple(dict.fromkeys(problems))
        return replace(tick, ok=not deduped, reasons=deduped)


def _invariant_problems(*, lane: str, outcome: str, at: str, model_id: str | None,
                        prompt_sha256: str | None, prompt_bytes: int | None,
                        markers: Iterable[str],
                        subagents: Sequence[Subagent] = ()) -> list[str]:
    """The field invariants for one tick, shared by :func:`build_tick` and read-back.

    An executed outcome (:data:`EXECUTED`) must carry a model id, a prompt digest,
    a byte count and every required marker; a refusal, deferral or lock skip
    legitimately renders no prompt. Every listed subagent must name its role, its
    required route and its observed provider/model, and carry a passing
    :data:`SUBAGENT_CHECKS` verdict: a subagent on another route — or one whose
    session file could not be read — fails the tick. Read-back runs the same
    checks, so a record that dropped a field no longer passes just because it
    says ``ok: true``.
    """
    problems: list[str] = []
    if not str(lane or "").strip():
        problems.append("lane_empty")
    if outcome not in OUTCOMES:
        problems.append(f"outcome_unknown:{outcome}")
    if not str(at or "").strip():
        problems.append("at_missing")
    if outcome in EXECUTED:
        if not (isinstance(model_id, str) and model_id.strip()):
            problems.append("model_id_missing")
        if not isinstance(prompt_sha256, str):
            problems.append("prompt_sha256_missing")
        elif not _SHA256.match(prompt_sha256):
            problems.append("prompt_sha256_invalid")
        if not isinstance(prompt_bytes, int) or isinstance(prompt_bytes, bool):
            problems.append("prompt_bytes_missing")
        elif prompt_bytes < 0:
            problems.append("prompt_bytes_invalid")
        missing = missing_markers(markers)
        if missing:
            problems.append("markers_missing:" + ",".join(missing))
    for index, subagent in enumerate(subagents):
        where = subagent.role.strip() or f"#{index}"
        if not subagent.role.strip():
            problems.append(f"subagent_role_missing:{index}")
        if not subagent.route.strip():
            problems.append(f"subagent_route_missing:{where}")
        if not subagent.observed.strip():
            problems.append(f"subagent_observed_missing:{where}")
        if subagent.check not in SUBAGENT_CHECKS:
            problems.append(f"subagent_check_unknown:{where}:{subagent.check}")
        elif subagent.check != PASSING_SUBAGENT_CHECK:
            problems.append(f"subagent_check_failed:{where}:{subagent.check}")
        start = _instant_or_none(subagent.started)
        end = _instant_or_none(subagent.ended)
        if subagent.started is not None and start is None:
            problems.append(f"subagent_started_invalid:{where}")
        if subagent.ended is not None and end is None:
            problems.append(f"subagent_ended_invalid:{where}")
        if start is not None and end is not None and end < start:
            problems.append(f"subagent_ended_before_started:{where}")
    return problems


def build_tick(lane: str, window: str, outcome: str, *, at: str,
               model_id: str | None = None, prompt: str | bytes | None = None,
               prompt_sha256: str | None = None, prompt_bytes: int | None = None,
               markers: Iterable[str] | None = None,
               brief: Mapping[str, Any] | None = None,
               subagents: Iterable[Any] | None = None,
               artifact_at: str | None = None,
               cost_usd: float | None = None,
               detail: str | None = None) -> Tick:
    """Validate one tick and return it; invalid input yields ``ok=False`` + reasons.

    ``brief`` is a :func:`otto.runtime.brief.render_brief` result. When given it
    supplies the prompt, its digest and the layer markers, and its
    ``brief_sha256`` is re-derived from the prompt text (a mismatch is a
    failure, not a warning). An executed outcome (:data:`EXECUTED`) must carry
    a model id, a prompt digest, a byte count and every required marker; a
    refusal, deferral or lock skip legitimately renders no prompt.
    """
    problems: list[str] = []

    if brief is not None:
        if not isinstance(brief, Mapping):
            problems.append("brief_invalid")
        else:
            if not brief.get("ok"):
                problems.append("brief_refused")
            if prompt is None:
                prompt = brief.get("brief")
            declared = brief.get("brief_sha256")
            if isinstance(prompt, (str, bytes)) and isinstance(declared, str):
                actual_sha, _ = prompt_fingerprint(prompt)
                if actual_sha != declared:
                    problems.append("brief_sha256_mismatch")
            if prompt_sha256 is None and isinstance(declared, str):
                prompt_sha256 = declared
            layers = brief.get("layers")
            if markers is None and isinstance(layers, Mapping):
                markers = tuple(str(name) for name in layers)
            if model_id is None and isinstance(brief.get("model"), str):
                model_id = brief["model"]

    if isinstance(prompt, (str, bytes)):
        actual_sha, actual_bytes = prompt_fingerprint(prompt)
        if prompt_sha256 is None:
            prompt_sha256 = actual_sha
        elif prompt_sha256 != actual_sha:
            problems.append("prompt_sha256_mismatch")
        if prompt_bytes is None:
            prompt_bytes = actual_bytes
        elif prompt_bytes != actual_bytes:
            problems.append("prompt_bytes_mismatch")

    marker_tuple = tuple(str(marker) for marker in (markers or ()))
    subagent_records = _subagent_records(subagents)
    problems.extend(_invariant_problems(
        lane=lane, outcome=outcome, at=at, model_id=model_id,
        prompt_sha256=prompt_sha256, prompt_bytes=prompt_bytes, markers=marker_tuple,
        subagents=subagent_records))

    if artifact_at is not None and not isinstance(artifact_at, str):
        # A caller-supplied artifact fact that is not a stamp is a failure, not a
        # value to drop: dropping it would read the lane ``SERVED`` on no evidence.
        problems.append("artifact_at_invalid")

    return Tick(
        lane=str(lane), window=str(window), outcome=str(outcome), at=str(at),
        model_id=model_id if isinstance(model_id, str) else None,
        prompt_sha256=prompt_sha256 if isinstance(prompt_sha256, str) else None,
        prompt_bytes=prompt_bytes if isinstance(prompt_bytes, int)
        and not isinstance(prompt_bytes, bool) else None,
        markers=marker_tuple, subagents=subagent_records,
        max_concurrency=max_concurrency(subagent_records),
        ok=not problems, reasons=tuple(problems),
        artifact_at=artifact_at if isinstance(artifact_at, str) else None,
        cost_usd=cost_usd,
        detail=detail,
    )


# --------------------------------------------------------------------------- #
# append-only store
# --------------------------------------------------------------------------- #
def record_path(root: Path | str, *, name: str = ADHERENCE_NAME) -> Path:
    """The record file under ``root`` (``root`` may be a directory or the file)."""
    path = Path(root)
    return path if path.suffix == ".jsonl" else path / name


def append_tick(root: Path | str, tick: Tick, *, name: str = ADHERENCE_NAME) -> Path:
    """Append ``tick`` as one JSON line; the record is append-only, never rewritten."""
    path = record_path(root, name=name)
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(tick.as_dict(), sort_keys=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(line + "\n")
    return path


def read_ticks(root: Path | str, *, name: str = ADHERENCE_NAME
               ) -> tuple[list[Tick], str | None]:
    """Every record under ``root``, plus an error string if it cannot be read.

    A file that does not exist yet is empty and not an error — the caller's own
    window grid decides what should have been there. A file that exists but is
    unreadable or malformed yields ``([], reason)`` so the caller reads
    ``unknown`` rather than a silently empty (and therefore green) record.
    """
    path = record_path(root, name=name)
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return [], None
    except OSError as exc:
        return [], f"unreadable: {type(exc).__name__}: {exc}"
    except UnicodeDecodeError as exc:
        return [], f"unreadable: {type(exc).__name__}: {exc}"

    ticks: list[Tick] = []
    for number, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        try:
            data = json.loads(line)
        except ValueError as exc:
            return [], f"malformed record at line {number}: {exc}"
        if not isinstance(data, Mapping):
            return [], f"malformed record at line {number}: not an object"
        ticks.append(Tick.from_dict(data))
    return ticks, None


# --------------------------------------------------------------------------- #
# the invariants
# --------------------------------------------------------------------------- #
def evaluate(ticks: Sequence[Tick], *, lanes: Iterable[str],
             windows: Sequence[str], window_seconds: int,
             artifact_windows: int = 2,
             now: datetime | None = None) -> dict[str, Any]:
    """Read the four invariants over an independent ``(lanes, windows)`` grid.

    ``lanes`` and ``windows`` are the schedule the caller expects — not the set
    found in the record — so a window that wrote nothing is a gap rather than
    an absent key. Each cell reads ``SERVED`` (exactly one valid record),
    ``MISSED`` (missing, duplicate, invalid or a failed run) or ``UNKNOWN`` when
    the record could not be read at all.
    """
    by_cell: dict[tuple[str, str], list[Tick]] = {}
    for tick in ticks:
        by_cell.setdefault((tick.lane, tick.window), []).append(tick)

    moment = now or datetime.now(timezone.utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)

    lane_reports: list[dict[str, Any]] = []
    served = missed = 0
    lane_list = list(lanes)
    for lane in lane_list:
        cells: list[dict[str, Any]] = []
        for window in windows:
            matches = by_cell.get((lane, window), [])
            cell: dict[str, Any] = {"window": window}
            if len(matches) == 0:
                cell.update(state=MISSED, reason="missing")
            elif len(matches) > 1:
                cell.update(state=MISSED, reason=f"duplicate:{len(matches)}")
            else:
                tick = matches[0]
                cell.update(outcome=tick.outcome, at=tick.at,
                            model_id=tick.model_id,
                            prompt_sha256=tick.prompt_sha256,
                            prompt_bytes=tick.prompt_bytes,
                            markers=list(tick.markers),
                            subagents=[s.as_dict() for s in tick.subagents],
                            max_concurrency=tick.max_concurrency)
                if not tick.ok:
                    cell.update(state=MISSED, reason="invalid:" + ",".join(tick.reasons))
                elif tick.outcome == "failed":
                    cell.update(state=MISSED, reason="failed")
                elif tick.outcome == "unknown":
                    # An outcome the writer could not classify proves nothing: a
                    # record that says "unknown" never reads ``SERVED``.
                    cell.update(state=MISSED, reason="outcome_unknown")
                else:
                    cell.update(state=SERVED)
            cells.append(cell)

        lane_ticks = [tick for tick in ticks if tick.lane == lane]
        artifact_at = _latest_artifact(lane_ticks)
        unreadable_artifact = any(
            tick.artifact_at and _artifact_instant(tick.artifact_at) is None
            for tick in lane_ticks)
        age_windows: int | None = None
        reasons = [cell["reason"] for cell in cells
                   if cell["state"] == MISSED and cell.get("reason")]
        state = MISSED if any(cell["state"] == MISSED for cell in cells) else SERVED
        if unreadable_artifact:
            reasons.append("artifact_invalid")
            state = MISSED
        elif artifact_at is not None:
            age_windows = _age_windows(artifact_at, moment, window_seconds)
            if artifact_windows and age_windows >= artifact_windows:
                reasons.append("artifact_stale")
        elif artifact_windows and lane_ticks:
            reasons.append("artifact_unknown")

        if state == SERVED:
            served += 1
        else:
            missed += 1
        lane_reports.append({
            "lane": lane,
            "state": state,
            "artifact_at": artifact_at,
            "artifact_age_windows": age_windows,
            "reasons": reasons,
            "windows": cells,
        })

    if lane_list:
        overall = MISSED if missed else SERVED
        grid_reasons: list[str] = []
    else:
        # No lane is known, so nothing was checked: an empty grid is not a pass.
        overall = UNKNOWN
        grid_reasons = ["no_lanes"]
    return {
        "schema_version": SCHEMA_VERSION,
        "kind": "adherence",
        "state": overall,
        "window_seconds": window_seconds,
        "artifact_windows": artifact_windows,
        "counts": {"served": served, "missed": missed, "unknown": 0},
        "reasons": grid_reasons,
        "lanes": lane_reports,
    }


def _artifact_instant(text: str) -> datetime | None:
    """The instant a record's ``artifact_at`` names, or ``None`` when unreadable."""
    try:
        moment = parse_stamp(text)
    except (TypeError, ValueError):
        return None
    return moment if moment.tzinfo is not None else moment.replace(tzinfo=timezone.utc)


def _latest_artifact(ticks: Sequence[Tick]) -> str | None:
    """The newest readable ``artifact_at`` among ``ticks``, or ``None``."""
    ranked = [(text, _artifact_instant(text)) for text in
              (tick.artifact_at for tick in ticks) if text]
    valid = [(text, instant) for text, instant in ranked if instant is not None]
    if not valid:
        return None
    return max(valid, key=lambda pair: pair[1])[0]


def _age_windows(artifact_at: str, now: datetime, window_seconds: int) -> int:
    """Whole windows elapsed since ``artifact_at`` (never negative)."""
    delta = (now - parse_stamp(artifact_at)).total_seconds()
    if delta <= 0:
        return 0
    return int(delta // window_seconds)
