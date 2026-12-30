"""``otto.runtime.lanes`` — reusable primitives for a multi-lane supervisor.

A lane is one long-running orchestrator, woken on a cadence. This module holds
the pieces every supervisor needs and none of the policy a workspace owns:

* :func:`acquire_flock` / :func:`release_flock` / :func:`flock` — the single
  writer lock. A lane takes one lock; only the holder may drive it.
* :class:`CircuitBreaker` — pause a lane when it burns its ``usd_per_hour``
  budget or spins on one identical failure ``repeat_fail_limit`` times. It
  ships in ``observe`` mode (``would_have_paused``, never a pause) until the
  D5a observation week ends.
* :class:`HostLimits` — the host-wide caps (``maxConcurrentLocalWorkers``,
  ``maxLocalWorkersPerLane``, ``minFreeDiskGib``) enforced *before* a wake.
* :class:`LaneConfig` — the lane's identity and its declared budget/limits.
* :func:`lane_spend` / :func:`parse_session_usage` / :func:`carry_usage` — a
  lane's rolling spend and its cumulative turns/tokens/USD. All three read a
  session *tree* through :mod:`otto.accounting.session_reader`, so a lane's
  spend covers its nested subagents and advisors; an unreadable tree or an
  unpriced row reads ``unknown``, never ``$0.00`` (``D5a``).

Every observation is caller-supplied: no workspace, repository or operator
command is named here. The one read this module performs is the session file
its caller names, and it reaches no further than that tree.
Standard library only (Python 3.11+).
"""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# The origin-lineage session-tree reader (``CA-2``). ``otto.runtime`` and
# ``otto.accounting`` are one pack (``packs:runtime``), so this is a same-layer
# import the strata DAG (§2) allows — not a sibling-pack backedge.
from otto.accounting import session_reader

__all__ = [
    "DEFAULT_BUDGET",
    "BREAKER_WINDOW_SECONDS",
    "BREAKER_MODES",
    "OBSERVE_MODE",
    "ENFORCE_MODE",
    "DEFAULT_BREAKER_MODE",
    "OBSERVE_DAYS",
    "BASIS_OMP_WRITETIME",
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
    "parse_breaker_mode",
    "lane_spend",
    "rolling_spend_usd",
    "carry_usage",
    "atomic_write_json",
    "acquire_flock",
    "release_flock",
    "flock",
    "load_lane_config",
    "select_lanes",
    "read_lane_brief",
    "control_dir_for",
    # ``otto lanes`` command surface (IL-1), consolidated here from otto/lanes.py
    "DEFAULT_LAUNCH",
    "TAIL_LIMIT",
    "DEFAULT_TIMEOUT",
    "CommandNotifier",
    "add_arguments",
    "run_lanes_command",
    "add_accounting_arguments",
    "run_accounting_command",
]

#: The default hourly budget and identical-failure streak limit, and the window
#: over which the rolling spend is measured (one hour).
DEFAULT_BUDGET: dict[str, float] = {"usd_per_hour": 3.0, "repeat_fail_limit": 3}
BREAKER_WINDOW_SECONDS = 3600
#: The breaker's two modes (``CA-2``). ``observe`` is what ships first: it logs
#: ``would_have_paused`` and ``unpriced_share`` for the one-week rollout — whose
#: clock starts only once ``CA-5`` seeds ``pricing.yaml`` — and pauses nothing on
#: a budget or repeat-failure breach. ``enforce`` acts on the same verdicts. A
#: missing or unpriced reader pauses the lane in **both** modes: fail closed is
#: never optional (``D5a``).
OBSERVE_MODE = "observe"
ENFORCE_MODE = "enforce"
BREAKER_MODES: tuple[str, ...] = (OBSERVE_MODE, ENFORCE_MODE)
DEFAULT_BREAKER_MODE = OBSERVE_MODE
#: The rollout window the card fixes for the observation week.
OBSERVE_DAYS = 7
#: The cost basis a lane's written amount is recorded under. ``CA-5`` adds
#: ``otto_repriced`` beside it once ``pricing.yaml`` is seeded (``D5a``).
BASIS_OMP_WRITETIME = session_reader.BASIS_OMP_WRITETIME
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
    """A lane's circuit-breaker budget: an hourly USD cap and a repeat-fail limit.

    ``mode`` is the breaker's rollout mode (:data:`OBSERVE_MODE` by default):
    it travels with the budget block the lane config already declares, so a
    supervisor reaches it without a second configuration surface.
    """

    usd_per_hour: float = DEFAULT_BUDGET["usd_per_hour"]
    repeat_fail_limit: int = int(DEFAULT_BUDGET["repeat_fail_limit"])
    mode: str = DEFAULT_BREAKER_MODE


def parse_budget(cfg: Mapping[str, Any] | None) -> Budget:
    """Normalise a lane-config ``budget`` block to a :class:`Budget`.

    Missing or non-numeric fields fall back to :data:`DEFAULT_BUDGET`; the
    values are clamped so a typo can never disable the breaker
    (``usd_per_hour >= 0``, ``repeat_fail_limit >= 1``). A ``mode`` outside
    :data:`BREAKER_MODES` is refused rather than read as the default, because
    guessing it would mean guessing whether a lane may be paused.
    """
    raw = (cfg or {}).get("budget") or {}
    if not isinstance(raw, Mapping):
        raw = {}
    usd = _as_float(raw.get("usd_per_hour"), DEFAULT_BUDGET["usd_per_hour"])
    limit = _as_int(raw.get("repeat_fail_limit"), int(DEFAULT_BUDGET["repeat_fail_limit"]))
    return Budget(usd_per_hour=max(0.0, usd), repeat_fail_limit=max(1, limit),
                  mode=parse_breaker_mode(raw.get("mode")))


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


def lane_spend(session_dir, *, now: datetime | None = None,
               window_seconds: int = BREAKER_WINDOW_SECONDS) -> session_reader.LaneSpend:
    """A lane's spend over the last ``window_seconds``, or *unknown*.

    Reads through :mod:`otto.accounting.session_reader`, so the window covers
    the lane's whole session tree — the root transcript plus every subagent and
    ``__advisor`` JSONL — and a fork, branch copy or retry of one attempt is
    counted once. ``usd`` is ``None``, never a partial ``0.0``, as soon as a
    tree cannot be read or a row is unpriced (``D5a``).
    """
    return session_reader.lane_spend(session_dir, now=now, window_seconds=window_seconds)


def rolling_spend_usd(session_dir, *, now: datetime | None = None,
                      window_seconds: int = BREAKER_WINDOW_SECONDS) -> float | None:
    """The exact USD a lane spent in the window, or ``None`` when *unknown*.

    ``None`` is the honest answer for a window the reader could not price (a
    missing/unreadable tree, a shape the pin refuses, a row with no written
    cost) and it is **never** ``0.0``: an unknown spend must fail the caller
    safe rather than read as free (``D5a``). Use :func:`lane_spend` for the
    evidence beside it.
    """
    return lane_spend(session_dir, now=now, window_seconds=window_seconds).usd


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


def parse_breaker_mode(value: Any) -> str:
    """Normalise a declared breaker mode to ``observe``/``enforce``.

    ``observe`` is the default the card ships first; a word outside
    :data:`BREAKER_MODES` is refused rather than silently read as the default,
    because guessing here would mean guessing whether a lane may be paused.
    """
    if value is None:
        return DEFAULT_BREAKER_MODE
    if isinstance(value, str) and value.strip() in BREAKER_MODES:
        return value.strip()
    raise ValueError(f"breaker mode must be one of {', '.join(BREAKER_MODES)}: {value!r}")


class CircuitBreaker:
    """Pause a lane when it burns its hourly budget or spins on one failure.

    Breach is ``rolling 1h USD > usd_per_hour`` **or** ``failure_streak >=
    repeat_fail_limit``. The alert ``operation_id`` is
    ``breaker:<lane>:<reason_hash>``, so a repeated breach of the same kind is
    de-duplicated by a notifier's receipt store.

    The breaker ships first in :data:`OBSERVE_MODE` (``CA-2``): a budget or
    repeat-failure breach is recorded — ``would_have_paused: true`` — and
    pauses nothing, which is how the one-week rollout is measured without
    stopping real lanes. A spend the reader could not price is different: it is
    ``loud-unknown``, it pauses the lane in **both** modes and it alerts on the
    unpriced child (``D5a``) — an under-count is never allowed to continue.
    """

    def __init__(self, budget: Budget | Mapping[str, Any],
                 *, session_root, window_seconds: int = BREAKER_WINDOW_SECONDS,
                 mode: Any = None):
        self.budget = budget if isinstance(budget, Budget) else parse_budget({"budget": budget})
        self.session_root = Path(session_root)
        self.window_seconds = window_seconds
        self.mode = self.budget.mode if mode is None else parse_breaker_mode(mode)

    @property
    def observes_only(self) -> bool:
        """Whether a budget/repeat breach is logged rather than acted on."""
        return self.mode != ENFORCE_MODE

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
        spend = lane_spend(self.session_dir(lane), now=now,
                           window_seconds=self.window_seconds)
        # An unpriceable window is its own verdict, not a zero to then compare.
        loud = None
        if not spend.known:
            loud = self._breach("loud-unknown", self._unknown_detail(spend))
        decision = (self.decide(rolling_1h_usd=spend.usd, failure_streak=streak)
                    if spend.known else BreakerDecision())
        would_have_paused = bool(loud) or decision.breached
        breached = bool(loud) or (decision.breached and not self.observes_only)
        verdict = loud or decision
        return {
            "last_failure_hash": fingerprint,
            "failure_streak": streak,
            "rolling_1h_usd": spend.usd,
            "known": spend.known,
            "basis": BASIS_OMP_WRITETIME,
            "turns": spend.turns,
            "unpriced": list(spend.unpriced),
            "unpriced_share": spend.unpriced_share,
            "unknown": list(spend.unknown),
            "quarantined": [item.as_dict() for item in spend.quarantined],
            "would_have_paused": would_have_paused,
            "breaker_mode": self.mode,
            "breached": breached,
            "breaker_kind": verdict.kind,
            "pause_reason": verdict.reason or None,
            "reason_hash": verdict.reason_hash,
            "failure_hash": fingerprint,
        }

    @staticmethod
    def _unknown_detail(spend: session_reader.LaneSpend) -> str:
        """Why this window cannot be priced, naming the unpriced rows."""
        reason = "; ".join(spend.unknown) or "session spend is unknown"
        if spend.unpriced:
            children = ", ".join(spend.unpriced[:5])
            more = "" if len(spend.unpriced) <= 5 else f" (+{len(spend.unpriced) - 5} more)"
            reason = f"{reason}; unpriced child row(s): {children}{more}"
        return reason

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
# session tree: turns + exact token/USD rollup (read-only)
# --------------------------------------------------------------------------- #
def _usage_shell(path, *, exists: bool, unknown: Sequence[str] = ()) -> dict[str, Any]:
    """A zero-turn rollup whose amount is *unknown*, never ``$0.00`` (D5a)."""
    tokens = {key: 0 for key in USAGE_KEYS}
    tokens["total"] = 0
    cost = {key: 0.0 for key in COST_KEYS}
    cost["total"] = None
    return {"sessionPath": str(path) if path else None, "exists": exists, "turns": 0,
            "tokens": tokens, "cost": cost, "unpriced": [], "unpriced_share": 0.0,
            "unknown": list(unknown)}


def parse_session_usage(session_path) -> dict[str, Any]:
    """Roll up one session *tree* — the root plus its subagents and advisors.

    The reader is :mod:`otto.accounting.session_reader`, so a lane's spend
    covers its children, a retry or fork of one attempt is counted once, and a
    divergent collision is quarantined rather than summed. A missing or
    unreadable file, and a shape the OMP 17.4.0 pin refuses, come back as
    ``unknown`` — ``cost["total"] is None`` — never ``$0.00`` (``D5a``).
    """
    path = Path(session_path) if session_path else None
    if path is None:
        return _usage_shell(None, exists=False, unknown=("no session path recorded",))
    try:
        return session_reader.session_usage(path)
    except session_reader.MissingReaderError as exc:
        return _usage_shell(path, exists=False, unknown=(str(exc),))
    except session_reader.SessionShapeError as exc:
        return _usage_shell(path, exists=True, unknown=(str(exc),))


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


# ===========================================================================
# ``otto lanes`` command surface (IL-1).  Consolidated here from the former
# top-level ``otto/lanes.py`` so there is one ``lanes`` home (P3-3).
# ===========================================================================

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


def read_lane_brief(lane: LaneConfig, workspace: Path | str) -> str | None:
    """A lane's declared brief text, or ``None`` when the lane names no brief.

    A brief is whichever file the lane names (``brief`` in the config), resolved
    against ``workspace`` when relative. This is the one reader of that file: the
    supervisor reads it to decide whether the lane may launch, and the launcher
    reads it to pipe it, so the two can never read different paths. A declared
    brief that cannot be read raises :class:`OSError` or :class:`ValueError`
    (undecodable bytes) rather than reading as empty.
    """
    candidate = lane.brief.strip()
    if not candidate:
        return None
    path = Path(candidate)
    if not path.is_absolute():
        path = Path(workspace) / path
    return path.read_text(encoding="utf-8")


def _launch_text(lane: LaneConfig, workspace: Path) -> str:
    """The text piped to a lane's launch command: its declared brief file, or ``""``.

    Otto renders a brief elsewhere (``otto launch``, ``otto wake-role``) and this
    command only carries it. A lane with no declared brief gets empty stdin (the
    launch command may render its own from the environment); a declared brief
    the supervisor has just admitted is read, never swallowed.
    """
    return read_lane_brief(lane, workspace) or ""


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
    from .supervisor import LaneRun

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
            argv, text=_launch_text(lane, workspace), cwd=cwd, timeout=timeout, env=env)
        return LaneRun(exit_code=int(code), stdout_tail=_tail(out), stderr_tail=_tail(err),
                       duration_sec=round(seconds, 3), started_at=started, finished_at=_stamp())

    return launch


def run_lanes_command(args, *, runner: Runner | None = None, notifier: Any = None) -> int:
    """``otto lanes``: run every configured lane once and print the record.

    Exit 0 when a pass ran (a failing lane is recorded, not a command failure),
    1 on a refused or unreadable config, 3 when another pass holds the lock.
    """
    from .supervisor import Supervisor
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
        workspace=workspace, model=args.model or cfg.get("model"))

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
        breaker = row.get("breaker") or {}
        ruling = f" — {breaker['pause_reason']}" if breaker.get("pause_reason") else ""
        print(f"  {name}: {state}{(' (' + detail + ')') if detail else ''}"
              f"{_breaker_note(breaker)}{ruling}")


def _breaker_note(breaker: Mapping[str, Any]) -> str:
    """The observe-mode marker for one lane row, so nothing runs unrecorded."""
    if not breaker:
        return ""
    notes = []
    if breaker.get("would_have_paused") and not breaker.get("breached"):
        notes.append("would-have-paused")
    if breaker.get("unknown"):
        notes.append("loud-unknown")
    if breaker.get("unpriced_share"):
        notes.append(f"unpriced {float(breaker['unpriced_share']):.0%}")
    return f" [{', '.join(notes)}]" if notes else ""


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def add_arguments(commands) -> None:
    """Register ``otto lanes`` on the top-level subparser group."""
    lanes = commands.add_parser(
        "lanes", help="run every configured lane once under one lock, breaker and budget",
        epilog=("Reads a lane config, runs each enabled lane's launch command with its "
                "brief on stdin, and writes the lane-status.json the Lead's digest reads. "
                "A lane whose declared brief is not a running otto-schedule "
                "declaration (or cannot be read) is recorded, not launched. "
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


# --------------------------------------------------------------------------- #
# ``otto accounting`` — the reader's argv surface (CA-2)
# --------------------------------------------------------------------------- #
# ``cli/`` may import only the seam it already holds — ``otto.runtime.lanes``,
# the one lazy edge the P3-1 strata DAG baselines — and ``otto.runtime`` and
# ``otto.accounting`` are one pack (``packs:runtime``), so the ``otto
# accounting`` verbs are registered from here while the reader owns what they
# mean (:mod:`otto.accounting.session_reader`).
def add_accounting_arguments(commands) -> None:
    """Register ``otto accounting`` — ``ingest-local`` and ``session-usage``."""
    session_reader.add_arguments(commands)


def run_accounting_command(args) -> int:
    """Run ``otto accounting``; ``1`` when a read failed loudly, else ``0``."""
    return session_reader.run_command(args)
