"""PK-27b — rehearse independent adoption on five disposable roots.

The card: *"Rehearse independent adoption on five disposable roots. Installed-
package integration tests, local Git fixtures and project evidence. Exercise
fresh software, a solo Lean workspace, manual edits, additions and replacement.
Include Desloppify and GPU qualification separately and together. Bump base,
add-on and both. Update two roots while three retain identical tracked hashes.
Prove safe versus held rolling updates with PK-23 and PK-24 active, conflicts,
no unexpected duty, offline replay, two install orders on one host,
interruption, both removals and rollback."*

Everything below runs the **installed** mechanism — the real ``otto`` engine,
the real shipped packs (``packs/desloppify`` and ``packs/gpu-qualification``)
and real local Git repositories — against five throwaway workspaces in temp
directories. No network, no publication, no pin bump, no ``dev/otto.toml``
edit and no task-table tick is reached: the pack tool runs and the Git fetches
are exercised under :func:`tests.pk27a_consumer_fixtures.offline`, which raises
on any socket.

The five roots (each a fresh temp dir plus a local Git repo) reuse the PK-27a
fixtures and their replay helpers rather than inventing new data:

======================  ===================  ==================================
Card shape              Root here            Fixture / construction
======================  ===================  ==================================
fresh software          ``fresh``            ``workspaces/fresh-software``
solo Lean workspace     ``lean``             ``workspaces/solo-lean``
manual local edits      ``edits``            ``workspaces/manual-divergence``
optional addition       ``addition``         ``fresh-software`` + Desloppify
                                             and GPU qualification added later
replacement             ``replacement``      ``fresh-software`` + a
                                             ``[guidance.replacements]`` entry
======================  ===================  ==================================

The prerequisite rows this row joins — PK-21/22 (transaction + removal
ownership), PK-23 (admission), PK-24 (live review inputs), PK-25 (effective
comparison), PK-26 (GPU pack), PK-27a (fixtures) — are consumed through their
public seams (:func:`otto.inventory.effective_items`, ``otto.pack_cli``,
``otto.pack_manifest``, ``scripts/bump_workspace_pin``) rather than
re-implemented.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
import unittest.mock as mock
from contextlib import contextmanager, redirect_stderr, redirect_stdout
from importlib import util as importlib_util
from pathlib import Path

from otto import adaptations as A
from otto import config as otto_config
from otto import pack_cli, transitions
from otto.cli import main
from otto.config import load_workspace
from otto.core.resources import PACKAGE_ROOT
from otto.inventory import compose_workspace, effective_items
from otto.pack_manifest import admit, load_pack, pack_digest, verify_selection
from tests.pk27a_consumer_fixtures import (GIT_ENV, catalogue, git_repo,
                                           materialise, offline, source_path)

REPO_ROOT = Path(__file__).resolve().parents[1]
DESLOPPIFY = REPO_ROOT / "packs" / "desloppify"
GPU_QUALIFICATION = REPO_ROOT / "packs" / "gpu-qualification"

#: The five roots and the committed PK-27a fixture each one materialises.
SHAPES = {"fresh": "fresh-software", "lean": "solo-lean", "edits": "manual-divergence",
          "addition": "fresh-software", "replacement": "fresh-software"}

#: The real packs the ``addition`` root adds later (vendored by the workspace,
#: exactly as the packs' own tests select them).
REAL_PACKS = {"desloppify": DESLOPPIFY, "gpu-qualification": GPU_QUALIFICATION}

_TOOL_OPERATIONS = {"desloppify": '["scan", "report", "board"]',
                    "gpu-qualification": '["verify", "report"]'}


def item_parts(item: str) -> tuple[str, str, str]:
    """Split one ``pack/kind:id`` effective item into its three names."""
    pack, rest = item.split("/", 1)
    kind, ident = rest.split(":", 1)
    return pack, kind, ident


#: The workspace-relative local file the ``replacement`` root substitutes for a
#: pack target. Its basename is unique under the root, so the PK-25
#: ``_local_replacement`` lookup resolves exactly one file.
_REPLACEMENT_TARGET = "workspace:pk27b-replacement:team/reconcile"


def _load_bump_module():
    """Load ``scripts/bump_workspace_pin.py`` by path (``scripts/`` is not a package)."""
    path = REPO_ROOT / "scripts" / "bump_workspace_pin.py"
    spec = importlib_util.spec_from_file_location("pk27b_bump_workspace_pin", path)
    module = importlib_util.module_from_spec(spec)
    sys.modules[spec.name] = module  # the frozen dataclasses need their own module
    spec.loader.exec_module(module)
    return module


bump = _load_bump_module()


def pack_writes(source: Path) -> dict[str, str]:
    """Every file under ``source`` as ``{relative path: exact text}``.

    The two example packs and the PK-27a ``interop-demo`` source trees are all
    UTF-8 text, so a local Git origin can be rebuilt from them byte for byte.
    """
    return {p.relative_to(source).as_posix(): p.read_text(encoding="utf-8")
            for p in sorted(source.rglob("*"))
            if p.is_file() and "__pycache__" not in p.parts}


def composed_items(root: Path) -> frozenset:
    """Every effective ``pack/kind:id`` the composed workspace activates."""
    workspace = load_workspace(root, validate_registrations=False)
    composed = compose_workspace(root, workspace, package_root=PACKAGE_ROOT)
    found = set()
    for pack in composed.packs:
        entry = next(e for e in workspace.config.packs if e.id == pack.id)
        found |= {f"{pack.id}/{kind}:{ident}"
                  for kind, ident in effective_items(pack.manifest, entry.select)}
    return frozenset(found)


def declared_items(pack_id: str, select) -> frozenset:
    """The effective ``pack/kind:id`` set a real pack's *own* manifest declares."""
    manifest = load_pack(REAL_PACKS[pack_id])
    return frozenset(f"{pack_id}/{kind}:{ident}"
                     for kind, ident in effective_items(manifest, select))


@contextmanager
def quiet_children():
    """Silence a granted child's inherited stdout, not the test's own writes."""
    saved = os.dup(1)
    null = os.open(os.devnull, os.O_WRONLY)
    os.dup2(null, 1)
    try:
        yield
    finally:
        os.dup2(saved, 1)
        os.close(saved)
        os.close(null)


class RehearsalCase(unittest.TestCase):
    """Five disposable roots, one deterministic local Git origin, offline tools."""

    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.tmp = Path(temporary.name).resolve()
        self._roots = 0
        # One local Git origin reproducing the PK-27a ``interop-demo`` source:
        # previous, candidate, and a prose-only ("safe") fix of the candidate.
        self.origin = self.tmp / "origin" / "interop-demo"
        fix = pack_writes(source_path("candidate"))
        fix["workstreams/reconcile.md"] += "\n<!-- shared fix -->\n"
        self.previous, self.candidate, self.safe = git_repo(self.origin, [
            ("previous", pack_writes(source_path("previous")), ()),
            ("candidate", pack_writes(source_path("candidate")), ("legacy/obsolete.md",)),
            ("safe", fix, ()),
        ])
        # A non-tip commit has to be fetchable offline from a plain local path.
        for repo in (self.origin,):
            self.git(repo, "config", "uploadpack.allowAnySHA1InWant", "true")
        self.assertEqual(pack_digest(self.stage(self.candidate)),
                         catalogue()["sources"]["candidate"]["digest"],
                         "the local Git fixture must reproduce the captured source digest")

    # -- Git plumbing -------------------------------------------------------- #

    def git(self, root: Path, *argv: str) -> str:
        """One ``git`` command under the pinned fixture identity."""
        done = subprocess.run(["git", "-C", str(root), *argv], env=GIT_ENV,
                              capture_output=True, text=True)
        if done.returncode:
            raise AssertionError(f"git {' '.join(argv)} failed: {done.stderr.strip()}")
        return done.stdout.strip()

    def commit(self, root: Path, message: str = "fixture") -> str:
        """Commit the tree and publish it as ``refs/remotes/origin/main``.

        The ref is what a granted ``otto tool`` run reads for its trusted branch
        policy, so every root carries it — as the pack tests' own fixtures do.
        """
        self.git(root, "add", "-f", "-A")
        self.git(root, "commit", "-q", "--allow-empty", "-m", message)
        revision = self.git(root, "rev-parse", "HEAD")
        self.git(root, "update-ref", "refs/remotes/origin/main", revision)
        return revision

    def recorded_tree(self, root: Path, revision: str) -> dict[str, str]:
        """``{path: blob oid}`` for every file in ``revision``'s committed tree."""
        rows = {}
        for line in self.git(root, "ls-tree", "-r", revision).splitlines():
            meta, path = line.split("\t", 1)
            rows[path] = meta.split()[2]
        return rows

    def live_tree(self, root: Path, paths) -> dict[str, str]:
        """``{path: blob oid}`` for the bytes on disk now (``GONE`` when absent)."""
        return {path: (self.git(root, "hash-object", path)
                       if (root / path).is_file() else "GONE")
                for path in paths}

    def present_files(self, root: Path) -> list[str]:
        """Every file on disk except the Git plumbing and the runtime ledger.

        ``.otto/commit.db`` is the transaction engine's own durable record and
        is written by any run, so it is not part of the workspace's content.
        """
        return sorted(p.relative_to(root).as_posix() for p in root.rglob("*")
                      if p.is_file() and not p.relative_to(root).as_posix().startswith(".git/")
                      and p.relative_to(root).as_posix() != ".otto/commit.db")

    def tracked(self, root: Path) -> list[str]:
        return sorted(self.git(root, "ls-files").splitlines())

    def tracked_digest(self, root: Path) -> str:
        """A stable sha256 over every *tracked* file (paths and bytes).

        Runtime state such as ``.otto/commit.db`` is untracked, so this is the
        workspace's tracked-hash identity — the thing an unrelated root must not
        disturb and a rollback must restore.
        """
        rows = []
        for relative in self.tracked(root):
            path = root / relative
            digest = hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else "GONE"
            rows.append(f"{relative}\0{digest}")
        return hashlib.sha256("\n".join(rows).encode("utf-8")).hexdigest()

    def archive(self, repo: Path, commit: str) -> bytes:
        return subprocess.run(["git", "-C", str(repo), "archive", "--format=tar", commit],
                              env=GIT_ENV, check=True, capture_output=True).stdout

    def stage(self, commit: str, pack_id: str = "interop-demo") -> Path:
        """The pack tree ``commit`` holds, extracted exactly as ``_fetch`` would.

        ``git archive`` is what ``otto packs add/update`` reads, so the staged
        bytes are the bytes the engine would vendor — never a second dialect.
        """
        dest = self.tmp / f"stage-{commit[:8]}-{pack_id}" / pack_id
        dest.mkdir(parents=True, exist_ok=True)
        with tarfile.open(fileobj=io.BytesIO(self.archive(self.origin, commit))) as tar:
            tar.extractall(dest, filter="data")
        return dest

    # -- Roots --------------------------------------------------------------- #

    def root(self, name: str) -> Path:
        """Build one disposable root: a fixture copy, a local Git repo, its extras."""
        self._roots += 1
        root = materialise(SHAPES[name], self.tmp / f"{name}-{self._roots}")
        if name == "replacement":
            with (root / "otto.toml").open("a", encoding="utf-8") as handle:
                handle.write('\n[guidance.replacements]\n'
                             f'"otto:workstreams/reconcile" = "{_REPLACEMENT_TARGET}"\n')
            local = root / "agent" / "team" / "reconcile.md"
            local.parent.mkdir(parents=True, exist_ok=True)
            local.write_text("# Workspace reconciliation\n\n"
                             "The workspace keeps its own procedure here.\n", encoding="utf-8")
        self.git(root, "init", "-q")
        self.commit(root, "initial")
        if name == "addition":
            for pack_id in ("desloppify", "gpu-qualification"):
                self.add_local(root, pack_id)
            self.commit(root, "addition")
        return root

    def five_roots(self) -> dict[str, Path]:
        return {name: self.root(name) for name in SHAPES}

    # -- Pack selection ------------------------------------------------------ #

    def invoke(self, root: Path, *argv: str):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            status = main(["--root", str(root), "packs", *argv])
        return status, out.getvalue(), err.getvalue()

    def run_tool(self, root: Path, *argv: str):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err), quiet_children():
            status = main(["--root", str(root), "tool", *argv])
        return status, out.getvalue(), err.getvalue()

    def add_local(self, root: Path, pack_id: str) -> None:
        """Vendor one real pack and select it through the installed ``packs add``."""
        vendor = root / ".otto" / "packs" / pack_id
        if not vendor.exists():
            shutil.copytree(REAL_PACKS[pack_id], vendor,
                            ignore=shutil.ignore_patterns("__pycache__", ".git"))
        status, _out, err = self.invoke(root, "add", pack_id, "--origin", "local")
        self.assertEqual(status, 0, err)

    def add_git(self, root: Path, pack_id: str, repo: Path, commit: str) -> None:
        status, _out, err = self.invoke(root, "add", pack_id, "--origin", "git",
                                        "--repo", str(repo), "--commit", commit)
        self.assertEqual(status, 0, err)

    def grant(self, root: Path, pack_id: str) -> None:
        """A ref-only trust grant for exactly the vendored bytes, then commit it."""
        vendor = root / ".otto" / "packs" / pack_id
        (root / ".otto" / "trust.toml").write_text(
            "schema = 1\n\n[[grant]]\n"
            f'tool = "{pack_id}"\npack = "{pack_id}"\norigin = "local"\n'
            f'sha256 = "{pack_digest(vendor)}"\n'
            f'executable = "{vendor / "tools" / pack_id}"\n'
            f"operations = {_TOOL_OPERATIONS[pack_id]}\n", encoding="utf-8")
        self.commit(root, "trust grant")

    def desloppify_origin(self) -> tuple[Path, str, str]:
        """A local Git origin for Desloppify: the shipped pack, then a new duty.

        ``v2`` adds a second ``[[bindings]]`` entry — a binding is activated by
        *selecting the pack* and can never be named in ``select`` (contract §9),
        so a move that brings one genuinely newly activates a duty the workspace
        never asked for.
        """
        repo = self.tmp / "desloppify-origin"
        first = pack_writes(DESLOPPIFY)
        second = dict(first)
        second["pack.toml"] = first["pack.toml"].rstrip("\n") + (
            '\n[[bindings]]\nid = "sweep-policy"\n'
            'instructions = "adapt/find-sweep-policy.md"\n'
            'schema = "schemas/sweep-policy.json"\n'
            'proof = "measured-by-desloppify-scan"\n')
        second["adapt/find-sweep-policy.md"] = "# Find the sweep policy\n"
        second["schemas/sweep-policy.json"] = "{}\n"
        commits = git_repo(repo, [("v1", first, ()), ("v2", second, ())])
        self.git(repo, "config", "uploadpack.allowAnySHA1InWant", "true")
        return repo, *commits

    # -- Readings ------------------------------------------------------------ #

    def workspace(self, root: Path):
        return load_workspace(root, validate_registrations=False)

    def entry(self, root: Path, pack_id: str):
        return next(e for e in self.workspace(root).config.packs if e.id == pack_id)

    def composition(self, root: Path):
        workspace = self.workspace(root)
        return workspace, compose_workspace(root, workspace, package_root=PACKAGE_ROOT)

    def refusals(self, root: Path):
        _workspace, composed = self.composition(root)
        return composed.inventory.refusals()


class FiveRootTests(RehearsalCase):
    """Card: the five disposable roots exist, are distinct, and compose as declared."""

    def test_five_roots_are_distinct_tracked_trees_each_with_a_local_git_repo(self):
        roots = self.five_roots()
        self.assertEqual(sorted(roots), ["addition", "edits", "fresh", "lean", "replacement"])
        digests = {}
        for name, root in roots.items():
            self.assertTrue((root / ".git").is_dir(), f"{name} has no local Git repo")
            digests[name] = self.tracked_digest(root)
        self.assertEqual(len(set(digests.values())), 5, digests)
        # A root that selects the wheel `delivery` base composes with no refusal.
        for name in ("fresh", "addition", "replacement"):
            self.assertEqual(self.refusals(roots[name]), (), name)
        # The solo Lean repo authors its own pack and the manual-divergence root
        # keeps only that pack: both leave the base pack their own pack declares
        # unselected, so each one refusal is that declared dependency named by
        # PK-23's predicate — a visible admission fact, not a defect.
        for name in ("lean", "edits"):
            refusals = self.refusals(roots[name])
            self.assertEqual([r.code for r in refusals], ["unmet-requires"], name)
            self.assertIn("delivery", refusals[0].detail)
        self.assertEqual([e.origin for e in self.workspace(roots["lean"]).config.packs], ["local"])
        self.assertIn("guidance", (roots["replacement"] / "otto.toml").read_text(encoding="utf-8"))


class AdditionTests(RehearsalCase):
    """Card: Desloppify alone, GPU alone, both together — and no unexpected duty."""

    def _added(self, root: Path, pack_ids) -> set[str]:
        before = set(composed_items(root))
        for pack_id in pack_ids:
            self.add_local(root, pack_id)
        after = set(composed_items(root))
        self.assertTrue(before <= after, "adding a pack never drops an existing item")
        return after - before

    def test_desloppify_alone_selects_and_runs_offline_without_a_new_duty(self):
        root = self.root("fresh")
        added = self._added(root, ["desloppify"])
        entry = self.entry(root, "desloppify")
        self.assertEqual(added, set(declared_items("desloppify", entry.select)),
                         "the delta is exactly the pack's own declaration, nothing more")
        self.assertEqual({ident for _pack, kind, ident in map(item_parts, added)
                          if kind == "roles"},
                         {"sweep-coordinator"}, "no unexpected role appears")
        self.assertEqual({ident for _pack, kind, ident in map(item_parts, added)
                          if kind == "obligations"},
                         {"deslop-sweep-due"}, "no unexpected duty appears")
        # ... and the pack actually runs, offline, through the installed runner.
        shutil.copytree(DESLOPPIFY / "state", root / "state")
        self.grant(root, "desloppify")
        with offline():
            status, out, err = self.run_tool(
                root, "desloppify", "scan", "--input-root", ".",
                "--out", ".otto/checks/desloppify/objective-score.json", "--json")
        self.assertEqual((status, err), (0, ""), out + err)
        record = json.loads((root / ".otto/checks/desloppify/objective-score.json").read_text())
        self.assertEqual(record["operation"], "scan")

    def test_gpu_qualification_alone_selects_and_runs_offline_without_a_new_duty(self):
        root = self.root("fresh")
        added = self._added(root, ["gpu-qualification"])
        entry = self.entry(root, "gpu-qualification")
        self.assertEqual(added, set(declared_items("gpu-qualification", entry.select)))
        # The GPU pack declares no role, workstream or obligation at all: adding
        # it can never smuggle one in.
        self.assertEqual({item for item in added
                          if item_parts(item)[1] in ("roles", "workstreams", "obligations")},
                         set())
        shutil.copytree(GPU_QUALIFICATION / "evidence", root / "evidence")
        self.grant(root, "gpu-qualification")
        with offline():
            status, out, err = self.run_tool(
                root, "gpu-qualification", "verify", "--input-root", ".",
                "--out", ".otto/checks/gpu-qualification/qualification-complete.json", "--json")
        self.assertEqual((status, err), (0, ""), out + err)
        record = json.loads(
            (root / ".otto/checks/gpu-qualification/qualification-complete.json").read_text())
        self.assertTrue(record["qualified"], record)

    def test_both_packs_together_add_exactly_their_union_with_one_duty(self):
        root = self.root("fresh")
        added = self._added(root, ["desloppify", "gpu-qualification"])
        union = set()
        for pack_id in ("desloppify", "gpu-qualification"):
            union |= set(declared_items(pack_id, self.entry(root, pack_id).select))
        self.assertEqual(added, union)
        self.assertEqual(sorted(ident for _pack, kind, ident in map(item_parts, added)
                                if kind == "obligations"),
                         ["deslop-sweep-due"],
                         "the two packs together add exactly one duty")


class BumpTests(RehearsalCase):
    """Card: bump base, bump add-on, bump both — with the effective changes named."""

    def setUp(self) -> None:
        super().setUp()
        self.repo, self.d_v1, self.d_v2 = self.desloppify_origin()
        self.workspace_root = self.root("fresh")
        # Start the base pack at the *previous* revision (a rollback the fresh
        # fixture's recorded pin needs), so a bump has something to move to; the
        # add-on is Desloppify, installed from its own local Git history.
        status, _out, err = self.invoke(self.workspace_root, "update", "interop-demo",
                                        "--repo", str(self.origin), "--commit", self.previous,
                                        "--apply")
        self.assertEqual(status, 0, err)
        self.add_git(self.workspace_root, "desloppify", self.repo, self.d_v1)

    def stage_git(self, repo: Path, commit: str, pack_id: str) -> Path:
        dest = self.tmp / f"stage-{pack_id}" / pack_id
        dest.mkdir(parents=True, exist_ok=True)
        with tarfile.open(fileobj=io.BytesIO(self.archive(repo, commit))) as tar:
            tar.extractall(dest, filter="data")
        return dest

    def _plan(self, candidates: dict[str, tuple[str, Path]]) -> dict:
        workspace = self.workspace(self.workspace_root)
        selections = workspace.config.packs
        return pack_cli.plan_update(
            self.workspace_root, selections,
            bytes_roots=pack_cli._bytes_roots(self.workspace_root, selections, otto_config),
            candidate_roots={pack_id: stage for pack_id, (_commit, stage) in candidates.items()},
            candidates={pack_id: commit for pack_id, (commit, _stage) in candidates.items()})

    def _moving(self, plan: dict, key: str = "changes") -> list[str]:
        """The packs whose pin actually moves in the preview, by name."""
        if key == "changes":
            return sorted(row["key"] for row in plan[key] if row["before"] != row["after"])
        return sorted(row["pack"] for row in plan[key])

    def _silent(self, plan: dict, pack_id: str) -> set[tuple[str, str]]:
        return {(row["kind"], row["id"]) for row in plan["silent_additions"]
                if row["pack"] == pack_id}

    def test_bumping_the_base_pack_names_only_its_own_new_items(self):
        plan = self._plan({"interop-demo": (self.candidate, self.stage(self.candidate))})
        self.assertEqual(self._moving(plan), ["interop-demo"])
        # The candidate newly activates a `cadence` binding the workspace never
        # selected — named here, before any write.
        self.assertEqual(self._silent(plan, "interop-demo"), {("binding", "cadence")})
        self.assertEqual(self._silent(plan, "desloppify"), set(), "the add-on did not move")
        installed = {(row["kind"], row["id"]) for row in plan["selected_items"]
                     if row["pack"] == "interop-demo"}
        manifest = load_pack(self.workspace_root / self.entry(
            self.workspace_root, "interop-demo").vendor)
        self.assertEqual(installed, set(effective_items(
            manifest, self.entry(self.workspace_root, "interop-demo").select)))
        self.assertEqual(plan["applies"], False, "a preview never writes")

    def test_bumping_the_add_on_pack_names_only_its_own_new_items(self):
        stage = self.stage_git(self.repo, self.d_v2, "desloppify")
        plan = self._plan({"desloppify": (self.d_v2, stage)})
        self.assertEqual(self._moving(plan), ["desloppify"])
        self.assertEqual(self._silent(plan, "desloppify"), {("binding", "sweep-policy")})
        self.assertEqual(self._silent(plan, "interop-demo"), set(), "the base did not move")

    def test_bumping_both_reports_both_changes_independently(self):
        plan = self._plan({
            "interop-demo": (self.candidate, self.stage(self.candidate)),
            "desloppify": (self.d_v2, self.stage_git(self.repo, self.d_v2, "desloppify"))})
        self.assertEqual(self._moving(plan), ["desloppify", "interop-demo"])
        self.assertEqual(self._silent(plan, "desloppify"), {("binding", "sweep-policy")})
        self.assertEqual(self._silent(plan, "interop-demo"), {("binding", "cadence")})
        self.assertEqual(plan["applies"], False)


class RollingUpdateTests(RehearsalCase):
    """Card: two roots update, three keep their hashes; safe vs held; conflicts."""

    def test_two_roots_update_while_the_other_three_keep_identical_tracked_hashes(self):
        roots = self.five_roots()
        before = {name: self.tracked_digest(root) for name, root in roots.items()}
        # Two roots take a safe prose-only move ...
        for name in ("fresh", "replacement"):
            status, _out, err = self.invoke(roots[name], "update", "interop-demo",
                                            "--repo", str(self.origin), "--commit", self.safe,
                                            "--apply")
            self.assertEqual(status, 0, err)
        # ... one root is *held* (proved below), and its refusal writes nothing ...
        status, _out, err = self.invoke(roots["edits"], "update", "interop-demo",
                                        "--repo", str(self.origin), "--commit", self.candidate,
                                        "--apply")
        self.assertEqual(status, 1)
        self.assertIn("would newly activate", err)
        after = {name: self.tracked_digest(root) for name, root in roots.items()}
        self.assertNotEqual(before["fresh"], after["fresh"])
        self.assertNotEqual(before["replacement"], after["replacement"])
        for untouched in ("lean", "addition", "edits"):
            self.assertEqual(before[untouched], after[untouched],
                             f"{untouched} must keep its byte-identical tracked hashes")

    def test_a_safe_move_applies_and_a_duty_activating_move_is_held(self):
        root = self.root("fresh")
        # A prose-only candidate activates nothing new: the move is safe.
        status, out, _err = self.invoke(root, "update", "interop-demo", "--repo",
                                        str(self.origin), "--commit", self.safe, "--json")
        plan = json.loads(out)
        self.assertEqual((status, plan["silent_additions"], plan["blockers"]), (0, [], []))
        status, _out, err = self.invoke(root, "update", "interop-demo", "--repo",
                                        str(self.origin), "--commit", self.safe,
                                        "--apply", "--json")
        self.assertEqual(status, 0, err)
        self.assertEqual(pack_digest(root / ".otto" / "packs" / "interop-demo"),
                         pack_digest(self.stage(self.safe)))

        # A candidate that newly activates a binding is *held* before any write.
        held = self.root("edits")
        before = {p.relative_to(held).as_posix(): p.read_bytes()
                  for p in held.rglob("*") if p.is_file() and ".git" not in p.parts}
        status, out, err = self.invoke(held, "update", "interop-demo", "--repo",
                                       str(self.origin), "--commit", self.candidate,
                                       "--apply", "--json")
        self.assertEqual(status, 1)
        self.assertIn("binding cadence", err)
        self.assertEqual({p.relative_to(held).as_posix(): p.read_bytes()
                          for p in held.rglob("*") if p.is_file() and ".git" not in p.parts},
                         before, "a held update is never silently overwritten")

    def test_a_conflict_behind_a_local_replacement_is_held_by_the_pk25_comparison(self):
        root = self.root("replacement")
        local = root / "agent" / "team" / "reconcile.md"
        old_text = local.read_text(encoding="utf-8")
        # A local "upstream" tree whose shared guidance moves between revisions.
        otto_repo = self.tmp / "upstream"
        old, new = git_repo(otto_repo, [
            ("old", {"guidance/workstreams/reconcile.md": old_text}, ()),
            ("new", {"guidance/workstreams/reconcile.md": old_text + "\nUpstream fix.\n"}, ())])
        replaced = {"otto:workstreams/reconcile": _REPLACEMENT_TARGET}

        # The local copy still equals the old source: a hidden fix to port.
        hidden, conflicts = bump.replacement_findings(otto_repo, old, new, root, replaced)
        self.assertEqual(conflicts, [])
        self.assertTrue(hidden and "still equals the old" in hidden[0])
        # Both sides changed the same instruction: conflicting intent.
        local.write_text(old_text + "\nLocal emphasis.\n", encoding="utf-8")
        hidden, conflicts = bump.replacement_findings(otto_repo, old, new, root, replaced)
        self.assertEqual(hidden, [])
        self.assertTrue(conflicts and "both changed" in conflicts[0])

        before = (bump.Effect("interop-demo", ("roles:drafter",)),)
        after = (bump.Effect("interop-demo", ("roles:drafter", "roles:auditor")),)
        report = bump.compare_effects(before, after, conflicts=conflicts)
        codes = [block["code"] for block in report["blocks"]]
        self.assertIn("conflicting-intent", codes)
        self.assertIn("new-duty", codes)
        self.assertIn("**Held for review", "\n".join(bump.comparison_report(report)))
        # The comparison is order-independent (a reversal is a different diff).
        self.assertNotEqual(bump.compare_effects(after, before)["digest"], report["digest"])

    def test_pk23_admission_is_active_for_the_rolling_selection(self):
        root = self.root("fresh")
        # A staged candidate whose requires.packs names a pack this host does not
        # select is refused *by name* before anything is written (PK-23's
        # predicate, which gates both the selection reader and the tool runner).
        unmet = self.tmp / "unmet-pack"
        unmet.mkdir()
        (unmet / "pack.toml").write_text(
            'version = 1\nid = "unmet-pack"\nname = "Unmet"\napplies_to = "*"\n'
            '[requires]\npacks = ["missing-pack"]\n', encoding="utf-8")
        refusals = admit(load_pack(unmet), host="software",
                         capabilities=("boards", "checks", "releases"), versions={})
        self.assertEqual([r.code for r in refusals], ["unmet-requires"])
        self.assertIn("missing-pack", refusals[0].detail)
        # The same predicate gates `packs add`: a partial change is impossible.
        shutil.copytree(unmet, root / ".otto" / "packs" / "unmet-pack")
        status, _out, err = self.invoke(root, "add", "unmet-pack", "--origin", "local")
        self.assertEqual(status, 1)
        self.assertIn("missing-pack", err)
        self.assertNotIn('id = "unmet-pack"', (root / "otto.toml").read_text(encoding="utf-8"))

    def test_pk24_live_review_inputs_reopen_after_a_rolling_update(self):
        root = self.root("fresh")
        entry = self.entry(root, "interop-demo")

        def record(pack_commit: str) -> None:
            manifest = load_pack(root / entry.vendor)
            bindings = tuple(
                A.BindingInputs(b.id, (A.Input(f"binding:{b.id}", A.declaration_digest(b)),
                                       *((A.Input("pack:interop-demo", pack_commit),)
                                         if index == 0 else ())))
                for index, b in enumerate(manifest.bindings))
            A.write_shard(root, A.Shard(
                pack="interop-demo", semantic="adopt", state="applied",
                prior_revision="0" * 40, prior_digest="d" * 64, target_revision=pack_commit,
                approval="owner:issue#863", bindings=bindings))

        def reviewed() -> tuple[str, ...]:
            workspace = self.workspace(root)
            return pack_cli.reviewed_packs(root, workspace.config.packs, otto_config)

        record(entry.commit)
        self.assertIn("interop-demo", reviewed(),
                      "every recorded input is live, so the pack is reviewed")
        # A rolling update moves the pack's bytes: the recorded input is stale,
        # so the review re-opens and the pack drops out of the reviewed set.
        status, _out, err = self.invoke(root, "update", "interop-demo", "--repo",
                                        str(self.origin), "--commit", self.safe, "--apply")
        self.assertEqual(status, 0, err)
        self.assertNotIn("interop-demo", reviewed(),
                         "a rolling update must re-open the review it invalidated")
        # Re-signing the new revision restores the reviewed state.
        record(self.safe)
        self.assertIn("interop-demo", reviewed())


class ReplayTests(RehearsalCase):
    """Card: offline replay — with the pack Git source absent the result is identical."""

    def test_offline_replay_with_the_pack_git_source_absent_is_identical(self):
        root = self.root("fresh")
        status, _out, err = self.invoke(root, "update", "interop-demo", "--repo",
                                        str(self.origin), "--commit", self.safe, "--apply")
        self.assertEqual(status, 0, err)
        _workspace, composed = self.composition(root)
        before = (composed.inventory.digest(), composed_items(root), self.tracked_digest(root))
        self.assertEqual(composed.inventory.refusals(), ())

        # Remove the pack's Git source entirely: the vendored bytes are all that
        # remains, and no reader may reach for the source it no longer has.
        shutil.rmtree(self.origin.parent)
        self.assertFalse(self.origin.exists())
        with offline():
            _workspace, replayed = self.composition(root)
            status, _out, err = self.invoke(root, "list", "--json")
        self.assertEqual(status, 0, err)
        after = (replayed.inventory.digest(), composed_items(root), self.tracked_digest(root))
        self.assertEqual(after, before, "an offline replay reproduces the identical workspace")

        # Control: the replay is genuinely re-reading the vendored bytes — with
        # them gone the composition refuses rather than inventing a result.
        shutil.rmtree(root / ".otto" / "packs" / "interop-demo")
        self.assertTrue(verify_selection(root, self.entry(root, "interop-demo")),
                        "absent bytes must be refused")


class InstallOrderTests(RehearsalCase):
    """Card: two install orders on one host produce the same effective workspace."""

    def test_two_install_orders_on_one_host_produce_the_same_effective_workspace(self):
        first, second = self.root("fresh"), self.root("fresh")
        for pack_id in ("desloppify", "gpu-qualification"):
            self.add_local(first, pack_id)
        for pack_id in ("gpu-qualification", "desloppify"):
            self.add_local(second, pack_id)
        # The declared order really is different ...
        self.assertEqual([e.id for e in self.workspace(first).config.packs if e.id in REAL_PACKS],
                         ["desloppify", "gpu-qualification"])
        self.assertEqual([e.id for e in self.workspace(second).config.packs if e.id in REAL_PACKS],
                         ["gpu-qualification", "desloppify"])
        # ... and the composed result is nevertheless identical.
        _w1, a = self.composition(first)
        _w2, b = self.composition(second)
        self.assertEqual(a.inventory.digest(), b.inventory.digest())
        self.assertEqual(composed_items(first), composed_items(second))


class InterruptionTests(RehearsalCase):
    """Card: a mid-update interruption leaves the workspace recoverable/unchanged."""

    def _transaction(self, root: Path):
        workspace = self.workspace(root)
        transaction = pack_cli.update_transaction(
            root, workspace.config.packs, otto_config, pack_id="interop-demo",
            commit=self.safe, candidate_root=self.stage(self.safe))
        return workspace, transaction

    def test_an_interrupted_update_is_unchanged_then_resumes_to_the_target(self):
        root = self.root("fresh")
        before = self.tracked_digest(root)
        workspace, transaction = self._transaction(root)
        calls: list[str] = []

        def flaky(target, step):
            calls.append(step.name)
            raise OSError("injected failure")  # fail on the very first write

        with mock.patch("otto.pack_cli._apply_step", side_effect=flaky):
            status, payload = pack_cli.run_pack_transaction(
                root, workspace, transaction, commit_boundary=transitions)
        self.assertEqual(status, 1)
        self.assertEqual(payload["status"], "failed")
        self.assertTrue(calls, "the transaction tried to write")
        self.assertEqual(self.tracked_digest(root), before,
                         "an interruption before the first write leaves the tree unchanged")

        # The tree re-derives the remainder and completes: recoverable, not stuck.
        workspace, transaction = self._transaction(root)
        self.assertTrue(transaction.pending(root), "the plan still owes its writes")
        status, payload = pack_cli.run_pack_transaction(
            root, workspace, transaction, commit_boundary=transitions)
        self.assertEqual((status, payload["status"]), (0, "committed"))
        self.assertEqual(pack_digest(root / ".otto" / "packs" / "interop-demo"),
                         pack_digest(self.stage(self.safe)))
        self.assertIn(f'commit = "{self.safe}"', (root / "otto.toml").read_text(encoding="utf-8"))
        # A further re-run is a no-op, never a second write.
        workspace, transaction = self._transaction(root)
        self.assertEqual(transaction.pending(root), ())
        status, payload = pack_cli.run_pack_transaction(
            root, workspace, transaction, commit_boundary=transitions)
        self.assertEqual((status, payload["status"]), (0, "no-op"))

    def test_an_interruption_after_a_partial_landing_still_resumes(self):
        root = self.root("fresh")
        workspace, transaction = self._transaction(root)
        real = pack_cli._apply_step
        landed: list[str] = []

        def flaky(target, step):
            landed.append(step.name)
            if len(landed) == 1:
                return real(target, step)  # let the first step land
            raise OSError("injected failure after a landing")

        with mock.patch("otto.pack_cli._apply_step", side_effect=flaky):
            status, _payload = pack_cli.run_pack_transaction(
                root, workspace, transaction, commit_boundary=transitions)
        self.assertEqual(status, 1)
        self.assertTrue(landed)
        # The re-derived plan drops only the steps whose bytes already landed.
        workspace, resume = self._transaction(root)
        status, payload = pack_cli.run_pack_transaction(
            root, workspace, resume, commit_boundary=transitions)
        self.assertEqual((status, payload["status"]), (0, "committed"))
        self.assertEqual(pack_digest(root / ".otto" / "packs" / "interop-demo"),
                         pack_digest(self.stage(self.safe)))


class RemovalRollbackTests(RehearsalCase):
    """Card: both removals, rollback and retained manual edits."""

    def test_both_removals_restore_the_recorded_pre_adoption_tree_hash(self):
        for order in (("desloppify", "gpu-qualification"), ("gpu-qualification", "desloppify")):
            with self.subTest(order=order):
                root = self.root("fresh")
                pre_revision = self.git(root, "rev-parse", "HEAD")
                recorded = self.recorded_tree(root, pre_revision)
                pre_files = self.present_files(root)
                for pack_id in order:
                    self.add_local(root, pack_id)
                self.commit(root, "adopted")
                self.assertNotEqual(self.live_tree(root, recorded), recorded)
                for pack_id in order:
                    status, _out, err = self.invoke(root, "remove", pack_id, "--apply", "--json")
                    self.assertEqual(status, 0, err)
                self.assertEqual(self.live_tree(root, recorded), recorded,
                                 "removing both packs restores the recorded pre-adoption tree")
                # ... and leaves nothing behind: the removed packs' bytes are gone.
                self.assertEqual(self.present_files(root), pre_files,
                                 "a removal leaves no file the pre-adoption tree did not have")
                self.assertEqual(self.refusals(root), ())

    def test_a_removal_keeps_workspace_manual_edits_and_leaves_the_rest_alone(self):
        root = self.root("edits")
        kept = {relative: (root / relative).read_bytes() for relative in
                ("agent/workstreams/reconcile.md", "bindings/interop-demo/drivers.json")}
        status, _out, err = self.invoke(root, "remove", "interop-demo", "--apply", "--json")
        self.assertEqual(status, 0, err)
        self.assertFalse((root / ".otto" / "packs" / "interop-demo").exists())
        self.assertNotIn('id = "interop-demo"', (root / "otto.toml").read_text(encoding="utf-8"))
        for relative, content in kept.items():
            self.assertEqual((root / relative).read_bytes(), content,
                             f"{relative} is the workspace's own and must survive")

    def test_a_removal_of_a_pack_another_pack_requires_is_blocked(self):
        root = self.root("addition")
        status, out, _err = self.invoke(root, "remove", "delivery", "--json")
        self.assertEqual(status, 1)
        self.assertIn("desloppify requires delivery", out)
        self.assertIn('id = "delivery"', (root / "otto.toml").read_text(encoding="utf-8"))

    def test_a_full_rollback_restores_the_recorded_previous_pin(self):
        root = self.root("fresh")
        status, _out, err = self.invoke(root, "update", "interop-demo", "--repo",
                                        str(self.origin), "--commit", self.safe, "--apply")
        self.assertEqual(status, 0, err)
        status, _out, err = self.invoke(root, "update", "interop-demo", "--repo",
                                        str(self.origin), "--commit", self.previous, "--apply")
        self.assertEqual(status, 0, err)
        self.assertEqual(pack_digest(root / ".otto" / "packs" / "interop-demo"),
                         catalogue()["sources"]["previous"]["digest"],
                         "the rollback restores the recorded previous bytes")
        self.assertIn(f'commit = "{self.previous}"', (root / "otto.toml").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
