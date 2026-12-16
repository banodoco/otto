"""Completion of a record edit and confirmation of a result are distinct."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from otto.config import load_workspace
from otto.declarations import invoke_declared, resolve_declared
from test_declarations import BASE_TOML, NOTE_MD, SET_FIELD_EFFECT, note_set


ADAPTER = '''
from otto.builtins import set_field
from otto.declarations import RuleEntry, RuleRegistry, StateRead
from otto.send import SendEffect

def register_rules(workspace):
    def state(inv):
        actor = ("manager", inv.arguments["session"])
        return StateRead({"actor": actor, "allowed_actors": [actor]})

    def activate(ctx, inputs):
        return set_field(ctx.root, ctx.bindings["target"], "Status", "active")

    def follow(ctx, inputs):
        return set_field(ctx.root, ctx.bindings["target"], "Note", inputs.get("link", "missing"))

    def outbound(ctx, inputs):
        mode = inputs["mode"]
        send = SendEffect("send", "post", lambda: mode != "skipped",
                          lambda: "attempted" if mode == "attempted" else None,
                          lambda: None)
        if mode == "partial":
            return (activate(ctx, inputs), send)
        return send

    return RuleRegistry(readers={"test.actor-state": state},
                        predicates={"test.ready": lambda ctx, inputs: []},
                        effects={"activate": activate, "outbound": outbound, "follow": follow,
                                 "with-result": RuleEntry(activate, result_fields=("url",))})
'''

ACTIVATE = '''[[effects]]
id = "activate"
rule = "activate"
'''
FOLLOW_UP = SET_FIELD_EFFECT + 'requires = ["activate"]\n'


class VerifiedCompletionTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.note = self.root / "notes/ready.md"
        self.note.parent.mkdir()
        self.initial = NOTE_MD.replace("proposed", "active")
        self.note.write_text(self.initial, encoding="utf-8")
        config = BASE_TOML + '''[adapters]
module = "adapter.py"
[transitions]
directory = "transitions"
rules = "register_rules"
'''
        (self.root / "otto.toml").write_text(config, encoding="utf-8")
        (self.root / "adapter.py").write_text(ADAPTER, encoding="utf-8")
        self.command = self.root / "transitions/note-set.toml"
        self.command.parent.mkdir()
        self.declare(ACTIVATE + FOLLOW_UP)

    def declare(self, effects):
        self.command.write_text(note_set(effect=effects), encoding="utf-8")

    def invoke(self):
        workspace = load_workspace(self.root)
        declaration, error = resolve_declared(workspace, "note-set")
        self.assertIsNone(error)
        return invoke_declared(workspace, declaration, ["ready", "--session", "sess-1"])

    def test_verified_record_satisfies_completion(self):
        receipt = self.invoke()
        self.assertTrue(receipt.ok, receipt.render())
        self.assertEqual(receipt.skipped, ("set-field Status on notes/ready.md",))
        self.assertEqual(receipt.changed, ("notes/ready.md",))
        self.assertIn("**Note:** ready", self.note.read_text(encoding="utf-8"))

    def test_verified_record_cannot_supply_a_confirmed_result(self):
        producer = '''[[effects]]
id = "activate"
rule = "with-result"
'''
        record = '''record = { target = "target", values = { Note = { result = "activate.url" } } }
''' + SET_FIELD_EFFECT + 'requires = ["activate.record"]\n'
        inputs = '''[[effects]]
id = "follow"
rule = "follow"
requires = ["activate"]
inputs = { link = { result = "activate.url" } }
'''
        for dependency in (record, inputs):
            with self.subTest(dependency=dependency):
                self.declare(producer + dependency)
                receipt = self.invoke()
                self.assertEqual(receipt.status, "failed", receipt.render())
                self.assertIn("confirmed result", receipt.errors[0])
                self.assertEqual(self.note.read_text(encoding="utf-8"), self.initial)

    def test_unconfirmed_outbound_satisfies_no_dependency(self):
        for mode in ("skipped", "unknown", "attempted", "partial"):
            with self.subTest(mode=mode):
                self.note.write_text(self.initial, encoding="utf-8")
                self.declare(f'''[[effects]]
id = "activate"
rule = "outbound"
inputs = {{ mode = {{ literal = "{mode}" }} }}
''' + FOLLOW_UP)
                receipt = self.invoke()
                self.assertEqual(receipt.status, "failed", receipt.render())
                self.assertEqual(receipt.posted, ())
                self.assertEqual(self.note.read_text(encoding="utf-8"), self.initial)

    def test_second_invocation_is_idempotent(self):
        first = self.invoke()
        self.assertTrue(first.ok, first.render())
        with patch("otto.effects._publish") as publish:
            retry = self.invoke()
        self.assertEqual(retry.status, "no-op", retry.render())
        self.assertEqual(retry.skipped, ("set-field Status on notes/ready.md",
                                         "set-field Note on notes/ready.md"))
        publish.assert_not_called()
