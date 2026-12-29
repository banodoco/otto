"""DS-4b: the same path/byte adoption boundary in both offline modes."""
import hashlib
from pathlib import Path
import subprocess
import tempfile
import unittest

from otto import checks


class GrandfatheringTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.repo = Path(temporary.name).resolve()
        self.git("init", "-q")
        # Workspaces can be below the Git root (Otto's dev/ is one).
        self.root = self.repo / "dev"
        self.root.mkdir()
        self.original = b"# Legacy\r\n**State:** Active\r\ninvalid row\r\n"
        self.paths = ("plans/legacy [1].md", "plans/changed.md", "plans/removed.md",
                      "plans/rename.md", "plans/staged.md", "plans/missing.md",
                      "plans/link.md", "plans")
        for path in self.paths[:5]:
            self.write(path, self.original)
        self.write("plans/live.md", self.original)  # intentionally not admitted
        (self.root / "plans/link.md").symlink_to("changed.md")
        self.git("add", ".")
        self.git("-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                 "commit", "-qm", "adoption")
        self.base = self.git("rev-parse", "HEAD").decode().strip()

    def git(self, *args):
        return subprocess.run(["git", "-C", str(self.repo), *args], check=True,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE).stdout

    def write(self, path, content):
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
        return target

    def boundaries(self):
        base = checks.GrandfatherBoundary.from_base(self.root, self.base, self.paths)
        digest = hashlib.sha256(self.original).hexdigest()
        inventory = checks.GrandfatherBoundary(
            self.root, {path: digest for path in self.paths[:5]})
        self.assertEqual(dict(base.inventory), dict(inventory.inventory))
        return base, inventory

    def test_exact_byte_boundary_both_modes(self):
        self.write(self.paths[1], self.original.replace(b"Active", b"Cancelled"))
        (self.root / self.paths[2]).unlink()
        (self.root / self.paths[3]).rename(self.root / "plans/renamed.md")
        self.write(self.paths[4], self.original + b"staged\r\n")
        self.git("add", "dev/" + self.paths[4])
        self.write(self.paths[4], self.original)  # index differs, checkout does not
        self.write("plans/new.md", self.original)
        for boundary in self.boundaries():
            with self.subTest(boundary=boundary):
                self.assertFalse(boundary.requires_check(self.paths[0]))
                self.assertFalse(boundary.requires_check(self.paths[4]))
                for path in (*self.paths[1:4], *self.paths[5:], "plans/renamed.md",
                             "plans/new.md", "plans/live.md"):
                    self.assertTrue(boundary.requires_check(path), path)
                self.write(self.paths[1], self.original)
                self.assertFalse(boundary.requires_check(self.paths[1]))
                self.write(self.paths[1], self.original.replace(b"Active", b"Cancelled"))

    def test_line_endings_and_unstaged_changes_are_content(self):
        for boundary in self.boundaries():
            self.write(self.paths[0], self.original.replace(b"\r\n", b"\n"))
            self.assertTrue(boundary.requires_check(self.paths[0]))
            self.write(self.paths[0], self.original)
            self.assertFalse(boundary.requires_check(self.paths[0]))

    def test_same_bytes_via_symlink_are_not_admitted(self):
        for boundary in self.boundaries():
            legacy = self.root / self.paths[0]
            legacy.unlink()
            legacy.symlink_to("staged.md")
            self.assertTrue(boundary.requires_check(self.paths[0]))
            legacy.unlink()
            legacy.write_bytes(self.original)
        # A symlink in an ancestor also cannot supply admitted bytes.
        boundaries = self.boundaries()
        (self.root / "plans").rename(self.root / "elsewhere")
        (self.root / "plans").symlink_to("elsewhere", target_is_directory=True)
        for boundary in boundaries:
            self.assertTrue(boundary.requires_check(self.paths[0]))

    def test_snapshot_is_immutable_and_does_not_follow_moving_ref(self):
        base, inventory = self.boundaries()
        pinned = checks.GrandfatherBoundary.from_base(self.root, "HEAD", self.paths)
        supplied = dict(inventory.inventory)
        copied = checks.GrandfatherBoundary(self.root, supplied)
        supplied.clear()
        self.write(self.paths[0], self.original + b"changed\r\n")
        self.git("add", ".")
        self.git("-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                 "commit", "-qm", "after adoption")
        for boundary in (base, inventory, pinned, copied):
            self.assertTrue(boundary.requires_check(self.paths[0]))
            self.assertFalse(boundary.requires_check(self.paths[1]))
        with self.assertRaises(TypeError):
            copied.inventory[self.paths[0]] = "0" * 64

    def test_invalid_boundary_does_not_silently_admit(self):
        for path in ("../escape.md", "/absolute.md", "plans/../legacy.md",
                     "plans//legacy.md", "./plans/legacy.md", "plans\\legacy.md"):
            with self.subTest(path=path):
                with self.assertRaises(ValueError):
                    checks.GrandfatherBoundary(self.root, {path: "0" * 64})
                with self.assertRaises(ValueError):
                    checks.GrandfatherBoundary.from_base(self.root, self.base, [path])
        with self.assertRaises(ValueError):
            checks.GrandfatherBoundary(self.root, {self.paths[0]: "not-a-hash"})
        with self.assertRaises(ValueError):
            checks.GrandfatherBoundary.from_base(self.root, "not-a-real-base", [])
        self.assertTrue(checks.GrandfatherBoundary(self.root, {}).requires_check(self.paths[0]))

    def test_record_reader_snapshots_actual_lazy_load_and_refuses_cached_edit(self):
        from types import SimpleNamespace
        path = self.paths[0]
        workspace = SimpleNamespace(root=self.root, sources={"project": (path,)})
        batches = []

        def load():
            if not batches:
                batches.append((self.root / path).read_bytes())
            return batches[0]

        reader = checks._GrandfatherRecordReader(workspace, load)
        changed = self.original + b"before first load"
        self.write(path, changed)
        self.assertEqual(reader(), changed)
        self.assertEqual(reader(), changed)
        self.write(path, changed + b"after cached load")
        with self.assertRaisesRegex(ValueError, "inconsistent grandfathering record snapshot"):
            reader()
        self.write(path, changed)
        with self.assertRaisesRegex(ValueError, "inconsistent grandfathering record snapshot"):
            reader()
        self.assertEqual(batches, [changed])

    def test_record_reader_refuses_input_change_during_load(self):
        from types import SimpleNamespace
        path = self.paths[0]
        workspace = SimpleNamespace(root=self.root, sources={"project": (path,)})

        def load():
            old = (self.root / path).read_bytes()
            self.write(path, old + b"changed during load")
            return old

        reader = checks._GrandfatherRecordReader(workspace, load)
        with self.assertRaisesRegex(ValueError, "inconsistent grandfathering record snapshot"):
            reader()
        self.write(path, self.original)
        with self.assertRaisesRegex(ValueError, "inconsistent grandfathering record snapshot"):
            reader()

    def test_selected_owner_scope_keeps_all_records_and_nonrendered_identity(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        owner_a, owner_b = self.paths[:2]
        document = self.paths[3]
        records = tuple(SimpleNamespace(ref=name, fields={},
                                        source=SimpleNamespace(path=path))
                        for name, path in (("a", owner_a), ("b", owner_b)))
        # The real selector uses ref.kind and fields; use actual typed refs.
        from otto.ids import RecordRef
        for record in records:
            record.ref = RecordRef("project", record.ref)
        batch = SimpleNamespace(records=records)
        workspace = SimpleNamespace(root=self.root)
        table = checks.DeclaredTable(name="tasks", header=("A",), owner_kind="project",
                                     document=Path(document).name)
        self.write(owner_a, self.original + b"changed")
        for boundary in self.boundaries():
            def evaluate(actual_workspace, actual_batch, declared):
                self.assertIs(actual_workspace, workspace)
                self.assertIs(actual_batch, batch)
                self.assertEqual(declared, (table,))
                self.assertEqual([r.ref.id for r in actual_batch.records
                                  if table.applies_to(r)], ["a", "b"])
                # Same rendered message, two distinct owner occurrences.
                findings = tuple(checks._DeclaredFinding(
                    0, record.ref, f"{document}:3: authored finding")
                    for record in records)
                return checks._DeclaredEvaluation(findings, (), frozenset(),
                                                  (), frozenset({document}))
            with patch.object(checks, "_evaluate_declared_tables", side_effect=evaluate) as evaluator:
                self.assertEqual(checks._check_grandfathered_batch(
                    workspace, batch, (table,), boundary, lambda: None),
                    [f"{document}:3: authored finding"])
                evaluator.assert_called_once_with(workspace, batch, (table,))


    def test_owner_inputs_follow_each_declarations_bound_provenance(self):
        from dataclasses import replace
        from types import SimpleNamespace
        from otto.ids import RecordRef, SourceLocation
        primary, classification, state = self.paths[:3]
        owner = SimpleNamespace(
            ref=RecordRef("project", "a"), source=SourceLocation(primary, 1),
            status="open", fields={"Group": "active", "Other": "stable", "Status": "open"},
            field_locations={"Group": SourceLocation(classification, 2),
                             "Other": SourceLocation(primary, 2),
                             "Status": SourceLocation(state, 2)})
        workspace = SimpleNamespace(root=self.root,
                                    sources={"project": (primary, classification, state)})
        table = checks.DeclaredTable(name="tasks", header=("A",), owner_kind="project",
                                     owner_when=(("Group", "active"),))
        inputs = checks._grandfather_owner_inputs
        self.assertEqual(inputs(workspace, owner, table), {classification})
        self.assertEqual(inputs(workspace, owner, replace(table, owner_when=(("Other", "stable"),))),
                         {primary})
        self.assertEqual(inputs(workspace, owner, replace(table, owner_emit_states=("open",))),
                         {classification, state})
        self.assertEqual(inputs(workspace, owner, replace(table, gate="local:gate")),
                         {primary, classification, state})

    def test_owner_inputs_refuse_exemption_if_provenance_cannot_be_established(self):
        from dataclasses import replace
        from types import SimpleNamespace
        from otto.ids import RecordRef, SourceLocation
        primary, classification = self.paths[:2]
        owner = SimpleNamespace(ref=RecordRef("project", "a"),
                                source=SourceLocation(primary, 1), status="open",
                                fields={"Group": "active"}, field_locations={})
        workspace = SimpleNamespace(root=self.root, sources={"project": (primary,)})
        table = checks.DeclaredTable(name="tasks", header=("A",), owner_kind="project",
                                     owner_when=(("Group", "active"),))
        inputs = checks._grandfather_owner_inputs
        self.assertIsNone(inputs(workspace, owner, table))
        owner.field_locations["Group"] = SourceLocation(classification, 2)
        self.assertIsNone(inputs(workspace, owner, table))
        owner.field_locations["Group"] = SourceLocation(primary, 0)
        self.assertIsNone(inputs(workspace, owner, table))
        owner.field_locations["Group"] = SourceLocation(primary, 2)
        self.assertEqual(inputs(workspace, owner, table), {primary})
        self.assertIsNone(inputs(workspace, owner, replace(table, owner_emit_states=("open",))))
        self.assertIsNone(inputs(workspace, owner, replace(table, gate="local:gate")))


class GrandfatheringDeclaredIntegrationTests(unittest.TestCase):
    """Use the real DS-4a evaluator, DS-3 selector and lazy workspace registry."""

    def setUp(self):
        from test_checks import CONFIG, LOCAL_POLICY
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        for folder in ("channels", "pieces", "campaigns", "releases", "projects", "tables"):
            (self.root / folder).mkdir()
        self.write("otto.toml", CONFIG)
        self.write("local_policy.py", LOCAL_POLICY)
        self.git("init", "-q")

    def write(self, path, text):
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")

    def git(self, *args):
        return subprocess.run(["git", "-C", str(self.root), *args], check=True,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE).stdout

    def adopt(self, paths):
        self.git("add", ".")
        self.git("-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                 "commit", "-qm", "adoption")
        base = checks.GrandfatherBoundary.from_base(self.root, "HEAD", paths)
        inventory = checks.GrandfatherBoundary(self.root, {
            path: hashlib.sha256((self.root / path).read_bytes()).hexdigest()
            for path in paths})
        self.assertEqual(dict(base.inventory), dict(inventory.inventory))
        return (("base", base), ("inventory", inventory))

    def registry(self, tables, boundary=None):
        from otto.config import load_workspace
        workspace = load_workspace(self.root)
        if boundary is None:
            return checks.workspace_registry(workspace, declared_tables=tables)
        return checks.grandfather_declared_registry(workspace, boundary,
                                                   declared_tables=tables)

    def entry(self, registry, id="declared-tables"):
        return next(entry for entry in registry if entry.id == id)

    def findings(self, tables, boundary=None):
        return self.entry(self.registry(tables, boundary)).run(checks.Context(self.root))

    def table(self, name, document, *, group=None, heading=None, gate=None):
        from otto.core.workspace import FieldBinding
        return checks.DeclaredTable(
            name=name, header=("Item", "Status"), owner_kind="project",
            document=document, heading=heading, gate=gate,
            owner_when=() if group is None else (("Group", group),),
            columns=(FieldBinding("Status", type="one_of", one_of=("open", "done")),))

    @staticmethod
    def row_error(document, line):
        return f"{document}:{line}: column 'Status' value 'invalid' is not one of open, done"

    def test_full_declared_registry_keeps_historical_targets_and_authored_lines(self):
        from test_checks import posts_table
        from otto.config import load_workspace
        from otto.records import load_records
        self.write("channels/scratch-x.md", "# Historical channel\n")
        legacy = ("# Work\n**Series:** ordinary\n**Channels:**\n\n## Posts\n\n"
                  "| Deliverable | Channel | Status |\n| --- | --- | --- |\n"
                  "| one | — | draft |\n")
        paths = ("pieces/legacy.md", "pieces/changed.md", "channels/scratch-x.md")
        self.write(paths[0], legacy)
        self.write(paths[1], legacy)
        modes = self.adopt(paths)
        self.write(paths[1], legacy.replace("# Work\n", "# Work\n\n"))
        self.write("pieces/live.md", legacy.replace("| one | — | draft |",
                   "| one | scratch-x | approved |\n| two | nowhere | draft |"))
        tables = (posts_table("ordinary"),)
        full = self.findings(tables)
        self.assertEqual(len(full), 3, full)
        self.assertTrue(any(f.startswith("pieces/legacy.md:9: ") for f in full), full)
        expected = [f for f in full if not f.startswith("pieces/legacy.md:")]
        self.assertTrue(any(f.startswith("pieces/changed.md:10: ") for f in expected), full)
        self.assertTrue(any(f.startswith("pieces/live.md:10: ") and "nowhere" in f
                            for f in expected), full)
        for mode, boundary in modes:
            with self.subTest(mode=mode):
                self.assertEqual(self.findings(tables, boundary), expected)
                workspace = load_workspace(self.root)
                self.assertEqual(checks.check_grandfathered_tables(
                    workspace, tables, boundary), expected)
                registry = self.registry(tables, boundary)
                self.assertEqual(self.entry(registry, "relationship-validity").run(
                    checks.Context(self.root)), [])
                self.assertEqual(self.entry(registry).run(checks.Context(self.root)), expected)
        workspace = load_workspace(self.root)
        batch = load_records(workspace)
        emitted = checks.emit_declared_tables(workspace, batch, tables)
        self.assertEqual(len(emitted.relationships), 1)
        self.assertEqual(emitted.relationships[0].target.id, "scratch-x")
        self.assertEqual(emitted.relationships[0].source_path, "pieces/live.md")

    def test_sibling_document_edit_and_removal_keep_real_ds4a_findings(self):
        owner, document = "projects/plan.md", "tables/rows.md"
        owner_text = "# Plan\n"
        document_text = "| Item | Status |\n| --- | --- |\n| a | invalid |\n"
        self.write(owner, owner_text)
        self.write(document, document_text)
        modes = self.adopt((owner, document))
        tables = (self.table("tasks", "../tables/rows.md"),)
        for mode, boundary in modes:
            with self.subTest(mode=mode):
                self.assertEqual(self.findings(tables, boundary), [])
                self.write(owner, owner_text + "changed\n")
                self.assertEqual(self.findings(tables, boundary), [self.row_error(document, 3)])
                self.write(owner, owner_text)
                self.write(document, "\n" + document_text)
                self.assertEqual(self.findings(tables, boundary), [self.row_error(document, 4)])
                (self.root / document).unlink()
                errors = self.findings(tables, boundary)
                self.assertEqual(len(errors), 1, errors)
                self.assertTrue(errors[0].startswith("projects/plan.md:1: "), errors)
                self.assertIn("cannot read declared table document", errors[0])
                self.write(document, document_text)

    def test_location_like_paths_keep_their_own_boundary_in_both_directions(self):
        short = "tables/archive"
        legacy = short + ":3: notes.md"
        new = legacy + ":5: new.md"
        owners = tuple(f"projects/{group}.md" for group in ("short", "legacy", "new"))
        for path, group in zip(owners, ("short", "legacy", "new")):
            self.write(path, f"# {group}\n**Group:** {group}\n")
        document_text = "| Item | Status |\n| --- | --- |\n| a | invalid |\n"
        self.write(short, document_text)
        self.write(legacy, document_text)
        modes = self.adopt((*owners, short, legacy))
        self.write(new, document_text)
        tables = tuple(self.table(group, "../" + path, group=group)
                       for group, path in (("short", short), ("legacy", legacy), ("new", new)))
        self.assertEqual(self.findings(tables), [self.row_error(path, 3)
                                               for path in (short, legacy, new)])
        for mode, boundary in modes:
            with self.subTest(mode=mode):
                self.assertEqual(self.findings(tables, boundary), [self.row_error(new, 3)])
                self.write(legacy, document_text + "\nchanged\n")
                self.assertEqual(self.findings(tables, boundary),
                                 [self.row_error(legacy, 3), self.row_error(new, 3)])
                self.write(legacy, document_text)

    def shared_fixture(self, *, b_group="b"):
        a, b, document = "projects/a.md", "projects/b.md", "tables/shared.md"
        a_text, b_text = "# A\n**Group:** a\n", f"# B\n**Group:** {b_group}\n"
        document_text = ("# Tables\n\n## Alpha\n\n| Item | Status |\n| --- | --- |\n"
                         "| a | invalid |\n\n## Beta\n\n| Item | Status |\n| --- | --- |\n"
                         "| b | invalid |\n")
        for path, text in ((a, a_text), (b, b_text), (document, document_text)):
            self.write(path, text)
        modes = self.adopt((a, b, document))
        tables = (self.table("alpha", "../" + document, group="a", heading="Alpha"),
                  self.table("beta", "../" + document, group="b", heading="Beta"))
        return a, b, document, a_text, b_text, document_text, modes, tables

    def test_shared_sibling_sections_keep_independent_owner_adoption(self):
        a, b, doc, a_text, b_text, doc_text, modes, tables = self.shared_fixture()
        alpha, beta = self.row_error(doc, 7), self.row_error(doc, 13)
        self.assertEqual(self.findings(tables), [alpha, beta])
        for mode, boundary in modes:
            with self.subTest(mode=mode):
                self.assertEqual(self.findings(tables, boundary), [])
                self.write(a, a_text + "\nchanged A\n")
                self.assertEqual(self.findings(tables, boundary), [alpha])
                self.write(a, a_text)
                self.write(b, b_text + "\nchanged B\n")
                self.assertEqual(self.findings(tables, boundary), [beta])
                self.write(b, b_text)
                self.write(doc, doc_text + "\nchanged shared document\n")
                self.assertEqual(self.findings(tables, boundary), [alpha, beta])
                self.write(doc, doc_text)

    def test_lazy_registry_binds_newly_applicable_owner_at_first_execution(self):
        _, b, doc, _, b_text, _, modes, tables = self.shared_fixture(b_group="inactive")
        beta = self.row_error(doc, 13)
        for mode, boundary in modes:
            for graph_first in (False, True):
                with self.subTest(mode=mode, graph_first=graph_first):
                    self.write(b, b_text)
                    registry = self.registry(tables, boundary)
                    self.write(b, b_text.replace("inactive", "b"))
                    context = checks.Context(self.root)
                    if graph_first:
                        self.assertEqual(self.entry(registry, "relationship-validity").run(context), [])
                    self.assertEqual(self.entry(registry).run(context), [beta])
        self.write(b, b_text)

    def test_cached_registry_refuses_changed_owner_instead_of_using_stale_batch(self):
        _, b, _, _, b_text, _, modes, tables = self.shared_fixture(b_group="inactive")
        for mode, boundary in modes:
            with self.subTest(mode=mode):
                self.write(b, b_text)
                registry = self.registry(tables, boundary)
                context = checks.Context(self.root)
                self.assertEqual(self.entry(registry, "relationship-validity").run(context), [])
                self.write(b, b_text.replace("inactive", "b"))
                with self.assertRaisesRegex(ValueError, r"projects/b\.md:1: inconsistent grandfathering record snapshot"):
                    self.entry(registry).run(context)
        self.write(b, b_text)

    def test_broken_declaration_and_pr_guards_are_not_grandfathered(self):
        owner, document = "projects/plan.md", "tables/rows.md"
        self.write(owner, "# Plan\n")
        self.write(document, "| Item | Status |\n| --- | --- |\n| a | invalid |\n")
        config = (self.root / "otto.toml").read_text(encoding="utf-8")
        self.write("otto.toml", config + '\n[checks]\nregister = "guards"\n')
        policy = (self.root / "local_policy.py").read_text(encoding="utf-8")
        self.write("local_policy.py", policy + '\nfrom otto.checks import Check\n'
                   'def guards(workspace):\n'
                   '    return (Check("dev-final", "pr", "Final guard", '
                   'lambda context: ["projects/plan.md:1: Final guard"]),\n'
                   '            Check("dev-tasks", "pr", "Task guard", '
                   'lambda context: ["projects/plan.md:1: Task guard"]))\n')
        modes = self.adopt((owner, document))
        tables = (self.table("tasks", "../tables/rows.md", gate="local:missing_gate"),)
        plain = self.registry(tables)
        context = checks.Context(self.root, base="HEAD")
        full = self.entry(plain).run(context)
        self.assertEqual(len(full), 2, full)
        self.assertIn("local:missing_gate", full[0])
        self.assertEqual(full[1], self.row_error(document, 3))
        for mode, boundary in modes:
            with self.subTest(mode=mode):
                wrapped = self.registry(tables, boundary)
                self.assertEqual([(e.id, e.trigger, e.description) for e in wrapped],
                                 [(e.id, e.trigger, e.description) for e in plain])
                self.assertEqual(self.entry(wrapped).run(context), full[:1])
                for guard in ("dev-final", "dev-tasks"):
                    self.assertEqual(self.entry(wrapped, guard).run(context),
                                     self.entry(plain, guard).run(context))
                with self.assertRaisesRegex(ValueError, "another workspace"):
                    self.entry(wrapped).run(checks.Context(self.root.parent))

    def test_identical_rendered_diagnostics_keep_independent_owner_occurrences(self):
        a, b, doc = "projects/a.md", "projects/b.md", "tables/shared.md"
        self.write(a, "# A\n")
        self.write(b, "# B\n")
        self.write(doc, "| Item | Status |\n| --- | --- |\n| a | invalid |\n")
        modes = self.adopt((a, b, doc))
        tables = (self.table("tasks", "../" + doc),)
        error = self.row_error(doc, 3)
        self.assertEqual(self.findings(tables), [error, error])
        for mode, boundary in modes:
            with self.subTest(mode=mode):
                self.assertEqual(self.findings(tables, boundary), [])
                self.write(a, "# A\nchanged\n")
                self.assertEqual(self.findings(tables, boundary), [error])
                self.write(a, "# A\n")

    def test_exempt_gate_keeps_structured_outside_source_refusal(self):
        owner, document = "projects/plan.md", "tables/rows:3: notes.md"
        self.write(owner, "# Plan\n")
        self.write(document, "| Item | Status |\n| --- | --- |\n| a | open |\n")
        policy = (self.root / "local_policy.py").read_text(encoding="utf-8")
        self.write("local_policy.py", policy + '\nfrom otto.ids import LocatedError, SourceLocation\n'
                   'def external_failure(owner, row):\n'
                   '    raise LocatedError(SourceLocation("local_policy.py", 2), "external failure")\n'
                   'def authored_failure(owner, row):\n'
                   '    raise LocatedError(row.source, "authored failure")\n')
        modes = self.adopt((owner, document))
        tables = (self.table("external", "../" + document, gate="local:external_failure"),
                  self.table("authored", "../" + document, gate="local:authored_failure"))
        full = ["local_policy.py:2: external failure", f"{document}:3: authored failure"]
        self.assertEqual(self.findings(tables), full)
        for mode, boundary in modes:
            with self.subTest(mode=mode):
                self.assertEqual(self.findings(tables, boundary), full[:1])
                self.write(owner, "# Plan\nchanged\n")
                self.assertEqual(self.findings(tables, boundary), full)
                self.write(owner, "# Plan\n")

    def adapter_field_fixture(self, *, group="inactive", admit_classification=True):
        from dataclasses import replace
        config = (self.root / "otto.toml").read_text(encoding="utf-8")
        changes = (
            ('[ids.project]\npolicy = "slug"\nsource = "stem"',
             '[ids.project]\npolicy = "slug"\nsource = "adapter"'),
            ('name = "project"\nroot = "projects"\nfiles = ["*.md"]\nreader = "headers"',
             'name = "project"\nroot = "projects"\nfiles = ["*.md"]\nreader = "adapter"'),
            ('module = "local_policy.py"', 'module = "local_policy.py"\nrecords = "projects"'),
        )
        for before, after in changes:
            self.assertEqual(config.count(before), 1)
            config = config.replace(before, after)
        self.write("otto.toml", config)
        self.write("local_policy.py", '''from otto.ids import RecordRef, SourceLocation
from otto.records import Record, RecordBatch


def projects(workspace):
    a, b = "projects/a.md", "projects/b.md"
    classification = "projects/classification.md"

    def value(path):
        return (workspace.root / path).read_text(encoding="utf-8").splitlines()[1].split(":** ", 1)[1]

    return RecordBatch(records=(
        Record(RecordRef("project", "a"), SourceLocation(a, 1), title="A",
               fields={"Group": value(classification), "Other": value(a)},
               field_locations={"Group": SourceLocation(classification, 2),
                                "Other": SourceLocation(a, 2)}),
        Record(RecordRef("project", "b"), SourceLocation(b, 1), title="B",
               fields={"Group": value(b)}, field_locations={"Group": SourceLocation(b, 2)}),
    ))
''')
        a, b = "projects/a.md", "projects/b.md"
        classification, doc = "projects/classification.md", "tables/shared.md"
        self.write(a, "# A\n**Other:** stable\n")
        self.write(b, "# B\n**Group:** b\n")
        classification_text = f"# Classification\n**Group:** {group}\n"
        self.write(classification, classification_text)
        self.write(doc, "# Tables\n\n## Alpha\n\n| Item | Status |\n| --- | --- |\n"
                        "| a | invalid |\n\n## Beta\n\n| Item | Status |\n| --- | --- |\n"
                        "| b | invalid |\n\n## Gamma\n\n| Item | Status |\n| --- | --- |\n"
                        "| other | invalid |\n")
        paths = (a, b, doc, classification) if admit_classification else (a, b, doc)
        modes = self.adopt(paths)
        tables = (self.table("alpha", "../" + doc, group="active", heading="Alpha"),
                  self.table("beta", "../" + doc, group="b", heading="Beta"),
                  replace(self.table("gamma", "../" + doc, heading="Gamma"),
                          owner_when=(("Other", "stable"),)))
        return a, b, classification, doc, classification_text, modes, tables

    def test_adapter_field_edit_activates_only_dependent_occurrence_in_fresh_registry(self):
        from otto.config import load_workspace
        from otto.ids import RecordRef, SourceLocation
        from otto.records import load_records
        a, b, classification, doc, original, modes, tables = self.adapter_field_fixture()
        alpha, beta, gamma = (self.row_error(doc, line) for line in (7, 13, 19))
        context = checks.Context(self.root)
        for mode, boundary in modes:
            with self.subTest(mode=mode):
                self.assertEqual(self.findings(tables), [beta, gamma])
                stale = self.registry(tables, boundary)
                self.assertEqual(self.entry(stale, "relationship-validity").run(context), [])
                self.assertEqual(self.entry(stale).run(context), [])
                self.write(classification, original.replace("inactive", "active"))
                # Only the separate authored applicability field changed.
                self.assertTrue(boundary.requires_check(classification))
                for path in (a, b, doc):
                    self.assertFalse(boundary.requires_check(path), path)
                workspace = load_workspace(self.root)
                batch = load_records(workspace)
                owner = next(r for r in batch.records if r.ref == RecordRef("project", "a"))
                self.assertEqual(owner.source, SourceLocation(a, 1))
                self.assertEqual(owner.fields["Group"], "active")
                self.assertEqual(owner.field_locations["Group"], SourceLocation(classification, 2))
                self.assertEqual(self.findings(tables), [alpha, beta, gamma])
                # The actual registry uses the actual fresh batch in both entry orders.
                for graph_first in (False, True):
                    with self.subTest(graph_first=graph_first):
                        fresh = self.registry(tables, boundary)
                        if graph_first:
                            self.assertEqual(self.entry(fresh, "relationship-validity").run(context), [])
                        self.assertEqual(self.entry(fresh).run(context), [alpha])
                self.assertEqual(checks.check_grandfathered_tables(workspace, tables, boundary), [alpha])
                # A cached pre-edit record batch still cannot be reused.
                with self.assertRaisesRegex(ValueError, r"projects/classification\.md:1: inconsistent grandfathering record snapshot"):
                    self.entry(stale).run(context)
                self.write(classification, original)

    def test_adapter_field_source_must_itself_be_admitted(self):
        _, _, classification, doc, _, modes, tables = self.adapter_field_fixture(
            group="active", admit_classification=False)
        alpha, beta, gamma = (self.row_error(doc, line) for line in (7, 13, 19))
        self.assertEqual(self.findings(tables), [alpha, beta, gamma])
        for mode, boundary in modes:
            with self.subTest(mode=mode):
                self.assertTrue(boundary.requires_check(classification))
                self.assertEqual(self.findings(tables, boundary), [alpha])
