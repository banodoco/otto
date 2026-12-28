"""C7b software adoption: wheel contents, nested-only indexes, overlays, legacy schema.

The four upstream fixes Astra 6.3 needs:

1. ``otto.runtime`` is listed in ``[tool.setuptools] packages`` so a built wheel
   actually ships ``otto/runtime/*`` (#506);
2. ``workstream_index_views`` advertises a glob only for a folder the workspace
   authors, so a nested-only repository keeps its indexes and affected-mode CI;
3. ``[guidance.overlays]`` adds named, additive guidance composition: the
   organisation's ``replaceable`` whitelist stays narrow, composition order is
   deterministic, every target must be a known upstream document, and
   ``otto upgrade`` preserves overlays but refuses an orphaned target;
4. an explicit ``[[record_kinds]]`` + ``[ids.*]`` schema replaces an
   organisation's inherited compact defaults atomically, while a workspace
   that authors its own ``[kinds.*]`` beside an explicit schema is still
   refused as a mixed dialect.
"""
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
from io import StringIO
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unittest
from unittest.mock import patch
import zipfile

from otto import cli, config, templates
from otto.config import _read_validator, load_workspace, upgrade_declaration
from otto.skills import SkillConfig
from otto.skills.documents import discover_documents
from otto.views import workstream_index_views
from skills.empty_package import empty_package

PLAN = "guidance/workstreams/plan.md"


class CheckoutTestCase(unittest.TestCase):
    """Shared CLI, scratch-repo and declaration helpers."""

    def command(self, *args, status=0):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cli.main(list(map(str, args)))
        self.assertEqual(code, status, (args, err.getvalue(), out.getvalue()[:800]))
        return err.getvalue() or out.getvalue()

    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.outer = Path(scratch.name).resolve()

    def software_workspace(self, name="work"):
        repo = self.outer / name
        repo.mkdir()
        subprocess.run(["git", "init", "-q", str(repo)], check=True)
        root = repo / "workspace"
        self.command("new", root, "--template", "software")
        return root

    def declare(self, root, overlays):
        """Append a ``[guidance.overlays]`` table naming fragments in order."""
        lines = ["", "[guidance.overlays]"]
        for name, target, source in overlays:
            lines.append(f'"{name}" = {{ target = "{target}", '
                         f'source = "{Path(source).relative_to(root).as_posix()}" }}')
        declaration = root / "otto.toml"
        declaration.write_text(declaration.read_text() + "\n".join(lines) + "\n")


class WheelPackageTests(CheckoutTestCase):
    def test_built_wheel_ships_the_declared_packages(self):
        # ``otto.runtime`` (#506) and ``otto.controller`` (P4-6b / owner Finding
        # 4.1) must both be declared *and* present in a real built wheel: a
        # ``pip install`` of the distribution must ship the leaf, not only the
        # declaration that lists it.
        project = Path(config.__file__).resolve().parents[1]
        pyproject = tomllib.loads((project / "pyproject.toml").read_text(encoding="utf-8"))
        declared = pyproject["tool"]["setuptools"]["packages"]
        self.assertIn("otto.runtime", declared)
        self.assertIn("otto.controller", declared)
        runtime_modules = sorted(path.name for path in (project / "otto/runtime").glob("*.py"))
        controller_modules = sorted(path.name for path in (project / "otto/controller").glob("*.py"))
        self.assertIn("__init__.py", runtime_modules)
        self.assertIn("__init__.py", controller_modules)

        # Build the real wheel from a staged copy: the assertion is about the
        # distribution's contents, not only about the declaration that lists it.
        stage = Path(tempfile.mkdtemp(prefix="otto-wheel-stage-"))
        self.addCleanup(shutil.rmtree, stage, True)
        for name in ("pyproject.toml", "README.md", "LICENSE"):
            shutil.copyfile(project / name, stage / name)
        for name in ("otto", "guidance", "templates", "docs"):
            shutil.copytree(project / name, stage / name,
                            ignore=shutil.ignore_patterns("__pycache__"))
        wheelhouse = stage / "wheelhouse"
        wheelhouse.mkdir()
        subprocess.run([sys.executable, "-c",
                        "import sys, setuptools.build_meta as build; print(build.build_wheel(sys.argv[1]))",
                        str(wheelhouse)], cwd=stage, check=True, capture_output=True)
        wheel, = wheelhouse.glob("*.whl")
        names = set(zipfile.ZipFile(wheel).namelist())
        for module in runtime_modules:
            self.assertIn(f"otto/runtime/{module}", names)
        for module in controller_modules:
            self.assertIn(f"otto/controller/{module}", names)
        # The leaf's deployment surface ships with it, so a pinned release can be
        # deployed from the installed distribution, not only from a checkout.
        self.assertIn("otto/controller/deploy/install.sh", names)


class NestedOnlyIndexTests(CheckoutTestCase):
    """A repository whose streams live only under ``roles/<role>/``."""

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

## Shared workstreams

<!-- shared-workstreams:start -->
<!-- shared-workstreams:end -->
"""

    CATALOG = """---
description: Navigate the authored documents.
---

# Documents

<!-- shared-workstreams:start -->
<!-- shared-workstreams:end -->
"""

    STREAM = """---
description: Perform an independently useful procedure.
---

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

    def setUp(self):
        super().setUp()
        empty_package(self)
        self.root = self.outer / "nested"
        self.root.mkdir()
        self.config = SkillConfig("demo-", Path("instructions"), Path(".generated/skills"))
        (self.root / "otto.toml").write_text(
            'version = 1\n[workspace]\nname = "demo"\nskill_namespace = "demo-"\n'
            '[paths]\nagent = "instructions"\n', encoding="utf-8")
        self.write("README.md", self.CATALOG)
        self.write("roles/designer.md", self.ROLE.format(title="Designer"))
        self.write("roles/designer/review.md", self.STREAM.format(title="Review"))

    def write(self, name, body):
        path = self.root / self.config.source_root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")
        return path

    def test_nested_only_repo_declares_only_existing_glob_sources(self):
        self.assertFalse((self.root / "instructions/workstreams").exists())
        self.assertFalse((self.root / "instructions/shared/workstreams").exists())
        declared, errors = workstream_index_views(self.root, self.config)
        self.assertEqual(errors, [])
        self.assertTrue(declared)
        for view in declared:
            for source in view.sources:
                self.assertTrue((self.root / source).parent.is_dir(), (view.name, source))
        nested = [view for view in declared if view.name == "workstream-index-designer"]
        self.assertEqual([view.sources for view in nested],
                         [("instructions/roles/designer/*.md",)])
        self.assertEqual([view.sources for view in declared
                          if view.region == "shared-workstreams"], [(), ()])

        # A workspace that does author the shared folder keeps its glob.
        (self.root / "instructions/shared/workstreams").mkdir(parents=True)
        self.write("shared/workstreams/shared.md", self.STREAM.format(title="Shared"))
        declared, errors = workstream_index_views(self.root, self.config)
        self.assertEqual(errors, [])
        for view in declared:
            if view.region == "shared-workstreams":
                self.assertIn("instructions/shared/workstreams/*.md", view.sources)


class OverlayTests(CheckoutTestCase):
    def add_fragment(self, root, name, body):
        path = root / "overlays" / f"{name}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")
        return path

    def declared(self, root, overlays):
        """Declare overlays, regenerate the affected skills, then verify."""
        self.declare(root, overlays)
        self.command("--root", root, "skills", "build")
        self.command("--root", root, "check")

    def test_named_overlays_compose_additively_and_keep_replaceable_narrow(self):
        root = self.software_workspace()
        declared = templates.organisation_templates()["software"].replaceable
        # The declared inventory is normalised onto the workspace's skill config,
        # so the configuration reader and the renderer share one source of truth.
        self.assertEqual(load_workspace(root).skill_config.replaceable,
                         frozenset(declared))
        self.assertEqual(len(declared), 14)
        zeta = self.add_fragment(root, "zeta", "# Scoped check\n\nRe-read the owner brief.\n")
        alpha = self.add_fragment(root, "alpha", "# Alpha note\n\nAlpha sorts first.\n")
        # Declared out of order on purpose: composition is by name, not author order.
        self.declared(root, [("zeta", "otto:workstreams/plan", zeta),
                             ("alpha", "otto:workstreams/plan", alpha),
                             ("stand-up-note", "otto:stand-up", zeta)])
        workspace = load_workspace(root)
        self.assertEqual([name for name, _, _ in workspace.config.skills.overlays],
                         ["alpha", "stand-up-note", "zeta"])

        # Additive: the packaged document stays effective and its own text survives.
        show = json.loads(self.command("--root", root, "guidance", "show",
                                       "otto:workstreams/plan", "--json"))
        self.assertIn("## Overlay: alpha", show["body"])
        self.assertIn("## Overlay: zeta", show["body"])
        self.assertLess(show["body"].index("## Overlay: alpha"),
                        show["body"].index("## Overlay: zeta"))
        self.assertIn("Re-read the owner brief.", show["body"])
        self.assertIn("Procedure", show["body"])
        inventory = {doc.canonical_id: doc for doc in discover_documents(root, workspace.skill_config)}
        self.assertIsNone(inventory["otto:workstreams/plan"].replaced_by)
        # A non-replaceable upstream document still accepts an overlay.
        self.assertIn("Re-read the owner brief.",
                      json.loads(self.command("--root", root, "guidance", "show",
                                              "otto:stand-up", "--json"))["body"])

    def test_overlays_are_preserved_by_upgrade_and_orphans_are_refused(self):
        root = self.software_workspace("adopted")
        source = self.add_fragment(root, "scoped-check", "# Scoped check\n\nRe-read the brief.\n")
        self.declared(root, [("scoped-check", "otto:workstreams/plan", source)])
        text = (root / "otto.toml").read_text(encoding="utf-8")
        current = templates.organisation_bundle("software")

        landed = replace(templates.organisation_templates()["software"], version="2")
        with patch.object(templates, "ORGANISATION_CATALOGUE", {"software": landed}):
            proposed = templates.organisation_bundle("software")
        before, after, edited = upgrade_declaration(root, text, current, proposed, None)
        self.assertEqual(before.config.skills.overlays, after.config.skills.overlays)
        self.assertTrue(after.config.skills.overlays)
        self.assertIn(b"[guidance.overlays]", edited)
        self.assertIn(b'scoped-check', edited)

        # A pin that stops shipping the target is an orphan, not a silent no-op.
        trimmed = replace(templates.organisation_templates()["software"], version="2",
                          project_templates=(), documents=("guidance/settings.md",))
        with patch.object(templates, "ORGANISATION_CATALOGUE", {"software": trimmed}):
            orphaned = templates.organisation_bundle("software")
        with self.assertRaisesRegex(ValueError, "orphan"):
            upgrade_declaration(root, text, current, orphaned, None)

    def test_unknown_or_unsafe_overlays_are_refused(self):
        root = self.software_workspace("bad")
        fragment = self.add_fragment(root, "check", "# Check\n")
        self.declare(root, [("check", "otto:workstreams/absent", fragment)])
        self.assertIn("orphan", self.command("--root", root, "check", status=1))

        declaration = root / "otto.toml"
        declaration.write_text(declaration.read_text().replace(
            "otto:workstreams/absent", "workstreams/plan"))
        self.assertIn("must target a packaged guidance document",
                      self.command("--root", root, "check", status=1))

        # A fragment inside the guidance tree would be a second identity for the
        # same bytes, so it is refused rather than discovered twice.
        inside = root / "agent/overlays/inside.md"
        inside.parent.mkdir(parents=True, exist_ok=True)
        inside.write_text("# Inside\n", encoding="utf-8")
        declaration.write_text(declaration.read_text().replace(
            "workstreams/plan", "otto:workstreams/plan").replace(
            "overlays/check.md", "agent/overlays/inside.md"))
        self.assertIn("outside the guidance source root",
                      self.command("--root", root, "check", status=1))


class LegacySchemaAdoptionTests(CheckoutTestCase):
    """An existing legacy schema adopts ``organisation = "software"``."""

    def adopted(self, extra="", organisation=True):
        root = self.outer / "legacy"
        root.mkdir(exist_ok=True)
        (root / "notes").mkdir(exist_ok=True)
        selection = templates.organisation_selection("software")
        table = ""
        if organisation:
            table = (f'\n[organisation]\nname = "software"\nversion = "{selection.version}"\n'
                     f'sha256 = "{selection.sha256}"\n')
        (root / "otto.toml").write_text(
            'version = 1\n\n[workspace]\nname = "legacy"\nskill_namespace = "legacy-"\n\n'
            '[paths]\nnotes = "notes"\n\n'
            '[[record_kinds]]\nname = "note"\nroot = "notes"\nfiles = ["*.md"]\nreader = "headers"\n\n'
            '[ids.note]\npolicy = "slug"\nsource = "stem"\n'
            + extra
            + "\n" + table, encoding="utf-8")
        return root

    def test_explicit_schema_replaces_inherited_compact_defaults_atomically(self):
        root = self.adopted()
        workspace = load_workspace(root, validate_registrations=False)
        # The inherited release/lane defaults are gone as one unit; the explicit
        # schema is the only one left, with no derived ids or paths surviving.
        self.assertEqual([kind.name for kind in workspace.record_kinds], ["note"])
        self.assertEqual(set(workspace.ids), {"note"})
        self.assertNotIn("kinds.release", workspace.paths)
        self.assertNotIn("kinds.lane", workspace.paths)
        self.assertEqual(workspace.config.organisation,
                         templates.organisation_selection("software"))

    def test_workspace_authored_compact_kinds_still_reject_the_mixed_dialect(self):
        root = self.adopted(extra='\n[kinds.extra]\nname = "extras"\nfiles = ["extras/*.md"]\n')
        with self.assertRaisesRegex(ValueError, "kinds cannot be combined with record_kinds"):
            _read_validator(root).declaration()

    def test_partial_schema_still_rejects_the_mixed_dialect(self):
        # The atomic override is exactly ``[[record_kinds]]`` + ``[ids.*]``:
        # a lone explicit table cannot silently inherit the other half.
        root = self.adopted()
        declaration = root / "otto.toml"
        declaration.write_text(declaration.read_text().replace(
            '[ids.note]\npolicy = "slug"\nsource = "stem"\n', ""))
        with self.assertRaisesRegex(ValueError, "kinds cannot be combined with record_kinds"):
            _read_validator(root).declaration()

    def complete(self, name, paths, root, *, organisation=True):
        """A complete ``otto new`` workspace whose declaration is the legacy pair."""
        workspace = self.outer / name
        self.command("new", workspace, "--without-vision")
        selection = templates.organisation_selection("software")
        table = "" if not organisation else (
            f'\n[organisation]\nname = "software"\nversion = "{selection.version}"\n'
            f'sha256 = "{selection.sha256}"\n')
        (workspace / "otto.toml").write_text(
            'version = 1\n\n[workspace]\nname = "%s"\nskill_namespace = "%s-"\n\n'
            '[check_policies.skill-packages-current]\nallow_missing_output = true\n\n'
            '[paths]\n%s\n\n'
            '[[record_kinds]]\nname = "note"\nroot = "%s"\nfiles = ["*.md"]\nreader = "headers"\n\n'
            '[ids.note]\npolicy = "slug"\nsource = "stem"\n%s'
            % (name, name, paths, root, table), encoding="utf-8")
        return workspace

    def test_explicit_schema_takes_the_inherited_relations_with_it(self):
        # R1.3 (PR #587) P1: composing the organisation's relation kinds beside
        # an explicit legacy schema left ``has-lane`` naming an undeclared
        # ``release``, so ``otto check`` failed with "relation has-lane names
        # unknown record kind 'release'" on a workspace that passed before the
        # organisation was selected. The defaults are replaced as one unit —
        # the compact kinds and the relations that run between them.
        root = self.complete("relations-adopted", 'notes = "notes"', "notes")
        (root / "notes").mkdir()
        workspace = load_workspace(root)
        self.assertEqual([kind.name for kind in workspace.record_kinds], ["note"])
        self.assertEqual(workspace.relation_kinds, ())
        self.command("--root", root, "check")

    def test_explicit_schema_owes_every_root_it_names(self):
        # R1.3 (PR #587) P1: the organisation-supplied folder allowance leaked
        # into an explicit legacy schema, so a root the schema itself named was
        # accepted while missing on disk. It is refused, with and without a
        # selected organisation.
        for label, organisation in (("adopted", True), ("plain", False)):
            with self.subTest(organisation=label):
                root = self.complete(f"root-owed-{label}",
                                     '"kinds.project" = "missing-dir"', "kinds.project",
                                     organisation=organisation)
                with self.assertRaisesRegex(
                        ValueError, "paths.kinds.project must name a directory"):
                    _read_validator(root).declaration()

    def test_authored_kind_shadowing_a_default_is_still_refused(self):
        # R1.3 (PR #587) P1: a compact ``[kinds.<name>]`` the workspace writes
        # itself beside an explicit ``[[record_kinds]]`` schema was dropped
        # whenever its name happened to match an organisation default
        # (``release``, ``project``), silently discarding authored policy
        # instead of refusing the mixed dialect at its line. The atomic
        # replacement is only for the organisation's *composed* defaults.
        for label, kind in (
                ("release", '[kinds.release]\nname = "my-releases"\nfiles = ["my-releases/*.md"]\n'),
                ("project", '[kinds.project]\nname = "projects"\nfolder = "projects"\n'),
                ("empty", "[kinds]\n")):
            with self.subTest(kind=label):
                root = self.adopted(extra="\n" + kind)
                with self.assertRaisesRegex(
                        ValueError, "kinds cannot be combined with record_kinds"):
                    _read_validator(root).declaration()

    def test_authored_relation_survives_a_default_name_collision(self):
        # R1.3 (PR #587) P1: replacing the composed defaults also dropped a
        # ``[[relation_kinds]]`` the workspace authored itself whenever its name
        # matched a default (``has-lane``), deleting real authored policy. The
        # workspace's own relation is kept; only the organisation's composed
        # ``includes-project`` goes.
        root = self.adopted(extra='\n[[relation_kinds]]\nname = "has-lane"\n'
                                  'sources = ["note"]\ntargets = ["note"]\nroles = ["owns"]\n')
        workspace = load_workspace(root)
        self.assertEqual([relation["name"] for relation in workspace.relation_kinds],
                         ["has-lane"])
        self.assertEqual(workspace.relation_kinds[0]["targets"], ("note",))
        self.assertEqual([kind.name for kind in workspace.record_kinds], ["note"])


if __name__ == "__main__":
    unittest.main()
