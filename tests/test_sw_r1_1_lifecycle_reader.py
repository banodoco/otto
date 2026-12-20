"""Focused proof for the ``software.lifecycle`` pack normaliser (SW R1.1, slice 1).

Exercises the Lead's confirmed reader contract: strip unedited starter
placeholders, map across all three pack documents, keep ``Depends on = "—"``,
support multi-line bold blocks, and surface unchecked owner decisions as
findings -- on a real authored pack, not a fixture dict.
"""
import tempfile
import unittest
from pathlib import Path

from otto.software_lifecycle import (bold_fields, is_placeholder,
                                     normalise_pack, owner_decision_findings,
                                     pack_revision)

PACK = Path(__file__).resolve().parent.parent / "templates" / "project"


class PlaceholderTests(unittest.TestCase):
    def test_unedited_starter_values_are_placeholders(self):
        self.assertTrue(is_placeholder("Pending — No run is authorized."))
        self.assertTrue(is_placeholder("TBD"))
        self.assertTrue(is_placeholder("—"))
        self.assertTrue(is_placeholder(""))
        self.assertFalse(is_placeholder("queued"))

    def test_shipped_starter_pack_exposes_no_populated_field(self):
        # The unedited shipped starter must refuse, not populate: every
        # authored value is still a Pending placeholder.
        text = (PACK / "inputs.md").read_text()
        fields = bold_fields(text)
        for key in ("scope", "prior-art", "completion", "review-rounds", "run-start"):
            self.assertNotIn(key, fields)


class BoldFieldTests(unittest.TestCase):
    def test_multi_line_bold_block_is_one_value(self):
        text = ("# Inputs\n\n"
                "**Scope decision:** Deliver the loader.\n"
                "Second line of the same value.\n\n"
                "**Review rounds:** one\n")
        fields = bold_fields(text)
        self.assertEqual(fields["scope"], "Deliver the loader.\nSecond line of the same value.")
        self.assertEqual(fields["review-rounds"], "one")

    def test_unknown_label_is_slugged_not_dropped(self):
        self.assertEqual(bold_fields("**Owner selected:** yes")["owner-selected"], "yes")


class NormaliseTests(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.root = Path(self._dir.name)
        pack = self.root / "projects" / "alpha"
        pack.mkdir(parents=True)
        (pack / "plan.md").write_text(
            "# Alpha\n\n**Status:** active\n**Owner:** manager-1\n\n"
            "## Completion\n\nConsumer loads the pack.\n")
        (pack / "inputs.md").write_text(
            "# Inputs\n\n**Scope decision:** lib\n**Prior art:** existing interface\n\n"
            "## Owner decisions\n\n- [ ] Choose the integration boundary\n- [x] Done one\n")
        (pack / "tasks.md").write_text(
            "# Tasks\n\n**Test inventory:** unit tests\n\n"
            "| Task / outcome | Route | Depends on | Scope | Focused proof | Progress |\n"
            "| --- | --- | --- | --- | --- | --- |\n"
            "| A-1 Build | N | — | lib | test build | [ ] |\n"
            "| A-2 Ship | N | A-1 | lib | test ship | [ ] |\n")
        self.pack = pack

    def tearDown(self):
        self._dir.cleanup()

    def test_maps_all_three_documents(self):
        fields, _ = normalise_pack(self.root, "project:alpha")
        self.assertEqual(fields["status"], "active")
        self.assertEqual(fields["owner"], "manager-1")
        self.assertEqual(fields["scope"], "lib")
        self.assertEqual(fields["prior-art"], "existing interface")
        self.assertEqual(fields["test-inventory"], "unit tests")

    def test_depends_on_dash_is_a_valid_populated_value(self):
        fields, _ = normalise_pack(self.root, "project:alpha")
        self.assertEqual(fields["task:A-1:depends"], "—")
        self.assertEqual(fields["task:A-2:depends"], "A-1")

    def test_unchecked_owner_decision_is_a_finding(self):
        fields, findings = normalise_pack(self.root, "project:alpha")
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0].code, "pending-scope")
        self.assertEqual(findings[0].source, "projects/alpha/inputs.md#owner-decisions")

    def test_revision_is_stable_and_content_addressed(self):
        before = pack_revision(self.pack)
        (self.pack / "tasks.md").write_text((self.pack / "tasks.md").read_text() + "\n")
        self.assertNotEqual(before, pack_revision(self.pack))
        self.assertEqual(pack_revision(self.pack), pack_revision(self.pack))


if __name__ == "__main__":
    unittest.main()
