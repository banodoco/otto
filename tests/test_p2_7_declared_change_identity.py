"""P2-7: a declared invocation's durable change identity binds its content.

``invoke_declared`` commits through ``transitions.apply``, whose durable
identity is ``change_identity``: the transition, its resolved arguments and
each bound effect's canonical ``target`` and ``payload``. The declaration path
bound neither (``arguments=()``, ``target=None``/``payload=None`` per item), so
on a git-backed root -- whose ``workspace_journal`` is the durable
``<root>/.otto/commit.db`` -- two *distinct* invocations of one declared
transition shared a single identity, and the second was silently dropped as a
replay: ``changed=()``, no finding. The suite never saw it because declaration
tests run in a non-git tempdir (an in-process ledger per call) and/or
``dry_run=True``.

These are the git-backed controls. Two distinct invocations -- a generic
declaration fixture and the shipped ``pack:delivery`` lifecycle declarations
driven through the same ``transitions.invoke`` seam ``otto transition`` uses --
must each apply and mutate their own target, while a genuine replay of one
intent still reconciles without applying twice.
"""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from otto.config import load_workspace
from otto.declarations import invoke_declared, resolve_declared
from otto.transitions import invoke

REPO = Path(__file__).resolve().parents[1]
SHIPPED = REPO / "templates" / "delivery" / "transitions"

NOTE = """# Ready

**Status:** proposed
"""

# -- a generic workspace-authored declaration ---------------------------------

BASE_TOML = '''version = 1
[workspace]
name = "example"
skill_namespace = "example-"
[paths]
notes = "notes"
[ids.note]
policy = "slug"
source = "stem"
[[record_kinds]]
name = "note"
root = "notes"
files = ["*.md"]
reader = "headers"
[adapters]
module = "adapter.py"
[transitions]
directory = "transitions"
rules = "register_rules"
'''

ADAPTER = '''\
from pathlib import Path

from otto.declarations import RuleEntry, RuleRegistry
from otto.transitions import Effect


def append_line(ctx, bound):
    """Append one line per application: a double-apply is visible."""
    log = Path(ctx.root) / "applied.log"
    text = str(bound.get("text"))

    def needed():
        return True

    def apply():
        with log.open("a", encoding="utf-8") as fh:
            fh.write(text + "\\n")
        return "applied.log"

    return Effect("append-line", "change", needed, apply)


def register_rules(workspace):
    return RuleRegistry(effects={"test.append-line": RuleEntry(append_line)})
'''

SET_NOTE = '''version = 1
name = "set-note"
description = "Set the Status field on the bound note"
arguments = [
  { name = "record", type = "string", position = 1, required = true },
  { name = "value", type = "string", position = 2, required = true },
]
[authority]
actor = { literal = "manager" }
allowed = { literal = ["manager"] }
roles = ["manager"]
source = "transitions/set-note.toml#authority"
[[bindings]]
name = "target"
kind = "record"
record_kind = "note"
id = { arg = "record" }
[[effects]]
id = "set-status"
builtin = "set-field"
inputs = { target = { binding = "target" }, field = { literal = "Status" }, value = { arg = "value" } }
'''

LOG_LINE = '''version = 1
name = "log-line"
description = "Append one line to the applied log"
arguments = [
  { name = "text", type = "string", position = 1, required = true },
]
[authority]
actor = { literal = "manager" }
allowed = { literal = ["manager"] }
roles = ["manager"]
source = "transitions/log-line.toml#authority"
[[effects]]
id = "append"
rule = "test.append-line"
inputs = { text = { arg = "text" } }
'''


class GitBackedDeclarationTests(unittest.TestCase):
    """A declaration over a git-backed root commits through the durable ledger."""

    def setUp(self):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.root = Path(holder.name).resolve()
        (self.root / ".git").mkdir()
        (self.root / "notes").mkdir()
        for name in ("a", "b"):
            (self.root / f"notes/{name}.md").write_text(NOTE, encoding="utf-8")
        (self.root / "transitions").mkdir()
        (self.root / "otto.toml").write_text(BASE_TOML, encoding="utf-8")
        (self.root / "adapter.py").write_text(ADAPTER, encoding="utf-8")
        (self.root / "transitions/set-note.toml").write_text(SET_NOTE, encoding="utf-8")
        (self.root / "transitions/log-line.toml").write_text(LOG_LINE, encoding="utf-8")
        self.workspace = load_workspace(self.root)
        self.assertTrue((self.root / ".git").is_dir())

    def declared(self, name):
        declaration, error = resolve_declared(self.workspace, name)
        self.assertIsNone(error)
        return declaration

    def run_declared(self, name, argv):
        return invoke_declared(self.workspace, self.declared(name), list(argv))

    def applied(self):
        log = self.root / "applied.log"
        return log.read_text(encoding="utf-8").splitlines() if log.exists() else []

    def test_two_distinct_invocations_both_apply_and_mutate_their_own_target(self):
        first = self.run_declared("set-note", ["a", "yes"])
        second = self.run_declared("set-note", ["b", "no"])
        self.assertEqual(first.status, "applied", first.render())
        self.assertEqual(second.status, "applied", second.render())
        self.assertEqual(tuple(second.changed), ("notes/b.md",))
        self.assertIn("**Status:** yes", (self.root / "notes/a.md").read_text(encoding="utf-8"))
        self.assertIn("**Status:** no", (self.root / "notes/b.md").read_text(encoding="utf-8"))

    def test_a_genuine_replay_reconciles_and_a_distinct_intent_still_applies(self):
        first = self.run_declared("log-line", ["one"])
        self.assertEqual(first.status, "applied", first.render())
        self.assertEqual(self.applied(), ["one"])
        replay = self.run_declared("log-line", ["one"])
        self.assertEqual(replay.status, "no-op", replay.render())
        self.assertEqual(self.applied(), ["one"], "one intent must not apply twice")
        distinct = self.run_declared("log-line", ["two"])
        self.assertEqual(distinct.status, "applied", distinct.render())
        self.assertEqual(self.applied(), ["one", "two"])


# -- the shipped pack:delivery lifecycle declarations --------------------------

BOARD_REPO = "fixture/one"
BOARD_NUMBER = 61
POSTER = "fixture-poster"
COMMENTS: dict[str, dict] = {}


def _offline_board_api(method, endpoint, payload=None, *, credentials):
    """The GitHub REST seam, offline: one comment round-trip per marker."""
    if method == "GET" and endpoint == "/user":
        return {"login": POSTER}
    if method == "POST" and endpoint == f"/repos/{BOARD_REPO}/issues/{BOARD_NUMBER}/comments":
        native = str(len(COMMENTS) + 1)
        body = json.loads(payload.decode("utf-8"))["body"] if payload else None
        item = {"id": int(native), "body": body,
                "html_url": (f"https://github.com/{BOARD_REPO}/issues/{BOARD_NUMBER}"
                             f"#issuecomment-{native}"),
                "issue_url": f"https://api.github.com/repos/{BOARD_REPO}/issues/{BOARD_NUMBER}",
                "user": {"login": POSTER}}
        COMMENTS[native] = item
        return item
    if method == "GET" and endpoint.startswith(
            f"/repos/{BOARD_REPO}/issues/{BOARD_NUMBER}/comments?"):
        return list(COMMENTS.values())
    if method == "GET" and endpoint.startswith(f"/repos/{BOARD_REPO}/issues/comments/"):
        return COMMENTS[endpoint.rsplit("/", 1)[-1]]
    raise AssertionError(f"unexpected board request: {method} {endpoint}")


PACKAGED_TOML = '''version = 1
[workspace]
name = "example"
skill_namespace = "example-"
[adapters]
module = "adapter.py"
[kinds.project]
name = "projects"
folder = "projects"
[transitions]
directory = "transitions"
rules = "register_rules"
'''

PACKAGED_ADAPTER = '''\
from types import SimpleNamespace

from otto.declarations import RecordHandle, RuleEntry, RuleRegistry, StateRead


def read_lifecycle(invocation):
    """The trusted facts the shipped delivery declarations read, per task."""
    project = str(invocation.arguments.get("project"))
    task = str(invocation.arguments.get("task"))
    fields = {"project": project, "task": task, "source": "rev-1",
              "progress": f"[x] claimed {task}",
              "reservation": "reserve-a1",
              "review-round": "R1", "review-range": "b..c"}
    record = SimpleNamespace(fields=fields, status="active")
    ref = SimpleNamespace(kind="project", id=project)
    evidence = RecordHandle("evidence", ref, f"projects/{project}/plan.md",
                            "rig-identity", record)
    return StateRead({"actor": "orchestrator", "allowed": ["orchestrator"],
                      "source": "rev-1", "holder": "manager-1",
                      "claimable_progress": "manager-1",
                      "board": {"repository": "fixture/one", "number": 61},
                      "evidence": evidence})


def register_rules(workspace):
    return RuleRegistry(readers={"software.lifecycle": RuleEntry(read_lifecycle)})
'''

RIG_PLAN = """# Alpha

**Project:** alpha
**Status:** active
"""

RIG_TASKS = """# Tasks — Alpha

| Task / outcome | Route | Depends on | Scope | Focused proof | Progress |
| --- | --- | --- | --- | --- | --- |
| A-1 Build | N | — | lib | test build | manager-1 |
| A-2 Test | N | A-1 | lib | test test | manager-1 |
"""


class ShippedLifecycleIdentityTests(unittest.TestCase):
    """The shipped lifecycle declarations commit per task on a git-backed root.

    The declaration bytes are the package's own (``templates/delivery/
    transitions``); the rig supplies only the trusted ``software.lifecycle``
    facts the declarations read, as the suite's other consumer rigs do, and the
    board is the offline REST seam. Both invocations travel the same
    ``transitions.invoke`` -> ``invoke_declared`` seam ``otto transition`` uses.
    """

    def setUp(self):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.root = Path(holder.name).resolve()
        (self.root / ".git").mkdir()
        (self.root / "transitions").mkdir()
        (self.root / "projects/alpha").mkdir(parents=True)
        (self.root / "otto.toml").write_text(PACKAGED_TOML, encoding="utf-8")
        (self.root / "adapter.py").write_text(PACKAGED_ADAPTER, encoding="utf-8")
        (self.root / "projects/alpha/plan.md").write_text(RIG_PLAN, encoding="utf-8")
        (self.root / "projects/alpha/tasks.md").write_text(RIG_TASKS, encoding="utf-8")
        self.declarations = {}
        for name in ("task-claim", "review-start"):
            self.declarations[name] = (SHIPPED / f"{name}.toml").read_bytes()
            (self.root / "transitions" / f"{name}.toml").write_bytes(
                self.declarations[name])
        self.workspace = load_workspace(self.root)
        env = patch.dict(os.environ, {
            "GH_TOKEN": "offline-board-token",
            "OTTO_BOARD_TRANSPORT": "rest",
            "OTTO_BOARD_POSTER": POSTER,
            "OTTO_BOARD_SEND_STORE": str(self.root / "board.sqlite")})
        env.start()
        self.addCleanup(env.stop)
        api = patch("otto.effects.github_api", side_effect=_offline_board_api)
        api.start()
        self.addCleanup(api.stop)

    def tasks(self):
        return (self.root / "projects/alpha/tasks.md").read_text(encoding="utf-8")

    def progress(self, task):
        for line in self.tasks().splitlines():
            if line.startswith(f"| {task} "):
                return line.split("|")[-2].strip()
        raise AssertionError(f"task row {task} is missing")

    def test_task_claim_reserves_both_tasks_through_the_durable_ledger(self):
        first = invoke(self.workspace, "task-claim", ("alpha", "A-1", "--session", "s",
                                                     "--holder", "manager-1"))
        second = invoke(self.workspace, "task-claim", ("alpha", "A-2", "--session", "s",
                                                      "--holder", "manager-1"))
        self.assertEqual(first.status, "applied", first.render())
        self.assertEqual(second.status, "applied", second.render())
        self.assertEqual(tuple(first.changed), ("projects/alpha/tasks.md",))
        self.assertEqual(tuple(second.changed), ("projects/alpha/tasks.md",))
        self.assertEqual(self.progress("A-1"), "[x] claimed A-1")
        self.assertEqual(self.progress("A-2"), "[x] claimed A-2")

    def test_review_start_records_both_tasks_through_the_durable_ledger(self):
        first = invoke(self.workspace, "review-start", ("alpha", "A-1"))
        second = invoke(self.workspace, "review-start", ("alpha", "A-2"))
        self.assertEqual(first.status, "applied", first.render())
        self.assertEqual(second.status, "applied", second.render())
        self.assertEqual(tuple(second.changed), ("projects/alpha/tasks.md",))
        self.assertEqual(self.progress("A-1"), "[x] claimed A-1")
        self.assertEqual(self.progress("A-2"), "[x] claimed A-2")


if __name__ == "__main__":
    unittest.main()
