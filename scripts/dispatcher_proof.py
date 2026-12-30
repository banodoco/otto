#!/usr/bin/env python3
"""Judge the dispatcher on real tasks: ``proven`` only on two consecutive distinct clean ones.

Configuration is not proof (technical philosophy §4A, ``OA-7``; the ``reliability-audit``
workstream, step 6). This is the pure rule the reliability backstop applies to a ledger of
real tasks. It reads no clock, host, file or network of its own: it judges the records it is
shown, and a missing record reads ``unproven``, never ``proven``.

A task is one record::

    {"task": "<id>", "at": "<ISO-8601>", "worker": "<worker identity>",
     "dispatcher": {"revision": "<sha>", "binding": "<id>",
                    "configuration": "<digest, optional>", "host": "<id, optional>"},
     "links": {"<link>": {"ref": "<machine evidence>", "ok": true}, ...}}

``links`` carries all six of :data:`LINKS`; ``independent_verification`` also names the
``witness`` that verified, which must not be the ``worker`` (no subsystem is its own sole
witness). Tasks are judged in time order against these rules:

* a task with a **missing** link (no evidence reference) is ``incomplete``, and one whose
  link did not hold (``ok`` is not true, the worker is not named, or the witness is empty or
  is the worker itself) is ``failed``;
  either resets the streak -- an unverified result or an unreleased reservation is never a
  clean task;
* only an **exact replay** (the identical record, field for field) of an earlier task is a
  ``duplicate``: the same task counted twice is one task, and it neither extends nor resets
  the streak. Everything else is judged on its own evidence *before* any deduplication, so a
  failure or an incomplete record reuses nothing: ``clean A -> failed A -> clean B`` resets the
  streak and reads ``unproven``. A record that holds but reuses an earlier, different record's
  id, assignment or result is ``conflicting`` evidence and also resets the streak;
* a clean task on a **different** dispatcher identity (revision, binding, configuration or
  host) than the running streak ``rebased`` it: the streak restarts at that one task;
* the verdict is ``proven`` only when the trailing streak reaches :data:`REQUIRED` and is on
  exactly the deployed identity, which must itself be complete (all of :data:`IDENTITY`
  stated): a ledger that does not say what is deployed certifies nothing live.

``python3 scripts/dispatcher_proof.py LEDGER.json`` prints the verdict and exits ``0`` only
when it is ``proven``. The ledger is ``{"current": <identity or null>, "tasks": [...]}``.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

REQUIRED = 2
LINKS = ("assignment", "authorized_launch", "worker_process", "result",
         "independent_verification", "released_reservation")
#: Revision and binding must be stated; configuration and host are compared when stated.
IDENTITY = ("revision", "binding", "configuration", "host")
MANDATORY_IDENTITY = ("revision", "binding")
#: Links whose reference names the task itself, so a repeat of one is the same task.
TASK_KEYS = ("assignment", "result")


def _text(value) -> str:
    return value.strip() if isinstance(value, str) else ""


def _identity(dispatcher) -> tuple:
    dispatcher = dispatcher if isinstance(dispatcher, dict) else {}
    return tuple(_text(dispatcher.get(field)) for field in IDENTITY)


def _moment(task) -> datetime:
    text = _text(task.get("at") if isinstance(task, dict) else None)
    try:
        moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        raise ValueError(f"task {task.get('task')!r} has no readable 'at' time") from None
    if moment.tzinfo is None:
        raise ValueError(f"task {task.get('task')!r} has a time with no zone")
    return moment.astimezone(timezone.utc)


def _defect(task: dict, identity: tuple):
    """``(status, detail)`` when a task cannot count, else ``None``."""
    if not _text(task.get("task")):
        return "incomplete", "no task id"
    missing = [name for name, value in zip(IDENTITY, identity)
               if name in MANDATORY_IDENTITY and not value]
    if missing:
        return "incomplete", f"dispatcher {', '.join(missing)} not stated"
    links = task.get("links") if isinstance(task.get("links"), dict) else {}
    absent = [name for name in LINKS
              if not (isinstance(links.get(name), dict) and _text(links[name].get("ref")))]
    if absent:
        return "incomplete", f"no machine evidence for {', '.join(absent)}"
    broken = [name for name in LINKS if links[name].get("ok") is not True]
    if broken:
        return "failed", f"{', '.join(broken)} did not hold"
    worker = _text(task.get("worker"))
    witness = _text(links["independent_verification"].get("witness"))
    if not worker:
        return "failed", "no worker identity, so independent_verification cannot be independent"
    if not witness or witness == worker:
        return "failed", "independent_verification is not independent of the worker"
    return None


def verify(tasks, current) -> dict:
    """The dispatcher verdict over ``tasks`` against ``current``, the deployed identity."""
    ordered = sorted((task for task in tasks), key=_moment)
    streak: list[str] = []
    streak_identity = None
    replays: set[str] = set()
    seen: set[str] = set()
    judged = []
    for task in ordered:
        replay = json.dumps(task, sort_keys=True, separators=(",", ":"), default=str)
        record = {"task": task.get("task")}
        if replay in replays:
            judged.append({**record, "status": "duplicate",
                           "detail": "an exact replay of an earlier task record"})
            continue
        replays.add(replay)
        identity = _identity(task.get("dispatcher"))
        links = task.get("links") if isinstance(task.get("links"), dict) else {}
        keys = {f"task:{_text(task.get('task'))}"} | {
            f"{name}:{_text(links[name].get('ref'))}" for name in TASK_KEYS
            if isinstance(links.get(name), dict) and _text(links[name].get("ref"))}
        keys.discard("task:")
        conflicts = bool(keys & seen)
        seen |= keys
        defect = _defect(task, identity)
        if defect:
            status, detail = defect
            streak, streak_identity = [], None
        elif conflicts:
            status, detail = ("conflicting",
                              "reuses an earlier, different record's task id, assignment or result")
            streak, streak_identity = [], None
        elif streak_identity is not None and identity != streak_identity:
            status, detail = "rebased", "dispatcher revision, binding, configuration or host changed"
            streak, streak_identity = [task["task"]], identity
        else:
            status, detail = "qualified", "all six links hold"
            streak.append(task["task"])
            streak_identity = identity
        judged.append({**record, "status": status, "detail": detail, "streak": len(streak)})
    reason = None
    if len(streak) < REQUIRED:
        reason = f"{len(streak)} of {REQUIRED} consecutive distinct clean tasks"
    elif not all(_identity(current)):
        reason = "the deployed dispatcher identity is not fully stated (" + ", ".join(IDENTITY) + ")"
    elif _identity(current) != streak_identity:
        reason = "the streak is not on the deployed dispatcher identity"
    verdict = {
        "verdict": "proven" if reason is None else "unproven",
        "streak": len(streak),
        "required": REQUIRED,
        "identity": dict(zip(IDENTITY, streak_identity)) if streak_identity else None,
        "tasks": judged,
    }
    if reason:
        verdict["reason"] = reason
    return verdict


def main(argv=None) -> int:
    arguments = sys.argv[1:] if argv is None else argv
    if len(arguments) != 1:
        print("usage: dispatcher_proof.py LEDGER.json", file=sys.stderr)
        return 2
    ledger = json.loads(Path(arguments[0]).read_text(encoding="utf-8"))
    verdict = verify(ledger.get("tasks", []), ledger.get("current"))
    print(json.dumps(verdict, indent=2))
    return 0 if verdict["verdict"] == "proven" else 1


if __name__ == "__main__":
    raise SystemExit(main())
