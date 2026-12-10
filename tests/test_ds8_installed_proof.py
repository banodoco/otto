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
Set DS8_OLD_HEAD to select a different exact old source commit; the
default is the Marketing witness pin (Otto v0.3.0).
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

from otto import __version__

SOURCE = Path(__file__).resolve().parents[1]
OLD_HEAD = os.environ.get(
    "DS8_OLD_HEAD", "2c444949cf8a691431345c2199ca7df08ca8b65c")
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
PROBE = """
import json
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
      "path": r.source_path, "line": r.source_line}
     for r in batch.relationships),
    key=lambda r: (r["source"], r["kind"], r["target"], r["role"],
                   r["path"], r["line"]))
print(json.dumps({"records": records, "edges": edges}, sort_keys=True))
"""


class Ds8InstalledProof(unittest.TestCase):
    """Build exact wheels once; each test method uses fresh copies."""

    @classmethod
    def setUpClass(cls):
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
        cls.env = env
        venv_dir = cls.scratch / "venv"
        venv.EnvBuilder(with_pip=True).create(venv_dir)
        scripts = venv_dir / ("Scripts" if os.name == "nt" else "bin")
        cls.python = scripts / ("python.exe" if os.name == "nt" else "python")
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
        cls._run(cls.python, "-m", "pip", "wheel", "--no-deps",
                 "--wheel-dir", cls.wheelhouse, source)
        wheels = list(cls.wheelhouse.glob(f"banodoco_otto-{version}-*.whl"))
        assert len(wheels) == 1, wheels
        sha = hashlib.sha256(wheels[0].read_bytes()).hexdigest()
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
        return result

    def _prepare(self, root):
        """Generate views and skills, then require a passing check."""
        self._front(root, "views", "generate")
        self._front(root, "skills", "build")
        self._check(root, expect_pass=True)

    def _fresh(self, name, candidate):
        root = self.scratch / f"witness-{name}"
        shutil.rmtree(root, ignore_errors=True)
        write_witness(root, candidate)
        return root

    def _probe(self, root):
        out = self._run(self.python, "-I", "-c", PROBE, cwd=root).stdout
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
        return {name: data for name, data in snapshot(root).items()
                if not name.startswith(".generated/")}

    # ------------------------------------------------------------ tests
    def test_unplanted_parity_root_and_nested(self):
        self._install(self.old_pin, self.old_version)
        old_root = self._fresh("parity-old", candidate=False)
        self._prepare(old_root)
        baseline_probe = self._probe(old_root)
        # Nested invocation: cwd inside the workspace, --root its parent.
        self._check(old_root, expect_pass=True, cwd=old_root / "pieces")
        self._install(self.new_pin, __version__)
        cand_root = self._fresh("parity-cand", candidate=True)
        self._prepare(cand_root)
        # Old provider verifiably disabled on the candidate: the module is
        # gone and the candidate config never names it.
        self.assertFalse((cand_root / "scripts/workspace.py").exists())
        self.assertNotIn("scripts/workspace",
                         (cand_root / "otto.toml").read_text(encoding="utf-8"))
        for rel in ("views/calendar.md", "channels/pom-x.md",
                    "channels/pom-instagram.md"):
            self.assertEqual((old_root / rel).read_bytes(),
                             (cand_root / rel).read_bytes(), rel)
        for name in ("pieces", "now"):
            self.assertEqual(
                self._block((old_root / "README.md").read_text(encoding="utf-8"), name),
                self._block((cand_root / "README.md").read_text(encoding="utf-8"), name),
                name)
        self.assertEqual(baseline_probe, self._probe(cand_root))
        self._check(cand_root, expect_pass=True, cwd=cand_root / "pieces")
        self._check(cand_root, expect_pass=True, cwd=self.scratch)

    def test_six_marketing_assertions(self):
        # Original Marketing test_made_with_astrid_posts.py semantics,
        # re-asserted through the ordinary front doors on both wheels.
        # Phase by installed pin: old cases run under the old wheel only.
        views_text = {}
        self._install(self.old_pin, self.old_version)
        old_root = self._fresh("six-old", candidate=False)
        self._prepare(old_root)
        views_text["old"] = (
            (old_root / "views/calendar.md").read_text(encoding="utf-8"),
            (old_root / "channels/pom-x.md").read_text(encoding="utf-8"))
        old_cases = self._six_cases(old_root, "witness-posts")
        self._install(self.new_pin, __version__)
        cand_root = self._fresh("six-cand", candidate=True)
        self._prepare(cand_root)
        views_text["cand"] = (
            (cand_root / "views/calendar.md").read_text(encoding="utf-8"),
            (cand_root / "channels/pom-x.md").read_text(encoding="utf-8"))
        cand_cases = self._six_cases(cand_root, "ds8-exact-approval")
        # 1. Separate deliverables remain distinct (valid package rows).
        # 4. Ordinary posts and views unchanged.
        for side in ("old", "cand"):
            calendar, channel = views_text[side]
            for label in ("Creative work", "Making-of", "Creative work + making-of"):
                self.assertIn(label, calendar)
            self.assertIn("2026-12-07 approved — Creative work", channel)
            self.assertIn("| 2026-12-07 | pom-x | [Ordinary]", calendar)
        for name in ("unknown-deliverable", "approval-multirow",
                     "creative-package-header", "unlisted-channel"):
            self.assertEqual(old_cases[name], cand_cases[name], name)
        self.assertEqual(old_cases["approval-multirow"],
                         [("pieces/sample/README.md", 11),
                          ("pieces/sample/README.md", 13)])
        self.assertEqual(old_cases["unknown-deliverable"],
                         [("pieces/sample/README.md", 11)])
        self.assertEqual(old_cases["creative-package-header"],
                         [("pieces/creative/README.md", 9)])
        self.assertEqual(old_cases["unlisted-channel"],
                         [("pieces/sample/README.md", 11)])

    def _six_cases(self, root, posts_check):
        cases = {}

        def run(name):
            result = self._check(root, expect_pass=False)
            cases[name] = self._located(result, posts_check)
            if not cases[name]:  # declared-table id on the candidate
                cases[name] = self._located(result, "ds8-declared-tables")

        original = (root / "pieces/sample/README.md").read_bytes()
        self._edit(root, "pieces/sample/README.md", "| creative-work |", "| unknown |")
        run("unknown-deliverable")
        (root / "pieces/sample/README.md").write_bytes(original)
        # Missing package column: ordinary header under made-with-astrid.
        (root / "pieces/sample/README.md").write_text(
            piece_readme("Sample", "made-with-astrid", "pom-x", ORD, []),
            encoding="utf-8")
        result = self._check(root, expect_pass=False)
        header_case = (self._located(result, posts_check)
                       or self._located(result, "ds8-declared-tables"))
        self.assertEqual(header_case, [("pieces/sample/README.md", 9)])
        (root / "pieces/sample/README.md").write_bytes(original)
        # Multi-row approval/link errors: exactly the two bad rows refuse.
        self._edit(root, "pieces/sample/README.md",
                   "| creative-work | pom-x | 2026-12-07 | approved | POM | — |",
                   "| creative-work | pom-x | 2026-12-07 | approved | — | — |")
        self._edit(root, "pieces/sample/README.md",
                   "| combined | pom-x | TBD | draft | — | — |",
                   "| combined | pom-x | TBD | posted | POM | — |")
        run("approval-multirow")
        (root / "pieces/sample/README.md").write_bytes(original)
        # Creative Journey with the package header refuses (wrong layout).
        creative = root / "pieces/creative/README.md"
        creative_original = creative.read_bytes()
        creative.write_text(piece_readme("Creative", "creative-journey", "pom-x", PKG, []),
                            encoding="utf-8")
        run("creative-package-header")
        creative.write_bytes(creative_original)
        # Existing channel check: pom-instagram exists but is unlisted.
        self._edit(root, "pieces/sample/README.md",
                   "| creative-work | pom-x |", "| creative-work | pom-instagram |")
        run("unlisted-channel")
        (root / "pieces/sample/README.md").write_bytes(original)
        return cases

    def test_layout_field_ref_parity_and_tightenings(self):
        parity = [
            # (case, old primary location, candidate primary location)
            ("wrong-header-table", ("pieces/ordinary/README.md", 13),
             ("pieces/ordinary/README.md", 13)),
            ("duplicate-header", ("pieces/ordinary/README.md", 13),
             ("pieces/ordinary/README.md", 13)),
            ("blank-channel", ("pieces/ordinary/README.md", 11),
             ("pieces/ordinary/README.md", 11)),
            ("emdash-channel", ("pieces/ordinary/README.md", 11),
             ("pieces/ordinary/README.md", 11)),
            ("unknown-channel", ("pieces/ordinary/README.md", 11),
             ("pieces/ordinary/README.md", 11)),
            ("unknown-status", ("pieces/ordinary/README.md", 11),
             ("pieces/ordinary/README.md", 11)),
            ("bad-planned", ("pieces/ordinary/README.md", 11),
             ("pieces/ordinary/README.md", 11)),
            ("duplicate-series", ("pieces/sample/README.md", 5),
             ("pieces/sample/README.md", 5)),
        ]
        tightenings = [
            # (case, old location, candidate location) — deliberate
            # old-accept/new-refuse or relocated refusals, never parity.
            ("missing-series", ("pieces/sample/README.md", 8),
             ("pieces/sample/README.md", 1)),
            ("indented-series", ("pieces/sample/README.md", 9),
             ("pieces/sample/README.md", 4)),
            ("misspelt-series", ("pieces/sample/README.md", 9),
             ("pieces/sample/README.md", 4)),
        ]
        # One venv, two installs: finish every old-side case (including
        # its skills/views preparation) before installing the candidate.
        expected = {name: (old_loc, cand_loc) for name, old_loc, cand_loc
                    in parity + tightenings}
        observed = {}
        self._install(self.old_pin, self.old_version)
        old_root = self._fresh("layout-old", candidate=False)
        self._prepare(old_root)
        for name in expected:
            saved = self._plant(old_root, name)
            result = self._check(old_root, expect_pass=False)
            found = (self._located(result, "witness-posts")
                     or self._located(result, "relationship-validity"))
            self.assertIn(expected[name][0], found, (name, "old", found))
            observed[name] = (expected[name][0], None)
            self._restore(old_root, saved)
        saved = self._plant(old_root, "impossible-date")
        self._front(old_root, "views", "generate")
        self._check(old_root, expect_pass=True)  # old accepts the content
        self._restore(old_root, saved)
        self._prepare(old_root)
        self._install(self.new_pin, __version__)
        cand_root = self._fresh("layout-cand", candidate=True)
        self._prepare(cand_root)
        for name in expected:
            saved = self._plant(cand_root, name)
            result = self._check(cand_root, expect_pass=False)
            found = (self._located(result, "ds8-declared-tables")
                     or self._located(result, "relationship-validity"))
            self.assertIn(expected[name][1], found, (name, "cand", found))
            if name == "duplicate-header":
                self.assertIn(
                    "exact header at pieces/ordinary/README.md:9, "
                    "pieces/ordinary/README.md:13",
                    result.stdout + result.stderr)
            self._restore(cand_root, saved)
        # Impossible date: candidate refuses at the row (tightening T1).
        saved = self._plant(cand_root, "impossible-date")
        self._front(cand_root, "views", "generate")
        result = self._check(cand_root, expect_pass=False)
        self.assertEqual(self._located(result, "ds8-declared-tables"),
                         [("pieces/ordinary/README.md", 11)])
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
        # DS-4a validated emitted graph through views generate.
        edges = (root / "views/edges.md").read_text(encoding="utf-8")
        self.assertIn("issue:owner/repo#7 listed-in/frozen shipment:r1 "
                      "at shipments/r1.md:9", edges)
        self.assertNotIn("issue:owner/repo#8", edges)   # unstamped row gated off
        self.assertNotIn("issue:owner/repo#9", edges)   # Pulled owner gated off
        self.assertEqual(edges.count("raises/critique issue:owner/repo#42"), 2)
        self.assertIn("other/repo#42", edges)           # distinct repository
        for line in (11, 12, 13):
            self.assertIn(f"piece:sample on-channel/planned channel:pom-x "
                          f"at pieces/sample/README.md:{line}", edges)
        # DS-5 opt-in Now beside the unchanged default Now block.
        readme = (root / "README.md").read_text(encoding="utf-8")
        lifecycle = self._block(readme, "now-lifecycle")
        for title in ("Creative", "Ordinary", "Quiet", "Sample"):
            self.assertIn(f"[{title}]", lifecycle)
        self.assertIn("[Alpha](projects/alpha/plan.md)", readme)
        # DS-5 list and grouped backlinks views.
        self.assertIn("[Sample]", (root / "pieces-list.md").read_text(encoding="utf-8"))
        backlinks = (root / "backlinks-pom-x.md").read_text(encoding="utf-8")
        self.assertIn("pieces/sample/README.md:11", backlinks)
        # DS-7 milestone view on the frozen clock.
        milestones = (root / "views/milestones.md").read_text(encoding="utf-8")
        self.assertIn("[done; due]", milestones)
        self.assertIn("[ready; overdue]", milestones)
        self.assertIn("milestones:launch", milestones)
        # Closed inventory refuses an unknown issue at its row line.
        config = root / "otto.toml"
        config.write_text(config.read_text(encoding="utf-8").replace(
            'repository = "owner/repo"\n',
            'repository = "owner/repo"\ninventory = ["owner/repo#42"]\n'),
            encoding="utf-8")
        self._edit(root, "campaigns/tires.md", "| other/repo#42 | distinct |",
                   "| #999 | unknown |")
        result = self._check(root, expect_pass=False)
        text = result.stdout + result.stderr
        self.assertIn("campaigns/tires.md:13:", text)
        self.assertIn("outside the closed inventory", text)
        self._restore(root, {"campaigns/tires.md":
                             (root / "campaigns/tires.md").read_bytes()})
        # Removing the plant restores the pass (open-mode rows regenerate).
        (root / "campaigns/tires.md").write_text(
            WITNESS_FILES["campaigns/tires.md"], encoding="utf-8")
        config.write_text(config.read_text(encoding="utf-8").replace(
            'inventory = ["owner/repo#42"]\n', ""), encoding="utf-8")
        self._prepare(root)
        # DS-6 real lookup fails closed when the named hook is missing.
        module = root / "local_policy.py"
        module.write_text(module.read_text(encoding="utf-8").replace(
            "def ledger_frozen(", "def ledger_frozen_missing("), encoding="utf-8")
        result = self._check(root, expect_pass=False)
        self.assertIn("local:ledger_frozen", result.stdout + result.stderr)
        self.assertIn("does not name a callable export",
                      result.stdout + result.stderr)
        module.write_text(CAND_MODULE, encoding="utf-8")
        self._prepare(root)
        # DS-4b: exact-byte grandfathered legacy content passes; edits refuse.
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
        self.assertIn("pieces/legacy/README.md:11:",
                      result.stdout + result.stderr)

    def test_populated_upgrade_and_switchback(self):
        # Baseline on the exact old pin in a populated disposable copy.
        self._install(self.old_pin, self.old_version)
        root = self._fresh("populated", candidate=False)
        self._prepare(root)
        baseline = self._shared_snapshot(root)
        baseline_probe = self._probe(root)
        baseline_readme = (root / "README.md").read_bytes()
        baseline_config = (root / "otto.toml").read_bytes()
        baseline_provider = (root / "scripts/workspace.py").read_bytes()
        # Populated upgrade: candidate pin, declarations adopted, old
        # provider disabled (module removed; config names local policy).
        self._install(self.new_pin, __version__)
        (root / "scripts/workspace.py").unlink()
        (root / "otto.toml").write_text(_config(True), encoding="utf-8")
        (root / "local_policy.py").write_text(CAND_MODULE, encoding="utf-8")
        (root / "README.md").write_text(
            WITNESS_FILES["README.md"] + CAND_README_EXTRA, encoding="utf-8")
        self.assertFalse((root / "scripts/workspace.py").exists())
        self._prepare(root)
        upgraded = self._shared_snapshot(root)
        for rel in ("views/calendar.md", "channels/pom-x.md",
                    "channels/pom-instagram.md"):
            self.assertEqual(baseline[rel], upgraded[rel], rel)
        for name in ("pieces", "now"):
            self.assertEqual(
                self._block(baseline_readme.decode("utf-8"), name),
                self._block((root / "README.md").read_text(encoding="utf-8"), name),
                name)
        self.assertEqual(baseline_probe, self._probe(root))
        # Planted stale generated output fails check, passes after generate.
        calendar = root / "views/calendar.md"
        calendar.write_text(calendar.read_text(encoding="utf-8").replace(
            "[Ordinary]", "[Stale]"), encoding="utf-8")
        stale = self._check(root, expect_pass=False)
        self.assertIn("generated-views", stale.stdout + stale.stderr)
        self._front(root, "views", "generate")
        self._check(root, expect_pass=True)
        first = self._shared_snapshot(root)
        self._front(root, "views", "generate")
        self.assertEqual(first, self._shared_snapshot(root))  # byte no-op
        # Undeclared workspace unchanged by default under the candidate.
        plain = self._fresh("populated-plain", candidate=False)
        self._prepare(plain)
        for rel in ("views/calendar.md", "channels/pom-x.md"):
            self.assertEqual(baseline[rel], self._shared_snapshot(plain)[rel], rel)
        # Actual switch-back in the same switched copy: old pin, old
        # config and old adapter restored; candidate-only files removed.
        self._install(self.old_pin, self.old_version)
        (root / "otto.toml").write_bytes(baseline_config)
        (root / "scripts").mkdir(parents=True, exist_ok=True)
        (root / "scripts/workspace.py").write_bytes(baseline_provider)
        (root / "scripts/__init__.py").write_text("", encoding="utf-8")
        (root / "README.md").write_bytes(baseline_readme)
        for rel in ("local_policy.py", "grandfathering.json", "views/edges.md",
                    "views/milestones.md", "pieces-list.md", "backlinks-pom-x.md"):
            (root / rel).unlink(missing_ok=True)
        # Regenerate authored views under the old pin (skills excluded from
        # the comparison: they embed each version's own guidance, and the
        # candidate skill set must not linger into the old-pin check).
        shutil.rmtree(root / ".generated", ignore_errors=True)
        self._front(root, "views", "generate")
        self._front(root, "skills", "build")
        self._check(root, expect_pass=True)
        self.assertEqual(baseline, self._shared_snapshot(root))
        self.assertEqual(baseline_probe, self._probe(root))


def side_label(root):
    return Path(root).name


# ---------------------------------------------------------------- witness
# Synthetic Marketing-shaped workspace. The old copy carries the old-style
# provider module (scripts/workspace.py, mirroring Marketing's v0.3.0
# provider semantics) and a config without declared fields/[issues]. The
# candidate copy carries declared fields and a local_policy.py adapter that
# registers DS-4a declared tables, DS-5 projections, DS-7 milestones and
# named local policy; scripts/workspace.py is absent there.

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
CAMPAIGN_FIELDS = ('fields = {Status = {type = "text", required = true}, '
                   'Dates = {type = "text", required = true}, '
                   'Owner = {type = "text", required = true}}\n')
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
    text = text.replace("@@ISSUE_RELATIONS@@", ISSUE_RELATIONS if candidate else "")
    text = text.replace("@@MODULE@@",
                        "local_policy.py" if candidate else "scripts/workspace.py")
    text = text.replace("@@RECORDS_LINE@@",
                        'records = "load_header_links"\n' if not candidate else "")
    if candidate:
        text += '[issues]\nrepository = "owner/repo"\n'
    return text


def piece_readme(title, series, channels, header, rows):
    lines = [f"# {title}", "", "**Status:** active", f"**Series:** {series}",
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
    "campaigns/tires.md": "# Tires\n\n**Status:** active\n**Dates:** 2026-12-01 to 2026-12-31\n**Owner:** POM\n\n## Critiques\n\n| Issue | Note |\n| --- | --- |\n| #42 | first |\n| owner/repo#42 | qualified |\n| other/repo#42 | distinct |\n",
    "shipments/r1.md": "# R1\n\n**Status:** Frozen\n\n## Issues\n\n| Issue | Stamp |\n| --- | --- |\n| #7 | Frozen on 2026-01-01 |\n| #8 | Draft |\n",
    "shipments/r2.md": "# R2\n\n**Status:** Pulled\n\n## Issues\n\n| Issue | Stamp |\n| --- | --- |\n| #9 | Frozen on 2026-01-01 |\n",
    "projects/alpha/plan.md": "# Alpha\n\n**Status:** active\n",
    "projects/alpha/inputs.md": "# Alpha inputs\n\n## Owner decisions\n\n- [ ] Approve the launch.\n",
    "projects/alpha/tasks.md": "# Tasks\n\n## Milestones\n\n| Milestone | Outcome | Type | State | Due | Prerequisites | Evidence |\n| --- | --- | --- | --- | --- | --- | --- |\n| design | Design it | delivery | complete | 2026-12-01 |  |  |\n| build | Build it | delivery | active | 2026-12-05 | design |  |\n| launch | Launch it | delivery | planned | TBD | build |  |\n",
    "README.md": "# Witness\n\n<!-- block:now:start -->\nOld now\n<!-- block:now:end -->\n\n<!-- block:pieces:start -->\nOld\n<!-- block:pieces:end -->\n",
    "agent/start.md": "---\ndescription: Witness front door.\nskill: true\n---\n\n# Start\n\nRead the vision and the project.\n",
    "views/calendar.md": "# Posts calendar\n\nOld calendar.\n",
}

CAND_README_EXTRA = ("\n<!-- block:now-lifecycle:start -->\nOld lifecycle now\n"
                     "<!-- block:now-lifecycle:end -->\n")


OLD_PROVIDER = r'''
import os, re
from pathlib import PurePosixPath
from otto.checks import Check
from otto.ids import LocatedError, RecordRef, SourceLocation
from otto.markdown import markdown_heading_anchors, split_table_row
from otto.records import RecordBatch, RelationshipRow, _live_lines, read_record
from otto.views import View, _block_regions

SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
NONE = {"", "—", "-", "none"}
LINK_FIELDS = {
    "piece": {"Series": ("in-series", "series", "member"), "Channels": ("on-channel", "channel", "planned")},
    "series": {"Default channels": ("defaults-to", "channel", "default")},
}
POSTS_HEADER = ["Channel", "Planned", "Status", "Approved by", "Link"]
PACKAGE_POSTS_HEADER = ["Deliverable", *POSTS_HEADER]
DELIVERABLE_LABELS = {"creative-work": "Creative work", "making-of": "Making-of", "combined": "Creative work + making-of"}
POST_STATUSES = ("draft", "approved", "posted")
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
URL = re.compile(r"https?://\S+|\[[^\]]+\]\(https?://[^)]+\)")

def _kind(workspace, name):
    return next(k for k in workspace.record_kinds if k.name == name)

def _records(workspace, name):
    kind = _kind(workspace, name)
    return sorted((r for p in workspace.sources[name] for r in read_record(workspace, kind, p).records), key=lambda r: r.ref.id)

def _text(workspace, path):
    return (workspace.root / path).read_text(encoding="utf-8")

def _header(text, title_line):
    live = _live_lines(text)
    for index in range(title_line, len(live)):
        if any(level == 2 for level, _, _ in markdown_heading_anchors(live[index])):
            return
        yield index + 1, live[index]

def _header_values(workspace, record, fields):
    found = {}
    pattern = re.compile(r" {0,3}\*\*(" + "|".join(map(re.escape, fields)) + r"):\*\*[ \t]*(.*?)\s*")
    for line, value in _header(_text(workspace, record.source.path), record.source.line):
        m = pattern.fullmatch(value)
        if not m: continue
        where = SourceLocation(record.source.path, line)
        field, raw = m[1], m[2]
        if field in found: raise LocatedError(where, f"duplicate **{field}:** line")
        slugs = [] if raw.strip().lower() in NONE else [p.strip() for p in raw.split(",")]
        for slug in slugs:
            if not SLUG.fullmatch(slug): raise LocatedError(where, f"**{field}:** expects comma-separated lowercase IDs, got {slug!r}")
        if len(set(slugs)) != len(slugs): raise LocatedError(where, f"**{field}:** names the same ID twice")
        found[field] = (line, slugs)
    return found

def load_header_links(workspace):
    rows = []
    for kind, fields in LINK_FIELDS.items():
        for record in _records(workspace, kind):
            for field, (line, slugs) in _header_values(workspace, record, fields).items():
                relation, target, role = fields[field]
                rows.extend(RelationshipRow(record.ref, relation, RecordRef(target, s), role, record.source.path, line) for s in slugs)
    return RecordBatch((), tuple(rows))

def _posts(workspace, record):
    path = record.source.path; text = _text(workspace, path); live = _live_lines(text)
    h2 = [(i, t) for i, v in enumerate(live) for level, t, _ in markdown_heading_anchors(v) if level == 2]
    sections = [i for i, t in h2 if t == "Posts"]
    if len(sections) != 1: raise LocatedError(SourceLocation(path, record.source.line), "a piece needs exactly one '## Posts' section")
    start = sections[0]; stop = next((i for i, _ in h2 if i > start), len(live))
    table = [(i + 1, live[i].strip()) for i in range(start + 1, stop) if live[i].strip().startswith("|")]
    series = _header_values(workspace, record, ("Series",)).get("Series", (0, []))[1]
    header = PACKAGE_POSTS_HEADER if "made-with-astrid" in series else POSTS_HEADER
    if not table or split_table_row(table[0][1]) != header:
        raise LocatedError(SourceLocation(path, table[0][0] if table else start + 1), "Posts table header must be | " + " | ".join(header) + " |")
    rows = []
    for line, value in table[2:]:
        cells = split_table_row(value)
        if len(cells) != len(header): raise LocatedError(SourceLocation(path, line), f"Posts row needs {len(header)} cells")
        post = dict(zip(header, cells))
        if "Deliverable" in post and post["Deliverable"] not in DELIVERABLE_LABELS:
            raise LocatedError(SourceLocation(path, line), "Deliverable must be creative-work, making-of or combined")
        rows.append((line, post))
    return rows

def _empty(v): return v.strip().lower() in NONE

def _located(e): return f"{e.source.path}:{e.source.line}: {e.message}"

def _posts_errors(workspace):
    errors = []
    for record in _records(workspace, "piece"):
        try:
            channels = _header_values(workspace, record, ("Channels",)).get("Channels", (0, []))[1]
            rows = _posts(workspace, record)
        except LocatedError as exc:
            errors.append(_located(exc)); continue
        for line, post in rows:
            where = f"{record.source.path}:{line}:"
            status = post["Status"]
            if post["Channel"] not in channels: errors.append(f"{where} post channel {post['Channel']!r} is not listed in this piece's **Channels:**")
            if not (DATE.fullmatch(post["Planned"]) or post["Planned"] == "TBD"): errors.append(f"{where} Planned must be YYYY-MM-DD or TBD")
            if status not in POST_STATUSES: errors.append(f"{where} post status {status!r} must be one of {', '.join(POST_STATUSES)}")
            elif status == "draft" and not _empty(post["Approved by"]): errors.append(f"{where} a draft post has no approval; write — in Approved by")
            elif status != "draft" and (_empty(post["Approved by"]) or post["Approved by"] == "TBD"): errors.append(f"{where} an {status} post must name who approved this exact post")
            if status == "posted" and not URL.fullmatch(post["Link"]): errors.append(f"{where} a posted post must link to the public post")
    return errors

def register_checks(workspace):
    return (Check("witness-posts", "always", "Check Posts tables", lambda ctx: _posts_errors(workspace)),)

def _cell(v): return v.replace("|", "&#124;")
def _link(title, source, target):
    rel = os.path.relpath(source, PurePosixPath(target).parent.as_posix() or ".")
    return f"[{_cell(title)}]({PurePosixPath(rel).as_posix()})"
def _graph(workspace):
    links = {}
    for row in load_header_links(workspace).relationships:
        links.setdefault((row.source, row.kind), []).append(row.target.id)
    return _records(workspace, "piece") + _records(workspace, "project"), links
def _names(ids): return ", ".join(ids) if ids else "—"
def _post_label(title, post):
    label = DELIVERABLE_LABELS.get(post.get("Deliverable"))
    return f"{title} — {label}" if label else title
def _post_summary(post): return _post_label(f"{post['Planned']} {post['Status']}", post)
def _replace_block(root, target, name, body):
    text = (root / target).read_text(encoding="utf-8")
    regions = _block_regions(text, target)
    _, start, end, _ = regions[("block", name)]
    return text[:start] + "\n" + body.rstrip("\n") + "\n" + text[end:]
def _table(header, rows, empty):
    if not rows: return empty
    lines = ["| " + " | ".join(header) + " |", "|" + " --- |" * len(header)]
    lines += ["| " + " | ".join(r) + " |" for r in rows]
    return "\n".join(lines)

def register_views(workspace):
    sources = ("pieces/*/README.md", "series/*/README.md", "channels/*.md", "campaigns/*.md")
    def readme(root):
        work, links = _graph(workspace)
        rows = [[_link(r.title, r.source.path, "README.md"), r.status or "—", _names(links.get((r.ref, "in-series"), [])), _names(links.get((r.ref, "on-channel"), []))] for r in work if r.ref.kind == "piece"]
        return _replace_block(root, "README.md", "pieces", _table(["Piece", "Status", "Series", "Channels"], rows, "No pieces yet."))
    def channel_page(record):
        def render(root):
            work, links = _graph(workspace)
            rows = []
            for r in work:
                if r.ref.kind != "piece" or record.ref.id not in links.get((r.ref, "on-channel"), []): continue
                posts = [_post_summary(p) for _, p in _posts(workspace, r) if p["Channel"] == record.ref.id]
                rows.append([_link(r.title, r.source.path, record.source.path), r.status or "—", _names(links.get((r.ref, "in-series"), [])), "; ".join(posts) or "none planned"])
            return _replace_block(root, record.source.path, "pieces", _table(["Piece", "Status", "Series", "Posts here"], rows, "No pieces name this channel yet."))
        return render
    def calendar(root):
        rows = []
        for record in _records(workspace, "piece"):
            for _, post in _posts(workspace, record):
                rows.append(((post["Planned"] == "TBD", post["Planned"], post["Channel"], record.ref.id), [post["Planned"], post["Channel"], _link(_post_label(record.title, post), record.source.path, "views/calendar.md"), post["Status"], post["Approved by"] or "—", post["Link"] or "—"]))
        rows.sort(key=lambda i: i[0])
        return "\n".join(["# Posts calendar", "", "Every row of every piece's Posts table.", "", _table(["Planned", "Channel", "Piece", "Status", "Approved by", "Link"], [r for _, r in rows], "No posts planned yet."), ""])
    views = [View("pieces", sources, "README.md", readme, region="block:pieces"), View("calendar", ("pieces/*/README.md",), "views/calendar.md", calendar)]
    for record in _records(workspace, "channel"):
        views.append(View(f"channel-{record.ref.id}", sources, record.source.path, channel_page(record), region="block:pieces"))
    return tuple(views), []
'''

CAND_MODULE = r'''
import re
from otto.checks import Check, DeclaredTable, RowRelation, check_declared_tables, check_grandfathered_tables, emit_declared_tables, GrandfatherBoundary
from otto.config import FieldBinding
from otto.ids import RecordRef
from otto.records import load_records
from otto.tables import select_table
from otto.views import View, list_view, backlinks_view
from otto.milestones import MilestoneTable, milestone_view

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

def _grandfathered(workspace):
    inventory = _inventory(workspace)
    if inventory is None: return []
    return check_grandfathered_tables(workspace, TABLES, GrandfatherBoundary(workspace.root, inventory))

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
    def declared(context):
        if _inventory(workspace) is not None:
            return _grandfathered(workspace)
        return check_declared_tables(workspace, load_records(workspace), TABLES)
    def local_policy(context):
        return exact_approval(workspace)
    return (
        Check("ds8-declared-tables", "always", "Check declared tables", declared),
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
    from otto.views import _block_regions
    text = (root / target).read_text(encoding="utf-8")
    regions = _block_regions(text, target)
    _, start, end, _ = regions[("block", name)]
    return text[:start] + "\n" + body.rstrip("\n") + "\n" + text[end:]
def _table(header, rows, empty):
    if not rows: return empty
    lines = ["| " + " | ".join(header) + " |", "|" + " --- |" * len(header)]
    lines += ["| " + " | ".join(r) + " |" for r in rows]
    return "\n".join(lines)

def _posts_rows(workspace, record):
    table = next((t for t in POSTS if t.applies_to(record)), None)
    if table is None: return []
    text = (workspace.root / record.source.path).read_text(encoding="utf-8")
    try:
        located = select_table(text, owner=record, table="posts", header=table.header, heading="Posts")
    except Exception:
        return []
    return [(row.source.line, row.cells) for row in located.rows]

def register_views(workspace):
    sources = ("pieces/*/README.md", "series/*/README.md", "channels/*.md", "campaigns/*.md")
    def graph_links(batch):
        links = {}
        for r in batch.relationships: links.setdefault((r.source, r.kind), []).append(r.target.id)
        return links
    def readme(root):
        batch = load_records(workspace); links = graph_links(batch)
        work = sorted([r for r in batch.records if r.ref.kind in ("piece", "project")], key=lambda r: (r.ref.kind, r.ref.id))
        # old ordering: pieces sorted by id within _records(piece); projects appended, readme filters pieces
        pieces = sorted([r for r in batch.records if r.ref.kind == "piece"], key=lambda r: r.ref.id)
        rows = [[_link(r.title, r.source.path, "README.md"), r.fields.get("Status", "") or "—", _names(links.get((r.ref, "in-series"), [])), _names(links.get((r.ref, "on-channel"), []))] for r in pieces]
        return _replace_block(root, "README.md", "pieces", _table(["Piece", "Status", "Series", "Channels"], rows, "No pieces yet."))
    def channel_page(record):
        def render(root):
            batch = load_records(workspace); links = graph_links(batch)
            rows = []
            for r in sorted([x for x in batch.records if x.ref.kind in ("piece", "project")], key=lambda x: x.ref.id):
                if record.ref.id not in links.get((r.ref, "on-channel"), []): continue
                posts = []
                for _, p in _posts_rows(workspace, r):
                    if p.get("Channel") != record.ref.id: continue
                    label = LABELS.get(p.get("Deliverable"))
                    summary = f"{p['Planned']} {p['Status']}"
                    posts.append(f"{summary} — {label}" if label else summary)
                rows.append([_link(r.title, r.source.path, record.source.path), r.fields.get("Status", "") or "—", _names(links.get((r.ref, "in-series"), [])), "; ".join(posts) or "none planned"])
            return _replace_block(root, record.source.path, "pieces", _table(["Piece", "Status", "Series", "Posts here"], rows, "No pieces name this channel yet."))
        return render
    def calendar(root):
        batch = load_records(workspace)
        rows = []
        for record in sorted([r for r in batch.records if r.ref.kind == "piece"], key=lambda r: r.ref.id):
            for _, post in _posts_rows(workspace, record):
                label = LABELS.get(post.get("Deliverable"))
                title = f"{record.title} — {label}" if label else record.title
                rows.append(((post["Planned"] == "TBD", post["Planned"], post["Channel"], record.ref.id), [post["Planned"], post["Channel"], _link(title, record.source.path, "views/calendar.md"), post["Status"], post["Approved by"] or "—", post["Link"] or "—"]))
        rows.sort(key=lambda i: i[0])
        return "\n".join(["# Posts calendar", "", "Every row of every piece's Posts table.", "", _table(["Planned", "Channel", "Piece", "Status", "Approved by", "Link"], [r for _, r in rows], "No posts planned yet."), ""])
    def edges(root):
        batch = load_records(workspace)
        emitted = emit_declared_tables(workspace, batch, TABLES)
        lines = ["# Emitted edges", ""]
        seen = set()
        for r in sorted(emitted.relationships, key=lambda r: (r.kind, str(r.source), str(r.target), r.source_line)):
            key = (r.source, r.kind, r.target, r.role, r.source_path, r.source_line)
            if key in seen: continue
            seen.add(key)
            lines.append(f"- {r.source.kind}:{r.source.id} {r.kind}/{r.role} {r.target.kind}:{r.target.id} at {r.source_path}:{r.source_line}")
        return "\n".join(lines) + "\n"
    def _backlink_rows():
        from otto.views import RowReference
        rows = []
        batch_now = load_records(workspace)
        for record in batch_now.records:
            if record.ref.kind != "piece": continue
            table = next((t for t in POSTS if t.applies_to(record)), None)
            if table is None: continue
            text = (workspace.root / record.source.path).read_text(encoding="utf-8")
            try:
                located = select_table(text, owner=record, table="posts", header=table.header, heading="Posts")
            except Exception:
                continue
            rows.extend(located.rows)
        refs = (RowReference("Channel", "channel", relation="on-channel", role="planned"),)
        return backlinks_view(workspace, "channel-pom-x-backlinks", "backlinks-pom-x.md",
                              RecordRef("channel", "pom-x"), rows=tuple(rows),
                              row_references=refs)
    views = [View("pieces", sources, "README.md", readme, region="block:pieces"),
             View("calendar", ("pieces/*/README.md",), "views/calendar.md", calendar),
             View("edges", ("otto.toml",), "views/edges.md", edges),
             milestone_view(workspace, "milestones", "views/milestones.md", (MILESTONES,), as_of="2026-12-10"),
             list_view(workspace, "pieces-list", "pieces-list.md", "piece", columns=("Series",)),
             _backlink_rows()]
    batch = load_records(workspace)
    for record in sorted([r for r in batch.records if r.ref.kind == "channel"], key=lambda r: r.ref.id):
        views.append(View(f"channel-{record.ref.id}", sources, record.source.path, channel_page(record), region="block:pieces"))
    return tuple(views), []
'''

def write_witness(root, candidate):
    root.mkdir(parents=True, exist_ok=True)
    for rel, text in WITNESS_FILES.items():
        p = root / rel; p.parent.mkdir(parents=True, exist_ok=True); p.write_text(text, encoding="utf-8")
    if candidate:
        (root / "README.md").write_text(WITNESS_FILES["README.md"] + CAND_README_EXTRA, encoding="utf-8")
        (root / "otto.toml").write_text(_config(True), encoding="utf-8")
        (root / "local_policy.py").write_text(CAND_MODULE, encoding="utf-8")
    else:
        (root / "otto.toml").write_text(_config(False), encoding="utf-8")
        (root / "scripts").mkdir(parents=True, exist_ok=True)
        (root / "scripts" / "workspace.py").write_text(OLD_PROVIDER, encoding="utf-8")
        (root / "scripts" / "__init__.py").write_text("", encoding="utf-8")
