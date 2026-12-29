"""Configured project identities and pack paths in software lifecycle reads."""
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from otto.core.records import Record
from otto.core.workspace import RecordKind
from otto.declarations import Invocation
from otto.ids import IdPolicy, RecordRef, SourceLocation
from otto.packs.delivery.software_lifecycle import read_lifecycle


class ProjectPathsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.workspace = SimpleNamespace(
            root=self.root, paths={"projects": self.root / "plans"},
            record_kinds=(RecordKind("project", "projects", ("*/plan.md",),
                                     reader="adapter", pack=True),))
        self.pack = self.root / "plans/42-example"
        self.pack.mkdir(parents=True)
        (self.pack / "plan.md").write_text("# Plan\n\n**Goal:** Real work\n")
        (self.pack / "inputs.md").write_text("# Inputs\n")
        (self.pack / "tasks.md").write_text("# Tasks\n")
        self.record = Record(RecordRef("project", "42"),
                             SourceLocation("plans/42-example/plan.md", 1))

    def read(self, command="task-new", records=None):
        with patch("otto.packs.delivery.software_lifecycle._governing_brief", return_value=None):
            return read_lifecycle(Invocation(command, self.root,
                {"project": "42", "task": "T-1"},
                tuple([self.record] if records is None else records), self.workspace))

    def test_direct_reader_uses_discovered_generic_identity_without_a_record_batch(self):
        self.workspace.record_kinds = (RecordKind("project", "projects", ("*/plan.md",),
                                                  pack=True),)
        self.workspace.ids = {"project": IdPolicy("NN-slug", "parent")}
        self.workspace.sources = {"project": ("plans/42-example/plan.md",)}
        state = self.read(records=[])
        self.assertFalse(state.findings)
        self.assertEqual(state.values["evidence"].record.source.path, "plans/42-example/inputs.md")
        self.workspace.sources = {"project": ("plans/42-example/plan.md", "plans/42-second/plan.md")}
        self.assertEqual(self.read(records=[]).findings[0].code, "project-path")
        self.workspace.sources = {"project": ()}
        self.assertEqual(self.read(records=[]).findings[0].code, "project-path")

    def test_existing_adapter_record_supplies_path_and_keeps_identity(self):
        state = self.read()
        evidence = state.values["evidence"]
        self.assertEqual(str(evidence.record.ref), "project:42")
        self.assertEqual(evidence.record.source.path, "plans/42-example/inputs.md")
        self.assertEqual(evidence.record.fields["goal"], "Real work")
        self.assertEqual(evidence.record.fields["matches"], "0")
        self.assertIn("source", state.values)
        self.assertFalse(state.findings)
        self.assertFalse((self.root / "projects").exists())

    def test_missing_and_ambiguous_records_fail_closed(self):
        for records in ([], [self.record, self.record]):
            state = self.read(records=records)
            self.assertEqual([g.code for g in state.findings], ["project-path"])
            self.assertNotIn("evidence", state.values)

    def test_outside_and_symlink_paths_fail_closed(self):
        outside = Record(self.record.ref, SourceLocation("../outside/plan.md", 1))
        self.assertEqual(self.read(records=[outside]).findings[0].code, "project-path")
        (self.pack / "inputs.md").unlink()
        (self.pack / "inputs.md").symlink_to(self.pack / "plan.md")
        state = self.read()
        self.assertEqual(state.findings[0].code, "project-path")
        self.assertNotIn("evidence", state.values)

    def test_creation_does_not_invent_an_adapter_destination(self):
        for records in ([], [self.record]):
            state = self.read("project-new", records)
            self.assertEqual(state.findings[0].code, "project-path")
            self.assertNotIn("pack", state.values)
        self.assertFalse((self.root / "projects").exists())

    def test_generic_creation_uses_configured_root_and_rejects_nonempty_directory(self):
        self.workspace.record_kinds = (RecordKind("project", "projects", ("*/plan.md",),
                                                  pack=True),)
        self.workspace.ids = {"project": IdPolicy("slug", "parent")}
        invocation = Invocation("project-new", self.root, {"project": "new"}, (), self.workspace)
        with patch("otto.packs.delivery.software_lifecycle._pack_facts", return_value={}) as facts:
            state = read_lifecycle(invocation)
            self.assertEqual(state.values["evidence"].record.fields["occupancy"], "vacant")
            self.assertEqual(facts.call_args.args[1], "plans/new")
            (self.root / "plans/new").mkdir()
            state = read_lifecycle(invocation)
            self.assertEqual(state.values["evidence"].record.fields["occupancy"], "occupied")
        self.assertFalse((self.root / "projects").exists())

    def test_absent_pack_is_refused(self):
        (self.pack / "plan.md").unlink()
        state = self.read()
        self.assertEqual(state.findings[0].code, "project-path")
        self.assertNotIn("source", state.values)


if __name__ == "__main__":
    unittest.main()
