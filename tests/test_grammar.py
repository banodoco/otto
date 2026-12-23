"""P1-7a: the one structural ``otto.toml`` walker — ``Shape`` / ``F`` / ``check``.

``check`` is the single reader of a declared grammar, so the grammar is data.
These tests pin its envelope (table / string / array), its wording and the
locating it hands back, and then pin the declaration grammar built on it through
``_parse_declaration``: the ``(declaration_or_None, located_errors)`` order,
wording and source keys that downstream reviewers and tests already rely on.
"""
import tempfile
import unittest
from pathlib import Path

from otto import cli
from otto.config import parse_declaration
from otto.declarations import (DECLARATION, F, GRAMMAR_BLOCK_BEGIN, GRAMMAR_BLOCK_END,
                               GRAMMAR_WILDCARD, WORKSPACE, Shape, check,
                               grammar_tables_markdown, _parse_declaration)


def _source(text, display="otto.toml"):
    _, source = parse_declaration(text, display)
    return source


def _declared(text, stem="demo"):
    data, source = parse_declaration(text, f"{stem}.toml")
    return _parse_declaration(data, source, stem, f"transitions/{stem}.toml")


VALID = '''version = 1
name = "demo"
description = "A demo command."
arguments = [
  { name = "target", type = "string", position = 1 },
]
[state]
reader = "demo.read"
[authority]
actor = { literal = "manager" }
allowed = { literal = true }
roles = ["manager"]
source = "team"
'''


class GrammarIsDataTests(unittest.TestCase):
    def test_fields_and_shapes_are_frozen_values(self):
        self.assertEqual(F("str"), F("str"))
        self.assertEqual(Shape(("a", "b"), ("a",)), Shape(("a", "b"), ("a",)))
        with self.assertRaises(Exception):
            F("str").kind = "int"

    def test_unknown_kind_is_refused_at_construction(self):
        with self.assertRaises(ValueError) as caught:
            F("nope")
        self.assertIn("nope", str(caught.exception))

    def test_bare_names_and_typed_specs_are_both_carried(self):
        shape = Shape((("version", F("int")), "name"), ("version",))
        fields = dict(shape.fields)
        self.assertEqual(fields["version"], F("int"))
        self.assertEqual(fields["name"], F("value"))

    def test_declaration_grammar_carries_field_specs(self):
        fields = dict(DECLARATION.fields)
        self.assertEqual(fields["version"], F("int"))
        self.assertTrue(fields["description"].line)
        self.assertEqual(DECLARATION.required,
                         ("version", "name", "description", "arguments"))


class CheckEnvelopeTests(unittest.TestCase):
    def test_table_reports_unknown_then_missing_required_in_order(self):
        text = 'version = 1\nbogus = 2\n'
        errors = []
        value, errors = check({"version": 1, "bogus": 2},
                              Shape(("version", "name"), ("version", "name")),
                              source=_source(text), errors=errors)
        self.assertEqual(value, {"version": 1, "bogus": 2})
        self.assertEqual([e.message for e in errors],
                         ["unknown key 'bogus'", "missing required key 'name'"])

    def test_non_table_refused_with_the_key_name(self):
        value, errors = check([], Shape(("reader",)), key=("state",),
                              source=_source("[state]\nreader = \"x\"\n"))
        self.assertEqual(value, {})
        self.assertEqual([e.message for e in errors], ["state must be a table"])

    def test_top_level_non_table_names_the_declaration(self):
        _, errors = check([], Shape(()), source=_source("version = 1\n"))
        self.assertEqual([e.message for e in errors], ["declaration must be a table"])

    def test_string_wording_and_line_rule(self):
        source = _source('name = ""\n')
        _, errors = check("", F("str"), key=("name",), source=source)
        self.assertEqual([e.message for e in errors], ["must be a nonempty string"])
        _, errors = check("a\nb", F("str", line=True), key=("description",), source=source)
        self.assertEqual([e.message for e in errors], ["must be one line"])

    def test_string_array_refuses_non_strings_at_the_field(self):
        _, errors = check(["a", 2], F("array"), key=("flags",), source=_source("x = 1\n"))
        self.assertEqual([e.message for e in errors], ["must be an array of nonempty strings"])
        value, errors = check(["a", "b"], F("array"), key=("flags",), source=_source("x = 1\n"))
        self.assertEqual((value, errors), (("a", "b"), []))

    def test_errors_locate_the_authored_line(self):
        text = 'version = 1\nbogus = 2\n'
        _, errors = check({"version": 1, "bogus": 2},
                          Shape(("version",), ("version",)),
                          source=_source(text))
        self.assertEqual(errors[0].source.path, "otto.toml")
        self.assertEqual(errors[0].source.line, 2)

    def test_integer_is_strict_and_rejects_bool(self):
        source = _source("x = 1\n")
        value, errors = check(7, F("int"), key=("count",), source=source)
        self.assertEqual((value, errors), (7, []))
        value, errors = check("7", F("int"), key=("count",), source=source)
        self.assertEqual((value, [e.message for e in errors]),
                         (0, ["must be an integer"]))
        _, errors = check(True, F("int"), key=("count",), source=source)
        self.assertEqual([e.message for e in errors], ["must be an integer"])

    def test_boolean_accepts_only_bool(self):
        source = _source("x = 1\n")
        value, errors = check(False, F("bool"), key=("flag",), source=source)
        self.assertEqual((value, errors), (False, []))
        value, errors = check(1, F("bool"), key=("flag",), source=source)
        self.assertEqual((value, [e.message for e in errors]),
                         (False, ["must be a boolean"]))


class DeclarationGrammarTests(unittest.TestCase):
    def test_valid_declaration_returns_one_declaration_and_no_errors(self):
        decl, errors = _declared(VALID)
        self.assertEqual(errors, [])
        self.assertEqual(decl.name, "demo")
        self.assertEqual(decl.path, "transitions/demo.toml")
        self.assertEqual([a["name"] for a in decl.arguments], ["target"])
        self.assertEqual(decl.state_reader, "demo.read")

    def test_unknown_top_key_is_reported_before_a_missing_one(self):
        decl, errors = _declared('version = 1\nname = "demo"\nextra = 1\n')
        self.assertIsNone(decl)
        self.assertEqual(errors[0].message, "unknown key 'extra'")
        self.assertEqual(errors[0].source.line, 3)
        self.assertIn("missing required key 'description'", [e.message for e in errors])

    def test_command_name_must_equal_the_file_stem(self):
        decl, errors = _declared(VALID, stem="other")
        self.assertIsNone(decl)
        self.assertEqual([e.message for e in errors],
                         ["command name 'demo' must equal file stem 'other'"])

    def test_wrong_type_refusal_keeps_the_structurally_usable_value(self):
        decl, errors = _declared('version = 1\nname = "demo"\ndescription = "d"\n'
                                 'arguments = "not-an-array"\n')
        self.assertIsNone(decl)
        self.assertEqual([e.message for e in errors], ["arguments must be an array"])

    def test_effect_without_authority_refuses_at_the_effects_source_key(self):
        decl, errors = _declared(
            'version = 1\nname = "demo"\ndescription = "d"\narguments = []\n'
            '[[effects]]\nid = "e1"\nrule = "demo.write"\n')
        self.assertIsNone(decl)
        self.assertEqual(len(errors), 1)
        self.assertEqual(errors[0].message,
                         "missing-authority: effectful declaration must declare [authority]")
        self.assertEqual(errors[0].source.path, "demo.toml")

    def test_guard_override_wording_is_unchanged(self):
        decl, errors = _declared(
            'version = 1\nname = "demo"\ndescription = "d"\n'
            'arguments = [ { name = "note", type = "string", flags = ["--note"] } ]\n'
            '[[guards]]\nid = "g1"\nsource = "team"\nbuiltin = "field-present"\n'
            'inputs = { field = { literal = "status" } }\n'
            '[guards.override]\narg = "note"\nmin_length = 0\ncodes = ["missing"]\n')
        self.assertIsNone(decl)
        self.assertIn("min_length must be an integer between 1 and 1024",
                      [e.message for e in errors])


class WorkspaceGrammarTests(unittest.TestCase):
    def test_wildcard_accepts_any_key_of_a_table(self):
        shape = Shape((("name", F("str")),
                       (GRAMMAR_WILDCARD, Shape((("policy", F("str")),)))),
                      ("name",))
        value, errors = check({"name": "x", "gap": {"policy": "stem"}}, shape,
                              source=_source('name = "x"\n'))
        self.assertEqual(errors, [])
        self.assertEqual(value["gap"], {"policy": "stem"})

    def test_wildcard_still_refuses_a_bad_nested_value(self):
        shape = Shape(((GRAMMAR_WILDCARD, Shape((("policy", F("str")),), ("policy",))),))
        _, errors = check({"gap": {}}, shape, key=("ids",), source=_source("x = 1\n"))
        self.assertEqual([e.message for e in errors],
                         ["missing required key 'policy'"])

    def test_closed_table_refuses_an_unknown_nested_key(self):
        shape = Shape((("workspace", Shape((("name", F("str")),), ("name",))),))
        _, errors = check({"workspace": {"name": "x", "bogus": 1}}, shape,
                          source=_source("x = 1\n"))
        self.assertEqual([e.message for e in errors], ["unknown key 'bogus'"])

    def test_array_items_validates_each_element(self):
        shape = Shape((("record_kinds",
                        F("array", items=Shape((("name", F("str")),), ("name",)))),))
        _, errors = check({"record_kinds": [{"name": "a"}, {}]}, shape,
                          source=_source("x = 1\n"))
        self.assertEqual([e.message for e in errors], ["missing required key 'name'"])

    def test_items_are_only_allowed_on_arrays(self):
        with self.assertRaises(ValueError):
            F("str", items=Shape(()))

    def test_top_level_requires_version_and_workspace(self):
        _, errors = check({}, WORKSPACE, source=_source("x = 1\n"))
        self.assertEqual([e.message for e in errors],
                         ["missing required key 'version'",
                          "missing required key 'workspace'"])


class GeneratedGrammarTests(unittest.TestCase):
    _CONTRACT = Path(__file__).resolve().parent.parent / "docs" / "contract.md"

    def test_generator_is_deterministic(self):
        self.assertEqual(grammar_tables_markdown(), grammar_tables_markdown())

    def test_block_is_delimited(self):
        block = grammar_tables_markdown()
        self.assertTrue(block.startswith(GRAMMAR_BLOCK_BEGIN))
        self.assertTrue(block.rstrip("\n").endswith(GRAMMAR_BLOCK_END))

    def test_committed_contract_block_is_current(self):
        text = self._CONTRACT.read_text(encoding="utf-8")
        start = text.find(GRAMMAR_BLOCK_BEGIN)
        end = text.find(GRAMMAR_BLOCK_END)
        self.assertNotEqual(start, -1)
        self.assertNotEqual(end, -1)
        committed = text[start:end + len(GRAMMAR_BLOCK_END)] + "\n"
        self.assertEqual(committed, grammar_tables_markdown())

    def test_check_refuses_a_drifted_block(self):
        text = self._CONTRACT.read_text(encoding="utf-8")
        drifted = text.replace("| `version` | integer | yes |",
                               "| `version` | string | no |", 1)
        self.assertNotEqual(drifted, text)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "contract.md"
            path.write_text(drifted, encoding="utf-8")
            rc = cli.main(["docs", "grammar", "--check", "--path", str(path)])
        self.assertEqual(rc, 1)


if __name__ == "__main__":
    unittest.main()
