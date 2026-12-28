"""Generated role navigation uses the same authored inventory as discovery."""
import tempfile
import unittest

from skills.empty_package import empty_package
from pathlib import Path

from otto.config import load_workspace
from otto.skills import SkillConfig
from otto.views import check_registered, load_views, sync, workstream_index_views
from otto.packs.guidance.workstreams import search_workstreams

ROLE = """---
description: Own an assigned outcome.
---

# {title}

## Responsibility

Own an assigned outcome.

## Authority

Stay within existing authority.

## Responsibilities

Deliver the assigned work.

## Handoff

Report evidence and limits.

## Workstreams

<!-- workstreams:start -->
<!-- workstreams:end -->

Authored prose between the regions.

## Shared workstreams

<!-- shared-workstreams:start -->
<!-- shared-workstreams:end -->

Authored final paragraph.
"""

STREAM = """---
description: Perform an independently useful procedure.
{flag}---

# {title}

## When to use

When an approved task arrives.

## Outcome

An independently checkable outcome.

## Inputs

The assignment and source evidence.

## Procedure

Follow the assignment and preserve its proof.

## Completion

Report exact evidence and limits.
"""

CATALOG = """---
description: Navigate the authored agent documents.
---

# Documents

<!-- shared-workstreams:start -->
<!-- shared-workstreams:end -->
"""


class WorkstreamIndexTests(unittest.TestCase):
    def setUp(self):
        empty_package(self)
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.config = SkillConfig("demo-", Path("instructions"), Path(".generated/skills"))
        (self.root / "otto.toml").write_text(
            'version = 1\n[workspace]\nname = "demo"\nskill_namespace = "demo-"\n'
            '[paths]\nagent = "instructions"\n', encoding="utf-8")

    def write(self, name, body):
        path = self.root / self.config.source_root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")
        return path

    def stream(self, name, title, *, packaged=False):
        return self.write(name, STREAM.format(
            title=title, flag="skill: true\n" if packaged else ""))

    def fixture(self):
        self.write("README.md", CATALOG)
        for role in ("designer", "editor"):
            self.write(f"roles/{role}.md", ROLE.format(title=role.title()))
        self.stream("roles/designer/one.md", "One")
        self.stream("roles/editor/two.md", "Two", packaged=True)
        self.stream("shared/workstreams/shared.md", "Shared [reference]")
        self.write("shared/workstreams/shared/rubric.md", CATALOG.replace(
            "<!-- shared-workstreams:start -->\n<!-- shared-workstreams:end -->", "Supporting criteria."))
        self.write("shared/environments/host.md", CATALOG.replace(
            "<!-- shared-workstreams:start -->\n<!-- shared-workstreams:end -->", "Tool mechanics."))

    def test_generic_cli_registry_and_search_have_same_authored_inventory(self):
        self.fixture()
        workspace = load_workspace(self.root)
        views, errors = load_views(workspace)
        self.assertEqual(errors, [])
        self.assertEqual(len(views), 5)
        self.assertEqual(set(sync(self.root, views)), {
            "instructions/README.md", "instructions/roles/designer.md", "instructions/roles/editor.md"})
        self.assertEqual(sync(self.root, views), [])
        self.assertEqual(check_registered(workspace, views, errors), [])
        designer = (self.root / "instructions/roles/designer.md").read_text()
        editor = (self.root / "instructions/roles/editor.md").read_text()
        self.assertIn("[One](designer/one.md) — Perform an independently useful procedure.", designer)
        self.assertIn("[Two](editor/two.md) — Perform an independently useful procedure.", editor)
        self.assertNotIn("[Two]", designer)
        self.assertNotIn("[One]", editor)
        for body in (designer, editor):
            self.assertIn(r"[Shared \[reference\]](../shared/workstreams/shared.md)", body)
            self.assertNotIn("rubric.md", body)
            self.assertNotIn("host.md", body)
            self.assertIn("Authored prose between the regions.", body)
            self.assertIn("Authored final paragraph.", body)
        found = search_workstreams(self.root, self.config, role="designer")
        self.assertEqual([item.id for item in found.workstreams], ["one", "shared"])

    def test_new_role_needs_no_registry_edit_and_removal_updates_navigation(self):
        self.fixture()
        declared, errors = workstream_index_views(self.root, self.config)
        self.assertEqual(errors, [])
        sync(self.root, declared)
        role = self.write("roles/producer.md", ROLE.format(title="Producer"))
        stream = self.stream("roles/producer/create.md", "Create")
        declared, errors = workstream_index_views(self.root, self.config)
        self.assertEqual(errors, [])
        self.assertEqual(len(declared), 7)
        self.assertEqual(sync(self.root, declared), ["instructions/roles/producer.md"])
        self.assertIn("[Create](producer/create.md)", role.read_text())
        stream.unlink()
        self.assertEqual(sync(self.root, declared), ["instructions/roles/producer.md"])
        self.assertNotIn("[Create]", role.read_text())
        role.unlink()
        self.assertEqual(len(workstream_index_views(self.root, self.config)[0]), 5)

    def test_bad_marker_fails_preflight_even_for_new_role(self):
        self.fixture()
        bad = self.write("roles/producer.md", ROLE.format(title="Producer").replace(
            "<!-- workstreams:end -->", ""))
        before = {p: p.read_bytes() for p in self.root.rglob("*.md")}
        _, errors = load_views(load_workspace(self.root))
        self.assertTrue(any("producer.md" in error and "exactly one ordered" in error
                            for error in errors), errors)
        self.assertEqual({p: p.read_bytes() for p in before}, before)
        bad.unlink()
        catalog = self.root / self.config.source_root / "README.md"
        catalog.unlink()
        _, errors = workstream_index_views(self.root, self.config)
        self.assertTrue(any("README.md" in error for error in errors), errors)

    def test_opt_in_and_explicit_required_mode(self):
        self.write("roles/designer.md", ROLE.format(title="Designer").replace(
            "<!-- workstreams:start -->\n<!-- workstreams:end -->", "").replace(
            "<!-- shared-workstreams:start -->\n<!-- shared-workstreams:end -->", ""))
        self.assertEqual(workstream_index_views(self.root, self.config), ((), []))
        _, errors = workstream_index_views(self.root, self.config, required=True)
        self.assertTrue(errors)

    def test_existing_flat_guidance_layout(self):
        self.config = SkillConfig("demo-", Path("guidance"), Path(".generated/skills"))
        self.write("README.md", CATALOG)
        self.write("roles/editor.md", ROLE.format(title="Editor"))
        self.stream("workstreams/review.md", "Review")
        declared, errors = workstream_index_views(self.root, self.config)
        self.assertEqual(errors, [])
        sync(self.root, declared)
        self.assertIn("[Review](../workstreams/review.md)",
                      (self.root / "guidance/roles/editor.md").read_text())
