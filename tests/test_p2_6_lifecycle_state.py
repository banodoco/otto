"""P2-6 (F5): the lifecycle's trusted state and exact head equality.

``values = [{arg = "head"}, {state = "head"}]`` names the requested head *and*
the independently verified one: the recorded field must equal **both**, never
either, so a mismatch refuses instead of passing on membership. The packaged
``software.lifecycle`` reader reads the workspace's trusted ``software_policy``
export for its own policy-command allowlist; the engine composes that same
channel for the rest of the delivery lifecycle (``task-accept``, ``task-claim``,
``task-release``, ``submit``), which reads the same trusted facts, and stays
fail-closed when the workspace exports none.
"""
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from otto import builtins
from otto.config import load_workspace
from otto.declarations import (EveryValue, LIFECYCLE_COMMANDS, StateRead,
                               _resolve_inputs, _trusted_lifecycle_state)

PACKAGE_ROOT = Path(__file__).resolve().parents[1]
HEAD = "a" * 40
OTHER = "b" * 40

TOML = '''version = 1
[workspace]
name = "example"
skill_namespace = "example-"
[adapters]
module = "adapter.py"
[kinds.project]
name = "projects"
files = ["projects/*/plan.md"]
[transitions]
directory = "transitions"
rules = "packaged:software"

''' + (PACKAGE_ROOT / "templates/delivery/declarations.toml").read_text(encoding="utf-8") + '''
[delivery]
planning_origins = ["https://github.com/example/example.git"]
planning_ref = "refs/heads/main"
'''

ADAPTER = '''\
def software_policy(invocation, session):
    return {
        "head": "a" * 40,
        "holder": "manager-1",
        "claimable_progress": "[ ]",
        "open_progress": "[ ]",
        "board": {"repository": "example/plan", "number": 61},
    }
'''


def _handle(fields):
    record = SimpleNamespace(fields=fields, status="active")
    return builtins.RecordHandle("evidence", SimpleNamespace(kind="evidence", id="alpha"),
                                 "plan.md", "identity", record)


class ExactHeadEqualityTests(unittest.TestCase):
    def test_a_multi_value_candidate_list_is_an_equality_not_a_membership(self):
        env = {"args": {"head": OTHER}, "state": {"head": HEAD}}
        bound = _resolve_inputs({"values": [{"arg": "head"}, {"state": "head"}]}, env)
        self.assertIsInstance(bound["values"], EveryValue)
        refused = builtins.guard("field-in",
                                 {**bound, "record": _handle({"head": OTHER}), "field": "head"},
                                 "src")
        self.assertEqual([finding.code for finding in refused], ["field-in-denied"])
        # Membership would have passed the requested value alone; equality holds
        # only when the field equals the requested *and* the verified value.
        both = _resolve_inputs({"values": [{"arg": "head"}, {"state": "head"}]},
                               {"args": {"head": HEAD}, "state": {"head": HEAD}})
        self.assertEqual(builtins.guard(
            "field-in", {**both, "record": _handle({"head": HEAD}), "field": "head"}, "src"), [])

    def test_an_absent_verified_value_fails_closed(self):
        env = {"args": {"head": HEAD}, "state": {}}
        bound = _resolve_inputs({"values": [{"arg": "head"}, {"state": "head"}]}, env)
        refused = builtins.guard("field-in",
                                 {**bound, "record": _handle({"head": HEAD}), "field": "head"},
                                 "src")
        self.assertEqual([finding.code for finding in refused], ["field-in-denied"])

    def test_a_literal_value_list_stays_a_membership_set(self):
        bound = _resolve_inputs({"values": {"literal": ["ACCEPT", "no-review"]}}, {})
        self.assertNotIsInstance(bound["values"], EveryValue)
        self.assertEqual(builtins.guard(
            "field-in", {**bound, "record": _handle({"review": "ACCEPT"}), "field": "review"},
            "src"), [])


class TrustedLifecycleStateTests(unittest.TestCase):
    """The engine composes the one existing trusted channel for the lifecycle."""

    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="otto-p2-6-lifecycle-")
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        (self.root / "transitions").mkdir()
        (self.root / "pipelines").mkdir()
        (self.root / "pipelines/delivery.toml").write_bytes(
            (PACKAGE_ROOT / "templates/delivery/delivery.toml").read_bytes())
        (self.root / "otto.toml").write_text(TOML, encoding="utf-8")
        (self.root / "adapter.py").write_text(ADAPTER, encoding="utf-8")
        (self.root / "projects/alpha").mkdir(parents=True)
        (self.root / "projects/alpha/plan.md").write_text("# Alpha\n\n**Status:** active\n",
                                                          encoding="utf-8")
        (self.root / "projects/alpha/tasks.md").write_text("# Tasks\n", encoding="utf-8")
        self.workspace = load_workspace(self.root, validate_registrations=False)

    def reader(self):
        base = lambda invocation: StateRead({"source": "rev-1"})  # noqa: E731
        return _trusted_lifecycle_state(self.workspace, None, base)

    def test_the_lifecycle_reads_the_trusted_policy_state(self):
        for name in sorted(LIFECYCLE_COMMANDS):
            with self.subTest(command=name):
                invocation = SimpleNamespace(command=name, workspace=self.workspace,
                                             root=self.root)
                values = self.reader()(invocation).values
                self.assertEqual(values["head"], HEAD)
                self.assertEqual(values["board"], {"repository": "example/plan", "number": 61})
                # The pack reader's own values still win where both name a key.
                self.assertEqual(values["source"], "rev-1")

    def test_a_command_outside_the_lifecycle_is_left_alone(self):
        invocation = SimpleNamespace(command="project-new", workspace=self.workspace,
                                     root=self.root)
        self.assertEqual(dict(self.reader()(invocation).values), {"source": "rev-1"})

    def test_a_workspace_without_the_export_is_left_alone(self):
        (self.root / "adapter.py").write_text("VALUE = 1\n", encoding="utf-8")
        workspace = load_workspace(self.root, validate_registrations=False)
        reader = _trusted_lifecycle_state(
            workspace, None, lambda invocation: StateRead({"source": "rev-1"}))
        invocation = SimpleNamespace(command="task-accept", workspace=workspace, root=self.root)
        self.assertEqual(dict(reader(invocation).values), {"source": "rev-1"})

    def test_an_export_that_raises_or_returns_a_non_mapping_fails_closed(self):
        for body in ("def software_policy(invocation, session):\n    raise ValueError('no')\n",
                     "def software_policy(invocation, session):\n    return 7\n"):
            with self.subTest(body=body):
                (self.root / "adapter.py").write_text(body, encoding="utf-8")
                workspace = load_workspace(self.root, validate_registrations=False)
                reader = _trusted_lifecycle_state(
                    workspace, None, lambda invocation: StateRead({"source": "rev-1"}))
                invocation = SimpleNamespace(command="task-accept", workspace=workspace,
                                             root=self.root)
                self.assertEqual(dict(reader(invocation).values), {"source": "rev-1"})
