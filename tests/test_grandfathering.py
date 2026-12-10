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

    def test_located_findings_and_guard_selection(self):
        self.write(self.paths[1], self.original.replace(b"Active", b"Done"))
        legacy = f"{self.paths[0]}:3: old invalid row"
        changed = f"{self.paths[1]}:3: invalid row"
        live = f"plans/live.md:8: ambiguous historical target {self.paths[0]}:3"
        missing = "plans/missing.md:1: missing source"
        unlocated = "declaration could not be loaded"
        config = "otto.toml:2: missing hook"
        findings = [legacy, changed, live, missing, unlocated, config]
        final = checks.Check("dev-final", "pr", "Final guard", lambda ctx: [legacy])
        task = checks.Check("dev-tasks", "pr", "Task guard", lambda ctx: [changed])
        declared = checks.Check("declared-tables", "always", "Declared check",
                                lambda ctx: findings)
        registry = (final, declared, task)
        context = checks.Context(self.root)
        for boundary in self.boundaries():
            wrapped = checks.grandfather_declared_registry(registry, boundary)
            self.assertIs(wrapped[0], final)
            self.assertIs(wrapped[2], task)
            self.assertEqual(wrapped[1].id, declared.id)
            self.assertEqual(wrapped[1].trigger, declared.trigger)
            self.assertEqual(wrapped[1].run(context), findings[1:])
            self.assertEqual(declared.run(context), findings)
            with self.assertRaises(ValueError):
                wrapped[1].run(checks.Context(self.repo))
        with self.assertRaises(ValueError):
            checks.grandfather_declared_registry((final,), self.boundaries()[0])

    def test_location_like_filename_cannot_borrow_legacy_exemption(self):
        legacy = self.paths[0]
        deceptive = legacy + ":3: new.md"
        self.write(deceptive, self.original)
        finding = deceptive + ":1: invalid row"
        for boundary in self.boundaries():
            self.assertEqual(boundary.filter_findings([finding]), [finding])


class GrandfatheringDeclaredIntegrationTests(unittest.TestCase):
    def test_full_declared_registry_keeps_historical_targets_and_authored_lines(self):
        # Reuse the exact DS-4a declaration and workspace fixture, not a second
        # validator. The plain registry and its graph must stay unchanged.
        from test_checks import CONFIG, LOCAL_POLICY, posts_table
        from otto.config import load_workspace
        from otto.records import load_records
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            def write(path, text):
                target = root / path
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(text, encoding="utf-8")
            for folder in ("channels", "pieces", "campaigns", "releases", "projects"):
                (root / folder).mkdir()
            write("otto.toml", CONFIG)
            write("local_policy.py", LOCAL_POLICY)
            write("channels/scratch-x.md", "# Historical channel\n")
            legacy = ("# Work\n**Series:** ordinary\n**Channels:**\n\n## Posts\n\n"
                      "| Deliverable | Channel | Status |\n| --- | --- | --- |\n"
                      "| one | — | draft |\n")
            paths = ("pieces/legacy.md", "pieces/changed.md", "channels/scratch-x.md")
            write(paths[0], legacy)
            write(paths[1], legacy)
            def git(*args):
                return subprocess.run(["git", "-C", str(root), *args], check=True,
                                      stdout=subprocess.PIPE, stderr=subprocess.PIPE).stdout
            git("init", "-q")
            git("add", ".")
            git("-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                "commit", "-qm", "base")
            base = checks.GrandfatherBoundary.from_base(root, "HEAD", paths)
            inventory = checks.GrandfatherBoundary(root, {
                path: hashlib.sha256((root / path).read_bytes()).hexdigest() for path in paths})
            # A non-row change reopens the entire legacy document, including its
            # pre-existing invalid row. A new live document may refer to a
            # historical channel, but a missing target is still an error.
            write(paths[1], legacy.replace("# Work\n", "# Work\n\n"))
            write("pieces/live.md", legacy.replace("| one | — | draft |",
                  "| one | scratch-x | approved |\n| two | nowhere | draft |"))
            workspace = load_workspace(root)
            tables = (posts_table("ordinary"),)
            registry = checks.workspace_registry(workspace, declared_tables=tables)
            original = next(entry for entry in registry if entry.id == "declared-tables")
            context = checks.Context(root)
            full = original.run(context)
            self.assertEqual(len(full), 3, full)
            self.assertTrue(any(f.startswith("pieces/legacy.md:9: ") for f in full), full)
            expected = [f for f in full if not f.startswith("pieces/legacy.md:")]
            self.assertTrue(any(f.startswith("pieces/changed.md:10: ") for f in expected), full)
            self.assertTrue(any(f.startswith("pieces/live.md:10: ") and "nowhere" in f
                                for f in expected), full)
            for boundary in (base, inventory):
                wrapped = checks.grandfather_declared_registry(registry, boundary)
                entry = next(e for e in wrapped if e.id == "declared-tables")
                self.assertEqual(entry.run(context), expected)
                for before, after in zip(registry, wrapped):
                    if before.id != "declared-tables":
                        self.assertIs(before, after)
            batch = load_records(workspace)
            emitted = checks.emit_declared_tables(workspace, batch, tables)
            self.assertEqual(len(emitted.relationships), 1)
            self.assertEqual(emitted.relationships[0].target.id, "scratch-x")
            self.assertEqual(emitted.relationships[0].source_path, "pieces/live.md")
