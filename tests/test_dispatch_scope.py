"""Dispatch observation is bounded by the scope the caller asked for.

``RM#22`` comment ``8170412407`` (Chairman pass 2, priority 2b) records two
defects in one read: ``read_dispatch`` paginated every board in the workspace
even when the caller named one scope (``otto task ready project:<id>`` spent
minutes in brokered REST), and the dev workspace's board bindings listed the
scopes they speak for by hand, so a project the records place under a declared
lane was never covered and its cards read ``CHECK``.

Both are pinned here on the code that carries them: the snapshot read and the
dev workspace adapter's board bindings. Dispatcher *authority* is a separate,
narrower boundary -- it stays the declared roots and is pinned by
``tests/test_pulse.py``.
"""
import importlib.util
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from otto.declarations import Invocation
from otto.packs.boards import boards
from otto.packs.delivery.dispatch_ports import CardObservation, DispatchPorts, HBPort
from otto.packs.delivery.dispatch_state import read_dispatch
from otto.packs.delivery.dispatch_types import (
    BoardBinding, DispatchIdentity, ScopeGraph, utc,
)
from test_dispatch_events import (
    EXTRA, REPO, RUN, FakeAuthority, FakeProofs, NativeTransport, actor_key,
    fixture_card, make_manifest, task_actors,
)

ROOT = Path(__file__).resolve().parents[1]
ALPHA = "task:alpha/A-1"
BETA = "task:beta/B-1"
BETA_ORCHESTRATOR = "actor:beta/orchestrator/session-orch-b/g1"


def two_project_graph():
    """Two projects, each under its own lane, as the records declare them."""
    return ScopeGraph(
        "workspace:fixture",
        {"release:fixture": ["lane:alpha", "lane:beta"]},
        {"lane:alpha": ["project:alpha"], "lane:beta": ["project:beta"]},
        {"project:alpha": [ALPHA], "project:beta": [BETA]},
        {"project:alpha": ["lane:alpha"], "project:beta": ["lane:beta"]},
    )


class ScopedObservationTests(unittest.TestCase):
    def setUp(self):
        self.manifest = make_manifest()
        self.actors = task_actors()
        self.graph = two_project_graph()
        self.identity = DispatchIdentity(REPO, REPO, "b" * 40, RUN,
                                         utc("2026-12-10T11:59:00Z"), "fixture-clock")
        cards = (fixture_card(task=ALPHA),
                 fixture_card(task=BETA, dispatcher=actor_key(BETA_ORCHESTRATOR),
                              proof_decider=actor_key(BETA_ORCHESTRATOR)))
        self.observation = CardObservation(self.identity, self.graph, cards)
        self.observed = []

    def ports(self):
        def observe(binding):
            self.observed.append(binding.logical_board)
            reader = boards.ConditionalBoardReader(
                NativeTransport([], binding.root_issue), scope="scope-regression")
            return HBPort(reader, EXTRA, self.manifest.forms).observe(binding)

        return DispatchPorts(
            self.manifest, lambda invocation: self.observation,
            lambda invocation: self.actors,
            lambda invocation: tuple(
                BoardBinding(name, REPO, root, RUN, scope, "dispatcher", "session-dispatch-a",
                             tuple(binding.provider_author for binding in self.actors))
                for name, root, scope in (("board:alpha", 177, "project:alpha"),
                                          ("board:beta", 178, "project:beta"))),
            lambda invocation: FakeAuthority(self.actors),
            lambda invocation: FakeProofs(),
            observe, lambda board, message, sender: None, None, lambda invocation: (), {},
            EXTRA)

    def read(self, scope=None):
        self.observed.clear()
        arguments = {"scope": scope} if scope is not None else {}
        return read_dispatch(Invocation("task-ready", Path("."), arguments), self.ports())

    def test_a_named_scope_observes_only_the_boards_it_can_consume(self):
        scoped = self.read("project:alpha")

        # The other project's board is never paginated, and never observed.
        self.assertEqual(self.observed, ["board:alpha"])
        self.assertEqual(set(scoped.board_scopes), {"board:alpha"})

        whole = self.read()
        self.assertEqual(self.observed, ["board:alpha", "board:beta"])
        self.assertEqual(set(whole.board_scopes), {"board:alpha", "board:beta"})

        # Narrowing removes only boards the named scope can never consume: the
        # rows the caller asked for are bit-for-bit the ones the whole read gives.
        self.assertEqual(scoped.tasks[ALPHA], whole.tasks[ALPHA])

        # A scope the workspace does not declare is not a narrowing request.
        self.read("project:unknown")
        self.assertEqual(self.observed, ["board:alpha", "board:beta"])


def dev_adapter_module():
    """The dev workspace's own rules factory, loaded without a workspace read."""
    spec = importlib.util.spec_from_file_location(
        "otto_dev_dispatch_rules_scope_regression", ROOT / "dev" / "dispatch_rules.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class DerivedBindingTests(unittest.TestCase):
    """The adapter's board bindings speak for what the workspace's records declare."""

    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name).resolve()
        (root / "hosts").mkdir()
        (root / "hosts" / "slots.json").write_text(json.dumps({"slots": [
            {"role": "transitions-dispatch-orchestrator", "session": "session-orch", "generation": 1},
            {"role": "transitions-dispatch-manager", "session": "session-manager", "generation": 1},
        ]}), encoding="utf-8")
        self.workspace = SimpleNamespace(root=root)
        self.module = dev_adapter_module()
        # A project the records place under the declared lane, beside the two
        # the lane already names.
        self.graph = ScopeGraph(
            "workspace:otto-dev",
            {"release:dispatch-mechanism": ["lane:transitions-and-dispatch"]},
            {"lane:transitions-and-dispatch": ["project:declared-transitions",
                                               "project:task-dispatch-and-flow",
                                               "project:zeta"]},
            {"project:declared-transitions": ["task:declared-transitions/DT-1"],
             "project:task-dispatch-and-flow": ["task:task-dispatch-and-flow/TD-1"],
             "project:zeta": ["task:zeta/Z-1"]},
            {"project:zeta": ["lane:transitions-and-dispatch"]},
        )

    def test_a_placed_project_is_covered_without_editing_the_declaration(self):
        with patch.object(self.module, "_dispatch_graph", lambda workspace: self.graph):
            boards_by_root = {b.root_issue: b for b in self.module._dispatch_boards(self.workspace)}
            actors = {a.key.role_ref.rsplit("/", 1)[-1]: a
                      for a in self.module._dispatch_actors(self.workspace)}

        lane = boards_by_root[175]
        self.assertEqual(lane.scope, "lane:transitions-and-dispatch")
        # The board speaks for the placed project, so its cards resolve against
        # it (no ``board-incomplete``) with no edit to DISPATCH_BOARDS.
        self.assertIn("project:zeta", lane.allowed_descendants)
        # A dispatcher's *authority* is the declared roots alone: reading a
        # placed project into the graph must not silently widen it
        # (owner-authored invariant, ``tests/test_pulse.py``).
        self.assertNotIn("project:zeta", actors["manager"].scopes)
        self.assertNotIn("project:zeta", actors["orchestrator"].scopes)
        # The declared roots are still the boards the workspace binds.
        self.assertEqual(set(boards_by_root), {174, 175, 131, 177})
