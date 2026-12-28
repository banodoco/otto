"""Delivery navigation follows declared membership and owns only marked regions."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
import subprocess
import tempfile
import unittest

from otto import cli
from otto.config import load_workspace
from otto.packs.delivery.delivery import delivery_setup
from otto.templates import create_project


LINKS = "<!-- block:delivery-links:start -->\n<!-- block:delivery-links:end -->\n"
RELATIONS = "## Relationships\n\n| Relation | Target | Role |\n| --- | --- | --- |\n"


class DeliveryNavigationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / "studio"
        self.command("new", self.root, "--template", "software")

    def command(self, *args, status=0):
        output = StringIO()
        with redirect_stdout(output), redirect_stderr(output):
            code = cli.main(list(map(str, args)))
        self.assertEqual(code, status, output.getvalue())
        return output.getvalue()

    def generate(self, status=0):
        return self.command("--root", self.root, "views", "generate", status=status)

    def check(self, status=0):
        return self.command("--root", self.root, "check", status=status)

    def block(self, path, name="delivery-links"):
        text = (self.root / path).read_text()
        start, end = (f"<!-- block:{name}:{edge} -->" for edge in ("start", "end"))
        self.assertEqual(text.count(start), 1, path)
        self.assertEqual(text.count(end), 1, path)
        body, marker, _ = text.split(start)[1].partition(end)
        self.assertTrue(marker, path)
        self.assertIn("<!-- Generated view:", body)
        return body

    def test_new_software_has_settled_indexes_without_records(self):
        self.check()
        for path in ("strategy.md", "releases/README.md"):
            self.block(path, "delivery-map")
        self.block("projects/README.md", "delivery-projects")
        self.assertEqual(self.generate(), "")
        other = self.root.parent / "other"
        self.command("new", other, "--template", "projects")
        self.assertNotIn("block:delivery-", (other / "projects/README.md").read_text())
        self.assertFalse((other / "releases/README.md").exists())

    def test_continuing_lane_membership_changes_refresh_links_in_both_directions(self):
        releases = self.root / "releases"
        lane = releases / "archive/briefs/continuing.md"
        lane.parent.mkdir(parents=True)
        for slug, status in (("archive", "done"), ("current", "active")):
            (releases / f"{slug}.md").write_text(
                f"# {slug}\n\n**Status:** {status}\n\n" + RELATIONS
                + "| has-lane | lane:continuing | delivery |\n\n## Navigation\n\n" + LINKS)
        lane.write_text("# Continuing\n\n**Status:** active\n\n" + RELATIONS
                        + "| includes-project | project:first | included |\n\n## Navigation\n\n"
                        + LINKS + "\n## Notes\n\nKeep this decision.\n")
        for slug in ("first", "second"):
            plan = create_project(load_workspace(self.root), slug) / "plan.md"
            self.assertIn(LINKS, plan.read_text())

        self.generate()
        self.check()
        self.assertIn("](archive/briefs/continuing.md)", self.block("releases/current.md"))
        self.assertIn("](../../../projects/first/plan.md)", self.block(lane))
        self.assertIn("](../../../strategy.md)", self.block(lane))
        first = self.block("projects/first/plan.md")
        for path in ("archive.md", "current.md", "archive/briefs/continuing.md"):
            self.assertIn(f"](../../releases/{path})", first)
        self.assertIn("](../../strategy.md)", first)
        self.assertNotIn("continuing.md", self.block("projects/second/plan.md"))
        self.assertIn("](releases/archive/briefs/continuing.md)",
                      self.block("strategy.md", "delivery-map"))

        lane.write_text(lane.read_text().replace("project:first | included", "project:second | included"))
        stale = self.check(status=1)
        self.assertIn("generated-views", stale)
        self.assertIn("strategy.md", stale)
        self.generate()
        self.check()
        self.assertNotIn("continuing.md", self.block("projects/first/plan.md"))
        self.assertIn("](../../releases/archive/briefs/continuing.md)",
                      self.block("projects/second/plan.md"))
        self.assertIn("](../../../projects/second/plan.md)", self.block(lane))
        self.assertNotIn("first/plan.md", self.block(lane))
        self.assertTrue(lane.read_text().endswith("## Notes\n\nKeep this decision.\n"))
        self.assertEqual(self.generate(), "")

    def test_unassigned_project_and_lane_free_draft_preserve_authored_files(self):
        release = self.root / "releases/draft.md"
        release.write_text("# Next release\n\n**Status:** draft\n\n## Notes\n\n"
                           "Example only.\n\n~~~markdown\n" + LINKS + "~~~~\n")
        plan = create_project(load_workspace(self.root), "backlog",
                              title="Budget [x](bad.md) <b>text</b>") / "plan.md"
        strategy = self.root / "strategy.md"
        strategy.write_text("# Authored strategy\n\nKeep this paragraph.\n\n" + strategy.read_text())
        plan.write_text(plan.read_text().replace(LINKS, ""))
        before = {path: path.read_bytes() for path in (release, plan)}
        self.generate()
        self.assertIn("](draft.md)", self.block("releases/README.md", "delivery-map"))
        projects = self.block("projects/README.md", "delivery-projects")
        self.assertIn("](backlog/plan.md)", projects)
        self.assertIn("Budget", projects)
        self.assertNotIn("[x](bad.md)", projects)
        self.assertNotIn("<b>", projects)
        self.assertIn("Keep this paragraph.", strategy.read_text())
        for path, content in before.items():
            self.assertEqual(path.read_bytes(), content, path)

    def test_new_project_is_visible_and_removing_strategy_cannot_silence_checks(self):
        message = self.command("--root", self.root, "new", "project", "unassigned")
        self.assertIn("Created project", message)
        self.check()
        self.assertEqual(self.generate(), "")
        self.assertIn("](projects/unassigned/plan.md)", self.block("strategy.md", "delivery-map"))
        strategy = self.root / "strategy.md"
        strategy.write_text("# Strategy\n")
        self.assertIn("strategy.md", self.generate(status=1))
        self.assertEqual(strategy.read_text(), "# Strategy\n")

    def test_create_preview_is_exact_after_sync_and_refuses_authored_drift(self):
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        create_project(load_workspace(self.root), "engine")
        self.generate()
        options = dict(release="first", lane="runtime", projects=("engine",),
                       owner="README.md", intake="agent/triage.md", candidate=True,
                       create_records=True, software_release=True)

        def preview():
            return delivery_setup(self.root, self.root, **options)

        proposed = preview()
        self.assertFalse(proposed["refusals"])
        self.assertFalse((self.root / "releases/first.md").exists())
        result = delivery_setup(self.root, self.root, preview_id=proposed["preview_id"], **options)
        self.assertEqual(result["status"], "applied")
        self.generate()
        self.check()
        self.assertIn("](first/briefs/runtime.md)", self.block("releases/first.md"))
        self.assertIn("](../../../projects/engine/plan.md)",
                      self.block("releases/first/briefs/runtime.md"))
        repeat = preview()
        self.assertEqual([e["state"] for e in repeat["effects"]], ["unchanged", "unchanged"])
        self.assertEqual(delivery_setup(self.root, self.root,
                                        preview_id=repeat["preview_id"], **options)["status"], "no-op")
        master = self.root / "releases/first.md"
        master.write_text(master.read_text() + "\nOwner records a new decision.\n")
        with self.assertRaisesRegex(ValueError, "conflicting delivery destination"):
            preview()

    def test_unpaired_marker_is_rejected_without_claiming_the_rest_of_the_page(self):
        strategy = self.root / "strategy.md"
        malformed = strategy.read_text().replace("<!-- block:delivery-map:end -->", "")
        strategy.write_text(malformed + "\n## Owner decisions\n\nRetain this note.\n")
        before = strategy.read_bytes()
        self.assertIn("strategy.md", self.generate(status=1))
        self.assertEqual(strategy.read_bytes(), before)
