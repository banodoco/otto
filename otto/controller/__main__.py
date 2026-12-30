"""P4-5a: ``python -m otto.controller`` — the leaf entry point.

Deliberately *not* a subcommand of ``otto``: the leaf is pinned and deployed
separately, so it owns its own argument parser and imports nothing from
``otto.cli`` or ``otto.runtime``. See ``tests/test_controller_p4_5a.py`` for the
import-closure proof.

    python -m otto.controller --mode shadow --once --schedules deploy/default-schedules.json
    python -m otto.controller --serve --mode live --config /etc/otto/controller.toml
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
    FAILURE_ACTIONS,
    MAX_IN_FLIGHT,
    ControllerRunner,
    ShellLauncher,
    load_schedules,
    pulse_command,
)
from .service import serve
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
    parser.add_argument("--max-in-flight", type=int, default=MAX_IN_FLIGHT,
                        help=f"bounded concurrent jobs on this host (default {MAX_IN_FLIGHT})")
    parser.add_argument("--launch-timeout", type=float,
                        default=_env_default("OTTO_CONTROLLER_TIMEOUT_SECONDS"),
                        help="wall-clock ceiling for one job, in seconds")
    parser.add_argument("--receipts-dir", default=_env_default("OTTO_CONTROLLER_RECEIPTS"),
                        help="directory the launcher writes one JSON receipt per job into")
    parser.add_argument("--host-lock", default=_env_default("OTTO_CONTROLLER_HOST_LOCK"),
                        help="shared per-host exclusion lock file")
    parser.add_argument("--replay-since",
                        help="replay every slot in (this ISO instant, now] in canonical order")
    parser.add_argument("--reconcile", action="store_true",
                        help="retry only unclaimed slots of the replay window, a bounded number")
    parser.add_argument("--json", action="store_true", help="print decisions as JSON")
    parser.add_argument("--print-cadence", action="store_true",
                        help="print the wake-up cadence generated from the declared "
                             "schedule (seconds, then its systemd OnCalendar) and exit; "
                             "this is what install.sh binds into the unit")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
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
    if args.serve and (mode != "live" or not holder or not workspace or args.replay_since
                       or args.window_seconds or args.reconcile or args.schedule_id or args.pulse_cmd):
        print("--serve requires live mode, holder, workspace and the full pinned schedule; "
              "replay and pulse overrides are not allowed", file=sys.stderr)
        return 2

    try:
        schedules = load_schedules(schedules_path)
    except (OSError, ValueError, ControllerRefused) as exc:
        print(f"cannot read schedules: {exc}", file=sys.stderr)
        return 2
    if args.schedule_id:
        wanted = set(args.schedule_id)
        schedules = [spec for spec in schedules if spec.schedule_id in wanted or spec.name in wanted]
    if not schedules:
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
    if args.serve:
        root = Path(os.environ.setdefault("OTTO_CONTROLLER_STATE_DIR", "/var/lib/otto-controller"))
        os.environ.update(OTTO_CONTROLLER_FENCE_REPO=repo, OTTO_CONTROLLER_WORKSPACE=workspace,
                          OTTO_CONTROLLER_HOLDER=holder, OTTO_CONTROLLER_SCHEDULES=schedules_path)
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
