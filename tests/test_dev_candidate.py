"""The fixture may change the candidate catalogue only on a test copy."""
from dataclasses import asdict
import tomllib
import unittest

from otto.config import load_workspace
from otto.ids import LocatedError
from otto.templates import organisation_selection, workspace_packs
from tests.dev_candidate import DEV, candidate_dev, prepare_candidate_dev


class CandidateSelectionTests(unittest.TestCase):
    def test_refuses_real_declaration_even_through_a_link(self):
        original = (DEV / "otto.toml").read_bytes()
        with self.assertRaisesRegex(ValueError, "separate fixture"):
            prepare_candidate_dev(DEV)
        root = candidate_dev(self)
        alias = root.parent / "alias"
        alias.symlink_to(DEV, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "separate fixture"):
            prepare_candidate_dev(alias)
        self.assertEqual((DEV / "otto.toml").read_bytes(), original)

    def test_a_stale_fixture_is_rejected_until_explicitly_prepared(self):
        root = candidate_dev(self)
        path = root / "otto.toml"
        selected = organisation_selection("software", packs=workspace_packs(root))
        expected = tomllib.loads((DEV / "otto.toml").read_text())
        expected["organisation"] = asdict(selected)
        text = path.read_text()
        path.write_text(text.replace(selected.sha256, "0" * 64))
        with self.assertRaisesRegex(LocatedError, "sha256 does not match"):
            load_workspace(root)
        prepare_candidate_dev(root)
        self.assertEqual(path.read_text(), text)
        self.assertEqual(tomllib.loads(text), expected)
        self.assertEqual(load_workspace(root).config.organisation, selected)
