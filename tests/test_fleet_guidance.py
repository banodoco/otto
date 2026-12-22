"""Check managed dispatch navigation in skills generated outside Otto dev."""
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from otto.config import load_skill_config
from otto.skills.builder import expected_packages
from otto.skills.documents import read_document


class FleetGuidanceTests(unittest.TestCase):
    def test_roles_link_to_the_shared_dispatch_procedure(self):
        root = Path(self.enterContext(TemporaryDirectory())).resolve()
        (root / "otto.toml").write_text(
            'version = 1\n[workspace]\nname = "demo"\nskill_namespace = "demo-"\n',
            encoding="utf-8",
        )
        # No organisation is declared here, so name the roles this fixture builds.
        config = replace(load_skill_config(root), activation=frozenset({
            "otto:roles/orchestrator", "otto:roles/manager", "otto:roles/worker"}))
        packages = expected_packages(root, config)
        guide = read_document(root, config, "otto:workstreams/release-lane-delivery").body
        for role, section in (("orchestrator", "Programmatic dispatch"),
                              ("manager", "Managed worker brief"),
                              ("worker", "Managed worker brief")):
            with self.subTest(role=role):
                skill, _ = packages[f"otto-{role}"]
                anchor = section.lower().replace(" ", "-")
                self.assertIn(f"(repo/guidance/workstreams/release-lane-delivery.md#{anchor})", skill)
                self.assertIn(f"#### {section}\n", guide)
