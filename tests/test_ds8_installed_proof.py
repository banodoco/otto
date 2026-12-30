"""DS-8: integrated installed proof and release handoff fixtures.

One exact old wheel (Otto v0.3.0, commit recorded below) and one clean
candidate wheel built from this checkout are installed by hash-pinned
requirements into one isolated venv, following the offline-wheel pattern
of ``tests/test_starter_upgrade.py``. A synthetic Marketing-shaped witness
workspace (pieces/series/channels/campaign/shipments, both Posts layouts,
issue critiques and a frozen ledger, milestones, default and opt-in Now)
is exercised only through the ordinary installed front doors
(``otto check`` and ``otto views generate``) on disposable copies. No
provider export is called directly by this harness; the old provider
(``scripts/workspace.py`` in the old copy) is verifiably absent from the
candidate copy, whose adapter module only registers declared checks/views
and named local policy through public Otto APIs.

Covered here (tasks.md DS-8 row; evidence/rs1-6.md obligations 1-9):
exact old/candidate identities; clean candidate wheel; root and nested
invocation; unplanted parity (refusal-free check, shared view bytes,
records and header edges); planted valid/invalid layouts, bad fields and
bad references with refusal locations; all six original Marketing
``test_made_with_astrid_posts.py`` semantic assertions re-asserted through
the front doors; DS-4a validated emitted graph + DS-5 opt-in Now/list/
backlinks + DS-6 real ``local:`` hook lookup (fail-closed when missing) +
DS-4b grandfathering + DS-7 milestone view together; planted stale
generated output failing check before generation and passing after;
second-generation byte no-op; undeclared workspace unchanged under the
candidate wheel; explicit old-accept/new-refuse tightenings; and an
actual switch-back (old pin/config/provider restored in the switched
copy) compared independently against the old baseline.

Run foreground from the exact candidate checkout:
    python3 -m unittest tests.test_ds8_installed_proof -v
The dispatcher remains responsible for the official exact-head
qualification run and for recording final exits/counts in the handoff.
The old identity is fixed: DS8_OLD_HEAD, when set, must equal the
required Marketing witness pin (Otto v0.3.0) or the fixture fails
closed. DS8_CANDIDATE_HEAD, when set by the dispatcher to the exact
reviewed head, must equal this checkout's git HEAD or the fixture
fails closed. Wheels are built offline: the fixture venv is seeded
with the test interpreter's own setuptools build backend and wheels
are built with --no-build-isolation --no-index, so no package index
is consulted for build or install resolution.
"""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
import venv

# Setup only: entering the composition root is what wires the seams this
# module's in-process calls read through.  No assertion depends on it.
import otto.bootstrap  # noqa: F401
from otto import __version__
from tests.dev_candidate import prepare_candidate_dev

SOURCE = Path(__file__).resolve().parents[1]
REQUIRED_OLD_HEAD = "2c444949cf8a691431345c2199ca7df08ca8b65c"
OLD_HEAD = os.environ.get("DS8_OLD_HEAD", REQUIRED_OLD_HEAD)
OLD_VERSION = "0.3.0"


def snapshot(root):
    """Bytes/paths/link targets below root (starter-upgrade pattern)."""
    result = {}
    for path in sorted(root.rglob("*")):
        name = path.relative_to(root).as_posix()
        if path.is_symlink():
            result[name] = b"L" + os.readlink(path).encode("utf-8")
        elif path.is_file():
            result[name] = b"F" + path.read_bytes()
        elif path.is_dir():
            result[name] = b"D"
        else:  # pragma: no cover - defensive
            raise AssertionError(f"unexpected entry: {path}")
    return result


def copy_source_tree(source, dest):
    """Copy a checkout without following symlinks or generated skills.

    Generated skills output (`dev/.generated`) is excluded while every
    authored source is preserved: a skills-built checkout contains
    `repo` symlinks there back to the source root, and following them
    recurses without bound. Symlinks elsewhere are recreated as links,
    never followed.
    """
    source = Path(source)

    def ignore(dirpath, names):
        ignored = set()
        rel = Path(dirpath).relative_to(source)
        for name in names:
            if name in (".git", "__pycache__") or name.endswith(".pyc"):
                ignored.add(name)
            elif rel == Path("dev") and name == ".generated":
                ignored.add(name)
        return ignored

    shutil.copytree(source, dest, symlinks=True, ignore=ignore)


def digest(entries):
    hasher = hashlib.sha256()
    for path, data in sorted(entries.items()):
        for value in (path.encode("utf-8"), data):
            hasher.update(len(value).to_bytes(8, "big"))
            hasher.update(value)
    return hasher.hexdigest()


# Diagnostic probe only (records/header edges for independent comparison).
# Front-door claims never come from this probe: they come from the exit
# codes and located diagnostics of the installed `otto` binary above.
# Each edge carries its declared-membership marker when the installed
# version has one, so historical header-edge parity can be distinguished
# from intentional new emitted relationships on adoption (F7).
PROBE = """
import json
try:
    import otto.bootstrap  # noqa: F401  -- the one composition root (post-R1.1)
except ModuleNotFoundError:
    pass  # pre-R1.1 installs wire the seams on `import otto`
from pathlib import Path
from otto.config import load_workspace
from otto.records import load_records
batch = load_records(load_workspace(Path.cwd()))
records = sorted(
    ({"ref": f"{r.ref.kind}:{r.ref.id}", "source": r.source.path,
      "line": r.source.line, "title": r.title or "",
      "status": getattr(r, "status", None)} for r in batch.records),
    key=lambda r: (r["ref"], r["source"]))
edges = sorted(
    ({"source": f"{r.source.kind}:{r.source.id}", "kind": r.kind,
      "target": f"{r.target.kind}:{r.target.id}", "role": r.role,
      "path": r.source_path, "line": r.source_line,
      "declared": bool(getattr(r, "declared_membership", False))}
     for r in batch.relationships),
    key=lambda r: (r["source"], r["kind"], r["target"], r["role"],
                   r["path"], r["line"], r["declared"]))
print(json.dumps({"records": records, "edges": edges}, sort_keys=True))
"""

# DS-4a integration probe (diagnostic only): loads the workspace as-is
# (genuinely opted in through its [adapters] tables declaration on the
# principal witness, or genuinely undeclared on the control copy),
# builds the ordinary registry with NO externally injected
# declared_tables (production rejects that for an opted-in workspace),
# runs the registry's own relationship-validity and declared-tables
# entries capturing their findings, and captures the batch/index its
# graph() serves. A failed index construction is reported as
# index_ok=False with index_edges=None, never masked as empty. The
# undeclared control copy (tables/grandfather lines removed) is the
# discriminating control.
GRAPH_PROBE = """
import json
try:
    import otto.bootstrap  # noqa: F401  -- the one composition root (post-R1.1)
except ModuleNotFoundError:
    pass  # pre-R1.1 installs wire the seams on `import otto`
from pathlib import Path
root = Path.cwd()
from otto.config import load_workspace
from otto import checks
from otto.relationships import RelationshipIndex
captured = []
orig = RelationshipIndex.from_batch
@classmethod
def cap(cls, batch, *, schema, enablers=()):
    entry = [batch, None, None]
    captured.append(entry)
    try:
        idx = orig(batch, schema=schema, enablers=enablers)
    except Exception as exc:
        entry[2] = str(exc)
        raise
    entry[1] = idx
    return idx
RelationshipIndex.from_batch = cap
ws = load_workspace(root)
reg = checks.workspace_registry(ws)
ctx = checks.Context(root)
findings = {}
for entry in reg:
    if entry.id in ("relationship-validity", "declared-tables"):
        findings[entry.id] = list(entry.run(ctx))
def edge_dicts(rows):
    return sorted(({"source": f"{r.source.kind}:{r.source.id}", "kind": r.kind,
        "target": f"{r.target.kind}:{r.target.id}", "role": r.role,
        "path": r.source_path, "line": r.source_line} for r in rows),
        key=lambda r: (r["source"], r["kind"], r["target"], r["path"], r["line"]))
if captured:
    batch, idx, error = captured[-1]
else:
    batch, idx, error = None, None, "no index construction captured"
result = {
    "relationship_findings": findings.get("relationship-validity"),
    "declared_findings": findings.get("declared-tables"),
    "index_ok": idx is not None,
    "index_error": error,
    "batch_edges": edge_dicts(batch.relationships) if batch is not None else None,
    "index_edges": edge_dicts(idx.relationships) if idx is not None else None,
    "index_records": sorted(f"{r.kind}:{r.id}" for r in idx.records) if idx is not None else None,
    "batch_records": sorted(f"{r.ref.kind}:{r.ref.id}" for r in batch.records) if batch is not None else None,
    "external": sorted(f"{r.kind}:{r.id}" for r in batch.external_refs) if batch is not None else None,
}
print(json.dumps(result, sort_keys=True))
"""


class Ds8InstalledProof(unittest.TestCase):
    """Build exact wheels once; each test method uses fresh copies."""

    @classmethod
    def setUpClass(cls):
        # Exact identities are asserted, never silently overridden: the
        # old head is the required Marketing witness pin, and a
        # dispatcher-supplied candidate head must be this checkout.
        assert OLD_HEAD == REQUIRED_OLD_HEAD, (
            f"DS8_OLD_HEAD={OLD_HEAD} is not the required old identity "
            f"{REQUIRED_OLD_HEAD}; refusing to qualify a substitute pin")
        cls.tmp = tempfile.TemporaryDirectory(prefix="otto-ds8-proof-")
        cls.scratch = Path(cls.tmp.name).resolve()
        cls.addClassCleanup(cls.tmp.cleanup)
        assert not cls.scratch.is_relative_to(SOURCE)
        # Exact candidate source identity (tree digest + git head when present).
        candidate_source = cls.scratch / "candidate-source"
        candidate_source.mkdir()
        for filename in ("pyproject.toml", "README.md", "LICENSE"):
            shutil.copyfile(SOURCE / filename, candidate_source / filename)
        for folder in ("otto", "templates", "guidance", "docs"):
            shutil.copytree(SOURCE / folder, candidate_source / folder,
                            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        cls.candidate_inputs = snapshot(candidate_source)
        head = subprocess.run(
            ["git", "-C", str(SOURCE), "rev-parse", "HEAD"],
            capture_output=True, text=True, check=False)
        cls.candidate_head = head.stdout.strip() if head.returncode == 0 else "unavailable"
        expected_head = os.environ.get("DS8_CANDIDATE_HEAD")
        if expected_head:
            assert cls.candidate_head == expected_head, (
                f"DS8_CANDIDATE_HEAD={expected_head} does not equal this "
                f"checkout's HEAD {cls.candidate_head}; refusing to "
                "qualify a different candidate identity")
        # Exact old source from the recorded commit (never a reconstruction).
        old_source = cls.scratch / "old-source"
        old_source.mkdir()
        cls._extract_old(old_source)
        cls.old_inputs = snapshot(old_source)
        env = dict(os.environ)
        for key in ("PYTHONPATH", "PYTHONHOME", "PIP_TARGET", "PIP_PREFIX",
                    "PIP_ROOT", "PIP_USER"):
            env.pop(key, None)
        env["PIP_DISABLE_PIP_VERSION_CHECK"] = "1"
        env["SOURCE_DATE_EPOCH"] = "1700000000"
        # Offline receipts: no index may be consulted for build-backend
        # or install resolution anywhere in this fixture.
        env["PIP_NO_INDEX"] = "1"
        cls.env = env
        venv_dir = cls.scratch / "venv"
        venv.EnvBuilder(with_pip=True).create(venv_dir)
        scripts = venv_dir / ("Scripts" if os.name == "nt" else "bin")
        cls.python = scripts / ("python.exe" if os.name == "nt" else "python")
        cls._seed_build_backend(venv_dir)
        cls.otto = scripts / ("otto.exe" if os.name == "nt" else "otto")
        cls.wheelhouse = cls.scratch / "wheelhouse"
        cls.wheelhouse.mkdir()
        cls.pin_file = cls.scratch / "otto-pin.txt"
        cls.old_version = (old_source / "otto/__init__.py").read_text(
            encoding="utf-8")  # version parsed below from wheel build
        cls.old_pin, cls.old_version = cls._build(
            old_source, cls._source_version(old_source), cls.old_inputs)
        cls.new_pin, _ = cls._build(
            candidate_source, __version__, cls.candidate_inputs)
        print(f"DS-8 old head={OLD_HEAD} version={cls.old_version} "
              f"source-sha256={digest(cls.old_inputs)}")
        print(f"DS-8 candidate head={cls.candidate_head} "
              f"version={__version__} source-sha256={digest(cls.candidate_inputs)}")
        print(f"DS-8 old pin: {cls.old_pin.strip()}")
        print(f"DS-8 candidate pin: {cls.new_pin.strip()}")

    @classmethod
    def _seed_build_backend(cls, venv_dir):
        """Copy the test interpreter's setuptools into the fixture venv.

        Building with --no-build-isolation then needs no index: the
        declared build backend (pyproject.toml: setuptools.build_meta)
        is available locally, and its import is asserted in the venv.
        """
        import importlib.util
        spec = importlib.util.find_spec("setuptools")
        assert spec is not None and spec.origin, (
            "setuptools is not available in the test interpreter; the "
            "offline wheel build requires the declared build backend "
            "locally (install setuptools>=61 in the proof environment)")
        site = Path(cls._run(
            cls.python, "-c",
            "import sysconfig; print(sysconfig.get_paths()['purelib'])",
        ).stdout.strip())
        def seed(name):
            found = importlib.util.find_spec(name)
            if found is None or not found.origin:
                return
            package = Path(found.origin).parent
            assert (package / "__init__.py").is_file(), package
            shutil.copytree(package, site / package.name,
                            dirs_exist_ok=True,
                            ignore=shutil.ignore_patterns("__pycache__"))
            for sibling in package.parent.glob(
                    f"{package.name}-*.dist-info"):
                shutil.copytree(sibling, site / sibling.name,
                                dirs_exist_ok=True,
                                ignore=shutil.ignore_patterns("__pycache__"))

        seed("setuptools")
        # setuptools/__init__.py imports _distutils_hack (top-level in
        # the outer interpreter); Python >=3.12 venvs do not seed it.
        seed("_distutils_hack")
        seed("wheel")  # bdist_wheel backend for older setuptools
        cls._run(cls.python, "-c",
                 "import setuptools.build_meta; print(setuptools.__version__)")
        cls._run(cls.python, "-c",
                 "from setuptools.command.bdist_wheel import bdist_wheel")

    @classmethod
    def _extract_old(cls, dest):
        archive = subprocess.run(
            ["git", "-C", str(SOURCE), "archive", OLD_HEAD],
            capture_output=True, check=False)
        if archive.returncode == 0 and archive.stdout:
            tar = subprocess.run(["tar", "-x", "-C", str(dest)],
                                 input=archive.stdout, capture_output=True)
            if tar.returncode == 0:
                return
        raise AssertionError(
            f"cannot materialize exact old source {OLD_HEAD} via git archive; "
            "run inside a full Otto checkout")

    @staticmethod
    def _source_version(source):
        text = (source / "otto/__init__.py").read_text(encoding="utf-8")
        for line in text.splitlines():
            if line.startswith("__version__"):
                return line.split("=", 1)[1].strip().strip('"')
        raise AssertionError("no __version__ in old source")

    @classmethod
    def _run(cls, *command, cwd=None, code=0, timeout=300):
        result = subprocess.run(
            [str(arg) for arg in command], cwd=cwd or cls.scratch,
            env=cls.env, capture_output=True, text=True,
            encoding="utf-8", timeout=timeout, check=False)
        if code is not None:
            cls._assert_eq(result.returncode, code,
                           f"{command}\n{result.stdout}\n{result.stderr}")
        return result

    @staticmethod
    def _assert_eq(actual, expected, message=""):
        if actual != expected:
            raise AssertionError(f"{message}\nexpected {expected!r}, got {actual!r}")

    @classmethod
    def _build(cls, source, version, inputs):
        # Offline build: seeded local backend, no build isolation, no
        # index resolution (PIP_NO_INDEX=1 is also in the fixture env).
        cls._run(cls.python, "-m", "pip", "wheel", "--no-deps", "--no-index",
                 "--no-build-isolation",
                 "--wheel-dir", cls.wheelhouse, source)
        wheels = list(cls.wheelhouse.glob(f"banodoco_otto-{version}-*.whl"))
        assert len(wheels) == 1, wheels
        sha = hashlib.sha256(wheels[0].read_bytes()).hexdigest()
        if version == OLD_VERSION:
            cls.old_wheel_sha = sha
        else:
            cls.candidate_wheel_sha = sha
        print(f"DS-8 fixture {version}: wheel={wheels[0].name} "
              f"wheel-sha256={sha} source-sha256={digest(inputs)}")
        return f"banodoco-otto=={version} --hash=sha256:{sha}\n", version

    @classmethod
    def _install(cls, requirement, version, cwd=None):
        cls.pin_file.write_text(requirement, encoding="utf-8")
        cls._run(cls.python, "-m", "pip", "install", "--no-index", "--no-deps",
                 "--require-hashes", "--find-links", cls.wheelhouse,
                 "--upgrade", "-r", cls.pin_file, cwd=cwd)
        out = cls._run(cls.otto, "--version", cwd=cwd).stdout.strip()
        assert out == "otto " + version, (out, version)
        print(f"DS-8 installed exact pin: {requirement.strip()}")

    def _front(self, root, *args, cwd=None, code=0):
        """Ordinary installed front door; code=None returns the result."""
        return self._run(self.otto, "--root", root, *args,
                         cwd=cwd or root, code=code)

    def _check(self, root, expect_pass=True, cwd=None):
        result = self._front(root, "check", cwd=cwd, code=None)
        if expect_pass:
            self.assertEqual(result.returncode, 0,
                             result.stdout + result.stderr)
        else:
            # A refusal is a failing exit status, not merely located
            # text somewhere in the output.
            self.assertNotEqual(result.returncode, 0,
                                result.stdout + result.stderr)
        return result

    def _prepare(self, root):
        """Generate views and skills, then require a passing check."""
        self._front(root, "views", "generate")
        self._front(root, "skills", "build")
        self._check(root, expect_pass=True)

    def _fresh(self, name, candidate):
        root = self.scratch / f"witness-{name}"
        shutil.rmtree(root, ignore_errors=True)
        write_witness(root, candidate,
                      candidate_head=self.candidate_head if candidate else None)
        return root

    def _probe(self, root):
        out = self._run(self.python, "-I", "-c", PROBE, cwd=root).stdout
        return json.loads(out)

    def _graph_probe(self, root):
        out = self._run(self.python, "-I", "-c", GRAPH_PROBE, cwd=root).stdout
        return json.loads(out)

    @staticmethod
    def _located(result, check_id):
        """(path, line) refusal locations reported by one check id."""
        found = []
        for line in (result.stdout + result.stderr).splitlines():
            if line.startswith(f"ERROR {check_id}: "):
                where = line[len(f"ERROR {check_id}: "):].split(": ", 1)[0]
                path, _, num = where.rpartition(":")
                found.append((path, int(num)))
        return found

    # ------------------------------------------------------------- helpers
    @staticmethod
    def _edit(root, rel, old, new):
        path = root / rel
        text = path.read_text(encoding="utf-8")
        assert text.count(old) == 1, (rel, old)
        path.write_text(text.replace(old, new), encoding="utf-8")

    @staticmethod
    def _block(text, name):
        lines = text.splitlines()
        start = next(i for i, l in enumerate(lines)
                     if l.startswith(f"<!-- block:{name}:start"))
        end = next(i for i, l in enumerate(lines)
                   if l.startswith(f"<!-- block:{name}:end"))
        return "\n".join(lines[start:end + 1])

    @staticmethod
    def _shared_snapshot(root):
        # Narrow exclusion (F7): only the generated skill packages are
        # excluded, because each installed version embeds its own
        # guidance/assets there; every other generated byte is compared.
        return {name: data for name, data in snapshot(root).items()
                if not name.startswith(".generated/skills/")}

    def _assert_probe_parity(self, baseline, current):
        """Records and historical header edges equal across probes.

        Declared-membership edges exist only on the opted-in candidate
        side; they are intentional new emitted relationships on
        adoption, distinguished here from header-edge parity.
        """
        self.assertEqual(baseline["records"], current["records"])
        def header(probe):
            return [edge for edge in probe["edges"] if not edge["declared"]]
        self.assertEqual(header(baseline), header(current))
        return [edge for edge in current["edges"] if edge["declared"]]

    # ------------------------------------------------------------ tests
    def test_dev_copy_excludes_generated_skills_symlinks(self):
        # Card 1 regression: a skills-built source tree whose generated
        # skills contain a `repo` symlink back to its own root must copy
        # in bounded time via the same helper the dev-witness copy uses,
        # preserving authored sources without recursively copying the
        # generated tree. (Uncorrected copytree follows the link.)
        src = self.scratch / "skills-built-source"
        (src / "dev" / ".generated" / "skills" / "sample").mkdir(parents=True)
        (src / "dev" / "agent").mkdir(parents=True)
        (src / "dev" / "agent" / "start.md").write_text(
            "authored sentinel\n", encoding="utf-8")
        (src / "otto.toml").write_text("authored root\n", encoding="utf-8")
        os.symlink(src, src / "dev" / ".generated" / "skills" / "sample" / "repo")
        dest = self.scratch / "skills-built-copy"
        copy_source_tree(src, dest)
        self.assertEqual(
            (dest / "dev" / "agent" / "start.md").read_text(encoding="utf-8"),
            "authored sentinel\n")
        self.assertEqual(
            (dest / "otto.toml").read_text(encoding="utf-8"),
            "authored root\n")
        self.assertFalse((dest / "dev" / ".generated").exists())
        copied = [p for p in dest.rglob("*")]
        self.assertLess(len(copied), 20, copied)
        self.assertFalse(any(p.is_symlink() for p in copied))

    def test_unplanted_parity_root_and_nested(self):
        self._install(self.old_pin, self.old_version)
        old_root = self._fresh("parity-old", candidate=False)
        self._prepare(old_root)
        baseline_probe = self._probe(old_root)
        # Nested invocation on the old side: both check and generation
        # from a cwd nested inside the workspace, --root its parent.
        self._check(old_root, expect_pass=True, cwd=old_root / "pieces")
        self._front(old_root, "views", "generate", cwd=old_root / "pieces")
        self._check(old_root, expect_pass=True, cwd=old_root / "pieces/sample")
        self._install(self.new_pin, __version__)
        cand_root = self._fresh("parity-cand", candidate=True)
        self._prepare(cand_root)
        # Old provider verifiably disabled on the candidate: the module is
        # gone and the candidate config never names it.
        self.assertFalse((cand_root / "scripts/workspace.py").exists())
        cand_config = (cand_root / "otto.toml").read_text(encoding="utf-8")
        self.assertNotIn("scripts/workspace", cand_config)
        # Candidate declaration identity is the exact candidate head/tag,
        # not the stale old 0.3.0 pin.
        self.assertIn(f'commit = "{self.candidate_head}"', cand_config)
        self.assertIn(f'tag = "v{__version__}"', cand_config)
        self.assertNotIn(REQUIRED_OLD_HEAD, cand_config)
        for rel in ("views/calendar.md", "channels/pom-x.md",
                    "channels/pom-instagram.md",
                    "series/made-with-astrid/README.md",
                    "series/astrid-explainers/README.md",
                    "series/creative-journey/README.md",
                    "campaigns/tires.md", "campaigns/quiet.md"):
            self.assertEqual((old_root / rel).read_bytes(),
                             (cand_root / rel).read_bytes(), rel)
        for name in ("pieces", "now"):
            self.assertEqual(
                self._block((old_root / "README.md").read_text(encoding="utf-8"), name),
                self._block((cand_root / "README.md").read_text(encoding="utf-8"), name),
                name)
        declared = self._assert_probe_parity(baseline_probe,
                                             self._probe(cand_root))
        # Intentional new emitted relationships on adoption (F7):
        # present only on the candidate side, never header parity.
        self.assertTrue(declared)
        self.assertTrue(all(edge["declared"] for edge in declared))
        # Nested invocation on the candidate side: check and generation.
        self._check(cand_root, expect_pass=True, cwd=cand_root / "pieces")
        self._front(cand_root, "views", "generate", cwd=cand_root / "pieces")
        self._check(cand_root, expect_pass=True, cwd=cand_root / "pieces/sample")
        self._check(cand_root, expect_pass=True, cwd=self.scratch)

    def test_six_marketing_assertions(self):
        # All six original Marketing test_made_with_astrid_posts.py
        # semantic assertions, reproduced in substance (not merely
        # scenario names) through the ordinary front doors on EACH
        # wheel independently: old provider semantics on the old pin,
        # declared tables + named policy on the candidate pin.
        self._install(self.old_pin, self.old_version)
        old_root = self._fresh("six-old", candidate=False)
        self._prepare(old_root)
        self._six_cases(old_root, side="old", posts_check="marketing-posts",
                        approval_check="marketing-posts")
        self._install(self.new_pin, __version__)
        cand_root = self._fresh("six-cand", candidate=True)
        self._prepare(cand_root)
        self._six_cases(cand_root, side="cand", posts_check="declared-tables",
                        approval_check="ds8-exact-approval")

    def _six_cases(self, root, side, posts_check, approval_check):
        def located_text(result, check_id, path, line):
            prefix = f"ERROR {check_id}: {path}:{line}: "
            hits = [ln for ln in (result.stdout + result.stderr).splitlines()
                    if ln.startswith(prefix)]
            self.assertTrue(hits, (side, check_id, path, line,
                                   result.stdout + result.stderr))
            return hits

        def located_count(result, check_id):
            return len(self._located(result, check_id))

        def planted_gen(name, loc, expected, substance):
            # Card 2: run generation on the PLANTED input (before any
            # restore) at root and nested on this pin, separately from
            # check. `expected` is this side's exit0=True/False;
            # `substance` is required diagnostic text when generation
            # refuses. Actual old/candidate differences are recorded
            # honestly here; no false parity is asserted.
            results = []
            for label, cwd in (("root", None), ("nested", root / "pieces")):
                gen = self._front(root, "views", "generate", cwd=cwd,
                                  code=None)
                results.append(gen.returncode)
                self.assertEqual(gen.returncode == 0, expected,
                                 (side, name, label,
                                  gen.stdout + gen.stderr))
                if gen.returncode != 0:
                    self.assertIn(f"{loc[0]}:{loc[1]}:",
                                  gen.stdout + gen.stderr,
                                  (side, name, label,
                                   gen.stdout + gen.stderr))
                    if substance:
                        self.assertIn(substance,
                                      gen.stdout + gen.stderr,
                                      (side, name, label,
                                       gen.stdout + gen.stderr))
            print(f"DS-8 six-gen {side} {name}: exits={results} "
                  f"expected0={expected}")
            return results

        sample = "pieces/sample/README.md"
        original = (root / sample).read_bytes()

        # Original test 1: separate deliverables remain distinct.
        # All three labels in BOTH views; exact per-deliverable
        # approval/status attachment in the calendar; the channel
        # page carries each deliverable's own planned/status summary.
        calendar = (root / "views/calendar.md").read_text(encoding="utf-8")
        channel = (root / "channels/pom-x.md").read_text(encoding="utf-8")
        for label in ("Creative work", "Making-of",
                      "Creative work + making-of"):
            self.assertIn(label, calendar, (side, label, "calendar"))
            self.assertIn(label, channel, (side, label, "channel"))
        self.assertIn(
            "[Sample — Creative work](../pieces/sample/README.md) "
            "| approved | POM | — |", calendar)
        self.assertIn(
            "[Sample — Making-of](../pieces/sample/README.md) "
            "| draft | — | — |", calendar)
        self.assertIn(
            "[Sample — Creative work + making-of]"
            "(../pieces/sample/README.md) | draft | — | — |", calendar)
        for summary in ("2026-12-07 approved — Creative work",
                        "2026-12-07 draft — Making-of",
                        "TBD draft — Creative work + making-of"):
            self.assertIn(summary, channel, (side, summary))

        # Original test 2a: invalid deliverable, at its row line,
        # with deliverable substance.
        self._edit(root, sample, "| creative-work |", "| unknown |")
        result = self._check(root, expect_pass=False)
        self.assertEqual(self._located(result, posts_check), [(sample, 11)])
        text = result.stdout + result.stderr
        self.assertIn("Deliverable", text)
        if side == "old":
            self.assertIn("Deliverable must be", text)
        else:
            self.assertIn("unknown", text)
        nested = self._check(root, expect_pass=False, cwd=root / "pieces")
        self.assertEqual(self._located(nested, posts_check), [(sample, 11)])
        planted_gen("invalid-deliverable", (sample, 11), False, "Deliverable")
        (root / sample).write_bytes(original)

        # Original test 2b: missing package column (ordinary header
        # under made-with-astrid, zero rows) refuses at the header
        # line naming the expected Deliverable column.
        (root / sample).write_text(
            piece_readme("Sample", "made-with-astrid", "pom-x", ORD, []),
            encoding="utf-8")
        result = self._check(root, expect_pass=False)
        self.assertEqual(self._located(result, posts_check), [(sample, 9)])
        if side == "old":
            self.assertIn("Posts table header must be | Deliverable",
                          result.stdout + result.stderr)
        else:
            # F6: the diagnostic must name the expected Deliverable
            # column; the found ordinary header alone does not prove
            # the expected package layout was demanded.
            self.assertIn("unexpected table header ('Channel', 'Planned'",
                          result.stdout + result.stderr)
            self.assertIn("Deliverable", result.stdout + result.stderr)
        # Nested invocation (inside pieces/) refuses at the same line.
        nested = self._check(root, expect_pass=False, cwd=root / "pieces")
        self.assertEqual(self._located(nested, posts_check), [(sample, 9)])
        planted_gen("missing-package-column", (sample, 9), False, "Deliverable")
        (root / sample).write_bytes(original)

        # Original test 3: approval and public-link checks per row.
        # Exactly one missing-approver diagnostic (making-of row)
        # and exactly one missing-public-link diagnostic (combined
        # posted row); the valid approved creative-work row is clean.
        (root / sample).write_text(piece_readme(
            "Sample", "made-with-astrid", "pom-x", PKG, [
                ["creative-work", "pom-x", "TBD", "approved", "POM", "—"],
                ["making-of", "pom-x", "TBD", "approved", "—", "—"],
                ["combined", "pom-x", "TBD", "posted", "POM", "—"]]),
            encoding="utf-8")
        result = self._check(root, expect_pass=False)
        text = result.stdout + result.stderr
        self.assertEqual(located_count(result, approval_check), 2,
                         (side, text))
        hits = located_text(result, approval_check, sample, 12)
        self.assertTrue(any("must name who approved" in h for h in hits),
                        (side, hits))
        hits = located_text(result, approval_check, sample, 13)
        self.assertTrue(any("must link to the public post" in h for h in hits),
                        (side, hits))
        self.assertEqual(self._located(result, approval_check),
                         [(sample, 12), (sample, 13)])
        if side == "cand":
            # F6: account for ALL Posts-related findings across
            # declared validation and the named policy: exactly the
            # two expected errors and no others.
            self.assertEqual(self._located(result, posts_check), [], text)
            self.assertEqual(
                located_count(result, posts_check)
                + located_count(result, approval_check), 2, text)
        nested = self._check(root, expect_pass=False, cwd=root / "pieces")
        self.assertEqual(self._located(nested, approval_check),
                         [(sample, 12), (sample, 13)])
        # Generation on the planted approval rows succeeds on both
        # pins (rows are structurally/typedly valid; the refusals
        # above are check policy, candidate declared findings empty).
        planted_gen("multi-row-approval", (sample, 12), True, None)
        (root / sample).write_bytes(original)
        self._prepare(root)

        # Original test 4: ordinary posts and views unchanged —
        # exact ordinary calendar AND channel rows.
        (root / sample).write_text(piece_readme(
            "Sample", "astrid-explainers", "pom-x", ORD, [
                ["pom-x", "2026-12-07", "draft", "—", "—"]]),
            encoding="utf-8")
        self._front(root, "views", "generate")
        self._check(root, expect_pass=True)
        calendar = (root / "views/calendar.md").read_text(encoding="utf-8")
        channel = (root / "channels/pom-x.md").read_text(encoding="utf-8")
        self.assertIn(
            "| 2026-12-07 | pom-x | [Sample](../pieces/sample/README.md) "
            "| draft | — | — |", calendar)
        self.assertIn(
            "| [Sample](../pieces/sample/README.md) | active "
            "| astrid-explainers | 2026-12-07 draft |", channel)
        (root / sample).write_bytes(original)
        self._prepare(root)

        # Original test 5: Creative Journey uses the ordinary layout
        # (accepted, check passes); the package header there refuses
        # at its header line (wrong-layout Creative Journey).
        creative_rel = "pieces/creative/README.md"
        creative = root / creative_rel
        creative_original = creative.read_bytes()
        creative.write_text(piece_readme(
            "Creative", "creative-journey", "pom-x", ORD, [
                ["pom-x", "TBD", "draft", "—", "—"]]), encoding="utf-8")
        self._front(root, "views", "generate")
        self._check(root, expect_pass=True)
        creative.write_text(piece_readme(
            "Creative", "creative-journey", "pom-x", PKG, []),
            encoding="utf-8")
        result = self._check(root, expect_pass=False)
        self.assertEqual(self._located(result, posts_check),
                         [(creative_rel, 9)])
        nested = self._check(root, expect_pass=False, cwd=root / "pieces")
        self.assertEqual(self._located(nested, posts_check),
                         [(creative_rel, 9)])
        planted_gen("creative-package-header", (creative_rel, 9), False,
                    "Posts table header must be" if side == "old"
                    else "Deliverable")
        creative.write_bytes(creative_original)
        self._prepare(root)

        # Original test 6: existing channel check still applies —
        # pom-instagram exists but is not listed for this piece.
        self._edit(root, sample,
                   "| creative-work | pom-x |",
                   "| creative-work | pom-instagram |")
        result = self._check(root, expect_pass=False)
        self.assertEqual(self._located(result, approval_check),
                         [(sample, 11)])
        self.assertIn("is not listed", result.stdout + result.stderr)
        nested = self._check(root, expect_pass=False, cwd=root / "pieces")
        self.assertEqual(self._located(nested, approval_check),
                         [(sample, 11)])
        planted_gen("unlisted-channel", (sample, 11), True, None)
        (root / sample).write_bytes(original)
        self._prepare(root)

    def _primary(self, result, location, substance):
        """One located diagnostic at location carrying the substance."""
        path, line = location
        prefix = f"{path}:{line}: "
        hits = [ln for ln in (result.stdout + result.stderr).splitlines()
                if prefix in ln and substance in ln]
        self.assertTrue(
            hits, (location, substance, result.stdout + result.stderr))
        return hits[0]

    def test_layout_field_ref_parity_and_tightenings(self):
        # (case, old primary location, candidate primary location,
        #  old diagnostic substance, candidate diagnostic substance)
        parity = [
            ("wrong-header-table", ("pieces/ordinary/README.md", 13),
             ("pieces/ordinary/README.md", 13),
             "Posts row needs 5 cells", "unexpected"),
            ("duplicate-header", ("pieces/ordinary/README.md", 13),
             ("pieces/ordinary/README.md", 13),
             "", "exact header at pieces/ordinary/README.md:9, "
                 "pieces/ordinary/README.md:13"),
            ("blank-channel", ("pieces/ordinary/README.md", 11),
             ("pieces/ordinary/README.md", 11),
             "is not listed", "required and empty"),
            ("emdash-channel", ("pieces/ordinary/README.md", 11),
             ("pieces/ordinary/README.md", 11),
             "is not listed", "required and empty"),
            ("blank-channel-package", ("pieces/sample/README.md", 11),
             ("pieces/sample/README.md", 11),
             "is not listed", "required and empty"),
            ("emdash-channel-package", ("pieces/sample/README.md", 11),
             ("pieces/sample/README.md", 11),
             "is not listed", "required and empty"),
            ("unknown-channel", ("pieces/ordinary/README.md", 11),
             ("pieces/ordinary/README.md", 11),
             "is not listed", "is not listed"),
            ("unknown-status", ("pieces/ordinary/README.md", 11),
             ("pieces/ordinary/README.md", 11),
             "post status", "not a declared state word"),
            ("bad-planned", ("pieces/ordinary/README.md", 11),
             ("pieces/ordinary/README.md", 11),
             "Planned must be", "Planned"),
            ("duplicate-series", ("pieces/sample/README.md", 5),
             ("pieces/sample/README.md", 5),
             "duplicate **Series:** line", "duplicate"),
            ("missing-format-field",
             ("series/made-with-astrid/README.md", 1),
             ("series/made-with-astrid/README.md", 1),
             "needs a **Format:** header line", "Format"),
            ("bad-channel-owner", ("channels/pom-x.md", 4),
             ("channels/pom-x.md", 4),
             "channel Owner must be one of Astrid, POM", "Owner"),
        ]
        tightenings = [
            # Old accepts (or refuses downstream); candidate refuses at
            # the authored line. Never relabelled as parity.
            ("missing-series", ("pieces/sample/README.md", 8),
             ("pieces/sample/README.md", 1),
             "Posts table header must be", "Series"),
            ("indented-series", ("pieces/sample/README.md", 9),
             ("pieces/sample/README.md", 4),
             "Posts table header must be", "Series"),
            ("misspelt-series", ("pieces/sample/README.md", 9),
             ("pieces/sample/README.md", 4),
             "Posts table header must be", "Seriez"),
            ("campaign-range-reversed", None,
             ("campaigns/tires.md", 4),
             "", "ends before it starts"),
            ("campaign-range-malformed", None,
             ("campaigns/tires.md", 4),
             "", "invalid date range"),
            ("orphan-row", None,
             ("pieces/ordinary/README.md", 13),
             "", "orphan table row"),
        ]
        # Candidate generation after a plant reaches no projection for
        # the offending row: calendar AND channel AND backlinks must
        # all omit it, while valid siblings from other pieces remain.
        # (calendar absent, channel absent, backlinks absent,
        #  calendar sibling, channel sibling, backlinks sibling)
        _sample_sibling = ("[Sample — Creative work]",
                           "approved — Creative work",
                           "pieces/sample/README.md:11")
        no_projection = {
            "blank-channel": ("[Ordinary]", "2026-12-07 draft |",
                              "pieces/ordinary/README.md:11") + _sample_sibling,
            "emdash-channel": ("[Ordinary]", "2026-12-07 draft |",
                               "pieces/ordinary/README.md:11") + _sample_sibling,
            "blank-channel-package": (
                "[Sample — Creative work]", "approved — Creative work",
                "pieces/sample/README.md:11",
                "[Sample — Making-of]", "draft — Making-of",
                "pieces/sample/README.md:12"),
            "emdash-channel-package": (
                "[Sample — Creative work]", "approved — Creative work",
                "pieces/sample/README.md:11",
                "[Sample — Making-of]", "draft — Making-of",
                "pieces/sample/README.md:12"),
            "unknown-channel": ("[Ordinary]", "2026-12-07 draft |",
                                "pieces/ordinary/README.md:11") + _sample_sibling,
            "unknown-status": ("[Ordinary]", "2026-12-07 frobnicate |",
                               "pieces/ordinary/README.md:11") + _sample_sibling,
            "bad-planned": ("[Ordinary]", "soon draft |",
                            "pieces/ordinary/README.md:11") + _sample_sibling,
            "impossible-date": ("[Ordinary]", "2026-02-31 draft |",
                                "pieces/ordinary/README.md:11") + _sample_sibling,
            "orphan-row": ("2026-12-09", "2026-12-09 draft |",
                           "pieces/ordinary/README.md:13") + _sample_sibling,
        }
        # F5: generation outcomes are asserted separately from check
        # outcomes on BOTH pins, at root and nested. 0 = generation
        # succeeds, 1 = generation refuses. Genuine old/candidate
        # differences are explicit in this table (old provider views
        # re-parse and refuse structurally broken tables before
        # writing; the candidate writes accepted-row projections,
        # then exits nonzero reporting its declared findings — every
        # planted candidate case below therefore exits 1 at root and
        # nested, as the printed DS-8 gen lines record).
        gen_expected = {
            "old": {
                "wrong-header-table": 1, "duplicate-header": 0,
                "blank-channel": 0, "emdash-channel": 0,
                "blank-channel-package": 0, "emdash-channel-package": 0,
                "unknown-channel": 0, "unknown-status": 0,
                "bad-planned": 0, "duplicate-series": 1,
                "missing-format-field": 0, "bad-channel-owner": 0,
                "missing-series": 1, "indented-series": 1,
                "misspelt-series": 1, "campaign-range-reversed": 0,
                "campaign-range-malformed": 0, "orphan-row": 0,
                "impossible-date": 0,
            },
            "cand": {
                "wrong-header-table": 1, "duplicate-header": 1,
                "blank-channel": 1, "emdash-channel": 1,
                "blank-channel-package": 1, "emdash-channel-package": 1,
                "unknown-channel": 1, "unknown-status": 1,
                "bad-planned": 1, "duplicate-series": 1,
                "missing-format-field": 1, "bad-channel-owner": 1,
                "missing-series": 1, "indented-series": 1,
                "misspelt-series": 1, "campaign-range-reversed": 1,
                "campaign-range-malformed": 1, "orphan-row": 1,
                "impossible-date": 1,
            },
        }

        def gen_round(root, side, name, loc):
            expected = gen_expected[side][name]
            results = []
            for label, cwd in (("root", None), ("nested", root / "pieces")):
                gen = self._front(root, "views", "generate", cwd=cwd,
                                  code=None)
                results.append(gen.returncode)
                if expected is not None:
                    self.assertEqual(gen.returncode == 0, expected == 0,
                                     (side, name, label,
                                      gen.stdout + gen.stderr))
                if gen.returncode != 0 and loc is not None:
                    self.assertIn(f"{loc[0]}:{loc[1]}:",
                                  gen.stdout + gen.stderr,
                                  (side, name, label,
                                   gen.stdout + gen.stderr))
            print(f"DS-8 gen {side} {name}: exits={results} "
                  f"expected={expected}")
            return results

        def old_primary_assert(result, loc, sub, name):
            if sub:
                self._primary(result, loc, sub)
            else:
                self.assertIn(loc[0] + ":" + str(loc[1]) + ":",
                              result.stdout + result.stderr, name)
        # One venv, two installs: finish every old-side case (including
        # its skills/views preparation) before installing the candidate.
        self._install(self.old_pin, self.old_version)
        old_root = self._fresh("layout-old", candidate=False)
        self._prepare(old_root)
        for name, old_loc, _cand_loc, old_sub, _cand_sub in parity:
            saved = self._plant(old_root, name)
            result = self._check(old_root, expect_pass=False)
            old_primary_assert(result, old_loc, old_sub, name)
            gen_round(old_root, "old", name, old_loc)
            # F5: post-generation check asserts the original primary
            # refusal remains (root and nested).
            again = self._check(old_root, expect_pass=False)
            old_primary_assert(again, old_loc, old_sub, name)
            nested = self._check(old_root, expect_pass=False,
                                   cwd=old_root / "pieces")
            old_primary_assert(nested, old_loc, old_sub, name)
            self._restore(old_root, saved)
        for name, old_loc, cand_loc, old_sub, cand_sub in tightenings:
            saved = self._plant(old_root, name)
            if old_loc is None:
                # Old accepts: generation first brings views in line
                # with the planted sources, then check passes.
                gen_round(old_root, "old", name, cand_loc)
                self._check(old_root, expect_pass=True)  # old accepts
                self._check(old_root, expect_pass=True,
                            cwd=old_root / "pieces")
            else:
                result = self._check(old_root, expect_pass=False)
                self._primary(result, old_loc, old_sub)
                gen_round(old_root, "old", name, old_loc)
                again = self._check(old_root, expect_pass=False)
                self._primary(again, old_loc, old_sub)
                nested = self._check(old_root, expect_pass=False,
                                       cwd=old_root / "pieces")
                self._primary(nested, old_loc, old_sub)
            self._restore(old_root, saved)
        saved = self._plant(old_root, "impossible-date")
        gen_round(old_root, "old", "impossible-date",
                  ("pieces/ordinary/README.md", 11))
        self._check(old_root, expect_pass=True)  # old accepts the content
        self._check(old_root, expect_pass=True, cwd=old_root / "pieces")
        self._restore(old_root, saved)
        self._prepare(old_root)
        self._install(self.new_pin, __version__)
        cand_root = self._fresh("layout-cand", candidate=True)
        self._prepare(cand_root)
        for name, _old_loc, cand_loc, _old_sub, cand_sub in parity + tightenings:
            saved = self._plant(cand_root, name)
            result = self._check(cand_root, expect_pass=False)
            self._primary(result, cand_loc, cand_sub)
            gen_round(cand_root, "cand", name, cand_loc)
            if name in no_projection:
                (cal_abs, chan_abs, back_abs,
                 cal_pres, chan_pres, back_pres) = no_projection[name]
                calendar = (cand_root / "views/calendar.md").read_text(
                    encoding="utf-8")
                channel = (cand_root / "channels/pom-x.md").read_text(
                    encoding="utf-8")
                backlinks = (cand_root / "backlinks-pom-x.md").read_text(
                    encoding="utf-8")
                self.assertNotIn(cal_abs, calendar, (name, "calendar"))
                self.assertNotIn(chan_abs, channel, (name, "channel"))
                self.assertNotIn(back_abs, backlinks, (name, "backlinks"))
                self.assertIn(cal_pres, calendar, (name, "calendar"))
                self.assertIn(chan_pres, channel, (name, "channel"))
                self.assertIn(back_pres, backlinks, (name, "backlinks"))
                if name == "orphan-row":
                    # Production selection refuses the whole located
                    # table for the stray row: Ordinary's valid row is
                    # excluded too, other pieces' siblings remain.
                    self.assertNotIn("[Ordinary]", calendar, name)
                    self.assertNotIn("pieces/ordinary/README.md:11",
                                     backlinks, name)
            again = self._check(cand_root, expect_pass=False)
            self._primary(again, cand_loc, cand_sub)
            nested = self._check(cand_root, expect_pass=False,
                                   cwd=cand_root / "pieces")
            self._primary(nested, cand_loc, cand_sub)
            self._restore(cand_root, saved)
        # Impossible date: candidate refuses at the row (tightening T1)
        # through production validation, and the row reaches no
        # projection (F4) though generation itself succeeds.
        saved = self._plant(cand_root, "impossible-date")
        result = self._check(cand_root, expect_pass=False)
        self.assertEqual(self._located(result, "declared-tables"),
                         [("pieces/ordinary/README.md", 11)])
        self.assertIn("2026-02-31", result.stdout + result.stderr)
        gen_round(cand_root, "cand", "impossible-date",
                  ("pieces/ordinary/README.md", 11))
        (cal_abs, chan_abs, back_abs,
         cal_pres, chan_pres, back_pres) = no_projection["impossible-date"]
        calendar = (cand_root / "views/calendar.md").read_text(encoding="utf-8")
        channel = (cand_root / "channels/pom-x.md").read_text(encoding="utf-8")
        backlinks = (cand_root / "backlinks-pom-x.md").read_text(encoding="utf-8")
        self.assertNotIn("2026-02-31", calendar)
        self.assertNotIn(cal_abs, calendar)
        self.assertNotIn(chan_abs, channel)
        self.assertNotIn(back_abs, backlinks)
        self.assertIn(cal_pres, calendar)
        self.assertIn(chan_pres, channel)
        self.assertIn(back_pres, backlinks)
        again = self._check(cand_root, expect_pass=False)
        self._primary(again, ("pieces/ordinary/README.md", 11), "2026-02-31")
        nested = self._check(cand_root, expect_pass=False,
                               cwd=cand_root / "pieces")
        self._primary(nested, ("pieces/ordinary/README.md", 11), "2026-02-31")
        self._restore(cand_root, saved)
        self._prepare(cand_root)

    @staticmethod
    def _plant(root, name):
        saved = {}

        def edit(rel, old, new):
            path = root / rel
            saved[rel] = path.read_bytes()
            text = path.read_text(encoding="utf-8")
            assert text.count(old) == 1, (name, rel, old)
            path.write_text(text.replace(old, new), encoding="utf-8")

        def append(rel, extra):
            path = root / rel
            saved[rel] = path.read_bytes()
            path.write_text(path.read_text(encoding="utf-8") + extra, encoding="utf-8")

        if name == "wrong-header-table":
            append("pieces/ordinary/README.md",
                   "\n| Unexpected | Wrong |\n| --- | --- |\n| a | b |\n")
        elif name == "duplicate-header":
            append("pieces/ordinary/README.md",
                   "\n| Channel | Planned | Status | Approved by | Link |\n"
                   "| --- | --- | --- | --- | --- |\n"
                   "| pom-x | TBD | draft | — | — |\n")
        elif name == "blank-channel":
            edit("pieces/ordinary/README.md", "| pom-x | 2026-12-07 |", "|  | 2026-12-07 |")
        elif name == "emdash-channel":
            edit("pieces/ordinary/README.md", "| pom-x | 2026-12-07 |", "| — | 2026-12-07 |")
        elif name == "unknown-channel":
            edit("pieces/ordinary/README.md", "| pom-x | 2026-12-07 |", "| nowhere | 2026-12-07 |")
        elif name == "unknown-status":
            edit("pieces/ordinary/README.md", "| draft |", "| frobnicate |")
        elif name == "bad-planned":
            edit("pieces/ordinary/README.md", "2026-12-07", "soon")
        elif name == "impossible-date":
            edit("pieces/ordinary/README.md", "2026-12-07", "2026-02-31")
        elif name == "duplicate-series":
            edit("pieces/sample/README.md", "**Series:** made-with-astrid\n",
                 "**Series:** made-with-astrid\n**Series:** made-with-astrid\n")
        elif name == "missing-series":
            edit("pieces/sample/README.md", "**Series:** made-with-astrid\n", "")
        elif name == "indented-series":
            edit("pieces/sample/README.md", "**Series:** made-with-astrid\n",
                 "    **Series:** made-with-astrid\n")
        elif name == "misspelt-series":
            edit("pieces/sample/README.md", "**Series:** made-with-astrid\n",
                 "**Seriez:** made-with-astrid\n")
        elif name == "blank-channel-package":
            edit("pieces/sample/README.md", "| creative-work | pom-x |",
                 "| creative-work |  |")
        elif name == "emdash-channel-package":
            edit("pieces/sample/README.md", "| creative-work | pom-x |",
                 "| creative-work | — |")
        elif name == "missing-format-field":
            edit("series/made-with-astrid/README.md", "**Format:** package\n", "")
        elif name == "bad-channel-owner":
            edit("channels/pom-x.md", "**Owner:** POM\n", "**Owner:** Nobody\n")
        elif name == "campaign-range-reversed":
            edit("campaigns/tires.md", "2026-12-01..2026-12-31",
                 "2026-12-31..2026-12-01")
        elif name == "campaign-range-malformed":
            edit("campaigns/tires.md", "2026-12-01..2026-12-31", "soon")
        elif name == "orphan-row":
            append("pieces/ordinary/README.md",
                   "\n| pom-x | 2026-12-09 | draft | — | — |\n")
        else:  # pragma: no cover
            raise AssertionError(name)
        return saved

    @staticmethod
    def _restore(root, saved):
        for rel, data in saved.items():
            (root / rel).write_bytes(data)

    def test_candidate_integrated_gate(self):
        self._install(self.new_pin, __version__)
        root = self._fresh("gate-cand", candidate=True)
        self._prepare(root)

        # --- DS-4a validated emission through the real registry graph.
        # F2: the probe loads this genuinely opted-in workspace as-is
        # and builds the ordinary registry with NO externally injected
        # declared_tables. Successful index construction and empty
        # relationship findings are required on this principal witness
        # (repeated memberships included); a captured batch with a
        # failed index is never permitted, and findings are never
        # ignored. The undeclared control copy below (tables and
        # grandfather lines removed) is the discriminating control.
        def edge_set(probe, layer):
            rows = probe[layer]
            self.assertIsNotNone(rows, (layer, probe["index_error"],
                                        probe["relationship_findings"]))
            return {(e["source"], e["kind"], e["target"], e["role"],
                     e["path"], e["line"]) for e in rows}

        def assert_index_ok(probe):
            self.assertTrue(probe["index_ok"], probe["index_error"])
            self.assertIsNone(probe["index_error"])
            self.assertEqual(probe["relationship_findings"], [])

        probe = self._graph_probe(root)
        assert_index_ok(probe)
        self.assertEqual(probe["declared_findings"], [])
        served = edge_set(probe, "batch_edges")
        served_index = edge_set(probe, "index_edges")
        frozen = ("issue:owner/repo#7", "listed-in", "shipment:r1",
                  "frozen", "shipments/r1.md", 9)
        self.assertIn(frozen, served)
        self.assertIn(frozen, served_index)
        # F3: state-gated rows emit nothing at the correct SOURCE
        # endpoint (issue:owner/repo#8/#9 as source), appear in no
        # external membership identity, and materialize no record.
        for gated in ("issue:owner/repo#8", "issue:owner/repo#9"):
            for edges in (served, served_index):
                self.assertFalse(any(s == gated for s, *_ in edges), gated)
                self.assertFalse(any(t == gated for _, _, t, *_ in edges),
                                 gated)
            self.assertNotIn(gated, probe["external"])
            self.assertNotIn(gated, probe["batch_records"])
            self.assertNotIn(gated, probe["index_records"])
        # Campaign critiques: both spellings canonicalize to one issue
        # identity with two located edges; another repo stays distinct.
        # Repeated memberships survive at batch AND index layer.
        for edges in (served, served_index):
            raises42 = sorted(e for e in edges
                              if e[1] == "raises"
                              and e[2] == "issue:owner/repo#42")
            self.assertEqual(raises42, [
                ("campaign:tires", "raises", "issue:owner/repo#42",
                 "critique", "campaigns/tires.md", 11),
                ("campaign:tires", "raises", "issue:owner/repo#42",
                 "critique", "campaigns/tires.md", 12)])
            self.assertIn(("campaign:tires", "raises",
                           "issue:other/repo#42", "critique",
                           "campaigns/tires.md", 13), edges)
            # Valid Posts rows emit located on-channel edges.
            for line in (11, 12, 13):
                self.assertIn(("piece:sample", "on-channel",
                               "channel:pom-x", "planned",
                               "pieces/sample/README.md", line), edges)
        # External identity deduplication and non-materialization:
        # one canonical issue identity on the served batch, recorded
        # once in external_refs, and no issue Record materialized.
        self.assertEqual(probe["external"].count("issue:owner/repo#42"), 1)
        self.assertEqual(
            probe["index_records"].count("issue:owner/repo#42"), 1)
        self.assertFalse(any(r.startswith("issue:")
                             for r in probe["batch_records"]))

        # Undeclared control: same witness with the production
        # declarations removed. The ordinary registry builds no
        # declared-tables check and emits no row edges, while the
        # historical header on-channel edge remains.
        control = self.scratch / "witness-undeclared-control"
        shutil.rmtree(control, ignore_errors=True)
        shutil.copytree(root, control,
                        ignore=shutil.ignore_patterns(".generated"))
        control_config = control / "otto.toml"
        control_text = control_config.read_text(encoding="utf-8")
        control_text = control_text.replace(
            'tables = "declared_tables"\n', "").replace(
            'grandfather = "grandfather_boundary"\n', "")
        self.assertNotIn("declared_tables", control_text)
        control_config.write_text(control_text, encoding="utf-8")
        cprobe = self._graph_probe(control)
        assert_index_ok(cprobe)
        self.assertIsNone(cprobe["declared_findings"])
        c_batch = edge_set(cprobe, "batch_edges")
        c_index = edge_set(cprobe, "index_edges")
        self.assertNotIn(frozen, c_batch)
        self.assertNotIn(frozen, c_index)
        for line in (11, 12, 13):
            edge = ("piece:sample", "on-channel", "channel:pom-x",
                    "planned", "pieces/sample/README.md", line)
            self.assertNotIn(edge, c_batch)
            self.assertNotIn(edge, c_index)
        self.assertFalse(any(e[1] == "raises" for e in c_batch))
        # Historical header edge (Channels line) remains in control.
        self.assertIn(("piece:sample", "on-channel", "channel:pom-x",
                       "planned", "pieces/sample/README.md", 5), c_batch)

        # Invalid rows emit no edges (F3/F4): index construction still
        # succeeds, relationship findings stay empty, valid sibling
        # edges are retained, and the row reaches no projection.
        saved_sample = (root / "pieces/sample/README.md").read_bytes()
        self._edit(root, "pieces/sample/README.md",
                   "| making-of | pom-x |", "| making-of |  |")
        result = self._check(root, expect_pass=False)
        self._primary(result, ("pieces/sample/README.md", 12),
                      "required and empty")
        probe = self._graph_probe(root)
        assert_index_ok(probe)
        self.assertTrue(probe["declared_findings"])
        self.assertTrue(any("pieces/sample/README.md:12:" in finding
                            and "required and empty" in finding
                            for finding in probe["declared_findings"]),
                        probe["declared_findings"])
        invalid_edge = ("piece:sample", "on-channel", "channel:pom-x",
                        "planned", "pieces/sample/README.md", 12)
        for layer in ("batch_edges", "index_edges"):
            edges = edge_set(probe, layer)
            self.assertNotIn(invalid_edge, edges)
            for line in (11, 13):
                self.assertIn(("piece:sample", "on-channel",
                               "channel:pom-x", "planned",
                               "pieces/sample/README.md", line), edges)
        self.assertIn(frozen, edge_set(probe, "index_edges"))
        # Candidate generation writes the accepted-row projections,
        # then exits nonzero reporting the declared finding (F5).
        gen = self._front(root, "views", "generate", code=None)
        self.assertNotEqual(gen.returncode, 0, gen.stdout + gen.stderr)
        self._primary(gen, ("pieces/sample/README.md", 12),
                      "required and empty")
        calendar = (root / "views/calendar.md").read_text(encoding="utf-8")
        channel = (root / "channels/pom-x.md").read_text(encoding="utf-8")
        backlinks = (root / "backlinks-pom-x.md").read_text(encoding="utf-8")
        self.assertNotIn("[Sample — Making-of]", calendar)
        self.assertNotIn("draft — Making-of", channel)
        self.assertNotIn("pieces/sample/README.md:12", backlinks)
        self.assertIn("[Sample — Creative work]", calendar)
        self.assertIn("approved — Creative work", channel)
        self.assertIn("pieces/sample/README.md:11", backlinks)
        self.assertIn("pieces/sample/README.md:13", backlinks)
        (root / "pieces/sample/README.md").write_bytes(saved_sample)
        self._prepare(root)

        # --- DS-5 opt-in Now over every lifecycle-declaring kind, with
        # active records included and inactive records excluded.
        readme = (root / "README.md").read_text(encoding="utf-8")
        lifecycle = self._block(readme, "now-lifecycle")
        for link in ("[Sample](pieces/sample/README.md)",
                     "[Creative](pieces/creative/README.md)",
                     "[Ordinary](pieces/ordinary/README.md)",
                     "[Quiet](pieces/quiet/README.md)",
                     "[Alpha](projects/alpha/plan.md)",
                     "[Tires](campaigns/tires.md)",
                     "[R1](shipments/r1.md)"):
            self.assertIn(link, lifecycle)
        for absent in ("[Paused](pieces/paused/README.md)",
                       "[Beta](projects/beta/plan.md)",
                       "[Quiet Campaign](campaigns/quiet.md)",
                       "[R2](shipments/r2.md)"):
            self.assertNotIn(absent, lifecycle)
        self.assertIn("[Alpha](projects/alpha/plan.md)", readme)

        # --- DS-5 exact list projection and grouped backlinks keeping
        # every row per owner as its own located entry.
        self.assertEqual(
            (root / "pieces-list.md").read_text(encoding="utf-8"),
            "<!-- Generated view: pieces-list; sources: otto.toml. "
            "Do not edit. -->\n"
            "- [Creative](pieces/creative/README.md); Series: creative-journey\n"
            "- [Ordinary](pieces/ordinary/README.md); Series: astrid-explainers\n"
            "- [Paused](pieces/paused/README.md); Series: astrid-explainers\n"
            "- [Quiet](pieces/quiet/README.md); Series: astrid-explainers\n"
            "- [Sample](pieces/sample/README.md); Series: made-with-astrid\n")
        backlinks = (root / "backlinks-pom-x.md").read_text(encoding="utf-8")
        self.assertEqual(backlinks.count("### [Sample](pieces/sample/README.md)"), 1)
        for line in (11, 12, 13):
            self.assertIn(f"pieces/sample/README.md:{line}", backlinks)
            # Opted-in batch: each row yields its emitted-edge entry
            # and its row-reference entry at the same located line.
            self.assertEqual(backlinks.count(f"pieces/sample/README.md:{line}"), 2)
        for rel in ("pieces/creative/README.md:11",
                    "pieces/ordinary/README.md:11",
                    "pieces/paused/README.md:11"):
            self.assertIn(rel, backlinks)

        # --- DS-7 milestones on the frozen as_of (2020-06-01): done,
        # ready-but-not-due, and undated waiting. A wall-clock renderer
        # in December 2026 would mark build due/overdue, so the absence
        # of due/overdue flags discriminates the supplied as_of.
        milestones = (root / "views/milestones.md").read_text(encoding="utf-8")
        self.assertIn("2026-12-01 — project:alpha milestones:design: "
                      "Design it [done]", milestones)
        self.assertIn("2026-12-05 — project:alpha milestones:build: "
                      "Build it [ready]", milestones)
        # Undated (authored TBD) and waiting on its prerequisite.
        self.assertIn("TBD — project:alpha milestones:launch: "
                      "Launch it [waiting]", milestones)
        self.assertNotIn("overdue", milestones)
        self.assertNotIn("; due", milestones)

        # --- Closed inventory: unknown issue refuses at its row line
        # with inventory substance, and the rejected row emits no edge.
        config = root / "otto.toml"
        config_original = config.read_text(encoding="utf-8")
        config.write_text(config_original.replace(
            'repository = "owner/repo"\n',
            'repository = "owner/repo"\ninventory = ["owner/repo#42"]\n'),
            encoding="utf-8")
        saved_tires = (root / "campaigns/tires.md").read_bytes()
        self._edit(root, "campaigns/tires.md", "| other/repo#42 | distinct |",
                   "| #999 | unknown |")
        result = self._check(root, expect_pass=False)
        self._primary(result, ("campaigns/tires.md", 13),
                      "outside the closed inventory")
        probe = self._graph_probe(root)
        assert_index_ok(probe)
        for layer in ("batch_edges", "index_edges"):
            self.assertFalse(any(e["target"] == "issue:owner/repo#999"
                                 for e in probe[layer]), layer)
        (root / "campaigns/tires.md").write_bytes(saved_tires)
        config.write_text(config_original, encoding="utf-8")
        self._prepare(root)

        # --- DS-6 real local-hook lookup fails closed, located at the
        # declaration, for a missing export and a non-callable export.
        module = root / "local_policy.py"
        module.write_text(module.read_text(encoding="utf-8").replace(
            "def ledger_frozen(", "def ledger_frozen_missing("), encoding="utf-8")
        result = self._check(root, expect_pass=False)
        text = result.stdout + result.stderr
        self.assertRegex(
            text, r"otto\.toml:\d+: local hook 'local:ledger_frozen' "
                  r"does not name a callable export")
        module.write_text(CAND_MODULE.replace(
            "def ledger_frozen(owner, row):\n"
            "    return row.cells.get(\"Stamp\", \"\").startswith(\"Frozen on \")",
            "ledger_frozen = 42"), encoding="utf-8")
        result = self._check(root, expect_pass=False)
        self.assertRegex(
            result.stdout + result.stderr,
            r"otto\.toml:\d+: local hook 'local:ledger_frozen' "
            r"does not name a callable export")
        module.write_text(CAND_MODULE, encoding="utf-8")
        self._prepare(root)

        # --- DS-4b: exact-byte grandfathered legacy content passes;
        # any byte edit loses the exemption and refuses with the
        # row's own located diagnostic.
        legacy_rel = "pieces/legacy/README.md"
        legacy = piece_readme("Legacy", "astrid-explainers", "pom-x", ORD, [
            ["—", "TBD", "draft", "—", "—"]])
        (root / legacy_rel).parent.mkdir(parents=True, exist_ok=True)
        (root / legacy_rel).write_text(legacy, encoding="utf-8")
        (root / "grandfathering.json").write_text(json.dumps(
            {legacy_rel: hashlib.sha256(legacy.encode("utf-8")).hexdigest()}),
            encoding="utf-8")
        self._prepare(root)
        (root / legacy_rel).write_text(legacy.replace("TBD", "2026-01-01"),
                                       encoding="utf-8")
        result = self._check(root, expect_pass=False)
        hit = self._primary(result, ("pieces/legacy/README.md", 11),
                            "required and empty")
        self.assertIn("column 'Channel'", hit)
        (root / legacy_rel).unlink()
        (root / "grandfathering.json").unlink()
        self._prepare(root)

    def test_populated_upgrade_and_switchback(self):
        def front_door_snapshot(workspace):
            # Card 3: comparable diagnostic findings (exit + stdout +
            # stderr) from both ordinary front doors, for baseline vs
            # final restored-old snapshot comparison.
            check = self._front(workspace, "check", code=None)
            gen = self._front(workspace, "views", "generate", code=None)
            return ((check.returncode, check.stdout, check.stderr),
                    (gen.returncode, gen.stdout, gen.stderr))

        # Baseline on the exact old pin in a populated disposable copy.
        self._install(self.old_pin, self.old_version)
        root = self._fresh("populated", candidate=False)
        self._prepare(root)
        baseline = self._shared_snapshot(root)
        baseline_probe = self._probe(root)
        baseline_readme = (root / "README.md").read_bytes()
        baseline_config = (root / "otto.toml").read_bytes()
        baseline_provider = (root / "scripts/workspace.py").read_bytes()
        # Old-side stale-output sequence (RS1.6 obligation 6): planted
        # stale generated block fails the old check, generation fixes
        # it, and a second generation is a byte no-op.
        calendar = root / "views/calendar.md"
        calendar_original = calendar.read_bytes()
        calendar.write_text(calendar.read_text(encoding="utf-8").replace(
            "[Ordinary]", "[Stale]"), encoding="utf-8")
        stale = self._check(root, expect_pass=False)
        self.assertIn("generated-views", stale.stdout + stale.stderr)
        self.assertIn("views/calendar.md", stale.stdout + stale.stderr)
        self._front(root, "views", "generate")
        self._check(root, expect_pass=True)
        first = self._shared_snapshot(root)
        self._front(root, "views", "generate")
        self.assertEqual(first, self._shared_snapshot(root))
        calendar.write_bytes(calendar_original)
        self._prepare(root)
        self.assertEqual(baseline, self._shared_snapshot(root))
        baseline_diagnostics = front_door_snapshot(root)
        self.assertEqual(baseline_diagnostics[0][0], 0)
        self.assertEqual(baseline_diagnostics[1][0], 0)
        self.assertEqual(baseline, self._shared_snapshot(root))
        # Undeclared copy baselined under the old pin (complete shared
        # generated state + record/edge probe) for the default check.
        plain = self._fresh("populated-plain", candidate=False)
        self._prepare(plain)
        plain_baseline = self._shared_snapshot(plain)
        plain_probe = self._probe(plain)
        # Populated upgrade: candidate pin, declarations adopted with
        # the exact candidate identity (never the stale old pin), old
        # provider disabled (module removed; config names local policy).
        self._install(self.new_pin, __version__)
        (root / "scripts/workspace.py").unlink()
        upgraded_config = _config(True).replace(
            'commit = "2c444949cf8a691431345c2199ca7df08ca8b65c"',
            f'commit = "{self.candidate_head}"').replace(
            'tag = "v0.3.0"', f'tag = "v{__version__}"')
        (root / "otto.toml").write_text(upgraded_config, encoding="utf-8")
        self.assertIn(f'commit = "{self.candidate_head}"', upgraded_config)
        self.assertNotIn(REQUIRED_OLD_HEAD, upgraded_config)
        (root / "local_policy.py").write_text(CAND_MODULE, encoding="utf-8")
        (root / "README.md").write_text(
            WITNESS_FILES["README.md"] + CAND_README_EXTRA, encoding="utf-8")
        self.assertFalse((root / "scripts/workspace.py").exists())
        self._prepare(root)
        upgraded = self._shared_snapshot(root)
        for rel in ("views/calendar.md", "channels/pom-x.md",
                    "channels/pom-instagram.md",
                    "series/made-with-astrid/README.md",
                    "campaigns/tires.md"):
            self.assertEqual(baseline[rel], upgraded[rel], rel)
        for name in ("pieces", "now"):
            self.assertEqual(
                self._block(baseline_readme.decode("utf-8"), name),
                self._block((root / "README.md").read_text(encoding="utf-8"), name),
                name)
        declared = self._assert_probe_parity(baseline_probe, self._probe(root))
        self.assertTrue(declared)
        # Candidate stale-output sequence: planted stale calendar fails
        # check, generation fixes it, second generation is a byte no-op.
        calendar.write_text(calendar.read_text(encoding="utf-8").replace(
            "[Ordinary]", "[Stale]"), encoding="utf-8")
        stale = self._check(root, expect_pass=False)
        self.assertIn("generated-views", stale.stdout + stale.stderr)
        self._front(root, "views", "generate")
        self._check(root, expect_pass=True)
        first = self._shared_snapshot(root)
        self._front(root, "views", "generate")
        self.assertEqual(first, self._shared_snapshot(root))  # byte no-op
        # Undeclared workspace unchanged by default under the candidate:
        # the complete shared generated state (Now, calendar, channel,
        # series and campaign pages, records and header edges) equals
        # the old-pin baseline; existing workspaces see no change
        # until they declare.
        self._front(plain, "views", "generate")
        self._front(plain, "skills", "build")
        self._check(plain, expect_pass=True)
        self.assertEqual(plain_baseline, self._shared_snapshot(plain))
        self.assertEqual(plain_probe, self._probe(plain))
        # Select the candidate catalogue only in the whole-tree copy so
        # links resolve. Generation must preserve that entire dev fixture.
        devprobe = self.scratch / "devprobe"
        dev_pin = (SOURCE / "dev/otto.toml").read_bytes()
        copy_source_tree(SOURCE, devprobe)
        dev_root = devprobe / "dev"
        self.assertEqual((dev_root / "otto.toml").read_bytes(), dev_pin)
        prepare_candidate_dev(dev_root)
        self._front(dev_root, "skills", "build")
        self._check(dev_root, expect_pass=True)
        dev_before = snapshot(dev_root)
        self._front(dev_root, "views", "generate")
        self.assertEqual(dev_before, snapshot(dev_root))
        self.assertEqual((SOURCE / "dev/otto.toml").read_bytes(), dev_pin)
        # Actual switch-back in the same switched copy: old pin, old
        # config and old adapter restored; candidate-only files removed.
        self._install(self.old_pin, self.old_version)
        (root / "otto.toml").write_bytes(baseline_config)
        (root / "scripts").mkdir(parents=True, exist_ok=True)
        (root / "scripts/workspace.py").write_bytes(baseline_provider)
        (root / "scripts/__init__.py").write_text("", encoding="utf-8")
        (root / "README.md").write_bytes(baseline_readme)
        for rel in ("local_policy.py", "grandfathering.json",
                    "views/milestones.md", "pieces-list.md",
                    "backlinks-pom-x.md"):
            (root / rel).unlink(missing_ok=True)
        # Regenerate authored views under the old pin (skills excluded from
        # the comparison: they embed each version's own guidance, and the
        # candidate skill set must not linger into the old-pin check).
        shutil.rmtree(root / ".generated", ignore_errors=True)
        self._front(root, "views", "generate")
        self._front(root, "skills", "build")
        self._check(root, expect_pass=True)
        final_diagnostics = front_door_snapshot(root)
        self.assertEqual(baseline, self._shared_snapshot(root))
        self.assertEqual(baseline_probe, self._probe(root))
        # Card 3: restored-old front-door diagnostics equal baseline.
        self.assertEqual(baseline_diagnostics, final_diagnostics)
        self.assertEqual(final_diagnostics[0][0], 0)
        self.assertEqual(final_diagnostics[1][0], 0)

def side_label(root):
    return Path(root).name


# ---------------------------------------------------------------- witness
# Synthetic Marketing-shaped workspace. The old copy carries Marketing's
# complete actual v0.3.0 provider (scripts/workspace.py at the recorded
# Marketing witness head: Posts checks, required-field checks and
# project-folder checks, and posts/series/channel/campaign views) and a
# config without declared fields/[issues]. The candidate copy carries
# declared fields and a local_policy.py adapter that registers DS-4a
# declared tables, DS-5 projections, DS-7 milestones and named local
# policy; scripts/workspace.py is absent there.

OLD_CONFIG = '''version = 1
[otto]
commit = "2c444949cf8a691431345c2199ca7df08ca8b65c"
tag = "v0.3.0"
[workspace]
name = "ds8-witness"
skill_namespace = "ds8-witness-"
[paths]
projects = "projects"
pieces = "pieces"
series = "series"
channels = "channels"
campaigns = "campaigns"
shipments = "shipments"
agent = "agent"
skills_output = ".generated/skills"
[ids.piece]
policy = "slug"
source = "parent"
[ids.project]
policy = "slug"
source = "parent"
[ids.series]
policy = "slug"
source = "parent"
[ids.channel]
policy = "slug"
source = "stem"
[ids.campaign]
policy = "slug"
source = "stem"
[ids.shipment]
policy = "slug"
source = "stem"
[[record_kinds]]
name = "piece"
root = "pieces"
files = ["*/README.md"]
reader = "headers"
@@PIECE_FIELDS@@
[[record_kinds]]
name = "project"
root = "projects"
files = ["*/plan.md"]
reader = "headers"
pack = true
@@PROJECT_FIELDS@@
[[record_kinds]]
name = "series"
root = "series"
files = ["*/README.md"]
reader = "headers"
@@SERIES_FIELDS@@
[[record_kinds]]
name = "channel"
root = "channels"
files = ["*.md"]
reader = "headers"
@@CHANNEL_FIELDS@@
[[record_kinds]]
name = "campaign"
root = "campaigns"
files = ["*.md"]
reader = "headers"
@@CAMPAIGN_FIELDS@@
[[record_kinds]]
name = "shipment"
root = "shipments"
files = ["*.md"]
reader = "headers"
@@SHIPMENT_FIELDS@@
[[relation_kinds]]
name = "in-series"
sources = ["piece"]
targets = ["series"]
roles = ["member"]
[[relation_kinds]]
name = "on-channel"
sources = ["piece"]
targets = ["channel"]
roles = ["planned"]
[[relation_kinds]]
name = "in-campaign"
sources = ["piece", "project"]
targets = ["campaign"]
roles = ["included"]
[[relation_kinds]]
name = "defaults-to"
sources = ["series"]
targets = ["channel"]
roles = ["default"]
@@ISSUE_RELATIONS@@
[adapters]
module = "@@MODULE@@"
@@RECORDS_LINE@@
[checks]
register = "register_checks"
[views]
register = "register_views"
'''

PIECE_FIELDS = ('fields = {Status = {type = "lifecycle", required = true, '
                'categories = {active = "active", draft = "waiting", '
                'approved = "active", posted = "done"}}, '
                'Series = {type = "ref", ref = "series", required = true, '
                'relation = "in-series", role = "member"}, '
                'Channels = {type = "ref", ref = "channel", many = true, '
                'allow_empty = true, relation = "on-channel", role = "planned"}}\n')
SERIES_FIELDS = ('fields = {Format = {type = "text", required = true}, '
                 'Length = {type = "text", required = true}, '
                 'Voice = {type = "text", required = true}, '
                 'Tone = {type = "text", required = true}, '
                 '"Default channels" = {type = "ref", ref = "channel", '
                 'many = true, allow_empty = true, '
                 'relation = "defaults-to", role = "default"}}\n')
CHANNEL_FIELDS = ('fields = {Platform = {type = "text", required = true}, '
                  'Owner = {type = "one_of", required = true, '
                  'one_of = ["Astrid", "POM"]}, '
                  'Handle = {type = "text", required = true}, '
                  '"Aspect ratio" = {type = "text", required = true}, '
                  '"Max length" = {type = "text", required = true}, '
                  '"Who may post" = {type = "text", required = true}}\n')
CAMPAIGN_FIELDS = ('fields = {Status = {type = "lifecycle", required = true, '
                   'categories = {active = "active", draft = "waiting"}}, '
                   'Dates = {type = "date-range", required = true}, '
                   'Owner = {type = "text", required = true}}\n')
PROJECT_FIELDS = ('fields = {Status = {type = "lifecycle", required = true, '
                  'categories = {active = "active", planned = "waiting", '
                  'complete = "done"}}}\n')
SHIPMENT_FIELDS = ('fields = {Status = {type = "lifecycle", required = true, '
                   'categories = {Frozen = "active", Pulled = "cancelled"}}}\n')
ISSUE_RELATIONS = ('[[relation_kinds]]\nname = "listed-in"\nsources = ["issue"]\n'
                   'targets = ["shipment"]\nroles = ["frozen"]\n'
                   '[[relation_kinds]]\nname = "raises"\nsources = ["campaign"]\n'
                   'targets = ["issue"]\nroles = ["critique", "idea"]\n')


def _config(candidate):
    text = OLD_CONFIG
    text = text.replace("@@PIECE_FIELDS@@", PIECE_FIELDS if candidate else "")
    text = text.replace("@@SERIES_FIELDS@@", SERIES_FIELDS if candidate else "")
    text = text.replace("@@CHANNEL_FIELDS@@", CHANNEL_FIELDS if candidate else "")
    text = text.replace("@@CAMPAIGN_FIELDS@@", CAMPAIGN_FIELDS if candidate else "")
    text = text.replace("@@PROJECT_FIELDS@@", PROJECT_FIELDS if candidate else "")
    text = text.replace("@@SHIPMENT_FIELDS@@", SHIPMENT_FIELDS if candidate else "")
    text = text.replace("@@ISSUE_RELATIONS@@", ISSUE_RELATIONS if candidate else "")
    text = text.replace("@@MODULE@@",
                        "local_policy.py" if candidate else "scripts/workspace.py")
    text = text.replace("@@RECORDS_LINE@@",
                        'records = "load_header_links"\n' if not candidate else
                        'tables = "declared_tables"\ngrandfather = "grandfather_boundary"\n')
    if candidate:
        text += '[issues]\nrepository = "owner/repo"\n'
    return text


def piece_readme(title, series, channels, header, rows, status="active"):
    lines = [f"# {title}", "", f"**Status:** {status}", f"**Series:** {series}",
             f"**Channels:** {channels}", "", "## Posts", "",
             "| " + " | ".join(header) + " |",
             "|" + " --- |" * len(header)]
    lines += ["| " + " | ".join(row) + " |" for row in rows]
    return "\n".join(lines) + "\n"


PKG = ["Deliverable", "Channel", "Planned", "Status", "Approved by", "Link"]
ORD = ["Channel", "Planned", "Status", "Approved by", "Link"]

WITNESS_FILES = {
    "channels/pom-x.md": "# POM on X\n\n**Platform:** X\n**Owner:** POM\n**Handle:** @pom\n**Aspect ratio:** 16:9\n**Max length:** 280\n**Who may post:** POM\n\n## Pieces\n\n<!-- block:pieces:start -->\nOld\n<!-- block:pieces:end -->\n",
    "channels/pom-instagram.md": "# POM on Instagram\n\n**Platform:** Instagram\n**Owner:** POM\n**Handle:** @pomig\n**Aspect ratio:** 4:5\n**Max length:** 2205\n**Who may post:** POM\n\n## Pieces\n\n<!-- block:pieces:start -->\nOld\n<!-- block:pieces:end -->\n",
    "series/made-with-astrid/README.md": "# Made with Astrid\n\n**Format:** package\n**Length:** 1\n**Voice:** plain\n**Tone:** warm\n**Default channels:** pom-x\n\n## Pieces\n\n<!-- block:pieces:start -->\nOld\n<!-- block:pieces:end -->\n",
    "series/astrid-explainers/README.md": "# Astrid Explainers\n\n**Format:** explainer\n**Length:** 3\n**Voice:** plain\n**Tone:** warm\n**Default channels:** pom-x\n\n## Pieces\n\n<!-- block:pieces:start -->\nOld\n<!-- block:pieces:end -->\n",
    "series/creative-journey/README.md": "# Creative Journey\n\n**Format:** journey\n**Length:** 4\n**Voice:** plain\n**Tone:** warm\n**Default channels:** pom-x\n\n## Pieces\n\n<!-- block:pieces:start -->\nOld\n<!-- block:pieces:end -->\n",
    "pieces/sample/README.md": piece_readme("Sample", "made-with-astrid", "pom-x", PKG, [
        ["creative-work", "pom-x", "2026-12-07", "approved", "POM", "—"],
        ["making-of", "pom-x", "2026-12-07", "draft", "—", "—"],
        ["combined", "pom-x", "TBD", "draft", "—", "—"]]),
    "pieces/ordinary/README.md": piece_readme("Ordinary", "astrid-explainers", "pom-x", ORD, [
        ["pom-x", "2026-12-07", "draft", "—", "—"]]),
    "pieces/creative/README.md": piece_readme("Creative", "creative-journey", "pom-x", ORD, [
        ["pom-x", "TBD", "draft", "—", "—"]]),
    "pieces/quiet/README.md": piece_readme("Quiet", "astrid-explainers", "", ORD, []),
    "pieces/paused/README.md": piece_readme("Paused", "astrid-explainers", "pom-x", ORD, [
        ["pom-x", "TBD", "draft", "—", "—"]], status="draft"),
    "campaigns/tires.md": "# Tires\n\n**Status:** active\n**Dates:** 2026-12-01..2026-12-31\n**Owner:** POM\n\n## Critiques\n\n| Issue | Note |\n| --- | --- |\n| #42 | first |\n| owner/repo#42 | qualified |\n| other/repo#42 | distinct |\n\n## Work\n\n<!-- block:work:start -->\nOld\n<!-- block:work:end -->\n",
    "campaigns/quiet.md": "# Quiet Campaign\n\n**Status:** draft\n**Dates:** 2027-01-01..2027-01-31\n**Owner:** POM\n\n## Critiques\n\n| Issue | Note |\n| --- | --- |\n\n## Work\n\n<!-- block:work:start -->\nOld\n<!-- block:work:end -->\n",
    "shipments/r1.md": "# R1\n\n**Status:** Frozen\n\n## Issues\n\n| Issue | Stamp |\n| --- | --- |\n| #7 | Frozen on 2026-01-01 |\n| #8 | Draft |\n",
    "shipments/r2.md": "# R2\n\n**Status:** Pulled\n\n## Issues\n\n| Issue | Stamp |\n| --- | --- |\n| #9 | Frozen on 2026-01-01 |\n",
    "projects/alpha/plan.md": "# Alpha\n\n**Status:** active\n",
    "projects/alpha/inputs.md": "# Alpha inputs\n\n## Owner decisions\n\n- [ ] Approve the launch.\n",
    "projects/alpha/tasks.md": "# Tasks\n\n## Milestones\n\n| Milestone | Outcome | Type | State | Due | Prerequisites | Evidence |\n| --- | --- | --- | --- | --- | --- | --- |\n| design | Design it | delivery | complete | 2026-12-01 |  |  |\n| build | Build it | delivery | active | 2026-12-05 | design |  |\n| launch | Launch it | delivery | planned | TBD | build |  |\n",
    "projects/beta/plan.md": "# Beta\n\n**Status:** planned\n",
    "projects/beta/inputs.md": "# Beta inputs\n\n## Owner decisions\n",
    "projects/beta/tasks.md": "# Tasks\n\n## Milestones\n\n| Milestone | Outcome | Type | State | Due | Prerequisites | Evidence |\n| --- | --- | --- | --- | --- | --- | --- |\n",
    "README.md": "# Witness\n\n<!-- block:now:start -->\nOld now\n<!-- block:now:end -->\n\n<!-- block:pieces:start -->\nOld\n<!-- block:pieces:end -->\n",
    "agent/start.md": "---\ndescription: Witness front door.\nskill: true\n---\n\n# Start\n\nRead the vision and the project.\n",
    "views/calendar.md": "# Posts calendar\n\nOld calendar.\n",
}

CAND_README_EXTRA = ("\n<!-- block:now-lifecycle:start -->\nOld lifecycle now\n"
                     "<!-- block:now-lifecycle:end -->\n")


OLD_PROVIDER = r'''"""Astrid Marketing workspace code for Otto v0.3.0.

Otto loads this module through `[adapters]` in otto.toml. It does three things:

1. `load_header_links` turns the upward header lines a record writes about
   itself (`**Series:**`, `**Channels:**`, `**Campaign:**` on a piece,
   `**Campaign:**` on a project, `**Default channels:**` on a series) into
   typed edges. Otto then checks that every named target exists and that the
   cardinalities in otto.toml and pipelines/ hold.
2. `register_checks` adds the local checks: the Posts table in each piece,
   the required header fields of series, channels and campaigns, and one
   record per project folder.
3. `register_views` adds the generated lists: pieces in the README, on each
   series, channel and campaign page, and the posts calendar.

Reading is read-only. Nothing here posts, contacts anyone or fetches anything.
"""
from __future__ import annotations

import os
import re
from pathlib import PurePosixPath

from otto.checks import Check
from otto.ids import LocatedError, RecordRef, SourceLocation
from otto.markdown import markdown_heading_anchors, split_table_row
from otto.records import RecordBatch, RelationshipRow, _live_lines, read_record
from otto.views import View, _block_regions

SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
NONE = {"", "—", "-", "none"}

# field -> (relation, target kind, role), per source kind.
LINK_FIELDS = {
    "piece": {
        "Series": ("in-series", "series", "member"),
        "Channels": ("on-channel", "channel", "planned"),
        "Campaign": ("in-campaign", "campaign", "included"),
    },
    "project": {
        "Campaign": ("in-campaign", "campaign", "included"),
    },
    "series": {
        "Default channels": ("defaults-to", "channel", "default"),
    },
}

# Header fields each kind must state. `TBD` is an honest value.
REQUIRED_FIELDS = {
    "piece": ("Status",),
    "series": ("Format", "Length", "Voice", "Tone", "Default channels"),
    "channel": ("Platform", "Owner", "Handle", "Aspect ratio", "Max length", "Who may post"),
    "campaign": ("Status", "Dates", "Owner"),
}
CHANNEL_OWNERS = ("Astrid", "POM")

POSTS_HEADER = ["Channel", "Planned", "Status", "Approved by", "Link"]
PACKAGE_POSTS_HEADER = ["Deliverable", *POSTS_HEADER]
DELIVERABLE_LABELS = {"creative-work": "Creative work", "making-of": "Making-of",
                      "combined": "Creative work + making-of"}
POST_STATUSES = ("draft", "approved", "posted")
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
URL = re.compile(r"https?://\S+|\[[^\]]+\]\(https?://[^)\s]+\)")


# ---------------------------------------------------------------- reading


def _kind(workspace, name):
    return next(kind for kind in workspace.record_kinds if kind.name == name)


def _records(workspace, name):
    kind = _kind(workspace, name)
    return sorted((record for path in workspace.sources[name]
                   for record in read_record(workspace, kind, path).records),
                  key=lambda record: record.ref.id)


def _text(workspace, path):
    return (workspace.root / path).read_text(encoding="utf-8")


def _header(text, title_line):
    """Yield (line number, live line) from the title to the first H2."""
    live = _live_lines(text)
    for index in range(title_line, len(live)):
        if any(level == 2 for level, _, _ in markdown_heading_anchors(live[index])):
            return
        yield index + 1, live[index]


def _header_values(workspace, record, fields):
    """Return {field: (line, [slugs])} for the named header fields."""
    found = {}
    pattern = re.compile(r" {0,3}\*\*(" + "|".join(map(re.escape, fields)) + r"):\*\*[ \t]*(.*?)\s*")
    for line, value in _header(_text(workspace, record.source.path), record.source.line):
        match = pattern.fullmatch(value)
        if not match:
            continue
        where = SourceLocation(record.source.path, line)
        field, raw = match[1], match[2]
        if field in found:
            raise LocatedError(where, f"duplicate **{field}:** line")
        slugs = [] if raw.strip().lower() in NONE else [part.strip() for part in raw.split(",")]
        for slug in slugs:
            if not SLUG.fullmatch(slug):
                raise LocatedError(where, f"**{field}:** expects comma-separated lowercase IDs "
                                          f"(or —), got {slug!r}")
        if len(set(slugs)) != len(slugs):
            raise LocatedError(where, f"**{field}:** names the same ID twice")
        found[field] = (line, slugs)
    return found


def load_header_links(workspace):
    """Adapter records export: edges only; generic readers own the records."""
    rows = []
    for kind, fields in LINK_FIELDS.items():
        for record in _records(workspace, kind):
            for field, (line, slugs) in _header_values(workspace, record, fields).items():
                relation, target, role = fields[field]
                rows.extend(RelationshipRow(record.ref, relation, RecordRef(target, slug), role,
                                            record.source.path, line) for slug in slugs)
    return RecordBatch((), tuple(rows))


def _posts(workspace, record):
    """Parse a piece's Posts table: [(line, {column: value})]."""
    path = record.source.path
    text = _text(workspace, path)
    live = _live_lines(text)
    h2 = [(index, title) for index, value in enumerate(live)
          for level, title, _ in markdown_heading_anchors(value) if level == 2]
    sections = [index for index, title in h2 if title == "Posts"]
    if len(sections) != 1:
        raise LocatedError(SourceLocation(path, record.source.line),
                           "a piece needs exactly one '## Posts' section with the posts table")
    start = sections[0]
    stop = next((index for index, _ in h2 if index > start), len(live))
    table = [(index + 1, live[index].strip()) for index in range(start + 1, stop)
             if live[index].strip().startswith("|")]
    series = _header_values(workspace, record, ("Series",)).get("Series", (0, []))[1]
    header = PACKAGE_POSTS_HEADER if "made-with-astrid" in series else POSTS_HEADER
    if not table or split_table_row(table[0][1]) != header:
        raise LocatedError(SourceLocation(path, table[0][0] if table else start + 1),
                           "Posts table header must be | " + " | ".join(header) + " |")
    rows = []
    for line, value in table[2:]:
        cells = split_table_row(value)
        if len(cells) != len(header):
            raise LocatedError(SourceLocation(path, line),
                               f"Posts row needs {len(header)} cells")
        post = dict(zip(header, cells))
        if "Deliverable" in post and post["Deliverable"] not in DELIVERABLE_LABELS:
            raise LocatedError(SourceLocation(path, line),
                               "Deliverable must be creative-work, making-of or combined")
        rows.append((line, post))
    return rows


def _empty(value):
    return value.strip().lower() in NONE


# ---------------------------------------------------------------- checks


def _located(error):
    return f"{error.source.path}:{error.source.line}: {error.message}"


def _posts_errors(workspace):
    errors = []
    for record in _records(workspace, "piece"):
        try:
            channels = _header_values(workspace, record, ("Channels",)).get("Channels", (0, []))[1]
            rows = _posts(workspace, record)
        except LocatedError as exc:
            errors.append(_located(exc))
            continue
        for line, post in rows:
            where = f"{record.source.path}:{line}:"
            status = post["Status"]
            if post["Channel"] not in channels:
                errors.append(f"{where} post channel {post['Channel']!r} is not listed in this piece's **Channels:**")
            if not (DATE.fullmatch(post["Planned"]) or post["Planned"] == "TBD"):
                errors.append(f"{where} Planned must be YYYY-MM-DD or TBD")
            if status not in POST_STATUSES:
                errors.append(f"{where} post status {status!r} must be one of {', '.join(POST_STATUSES)}")
            elif status == "draft" and not _empty(post["Approved by"]):
                errors.append(f"{where} a draft post has no approval; write — in Approved by")
            elif status != "draft" and (_empty(post["Approved by"]) or post["Approved by"] == "TBD"):
                errors.append(f"{where} an {status} post must name who approved this exact post")
            if status == "posted" and not URL.fullmatch(post["Link"]):
                errors.append(f"{where} a posted post must link to the public post")
    return errors


def _field_errors(workspace):
    errors = []
    for kind, required in REQUIRED_FIELDS.items():
        for record in _records(workspace, kind):
            where = f"{record.source.path}:{record.source.line}:"
            for field in required:
                if not record.fields.get(field, "").strip():
                    errors.append(f"{where} {kind} {record.ref.id} needs a **{field}:** header line (TBD is fine)")
            owner = record.fields.get("Owner")
            if kind == "channel" and owner is not None and owner not in CHANNEL_OWNERS:
                location = record.field_locations["Owner"]
                errors.append(f"{location.path}:{location.line}: channel Owner must be one of "
                              f"{', '.join(CHANNEL_OWNERS)}")
    return errors


def _folder_errors(workspace):
    pieces = {PurePosixPath(path).parent for path in workspace.sources["piece"]}
    packs = {PurePosixPath(path).parent for path in workspace.sources["project"]}
    return [f"{folder}/plan.md:1: a project folder holds a piece (README.md) or a pack "
            f"(plan.md), not both" for folder in sorted(pieces & packs)]


def register_checks(workspace):
    return (
        Check("marketing-posts", "always",
              "Check each piece's Posts table: channels it names, dates, status and approval",
              lambda context: _posts_errors(workspace)),
        Check("marketing-fields", "always",
              "Check required header lines on pieces, series, channels and campaigns",
              lambda context: _field_errors(workspace)),
        Check("marketing-project-folders", "always",
              "Check that each project folder is either a piece or a pack",
              lambda context: _folder_errors(workspace)),
    )


# ---------------------------------------------------------------- views


def _cell(value):
    return value.replace("|", "&#124;")


def _link(title, source, target):
    rel = os.path.relpath(source, PurePosixPath(target).parent.as_posix() or ".")
    return f"[{_cell(title)}]({PurePosixPath(rel).as_posix()})"


def _graph(workspace):
    """Pieces and projects with their upward links, from the authored lines."""
    links = {}
    for row in load_header_links(workspace).relationships:
        links.setdefault((row.source, row.kind), []).append(row.target.id)
    work = _records(workspace, "piece") + _records(workspace, "project")
    return work, links


def _names(ids):
    return ", ".join(ids) if ids else "—"


def _post_label(title, post):
    label = DELIVERABLE_LABELS.get(post.get("Deliverable"))
    return f"{title} — {label}" if label else title


def _post_summary(post):
    return _post_label(f"{post['Planned']} {post['Status']}", post)


def _replace_block(root, target, name, body):
    text = (root / target).read_text(encoding="utf-8")
    regions = _block_regions(text, target)
    if ("block", name) not in regions:
        raise ValueError(f"{target} must contain one <!-- block:{name}:start --> and one "
                         f"<!-- block:{name}:end --> line; restore them")
    _, start, end, _ = regions[("block", name)]
    return text[:start] + "\n" + body.rstrip("\n") + "\n" + text[end:]


def _table(header, rows, empty):
    if not rows:
        return empty
    lines = ["| " + " | ".join(header) + " |", "|" + " --- |" * len(header)]
    lines += ["| " + " | ".join(row) + " |" for row in rows]
    return "\n".join(lines)


def register_views(workspace):
    sources = ("projects/*/README.md", "projects/*/plan.md", "series/*/README.md",
               "channels/*.md", "campaigns/*.md")

    def readme(root):
        work, links = _graph(workspace)
        rows = [[_link(r.title, r.source.path, "README.md"), r.status or "—",
                 _names(links.get((r.ref, "in-series"), [])),
                 _names(links.get((r.ref, "on-channel"), [])),
                 _names(links.get((r.ref, "in-campaign"), []))]
                for r in work if r.ref.kind == "piece"]
        return _replace_block(root, "README.md", "pieces", _table(
            ["Piece", "Status", "Series", "Channels", "Campaign"], rows, "No pieces yet."))

    def series_page(record):
        def render(root):
            work, links = _graph(workspace)
            rows = [[_link(r.title, r.source.path, record.source.path), r.status or "—",
                     _names(links.get((r.ref, "on-channel"), [])),
                     _names(links.get((r.ref, "in-campaign"), []))]
                    for r in work if record.ref.id in links.get((r.ref, "in-series"), [])]
            return _replace_block(root, record.source.path, "pieces", _table(
                ["Piece", "Status", "Channels", "Campaign"], rows, "No pieces name this series yet."))
        return render

    def channel_page(record):
        def render(root):
            work, links = _graph(workspace)
            rows = []
            for r in work:
                if record.ref.id not in links.get((r.ref, "on-channel"), []):
                    continue
                posts = [_post_summary(post) for _, post in _posts(workspace, r)
                         if post["Channel"] == record.ref.id]
                rows.append([_link(r.title, r.source.path, record.source.path), r.status or "—",
                             _names(links.get((r.ref, "in-series"), [])),
                             "; ".join(posts) or "none planned"])
            return _replace_block(root, record.source.path, "pieces", _table(
                ["Piece", "Status", "Series", "Posts here"], rows, "No pieces name this channel yet."))
        return render

    def campaign_page(record):
        def render(root):
            work, links = _graph(workspace)
            rows = [[_link(r.title, r.source.path, record.source.path), r.ref.kind, r.status or "—"]
                    for r in work if record.ref.id in links.get((r.ref, "in-campaign"), [])]
            return _replace_block(root, record.source.path, "work", _table(
                ["Work", "Kind", "Status"], rows, "No piece or project names this campaign yet."))
        return render

    def calendar(root):
        target = "views/calendar.md"
        rows = []
        for record in _records(workspace, "piece"):
            for _, post in _posts(workspace, record):
                rows.append(((post["Planned"] == "TBD", post["Planned"], post["Channel"], record.ref.id),
                             [post["Planned"], post["Channel"],
                              _link(_post_label(record.title, post), record.source.path, target),
                              post["Status"], post["Approved by"] or "—", post["Link"] or "—"]))
        rows.sort(key=lambda item: item[0])
        return "\n".join([
            "# Posts calendar",
            "",
            "Every row of every piece's Posts table, across all channels, by planned date "
            "(TBD last). Edit the piece's README, then run `otto views generate`. "
            "A row here is a plan, not permission to post: each post needs the owner's "
            "approval of that exact post first.",
            "",
            _table(["Planned", "Channel", "Piece", "Status", "Approved by", "Link"],
                   [row for _, row in rows], "No posts planned yet."),
            "",
        ])

    views = [View("pieces", sources, "README.md", readme, region="block:pieces"),
             View("calendar", ("projects/*/README.md",), "views/calendar.md", calendar)]
    for kind, render, block in (("series", series_page, "pieces"), ("channel", channel_page, "pieces"),
                                ("campaign", campaign_page, "work")):
        for record in _records(workspace, kind):
            views.append(View(f"{kind}-{record.ref.id}", sources, record.source.path,
                              render(record), region=f"block:{block}"))
    return tuple(views), []
'''

CAND_MODULE = r'''
import re
from otto.checks import Check, DeclaredTable, RowRelation, GrandfatherBoundary
from otto.config import FieldBinding
from otto.ids import RecordRef
from otto.records import load_records
from otto.tables import select_table
from otto.views import View, list_view, backlinks_view
from otto.packs.delivery.milestones import MilestoneTable, milestone_view

NONE = {"", "—", "-", "none"}
URL = re.compile(r"https?://\S+|\[[^\]]+\]\(https?://[^)]+\)")
LABELS = {"creative-work": "Creative work", "making-of": "Making-of", "combined": "Creative work + making-of"}

def ledger_frozen(owner, row):
    return row.cells.get("Stamp", "").startswith("Frozen on ")

STATUS = FieldBinding("Status", type="lifecycle", categories={"draft": "waiting", "approved": "active", "posted": "done"})

def _posts_columns(package):
    cols = []
    if package:
        cols.append(FieldBinding("Deliverable", type="one_of", required=True, one_of=("creative-work", "making-of", "combined")))
    cols += [
        FieldBinding("Channel", type="ref", required=True, ref="channel"),
        FieldBinding("Planned", type="date", required=True, date_role="happens"),
        STATUS,
        FieldBinding("Approved by", allow_empty=True),
        FieldBinding("Link", allow_empty=True),
    ]
    return tuple(cols)

def _posts_table(package, series_values):
    header = (("Deliverable",) if package else ()) + ("Channel", "Planned", "Status", "Approved by", "Link")
    return tuple(DeclaredTable(name="posts", header=header, owner_kind="piece", heading="Posts",
        key_column=None, columns=_posts_columns(package),
        relations=(RowRelation("Channel", "on-channel", "planned"),),
        unset="TBD", owner_when=(("Series", s),)) for s in series_values)

POSTS = _posts_table(True, ("made-with-astrid",)) + _posts_table(False, ("astrid-explainers", "creative-journey"))

CRITIQUES = DeclaredTable(name="critiques", header=("Issue", "Note"), owner_kind="campaign", heading="Critiques",
    columns=(FieldBinding("Issue", type="ref", required=True, ref="issue"), FieldBinding("Note", allow_empty=True)),
    relations=(RowRelation("Issue", "raises", "critique"),))

LEDGER = DeclaredTable(name="ledger", header=("Issue", "Stamp"), owner_kind="shipment", heading="Issues",
    columns=(FieldBinding("Issue", type="ref", required=True, ref="issue"), FieldBinding("Stamp", required=True)),
    relations=(RowRelation("Issue", "listed-in", "frozen", direction="in"),),
    owner_emit_states=("Frozen",), gate="local:ledger_frozen")

TABLES = POSTS + (CRITIQUES, LEDGER)

def declared_tables(workspace):
    """Production [adapters] tables export: the declared tables."""
    return TABLES

def grandfather_boundary(workspace):
    """Production [adapters] grandfather export: exact-byte inventory."""
    import json
    from pathlib import Path
    path = Path(workspace.root) / "grandfathering.json"
    inventory = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    return GrandfatherBoundary(workspace.root, inventory)

MILESTONES = MilestoneTable(name="milestones", owner_kind="project",
    header=("Milestone", "Outcome", "Type", "State", "Due", "Prerequisites", "Evidence"),
    categories={"planned": "waiting", "active": "active", "complete": "done"},
    types=("delivery",), unset="TBD", document="tasks.md", heading="Milestones")

def _empty(v): return v.strip().lower() in NONE

def exact_approval(workspace):
    """Named local policy: listed channel, approval and public-link rules."""
    errors = []
    batch = load_records(workspace)
    tables = {t.header: t for t in POSTS}
    for record in batch.records:
        if record.ref.kind != "piece" or _exempt(workspace, record): continue
        table = next((t for t in POSTS if t.applies_to(record)), None)
        if table is None: continue
        text = (workspace.root / record.source.path).read_text(encoding="utf-8")
        try:
            located = select_table(text, owner=record, table="posts", header=table.header, heading="Posts")
        except Exception:
            continue
        listed = {r.target.id for r in batch.relationships if r.source == record.ref and r.kind == "on-channel"}
        # Header Channels occurrence is authoritative for listing.
        listed = set()
        raw = record.fields.get("Channels", "")
        if raw.strip().lower() not in NONE:
            listed = {p.strip() for p in raw.split(",") if p.strip()}
        for row in located.rows:
            post = row.cells; where = f"{row.source.path}:{row.source.line}:"
            if post.get("Channel", "") not in listed:
                errors.append(f"{where} post channel {post.get('Channel')!r} is not listed in this piece's **Channels:**")
            status = post.get("Status", "")
            if status == "draft" and not _empty(post.get("Approved by", "")):
                errors.append(f"{where} a draft post has no approval; write — in Approved by")
            elif status in ("approved", "posted") and (_empty(post.get("Approved by", "")) or post.get("Approved by") == "TBD"):
                errors.append(f"{where} an {status} post must name who approved this exact post")
            if status == "posted" and not URL.fullmatch(post.get("Link", "")):
                errors.append(f"{where} a posted post must link to the public post")
    return errors

def _inventory(workspace):
    import json
    from pathlib import Path
    path = Path(workspace.root) / "grandfathering.json"
    if not path.is_file(): return None
    return {k: v for k, v in json.loads(path.read_text(encoding="utf-8")).items()}

def _exempt(workspace, record):
    import hashlib
    from pathlib import Path
    inventory = _inventory(workspace)
    if not inventory: return False
    digest = inventory.get(record.source.path)
    if digest is None: return False
    data = (Path(workspace.root) / record.source.path).read_bytes()
    return hashlib.sha256(data).hexdigest() == digest

def register_checks(workspace):
    # Declared tables are checked by the production declared-tables
    # check driven by the [adapters] tables/grandfather exports above;
    # this registry carries only the named local policy.
    def local_policy(context):
        return exact_approval(workspace)
    return (
        Check("ds8-exact-approval", "always", "Check named exact-approval policy", local_policy),
    )

def _cell(v): return v.replace("|", "&#124;")
def _link(title, source, target):
    import os
    from pathlib import PurePosixPath
    rel = os.path.relpath(source, PurePosixPath(target).parent.as_posix() or ".")
    return f"[{_cell(title)}]({PurePosixPath(rel).as_posix()})"
def _names(ids): return ", ".join(ids) if ids else "—"
def _replace_block(root, target, name, body):
    from otto.views import block_regions
    text = (root / target).read_text(encoding="utf-8")
    regions = block_regions(text, target)
    _, start, end, _ = regions[("block", name)]
    return text[:start] + "\n" + body.rstrip("\n") + "\n" + text[end:]
def _table(header, rows, empty):
    if not rows: return empty
    lines = ["| " + " | ".join(header) + " |", "|" + " --- |" * len(header)]
    lines += ["| " + " | ".join(r) + " |" for r in rows]
    return "\n".join(lines)

def _accepted_posts(workspace):
    """Production batch's accepted located Posts rows (canonical objects).

    Only rows the production declared validation accepted appear in
    ``accepted_rows``; structural and typed validation (required
    Channel, impossible dates, unknown deliverables, undeclared
    states) has already excluded every invalid row there. Projections
    consume these objects directly and add no second validation.
    """
    batch = load_records(workspace)
    by_ref = {record.ref: record for record in batch.records}
    rows = [(by_ref.get(row.owner), row)
            for table, row in (batch.accepted_rows or ())
            if table.name == "posts"]
    return batch, rows

def register_views(workspace):
    sources = ("projects/*/README.md", "projects/*/plan.md", "series/*/README.md", "channels/*.md", "campaigns/*.md")
    def graph_links(batch):
        # Header edges and validated row emissions may name the same
        # target; the historical link lists name each target once, in
        # first-seen order.
        links = {}
        for r in batch.relationships:
            values = links.setdefault((r.source, r.kind), [])
            if r.target.id not in values: values.append(r.target.id)
        return links
    def readme(root):
        batch = load_records(workspace); links = graph_links(batch)
        work = sorted([r for r in batch.records if r.ref.kind in ("piece", "project")], key=lambda r: (r.ref.kind, r.ref.id))
        # old ordering: pieces sorted by id within _records(piece); projects appended, readme filters pieces
        pieces = sorted([r for r in batch.records if r.ref.kind == "piece"], key=lambda r: r.ref.id)
        rows = [[_link(r.title, r.source.path, "README.md"), r.fields.get("Status", "") or "—", _names(links.get((r.ref, "in-series"), [])), _names(links.get((r.ref, "on-channel"), [])), _names(links.get((r.ref, "in-campaign"), []))] for r in pieces]
        return _replace_block(root, "README.md", "pieces", _table(["Piece", "Status", "Series", "Channels", "Campaign"], rows, "No pieces yet."))
    def series_page(record):
        def render(root):
            batch = load_records(workspace); links = graph_links(batch)
            work = sorted([r for r in batch.records if r.ref.kind == "piece"], key=lambda r: r.ref.id) + sorted([r for r in batch.records if r.ref.kind == "project"], key=lambda r: r.ref.id)
            rows = [[_link(r.title, r.source.path, record.source.path), r.fields.get("Status", "") or "—", _names(links.get((r.ref, "on-channel"), [])), _names(links.get((r.ref, "in-campaign"), []))] for r in work if record.ref.id in links.get((r.ref, "in-series"), [])]
            return _replace_block(root, record.source.path, "pieces", _table(["Piece", "Status", "Channels", "Campaign"], rows, "No pieces name this series yet."))
        return render
    def campaign_page(record):
        def render(root):
            batch = load_records(workspace); links = graph_links(batch)
            work = sorted([r for r in batch.records if r.ref.kind == "piece"], key=lambda r: r.ref.id) + sorted([r for r in batch.records if r.ref.kind == "project"], key=lambda r: r.ref.id)
            rows = [[_link(r.title, r.source.path, record.source.path), r.ref.kind, r.fields.get("Status", "") or "—"] for r in work if record.ref.id in links.get((r.ref, "in-campaign"), [])]
            return _replace_block(root, record.source.path, "work", _table(["Work", "Kind", "Status"], rows, "No piece or project names this campaign yet."))
        return render
    def channel_page(record):
        def render(root):
            batch, accepted = _accepted_posts(workspace); links = graph_links(batch)
            rows = []
            for r in sorted([x for x in batch.records if x.ref.kind in ("piece", "project")], key=lambda x: x.ref.id):
                if record.ref.id not in links.get((r.ref, "on-channel"), []): continue
                posts = []
                for owner, row in accepted:
                    if owner is None or owner.ref != r.ref: continue
                    p = row.cells
                    if p.get("Channel") != record.ref.id: continue
                    label = LABELS.get(p.get("Deliverable"))
                    summary = f"{p['Planned']} {p['Status']}"
                    posts.append(f"{summary} — {label}" if label else summary)
                rows.append([_link(r.title, r.source.path, record.source.path), r.fields.get("Status", "") or "—", _names(links.get((r.ref, "in-series"), [])), "; ".join(posts) or "none planned"])
            return _replace_block(root, record.source.path, "pieces", _table(["Piece", "Status", "Series", "Posts here"], rows, "No pieces name this channel yet."))
        return render
    def calendar(root):
        _batch, accepted = _accepted_posts(workspace)
        rows = []
        for record, row in accepted:
            if record is None: continue
            post = row.cells
            label = LABELS.get(post.get("Deliverable"))
            title = f"{record.title} — {label}" if label else record.title
            rows.append(((post["Planned"] == "TBD", post["Planned"], post["Channel"], record.ref.id), [post["Planned"], post["Channel"], _link(title, record.source.path, "views/calendar.md"), post["Status"], post["Approved by"] or "—", post["Link"] or "—"]))
        rows.sort(key=lambda i: i[0])
        return "\n".join(["# Posts calendar", "", "Every row of every piece's Posts table, across all channels, by planned date (TBD last). Edit the piece's README, then run `otto views generate`. A row here is a plan, not permission to post: each post needs the owner's approval of that exact post first.", "", _table(["Planned", "Channel", "Piece", "Status", "Approved by", "Link"], [r for _, r in rows], "No posts planned yet."), ""])
    def _backlink_rows():
        from otto.views import RowReference
        # Canonical accepted located rows from the production batch
        # captured at registration (the DS-8a pattern); grouped
        # backlinks then admit only those canonical objects.
        batch = load_records(workspace)
        rows = tuple(row for table, row in (batch.accepted_rows or ())
                     if table.name == "posts")
        refs = (RowReference("Channel", "channel", relation="on-channel", role="planned"),)
        return backlinks_view(workspace, "channel-pom-x-backlinks", "backlinks-pom-x.md",
                              RecordRef("channel", "pom-x"), rows=rows,
                              row_references=refs)
    views = [View("pieces", sources, "README.md", readme, region="block:pieces"),
             View("calendar", ("projects/*/README.md",), "views/calendar.md", calendar),
             # Frozen as-of in the past: due/overdue flags differ from
             # any wall clock at run time (December 2026), so a renderer
             # reading the clock instead of as_of fails this fixture.
             milestone_view(workspace, "milestones", "views/milestones.md", (MILESTONES,), as_of="2020-06-01"),
             list_view(workspace, "pieces-list", "pieces-list.md", "piece", columns=("Series",)),
             _backlink_rows()]
    batch = load_records(workspace)
    for record in sorted([r for r in batch.records if r.ref.kind == "channel"], key=lambda r: r.ref.id):
        views.append(View(f"channel-{record.ref.id}", sources, record.source.path, channel_page(record), region="block:pieces"))
    for record in sorted([r for r in batch.records if r.ref.kind == "series"], key=lambda r: r.ref.id):
        views.append(View(f"series-{record.ref.id}", sources, record.source.path, series_page(record), region="block:pieces"))
    for record in sorted([r for r in batch.records if r.ref.kind == "campaign"], key=lambda r: r.ref.id):
        views.append(View(f"campaign-{record.ref.id}", sources, record.source.path, campaign_page(record), region="block:work"))
    return tuple(views), []
'''

def write_witness(root, candidate, candidate_head=None):
    root.mkdir(parents=True, exist_ok=True)
    for rel, text in WITNESS_FILES.items():
        p = root / rel; p.parent.mkdir(parents=True, exist_ok=True); p.write_text(text, encoding="utf-8")
    if candidate:
        (root / "README.md").write_text(WITNESS_FILES["README.md"] + CAND_README_EXTRA, encoding="utf-8")
        config = _config(True)
        if candidate_head and candidate_head != "unavailable":
            # The candidate declaration must not remain the stale old
            # 0.3.0 pin: it names the exact candidate head and tag.
            config = config.replace(
                'commit = "2c444949cf8a691431345c2199ca7df08ca8b65c"',
                f'commit = "{candidate_head}"')
            config = config.replace('tag = "v0.3.0"',
                                    f'tag = "v{__version__}"')
        (root / "otto.toml").write_text(config, encoding="utf-8")
        (root / "local_policy.py").write_text(CAND_MODULE, encoding="utf-8")
    else:
        (root / "otto.toml").write_text(_config(False), encoding="utf-8")
        (root / "scripts").mkdir(parents=True, exist_ok=True)
        (root / "scripts" / "workspace.py").write_text(OLD_PROVIDER, encoding="utf-8")
        (root / "scripts" / "__init__.py").write_text("", encoding="utf-8")
