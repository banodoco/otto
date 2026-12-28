"""Source rehearsal. Set TM7_MARKETING_REPO to a trusted local Git repository.

Only the pinned commit is read. The opt-in test exports it to a temporary
directory, adds the packaged marketing bundle's additive piece manifests on top
of the candidate's own declarations, runs that candidate's repointed front-door
tests, and restores the copy — never in the consumer's checkout.
"""
from contextlib import redirect_stderr, redirect_stdout
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import tomllib
import unittest

from otto import checks, cli, templates, views
from otto.config import load_workspace
from otto.records import load_records
from otto.skills.builder import expected_packages


PIN = "908f579920be7ebb7713527dcb038bd50b2e0c15"
PACKAGE = templates.PACKAGE_ROOT
MARKETING = PACKAGE / "templates/marketing"
PIECES = ("piece", "made-with-astrid")
MANIFESTS = tuple(f"templates/{name}/template.toml" for name in PIECES)
LOCAL_CHECKS = {"marketing-exact-approval", "marketing-project-folders"}
WORKSTREAM = "agent/roles/producer/run-production.md#procedure"
REPOINTED = "test_made_with_astrid_posts"
# The candidate's own `.gitignore` entries: `otto skills build` writes
# `.generated/` and Python writes `__pycache__/`. The rehearsal compares the
# tracked tree, so both are excluded (the candidate rebuilds them in CI).
GENERATED = {".generated", "__pycache__"}
REPO = Path(__file__).resolve().parents[1]


def declarations():
    """The additive manifest blocks the bundle contributes to the candidate.

    Option (A) additive: the candidate keeps its own kinds, relations, adapters,
    local checks, view registrations and pipelines byte-for-byte, so the
    guidance declares only the two piece manifests to add.
    """
    guide = (MARKETING / "guidance.md").read_text(encoding="utf-8")
    blocks = re.findall(r"^### `([^`]+)`\n\n```toml\n(.*?)^```$", guide, re.M | re.S)
    if sorted(path for path, _ in blocks) != sorted(MANIFESTS):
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
    """A content-addressed view of the tracked tree: path -> sha256.

    The candidate commits large media, so the rehearsal compares digests
    instead of holding every byte of the 472 MiB tree in memory (and instead
    of making ``unittest`` pretty-print hundreds of MiB of bytes on any
    difference). The candidate's own generated dirs are skipped.
    """
    tree = {}
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        relative = path.relative_to(root).as_posix()
        if GENERATED & set(Path(relative).parts):
            continue
        tree[relative] = hashlib.sha256(path.read_bytes()).hexdigest()
    return tree


def manifest_hashes(blocks):
    return {path: hashlib.sha256(value.encode("utf-8")).hexdigest()
            for path, value in blocks.items()}


def otto_bin(directory):
    """An ``otto`` on PATH for the candidate's own subprocess front-door tests."""
    shim = Path(directory) / "otto-bin"
    code = ("import sys;sys.path.insert(0,%s);"
            "from otto.cli import main;sys.exit(main())" % json.dumps(str(REPO)))
    shim.write_text("#!/bin/sh\nexec %s -c '%s' \"$@\"\n" % (sys.executable, code),
                    encoding="utf-8")
    shim.chmod(0o755)
    return shim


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
        self.assertEqual(set(blocks), set(MANIFESTS))
        for path in MANIFESTS:
            piece = blocks[path]
            self.assertEqual(piece["name"], Path(path).parent.name)
            self.assertEqual(piece["kind"], "piece")
            self.assertEqual(piece["workstream"], WORKSTREAM)
            self.assertEqual(piece["commands"], [])
            self.assertEqual(set(piece["checks"]), LOCAL_CHECKS)
            self.assertEqual([doc["path"] for doc in piece["documents"]],
                             ["README.md", "script.md", "direction.md"])

    def observe(self, root):
        workspace = load_workspace(root)
        batch = load_records(workspace)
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
        self.assertIn("pieces", rendered)
        self.assertIn("calendar", rendered)
        for target, data in rendered.values():
            self.assertEqual((root / target).read_bytes(), data, target)
        self.assertEqual(views.sync(root, declared, workspace=workspace), [])
        observed = (len(batch.records), len(batch.relationships), len(rendered), results, rendered)
        return observed, expected_packages(root, workspace.skill_config)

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
        """The candidate's own exact-approval check refuses an unnamed approver."""
        path = root / "projects/2084/README.md"
        original = path.read_bytes()
        text = original.decode("utf-8")
        text = re.sub(r"^\*\*Channels:\*\*.*$", "**Channels:** pom-x", text, count=1, flags=re.M)
        header = ("| Deliverable | Channel | Planned | Status | Approved by | Link |\n"
                  "| --- | --- | --- | --- | --- | --- |\n")
        self.assertIn(header, text)
        text = text.replace(header, header + "| creative-work | pom-x | TBD | approved | — | — |\n", 1)
        self.assertNotEqual(text.encode("utf-8"), original)
        try:
            path.write_bytes(text.encode("utf-8"))
            registry = checks.workspace_registry(load_workspace(root))
            policy = next(check for check in registry if check.id == "marketing-exact-approval")
            errors = policy.run(checks.Context(root))
            self.assertEqual(len(errors), 1)
            self.assertIn("must name who approved this exact post", errors[0])
            return errors
        finally:
            path.write_bytes(original)

    def rehearse(self, root):
        original = contents(root)
        baseline = self.observe(root)
        refusal = self.missing_approval(root)
        blocks = declarations()
        # Option (A) additive: the candidate's own shapes, adapters, checks,
        # views and pipelines are retained byte-for-byte; only the packaged
        # piece manifests are added.
        for path in ("otto.toml", "pipelines/production.toml", "pipelines/campaigns.toml"):
            self.assertIn(path, original)
            self.assertNotIn(path, blocks)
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
                             (PACKAGE / "guidance/workstreams/live-loop.md", "procedure"))
            self.assertEqual(loop.documents[0].task_reference_field, "Standing task")
            observed, skills = self.observe(root)
            self.assertEqual(observed, baseline[0])
            self.assert_production_links(baseline[1], skills)
            self.assertEqual(self.missing_approval(root), refusal)
            # The candidate's own repointed front-door tests, run on the copy.
            repointed = subprocess.run(
                [sys.executable, "-m", "unittest", "tests." + REPOINTED, "-v"],
                cwd=root, capture_output=True, text=True,
                env={**os.environ, "OTTO_BIN": str(self.shim), "CAND_ROOT": str(root)})
            self.assertEqual(repointed.returncode, 0, repointed.stdout + repointed.stderr)
            self.assertIn("Ran 6 tests", repointed.stderr)
            print(repointed.stderr, file=sys.stderr, end="")
            # The repointed tests rebuild the copy's views from their own
            # transient fixtures; regenerate from the restored sources first.
            workspace = load_workspace(root)
            declared, errors = views.load_views(workspace)
            self.assertEqual(errors, [])
            views.sync(root, declared, workspace=workspace)
            self.assertEqual(contents(root), original | manifest_hashes(blocks))
        finally:
            for path in MANIFESTS:
                (root / path).unlink(missing_ok=True)
            # `otto skills build` and CPython leave the candidate's own
            # gitignored dirs; drop them so the restored tree matches the pin.
            shutil.rmtree(root / ".generated", ignore_errors=True)
            for cache in root.rglob("__pycache__"):
                shutil.rmtree(cache, ignore_errors=True)
        self.assertEqual(contents(root), original)
        self.assertEqual(self.observe(root), baseline)
        self.assertEqual(self.missing_approval(root), refusal)
        self.assertEqual(contents(root), original)

    @unittest.skipUnless(os.environ.get("TM7_MARKETING_REPO"), "requires pinned Astrid Marketing source")
    def test_pinned_adoption_and_rollback(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve() / "export"
            root.mkdir()
            self.shim = otto_bin(root.parent)
            export_pin(os.environ["TM7_MARKETING_REPO"], root)
            self.rehearse(root)


if __name__ == "__main__":
    unittest.main()
