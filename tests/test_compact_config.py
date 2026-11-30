"""TP-1: compact vocabulary through the existing record and pipeline APIs."""
from contextlib import redirect_stderr, redirect_stdout
import io
from pathlib import Path
import shutil
import tempfile
import tomllib
import unittest

from otto.cli import main
from otto.config import load_skill_config, load_workspace
from otto.ids import IdPolicy, LocatedError, RecordRef, SourceLocation
from otto.pipelines import load_pipelines, show_pipeline, traverse
from otto.records import load_records
from otto.relationships import RelationshipIndex, RelationshipSchema


FIXTURES = Path(__file__).parent / "fixtures"
BASE = '''version = 1
[workspace]
name = "example"
skill_namespace = "example-"
'''
FOLDER = '''
[kinds.project]
name = "briefs"
folder = "briefs"
'''


class CompactWorkspaceTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / "workspace"
        shutil.copytree(FIXTURES / "compact", self.root)

    def invoke(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            status = main(["--root", str(self.root), *args])
        return status, out.getvalue(), err.getvalue()

    def test_briefs_load_with_default_reader_and_filename_or_folder_ids(self):
        workspace = load_workspace(self.root)
        kinds = {kind.name: kind for kind in workspace.record_kinds}
        self.assertEqual(kinds["project"].label, "briefs")
        self.assertEqual(kinds["project"].reader, "headers")
        self.assertTrue(kinds["project"].pack)
        self.assertFalse(kinds["idea"].pack)
        self.assertEqual(workspace.paths[kinds["project"].root], self.root / "briefs")
        self.assertEqual(workspace.ids["project"], IdPolicy("slug", "parent"))
        self.assertEqual(workspace.ids["idea"], IdPolicy("slug", "stem"))
        self.assertEqual(workspace.sources["project"], ("briefs/launch-note/plan.md",))
        self.assertIsNone(workspace.config.adapters)
        records = {record.ref: record for record in load_records(workspace).records}
        self.assertEqual(set(records), {RecordRef("direction", "vision"),
                                       RecordRef("project", "launch-note"),
                                       RecordRef("idea", "first-example")})
        project = records[RecordRef("project", "launch-note")]
        self.assertEqual((project.title, project.status), ("Launch note", "active"))
        self.assertEqual(project.fields["Owner"], "Example team")
        self.assertEqual(project.status_location, SourceLocation("briefs/launch-note/plan.md", 3))
        self.assertEqual(load_skill_config(self.root), workspace.skill_config)

    def test_one_project_traverses_two_named_pipelines_without_python_adapter(self):
        self.assertEqual(list(self.root.rglob("*.py")), [])
        workspace = load_workspace(self.root)
        schema = RelationshipSchema.from_workspace(workspace)
        index = RelationshipIndex.from_batch(load_records(workspace), schema=schema)
        pipelines = load_pipelines(workspace, schema=schema)
        project = RecordRef("project", "launch-note")
        self.assertEqual(traverse(pipelines["editorial"], index, project)[0].refs,
                         (RecordRef("direction", "vision"), project))
        self.assertEqual(traverse(pipelines["pitching"], index, project)[0].refs,
                         (RecordRef("idea", "first-example"), project))
        self.assertEqual(self.invoke("pipeline", "list"), (0, "editorial\npitching\n", ""))
        expected = {
            "editorial": "direction=direction:vision -> brief=project:launch-note (serves, primary)\n",
            "pitching": "pitch=idea:first-example -> commission=project:launch-note (routes-to, primary)\n",
        }
        for name, text in expected.items():
            with self.subTest(pipeline=name):
                self.assertEqual(self.invoke("pipeline", "show", name, str(project)), (0, text, ""))
        # Workspace vocabulary is presentation, not a second graph identity.
        path = self.root / "otto.toml"
        path.write_text(path.read_text().replace('name = "briefs"', 'name = "assignments"'))
        self.assertEqual(show_pipeline(load_workspace(self.root), "pitching", str(project)),
                         expected["pitching"])

    def test_all_existing_version_one_fixtures_load_unchanged(self):
        for name in ("blank", "dev", "marketing"):
            with self.subTest(fixture=name), tempfile.TemporaryDirectory() as folder:
                root = Path(folder).resolve() / name
                shutil.copytree(FIXTURES / name, root, ignore=shutil.ignore_patterns("__pycache__"))
                originals = {path.relative_to(root): path.read_bytes()
                             for path in root.rglob("*") if path.is_file()}
                data = tomllib.loads(originals[Path("otto.toml")].decode())
                if name == "dev":
                    # Dev is a declaration specimen. Materialize its declared
                    # roots/exports, just as its existing compatibility tests do.
                    for kind in data["record_kinds"]:
                        (root / data["paths"][kind["root"]]).mkdir(parents=True, exist_ok=True)
                    (root / data["paths"]["pack_templates"]).mkdir(parents=True)
                    module = root / data["adapters"]["module"]
                    module.parent.mkdir(parents=True)
                    module.write_text(
                        "from otto.records import RecordBatch\n"
                        f"def {data['adapters']['records']}(workspace): return RecordBatch()\n"
                        f"def {data['checks']['register']}(workspace): return ()\n"
                        f"def {data['views']['register']}(workspace): return ((), [])\n")
                workspace = load_workspace(root)
                self.assertEqual(workspace.name, data["workspace"]["name"])
                self.assertEqual(
                    [(k.name, k.root, k.files, k.reader, k.pack) for k in workspace.record_kinds],
                    [(k["name"], k["root"], tuple(k["files"]), k["reader"], k.get("pack", False))
                     for k in data.get("record_kinds", [])])
                self.assertEqual(dict(workspace.ids), {
                    key: IdPolicy(value["policy"], value["source"], value.get("pattern"))
                    for key, value in data.get("ids", {}).items()})
                batch = load_records(workspace)
                if name == "marketing":
                    refs = {record.ref for record in batch.records}
                    self.assertIn(RecordRef("project", "launch-note"), refs)
                    self.assertIn(RecordRef("goal", "clear-example"), refs)
                    self.assertIn("project:launch-note", show_pipeline(workspace, "intake", "launch-note"))
                for path, content in originals.items():
                    self.assertEqual((root / path).read_bytes(), content)
                    self.assertEqual((FIXTURES / name / path).read_bytes(), content)


class CompactKindConfigTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        (self.root / "briefs").mkdir()

    def write(self, path, text):
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        return target

    def load(self, text=BASE + FOLDER):
        self.write("otto.toml", text)
        return load_workspace(self.root)

    def refuse(self, text, needle, message):
        with self.assertRaises(LocatedError) as raised:
            self.load(text)
        line = next(i for i, value in enumerate(text.splitlines(), 1) if needle in value)
        self.assertEqual(raised.exception.source, SourceLocation("otto.toml", line))
        self.assertEqual(raised.exception.message, message)

    def test_explicit_identity_policy_and_source_override_defaults(self):
        self.write("briefs/01-launch/plan.md", "# Launch\n")
        workspace = self.load(BASE + FOLDER + 'id = {policy = "NN-slug"}\n')
        self.assertEqual(workspace.ids["project"], IdPolicy("NN-slug", "parent"))
        self.assertEqual(load_records(workspace).records[0].ref, RecordRef("project", "01"))
        text = BASE + '''
[kinds.project]
name = "briefs"
files = ["briefs/*/plan.md"]
pack = true
id = {policy = "NN-slug", source = "parent"}
'''
        self.assertEqual(load_records(self.load(text)).records[0].ref, RecordRef("project", "01"))
        self.write("briefs/UPPER.md", "# Upper\n")
        text = BASE + '''
[kinds.note]
name = "notes"
files = ["briefs/*.md"]
id = {policy = "regex", pattern = "[A-Z]+"}
'''
        self.assertEqual(load_records(self.load(text)).records[0].ref, RecordRef("note", "UPPER"))

    def test_explicit_frontmatter_reader_and_pack_override(self):
        self.write("briefs/alpha/plan.md", "---\nstatus: queued\n---\n# Alpha\n")
        workspace = self.load(BASE + FOLDER + 'reader = "frontmatter"\npack = false\n')
        self.assertFalse(workspace.record_kinds[0].pack)
        record = load_records(workspace).records[0]
        self.assertEqual(record.ref, RecordRef("project", "alpha"))
        self.assertEqual(record.status_location, SourceLocation("briefs/alpha/plan.md", 2))

    def test_adapter_reader_still_requires_registration_and_uses_adapter_ids(self):
        text = BASE + FOLDER + 'reader = "adapter"\n'
        self.refuse(text, "version =", "adapter record kinds require adapters.module and adapters.records")
        self.write("reader.py", "from otto.records import RecordBatch\n"
                               "def records(workspace): return RecordBatch()\n")
        workspace = self.load(text + '[adapters]\nmodule = "reader.py"\nrecords = "records"\n')
        self.assertEqual(workspace.ids["project"], IdPolicy("slug", "adapter"))
        self.assertEqual(load_records(workspace).records, ())

    def test_sources_are_sorted_deduplicated_and_immutable(self):
        self.write("briefs/zeta.md", "# Zeta\n")
        self.write("briefs/alpha.md", "# Alpha\n")
        text = BASE + '[kinds.note]\nname = "notes"\nfiles = ["briefs/*.md", "briefs/alpha.md"]\n'
        workspace = self.load(text)
        self.assertEqual(workspace.sources["note"], ("briefs/alpha.md", "briefs/zeta.md"))
        with self.assertRaises(TypeError):
            workspace.ids["note"] = IdPolicy("slug", "parent")
        self.assertEqual((self.root / "otto.toml").read_text(), text)

    def test_no_implicit_relations_or_pipelines(self):
        self.write("briefs/alpha/plan.md", "# Alpha\n## Relationships\n"
                   "| Relation | Target | Role |\n| --- | --- | --- |\n"
                   "| serves | project:alpha | primary |\n")
        workspace = self.load()
        self.assertEqual(workspace.relation_kinds, ())
        self.assertEqual(dict(load_pipelines(workspace)), {})
        with self.assertRaisesRegex(ValueError, "unknown relationship kind: 'serves'"):
            RelationshipIndex.from_batch(load_records(workspace),
                                         schema=RelationshipSchema.from_workspace(workspace))

    def test_kind_names_do_not_override_reserved_paths(self):
        text = (BASE + FOLDER).replace("[kinds.project]", "[kinds.agent]")
        workspace = self.load(text)
        self.assertEqual(workspace.paths["agent"], self.root / "agent")
        self.assertEqual(workspace.paths[workspace.record_kinds[0].root], self.root / "briefs")
        text += '[paths]\n"kinds.agent" = "briefs"\n'
        self.refuse(text, '"kinds.agent" =', "path 'kinds.agent' is reserved for compact kind agent")

    def test_compact_and_legacy_declarations_cannot_define_two_sources_of_truth(self):
        for key, declaration in (("record_kinds", "record_kinds = []\n"),
                                 ("ids", "ids = {}\n")):
            text = declaration + BASE + FOLDER
            self.refuse(text, declaration.strip(), f"kinds cannot be combined with {key}")

    def test_closed_kind_shape_and_names(self):
        self.refuse(BASE + 'kinds = []\n', 'kinds =', "unknown key 'kinds' in workspace")
        self.refuse('kinds = []\n' + BASE, 'kinds =', "kinds must be a table")
        cases = (
            ('[kinds.project]', '[kinds.Project]', '[kinds.Project]',
             "invalid record kind name 'Project'; expected lowercase kebab-case"),
            ('name = "briefs"\n', '', '[kinds.project]', "missing required key 'name' in kinds.project"),
            ('name = "briefs"', 'name = 1', 'name = 1', "kinds.project.name must be a string"),
            ('name = "briefs"', 'name = ""', 'name = ""', "kinds.project.name must be a nonempty string"),
            ('name = "briefs"', 'name = " briefs "', 'name = " briefs "',
             "kinds.project.name must be a trimmed single-line name"),
            ('folder = "briefs"\n', '', '[kinds.project]',
             "kind project requires exactly one of folder or files"),
            ('folder = "briefs"', 'folder = "briefs"\nfiles = ["*.md"]', 'files =',
             "kind project requires exactly one of folder or files"),
            ('folder = "briefs"', 'folders = "briefs"', 'folders =',
             "unknown key 'folders' in kinds.project"),
        )
        for old, new, needle, message in cases:
            with self.subTest(message=message):
                self.refuse((BASE + FOLDER).replace(old, new), needle, message)

    def test_reader_identity_and_file_refusals_use_authored_locations(self):
        cases = (
            ('reader = "missing"', 'reader =', "unknown reader 'missing'; expected headers, frontmatter or adapter"),
            ('pack = 1', 'pack =', "kinds.project.pack must be a boolean"),
            ('id = false', 'id =', "kinds.project.id must be a table"),
            ('id = {polciy = "slug"}', 'id =', "unknown key 'polciy' in kinds.project.id"),
            ('id = {policy = "missing"}', 'id =', "unknown ID policy 'missing'"),
            ('id = {source = "adapter"}', 'id =', "ID source 'adapter' is incompatible with reader 'headers'"),
            ('id = {policy = "regex"}', 'id =', "missing required key 'pattern' in kinds.project.id"),
        )
        for extra, needle, message in cases:
            with self.subTest(extra=extra):
                self.refuse(BASE + FOLDER + extra + "\n", needle, message)
        text = BASE + '[kinds.note]\nname = "notes"\nfiles = [\n"briefs/*.md",\n"../outside.md",\n]\n'
        self.refuse(text, '"../outside.md"',
                    "invalid source pattern '../outside.md': parent components are not allowed")
        self.refuse(text.replace('files = [\n"briefs/*.md",\n"../outside.md",\n]', 'files = []'),
                    'files =', "record kind note requires at least one source pattern")

    def test_folder_refusals_and_normalized_source_map_keep_authored_lines(self):
        for folder, reason in (("missing", "must name a directory"),
                               ("../outside", "must resolve inside the workspace root")):
            text = (BASE + FOLDER).replace('folder = "briefs"', f'folder = "{folder}"')
            self.refuse(text, 'folder =', f"kinds.project.folder {reason}")
        text = BASE + FOLDER + 'id.source = "parent"\n'
        workspace = self.load(text)
        line = text.splitlines().index('id.source = "parent"') + 1
        self.assertEqual(workspace.source_map.location(("ids", "project", "source")),
                         SourceLocation("otto.toml", line))

    def test_compact_sources_cannot_escape_through_symlinks(self):
        with tempfile.TemporaryDirectory() as folder:
            outside = Path(folder).resolve()
            (outside / "plan.md").write_text("# Outside\n")
            alias = self.root / "briefs/escape"
            try:
                alias.symlink_to(outside, target_is_directory=True)
            except (OSError, NotImplementedError):
                self.skipTest("symlinks unavailable on this host")
            self.refuse(BASE + FOLDER, 'folder =',
                        "kinds.project.folder must resolve inside the workspace root")
            text = BASE + '[kinds.note]\nname = "notes"\nfiles = ["briefs/*/plan.md"]\n'
            self.refuse(text, 'files =', "kinds.note.files must resolve inside the workspace root")


if __name__ == "__main__":
    unittest.main()
