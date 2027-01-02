"""One foreground scheduler. Only the coordinator writes the control ref.

A control CAS records the debts, watermarks and occupied targets *before*
submitting any work. A worker owns one schedule fence until its final CAS.
After a crash the coordinator joins those receipts back to the outstanding
admissions; it never infers non-launch from a missing child or local file.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import sys
import time
import uuid
from concurrent.futures import Future, ThreadPoolExecutor, wait
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Callable, Mapping

from ..core import tool_readiness as readiness
from .cas import ControllerGit, ControllerRefused, canonical_utc_slot
from .fence import AMBIGUOUS, COMPLETED, DEFERRED_NO_LAUNCH, FAILED, RESERVED, ScheduleSlotKey
from .runner import (ControllerRunner, RecoveryRun, ScheduleSpec, ShellLauncher, _flag_value,
                     _iso, _notification, _parse_ts, job_id_for)

CONTROL_REF = "refs/otto/coordination/controller"
TICK_SECONDS = 30
RETRY_SECONDS = 60
COOLDOWN_SECONDS = 180
#: How many occurrences one operator recovery pass attempts when the operator
#: names no bound. The scan is never bounded this way — only the attempts are.
RECOVERY_PAGE = 10
_JOB_ID = re.compile(r"[0-9a-f]{32}")
_COMMAND_ID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")


def _resolution(reconcile: str | None, absent: str | None) -> dict:
    """Parse a job identity or an explicit selector for a legacy unidentified import."""
    key, sep, value = (reconcile if reconcile is not None else absent or "").partition("=")
    if bool(sep) != (reconcile is not None):
        raise ControllerRefused("invalid recovery argument")
    selector = None
    if _JOB_ID.fullmatch(key):
        job, command = key, value
    else:
        if not (key.startswith("intent:") and key[7:]):
            sid, _, slot = key.rpartition("@")
            if not sid or canonical_utc_slot(slot) != slot:
                raise ControllerRefused("invalid reservation selector")
        selector = key
        job, _, command = value.partition(":")
        if reconcile is not None and not _JOB_ID.fullmatch(job):
            raise ControllerRefused("reservation reconciliation needs JOB_ID:COMMAND_ID")
    if reconcile is not None and not _COMMAND_ID.fullmatch(command):
        raise ControllerRefused("invalid command identity")
    return {"selector": selector, "job_id": job, "command_id": command}


def _resolve_active(active: dict, resolution: dict) -> str:
    selector = resolution.get("selector")
    job_id = resolution["job_id"]
    if selector:
        matches = [sid for sid, job in active.items() if job.get("imported") and not job["job_id"]
                   and selector in (f"{sid}@{job['slot']}", f"intent:{job['intent_id']}")]
        if len(matches) == 1:
            command = active[matches[0]].get("command_id")
            if (command and command != resolution["command_id"]) or any(
                    job_id and (job["job_id"] == job_id or job.get("command_id") == resolution["command_id"])
                    for sid, job in active.items() if sid != matches[0]):
                raise ControllerRefused("conflicting reservation identity")
    else:
        matches = [sid for sid, job in active.items()
                   if job_id and job["job_id"] == job_id and not job.get("command_id")
                   and job.get("reason") in ("lookup_unsupported", "lookup_failed", "submission_unconfirmed")]
    if len(matches) != 1:
        raise ControllerRefused("no unique unresolved job for reconciliation")
    return matches[0]


def _adapter(module: str, action: str, payload: dict, timeout: int, env: dict) -> dict:
    """The only maintenance boundary. Never log the payload or child output."""
    proc = subprocess.Popen(
        [sys.executable, "-m", f"deploy.aws.controller.{module}", action],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        start_new_session=True, text=True, env={**os.environ, **env})
    try:
        output, _ = proc.communicate(json.dumps(payload), timeout=timeout)
    except subprocess.TimeoutExpired:
        ShellLauncher._kill_group(proc)
        proc.wait(timeout=5)
        raise
    if proc.returncode:
        raise ControllerRefused(f"{module} {action} failed")
    receipt = json.loads(output)
    if not isinstance(receipt, dict):
        raise ControllerRefused(f"{module} {action} returned no receipt")
    return receipt


def loaded_release(prefix: str | os.PathLike[str] | None = None) -> dict[str, str] | None:
    """The staged release this process was started from, read once at startup.

    ``install.sh`` swaps ``/opt/otto/current`` without restarting the unit, so the
    symlink names the *next* release, not the running one. The unit starts
    ``<current>/venv/bin/python``; resolving ``sys.prefix`` here, before any swap
    can happen, pins the release directory this process really imported, and its
    ``.bundle.sha256`` stamp is the digest ``install.sh`` verified. ``None`` for a
    process not started from a staged release (a checkout, a test).
    """
    try:
        release = Path(os.path.realpath(prefix if prefix is not None else Path(sys.prefix).parent))
        digest = (release / ".bundle.sha256").read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return {"name": release.name, "bundle_sha256": digest} if digest else None


def _owe(row: dict, slot: str) -> None:
    """One outstanding poll/clock. Board asks live in the intake journal."""
    old = row.get("owed")
    if old and old != slot:
        missed = row.setdefault("missed", {"first": min(old, slot), "count": 0})
        missed.update(count=missed["count"] + 1, last=min(old, slot))
    row["owed"] = max(slot, old or slot)


def _validate_debt(sid: str, item: Mapping[str, Any]) -> None:
    """Imported debt is retry authority only with the attempt's own non-launch proof.

    An ``owed`` occurrence reopens a slot the relay deferred, so — exactly as
    :meth:`GitCasScheduleFence.record_outcome` requires ``no_launch_evidence``
    for a ``deferred_no_launch`` row — the handoff must name the attempt and
    carry affirmative evidence that nothing ran. A debt with no intent, no
    proof, a mismatched intent, a wrong outcome or any truthy launch indicator
    is refused, never admitted as an unexplained occurrence.
    """
    intent = item.get("intent_id")
    if not isinstance(intent, str) or not intent.strip():
        raise ControllerRefused(f"{sid}: imported debt needs the intent_id it belongs to")
    evidence = item.get("no_launch_evidence")
    if not isinstance(evidence, Mapping) or not evidence:
        raise ControllerRefused(f"{sid}: imported debt needs no_launch_evidence; a deferral "
                                "without proof nothing ran is not retry authority")
    if str(evidence.get("outcome") or "") != DEFERRED_NO_LAUNCH:
        raise ControllerRefused(f"{sid}: no_launch_evidence must record "
                                f"outcome={DEFERRED_NO_LAUNCH!r}")
    if evidence.get("woke") is not False or evidence.get("adopted") is not False:
        raise ControllerRefused(f"{sid}: no_launch_evidence must assert woke=False and adopted=False")
    if evidence.get("intent_id") != intent:
        raise ControllerRefused(f"{sid}: no_launch_evidence belongs to another attempt")


def _seed(handoff: dict, specs: dict[str, ScheduleSpec]) -> dict:
    frozen = canonical_utc_slot(handoff["frozen_at"])
    state: dict[str, Any] = {
        "version": 1, "frozen_at": frozen, "held_hosts": list(handoff["held_hosts"]),
        "active": {}, "pending": {}, "delivered": {}, "clocks": {}, "cooldown": {},
        "schedules": {sid: {"last_classified_utc": frozen} for sid in specs}}
    job_ids, intent_ids, commands = set(), set(), set()
    for item in handoff["adopted"]:
        sid, target = item["schedule_id"], item["target_instance"]
        if not target or target != specs[sid].target:
            raise ControllerRefused("adopted target mismatch")
        job, command = item.get("job_id"), item.get("command_id")
        if not isinstance(job, str) or not _JOB_ID.fullmatch(job):
            raise ControllerRefused(f"{sid}: resolve reservation before handoff")
        if command is not None and (not isinstance(command, str) or not _COMMAND_ID.fullmatch(command)):
            raise ControllerRefused(f"{sid}: invalid adopted command")
        intent = item.get("intent_id") or job
        if (sid in state["active"] or job in job_ids or intent in intent_ids
                or (command and command in commands)):
            raise ControllerRefused("conflicting adopted jobs")
        job_ids.add(job)
        intent_ids.add(intent)
        commands.add(command)
        key = ScheduleSlotKey.from_dict(item)
        if key.canonical_utc_slot > frozen:
            raise ControllerRefused("adopted slot is after the cut line")
        if not command and target not in state["held_hosts"]:
            state["held_hosts"].append(target)
        state["active"][sid] = {
            "slot": key.canonical_utc_slot, "target": target, "job_id": job,
            "command_id": command, "intent_id": intent, "imported": True}
    for item in handoff["owed"]:
        sid, slot = item["schedule_id"], canonical_utc_slot(item["canonical_utc_slot"])
        if slot > frozen or state["active"].get(sid, {}).get("slot") == slot:
            raise ControllerRefused("invalid handoff debt")
        _validate_debt(sid, item)
        _owe(state["schedules"][sid], slot)
    return state


class ControllerService:
    """The single advancing writer. A tick never joins a running launch."""

    def __init__(self, runner: ControllerRunner, handoff: dict, *, adapter: Callable = _adapter):
        if runner.mode != "live":
            raise ControllerRefused("--serve requires live mode")
        self.runner = runner
        self.specs = {s.schedule_id: s for s in runner.schedules}
        for spec in self.specs.values():
            if spec.enabled:
                spec.adapter_argv()
        self.handoff = handoff
        self.cap = runner.launcher.max_in_flight
        self.control = ControllerGit(runner.fence.remote, ref=CONTROL_REF)
        self.adapter = adapter
        self.pool = ThreadPoolExecutor(self.cap, thread_name_prefix="job")
        # Only read/publish/drain hooks use these threads. A private inbox
        # invocation is a job and must instead occupy one of the four slots.
        self.io = ThreadPoolExecutor(4, thread_name_prefix="maintenance")
        self.jobs: dict[str, Future] = {}
        self.hooks: dict[str, Future] = {}
        self.invocation: Future | None = None
        self.inbox_pending = False
        self.next_sweep = ""
        self.delivery = None
        self.started = False
        self.release = loaded_release()

    def close(self) -> None:
        self.pool.shutdown()
        self.io.shutdown()
        self.control.close()
        self.runner.launcher.close()

    def _read(self, now: datetime) -> tuple[str | None, dict]:
        sha, blobs = self.control.read_tree()
        if sha is None:
            if self.started:
                raise ControllerRefused("controller ref disappeared")
            state = _seed(self.handoff, self.specs)
        else:
            state = json.loads(blobs["control.json"])
            if (state["version"] != 1 or state["frozen_at"] != self.handoff["frozen_at"]
                    or state["schedules"].keys() != self.specs.keys()):
                raise ControllerRefused("controller handoff or schedule set changed")
            if state["holder"] != self.runner.holder and state["lease_until"] >= _iso(now):
                raise ControllerRefused("another controller holds the control ref")
        if len(state["active"]) > self.cap:
            raise ControllerRefused("adopted jobs exceed configured capacity")
        for sid, job in state["active"].items():
            if job["target"] != self.specs[sid].target:
                raise ControllerRefused("active target binding changed")
        return sha, state

    def _recover_observations(self, state, now, selected, results):
        """Close orphaned local effects before charging capacity for the next admission.

        A digest may already have been delivered. Neither observation starts
        a remote job, so there is nothing to poll and no safe reason to replay.
        """
        for sid, spec in self.specs.items():
            job = state["active"].get(sid)
            if (not job or sid in self.jobs or job.get("imported") or job["target"]
                    or (selected is not None and sid not in selected) or spec.adapter != "observe"):
                continue
            key = ScheduleSlotKey(sid, job["slot"])
            fence = self.runner.fence_for(sid)
            existing = fence.reservation(key)
            if not existing or existing.intent_id != job["intent_id"]:
                continue
            if existing.state in (RESERVED, AMBIGUOUS):
                receipt = dict(key.to_dict(), status="failed", outcome="interrupted", returncode=1,
                               reason="interrupted", finished_at=_iso(now), job_id=job["job_id"],
                               intent_id=existing.intent_id)
                _notification(receipt, spec.raw.get("notify_on"))
                owner = fence.ownership()
                if owner.expired(now):
                    owner = fence.take_over(self.runner.holder, expected_generation=owner.generation)
                elif owner.holder != self.runner.holder:
                    continue
                fence.interrupt_observation(existing, self.runner.holder, owner.generation, receipt)
            elif existing.state == FAILED and (existing.receipt or {}).get("outcome") == "interrupted":
                # The fence CAS landed but the control CAS did not.
                receipt = existing.receipt
            else:
                continue
            self._record_status(state, sid, receipt)
            state["schedules"][sid]["last_run_at"] = receipt["finished_at"]
            del state["active"][sid]
            if results is not None:
                results.append(receipt)

    @staticmethod
    def _record_status(state, sid, receipt):
        if event := receipt.get("pending_notify"):
            if event["id"] not in state["delivered"]:
                state["pending"][event["id"]] = event
        row = state["schedules"][sid]
        row["last_status"] = (
            "interrupted" if receipt.get("outcome") == "interrupted" else receipt["status"])
        # One durable record per schedule, and only proof replaces it. An
        # ``exit 0`` launch, an adoption poll or an older tick that reports no
        # readiness at all leaves a recorded failure standing, as does an older,
        # undated, stale or other-host ``ready``.
        held = readiness.merge(row.get("tool_readiness"), receipt.get("tool_readiness"),
                               end=receipt.get("finished_at"))
        if held is not None:
            row["tool_readiness"] = held

    def _collect(self, state: dict, now: datetime) -> list[str]:
        # Keep completed futures until the control CAS succeeds. A write with
        # a lost reply is resolved by reading the ref on the next pass.
        done = []
        for sid, future in self.jobs.items():
            if not future.done():
                continue
            done.append(sid)
            try:
                intent, receipt = future.result()
            except (ControllerRefused, OSError):
                # Recover from the schedule fence, not by resubmitting.
                del self.jobs[sid]
                raise
            job = state["active"].get(sid)
            if not job or job["intent_id"] != intent:
                continue
            row = state["schedules"][sid]
            status = receipt["status"]
            self._record_status(state, sid, receipt)
            if status == "unknown":
                job["retry_at"] = _iso(now + timedelta(seconds=RETRY_SECONDS))
                job["reason"] = receipt.get("reason", "unconfirmed")
                continue
            del state["active"][sid]
            if status in ("deferred", "busy"):
                _owe(row, job["slot"])
                row["retry_at"] = _iso(now + timedelta(seconds=RETRY_SECONDS))
                continue
            row["last_run_at"] = receipt.get("finished_at") or _iso(now)
            target = job["target"]
            if (job.get("imported") and status in ("ok", "failed") and target in state["held_hosts"]
                    and not any(other["target"] == target for other in state["active"].values())):
                state["held_hosts"].remove(target)
            if receipt.get("outcome") == "absent":
                row["absence"] = {"job_id": job["job_id"], "at": row["last_run_at"],
                                  "canonical_utc_slot": job["slot"], "intent_id": intent,
                                  "reason": receipt["reason"]}
            if target and (receipt.get("woke") or receipt.get("adopted")):
                launch = {"schedule_id": sid, "canonical_utc_slot": job["slot"],
                          "job_id": receipt.get("job_id") or job["job_id"],
                          "status": status, "at": row["last_run_at"],
                          # What the run itself reported, never filled in: a receipt
                          # without them leaves them ``None``, and ``at`` (the finish
                          # time, kept for older readers) stays the only clock.
                          "started_at": receipt.get("started_at"),
                          "finished_at": receipt.get("finished_at"),
                          "returncode": receipt.get("returncode")}
                row["launch"] = launch
                state["cooldown"][target] = _iso(now + timedelta(seconds=COOLDOWN_SECONDS))
                if self.specs[sid].adapter == "tick" and status == "ok":
                    state["clocks"][target] = launch
        return done

    def _collect_hooks(self, state: dict, now: datetime) -> list[str]:
        errors = []
        for name, future in list(self.hooks.items()):
            if not future.done():
                continue
            del self.hooks[name]
            try:
                result = future.result()
            except (OSError, ValueError, subprocess.SubprocessError, ControllerRefused):
                errors.append(f"{name} failed")
                if name == "drain":
                    self.delivery = None
                continue
            if name == "inbox":
                self.inbox_pending = bool(result.get("pending"))
            if name == "drain":
                self.delivery = None
                delivered = result.get("delivered")
                if not isinstance(delivered, list):
                    errors.append("missing delivery receipts")
                    continue
                health = result.get("health")
                if (isinstance(health, dict) and health.get("state") in ("ok", "degraded", "unconfigured")
                        and all(type(health.get(k)) is int and health[k] >= 0
                                for k in ("undelivered", "oldest_undelivered_seconds"))):
                    self.delivery = {"status": health["state"], "pending": health["undelivered"],
                                     "oldest_pending_age_s": health["oldest_undelivered_seconds"],
                                     "last_error": health.get("last_error")}
                for item in delivered:
                    if not isinstance(item, dict) or not isinstance(item.get("id"), str):
                        continue
                    event_id, ack = item["id"], item.get("receipt")
                    fields = ("transport", "remote_id", "delivered_at")
                    if (event_id in state["pending"] and isinstance(ack, dict)
                            and all(ack.get(field) for field in fields)):
                        state["delivered"][event_id] = {field: ack[field] for field in fields}
                        del state["pending"][event_id]
        if self.delivery and self.delivery["status"] == "ok":
            state.pop("delivery_degraded_since", None)
        else:
            state.setdefault("delivery_degraded_since", _iso(now))
        if self.invocation and self.invocation.done():
            if self.invocation.exception():
                errors.append("inbox invocation failed")
            self.invocation = None
        return errors

    def _admit(self, state: dict, now: datetime, selected=None, since=None) -> set[str]:
        stamp = _iso(now)
        rows = state["schedules"]
        active = state["active"]
        busy = set(state["held_hosts"]) | {job["target"] for job in active.values() if job["target"]}
        due = []
        for sid, spec in self.specs.items():
            row = rows[sid]
            start = canonical_utc_slot(row["last_classified_utc"])
            if stamp < start or not spec.enabled or (selected is not None and sid not in selected):
                continue
            for slot in spec.iter_slots(_parse_ts(start), now):
                _owe(row, slot)
            row["last_classified_utc"] = stamp
            if row.get("owed") and sid not in active and (not since or row["owed"] > since):
                due.append((spec.adapter != "intake", row["owed"], sid))
        clock_targets = {self.specs[sid].target for clock, _, sid in due if clock}
        admitted = set()
        # Urgent intake (board/inbox) wakes take the free job slots ahead of cron
        # ticks, so a backlog of scheduled ticks can never starve a wake; the oldest
        # owed slot, then the id, still break ties inside each class. A board still
        # yields its *host* to a due clock on the same target (below).
        for clock, slot, sid in sorted(due):
            board = not clock
            if len(active) + int(self.invocation is not None) >= self.cap:
                break
            row = rows[sid]
            target = self.specs[sid].target
            if (target in busy or row.get("retry_at", "") > stamp or
                    (board and (target in clock_targets or state["cooldown"].get(target, "") > stamp))):
                continue
            if target:
                busy.add(target)
            intent = uuid.uuid4().hex
            active[sid] = {"slot": row.pop("owed"), "intent_id": intent,
                           "job_id": job_id_for(intent), "target": target}
            admitted.add(sid)
        return admitted

    def _work(self, sid, job, existing, fresh, clock, pulse, now, resolution=None):
        spec = self.specs[sid]
        key = ScheduleSlotKey(sid, job["slot"])
        intent = job["intent_id"]
        if resolution and resolution.get("selector"):
            # No job identity exists in the old control ref. Do not invent
            # one, or persist a command hint unless the poll proves terminal.
            if not resolution["command_id"]:
                result = dict(key.to_dict(), status="failed", returncode=4, outcome="absent",
                              reason="operator_confirmed_absent", job_id=None, intent_id=intent)
                _notification(result, spec.raw.get("notify_on"))
                return intent, result
            job = {**job, "job_id": resolution["job_id"]}
        if existing and existing.state in (COMPLETED, FAILED) and (
                not job.get("imported") or (job["job_id"] and (
                    existing.intent_id == intent or (existing.receipt or {}).get("job_id") == job["job_id"]))):
            return intent, {**(existing.receipt or {}),
                            "status": "ok" if existing.state == COMPLETED else "failed"}
        if job.get("imported") or (existing and existing.state != DEFERRED_NO_LAUNCH):
            # A board admission owns a journal claim as well as a fleet job.
            # Only intake can settle both. Imported jobs predate this journal.
            adapter = spec
            if job.get("imported") and spec.adapter == "intake":
                # A board-only host need not have a clock. Bind the read to
                # this exact target, not some other role's schedule.
                target = _flag_value(spec.command, "target")
                adapter = replace(spec, command=shlex.join([
                    "python", "-m", "deploy.aws.controller.tick", "--host", job["target"],
                    "--target", target])) if target else None
            can_poll = job.get("imported") or existing.intent_id == intent
            reason = "unidentified_job"
            if adapter and adapter.adapter in ("tick", "intake") and job["job_id"] and can_poll:
                env = {"OTTO_CONTROLLER_ADOPT_ONLY": "1", "OTTO_CONTROLLER_JOB_ID": job["job_id"],
                       "OTTO_CONTROLLER_COMMAND_ID": job.get("command_id") or ""}
                if resolution:
                    if resolution["command_id"]:
                        env["OTTO_CONTROLLER_COMMAND_ID"] = resolution["command_id"]
                    else:
                        env["OTTO_CONTROLLER_CONFIRMED_ABSENT"] = job["job_id"]
                result = self.runner.launcher(adapter, key, intent, extra_env=env)
                reason = result.get("reason", "unconfirmed")
                if (not job.get("imported") and spec.adapter == "intake"
                        and result.get("outcome") == DEFERRED_NO_LAUNCH):
                    result.pop("receipt_path", None)
                    fence = self.runner.fence_for(sid)
                    owner = fence.ownership()
                    if owner.expired(self.runner._clock()):
                        owner = fence.take_over(self.runner.holder, expected_generation=owner.generation)
                    fence.reconcile_board_deferral(existing, self.runner.holder, owner.generation, result)
                    return intent, result
                if ((result.get("adopted") and result["status"] in ("ok", "failed"))
                        or result.get("outcome") == "absent"):
                    result.update(key.to_dict())
                    result.pop("receipt_path", None)
                    if result.get("outcome") == "absent":
                        result.setdefault("reason", "operator_confirmed_absent" if resolution else "fleet_confirmed_absent")
                    _notification(result, spec.raw.get("notify_on"))
                    if not job.get("imported") and existing.holder == self.runner.holder:
                        fence = self.runner.fence_for(sid)
                        owner = fence.ownership()
                        # Never take over an expired generation to rewrite a
                        # spent slot. The control CAS records reconciliation.
                        if owner.generation == existing.generation and not owner.expired(self.runner._clock()):
                            outcome = COMPLETED if result["status"] == "ok" else FAILED
                            fence.record_outcome(key, existing.holder, existing.generation, outcome,
                                                 result, intent_id=intent)
                    return intent, result
            unknown = dict(key.to_dict(), status="unknown", returncode=1, reason=reason,
                           job_id=job["job_id"], intent_id=intent)
            _notification(unknown, spec.raw.get("notify_on"))
            return intent, unknown
        if not fresh:
            # No reservation was made, or the previous process proved no
            # launch. Requeue via the ordinary delayed admission path.
            return intent, {"status": "busy"}
        evidence = existing.no_launch_evidence if existing else None
        env = {}
        if spec.adapter == "intake" and clock:
            env = {"OTTO_CONTROLLER_LAST_CLOCK_SLOT": clock["canonical_utc_slot"],
                   "OTTO_CONTROLLER_LAST_CLOCK_JOB_ID": clock["job_id"]}
        decision, receipt = self.runner.run_slot(spec, key.canonical_utc_slot, pulse, now, intent,
                                                  no_launch_evidence=evidence, extra_env=env)
        if decision.action == "skip_spent":
            return intent, {"status": "unknown"}
        return intent, receipt or {"status": "busy"}

    def _report(self, state, now, errors):
        rows = state["schedules"]
        active = state["active"]
        schedules = []
        for sid, spec in self.specs.items():
            row = rows[sid]
            schedules.append({
                "name": spec.name, "enabled": spec.enabled, "host": spec.target, "role": spec.role,
                "next_run_at": spec.next_slot(now + timedelta(seconds=1)),
                "last_run_at": row.get("last_run_at"), "last_status": row.get("last_status"),
                "tool_readiness": row.get("tool_readiness")})
        held = set(state["held_hosts"])
        held.update(j["target"] for j in active.values() if j.get("retry_at") and j["target"])
        for sid, job in active.items():
            if job.get("imported") and not job["job_id"]:
                errors.append(f"{sid}@{job['slot']}: unidentified import; verify "
                              "--reconcile-command-id or --confirm-absent")
            if job.get("reason") == "lookup_unsupported":
                errors.append(f"{sid}: fleet result lookup unsupported for job {job['job_id']}; "
                              "upgrade fleet or verify --reconcile-command-id / --confirm-absent")
        readiness_rows = {sid: row["tool_readiness"] for sid, row in rows.items()
                          if row.get("tool_readiness") is not None}
        tooling = readiness.summarize(readiness_rows, end=now)
        for fault in tooling["faults"]:
            errors.append(f"tooling {fault['schedule_id']}: {fault['fault']}"
                          + (f" on {fault['host']}" if fault["host"] else ""))
        delivery = self.delivery or {"status": "degraded", "pending": len(state["pending"]),
                                     "oldest_pending_age_s": 0, "last_error": "no drain health receipt"}
        return {"complete": True, "tick_at": _iso(now), "holder": self.runner.holder,
                **({"release": self.release} if self.release else {}),
                "tooling": tooling,
                "schedules": schedules, "errors": errors, "held_hosts": sorted(held),
                "delivery": {**delivery, "degraded_since": state.get("delivery_degraded_since")},
                "launches": [{**rows[sid]["launch"], "schedule_id": spec.name}
                             for sid, spec in self.specs.items() if "launch" in rows[sid]],
                "backlog": {"active": len(active), "owed": sum("owed" in r for r in rows.values()),
                            "pending_notify": len(state["pending"])}}

    def _maintain(self, state, report):
        def start(module, action, payload, timeout, env=None):
            if action not in self.hooks:
                self.hooks[action] = self.io.submit(self.adapter, module, action, payload, timeout, env or {})

        start("intake", "inbox", {}, 25, {"OTTO_CONTROLLER_AVAILABLE_SLOTS": "0"})
        if not self.invocation and self.inbox_pending and len(state["active"]) < self.cap:
            self.inbox_pending = False
            self.invocation = self.pool.submit(self.adapter, "intake", "inbox", {}, 900,
                                               {"OTTO_CONTROLLER_AVAILABLE_SLOTS": "1"})
        if report["tick_at"] >= self.next_sweep:
            start("intake", "sweep", {}, 540)
            self.next_sweep = _iso(_parse_ts(report["tick_at"]) + timedelta(seconds=600))
        start("notify", "drain", {"pending": list(state["pending"].values())}, 90)
        start("observe", "publish", report, 25)

    def tick(self) -> dict:
        return self._pass(maintain=True)

    def _pass(self, *, maintain: bool, selected=None, since=None, resolution=None, results=None) -> dict:
        if not self.runner.launcher._acquire_host_lock():
            raise ControllerRefused("another controller holds the host lock")
        now = self.runner._clock().replace(microsecond=0)
        pulse = self.runner._pulse(60)
        if not pulse.ok:
            raise ControllerRefused("pulse contract failed")
        sha, state = self._read(now)
        done = self._collect(state, now)
        errors = self._collect_hooks(state, now) if maintain else []
        if resolution:
            # Operator recovery cannot admit any job, including unrelated debt.
            selected, admitted = {_resolve_active(state["active"], resolution)}, set()
        else:
            self._recover_observations(state, now, selected, results)
            admitted = self._admit(state, now, selected, since)
        # Read all candidate fences before advancing *any* watermark. These
        # short reads run in parallel in the still-free job slots.
        reads = {}
        for sid, job in state["active"].items():
            if selected is not None and sid not in selected:
                continue
            if (sid not in self.jobs or sid in done) and (resolution or job.get("retry_at", "") <= _iso(now)):
                key = ScheduleSlotKey(sid, job["slot"])
                reads[sid] = self.pool.submit(self.runner.fence_for(sid).reservation, key)
        # Even if one read fails, release all schedule mirrors before a new pass.
        wait(reads.values())
        existing = {sid: future.result() for sid, future in reads.items()}
        report = self._report(state, now, errors)
        self._commit(sha, state, now, done)
        for sid, row in existing.items():
            job = state["active"][sid]
            clock = state["clocks"].get(job["target"])
            self.jobs[sid] = self.pool.submit(self._work, sid, job, row, sid in admitted,
                                              clock, pulse, now, resolution)
        if maintain:
            self._maintain(state, report)
        return report

    def _commit(self, sha, state, now, done):
        state.update(holder=self.runner.holder, lease_until=_iso(now + timedelta(seconds=90)))
        self.control.write_tree({"control.json": json.dumps(state, sort_keys=True)}, expected=sha,
                                message=f"controller pass {_iso(now)}")
        self.started = True
        for sid in done:
            del self.jobs[sid]

    def replay(self, max_ticks: int, *, selected=None, since=None, resolution=None) -> list[dict]:
        """Finite schedule passes share the service's admissions, never its maintenance hooks.

        Join the admitted batch and commit its results without authorizing another
        launch. A failed join leaves the original admissions for restart recovery.
        """
        if since is not None:
            start = _parse_ts(since)
            if start is None:
                raise ControllerRefused("invalid replay start")
            since = _iso(start)
        results = []
        for _ in range(max_ticks):
            self._pass(maintain=False, selected=selected, since=since, resolution=resolution, results=results)
            if not self.jobs:
                break
            wait(self.jobs.values())
            now = self.runner._clock().replace(microsecond=0)
            sha, state = self._read(now)
            done = self._collect(state, now)
            for sid in done:
                _, receipt = self.jobs[sid].result()
                results.append({"schedule_id": sid, **receipt})
            self._commit(sha, state, now, done)
        return results

    def serve(self) -> None:
        if not self.runner.launcher._acquire_host_lock():
            raise ControllerRefused("another controller holds the host lock")
        while True:
            start = time.monotonic()
            try:
                self.tick()
            except (ControllerRefused, OSError) as exc:
                # A failed read or uncertain push cannot authorize a launch,
                # move a watermark locally, or refresh the health projection.
                print(f"controller pass refused: {type(exc).__name__}", file=sys.stderr, flush=True)
            time.sleep(max(0, TICK_SECONDS - (time.monotonic() - start)))


def load_handoff(root: str | os.PathLike[str] | None = None) -> dict:
    """The frozen cutover handoff, read strictly.

    One reader for every live path — the foreground service and an operator
    recovery pass — so both resolve the same file and both see the same cut line.
    A handoff without a ``frozen_at`` is refused rather than read as "no cut
    line at all".
    """
    base = Path(root or os.environ.get("OTTO_CONTROLLER_STATE_DIR", "/var/lib/otto-controller"))
    path = Path(os.environ.get("OTTO_CONTROLLER_HANDOFF", base / "handoff.json"))
    handoff = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(handoff, dict) or not handoff.get("frozen_at"):
        raise ControllerRefused(f"{path} carries no frozen_at cut line")
    return handoff


def live_job_names(runner: ControllerRunner) -> tuple[str, ...]:
    """The slots the control ref currently holds in flight, read-only.

    A recovery pass must not race the foreground writer: a slot the service has
    already admitted is *its* attempt, whatever this pass would make of the
    fence. An unreadable control ref is a refusal, never an empty set — reading
    "I know of no live job" out of a ref that could not be read is exactly the
    silent success this recovery path exists to remove.
    """
    control = ControllerGit(runner.fence.remote, ref=CONTROL_REF)
    try:
        sha, blobs = control.read_tree()
    finally:
        control.close()
    if sha is None:
        return ()
    try:
        active = json.loads(blobs["control.json"])["active"]
    except (KeyError, TypeError, ValueError) as exc:
        raise ControllerRefused(f"control ref is unreadable: {type(exc).__name__}") from exc
    if not isinstance(active, dict):
        raise ControllerRefused("control ref carries no active map")
    return tuple(f"{sid}@{job['slot']}" for sid, job in sorted(active.items())
                 if isinstance(job, dict) and job.get("slot"))


def run_recovery(runner: ControllerRunner, *, since, mode: str,
                 page: int = RECOVERY_PAGE, selected=None) -> RecoveryRun:
    """One operator-requested, bounded recovery pass over the frozen handoff.

    ``--replay-since`` scans the requested window in canonical order and
    ``--reconcile`` retries its unclaimed slots newest first; both are bounded to
    ``page`` attempts, both reach the window's time boundary before deciding
    anything, and neither may cross the handoff's frozen cut line. The ordinary
    tick is *not* this path: that is :func:`serve`, which admits one owed
    occurrence per schedule through the control ref and may legitimately coalesce
    a backlog.
    """
    if mode not in ("replay", "reconcile"):
        raise ControllerRefused(f"unknown recovery mode {mode!r}")
    if int(page) < 1:
        raise ControllerRefused("a recovery page needs at least one attempt")
    # The live launch surface is the reviewed invocation set, exactly as the
    # foreground service enforces it: an operator mode may not widen it.
    for spec in runner.schedules:
        if spec.enabled:
            spec.adapter_argv()
    handoff = load_handoff()
    return runner.run_recovery(
        since, cut_line=canonical_utc_slot(handoff["frozen_at"]),
        live_jobs=live_job_names(runner), max_slots=int(page), selected=selected,
        order="oldest" if mode == "replay" else "newest", mode=mode)


def serve(runner: ControllerRunner, *, max_ticks: int | None = None, selected=None,
          since=None, resolution=None) -> list[dict]:
    service = ControllerService(runner, load_handoff())
    try:
        if max_ticks is not None:
            return service.replay(max_ticks, selected=selected, since=since, resolution=resolution)
        service.serve()
        return []
    finally:
        service.close()
