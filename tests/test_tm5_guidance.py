"""TM-5 source checks. No registration, installation or consumer checkout."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import patch
from xml.etree import ElementTree
from otto.config import load_skill_config, load_workspace
from otto import cli, templates, views
from otto.skills.builder import expected_packages
from otto.skills.documents import discover_documents
from otto.packs.guidance.workstreams import render_workstreams, select_workstreams


CONFIG = """version = 1
[workspace]
name = "studio"
skill_namespace = "studio-"
[paths]
agent = "handbook"
"""

ROLE = """---
description: Own the approved production.
skill: true
---
# Producer
## Responsibility
Own the agreed result.
## Authority
Stay within the grant.
## Responsibilities
Collect the evidence.
## Handoff
Report what remains.

## Your workstreams
<!-- your-workstreams:start -->
[Old selection](missing.md) restores another review round.
<!-- your-workstreams:end -->
## Also binds you
<!-- also-binds-you:start -->
A superseded instruction.
<!-- also-binds-you:end -->
## Settings you use
<!-- settings-you-use:start -->
Always use the old cadence.
<!-- settings-you-use:end -->
"""


def stream(title, metadata="", procedure="Keep the accepted constraints."):
    return f"""---
description: Follow the approved procedure.
{metadata}---
# {title}
## When to use
When the proposal changes.
## Outcome
A testable proposal.
## Inputs
The agreed brief.
## Procedure
{procedure}
## Completion
Record all remaining decisions.
"""


class GuidanceTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.put("otto.toml", CONFIG)

    def put(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def show(self, identity):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            status = cli.main(["--root", str(self.root), "guidance", "show", identity, "--json"])
        self.assertEqual(status, 0, err.getvalue())
        return json.loads(out.getvalue())

    def test_selected_parent_preserves_original_links_and_explicit_examples(self):
        base = "otto:workstreams/coordination"
        local = "workspace:studio:workstreams/meet"
        child = "otto:workstreams/start-session"
        original = self.show(base)
        self.assertIn("[start a session](start-session.md)", original["source"])
        navigation = original["body"].split("## Child workstreams\n", 1)[1]
        for key in original["children"]:
            self.assertEqual(original["body"].count(f"]({key})"), 1)
            self.assertIn(f"]({key})", navigation)
        self.put("otto.toml", CONFIG + f'\n[guidance.replacements]\n"{base}" = "{local}"\n')
        self.put("handbook/workstreams/meet.md", stream("Meet", "skill: true\n"))
        self.put("handbook/workstreams/meet/example.md",
                 "---\ndescription: An example only.\n---\n# Example\nExample only.\n")
        page = self.show(local)
        self.assertEqual(page["children"].count(child), 1)
        self.assertEqual(page["body"].count(f"]({child})"), 1)
        self.assertNotIn("example", page["body"])
        self.assertEqual(self.show(base)["children"], [])
        start = self.show(child)
        self.assertEqual(start["parent_id"], local)
        self.assertIn(f"]({local})", start["body"])
        self.assertIn("otto:workstreams/start-session/run-bindings", start["body"])
        self.assertIn("otto:workstreams/coordination#message-routing",
                      self.show("otto:workstreams/check-in")["body"])
        self.assertIn("otto:workstreams/sense-check", self.show("otto:workstreams/plan")["children"])
        sense = self.show("otto:workstreams/sense-check#handoff-example")
        self.assertIn("every consumed round", sense["body"])
        self.assertIn("[handoff example](#handoff-example)", sense["body"])
        packages = expected_packages(self.root, load_skill_config(self.root))
        self.assertEqual(packages["studio-meet"][0].count(f"]({child})"), 1)

    def test_extension_navigation_uses_only_declared_consumers(self):
        base = "otto:workstreams/sense-check"
        middle = "workspace:studio:workstreams/local"
        leaf = "workspace:studio:roles/producer/film"
        self.put("otto.toml", CONFIG + '\n[transitions]\ndirectory = "commands"\n')
        role = self.put("handbook/roles/producer.md", ROLE)
        self.put("handbook/workstreams/local.md", stream("Local", f"extends: {base}\n"))
        self.put("handbook/roles/producer/film.md", stream(
            "Film", f"skill: true\nextends: {middle}\n", "Check the film brief and the licensed material."))
        self.put("templates/film/template.toml", f'''version = 1
name = "film"
workstream = "{leaf}#procedure"
documents = []
''')
        self.put("commands/outline.toml", '''version = 1
name = "outline"
description = "Prepare the outline"
arguments = []
[[guards]]
id = "brief"
rule = "brief"
source = "handbook/roles/producer/film.md#procedure"
''')
        case = self.put("agent-tests/cases/critique.md", """---
id: critique
role: producer
host: codex-app
covers:
  - handbook/roles/producer/film.md#procedure
---
# Check a draft
## Given
A proposed film.
## Expect
- Check its scope.
## Must not
- Approve publication.
""")
        held = self.put("projects/held/tasks.md", "R HOLD, rounds used 1/1\n")
        self.put("archive/obsolete.md", "Use a superseded instruction and grant another review round.")
        config = load_skill_config(self.root)
        inventory = discover_documents(self.root, config, include_replaced=True)
        result = select_workstreams(inventory, role="producer", query="film")
        self.assertEqual([w.canonical_id for w in result.workstreams], [leaf])
        self.assertEqual(result.workstreams[0].extension_chain, (middle, base))
        xml = ElementTree.fromstring(render_workstreams(result, "xml"))
        self.assertEqual([n.text for n in xml.iter("base")], [middle, base])
        self.assertIn(base, render_workstreams(result))
        self.assertEqual(self.show(leaf)["extension_chain"], [middle, base])
        for identity in (leaf, middle, base):
            body = self.show(identity)["body"]
            for name in ("film", "outline", "critique"):
                target, = re.findall(rf"\[{name}\]\(([^)]+)\)", body)
                self.assertIn(name, self.show(target)["source"])
            self.assertIn(f"]({leaf}#procedure)", body)
            self.assertNotIn("superseded instruction", body)
        packages = expected_packages(self.root, config)
        self.assertIn("## Extends", packages["studio-film"][0])
        self.assertIn("Agent test [critique]", packages["studio-film"][0])
        for body in (packages["studio-producer"][0], self.show("producer")["body"]):
            self.assertIn(f"[Film]({leaf}) extends [Local]({middle})", body)
            self.assertIn(f"]({base})", body)
            for stale in ("Old selection", "another review", "superseded", "old cadence"):
                self.assertNotIn(stale, body)
        indexes, errors = views.workstream_index_views(self.root, config)
        self.assertEqual(errors, [])
        view, = [v for v in indexes if v.region == "your-workstreams"]
        rendered = views.expected(view, self.root)
        self.assertIn("[Film](producer/film.md) extends [Local](../workstreams/local.md)", rendered)
        self.assertNotIn("Old selection", rendered)
        self.assertEqual(role.read_text(), ROLE)
        self.assertEqual(held.read_text(), "R HOLD, rounds used 1/1\n")
        case.write_text(case.read_text().replace("#procedure", "#gone"))
        with self.assertRaisesRegex(ValueError, "missing heading"):
            expected_packages(self.root, config)

    def test_pasted_and_legacy_lists_cannot_supply_new_instructions(self):
        source = ROLE.split("## Your workstreams")[0]
        stale = "[Old rule](missing.md) restores another review round."
        for copied in (
            f"## Your workstreams\n{stale}\n",
            f"<!-- shared-workstreams:start -->\n{stale}\n<!-- shared-workstreams:end -->\n",
        ):
            with self.subTest(copied=copied):
                path = self.put("handbook/roles/producer.md", source + copied)
                page = self.show("producer")
                self.assertIn(stale, page["source"])
                self.assertNotIn(stale, page["body"])
                self.assertIn("otto:workstreams/sense-check", page["body"])
                self.assertEqual(path.read_text(), source + copied)

    def test_replacement_redirects_extensions_and_exposes_a_changed_default(self):
        source = "otto:workstreams/plan"
        target = "workspace:studio:shared/workstreams/brief"
        self.put("otto.toml", CONFIG + f'\n[guidance.replacements]\n"{source}" = "{target}"\n')
        text = stream("Write a brief", "skill: true\n")
        local = self.put("handbook/shared/workstreams/brief.md", text)
        self.put("handbook/workstreams/draft.md", stream("Draft", f"extends: {source}\n"))
        before = self.show(target)
        config = load_skill_config(self.root)
        previous_skill = expected_packages(self.root, config)["studio-brief"][0]
        self.assertIn("Template [standard]", before["body"])
        self.assertIn(f"]({target}#procedure)", before["body"])
        # TM R1.6: the manifest reader and reverse navigation must resolve the
        # shipped owner-relative reference to the same effective procedure.
        manifest = templates.load_manifest(
            templates.PACKAGE_ROOT / "templates/standard/template.toml",
            templates.PACKAGE_ROOT, templates.PACKAGE_ROOT / "templates",
            workspace=load_workspace(self.root))
        self.assertEqual(manifest.workstream, local)
        self.assertEqual(manifest.reference, "guidance/workstreams/plan.md#procedure")
        self.assertEqual(self.show("draft")["extends_id"], target)
        self.assertIn("Superseded", self.show(source)["body"])
        original = templates.PACKAGE_ROOT / "guidance/workstreams/plan.md"
        read = Path.read_bytes
        updated = read(original) + b"\nCheck the new owner decision.\n"
        with patch.object(Path, "read_bytes", lambda p: updated if p == original else read(p)):
            after = self.show(target)
            self.assertNotEqual(before["masked_sha256"], after["masked_sha256"])
            self.assertIn(after["masked_sha256"], self.show("manager")["body"])
            self.assertIn("masks", after["body"])
            self.assertIn("new owner decision", self.show(source)["source"])
            current_skill = expected_packages(self.root, config)["studio-brief"][0]
            self.assertNotEqual(previous_skill, current_skill)
            self.assertIn(after["masked_sha256"], current_skill)
            self.assertNotIn("new owner decision", current_skill)
        self.assertEqual(local.read_text(), text)
        local.write_text(stream("Write a brief", f"extends: {source}\n"))
        with self.assertRaisesRegex(ValueError, "cyclic extends"):
            discover_documents(self.root, load_skill_config(self.root))

    def test_refuse_missing_reference_cycle_ambiguity_and_nested_parent(self):
        config = load_skill_config(self.root)
        self.put("handbook/workstreams/a.md", stream("A", "extends: b\n"))
        for edge, reason in (
            ("extends: a", "cyclic extends"),
            ("extends: otto:workstreams/missing", "missing guidance identity"),
            ("extends: otto:settings", "not an effective workstream"),
            ("parent: otto:workstreams/missing", "missing guidance identity"),
            ("parent: otto:workstreams/start-session", "only one level"),
        ):
            with self.subTest(edge=edge):
                self.put("handbook/workstreams/b.md", stream("B", edge + "\n"))
                with self.assertRaisesRegex(ValueError, reason):
                    discover_documents(self.root, config)
        self.put("handbook/shared/workstreams/b.md", stream("Another B"))
        with self.assertRaisesRegex(ValueError, "ambiguous guidance identity"):
            discover_documents(self.root, config)

    def test_role_links_follow_the_selected_value_and_its_reader(self):
        pin = templates.organisation_selection("projects")
        text = CONFIG + f'''
[organisation]
name = "{pin.name}"
version = "{pin.version}"
sha256 = "{pin.sha256}"
'''
        for override in (15, None):
            self.put("otto.toml", text + ("[organisation.overrides]\ncheck-in-cadence = 15\n"
                                          if override else ""))
            role = self.show("manager")["body"]
            row, = [line for line in role.splitlines() if line.startswith("- [Check-in cadence]")]
            default, effective, consumer = re.findall(r"\]\(([^)]+)\)", row)
            self.assertIn("Two depths govern every continuing role", self.show(default)["body"])
            setting = self.show(effective)
            self.assertEqual(setting["value"], override or 60)
            self.assertEqual(setting["overridden"], bool(override))
            self.assertEqual(setting["default"], 60)
            self.assertEqual(setting["consumer"], consumer)
            self.assertIn("## Report by role", self.show(consumer)["body"])
            self.assertIn(row, expected_packages(self.root, load_skill_config(self.root))["otto-manager"][0])

    def test_selected_organisation_admits_only_its_declared_settings(self):
        pin = templates.organisation_selection("software")
        self.put("otto.toml", CONFIG + f'''
[organisation]
name = "{pin.name}"
version = "{pin.version}"
sha256 = "{pin.sha256}"
''')
        self.put("handbook/settings.md",
                 "---\ndescription: Workspace settings overrides.\n---\n"
                 "# Settings\n\n## Check-in cadence\n\nUse a faster cadence.\n")
        role = self.show("manager")["body"]
        # The software organisation declares no setting inventory, so nothing may
        # be overridden: the Otto default stays effective and a local heading is
        # not admitted, exactly as resolve_settings refuses an undeclared override.
        self.assertIn("(default and effective)", role)
        self.assertIn("(not admitted by the selected organisation)", role)
        self.assertNotIn("(effective workspace override)", role)

    def test_selected_organisation_indexes_every_manifest_creation_admits(self):
        # TM R1.6: reverse navigation enumerated only the selected organisation's
        # declared `project_templates`, while creation admits every package manifest
        # (`discover_templates`). A manifest outside that default -- `release-train`,
        # whose workstream is the packaged release-lane-delivery procedure -- therefore
        # carried no backlink even though the manifest reader named it. Both readers
        # must resolve the same manifest set and the same effective procedure.
        pin = templates.organisation_selection("projects")
        self.put("otto.toml", CONFIG + f'''
[organisation]
name = "{pin.name}"
version = "{pin.version}"
sha256 = "{pin.sha256}"
''')
        manifest = templates.discover_templates(load_workspace(self.root))["release-train"]
        self.assertNotIn(manifest.name, templates.ORGANISATION_CATALOGUE[pin.name].project_templates)
        self.assertEqual(manifest.workstream,
                         templates.PACKAGE_ROOT / "guidance/workstreams/release-lane-delivery.md")
        page = self.show("otto:workstreams/release-lane-delivery")
        self.assertIn(f"Template [{manifest.name}]", page["body"])
        self.assertIn("otto:workstreams/release-lane-delivery#procedure", page["body"])

    def test_standard_and_loop_references_agree_with_reverse_navigation(self):
        # TM R1.6: both shipped owner-relative references -- standard's `plan`
        # and loop's `live-loop` -- must resolve, through a permitted replacement,
        # to the same effective procedure the manifest reader names and reverse
        # navigation indexes, with the authored reference kept for inspection.
        self.put("otto.toml", CONFIG + (
            '[guidance.replacements]\n'
            '"otto:workstreams/plan" = "workspace:studio:shared/workstreams/brief"\n'
            '"otto:workstreams/live-loop" = "workspace:studio:shared/workstreams/cycle"\n'))
        brief = self.put("handbook/shared/workstreams/brief.md", stream("Prepare the brief", "skill: true\n"))
        cycle = self.put("handbook/shared/workstreams/cycle.md", stream("Live loops", "skill: true\n"))
        workspace = load_workspace(self.root)
        for name, effective, authored, rule in (
            ("standard", brief, "guidance/workstreams/plan.md#procedure",
             "workspace:studio:shared/workstreams/brief#procedure"),
            ("loop", cycle, "guidance/workstreams/live-loop.md#procedure",
             "workspace:studio:shared/workstreams/cycle#procedure"),
        ):
            with self.subTest(template=name):
                manifest = templates.load_manifest(
                    templates.PACKAGE_ROOT / f"templates/{name}/template.toml",
                    templates.PACKAGE_ROOT, templates.PACKAGE_ROOT / "templates",
                    workspace=workspace)
                self.assertEqual(manifest.workstream, effective)
                self.assertEqual(manifest.reference, authored)
                page = self.show(rule.partition("#")[0])
                self.assertIn(f"Template [{name}]", page["body"])
                self.assertIn(rule, page["body"])

    def test_a_broken_inventory_refuses_instead_of_keeping_the_authored_reference(self):
        # TM R1.6: when a permitted replacement cannot be resolved the manifest
        # reader must refuse, not silently keep the authored file and so disagree
        # with reverse navigation, which cannot resolve the inventory either.
        self.put("otto.toml", CONFIG + (
            '\n[guidance.replacements]\n'
            '"otto:workstreams/plan" = "workspace:studio:shared/workstreams/absent"\n'))
        with self.assertRaisesRegex(ValueError, "invalid guidance replacement"):
            templates.load_manifest(
                templates.PACKAGE_ROOT / "templates/standard/template.toml",
                templates.PACKAGE_ROOT, templates.PACKAGE_ROOT / "templates",
                workspace=load_workspace(self.root))
