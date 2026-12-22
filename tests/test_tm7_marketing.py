"""Source rehearsal. Set TM7_MARKETING_REPO to a trusted local Git repository.

Only the pinned commit is read. The opt-in test runs that commit's Marketing
adapter on a disposable export, never in the consumer's checkout.
"""
import io
from contextlib import redirect_stderr, redirect_stdout
import os
from pathlib import Path
import re
import subprocess
import tarfile
import tempfile
import tomllib
import unittest

from otto import checks, cli, templates, views
from otto.config import load_workspace
from otto.records import load_records
from otto.skills.builder import expected_packages


PIN = "d81275ff9def01aa452aaada0af783d49b2ea294"
PACKAGE = templates.PACKAGE_ROOT
MARKETING = PACKAGE / "templates/marketing"
PIECES = ("piece", "creative-journey")
PIPELINES = ("pipelines/production.toml", "pipelines/campaigns.toml")
MANIFESTS = tuple(f"templates/{name}/template.toml" for name in PIECES)
LOCAL_CHECKS = {"marketing-posts", "marketing-fields", "marketing-project-folders"}


def declarations():
    guide = (MARKETING / "guidance.md").read_text(encoding="utf-8")
    blocks = re.findall(r"^### `([^`]+)`\n\n```toml\n(.*?)^```$", guide, re.M | re.S)
    if sorted(path for path, _ in blocks) != sorted(("otto.toml", *PIPELINES, *MANIFESTS)):
        raise ValueError("unexpected, missing or repeated Marketing declaration")
    return dict(blocks)


def export_pin(repo, root):
    archive = subprocess.check_output(["git", "-C", repo, "archive", "--format=tar", PIN])
    with tarfile.open(fileobj=io.BytesIO(archive)) as source:
        if source.pax_headers.get("comment") != PIN:
            raise ValueError("Marketing archive does not identify the required commit")
        for entry in source:
            if entry.isdir():
                continue
            path = root / entry.name
            if not entry.isfile() or not path.resolve().is_relative_to(root):
                raise ValueError(f"unexpected archive entry {entry.name}")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(source.extractfile(entry).read())
            path.chmod(entry.mode & 0o777)


def contents(root):
    return {path.relative_to(root).as_posix(): path.read_bytes()
            for path in root.rglob("*") if path.is_file()}


class MarketingTests(unittest.TestCase):
    def test_marketing_organisation_is_selectable(self):
        """R1.1: `otto new --template marketing` installs and passes `otto check`.

        The bundle names the packaged production procedure and its manifest as
        the resources it owns. Its record declarations stay with the adopting
        workspace, so a fresh marketing workspace checks green on the common
        packs alone; running one production end to end is TM-8.
        """
        self.assertIn("marketing", templates.ORGANISATION_CATALOGUE)
        selection = templates.organisation_selection("marketing")
        self.assertEqual((selection.name, selection.version), ("marketing", "1"))
        self.assertRegex(selection.sha256, "^[0-9a-f]{64}$")
        bundle = templates.organisation_bundle("marketing")
        self.assertEqual(bundle.selection, selection)
        self.assertIn("templates/marketing/guidance.md", bundle.resources)
        self.assertIn("templates/marketing/template.toml", bundle.resources)
        self.assertEqual(bundle.manifests["marketing"]["workstream"],
                         "templates/marketing/guidance.md#procedure")
        # The kinds, local checks, view registrations and pipelines are the
        # adopting workspace's own declarations; the bundle neither ships nor
        # replaces them.
        self.assertEqual(bundle.entry.declarations, ())
        self.assertEqual(bundle.entry.copies, ())
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve() / "studio"
            out, err = io.StringIO(), io.StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                self.assertEqual(cli.main(["new", str(root), "--template", "marketing"]), 0)
                self.assertEqual(cli.main(["--root", str(root), "check"]), 0)
                self.assertEqual(
                    cli.main(["--root", str(root), "new", "project", "first",
                              "--template", "marketing"]), 0)
            workspace = load_workspace(root)
            self.assertEqual(workspace.config.organisation, selection)
            self.assertEqual(templates.discover_templates(workspace)["marketing"].workstream,
                             MARKETING / "guidance.md")

    def test_project_and_local_bindings(self):
        manifest = templates.load_manifest(MARKETING / "template.toml", PACKAGE, PACKAGE / "templates")
        self.assertEqual((manifest.name, manifest.kind), ("marketing", "project"))
        self.assertEqual((manifest.workstream, manifest.anchor), (MARKETING / "guidance.md", "procedure"))
        blocks = {path: tomllib.loads(value) for path, value in declarations().items()}
        self.assertEqual(set(blocks["otto.toml"]), {"kinds", "relation_kinds"})
        self.assertEqual(set(blocks["otto.toml"]["kinds"]),
                         {"piece", "project", "series", "channel", "campaign"})
        for path in PIPELINES:
            self.assertEqual(blocks[path]["id"], Path(path).stem)
        for path in MANIFESTS:
            piece = blocks[path]
            self.assertEqual(piece["kind"], "piece")
            self.assertEqual(piece["commands"], [])
            self.assertEqual(set(piece["checks"]), LOCAL_CHECKS)
            self.assertEqual([doc["path"] for doc in piece["documents"]],
                             ["README.md", "script.md", "direction.md"])

    def observe(self, root):
        workspace = load_workspace(root)
        batch = load_records(workspace)
        self.assertEqual((len(batch.records), len(batch.relationships)), (18, 22))
        context = checks.Context(root)
        registry = checks.workspace_registry(workspace)
        results = {check.id: check.run(context) for check in registry if check.trigger == "always"}
        self.assertEqual({name for name in results if name.startswith("marketing-")}, LOCAL_CHECKS)
        # Generated skill packages are absent from this Git tree. Preserve
        # the exact baseline diagnostic instead of treating all errors alike.
        self.assertEqual({key: value for key, value in results.items() if value},
                         {"skill-packages-current": ["generated skill packages are missing"]})
        declared, errors = views.load_views(workspace)
        self.assertEqual(errors, [])
        rendered = {view.name: (view.target, views.expected(view, root).encode("utf-8"))
                    for view in declared}
        self.assertEqual(len(rendered), 17)
        self.assertIn("calendar", rendered)
        self.assertIn("pieces", rendered)
        for target, data in rendered.values():
            self.assertEqual((root / target).read_bytes(), data, target)
        self.assertEqual(views.sync(root, declared, workspace=workspace), [])
        return (batch, results, rendered), expected_packages(root, workspace.skill_config)

    def assert_production_links(self, before, after):
        skill = "astrid-marketing-run-production"
        self.assertEqual(before.keys(), after.keys())
        self.assertEqual([name for name in before if before[name] != after[name]], [skill])
        body, marker = before[skill]
        updated, updated_marker = after[skill]
        self.assertEqual(updated_marker, marker)
        original, separator, links = updated.partition("\n## Used by\n\n")
        self.assertTrue(separator)
        self.assertEqual(original, body)
        self.assertEqual(len(links.splitlines()), len(PIECES))
        for name in PIECES:
            target = f"workspace:astrid-marketing:resource/templates/{name}/template.toml"
            self.assertEqual(links.count(f"[{name}]({target})"), 1)
        rule = "workspace:astrid-marketing:roles/producer/run-production#procedure"
        self.assertEqual(links.count(f"]({rule})"), len(PIECES))

    def missing_approval(self, root):
        path = root / "projects/tires-01-world-build/README.md"
        original = path.read_bytes()
        changed = original.replace(b"| draft |", b"| approved |", 1)
        self.assertNotEqual(changed, original)
        try:
            path.write_bytes(changed)
            registry = checks.workspace_registry(load_workspace(root))
            posts = next(check for check in registry if check.id == "marketing-posts")
            errors = posts.run(checks.Context(root))
            self.assertEqual(len(errors), 1)
            self.assertIn("must name who approved this exact post", errors[0])
            return errors
        finally:
            path.write_bytes(original)

    def rehearse(self, root):
        original = contents(root)
        self.assertEqual(len(original), 395)
        baseline = self.observe(root)
        refusal = self.missing_approval(root)
        blocks = declarations()
        config = original["otto.toml"].decode("utf-8")
        # Replace just the shape section at this pin. Identity, the engine
        # pin and local reader/check/view bindings remain byte-for-byte.
        blocks["otto.toml"] = (config[:config.index("[kinds.piece]")] + blocks["otto.toml"]
                               + "\n" + config[config.index("[adapters]"):])
        for path in ("otto.toml", *PIPELINES):
            self.assertNotEqual(blocks[path].encode(), original[path])
            self.assertEqual(tomllib.loads(blocks[path]), tomllib.loads(original[path].decode()))
        for path in MANIFESTS:
            self.assertNotIn(path, original)
        try:
            for path, value in blocks.items():
                (root / path).write_bytes(value.encode("utf-8"))
            inventory = templates.discover_templates(load_workspace(root))
            self.assertEqual(inventory["marketing"].workstream, MARKETING / "guidance.md")
            for name in PIECES:
                manifest = inventory[name]
                self.assertEqual(manifest.kind, "piece")
                self.assertEqual(manifest.owner, root)
                self.assertEqual(manifest.workstream, root / "agent/roles/producer/run-production.md")
                self.assertEqual(manifest.anchor, "procedure")
                self.assertEqual(set(manifest.checks), LOCAL_CHECKS)
            loop = inventory["loop"]
            self.assertEqual((loop.workstream, loop.anchor),
                             (PACKAGE / "guidance/workstreams/iterate.md", "live-loops"))
            self.assertEqual(loop.documents[0].task_reference_field, "Standing task")
            observed, skills = self.observe(root)
            self.assertEqual(observed, baseline[0])
            self.assert_production_links(baseline[1], skills)
            self.assertEqual(self.missing_approval(root), refusal)
            self.assertEqual(contents(root), original | {p: v.encode() for p, v in blocks.items()})
        finally:
            for path in MANIFESTS:
                (root / path).unlink(missing_ok=True)
            for path in ("otto.toml", *PIPELINES):
                (root / path).write_bytes(original[path])
        self.assertEqual(contents(root), original)
        self.assertEqual(self.observe(root), baseline)
        self.assertEqual(self.missing_approval(root), refusal)
        self.assertEqual(contents(root), original)

    @unittest.skipUnless(os.environ.get("TM7_MARKETING_REPO"), "requires pinned Astrid Marketing source")
    def test_pinned_adoption_and_rollback(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            export_pin(os.environ["TM7_MARKETING_REPO"], root)
            self.rehearse(root)
