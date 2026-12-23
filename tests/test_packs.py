"""Contract tests for the pure pack data layer (PK-3).

Exercises ``otto.pack_manifest`` and the ``otto packs check`` verb against the
refusal matrix the contract fixes (§2, §3 and the §14 catalogue): a valid pack
parses, and an unknown key, a symlink, a path escaping the pack root, an unmet
``requires.packs`` and a version-incompatible one are each refused by name.

The purity proofs are the point of the card: loading a pack makes no import
outside the standard library and ``otto``, and no subprocess spawn or socket
connection. The layout proof keeps ``otto/packs/`` free for pack *content* by
asserting nothing in the core path imports a ``packs`` module.
"""

from contextlib import redirect_stderr, redirect_stdout
import ast
import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

from otto.cli import main
from otto.pack_manifest import (PackRefused, load_pack, pack_digest,
                                resolve_requires)

ROOT = Path(__file__).resolve().parents[1]
OTTO = ROOT / "otto"

VALID = """\
version = 1
id = "demo"
name = "Demo pack"
applies_to = ["software"]

[requires]
capabilities = ["releases", "checks"]
packs = ["delivery>=1.0"]
rules = ["guarded-intake"]

[contributes.roles.accountant]
description = "Portfolio cost reconciliation."

[contributes.workstreams.investigate]
source = "workstreams/investigate.md"

[[bindings]]
id = "cost-drivers"
instructions = "adapt/find.md"
schema = "schemas/drivers.json"
proof = "reconciles-to-source"
"""


class PackCase(unittest.TestCase):
    """Shared fixture: a valid ``demo`` pack in a fresh temporary directory."""

    def workspace(self) -> Path:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        return Path(temporary.name)

    def pack(self, manifest: str = VALID, name: str = "demo") -> Path:
        root = self.workspace() / name
        (root / "workstreams").mkdir(parents=True)
        (root / "adapt").mkdir()
        (root / "schemas").mkdir()
        (root / "pack.toml").write_text(manifest, encoding="utf-8")
        (root / "workstreams" / "investigate.md").write_text("# Investigate\n", encoding="utf-8")
        (root / "adapt" / "find.md").write_text("# Find\n", encoding="utf-8")
        (root / "schemas" / "drivers.json").write_text("{}\n", encoding="utf-8")
        return root

    def invoke(self, *args):
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            try:
                status = main(list(args))
            except SystemExit as exc:
                status = exc.code
        return status, stdout.getvalue(), stderr.getvalue()


class ParseTests(PackCase):
    def test_valid_pack_parses(self):
        manifest = load_pack(self.pack())
        self.assertEqual(manifest.id, "demo")
        self.assertEqual(manifest.version, 1)
        self.assertEqual(manifest.name, "Demo pack")
        self.assertEqual(manifest.applies_to, ("software",))
        self.assertFalse(manifest.universal)
        self.assertEqual(manifest.requires_capabilities, ("releases", "checks"))
        self.assertEqual(manifest.requires_packs, ("delivery>=1.0",))
        self.assertEqual(manifest.requires_rules, ("guarded-intake",))
        self.assertEqual([binding.id for binding in manifest.bindings], ["cost-drivers"])

    def test_pack_without_bindings_parses(self):
        text = VALID.split("[[bindings]]")[0]
        self.assertEqual(load_pack(self.pack(text)).bindings, ())

    def test_universal_pack_parses(self):
        manifest = load_pack(self.pack(VALID.replace('["software"]', '"*"')))
        self.assertTrue(manifest.universal)

    def test_pack_toml_may_be_passed_directly(self):
        root = self.pack()
        self.assertEqual(load_pack(root / "pack.toml").id, "demo")

    def test_unknown_top_level_key_refused(self):
        with self.assertRaises(PackRefused) as caught:
            load_pack(self.pack(VALID + "\nfoo = 1\n"))
        self.assertEqual(caught.exception.code, "unknown-key")
        self.assertIn("foo", str(caught.exception))

    def test_unknown_requires_key_refused(self):
        with self.assertRaises(PackRefused) as caught:
            load_pack(self.pack(VALID.replace('rules = ["guarded-intake"]', 'nope = []')))
        self.assertEqual(caught.exception.code, "unknown-key")

    def test_unsupported_version_refused(self):
        with self.assertRaises(PackRefused) as caught:
            load_pack(self.pack(VALID.replace("version = 1", "version = 2")))
        self.assertEqual(caught.exception.code, "version")

    def test_missing_id_refused(self):
        with self.assertRaises(PackRefused) as caught:
            load_pack(self.pack(VALID.replace('id = "demo"\n', "")))
        self.assertEqual(caught.exception.code, "id")

    def test_id_not_matching_folder_refused(self):
        with self.assertRaises(PackRefused) as caught:
            load_pack(self.pack(name="other"))
        self.assertEqual(caught.exception.code, "id")

    def test_malformed_binding_refused(self):
        broken = VALID.replace('proof = "reconciles-to-source"\n', "")
        with self.assertRaises(PackRefused) as caught:
            load_pack(self.pack(broken))
        self.assertEqual(caught.exception.code, "bindings")

    def test_missing_manifest_refused(self):
        with self.assertRaises(PackRefused) as caught:
            load_pack(self.workspace() / "empty")
        self.assertEqual(caught.exception.code, "manifest")


class TreeTests(PackCase):
    def test_symlink_in_tree_refused(self):
        root = self.pack()
        (root / "link.md").symlink_to(root / "adapt" / "find.md")
        with self.assertRaises(PackRefused) as caught:
            load_pack(root)
        self.assertEqual(caught.exception.code, "symlink")

    def test_escaping_declared_path_refused(self):
        manifest = VALID.replace('source = "workstreams/investigate.md"',
                                 'source = "../outside.md"')
        with self.assertRaises(PackRefused) as caught:
            load_pack(self.pack(manifest))
        self.assertEqual(caught.exception.code, "escape")

    def test_absolute_declared_path_refused(self):
        manifest = VALID.replace('schema = "schemas/drivers.json"',
                                 'schema = "/etc/passwd"')
        with self.assertRaises(PackRefused) as caught:
            load_pack(self.pack(manifest))
        self.assertEqual(caught.exception.code, "escape")


class RequiresTests(PackCase):
    def test_unmet_requires_refused_by_name(self):
        manifest = load_pack(self.pack())
        refusals = resolve_requires(manifest, {})
        self.assertEqual([r.code for r in refusals], ["unmet-requires"])
        site, code, detail = refusals[0]
        self.assertEqual(site, "otto/pack_manifest.py")
        self.assertIn("delivery", detail)

    def test_incompatible_requires_refused(self):
        manifest = load_pack(self.pack())
        self.assertEqual(resolve_requires(manifest, {"delivery": "0.9"})[0].code,
                         "incompatible-requires")
        self.assertEqual(resolve_requires(manifest, {"delivery": "1.4"}), ())

    def test_resolution_never_activates_a_dependency(self):
        # A refused dependency is reported, not loaded or selected: the manifest
        # exposes the name and nothing else happens.
        manifest = load_pack(self.pack())
        with mock.patch("otto.pack_manifest.load_pack",
                        side_effect=AssertionError("auto-activated")):
            refusals = resolve_requires(manifest, {})
        self.assertTrue(refusals)


class PurityTests(PackCase):
    def test_loading_spawns_nothing(self):
        root = self.pack()
        with mock.patch("subprocess.Popen", side_effect=AssertionError("spawn")), \
                mock.patch("subprocess.run", side_effect=AssertionError("spawn")), \
                mock.patch("subprocess.check_output", side_effect=AssertionError("spawn")), \
                mock.patch("os.system", side_effect=AssertionError("spawn")), \
                mock.patch("os.fork", side_effect=AssertionError("spawn")), \
                mock.patch("socket.socket.connect", side_effect=AssertionError("network")):
            manifest = load_pack(root)
            pack_digest(root)
            resolve_requires(manifest, {"delivery": "1.0"})

    def test_modules_import_only_stdlib_and_otto(self):
        for name in ("pack_manifest.py", "pack_cli.py"):
            tree = ast.parse((OTTO / name).read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        top = alias.name.split(".")[0]
                        self.assertIn(top, sys.stdlib_module_names,
                                      f"{name} imports non-stdlib {alias.name!r}")
                elif isinstance(node, ast.ImportFrom):
                    if node.level == 0:
                        top = (node.module or "").split(".")[0]
                        self.assertIn(top, sys.stdlib_module_names,
                                      f"{name} imports non-stdlib {node.module!r}")
                    else:
                        self.assertEqual(node.level, 1,
                                         f"{name} reaches outside otto: level {node.level}")

    def test_core_path_imports_no_packs_module(self):
        # otto/packs/ is reserved for pack content; a module here would shadow it.
        self.assertFalse((OTTO / "packs").exists())
        self.assertFalse((OTTO / "packs.py").exists())
        offenders = []
        for path in OTTO.rglob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                names = []
                if isinstance(node, ast.Import):
                    names = [alias.name for alias in node.names]
                elif isinstance(node, ast.ImportFrom):
                    module = "." * node.level + (node.module or "")
                    names = [f"{module}.{alias.name}" for alias in node.names]
                for name in names:
                    if name == "packs" or name.endswith(".packs") or ".packs." in f".{name}":
                        offenders.append((path.name, name))
        self.assertEqual(offenders, [])


class DigestTests(PackCase):
    def test_digest_is_order_independent(self):
        first, second = self.workspace() / "a", self.workspace() / "a"
        for root in (first, second):
            root.mkdir()
            (root / "pack.toml").write_text(VALID, encoding="utf-8")
        (first / "z.txt").write_text("z", encoding="utf-8")
        (first / "a.txt").write_text("a", encoding="utf-8")
        (second / "a.txt").write_text("a", encoding="utf-8")
        (second / "z.txt").write_text("z", encoding="utf-8")
        self.assertEqual(pack_digest(first), pack_digest(second))

    def test_digest_changes_with_a_byte(self):
        root = self.pack()
        before = pack_digest(root)
        (root / "workstreams" / "investigate.md").write_text("# Changed\n", encoding="utf-8")
        self.assertNotEqual(before, pack_digest(root))


class CliTests(PackCase):
    def test_check_reports_ok(self):
        root = self.pack()
        status, out, err = self.invoke("--root", str(root.parent), "packs", "check", "demo")
        self.assertEqual((status, err), (0, ""))
        self.assertTrue(out.startswith("demo v1: ok"), out)

    def test_check_json_reports_manifest(self):
        import json
        root = self.pack()
        status, out, _ = self.invoke("--root", str(root.parent), "packs", "check", "demo", "--json")
        self.assertEqual(status, 0)
        self.assertEqual(json.loads(out)["id"], "demo")

    def test_check_refuses_a_bad_pack(self):
        root = self.pack(VALID + "\nfoo = 1\n")
        status, out, err = self.invoke("--root", str(root.parent), "packs", "check", "demo")
        self.assertEqual(status, 1)
        self.assertIn("refused:", err)
        self.assertEqual(out, "")


if __name__ == "__main__":
    unittest.main()
