"""PK-6: pack-contributed transitions through ``declarations.py``."""
import tempfile
import unittest
from pathlib import Path

from otto.config import load_workspace
from otto.declarations import (
    PackTransition, discover_composed, discover_pack_declarations, invoke_declared,
    validate_declarations,
)
from test_declarations import (
    ADAPTER, BASE_TOML, NOTE_MD, NOTE_SET, AUTHORITY, SET_FIELD_EFFECT, post_row,
    POSTS_NOTE_MD,
)

PACK_DIR = ".otto/packs/accounting/transitions"


def _workspace_text():
    return (BASE_TOML + '[adapters]\nmodule = "adapter.py"\n'
            '[transitions]\ndirectory = "transitions"\nrules = "register_rules"\n')


def _note_set(name="admit-note", *, effect=SET_FIELD_EFFECT, authority=AUTHORITY,
              rule="test.ready"):
    text = NOTE_SET.replace("__AUTHORITY__", authority).replace("__EFFECTS__", effect)
    text = text.replace('name = "note-set"', f'name = "{name}"')
    return text.replace('rule = "test.ready"', f'rule = "{rule}"')


class PackTransitionTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        (self.root / "notes").mkdir()
        (self.root / "notes" / "ready.md").write_text(NOTE_MD, encoding="utf-8")
        (self.root / "otto.toml").write_text(_workspace_text(), encoding="utf-8")
        (self.root / "adapter.py").write_text(ADAPTER, encoding="utf-8")
        (self.root / "transitions").mkdir()

    def workspace(self):
        return load_workspace(self.root)

    def pack(self, tid, text, *, pack="accounting", actor="manager", guarded=True,
             rules=("test.actor-state", "test.ready"), capabilities=()):
        folder = self.root / PACK_DIR.replace("accounting", pack)
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{tid}.toml"
        path.write_text(text, encoding="utf-8")
        return PackTransition(pack, tid, path, path.relative_to(self.root).as_posix(),
                              actor, guarded, tuple(rules), tuple(capabilities))

    def invoke(self, decl, *argv):
        return invoke_declared(self.workspace(), decl, argv)

    def note(self):
        return (self.root / "notes/ready.md").read_text(encoding="utf-8")

    def calls(self):
        log = self.root / "calls.log"
        return log.read_text(encoding="utf-8").splitlines() if log.exists() else []

    # -- listed and invoked --------------------------------------------------

    def test_pack_transition_is_listed_and_invoked(self):
        pt = self.pack("admit-note", _note_set())
        decls, errors = discover_composed(self.workspace(), [pt])
        self.assertEqual(errors, ())
        self.assertEqual([d.name for d in decls], ["admit-note"])
        self.assertEqual(decls[0].pack.pack, "accounting")
        self.assertEqual(validate_declarations(self.workspace(), decls), ())
        receipt = self.invoke(decls[0], "ready", "--session", "sess-1")
        self.assertTrue(receipt.ok, receipt)
        self.assertIn("**Note:** ready", self.note())

    def test_unauthorized_actor_is_denied_and_writes_nothing(self):
        decls, errors = discover_pack_declarations([self.pack("admit-note", _note_set())])
        self.assertEqual(errors, ())
        receipt = self.invoke(decls[0], "ready", "--session", "sess-2")
        self.assertFalse(receipt.ok)
        self.assertTrue(any("authority-denied" in m for m in receipt.missing), receipt)
        self.assertIn("**Note:** old", self.note())

    def test_listing_order_does_not_change_the_result(self):
        a = self.pack("admit-note", _note_set("admit-note"), pack="alpha")
        b = self.pack("admit-two", _note_set("admit-two"), pack="beta")
        forward, _ = discover_pack_declarations([a, b])
        reverse, _ = discover_pack_declarations([b, a])
        self.assertEqual([d.name for d in forward], [d.name for d in reverse])

    # -- duplicate names -----------------------------------------------------

    def test_duplicate_of_a_workspace_name_is_refused_at_its_name_line(self):
        (self.root / "transitions" / "admit-note.toml").write_text(
            _note_set(rule="test.ready"), encoding="utf-8")
        pt = self.pack("admit-note", _note_set())
        decls, errors = discover_composed(self.workspace(), [pt])
        self.assertEqual([d.pack for d in decls], [None])
        self.assertEqual(len(errors), 1)
        self.assertIn("collides", str(errors[0]))
        self.assertEqual(errors[0].source.path, pt.display)
        self.assertEqual(errors[0].source.line, 2)

    def test_two_packs_declaring_one_name_refuse_the_second(self):
        a = self.pack("admit-note", _note_set(), pack="alpha")
        b = self.pack("admit-note", _note_set(), pack="beta")
        decls, errors = discover_pack_declarations([b, a])
        self.assertEqual([d.pack.pack for d in decls], ["alpha"])
        self.assertIn("pack 'beta'", str(errors[0]))

    # -- requires.capabilities / requires.rules ------------------------------

    def test_missing_host_capability_is_refused_at_the_declaration(self):
        pt = self.pack("admit-note", _note_set(), capabilities=("boards", "releases"))
        decls, errors = discover_pack_declarations([pt], host_capabilities=("releases",))
        self.assertEqual(decls, ())
        self.assertEqual(len(errors), 1)
        self.assertIn("boards", str(errors[0]))
        self.assertNotIn("releases,", str(errors[0]))
        self.assertEqual(errors[0].source.path, pt.display)
        decls, errors = discover_pack_declarations(
            [pt], host_capabilities=("releases", "boards"))
        self.assertEqual((len(decls), errors), (1, ()))

    def test_manifest_actor_must_match_authority_roles(self):
        pt = self.pack("admit-note", _note_set(), actor="orchestrator")
        decls, errors = discover_pack_declarations([pt])
        self.assertEqual(decls, ())
        self.assertIn("manifest actor 'orchestrator'", str(errors[0]))

    def test_unknown_requires_rules_name_is_refused_without_running_anything(self):
        pt = self.pack("admit-note", _note_set(),
                       rules=("test.actor-state", "test.ready", "made-up"))
        decls, _ = discover_pack_declarations([pt])
        errors = validate_declarations(self.workspace(), decls)
        self.assertTrue(any("unknown rule 'made-up'" in str(e) for e in errors), errors)
        receipt = self.invoke(decls[0], "ready", "--session", "sess-1")
        self.assertFalse(receipt.ok)
        self.assertNotIn("reader", self.calls())
        self.assertIn("**Note:** old", self.note())

    def test_a_rule_the_pack_does_not_declare_is_refused(self):
        pt = self.pack("admit-note", _note_set(), rules=("test.actor-state",))
        decls, _ = discover_pack_declarations([pt])
        errors = validate_declarations(self.workspace(), decls)
        self.assertTrue(any("uses rule 'test.ready'" in str(e) for e in errors), errors)

    # -- direct mutators, config writes, overrides ---------------------------

    def test_unguarded_pack_transition_cannot_write_the_task_table(self):
        pt = self.pack("admit-note", _note_set(), guarded=False)
        decls, _ = discover_pack_declarations([pt])
        receipt = self.invoke(decls[0], "ready", "--session", "sess-1")
        self.assertFalse(receipt.ok)
        self.assertTrue(any("direct mutator 'set-field'" in e for e in receipt.errors),
                        receipt)
        self.assertNotIn("reader", self.calls())
        self.assertIn("**Note:** old", self.note())

    def test_config_write_is_refused_even_for_the_guarded_transition(self):
        for target in ("otto.toml", ".otto/trust.toml", "./.otto/overrides/x.md"):
            with self.subTest(target=target):
                effect = ('[[effects]]\nid = "write-config"\nbuiltin = "record-template"\n'
                          f'inputs = {{ path = {{ literal = "{target}" }}, '
                          'template = { literal = "x" } }\n')
                pt = self.pack("admit-note", _note_set(effect=effect))
                decls, _ = discover_pack_declarations([pt])
                receipt = self.invoke(decls[0], "ready", "--session", "sess-1")
                self.assertFalse(receipt.ok)
                self.assertTrue(any("config write" in e for e in receipt.errors), receipt)
                self.assertNotIn("reader", self.calls())

    def test_a_computed_record_template_path_is_refused(self):
        effect = ('[[effects]]\nid = "write-any"\nbuiltin = "record-template"\n'
                  'inputs = { path = { arg = "record" }, template = { literal = "x" } }\n')
        pt = self.pack("admit-note", _note_set(effect=effect))
        decls, _ = discover_pack_declarations([pt])
        receipt = self.invoke(decls[0], "ready", "--session", "sess-1")
        self.assertTrue(any("must be a literal" in e for e in receipt.errors), receipt)

    def test_a_guard_override_is_refused(self):
        text = _note_set().replace(
            '[[guards]]\nid = "ready"',
            '[[guards]]\nid = "exists"\nbuiltin = "path-exists"\n'
            'source = "test/source.md#exists"\n'
            'inputs = { path = { literal = "notes/missing.md" } }\n'
            '[guards.override]\narg = "reason"\nmin_length = 8\n'
            'codes = ["path-missing"]\n\n[[guards]]\nid = "ready"', 1)
        text = text.replace("arguments = [", 'arguments = [\n'
            '  { name = "reason", type = "string", flags = ["--reason"] },', 1)
        pt = self.pack("admit-note", text)
        decls, errors = discover_pack_declarations([pt])
        self.assertEqual(errors, ())
        self.assertIsNotNone(decls[0].guards[0].get("override"))
        receipt = self.invoke(decls[0], "ready", "--session", "sess-1",
                              "--reason", "owner approved the skip")
        self.assertFalse(receipt.ok)
        self.assertTrue(any("guard override" in e for e in receipt.errors), receipt)
        self.assertEqual(receipt.overridden, ())
        self.assertIn("**Note:** old", self.note())

    # -- guarded intake ------------------------------------------------------

    def test_guarded_intake_updates_one_row_and_refuses_an_ambiguous_match(self):
        text = post_row().replace('name = "post-row"', 'name = "intake"')
        (self.root / "notes" / "ready.md").write_text(POSTS_NOTE_MD, encoding="utf-8")
        pt = self.pack("intake", text, rules=("test.actor-state",))
        decls, errors = discover_pack_declarations([pt])
        self.assertEqual(errors, ())
        self.assertEqual(validate_declarations(self.workspace(), decls), ())
        receipt = self.invoke(decls[0], "ready", "--session", "sess-1")
        self.assertTrue(receipt.ok, receipt)
        self.assertIn("posted", self.note())

        duplicated = POSTS_NOTE_MD.replace(
            "| creative-work | scratch-x | 2026-12-11 | approved | POM | — |\n",
            "| creative-work | scratch-x | 2026-12-11 | approved | POM | — |\n"
            "| creative-work | scratch-x | 2026-12-11 | approved | POM | — |\n", 1)
        (self.root / "notes" / "ready.md").write_text(duplicated, encoding="utf-8")
        receipt = self.invoke(decls[0], "ready", "--session", "sess-1")
        self.assertFalse(receipt.ok)
        self.assertTrue(any("binding-ambiguous" in m for m in receipt.missing), receipt)
        self.assertEqual(self.note(), duplicated)

    def test_the_same_row_writer_is_refused_unguarded(self):
        text = post_row().replace('name = "post-row"', 'name = "intake"')
        pt = self.pack("intake", text, rules=("test.actor-state",), guarded=False)
        decls, _ = discover_pack_declarations([pt])
        receipt = self.invoke(decls[0], "ready", "--session", "sess-1")
        self.assertFalse(receipt.ok)
        self.assertTrue(any("direct mutator 'update-row'" in e for e in receipt.errors),
                        receipt)


if __name__ == "__main__":
    unittest.main()
