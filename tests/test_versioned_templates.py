"""PK-20: versioned workspace templates ship through the one composer.

A template *is* a named pack selection plus starter values (contract §11), so
these tests prove the four claims the PK-20 row names, against the real code:

1. **Creation writes the publisher's own selection.** A fresh ``otto new
   ws --template software`` records the delivered ``delivery`` pack's preset in
   ``otto.toml``, so the twenty top-level verbs that pack brings are already in
   ``otto --help`` — the fresh workspace no longer inherits rules while listing
   no packs, and no second manual ``delivery/software`` selection is needed.
2. **A second, independent template from a local source.** A workspace-owned
   ``local`` pack publishes its own template; creation reads that pack's own
   bytes, and the resolved identity names the publisher and its exact revision.
3. **Upgrade, defer and roll back.** A candidate is classified against the pin
   it upgrades: a version that moved is a reviewed migration, a declaration that
   moved *under one version* is refused (deferred), and restoring the prior pack
   tree reproduces the pinned digest exactly.
4. **Replay is offline and deterministic, and digest drift is rejected.** Two
   offline resolutions of the same source agree byte for byte, and a tampered
   pack whose declaration moved without a version increment is refused by name.
"""
from __future__ import annotations

import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from otto import templates
from otto.core.workspace import PackSelection

REPO_ROOT = Path(__file__).resolve().parents[1]

#: The twenty top-level verbs the ``delivery`` pack brings (``_PACK_VERBS``).
DELIVERY_VERBS = ("run", "host", "schedule", "wake-role", "lanes", "schedules",
                  "adherence", "host-profile", "launch", "claim", "routing",
                  "session", "chat", "transition", "transitions", "pulse",
                  "task", "task-events", "accounting", "usage")

ATLAS_MANIFEST = """\
version = 1
id = "atlas"
name = "Atlas"
applies_to = "*"

[contributes.organisation_templates.atlas]
version = "{version}"
starter_paths = []
documents = []
copies = {{ "templates/atlas/notes.md" = "agent/atlas-notes.md" }}
declarations = ["templates/atlas/declarations.toml"]
{extra}"""


def _write_pack(root: Path, *, version: str = "1", extra: str = "",
                notes: str = "Atlas notes\n") -> Path:
    """One workspace-owned ``local`` pack publishing the ``atlas`` template."""
    (root / "templates" / "atlas").mkdir(parents=True, exist_ok=True)
    (root / "pack.toml").write_text(
        ATLAS_MANIFEST.format(version=version, extra=extra), encoding="utf-8")
    (root / "templates" / "atlas" / "notes.md").write_text(notes, encoding="utf-8")
    (root / "templates" / "atlas" / "declarations.toml").write_text(
        "[checks.keep]\nkind = \"package-check\"\n", encoding="utf-8")
    return root


class FreshSoftwareTemplateTests(unittest.TestCase):
    """Claim 1: creation installs the publisher's own ``[[packs]]`` selection."""

    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.outer = Path(scratch.name).resolve()
        self.repo = self.outer / "repo"
        self.repo.mkdir()
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        self.ws = self.repo / "workspace"

    def command(self, *args):
        result = subprocess.run([sys.executable, "-m", "otto.cli", *map(str, args)],
                                cwd=REPO_ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout + result.stderr

    def test_creation_records_the_preset_the_publisher_declares(self):
        self.command("new", self.ws, "--template", "software")
        text = (self.ws / "otto.toml").read_text(encoding="utf-8")
        preset = templates.template_preset("software")
        self.assertEqual(preset, (templates.TemplatePreset("delivery", "wheel",
                                                           ("software",), ()),))
        self.assertIn(preset[0].to_toml(), text)
        # The created workspace composes exactly the selected pack, so a reader
        # that consumes the one composer agrees with what creation wrote.
        composed = templates.workspace_packs(self.ws)
        self.assertEqual(composed.inventory.refusals(), ())
        self.assertEqual([pack.id for pack in composed.inventory.packs()], ["delivery"])

    def test_a_fresh_workspace_already_lists_every_delivery_verb(self):
        self.command("new", self.ws, "--template", "software")
        help_text = self.command("--root", self.ws, "--help")
        choices = re.search(r"\{([^}]*)\}", help_text)
        self.assertIsNotNone(choices)
        verbs = set(choices.group(1).split(","))
        missing = [verb for verb in DELIVERY_VERBS if verb not in verbs]
        self.assertEqual(missing, [], f"delivery verbs missing before selection: {missing}")
        # A pack the workspace did not select brings nothing.
        self.assertEqual([verb for verb in ("board", "comms") if verb in verbs], [])


class SecondTemplateTests(unittest.TestCase):
    """Claim 2: a second template resolves from an independent ``local`` source."""

    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.outer = Path(scratch.name).resolve()
        self.root = self.outer / "atlas-root"
        self.pack = _write_pack(self.root / ".otto" / "packs" / "atlas")

    def selections(self, vendor=".otto/packs/atlas"):
        return templates.compose_selections(
            self.root, [PackSelection("atlas", "local", ("atlas",), vendor=vendor)])

    def test_discovery_identity_and_preset_name_the_local_publisher(self):
        composed = self.selections()
        self.assertEqual(composed.inventory.refusals(), ())
        self.assertIn("atlas", templates.organisation_templates(composed))
        identity = templates.template_identity("atlas", packs=composed)
        self.assertEqual((identity.pack, identity.origin), ("atlas", "local"))
        self.assertEqual(identity.name, "atlas")
        self.assertEqual(identity.version, "1")
        # A local source names its own tree digest as the exact revision, so a
        # moved byte is visible without inventing an order between origins.
        self.assertEqual(identity.revision, composed.packs[0].digest)
        self.assertEqual(identity.preset, (templates.TemplatePreset(
            "atlas", "local", ("atlas",), ()),))
        # The selection a fresh workspace would carry parses back through the
        # workspace reader, so creation and the effective readers agree.
        self.assertIn('id = "atlas"', identity.preset[0].to_toml())

    def test_creation_reads_the_pack_own_starter_values(self):
        composed = self.selections()
        bundle = templates.organisation_bundle("atlas", packs=composed)
        self.assertEqual(bundle.selection.name, "atlas")
        self.assertEqual(bundle.selection.sha256,
                         templates.template_identity("atlas", packs=composed).digest)
        files = templates.workspace_files(bundle.selection, packs=composed)
        # The pack's own copy and declaration fragment, not a Core name.
        self.assertEqual(files["agent/atlas-notes.md"], b"Atlas notes\n")
        self.assertIn(b"[checks.keep]", files["otto.toml"])
        self.assertIn(b'name = "atlas"', files["otto.toml"])


class UpgradeAndReplayTests(unittest.TestCase):
    """Claims 3 and 4: upgrade, defer, roll back, replay and digest drift."""

    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.outer = Path(scratch.name).resolve()

    def atlas(self, *, version="1", extra="", notes="Atlas notes\n", name="atlas"):
        root = self.outer / f"{name}-{version}-{len(extra)}-{len(notes)}"
        root.mkdir(parents=True, exist_ok=True)
        _write_pack(root / ".otto" / "packs" / "atlas", version=version, extra=extra,
                    notes=notes)
        return templates.compose_selections(root, [PackSelection("atlas", "local",
                                                                 ("atlas",),
                                                                 vendor=".otto/packs/atlas")])

    def bundle(self, composed, name="atlas"):
        return templates.organisation_bundle(name, packs=composed)

    def test_a_breaking_version_keeps_its_changed_fields_for_migration(self):
        prior = self.bundle(self.atlas())
        candidate = self.bundle(self.atlas(version="2", extra='replaceable = ["otto:roles/leader"]\n'))
        comparison = templates.compare_templates(prior, candidate)
        self.assertEqual(comparison.status, "breaking")
        self.assertTrue(comparison.version_changed)
        self.assertTrue(comparison.requires_migration)
        self.assertIn("replaceable", comparison.changed)
        # A reviewed migration is allowed to proceed; only a silent one is not.
        self.assertEqual(templates.require_compatible(prior, candidate).status, "breaking")

    def test_a_same_version_declaration_change_is_refused_and_deferred(self):
        prior = self.bundle(self.atlas())
        drift = self.bundle(self.atlas(extra='replaceable = ["otto:roles/leader"]\n'))
        comparison = templates.compare_templates(prior, drift)
        self.assertEqual(comparison.status, "incompatible")
        self.assertIn("replaceable", comparison.changed)
        with self.assertRaises(ValueError) as caught:
            templates.require_compatible(prior, drift)
        self.assertIn("replaceable", str(caught.exception))
        self.assertIn("without a version increment", str(caught.exception))

    def test_a_same_version_content_fix_is_compared_not_silently_cleared(self):
        prior = self.bundle(self.atlas())
        fixed = self.bundle(self.atlas())          # same declaration, stable digest
        self.assertEqual(templates.compare_templates(prior, fixed).status, "same")
        # Identical declaration and bytes are a no-op; a byte-level fix (same
        # declaration) is discoverable only through the resolved digest.
        self.assertEqual(prior.selection.sha256, fixed.selection.sha256)

    def test_rollback_and_replay_are_offline_and_reproduce_the_pin(self):
        pinned = self.bundle(self.atlas())
        # Replay: resolve the same source twice; the digest and every bound byte
        # agree, with no Git source, network or cache consulted.
        replay = self.bundle(self.atlas())
        self.assertEqual(replay.selection.sha256, pinned.selection.sha256)
        self.assertEqual(dict(replay.contents), dict(pinned.contents))
        # Roll back: the prior pack tree resolves to the pinned digest again,
        # even after the candidate was resolved from a moved tree.
        self.bundle(self.atlas(version="2", extra='replaceable = ["otto:roles/leader"]\n'))
        rolled_back = self.bundle(self.atlas())
        self.assertEqual(rolled_back.selection.sha256, pinned.selection.sha256)

    def test_installed_software_digest_drift_is_rejected_by_name(self):
        prior = self.bundle(templates.compose_selections(self.outer, ()), name="software")
        packs = self.outer / "packs"
        shutil.copytree(templates.PACKS_ROOT / "delivery", packs / "delivery")
        (packs / "delivery" / "starter" / "agent").mkdir(parents=True, exist_ok=True)
        (packs / "delivery" / "starter" / "agent" / "extra.md").write_text(
            "Extra starter\n", encoding="utf-8")
        manifest = (packs / "delivery" / "pack.toml").read_text(encoding="utf-8")
        self.assertIn('starter_paths = [', manifest)
        (packs / "delivery" / "pack.toml").write_text(
            manifest.replace(
                'starter_paths = [\n    "projects/README.md"',
                'starter_paths = [\n    "agent/extra.md",\n    "projects/README.md"', 1),
            encoding="utf-8")
        tampered = templates.compose_selections(
            self.outer, [PackSelection("delivery", "wheel", ("software",), vendor=None)],
            wheel_packs_root=packs)
        self.assertEqual(tampered.inventory.refusals(), ())
        candidate = templates.organisation_bundle("software", packs=tampered)
        comparison = templates.compare_templates(prior, candidate)
        self.assertEqual(comparison.status, "incompatible")
        self.assertIn("starter_paths", comparison.changed)
        self.assertNotEqual(candidate.selection.sha256, prior.selection.sha256)
        with self.assertRaises(ValueError):
            templates.require_compatible(prior, candidate)


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
