"""WF-1: authored transition registrations share the existing adapter boundary."""
from dataclasses import FrozenInstanceError
import importlib
from pathlib import Path
import tempfile
import unittest

from otto.config import load_skill_config, load_workspace
from otto.ids import LocatedError


BASE = 'version = 1\n[workspace]\nname = "example"\nskill_namespace = "example-"\n'
MODULE = '[adapters]\nmodule = "adapter.py"\n'
REGISTER = '[transitions]\nregister = "register_transitions"\n'


class TransitionConfigTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.config = self.root / "otto.toml"
        self.config.write_text(BASE, encoding="utf-8")
        (self.root / "adapter.py").write_text(
            'def register_transitions(workspace): return ()\n', encoding="utf-8")

    def test_optional_registration_and_immutable_declared_export(self):
        self.assertIsNone(load_workspace(self.root).config.transitions)
        self.config.write_text(BASE + MODULE + REGISTER, encoding="utf-8")
        workspace = load_workspace(self.root)
        self.assertEqual(workspace.config.transitions.register, "register_transitions")
        with self.assertRaises(FrozenInstanceError):
            workspace.config.transitions.register = "other"

    def test_table_types_unknown_keys_and_export_names_have_authored_locations(self):
        cases = (
            (BASE + 'transitions = []\n', 5, "unknown key"),
            ('transitions = []\n' + BASE, 1, "transitions must be a table"),
            (BASE + MODULE + '[transitions]\n', 7, "missing required key"),
            (BASE + MODULE + REGISTER + 'extra = true\n', 9, "unknown key"),
            (BASE + MODULE + '[transitions]\nregister = 1\n', 8, "must be a string"),
            (BASE + MODULE + '[transitions]\nregister = "module.run"\n', 8, "bare identifier"),
            (BASE + REGISTER, 6, "registrations require adapters.module"),
        )
        for text, line, message in cases:
            with self.subTest(text=text):
                self.config.write_text(text, encoding="utf-8")
                with self.assertRaises(LocatedError) as raised:
                    load_workspace(self.root)
                self.assertTrue(str(raised.exception).startswith(f"otto.toml:{line}: "))
                self.assertIn(message, str(raised.exception))

    def test_missing_export_can_be_validated_later_without_running_its_factory(self):
        self.config.write_text(BASE + MODULE + REGISTER, encoding="utf-8")
        (self.root / "adapter.py").write_text('register_transitions = None\n', encoding="utf-8")
        with self.assertRaisesRegex(LocatedError, "otto.toml:8: .*missing or not callable"):
            load_workspace(self.root)
        workspace = load_workspace(self.root, validate_registrations=False)
        api = importlib.import_module("otto.transitions")
        with self.assertRaisesRegex(LocatedError, "otto.toml:8: .*missing or not callable"):
            api.workspace_registry(workspace)
        (self.root / "adapter.py").write_text(
            'def register_transitions(w): raise RuntimeError("factory called")\n', encoding="utf-8")
        workspace = load_workspace(self.root)
        with self.assertRaisesRegex(LocatedError, "otto.toml:8: .*factory called"):
            api.workspace_registry(workspace)

    def test_skill_declaration_does_not_import_transition_adapter(self):
        self.config.write_text(BASE + MODULE + REGISTER, encoding="utf-8")
        (self.root / "adapter.py").write_text('raise RuntimeError("must not import")\n', encoding="utf-8")
        self.assertEqual(load_skill_config(self.root).namespace, "example-")

    def test_registry_requires_typed_tuple_and_unique_names(self):
        api = importlib.import_module("otto.transitions")
        self.config.write_text(BASE + MODULE + REGISTER, encoding="utf-8")
        for expression, message in (
                ("[]", "invalid transition registry"),
                ("(object(),)", "invalid transition registry"),
                ("(t, t)", "duplicate transition name")):
            with self.subTest(expression=expression):
                (self.root / "adapter.py").write_text(
                    'from otto.transitions import Transition\n'
                    'def register_transitions(w):\n'
                    '    t = Transition("example", "Example")\n'
                    f'    return {expression}\n', encoding="utf-8")
                with self.assertRaises(LocatedError) as raised:
                    api.workspace_registry(load_workspace(self.root))
                self.assertTrue(str(raised.exception).startswith("otto.toml:8: "))
                self.assertIn(message, str(raised.exception))


if __name__ == "__main__":
    unittest.main()
