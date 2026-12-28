"""Workstream search uses authored documents, never a package allowlist."""
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest

from skills.empty_package import empty_package
from xml.etree import ElementTree as ET

from otto.cli import main
from otto.skills import SkillConfig
from otto.packs.guidance.workstreams import render_workstreams, search_workstreams


class WorkstreamTests(unittest.TestCase):
    def setUp(self):
        empty_package(self)
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.config = SkillConfig("demo-", Path("instructions"), Path(".generated/skills"))
        (self.root / "otto.toml").write_text(
            'version = 1\n[workspace]\nname = "demo"\nskill_namespace = "demo-"\n'
            '[paths]\nagent = "instructions"\n', encoding="utf-8")
        for role in ("designer", "editor"):
            self.write(f"roles/{role}.md", f"# {role.title()}\n"
                       "## Responsibility\nOwn assigned outcomes.\n"
                       "## Authority\nStay within the assignment.\n"
                       "## Responsibilities\nDeliver the assigned work.\n"
                       "## Handoff\nReport evidence and limits.\n")
        self.stream("roles/designer/visual-review.md", "Visual review",
                    "Review design choices.", packaged=False)
        self.stream("roles/designer/outline.md", "Outline",
                    "Outline a new direction.", when="When sketching a plan.",
                    procedure="Review is mentioned here only.")
        self.stream("roles/editor/review.md", "Review", "Review a draft.")
        self.stream("shared/workstreams/critique.md", "Critique & assess",
                    "Review options & evidence.", packaged=True)
        self.write("shared/reference.md", "# Review reference\n", description="Review reference.")

    def write(self, relative, body, description="A useful source.", packaged=False):
        path = self.root / self.config.source_root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        flag = "skill: true\n" if packaged else ""
        path.write_text(f"---\ndescription: {description}\n{flag}---\n\n{body}", encoding="utf-8")

    def stream(self, path, title, description, *, packaged=False,
               when="When an assessment is needed.", procedure="Follow the assignment carefully."):
        self.write(path, f"# {title}\n\n## When to use\n{when}\n"
                   "## Outcome\nAn evidence-based disposition.\n"
                   "## Inputs\nThe active assignment and evidence.\n"
                   f"## Procedure\n{procedure}\n"
                   "## Completion\nRecord the decision and limits.\n", description, packaged)

    def search(self, **kwargs):
        return search_workstreams(self.root, self.config, **kwargs)

    def test_inventory_and_no_role_ranking(self):
        self.assertEqual(len(self.search().workstreams), 4)
        result = self.search(query="ReViEw")
        self.assertEqual([x.id for x in result.workstreams],
                         ["review", "visual-review", "critique"])
        self.assertEqual([x.owner for x in result.workstreams],
                         ["editor", "designer", None])

    def test_role_scope_and_broadening(self):
        self.assertEqual([x.id for x in self.search(role="designer", query="review").workstreams],
                         ["visual-review", "critique"])
        result = self.search(role="designer", query="review", all_roles=True)
        self.assertEqual([x.scope for x in result.workstreams],
                         ["own-role", "shared", "other-role"])
        self.assertEqual([x.id for x in self.search(role="designer", include_shared=False).workstreams],
                         ["outline", "visual-review"])
        self.assertEqual([x.id for x in self.search(shared_only=True).workstreams], ["critique"])
        with self.assertRaisesRegex(ValueError, "unknown role"):
            self.search(role="nonexistent")

    def test_cross_field_terms_empty_and_when(self):
        self.assertEqual([x.id for x in self.search(query="visual choices").workstreams],
                         ["visual-review"])
        self.assertEqual([x.id for x in self.search(query="sketching").workstreams], ["outline"])
        self.assertFalse(self.search(query="review banana").workstreams)
        self.assertFalse(self.search(query="!!!").workstreams)
        self.assertEqual([x.id for x in self.search(query="review.md").workstreams], ["review"])

    def test_xml_and_json_parity_and_escaping(self):
        result = self.search(role="designer", all_roles=True, query="review")
        xml = ET.fromstring(render_workstreams(result, "xml"))
        data = json.loads(render_workstreams(result, "json"))
        self.assertEqual([child.tag for child in xml], ["own-role", "shared", "other-roles"])
        self.assertEqual([node.attrib["path"] for node in xml.iter("workstream")],
                         [entry["path"] for entry in data["workstreams"]])
        self.assertEqual(xml.find("shared/workstream/title").text, "Critique & assess")
        self.assertNotIn("Follow the assignment", render_workstreams(result, "xml"))
        self.assertEqual(ET.fromstring(render_workstreams(self.search(query="missing"), "xml")).tag,
                         "workstreams")

    def test_existing_guidance_layout(self):
        self.config = SkillConfig("demo-", Path("guidance"), Path(".generated/skills"))
        self.stream("workstreams/assess.md", "Assess", "Assess a proposal.")
        self.assertEqual(self.search().workstreams[0].path, "guidance/workstreams/assess.md")
        self.assertIsNone(self.search().workstreams[0].owner)

    def test_real_cli_and_no_writes(self):
        before = {p.relative_to(self.root): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = main(["--root", str(self.root), "workstreams", "--role", "designer",
                           "--all", "--search", "review", "--format", "xml"])
        self.assertEqual(status, 0, err.getvalue())
        self.assertEqual(len(list(ET.fromstring(out.getvalue()).iter("workstream"))), 3)
        after = {p.relative_to(self.root): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        self.assertEqual(before, after)
        self.assertFalse((self.root / ".generated").exists())

    def test_cli_unknown_role_and_empty_result(self):
        for role, expected in (("missing", 1), ("designer", 0)):
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                status = main(["--root", str(self.root), "workstreams", "--role", role,
                               "--search", "nonexistent", "--json"])
            self.assertEqual(status, expected)
            if expected:
                self.assertIn("unknown role", err.getvalue())
            else:
                self.assertEqual(json.loads(out.getvalue())["workstreams"], [])
