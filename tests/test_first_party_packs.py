"""P3-4b — the four first-party families as inert packs under ``otto/packs/``.

``guidance``, ``boards``, ``delivery`` and ``marketing`` are co-located as
first-party packs. Each ships a ``pack.toml`` that the one PK-S loader reads
(``otto.pack_manifest.load_pack`` + ``otto.inventory.compose``), each is inert
until a workspace names it in its own ``[[packs]]`` selection, and a clean
install/remove round-trip releases exactly the pack's own spans: the workspace's
foreign files, another pack's override and its ``bindings/<pack>/`` answers
survive byte-for-byte, and a ``git`` pin's recorded ``sha256`` is byte-verified
against the tree it names.

These cases are the P3-4 proof; they read the loader, never a second one.
"""

from contextlib import redirect_stderr, redirect_stdout
import importlib
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from otto import __version__
from otto.cli import main
from otto.config import load_workspace
from otto.inventory import compose_workspace
from otto.pack_manifest import load_pack, pack_digest, tree_files, verify_selection

ROOT = Path(__file__).resolve().parents[1]
OTTO = ROOT / "otto"

#: The four families P3-4 co-locates, each one pack directory.
PACKS = ("guidance", "boards", "delivery", "marketing")

#: One module from each family that has one, used to prove the pack directory
#: *is* the family rather than a copy of its manifest.
FAMILY_MODULES = {
    "guidance": "otto.packs.guidance.workstreams",
    "boards": "otto.packs.boards.boards",
    "delivery": "otto.packs.delivery.dispatch_types",
}

BASE = 'version = 1\n[workspace]\nname = "demo"\nskill_namespace = "demo-"\n'


class LayoutTests(unittest.TestCase):
    """Each family is one pack directory the loader reads and nothing else does."""

    def test_each_pack_ships_one_manifest_the_loader_reads(self):
        for pack_id in PACKS:
            with self.subTest(pack=pack_id):
                manifest = load_pack(OTTO / "packs" / pack_id)
                self.assertEqual(manifest.id, pack_id)
                self.assertEqual(manifest.version, 1)
                self.assertTrue(manifest.name)
                self.assertTrue(manifest.applies_to)

    def test_the_pack_directory_holds_the_family_it_is_named_for(self):
        for pack_id, module in FAMILY_MODULES.items():
            with self.subTest(pack=pack_id):
                loaded = Path(importlib.import_module(module).__file__).resolve()
                self.assertEqual(loaded.parent, (OTTO / "packs" / pack_id).resolve())

    def test_loading_a_manifest_imports_no_pack_module(self):
        # A manifest is data: the loader parses `pack.toml` and never imports
        # the pack's own modules, so a pack cannot run by being loaded.
        saved = {name: module for name, module in sys.modules.items()
                 if name.startswith("otto.packs.")}
        for name in saved:
            del sys.modules[name]
        try:
            for pack_id in PACKS:
                load_pack(OTTO / "packs" / pack_id)
            self.assertEqual([name for name in sys.modules
                              if name.startswith("otto.packs.")], [])
        finally:
            sys.modules.update(saved)

    def test_the_byte_code_cache_is_not_pack_bytes(self):
        # A pack ships Python beside its manifest, so importing it writes a
        # derived cache under the pack root. Counting that would make the digest
        # depend on who imported the pack, not on the pack.
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root, True)
        (root / "pack.toml").write_text(
            'version = 1\nid = "demo"\nname = "demo"\napplies_to = "*"\n', encoding="utf-8")
        before = pack_digest(root)
        (root / "__pycache__").mkdir()
        (root / "__pycache__" / "demo.cpython-312.pyc").write_bytes(b"\x00\x01")
        self.assertEqual(pack_digest(root), before)
        self.assertEqual(tree_files(root), ("pack.toml",))


class InertTests(unittest.TestCase):
    """A pack contributes nothing until a workspace's own selection names it."""

    def workspace(self, selections: str = "") -> Path:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name).resolve()
        (root / "otto.toml").write_text(BASE + selections, encoding="utf-8")
        return root

    def compose(self, root: Path):
        return compose_workspace(root, load_workspace(root, validate_registrations=False),
                                 package_root=OTTO)

    def test_an_unselected_pack_contributes_nothing(self):
        composed = self.compose(self.workspace())
        self.assertEqual([pack.id for pack in composed.packs], [])
        self.assertEqual(composed.inventory.refusals(), ())
        for pack_id in PACKS:
            self.assertEqual(composed.contributions(pack_id), ())

    def test_a_selection_activates_exactly_the_items_it_names(self):
        composed = self.compose(self.workspace(
            '[[packs]]\nid = "boards"\norigin = "wheel"\nselect = ["board-reader"]\n'))
        self.assertEqual([pack.id for pack in composed.packs], ["boards"])
        # The bytes a reader composes are the first-party pack's own, pinned by
        # Otto's release rather than read from the workspace.
        self.assertEqual(composed.packs[0].digest, pack_digest(OTTO / "packs" / "boards"))
        self.assertEqual((composed.packs[0].origin, composed.packs[0].version),
                         ("wheel", __version__))
        self.assertEqual([(c.pack, c.kind, c.id) for c in composed.contributions("boards")],
                         [("boards", "roles", "board-reader")])
        for pack_id in ("guidance", "delivery", "marketing"):
            self.assertEqual(composed.contributions(pack_id), ())


class RoundTripTests(unittest.TestCase):
    """Install a first-party pack, remove it: its spans go, nothing else moves."""

    def workspace(self, selections: str = "") -> Path:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name).resolve()
        (root / "otto.toml").write_text(BASE + selections, encoding="utf-8")
        # ``otto packs remove --apply`` commits through the durable ledger.
        subprocess.run(("git", "-C", str(root), "init", "-q"), check=True)
        return root

    def install(self, root: Path, pack_id: str) -> Path:
        """Vendor the pack's own bytes where ``otto packs add`` expects to find them."""
        vendor = root / ".otto" / "packs" / pack_id
        shutil.copytree(OTTO / "packs" / pack_id, vendor,
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        return vendor

    def invoke(self, root: Path, *argv: str):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            status = main(["--root", str(root), "packs", *argv])
        return status, out.getvalue(), err.getvalue()

    def foreign_spans(self, root: Path) -> dict[str, bytes]:
        """Files no pack owns: the workspace's own notes, another pack's override."""
        spans = {
            "notes/foreign.md": b"the workspace wrote this\n",
            ".otto/overrides/other.toml": b'id = "other"\n',
            "bindings/boards/answer.json": b"{}\n",
        }
        for relative, content in spans.items():
            path = root / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
        return spans

    def test_a_local_pack_removes_cleanly_and_preserves_foreign_spans(self):
        root = self.workspace()
        vendor = self.install(root, "boards")
        recorded = pack_digest(vendor)
        spans = self.foreign_spans(root)

        status, _, err = self.invoke(root, "add", "boards", "--origin", "local")
        self.assertEqual(status, 0, err)
        selection = load_workspace(root, validate_registrations=False).config.packs[0]
        self.assertEqual(verify_selection(root, selection), ())

        status, out, err = self.invoke(root, "remove", "boards", "--json")
        self.assertEqual(status, 0, err)
        plan = json.loads(out)
        self.assertEqual(plan["would_delete"],
                         [f".otto/packs/boards/{rel}" for rel in tree_files(vendor)])
        self.assertEqual(plan["workspace_owned_kept"], "bindings/boards")
        self.assertIsNone(plan["would_delete_override"])

        status, _, err = self.invoke(root, "remove", "boards", "--apply", "--json")
        self.assertEqual(status, 0, err)
        self.assertFalse(vendor.exists())
        self.assertEqual([path for path in (root / ".otto" / "packs").rglob("*")
                          if path.is_file()], [])
        self.assertNotIn('id = "boards"', (root / "otto.toml").read_text(encoding="utf-8"))
        for relative, content in spans.items():
            self.assertEqual((root / relative).read_bytes(), content, relative)
        # The round trip never touched the authored pack: its bytes still hash to
        # what the selection recorded.
        self.assertEqual(pack_digest(OTTO / "packs" / "boards"), recorded)

    def test_a_git_pin_byte_verifies_the_sha256_it_records(self):
        root = self.workspace()
        vendor = self.install(root, "delivery")
        recorded = pack_digest(vendor)
        (root / "otto.toml").write_text(
            BASE + '[[packs]]\nid = "delivery"\norigin = "git"\n'
                   'repo = "https://example.invalid/packs.git"\n'
                   f'commit = "{"b" * 40}"\nvendor = ".otto/packs/delivery"\n'
                   f'sha256 = "{recorded}"\n', encoding="utf-8")
        selection = load_workspace(root, validate_registrations=False).config.packs[0]
        self.assertEqual(verify_selection(root, selection), ())

        manifest = vendor / "pack.toml"
        original = manifest.read_bytes()
        manifest.write_bytes(original + b"# tampered\n")
        self.assertEqual([refusal.code for refusal in verify_selection(root, selection)],
                         ["digest"])
        manifest.write_bytes(original)
        self.assertEqual(verify_selection(root, selection), ())

    def test_a_pack_another_selection_requires_is_not_removed(self):
        # The blast radius is one pack: a removal that would strand a stacked
        # pack is refused, with nothing released.
        root = self.workspace()
        base = self.install(root, "delivery")
        stacked = self.install(root, "boards")
        (stacked / "pack.toml").write_text(
            'version = 1\nid = "boards"\nname = "boards"\napplies_to = "*"\n'
            '[requires]\npacks = ["delivery"]\n', encoding="utf-8")
        for pack_id in ("delivery", "boards"):
            status, _, err = self.invoke(root, "add", pack_id, "--origin", "local")
            self.assertEqual(status, 0, err)
        before = sorted(path.relative_to(root).as_posix() for path in base.rglob("*"))

        status, out, err = self.invoke(root, "remove", "delivery", "--json")
        self.assertEqual(status, 1, (out, err))
        self.assertEqual(json.loads(out)["blockers"], ["boards requires delivery"])
        status, _, err = self.invoke(root, "remove", "delivery", "--apply")
        self.assertEqual(status, 1, err)
        self.assertEqual(sorted(path.relative_to(root).as_posix()
                                for path in base.rglob("*")), before)


if __name__ == "__main__":
    unittest.main()
