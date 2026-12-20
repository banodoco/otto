"""Focused proof for the packaged ``software.lifecycle`` reader (SW R1.1).

Exercises the Lead's confirmed reader contract: strip unedited starter
placeholders, map across all three pack documents, keep ``Depends on = "—"``,
support multi-line bold blocks, and surface unchecked owner decisions as
findings -- on a real authored pack, not a fixture dict. The installed-selection
tests bind the reader through ``rules = "packaged:software"`` and drive the
declared ``project-ready`` transition through the ordinary entry point.
"""
import re
import tempfile
import unittest
from pathlib import Path

from otto.config import load_workspace
from otto.declarations import load_rule_registry
from otto.software_lifecycle import (bold_fields, is_placeholder,
                                     normalise_pack, owner_decision_findings,
                                     pack_revision, read_lifecycle)
from otto.transitions import invoke

REPO = Path(__file__).resolve().parent.parent
STARTER = REPO / "templates" / "project"


def _authored(starter: Path, name: str, **values) -> str:
    """The shipped starter document with each named field's value filled in."""
    text = (starter / name).read_text(encoding="utf-8")
    for label, value in values.items():
        pattern = rf"(\*\*{re.escape(label)}:\*\*)[^\n]*"
        text, count = re.subn(pattern, lambda m: f"{m.group(1)} {value}", text, count=1)
        if not count:
            raise AssertionError(f"starter {name} has no {label!r} field")
    return text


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
        text = (STARTER / "inputs.md").read_text()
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


class InstalledSelectionTests(unittest.TestCase):
    """The non-test binding: a workspace selects `packaged:software`, no adapter.

    Exercises the reader the shipped manifests declare, through the ordinary
    ``invoke`` entry point on a real authored pack -- not a fixture dict.
    """

    CONFIG = (
        'version = 1\n[workspace]\nname = "example"\nskill_namespace = "example-"\n'
        '[kinds.project]\nname = "projects"\nfolder = "projects"\n'
        '[transitions]\ndirectory = "transitions"\nrules = "packaged:software"\n'
    )
    # The starter pack passes the declared ``pack-shape`` check; a populated
    # pack is the same documents with their recorded values filled in.
    PLAN = _authored(STARTER, "plan.md", Status="active", Owner="manager-1",
                     Estimate="one window")
    INPUTS = _authored(
        STARTER, "inputs.md", **{
            "Scope decision": "lib",
            "Prior art": "existing interface",
            "Approach": "the packaged reader",
            "Challenge": "no material risk",
            "Taste / UX check": "no user-visible surface",
            "Proof and limits": "consumer loads the pack",
            "Review rounds": "one final round",
            "Run start": "start-1",
        })
    TASKS = _authored(STARTER, "tasks.md", **{
        "Critical path": "A-1",
        "Test inventory": "unit tests",
    }).replace("| | | | | | |", "| A-1 Build | N | — | lib | test build | [ ] |")

    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.root = Path(self._dir.name)
        (self.root / "projects").mkdir()
        (self.root / "transitions").mkdir()
        (self.root / "transitions" / "project-ready.toml").write_bytes(
            (REPO / "templates/dispatch/project-ready.toml").read_bytes())
        (self.root / "otto.toml").write_text(self.CONFIG, encoding="utf-8")

    def tearDown(self):
        self._dir.cleanup()

    def write_pack(self, plan=None, inputs=None, tasks=None):
        pack = self.root / "projects" / "alpha"
        pack.mkdir(exist_ok=True)
        for name, text in (("plan.md", plan), ("inputs.md", inputs), ("tasks.md", tasks)):
            if text is not None:
                (pack / name).write_text(text, encoding="utf-8")
        # The workspace fixes its record set at load time, so load after writing.
        self.workspace = load_workspace(self.root)
        return pack

    def test_the_reader_is_bound_by_packaged_code_not_a_fixture(self):
        self.workspace = load_workspace(self.root)
        registry = load_rule_registry(self.workspace)
        self.assertIs(registry.readers["software.lifecycle"].func, read_lifecycle)

    def test_populated_pack_passes_the_declared_readiness(self):
        self.write_pack(self.PLAN, self.INPUTS, self.TASKS)
        receipt = invoke(self.workspace, "project-ready", ("alpha",))
        self.assertTrue(receipt.ok, receipt.render())

    def test_unedited_starter_refuses_as_a_missing_field(self):
        starter = REPO / "templates/project"
        self.write_pack(*[(starter / name).read_text() for name in
                          ("plan.md", "inputs.md", "tasks.md")])
        receipt = invoke(self.workspace, "project-ready", ("alpha",))
        self.assertEqual(receipt.status, "refused", receipt.render())
        self.assertIn("field-missing", {g.code for g in receipt.findings}, receipt.render())

    def test_absent_pack_refuses_rather_than_fabricating(self):
        self.workspace = load_workspace(self.root)
        receipt = invoke(self.workspace, "project-ready", ("alpha",))
        self.assertEqual(receipt.status, "refused", receipt.render())
        self.assertFalse(receipt.changed or receipt.posted, receipt.render())

    def test_unchecked_owner_decision_is_surfaced_before_readiness(self):
        inputs = self.INPUTS.replace(
            "## Owner decisions",
            "## Owner decisions\n\n- [ ] Choose the integration boundary")
        self.write_pack(self.PLAN, inputs, self.TASKS)
        receipt = invoke(self.workspace, "project-ready", ("alpha",))
        self.assertEqual(receipt.status, "refused", receipt.render())
        self.assertIn("pending-scope", {g.code for g in receipt.findings}, receipt.render())


if __name__ == "__main__":
    unittest.main()
