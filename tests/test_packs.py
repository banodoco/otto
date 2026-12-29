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
        # otto/packs/ is the first-party pack tree (P3-4): pack content and the
        # modules the pack loader composes. The one shape that would shadow it is
        # a sibling ``otto/packs.py``, which would bind the *directory* name to a
        # module for every ``from otto import packs``; an ``__init__.py`` would
        # invent a package the loader never opens. Neither exists.
        self.assertFalse((OTTO / "packs.py").exists())
        self.assertFalse((OTTO / "packs" / "__init__.py").exists())
        # And the core path never imports a pack: a pack is named by a workspace
        # and reached through ``otto.pack_manifest``/``otto.inventory``, so a
        # pack import here would make pack code part of the engine stratum
        # (Strata §2). The scan runs over the layers that carry that rule rather
        # than the whole tree, because the packs themselves legitimately sit in
        # ``otto/packs/`` and import each other.
        offenders = []
        for folder in ("core", "workspace", "engine"):
            for path in (OTTO / folder).rglob("*.py"):
                tree = ast.parse(path.read_text(encoding="utf-8"))
                for node in ast.walk(tree):
                    names = []
                    if isinstance(node, ast.Import):
                        names = [alias.name for alias in node.names]
                    elif isinstance(node, ast.ImportFrom):
                        module = "." * node.level + (node.module or "")
                        names = [f"{module}.{alias.name}" for alias in node.names]
                    for name in names:
                        if name == "packs" or ".packs" in f".{name}":
                            offenders.append((str(path.relative_to(OTTO)), name))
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


# --- PK-4a: [[packs]] selection, vendoring, verbs ---------------------------

import json
import os
import subprocess

from otto.packs.delivery.chunks import matches_protected_path
from otto.config import load_workspace
from otto.core.workspace import PackSelection
from otto.outcomes import Refused
from otto.pack_manifest import plan_remove, verify_selection

BASE = 'version = 1\n[workspace]\nname = "demo"\nskill_namespace = "demo-"\n'
SHA = "a" * 64
COMMIT = "0" * 40


def _entry(**fields):
    body = "".join(f"{key} = {value}\n" for key, value in fields.items())
    return BASE + "[[packs]]\n" + body


class SelectionCase(unittest.TestCase):
    def workspace(self, otto_toml: str = BASE) -> Path:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name).resolve()
        (root / "otto.toml").write_text(otto_toml, encoding="utf-8")
        return root

    def pack(self, root: Path, pack_id: str, *, extra: str = "") -> Path:
        directory = root / ".otto" / "packs" / pack_id
        directory.mkdir(parents=True)
        (directory / "pack.toml").write_text(
            f'version = 1\nid = "{pack_id}"\nname = "{pack_id}"\napplies_to = "*"\nbindings = []\n' + extra,
            encoding="utf-8")
        return directory

    def invoke(self, root: Path, *argv: str):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            status = main(["--root", str(root), "packs", *argv])
        return status, out.getvalue(), err.getvalue()

    def refused(self, text: str) -> str:
        root = self.workspace(text)
        with self.assertRaises(ValueError) as caught:
            load_workspace(root, validate_registrations=False)
        return str(caught.exception)


class SelectionParseTests(SelectionCase):
    def test_three_origins_parse_and_declaration_order_is_not_meaning(self):
        text = (BASE
                + '[[packs]]\nid = "delivery"\norigin = "wheel"\nselect = ["software"]\n'
                + f'[[packs]]\nid = "desloppify"\norigin = "git"\nrepo = "https://x/y"\n'
                  f'commit = "{COMMIT}"\nvendor = ".otto/packs/desloppify"\nsha256 = "{SHA}"\n'
                + '[[packs]]\nid = "astrid-local"\norigin = "local"\npath = ".otto/packs/astrid-local"\n')
        packs = load_workspace(self.workspace(text), validate_registrations=False).config.packs
        self.assertEqual([(p.id, p.origin) for p in packs],
                         [("delivery", "wheel"), ("desloppify", "git"), ("astrid-local", "local")])
        self.assertEqual(packs[0].select, ("software",))
        self.assertEqual(packs[1].vendor, ".otto/packs/desloppify")

    def test_no_selection_is_empty(self):
        self.assertEqual(load_workspace(self.workspace(), validate_registrations=False).config.packs, ())

    def test_floating_refs_are_refused(self):
        for key in ("branch", "tag", "ref", "HEAD"):
            message = self.refused(_entry(id='"p"', origin='"git"', repo='"r"',
                                          commit=f'"{COMMIT}"', vendor='".otto/packs/p"',
                                          sha256=f'"{SHA}"', **{key: '"main"'}))
            self.assertIn("floating ref", message, key)

    def test_a_commit_must_be_exact(self):
        for commit in ("main", "0f3c", "A" * 40, "0" * 39):
            message = self.refused(_entry(id='"p"', origin='"git"', repo='"r"',
                                          commit=f'"{commit}"', vendor='".otto/packs/p"',
                                          sha256=f'"{SHA}"'))
            self.assertIn("not an exact commit", message)

    def test_a_malformed_digest_is_refused(self):
        message = self.refused(_entry(id='"p"', origin='"git"', repo='"r"', commit=f'"{COMMIT}"',
                                      vendor='".otto/packs/p"', sha256='"abc"'))
        self.assertIn("bad digest", message)

    def test_wildcards_and_duplicates_and_stray_keys_are_refused(self):
        self.assertIn("wildcards", self.refused(
            _entry(id='"p"', origin='"wheel"', select='["*"]')))
        self.assertIn("duplicate pack", self.refused(
            _entry(id='"p"', origin='"wheel"') + '[[packs]]\nid = "p"\norigin = "wheel"\n'))
        self.assertIn("unknown pack origin", self.refused(_entry(id='"p"', origin='"ftp"')))
        # a wheel pack is pinned by the Otto release: no repo, no pin of its own
        self.assertIn("repo", self.refused(_entry(id='"p"', origin='"wheel"', repo='"r"')))
        # a local pack carries no digest and no remote
        self.assertIn("sha256", self.refused(
            _entry(id='"p"', origin='"local"', path='".otto/packs/p"', sha256=f'"{SHA}"')))

    def test_a_pack_lives_only_at_its_own_vendor_path(self):
        self.assertIn(".otto/packs/p", self.refused(
            _entry(id='"p"', origin='"local"', path='"elsewhere/p"')))

    def test_the_otto_namespace_is_reserved_for_declared_paths(self):
        for value in (".otto", ".otto/state", ".otto/packs/x"):
            self.assertIn("path reserved", self.refused(BASE + f'[paths]\nagent = "{value}"\n'))
        # a record kind rooted there is refused the same way, by resolved location
        message = self.refused(
            BASE + '[paths]\nthings = ".otto/things"\n[[record_kinds]]\nname = "thing"\n'
                   'root = "things"\nfiles = ["t.md"]\nreader = "headers"\n'
                   '[ids.thing]\npolicy = "slug"\nsource = "parent"\n')
        self.assertIn("path reserved", message)

    def test_otto_is_a_protected_path(self):
        self.assertEqual(matches_protected_path(".otto/trust.toml"), ".otto/**")


class VerifySelectionTests(SelectionCase):
    def selection(self, root, **kw):
        base = dict(id="p", origin="git", vendor=".otto/packs/p", commit=COMMIT, sha256=SHA)
        base.update(kw)
        return PackSelection(**base)

    def test_matching_bytes_pass_and_a_changed_byte_is_a_bad_digest(self):
        root = self.workspace()
        directory = self.pack(root, "p")
        sha = pack_digest(directory)
        self.assertEqual(verify_selection(root, self.selection(root, sha256=sha)), ())
        (directory / "extra.md").write_text("tampered")
        (refusal,) = verify_selection(root, self.selection(root, sha256=sha))
        self.assertEqual(refusal.code, "digest")

    def test_symlink_missing_and_identity_are_refused(self):
        root = self.workspace()
        (refusal,) = verify_selection(root, self.selection(root))
        self.assertEqual(refusal.code, "missing")
        directory = self.pack(root, "p")
        os.symlink("/etc/hostname", directory / "link")
        (refusal,) = verify_selection(root, self.selection(root))
        self.assertEqual(refusal.code, "symlink")
        os.unlink(directory / "link")
        (refusal,) = verify_selection(root, self.selection(root, id="other",
                                                           vendor=".otto/packs/p"))
        self.assertEqual(refusal.code, "identity")

    def test_a_local_pack_needs_no_digest_and_no_remote(self):
        root = self.workspace()
        self.pack(root, "mine")
        with mock.patch("subprocess.run", side_effect=AssertionError("no remote")):
            self.assertEqual(verify_selection(
                root, PackSelection("mine", "local", vendor=".otto/packs/mine")), ())

    def test_a_wheel_pack_is_not_reread(self):
        self.assertEqual(verify_selection(self.workspace(), PackSelection("delivery", "wheel")), ())


# --- §3/§11: one canonical resolver for a ``wheel`` pack's bytes -------------

from otto import checks, pack_cli
from otto.inventory import compose_workspace, resolve_pack
from otto.templates import PACKAGE_ROOT


class WheelResolutionTests(SelectionCase):
    """A ``wheel`` selection resolves to the bytes the release ships — everywhere.

    ``<otto package dir>/otto/packs/<id>`` names nothing in any tree. The pack
    verb and the ratchet check must read ``<PACKAGE_ROOT>/packs/<id>`` — the same
    directory :func:`otto.inventory.resolve_pack` hands every reader — so ``otto
    packs status`` raises the pack's own obligations and ``_pack_revision``
    reports an unchanged pack as unchanged rather than ``""``.
    """

    WHEEL = BASE + '[[packs]]\nid = "cost-accounting"\norigin = "wheel"\n'

    def wheel(self):
        root = self.workspace(self.WHEEL)
        workspace = load_workspace(root, validate_registrations=False)
        return root, workspace, workspace.config.packs[0]

    def test_the_wheel_pack_resolves_to_the_release_directory(self):
        root, workspace, entry = self.wheel()
        expected = PACKAGE_ROOT / "packs" / "cost-accounting"
        self.assertTrue(expected.is_dir(), f"the release ships no pack at {expected}")
        # The one canonical resolver, and the readers that compose through it...
        self.assertEqual(resolve_pack(root, entry, package_root=PACKAGE_ROOT).root, expected)
        composed = compose_workspace(root, workspace, package_root=PACKAGE_ROOT)
        self.assertEqual([pack.root for pack in composed.packs], [expected])
        # ...then the pack verb and the ratchet check, which used to look in a
        # directory that exists nowhere.
        self.assertEqual(pack_cli._pack_bytes_root(root, entry, workspace.config), expected)
        self.assertEqual(checks._pack_bytes_root(root, entry), expected)

    def test_the_status_queue_and_the_revision_read_those_same_bytes(self):
        root, workspace, entry = self.wheel()
        expected = PACKAGE_ROOT / "packs" / "cost-accounting"
        manifest = load_pack(expected)
        raised = pack_cli._raised_obligations(root, workspace.config.packs, workspace.config)
        self.assertEqual(sorted(item.semantic for item in raised),
                         sorted(row["id"] for row in manifest.contributes["obligations"]))
        self.assertNotEqual(raised, [])
        self.assertEqual(pack_cli._pack_revision(root, entry, workspace.config),
                         pack_digest(expected))
        status, out, err = self.invoke(root, "status", "--json")
        self.assertEqual(status, 0, err)
        entries = json.loads(out)["entries"]
        self.assertEqual(len(entries), len(raised))
        self.assertEqual({row["owner_role"] for row in entries}, {"accountant"})

    def test_an_unresolvable_wheel_pack_fails_the_ratchet_loudly(self):
        """The ratchet gate names the pack it cannot read; it never skips it."""
        root = self.workspace(BASE + '[[packs]]\nid = "ghost-pack"\norigin = "wheel"\n')
        workspace = load_workspace(root, validate_registrations=False)
        findings = checks._packs_ratchet_findings(workspace)
        self.assertEqual(len(findings), 1)
        self.assertIn("ghost-pack", findings[0])
        self.assertIn("manifest", findings[0])

    def test_a_git_pack_still_reads_its_vendored_bytes(self):
        """The local/git side of the one resolver is unchanged by the wheel fix."""
        root = self.workspace(_entry(id='"mine"', origin='"local"',
                                     path='".otto/packs/mine"'))
        vendored = self.pack(root, "mine")
        workspace = load_workspace(root, validate_registrations=False)
        (entry,) = workspace.config.packs
        self.assertEqual(entry.origin, "local")
        self.assertEqual(pack_cli._pack_bytes_root(root, entry, workspace.config), vendored)
        self.assertEqual(checks._pack_bytes_root(root, entry), vendored)
        self.assertEqual(pack_cli._pack_revision(root, entry, workspace.config),
                         pack_digest(vendored))


class GitFixture(SelectionCase):
    def remote(self, pack_id="vend", files=None) -> tuple[Path, str]:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        repo = Path(temporary.name)

        def git(*argv):
            return subprocess.run(
                ("git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", *argv),
                check=True, capture_output=True, text=True).stdout.strip()

        git("init", "-q")
        (repo / "pack.toml").write_text(
            f'version = 1\nid = "{pack_id}"\nname = "v"\napplies_to = "*"\nbindings = []\n', encoding="utf-8")
        for name, body in (files or {}).items():
            (repo / name).write_text(body)
        git("add", "-A")
        git("commit", "-q", "-m", "pack")
        return repo, git("rev-parse", "HEAD")


class VerbTests(GitFixture):
    def test_add_git_vendors_the_exact_commit_and_records_its_digest(self):
        repo, commit = self.remote()
        root = self.workspace()
        status, out, err = self.invoke(root, "add", "vend", "--origin", "git",
                                       "--repo", str(repo), "--commit", commit,
                                       "--select", "software")
        self.assertEqual(status, 0, err)
        vendored = root / ".otto" / "packs" / "vend"
        self.assertTrue((vendored / "pack.toml").is_file())
        self.assertFalse((vendored / ".git").exists())
        entry = load_workspace(root, validate_registrations=False).config.packs[0]
        self.assertEqual((entry.commit, entry.sha256, entry.select),
                         (commit, pack_digest(vendored), ("software",)))
        self.assertEqual(verify_selection(root, entry), ())
        # nothing staged is left behind
        self.assertEqual([p.name for p in (root / ".otto" / "packs").iterdir()], ["vend"])

    def test_add_refuses_a_floating_ref_and_a_wrong_identity_and_writes_nothing(self):
        repo, commit = self.remote()
        root = self.workspace()
        before = (root / "otto.toml").read_bytes()
        status, _, err = self.invoke(root, "add", "vend", "--origin", "git",
                                     "--repo", str(repo), "--commit", "main")
        self.assertEqual(status, 1)
        self.assertIn("exact commit", err)
        status, _, err = self.invoke(root, "add", "other", "--origin", "git",
                                     "--repo", str(repo), "--commit", commit)
        self.assertEqual(status, 1)
        self.assertIn("does not match folder", err)
        self.assertEqual((root / "otto.toml").read_bytes(), before)
        self.assertFalse((root / ".otto" / "packs" / "other").exists())
        self.assertEqual([p.name for p in (root / ".otto" / "packs").iterdir()], [])

    def test_add_refuses_a_symlink_in_the_fetched_tree(self):
        repo, _ = self.remote()
        os.symlink("/etc/hostname", repo / "link")
        subprocess.run(("git", "-C", str(repo), "add", "-A"), check=True)
        subprocess.run(("git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t",
                        "commit", "-q", "-m", "link"), check=True)
        commit = subprocess.run(("git", "-C", str(repo), "rev-parse", "HEAD"),
                                check=True, capture_output=True, text=True).stdout.strip()
        root = self.workspace()
        status, _, err = self.invoke(root, "add", "vend", "--origin", "git",
                                     "--repo", str(repo), "--commit", commit)
        self.assertEqual(status, 1)
        self.assertIn("link", err)
        self.assertFalse((root / ".otto" / "packs" / "vend").exists())

    def test_add_local_needs_no_remote_and_a_duplicate_is_refused(self):
        root = self.workspace()
        self.pack(root, "mine")
        with mock.patch("subprocess.run", side_effect=AssertionError("no remote")):
            self.assertEqual(self.invoke(root, "add", "mine", "--origin", "local")[0], 0)
        status, _, err = self.invoke(root, "add", "mine", "--origin", "local")
        self.assertEqual(status, 1)
        self.assertIn("already in [[packs]]", err)

    def test_list_and_show_report_a_stale_vendored_tree(self):
        repo, commit = self.remote()
        root = self.workspace()
        self.invoke(root, "add", "vend", "--origin", "git", "--repo", str(repo), "--commit", commit)
        status, out, _ = self.invoke(root, "list")
        self.assertEqual((status, "current" in out), (0, True))
        (root / ".otto" / "packs" / "vend" / "notes.md").write_text("edited in place")
        status, out, _ = self.invoke(root, "list", "--json")
        self.assertEqual(status, 1)
        self.assertEqual(json.loads(out)[0]["problems"][0]["code"], "digest")
        status, out, _ = self.invoke(root, "show", "vend", "--json")
        self.assertEqual(status, 1)
        self.assertEqual(json.loads(out)["origin"], "git")
        self.assertEqual(self.invoke(root, "show", "ghost")[0], 1)

    def test_packs_current_is_an_always_check(self):
        from otto.checks import workspace_registry
        repo, commit = self.remote()
        root = self.workspace()
        self.invoke(root, "add", "vend", "--origin", "git", "--repo", str(repo), "--commit", commit)
        registry = {c.id: c for c in workspace_registry(
            load_workspace(root, validate_registrations=False))}
        self.assertEqual(registry["packs-current"].trigger, "always")
        from otto.checks import _packs_current_findings
        workspace = load_workspace(root, validate_registrations=False)
        self.assertEqual(_packs_current_findings(workspace), [])
        (root / ".otto" / "packs" / "vend" / "notes.md").write_text("x")
        self.assertIn("digest", _packs_current_findings(workspace)[0])

    def test_remove_is_a_preview_that_writes_nothing(self):
        repo, commit = self.remote()
        root = self.workspace()
        self.invoke(root, "add", "vend", "--origin", "git", "--repo", str(repo),
                    "--commit", commit, "--select", "software")
        (root / "bindings" / "vend").mkdir(parents=True)
        (root / "bindings" / "vend" / "answer.json").write_text("{}")
        snapshot = {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}
        status, out, _ = self.invoke(root, "remove", "vend", "--json")
        self.assertEqual(status, 0)
        plan = json.loads(out)
        self.assertEqual((plan["applies"], plan["deselect_first"], plan["workspace_owned_kept"]),
                         (False, True, "bindings/vend"))
        self.assertIn(".otto/packs/vend/pack.toml", plan["would_delete"])
        self.assertEqual({p: p.read_bytes() for p in root.rglob("*") if p.is_file()}, snapshot)

    def test_remove_names_a_dependent_pack_as_a_blocker(self):
        root = self.workspace(BASE
                              + '[[packs]]\nid = "base"\norigin = "local"\npath = ".otto/packs/base"\n'
                              + '[[packs]]\nid = "top"\norigin = "local"\npath = ".otto/packs/top"\n')
        self.pack(root, "base")
        self.pack(root, "top", extra='[requires]\npacks = ["base>=1.0"]\n')
        status, out, _ = self.invoke(root, "remove", "base", "--json")
        self.assertEqual(status, 1)
        self.assertEqual(json.loads(out)["blockers"], ["top requires base"])
        with self.assertRaises(PackRefused):
            plan_remove(root, load_workspace(root, validate_registrations=False).config.packs, "ghost")


# --- PK-10: ``otto packs update`` preview, the upgrade ``packs`` section and
# ``otto settings`` pack inputs -------------------------------------------------

import shutil
import tarfile

from otto import adaptations as A
from otto import config as workspace_config
from otto import tool_runner
from otto.pack_cli import pack_inputs, plan_update

#: The candidate revision a pin move would bring: a new binding and a new tool
#: beside the bytes the workspace already vendored.
NEXT = ('version = 1\nid = "vend"\nname = "v"\napplies_to = "*"\n'
        '[[bindings]]\nid = "cost-drivers"\ninstructions = "i"\n'
        'schema = "s"\nproof = "p"\n'
        '[[contributes.tools]]\nid = "reconcile"\noperations = ["compare"]\n')
#: A candidate that only edits bytes: nothing new to select, nothing to trust.
NEXT_BYTES_ONLY = ('version = 1\nid = "vend"\nname = "v"\napplies_to = "*"\n'
                   'bindings = []\n')

#: One declared tool, in the array form ``contributes.tools`` takes.
TOOL_RECONCILE = '[[contributes.tools]]\nid = "reconcile"\noperations = ["compare"]\n'
#: A candidate whose contributions use the contract's *table* form and an
#: ``[[contributes.extensions]]`` entry named by ``step`` — the forms a
#: ``declared_items`` walk must enumerate rather than drop.
NEXT_TABLE_FORM = (
    'version = 1\nid = "vend"\nname = "v"\napplies_to = "*"\nbindings = []\n'
    '[contributes.roles.auditor]\ndescription = "audit"\n'
    '[contributes.workstreams.investigate]\nsource = "workstreams/investigate.md"\n'
    '[[contributes.extensions]]\npoint = "chairman.check-in"\n'
    'step = "accountant-review"\norder = 1\n')


class UpdatePreviewTests(GitFixture):
    """The preview names the four things a pin move would touch, and writes none."""

    def advance(self, repo: Path, pack_toml: str, files: dict | None = None) -> str:
        (repo / "pack.toml").write_text(pack_toml, encoding="utf-8")
        for name, body in (files or {}).items():
            (repo / name).write_text(body, encoding="utf-8")
        for argv in (("add", "-A"), ("-c", "user.name=t", "-c", "user.email=t@t",
                                     "commit", "-q", "-m", "next")):
            subprocess.run(("git", "-C", str(repo), *argv), check=True, capture_output=True)
        return subprocess.run(("git", "-C", str(repo), "rev-parse", "HEAD"),
                              check=True, capture_output=True, text=True).stdout.strip()

    def shard(self, root: Path, revision: str, semantic: str = "deploy") -> None:
        A.write_shard(root, A.Shard(
            pack="vend", semantic=semantic, state="applied", prior_revision=revision,
            prior_digest="d" * 64, target_revision=revision, approval="pr:1",
            facts=(A.Input("pack:vend", revision),)))

    def git(self, root: Path, *argv: str) -> str:
        return subprocess.run(
            ("git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@t", *argv),
            check=True, capture_output=True, text=True).stdout.strip()

    def commit_trust(self, root: Path, *, tool: str, pack: str, sha256: str,
                     executable: str = "python3", operations: tuple[str, ...] = (),
                     ref: str = "origin/main") -> None:
        """Publish a ref-only ``.otto/trust.toml`` grant at exactly ``ref`` (or refs).

        The grant is built on a throwaway commit from a scratch index, so its
        bytes live only at the named refs — never in the working tree. The named
        refs are ``origin/main`` (the default: the ref ``otto tool`` reads),
        ``HEAD`` (the branch a session is on, so publishing to ``HEAD`` alone
        models a grant not yet landed on ``main``), or ``"both"`` where a test
        needs the two readers to see the same grant and only some *other* gate to
        differ.
        """
        body = ("schema = 1\n\n[[grant]]\n"
                f'tool = "{tool}"\npack = "{pack}"\norigin = "git"\n'
                f'sha256 = "{sha256}"\nexecutable = "{executable}"\n')
        if operations:
            body += "operations = " + json.dumps(list(operations)) + "\n"
        self.git(root, "init", "-q")
        index = str(root / ".git" / "trust-index")
        env = dict(os.environ, GIT_INDEX_FILE=index)

        def plumbing(*argv: str) -> str:
            return subprocess.run(
                ("git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@t",
                 *argv), env=env, check=True, capture_output=True, text=True).stdout.strip()

        blob = subprocess.run(("git", "-C", str(root), "hash-object", "-w", "--stdin"),
                              input=body, check=True, capture_output=True,
                              text=True).stdout.strip()
        plumbing("read-tree", "--empty")
        plumbing("update-index", "--add", "--cacheinfo", f"100644,{blob},.otto/trust.toml")
        commit = plumbing("commit-tree", plumbing("write-tree"), "-m", "trust")
        head = self.git(root, "symbolic-ref", "HEAD")
        targets = {"origin/main": ["refs/remotes/origin/main"], "HEAD": [head],
                   "both": [head, "refs/remotes/origin/main"]}.get(ref, [ref])
        for target in targets:
            self.git(root, "update-ref", target, commit)
        Path(index).unlink(missing_ok=True)

    def stage_candidate(self, repo: Path, commit: str) -> Path:
        """Stage ``commit``'s bytes under a system temp dir, as a preview fetches them."""
        archive = subprocess.run(("git", "-C", str(repo), "archive", "--format=tar", commit),
                                 check=True, capture_output=True).stdout
        stage = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, stage, ignore_errors=True)
        (stage / "vend").mkdir()
        with tarfile.open(fileobj=io.BytesIO(archive)) as tree:
            tree.extractall(stage / "vend", filter="data")
        return stage / "vend"

    def run_otto_tool(self, root: Path):
        """Run ``reconcile compare`` through the real runner, with a spy ``spawn``.

        Returns ``(status, spawn)`` and executes nothing, so a trust test can
        prove the preview and :func:`otto.tool_runner.run_tool` reach the same
        verdict on the same ref.
        """
        spawn = mock.Mock(return_value=0)
        status = tool_runner.run_tool(
            "reconcile", "compare",
            declared=tool_runner.ToolDecl(
                id="reconcile", operations=("compare",), pack="mine"),
            pack_root=root / ".otto" / "packs" / "mine", workspace=root, spawn=spawn)
        return status, spawn

    def test_the_preview_lists_all_four_things_and_writes_nothing(self):
        repo, first = self.remote(files={"notes.md": "v1\n"})
        root = self.workspace()
        self.invoke(root, "add", "vend", "--origin", "git", "--repo", str(repo),
                    "--commit", first)
        self.shard(root, first)
        second = self.advance(repo, NEXT, {"notes.md": "v2\n"})
        before = {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}
        status, out, err = self.invoke(root, "update", "vend", "--commit", second, "--json")
        self.assertEqual(status, 0, err)
        plan = json.loads(out)
        self.assertFalse(plan["applies"])
        # 1. the per-file diff of the vendored bytes
        files = {(d["pack"], f["path"]): f for d in plan["vendored_diffs"]
                 for f in d["files"]}
        self.assertEqual(files[("vend", "notes.md")]["status"], "changed")
        self.assertTrue(files[("vend", "pack.toml")]["diff"])
        self.assertEqual((plan["vendored_diffs"][0]["from"], plan["vendored_diffs"][0]["to"]),
                         (first, second))
        # 2. the passes a pin move re-opens
        self.assertEqual([(r["pack"], r["pass"], r["triggers"])
                          for r in plan["pack_passes_reopened"]],
                         [("vend", "deploy", ["update"])])
        # 3. the new items the workspace has not selected
        self.assertEqual({(i["kind"], i["id"], i["applies"])
                          for i in plan["unselected_new_items"]},
                         {("binding", "cost-drivers", False), ("tools", "reconcile", False)})
        # 4. the trust step
        self.assertTrue(plan["trust_step"]["required"])
        self.assertEqual(plan["trust_step"]["path"], ".otto/trust.toml")
        self.assertFalse(plan["trust_step"]["granted"])
        self.assertEqual([t["tool"] for t in plan["trust_step"]["tools"]], ["reconcile"])
        # the upgrade ``packs`` diff section carries ``pack_passes_reopened``
        self.assertEqual(plan["changes"], [{
            "section": "packs", "key": "vend", "before": first, "after": second,
            "requires_resolution": False, "pack_passes_reopened": ["deploy"]}])
        # a preview writes nothing at all
        self.assertEqual({p: p.read_bytes() for p in root.rglob("*") if p.is_file()}, before)

    def test_a_new_unselected_item_is_listed_and_never_applied(self):
        repo, first = self.remote()
        root = self.workspace()
        self.invoke(root, "add", "vend", "--origin", "git", "--repo", str(repo),
                    "--commit", first)
        declaration = (root / "otto.toml").read_bytes()
        second = self.advance(repo, NEXT)
        status, out, _ = self.invoke(root, "update", "vend", "--commit", second, "--json")
        self.assertEqual(status, 0)
        self.assertEqual([i["id"] for i in json.loads(out)["unselected_new_items"]],
                         ["cost-drivers", "reconcile"])
        self.assertEqual((root / "otto.toml").read_bytes(), declaration)

    def test_no_pack_selected_is_a_clear_no_op(self):
        root = self.workspace()
        status, out, err = self.invoke(root, "update", "--json")
        self.assertEqual(status, 0, err)
        plan = json.loads(out)
        self.assertEqual(plan["packs"], [])
        for key in ("vendored_diffs", "pack_passes_reopened", "unselected_new_items",
                    "selected_items", "silent_additions", "changes", "blockers"):
            self.assertEqual(plan[key], [], key)
        self.assertFalse(plan["trust_step"]["required"])
        status, text, _ = self.invoke(root, "update")
        self.assertEqual(status, 0)
        self.assertIn("no packs selected", text)

    def test_an_unchanged_pack_moves_nothing(self):
        repo, first = self.remote()
        root = self.workspace()
        self.invoke(root, "add", "vend", "--origin", "git", "--repo", str(repo),
                    "--commit", first)
        self.shard(root, first)
        status, out, _ = self.invoke(root, "update", "vend", "--json")
        self.assertEqual(status, 0)
        plan = json.loads(out)
        self.assertEqual(plan["vendored_diffs"], [])
        self.assertEqual(plan["pack_passes_reopened"], [])

    def test_drifted_vendored_bytes_are_a_named_blocker(self):
        repo, first = self.remote()
        root = self.workspace()
        self.invoke(root, "add", "vend", "--origin", "git", "--repo", str(repo),
                    "--commit", first)
        (root / ".otto" / "packs" / "vend" / "notes.md").write_text("edited in place")
        status, out, _ = self.invoke(root, "update", "vend", "--json")
        self.assertEqual(status, 1)
        self.assertIn("digest", json.loads(out)["blockers"][0])

    def test_a_grant_for_other_bytes_is_not_a_grant_for_these(self):
        repo, first = self.remote()
        root = self.workspace()
        self.invoke(root, "add", "vend", "--origin", "git", "--repo", str(repo),
                    "--commit", first)
        second = self.advance(repo, NEXT)
        # a committed ref-only grant naming the tool, but approving other bytes
        self.commit_trust(root, tool="reconcile", pack="vend", sha256="b" * 64)
        status, out, _ = self.invoke(root, "update", "vend", "--commit", second, "--json")
        self.assertEqual(status, 0)
        step = json.loads(out)["trust_step"]
        self.assertTrue(step["required"])
        self.assertFalse(step["granted"])

    def test_a_local_pack_binds_its_own_bytes_too(self):
        # A local pack records no ``sha256``, so a preview that trusted the
        # recording would report a grant for other bytes as if it covered these.
        root = self.workspace()
        self.pack(root, "mine", extra=TOOL_RECONCILE)
        self.invoke(root, "add", "mine", "--origin", "local")
        self.commit_trust(root, tool="reconcile", pack="mine", sha256="b" * 64)
        status, out, _ = self.invoke(root, "update", "mine", "--json")
        self.assertEqual(status, 0)
        step = json.loads(out)["trust_step"]
        self.assertTrue(step["required"])
        self.assertTrue(step["tools"][0]["bound"])
        self.assertEqual(step["tools"][0]["sha256"],
                         pack_digest(root / ".otto" / "packs" / "mine"))
        self.assertFalse(step["granted"])
        self.commit_trust(root, tool="reconcile", pack="mine",
                          sha256=pack_digest(root / ".otto" / "packs" / "mine"))
        status, out, _ = self.invoke(root, "update", "mine", "--json")
        self.assertEqual(status, 0)
        self.assertTrue(json.loads(out)["trust_step"]["granted"])

    def test_a_grant_for_another_pack_is_not_a_grant_for_this_one(self):
        root = self.workspace()
        self.pack(root, "mine", extra=TOOL_RECONCILE)
        self.invoke(root, "add", "mine", "--origin", "local")
        # right tool, right digest, wrong pack: run_tool refuses this too
        self.commit_trust(root, tool="reconcile", pack="other",
                          sha256=pack_digest(root / ".otto" / "packs" / "mine"))
        status, out, _ = self.invoke(root, "update", "mine", "--json")
        self.assertEqual(status, 0)
        self.assertFalse(json.loads(out)["trust_step"]["granted"])

    def test_a_repo_without_a_commit_is_refused(self):
        root = self.workspace()
        self.pack(root, "mine")
        self.invoke(root, "add", "mine", "--origin", "local")
        repo, _ = self.remote()
        status, _, err = self.invoke(root, "update", "mine", "--repo", str(repo))
        self.assertEqual(status, 1)
        self.assertIn("pass --commit too", err)

    def test_a_grant_for_the_candidate_bytes_is_the_trust_step_done(self):
        repo, first = self.remote()
        root = self.workspace()
        self.invoke(root, "add", "vend", "--origin", "git", "--repo", str(repo),
                    "--commit", first)
        second = self.advance(repo, NEXT)
        self.commit_trust(root, tool="reconcile", pack="vend",
                          sha256=pack_digest(self.stage_candidate(repo, second)))
        status, out, _ = self.invoke(root, "update", "vend", "--commit", second, "--json")
        self.assertEqual(status, 0)
        self.assertTrue(json.loads(out)["trust_step"]["granted"])

    def test_table_form_contributions_are_listed_by_their_composer_kind(self):
        repo, first = self.remote()
        root = self.workspace()
        self.invoke(root, "add", "vend", "--origin", "git", "--repo", str(repo),
                    "--commit", first)
        second = self.advance(repo, NEXT_TABLE_FORM)
        status, out, _ = self.invoke(root, "update", "vend", "--commit", second, "--json")
        self.assertEqual(status, 0)
        self.assertEqual(
            {(item["kind"], item["id"]) for item in json.loads(out)["unselected_new_items"]},
            {("roles", "auditor"), ("workstreams", "investigate"),
             ("extensions", "accountant-review")})

    def test_a_grant_only_on_the_branch_is_not_the_trust_step_done(self):
        # ``otto tool`` reads the grant at ``origin/main``, so a session's own
        # unmerged commit is not a grant: the preview must agree and refuse it.
        root = self.workspace()
        self.pack(root, "mine", extra=TOOL_RECONCILE)
        self.invoke(root, "add", "mine", "--origin", "local")
        self.commit_trust(root, tool="reconcile", pack="mine", ref="HEAD",
                          sha256=pack_digest(root / ".otto" / "packs" / "mine"))
        status, out, _ = self.invoke(root, "update", "mine", "--json")
        self.assertEqual(status, 0)
        self.assertFalse(json.loads(out)["trust_step"]["granted"])
        # and the real runner refuses the same run: preview and ``otto tool`` agree
        with self.assertRaises(tool_runner.ToolRefused):
            self.run_otto_tool(root)

    def test_a_grant_on_origin_main_is_the_trust_step_done(self):
        # A grant that landed on ``main`` first is honoured by preview and runner.
        root = self.workspace()
        self.pack(root, "mine", extra=TOOL_RECONCILE)
        self.invoke(root, "add", "mine", "--origin", "local")
        self.commit_trust(root, tool="reconcile", pack="mine",
                          sha256=pack_digest(root / ".otto" / "packs" / "mine"))
        status, out, _ = self.invoke(root, "update", "mine", "--json")
        self.assertEqual(status, 0)
        self.assertTrue(json.loads(out)["trust_step"]["granted"])
        status, spawn = self.run_otto_tool(root)
        self.assertEqual(status, 0)
        self.assertTrue(spawn.called)

    def test_a_narrowing_grant_that_omits_a_declared_operation_is_not_granted(self):
        # ``run_tool`` refuses an operation its grant does not approve; so must
        # the preview, rather than reading a narrowing grant as the step done.
        root = self.workspace()
        self.pack(root, "mine", extra=TOOL_RECONCILE)
        self.invoke(root, "add", "mine", "--origin", "local")
        # the same narrowing grant on both refs, so only the operation set can
        # decide: a preview that ignores it reads the step as done.
        self.commit_trust(root, tool="reconcile", pack="mine", operations=("other-op",),
                          sha256=pack_digest(root / ".otto" / "packs" / "mine"), ref="both")
        status, out, _ = self.invoke(root, "update", "mine", "--json")
        self.assertEqual(status, 0)
        step = json.loads(out)["trust_step"]
        self.assertEqual(step["tools"][0]["operations"], ["compare"])
        self.assertFalse(step["granted"])
        with self.assertRaises(tool_runner.ToolRefused):
            self.run_otto_tool(root)

    def test_a_candidate_with_no_bytes_root_is_a_named_blocker_not_a_crash(self):
        # A wheel pack has no vendored tree, so a caller may stage a candidate
        # with no ``bytes_roots`` entry; the preview must name that, not raise.
        root = self.workspace(BASE + '[[packs]]\nid = "delivery"\norigin = "wheel"\n')
        stage = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, stage, ignore_errors=True)
        (stage / "delivery").mkdir()
        (stage / "delivery" / "pack.toml").write_text(
            'version = 1\nid = "delivery"\nname = "d"\napplies_to = "*"\nbindings = []\n',
            encoding="utf-8")
        selections = load_workspace(root, validate_registrations=False).config.packs
        plan = plan_update(root, selections, candidate_roots={"delivery": stage / "delivery"},
                           candidates={"delivery": "0" * 40})
        self.assertEqual(plan["vendored_diffs"], [])
        self.assertTrue(any("delivery" in blocker for blocker in plan["blockers"]),
                        plan["blockers"])

    def test_update_refuses_a_non_git_pack_a_floating_ref_and_a_stray_commit(self):
        root = self.workspace()
        self.pack(root, "mine")
        self.invoke(root, "add", "mine", "--origin", "local")
        status, _, err = self.invoke(root, "update", "mine", "--commit", "0" * 40)
        self.assertEqual(status, 1)
        self.assertIn("only a git pack", err)
        status, _, err = self.invoke(root, "update", "--commit", "0" * 40)
        self.assertEqual(status, 1)
        self.assertIn("give its id", err)
        repo, _ = self.remote()
        status, _, err = self.invoke(root, "update", "mine", "--repo", str(repo),
                                     "--commit", "main")
        self.assertEqual(status, 1)
        self.assertIn("only a git pack", err)
        status, _, err = self.invoke(root, "update", "ghost")
        self.assertEqual(status, 1)
        self.assertIn("no [[packs]] entry", err)

    def test_the_engine_preview_serves_a_caller_supplied_candidate(self):
        repo, first = self.remote()
        root = self.workspace()
        self.invoke(root, "add", "vend", "--origin", "git", "--repo", str(repo),
                    "--commit", first)
        second = self.advance(repo, NEXT_BYTES_ONLY, {"notes.md": "v2\n"})
        stage = self.stage_candidate(repo, second)
        selections = load_workspace(root, validate_registrations=False).config.packs
        plan = plan_update(root, selections, candidate_roots={"vend": stage},
                           candidates={"vend": second})
        self.assertEqual([f["path"] for f in plan["vendored_diffs"][0]["files"]],
                         ["notes.md"])
        self.assertEqual(plan["pack_passes_reopened"], [])


# --- PK-19: the selection and the upgrade preview agree -------------------- #

#: A local pack declaring two roles and one binding, so a selection, a
#: contribution and a binding can all be observed at once (contract §9/§11).
SELECTION_PACK = (
    'version = 1\nid = "mine"\nname = "mine"\napplies_to = "*"\n'
    '[[bindings]]\nid = "drivers"\ninstructions = "i"\nschema = "s"\nproof = "p"\n'
    '[contributes.roles.accountant]\ndescription = "reconciles"\n'
    '[contributes.roles.auditor]\ndescription = "audits"\n')

#: The ``vend`` pack's first commit: one role, so a later commit *grows* the pack.
INSTALLED_PACK = ('version = 1\nid = "vend"\nname = "v"\napplies_to = "*"\n'
                  'bindings = []\n[contributes.roles.accountant]\ndescription = "a"\n')

#: A candidate revision that *adds* a role beside the ones the workspace has.
GROWN_PACK = INSTALLED_PACK + '[contributes.roles.assessor]\ndescription = "assesses"\n'
#: A candidate revision that *adds a duty* whose ``role`` is a declared role.
GROWN_DUTY_PACK = INSTALLED_PACK + ('[[contributes.obligations]]\nid = "reconcile"\n'
                                    'role = "accountant"\ndue = "daily"\nclear = "x"\n')

#: ``interop-demo`` as the PK-27a fixtures declare it: one id, ``reconcile``,
#: contributed under two kinds — a workstream and a tool — so a bare ``select``
#: entry cannot name it (contract §11). The fixture workspaces spell both kinds
#: out; this pair of packs pins what the bare spelling earns.
DUAL_KIND_PACK = (
    'version = 1\nid = "interop-demo"\nname = "Interop demo"\napplies_to = "*"\n'
    'bindings = []\n'
    '[contributes.roles.drafter]\ndescription = "drafts"\n'
    '[[contributes.workstreams]]\nid = "reconcile"\nsource = "workstreams/reconcile.md"\n'
    '[[contributes.checks]]\nid = "freshness"\nkind = "provider_call"\n'
    'operation = "compare-windows"\nfloor = 90.0\n'
    '[[contributes.tools]]\nid = "reconcile"\noperations = ["compare-windows"]\n')


class SelectionAgreementTests(SelectionCase):
    """The preview and the installed inventory report the same frozen set (PK-19).

    The reproduced failure (``inputs.md``): with no selection a new role
    previewed as inactive appeared after apply, and an obligation sharing a
    selected role's ID also entered the inventory. Both are the composer's
    ``select`` rule seen from two sides, so ``plan_update`` reports the frozen set
    ``compose_workspace`` activates — for a missing, an empty and an explicit
    legacy selection alike.
    """

    def local(self, root: Path, *, select: str = "", pack_id: str = "mine",
              manifest_text: str = SELECTION_PACK) -> Path:
        directory = root / ".otto" / "packs" / pack_id
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "pack.toml").write_text(manifest_text, encoding="utf-8")
        entry = (f'[[packs]]\nid = "{pack_id}"\norigin = "local"\n'
                 f'path = ".otto/packs/{pack_id}"\n')
        if select:
            entry += f"select = {select}\n"
        (root / "otto.toml").write_text(
            (root / "otto.toml").read_text(encoding="utf-8") + entry, encoding="utf-8")
        return directory

    def plan(self, root: Path) -> dict:
        selections = load_workspace(root, validate_registrations=False).config.packs
        return plan_update(root, selections)

    def composed_pairs(self, root: Path) -> set:
        """Every ``(kind, id)`` the installed composition activates, bindings included."""
        workspace = load_workspace(root, validate_registrations=False)
        composed = compose_workspace(root, workspace).require_composable()
        pairs = {(c.kind, c.id) for pack in composed.packs
                 for c in composed.contributions(pack.id)}
        pairs |= {("binding", binding.id) for pack in composed.packs
                  for binding in pack.manifest.bindings}
        return pairs

    def frozen(self, plan: dict) -> set:
        return {(row["kind"], row["id"]) for row in plan["selected_items"]}

    def test_a_missing_selection_is_an_empty_preview_and_an_empty_inventory(self):
        root = self.workspace()
        plan = self.plan(root)
        self.assertEqual((plan["packs"], plan["selected_items"], plan["silent_additions"],
                          plan["blockers"]), ([], [], [], []))
        self.assertEqual(self.composed_pairs(root), set())

    def test_an_empty_selection_freezes_every_item_and_every_binding(self):
        root = self.workspace()
        self.local(root)
        plan = self.plan(root)
        self.assertEqual(self.frozen(plan),
                         {("binding", "drivers"), ("roles", "accountant"),
                          ("roles", "auditor")})
        self.assertEqual(self.frozen(plan), self.composed_pairs(root))
        self.assertEqual((plan["silent_additions"], plan["blockers"]), ([], []))

    def test_an_explicit_legacy_selection_narrows_both_readers_identically(self):
        root = self.workspace()
        self.local(root, select='["roles:accountant"]')
        plan = self.plan(root)
        self.assertEqual(self.frozen(plan),
                         {("binding", "drivers"), ("roles", "accountant")})
        self.assertEqual(self.frozen(plan), self.composed_pairs(root))

    def test_a_bare_id_naming_two_kinds_is_refused_by_both_readers(self):
        root = self.workspace()
        directory = self.local(root, select='["auditor"]')
        (directory / "pack.toml").write_text(
            SELECTION_PACK + '[[contributes.obligations]]\nid = "auditor"\n'
            'role = "auditor"\ndue = "daily"\nclear = "reconciled"\n', encoding="utf-8")
        plan = self.plan(root)
        self.assertTrue(any("ambiguous-select" in blocker for blocker in plan["blockers"]),
                        plan["blockers"])
        workspace = load_workspace(root, validate_registrations=False)
        refusals = compose_workspace(root, workspace).inventory.refusals()
        self.assertEqual([r.code for r in refusals], ["ambiguous-select"])
        # Neither reader silently activates the ambiguous id.
        self.assertNotIn(("obligations", "auditor"), self.frozen(plan))
        self.assertNotIn(("roles", "auditor"), self.frozen(plan))

    def test_a_bare_reconcile_against_the_two_kind_pack_is_refused(self):
        # PK-27a's ``interop-demo`` declares ``reconcile`` as both a workstream
        # and a tool, so the bare spelling every fixture used before the Lead's
        # re-pin (ruling 8193613705) is refused with ``ambiguous-select`` by both
        # readers, and neither kind activates silently.
        root = self.workspace()
        self.local(root, pack_id="interop-demo", manifest_text=DUAL_KIND_PACK,
                   select='["drafter", "reconcile", "freshness"]')
        plan = self.plan(root)
        self.assertTrue(any("ambiguous-select" in blocker for blocker in plan["blockers"]),
                        plan["blockers"])
        workspace = load_workspace(root, validate_registrations=False)
        composed = compose_workspace(root, workspace)
        self.assertEqual([r.code for r in composed.inventory.refusals()], ["ambiguous-select"])
        self.assertEqual(composed.contributions("interop-demo", "workstreams"), ())
        self.assertEqual(composed.contributions("interop-demo", "tools"), ())
        # The refusal is not the only line either reader reports: the two
        # unambiguous ids of the same selection still freeze.
        self.assertEqual(self.frozen(plan),
                         {("roles", "drafter"), ("checks", "freshness")})

    def test_the_kind_id_spelling_composes_both_reconcile_contributions(self):
        # The remedy the refusal names — ``kind:id`` — names one contribution per
        # kind, and both readers agree on the same frozen set.
        root = self.workspace()
        self.local(root, pack_id="interop-demo", manifest_text=DUAL_KIND_PACK,
                   select='["drafter", "workstreams:reconcile", "tools:reconcile", "freshness"]')
        plan = self.plan(root)
        self.assertEqual(plan["blockers"], [])
        self.assertEqual(self.frozen(plan),
                         {("roles", "drafter"), ("workstreams", "reconcile"),
                          ("tools", "reconcile"), ("checks", "freshness")})
        self.assertEqual(self.frozen(plan), self.composed_pairs(root))
        self.assertEqual((plan["silent_additions"], plan["blockers"]), ([], []))

    def test_a_duty_referencing_a_selected_role_does_not_activate(self):
        # A duty is activated by its own id, never by the role it names, so an
        # obligation whose ``role`` is a selected role stays inert in both
        # readers (contract §11: a duty must not silently ride in beside a role).
        root = self.workspace()
        directory = self.local(root, select='["accountant"]')
        (directory / "pack.toml").write_text(
            SELECTION_PACK + '[[contributes.obligations]]\nid = "reconcile"\n'
            'role = "accountant"\ndue = "daily"\nclear = "reconciled"\n', encoding="utf-8")
        plan = self.plan(root)
        self.assertEqual(self.frozen(plan),
                         {("binding", "drivers"), ("roles", "accountant")})
        self.assertEqual(self.frozen(plan), self.composed_pairs(root))
        self.assertEqual((plan["silent_additions"], plan["blockers"]), ([], []))

    def test_add_persists_the_accepted_contributions_explicitly(self):
        root = self.workspace()
        (root / ".otto" / "packs" / "mine").mkdir(parents=True)
        (root / ".otto" / "packs" / "mine" / "pack.toml").write_text(
            SELECTION_PACK, encoding="utf-8")
        # ``add`` records what the pack declares by pack, kind and ID rather than
        # leaving ``select`` empty (an empty list is the all-selection).
        status = main(["--root", str(root), "packs", "add", "mine", "--origin", "local"])
        self.assertEqual(status, 0)
        entry = load_workspace(root, validate_registrations=False).config.packs[0]
        self.assertEqual(entry.select, ("accountant", "auditor"))


class SilentAdditionTests(GitFixture):
    """A pin move cannot newly activate an item the workspace never named (PK-19)."""

    def advance(self, repo: Path, pack_toml: str) -> str:
        (repo / "pack.toml").write_text(pack_toml, encoding="utf-8")
        for argv in (("add", "-A"), ("-c", "user.name=t", "-c", "user.email=t@t",
                                     "commit", "-q", "-m", "grow")):
            subprocess.run(("git", "-C", str(repo), *argv), check=True, capture_output=True)
        return subprocess.run(("git", "-C", str(repo), "rev-parse", "HEAD"),
                              check=True, capture_output=True, text=True).stdout.strip()

    def vendored(self, repo: Path, first: str) -> Path:
        """A workspace with ``vend`` added at ``first``; the frozen select persisted."""
        root = self.workspace()
        status, _, err = self.invoke(root, "add", "vend", "--origin", "git",
                                     "--repo", str(repo), "--commit", first)
        self.assertEqual(status, 0, err)
        return root

    def test_add_freezes_the_selection_so_a_grown_role_cannot_land(self):
        # ``add`` persists the accepted contributions by pack, kind and ID, so a
        # later pin move that grows the pack cannot silently activate the new
        # role: the selection no longer names it, and an empty ``select`` (the
        # legacy all-selection) never stood for it in the first place.
        repo, first = self.remote(files={"pack.toml": INSTALLED_PACK})
        root = self.vendored(repo, first)
        self.assertEqual(
            load_workspace(root, validate_registrations=False).config.packs[0].select,
            ("accountant",))
        second = self.advance(repo, GROWN_PACK)

        status, out, err = self.invoke(root, "update", "vend", "--commit", second,
                                       "--apply", "--json")
        self.assertEqual(status, 0, err)
        self.assertEqual(json.loads(out)["status"], "committed")
        entry = load_workspace(root, validate_registrations=False).config.packs[0]
        self.assertEqual(entry.commit, second)
        # The new role never entered the inventory: it was never named.
        workspace = load_workspace(root, validate_registrations=False)
        composed = compose_workspace(root, workspace)
        activated = {(c.kind, c.id) for pack in composed.packs
                     for c in composed.contributions(pack.id)}
        self.assertEqual(activated, {("roles", "accountant")})

    def test_a_legacy_empty_selection_names_the_new_role_and_apply_refuses(self):
        # A hand-written declaration predating the freeze: an empty ``select`` is
        # the all-selection. The preview names the role a move would newly
        # activate, and the apply refuses before writing a byte rather than
        # letting it appear only after the bytes land (the reproduced failure).
        repo, first = self.remote(files={"pack.toml": INSTALLED_PACK})
        root = self.vendored(repo, first)
        (root / "otto.toml").write_text(
            (root / "otto.toml").read_text(encoding="utf-8").replace(
                'select = ["accountant"]\n', ""), encoding="utf-8")
        self.assertEqual(
            load_workspace(root, validate_registrations=False).config.packs[0].select, ())
        second = self.advance(repo, GROWN_PACK)

        status, out, err = self.invoke(root, "update", "vend", "--commit", second, "--json")
        self.assertEqual(status, 0, err)
        plan = json.loads(out)
        self.assertEqual([(row["kind"], row["id"]) for row in plan["silent_additions"]],
                         [("roles", "assessor")])

        before = {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}
        status, _, err = self.invoke(root, "update", "vend", "--commit", second, "--apply")
        self.assertEqual(status, 1)
        self.assertIn("roles assessor", err)
        self.assertIn("would newly activate", err)
        self.assertEqual({p: p.read_bytes() for p in root.rglob("*") if p.is_file()}, before)


class DutySilentAdditionTests(GitFixture):
    """A newly declared duty that shares a role's name is named, never activated (PK-19)."""

    def test_a_new_duty_is_a_silent_addition_and_apply_refuses(self):
        repo, first = self.remote(files={"pack.toml": INSTALLED_PACK})
        root = self.workspace()
        status, _, err = self.invoke(root, "add", "vend", "--origin", "git",
                                     "--repo", str(repo), "--commit", first)
        self.assertEqual(status, 0, err)
        # Legacy empty selection: the candidate's new duty names the role it
        # serves, but a duty activates by its own id, so the preview must list it
        # as a silent addition and the apply must refuse.
        (root / "otto.toml").write_text(
            (root / "otto.toml").read_text(encoding="utf-8").replace(
                'select = ["accountant"]\n', ""), encoding="utf-8")
        (repo / "pack.toml").write_text(GROWN_DUTY_PACK, encoding="utf-8")
        for argv in (("add", "-A"), ("-c", "user.name=t", "-c", "user.email=t@t",
                                     "commit", "-q", "-m", "grow")):
            subprocess.run(("git", "-C", str(repo), *argv), check=True, capture_output=True)
        second = subprocess.run(("git", "-C", str(repo), "rev-parse", "HEAD"),
                                check=True, capture_output=True, text=True).stdout.strip()

        status, out, err = self.invoke(root, "update", "vend", "--commit", second, "--json")
        self.assertEqual(status, 0, err)
        plan = json.loads(out)
        self.assertEqual([(row["kind"], row["id"]) for row in plan["silent_additions"]],
                         [("obligations", "reconcile")])
        status, _, err = self.invoke(root, "update", "vend", "--commit", second, "--apply")
        self.assertEqual(status, 1)
        self.assertIn("obligations reconcile", err)


class SettingsInputsTests(SelectionCase):
    """``otto settings`` reports the pack inputs through the same engine."""

    def test_pack_inputs_report_the_selection_the_trust_path_and_the_scope(self):
        root = self.workspace(BASE
                              + '[[packs]]\nid = "delivery"\norigin = "wheel"\nselect = ["software"]\n')
        self.pack(root, "mine")
        (root / "otto.toml").write_text(
            (root / "otto.toml").read_text(encoding="utf-8")
            + '[[packs]]\nid = "mine"\norigin = "local"\npath = ".otto/packs/mine"\n',
            encoding="utf-8")
        inputs = pack_inputs(root, workspace_config)
        self.assertEqual([(row["id"], row["origin"], row["current"])
                          for row in inputs["packs"]],
                         [("delivery", "wheel", True), ("mine", "local", True)])
        self.assertEqual(inputs["packs"][0]["select"], ["software"])
        self.assertEqual(inputs["trust"]["path"], ".otto/trust.toml")
        self.assertEqual(inputs["ratchet"], {})
        self.assertIn("never authority", inputs["scope"])

    def test_pack_inputs_are_empty_without_a_selection(self):
        inputs = pack_inputs(self.workspace(), workspace_config)
        self.assertEqual(inputs["packs"], [])
        self.assertEqual(inputs["trust"]["tools"], [])
