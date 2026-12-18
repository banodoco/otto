"""DT-3d: Astra-hardened core primitives — ``list_join``, ``path-exists`` and
per-guard ``[guards.override]``.

Declaration validation is exercised through module-free discovery; runtime
behaviour runs the real ``invoke_declared`` path over a scratch workspace so
the receipt (``checked`` apart from ``overridden``) is the observable result.
"""
import io
import os
import shutil
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from types import MappingProxyType, SimpleNamespace
import tempfile
import unittest

from otto import builtins
from otto.cli import main
from otto.config import load_workspace
from otto.declarations import (
    RecordHandle, RowHandle, _apply_guard_override, discover_declarations,
    invoke_declared, resolve_declared,
)
from otto.transitions import Gate, OverrideRecord

NOTE_MD = """# Ready

**Status:** proposed
"""

POSTS_HEADER = ("Deliverable", "Channel", "Planned", "Status", "Approved by", "Link")
POSTS_TABLE = ("| Deliverable | Channel | Planned | Status | Approved by | Link |\n"
               "| --- | --- | --- | --- | --- | --- |\n"
               "| creative-work | scratch-x | 2026-12-11 | approved | POM | — |\n")
TASKS_HEADER = ("Task / outcome", "Route", "Progress")
TASKS_TABLE = ("| Task / outcome | Route | Progress |\n"
               "| --- | --- | --- |\n"
               "| **DT-1** Do it | N | [ ] pending |\n")

WORKSPACE = '''version = 1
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
[transitions]
directory = "transitions"
'''

ARGS = '''arguments = [
  { name = "record", type = "string", position = 1, required = true },
  { name = "reason", type = "string", flags = ["--reason"] },
  { name = "tag", type = "string", flags = ["--tag"], repeat = true },
  { name = "mode", type = "string", flags = ["--mode"], default = "m" },
]'''


def _literal(value):
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(f"'{item}'" for item in value) + "]"
    if isinstance(value, str):
        return f"'{value}'"
    return str(value)


def path_guard(path, *, base=None, record=None, allow_dir=None):
    parts = [f"path = {{ literal = {_literal(path)} }}"]
    if base is not None:
        parts.append(f"base = {{ literal = '{base}' }}")
    if record is not None:
        parts.append(f"record = {{ binding = '{record}' }}")
    if allow_dir is not None:
        parts.append("allow_dir = { literal = %s }" % ("true" if allow_dir else "false"))
    return ('[[guards]]\nid = "exists"\nbuiltin = "path-exists"\n'
            'source = "transitions/probe.toml#exists"\n'
            "inputs = { " + ", ".join(parts) + " }\n")


def override_table(*, arg="reason", min_length=8, codes=("path-missing",)):
    codes_txt = ", ".join(f'"{code}"' for code in codes)
    if isinstance(min_length, bool):
        min_length = "true" if min_length else "false"
    return (f'[guards.override]\narg = "{arg}"\nmin_length = {min_length}\n'
            f"codes = [{codes_txt}]\n")


PROBE_HEAD = ('version = 1\nname = "probe"\ndescription = "Probe a path"\n'
              + ARGS + '\n[[bindings]]\nname = "target"\nkind = "record"\n'
              'record_kind = "note"\nid = { arg = "record" }\n')


def probe_decl(guard_text):
    return PROBE_HEAD + guard_text


def effect_decl(builtin, inputs, *, list_join=None):
    lj = f'list_join = "{list_join}"\n' if list_join is not None else ""
    return f'''version = 1
name = "probe"
description = "Probe effect"
arguments = [
  {{ name = "record", type = "string", position = 1, required = true }},
]
[[bindings]]
name = "target"
kind = "record"
record_kind = "note"
id = {{ arg = "record" }}
[authority]
actor = {{ literal = "manager" }}
allowed = {{ literal = [["manager", ""]] }}
roles = ["manager"]
source = "transitions/probe.toml#authority"
[[effects]]
id = "write"
builtin = "{builtin}"
{lj}inputs = {inputs}
'''


class _Base(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name).resolve()
        (self.root / "notes").mkdir()
        (self.root / "notes" / "ready.md").write_text(NOTE_MD, encoding="utf-8")
        outside = tempfile.mkdtemp(prefix="otto-outside-")
        self.addCleanup(shutil.rmtree, outside, True)
        self.outside = Path(outside).resolve()

    def write_workspace(self, decl):
        (self.root / "otto.toml").write_text(WORKSPACE, encoding="utf-8")
        folder = self.root / "transitions"
        folder.mkdir(exist_ok=True)
        (folder / "probe.toml").write_text(decl, encoding="utf-8")

    def errors(self):
        _decls, errs = discover_declarations(self.root, "transitions")
        return [str(e) for e in errs]

    def run_decl(self, argv=()):
        workspace = load_workspace(self.root)
        decl, err = resolve_declared(workspace, "probe")
        self.assertIsNone(err, err)
        self.assertIsNotNone(decl)
        return invoke_declared(workspace, decl, list(argv))

    def cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(["--root", str(self.root), *args])
        return code, out.getvalue(), err.getvalue()

    def posts_row(self, file="notes/piece.md"):
        owner = RecordHandle("piece", SimpleNamespace(kind="note", id="ready"),
                             file, "id", None)
        cells = dict(zip(POSTS_HEADER, ("creative-work", "scratch-x", "2026-12-11",
                                        "approved", "POM", "—")))
        return RowHandle("post", owner, file, POSTS_HEADER,
                         ("Deliverable", "Channel", "Planned"),
                         ("creative-work", "scratch-x", "2026-12-11"),
                         MappingProxyType(cells), "Posts", None, None)

    def tasks_row(self, file="tasks.md"):
        owner = RecordHandle("card", SimpleNamespace(kind="note", id="DT-1"),
                             file, "id", None)
        return RowHandle("card", owner, file, TASKS_HEADER, ("Task / outcome",),
                         ("DT-1",),
                         MappingProxyType({"Task / outcome": "**DT-1** Do it",
                                           "Route": "N", "Progress": "[ ] pending"}),
                         None, file, "task-id")


# --------------------------------------------------------------------------
# list_join — formatting primitive
# --------------------------------------------------------------------------
class ListJoinFormatTests(unittest.TestCase):
    def test_joins_lists_and_passes_scalars_unchanged(self):
        self.assertEqual(builtins._format_scalar_sink(["a", "b"], "comma-space", "sink"),
                         "a, b")
        self.assertEqual(builtins._format_scalar_sink(("a", "b"), "newline", "sink"),
                         "a\nb")
        self.assertEqual(builtins._format_scalar_sink("plain", None, "sink"), "plain")
        self.assertEqual(builtins._format_scalar_sink("plain", "comma-space", "sink"),
                         "plain")
        self.assertEqual(builtins._format_scalar_sink(7, None, "sink"), 7)

    def test_unformatted_list_refuses_without_python_repr(self):
        with self.assertRaises(builtins.Refusal) as raised:
            builtins._format_scalar_sink(["secret-one", "secret-two"], None, "the sink")
        self.assertEqual(raised.exception.gate.code, "list-unformatted")
        self.assertNotIn("secret", raised.exception.gate.message)
        self.assertNotIn("[", raised.exception.gate.message)
        self.assertNotIn("'", raised.exception.gate.message)

    def test_empty_and_invalid_elements_refuse(self):
        for value, code in (([], "list-empty"),
                            (["a", ""], "list-invalid-element"),
                            (["a", 3], "list-invalid-element"),
                            (["ok", ["nested", "x"]], "list-invalid-element"),
                            (["   "], "list-invalid-element")):
            with self.subTest(value=value):
                with self.assertRaises(builtins.Refusal) as raised:
                    builtins._format_scalar_sink(value, "comma-space", "sink")
                self.assertEqual(raised.exception.gate.code, code)


class ListJoinEffectTests(_Base):
    def test_update_row_joins_a_list_cell(self):
        (self.root / "notes" / "piece.md").write_text(
            "# Piece\n\n## Posts\n\n" + POSTS_TABLE, encoding="utf-8")
        effect = builtins.effect_for(
            "update-row", root=self.root, source="src", list_join="comma-space",
            bound={"target": self.posts_row(), "values": {"Status": ["posted", "again"]}})
        self.assertEqual(effect[0].apply(), "notes/piece.md")
        self.assertIn("| posted, again |",
                      (self.root / "notes" / "piece.md").read_text(encoding="utf-8"))

    def test_set_field_joins_a_list_value(self):
        (self.root / "notes" / "piece.md").write_text(
            "---\nTags: x\n---\n\n# Piece\n", encoding="utf-8")
        handle = RecordHandle("piece", SimpleNamespace(kind="note", id="ready"),
                              "notes/piece.md", "id", None)
        effect = builtins.effect_for(
            "set-field", root=self.root, source="src", list_join="comma-space",
            bound={"target": handle, "field": "Tags", "value": ["alpha", "beta"]})
        self.assertEqual(effect[0].apply(), "notes/piece.md")
        self.assertIn("Tags: alpha, beta",
                      (self.root / "notes" / "piece.md").read_text(encoding="utf-8"))

    def test_tick_row_joins_the_suffix(self):
        (self.root / "tasks.md").write_text(TASKS_TABLE, encoding="utf-8")
        effect = builtins.effect_for(
            "tick-row", root=self.root, source="src", list_join="comma-space",
            bound={"target": self.tasks_row(), "suffix": ["done", "verified"]})
        self.assertEqual(effect[0].apply(), "tasks.md")
        self.assertIn("[x] done, verified", (self.root / "tasks.md").read_text())

    def test_record_template_allows_newline_policy(self):
        effect = builtins.record_template(
            self.root, "out.md", "A: NAME\nB: OTHER\n",
            {"NAME": ["one", "two"], "OTHER": ["three"]}, list_join="newline")
        self.assertTrue(effect.needed())
        self.assertEqual(effect.apply(), "out.md")
        self.assertEqual((self.root / "out.md").read_text(encoding="utf-8"),
                         "A: one\ntwo\nB: three\n")

    def _append_inputs(self, **row_over):
        row = {"Deliverable": "making-of", "Channel": "scratch-x",
               "Planned": "2026-12-11", "Status": "planned",
               "Approved by": "POM", "Link": "—"}
        row.update(row_over)
        return {"file": "piece.md", "section": "Posts",
                "header": list(POSTS_HEADER),
                "key_columns": ["Deliverable", "Channel", "Planned"],
                "row": row}

    def test_append_row_joins_a_data_cell_but_not_a_key_column(self):
        (self.root / "notes" / "piece.md").write_text(
            "# Piece\n\n## Posts\n\n" + POSTS_TABLE, encoding="utf-8")
        owner = RecordHandle("piece", SimpleNamespace(kind="note", id="ready"),
                             "notes/piece.md", "id", None)
        effect = builtins.append_row(
            self.root, owner, self._append_inputs(Status=["planned", "reviewed"]),
            "src", list_join="comma-space")
        self.assertEqual(effect.apply(), "notes/piece.md")
        self.assertIn("| planned, reviewed |",
                      (self.root / "notes" / "piece.md").read_text(encoding="utf-8"))
        # A list on a key column stays scalar: it refuses before any write.
        with self.assertRaises(builtins.Refusal) as raised:
            builtins.append_row(
                self.root, owner,
                self._append_inputs(Deliverable=["a", "b"]), "src",
                list_join="comma-space")
        self.assertEqual(raised.exception.gate.code, "list-unformatted")

    def test_joined_pipe_is_still_refused_by_the_destination_validator(self):
        (self.root / "notes" / "piece.md").write_text(
            "# Piece\n\n## Posts\n\n" + POSTS_TABLE, encoding="utf-8")
        owner = RecordHandle("piece", SimpleNamespace(kind="note", id="ready"),
                             "notes/piece.md", "id", None)
        with self.assertRaises(builtins.Refusal) as raised:
            builtins.append_row(
                self.root, owner,
                self._append_inputs(Status=["a|b", "c"]), "src",
                list_join="comma-space")
        self.assertEqual(raised.exception.gate.code, "append-row-shape")

    def test_unformatted_list_refused_before_any_write(self):
        (self.root / "notes" / "piece.md").write_text(
            "# Piece\n\n## Posts\n\n" + POSTS_TABLE, encoding="utf-8")
        before = (self.root / "notes" / "piece.md").read_bytes()
        with self.assertRaises(builtins.Refusal) as raised:
            builtins.effect_for(
                "update-row", root=self.root, source="src",
                bound={"target": self.posts_row(),
                       "values": {"Status": ["posted"]}})
        self.assertEqual(raised.exception.gate.code, "list-unformatted")
        self.assertEqual((self.root / "notes" / "piece.md").read_bytes(), before)


class ListJoinDeclarationTests(_Base):
    def test_newline_allowed_only_on_record_template(self):
        self.write_workspace(effect_decl(
            "record-template",
            '{ path = { literal = "out.md" }, template = { literal = "X" } }',
            list_join="newline"))
        self.assertEqual(self.errors(), [])
        self.write_workspace(effect_decl(
            "set-field",
            '{ target = { binding = "target" }, field = { literal = "Status" }, '
            'value = { literal = ["a"] } }',
            list_join="newline"))
        self.assertTrue(any("'newline' policy is allowed only on record-template" in m
                            for m in self.errors()))

    def test_unknown_policy_and_wrong_effect_refused(self):
        self.write_workspace(effect_decl(
            "set-field",
            '{ target = { binding = "target" }, field = { literal = "Status" }, '
            'value = { literal = ["a"] } }',
            list_join="semicolons"))
        self.assertTrue(any("unknown list_join policy" in m for m in self.errors()))

    def test_list_join_refused_on_a_rule_effect(self):
        decl = '''version = 1
name = "probe"
description = "Probe"
arguments = [
  { name = "record", type = "string", position = 1, required = true },
]
[[bindings]]
name = "target"
kind = "record"
record_kind = "note"
id = { arg = "record" }
[authority]
actor = { literal = "manager" }
allowed = { literal = [["manager", ""]] }
roles = ["manager"]
source = "transitions/probe.toml#authority"
[[effects]]
id = "write"
rule = "test.write"
list_join = "comma-space"
'''
        self.write_workspace(decl)
        self.assertTrue(any("list_join is allowed only on a data-writing builtin" in m
                            for m in self.errors()))

    def test_data_effect_accepts_comma_space_policy(self):
        self.write_workspace(effect_decl(
            "append-row",
            '{ owner = { binding = "target" }, header = { literal = ["A", "B"] }, '
            'key_columns = { literal = ["A"] }, row = { A = { literal = "1" }, '
            'B = { literal = ["x", "y"] } } }',
            list_join="comma-space"))
        self.assertEqual(self.errors(), [])


# --------------------------------------------------------------------------
# path-exists — two-phase guard
# --------------------------------------------------------------------------
class PathExistsGuardTests(_Base):
    def test_workspace_relative_file_passes(self):
        self.write_workspace(probe_decl(path_guard("notes/ready.md")))
        receipt = self.run_decl(["ready"])
        self.assertEqual(receipt.findings, ())
        self.assertIn("exists", receipt.checked)

    def test_record_relative_file_passes(self):
        self.write_workspace(probe_decl(
            path_guard("ready.md", base="record", record="target")))
        receipt = self.run_decl(["ready"])
        self.assertEqual(receipt.findings, ())

    def test_missing_file_is_path_missing(self):
        self.write_workspace(probe_decl(path_guard("notes/absent.md")))
        receipt = self.run_decl(["ready"])
        self.assertEqual([f.code for f in receipt.findings], ["path-missing"])

    def test_allow_dir_default_rejects_a_directory(self):
        self.write_workspace(probe_decl(path_guard("notes")))
        self.assertEqual([f.code for f in self.run_decl(["ready"]).findings],
                         ["path-wrong-type"])

    def test_allow_dir_true_accepts_a_directory(self):
        self.write_workspace(probe_decl(path_guard("notes", allow_dir=True)))
        self.assertEqual(self.run_decl(["ready"]).findings, ())

    def test_traversal_and_absolute_paths_escape(self):
        for bad in ("../outside.txt", "notes/../../out.txt", "/etc/hosts",
                    "~/secret", "C:/Windows"):
            with self.subTest(bad=bad):
                self.write_workspace(probe_decl(path_guard(bad)))
                self.assertIn("path-escape",
                              [f.code for f in self.run_decl(["ready"]).findings])

    def test_empty_and_invalid_paths(self):
        self.write_workspace(probe_decl(path_guard("")))
        self.assertEqual([f.code for f in self.run_decl(["ready"]).findings],
                         ["path-empty"])
        self.write_workspace(probe_decl(path_guard([])))
        self.assertEqual([f.code for f in self.run_decl(["ready"]).findings],
                         ["path-empty"])
        self.write_workspace(probe_decl(path_guard(5)))
        self.assertEqual([f.code for f in self.run_decl(["ready"]).findings],
                         ["path-invalid"])

    def test_any_symlink_is_refused_as_path_escape(self):
        # Non-following traversal: an in-workspace symlink is refused exactly
        # like an escaping one, whether it is an intermediate component or the
        # final leaf.
        os.symlink(self.root / "notes", self.root / "link_in")
        os.symlink(self.outside, self.root / "link_out")
        os.symlink(self.root / "notes" / "ready.md", self.root / "file_link")
        for path, label in (("link_in/ready.md", "in-workspace dir symlink"),
                            ("link_out/ready.md", "out-of-workspace dir symlink"),
                            ("file_link", "in-workspace file symlink")):
            with self.subTest(path=path, label=label):
                self.write_workspace(probe_decl(path_guard(path)))
                self.assertEqual(
                    [f.code for f in self.run_decl(["ready"]).findings],
                    ["path-escape"])

    def test_dangling_symlink_is_refused_even_with_a_valid_override(self):
        os.symlink(self.root / "nowhere.md", self.root / "dangling")
        self.write_workspace(probe_decl(
            path_guard("dangling") + override_table(codes=("path-missing",))))
        receipt = self.run_decl(
            ["ready", "--reason", "a sufficiently long reason"])
        self.assertEqual([f.code for f in receipt.findings], ["path-escape"])
        self.assertEqual(receipt.overridden, ())

    def test_missing_file_under_any_symlink_escapes_not_missing(self):
        os.symlink(self.outside, self.root / "link_out")
        os.symlink(self.root / "notes", self.root / "link_in")
        for path in ("link_out/absent.md", "link_in/absent.md"):
            with self.subTest(path=path):
                self.write_workspace(probe_decl(path_guard(path)))
                codes = [f.code for f in self.run_decl(["ready"]).findings]
                self.assertIn("path-escape", codes)
                self.assertNotIn("path-missing", codes)

    def test_two_phase_refuses_escape_before_probing_existence(self):
        # A safety refusal on one element must never be masked by a missing
        # element elsewhere, in either input order — even with a valid override.
        override = override_table(codes=("path-missing",))
        for paths in (["notes/absent.md", "../../outside.txt"],
                      ["../../outside.txt", "notes/absent.md"]):
            with self.subTest(paths=paths):
                self.write_workspace(probe_decl(path_guard(paths) + override))
                receipt = self.run_decl(
                    ["ready", "--reason", "a sufficiently long reason"])
                codes = [f.code for f in receipt.findings]
                self.assertIn("path-escape", codes)
                self.assertNotIn("path-missing", codes)
                self.assertEqual(receipt.overridden, ())

    def test_record_base_confines_to_the_record_directory(self):
        # base = "record" opens the record's containing directory from the
        # workspace root with no symlink components, so a sibling record and
        # the workspace root are both out of reach.
        (self.root / "other").mkdir()
        (self.root / "other" / "sib.md").write_text(NOTE_MD, encoding="utf-8")
        os.symlink(self.root / "other" / "sib.md",
                   self.root / "notes" / "sib_link")
        os.symlink(self.root, self.root / "notes" / "up_link")
        self.write_workspace(probe_decl(
            path_guard("ready.md", base="record", record="target")))
        self.assertEqual(self.run_decl(["ready"]).findings, ())
        for path in ("sib_link", "up_link", "../other/sib.md"):
            with self.subTest(path=path):
                self.write_workspace(probe_decl(
                    path_guard(path, base="record", record="target")))
                self.assertEqual(
                    [f.code for f in self.run_decl(["ready"]).findings],
                    ["path-escape"])


class PathExistsDeclarationTests(_Base):
    def test_base_record_requires_record_binding(self):
        self.write_workspace(probe_decl(path_guard("ready.md", base="record")))
        self.assertTrue(any("requires input 'record'" in m for m in self.errors()))

    def test_record_forbidden_without_base_record(self):
        self.write_workspace(probe_decl(path_guard("ready.md", record="target")))
        self.assertTrue(any("allowed only when base is 'record'" in m for m in self.errors()))

    def test_unknown_input_key_refused(self):
        self.write_workspace(probe_decl(
            '[[guards]]\nid = "exists"\nbuiltin = "path-exists"\n'
            'source = "x"\ninputs = { path = { literal = "a" }, nope = { literal = 1 } }\n'))
        self.assertTrue(any("unknown path-exists input" in m for m in self.errors()))

    def test_missing_path_input_refused(self):
        self.write_workspace(probe_decl(
            '[[guards]]\nid = "exists"\nbuiltin = "path-exists"\n'
            'source = "x"\ninputs = { base = { literal = "root" } }\n'))
        self.assertTrue(any("requires input 'path'" in m for m in self.errors()))

    def test_allow_dir_must_be_literal_boolean(self):
        self.write_workspace(probe_decl(
            '[[guards]]\nid = "exists"\nbuiltin = "path-exists"\n'
            'source = "x"\ninputs = { path = { literal = "a" }, '
            'allow_dir = { literal = "yes" } }\n'))
        self.assertTrue(any("allow_dir must be a literal boolean" in m for m in self.errors()))


# --------------------------------------------------------------------------
# [guards.override] — declaration validation
# --------------------------------------------------------------------------
class OverrideDeclarationTests(_Base):
    def test_override_forbidden_on_actor_allowed(self):
        guard = ('[[guards]]\nid = "who"\nbuiltin = "actor-allowed"\nsource = "x"\n'
                 'inputs = { actor = { literal = "m" }, '
                 'allowed = { literal = [["m", ""]] } }\n')
        self.write_workspace(probe_decl(guard + override_table()))
        self.assertTrue(any("override is not allowed on guard 'actor-allowed'" in m
                            for m in self.errors()))

    def test_override_forbidden_on_rule_guard(self):
        guard = '[[guards]]\nid = "r"\nrule = "test.ready"\nsource = "x"\ninputs = {}\n'
        self.write_workspace(probe_decl(guard + override_table()))
        self.assertTrue(any("override is not allowed on guard 'test.ready'" in m
                            for m in self.errors()))

    def test_override_forbidden_on_check_guard(self):
        guard = '[[guards]]\nid = "c"\ncheck = "some-check"\nsource = "x"\n'
        self.write_workspace(probe_decl(guard + override_table()))
        self.assertTrue(any("override is not allowed on guard 'some-check'" in m
                            for m in self.errors()))

    def test_override_code_must_be_allowlisted(self):
        self.write_workspace(probe_decl(
            path_guard("notes/ready.md") + override_table(codes=("path-escape",))))
        self.assertTrue(any("is not overridable for 'path-exists'" in m
                            for m in self.errors()))

    def test_override_codes_must_be_unique(self):
        self.write_workspace(probe_decl(
            path_guard("notes/ready.md")
            + override_table(codes=("path-missing", "path-missing"))))
        self.assertTrue(any("codes must be unique" in m for m in self.errors()))

    def test_override_needs_all_three_keys(self):
        self.write_workspace(probe_decl(
            path_guard("notes/ready.md")
            + '[guards.override]\narg = "reason"\nmin_length = 4\n'))
        self.assertTrue(any("missing required key 'codes'" in m for m in self.errors()))

    def test_override_arg_shape_restrictions(self):
        cases = {"record": "must be optional", "tag": "must not repeat",
                 "mode": "must not have a default", "absent": "unknown argument"}
        for arg, fragment in cases.items():
            with self.subTest(arg=arg):
                self.write_workspace(probe_decl(
                    path_guard("notes/ready.md") + override_table(arg=arg)))
                self.assertTrue(any(fragment in m for m in self.errors()),
                                (arg, self.errors()))

    def test_override_min_length_bounds(self):
        for bad in (0, 1025, True):
            with self.subTest(bad=bad):
                self.write_workspace(probe_decl(
                    path_guard("notes/ready.md") + override_table(min_length=bad)))
                self.assertTrue(any("min_length must be an integer between 1 and 1024" in m
                                    for m in self.errors()))

    def test_one_argument_cannot_back_two_guards(self):
        second = ('[[guards]]\nid = "present"\nbuiltin = "field-present"\nsource = "x"\n'
                  'inputs = { record = { binding = "target" }, '
                  'field = { literal = "Status" } }\n')
        self.write_workspace(probe_decl(
            path_guard("notes/ready.md") + override_table(arg="reason")
            + second + override_table(arg="reason")))
        self.assertTrue(any("already backs another guard" in m for m in self.errors()))


# --------------------------------------------------------------------------
# [guards.override] — runtime receipt
# --------------------------------------------------------------------------
class OverrideRuntimeTests(_Base):
    OVERRIDE = override_table(arg="reason", min_length=8, codes=("path-missing",))

    def test_valid_override_clears_path_missing_into_overridden(self):
        self.write_workspace(probe_decl(path_guard("notes/absent.md") + self.OVERRIDE))
        receipt = self.run_decl(["ready", "--reason", "ticket INC-42 explains"])
        self.assertEqual(receipt.findings, ())
        self.assertNotIn("exists", receipt.checked)
        self.assertEqual(len(receipt.overridden), 1)
        record = receipt.overridden[0]
        self.assertIsInstance(record, OverrideRecord)
        self.assertEqual((record.guard_id, record.gate_codes, record.arg, record.reason),
                         ("exists", ("path-missing",), "reason", "ticket INC-42 explains"))
        rendered = receipt.render()
        self.assertIn("overridden:", rendered)
        self.assertIn("exists (path-missing) via reason: ticket INC-42 explains", rendered)
        self.assertTrue(receipt.ok)
        self.assertEqual(receipt.status, "no-op")

    def test_guard_passes_normally_without_the_argument(self):
        self.write_workspace(probe_decl(path_guard("notes/ready.md") + self.OVERRIDE))
        receipt = self.run_decl(["ready"])
        self.assertEqual(receipt.findings, ())
        self.assertIn("exists", receipt.checked)
        self.assertEqual(receipt.overridden, ())

    def test_supplied_argument_on_a_passing_guard_is_override_unused(self):
        self.write_workspace(probe_decl(path_guard("notes/ready.md") + self.OVERRIDE))
        receipt = self.run_decl(["ready", "--reason", "a valid long reason"])
        self.assertEqual([f.code for f in receipt.findings], ["override-unused"])
        self.assertIn("exists", receipt.checked)
        self.assertEqual(receipt.overridden, ())

    def test_short_reason_is_override_too_short(self):
        self.write_workspace(probe_decl(path_guard("notes/absent.md") + self.OVERRIDE))
        receipt = self.run_decl(["ready", "--reason", "tiny"])
        codes = [f.code for f in receipt.findings]
        self.assertIn("override-too-short", codes)
        self.assertEqual(receipt.overridden, ())

    def test_multiline_reason_is_override_invalid(self):
        self.write_workspace(probe_decl(path_guard("notes/absent.md") + self.OVERRIDE))
        receipt = self.run_decl(["ready", "--reason", "line one\nline two"])
        codes = [f.code for f in receipt.findings]
        self.assertIn("override-invalid", codes)
        self.assertEqual(receipt.overridden, ())

    def test_separator_and_control_reasons_are_override_invalid(self):
        self.write_workspace(probe_decl(
            path_guard("notes/absent.md") + self.OVERRIDE))
        for reason in ("esc \x1b[31m", "line\u2028sep", "para\u2029sep",
                       "tab\tsep"):
            with self.subTest(reason=reason):
                receipt = self.run_decl(["ready", "--reason", reason])
                codes = [f.code for f in receipt.findings]
                self.assertIn("override-invalid", codes)
                self.assertEqual(receipt.overridden, ())

    def test_reason_length_boundary(self):
        self.write_workspace(probe_decl(
            path_guard("notes/absent.md") + self.OVERRIDE))
        ok = self.run_decl(["ready", "--reason", "x" * 1024])
        self.assertEqual(ok.overridden[0].reason, "x" * 1024)
        self.assertEqual(ok.findings, ())
        too_long = self.run_decl(["ready", "--reason", "x" * 1025])
        self.assertEqual([f.code for f in too_long.findings],
                         ["path-missing", "override-invalid"])
        self.assertEqual(too_long.overridden, ())

    def test_padded_reason_over_the_limit_refuses(self):
        self.write_workspace(probe_decl(
            path_guard("notes/absent.md") + self.OVERRIDE))
        receipt = self.run_decl(["ready", "--reason", "  " + "x" * 1023 + "  "])
        self.assertIn("override-invalid", [f.code for f in receipt.findings])
        self.assertEqual(receipt.overridden, ())

    def test_whitespace_only_reason_is_override_too_short(self):
        self.write_workspace(probe_decl(
            path_guard("notes/absent.md") + self.OVERRIDE))
        receipt = self.run_decl(["ready", "--reason", "        "])
        codes = [f.code for f in receipt.findings]
        self.assertIn("override-too-short", codes)
        self.assertNotIn("override-invalid", codes)
        self.assertEqual(receipt.overridden, ())

    def test_non_string_reason_is_override_invalid(self):
        checked, findings, overridden = [], [], []
        _apply_guard_override(
            "exists", "src",
            {"arg": "reason", "min_length": 8, "codes": ["path-missing"]},
            [Gate("path-missing", "path 'x' does not exist", "src")],
            {"reason": 123}, checked, findings, overridden)
        self.assertEqual([f.code for f in findings],
                         ["path-missing", "override-invalid"])
        self.assertEqual(overridden, [])

    def test_override_record_rejects_malformed_reasons(self):
        good = OverrideRecord("exists", ("path-missing",), "reason",
                              "a valid reason")
        self.assertEqual(good.reason, "a valid reason")
        for gate_codes, reason in (
                ((), "a valid reason"),
                (("path-missing",), ""),
                (("path-missing",), "line\nbreak"),
                (("path-missing",), "esc \x1b"),
                (("path-missing",), "x" * 1025),
                (("path-missing",), 5)):
            with self.subTest(reason=reason):
                with self.assertRaises(ValueError):
                    OverrideRecord("exists", gate_codes, "reason", reason)

    def test_non_allowlisted_gate_is_never_waived(self):
        self.write_workspace(probe_decl(
            path_guard("../../outside.txt") + self.OVERRIDE))
        receipt = self.run_decl(["ready", "--reason", "a perfectly valid reason"])
        codes = [f.code for f in receipt.findings]
        self.assertIn("path-escape", codes)
        self.assertNotIn("override-invalid", codes)
        self.assertEqual(receipt.overridden, ())

    def test_wrong_type_gate_is_never_waived(self):
        self.write_workspace(probe_decl(path_guard("notes") + self.OVERRIDE))
        receipt = self.run_decl(["ready", "--reason", "a perfectly valid reason"])
        self.assertIn("path-wrong-type", [f.code for f in receipt.findings])
        self.assertEqual(receipt.overridden, ())

    def test_cli_surfaces_the_overridden_section(self):
        self.write_workspace(probe_decl(path_guard("notes/absent.md") + self.OVERRIDE))
        code, out, err = self.cli("transition", "probe", "ready",
                                  "--reason", "an audited exception")
        self.assertEqual(code, 0, out + err)
        self.assertIn("overridden:", out)
        self.assertIn("exists (path-missing) via reason: an audited exception", out)


class MalformedDeclarationTests(_Base):
    def test_unhashable_list_join_reports_a_located_error(self):
        decl = effect_decl(
            "append-row",
            '{ owner = { binding = "target" }, header = { literal = ["A"] }, '
            'key_columns = { literal = ["A"] }, row = { A = { literal = "1" } } }')
        self.write_workspace(decl + 'list_join = ["comma-space"]\n')
        errors = self.errors()
        self.assertTrue(any("unknown list_join policy" in m for m in errors),
                        errors)

    def test_unhashable_argument_name_reports_a_located_error(self):
        self.write_workspace(
            'version = 1\nname = "probe"\ndescription = "d"\n'
            'arguments = [ { name = ["bad"], type = "string", position = 1 } ]\n')
        errors = self.errors()
        self.assertTrue(any("invalid argument name" in m for m in errors),
                        errors)

    def test_empty_and_trailing_separators_are_non_waivable_path_invalid(self):
        (self.root / "files").mkdir(exist_ok=True)
        (self.root / "files" / "real.md").write_text("# Real\n", encoding="utf-8")
        override = override_table(arg="reason", min_length=8, codes=("path-missing",))
        for bad in ("files//real.md", "files/", "files/./real.md"):
            with self.subTest(bad=bad):
                self.write_workspace(probe_decl(path_guard(bad) + override))
                receipt = self.run_decl(("ready", "--reason", "valid override text"))
                self.assertFalse(receipt.ok)
                self.assertEqual([f.code for f in receipt.findings], ["path-invalid"])
                self.assertEqual(receipt.overridden, ())

    def test_absolute_record_source_path_is_non_waivable_path_escape(self):
        from otto.builtins import guard as builtin_guard
        from otto.declarations import RecordHandle
        fake = RecordHandle("target", None, "/etc/hosts", None)
        gates = builtin_guard(
            "path-exists",
            {"path": "hosts", "base": "record", "record": fake},
            "test#record",
            root=self.root,
        )
        self.assertEqual([g.code for g in gates], ["path-escape"])

if __name__ == "__main__":
    unittest.main()
