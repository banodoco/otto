"""TP-4: the shipped triage procedure is a valid agent reference."""

from pathlib import Path
import shutil
import tempfile
import unittest

from skills.empty_package import empty_package

from otto.skills import SkillConfig
from otto.skills.builder import expected_packages
from otto.skills.documents import discover_documents


STARTER = Path(__file__).resolve().parents[1] / "otto" / "starter"


class TriageDocumentTests(unittest.TestCase):
    def test_starter_triage_is_discoverable_and_does_not_block_skill_build(self):
        empty_package(self)
        # Exercise the actual authored starter file, copied into a fresh
        # workspace as otto new will do. No replacement fixture or metadata.
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            agent = root / "agent"
            agent.mkdir()
            shutil.copyfile(STARTER / "agent" / "triage.md", agent / "triage.md")
            config = SkillConfig("sample-", Path("agent"), Path(".generated/skills"))
            docs = discover_documents(root, config)
            self.assertEqual(len(docs), 1)
            doc = docs[0]
            self.assertEqual(doc.relative, Path("triage.md"))
            self.assertEqual(doc.title, "Triage an issue")
            self.assertTrue(doc.description)
            self.assertEqual(doc.kind, "reference")
            self.assertFalse(doc.skill)
            # Same discovery/validation path as the real skills builder.
            self.assertEqual(expected_packages(root, config), {})


if __name__ == "__main__":
    unittest.main()
