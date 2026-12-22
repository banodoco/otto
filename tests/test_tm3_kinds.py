"""TM-3 source proof through the workspace loader and registered pack-shape check."""
from pathlib import Path
import shutil
import tempfile
import unittest

from otto import checks, templates
from otto.config import load_workspace
from otto.ids import LocatedError


CONFIG = """version = 1
[workspace]
name = "studio"
skill_namespace = "studio-"

[kinds.piece]
name = "films"
files = ["pieces/*/README.md"]
id.source = "parent"
fields.Template = { required = true }

[kinds.gap]
name = "gaps"
files = ["gaps/*.md"]

[kinds.release]
name = "editions"
files = ["releases/*.md"]
reader = "frontmatter"
fields.template = { required = true }

[adapters]
module = "studio.py"
[checks]
register = "checks"
[transitions]
register = "commands"
directory = "commands"
"""

ADAPTER = """
from otto.checks import Check
from otto.transitions import Transition

def unexpected(*args):
    raise AssertionError("template discovery must never run a command or check")

def commands(workspace):
    return (Transition("draft", "Draft a record", effects=unexpected),)

def checks(workspace):
    return (Check("copy", "pr", "Check the copy", unexpected),)
"""

PIECE = """version = 1
name = "video"
kind = "piece"
workstream = "methods/write.md#procedure"
commands = [
    "draft",
    "outline",
]
checks = [
    "pack-shape",
    "copy",
]
[[documents]]
path = "README.md"
source = "brief.md"
headings = ["Intent", "Audience"]
[[documents]]
path = "script.md"
source = "script.md"
headings = ["Opening"]
"""


class RecordTemplates(unittest.TestCase):
    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name).resolve()
        self.write("otto.toml", CONFIG)
        self.write("studio.py", ADAPTER)
        self.write("commands/outline.toml", """version = 1
name = "outline"
description = "Prepare the outline"
arguments = []
""")
        self.write("methods/write.md", "# Write\n## Procedure\n")
        self.write("templates/video/template.toml", PIECE)
        self.write("templates/video/brief.md", "# Brief\n## Intent\n## Audience\n")
        self.write("templates/video/script.md", "# Script\n## Opening\n")
        self.write("pieces/one/README.md", "# One\n**Template:** video\n## Intent\n## Audience\n")
        self.write("pieces/one/script.md", "# Script\n## Opening\n")
        for kind, name, heading in (("gap", "shortfall", "Evidence"), ("release", "cut", "Scope")):
            self.write(f"templates/{name}/template.toml", f"""version = 1
name = "{name}"
kind = "{kind}"
workstream = "methods/write.md#procedure"
commands = []
checks = []
[[documents]]
path = "."
source = "{kind}.md"
headings = ["{heading}"]
""")
            self.write(f"templates/{name}/{kind}.md", f"# Example\n## {heading}\n")
        self.write("gaps/missing.md", "# Missing\n**Template:** shortfall\n## Evidence\n")
        self.write("releases/autumn.md", "---\ntemplate: cut\n---\n# Autumn\n## Scope\n")

    def check(self):
        workspace = load_workspace(self.root)
        registry = checks.workspace_registry(workspace, include_prerequisite_errors=True)
        return next(c for c in registry if c.id == "pack-shape").run(checks.Context(self.root))

    def test_inventory_and_instances(self):
        self.assertEqual(self.check(), [])
        inventory = templates.discover_templates(load_workspace(self.root))
        self.assertEqual({name: m.kind for name, m in inventory.items()}, {
            "video": "piece", "shortfall": "gap", "cut": "release",
            "loop": "project", "marketing": "project", "release-train": "project",
            "standard": "project"})
        video = inventory["video"]
        self.assertEqual(video.commands, ("draft", "outline"))
        self.assertEqual(video.checks, ("pack-shape", "copy"))
        self.assertEqual(video.workstream, self.root / "methods/write.md")
        self.assertEqual(video.anchor, "procedure")
        self.assertEqual([doc.path for doc in video.documents], ["README.md", "script.md"])
        self.write("pieces/one/README.md", "# One\n**Template:** video\n## Audience\n## Intent\n")
        self.write("gaps/missing.md", "# Missing\n**Template:** shortfall\n")
        self.write("releases/autumn.md", "---\ntemplate: cut\n---\n# Autumn\n")
        self.assertEqual(self.check(), [
            "gaps/missing.md:1: template shortfall: missing.md is missing heading '## Evidence'",
            "pieces/one/README.md:3: template video: README.md heading '## Audience' is out of order",
            "releases/autumn.md:4: template cut: autumn.md is missing heading '## Scope'",
        ])

    def test_reference_errors_point_to_the_offending_manifest_item(self):
        for old, new, line, message in (
            ("write.md", "absent.md", 4, "workstream target does not exist"),
            ("#procedure", "#absent", 4, "workstream anchor does not exist"),
            ('"outline"', '"absent"', 7, "unknown command 'absent'"),
            ('"copy"', '"absent"', 11, "unknown check 'absent'"),
            ('"piece"', '"films"', 3, "unknown record kind 'films'"),
            ('"outline"', '"draft"', 7, "duplicate command 'draft'"),
            ('"copy"', '"draft"', 11, "unknown check 'draft'"),
            ('"outline"', '"copy"', 7, "unknown command 'copy'"),
        ):
            with self.subTest(new=new, line=line):
                self.write("templates/video/template.toml", PIECE.replace(old, new))
                errors = self.check()
                self.assertEqual(len(errors), 1)
                self.assertIn(f"templates/video/template.toml:{line}: template video: {message}", errors[0])

    def test_wrong_kind_and_missing_document(self):
        self.write("gaps/missing.md", "# Missing\n**Template:** video\n## Evidence\n")
        (self.root / "pieces/one/script.md").unlink()
        self.assertEqual(self.check(), [
            "gaps/missing.md:2: template 'video' is for piece, expected gap",
            "pieces/one/README.md:1: template video: missing required document script.md",
        ])
        with self.assertRaisesRegex(LocatedError, "expected project"):
            templates.project_template_files(load_workspace(self.root), "video")

    def test_no_implicit_nonproject_selection(self):
        self.write("gaps/missing.md", "# No selection\n")
        self.assertEqual(self.check(), [])
        self.write("gaps/missing.md", "# Invalid\n**Template:** loop\n")
        self.assertEqual(self.check(), [
            "gaps/missing.md:2: template 'loop' is for project, expected gap"])

    def test_multiple_templates_for_one_kind_use_the_selected_shape(self):
        alt = PIECE.replace('name = "video"', 'name = "audio"').split("[[documents]]")[0]
        self.write("templates/audio/template.toml", alt + """[[documents]]
path = "."
source = "outline.md"
headings = ["Sound"]
""")
        self.write("templates/audio/outline.md", "# Audio\n## Sound\n")
        self.write("pieces/two/README.md", "# Two\n**Template:** audio\n## Sound\n")
        self.assertEqual(self.check(), [])
        self.write("pieces/two/README.md", "# Two\n**Template:** video\n## Sound\n")
        self.assertIn("pieces/two/README.md:1: template video: missing required document script.md",
                      self.check())

    def test_bound_field_and_legacy_header_locations(self):
        self.write("releases/autumn.md", "---\ntemplate: video\n---\n# Autumn\n## Scope\n")
        self.write("gaps/missing.md", "# Missing\n**Template:** shortfall\n**Template:** cut\n")
        self.assertEqual(self.check(), [
            "gaps/missing.md:3: duplicate Template field",
            "releases/autumn.md:2: template 'video' is for piece, expected release",
        ])
        self.write("pieces/one/README.md", "# One\n**Template:** video\n**Template:** video\n")
        self.assertIn("pieces/one/README.md:3: duplicate declared field 'Template'", self.check()[0])

    def test_document_and_dependency_contract(self):
        for manifest, line, message in (
            (PIECE.replace('kind = "piece"\n', ''), 4, "missing required key 'kind'"),
            (PIECE.split("[[documents]]")[0], 3, "requires at least one document"),
            (PIECE.replace('"outline"', '42'), 7, "command must be a string"),
            (PIECE.replace('"copy"', '"copy", "copy"'), 11, "duplicate check"),
            (PIECE.replace('path = "script.md"', 'path = "./README.md"'), 18, "duplicate"),
            (PIECE.replace('path = "script.md"', 'path = "README.md/script.md"'), 18, "conflicting"),
            (PIECE.replace('path = "script.md"', 'path = "../script.md"'), 18, "inside pack root"),
            (PIECE + 'task_reference_field = "Standing task"\n', 21, "requires a project pack"),
            (PIECE.replace('source = "script.md"', 'source = "missing.md"'), 19, "missing document source"),
            (PIECE.replace('"Opening"', '"Ending"'), 19, "missing heading '## Ending'"),
        ):
            with self.subTest(message=message):
                self.write("templates/video/template.toml", manifest)
                errors = self.check()
                self.assertEqual(len(errors), 1)
                self.assertTrue(errors[0].startswith(f"templates/video/template.toml:{line}: "), errors)
                self.assertIn(message, errors[0])

    def test_invalid_declaration_cannot_supply_a_command_by_filename(self):
        self.write("commands/outline.toml", 'version = 1\nname = "outline"\n')
        self.assertIn("templates/video/template.toml:7: template video: unknown command 'outline'",
                      self.check()[0])

    def test_explicit_project_keeps_common_pack_and_standing_task(self):
        self.write("otto.toml", CONFIG + """
[kinds.project]
name = "briefs"
folder = "briefs"
""")
        self.write("templates/rehearsal/template.toml", """version = 1
name = "rehearsal"
kind = "project"
workstream = "methods/write.md#procedure"
commands = ["draft"]
checks = ["copy"]
[[documents]]
path = "notes.md"
source = "notes.md"
headings = ["Rehearsals"]
task_reference_field = "Standing task"
""")
        notes = "# Notes\n**Standing task:** R-1\n## Rehearsals\n"
        self.write("templates/rehearsal/notes.md", notes)
        self.write("briefs/sample/notes.md", notes)
        for name in templates.COMMON:
            data = (templates.PACKAGE_ROOT / "templates/project" / name).read_text(encoding="utf-8")
            if name == "plan.md":
                title, body = data.split("\n", 1)
                data = f"{title}\n**Template:** rehearsal\n{body}"
            self.write(f"briefs/sample/{name}", data)
        self.assertEqual(self.check(), [
            "briefs/sample/notes.md:2: template rehearsal: notes.md needs **Standing task:** naming one existing task"])
        self.write("briefs/sample/plan.md", "# Brief\n**Template:** video\n")
        self.assertEqual(self.check(), [
            "briefs/sample/plan.md:2: template 'video' is for piece, expected project"])

    def test_indented_selector_and_own_document_alias(self):
        self.write("gaps/missing.md", "# Missing\n  **Template:** shortfall\n")
        self.assertEqual(self.check(), [
            "gaps/missing.md:1: template shortfall: missing.md is missing heading '## Evidence'"])
        self.write("gaps/missing.md", "# Missing\n## Evidence\n")
        self.write("templates/video/template.toml", PIECE.replace('path = "script.md"', 'path = "."'))
        self.assertEqual(self.check(), [
            "pieces/one/README.md:1: template video: duplicate document path 'README.md'"])

    def test_indented_wrong_kind_refused_without_a_kind_manifest(self):
        # R1.8: no manifest declares the gap kind, and an indented selector is
        # valid Markdown but never reaches the parsed fields. The wrong-kind
        # selection must still be refused at its authored line.
        shutil.rmtree(self.root / "templates/shortfall")
        self.write("gaps/missing.md", "# Missing\n  **Template:** loop\n## Evidence\n")
        self.assertEqual(self.check(), [
            "gaps/missing.md:2: template 'loop' is for project, expected gap"])

    def test_qualified_workstream_resolves_the_selected_procedure(self):
        self.write("otto.toml", CONFIG + """
[guidance.replacements]
"otto:workstreams/plan" = "workspace:studio:shared/workstreams/write"
""")
        local = "agent/shared/workstreams/write.md"
        self.write(local, """---
description: Write a short script.
skill: true
---
# Write a short script

## When to use
When a script is needed.
## Outcome
A script for one piece.
## Inputs
The approved brief.
## Procedure
Follow the brief.
## Completion
The script has been checked.
""")
        self.write("templates/video/template.toml", PIECE.replace("methods/write.md", "otto:workstreams/plan"))
        workspace = load_workspace(self.root)
        manifest = templates.load_manifest(Path("templates/video/template.toml"), self.root,
                                           Path("templates"), workspace=workspace)
        self.assertEqual(manifest.workstream, self.root / local)
        self.assertEqual(self.check(), [])
