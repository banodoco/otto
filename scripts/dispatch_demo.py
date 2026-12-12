"""Run an offline dispatch pass from a source checkout. No credentials or live boards."""
import argparse
from contextlib import ExitStack
from dataclasses import replace
from functools import partial
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Lock

# Use the repository's simulated board and identity ports, with the real
# admission, custody, Git, subprocess and detached proof implementations.
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
from otto.dispatch_project import project_cards
from otto.dispatch_schedule import scheduled_cards
from otto.dispatch_selection import selection_reader
from otto.dispatch_workers import Permit, enable_handoffs, inspect_handoffs, run_cli, serve_pass
from test_dispatch_admission import Rig, WORKER2, card
from test_dispatch_binding import _confirmed, record_started
from test_dispatch_workspace import commit, git


# Each CLI must see every other CLI enter the barrier before doing its work.
# A serialized lane times out instead of reporting spurious concurrency.
WORKER = """
import os, subprocess, sys, time
from pathlib import Path
gate, count, name, task = sys.argv[1:]
gate = Path(gate)
(gate / name).write_text(str(os.getpid()))
deadline = time.monotonic() + 30
while len(list(gate.iterdir())) < int(count):
    if time.monotonic() >= deadline:
        raise TimeoutError("sibling did not reach the barrier")
    time.sleep(0.02)
Path(name).write_text(task)
subprocess.run(["git", "add", "--", name], check=True)
subprocess.run(["git", "-c", "user.name=Demo", "-c", "user.email=demo@example.org",
                "commit", "-qm", task], check=True)
"""
CHECK = """
from pathlib import Path
import sys
if Path(sys.argv[1]).read_text() != sys.argv[2]:
    raise SystemExit("wrong project artifact")
if sys.argv[3] == "True" and Path("sibling").read_text() != "landed":
    raise SystemExit("missing new destination content")
"""


class Cleanup(ExitStack):
    addCleanup = ExitStack.callback  # Rig registers its temporary coordinator here.


TABLE = """| Task / outcome | Route | Depends on | Scope | Focused proof | Progress |
|---|---|---|---|---|---|
| A-1 Write project artifact | X | — | {name} | verify artifact contents | [ ] |
"""


def demo(scope, *, mixed=False, refresh=False):
    with Cleanup() as stack:
        root = Path(stack.enter_context(TemporaryDirectory())).resolve()
        source, gate = root / "source", root / "barrier"
        gate.mkdir()
        git(root, "init", "-q", "-b", "main", str(source))
        projects = ("alpha",) if mixed else ("alpha", "beta")
        for project in projects:
            base = commit(source, f"projects/{project}/tasks.md", TABLE.format(name=project))

        def bound(task, row, order):
            worker = dict(holder=WORKER2, binding="worker-2/g1") if task.startswith("task:beta/") else {}
            item = card(task, row_order=order, **worker)
            admission = dict(item.fields["admission"], bases={"fixture/one": base})
            return replace(item, fields={"admission": admission})

        cards = []
        for project in projects:
            path = source / "projects" / project / "tasks.md"
            cards.extend(project_cards("project:" + project, path.read_text(), bind=bound))
        if mixed:
            cards.extend(scheduled_cards("task:beta/DAILY", ["2026-12-10T10:22:30Z"],
                                         bind=lambda task, due, previous: bound(task, None, 0)))
        rig = Rig(stack, cards)
        if mixed:
            rig.decorate_cards = partial(selection_reader, version="demo-v1",
                                         priority=lambda c: 0 if c.task.startswith("task:beta/") else 1)
            rig.at("2026-12-10T10:22:00Z")
            early = rig.plan()
            if early.refusals.get(cards[-1].task) != ("selection-wait",):
                raise RuntimeError("future occurrence was not deferred")
            rig.at("2026-12-10T10:22:30Z")
            if rig.plan().choice().task != cards[-1].task:
                raise RuntimeError("due occurrence did not receive configured priority")
            rig.at("2026-12-10T11:59:00Z")
        enable_handoffs(rig.store)
        expected = set(rig.snapshot().scope.tasks_for(scope))
        if len(expected) != (2 if scope == "lane:alpha" else 1):
            raise RuntimeError("unexpected project scope")
        board_lock = Lock()
        destination = base
        replies = {}

        def name(task):
            return task.split("/")[0].removeprefix("task:")

        def claim(plan, choice):
            if choice != plan.choice():
                raise RuntimeError("unexpected claim order")
            return _confirmed(rig, plan, "claim-" + name(choice.task))

        def authorize(choice):
            project = name(choice.task)
            return Permit(source, "main", "task/" + project, (project,),
                          (sys.executable, "-I", "-c", CHECK, project, choice.task, str(refresh)), "offline-v1")

        def worker(job):
            task = job.choice.task
            project = name(task)

            def started(take, pid):
                os.kill(pid, 0)
                launch = f"pid-{pid}"
                with board_lock:
                    record_started(rig, job.receipt, launch)
                return launch

            def reply(take):
                nonlocal destination
                head = git(take.workspace.path, "rev-parse", "HEAD")
                with board_lock:
                    # Both workers crossed the barrier on the original base.
                    if refresh and destination == base:
                        destination = commit(source, "sibling", "landed")
                    replies[task] = head
                return head, "result-" + project

            def approve(choice, head, target):
                if choice == job.choice and replies[task] == head and target == destination:
                    return "offline-grant-" + project

            return run_cli(job, "cli-" + project,
                           (sys.executable, "-I", "-c", WORKER, str(gate),
                            str(len(expected)), project, task),
                           started=started, reply=reply, timeout=60,
                           authorize_refresh=approve if refresh else None,
                           env={"HOME": str(root), "PATH": os.environ["PATH"]})

        completed = []

        def run_wave():
            return serve_pass(scope, rig.store, refresh=rig.refresh, claim=claim,
                              authorize=authorize, scratch=root, routes={"web": worker},
                              parallelism=2, on_result=lambda item: completed.append(item.task))

        outcomes = run_wave()
        for item in outcomes:
            if item.attention is not None:
                raise RuntimeError(f"{item.task}: dispatch failed") from item.attention

        rig.restart()
        before = len(rig.sent)
        if run_wave() or len(rig.sent) != before:
            raise RuntimeError("reopening a served wave repeated work")
        rows = inspect_handoffs(rig.store)
        heads = {item.task: item.result.head for item in outcomes}
        if (set(heads) != expected or sorted(completed) != sorted(expected)
                or {r["task"] for r in rows} != expected or len(rows) != len(rig.sent)
                or len(rows) != len(expected) or len(set(heads.values())) != len(expected)
                or git(source, "rev-parse", "HEAD") != destination):
            raise RuntimeError("unexpected tasks, launches, commits or source movement")

        results = []
        for row in rows:
            task = row["task"]
            artifact = json.loads(row["integration"]) if refresh else row
            head = artifact["head"]
            if refresh:
                parents = git(artifact["path"], "show", "-s", "--format=%P", head)
                if parents.split() != [destination, replies[task]] or row["head"] != replies[task]:
                    raise RuntimeError("incorrect integration parents")
            project = name(task)
            pid = int((gate / project).read_text())
            if (row["phase"] != "proved" or row["launch"] != f"pid-{pid}"
                    or heads[task] != head or git(artifact["path"], "show", head + ":" + project) != task):
                raise RuntimeError(f"{task}: saved proof does not match worker or artifact")
            results.append(dict(task=task, pid=pid, head=head, worker_head=row["head"], phase=row["phase"]))
        return dict(scope=scope, source=base, destination=destination, barrier=len(results), reservations=len(rig.sent),
                    completion_order=completed, recovered_after_reopen=results,
                    new_reservations_after_restart=len(rig.sent) - before)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scope", choices=("lane:alpha", "project:alpha", "project:beta"),
                        default="lane:alpha")
    parser.add_argument("--mixed", action="store_true", help="use a scheduled occurrence for beta")
    parser.add_argument("--refresh", action="store_true", help="advance the destination after launch")
    args = parser.parse_args()
    print(json.dumps(demo(args.scope, mixed=args.mixed, refresh=args.refresh), indent=2))
