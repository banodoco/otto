"""A declared view refresh sees record changes from the same invocation."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from otto import views
from otto.config import load_workspace
from otto.declarations import invoke_declared, resolve_declared
from test_declarations import BASE_TOML, NOTE_MD, SET_FIELD_EFFECT, note_set


CONFIG = BASE_TOML + '''[adapters]
module = "adapter.py"
[transitions]
directory = "transitions"
rules = "register_rules"
[views]
register = "register_views"
'''

ADAPTER = '''
from otto.declarations import RuleRegistry, StateRead
from otto.transitions import Effect
from otto.views import View

def register_rules(workspace):
    def state(inv):
        actor = ("manager", inv.arguments["session"])
        return StateRead({"actor": actor, "allowed_actors": [actor]})

    def fail(ctx, bound):
        def apply():
            raise OSError("interrupted before refresh")
        return Effect("interrupt", "change", lambda: True, apply)

    return RuleRegistry(readers={"test.actor-state": state},
                        predicates={"test.ready": lambda ctx, bound: []},
                        effects={"test.fail": fail})

def register_views(workspace):
    def render(root):
        return (root / "notes/ready.md").read_text(encoding="utf-8")
    return (View("summary", ("notes/ready.md",), "summary.md", render),), []
'''

REFRESH = '''
[[effects]]
id = "refresh"
builtin = "refresh-views"
inputs = { views = { literal = "all" } }
requires = ["set-note"]
'''


class DependentRefreshTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.note = self.root / "notes/ready.md"
        self.note.parent.mkdir()
        self.note.write_text(NOTE_MD, encoding="utf-8")
        (self.root / "otto.toml").write_text(CONFIG, encoding="utf-8")
        (self.root / "adapter.py").write_text(ADAPTER, encoding="utf-8")
        self.command = self.root / "transitions/note-set.toml"
        self.command.parent.mkdir()
        self.command.write_text(note_set(effect=SET_FIELD_EFFECT + REFRESH), encoding="utf-8")
        self.declared, errors = views.load_views(load_workspace(self.root))
        self.assertEqual(errors, [])
        views.sync(self.root, self.declared)
        self.assertEqual(views.check(self.root, self.declared), [])

    def invoke(self):
        workspace = load_workspace(self.root)
        declaration, error = resolve_declared(workspace, "note-set")
        self.assertIsNone(error)
        return invoke_declared(workspace, declaration, ["ready", "--session", "sess-1"])

    def test_refresh_after_record_change(self):
        receipt = self.invoke()
        self.assertTrue(receipt.ok, receipt.render())
        self.assertIn("**Note:** ready", self.note.read_text(encoding="utf-8"))
        self.assertEqual(views.check(self.root, self.declared), [])
        self.assertEqual(receipt.changed, ("notes/ready.md", "refreshed views"))
        self.assertEqual(receipt.skipped, ())

    def test_retry_writes_nothing(self):
        first = self.invoke()
        self.assertTrue(first.ok, first.render())
        with patch("otto.effects._publish") as publish, patch("otto.views.sync") as sync:
            retry = self.invoke()
        self.assertEqual(retry.status, "no-op", retry.render())
        publish.assert_not_called()
        sync.assert_not_called()
        self.assertEqual(views.check(self.root, self.declared), [])

    def test_partial_failure_stops_before_refresh(self):
        failure = '[[effects]]\nid = "interrupt"\nrule = "test.fail"\n'
        self.command.write_text(note_set(effect=SET_FIELD_EFFECT + failure + REFRESH),
                                encoding="utf-8")
        with patch("otto.views.sync", wraps=views.sync) as sync:
            receipt = self.invoke()
        self.assertEqual(receipt.status, "failed", receipt.render())
        self.assertIn("interrupted before refresh", receipt.errors[0])
        self.assertEqual(receipt.changed, ("notes/ready.md",))
        self.assertIn("**Note:** ready", self.note.read_text(encoding="utf-8"))
        sync.assert_not_called()
        self.assertTrue(views.check(self.root, self.declared))
