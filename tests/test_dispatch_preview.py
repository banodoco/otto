"""Provider-free preview from a disposable workspace with custom pack paths."""
from contextlib import chdir, redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from otto.delivery import RESOURCES
from otto.dispatch_preview import main


DECLARATION = """version = 1
[workspace]
name = "sample"
skill_namespace = "sample-"
[kinds.project]
name = "projects"
folder = "work"
"""
HEAD = """# Record

## Relationships

| Relation | Target | Role |
|---|---|---|
"""
TASKS = """| Task / outcome | Route | Depends on | Scope | Focused proof | Progress |
|---|---|---|---|---|---|
| A One | X | — | data | count | [x] [proof](report.md) |
| B Two | S | A, task:other/T, owner review | docs | inspect | [ ] |
"""


class DispatchPreviewTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(chdir(self.root))
        for folder in ("work/demo", "releases/one/briefs"):
            Path(folder).mkdir(parents=True)
        Path("otto.toml").write_text(DECLARATION + (RESOURCES / "declarations.toml").read_text())
        Path("work/demo/plan.md").write_text("# Demo\n")
        self.tasks = Path("work/demo/tasks.md")
        self.tasks.write_text(TASKS)
        Path("releases/one/briefs/build.md").write_text(HEAD + "| includes-project | project:demo | included |\n")
        Path("releases/one.md").write_text(HEAD + "| has-lane | lane:build | delivery |\n")

    def run_preview(self, *args):
        with redirect_stdout(StringIO()) as out:
            main(args)
        return json.loads(out.getvalue())

    def refused(self, message, *args):
        with redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err:
            with self.assertRaises(SystemExit) as exc:
                main(args)
        self.assertEqual(exc.exception.code, 2)
        self.assertIn(message, err.getvalue())
        self.assertEqual(out.getvalue(), "")

    def test_project_and_lane_share_authored_rows_without_effects(self):
        before = {p: p.read_bytes() for p in Path(".").rglob("*") if p.is_file()}
        direct = self.run_preview("--project", "project:demo")
        lane = self.run_preview("--lane", "lane:build")
        self.assertEqual(lane["release"], "release:one")
        self.assertEqual(lane["tasks"], direct["tasks"])
        first, second = direct["tasks"]
        self.assertEqual((first["scope"], first["progress"]), ("data", "[x] [proof](report.md)"))
        self.assertIn("checked progress requires verified closure", first["annotations"])
        self.assertEqual(second["task"], "task:demo/B")
        self.assertEqual(second["source"], "work/demo/tasks.md:4")
        self.assertEqual((second["route"], second["proof"]), ("S", "inspect"))
        self.assertCountEqual(second["dependencies"], ["task:demo/A", "task:other/T"])
        self.assertIn("unresolved dependency", second["annotations"][0])
        self.assertIn("owner review", second["depends_on"])
        self.assertNotIn("ready", second)
        self.assertEqual(before, {p: p.read_bytes() for p in Path(".").rglob("*") if p.is_file()})

    def test_missing_and_ambiguous_scopes(self):
        self.refused("unknown project", "--project", "project:nope")
        self.refused("not found", "--lane", "lane:nope")
        self.refused("--release requires --lane", "--project", "project:demo", "--release", "release:one")
        Path("releases/two.md").write_text(Path("releases/one.md").read_text())
        self.refused("ambiguous release", "--lane", "lane:build")
        lane = self.run_preview("--lane", "releases/one/briefs/build.md", "--release", "release:two")
        self.assertEqual(lane["release"], "release:two")

    def test_multiple_projects_keep_local_names_and_atomic_output(self):
        Path("work/extra").mkdir()
        Path("work/extra/plan.md").write_text("# Extra\n")
        with Path("releases/one/briefs/build.md").open("a") as brief:
            brief.write("| includes-project | project:extra | included |\n")
        self.refused("missing task file", "--lane", "lane:build")
        Path("work/extra/tasks.md").write_text(TASKS)
        tasks = self.run_preview("--lane", "lane:build")["tasks"]
        self.assertEqual(len(tasks), 4)
        self.assertIn("task:extra/A", next(t["dependencies"] for t in tasks if t["task"] == "task:extra/B"))

    def test_invalid_or_aliased_pack_fails_without_partial_output(self):
        self.tasks.write_text(TASKS.replace("A, task:", "Missing, task:"))
        self.refused("no existing task", "--project", "project:demo")
        self.tasks.rename("unrelated.md")
        self.refused("missing task file", "--project", "project:demo")
        self.tasks.symlink_to("../../unrelated.md")
        self.refused("inside its project pack", "--lane", "lane:build")

    def test_guide_needs_no_workspace(self):
        with chdir("releases"), redirect_stdout(StringIO()) as out:
            main(["--guide"])
        self.assertEqual(out.getvalue(), (RESOURCES / "dispatch.md").read_text(encoding="utf-8"))
