"""IL-1 ``otto lanes`` — one pass over every configured lane.

:mod:`otto.runtime.supervisor` is the multi-lane join; this module is the
caller that makes it reachable from a workspace. It reads a lane config,
resolves one launch command per lane, runs it with the lane's launch text on
stdin, and writes the ``lane-status.json`` record the Lead's digest already
reads through :func:`otto.runtime.lead_digest.read_dispatcher_health`.

Nothing here is policy: every command, brief and directory comes from the
caller's config or flags, and core names no operator path. The caller supplies
the launch command (``--launch``, or a lane config's ``launch``) exactly as
:class:`~otto.runtime.supervisor.Supervisor` supplies its ``launch`` callable.

One pass over ``otto lanes``:

* loads the lane config and selects every enabled lane (or one with ``--lane``);
* for each lane, runs its launch command with the lane's launch text on stdin,
  bounded by ``--timeout`` (a timeout is the ``124`` the loop's baseline already
  uses, never a hang);
* the :class:`~otto.runtime.supervisor.Supervisor` holds the single writer
  lock, defers a lane past its host or disk cap, trips the circuit breaker and
  writes the record — including a ``--dry-run`` pass, which runs nothing.

Standard library only (Python 3.11+). The focused proof is
``tests/test_lanes_command.py``.
"""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .runtime.lanes import LaneConfig, control_dir_for, load_lane_config, select_lanes
from .runtime.supervisor import LaneRun, Supervisor

__all__ = ["DEFAULT_LAUNCH", "TAIL_LIMIT", "DEFAULT_TIMEOUT", "add_arguments",
           "run_lanes_command"]

#: The default launch command: the local backend core already pipes a brief into.
DEFAULT_LAUNCH: tuple[str, ...] = ("omp",)

#: How much of a lane's stdout/stderr the record keeps (the tail, newest last).
TAIL_LIMIT = 8000

#: A whole lane pass is bounded; expiry is the loop's baseline ``124``, never a hang.
DEFAULT_TIMEOUT = 900.0

#: ``runner(argv, *, text, cwd, timeout, env) -> (exit_code, stdout, stderr, seconds)``.
Runner = Callable[..., "tuple[int, str, str, float]"]


# --------------------------------------------------------------------------- #
# small helpers
# --------------------------------------------------------------------------- #
def _stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _tail(text: str) -> str:
    return (text or "")[-TAIL_LIMIT:]


def _as_argv(value: Any) -> tuple[str, ...] | None:
    """A non-empty argv from a config/flag value, or ``None`` when unset.

    Accepts an array of words or one shell-quoted string. An empty or
    whitespace-only value is ``None`` so it never shadows a later fallback.
    """
    if value is None:
        return None
    if isinstance(value, str):
        parts = shlex.split(value)
    elif isinstance(value, Sequence):
        parts = [str(part) for part in value]
    else:
        raise ValueError(
            f"launch command must be a string or an array of strings, got {value!r}")
    return tuple(part for part in parts if part != "") or None


def _raw_lane(cfg: Mapping[str, Any], name: str) -> Mapping[str, Any]:
    """The config's own entry for ``name`` (which may carry extra caller keys)."""
    for entry in cfg.get("lanes") or []:
        if isinstance(entry, Mapping) and str(entry.get("name") or "") == name:
            return entry
    return {}


def _launch_argv(override: Sequence[str] | None, raw: Mapping[str, Any],
                 cfg: Mapping[str, Any]) -> tuple[str, ...]:
    """The launch command for one lane: flag, then lane, then document, then default."""
    for candidate in (override, raw.get("launch"), cfg.get("launch")):
        argv = _as_argv(candidate)
        if argv:
            return argv
    return DEFAULT_LAUNCH


def _launch_text(lane: LaneConfig, raw: Mapping[str, Any], workspace: Path) -> str:
    """The text piped to a lane's launch command: its declared brief file, or ``""``.

    A brief is whichever file the lane names (``brief`` in the config); Otto
    renders it elsewhere (``otto launch``, ``otto wake-role``) and this command
    only carries it. A missing or unreadable path yields empty stdin, never an
    error: the launch command may render its own brief from the environment.
    """
    candidate = str(raw.get("brief") or lane.brief or "").strip()
    if not candidate:
        return ""
    path = Path(candidate)
    if not path.is_absolute():
        path = workspace / path
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return ""


def _subprocess_runner(argv, *, text: str, cwd: Path, timeout: float,
                       env: Mapping[str, str]) -> tuple[int, str, str, float]:
    """Run one launch command, bounded by ``timeout``; a timeout is exit ``124``."""
    started = time.monotonic()
    try:
        completed = subprocess.run(
            list(argv), input=text, cwd=str(cwd), env=dict(env), timeout=timeout,
            capture_output=True, text=True)
    except subprocess.TimeoutExpired as exc:
        seconds = time.monotonic() - started
        out = exc.stdout if isinstance(exc.stdout, str) else ""
        err = exc.stderr if isinstance(exc.stderr, str) else ""
        return 124, out, f"{err}\nlane timed out after {timeout:g}s", seconds
    except FileNotFoundError as exc:
        return 127, "", f"launch command not found: {exc}", time.monotonic() - started
    return completed.returncode, completed.stdout or "", completed.stderr or "", \
        time.monotonic() - started


class CommandNotifier:
    """A notifier that pipes one JSON alert to an operator-supplied command.

    The same ``send(**kwargs) -> dict`` protocol the circuit breaker targets, so
    a breaker breach reaches whatever the workspace watches (a Discord webhook
    poster, the relay's notifier). A delivery failure is reported, never raised.
    """

    def __init__(self, argv: Sequence[str], *, timeout: float = 30.0,
                 runner: Runner | None = None) -> None:
        self.argv = tuple(argv)
        self.timeout = timeout
        self.runner = runner or _subprocess_runner

    def send(self, **payload: Any) -> dict[str, Any]:
        try:
            code, out, err, _ = self.runner(
                self.argv, text=json.dumps(payload, sort_keys=True), cwd=Path.cwd(),
                timeout=self.timeout, env=os.environ)
        except Exception as exc:  # a failed alert never fails the pass
            return {"delivered": False, "error": f"{type(exc).__name__}: {exc}"}
        return {"delivered": code == 0, "exitCode": code,
                "stdout": _tail(out), "stderr": _tail(err),
                "operation_id": payload.get("operation_id")}


# --------------------------------------------------------------------------- #
# the pass
# --------------------------------------------------------------------------- #
def _make_launcher(cfg: Mapping[str, Any], *, workspace: Path, override, timeout: float,
                   runner: Runner, dry_run: bool) -> Callable[[LaneConfig], LaneRun]:
    """Build the ``launch`` callable one lane wakes through."""

    def launch(lane: LaneConfig) -> LaneRun:
        raw = _raw_lane(cfg, lane.name)
        argv = _launch_argv(override, raw, cfg)
        cwd = Path(lane.root).expanduser() if lane.root else workspace
        if dry_run:
            return LaneRun(exit_code=0, stdout_tail=f"[dry-run] would run: {' '.join(argv)}",
                           dry_run=True, started_at=_stamp(), finished_at=_stamp())
        env = dict(os.environ)
        env["OTTO_LANE"] = lane.name
        env["OTTO_LANE_ROLE"] = lane.role
        env["OTTO_LANE_JSON"] = json.dumps(dict(raw), sort_keys=True)
        started = _stamp()
        code, out, err, seconds = runner(
            argv, text=_launch_text(lane, raw, workspace), cwd=cwd, timeout=timeout, env=env)
        return LaneRun(exit_code=int(code), stdout_tail=_tail(out), stderr_tail=_tail(err),
                       duration_sec=round(seconds, 3), started_at=started, finished_at=_stamp())

    return launch


def run_lanes_command(args, *, runner: Runner | None = None, notifier: Any = None) -> int:
    """``otto lanes``: run every configured lane once and print the record.

    Exit 0 when a pass ran (a failing lane is recorded, not a command failure),
    1 on a refused or unreadable config, 3 when another pass holds the lock.
    """
    config_path = Path(args.config).expanduser()
    try:
        cfg = load_lane_config(config_path)
    except (OSError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 1

    workspace = Path(args.workspace).expanduser() if args.workspace else Path.cwd()
    control = Path(args.control).expanduser() if args.control else control_dir_for(config_path, cfg)
    session_root = Path(args.session_root).expanduser() if args.session_root \
        else control / "sessions"
    override = _as_argv(args.launch)
    alert = _as_argv(args.alert_command)
    if notifier is None and alert:
        notifier = CommandNotifier(alert, runner=runner)

    supervisor = Supervisor(
        cfg,
        launch=_make_launcher(cfg, workspace=workspace, override=override,
                              timeout=float(args.timeout),
                              runner=runner or _subprocess_runner, dry_run=bool(args.dry_run)),
        notifier=notifier, control_dir=control, session_root=session_root,
        model=args.model or cfg.get("model"))

    document = supervisor.run_once(lane=args.lane, resume=bool(args.resume),
                                   free_disk_gib=args.free_disk_gib)
    _report(args, document, supervisor.status_path)
    return 3 if document.get("state") == "locked" else 0


def _report(args, document: Mapping[str, Any], status_path: Path) -> None:
    """Print the pass: the record as JSON, or one line per lane."""
    if args.json:
        print(json.dumps(document, indent=2, sort_keys=True))
        return
    lanes = document.get("lanes") or {}
    print(f"otto lanes: {document.get('state')} — {len(lanes)} lane(s) "
          f"(record: {status_path})")
    for name, row in lanes.items():
        state = row.get("state")
        exit_code = row.get("exitCode")
        detail = f"exit {exit_code}" if exit_code is not None else (row.get("admission") or {}).get("detail") or ""
        ruling = f" — {row['breaker']['pause_reason']}" if row.get("breaker", {}).get("pause_reason") else ""
        print(f"  {name}: {state}{(' (' + detail + ')') if detail else ''}{ruling}")


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def add_arguments(commands) -> None:
    """Register ``otto lanes`` on the top-level subparser group."""
    lanes = commands.add_parser(
        "lanes", help="run every configured lane once under one lock, breaker and budget",
        epilog=("Reads a lane config, runs each enabled lane's launch command with its "
                "brief on stdin, and writes the lane-status.json the Lead's digest reads. "
                "`otto lanes` installs no schedule: the durable check-in is a separate, "
                "explicit `otto schedule add`."))
    lanes.add_argument("--config", type=Path, required=True,
                       help="lane config JSON (lanes, budget, hostLimits)")
    lanes.add_argument("--lane", default=None, help="run only this lane")
    lanes.add_argument("--workspace", type=Path, default=None,
                       help="workspace root: where a lane's relative brief resolves from "
                            "(default: the current directory)")
    lanes.add_argument("--control", type=Path, default=None,
                       help="where lane state lives (default: the config's directory)")
    lanes.add_argument("--session-root", type=Path, default=None,
                       help="per-lane session JSONL root (default: <control>/sessions)")
    lanes.add_argument("--launch", default=None,
                       help="override every lane's launch command (a shell-quoted line); "
                            "the lane's brief is piped on stdin")
    lanes.add_argument("--alert-command", default=None,
                       help="command that delivers one JSON alert per breaker breach")
    lanes.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT,
                       help=f"seconds per lane before it is recorded as exit 124 "
                            f"(default: {DEFAULT_TIMEOUT:g})")
    lanes.add_argument("--model", default=None, help="the model id recorded for the pass")
    lanes.add_argument("--free-disk-gib", type=float, default=None,
                       help="observed free disk; a lane below the floor is deferred")
    lanes.add_argument("--resume", action="store_true",
                       help="clear a breaker pause and run the lane again")
    lanes.add_argument("--dry-run", action="store_true",
                       help="record the pass without running any lane")
    lanes.add_argument("--json", action="store_true")
