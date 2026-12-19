"""Unprivileged Linux durable scheduler for Otto check-ins (HB-3).

Every Otto lead or orchestrator deployed on Linux (Ubuntu 24.04, AWS EC2)
gets a real OS-backed durable check-in out of the box, with zero ``sudo``:

* ``systemd-user`` (the default where a user manager is reachable): a
  deterministic ``otto-sched-<slug>.service`` + ``.timer`` pair under
  ``~/.config/systemd/user/``. The service runs the operator's command under
  ``flock -n`` so two fires never overlap, bounds itself with
  ``TimeoutStartSec`` and reaps its whole process group with
  ``KillMode=control-group``. The timer is deliberately ``Persistent=false``:
  a host waking from the stopped state must not fire an overdue catch-up
  duplicate beside the controller wake that already serves that check-in.
* ``cron``: a managed ``# otto-sched:<slug>`` crontab block, also wrapped in
  ``flock -n``, for minimal containers without a user systemd instance.

Durable state is one JSON manifest (``~/.otto/schedules/manifest.json``),
written atomically (temp file + ``os.replace``) at mode ``0600``. Nothing here
needs root and nothing here stores secrets: Otto writes only the operator's own
command, keeps every file private (``UMask=0077``, mode ``0600``) and refuses
any field that could inject a second unit line.

Every command the scheduler runs goes through :class:`Runner`, so the whole
module is hermetically testable on macOS and in CI.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

UNIT_PREFIX = "otto-sched"
FLOCK = "/usr/bin/flock"
BASH = "/bin/bash"
DEFAULT_INTERVAL = "3h"
DEFAULT_TIMEOUT_SEC = 3600
DEFAULT_BACKEND = "auto"
BACKENDS = ("auto", "systemd-user", "cron")
MANIFEST_VERSION = 1
MAX_TIMEOUT_SEC = 604800

_NAME_RE = re.compile(r"[a-z0-9][a-z0-9-]{0,47}\Z")
_INTERVAL_RE = re.compile(r"(?P<count>[1-9][0-9]{0,3})(?P<unit>s|m|h|d)\Z")
_SLUG_FILLER = re.compile(r"[^a-z0-9]+")
#: A NUL or newline in any field would let a caller write a second unit line.
_INJECTION = ("\x00", "\n", "\r")
_SECONDS = {"s": 1, "m": 60, "h": 3600, "d": 86400}


class ScheduleError(ValueError):
    """A refused schedule operation: malformed input, never a silent rewrite."""


class SchedulerUnavailable(ScheduleError):
    """No usable native scheduler on this host (blocked, not a bad request)."""


# --------------------------------------------------------------------------- #
# validation
# --------------------------------------------------------------------------- #
def _one_line(value, field):
    if not isinstance(value, str) or not value.strip():
        raise ScheduleError(f"{field} must be a nonempty string")
    if value != value.strip() or any(ch in value for ch in _INJECTION):
        raise ScheduleError(
            f"{field} must be a single line with no leading or trailing space, "
            "newline or NUL byte")
    return value


def validate_name(value):
    """A schedule name is a strict lowercase slug; it becomes a unit basename."""
    if not isinstance(value, str) or _NAME_RE.match(value) is None:
        raise ScheduleError(
            f"schedule name {value!r} must match [a-z0-9][a-z0-9-]{{0,47}}")
    return value


def slugify(value, fallback="check-in"):
    """A validated slug derived from free text (used for plan-derived names)."""
    text = _SLUG_FILLER.sub("-", str(value or "").strip().lower()).strip("-")[:48]
    return validate_name(text.rstrip("-") or fallback)


def _timeout(value):
    if type(value) is not int or not 0 < value <= MAX_TIMEOUT_SEC:
        raise ScheduleError(
            f"timeout must be an integer number of seconds in 1..{MAX_TIMEOUT_SEC}")
    return value


def _due_minutes(value):
    if (not isinstance(value, (list, tuple)) or not value
            or any(type(n) is not int or not 0 <= n < 60 for n in value)
            or len(set(value)) != len(value)):
        raise ScheduleError("due minutes must be distinct integers in 0..59")
    return sorted(value)


# --------------------------------------------------------------------------- #
# cadence: an interval, or an explicit hourly calendar
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class Cadence:
    """A native repeat cadence, in the two forms Linux actually supports.

    ``kind`` is ``"interval"`` (``15m``/``1h``/``3h``/``1d``: systemd
    ``OnUnitActiveSec``) or ``"calendar"`` (explicit hourly due minutes:
    systemd ``OnCalendar``). ``cron`` is the 5-field equivalent, or ``None``
    when the interval has no fixed cron form (sub-minute, or non-divisor).
    """

    kind: str
    text: str
    cron: str | None
    systemd: str | None
    calendar: str | None
    seconds: int | None

    def to_dict(self):
        return {"kind": self.kind, "text": self.text, "cron": self.cron,
                "systemd": self.systemd, "calendar": self.calendar,
                "seconds": self.seconds}


def _cron_for_minutes(minutes):
    """The fixed-field cron form of a whole-minute interval, or ``None``."""
    if minutes is None:
        return None
    if minutes < 60:
        return "* * * * *" if minutes == 1 else f"*/{minutes} * * * *"
    if minutes % 60:
        return None
    hours = minutes // 60
    if hours < 24:
        return "0 * * * *" if hours == 1 else f"0 */{hours} * * *"
    if hours % 24:
        return None
    days = hours // 24
    return "0 0 * * *" if days == 1 else f"0 0 */{days} * *"


def parse_interval(text):
    """Decode a whole count and unit (``15m``, ``1h``, ``3h``, ``1d``). No guessing."""
    value = _one_line(text, "interval")
    match = _INTERVAL_RE.match(value)
    if match is None:
        raise ScheduleError(
            f"interval {value!r} is not a whole count and unit: use s, m, h or d "
            "(for example 15m, 1h, 3h, 1d)")
    count, unit = int(match["count"]), match["unit"]
    seconds = count * _SECONDS[unit]
    minutes = None
    if seconds >= 60:
        if seconds % 60:
            raise ScheduleError(f"interval {value!r} is not a whole number of minutes")
        minutes = seconds // 60
    return Cadence(kind="interval", text=value, cron=_cron_for_minutes(minutes),
                   systemd=f"{count}min" if unit == "m" else value,
                   calendar=None, seconds=seconds)


def cadence_from_due_minutes(due_minutes):
    """An explicit hourly calendar cadence for declared due minutes."""
    values = _due_minutes(due_minutes)
    cron = f"{','.join(str(n) for n in values)} * * * *"
    calendar = "*-*-* *:" + ",".join(f"{n:02d}" for n in values) + ":00"
    return Cadence(kind="calendar", text=cron, cron=cron, systemd=None,
                   calendar=calendar, seconds=None)


def cadence_from_cron5(expression):
    """Decode only the explicit hourly cron5 form Otto itself emits."""
    value = _one_line(expression, "cron expression")
    parts = value.split()
    if len(parts) != 5 or parts[1:] != ["*"] * 4:
        raise ScheduleError(f"cron expression {value!r} is not an explicit hourly form")
    field = parts[0]
    if field == "*":
        return parse_interval("1m")
    if not all(token.isascii() and token.isdigit() for token in field.split(",")):
        raise ScheduleError(f"cron minutes {field!r} are not explicit due minutes")
    return cadence_from_due_minutes([int(token) for token in field.split(",")])


def cadence_from_text(text):
    """Decode a cadence as an interval, or as an explicit hourly cron5 form."""
    value = _one_line(text, "schedule")
    if _INTERVAL_RE.match(value):
        return parse_interval(value)
    return cadence_from_cron5(value)


# --------------------------------------------------------------------------- #
# paths and the injectable command surface
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class Paths:
    """Where a schedule's durable state and native units live."""

    state_dir: Path
    unit_dir: Path

    @property
    def manifest_path(self):
        return self.state_dir / "manifest.json"

    @property
    def log_dir(self):
        return self.state_dir / "logs"

    @property
    def lock_dir(self):
        return self.state_dir / "locks"

    @classmethod
    def resolve(cls, *, state_dir=None, unit_dir=None, env=None, home=None):
        env = os.environ if env is None else env
        home = Path.home() if home is None else Path(home)
        if state_dir:
            state = Path(state_dir).expanduser()
        else:
            state = Path(env.get("OTTO_SCHEDULE_STATE_DIR") or home / ".otto" / "schedules")
        if unit_dir:
            units = Path(unit_dir).expanduser()
        else:
            config = env.get("XDG_CONFIG_HOME")
            units = (Path(config).expanduser() if config else home / ".config") / "systemd" / "user"
        return cls(state_dir=state, unit_dir=units)


class Runner:
    """The narrow command surface the scheduler needs; injected in tests."""

    def run(self, argv, *, input_text=None):
        raise NotImplementedError

    def which(self, name):
        raise NotImplementedError


class SubprocessRunner(Runner):
    """The real runner: never raises for a missing binary, never uses a shell."""

    def run(self, argv, *, input_text=None):
        argv = [str(argument) for argument in argv]
        try:
            return subprocess.run(argv, input=input_text, capture_output=True,
                                  text=True, check=False)
        except FileNotFoundError:
            return subprocess.CompletedProcess(argv, 127, "", f"{argv[0]}: not found")

    def which(self, name):
        return shutil.which(name)


def _require(result, argv, *, ok=(0,)):
    if result.returncode not in ok:
        detail = (result.stderr or result.stdout or "").strip()
        raise ScheduleError(f"{' '.join(str(a) for a in argv)} failed "
                            f"(exit {result.returncode}): {detail or 'no output'}")
    return result


def _user_manager_available(runner):
    return runner.run(["systemctl", "--user", "show-environment"]).returncode == 0


def resolve_backend(requested, runner):
    """Resolve ``auto`` to the first reachable native scheduler, or refuse."""
    if requested not in BACKENDS:
        raise ScheduleError(f"unknown backend {requested!r}; choose one of {', '.join(BACKENDS)}")
    if requested != "auto":
        return requested
    if runner.which("systemctl") and _user_manager_available(runner):
        return "systemd-user"
    if runner.which("crontab"):
        return "cron"
    raise SchedulerUnavailable(
        "no supported scheduler on this host: a reachable `systemctl --user` "
        "or `crontab` is required")


# --------------------------------------------------------------------------- #
# spec and unit rendering
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class ScheduleSpec:
    """One fully-resolved schedule: exactly what a backend is asked to install."""

    name: str
    command: str
    cadence: Cadence
    backend: str
    paths: Paths
    working_dir: Path
    timeout_sec: int
    log_path: Path
    lock_path: Path

    @property
    def unit_stem(self):
        return f"{UNIT_PREFIX}-{self.name}"

    @property
    def unit_name(self):
        """The native identity recorded in the manifest."""
        return f"{self.unit_stem}.timer" if self.backend == "systemd-user" \
            else f"{UNIT_PREFIX}:{self.name}"

    def to_dict(self):
        return {"name": self.name, "command": self.command, "cadence": self.cadence.to_dict(),
                "backend": self.backend, "working_dir": str(self.working_dir),
                "timeout_sec": self.timeout_sec, "log_path": str(self.log_path),
                "lock_path": str(self.lock_path), "unit_name": self.unit_name}


def _sd_text(value, field):
    """A single-value unit setting: no newline, with specifiers and ``$`` escaped."""
    return _one_line(value, field).replace("$", "$$").replace("%", "%%")


def _sd_path(value, field):
    """A path used unquoted in a unit: no whitespace, quoting or specifier chars."""
    text = _one_line(value, field)
    if any(ch in text for ch in (" ", "\t", '"', "'", "\\", "$", "%", ";")):
        raise ScheduleError(
            f"{field} {text!r} cannot be written to a unit: no whitespace, quotes, "
            "backslash, $, % or ;")
    return text


def _sd_quote(value, field):
    """One quoted systemd argument: escapes ``\\``, ``"``, ``$`` and ``%``."""
    text = _one_line(value, field)
    escaped = (text.replace("\\", "\\\\").replace('"', '\\"')
                   .replace("$", "$$").replace("%", "%%"))
    return f'"{escaped}"'


def _sh_quote(value, field):
    """One POSIX single-quoted word for the crontab command."""
    return "'" + _one_line(value, field).replace("'", "'\\''") + "'"


def render_service(spec):
    """The ``.service`` unit: one non-overlapping, bounded run of the command."""
    exec_start = (f"{FLOCK} -n {_sd_path(str(spec.lock_path), 'lock path')} "
                  f"{BASH} -lc {_sd_quote(spec.command, 'command')}")
    return "\n".join([
        "[Unit]",
        f"Description=Otto durable check-in {spec.name} ({_sd_text(spec.cadence.text, 'cadence')})",
        "",
        "[Service]",
        "Type=oneshot",
        f"WorkingDirectory={_sd_path(str(spec.working_dir), 'working directory')}",
        f"ExecStart={exec_start}",
        f"TimeoutStartSec={spec.timeout_sec}",
        "KillMode=control-group",
        "UMask=0077",
        f"StandardOutput=append:{_sd_path(str(spec.log_path), 'log path')}",
        f"StandardError=append:{_sd_path(str(spec.log_path), 'log path')}",
        "",
    ])


def render_timer(spec):
    """The ``.timer`` unit: boot-relative interval, or the declared calendar.

    ``Persistent=false`` on purpose: an EC2 host that wakes from the stopped
    state must never fire an overdue catch-up duplicate beside the controller
    wake that already serves that check-in.
    """
    lines = ["[Unit]",
             f"Description=Otto durable check-in {spec.name} timer "
             f"({_sd_text(spec.cadence.text, 'cadence')})",
             "",
             "[Timer]",
             f"Unit={spec.unit_stem}.service"]
    if spec.cadence.kind == "calendar":
        lines.append(f"OnCalendar={_sd_text(spec.cadence.calendar, 'calendar')}")
    else:
        lines += ["OnBootSec=2min", f"OnUnitActiveSec={spec.cadence.systemd}"]
    lines += ["Persistent=false", "RandomizedDelaySec=15s",
              "", "[Install]", "WantedBy=timers.target", ""]
    return "\n".join(lines)


def render_cron_line(spec):
    """The one managed crontab line, wrapped in ``flock -n`` and logged."""
    if spec.cadence.cron is None:
        raise ScheduleError(
            f"interval {spec.cadence.text} has no fixed cron form; use a "
            "systemd --user host, or a whole number of minutes, hours or days")
    return (f"{spec.cadence.cron} {FLOCK} -n {_sd_path(str(spec.lock_path), 'lock path')} "
            f"{BASH} -lc {_sh_quote(spec.command, 'command')} "
            f">> {_sd_path(str(spec.log_path), 'log path')} 2>&1")


def unit_paths(spec):
    """The deterministic ``(service, timer)`` paths for a systemd-user spec."""
    return (spec.paths.unit_dir / f"{spec.unit_stem}.service",
            spec.paths.unit_dir / f"{spec.unit_stem}.timer")


def rendered_files(spec):
    """The exact files ``add`` writes, or the one managed crontab line."""
    if spec.backend == "systemd-user":
        service, timer = unit_paths(spec)
        return [{"path": str(service), "content": render_service(spec)},
                {"path": str(timer), "content": render_timer(spec)}]
    return [{"path": f"(crontab entry) {spec.unit_stem}", "content": render_cron_line(spec)}]


def build_spec(*, name, command, cadence, backend, paths, working_dir=None,
               timeout_sec=DEFAULT_TIMEOUT_SEC, log_path=None, lock_path=None):
    """Resolve one validated, fully-pathed spec. Never writes anything."""
    name = validate_name(name)
    command = _one_line(command, "command")
    return ScheduleSpec(
        name=name, command=command, cadence=cadence, backend=backend, paths=paths,
        working_dir=Path(working_dir).expanduser().resolve() if working_dir else Path.cwd(),
        timeout_sec=_timeout(timeout_sec),
        log_path=Path(log_path).expanduser() if log_path else paths.log_dir / f"{name}.log",
        lock_path=Path(lock_path).expanduser() if lock_path else paths.lock_dir / f"{name}.lock")


def spec_for_plan(plan, *, backend=DEFAULT_BACKEND, name=None, command=None, paths=None,
                  working_dir=None, timeout_sec=DEFAULT_TIMEOUT_SEC,
                  log_path=None, lock_path=None):
    """The native Linux install spec for a declared plan (read-only translation).

    The cadence comes from the plan's own declared due minutes, never a
    guessed interval; installing it stays the caller's explicit
    ``otto schedule add``.
    """
    if command is None:
        raise ScheduleError("a command is required to install a native check-in")
    return build_spec(
        name=name or slugify(f"{plan.run}-{plan.role}"), command=command,
        cadence=cadence_from_due_minutes(list(plan.due_minutes)), backend=backend,
        paths=paths if paths is not None else Paths.resolve(), working_dir=working_dir,
        timeout_sec=timeout_sec, log_path=log_path, lock_path=lock_path)


# --------------------------------------------------------------------------- #
# the durable manifest
# --------------------------------------------------------------------------- #
def _now():
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _write_private(path, content):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(content)
    os.chmod(path, 0o600)


def read_manifest(paths):
    """Read the durable manifest; a missing file is an empty manifest, not an error."""
    try:
        raw = paths.manifest_path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return {"version": MANIFEST_VERSION, "schedules": {}}
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ScheduleError(f"{paths.manifest_path} is not valid JSON: {exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("schedules"), dict):
        raise ScheduleError(f"{paths.manifest_path} is not an Otto schedule manifest")
    data["version"] = MANIFEST_VERSION
    return data


def write_manifest(paths, data):
    """Persist the manifest atomically: private temp file, then ``os.replace``."""
    payload = json.dumps(data, indent=2, sort_keys=True) + "\n"
    temporary = paths.manifest_path.with_name(  # same directory: one rename
        f".{paths.manifest_path.name}.tmp-{os.getpid()}")
    _write_private(temporary, payload)
    os.replace(temporary, paths.manifest_path)
    return payload


# --------------------------------------------------------------------------- #
# cron helper functions
# --------------------------------------------------------------------------- #
def _cron_markers(name):
    return f"# {UNIT_PREFIX}:{name} begin", f"# {UNIT_PREFIX}:{name} end"


def strip_cron_block(lines, name):
    """Drop this schedule's managed block; every other line is preserved verbatim."""
    begin, end = _cron_markers(name)
    kept, inside = [], False
    for line in lines:
        if line.strip() == begin:
            inside = True
            continue
        if inside and line.strip() == end:
            inside = False
            continue
        if not inside:
            kept.append(line)
    while kept and not kept[-1].strip():
        kept.pop()
    return kept


def cron_block(spec, *, enabled=True):
    """This schedule's managed block; a disabled entry stays visible but inert."""
    begin, end = _cron_markers(spec.name)
    line = render_cron_line(spec)
    return [begin, line if enabled else f"# {line}", end]


def cron_entry_state(lines, name):
    """``True``/``False`` when the managed block exists, else ``None``."""
    begin, end = _cron_markers(name)
    body, inside = None, False
    for line in lines:
        if line.strip() == begin:
            inside, body = True, []
            continue
        if inside and line.strip() == end:
            inside = False
            break
        if inside:
            body.append(line)
    if body is None:
        return None
    entry = next((line for line in body if line.strip()), None)
    # An empty block is a managed placeholder, not an installed entry.
    return None if entry is None else not entry.lstrip().startswith("#")


# --------------------------------------------------------------------------- #
# the scheduler
# --------------------------------------------------------------------------- #
class Scheduler:
    """Install, inspect and remove durable check-ins through one :class:`Runner`."""

    def __init__(self, paths=None, runner=None, *, backend=DEFAULT_BACKEND):
        self.paths = paths if paths is not None else Paths.resolve()
        self.runner = runner if runner is not None else SubprocessRunner()
        self.requested_backend = backend
        self._resolved = None

    # -- backend --------------------------------------------------------- #
    @property
    def backend(self):
        if self._resolved is None:
            self._resolved = resolve_backend(self.requested_backend, self.runner)
        return self._resolved

    # -- paths ----------------------------------------------------------- #
    def _ensure_dirs(self):
        for directory in (self.paths.state_dir, self.paths.log_dir,
                          self.paths.lock_dir, self.paths.unit_dir):
            directory.mkdir(mode=0o700, parents=True, exist_ok=True)

    def _systemctl(self, *arguments):
        argv = ["systemctl", "--user", *arguments]
        return _require(self.runner.run(argv), argv)

    # -- read the native state ------------------------------------------- #
    def _read_crontab(self):
        argv = ["crontab", "-l"]
        result = self.runner.run(argv)
        if result.returncode == 1:
            message = (result.stderr or result.stdout or "").strip().lower()
            if not message or "no crontab" in message:
                return []
        return _require(result, argv).stdout.splitlines()

    def _write_crontab(self, lines):
        payload = "\n".join(lines)
        payload = f"{payload}\n" if payload else ""
        argv = ["crontab", "-"]
        return _require(self.runner.run(argv, input_text=payload), argv)

    def _timer_status(self, spec):
        """``(installed, enabled, active)`` from the native user manager."""
        service, timer = unit_paths(spec)
        if not (service.exists() and timer.exists()):
            return False, False, False
        enabled = self.runner.run(["systemctl", "--user", "is-enabled", timer.name])
        active = self.runner.run(["systemctl", "--user", "is-active", timer.name])
        # `is-enabled`/`is-active` exit 0 exactly when the answer is yes.
        return True, enabled.returncode == 0, active.returncode == 0

    def _linger_state(self):
        """``True``/``False``/``None`` from ``loginctl show-user`` (root never needed)."""
        if not self.runner.which("loginctl"):
            return None
        result = self.runner.run(["loginctl", "show-user", _current_user()])
        if result.returncode != 0:
            return None
        for line in result.stdout.splitlines():
            if line.startswith("Linger="):
                return line.split("=", 1)[1].strip() == "yes"
        return None

    # -- operations ------------------------------------------------------ #
    def add(self, *, name, command, schedule=DEFAULT_INTERVAL, working_dir=None,
            timeout_sec=DEFAULT_TIMEOUT_SEC, log_path=None, lock_path=None, dry_run=False):
        spec = build_spec(name=name, command=command, cadence=cadence_from_text(schedule),
                          backend=self.backend, paths=self.paths, working_dir=working_dir,
                          timeout_sec=timeout_sec, log_path=log_path, lock_path=lock_path)
        manifest = read_manifest(self.paths)
        replaced = spec.name in manifest["schedules"]
        if not dry_run:
            self._install(spec)
        entry = {**spec.to_dict(), "interval": spec.cadence.text, "enabled": True,
                 "created_at": _now()}
        if not dry_run:
            manifest["schedules"][spec.name] = entry
            write_manifest(self.paths, manifest)
        return {"ok": True, "action": "add", "dry_run": dry_run, "replaced": replaced,
                "backend": spec.backend, "schedule": entry,
                "rendered": rendered_files(spec),
                "next_mover": ("the operator: re-run without --dry-run to install it"
                               if dry_run else
                               f"the timer `{spec.unit_name}` now fires every "
                               f"{spec.cadence.text}; watch `{spec.log_path}`")}

    def list(self):
        """Recorded intent with live native state beside it; never invents a schedule."""
        manifest = read_manifest(self.paths)
        try:
            backend, reason = self.backend, None
        except ScheduleError as exc:
            backend, reason = None, str(exc)
        schedules = []
        for name in sorted(manifest["schedules"]):
            entry = dict(manifest["schedules"][name])
            entry.update(self._observed(name, entry) if backend is not None
                         else {"observed": "unknown", "detail": reason})
            schedules.append(entry)
        payload = {"ok": backend is not None, "action": "list", "backend": backend,
                   "state_dir": str(self.paths.state_dir), "manifest":
                   str(self.paths.manifest_path), "schedules": schedules,
                   "count": len(schedules)}
        if reason is not None:
            payload["warning"] = reason
        return payload

    def _observed(self, name, entry):
        """Live native state beside the recorded intent; unknown is never healthy."""
        try:
            spec = _spec_from_entry(name, entry, paths=self.paths)
        except ScheduleError as exc:
            return {"observed": "unreadable", "detail": str(exc)}
        if spec.backend == "systemd-user":
            installed, enabled, active = self._timer_status(spec)
            return {"observed": "installed" if installed else "missing",
                    "enabled": enabled, "active": active,
                    "unit_name": spec.unit_name, "log_path": str(spec.log_path)}
        state = cron_entry_state(self._read_crontab(), name)
        return {"observed": "installed" if state is not None else "missing",
                "enabled": state, "unit_name": spec.unit_name,
                "log_path": str(spec.log_path)}

    def enable(self, name, *, dry_run=False):
        return self._toggle(name, enabled=True, dry_run=dry_run)

    def disable(self, name, *, dry_run=False):
        return self._toggle(name, enabled=False, dry_run=dry_run)

    def _toggle(self, name, *, enabled, dry_run):
        name = validate_name(name)
        manifest = read_manifest(self.paths)
        entry = manifest["schedules"].get(name)
        if entry is None:
            raise ScheduleError(
                f"no schedule named {name!r}; `otto schedule list` shows what exists")
        spec = _spec_from_entry(name, entry, paths=self.paths)
        if not dry_run:
            if spec.backend == "systemd-user":
                service, timer = unit_paths(spec)
                if not (service.exists() and timer.exists()):
                    raise ScheduleError(
                        f"{spec.unit_name} is not installed; run `otto schedule add` first")
                self._systemctl("enable" if enabled else "disable", "--now", timer.name)
            else:
                lines = strip_cron_block(self._read_crontab(), name)
                self._write_crontab(lines + cron_block(spec, enabled=enabled))
            manifest["schedules"][name] = {**entry, "enabled": enabled}
            write_manifest(self.paths, manifest)
        return {"ok": True, "action": "enable" if enabled else "disable",
                "dry_run": dry_run, "backend": spec.backend, "name": name,
                "enabled": enabled, "unit_name": spec.unit_name}

    def remove(self, name, *, dry_run=False):
        name = validate_name(name)
        manifest = read_manifest(self.paths)
        entry = manifest["schedules"].get(name)
        if entry is None:
            return {"ok": True, "action": "remove", "dry_run": dry_run, "name": name,
                    "removed": False,
                    "next_mover": "nothing to do: no schedule with that name is recorded"}
        spec = _spec_from_entry(name, entry, paths=self.paths)
        removed = []
        if not dry_run:
            if spec.backend == "systemd-user":
                service, timer = unit_paths(spec)
                self.runner.run(["systemctl", "--user", "disable", "--now", timer.name])
                for unit in (service, timer):
                    try:
                        unit.unlink()
                        removed.append(str(unit))
                    except FileNotFoundError:
                        pass
                if removed:
                    self._systemctl("daemon-reload")
            else:
                before = self._read_crontab()
                self._write_crontab(strip_cron_block(before, name))
            manifest["schedules"].pop(name, None)
            write_manifest(self.paths, manifest)
        return {"ok": True, "action": "remove", "dry_run": dry_run, "name": name,
                "removed": True, "backend": spec.backend, "unit_name": spec.unit_name,
                "files_removed": removed}

    def doctor(self):
        """A read-only health read: backend, linger, and every recorded schedule."""
        status, checks, warnings = "ok", [], []
        try:
            backend = self.backend
        except ScheduleError as exc:
            return {"ok": False, "status": "blocked", "action": "doctor",
                    "reason": str(exc), "warnings": [], "next_mover":
                    "install a user systemd instance or cron on this host"}
        checks.append({"check": "backend", "detail": f"{backend} reachable", "ok": True})
        if backend == "systemd-user":
            linger = self._linger_state()
            checks.append({"check": "linger", "detail": _linger_detail(linger),
                           "ok": linger is not False})
            if linger is False:
                status = "warn"
                warnings.append(_LINGER_WARNING.format(user=_current_user()))
        manifest = read_manifest(self.paths)
        for name in sorted(manifest["schedules"]):
            observed = self._observed(name, manifest["schedules"][name])
            healthy = (observed.get("observed") == "installed"
                       and observed.get("enabled") is True)
            checks.append({"check": f"schedule:{name}", "ok": healthy, **observed})
            if not healthy:
                status = "warn"
                warnings.append(
                    f"{name} is {observed.get('observed', 'unknown')} or not enabled "
                    f"under the {backend} backend; re-run `otto schedule add`")
        return {"ok": status == "ok", "status": status, "action": "doctor",
                "backend": backend, "state_dir": str(self.paths.state_dir),
                "manifest": str(self.paths.manifest_path), "checks": checks,
                "warnings": warnings,
                "next_mover": "nothing to do" if status == "ok" else
                              "resolve the warnings above, then re-run `otto schedule doctor`"}

    # -- installation ---------------------------------------------------- #
    def _install(self, spec):
        self._ensure_dirs()
        if spec.backend == "systemd-user":
            service, timer = unit_paths(spec)
            _write_private(service, render_service(spec))
            _write_private(timer, render_timer(spec))
            self._systemctl("daemon-reload")
            self._systemctl("enable", "--now", timer.name)
            return
        if spec.backend == "cron":
            lines = strip_cron_block(self._read_crontab(), spec.name)
            self._write_crontab(lines + cron_block(spec))
            return
        raise ScheduleError(f"unsupported backend {spec.backend!r}")


def _spec_from_entry(name, entry, *, paths):
    """Rebuild the exact spec a recorded entry describes, refusing a tampered one."""
    if not isinstance(entry, dict):
        raise ScheduleError(f"recorded schedule {name!r} is not an object")
    cadence = cadence_from_text(entry.get("interval"))
    return build_spec(
        name=name, command=entry.get("command"), cadence=cadence,
        backend=entry.get("backend"), paths=paths,
        working_dir=entry.get("working_dir"), timeout_sec=entry.get("timeout_sec"),
        log_path=entry.get("log_path"), lock_path=entry.get("lock_path"))


def _current_user():
    for key in ("USER", "LOGNAME"):
        value = os.environ.get(key)
        if value:
            return value
    try:
        import pwd
        return pwd.getpwuid(os.getuid()).pw_name
    except (ImportError, KeyError, AttributeError):  # pragma: no cover - non-POSIX
        return "unknown"


_LINGER_WARNING = (
    "WARNING: systemd user linger is off for {user}: the check-in timer stops at "
    "logout. Enable it once, as root on that host: `loginctl enable-linger {user}` "
    "(otto itself never needs root)."
)


def _linger_detail(state):
    return {True: "linger is on: timers keep firing without a login session",
            False: "linger is off: timers stop at logout",
            None: "linger state unknown (loginctl unavailable or unreadable)"}[state]


__all__ = [
    "BASH", "BACKENDS", "Cadence", "DEFAULT_BACKEND", "DEFAULT_INTERVAL",
    "DEFAULT_TIMEOUT_SEC", "FLOCK", "MANIFEST_VERSION", "Paths", "Runner",
    "ScheduleError", "ScheduleSpec", "Scheduler", "SchedulerUnavailable",
    "SubprocessRunner", "UNIT_PREFIX", "build_spec", "cadence_from_cron5",
    "cadence_from_due_minutes", "cadence_from_text", "cron_block", "cron_entry_state",
    "parse_interval", "read_manifest", "render_cron_line", "render_service",
    "render_timer", "rendered_files", "resolve_backend", "slugify", "spec_for_plan",
    "strip_cron_block", "unit_paths", "validate_name", "write_manifest",
]
