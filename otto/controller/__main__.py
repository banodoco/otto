"""P4-5a: ``python -m otto.controller`` — the leaf entry point.

Deliberately *not* a subcommand of ``otto``: the leaf is pinned and deployed
separately, so it owns its own argument parser and imports nothing from
``otto.cli`` or ``otto.runtime``. See ``tests/test_controller_p4_5a.py`` for the
import-closure proof.

    python -m otto.controller --mode shadow --once --schedules deploy/default-schedules.json
    python -m otto.controller --serve --mode live --config /etc/otto/controller.toml
    python -m otto.controller --mode live --once --replay-since 2026-01-01T00:00:00Z --json
    python -m otto.controller --mode live --once --replay-since 2026-01-01T00:00:00Z --reconcile

Three live shapes, and they are not each other: ``--serve`` ticks, ``--once``/
``--window-seconds`` admits one owed occurrence per schedule, and the two operator
modes replay (:option:`--replay-since`, canonical order) or reconcile
(:option:`--reconcile`, unclaimed newest first) a bounded page of the requested
window without ever crossing the handoff's frozen cut line.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from .cadence import tick_for
from .cas import ControllerRefused
from .config import load_controller_config
from .fence import ScheduleStore
from .runner import (
    DEFAULT_MAX_IN_FLIGHT,
    FAILURE_ACTIONS,
    MAX_IN_FLIGHT,
    ControllerRunner,
    ShellLauncher,
    load_schedules,
    pulse_command,
)
from .service import RECOVERY_PAGE, _resolution, run_recovery, serve
from .shadow import ShadowLedger


def _env_default(name: str, fallback: str | None = None) -> str | None:
    value = os.environ.get(name)
    return value if value else fallback


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m otto.controller",
        description="P4-5a schedule controller: shadow-first, Git CAS fenced.")
    parser.add_argument("--mode", choices=("shadow", "live"), default="shadow",
                        help="shadow observes and never claims; live fences before dispatch")
    execution = parser.add_mutually_exclusive_group()
    execution.add_argument("--once", action="store_true", help="run one finite pass and exit")
    execution.add_argument("--serve", action="store_true",
                           help="run the foreground live controller from the frozen handoff")
    execution.add_argument("--max-ticks", type=int,
                           help="run up to N live schedule passes from the same frozen handoff; "
                                "in a recovery run (--reconcile / --replay-since) it bounds the "
                                "slots attempted, not the scan")
    recovery = parser.add_mutually_exclusive_group()
    recovery.add_argument("--reconcile-command-id", metavar="JOB_ID=COMMAND_ID",
                          help="--mode live --once: poll only this job; for an unidentified import use "
                               "SCHEDULE_ID@UTC=JOB_ID:COMMAND_ID or intent:ID=JOB_ID:COMMAND_ID")
    recovery.add_argument("--confirm-absent", metavar="JOB_ID",
                          help="--mode live --once: attest independently verified absence; spend, never retry. "
                               "For an unidentified import use SCHEDULE_ID@UTC or intent:ID")
    parser.add_argument("--schedules", default=_env_default("OTTO_CONTROLLER_SCHEDULES"),
                        help="JSON schedule document to evaluate")
    parser.add_argument("--repo", default=_env_default("OTTO_CONTROLLER_FENCE_REPO"),
                        help="git remote the fence refs live on (a bare repo path in tests)")
    parser.add_argument("--holder", default=_env_default("OTTO_CONTROLLER_HOLDER"),
                        help="this host's identity in the ownership generation")
    parser.add_argument("--ledger", default=_env_default("OTTO_CONTROLLER_LEDGER"),
                        help="shadow decision ledger (JSONL)")
    parser.add_argument("--workspace", default=_env_default("OTTO_CONTROLLER_WORKSPACE"),
                        help="dispatch-enabled workspace root (dev/otto.toml) the pinned "
                             "`otto task pulse` reads")
    parser.add_argument("--config", default=_env_default("OTTO_CONTROLLER_CONFIG"),
                        help="host-local authority config (a 0600 controller.toml)")
    parser.add_argument("--schedule-id", action="append", default=None,
                        help="fence only this schedule id (repeatable); default: every schedule")
    parser.add_argument("--pulse-cmd", default=None,
                        help="override the pinned Otto pulse contract, e.g. 'python3 -m otto task pulse --json'")
    parser.add_argument("--window-seconds", type=int, default=0,
                        help="replay this many seconds before now instead of a single instant")
    parser.add_argument("--max-in-flight", type=int,
                        default=_env_default("OTTO_CONTROLLER_MAX_IN_FLIGHT", str(DEFAULT_MAX_IN_FLIGHT)),
                        help=f"bounded concurrent jobs on this host, 1..{MAX_IN_FLIGHT} "
                             f"(default {DEFAULT_MAX_IN_FLIGHT}, or OTTO_CONTROLLER_MAX_IN_FLIGHT)")
    parser.add_argument("--launch-timeout", type=float,
                        default=_env_default("OTTO_CONTROLLER_TIMEOUT_SECONDS"),
                        help="wall-clock ceiling for one job, in seconds")
    parser.add_argument("--receipts-dir", default=_env_default("OTTO_CONTROLLER_RECEIPTS"),
                        help="directory the launcher writes one JSON receipt per job into")
    parser.add_argument("--host-lock", default=_env_default("OTTO_CONTROLLER_HOST_LOCK"),
                        help="shared per-host exclusion lock file")
    parser.add_argument("--replay-since",
                        help="replay the unclaimed slots of (this ISO instant, now] in canonical "
                             "order, one bounded page per run; a partial scan reports "
                             "complete=false and never crosses the frozen cut line")
    parser.add_argument("--reconcile", action="store_true",
                        help="retry only the unclaimed slots of the replay window (--replay-since "
                             "or --window-seconds), a bounded number: spent and held slots are "
                             "reported, never re-run")
    parser.add_argument("--json", action="store_true", help="print shadow decisions or live receipts as JSON")
    parser.add_argument("--print-cadence", action="store_true",
                        help="print the wake-up cadence generated from the declared "
                             "schedule (seconds, then its systemd OnCalendar) and exit; "
                             "this is what install.sh binds into the unit")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if not 1 <= args.max_in_flight <= MAX_IN_FLIGHT:
        print(f"--max-in-flight must be between 1 and {MAX_IN_FLIGHT}, not {args.max_in_flight}",
              file=sys.stderr)
        return 2
    # The host-local authority config is read first and strictly: a 0600
    # controller.toml fills every binding the command line and environment left
    # unset, and a malformed or over-permissive one refuses the whole run.
    try:
        config = load_controller_config(args.config)
    except ControllerRefused as exc:
        print(f"controller refused: {exc}", file=sys.stderr)
        return 1
    repo = args.repo or config.get("fence_repo")
    schedules_path = args.schedules or config.get("schedules")
    # The installer asks for the generated cadence before the host is bound: the
    # tick is a pure function of the declared schedule, so printing it needs no
    # repo, no ledger and no launcher.
    if args.print_cadence:
        if not schedules_path:
            print("--print-cadence needs a schedule document "
                  "(--schedules or OTTO_CONTROLLER_SCHEDULES)", file=sys.stderr)
            return 2
        try:
            declared = load_schedules(schedules_path)
        except (OSError, ValueError, ControllerRefused) as exc:
            print(f"cannot read schedules: {exc}", file=sys.stderr)
            return 2
        tick = tick_for(declared)
        print(tick.seconds)
        print(tick.on_calendar)
        return 0
    holder = args.holder or config.get("holder")
    workspace = args.workspace or config.get("workspace")
    if not repo:
        print("a fence repo is required (--repo or OTTO_CONTROLLER_FENCE_REPO)", file=sys.stderr)
        return 2
    if not schedules_path:
        print("a schedule document is required (--schedules or OTTO_CONTROLLER_SCHEDULES)",
              file=sys.stderr)
        return 2
    mode = args.mode
    if args.max_ticks is not None and (mode != "live" or args.max_ticks < 1):
        print("--max-ticks requires live mode and a positive count", file=sys.stderr)
        return 2
    resolution = None
    if args.reconcile_command_id is not None or args.confirm_absent is not None:
        if (mode != "live" or not args.once or args.schedule_id or args.replay_since or args.window_seconds
                or args.reconcile):
            print("recovery requires --mode live --once and an exact identity", file=sys.stderr)
            return 2
        try:
            resolution = _resolution(args.reconcile_command_id, args.confirm_absent)
        except ControllerRefused as exc:
            print(f"invalid recovery: {exc}", file=sys.stderr)
            return 2
    if args.serve and (mode != "live" or not holder or not workspace or args.replay_since
                       or args.window_seconds or args.reconcile or args.schedule_id or args.pulse_cmd):
        print("--serve requires live mode, holder, workspace and the full pinned schedule; "
              "replay and pulse overrides are not allowed", file=sys.stderr)
        return 2
    if args.reconcile and not (args.replay_since or args.window_seconds):
        print("--reconcile retries the unclaimed slots of a replay window: name one with "
              "--replay-since or --window-seconds", file=sys.stderr)
        return 2

    try:
        schedules = load_schedules(schedules_path)
    except (OSError, ValueError, ControllerRefused) as exc:
        print(f"cannot read schedules: {exc}", file=sys.stderr)
        return 2
    selected = None
    if args.schedule_id:
        wanted = set(args.schedule_id)
        selected = {spec.schedule_id for spec in schedules if spec.schedule_id in wanted or spec.name in wanted}
        if mode == "shadow":
            schedules = [spec for spec in schedules if spec.schedule_id in selected]
    if not schedules or (selected is not None and not selected):
        print("no schedules selected", file=sys.stderr)
        return 2

    # One fence per schedule: a single ref for every schedule would make two
    # unrelated schedules contend, and two refs would make the owner/generation
    # check non-atomic with the slot reservation it fences. The store builds a
    # *real* fence for each schedule and refuses the ``refs/otto/coordination``
    # namespace collision, so no dispatch path is ever handed ``fence=None``.
    try:
        store = ScheduleStore(repo, [spec.schedule_id for spec in schedules])
    except ControllerRefused as exc:
        print(f"controller store refused: {type(exc).__name__}", file=sys.stderr)
        return 1

    ledger_path = (args.ledger or config.get("ledger")
                   or str(Path(os.environ.get("TMPDIR", "/tmp")) /
                          "otto-controller-shadow.jsonl"))
    # `otto task pulse` reads a dispatch-enabled workspace (`dev/otto.toml`), not
    # a bare repository root, so the workspace is bound onto the pulse contract.
    pulse_cmd = args.pulse_cmd.split() if args.pulse_cmd else pulse_command(workspace)

    launcher_kwargs: dict[str, object] = {
        "host": holder, "max_in_flight": args.max_in_flight}
    if args.launch_timeout is not None:
        launcher_kwargs["timeout_s"] = args.launch_timeout
    if mode == "live":
        root = Path(os.environ.setdefault("OTTO_CONTROLLER_STATE_DIR", "/var/lib/otto-controller"))
        os.environ.update(OTTO_CONTROLLER_FENCE_REPO=repo, OTTO_CONTROLLER_SCHEDULES=schedules_path)
        if workspace:
            os.environ["OTTO_CONTROLLER_WORKSPACE"] = workspace
        if holder:
            os.environ["OTTO_CONTROLLER_HOLDER"] = holder
        if args.config:
            os.environ["OTTO_CONTROLLER_CONFIG"] = args.config
        launcher_kwargs.update(receipts_dir=root / "receipts", host_lock=root / "controller.lock")
    if args.receipts_dir:
        launcher_kwargs["receipts_dir"] = args.receipts_dir
    if args.host_lock:
        launcher_kwargs["host_lock"] = args.host_lock

    launcher = None
    try:
        launcher = ShellLauncher(**launcher_kwargs)
        runner = ControllerRunner(schedules, fence=store, pulse_cmd=pulse_cmd, mode=mode,
                                  ledger=ShadowLedger(ledger_path), holder=holder, launcher=launcher)
        if args.serve:
            serve(runner)
            return 0
        since = args.replay_since
        if since is None and args.window_seconds:
            from datetime import datetime, timedelta, timezone
            since = (datetime.now(timezone.utc) -
                     timedelta(seconds=args.window_seconds)).strftime("%Y-%m-%dT%H:%M:%SZ")
        if mode == "live":
            # An operator recovery mode is never ordinary admission: it scans the
            # whole requested window through the fence, attempts one bounded page
            # of what nothing already holds, stops at the frozen cut line, and
            # reports whether the window was finished. Only a run that asks for
            # neither mode takes the tick path.
            if args.reconcile or args.replay_since is not None:
                run = run_recovery(runner, since=since, selected=selected,
                                   mode="reconcile" if args.reconcile else "replay",
                                   page=args.max_ticks or RECOVERY_PAGE)
                report = run.to_dict()
                if args.json:
                    print(json.dumps(report, indent=2, sort_keys=True))
                else:
                    for decision in run.decisions:
                        print(f"{decision.key_name}\t{decision.action}\t{decision.reason}")
                    print("recovery\t"
                          f"mode={report['mode']}\tsince={report['since']}\tuntil={report['until']}\t"
                          f"cut_line={report['cut_line']}\tscanned={report['scanned']}\t"
                          f"attempted={report['attempted']}\t"
                          f"complete={'true' if report['complete'] else 'false'}\t"
                          f"before_cut_line={len(report['before_cut_line'])}\t"
                          f"skipped={json.dumps(report['skipped'], sort_keys=True)}")
                failed = sum(decision.action in FAILURE_ACTIONS for decision in run.decisions)
                if failed:
                    print(f"{failed} slot(s) did not complete cleanly", file=sys.stderr)
                return int(bool(failed))
            results = serve(runner, max_ticks=args.max_ticks or 1, selected=selected,
                            since=since, resolution=resolution)
            if args.json:
                print(json.dumps(results, indent=2, sort_keys=True))
            else:
                for result in results:
                    print(f"{result['schedule_id']}\t{result['status']}\t{result.get('reason', '')}")
            failed = sum(r["status"] in ("failed", "unknown", "timeout") for r in results)
            if failed:
                print(f"{failed} slot(s) did not complete cleanly", file=sys.stderr)
            return int(bool(failed))
        decisions = (runner.reconcile_unclaimed_slots(since) if args.reconcile
                     else runner.run_once(since=since))
    except (ControllerRefused, OSError, ValueError, KeyError) as exc:
        print(f"controller refused: {type(exc).__name__ if args.serve else exc}", file=sys.stderr)
        return 1
    finally:
        if launcher is not None:
            launcher.close()
        store.close()

    if args.json:
        print(json.dumps([decision.to_dict() for decision in decisions], indent=2, sort_keys=True))
    else:
        for decision in decisions:
            print(f"{decision.key_name}\t{decision.action}\t{decision.reason}")
    # A non-zero child exit — or a crash whose outcome is unknown — must reach
    # the caller: the run is not a success just because the loop finished.
    failed = [decision for decision in decisions if decision.action in FAILURE_ACTIONS]
    if failed:
        print(f"{len(failed)} slot(s) did not complete cleanly", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
