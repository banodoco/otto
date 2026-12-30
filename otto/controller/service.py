"""One foreground scheduler. Only the coordinator writes the control ref.

A control CAS records the debts, watermarks and occupied targets *before*
submitting any work. A worker owns one schedule fence until its final CAS.
After a crash the coordinator joins those receipts back to the outstanding
admissions; it never infers non-launch from a missing child or local file.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import uuid
from concurrent.futures import Future, ThreadPoolExecutor, wait
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Callable

from .cas import ControllerGit, ControllerRefused, canonical_utc_slot
from .fence import COMPLETED, DEFERRED_NO_LAUNCH, FAILED, ScheduleSlotKey
from .runner import (ControllerRunner, ScheduleSpec, ShellLauncher, _iso, _notification,
                     _parse_ts, job_id_for)

CONTROL_REF = "refs/otto/coordination/controller"
TICK_SECONDS = 30
RETRY_SECONDS = 60
COOLDOWN_SECONDS = 180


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


def _owe(row: dict, slot: str) -> None:
    """One outstanding poll/clock. Board asks live in the intake journal."""
    old = row.get("owed")
    if old and old != slot:
        missed = row.setdefault("missed", {"first": min(old, slot), "count": 0})
        missed.update(count=missed["count"] + 1, last=min(old, slot))
    row["owed"] = max(slot, old or slot)


def _seed(handoff: dict, specs: dict[str, ScheduleSpec]) -> dict:
    frozen = canonical_utc_slot(handoff["frozen_at"])
    state: dict[str, Any] = {
        "version": 1, "frozen_at": frozen, "held_hosts": list(handoff["held_hosts"]),
        "active": {}, "pending": {}, "delivered": {}, "clocks": {}, "cooldown": {},
        "schedules": {sid: {"last_classified_utc": frozen} for sid in specs}}
    busy = set()
    for item in handoff["adopted"]:
        sid, target = item["schedule_id"], item["target_instance"]
        if not target or target != specs[sid].target:
            raise ControllerRefused("adopted target mismatch")
        if sid in state["active"] or target in busy:
            raise ControllerRefused("conflicting adopted jobs")
        busy.add(target)
        key = ScheduleSlotKey.from_dict(item)
        if key.canonical_utc_slot > frozen:
            raise ControllerRefused("adopted slot is after the cut line")
        if not item["job_id"] or not item["command_id"]:
            if target not in state["held_hosts"]:
                state["held_hosts"].append(target)
        state["active"][sid] = {
            "slot": key.canonical_utc_slot, "target": target,
            "job_id": item["job_id"], "command_id": item["command_id"],
            "intent_id": item["intent_id"] or job_id_for(key.name), "imported": True}
    for item in handoff["owed"]:
        sid, slot = item["schedule_id"], canonical_utc_slot(item["canonical_utc_slot"])
        if slot > frozen or state["active"].get(sid, {}).get("slot") == slot:
            raise ControllerRefused("invalid handoff debt")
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
        self.started = False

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
            if event := receipt.get("pending_notify"):
                if event["id"] not in state["delivered"]:
                    state["pending"][event["id"]] = event
            row["last_status"] = status
            if status == "unknown":
                job["retry_at"] = _iso(now + timedelta(seconds=RETRY_SECONDS))
                continue
            del state["active"][sid]
            if status in ("deferred", "busy"):
                _owe(row, job["slot"])
                row["retry_at"] = _iso(now + timedelta(seconds=RETRY_SECONDS))
                continue
            row["last_run_at"] = receipt.get("finished_at") or _iso(now)
            target = job["target"]
            if target and (receipt.get("woke") or receipt.get("adopted")):
                launch = {"schedule_id": sid, "canonical_utc_slot": job["slot"],
                          "job_id": job["job_id"], "status": status, "at": row["last_run_at"]}
                row["launch"] = launch
                state["cooldown"][target] = _iso(now + timedelta(seconds=COOLDOWN_SECONDS))
                if self.specs[sid].adapter == "tick" and status == "ok":
                    state["clocks"][target] = launch
        return done

    def _collect_hooks(self, state: dict) -> list[str]:
        errors = []
        for name, future in list(self.hooks.items()):
            if not future.done():
                continue
            del self.hooks[name]
            try:
                result = future.result()
            except (OSError, ValueError, subprocess.SubprocessError, ControllerRefused):
                errors.append(f"{name} failed")
                continue
            if name == "inbox":
                self.inbox_pending = bool(result.get("pending"))
            if name == "drain":
                delivered = result.get("delivered")
                if not isinstance(delivered, list):
                    errors.append("missing delivery receipts")
                    continue
                for item in delivered:
                    if not isinstance(item, dict) or not isinstance(item.get("id"), str):
                        continue
                    event_id, ack = item["id"], item.get("receipt")
                    fields = ("transport", "remote_id", "delivered_at")
                    if (event_id in state["pending"] and isinstance(ack, dict)
                            and all(ack.get(field) for field in fields)):
                        state["delivered"][event_id] = {field: ack[field] for field in fields}
                        del state["pending"][event_id]
        if self.invocation and self.invocation.done():
            if self.invocation.exception():
                errors.append("inbox invocation failed")
            self.invocation = None
        return errors

    def _admit(self, state: dict, now: datetime) -> set[str]:
        stamp = _iso(now)
        rows = state["schedules"]
        active = state["active"]
        busy = set(state["held_hosts"]) | {job["target"] for job in active.values() if job["target"]}
        due = []
        for sid, spec in self.specs.items():
            row = rows[sid]
            start = canonical_utc_slot(row["last_classified_utc"])
            if stamp < start or not spec.enabled:
                continue
            for slot in spec.iter_slots(_parse_ts(start), now):
                _owe(row, slot)
            row["last_classified_utc"] = stamp
            if row.get("owed") and sid not in active:
                due.append((spec.adapter == "intake", row["owed"], sid))
        clock_targets = {self.specs[sid].target for board, _, sid in due if not board}
        admitted = set()
        for board, slot, sid in sorted(due):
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

    def _work(self, sid, job, existing, fresh, clock, pulse, now):
        spec = self.specs[sid]
        key = ScheduleSlotKey(sid, job["slot"])
        intent = job["intent_id"]
        if existing and existing.state in (COMPLETED, FAILED):
            return intent, {"status": "ok" if existing.state == COMPLETED else "failed",
                            **(existing.receipt or {})}
        if job.get("imported") or (existing and existing.state != DEFERRED_NO_LAUNCH):
            # Never rerun intake, submit to a target, or retry a timed-out
            # command. Only the tick adapter supports a poll-only reattach.
            tick = next((s for s in self.specs.values() if s.enabled and s.adapter == "tick"
                         and s.target == job["target"]), None)
            can_poll = (job.get("command_id") if job.get("imported") else existing.intent_id == intent)
            if tick is not None and job["job_id"] and can_poll:
                env = {"OTTO_CONTROLLER_ADOPT_ONLY": "1", "OTTO_CONTROLLER_JOB_ID": job["job_id"],
                       "OTTO_CONTROLLER_COMMAND_ID": job.get("command_id", "")}
                result = self.runner.launcher(tick, key, intent, extra_env=env)
                if result.get("adopted") and result["status"] in ("ok", "failed"):
                    result.update(key.to_dict())
                    _notification(result, spec.raw.get("notify_on"))
                    return intent, result
            unknown = dict(key.to_dict(), status="unknown", returncode=1,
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
                "last_run_at": row.get("last_run_at"), "last_status": row.get("last_status")})
        held = set(state["held_hosts"])
        held.update(j["target"] for j in active.values() if j.get("retry_at") and j["target"])
        return {"complete": True, "tick_at": _iso(now), "holder": self.runner.holder,
                "schedules": schedules, "errors": errors, "held_hosts": sorted(held),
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
        if not self.runner.launcher._acquire_host_lock():
            raise ControllerRefused("another controller holds the host lock")
        now = self.runner._clock().replace(microsecond=0)
        pulse = self.runner._pulse(60)
        if not pulse.ok:
            raise ControllerRefused("pulse contract failed")
        sha, state = self._read(now)
        done = self._collect(state, now)
        errors = self._collect_hooks(state)
        admitted = self._admit(state, now)
        # Read all candidate fences before advancing *any* watermark. These
        # short reads run in parallel in the still-free job slots.
        reads = {}
        for sid, job in state["active"].items():
            if (sid not in self.jobs or sid in done) and job.get("retry_at", "") <= _iso(now):
                key = ScheduleSlotKey(sid, job["slot"])
                reads[sid] = self.pool.submit(self.runner.fence_for(sid).reservation, key)
        # Even if one read fails, release all schedule mirrors before a new pass.
        wait(reads.values())
        existing = {sid: future.result() for sid, future in reads.items()}
        report = self._report(state, now, errors)
        state.update(holder=self.runner.holder, lease_until=_iso(now + timedelta(seconds=90)))
        self.control.write_tree({"control.json": json.dumps(state, sort_keys=True)}, expected=sha,
                                message=f"controller pass {_iso(now)}")
        self.started = True
        for sid in done:
            del self.jobs[sid]
        for sid, row in existing.items():
            job = state["active"][sid]
            clock = state["clocks"].get(job["target"])
            self.jobs[sid] = self.pool.submit(self._work, sid, job, row, sid in admitted,
                                              clock, pulse, now)
        self._maintain(state, report)
        return report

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


def serve(runner: ControllerRunner) -> None:
    root = Path(os.environ.get("OTTO_CONTROLLER_STATE_DIR", "/var/lib/otto-controller"))
    path = Path(os.environ.get("OTTO_CONTROLLER_HANDOFF", root / "handoff.json"))
    service = ControllerService(runner, json.loads(path.read_text(encoding="utf-8")))
    try:
        service.serve()
    finally:
        service.close()
