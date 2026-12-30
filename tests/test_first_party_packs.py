"""P3-4b/P3-F5 — the four first-party families as inert packs under ``otto/packs/``.

``guidance``, ``boards``, ``delivery`` and ``marketing`` are co-located as
first-party packs. Each ships a ``pack.toml`` that the one PK-S loader reads
(``otto.pack_manifest.load_pack`` + ``otto.inventory.compose``), each is inert
until a workspace names it in its own ``[[packs]]`` selection, and a clean
install/remove round-trip releases exactly the pack's own spans: the workspace's
foreign files, another pack's override and its ``bindings/<pack>/`` answers
survive byte-for-byte, and a ``git`` pin's recorded ``sha256`` is byte-verified
against the tree it names.

P3-F5 (RS3 finding 5) adds the production half: the resolver reads the four
families where the release ships them — ``otto/packs/<id>``, beside the modules,
in a checkout and in an installed wheel alike — while the checkout's own
``packs/`` collection stays reachable through the same one resolver, and the
shipped role ladder is read on first use rather than installed at import.

These cases read the loader, never a second one.
"""

from contextlib import redirect_stderr, redirect_stdout
import importlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from unittest import mock
import venv
import zipfile

from otto import __version__
from otto.cli import main
from otto.config import load_workspace
from otto.core.resources import PACKAGE_ROOT, PACKS_ROOT
from otto.inventory import InventoryRefused, compose_workspace
from otto.pack_manifest import declared_items, load_pack, pack_digest, tree_files, verify_selection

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


class ProductionRootTests(unittest.TestCase):
    """PK-S resolves each family where the release ships it, through its callers.

    Every case composes the way the command surface does — ``package_root`` is
    the production ``PACKAGE_ROOT`` and never an ``OTTO`` override — so a
    checkout and an installed wheel answer the same question the same way.
    """

    def workspace(self, selections: str) -> Path:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name).resolve()
        (root / "otto.toml").write_text(BASE + selections, encoding="utf-8")
        return root

    @staticmethod
    def selection(pack_id: str, select: str = "") -> str:
        """One ``[[packs]]`` entry naming a wheel pack by id."""
        narrow = f"select = [{select}]\n" if select else ""
        return f'[[packs]]\nid = "{pack_id}"\norigin = "wheel"\n{narrow}'

    def compose(self, root: Path):
        return compose_workspace(root, load_workspace(root, validate_registrations=False),
                                 package_root=PACKAGE_ROOT)

    def test_each_family_resolves_at_its_installed_location(self):
        for pack_id in PACKS:
            with self.subTest(pack=pack_id):
                shipped = PACKS_ROOT / pack_id
                composed = self.compose(self.workspace(self.selection(pack_id)))
                self.assertEqual(composed.inventory.refusals(), ())
                self.assertEqual([pack.id for pack in composed.packs], [pack_id])
                [pack] = composed.packs
                # The bytes are the release's own, beside the modules, and the
                # digest is taken from exactly those bytes.
                self.assertEqual(pack.root, shipped)
                self.assertEqual(pack.digest, pack_digest(shipped))
                self.assertEqual((pack.origin, pack.version), ("wheel", __version__))
                declared = {(item["kind"], item["id"]) for item in declared_items(load_pack(shipped))}
                self.assertTrue(declared)
                self.assertEqual({(c.kind, c.id) for c in composed.contributions(pack_id)},
                                 declared)
                for other in PACKS:
                    if other != pack_id:
                        self.assertEqual(composed.contributions(other), ())

    def test_a_partial_selection_activates_only_the_items_it_names(self):
        shipped = PACKS_ROOT / "guidance"
        roles = sorted(item["id"] for item in declared_items(load_pack(shipped))
                       if item["kind"] == "roles")
        self.assertTrue(roles)
        chosen = roles[0]
        composed = self.compose(self.workspace(self.selection("guidance", f'"{chosen}"')))
        self.assertEqual(composed.inventory.refusals(), ())
        self.assertEqual([(c.kind, c.id) for c in composed.contributions("guidance")],
                         [("roles", chosen)])
        # ``select`` narrows what the pack activates, never which bytes it reads.
        self.assertEqual(composed.packs[0].root, shipped)
        self.assertEqual(composed.packs[0].digest, pack_digest(shipped))

    def test_the_authored_asset_collection_still_resolves_under_the_package_root(self):
        # The four families moved beside the modules; the checkout's own
        # ``packs/`` collection keeps resolving through the same resolver.
        asset = PACKAGE_ROOT / "packs" / "cost-accounting"
        self.assertTrue(asset.is_dir(), asset)
        # The asset pack requires a family Otto ships: naming both satisfies the
        # requirement and still resolves each at its own home.
        composed = self.compose(self.workspace(
            self.selection("cost-accounting") + self.selection("delivery")))
        self.assertEqual(composed.inventory.refusals(), ())
        self.assertEqual([pack.root for pack in composed.packs if pack.id == "cost-accounting"],
                         [asset])
        self.assertEqual([pack.root for pack in composed.packs if pack.id == "delivery"],
                         [PACKS_ROOT / "delivery"])

    def test_a_required_family_is_refused_by_name_until_it_is_selected(self):
        vendor = ".otto/packs/campaign"
        entry = ('[[packs]]\nid = "campaign"\norigin = "git"\n'
                 'repo = "https://example.invalid/c.git"\n'
                 f'commit = "{"c" * 40}"\n'
                 f'vendor = "{vendor}"\n')
        root = self.workspace("")
        pack_root = root / vendor
        pack_root.mkdir(parents=True)
        (pack_root / "pack.toml").write_text(
            'version = 1\nid = "campaign"\nname = "campaign"\napplies_to = "*"\n'
            '[requires]\npacks = ["guidance"]\n', encoding="utf-8")
        entry += f'sha256 = "{pack_digest(pack_root)}"\n'
        (root / "otto.toml").write_text(BASE + entry, encoding="utf-8")

        composed = self.compose(root)
        self.assertEqual([refusal.code for refusal in composed.inventory.refusals()],
                         ["unmet-requires"])
        self.assertIn("guidance", composed.inventory.refusals()[0].detail)
        with self.assertRaises(InventoryRefused):
            composed.require_composable()

        # Naming the dependency on the selection satisfies it, and the family is
        # then read from the release rather than from the workspace.
        (root / "otto.toml").write_text(BASE + self.selection("guidance") + entry,
                                        encoding="utf-8")
        composed = self.compose(root)
        self.assertEqual(composed.inventory.refusals(), ())
        self.assertEqual(sorted(pack.id for pack in composed.packs), ["campaign", "guidance"])
        self.assertEqual([pack.root for pack in composed.packs if pack.id == "guidance"],
                         [PACKS_ROOT / "guidance"])

    def test_importing_the_runtime_reads_no_pack_and_installs_no_ladder(self):
        # A process that imports the runtime but selects nothing reads no pack:
        # the shipped ladder resolves on first *access*, not at import (RS3
        # finding 5). The finder refuses any ``otto.packs`` import outright.
        script = textwrap.dedent("""
            import sys

            class NoGuidanceProvider:
                def find_spec(self, name, path=None, target=None):
                    if name.startswith("otto.packs.guidance"):
                        raise AssertionError(f"{name} was imported at import")
                    return None

            sys.meta_path.insert(0, NoGuidanceProvider())
            import otto.runtime
            import otto.runtime.context as context
            import otto.runtime.brief as brief
            assert context._BASE_LADDER is None, "the ladder was installed at import"
            for name in ("ROLE_LADDER", "BRIEF_ROLES", "ROLE_ALIASES", "LANE_ROLES",
                         "COORDINATING_ROLES", "DEFAULT_BRIEF_ROLE", "RELEASE_RUBRIC_CADENCE",
                         "DEFAULT_CHECK_IN_CADENCE", "CHECK_IN_SCOPE"):
                assert name not in vars(context), name
            for name in ("DEFAULT_ROUTE_BY_ROLE", "FALLBACK_ROLES"):
                assert name not in vars(brief), name
            assert not [name for name in sys.modules
                        if name.startswith("otto.packs.guidance")], "a guidance provider loaded"
            print("ok")
            """)
        result = subprocess.run([sys.executable, "-B", "-c", script], cwd=ROOT,
                                env={**os.environ, "PYTHONPATH": str(ROOT)},
                                capture_output=True, text=True, timeout=300)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), "ok")


class InstalledWheelTests(unittest.TestCase):
    """The installed distribution answers exactly as the checkout does."""

    def test_each_family_resolves_inside_the_installed_package(self):
        with tempfile.TemporaryDirectory(prefix="otto-packs-wheel-") as directory:
            scratch = Path(directory).resolve()
            self.assertFalse(scratch.is_relative_to(ROOT))
            source = scratch / "source"
            source.mkdir()
            for filename in ("pyproject.toml", "README.md", "LICENSE"):
                shutil.copyfile(ROOT / filename, source / filename)
            for folder in ("otto", "templates", "guidance", "docs"):
                shutil.copytree(ROOT / folder, source / folder,
                                ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
            env = dict(os.environ)
            for key in ("PYTHONPATH", "PYTHONHOME"):
                env.pop(key, None)
            venv_dir = scratch / "venv"
            venv.EnvBuilder(with_pip=True).create(venv_dir)
            scripts = venv_dir / ("Scripts" if os.name == "nt" else "bin")
            python = scripts / ("python.exe" if os.name == "nt" else "python")

            def run(*command, cwd=scratch):
                result = subprocess.run([str(arg) for arg in command], cwd=cwd, env=env,
                                        capture_output=True, text=True, encoding="utf-8",
                                        timeout=900, check=False)
                self.assertEqual(result.returncode, 0,
                                 f"{command}\n{result.stdout}\n{result.stderr}")
                return result.stdout

            wheelhouse = scratch / "wheelhouse"
            wheelhouse.mkdir()
            run(python, "-m", "pip", "wheel", "--no-deps", "--wheel-dir", wheelhouse, source)
            [wheel] = list(wheelhouse.glob("banodoco_otto-*.whl"))
            with zipfile.ZipFile(wheel) as archive:
                names = set(archive.namelist())
            for pack_id in PACKS:
                self.assertIn(f"otto/packs/{pack_id}/pack.toml", names)
            run(python, "-m", "pip", "install", "--no-index", "--no-deps", wheel)

            workspace = scratch / "workspace"
            workspace.mkdir()
            (workspace / "otto.toml").write_text(
                BASE + "".join(f'[[packs]]\nid = "{pack_id}"\norigin = "wheel"\n'
                               for pack_id in PACKS), encoding="utf-8")
            proof = scratch / "proof.py"
            proof.write_text(textwrap.dedent(f"""
                import json
                import sys
                from pathlib import Path

                import otto
                import otto.bootstrap
                from otto.config import load_workspace
                from otto.core.resources import PACKAGE_ROOT, PACKS_ROOT
                from otto.inventory import compose_workspace
                from otto.pack_manifest import pack_digest, tree_files

                root = Path(".").resolve()
                composed = compose_workspace(root, load_workspace(root, validate_registrations=False),
                                             package_root=PACKAGE_ROOT)
                print(json.dumps({{
                    "package_root": str(PACKAGE_ROOT),
                    "packs_root": str(PACKS_ROOT),
                    "installed": str(Path(otto.__file__).resolve()),
                    "refusals": [refusal.detail for refusal in composed.inventory.refusals()],
                    "packs": [{{"id": pack.id,
                               "root": str(pack.root),
                               "digest": pack.digest,
                               "files": list(tree_files(pack.root)),
                               "contributions": len(composed.contributions(pack.id))}}
                              for pack in composed.packs],
                }}))
                """))
            report = json.loads(run(python, "-I", proof, cwd=workspace))
            installed = Path(report["installed"]).resolve()
            self.assertEqual(report["refusals"], [])
            self.assertEqual(Path(report["packs_root"]), installed.parent / "packs")
            self.assertEqual(sorted(pack["id"] for pack in report["packs"]), sorted(PACKS))
            for pack in report["packs"]:
                with self.subTest(pack=pack["id"]):
                    shipped = Path(pack["root"]).resolve()
                    # Resolved beside the installed modules, never through the
                    # distribution's asset root, and the bytes are the release's.
                    self.assertEqual(shipped, Path(report["packs_root"]) / pack["id"])
                    self.assertTrue(shipped.is_relative_to(installed.parent))
                    self.assertFalse(shipped.is_relative_to(Path(report["package_root"]) / "packs"))
                    self.assertEqual(pack["digest"], pack_digest(OTTO / "packs" / pack["id"]))
                    self.assertIn("pack.toml", pack["files"])
                    self.assertGreater(pack["contributions"], 0)


if __name__ == "__main__":
    unittest.main()
