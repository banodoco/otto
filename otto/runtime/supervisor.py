"""``otto.runtime.supervisor`` — one pass over every configured lane.

:mod:`otto.runtime.lanes` holds the primitives; this module is the join that runs
them together. The caller supplies the lane config and a ``launch`` callable —
core names no command, no workspace and no operator path — and gets back the run
record the Lead's digest already reads through
:func:`otto.runtime.lead_digest.read_dispatcher_health`.

One pass is:

* **every enabled lane, once, under the single writer lock.** A second pass
  while one is running is refused, never run beside it.
* **admitted before it starts.** A lane whose host-wide, per-lane or disk cap is
  exhausted is *deferred*; the refusal is recorded rather than hidden.
* **watched by the circuit breaker.** A lane that burns its ``usd_per_hour`` or
  repeats one identical failure ``repeat_fail_limit`` times is *paused*, and one
  urgent alert is sent through the caller's notifier, de-duplicated by
  ``operation_id``.
* **published mid-tick and on completion**, both through a temp file and a
  rename. A lane is written ``running`` with its carry-forward spend before its
  worker starts, so a reader never sees a zeroed lane mid-pass.
* **recorded per tick, fail-loud.** With a window declared (``adherence.
  windowSeconds``, or ``window_seconds`` from the caller) every lane writes one
  durable record per ``(lane, window)`` — a cap refusal and a lock skip each
  write their own — so a tick that did not happen reads ``RED`` rather than a
  silent pass, and each executed record carries the prompt digest it sent.
  Without a window the record is not written: this is additive and inert until
  a caller names one.

The status document is the ``lane-status.json`` contract: ``supervisorPid``,
``updatedAt``, ``model``, ``capacity`` and a ``lanes`` object keyed by lane name,
each row carrying ``exitCode``, ``turns``, ``tokens.total``, ``cost.total``,
``durationSec``, ``lastRunAt``, ``wokenAt``, ``dryRun`` and ``stdoutTail``,
beside the row's own ``state``, ``admission``, ``breaker`` and ``alert``.

The adherence record is the ``adherence.jsonl`` contract: one line per lane
tick, read back through :mod:`otto.adherence` and surfaced as ``otto
adherence``. ``lane-status.json`` keeps its existing keys.

Standard library only (Python 3.11+).
"""

from __future__ import annotations

import os
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .lanes import (
    Admission,
    CircuitBreaker,
    HostLimits,
    LaneConfig,
    acquire_flock,
    atomic_write_json,
    carry_usage,
    parse_host_limits,
    parse_session_usage,
    read_lane_brief,
    release_flock,
    select_lanes,
)


def _adherence():
    """``otto.adherence``, imported on use.

    :mod:`otto.runtime` imports this module eagerly, so a top-level import of
    :mod:`otto.adherence` (which reads the render layers from
    :mod:`otto.runtime.brief`) would close a cycle. Resolving it on first use
    keeps the record's one definition in :mod:`otto.adherence`.
    """
    from .. import adherence
    return adherence


def _schedules():
    """``otto.runtime.schedules``, imported on use.

    :mod:`otto.runtime` imports this module eagerly, so the canonical pause
    reader — the one place a lane's pause, retry and resume are decided — is
    resolved on first use rather than at import, exactly as :func:`_adherence`
    resolves its own one definition.
    """
    from . import schedules
    return schedules


def _declared_window(config: Mapping[str, Any]) -> int | None:
    """The workspace's declared adherence window, or ``None`` when it declares none.

    The chunk is inert unless the caller names one: a lane window belongs to the
    workspace, and an unusable declaration leaves the record unwritten rather
    than inventing a cadence.
    """
    block = config.get("adherence")
    if not isinstance(block, Mapping):
        return None
    value = block.get("windowSeconds")
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        return None
    return value


__all__ = ["LOCK_NAME", "STATUS_NAME", "LaneRun", "Supervisor"]

#: The run record the Lead's digest reads, and the lock that admits one pass.
STATUS_NAME = "lane-status.json"
LOCK_NAME = "lanes.lock"


def _stamp(moment: datetime) -> str:
    """``YYYY-MM-DDTHH:MM:SSZ`` (UTC) for ``moment``; naive input is read as UTC."""
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass(frozen=True)
class LaneRun:
    """One lane's executed outcome, exactly as the caller observed it.

    ``subagents`` is what the caller read back for every subagent this wake
    launched — each a :class:`otto.adherence.Subagent` or a mapping of the same
    fields — and is carried into the adherence record, so a subagent that ran on
    another route fails the tick. With no window declared the record is not
    written and the field is inert.
    """

    exit_code: int = 0
    stdout_tail: str = ""
    stderr_tail: str = ""
    session_path: str | None = None
    started_at: str | None = None
    finished_at: str | None = None
    duration_sec: float | None = None
    dry_run: bool = False
    brief: Mapping[str, Any] | None = None
    artifact_at: str | None = None
    subagents: Sequence[Any] = ()


class Supervisor:
    """Run every configured lane once, under one writer lock and one breaker.

    ``launch`` is the workspace's own policy: core calls it with a
    :class:`~otto.runtime.lanes.LaneConfig` and reads back a :class:`LaneRun`.
    ``notifier`` is any object with ``send(**kwargs) -> dict`` (the same protocol
    :meth:`CircuitBreaker.alert` already targets).
    """

    def __init__(self, config: Mapping[str, Any], *,
                 launch: Callable[[LaneConfig], LaneRun],
                 notifier: Any = None,
                 control_dir: Path | str | None = None,
                 session_root: Path | str | None = None,
                 workspace: Path | str | None = None,
                 pid: int | None = None,
                 model: str | None = None,
                 window_seconds: int | None = None,
                 status_name: str = STATUS_NAME,
                 lock_name: str = LOCK_NAME,
                 adherence_name: str | None = None) -> None:
        self.config = dict(config or {})
        self.launch = launch
        self.notifier = notifier
        self.control_dir = Path(control_dir) if control_dir else Path.cwd()
        #: Where a lane's relative ``brief`` resolves from.
        self.workspace = Path(workspace) if workspace else Path.cwd()
        self.limits: HostLimits = parse_host_limits(self.config)
        self.session_root = (Path(session_root) if session_root
                             else self.control_dir / "sessions")
        self.pid = os.getpid() if pid is None else pid
        self.model = model if model is not None else self.config.get("model")
        self.status_path = self.control_dir / status_name
        self.lock_path = self.control_dir / lock_name
        self.window_seconds = (window_seconds if window_seconds is not None
                               else _declared_window(self.config))
        self.adherence_name = adherence_name or _adherence().ADHERENCE_NAME
        self.breaker = CircuitBreaker(self.config.get("budget") or {},
                                      session_root=self.session_root)

    # ------------------------------------------------------------------ #
    # one pass
    # ------------------------------------------------------------------ #
    def run_once(self, *, lane: str | None = None, running_by_lane=None,
                 free_disk_gib: float | None = None, resume: bool = False,
                 now: datetime | None = None) -> dict[str, Any]:
        """Run every enabled lane once and return the status document.

        A lane already ``paused`` by the breaker stays paused and is not
        launched again until the caller passes ``resume=True`` — so a broken
        lane alerts once, not on every pass. That decision is not re-derived
        here: it is :func:`otto.runtime.schedules.lane_schedule_verdict`, the
        one schedule source pause, retry and resume are read from, so a paused
        lane is never launched as a mere retry and a stalled lane is never
        suppressed as a pause. The lane's configured brief is read into that
        same verdict at the launch boundary: a brief that is not running
        (disabled, opted out or declaring no schedule), malformed or unreadable
        suppresses the lane, and nothing is launched for it. A pass narrowed to
        ``lane`` writes only that lane's row: every other recorded row — a pause
        above all — is carried through both status writes unchanged, so a
        targeted run can never resume a lane it did not name. Returns
        immediately with ``state: "locked"`` when another pass holds the writer
        lock; nothing is launched in that case.
        """
        moment = now or datetime.now(timezone.utc)
        stamp = _stamp(moment)
        window = self._window(moment)
        self.control_dir.mkdir(parents=True, exist_ok=True)
        held = acquire_flock(self.lock_path)
        if held is None:
            # A skipped pass still writes its record: a lock skip is an accounted
            # window, never a silent quiet lane (C10 invariant (a)).
            for config in select_lanes(self.config, lane=lane):
                if config.enabled:
                    self._record(config.name, window, "locked", now=moment)
            return self._document(stamp, state="locked", lanes={},
                                  note="another supervisor holds the writer lock")
        try:
            previous = self._read_status().get("lanes") or {}
            counts = {str(name): int(value or 0)
                      for name, value in (running_by_lane or {}).items()}
            plan: list[tuple[LaneConfig, Any, Mapping[str, Any], Mapping[str, Any]]] = []
            for config in select_lanes(self.config, lane=lane):
                if not config.enabled:
                    continue
                prev = previous.get(config.name)
                prev = prev if isinstance(prev, Mapping) else {}
                # Pause, retry and resume are one read of one schedule source:
                # the lane's own recorded row and its configured brief, decided
                # by the same verdict a schedule consumer resolves. A paused
                # lane is never launched as a mere retry, and a stalled lane is
                # never suppressed as a pause — the two readings cannot drift
                # apart here.
                verdict = self._verdict(config, prev, resume)
                admission = (Admission(True) if verdict["suppressed"]
                             else self.limits.admits(
                                 lane=config.name, running_by_lane=counts,
                                 free_disk_gib=free_disk_gib))
                plan.append((config, admission, verdict, prev))

            # Rows this pass does not name are not this pass's to change: both
            # status writes start from the recorded rows, so a lane outside a
            # targeted run keeps its pause (and everything else) as recorded.
            carried = {str(name): dict(row) for name, row in previous.items()
                       if isinstance(row, Mapping)}

            # Publish the pass before a worker starts: each admitted lane reads as
            # running with its spend carried forward, never reset to zero.
            running_rows: dict[str, Any] = dict(carried)
            for config, admission, verdict, prev in plan:
                if verdict["suppressed"]:
                    running_rows[config.name] = self._suppressed_row(
                        config, stamp, verdict, prev)
                    self._record(config.name, window, "refused",
                                 detail=verdict["state"], now=moment)
                elif admission.ok:
                    running_rows[config.name] = self._running_row(config, stamp, prev)
                else:
                    running_rows[config.name] = self._row(
                        config, stamp, state="deferred", admission=admission)
                    self._record(config.name, window, "deferred",
                                 detail=admission.detail or admission.code or "cap",
                                 now=moment)
            atomic_write_json(self.status_path, self._document(stamp, state="running",
                                                               lanes=running_rows))

            rows: dict[str, Any] = dict(carried)
            for config, admission, verdict, prev in plan:
                if verdict["suppressed"] or not admission.ok:
                    rows[config.name] = running_rows[config.name]
                    continue
                rows[config.name] = self._run_lane(config, stamp, counts, window,
                                                   admission=admission, previous=prev,
                                                   resume=resume, now=moment)
            document = self._document(stamp, state="ran", lanes=rows)
            atomic_write_json(self.status_path, document)
            return document
        finally:
            release_flock(held)

    # ------------------------------------------------------------------ #
    # one lane
    # ------------------------------------------------------------------ #
    def _run_lane(self, config: LaneConfig, stamp: str, counts: dict[str, int],
                  window: str | None, *, admission, previous: Mapping[str, Any],
                  resume: bool, now: datetime) -> dict[str, Any]:
        # The launch boundary: the verdict is read again from the brief as it is
        # now, so an edit since the pass was planned (a lane stood down, a brief
        # broken) still stops this launch rather than only the next pass.
        verdict = self._verdict(config, previous, resume)
        if verdict["suppressed"]:
            self._record(config.name, window, "refused", detail=verdict["state"], now=now)
            return self._suppressed_row(config, stamp, verdict, previous)
        counts[config.name] = counts.get(config.name, 0) + 1
        try:
            run = self.launch(config)
            if not isinstance(run, LaneRun):
                raise TypeError(f"launch returned {type(run).__name__}, not LaneRun")
        except Exception as exc:  # a launch failure is a failed wake, not a crash
            run = LaneRun(exit_code=1, stderr_tail=f"{type(exc).__name__}: {exc}")
        finally:
            counts[config.name] = max(0, counts.get(config.name, 1) - 1)

        observation = self.breaker.observe(
            config.name, exit_code=run.exit_code, stdout_tail=run.stdout_tail,
            stderr_tail=run.stderr_tail,
            previous=previous.get("breaker"), now=now)
        alert: Any = None
        if observation["breached"]:
            alert = (self.breaker.alert(self.notifier, config.name, observation)
                     if self.notifier is not None else {"skipped": "no notifier configured"})
        state = ("paused" if observation["breached"]
                 else "ran" if run.exit_code == 0 else "failed")
        # An executed tick carries its prompt integrity: the caller's rendered
        # brief (when it has one) supplies the prompt, digest, bytes and layer
        # markers, and a mismatch records the tick invalid rather than warning.
        row = self._row(config, stamp, state=state, run=run, admission=admission,
                        observation=observation, alert=alert)
        self._record(config.name, window, "ran" if run.exit_code == 0 else "failed",
                     run=run, detail=observation.get("failure_hash"), now=now,
                     cost_usd=(row["cost"] or {}).get("total"))
        return row

    def _verdict(self, config: LaneConfig, previous: Mapping[str, Any],
                 resume: bool) -> dict[str, Any]:
        """The lane's one schedule verdict: its configured brief and its recorded row.

        A lane that names no brief is read from its recorded row alone. One that
        does is read through :func:`otto.runtime.lanes.read_lane_brief`; a brief
        that cannot be read is handed to the verdict as the reason, so an
        unreadable file fails closed exactly as a malformed declaration does.
        """
        text: str | None = None
        error: str | None = None
        try:
            text = read_lane_brief(config, self.workspace)
        except (OSError, ValueError) as exc:
            error = f"{type(exc).__name__}: {exc}"
        return _schedules().lane_schedule_verdict(
            text, recorded=previous, resume=resume, brief_error=error)

    def _suppressed_row(self, config: LaneConfig, stamp: str, verdict: Mapping[str, Any],
                        previous: Mapping[str, Any]) -> dict[str, Any]:
        """A suppressed lane's row: its recorded row, annotated with why it did not run.

        The recorded ``state`` is never rewritten — a lane stood down by its
        brief while paused stays paused, so re-enabling the brief cannot resume
        it. A lane with no record gets a row that says only what suppressed it.
        """
        row = dict(previous) if previous else self._row(
            config, stamp, state=str(verdict["state"]))
        row["schedule"] = {"state": verdict["state"], "reason": verdict["reason"]}
        return row

    # ------------------------------------------------------------------ #
    # the adherence record
    # ------------------------------------------------------------------ #
    def _window(self, moment: datetime) -> str | None:
        """The window a tick belongs to, or ``None`` while adherence is unconfigured."""
        if self.window_seconds is None:
            return None
        module = _adherence()
        return module.window_key(
            module.window_start(moment, width_seconds=self.window_seconds))

    def _record(self, lane: str, window: str | None, outcome: str, *,
                 run: LaneRun | None = None, detail: str | None = None,
                 now: datetime | None = None, cost_usd: float | None = None) -> None:
        """Append one durable record. Inert until the caller names a window width."""
        if self.window_seconds is None or window is None:
            return
        module = _adherence()
        moment = now or datetime.now(timezone.utc)
        tick = module.build_tick(
            lane, window, outcome, at=_stamp(moment),
            brief=(run.brief if run is not None else None),
            subagents=(run.subagents if run is not None else ()),
            artifact_at=(run.artifact_at if run is not None else None),
            cost_usd=cost_usd,
            detail=detail,
        )
        module.append_tick(self.control_dir, tick, name=self.adherence_name)

    # ------------------------------------------------------------------ #
    # row and document builders
    # ------------------------------------------------------------------ #
    def _running_row(self, config: LaneConfig, stamp: str,
                     previous: Mapping[str, Any]) -> dict[str, Any]:
        row: dict[str, Any] = {
            "lane": config.name,
            "board": config.board,
            "release": config.release,
            "role": config.role,
            "model": config.model or self.model,
            "state": "running",
            "exitCode": None,
            "lastRunAt": stamp,
            "wokenAt": stamp,
            "dryRun": False,
            "stdoutTail": "",
        }
        row.update(carry_usage(previous, previous.get("sessionPath")))
        return row

    def _row(self, config: LaneConfig, stamp: str, *, state: str, run: LaneRun | None = None,
             admission=None, observation: Mapping[str, Any] | None = None,
             alert: Any = None) -> dict[str, Any]:
        usage = parse_session_usage(run.session_path) if run and run.session_path else None
        row: dict[str, Any] = {
            "lane": config.name,
            "board": config.board,
            "release": config.release,
            "role": config.role,
            "model": config.model or self.model,
            "state": state,
            "exitCode": run.exit_code if run else None,
            "turns": usage["turns"] if usage else None,
            "tokens": {"total": usage["tokens"]["total"]} if usage else None,
            "cost": {"total": usage["cost"]["total"]} if usage else None,
            "durationSec": run.duration_sec if run else None,
            "lastRunAt": stamp,
            "wokenAt": (run.started_at or stamp) if run else stamp,
            "dryRun": bool(run.dry_run) if run else False,
            "stdoutTail": run.stdout_tail if run else "",
            "stderrTail": run.stderr_tail if run else "",
        }
        if usage is not None:
            row["sessionPath"] = usage["sessionPath"]
        if admission is not None and not admission.ok:
            row["admission"] = admission.as_dict()
        if observation is not None:
            row["breaker"] = dict(observation)
            row["failureHash"] = observation.get("failure_hash")
        if alert is not None:
            row["alert"] = alert
        return row

    def _document(self, stamp: str, *, state: str, lanes: Mapping[str, Any],
                  note: str | None = None) -> dict[str, Any]:
        document: dict[str, Any] = {
            "state": state,
            "supervisorPid": self.pid,
            "updatedAt": stamp,
            "model": self.model,
            "capacity": {
                "maxConcurrentLocalWorkers": self.limits.max_concurrent_local_workers,
                "maxLocalWorkersPerLane": self.limits.max_local_workers_per_lane,
                "minFreeDiskGib": self.limits.min_free_disk_gib,
                "targetedTestsOnly": self.limits.targeted_tests_only,
            },
            "lanes": dict(lanes),
        }
        if note:
            document["note"] = note
        return document

    def _read_status(self) -> dict[str, Any]:
        """The previous status document, or ``{}`` — a missing record is not an error."""
        import json
        try:
            data = json.loads(self.status_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}
