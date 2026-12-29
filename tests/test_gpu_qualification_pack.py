"""PK-26: prove the GPU-qualification example pack, offline and deterministically.

The pack is ``packs/gpu-qualification/`` (route ``N``): an **offline evidence
reader**. Everything here runs against the pack's own shipped synthetic bundle -
``bundle.toml``, ``results.json``, ``cleanup.json`` - plus one throwaway
workspace in a temp dir: no network, no credential, no provider, no live job, no
timer, no publication, no adoption of this repository and no ``tasks.md`` tick is
reached.

The card's contract is what this test defends: the reader **binds** the
candidate, the required cells, the baseline and the cleanup evidence, and
**refuses** a missing result, a wrong build, an invalid generation or a missing
cleanup *even when the collector exited successfully*. So every claim below is
asserted against the installed mechanism - the manifest loader, the composed
inventory, the out-of-process tool runner and the check core - and never
restated from the pack's own prose.

What each class proves:

* :class:`PackSurfaceTests` - the manifest is exactly what it claims, read by
  name, and the declared command is shipped executable.
* :class:`PackCheckVerbTests` - ``otto packs check`` accepts the pack and still
  refuses the three governed review operations by name.
* :class:`EvidenceReaderTests` - the reader binds the four facts, qualifies the
  shipped bundle, and refuses each of the four gaps by name while the recorded
  collector exit is ``0``.
* :class:`RunnerSmokeTests` - a real ``otto tool gpu-qualification verify`` run
  through :mod:`otto.tool_runner` in a temp workspace writes the record
  ``otto check`` reads, and the declared check passes on it; a below-floor record
  fails it.
* :class:`ToolRefusalTests` - ungranted tool, wrong bytes, undeclared operation,
  escaping output path and escaping bundle path.
* :class:`DeclaredToolTests` - the tool is offline by construction (its imports
  are all standard-library, it names no socket, timer or credential, and its
  reads are all declared).
* :class:`CompositionTests` - the declared reader and view compose with no
  refusals and no new authority, and the binding answer validates against the
  declared schema.
"""
from __future__ import annotations

import ast
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import contextmanager, redirect_stderr, redirect_stdout
from pathlib import Path

from otto import adaptations, checks, tool_runner
from otto.checks import recorded_results
from otto.cli import main
from otto.config import load_workspace
from otto.inventory import compose_workspace
from otto.pack_manifest import declared_checks, declared_items, load_pack, pack_digest
from otto.skills.documents import discover_documents

ROOT = Path(__file__).resolve().parents[1]
PACK = ROOT / "packs" / "gpu-qualification"
TOOL = PACK / "tools" / "gpu-qualification"
EVIDENCE = PACK / "evidence"

#: The minimal base pack the stacked gpu-qualification pack requires. It is *not*
#: part of this pack: ``requires.packs`` names it and never activates it.
DELIVERY = ('version = 1\nid = "delivery"\nname = "Delivery"\napplies_to = "*"\n'
            'bindings = []\n')

#: The declared check and the record path ``otto check`` reads.
CHECK_ID = "qualification-complete"
RECORD = ".otto/checks/gpu-qualification/qualification-complete.json"

#: The shipped bundle's declared facts, read by the test rather than restated.
CANDIDATE_BUILD = "b7f2c1a4e9"
BASELINE_BUILD = "a1c9e07b31"
REQUIRED = ("runpod:default-generation", "runpod:h3_av",
            "local-managed:default-generation", "attached:default-generation")

#: The four refusals, and the three binding guards beside them.
MISSING_RESULT = "missing-result"
WRONG_BUILD = "wrong-build"
INVALID_GENERATION = "invalid-generation"
MISSING_CLEANUP = "missing-cleanup"

WORKSPACE = """version = 1

[workspace]
name = "gpu-fixture"
skill_namespace = "gpu-"

[[packs]]
id = "delivery"
origin = "local"
path = ".otto/packs/delivery"

[[packs]]
id = "gpu-qualification"
origin = "local"
path = ".otto/packs/gpu-qualification"
"""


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


def run_tool_script(*argv: str) -> tuple[int, str, str]:
    """Run the declared command directly: ``(status, stdout, stderr)``."""
    done = subprocess.run((sys.executable, "-B", str(TOOL), *argv),
                          capture_output=True, text=True)
    return done.returncode, done.stdout, done.stderr


def run_document(operation: str, root: Path, *argv: str) -> tuple[int, str, str, dict]:
    """Run a declared operation with ``--out`` and return the document it wrote."""
    with tempfile.TemporaryDirectory() as temporary:
        record = Path(temporary) / "record.json"
        status, out, err = run_tool_script(operation, "--root", str(root),
                                           *argv, "--out", str(record))
        wrote = (json.loads(record.read_text(encoding="utf-8"))
                 if record.is_file() else None)
    return status, out, err, wrote


def digest_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, data) -> None:
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


class PackSurfaceTests(unittest.TestCase):
    """The manifest is read by name, exactly as the pack claims it is."""

    def setUp(self) -> None:
        self.manifest = load_pack(PACK)

    def test_the_manifest_is_the_declared_universal_stacked_pack(self) -> None:
        manifest = self.manifest
        self.assertEqual(manifest.version, 1)
        self.assertEqual(manifest.id, "gpu-qualification")
        self.assertEqual(manifest.name, "GPU qualification")
        self.assertEqual(manifest.applies_to, ("*",))
        self.assertTrue(manifest.universal)
        self.assertEqual(manifest.requires_capabilities, ("checks",))
        self.assertEqual(manifest.requires_packs, ("delivery",))

    def test_the_declared_reader_view_tool_check_and_binding(self) -> None:
        contributes = self.manifest.contributes
        self.assertEqual(contributes["readers"],
                         {"gpu-qualification": {"source": "readers/gpu-qualification.md"}})
        self.assertEqual(contributes["views"],
                         {"gpu-qualification": {"source": "views/gpu-qualification.md"}})
        (tool,) = tool_runner.declared_tools(contributes, pack="gpu-qualification")
        self.assertEqual((tool.id, tool.operations), ("gpu-qualification", ("verify", "report")))
        (check,) = declared_checks(contributes, pack="gpu-qualification")
        self.assertEqual((check.id, check.kind, check.operation),
                         (CHECK_ID, "provider_call", "verify"))
        self.assertEqual((check.floor, check.direction), (100.0, "raise"))
        (binding,) = self.manifest.bindings
        self.assertEqual(
            (binding.id, binding.instructions, binding.schema, binding.proof),
            ("qualification-scope", "adapt/find-qualification-scope.md",
             "schemas/scope.json", "matches-the-evidence-bundle"))
        self.assertTrue((PACK / binding.schema).is_file())
        self.assertTrue((PACK / binding.instructions).is_file())

    def test_the_declared_command_is_shipped_and_executable(self) -> None:
        self.assertTrue(TOOL.is_file())
        self.assertTrue(TOOL.stat().st_mode & 0o111,
                        "the declared command is not executable")

    def test_the_pack_declares_no_new_authority(self) -> None:
        """A pack contributes selection and data, never a queue, step or scheduler."""
        contributes = self.manifest.contributes
        for kind in ("extensions", "queues", "schedules", "permissions", "agents"):
            self.assertNotIn(kind, contributes,
                             f"the pack declares {kind!r}, which no pack may")
        self.assertEqual(sorted(contributes), ["checks", "readers", "tools", "views"])
        self.assertEqual([item for item in declared_items(self.manifest)
                          if item["kind"] in ("roles", "obligations")], [])

    def test_the_pack_ships_no_answer_of_its_own(self) -> None:
        self.assertFalse((PACK / "bindings").exists(),
                         "the pack must not ship a binding answer")

    def test_the_shipped_bundle_is_the_synthetic_evidence_the_test_reads(self) -> None:
        bundle = read_json(EVIDENCE / "results.json")
        self.assertEqual(tuple(row["cell"] for row in bundle), REQUIRED)
        self.assertEqual(sorted(path.name for path in EVIDENCE.iterdir()),
                         ["bundle.toml", "cleanup.json", "results.json"])


class PackCheckVerbTests(unittest.TestCase):
    """``otto packs check`` accepts this pack and still refuses review operations."""

    def invoke(self, *argv: str):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err), quiet_children():
            status = main(["--root", str(ROOT), *argv])
        return status, out.getvalue(), err.getvalue()

    def test_the_check_verb_passes_on_the_pack(self) -> None:
        status, out, err = self.invoke("packs", "check", "packs/gpu-qualification")
        self.assertEqual((status, err), (0, ""))
        self.assertRegex(out, rf"^gpu-qualification v1: ok \({pack_digest(PACK)[:12]}\)$")

    def test_the_check_verb_reports_the_declared_surface_as_json(self) -> None:
        status, out, err = self.invoke("packs", "check", "packs/gpu-qualification", "--json")
        self.assertEqual((status, err), (0, ""))
        payload = json.loads(out)
        self.assertEqual(payload["id"], "gpu-qualification")
        self.assertEqual(payload["requires"]["packs"], ["delivery"])
        self.assertEqual(payload["requires"]["capabilities"], ["checks"])
        self.assertEqual(payload["bindings"], ["qualification-scope"])
        self.assertEqual(payload["digest"], pack_digest(PACK))

    def test_the_three_governed_review_operations_are_refused_by_name(self) -> None:
        for flag in ("--run-batches", "--external-start", "--external-submission"):
            status, out, err = self.invoke("packs", "check", "packs/gpu-qualification", flag)
            self.assertEqual(status, 1, flag)
            self.assertIn("forbidden operation", err)
            self.assertIn("a pack may not run or submit a blind review", err)


class EvidenceReaderTests(unittest.TestCase):
    """The offline reader: one shipped bundle, and every refusal it owes."""

    def bundle(self, mutate=None) -> Path:
        """One throwaway workspace whose ``evidence/`` is a writable bundle copy."""
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        workspace = Path(temporary.name).resolve() / "workspace"
        workspace.mkdir()
        shutil.copytree(EVIDENCE, workspace / "evidence")
        if mutate is not None:
            mutate(workspace / "evidence")
        return workspace

    def verify(self, root: Path):
        return run_tool_script("verify", "--root", str(root))

    def report(self, root: Path):
        return run_document("report", root)

    def assert_refused(self, status: int, err: str, code: str) -> None:
        self.assertEqual(status, 4, err)
        self.assertIn(f"[{code}]", err, err)

    def test_the_shipped_bundle_is_qualified(self) -> None:
        status, out, err, document = run_document("verify", self.bundle())
        self.assertEqual((status, err), (0, ""), out + err)
        self.assertEqual(document["operation"], "verify")
        self.assertTrue(document["qualified"], document)
        self.assertEqual(document["score"], 100.0)
        self.assertEqual(document["findings"], [])
        self.assertEqual(document["candidate"]["build"], CANDIDATE_BUILD)
        self.assertEqual(document["baseline"]["build"], BASELINE_BUILD)
        self.assertEqual(document["required"], list(REQUIRED))
        self.assertEqual(document["collector"], {"exit": 0})
        self.assertEqual(sorted(document["results"]), sorted(REQUIRED))

    def test_a_required_cell_with_no_result_is_a_missing_result(self) -> None:
        def drop(root: Path) -> None:
            rows = read_json(root / "results.json")
            write_json(root / "results.json", rows[:-1])
        status, out, err = self.verify(self.bundle(drop))
        self.assert_refused(status, err, MISSING_RESULT)
        self.assertIn(REQUIRED[-1], err)
        # ... even though the collector reported success.
        self.assertIn("collector exit (0)", err)


    def test_a_result_built_from_another_revision_is_a_wrong_build(self) -> None:
        def mutate(root: Path) -> None:
            rows = read_json(root / "results.json")
            rows[1]["build"] = BASELINE_BUILD
            write_json(root / "results.json", rows)
        status, out, err = self.verify(self.bundle(mutate))
        self.assert_refused(status, err, WRONG_BUILD)
        self.assertIn(BASELINE_BUILD, err)

    def test_a_fallback_generation_is_invalid(self) -> None:
        def mutate(root: Path) -> None:
            rows = read_json(root / "results.json")
            rows[0]["generation"]["fallback"] = True
            write_json(root / "results.json", rows)
        status, out, err = self.verify(self.bundle(mutate))
        self.assert_refused(status, err, INVALID_GENERATION)
        self.assertIn("fell back", err)

    def test_a_generation_of_the_wrong_frame_count_is_invalid(self) -> None:
        def mutate(root: Path) -> None:
            rows = read_json(root / "results.json")
            rows[2]["generation"]["frames"] = 0
            write_json(root / "results.json", rows)
        status, out, err = self.verify(self.bundle(mutate))
        self.assert_refused(status, err, INVALID_GENERATION)

    def test_a_missing_cleanup_record_is_a_missing_cleanup(self) -> None:
        def mutate(root: Path) -> None:
            (root / "cleanup.json").unlink()
        status, out, err = self.verify(self.bundle(mutate))
        self.assert_refused(status, err, MISSING_CLEANUP)
        self.assertIn("collector exit (0)", err)

    def test_an_unreleased_resource_is_a_missing_cleanup(self) -> None:
        def mutate(root: Path) -> None:
            record = read_json(root / "cleanup.json")
            record["released"] = record["released"][:-1]
            write_json(root / "cleanup.json", record)
        status, out, err = self.verify(self.bundle(mutate))
        self.assert_refused(status, err, MISSING_CLEANUP)
        self.assertIn("unreleased", err)

    def test_a_result_for_an_undeclared_cell_is_refused(self) -> None:
        def mutate(root: Path) -> None:
            rows = read_json(root / "results.json")
            rows.append({**rows[0], "cell": "runpod:undeclared"})
            write_json(root / "results.json", rows)
        status, out, err = self.verify(self.bundle(mutate))
        self.assert_refused(status, err, "undeclared-result")

    def test_one_cell_reported_twice_is_refused(self) -> None:
        def mutate(root: Path) -> None:
            rows = read_json(root / "results.json")
            rows.append(dict(rows[0]))
            write_json(root / "results.json", rows)
        status, out, err = self.verify(self.bundle(mutate))
        self.assert_refused(status, err, "duplicate-result")

    def test_a_candidate_equal_to_the_baseline_is_refused(self) -> None:
        def mutate(root: Path) -> None:
            text = (root / "bundle.toml").read_text(encoding="utf-8")
            (root / "bundle.toml").write_text(
                text.replace(f'build = "{CANDIDATE_BUILD}"',
                             f'build = "{BASELINE_BUILD}"'), encoding="utf-8")
        status, out, err = self.verify(self.bundle(mutate))
        self.assert_refused(status, err, "baseline-conflict")

    def test_a_missing_bundle_is_refused_by_name(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            status, out, err = self.verify(Path(temporary))
        self.assertEqual(status, 4)
        self.assertIn("missing declared input", err)
        self.assertIn("bundle.toml", err)

    def test_report_normalises_a_refused_bundle_without_a_verdict(self) -> None:
        """A reader hands over facts; ``report`` never turns a gap into a pass."""
        def mutate(root: Path) -> None:
            rows = read_json(root / "results.json")
            write_json(root / "results.json", rows[:-1])
        status, out, err, document = self.report(self.bundle(mutate))
        self.assertEqual((status, err), (0, ""), out + err)
        self.assertEqual(document["operation"], "report")
        self.assertFalse(document["qualified"])
        self.assertEqual(document["score"], 80.0)
        self.assertEqual([finding["code"] for finding in document["findings"]],
                         [MISSING_RESULT])

    def test_a_bundle_directory_that_escapes_the_input_root_is_refused(self) -> None:
        for bad in ("../elsewhere", "/etc"):
            status, out, err = run_tool_script(
                "verify", "--root", str(PACK), "--bundle", bad)
            self.assertEqual(status, 2, out + err)
            self.assertIn("must be a relative path inside the input root", err)
        empty = run_tool_script("verify", "--root", str(PACK), "--bundle", "  ")
        self.assertEqual(empty[0], 2, empty[1] + empty[2])

    def test_a_bundle_directory_named_dot_reads_the_root_itself(self) -> None:
        status, out, err = run_tool_script("verify", "--root", str(EVIDENCE),
                                           "--bundle", ".")
        self.assertEqual((status, err), (0, ""), out + err)

    def test_an_undeclared_operation_is_refused(self) -> None:
        status, out, err = run_tool_script("frobnicate", "--root", str(PACK))
        self.assertEqual(status, 2, out + err)
        self.assertIn("invalid choice", err)

    def test_the_two_operations_are_deterministic(self) -> None:
        for operation in ("verify", "report"):
            first = run_document(operation, PACK)
            second = run_document(operation, PACK)
            self.assertEqual((first[0], first[2], first[3]),
                             (second[0], second[2], second[3]), operation)
            self.assertEqual(first[0], 0)


class DeclaredToolTests(unittest.TestCase):
    """The tool is offline by construction, not by convention."""

    def source(self) -> str:
        return TOOL.read_text(encoding="utf-8")

    def test_the_tool_imports_only_the_standard_library(self) -> None:
        imported: set[str] = set()
        for node in ast.walk(ast.parse(self.source())):
            if isinstance(node, ast.Import):
                imported.update(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                imported.add(node.module or "")
        self.assertEqual(imported, {"__future__", "argparse", "json", "sys",
                                    "tomllib", "pathlib"},
                         "the declared command imports outside its offline set")

    def test_the_tool_names_no_socket_timer_or_credential(self) -> None:
        """Comments and prose may say "provider"; no *code* may reach for one."""
        tree = ast.parse(self.source())
        names = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
        attributes = {node.attr for node in ast.walk(tree)
                      if isinstance(node, ast.Attribute)}
        roots = {node.value.id for node in ast.walk(tree)
                 if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)}
        for forbidden in ("os", "socket", "urllib", "requests", "subprocess", "http",
                          "threading", "time", "environ", "expanduser", "home",
                          "getenv", "system", "connect", "credential"):
            self.assertNotIn(forbidden, names | attributes | roots,
                             f"the declared command reaches for {forbidden!r}")

    def test_the_tool_reads_only_its_declared_inputs_and_writes_only_its_outputs(self) -> None:
        source = self.source()
        self.assertEqual(set(re.findall(r'bundle_dir / "([^"]+)"', source)),
                         {"bundle.toml", "results.json", "cleanup.json"})
        self.assertEqual(source.count("write_text("), 1,
                         "the only write is the declared --out path")
        self.assertIn("for target in args.out:", source)
        self.assertRegex(source, r"gpu-qualification (?:verify|report) --root <dir> \[--out <path>\]")


class FixtureCase(unittest.TestCase):
    """One throwaway workspace: the vendored pack, its bundle and its trust ref."""

    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve() / "workspace"
        self.root.mkdir(parents=True)
        self.vendor()
        self.write_workspace()
        self.git("init", "-q")

    def vendor(self) -> None:
        packs = self.root / ".otto" / "packs"
        shutil.copytree(PACK, packs / "gpu-qualification")
        (packs / "delivery").mkdir(parents=True)
        (packs / "delivery" / "pack.toml").write_text(DELIVERY, encoding="utf-8")
        shutil.copytree(EVIDENCE, self.root / "evidence")
        self.vendored = packs / "gpu-qualification"

    def write_workspace(self) -> None:
        (self.root / "otto.toml").write_text(WORKSPACE, encoding="utf-8")

    def grant(self, *, digest: str | None = None, tool: str = "gpu-qualification",
              operations: str = '["verify", "report"]') -> None:
        """A ref-only grant for exactly these bytes, committed so it is trusted."""
        (self.root / ".otto" / "trust.toml").write_text(
            "schema = 1\n\n[[grant]]\n"
            f'tool = "{tool}"\npack = "gpu-qualification"\norigin = "local"\n'
            f'sha256 = "{digest or pack_digest(self.vendored)}"\n'
            f'executable = "{self.vendored / "tools" / "gpu-qualification"}"\n'
            f"operations = {operations}\n", encoding="utf-8")
        self.commit("trust grant")

    def git(self, *argv: str) -> str:
        return subprocess.run(
            ("git", "-C", str(self.root), "-c", "user.name=t", "-c", "user.email=t@t",
             *argv), check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, message: str = "fixture") -> None:
        self.git("add", "-f", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", message)
        self.git("update-ref", "refs/remotes/origin/main", self.git("rev-parse", "HEAD"))

    def workspace(self):
        return load_workspace(self.root, validate_registrations=False)

    def composed(self):
        workspace = self.workspace()
        return workspace, compose_workspace(self.root, workspace)

    def documents(self, workspace, composed):
        return discover_documents(self.root, workspace.config.skills, composed=composed)

    def invoke(self, *argv: str):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err), quiet_children():
            status = main(["--root", str(self.root), *argv])
        return status, out.getvalue(), err.getvalue()


class RunnerSmokeTests(FixtureCase):
    """A real ``otto tool gpu-qualification`` run, through the runner, in a temp dir."""

    def setUp(self) -> None:
        super().setUp()
        self.grant()

    def declared_check(self):
        declaration = load_pack(self.vendored)
        (check,) = declared_checks(declaration.contributes, pack=declaration.id)
        return check

    def test_verify_through_the_runner_writes_the_record_the_check_reads(self) -> None:
        status, out, err = self.invoke("tool", "gpu-qualification", "verify",
                                       "--input-root", ".", "--out", RECORD, "--json")
        self.assertEqual((status, err), (0, ""), out + err)
        self.assertEqual(json.loads(out),
                         {"tool": "gpu-qualification", "operation": "verify", "root": ".",
                          "outputs": [RECORD], "exit": 0})

        text = (self.root / RECORD).read_text(encoding="utf-8")
        document = json.loads(text)
        self.assertEqual(document["operation"], "verify")
        self.assertEqual(document["score"], 100.0)
        self.assertTrue(document["qualified"])
        # ``otto check`` reads it back at exactly that path, and it passes.
        self.assertEqual(recorded_results(self.root, "gpu-qualification"), {CHECK_ID: text})
        self.assertEqual(checks.evaluate_document(self.declared_check(), text), [])

    def test_a_refused_bundle_writes_no_record(self) -> None:
        rows = read_json(self.root / "evidence" / "results.json")
        write_json(self.root / "evidence" / "results.json", rows[:-1])
        status, out, err = self.invoke("tool", "gpu-qualification", "verify",
                                       "--input-root", ".", "--out", RECORD)
        self.assertEqual(status, 4, out + err)
        self.assertFalse((self.root / RECORD).exists(),
                         "a refused run wrote a record")

    def test_a_below_floor_record_fails_the_declared_check(self) -> None:
        (check,) = declared_checks(load_pack(self.vendored).contributes,
                                   pack="gpu-qualification")
        self.assertEqual(checks.evaluate_document(check, json.dumps({"score": 80.0})), [
            f"gpu-qualification.{CHECK_ID}: objective_score 80 is below the floor "
            f"100 [{checks.BELOW_FLOOR}]"])
        self.assertIn("timed out", checks.evaluate_document(
            check, json.dumps({"timed_out": True}))[0])

    def test_report_runs_through_the_runner(self) -> None:
        report = "gpu-qualification-report.json"
        status, out, err = self.invoke("tool", "gpu-qualification", "report",
                                       "--input-root", ".", "--out", report, "--json")
        self.assertEqual((status, err), (0, ""), out + err)
        self.assertEqual(json.loads(out)["operation"], "report")
        document = json.loads((self.root / report).read_text(encoding="utf-8"))
        self.assertEqual(sorted(document["results"]), sorted(REQUIRED))

    def test_the_runner_builds_the_only_argv_and_environment_a_tool_sees(self) -> None:
        declaration = tool_runner.declared_tools(load_pack(self.vendored).contributes,
                                                 pack="gpu-qualification")[0]
        calls: list[tuple] = []

        def spawn(argv, *, env, cwd):
            calls.append((argv, env, cwd))
            return 0

        status = tool_runner.run_tool(
            "gpu-qualification", "verify", declared=declaration, pack_root=self.vendored,
            workspace=self.root, root=".", outputs=(RECORD,),
            environ={"PATH": "/usr/bin", "VIRTUAL_ENV": "/venv", "GITHUB_TOKEN": "x",
                     "PYTHONPATH": "/tmp", "HOME": "/home/x", "LANG": "C.UTF-8"},
            spawn=spawn)
        self.assertEqual(status, 0)
        (argv, env, cwd), = calls
        self.assertEqual(argv, (str(self.vendored / "tools" / "gpu-qualification"),
                                "verify", "--root", ".", "--out", RECORD))
        self.assertEqual(cwd, str(self.root))
        self.assertLessEqual(set(env), set(tool_runner.ENV_ALLOWLIST))
        for leaked in ("VIRTUAL_ENV", "GITHUB_TOKEN", "PYTHONPATH"):
            self.assertNotIn(leaked, env, "the child environment leaked a variable")


class ToolRefusalTests(FixtureCase):
    """Every refusal ``otto tool gpu-qualification`` can reach, one at a time."""

    def test_an_ungranted_tool_is_refused_before_any_process(self) -> None:
        self.commit("no grant")
        status, out, err = self.invoke("tool", "gpu-qualification", "verify",
                                       "--input-root", ".")
        self.assertEqual(status, 1, out)
        self.assertIn("untrusted tool", err)
        self.assertIn("trust grant is missing", err)

    def test_an_undeclared_operation_is_refused(self) -> None:
        self.grant()
        status, out, err = self.invoke("tool", "gpu-qualification", "frobnicate",
                                       "--input-root", ".")
        self.assertEqual(status, 1, out)
        self.assertIn("operation not declared", err)

    def test_byte_mismatched_pack_bytes_are_refused(self) -> None:
        self.grant(digest=pack_digest(self.root / ".otto" / "packs" / "delivery"))
        status, out, err = self.invoke("tool", "gpu-qualification", "verify",
                                       "--input-root", ".")
        self.assertEqual(status, 1, out)
        self.assertIn("untrusted bytes", err)

    def test_free_form_arguments_are_refused(self) -> None:
        self.grant()
        status, out, err = self.invoke("tool", "gpu-qualification", "verify", "extra")
        self.assertEqual(status, 1, out + err)
        self.assertIn("takes no free-form arguments", err)

    def test_an_escaping_output_path_is_refused(self) -> None:
        self.grant()
        status, out, err = self.invoke("tool", "gpu-qualification", "verify",
                                       "--input-root", ".", "--out", "../escape.json")
        self.assertEqual(status, 1, out + err)
        self.assertIn("must stay inside the workspace", err)


class CompositionTests(FixtureCase):
    """The pack's documents compose, and none of them claims new authority."""

    def setUp(self) -> None:
        super().setUp()
        self.grant()

    def test_the_declared_documents_compose_with_no_refusals(self) -> None:
        workspace, composed = self.composed()
        self.assertEqual(composed.inventory.refusals(), ())
        self.assertEqual([(c.kind, c.id) for c in composed.contributions("gpu-qualification")],
                         [("readers", "gpu-qualification"),
                          ("views", "gpu-qualification"),
                          ("tools", "gpu-qualification"),
                          ("checks", CHECK_ID)])
        documents = self.documents(workspace, composed)
        mine = {d.relative.as_posix(): d for d in documents
                if d.origin == "pack:gpu-qualification"}
        self.assertEqual(sorted(mine),
                         ["readers/gpu-qualification.md", "views/gpu-qualification.md"])
        for document in mine.values():
            self.assertEqual(document.kind, "reference")
            self.assertTrue(document.description.strip(),
                            f"{document.relative} declares no description")

    def test_composing_the_pack_writes_no_state_of_its_own(self) -> None:
        def tree() -> dict[str, str]:
            return {path.relative_to(self.root).as_posix(): digest_of(path)
                    for path in sorted(self.root.rglob("*")) if path.is_file()}
        before = tree()
        self.composed()
        self.assertEqual(tree(), before, "composition wrote state of its own")
        self.assertFalse((self.root / "tasks.md").exists(),
                         "the pack or its composition created a task list")

    def test_this_repository_does_not_select_the_pack(self) -> None:
        """The pack ships declared data only; nothing adopts it here."""
        declaration = ROOT / "otto.toml"
        if declaration.is_file():
            self.assertNotIn('"gpu-qualification"', declaration.read_text(encoding="utf-8"))
        self.assertFalse((ROOT / "bindings" / "gpu-qualification").exists())

    def test_a_binding_answer_validates_against_the_declared_schema(self) -> None:
        (binding,) = load_pack(PACK).bindings
        schema = json.loads((PACK / binding.schema).read_text(encoding="utf-8"))
        answer = {"candidate": {"app": "astrid", "model": "h3_av",
                                "build": CANDIDATE_BUILD, "image": "sha256:9f0c"},
                  "required_cells": list(REQUIRED),
                  "baseline": {"build": BASELINE_BUILD, "image": "sha256:4d2b"},
                  "cleanup": {"required": True}}
        self.assertEqual(adaptations.validate(answer, schema), ())
        for broken in ({key: value for key, value in answer.items() if key != "cleanup"},
                       {**answer, "candidate": {"app": "astrid"}},
                       {**answer, "required_cells": [1, 2]},
                       {**answer, "required_cells": ["Runpod Slot"]},
                       {**answer, "cleanup": {"required": "yes"}}):
            self.assertNotEqual(adaptations.validate(broken, schema), (),
                                f"a false answer passed: {broken}")


if __name__ == "__main__":
    unittest.main()
