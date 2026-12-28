"""TP-5: selection boundaries on real loaded workspace declarations."""
from pathlib import Path
import tempfile
import unittest

from otto.config import load_workspace
from otto.records import load_records
from otto.templates import BasePack, PACKAGE_ROOT, check_pack_shape, pack_shape
from otto.checks import Context


BASE = '''version = 1
[workspace]
name = "example"
skill_namespace = "example-"
'''
COMPACT = '''
[kinds.project]
name = "briefs"
folder = "items"
'''
LEGACY = '''
[paths]
items = "items"
pack_templates = "local-pack"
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
TASK_PATH = "items/sample/tasks.md"
PLAN_PATH = "items/sample/plan.md"
BLANK_ROW = "| | | | | | |"
FIRST = "| A-1 Observe | Team | — | Draft | Inspect | [ ] |"
SECOND = "| A-2 Publish | Team | A-1 | Note | Read | [x] [proof](inputs.md) |"
INVALID = ("| A-1 Observe | Team | — | Draft | Inspect | [ ] |\n"
           "| A-1 Again | Team | A-9 | Draft | Inspect | [x] no link |")


class StarterTaskContractTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.write("otto.toml", BASE + COMPACT)
        for name in ("plan.md", "inputs.md", "tasks.md"):
            self.write("items/sample/" + name, self.asset(name))

    def asset(self, name):
        text = (PACKAGE_ROOT / "templates" / "project" / name).read_text(encoding="utf-8")
        if name == "tasks.md":  # a historical pack, which still commits its status
            text = text.replace(
                "| Focused proof |\n| --- | --- | --- | --- | --- |\n| | | | | |",
                "| Focused proof | Progress |\n| --- | --- | --- | --- | --- | --- |\n" + BLANK_ROW)
        return text

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def tasks(self, rows):
        self.write(TASK_PATH, self.asset("tasks.md").replace(BLANK_ROW, rows))

    def check(self, **kwargs):
        workspace = load_workspace(self.root)
        return check_pack_shape(workspace, load_records(workspace), **kwargs)

    def test_starter_blank_and_valid_rows_pass_without_base_or_template_field(self):
        self.assertEqual(self.check(), [])
        self.tasks(FIRST + "\n" + SECOND)
        self.assertEqual(pack_shape(Context(self.root)), [])

    def test_starter_rules_run_in_a_snapshot_and_against_existing_history(self):
        self.tasks(INVALID)
        found = pack_shape(Context(self.root))
        self.assertEqual(len(found), 3)
        for needle in ("duplicate task ID", "Depends on names no existing task", "must link to evidence"):
            self.assertTrue(any(needle in error for error in found), found)
        workspace = load_workspace(self.root)
        record = load_records(workspace).records[0]
        self.assertEqual(self.check(base_packs={
            record.ref: BasePack(PLAN_PATH, self.asset("plan.md")),
        }), found)

    def test_starter_missing_tasks_file_is_checked_without_base(self):
        (self.root / TASK_PATH).unlink()
        self.assertEqual(self.check(), [
            f"{PLAN_PATH}:1: common pack: missing required document tasks.md",
        ])

    def test_legacy_dev_style_pack_does_not_inherit_starter_checks(self):
        self.write("otto.toml", BASE + LEGACY)
        for name in ("plan.md", "inputs.md", "tasks.md"):
            self.write("local-pack/" + name, self.asset(name))
        self.tasks(INVALID.replace("[x] no link", "Release 18"))
        self.assertEqual(self.check(), [])
        # Existing shape checks still apply to explicit and new legacy packs,
        # but their duplicate IDs, prose dependencies and status are not new errors.
        self.assertEqual(self.check(base_packs={}), [])
        self.write(PLAN_PATH, self.asset("plan.md").replace(
            "# Project name\n", "# Project name\n\n**Template:** standard\n", 1))
        self.assertEqual(self.check(), [])
        (self.root / TASK_PATH).unlink()
        self.assertEqual(self.check(), [
            f"{PLAN_PATH}:1: common pack: missing required document tasks.md",
        ])

    def test_legacy_default_common_pack_is_not_newly_flagged(self):
        self.write("otto.toml", BASE + LEGACY.replace('pack_templates = "local-pack"\n', ''))
        self.tasks(INVALID)
        self.assertEqual(self.check(), [])
        # Only a new pack may not commit the status column; its rows stay unflagged.
        (error,) = self.check(base_packs={})
        self.assertIn("new Progress column", error)

    def test_compact_workspace_with_its_own_pack_shape_keeps_legacy_rules(self):
        self.write("otto.toml", BASE + '\n[paths]\npack_templates = "local-pack"\n' + COMPACT)
        for name in ("plan.md", "inputs.md", "tasks.md"):
            self.write("local-pack/" + name, self.asset(name))
        self.tasks(INVALID)
        self.assertEqual(self.check(base_packs={}), [])
