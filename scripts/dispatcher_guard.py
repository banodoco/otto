"""One local OMP process per delivery lane, across checkouts.

Use the same absolute --state-dir for every caller. Bind a verified incumbent
once (generation 0). Check its current generation before dispatching. Only
resume may start OMP, and only with a handoff after the old process has exited.
Transfer adopts an already verified replacement. Neither operation expires a
live process on the basis of time, silence, or missing terminal metadata.
"""
import argparse
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from uuid import UUID

ROLES = ("transitions-dispatch-manager", "boards-hosts-manager", "templates-dispatcher", "fleet-dispatcher")
# The planning alias is not a second registry identity for fleet-dispatcher.
FLEET_ROLE = "fleet-operations-manager"


def session_id(value):
    return str(UUID(value))


def omp_sessions(tty, argv):
    """Match normal OMP launches using resume arguments or OMP's terminal record."""
    if Path(argv[0]).name == "bun":
        argv = argv[1:]
    if not argv or Path(argv[0]).name != "omp":
        return set()
    sessions = set()
    for index, flag in enumerate(argv):
        if flag == "--":
            break
        if flag == "--session-id" and index + 1 < len(argv):
            value = argv[index + 1]
        elif flag.startswith("--session-id="):
            value = flag.split("=", 1)[1]
        elif flag in ("--resume", "--session", "-r") and index + 1 < len(argv):
            sessions.add(Path(argv[index + 1]).stem.split("_")[-1])
            continue
        else:
            continue
        try:
            if str(UUID(value)) == value:
                sessions.add(value)
        except (ValueError, AttributeError):
            continue
    if tty not in ("?", "??", "-") and Path(tty).name == tty:
        record = Path.home() / ".omp" / "agent" / "terminal-sessions" / tty
        try:
            lines = record.read_text().splitlines()
        except FileNotFoundError:
            pass
        else:
            if lines and lines[-1].endswith(".jsonl"):
                sessions.add(Path(lines[-1]).stem.split("_")[-1])
    return sessions


def processes():
    """Snapshot PID/start pairs and visible OMP session identities on this host."""
    listing = subprocess.check_output(
        ["ps", "-Aww", "-o", "pid=,lstart=,tty=,command="],
        env={**os.environ, "LC_ALL": "C", "TZ": "UTC"}, text=True, errors="replace"
    )
    starts, sessions = {}, {}
    for line in listing.splitlines():
        fields = line.split(maxsplit=7)
        if len(fields) < 8 or not fields[0].isdigit():
            continue
        pid = int(fields[0])
        starts[pid] = " ".join(fields[1:6])
        sessions[pid] = omp_sessions(fields[6], fields[7].split())
    if os.getpid() not in starts:
        raise ValueError("incomplete process listing")
    return starts, sessions


def guard(args):
    # Never bind the planning alias, including on direct Python calls.
    if args.role == FLEET_ROLE:
        raise ValueError("Fleet identity and custody gate is not connected")
    if args.role not in ROLES or args.action not in ("bind", "status", "check", "transfer", "resume"):
        raise ValueError("unknown dispatcher role or action")
    directory = args.state_dir
    if not directory.is_absolute():
        raise ValueError("use one shared absolute --state-dir")
    path = directory / "dispatchers.sqlite3"
    if args.action == "bind":
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    elif not path.is_file():
        raise ValueError("no dispatcher registry here")

    # The lock covers observation and reservation. Keep prior generations as
    # handoff evidence, including a failed exec whose PID has since exited.
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    try:
        db.execute("BEGIN IMMEDIATE")
        db.execute("""CREATE TABLE IF NOT EXISTS bindings (
            role TEXT, generation INTEGER, session TEXT, pid INTEGER,
            started TEXT, handoff TEXT, PRIMARY KEY (role, generation))""")
        row = db.execute("SELECT * FROM bindings WHERE role=? ORDER BY generation DESC LIMIT 1",
                         (args.role,)).fetchone()
        if not row and args.action != "bind":
            raise ValueError("unbound role")
        if row and args.action == "bind":
            raise ValueError("role already bound, use status")
        if args.action != "status" and args.generation != (row["generation"] if row else 0):
            raise ValueError("stale generation")
        starts, sessions = processes()
        if row:
            alive = starts.get(row["pid"]) == row["started"]
            if args.action == "status":
                return {**row, "process_present": alive,
                        "session_matches": alive and sessions[row["pid"]] == {row["session"]}}
            if args.action == "check":
                if not alive or (args.pid, args.session) != (row["pid"], row["session"]):
                    raise ValueError("not the current dispatcher process")
            else:
                if alive or any(row["session"] in ids for ids in sessions.values()):
                    raise ValueError("previous dispatcher process or session still present")
                if not args.handoff.strip():
                    raise ValueError("handoff reference required")
                if args.action == "resume" and args.session != row["session"]:
                    raise ValueError("resume requires the bound session")

        matches = {pid for pid, ids in sessions.items() if args.session in ids}
        if args.action == "resume":
            # exec preserves this PID and start time. A competing resume sees
            # this reservation even before the terminal metadata is available.
            pid = os.getpid()
        else:
            pid = args.pid
            if matches != {pid} or sessions.get(pid) != {args.session}:
                raise ValueError("missing, conflicting or duplicate OMP process identity")
        # Generations are role-local. Compare every other incumbent, including
        # on check, without treating a retired generation as still active.
        others = db.execute("""SELECT session, pid, started FROM bindings JOIN
            (SELECT role, MAX(generation) AS generation FROM bindings GROUP BY role)
            USING (role, generation) WHERE role != ?""", (args.role,))
        if any(args.session == other["session"] or
               (pid, starts[pid]) == (other["pid"], other["started"]) for other in others):
            raise ValueError("dispatcher already bound to another role")
        if args.action == "check":
            return dict(row)

        result = dict(role=args.role, generation=args.generation + 1, session=args.session,
                      pid=pid, started=starts[pid], handoff=getattr(args, "handoff", None))
        db.execute("""INSERT INTO bindings VALUES
                      (:role, :generation, :session, :pid, :started, :handoff)""", result)
        db.commit()
        return result
    finally:
        db.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    for name in ("bind", "status", "check", "transfer", "resume"):
        cmd = actions.add_parser(name)
        cmd.add_argument("role", choices=ROLES)
        cmd.add_argument("--state-dir", type=Path, required=True)
        if name != "status":
            cmd.add_argument("--session", type=session_id, required=True)
            cmd.add_argument("--generation", type=int, required=True)
        if name in ("bind", "check", "transfer"):
            cmd.add_argument("--pid", type=int, required=True)
        if name in ("resume", "transfer"):
            cmd.add_argument("--handoff", required=True, help="verified handoff reference")
    args = parser.parse_args(argv)
    try:
        result = guard(args)
        print(json.dumps(result), flush=True)
        if args.action == "resume":
            os.execvp("omp", ["omp", "--resume", args.session])
    except (ValueError, sqlite3.Error, OSError, subprocess.SubprocessError) as exc:
        print(f"dispatcher guard refused: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
