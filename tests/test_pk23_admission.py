"""PK-23 focused proof — validate compatibility and trust before activation.

The card (``dev/projects/interoperable-packs/tasks.md`` row ``PK-23``) requires
one admission predicate that gates both a selection reader and the tool runner,
so a reader and a runner can never disagree, and it must decide *before* a byte
is written. What is asserted here, in the card's own order:

* the ``applies_to`` host, ``requires.capabilities``, ``requires.packs`` and a
  selected contribution's ``role`` are each refused by name, and a universal
  pack is admitted everywhere;
* a triage alone works without the pack's optional sweep-coordinator role;
* the staged **Git bytes** are what is validated, not a working tree;
* a failed ``otto packs add`` leaves the tree, the Git index and ``.otto/``
  state unchanged;
* a selected tool is admitted to the reader and the runner alike, a deselected
  tool is not, and a non-admitted pack is refused by the same predicate on both
  sides;
* the ref-only trust grant is read from the immutable Git OID, so a revocation
  refuses the tool at both a root workspace and a nested ``dev/`` root.

Run it as::

    python3 -m unittest tests.test_pk23_admission
"""
from __future__ import annotations

import io
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
import subprocess
import tempfile
import unittest

from otto import config as otto_config
from otto.cli import main
from otto.pack_cli import _declared_tool
from otto.pack_manifest import (APPLIES_TO, MISSING_ROLE, UNMET_CAPABILITY,
                                admit, load_pack)
from otto.tool_runner import ToolRefused, declared_tools, load_trust, run_tool

from tests.pk27a_consumer_fixtures import GIT_ENV, git_repo

REPO = Path(__file__).resolve().parents[1]
BASE = 'version = 1\n[workspace]\nname = "demo"\nskill_namespace = "demo-"\n'


def _git(root: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(root), *args], env=GIT_ENV,
                          check=True, capture_output=True, text=True)


def _pack_dir(base: Path, pack_id: str, manifest: str) -> Path:
    directory = base / ".otto" / "packs" / pack_id
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "pack.toml").write_text(manifest, encoding="utf-8")
    return directory


def _manifest(pack_id: str, *, applies_to: str = '"*"', requires: str = "",
              contributions: str = "") -> str:
    return (f'version = 1\nid = "{pack_id}"\nname = "{pack_id}"\n'
            f"applies_to = {applies_to}\n"
            + (f"[requires]\n{requires}\n" if requires else "")
            + contributions)


class AdmissionCase(unittest.TestCase):
    def workspace(self, otto_toml: str = BASE) -> Path:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name).resolve()
        (root / "otto.toml").write_text(otto_toml, encoding="utf-8")
        return root

    def invoke(self, root: Path, *argv: str):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            status = main(["--root", str(root), "packs", *argv])
        return status, out.getvalue(), err.getvalue()

    def refusal_code(self, call, *args, **kwargs) -> str:
        try:
            result = call(*args, **kwargs)
        except ValueError as exc:  # Refused subclasses ValueError
            code = getattr(exc, "code", None)
            if code is None:
                raise
            return str(code)
        raise AssertionError(f"{call} did not refuse: {result!r}")


class PredicateTests(AdmissionCase):
    """The one predicate refuses each closed surface by name (contract §2)."""

    def test_wrong_host_missing_capability_incompatible_requires_and_missing_role(self):
        base = self.workspace()
        host = load_pack(_pack_dir(base, "hub-only", _manifest("hub-only", applies_to='["hub"]')))
        self.assertEqual([r.code for r in admit(host, host="software")], [APPLIES_TO])
        self.assertEqual(admit(host, host="hub", capabilities=("boards",)), ())

        capability = load_pack(_pack_dir(
            base, "needs-boards", _manifest("needs-boards", requires='capabilities = ["boards"]')))
        self.assertEqual([r.code for r in admit(capability, capabilities=())], [UNMET_CAPABILITY])
        self.assertEqual(admit(capability, capabilities=("boards",)), ())

        requires = load_pack(_pack_dir(
            base, "needs-delivery", _manifest("needs-delivery", requires='packs = ["delivery>=2.0"]')))
        self.assertEqual([r.code for r in admit(requires, versions={"delivery": "1.0.0"})],
                         ["incompatible-requires"])
        self.assertEqual(admit(requires, versions={"delivery": "2.1.0"}), ())

        role = load_pack(_pack_dir(
            base, "binds-role",
            _manifest("binds-role",
                      contributions='[[contributes.obligations]]\n'
                                    'id = "sweep-due"\nrole = "coordinator"\ndue = "weekly"\n'
                                    'clear = "done"\n')))
        self.assertEqual([r.code for r in admit(role, select=["sweep-due"])], [MISSING_ROLE])
        self.assertEqual(admit(role, select=["sweep-due"], roles=("coordinator",)), ())

    def test_triage_alone_is_admissible_without_the_sweep_role(self):
        """The desloppify pack: findings without scheduling a coordinator."""
        manifest = load_pack(REPO / "packs" / "desloppify")
        context = {"capabilities": ("releases", "checks", "boards"),
                   "versions": {"delivery": "1.0.0"}}
        triage = ["desloppify-triage", "deslop-findings", "deslop-board"]
        self.assertEqual(admit(manifest, select=triage, **context), ())
        # The sweep obligation alone names a role this selection never took.
        self.assertEqual([r.code for r in admit(manifest, select=["deslop-sweep-due"], **context)],
                         [MISSING_ROLE])
        self.assertEqual(admit(manifest, select=["deslop-sweep-due", "sweep-coordinator"],
                               **context), ())


class StagedBytesTests(AdmissionCase):
    """Compatibility is decided against the staged Git bytes, never a worktree."""

    def test_staged_git_bytes_are_validated_and_a_failure_leaves_no_partial_change(self):
        origin = self.workspace() / "origin"
        eligible = _manifest("staged-demo")
        ineligible = _manifest("staged-demo", requires='capabilities = ["time-travel"]')
        first, second = git_repo(origin, [
            ("eligible", {"pack.toml": eligible}, ()),
            ("ineligible", {"pack.toml": ineligible}, ()),
        ])
        # A local file:// fetch of an exact SHA needs the object advertised.
        _git(origin, "config", "uploadpack.allowAnySHA1InWant", "true")

        root = self.workspace()
        _git(root, "init", "--quiet", "--initial-branch=main")
        _git(root, "add", "--all")
        _git(root, "commit", "--quiet", "--message", "base")
        before = (root / "otto.toml").read_bytes()
        before_status = _git(root, "status", "--porcelain").stdout

        # The ineligible *staged* commit is refused before anything is written.
        status, _out, err = self.invoke(
            root, "add", "staged-demo", "--origin", "git",
            "--repo", f"file://{origin}", "--commit", second)
        self.assertEqual(status, 1)
        self.assertIn(UNMET_CAPABILITY, err)
        self.assertEqual((root / "otto.toml").read_bytes(), before)
        self.assertFalse((root / ".otto" / "packs" / "staged-demo").exists())
        packs = root / ".otto" / "packs"
        leftovers = list(packs.glob(".stage-*")) if packs.exists() else []
        self.assertEqual(leftovers, [], "a refused add must leave no staging directory")
        self.assertEqual(_git(root, "status", "--porcelain").stdout, before_status)

        # The eligible staged commit is admitted and vendored.
        status, _out, _err = self.invoke(
            root, "add", "staged-demo", "--origin", "git",
            "--repo", f"file://{origin}", "--commit", first)
        self.assertEqual(status, 0)
        self.assertTrue((root / ".otto" / "packs" / "staged-demo" / "pack.toml").is_file())


class ReaderRunnerAgreementTests(AdmissionCase):
    """The same predicate gates the selection reader and the tool runner."""

    def _workspace_with_pack(self, pack_id: str, manifest: str, select: str) -> Path:
        root = self.workspace(BASE + f'[[packs]]\nid = "{pack_id}"\norigin = "local"\n'
                                    f'path = ".otto/packs/{pack_id}"\n'
                                    f"select = [{select}]\n")
        _pack_dir(root, pack_id, manifest)
        return root

    def test_selected_tool_is_admitted_and_a_deselected_tool_is_not(self):
        root = self._workspace_with_pack(
            "demo",
            _manifest("demo",
                      contributions='[contributes.roles.drafter]\ndescription = "drafts"\n'
                                    '[[contributes.tools]]\nid = "demo-tool"\noperations = ["scan"]\n'),
            '"tools:demo-tool", "roles:drafter"')
        workspace = otto_config.load_workspace(root, validate_registrations=False)
        declaration, pack_root, _manifest_, _selection = _declared_tool(
            root, workspace, "demo-tool", otto_config)
        self.assertEqual(declaration.operations, ("scan",))
        # Admitted to the runner too: it proceeds to the ref-only trust check.
        self.assertEqual(self.refusal_code(
            run_tool, "demo-tool", "scan", declared=declaration, pack_root=pack_root,
            workspace=root, admission=()), "untrusted-tool")

        deselected = self._workspace_with_pack(
            "demo",
            _manifest("demo",
                      contributions='[contributes.roles.drafter]\ndescription = "drafts"\n'
                                    '[[contributes.tools]]\nid = "demo-tool"\noperations = ["scan"]\n'),
            '"roles:drafter"')
        workspace = otto_config.load_workspace(deselected, validate_registrations=False)
        self.assertEqual(self.refusal_code(
            _declared_tool, deselected, workspace, "demo-tool", otto_config), "unknown-tool")

    def test_a_non_admitted_pack_is_refused_by_the_same_predicate_on_both_sides(self):
        root = self._workspace_with_pack(
            "needs-unknown",
            _manifest("needs-unknown", requires='capabilities = ["time-travel"]',
                      contributions='[[contributes.tools]]\nid = "unknown-tool"\noperations = ["scan"]\n'),
            '"tools:unknown-tool"')
        workspace = otto_config.load_workspace(root, validate_registrations=False)
        # The reader withholds the tool of a pack whose host cannot provide a
        # capability it requires...
        self.assertEqual(self.refusal_code(
            _declared_tool, root, workspace, "unknown-tool", otto_config), UNMET_CAPABILITY)
        # ...and the runner refuses the same predicate's refusals before any spawn.
        manifest = load_pack(root / ".otto" / "packs" / "needs-unknown")
        refusals = admit(manifest, host=None, capabilities=(), versions={},
                         select=["tools:unknown-tool"])
        self.assertEqual([r.code for r in refusals], [UNMET_CAPABILITY])
        tool = declared_tools(manifest.contributes, pack="needs-unknown")[0]
        spawned = []
        with self.assertRaises(ToolRefused) as caught:
            run_tool("unknown-tool", "scan", declared=tool,
                     pack_root=root / ".otto" / "packs" / "needs-unknown", workspace=root,
                     admission=refusals, spawn=lambda *a, **k: spawned.append(a))
        self.assertEqual(caught.exception.code, UNMET_CAPABILITY)
        self.assertEqual(spawned, [])


class TrustRevocationTests(AdmissionCase):
    """The ref-only grant is read from the immutable OID; revocation refuses."""

    def _revocation_commits(self, dest: Path) -> tuple[str, str]:
        granted = ('schema = 1\n[[grant]]\ntool = "reconcile"\npack = "interop-demo"\n'
                   'origin = "git"\nsha256 = "' + "a" * 64 + '"\nexecutable = "tools/reconcile"\n')
        revoked = "schema = 1\ngrant = []\n"
        return git_repo(dest, [
            ("grant", {".otto/trust.toml": granted}, ()),
            ("revoke", {".otto/trust.toml": revoked}, ()),
        ])

    def test_grant_is_read_from_the_oid_and_revocation_refuses_at_root_and_dev(self):
        for sub in (".", "dev"):
            root = self.workspace() / sub
            root.mkdir(parents=True, exist_ok=True)
            (root / "otto.toml").write_text(BASE, encoding="utf-8")
            _git(root, "init", "--quiet", "--initial-branch=main")
            first, _second = self._revocation_commits(root)
            # The earlier revision carried the grant, read from its OID...
            self.assertIsNotNone(load_trust(first, repo=root).for_tool("reconcile"))
            # ...and the revoking revision does not, so the tool is untrusted.
            self.assertIsNone(load_trust(str(root), repo=root).for_tool("reconcile"))


if __name__ == "__main__":
    unittest.main()
