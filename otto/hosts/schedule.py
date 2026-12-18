"""Host-independent declared-slot planning (HB-1 §6.4).

The input is a normalized workspace slot table, not a second reader of
workspace Markdown. Neither generating a plan nor diagnosing a recorded
installation installs a native task or proves a scheduled fire.
"""
from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def _required_text(row, name):
    value = row.get(name)
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        raise ValueError(f"slot {name} must be a nonempty exact string")
    return value


def _minutes(value):
    if (not isinstance(value, list) or not value or
            any(type(n) is not int or not 0 <= n < 60 for n in value)
            or len(set(value)) != len(value)):
        raise ValueError("slot due_minutes must be distinct integers in 0..59")
    return sorted(value)


@dataclass(frozen=True)
class SchedulePlan:
    role: str
    run: str
    binding_id: str
    generation: int
    session: str
    timezone: str
    recurrence: str
    due_minutes: tuple[int, ...]
    scope: str
    check_in: str
    resource_policy: str
    schedule_version: str

    def semantic(self):
        return {"timezone": self.timezone, "recurrence": self.recurrence,
                "due_minutes": list(self.due_minutes), "scope": self.scope,
                "check_in": self.check_in, "resource_policy": self.resource_policy}

    def identity(self):
        return {"role": self.role, "run": self.run, "binding_id": self.binding_id,
                "generation": self.generation, "session": self.session}

    def to_dict(self):
        minutes = ",".join(str(n) for n in self.due_minutes)
        times = ", ".join(f":{n:02d}" for n in self.due_minutes)
        cadence = f"Every hour at {times} ({self.timezone})."
        prompt = (f"{self.role} / {self.session}: {cadence} "
                  f"Active scope: {self.scope}. Check-in: {self.check_in}. "
                  f"Resource policy: {self.resource_policy}. "
                  "Serve each declared slot once even if late; no check-ins between slots.")
        return {**self.identity(), **self.semantic(), "schedule_version": self.schedule_version,
                "cadence": cadence, "launch_prompt": prompt,
                # Explicit dialects, never claims of installation. Timezone
                # is a separate required setting (not encoded by cron).
                "representations": {"cron5": f"{minutes} * * * *",
                                    "cron6": f"0 {minutes} * * * *",
                                    "rrule": f"FREQ=HOURLY;BYMINUTE={minutes};BYSECOND=0"},
                "native_installation": "unsupported"}


def plan_schedule(binding, table):
    """Select exactly one declared row for the exact run/role/session binding.

    Table schema: {"slots": [{role, run, binding_id, generation, session,
    timezone, recurrence="hourly", due_minutes, scope, check_in,
    resource_policy}]}. Consumers normalize their own declarations into it.
    No inferred cadence, timezone, role, generation or fallback row.
    """
    if not isinstance(table, dict) or not isinstance(table.get("slots"), list):
        raise ValueError("a declared slot table with a slots list is required")
    expected = {"role": binding.actor, "run": binding.run,
                "binding_id": binding.binding_id, "generation": binding.generation,
                "session": binding.session}
    if (any(not isinstance(expected[k], str) or not expected[k].strip()
            for k in ("role", "run", "binding_id", "session"))
            or type(binding.generation) is not int or binding.generation < 1):
        raise ValueError("schedule requires exact run, role, binding generation and assigned session")
    rows = table["slots"]
    if any(not isinstance(row, dict) for row in rows):
        raise ValueError("malformed slot table row")
    # Ambiguous declarations for the same binding/generation cannot be
    # resolved by silently choosing the row matching the current session.
    candidates = [row for row in rows if row.get("binding_id") == binding.binding_id
                  and row.get("generation") == binding.generation]
    if len(candidates) != 1 or any(candidates[0].get(k) != v for k, v in expected.items()):
        raise ValueError("missing, ambiguous or conflicting exact slot binding")
    row = candidates[0]
    if type(row.get("generation")) is not int:
        raise ValueError("slot generation must be an integer")
    timezone = _required_text(row, "timezone")
    try:
        ZoneInfo(timezone)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ValueError(f"unknown declared timezone {timezone!r}") from exc
    if row.get("recurrence") != "hourly":
        raise ValueError("unsupported recurrence; only declared hourly due minutes are implemented")
    pointer = _required_text(row, "check_in")
    if len(pointer.splitlines()) != 1:
        raise ValueError("check_in must be the declared one-line pointer")
    semantics = {**expected, "timezone": timezone, "recurrence": "hourly",
                 "due_minutes": _minutes(row.get("due_minutes")),
                 "scope": _required_text(row, "scope"), "check_in": pointer,
                 "resource_policy": _required_text(row, "resource_policy")}
    # Digest the complete selected semantic declaration, including its writer
    # and resource policy. Changing another role cannot drift this schedule.
    digest = hashlib.sha256(json.dumps(semantics, ensure_ascii=False,
        sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
    return SchedulePlan(**{**semantics, "due_minutes": tuple(semantics["due_minutes"])},
                        schedule_version=digest)


def _native_minutes(dialect, expression):
    """Decode only supported fixed-hour dialects; no guessed cron semantics."""
    if not isinstance(expression, str):
        raise ValueError("missing native scheduler expression")
    if dialect == "cron5":
        parts = expression.split()
        if len(parts) != 5 or parts[1:] != ["*"] * 4:
            raise ValueError("native cron5 is not the declared hourly form")
        minutes = parts[0]
    elif dialect == "cron6":
        parts = expression.split()
        if len(parts) != 6 or parts[0] != "0" or parts[2:] != ["*"] * 4:
            raise ValueError("native cron6 is not the declared seconds-first hourly form")
        minutes = parts[1]
    elif dialect == "rrule":
        parts = expression.split(";")
        fields = dict(p.split("=", 1) for p in parts)
        if (len(parts) != 3 or set(fields) != {"FREQ", "BYMINUTE", "BYSECOND"}
                or fields["FREQ"] != "HOURLY" or fields["BYSECOND"] != "0"):
            raise ValueError("native recurrence is not the declared hourly form")
        minutes = fields["BYMINUTE"]
    else:
        raise ValueError("unqualified native scheduler dialect")
    if not all(n.isascii() and n.isdigit() for n in minutes.split(",")):
        raise ValueError("native minutes are not explicit due minutes")
    return _minutes([int(n) for n in minutes.split(",")])


def installation_observation_error(plan, observed):
    """Validate existence evidence, independently of schedule conformity.

    At the trusted-controller boundary an independently verified native task
    with an exact binding, evidence source and observation time must remain
    accountable even if its cadence drifts or its semantics are unreadable.
    An unrelated task or an unverified observation cannot establish custody.
    """
    if not isinstance(observed, dict):
        return {"status": "unknown", "reason": "no native scheduler readback"}
    if not all(isinstance(observed.get(k), str) and observed[k].strip()
               for k in ("native_id", "evidence")):
        return {"status": "unknown", "reason": "native scheduler id or readback evidence is missing"}
    if readback_time(observed) is None:
        return {"status": "unknown", "native_id": observed["native_id"],
                "reason": "native scheduler readback time is missing or invalid"}
    conflicts = [k for k, v in plan.identity().items()
                 if observed.get(k) != v or (k == "generation" and type(observed[k]) is not int)]
    if conflicts:
        return {"status": "unknown", "native_id": observed["native_id"],
                "reason": "native scheduler readback does not establish the exact binding",
                "mismatches": conflicts}
    return None


def diagnose_schedule(plan, observed):
    """Compare an actual scheduler readback/receipt with the expected plan.

    Readback is normalized by an evidenced scheduler or trusted controller;
    it must include native id, observed semantic settings, version and
    evidence source. A digest alone, expected spec alone, or a stale receipt
    cannot prove that the current native schedule matches. An exact native
    installation can be known to exist without proving conformity.
    """
    error = installation_observation_error(plan, observed)
    if error is not None:
        return error
    expected = {**plan.semantic(), "schedule_version": plan.schedule_version}
    missing = [k for k in (*expected, "dialect", "native_expression") if k not in observed]
    if missing:
        return {"status": "unknown", "native_id": observed["native_id"],
                "reason": "incomplete native readback", "missing": missing}
    actual = dict(observed)
    try:
        actual["due_minutes"] = _minutes(actual["due_minutes"])
    except ValueError:
        pass
    mismatches = [k for k, v in expected.items()
                  if actual[k] != v]
    if actual["dialect"] not in ("cron5", "cron6", "rrule"):
        return {"status": "unknown", "native_id": observed["native_id"],
                "reason": "unqualified native scheduler dialect"}
    try:
        if _native_minutes(actual["dialect"], actual["native_expression"]) != list(plan.due_minutes):
            mismatches.append("native_expression")
    except (ValueError, KeyError, TypeError):
        mismatches.append("native_expression")
    if mismatches:
        return {"status": "drift", "native_id": observed["native_id"],
                "reason": "installed schedule differs from the declared slot; not host lateness",
                "mismatches": mismatches, "expected_version": plan.schedule_version,
                "observed_version": observed["schedule_version"]}
    return {"status": "match", "native_id": observed["native_id"],
            "schedule_version": plan.schedule_version, "evidence": observed["evidence"],
            "observed_at": observed["observed_at"],
            "reason": "supplied native scheduler readback matches; scheduled-fire proof is separate"}


def readback_time(value):
    """Return a usable native observation time, never an inferred freshness."""
    at = value.get("observed_at") if isinstance(value, dict) else None
    if type(at) in (int, float):
        try:
            if math.isfinite(at) and at > 0:
                return at
        except OverflowError:
            pass
    return None


def diagnose_installation(plan, observed=None, *, recorded=None, disposition=None,
                           binding_created_at=None):
    """Diagnose explicit readback against the durable installation frontier.

    This is read-only. A supplied file is evidence only of its own observation;
    it cannot override newer durable observations or a release/rebind. A
    replay of the current stored receipt is historical agreement, not a new
    native observation. A newer independently verified observation of the same
    native task may establish a match, without claiming native installation.
    """
    diagnosis = diagnose_schedule(plan, observed if observed is not None else recorded)
    if disposition is not None:
        disposed_at, installed_at = readback_time(disposition), readback_time(recorded)
        if disposed_at is not None and installed_at is not None and installed_at > disposed_at:
            return {"status": "unknown", "historical_status": diagnosis["status"],
                    "reason": "newer verified installation contradicts the prior schedule disposition; "
                              "handover requires fresh disable/rebind evidence",
                    "source": "contradictory recorded readback", "disposition": disposition.get("state"),
                    "frontier_at": installed_at}
        return {"status": "unknown", "historical_status": diagnosis["status"],
                "reason": "generation has a durable schedule release/rebind receipt; "
                          "no current installation can be asserted for this generation",
                "source": "schedule handover receipt", "disposition": disposition.get("state"),
                "frontier_at": readback_time(disposition)}
    if observed is None:
        if recorded is not None:
            diagnosis["source"] = "recorded readback, not a fresh native observation"
            if diagnosis["status"] == "match":
                diagnosis["historical_status"] = "match"
                diagnosis["status"] = "unknown"
                diagnosis["reason"] = "last recorded schedule matched; current native readback unavailable"
        return diagnosis
    at = readback_time(observed)
    if at is None:
        return diagnosis
    if binding_created_at is not None and at < binding_created_at:
        return {"status": "unknown", "historical_status": diagnosis["status"],
                "observed_at": at, "reason": "readback predates the binding"}
    if recorded is not None:
        frontier = readback_time(recorded)
        reason = None
        if frontier is None:
            reason = "durable installation frontier has no usable observation time"
        elif at < frontier:
            reason = "supplied scheduler readback is stale relative to newer durable evidence"
        elif at == frontier:
            reason = ("supplied readback replays the durable observation, not current native evidence"
                      if observed == recorded else
                      "supplied readback contradicts the durable observation at the same time")
        elif observed.get("native_id") != recorded.get("native_id"):
            reason = "different native scheduler task without a release/rebind receipt"
        if reason:
            return {"status": "unknown", "reason": reason,
                    "historical_status": diagnosis["status"], "observed_at": at,
                    "frontier_at": frontier,
                    "recorded_native_id": recorded.get("native_id"),
                    "recorded_status": diagnose_schedule(plan, recorded)["status"]}
    diagnosis["source"] = "supplied native scheduler readback"
    return diagnosis


def schedule_result(binding, table, installed=None, *, recorded=None, disposition=None):
    plan = plan_schedule(binding, table)
    return {"plan": plan.to_dict(), "installation": diagnose_installation(
                plan, installed, recorded=recorded, disposition=disposition,
                binding_created_at=binding.created_at),
            "native_status": "unsupported",
            "next_mover": "the assigned scheduler owner: install and verify native readback"}


def native_installation(plan, *, backend="systemd-user", name=None, command=None,
                        paths=None, working_dir=None, timeout_sec=None,
                        log_path=None, lock_path=None):
    """The Linux/EC2 native install spec for this declared plan (read-only).

    Declared-slot planning is host-independent and installs nothing: the
    returned spec is exactly what ``otto schedule add`` writes on a Linux or
    AWS EC2 host. Its cadence comes from the plan's own declared due minutes,
    never a guessed interval. Imported lazily so planning keeps no scheduler
    dependency.
    """
    from . import linux_scheduler
    options = {} if timeout_sec is None else {"timeout_sec": timeout_sec}
    return linux_scheduler.spec_for_plan(
        plan, backend=backend, name=name, command=command, paths=paths,
        working_dir=working_dir, log_path=log_path, lock_path=lock_path, **options)
