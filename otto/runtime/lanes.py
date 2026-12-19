"""``otto.runtime.lanes`` — reusable primitives for a multi-lane supervisor.

A lane is one long-running orchestrator, woken on a cadence. This module holds
the pieces every supervisor needs and none of the policy a workspace owns:

* :func:`acquire_flock` / :func:`release_flock` / :func:`flock` — the single
  writer lock. A lane takes one lock; only the holder may drive it.
* :class:`CircuitBreaker` — pause a lane when it burns its ``usd_per_hour``
  budget or spins on one identical failure ``repeat_fail_limit`` times.
* :class:`HostLimits` — the host-wide caps (``maxConcurrentLocalWorkers``,
  ``maxLocalWorkersPerLane``, ``minFreeDiskGib``) enforced *before* a wake.
* :class:`LaneConfig` — the lane's identity and its declared budget/limits.
* :func:`carry_usage` — the cumulative turns/tokens/USD to publish while a lane
  is running, so a mid-tick status write can never reset a lane's spend to zero.

Every observation is caller-supplied: no path, workspace, repository or
operator command is named here, and no function reaches outside its arguments.
Standard library only (Python 3.11+).
"""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
import threading
from collections.abc import Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

__all__ = [
    "DEFAULT_BUDGET",
    "BREAKER_WINDOW_SECONDS",
    "USAGE_KEYS",
    "COST_KEYS",
    "USAGE_FIELDS",
    "Budget",
    "HostLimits",
    "Admission",
    "BreakerDecision",
    "CircuitBreaker",
    "LaneConfig",
    "utcnow",
    "parse_budget",
    "parse_host_limits",
    "normalize_failure",
    "failure_fingerprint",
    "rolling_spend_usd",
    "parse_session_usage",
    "carry_usage",
    "atomic_write_json",
    "acquire_flock",
    "release_flock",
    "flock",
    "load_lane_config",
    "select_lanes",
    "control_dir_for",
]

#: The default hourly budget and identical-failure streak limit, and the window
#: over which the rolling spend is measured (one hour).
DEFAULT_BUDGET: dict[str, float] = {"usd_per_hour": 3.0, "repeat_fail_limit": 3}
BREAKER_WINDOW_SECONDS = 3600
USAGE_KEYS: tuple[str, ...] = ("input", "output", "cacheRead", "cacheWrite")
COST_KEYS: tuple[str, ...] = ("input", "output", "cacheRead", "cacheWrite")
#: The status fields carrying a lane's cumulative spend.
USAGE_FIELDS: tuple[str, ...] = ("sessionPath", "turns", "tokens", "cost")
#: Environment override for a lane's control directory.
CONTROL_ENV = "OTTO_LANE_CONTROL"


# --------------------------------------------------------------------------- #
# small helpers
# --------------------------------------------------------------------------- #
def utcnow() -> str:
    """The current instant as ``YYYY-MM-DDTHH:MM:SSZ`` (UTC)."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_ts(value: Any) -> datetime | None:
    """Parse an ISO-8601 timestamp (``Z`` or ``±HH:MM``); ``None`` if unusable."""
    if isinstance(value, (int, float)):
        try:
            return datetime.fromtimestamp(float(value), tz=timezone.utc)
        except (OverflowError, OSError, ValueError):
            return None
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc)


def atomic_write_json(path, obj) -> None:
    """Write via a temp file and rename, so a reader never sees a partial file."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.tmp.{os.getpid()}.{threading.get_ident()}")
    tmp.write_text(json.dumps(obj, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, path)


# --------------------------------------------------------------------------- #
# the single writer lock
# --------------------------------------------------------------------------- #
def acquire_flock(path, blocking: bool = False):
    """Take an exclusive flock; return the fd, or ``None`` if already held."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_CREAT | os.O_RDWR, 0o644)
    flags = fcntl.LOCK_EX if blocking else fcntl.LOCK_EX | fcntl.LOCK_NB
    try:
        fcntl.flock(fd, flags)
    except OSError:
        os.close(fd)
        return None
    try:
        os.ftruncate(fd, 0)
        os.write(fd, f"{os.getpid()}\n".encode())
    except OSError:
        pass
    return fd


def release_flock(fd) -> None:
    """Release and close a lock fd from :func:`acquire_flock`; ``None`` is a no-op."""
    if fd is None:
        return
    try:
        fcntl.flock(fd, fcntl.LOCK_UN)
    finally:
        os.close(fd)


@contextmanager
def flock(path, blocking: bool = False):
    """Context manager around :func:`acquire_flock`; yields the held fd or ``None``.

    ``None`` means the lock was already held — the caller skips the wake rather
    than running a second writer.
    """
    fd = acquire_flock(path, blocking=blocking)
    try:
        yield fd
    finally:
        release_flock(fd)


# --------------------------------------------------------------------------- #
# budget & host caps
# --------------------------------------------------------------------------- #
def _as_float(value: Any, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return float(default)


def _as_int(value: Any, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return int(default)


@dataclass(frozen=True)
class Budget:
    """A lane's circuit-breaker budget: an hourly USD cap and a repeat-fail limit."""

    usd_per_hour: float = DEFAULT_BUDGET["usd_per_hour"]
    repeat_fail_limit: int = int(DEFAULT_BUDGET["repeat_fail_limit"])


def parse_budget(cfg: Mapping[str, Any] | None) -> Budget:
    """Normalise a lane-config ``budget`` block to a :class:`Budget`.

    Missing or non-numeric fields fall back to :data:`DEFAULT_BUDGET`; the
    values are clamped so a typo can never disable the breaker
    (``usd_per_hour >= 0``, ``repeat_fail_limit >= 1``).
    """
    raw = (cfg or {}).get("budget") or {}
    if not isinstance(raw, Mapping):
        raw = {}
    usd = _as_float(raw.get("usd_per_hour"), DEFAULT_BUDGET["usd_per_hour"])
    limit = _as_int(raw.get("repeat_fail_limit"), int(DEFAULT_BUDGET["repeat_fail_limit"]))
    return Budget(usd_per_hour=max(0.0, usd), repeat_fail_limit=max(1, limit))


@dataclass(frozen=True)
class Admission:
    """A host-cap verdict for one prospective wake."""

    ok: bool
    code: str | None = None
    detail: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {"ok": self.ok, "code": self.code, "detail": self.detail}


@dataclass(frozen=True)
class HostLimits:
    """The host-wide caps a supervisor enforces before it starts another worker.

    ``admits`` is a pure check over the caller's counts: it names no host, reads
    no disk and starts nothing.
    """

    max_concurrent_local_workers: int = 3
    max_local_workers_per_lane: int = 1
    min_free_disk_gib: float = 10.0
    targeted_tests_only: bool = True

    def validate(self) -> list[str]:
        """The declaration's problems, as messages; empty when well-formed."""
        errors: list[str] = []
        if self.max_concurrent_local_workers < 1:
            errors.append("maxConcurrentLocalWorkers must be at least 1")
        if self.max_local_workers_per_lane < 1:
            errors.append("maxLocalWorkersPerLane must be at least 1")
        if self.max_local_workers_per_lane > self.max_concurrent_local_workers:
            errors.append("maxLocalWorkersPerLane exceeds maxConcurrentLocalWorkers")
        if self.min_free_disk_gib < 0:
            errors.append("minFreeDiskGib must not be negative")
        return errors

    def admits(self, *, lane: str, running_by_lane: Mapping[str, int],
               free_disk_gib: float | None = None) -> Admission:
        """Whether one more worker for ``lane`` fits the caps.

        ``running_by_lane`` is the caller's observation of how many local
        workers are *currently* running per lane (this lane included). Disk is
        checked only when the caller supplies ``free_disk_gib``.
        """
        if free_disk_gib is not None and free_disk_gib < self.min_free_disk_gib:
            return Admission(False, "disk",
                             f"{free_disk_gib:.1f} GiB free is below the "
                             f"{self.min_free_disk_gib:.1f} GiB floor")
        counts = {str(name): int(count or 0) for name, count in (running_by_lane or {}).items()}
        if counts.get(str(lane), 0) >= self.max_local_workers_per_lane:
            return Admission(False, "lane-cap",
                             f"lane {lane!r} already runs "
                             f"{counts.get(str(lane), 0)} worker(s); per-lane cap is "
                             f"{self.max_local_workers_per_lane}")
        host_total = sum(counts.values())
        if host_total >= self.max_concurrent_local_workers:
            return Admission(False, "host-cap",
                             f"{host_total} local worker(s) running; host-wide cap is "
                             f"{self.max_concurrent_local_workers}")
        return Admission(True)


def parse_host_limits(cfg: Mapping[str, Any] | None) -> HostLimits:
    """Normalise a lane-config ``hostLimits`` block to a :class:`HostLimits`.

    Missing fields keep their defaults; unusable values are clamped to the
    defaults so an unreadable block never widens a cap.
    """
    defaults = HostLimits()
    raw = (cfg or {}).get("hostLimits") or {}
    if not isinstance(raw, Mapping):
        raw = {}
    concurrency = max(1, _as_int(raw.get("maxConcurrentLocalWorkers"),
                                 defaults.max_concurrent_local_workers))
    per_lane = max(1, _as_int(raw.get("maxLocalWorkersPerLane"),
                              defaults.max_local_workers_per_lane))
    disk = max(0.0, _as_float(raw.get("minFreeDiskGib"), defaults.min_free_disk_gib))
    targeted = raw.get("targetedTestsOnly")
    return HostLimits(
        max_concurrent_local_workers=concurrency,
        max_local_workers_per_lane=per_lane,
        min_free_disk_gib=disk,
        targeted_tests_only=bool(targeted) if isinstance(targeted, bool)
        else defaults.targeted_tests_only,
    )


# --------------------------------------------------------------------------- #
# the circuit breaker
# --------------------------------------------------------------------------- #
_NUM_RE = re.compile(r"\d+")
_WS_RE = re.compile(r"\s+")


def normalize_failure(text: str) -> str:
    """Normalise an error/failing-test blob so cosmetic churn does not break streaks.

    Digits (timings, pids, counts) collapse to ``#`` and whitespace is
    flattened, so ``timeout after 901s`` and ``timeout after 902s`` hash alike.
    """
    flat = _WS_RE.sub(" ", _NUM_RE.sub("#", (text or "").lower()))
    return flat.strip()


def failure_fingerprint(exit_code, stdout_tail: str = "", stderr_tail: str = "") -> str | None:
    """A stable hash of a failed wake, or ``None`` when the wake succeeded."""
    if exit_code in (0, None):
        return None
    blob = normalize_failure(f"{stderr_tail}\n{stdout_tail}")
    source = blob if blob else f"exit:{exit_code}"
    return hashlib.sha256(source.encode("utf-8")).hexdigest()[:16]


def _session_samples(path: Path, fallback: datetime):
    """Yield ``(timestamp, usd)`` for every assistant turn in one OMP JSONL."""
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            record = json.loads(line)
        except ValueError:
            continue
        if record.get("type") != "message":
            continue
        message = record.get("message") or {}
        if message.get("role") != "assistant":
            continue
        usage = message.get("usage") or {}
        cost = usage.get("cost") or {}
        yield (_parse_ts(record.get("timestamp")) or fallback), _as_float(
            (cost or {}).get("total"), 0.0)


def rolling_spend_usd(session_dir, *, now: datetime | None = None,
                      window_seconds: int = BREAKER_WINDOW_SECONDS) -> float:
    """Exact USD spent by a lane over the last ``window_seconds`` of its JSONL.

    Every ``*.jsonl`` under ``session_dir`` is scanned; a record without a
    usable timestamp falls back to the file mtime, so a wake is never silently
    dropped from the rolling total.
    """
    moment = now or datetime.now(timezone.utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    session_dir = Path(session_dir)
    if not session_dir.is_dir():
        return 0.0
    total = 0.0
    for path in sorted(session_dir.glob("*.jsonl")):
        try:
            fallback = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)
        except OSError:
            continue
        for timestamp, usd in _session_samples(path, fallback):
            age = (moment - timestamp).total_seconds()
            if 0 <= age <= window_seconds:
                total += usd
    return round(total, 8)


@dataclass
class BreakerDecision:
    """The circuit-breaker verdict for one lane observation."""

    breached: bool = False
    kind: str | None = None
    reason: str = ""
    reason_hash: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {"breached": self.breached, "kind": self.kind,
                "reason": self.reason, "reason_hash": self.reason_hash}


class CircuitBreaker:
    """Pause a lane when it burns its hourly budget or spins on one failure.

    Breach is ``rolling 1h USD > usd_per_hour`` **or** ``failure_streak >=
    repeat_fail_limit``. The alert ``operation_id`` is
    ``breaker:<lane>:<reason_hash>``, so a repeated breach of the same kind is
    de-duplicated by a notifier's receipt store.
    """

    def __init__(self, budget: Budget | Mapping[str, Any],
                 *, session_root, window_seconds: int = BREAKER_WINDOW_SECONDS):
        self.budget = budget if isinstance(budget, Budget) else parse_budget({"budget": budget})
        self.session_root = Path(session_root)
        self.window_seconds = window_seconds

    def session_dir(self, lane: str) -> Path:
        return self.session_root / lane

    def decide(self, *, rolling_1h_usd: float, failure_streak: int) -> BreakerDecision:
        """The verdict for an observed spend and failure streak (pure)."""
        usd_limit = self.budget.usd_per_hour
        fail_limit = self.budget.repeat_fail_limit
        if rolling_1h_usd > usd_limit:
            detail = (f"rolling 1h spend ${rolling_1h_usd:.4f} exceeds "
                      f"budget ${usd_limit:.4f}/h")
            return self._breach("budget", detail)
        if failure_streak >= fail_limit:
            detail = (f"{failure_streak} consecutive identical failures "
                      f"(limit {fail_limit})")
            return self._breach("repeat-failure", detail)
        return BreakerDecision()

    @staticmethod
    def _breach(kind: str, detail: str) -> BreakerDecision:
        digest = hashlib.sha256(f"{kind}:{detail}".encode("utf-8")).hexdigest()[:12]
        return BreakerDecision(breached=True, kind=kind, reason=f"[{kind}] {detail}",
                              reason_hash=digest)

    def observe(self, lane: str, *, exit_code, stdout_tail: str = "",
                stderr_tail: str = "", previous: Mapping[str, Any] | None = None,
                now: datetime | None = None) -> dict[str, Any]:
        """Fold one wake into the lane's breaker state and return the observation."""
        previous = previous or {}
        fingerprint = failure_fingerprint(exit_code, stdout_tail, stderr_tail)
        prev_hash = previous.get("last_failure_hash")
        prev_streak = _as_int(previous.get("failure_streak"), 0)
        if fingerprint is None:
            streak = 0
        elif fingerprint == prev_hash:
            streak = prev_streak + 1
        else:
            streak = 1
        spend = rolling_spend_usd(self.session_dir(lane), now=now,
                                  window_seconds=self.window_seconds)
        decision = self.decide(rolling_1h_usd=spend, failure_streak=streak)
        return {
            "last_failure_hash": fingerprint,
            "failure_streak": streak,
            "rolling_1h_usd": spend,
            "breached": decision.breached,
            "breaker_kind": decision.kind,
            "pause_reason": decision.reason or None,
            "reason_hash": decision.reason_hash,
            "failure_hash": fingerprint,
        }

    def alert(self, notifier, lane: str, observation: Mapping[str, Any]) -> dict[str, Any]:
        """Send the idempotent urgent alert for a breach through ``notifier``."""
        operation = f"breaker:{lane}:{observation.get('reason_hash') or 'unknown'}"
        return notifier.send(
            title=f"Lane auto-paused: {lane}",
            body=(observation.get("pause_reason") or "circuit breaker tripped"),
            severity="urgent",
            source_ref=f"lanes · {lane}",
            operation_id=operation,
        )


# --------------------------------------------------------------------------- #
# session JSONL: turns + exact token/USD rollup (read-only)
# --------------------------------------------------------------------------- #
def parse_session_usage(session_path) -> dict[str, Any]:
    """Roll up assistant turns and exact token/cost totals from an OMP JSONL."""
    tokens = {key: 0 for key in USAGE_KEYS}
    tokens["total"] = 0
    cost = {key: 0.0 for key in COST_KEYS}
    cost["total"] = 0.0
    turns = 0
    path = Path(session_path) if session_path else None
    if not path or not path.exists():
        return {"sessionPath": str(path) if path else None, "exists": False,
                "turns": 0, "tokens": tokens, "cost": cost}
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            record = json.loads(line)
        except ValueError:
            continue
        if record.get("type") != "message":
            continue
        message = record.get("message") or {}
        usage = message.get("usage")
        if message.get("role") != "assistant" or not isinstance(usage, Mapping):
            continue
        turns += 1
        for key in USAGE_KEYS:
            tokens[key] += _as_int(usage.get(key), 0)
        tokens["total"] += _as_int(usage.get("totalTokens"), 0)
        section = usage.get("cost") or {}
        for key in COST_KEYS:
            cost[key] = round(cost[key] + _as_float((section or {}).get(key), 0.0), 8)
        cost["total"] = round(cost["total"] + _as_float((section or {}).get("total"), 0.0), 8)
    return {"sessionPath": str(path), "exists": True, "turns": turns,
            "tokens": tokens, "cost": cost}


def carry_usage(recorded: Mapping[str, Any], session_path) -> dict[str, Any]:
    """The cumulative turns/tokens/USD to publish while a lane is *running*.

    Prefers the live session JSONL — the file the next wake would resume — and
    falls back to whatever the last recorded entry held, so publishing
    ``state="running"`` before the worker starts can never reset a lane's spend
    to zero mid-tick.
    """
    roll = parse_session_usage(session_path) if session_path else None
    source = roll if roll and roll.get("exists") else (recorded or {})
    return {field_name: source[field_name] for field_name in USAGE_FIELDS
            if field_name in source}


# --------------------------------------------------------------------------- #
# lane config
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class LaneConfig:
    """One lane's identity, its declared budget and its host caps."""

    name: str
    role: str = ""
    board: str = ""
    lead: str = ""
    release: str = ""
    brief: str = ""
    projects: tuple[str, ...] = ()
    focus: tuple[str, ...] = ()
    owner_holds: tuple[str, ...] = ()
    branch_policy: str = ""
    model: str = ""
    root: str = ""
    otto_dir: str = "otto"
    enabled: bool = True
    budget: Budget = field(default_factory=Budget)
    host_limits: HostLimits = field(default_factory=HostLimits)

    @classmethod
    def from_mapping(cls, lane: Mapping[str, Any], *, cfg: Mapping[str, Any] | None = None) -> "LaneConfig":
        """Build one lane from a lane-config entry, inheriting the document's caps."""
        cfg = cfg or {}
        merged = {"budget": lane.get("budget") or cfg.get("budget") or {},
                  "hostLimits": lane.get("hostLimits") or cfg.get("hostLimits") or {}}
        return cls(
            name=str(lane.get("name") or ""),
            role=str(lane.get("role") or ""),
            board=str(lane.get("board") or ""),
            lead=str(lane.get("lead") or cfg.get("lead") or ""),
            release=str(lane.get("release") or ""),
            brief=str(lane.get("brief") or ""),
            projects=tuple(str(p) for p in (lane.get("projects") or ())),
            focus=tuple(str(f) for f in (lane.get("focus") or ())),
            owner_holds=tuple(str(h) for h in (lane.get("ownerHolds") or ())),
            branch_policy=str(lane.get("branchPolicy") or ""),
            model=str(lane.get("model") or cfg.get("model") or ""),
            root=str(lane.get("root") or cfg.get("root") or ""),
            otto_dir=str(lane.get("otto_dir") or cfg.get("otto_dir") or "otto"),
            enabled=bool(lane.get("enabled", True)),
            budget=parse_budget(merged),
            host_limits=parse_host_limits(merged),
        )


def load_lane_config(path) -> dict[str, Any]:
    """Load and validate a lane-config JSON document, normalising its caps."""
    document = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(document, dict):
        raise ValueError(f"{path}: lane config must be a JSON object")
    lanes = document.get("lanes")
    if lanes is not None and not isinstance(lanes, list):
        raise ValueError(f"{path}: 'lanes' must be a list")
    document["budget"] = parse_budget(document).__dict__
    limits = parse_host_limits(document)
    errors = limits.validate()
    if errors:
        raise ValueError(f"{path}: " + "; ".join(errors))
    document["hostLimits"] = {
        "maxConcurrentLocalWorkers": limits.max_concurrent_local_workers,
        "maxLocalWorkersPerLane": limits.max_local_workers_per_lane,
        "minFreeDiskGib": limits.min_free_disk_gib,
        "targetedTestsOnly": limits.targeted_tests_only,
    }
    return document


def select_lanes(cfg: Mapping[str, Any], *, lane: str | None = None) -> list[LaneConfig]:
    """The configured lanes, as :class:`LaneConfig`, optionally narrowed to one."""
    lanes = [LaneConfig.from_mapping(entry, cfg=cfg)
             for entry in (cfg.get("lanes") or []) if isinstance(entry, Mapping)]
    if lane:
        lanes = [item for item in lanes if item.name == lane]
    return lanes


def control_dir_for(config_path, cfg: Mapping[str, Any] | None = None) -> Path:
    """Where lane state lives: the environment override, the config, or its directory.

    No operator path is baked in: the caller's config location is the default,
    and ``OTTO_LANE_CONTROL`` overrides it.
    """
    cfg = cfg or {}
    override = os.environ.get(CONTROL_ENV) or cfg.get("control")
    if override:
        return Path(str(override)).expanduser().resolve()
    return Path(config_path).expanduser().resolve().parent
