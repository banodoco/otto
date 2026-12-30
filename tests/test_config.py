"""OT-7 configuration contract and authored-location refusal fixtures."""
from pathlib import Path
import os
import re
import shutil
import tempfile
import tomllib
import unittest
from unittest.mock import patch

from otto.config import load_skill_config, load_workspace, read_declaration
from otto.declarations import load_declaration_workspace
from otto.ids import LocatedError
from otto.repos import UnlistedRepository
from otto import templates
from otto.templates import organisation_bundle, record_schema_digest


MINIMAL = '''version = 1

[workspace]
name = "sample"
skill_namespace = "sample-"
'''
RECORDS = '''
[paths]
items = "items"

[ids.project]
policy = "slug"
source = "parent"

[[record_kinds]]
name = "project"
root = "items"
files = ["*/plan.md"]
reader = "headers"
pack = true
'''
RELATIONS = '''
[[relation_kinds]]
name = "serves"
sources = ["project"]
targets = ["project"]
roles = ["primary"]

[relation_kinds.by_role.primary]
per_source = "any"
'''
ADAPTER = '''
[adapters]
module = "reader.py"
records = "records"

[checks]
register = "checks"

[views]
register = "views"
marker_prefix = "<!-- Example: "
hint = "refresh"
'''


class ConfigTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        (self.root / "items").mkdir()
        self.config = self.root / "otto.toml"

    def load(self, text):
        self.config.write_text(text, encoding="utf-8")
        return load_workspace(self.root)

    def refuse(self, text, line, message):
        with self.assertRaises(LocatedError) as raised:
            self.load(text)
        self.assertEqual(str(raised.exception), f"otto.toml:{line}: {message}")

    def at(self, text, needle, *, occurrence=1):
        lines = [n for n, line in enumerate(text.splitlines(), 1) if needle in line]
        return lines[occurrence - 1]

    def changed(self, text, old, new, needle, message):
        text = text.replace(old, new, 1)
        self.refuse(text, self.at(text, needle), message)

    def adapter(self, text="def records(workspace): return None\n"
                           "def checks(workspace): return ()\n"
                           "def views(workspace): return ((), [])\n"):
        (self.root / "reader.py").write_text(text, encoding="utf-8")

    def test_config_root_missing_and_config_file_missing(self):
        absent = self.root / "absent"
        with self.assertRaises(ValueError) as raised:
            load_workspace(absent)
        self.assertEqual(str(raised.exception),
                         f"workspace root is not an existing directory: {absent}")
        with self.assertRaises(ValueError) as raised:
            load_workspace(self.root)
        self.assertEqual(str(raised.exception), f"no otto.toml found in {self.root}")
        self.config.write_text(MINIMAL)
        with self.assertRaises(ValueError) as raised:
            load_workspace(self.root / "items")
        self.assertEqual(str(raised.exception), f"no otto.toml found in {self.root / 'items'}")

    def test_toml_syntax_uses_parser_line_and_reason(self):
        text = MINIMAL + 'bad = "unclosed\n'
        with self.assertRaises(tomllib.TOMLDecodeError) as parsed:
            tomllib.loads(text)
        self.refuse(text, 6, f"invalid TOML: {parsed.exception}")
        text = MINIMAL + "bad = [1,"
        with self.assertRaises(tomllib.TOMLDecodeError) as parsed:
            tomllib.loads(text)
        self.refuse(text, 6, f"invalid TOML: {parsed.exception}")

    def test_version_name_namespace(self):
        cases = [
            ("version = 1", "version = 2", "version =", "unsupported declaration version 2; expected 1"),
            ("version = 1", "version = true", "version =", "version must be an integer"),
            ('name = "sample"', 'name = "Bad Name"', "name =", "invalid workspace name 'Bad Name'; expected lowercase kebab-case"),
            ('name = "sample"', 'name = ""', "name =", "invalid workspace name ''; expected lowercase kebab-case"),
            ('skill_namespace = "sample-"', 'skill_namespace = "sample"', "skill_namespace =", "skill namespace must be lowercase kebab-case with a trailing hyphen"),
        ]
        for old, new, needle, message in cases:
            with self.subTest(message=message):
                self.changed(MINIMAL, old, new, needle, message)

    def test_blank_and_immutable_config_defaults(self):
        workspace = self.load(MINIMAL)
        self.assertEqual(workspace.root, self.root)
        self.assertEqual(workspace.name, "sample")
        self.assertEqual(workspace.skill_namespace, "sample-")
        self.assertEqual(workspace.record_kinds, ())
        self.assertEqual(workspace.relation_kinds, ())
        self.assertEqual(dict(workspace.sources), {})
        self.assertEqual(workspace.paths["agent"], self.root / "agent")
        self.assertEqual(workspace.paths["skills_output"], self.root / ".generated/skills")
        self.assertNotIn("pack_templates", workspace.paths)
        self.assertFalse((self.root / "agent").exists())
        self.assertFalse((self.root / ".generated").exists())
        with self.assertRaises(TypeError):
            workspace.paths["agent"] = self.root

    def test_link_anchor_pattern_optional_and_independent(self):
        for suffix in ("", "\n[link_anchors]\n"):
            with self.subTest(suffix=suffix):
                workspace = self.load(MINIMAL + suffix)
                self.assertIsNone(workspace.config.link_anchor_target_pattern)
                self.assertIsNone(workspace.config.checks)
                self.assertIsNone(workspace.config.adapters)
        pattern = r"(?i:docs)/[^/]+\.md"
        declaration = "\n[link_anchors]\ntarget_pattern = '" + pattern + "'\n"
        workspace = self.load(MINIMAL + declaration)
        self.assertEqual(workspace.config.link_anchor_target_pattern, pattern)
        self.assertIsNone(workspace.config.adapters)
        self.assertIsNone(workspace.config.checks)
        self.adapter()
        workspace = self.load(MINIMAL + ADAPTER + declaration)
        self.assertEqual(workspace.config.link_anchor_target_pattern, pattern)
        self.assertEqual(workspace.config.checks.register, "checks")
        bad = MINIMAL + declaration + '\n[checks]\nregister = "checks"\n'
        self.refuse(bad, self.at(bad, "register ="),
                    "registrations require adapters.module")
        for authored in ("link_anchors.target_pattern = '" + pattern + "'",
                         "link_anchors = {target_pattern = '" + pattern + "'}"):
            text = MINIMAL.replace("version = 1", "version = 1\n" + authored)
            self.assertEqual(self.load(text).config.link_anchor_target_pattern, pattern)

    def test_link_anchor_pattern_closed_types_and_locations(self):
        prefix = MINIMAL + "\n[link_anchors]\n"
        for value in ("true", "12", "1.5", "[]", "{}", "2026-01-01"):
            with self.subTest(value=value):
                bad = prefix + "target_pattern = " + value + "\n"
                self.refuse(bad, self.at(bad, "target_pattern ="),
                            "link_anchors.target_pattern must be a string")
        for value in ("''", "'   '", '"\\t"'):
            with self.subTest(value=value):
                bad = prefix + "target_pattern = " + value + "\n"
                self.refuse(bad, self.at(bad, "target_pattern ="),
                            "link_anchors.target_pattern must be a nonempty string")
        for value in ("true", "1", "'docs'", "[]"):
            with self.subTest(table=value):
                bad = MINIMAL.replace("version = 1",
                                      "version = 1\nlink_anchors = " + value)
                self.refuse(bad, self.at(bad, "link_anchors ="),
                            "link_anchors must be a table")
        bad = MINIMAL + "\n[[link_anchors]]\ntarget_pattern = '.*'\n"
        self.refuse(bad, self.at(bad, "[[link_anchors]]"),
                    "link_anchors must be a table")
        bad = prefix + "target_patterns = '.*'\n"
        self.refuse(bad, self.at(bad, "target_patterns ="),
                    "unknown key 'target_patterns' in link_anchors")
        bad = MINIMAL.replace("version = 1", "version = 1\nlink_anchor = {}")
        self.refuse(bad, self.at(bad, "link_anchor ="),
                    "unknown key 'link_anchor' in otto.toml")
        for authored in ("link_anchors.target_pattern = false",
                         "link_anchors = {target_pattern = false}"):
            bad = MINIMAL.replace("version = 1", "version = 1\n" + authored)
            self.refuse(bad, 2, "link_anchors.target_pattern must be a string")

    def test_link_anchor_pattern_invalid_regex_is_located(self):
        for pattern in ("[", r"\q", "a{4294967296}", "(" * 2000 + ")" * 2000):
            with self.subTest(pattern=pattern[:40]):
                with self.assertRaises((re.error, OverflowError, RecursionError)) as raised:
                    re.compile(pattern)
                bad = MINIMAL + "\n[link_anchors]\ntarget_pattern = '" + pattern + "'\n"
                if isinstance(raised.exception, RecursionError):
                    # RecursionError's reason can depend on the current stack.
                    with self.assertRaises(LocatedError) as located:
                        self.load(bad)
                    prefix = (f"otto.toml:{self.at(bad, 'target_pattern =')}: "
                              "link_anchors.target_pattern must be a valid regex: ")
                    self.assertTrue(str(located.exception).startswith(prefix))
                    self.assertTrue(str(located.exception)[len(prefix):])
                else:
                    self.refuse(bad, self.at(bad, "target_pattern ="),
                                f"link_anchors.target_pattern must be a valid regex: {raised.exception}")

    def test_link_anchor_pattern_over_limit_repeat_is_located(self):
        import sys

        previous_limit = sys.get_int_max_str_digits()
        try:
            # Force the standard limit even if the runner disabled it.
            sys.set_int_max_str_digits(4300)
            pattern = "a{" + "9" * 5000 + "}"
            with self.assertRaises(ValueError) as compiled:
                re.compile(pattern)
            self.assertIs(type(compiled.exception), ValueError)
            bad = MINIMAL + "\n[link_anchors]\ntarget_pattern = '" + pattern + "'\n"
            with self.assertRaises(LocatedError) as located:
                self.load(bad)
            prefix = (f"otto.toml:{self.at(bad, 'target_pattern =')}: "
                      "link_anchors.target_pattern must be a valid regex: ")
            self.assertTrue(str(located.exception).startswith(prefix))
            self.assertTrue(str(located.exception)[len(prefix):])
        finally:
            sys.set_int_max_str_digits(previous_limit)

    def test_pin_diagnostics(self):
        prefix = MINIMAL + "\n[otto]\n"
        bad = prefix + 'commit = "NotHex"\n'
        self.refuse(bad, self.at(bad, "commit ="), "otto.commit must be 40 lowercase hex characters")
        bad = prefix + 'tag = "v0"\n'
        self.refuse(bad, self.at(bad, "tag ="), "otto.tag requires otto.commit")
        bad = prefix + f'commit = "{"a"*40}"\ntag = ""\n'
        self.refuse(bad, self.at(bad, "tag ="), "otto.tag must be nonempty")
        good = prefix + f'commit = "{"a"*40}"\ntag = "v0"\n'
        self.assertEqual(self.load(good).config.otto.tag, "v0")

    def test_contribution_activation_binding(self):
        # SW R1.6: the auto-merge activation is a workspace declaration,
        # default off, so an undeclared workspace keeps the read-only refusal.
        self.assertFalse(self.load(MINIMAL).config.contribution.auto_merge)
        off = MINIMAL + "\n[contribution]\nauto_merge = false\n"
        self.assertFalse(self.load(off).config.contribution.auto_merge)
        on = MINIMAL + "\n[contribution]\nauto_merge = true\n"
        self.assertTrue(self.load(on).config.contribution.auto_merge)
        bad = MINIMAL + '\n[contribution]\nauto_merge = "true"\n'
        self.refuse(bad, self.at(bad, "auto_merge ="),
                    "contribution.auto_merge must be a boolean")
        bad = MINIMAL + "\n[contribution]\nauto_merge_effect = true\n"
        self.refuse(bad, self.at(bad, "auto_merge_effect ="),
                    "unknown key 'auto_merge_effect' in contribution")
        bad = MINIMAL + "\n[contribution]\nvalues = []\n"
        self.refuse(bad, self.at(bad, "values ="),
                    "unknown key 'values' in contribution")

    def test_closed_tables_unknown_key(self):
        self.adapter()
        text = MINIMAL + RECORDS + RELATIONS + ADAPTER
        # Each insertion is in the named real table (not the first textual
        # occurrence of the key or value).
        cases = [
            ("version = 1", "otto.toml"),
            ("[workspace]", "workspace"),
            ("[ids.project]", "ids.project"),
            ("[[record_kinds]]", "record_kinds"),
            ("[[relation_kinds]]", "relation_kinds"),
            ("[relation_kinds.by_role.primary]", "relation_kinds.by_role.primary"),
            ("[adapters]", "adapters"),
            ("[checks]", "checks"),
            ("[views]", "views"),
        ]
        for header, scope in cases:
            with self.subTest(scope=scope):
                bad = text.replace(header, header + '\nnam = "unused"', 1)
                self.refuse(bad, self.at(bad, 'nam = "unused"'), f"unknown key 'nam' in {scope}")
        bad = MINIMAL + '\n[otto]\ncommit = "' + "a"*40 + '"\nnam = 0\n'
        self.refuse(bad, self.at(bad, "nam ="), "unknown key 'nam' in otto")

    def test_missing_required_keys_at_table_headers(self):
        self.adapter()
        text = MINIMAL + RECORDS + RELATIONS + ADAPTER
        cases = [
            ('name = "sample"\n', "[workspace]", "workspace", "name"),
            ('skill_namespace = "sample-"\n', "[workspace]", "workspace", "skill_namespace"),
            ('policy = "slug"\n', "[ids.project]", "ids.project", "policy"),
            ('source = "parent"\n', "[ids.project]", "ids.project", "source"),
            ('name = "project"\n', "[[record_kinds]]", "record_kinds", "name"),
            ('root = "items"\n', "[[record_kinds]]", "record_kinds", "root"),
            ('files = ["*/plan.md"]\n', "[[record_kinds]]", "record_kinds", "files"),
            ('reader = "headers"\n', "[[record_kinds]]", "record_kinds", "reader"),
            ('name = "serves"\n', "[[relation_kinds]]", "relation_kinds", "name"),
            ('sources = ["project"]\n', "[[relation_kinds]]", "relation_kinds", "sources"),
            ('targets = ["project"]\n', "[[relation_kinds]]", "relation_kinds", "targets"),
            ('roles = ["primary"]\n', "[[relation_kinds]]", "relation_kinds", "roles"),
            ('register = "checks"\n', "[checks]", "checks", "register"),
            ('register = "views"\n', "[views]", "views", "register"),
        ]
        for old, header, scope, field in cases:
            with self.subTest(field=field, scope=scope):
                bad = text.replace(old, "", 1)
                self.refuse(bad, self.at(bad, header), f"missing required key {field!r} in {scope}")
        self.refuse(MINIMAL.replace("version = 1\n", ""), 1,
                    "missing required key 'version' in otto.toml")
        bad = MINIMAL + "\n[otto]\n"
        self.refuse(bad, self.at(bad, "[otto]"), "missing required key 'commit' in otto")
        bad = (MINIMAL + RECORDS).replace('policy = "slug"', 'policy = "regex"')
        self.refuse(bad, self.at(bad, "[ids.project]"), "missing required key 'pattern' in ids.project")

    def test_types_parameterized(self):
        self.adapter()
        text = MINIMAL + RECORDS + RELATIONS + ADAPTER
        cases = [
            ('name = "sample"', 'name = false', "workspace.name must be a string"),
            ('skill_namespace = "sample-"', 'skill_namespace = 2', "workspace.skill_namespace must be a string"),
            ('items = "items"', 'items = 2', "paths.items must be a string"),
            ('policy = "slug"', 'policy = 2', "ids.project.policy must be a string"),
            ('source = "parent"', 'source = []', "ids.project.source must be a string"),
            ('name = "project"', 'name = 4', "record_kinds.name must be a string"),
            ('root = "items"', 'root = false', "record_kinds.root must be a string"),
            ('files = ["*/plan.md"]', 'files = 4', "record_kinds.files must be an array of strings"),
            ('files = ["*/plan.md"]', 'files = [4]', "record_kinds.files must be an array of strings"),
            ('reader = "headers"', 'reader = 3', "record_kinds.reader must be a string"),
            ('pack = true', 'pack = 1', "record_kinds.pack must be a boolean"),
            ('name = "serves"', 'name = []', "relation_kinds.name must be a string"),
            ('sources = ["project"]', 'sources = "project"', "relation_kinds.sources must be an array of strings"),
            ('targets = ["project"]', 'targets = false', "relation_kinds.targets must be an array of strings"),
            ('roles = ["primary"]', 'roles = [false]', "relation_kinds.roles must be an array of strings"),
            ('per_source = "any"', 'per_source = 1', "relation_kinds.by_role.primary.per_source must be a string"),
            ('module = "reader.py"', 'module = false', "adapters.module must be a string"),
            ('records = "records"', 'records = false', "adapters.records must be a string"),
            ('register = "checks"', 'register = 1', "checks.register must be a string"),
            ('register = "views"', 'register = 1', "views.register must be a string"),
            ('marker_prefix = "<!-- Example: "', 'marker_prefix = true', "views.marker_prefix must be a string"),
            ('hint = "refresh"', 'hint = []', "views.hint must be a string"),
        ]
        for old, new, message in cases:
            with self.subTest(message=message):
                # In the two register cases the replacement may duplicate
                # the text, but the source line is taken from the changed text.
                self.changed(text, old, new, new, message)
        for field in ("otto", "workspace", "paths", "ids", "adapters", "checks", "views"):
            with self.subTest(table=field):
                if field == "workspace":
                    bad = 'version = 1\nworkspace = false\n'
                else:
                    bad = f'version = 1\n{field} = false\n' + MINIMAL.split("\n", 1)[1]
                self.refuse(bad, 2, f"{field} must be a table")
        for field in ("record_kinds", "relation_kinds"):
            for value in ('"wrong"', '[1]'):
                with self.subTest(field=field, value=value):
                    bad = f"version = 1\n{field} = {value}\n" + MINIMAL.split("\n", 1)[1]
                    self.refuse(bad, 2, f"{field} must be an array of tables")

    def test_source_map_repeated_array_tables_and_multiline_escaped_values(self):
        text = '''version = 1
[workspace]
name = "sample"
skill_namespace = "sample-"
[paths]
items = "items"
[ids.project]
policy = "slug"
source = "parent"
[ids.idea]
policy = "slug"
source = "stem"
[[record_kinds]]
name = "project"
root = "items"
files = ["*/plan.md"]
reader = "headers"
[[record_kinds]]
name = "idea"
root = "items"
files = [
    "*.md", # this is not another table
]
reader = "frontmatter"
"n\\u0061m" = """
fake = "[[record_kinds]]"
[workspace]
"""
'''
        self.refuse(text, self.at(text, '"n\\u0061m"'), "unknown key 'nam' in record_kinds")
        self.config.write_text(text, encoding="utf-8")
        data, source = read_declaration(self.config)
        self.assertEqual(data["record_kinds"][1]["nam"], 'fake = "[[record_kinds]]"\n[workspace]\n')
        self.assertEqual(source.line(("record_kinds", 0, "name")), 14)
        self.assertEqual(source.line(("record_kinds", 1, "name")), 19)
        self.assertEqual(source.line(("record_kinds", 1, "files", 0)), 22)
        self.assertEqual(source.line(("record_kinds", 1, "missing")), 18)
        self.assertEqual(source.line(("record_kinds", 1, "nam")), 25)

    def test_source_map_dotted_inline_and_nested_role_occurrences(self):
        text = '''version = 1
workspace.name = "sample"
workspace.skill_namespace = "sample-"
record_kinds = [
    {name = "project", root = "items", files = ["*.md"], reader = "headers"},
    {name = "idea", root = "items", files = ["*.md"], reader = "frontmatter", typo = true},
]
[paths]
items = "items"
[ids.project]
policy = "slug"
source = "stem"
[ids.idea]
policy = "slug"
source = "stem"
'''
        self.refuse(text, 6, "unknown key 'typo' in record_kinds")
        nested = MINIMAL + RECORDS + RELATIONS + RELATIONS.replace('name = "serves"', 'name = "routes"').replace('per_source = "any"', 'per_source = "any"\nwrong = "any"')
        self.refuse(nested, self.at(nested, "wrong ="), "unknown key 'wrong' in relation_kinds.by_role.primary")
        good = MINIMAL + RECORDS + RELATIONS
        source = self.load(good).source_map
        self.assertEqual(source.line(("relation_kinds", 0, "by_role", "primary", "per_source")),
                         self.at(good, "per_source ="))

    def test_duplicate_kind_at_second_entry(self):
        text = MINIMAL + RECORDS + RECORDS[RECORDS.index("[[record_kinds]]"):]
        self.refuse(text, self.at(text, 'name = "project"', occurrence=2), "duplicate record kind 'project'")

    def test_kind_reader_files_and_empty_name(self):
        base = MINIMAL + RECORDS
        cases = [
            ('name = "project"', 'name = "Project Items"', "invalid record kind name 'Project Items'; expected lowercase kebab-case"),
            ('name = "project"', 'name = ""', "record_kinds.name must be a nonempty string"),
            ('reader = "headers"', 'reader = "unknown"', "unknown reader 'unknown'; expected headers, frontmatter or adapter"),
            ('files = ["*/plan.md"]', 'files = []', "record kind project requires at least one source pattern"),
            ('files = ["*/plan.md"]', 'files = [""]', "invalid source pattern '': empty path"),
            ('files = ["*/plan.md"]', 'files = ["../outside"]', "invalid source pattern '../outside': parent components are not allowed"),
            ('files = ["*/plan.md"]', 'files = ["x**.md"]', "invalid source pattern 'x**.md': '**' must be a complete path component"),
        ]
        for old, new, message in cases:
            with self.subTest(message=message):
                self.changed(base, old, new, new, message)
        good = base.replace('files = ["*/plan.md"]', 'files = ["*/plan.md", "*/plan.md"]')
        self.assertEqual(self.load(good).record_kinds[0].files, ("*/plan.md",))

    def test_id_declarations(self):
        text = MINIMAL + RECORDS
        cases = [
            ('policy = "slug"', 'policy = "other"', "unknown ID policy 'other'"),
            ('source = "parent"', 'source = "unknown"', "unknown ID source 'unknown'; expected parent, stem, path, adapter"),
            ('source = "parent"', 'source = "adapter"', "ID source 'adapter' is incompatible with reader 'headers'"),
            ('policy = "slug"', 'policy = "slug"\npattern = "x"', "pattern is only valid for regex ID policy"),
        ]
        for old, new, message in cases:
            with self.subTest(message=message):
                self.changed(text, old, new, new.splitlines()[-1], message)
        bad = text.replace('policy = "slug"', 'policy = "regex"\npattern = "["')
        try:
            re.compile("[")
        except re.error as exc:
            expected = f"invalid ID regex for project: {exc}"
        self.refuse(bad, self.at(bad, "pattern ="), expected)
        bad = text.replace("[ids.project]", "[ids.unknown]")
        self.refuse(bad, self.at(bad, "[ids.unknown]"), "ID policy names unknown kind 'unknown'")
        bad = text.replace('[ids.project]\npolicy = "slug"\nsource = "parent"\n', "")
        self.refuse(bad, self.at(bad, 'name = "project"'), "missing ID policy for kind project")
        self.changed(text, 'reader = "headers"', 'reader = "adapter"', 'source = "parent"',
                     "ID source 'parent' is incompatible with reader 'adapter'")

    def test_paths_escape_type_unknown_unused_and_overlap(self):
        text = MINIMAL + RECORDS
        for path in ('../outside', '/absolute', 'C:/outside', 'C:outside', r'x\\y'):
            with self.subTest(path=path):
                # Literal TOML string preserves the backslashes exactly.
                bad = text.replace('items = "items"', f"items = '{path}'")
                self.refuse(bad, self.at(bad, "items ="), "paths.items must resolve inside the workspace root")
        (self.root / "file").write_text("not a directory")
        self.changed(text, 'items = "items"', 'items = "file"', "items =", "paths.items must name a directory")
        self.changed(text, 'items = "items"', 'items = "missing"', "items =", "paths.items must name a directory")
        bad = text.replace('[paths]', '[paths]\nprojetcs = "items"')
        self.refuse(bad, self.at(bad, "projetcs ="), "unused record root 'projetcs'")
        self.changed(text, 'root = "items"', 'root = "missing"', "root =", "record kind project names unknown root 'missing'")
        bad = text.replace('[paths]', '[paths]\nagent = "guide"\nskills_output = "guide/generated"')
        self.refuse(bad, self.at(bad, "skills_output ="), "skill source and output roots must not overlap")
        # §13.1: a record root (including .) may contain generated output.
        valid = text.replace('items = "items"', 'items = "."')
        self.assertEqual(self.load(valid).paths["items"], self.root)
        bad = text.replace('[paths]', '[paths]\npack_templates = "missing"')
        self.refuse(bad, self.at(bad, "pack_templates ="), "paths.pack_templates must name a directory")

    def symlink(self, path, target, *, directory=False):
        try:
            path.symlink_to(target, target_is_directory=directory)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks unavailable on this host")

    def test_contained_source_alias_and_escaped_or_dangling_paths(self):
        text = MINIMAL + RECORDS
        project = self.root / "items/alpha"
        project.mkdir()
        (project / "plan.md").write_text("# Alpha\n")
        self.symlink(self.root / "alias", self.root / "items", directory=True)
        valid = text.replace('items = "items"', 'items = "alias"')
        self.assertEqual(self.load(valid).sources["project"], ("alias/alpha/plan.md",))
        with tempfile.TemporaryDirectory() as outside:
            self.symlink(self.root / "escape", Path(outside), directory=True)
            bad = text.replace('items = "items"', 'items = "escape"')
            self.refuse(bad, self.at(bad, "items ="), "paths.items must resolve inside the workspace root")
            self.symlink(project / "other.md", Path(outside) / "lost")
            # Existing literal root alias escape is diagnosed at the pattern.
            bad = text.replace('files = ["*/plan.md"]', 'files = ["*/*.md"]').replace("pack = true", "pack = false")
            self.refuse(bad, self.at(bad, "files ="), "paths.items must resolve inside the workspace root")
        self.symlink(self.root / "dangling", self.root / "gone", directory=True)
        bad = text.replace('items = "items"', 'items = "dangling"')
        self.refuse(bad, self.at(bad, "items ="), f"cannot read dangling: {os.strerror(2)}")
        bad = text.replace('[paths]', '[paths]\nskills_output = "alias/out"')
        self.refuse(bad, self.at(bad, "skills_output ="), "paths.skills_output must not be or pass through a symlink")

    def test_discovery_sorted_deduplicated_and_pack_source(self):
        for name in ("zeta", "alpha"):
            path = self.root / "items" / name
            path.mkdir()
            (path / "plan.md").write_text("# Example\n")
        text = MINIMAL + RECORDS
        duplicate = text.replace('files = ["*/plan.md"]', 'files = ["*/plan.md", "**/plan.md"]')
        self.assertEqual(self.load(duplicate).sources["project"],
                         ("items/alpha/plan.md", "items/zeta/plan.md"))
        (self.root / "items/alpha/not-plan.md").write_text("# Example")
        bad = text.replace('files = ["*/plan.md"]', 'files = ["*/*.md"]')
        self.refuse(bad, self.at(bad, "files ="),
                    "record kind project sets pack = true but its pattern matched 'items/alpha/not-plan.md', which is not named plan.md")

    def test_adapter_module_and_export_declarations(self):
        base = (MINIMAL + RECORDS).replace('source = "parent"', 'source = "adapter"').replace('reader = "headers"', 'reader = "adapter"')
        self.refuse(base, 1, "adapter record kinds require adapters.module and adapters.records")
        text = base + ADAPTER
        self.refuse(text, self.at(text, 'module ='), "adapter module does not exist: reader.py")
        self.adapter()
        self.changed(text, 'module = "reader.py"', 'module = "reader.txt"', "module =",
                     "adapters.module must name a .py file inside the workspace")
        self.changed(text, 'records = "records"', 'records = "obj.method"', "records =",
                     "adapter export name 'obj.method' must be a bare identifier")
        for old, new, message in [
            ('records = "records"', 'records = "missing"', "adapter export 'missing' is missing or not callable"),
            ('register = "checks"', 'register = "missing"', "adapter export 'missing' is missing or not callable"),
            ('register = "views"', 'register = "missing"', "adapter export 'missing' is missing or not callable"),
        ]:
            # use exact changed position, not first occurrence of 'missing'
            with self.subTest(old=old):
                self.changed(text, old, new, new, message)
        bad = MINIMAL + '\n[checks]\nregister = "checks"\n'
        self.refuse(bad, self.at(bad, "register ="), "registrations require adapters.module")
        self.adapter("raise RuntimeError('example failure')\n")
        self.refuse(text, self.at(text, "module ="), "cannot load adapter reader.py: example failure")

    def test_registration_exports_can_be_validated_later(self):
        text = MINIMAL + ADAPTER
        self.config.write_text(text, encoding="utf-8")
        for name, other in (("checks", "views"), ("views", "checks")):
            for bad in ("", f"{name} = None\n"):
                with self.subTest(name=name, bad=bad):
                    self.adapter("def records(workspace): return None\n"
                                 f"def {other}(workspace): return ()\n" + bad)
                    line = self.at(text, f'register = "{name}"')
                    expected = (f"otto.toml:{line}: "
                                f"adapter export '{name}' is missing or not callable")
                    with self.assertRaises(LocatedError) as eager:
                        load_workspace(self.root)
                    self.assertEqual(str(eager.exception), expected)
                    workspace = load_workspace(self.root, validate_registrations=False)
                    self.assertTrue(callable(workspace.export(other, declaration=(other, "register"))))
                    with self.assertRaises(LocatedError) as deferred:
                        workspace.export(name, declaration=(name, "register"))
                    self.assertEqual(str(deferred.exception), expected)

    def test_deferred_registration_validation_keeps_records_export_eager(self):
        text = MINIMAL + ADAPTER
        self.config.write_text(text, encoding="utf-8")
        self.adapter("records = None\nchecks = None\nviews = None\n")
        with self.assertRaises(LocatedError) as raised:
            load_workspace(self.root, validate_registrations=False)
        self.assertEqual(str(raised.exception),
                         f"otto.toml:{self.at(text, 'records =')}: adapter export 'records' is missing or not callable")

    def test_unreadable_config_and_inventory(self):
        self.config.write_text(MINIMAL, encoding="utf-8")
        with patch.object(Path, "read_text", side_effect=PermissionError(13, os.strerror(13))):
            with self.assertRaises(LocatedError) as raised:
                load_workspace(self.root)
        self.assertEqual(str(raised.exception), f"otto.toml:1: cannot read otto.toml: {os.strerror(13)}")
        text = MINIMAL + RECORDS
        self.config.write_text(text, encoding="utf-8")
        real_scandir = os.scandir
        def deny_items(path):
            if Path(path) == self.root / "items":
                raise PermissionError(13, os.strerror(13))
            return real_scandir(path)
        with patch("otto.config.os.scandir", side_effect=deny_items):
            with self.assertRaises(LocatedError) as raised:
                load_workspace(self.root)
        self.assertEqual(str(raised.exception), f"otto.toml:{self.at(text, 'items =')}: cannot read items: {os.strerror(13)}")

    def test_relation_shape_is_closed_but_semantics_are_deferred(self):
        text = MINIMAL + RECORDS + RELATIONS
        bad = text.replace('roles = ["primary"]', 'roles = [""]')
        self.refuse(bad, self.at(bad, "roles ="), "relation_kinds.roles must be a nonempty string")
        # OT-8, not OT-7, validates endpoints, role duplicates and cardinality.
        deferred = text.replace('sources = ["project"]', 'sources = ["unknown"]').replace('roles = ["primary"]', 'roles = ["primary", "primary"]').replace('per_source = "any"', 'per_source = "not-a-cardinality"')
        result = self.load(deferred)
        self.assertEqual(result.relation_kinds[0]["sources"], ("unknown",))
        self.assertEqual(result.relation_kinds[0]["roles"], ("primary", "primary"))
        with self.assertRaises(TypeError):
            result.relation_kinds[0]["by_role"]["primary"]["per_source"] = "any"

    def test_declaration_editor_round_trips_packs_array_tables(self):
        # PK-2: the structural editor reaches a value inside an array-of-tables
        # entry and returns every other byte unchanged, so a later `[[packs]]`
        # pin bump edits the pin and nothing else. The vocabulary is PK-4a's
        # closed one: `id`/`origin`/`repo`/`commit`.
        from otto.config import parse_declaration, set_declaration_value

        text = (
            'version = 1\n\n[workspace]\nname = "sample"\nskill_namespace = "sample-"\n\n'
            '[otto]\ncommit = "' + "a" * 40 + '"\n\n'
            '[[packs]]\nid = "delivery"\norigin = "wheel"\n\n'
            '[[packs]]\nid = "desloppify"\norigin = "git"\n'
            'repo = "peteromallet/desloppify"\ncommit = "' + "b" * 40 + '"\n')
        data, source = parse_declaration(text)
        edited = set_declaration_value(text, source, ("packs", 1, "commit"),
                                       "c" * 40, current="b" * 40)
        edited = set_declaration_value(edited, source, ("otto", "commit"),
                                       "d" * 40, current="a" * 40)
        # A git `repo` carries `/`, which is inside the literal vocabulary too.
        edited = set_declaration_value(edited, source, ("packs", 1, "repo"),
                                       "example/desloppify", current="peteromallet/desloppify")
        reparsed, _ = parse_declaration(edited)
        self.assertEqual(reparsed["packs"][1]["commit"], "c" * 40)
        self.assertEqual(reparsed["otto"]["commit"], "d" * 40)
        self.assertEqual(reparsed["packs"][0], {"id": "delivery", "origin": "wheel"})
        # Unedited bytes survive exactly: undo the three edits and the document is
        # byte-identical to the input.
        self.assertEqual(
            edited.replace("c" * 40, "b" * 40).replace("d" * 40, "a" * 40)
                  .replace("example/desloppify", "peteromallet/desloppify"), text)
        # A replacement that is not a bare TOML literal, or one whose located text
        # moved, is refused at its own line rather than spliced in.
        with self.assertRaises(LocatedError) as raised:
            set_declaration_value(text, source, ("packs", 0, "origin"), "two words")
        self.assertEqual(str(raised.exception),
                         "otto.toml:12: upgrade needs a standalone packs.origin string")
        with self.assertRaises(LocatedError) as raised:
            set_declaration_value(text, source, ("packs", 1, "commit"), "e" * 40,
                                  current="f" * 40)
        self.assertEqual(str(raised.exception),
                         "otto.toml:18: upgrade needs a standalone packs.commit string")
        self.assertEqual(data["packs"][1]["commit"], "b" * 40)  # input never mutated

    def test_unchanged_specimens_load_only_with_materialized_inputs(self):
        fixtures = Path(__file__).parent / "fixtures"
        for name in ("dev", "marketing"):
            with self.subTest(specimen=name), tempfile.TemporaryDirectory() as folder:
                original = fixtures / name / "otto.toml"
                raw = original.read_bytes()
                data = tomllib.loads(raw.decode())
                root = Path(folder).resolve()
                shutil.copyfile(original, root / "otto.toml")
                # Bare specimens lack real source roots and modules.
                with self.assertRaises(LocatedError) as raised:
                    load_workspace(root)
                projects_line = self.at(raw.decode(), 'projects =')
                self.assertEqual(str(raised.exception),
                                 f"otto.toml:{projects_line}: paths.projects must name a directory")
                paths = data["paths"]
                for kind in data["record_kinds"]:
                    (root / paths[kind["root"]]).mkdir(parents=True, exist_ok=True)
                if "pack_templates" in paths:
                    (root / paths["pack_templates"]).mkdir(parents=True, exist_ok=True)
                adapter = root / data["adapters"]["module"]
                adapter.parent.mkdir(parents=True, exist_ok=True)
                # No specimen data, only the exact registered export names.
                adapter.write_text(
                    "from otto.records import RecordBatch\n"
                    + f"def {data['adapters']['records']}(workspace): return RecordBatch()\n"
                    + f"def {data['checks']['register']}(workspace): return ()\n"
                    + f"def {data['views']['register']}(workspace): return ((), [])\n",
                    encoding="utf-8",
                )
                workspace = load_workspace(root)
                self.assertEqual(workspace.name, data["workspace"]["name"])
                self.assertEqual(len(workspace.record_kinds), len(data["record_kinds"]))
                self.assertEqual(dict(workspace.sources), {kind["name"]: () for kind in data["record_kinds"]})
                self.assertEqual((root / "otto.toml").read_bytes(), raw)
                self.assertEqual(original.read_bytes(), raw)


class RepositoryDeclarationTests(unittest.TestCase):
    """WR-1: the workspace declares the repositories it spans, once, here."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.config = self.root / "otto.toml"

    def load(self, declaration: str = ""):
        # ``repos`` is a top-level key, so it precedes the [workspace] table.
        text = MINIMAL.replace("[workspace]", declaration + "\n[workspace]", 1)
        self.config.write_text(text, encoding="utf-8")
        return load_workspace(self.root)

    def refused(self, declaration: str):
        with self.assertRaises(LocatedError) as raised:
            self.load(declaration)
        return raised.exception

    def test_an_absent_declaration_is_an_empty_registry(self):
        workspace = self.load()
        self.assertEqual(workspace.repositories.refs, ())
        self.assertEqual(workspace.config.repositories.refs, ())

    def test_bare_strings_resolve_into_one_registry(self):
        workspace = self.load('repos = ["acme/lib", "acme/app"]')
        self.assertEqual(workspace.repositories.refs, ("acme/lib", "acme/app"))
        self.assertEqual(workspace.config.repositories.refs,
                         workspace.repositories.refs)

    def test_array_tables_carry_ref_and_resolve_the_same_way(self):
        workspace = self.load('[[repos]]\nref = "acme/app"\n\n[[repos]]\nref = "acme/lib"')
        self.assertEqual(workspace.repositories.refs, ("acme/app", "acme/lib"))

    def test_a_declared_repository_is_admitted_and_an_undeclared_one_refused(self):
        workspace = self.load('repos = ["acme/app"]')
        self.assertTrue(workspace.repositories.names("acme/app"))
        self.assertEqual(workspace.repositories.require("acme/app"), "acme/app")
        with self.assertRaises(UnlistedRepository):
            workspace.repositories.require("acme/other")

    def test_a_non_array_declaration_is_refused(self):
        error = self.refused('repos = "acme/app"')
        self.assertIn("repos must be an array of repositories", str(error))

    def test_an_empty_declaration_is_refused(self):
        error = self.refused("repos = []")
        self.assertIn("repos must name at least one repository", str(error))

    def test_a_malformed_ref_is_refused(self):
        for value in ("acme", "acme/", "/app", "acme/app/extra", "acme/app extra"):
            with self.subTest(value=value):
                error = self.refused(f'repos = ["{value}"]')
                self.assertIn("expected owner/name", str(error))

    def test_a_table_entry_must_carry_a_ref_and_nothing_else(self):
        error = self.refused('[[repos]]\nname = "acme/app"')
        self.assertIn("unknown key 'name' in repos", str(error))
        error = self.refused("[[repos]]")
        self.assertIn("missing required key 'ref' in repos", str(error))

    def test_a_duplicate_repository_is_refused(self):
        error = self.refused('repos = ["acme/app", "acme/app"]')
        self.assertIn("duplicate repository 'acme/app'", str(error))

    def test_no_account_or_host_identifier_can_be_declared(self):
        error = self.refused('[[repos]]\nref = "acme/app"\naccount = "123456789012"')
        self.assertIn("unknown key 'account' in repos", str(error))


class CommsIntakeDeclarationTests(unittest.TestCase):
    """CL-5: an assignment declares ``intake = [{repo, label}]``, and nothing else.

    The row is read by the one declaration loader beside the binding's other
    facts: a repository ref and one label, deduplicated in declared order, with
    every third key refused — so no transport, cursor, ACK, wake owner or
    approval can be declared beside the two discovery fields.
    """

    LINE = '''
[[role.orchestrator.lines]]
name = "lead"
to = "self"
purpose = "ask"
tier = "standard"
when = "when you need a decision"
reply_within = "3h"
'''

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.config = self.root / "otto.toml"

    def binding(self, rows: str) -> str:
        return (MINIMAL + self.LINE
                + '\n[bindings.boards-hosts-orchestrator]\nrole = "orchestrator"\n'
                + 'board = "banodoco/otto#176"\n' + rows + "\n")

    def load(self, rows: str):
        self.config.write_text(self.binding(rows), encoding="utf-8")
        return load_workspace(self.root)

    def refuse(self, rows: str, message: str):
        text = self.binding(rows)
        with self.assertRaises(LocatedError) as raised:
            self.load(rows)
        self.assertEqual(str(raised.exception), f"otto.toml:{self.at(text, rows)}: {message}")

    def at(self, text, needle, *, occurrence=1):
        found = [number for number, line in enumerate(text.splitlines(), 1)
                 if needle in line]
        if len(found) < occurrence:
            raise AssertionError(f"{needle!r} occurrence {occurrence} not found")
        return found[occurrence - 1]

    # -- acceptance -------------------------------------------------------- #

    def test_a_declared_row_loads_as_a_repository_and_a_label(self):
        workspace = self.load('intake = [{ repo = "banodoco/otto", label = "intake" }]')
        selectors = workspace.config.comms.intake_selectors()
        self.assertEqual([(row.repo, row.label) for row in selectors],
                         [("banodoco/otto", "intake")])
        self.assertEqual(selectors, workspace.config.comms.intake_selectors(
            "boards-hosts-orchestrator"))

    def test_a_workspace_that_declares_no_intake_discovers_nothing(self):
        workspace = self.load('repo_id = 99')
        self.assertEqual(workspace.config.comms.intake_selectors(), ())
        self.assertEqual(
            workspace.config.comms.bindings["boards-hosts-orchestrator"].intake, ())

    def test_a_duplicate_intake_row_is_deduplicated(self):
        workspace = self.load(
            'intake = [\n'
            '  { repo = "banodoco/otto", label = "intake" },\n'
            '  { repo = "banodoco/otto", label = "intake" },\n'
            '  { repo = "banodoco/otto", label = "plan" },\n'
            ']')
        self.assertEqual([row.key for row in workspace.config.comms.intake_selectors()],
                         [("banodoco/otto", "intake"), ("banodoco/otto", "plan")])

    def test_a_reassignment_re_targets_the_selector(self):
        # The selector is read off the binding, never cached: reassigning the
        # assignment to another repository moves the query with it.
        before = self.load('intake = [{ repo = "banodoco/otto", label = "intake" }]')
        after = self.load('intake = [{ repo = "banodoco/relay", label = "intake" }]')
        self.assertEqual([row.repo for row in before.config.comms.intake_selectors()],
                         ["banodoco/otto"])
        self.assertEqual([row.repo for row in after.config.comms.intake_selectors()],
                         ["banodoco/relay"])

    # -- refusals ---------------------------------------------------------- #

    def test_a_malformed_repository_ref_is_refused(self):
        self.refuse('intake = [{ repo = "banodoco", label = "intake" }]',
                    "invalid repository ref 'banodoco'; expected owner/name")

    def test_an_empty_label_is_refused(self):
        self.refuse('intake = [{ repo = "banodoco/otto", label = " " }]',
                    "bindings.boards-hosts-orchestrator.intake.label must be a "
                    "nonempty string")

    def test_a_padded_label_is_refused(self):
        self.refuse('intake = [{ repo = "banodoco/otto", label = " intake" }]',
                    "bindings.boards-hosts-orchestrator.intake.label must be one "
                    "unpadded line")

    def test_a_missing_key_is_refused(self):
        self.refuse('intake = [{ repo = "banodoco/otto" }]',
                    "missing required key 'label' in "
                    "bindings.boards-hosts-orchestrator.intake")

    def test_no_transport_cursor_ack_wake_or_approval_can_be_declared(self):
        # The row is a read-only query: a second field is refused wherever it
        # sits, so the selector can carry no ingestion authority at all.
        for key, value in (("wake", "true"), ("cursor", "3"), ("ack", "true"),
                           ("approve", "true"), ("interrupt", "true")):
            with self.subTest(key=key):
                self.refuse(
                    f'intake = [{{ repo = "banodoco/otto", label = "intake", '
                    f'{key} = {value} }}]',
                    f"unknown key '{key}' in "
                    "bindings.boards-hosts-orchestrator.intake")



class CatalogueSkewTests(unittest.TestCase):
    """A stale ``[organisation]`` pin is refused, except by an explicit read-only load."""

    STALE = "ab" * 32

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.pinned = organisation_bundle("software").selection
        (self.root / "items").mkdir()
        (self.root / "items/one").mkdir()
        (self.root / "items/one/plan.md").write_text("# One\n", encoding="utf-8")
        # Importing the adapter leaves a mark, so a test can tell whether workspace code ran.
        (self.root / "reader.py").write_text(
            "from pathlib import Path\n"
            "from otto.records import RecordBatch\n"
            "Path(__file__).with_name('ran').touch()\n"
            "def records(workspace): return RecordBatch()\n"
            "def checks(workspace): return ()\n"
            "def views(workspace): return ((), [])\n", encoding="utf-8")

    def declare(self, **pin):
        pin = {"name": "software", "version": self.pinned.version,
               "sha256": self.pinned.sha256, **pin}
        (self.root / "otto.toml").write_text(
            MINIMAL + "\n[organisation]\n" + "".join(f'{k} = "{v}"\n' for k, v in pin.items())
            + RECORDS + ADAPTER, encoding="utf-8")

    def lenient(self):
        return load_workspace(self.root, validate_registrations=False, allow_catalogue_skew=True)

    def test_every_default_loader_refuses_a_stale_pin(self):
        self.declare(sha256=self.STALE)
        for load in (load_workspace, load_declaration_workspace, load_skill_config):
            with self.subTest(load.__name__), self.assertRaisesRegex(
                    LocatedError, "sha256 does not match the installed catalogue"):
                load(self.root)

    def test_a_lenient_load_of_a_stale_pin_reads_declarations_and_never_runs_the_adapter(self):
        self.declare(version="0", sha256=self.STALE)
        workspace = self.lenient()
        self.assertFalse((self.root / "ran").exists())
        self.assertIsNone(workspace.config.adapters)
        self.assertIsNone(workspace.config.checks)
        self.assertIsNone(workspace.config.views)
        self.assertEqual(workspace.sources["project"], ("items/one/plan.md",))
        self.assertEqual(
            workspace.config.catalogue_skew,
            "PROVISIONAL catalogue_skew: organisation 'software' catalogue "
            f"version differs from installed otto (declared 0, installed {self.pinned.version}); "
            f"sha256 differs from installed otto (declared abababab, installed "
            f"{self.pinned.sha256[:8]}); adapter reader.py not run")
        # The tolerance belonged to that one read: the same root is still refused.
        with self.assertRaises(LocatedError):
            load_workspace(self.root)

    def test_a_matching_pin_is_loaded_whole_even_when_skew_is_allowed(self):
        self.declare()
        workspace = self.lenient()
        self.assertIsNone(workspace.config.catalogue_skew)
        self.assertEqual(workspace.config.adapters.module, "reader.py")
        self.assertTrue((self.root / "ran").exists())

    def published(self):
        """A ledger that lists :data:`STALE` beside the installed record schema."""
        bundle = organisation_bundle("software")
        ledger = self.root / "ledger.toml"
        ledger.write_text(f'[software]\n{record_schema_digest(bundle)} = ["{self.STALE}"]\n',
                          encoding="utf-8")
        return patch.object(templates, "CATALOGUE_LEDGER", ledger)

    def test_a_listed_pin_with_an_unchanged_record_schema_runs_the_adapter(self):
        self.declare(sha256=self.STALE)
        with self.published():
            workspace = self.lenient()
            with self.assertRaises(LocatedError):
                load_workspace(self.root)
        self.assertTrue((self.root / "ran").exists())
        self.assertEqual(workspace.config.adapters.module, "reader.py")
        self.assertNotIn("PROVISIONAL", workspace.config.catalogue_skew)
        self.assertTrue(workspace.config.catalogue_skew.endswith("; record schema unchanged"))

    def test_a_listed_pin_still_refuses_the_adapters_own_strict_reread(self):
        self.declare(sha256=self.STALE)
        (self.root / "reader.py").write_text(
            "from pathlib import Path\nfrom otto.config import load_skill_config\n"
            "load_skill_config(Path(__file__).parent)\n", encoding="utf-8")
        with self.published():
            workspace = self.lenient()
        self.assertIsNone(workspace.config.adapters)
        self.assertTrue(workspace.config.catalogue_skew.startswith("PROVISIONAL catalogue_skew: "))
        self.assertTrue(workspace.config.catalogue_skew.endswith(
            "; adapter reader.py refused the stale pin"))

    def test_a_listed_pin_does_not_excuse_a_broken_adapter(self):
        self.declare(sha256=self.STALE)
        (self.root / "reader.py").write_text("raise RuntimeError('broken')\n", encoding="utf-8")
        with self.published(), self.assertRaisesRegex(LocatedError, "broken"):
            self.lenient()

    def test_a_lenient_load_tolerates_nothing_but_a_well_formed_stale_pin(self):
        for label, pin, message in (
                ("unknown organisation", {"name": "nowhere", "sha256": self.STALE}, "nowhere"),
                ("mistyped digest", {"sha256": "abc"}, "sha256 does not match"),
                ("empty version", {"version": ""}, "version")):
            with self.subTest(label):
                self.declare(**pin)
                with self.assertRaisesRegex(LocatedError, message):
                    self.lenient()
        self.declare(sha256=self.STALE)
        (self.root / "reader.py").unlink()
        with self.assertRaisesRegex(LocatedError, "adapter module does not exist"):
            self.lenient()


if __name__ == "__main__":
    unittest.main()
