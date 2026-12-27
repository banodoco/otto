"""``otto schedule`` — durable OS-backed check-ins (exit 0 ok, 1 refused, 3 blocked).

Split out of ``otto.cli`` (P3-2). The handler is a move: the Linux scheduler
adapter and the one output emitter are injected by the facade, so this module
imports nothing from ``otto`` and the strata DAG is unchanged.
"""
from __future__ import annotations

import json
from typing import Any, Callable


def render(payload: dict) -> str:
    """One compact human summary; the ``--json`` payload stays the machine contract."""
    if "error" in payload:
        return f"schedule refused: {payload['error']}"
    action = payload.get("action")
    if action == "list":
        lines = [f"backend: {payload.get('backend') or 'none'}  "
                 f"state: {payload['state_dir']}  count: {payload['count']}"]
        for entry in payload["schedules"]:
            lines.append(f"  {entry['name']}: {entry['interval']} -> {entry['observed']} "
                         f"(enabled={entry.get('enabled')}) {entry.get('unit_name', '')}")
        if payload.get("warning"):
            lines.append(f"  WARNING: {payload['warning']}")
        return "\n".join(lines)
    if action == "doctor":
        lines = [f"doctor: {payload['status']} (backend {payload.get('backend')})"]
        lines += [f"  {check['check']}: {check.get('detail', check.get('observed', ''))}"
                  for check in payload["checks"]]
        lines += [f"  {warning}" for warning in payload["warnings"]]
        if payload.get("reason"):
            lines.append(f"  {payload['reason']}")
        return "\n".join(lines)
    if action == "add":
        schedule = payload["schedule"]
        lines = [f"{'planned (not installed)' if payload['dry_run'] else 'installed'} "
                 f"{schedule['name']} every {schedule['interval']} as "
                 f"{schedule['unit_name']} (backend {payload['backend']})"]
        for item in payload["rendered"]:
            lines.append(f"--- {item['path']}")
            lines += item["content"].rstrip("\n").splitlines()
        return "\n".join(lines)
    if action == "remove":
        return (f"removed {payload['name']}" if payload["removed"]
                else f"nothing to remove: no schedule named {payload['name']}")
    return (f"{action}d {payload['name']} (enabled={payload['enabled']}) "
            f"under {payload['backend']}")


def run(args: Any, *, out: Callable[..., None], linux_scheduler: Any) -> int:
    """Run ``otto schedule`` and return its exit status."""
    scheduler_unavailable = linux_scheduler.SchedulerUnavailable
    schedule_error = linux_scheduler.ScheduleError

    def emit(payload, code):
        out(json.dumps(payload, indent=2, sort_keys=True) if args.json
            else render(payload))
        return code

    try:
        scheduler = linux_scheduler.Scheduler(
            linux_scheduler.Paths.resolve(state_dir=args.state_dir,
                                          unit_dir=args.unit_dir),
            backend=args.backend)
        command = args.schedule_command
        if command == "add":
            payload = scheduler.add(
                name=args.name, command=args.run_command, schedule=args.interval,
                working_dir=args.working_dir,
                timeout_sec=args.timeout or linux_scheduler.DEFAULT_TIMEOUT_SEC,
                log_path=args.log_path, lock_path=args.lock_path, dry_run=args.dry_run)
        elif command == "list":
            payload = scheduler.list()
        elif command in ("enable", "disable"):
            toggle = scheduler.enable if command == "enable" else scheduler.disable
            payload = toggle(args.name, dry_run=args.dry_run)
        elif command == "remove":
            payload = scheduler.remove(args.name, dry_run=args.dry_run)
        elif command == "doctor":
            payload = scheduler.doctor()
        else:
            raise schedule_error(f"unknown schedule command: {command}")
    except scheduler_unavailable as exc:
        return emit({"ok": False, "error": str(exc), "status": "blocked"}, 3)
    except schedule_error as exc:
        return emit({"ok": False, "error": str(exc)}, 1)
    if payload.get("action") == "doctor":
        return emit(payload, {"ok": 0, "warn": 1, "blocked": 3}[payload["status"]])
    if payload.get("action") == "list" and not payload.get("ok"):
        return emit(payload, 3)
    return emit(payload, 0)
