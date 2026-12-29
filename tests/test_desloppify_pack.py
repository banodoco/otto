"""PK-14: prove the flagship Desloppify example pack, offline and deterministically.

The pack is ``packs/desloppify/`` (route ``X``). Everything here runs against the
pack's own shipped state directory - ``policy.toml``, ``findings.json``,
``board.toml``, ``items.json`` - plus one throwaway workspace in a temp dir: no
network, no credential, no timer, no publication, no adoption of this repository
and no ``tasks.md`` tick is reached.

Owner decision D-2 is the contract this test defends: the pack **declares**, a
workspace adopts. So every claim below is asserted against the installed
mechanism - the manifest loader, the composed inventory, the out-of-process tool
runner and the check core - and never restated from the pack's own prose.

What each class proves:

* :class:`PackSurfaceTests` - the manifest is exactly what it claims, read by
  name, and the declared command is shipped executable.
* :class:`PackCheckVerbTests` - ``otto packs check`` accepts the pack and still
  refuses the three governed review operations by name.
* :class:`MeasuredBaselineTests` - the ratchet floor is **measured** by running
  the tool, then compared against ``.otto/ratchet.toml``; the below-floor and
  floor-change refusals are exercised against the installed check core.
* :class:`ProjectedBoardTests` - the projected board carries one contiguous
  guarded ``triaged -> red -> fixing -> verified -> landed`` chain over four
  rolling fences, and refuses a malformed board, ledger or policy by name.
* :class:`DeclaredToolTests` - the tool is offline by construction (its imports
  are all standard-library, it names no socket, timer or credential, and its
  reads are all declared), and it refuses a state directory that escapes its
  input root.
* :class:`RunnerSmokeTests` - a real ``otto tool desloppify`` run through
  :mod:`otto.tool_runner` in a temp workspace writes the record ``otto check``
  reads, and the declared check passes on it.
* :class:`ToolRefusalTests` - ungranted tool, wrong bytes, undeclared operation,
  free-form argument, escaping output path and escaping input root.
* :class:`ObligationRoutingTests` and :class:`TriageOnlyTests` - the generic
  ``deslop-sweep-due`` obligation routes to exactly one owner, keeps its durable
  clock across reads, and is genuinely optional.
* :class:`AppliedPassTests` - an applied pass whose recorded ``facts``/``chunk``
  inputs are unchanged raises no drift obligation (PK-15-F1).
* :class:`CompositionTests` - the two workstreams, the declared reader and view,
  the board and the binding compose with no refusals and no new authority.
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

from otto import adaptations, checks, pack_cli, tool_runner
from otto.checks import recorded_results
from otto.cli import main
from otto.config import load_workspace
from otto.inventory import compose_workspace
from otto.pack_manifest import (RATCHET_PATH, declared_checks, declared_items,
                                load_pack, pack_digest, ratchet_scope,
                                ratchet_state)
from otto.skills.documents import discover_documents

ROOT = Path(__file__).resolve().parents[1]
PACK = ROOT / "packs" / "desloppify"
TOOL = PACK / "tools" / "desloppify"
STATE = PACK / "state"

#: The minimal base pack the stacked desloppify pack requires. It is *not* part
#: of this pack: ``requires.packs`` names it and never activates it.
DELIVERY = ('version = 1\nid = "delivery"\nname = "Delivery"\napplies_to = "*"\n'
            'bindings = []\n')

#: The measured baseline: the numbers this pack's own tool reports for the state
#: it ships. Never read from the paragraph that records them - measured here.
MEASURED = 84.0
STRICT = 78.0
THRESHOLD = 80.0
STALE = 70.0

#: The one guarded progression the projected board must carry, and its guards.
PROGRESSION = ("triaged", "red", "fixing", "verified", "landed")
GUARDS = ("detector-reproduces-on-pinned-commit",
          "failing-check-committed-before-production-edit",
          "focused-proof-green-on-combined-head",
          "independent-review-accept")
FENCES = ("fence-reproduce", "fence-red-before-fix",
          "fence-proof-on-combined-head", "fence-independent-review")

#: The one generic obligation this pack declares (proved here, moved out of PK-9a).
OBLIGATION = "obligation:desloppify:deslop-sweep-due:weekly"
OWNER = "sweep-coordinator"

CHECK_ID = "objective-score"
RECORD = ".otto/checks/desloppify/objective-score.json"

WORKSPACE = """version = 1

[workspace]
name = "deslop-fixture"
skill_namespace = "deslop-"

[[packs]]
id = "delivery"
origin = "local"
path = ".otto/packs/delivery"

[[packs]]
id = "desloppify"
origin = "local"
path = ".otto/packs/desloppify"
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


def run_document(operation: str, *argv: str) -> tuple[int, str, str, dict]:
    """Run a declared operation with ``--out`` and return the document it wrote.

    The command's stdout carries only a summary, so the whole record is read
    from the declared output path - exactly the path ``otto check`` reads.
    """
    with tempfile.TemporaryDirectory() as temporary:
        record = Path(temporary) / "record.json"
        status, out, err = run_tool_script(operation, *argv, "--out", str(record))
        self_document = (json.loads(record.read_text(encoding="utf-8"))
                         if record.is_file() else None)
    return status, out, err, self_document


def digest_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def state_copy(destination: Path) -> Path:
    """A writable copy of the pack's shipped state, so a refusal can be proved."""
    shutil.copytree(STATE, destination)
    return destination


class PackSurfaceTests(unittest.TestCase):
    """The manifest is read by name, exactly as the pack claims it is."""

    def setUp(self) -> None:
        self.manifest = load_pack(PACK)

    def test_the_manifest_is_the_declared_universal_stacked_pack(self) -> None:
        manifest = self.manifest
        self.assertEqual(manifest.version, 1)
        self.assertEqual(manifest.id, "desloppify")
        self.assertEqual(manifest.name, "Desloppify")
        self.assertEqual(manifest.applies_to, ("*",))
        self.assertEqual(manifest.requires_capabilities,
                         ("releases", "checks", "boards"))
        self.assertEqual(manifest.requires_packs, ("delivery",))

    def test_one_optional_role_and_two_workstreams(self) -> None:
        items = declared_items(self.manifest)
        self.assertEqual([item for item in items if item["kind"] == "roles"],
                         [{"kind": "roles", "id": OWNER}])
        self.assertEqual(sorted(item["id"] for item in items
                                if item["kind"] == "workstreams"),
                         ["desloppify-sweep", "desloppify-triage"])
        self.assertEqual(self.manifest.contributes["workstreams"], {
            "desloppify-triage": {"source": "workstreams/desloppify-triage.md"},
            "desloppify-sweep": {"source": "workstreams/desloppify-sweep.md"}})

    def test_one_generic_obligation_routed_to_the_one_contributed_role(self) -> None:
        self.assertEqual(self.manifest.contributes["obligations"],
                         [{"id": "deslop-sweep-due", "role": OWNER,
                           "due": "weekly", "clear": "sweep-item-landed"}])
        self.assertEqual([item["id"] for item in declared_items(self.manifest)
                          if item["kind"] == "obligations"],
                         ["deslop-sweep-due"])

    def test_the_declared_reader_view_board_and_check(self) -> None:
        contributes = self.manifest.contributes
        self.assertEqual(contributes["readers"],
                         {"deslop-findings": {"source": "readers/deslop-findings.md"}})
        self.assertEqual(contributes["views"],
                         {"deslop-board": {"source": "views/deslop-board.md"}})
        self.assertEqual(contributes["boards"],
                         {"deslop-sweep": {"source": "state/board.toml"}})
        (check,) = declared_checks(contributes, pack="desloppify")
        self.assertEqual((check.id, check.kind, check.operation),
                         (CHECK_ID, "provider_call", "scan"))
        self.assertEqual((check.floor, check.direction), (MEASURED, "raise"))

    def test_the_declared_tool_and_the_one_binding(self) -> None:
        (tool,) = tool_runner.declared_tools(self.manifest.contributes, pack="desloppify")
        self.assertEqual(tool.id, "desloppify")
        self.assertEqual(tool.operations, ("scan", "report", "board"))
        (binding,) = self.manifest.bindings
        self.assertEqual((binding.id, binding.instructions, binding.schema, binding.proof),
                         ("deslop-policy", "adapt/find-deslop-policy.md",
                          "schemas/policy.json", "measured-by-desloppify-scan"))
        self.assertTrue((PACK / binding.schema).is_file())

    def test_the_declared_command_is_shipped_and_executable(self) -> None:
        self.assertTrue(TOOL.is_file())
        self.assertTrue(TOOL.stat().st_mode & 0o111,
                        "the declared command is not executable")

    def test_the_pack_declares_no_new_authority(self) -> None:
        """A pack contributes selection and data, never a queue, step or scheduler."""
        for kind in ("extensions", "queues", "schedules", "permissions", "agents"):
            self.assertNotIn(kind, self.manifest.contributes,
                             f"the pack declares {kind!r}, which no pack may")
        self.assertEqual(sorted(self.manifest.contributes),
                         ["boards", "checks", "obligations", "readers", "roles",
                          "tools", "views", "workstreams"])
        # The coordinator's authority is a delegation to the roles that already
        # exist: it adds no queue, and it cannot admit work by itself.
        role = (PACK / "roles" / f"{OWNER}.md").read_text(encoding="utf-8")
        for existing in ("Orchestrator", "Manager", "Worker"):
            self.assertIn(existing, role)
        self.assertIn("holds no permission the Orchestrator, Manager", role)
        self.assertIn("only a guarded Otto intake transition admits a finding", role)
        self.assertEqual([name for name in ("QUEUE_FILE", "tasks.md")
                          if name in self.manifest.contributes], [])

    def test_the_pack_ships_no_answer_of_its_own(self) -> None:
        self.assertFalse((PACK / "bindings").exists(),
                         "the pack must not ship a binding answer")


class PackCheckVerbTests(unittest.TestCase):
    """``otto packs check`` accepts this pack and still refuses review operations."""

    def invoke(self, *argv: str):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err), quiet_children():
            status = main(["--root", str(ROOT), *argv])
        return status, out.getvalue(), err.getvalue()

    def test_the_check_verb_passes_on_the_pack(self) -> None:
        status, out, err = self.invoke("packs", "check", "packs/desloppify")
        self.assertEqual((status, err), (0, ""))
        self.assertRegex(out, rf"^desloppify v1: ok \({pack_digest(PACK)[:12]}\)$")

    def test_the_check_verb_reports_the_declared_surface_as_json(self) -> None:
        status, out, err = self.invoke("packs", "check", "packs/desloppify", "--json")
        self.assertEqual((status, err), (0, ""))
        payload = json.loads(out)
        self.assertEqual(payload["id"], "desloppify")
        self.assertEqual(payload["requires"]["packs"], ["delivery"])
        self.assertEqual(payload["requires"]["capabilities"],
                         ["releases", "checks", "boards"])
        self.assertEqual(payload["bindings"], ["deslop-policy"])
        self.assertEqual(payload["digest"], pack_digest(PACK))

    def test_the_three_governed_review_operations_are_refused_by_name(self) -> None:
        for flag in ("--run-batches", "--external-start", "--external-submission"):
            status, out, err = self.invoke("packs", "check", "packs/desloppify", flag)
            self.assertEqual(status, 1, flag)
            self.assertIn("forbidden operation", err)
            self.assertIn("a pack may not run or submit a blind review", err)


class MeasuredBaselineTests(unittest.TestCase):
    """The ratchet baseline is measured by running the tool, never assumed."""

    def test_the_paths_the_contract_names_are_the_paths_shipped(self) -> None:
        self.assertEqual(RATCHET_PATH, ".otto/ratchet.toml")
        self.assertTrue((PACK / RATCHET_PATH).is_file())

    def test_the_baseline_is_measured_by_running_the_declared_tool(self) -> None:
        status, out, err = run_tool_script("scan", "--root", str(PACK))
        self.assertEqual((status, err), (0, ""), out + err)
        summary = json.loads(out)
        self.assertEqual(summary["score"], MEASURED)
        self.assertEqual(summary["strict_score"], STRICT)

        state, problems = ratchet_state(PACK)
        self.assertEqual(list(problems), [], problems)
        self.assertEqual(state, {"desloppify": {CHECK_ID: MEASURED}},
                         "the recorded floor is not the measured score")

    def test_the_measured_score_satisfies_the_declared_threshold(self) -> None:
        status, out, err, document = run_document("scan", "--root", str(PACK))
        self.assertEqual((status, err), (0, ""), out + err)
        self.assertEqual(document["threshold"], THRESHOLD)
        self.assertEqual(document["score"], MEASURED)
        self.assertGreaterEqual(document["score"], THRESHOLD)
        self.assertEqual(document["stats"], {"total": 23, "open": 3, "resolved": 20})
        self.assertEqual(document["zone_distribution"],
                         {"mechanical": 10, "subjective": 5, "holistic": 3, "test": 5})
        self.assertEqual(document["policy"]["threshold"], THRESHOLD)

    def test_the_declared_check_passes_on_the_measured_document(self) -> None:
        (check,) = declared_checks(load_pack(PACK).contributes, pack="desloppify")
        status, out, err, document = run_document("scan", "--root", str(PACK))
        self.assertEqual((status, err), (0, ""), out + err)
        self.assertEqual(document["operation"], "scan")
        self.assertEqual(checks.evaluate_document(check, json.dumps(document)), [])

    def test_a_score_below_the_floor_is_a_finding(self) -> None:
        (check,) = declared_checks(load_pack(PACK).contributes, pack="desloppify")
        self.assertEqual(checks.evaluate_document(check, json.dumps({"score": STALE})), [
            f"desloppify.{CHECK_ID}: objective_score 70 is below the floor 84 "
            f"[{checks.BELOW_FLOOR}]"])
        self.assertEqual(checks.evaluate_document(check, json.dumps({"timed_out": True})),
                         ["desloppify.objective-score: provider call timed out [timeout]"])

    def test_lowering_the_recorded_floor_needs_a_bound_owner_approval(self) -> None:
        (check,) = declared_checks(load_pack(PACK).contributes, pack="desloppify")
        self.assertEqual(
            checks.evaluate_check(check, {"score": MEASURED}, baseline=90.0),
            [f"desloppify.{CHECK_ID}: objective_score 84 lowers the ratchet from 90; "
             f"a bound owner approval naming desloppify.{CHECK_ID} 90->84 is required "
             f"[{checks.OWNER_APPROVAL_REQUIRED}]"])
        self.assertEqual(ratchet_scope("desloppify", CHECK_ID, 90.0, THRESHOLD),
                         "desloppify.objective-score:90->80")

    def test_the_verb_refuses_to_walk_the_floor_down_and_writes_nothing(self) -> None:
        """Free text is never an authority: with no host-attested record, no write."""
        with tempfile.TemporaryDirectory() as temporary:
            adopter = Path(temporary).resolve() / "adopter"
            (adopter / ".otto").mkdir(parents=True)
            shutil.copy(PACK / RATCHET_PATH, adopter / RATCHET_PATH)
            before = (adopter / RATCHET_PATH).read_text(encoding="utf-8")
            done = subprocess.run(
                (sys.executable, "-B", "-m", "otto.cli", "--root", str(adopter),
                 "packs", "ratchet", "desloppify", CHECK_ID, "--floor", str(THRESHOLD)),
                cwd=str(ROOT), capture_output=True, text=True)
            self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
            self.assertIn("needs a broker-verified owner approval", done.stderr)
            self.assertEqual((adopter / RATCHET_PATH).read_text(encoding="utf-8"),
                             before, "a refused floor change wrote the ratchet")


class ProjectedBoardTests(unittest.TestCase):
    """The projected board is one guarded chain over four rolling fences."""

    def board(self, root: Path) -> tuple[int, str, str, dict]:
        return run_document("board", "--root", str(root))

    def read(self, root: Path) -> dict:
        status, out, err, document = self.board(root)
        self.assertEqual((status, err), (0, ""), out + err)
        return document

    def test_the_projection_is_read_only_and_carries_the_four_guarded_fences(self) -> None:
        projection = self.read(PACK)
        self.assertIs(projection["writable"], False)
        self.assertEqual(projection["slots"], 4)
        self.assertEqual(projection["entry"], "triaged")
        self.assertEqual(projection["terminal"], "landed")
        self.assertEqual(tuple(projection["progression"]), PROGRESSION)
        self.assertEqual(tuple(fence["id"] for fence in projection["fences"]), FENCES)
        self.assertEqual(tuple(fence["guard"] for fence in projection["fences"]), GUARDS)
        self.assertEqual([fence["slot"] for fence in projection["fences"]], [1, 2, 3, 4])
        self.assertEqual([(fence["from"], fence["to"]) for fence in projection["fences"]],
                         list(zip(PROGRESSION, PROGRESSION[1:])))
        self.assertEqual(projection["counts"],
                         {"triaged": 1, "red": 1, "fixing": 1, "verified": 0,
                          "landed": 2})
        self.assertEqual(projection["open"], 3)
        self.assertEqual(projection["free_slots"], 1)

    def test_the_summary_line_names_the_progression_and_the_free_slots(self) -> None:
        status, out, err, _ = self.board(PACK)
        self.assertEqual((status, err), (0, ""), out)
        summary = json.loads(out)
        self.assertEqual(summary["operation"], "board")
        self.assertEqual(summary["fences"], 4)
        self.assertEqual(summary["free_slots"], 1)
        self.assertEqual(summary["progression"], list(PROGRESSION))

    def test_every_declared_item_sits_in_one_fenced_state(self) -> None:
        """The dossiers ``attempts/<item>.md`` are per item, and per fence."""
        items = json.loads((STATE / "items.json").read_text(encoding="utf-8"))
        self.assertEqual([item["id"] for item in items],
                         ["S-0001", "S-0002", "S-0003", "S-0004", "S-0005"])
        for item in items:
            self.assertIn(item["state"], PROGRESSION)
            self.assertIn(item["fence"], FENCES)
            self.assertIsInstance(item["attempts"], int)
            self.assertGreaterEqual(item["attempts"], 0)
            self.assertTrue(item["title"].strip())
        self.assertEqual([(item["state"], item["fence"]) for item in items[:3]],
                         [("triaged", FENCES[0]), ("red", FENCES[1]),
                          ("fixing", FENCES[2])])

    def _refused(self, operation: str, mutate) -> str:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve() / "workspace"
            state = state_copy(root / "state")
            mutate(state)
            status, out, err = run_tool_script(operation, "--root", str(root))
            self.assertEqual(status, 4, out + err)
            self.assertIn("desloppify:", err)
            return err

    def test_a_writable_board_is_refused(self) -> None:
        def mutate(state: Path) -> None:
            path = state / "board.toml"
            path.write_text(path.read_text(encoding="utf-8")
                            .replace("writable = false", "writable = true"),
                            encoding="utf-8")
        self.assertIn("must declare writable = false", self._refused("board", mutate))

    def test_a_transition_with_no_guard_is_refused(self) -> None:
        def mutate(state: Path) -> None:
            path = state / "board.toml"
            path.write_text(path.read_text(encoding="utf-8")
                            .replace('guard = "detector-reproduces-on-pinned-commit"\n',
                                     ""), encoding="utf-8")
        self.assertIn("carries no guard", self._refused("board", mutate))

    def test_a_progression_that_is_not_one_contiguous_chain_is_refused(self) -> None:
        def mutate(state: Path) -> None:
            path = state / "board.toml"
            path.write_text(path.read_text(encoding="utf-8")
                            .replace('from = "fixing"\nto = "verified"',
                                     'from = "red"\nto = "verified"'), encoding="utf-8")
        self.assertIn("leaves", self._refused("board", mutate))

    def test_a_fifth_fence_for_four_slots_is_refused(self) -> None:
        def mutate(state: Path) -> None:
            path = state / "board.toml"
            path.write_text(path.read_text(encoding="utf-8").replace(
                'guard = "independent-review-accept"\n',
                'guard = "independent-review-accept"\n\n[[moves]]\n'
                'id = "fence-extra"\nfrom = "landed"\nto = "landed"\nslot = 5\n'
                'guard = "a-fifth-guard"\n'), encoding="utf-8")
        self.assertIn("one guarded fence per slot is required",
                      self._refused("board", mutate))

    def test_more_open_items_than_rolling_slots_is_refused(self) -> None:
        def mutate(state: Path) -> None:
            path = state / "items.json"
            items = json.loads(path.read_text(encoding="utf-8"))
            items.append({**items[0], "id": "S-0006", "state": "triaged"})
            items.append({**items[0], "id": "S-0007", "state": "red"})
            path.write_text(json.dumps(items, indent=2) + "\n", encoding="utf-8")
        self.assertIn("refuses more work than it can carry",
                      self._refused("board", mutate))

    def test_an_undeclared_item_state_is_refused(self) -> None:
        def mutate(state: Path) -> None:
            path = state / "items.json"
            items = json.loads(path.read_text(encoding="utf-8"))
            items[0]["state"] = "in-review"
            path.write_text(json.dumps(items, indent=2) + "\n", encoding="utf-8")
        self.assertIn("is not a declared status", self._refused("board", mutate))

    def test_a_weight_for_an_undeclared_zone_is_refused(self) -> None:
        def mutate(state: Path) -> None:
            path = state / "policy.toml"
            path.write_text(path.read_text(encoding="utf-8").replace(
                "holistic = 5, test = 2 }",
                "holistic = 5, test = 2, performance = 9 }"), encoding="utf-8")
        self.assertIn("weights an undeclared zone", self._refused("scan", mutate))

    def test_a_non_positive_weight_is_refused(self) -> None:
        def mutate(state: Path) -> None:
            path = state / "policy.toml"
            path.write_text(path.read_text(encoding="utf-8")
                            .replace("subjective = 3", "subjective = 0"),
                            encoding="utf-8")
        self.assertIn("must be a positive integer", self._refused("scan", mutate))

    def test_a_malformed_finding_row_is_refused_by_name(self) -> None:
        def mutate(state: Path) -> None:
            path = state / "findings.json"
            rows = json.loads(path.read_text(encoding="utf-8"))
            rows[3].pop("detector")
            path.write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8")
        self.assertIn("findings.json[3] is missing 'detector'",
                      self._refused("scan", mutate))

    def test_an_undeclared_finding_zone_is_refused(self) -> None:
        def mutate(state: Path) -> None:
            path = state / "findings.json"
            rows = json.loads(path.read_text(encoding="utf-8"))
            rows[2]["zone"] = "vibes"
            path.write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8")
        self.assertIn("zone 'vibes' is not one of", self._refused("scan", mutate))


class DeclaredToolTests(unittest.TestCase):
    """The tool is offline by construction, not by convention."""

    def module(self) -> ast.Module:
        return ast.parse(TOOL.read_text(encoding="utf-8"))

    def test_the_tool_imports_only_the_standard_library(self) -> None:
        imported: set[str] = set()
        for node in ast.walk(self.module()):
            if isinstance(node, ast.Import):
                imported.update(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                imported.add(node.module or "")
        self.assertEqual(imported, {"__future__", "argparse", "json", "sys",
                                    "tomllib", "pathlib"},
                         "the declared command imports outside its offline set")

    def test_the_tool_names_no_socket_timer_or_credential(self) -> None:
        """Comments and prose may say "socket"; no *code* may reach for one."""
        tree = self.module()
        names = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
        attributes = {node.attr for node in ast.walk(tree)
                      if isinstance(node, ast.Attribute)}
        roots = {node.value.id for node in ast.walk(tree)
                 if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)}
        used = names | attributes | roots
        for forbidden in ("os", "socket", "urllib", "requests", "subprocess",
                          "threading", "time", "environ", "expanduser", "home",
                          "getenv", "system"):
            self.assertNotIn(forbidden, used,
                             f"the declared command reaches for {forbidden!r}")

    def test_the_tool_reads_only_its_declared_inputs_and_writes_only_its_outputs(self) -> None:
        source = TOOL.read_text(encoding="utf-8")
        self.assertEqual(set(re.findall(r'state / "([^"]+)"', source)),
                         {"policy.toml", "findings.json", "board.toml", "items.json"})
        self.assertEqual(source.count("write_text("), 1,
                         "the only write is the declared --out path")
        self.assertIn("for target in args.out:", source)
        self.assertRegex(source, r"desloppify \w+ +--root <dir> \[--out <path>\]")

    def test_the_three_operations_are_deterministic(self) -> None:
        for operation in ("scan", "report", "board"):
            first = run_document(operation, "--root", str(PACK))
            second = run_document(operation, "--root", str(PACK))
            self.assertEqual((first[0], first[2], first[3]),
                             (second[0], second[2], second[3]), operation)
            self.assertEqual(first[0], 0)
            self.assertEqual(first[2], "")

    def test_report_normalises_the_ledger_and_admits_nothing(self) -> None:
        status, out, err, document = run_document("report", "--root", str(PACK))
        self.assertEqual((status, err), (0, ""), out + err)
        self.assertEqual(document["operation"], "report")
        self.assertEqual(document["counts"], {"total": 23,
                                              "by_state": {"fixed": 19, "open": 3,
                                                           "wontfix": 1}})
        for record in document["records"]:
            self.assertEqual(sorted(record), ["detector", "id", "path", "severity",
                                              "source_identity", "state", "symbol",
                                              "zone"])
            self.assertIn(":", record["source_identity"])
        self.assertNotIn("tasks", json.dumps(document))

    def test_a_missing_declared_input_is_refused_by_name(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            status, out, err = run_tool_script("scan", "--root", temporary)
        self.assertEqual(status, 4)
        self.assertIn("missing declared input", err)
        self.assertIn("policy.toml", err)

    def test_a_state_directory_that_escapes_the_input_root_is_refused(self) -> None:
        status, out, err = run_tool_script("scan", "--root", str(PACK),
                                           "--state", "../elsewhere")
        self.assertEqual(status, 2, out + err)
        self.assertIn("must be a relative path inside the input root", err)
        absolute = run_tool_script("scan", "--root", str(PACK), "--state", str(STATE))
        self.assertEqual(absolute[0], 2, absolute[1] + absolute[2])
        empty = run_tool_script("scan", "--root", str(PACK), "--state", "  ")
        self.assertEqual(empty[0], 2, empty[1] + empty[2])

    def test_a_state_directory_named_dot_reads_the_root_itself(self) -> None:
        status, out, err = run_tool_script("scan", "--root", str(STATE), "--state", ".")
        self.assertEqual((status, err), (0, ""), out + err)
        self.assertEqual(json.loads(out)["score"], MEASURED)

    def test_an_undeclared_operation_is_refused(self) -> None:
        status, out, err = run_tool_script("frobnicate", "--root", str(PACK))
        self.assertEqual(status, 2, out + err)
        self.assertIn("invalid choice", err)


class FixtureCase(unittest.TestCase):
    """One throwaway workspace: the vendored pack, its state and its trust ref."""

    select: tuple[str, ...] = ()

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
        shutil.copytree(PACK, packs / "desloppify")
        (packs / "delivery").mkdir(parents=True)
        (packs / "delivery" / "pack.toml").write_text(DELIVERY, encoding="utf-8")
        shutil.copytree(STATE, self.root / "state")
        self.vendored = packs / "desloppify"

    def write_workspace(self) -> None:
        text = WORKSPACE
        if self.select:
            text += "select = [%s]\n" % ", ".join(f'"{name}"' for name in self.select)
        (self.root / "otto.toml").write_text(text, encoding="utf-8")

    def grant(self, *, digest: str | None = None, tool: str = "desloppify",
              operations: str = '["scan", "report", "board"]') -> None:
        """A ref-only grant for exactly these bytes, committed so it is trusted."""
        (self.root / ".otto" / "trust.toml").write_text(
            "schema = 1\n\n[[grant]]\n"
            f'tool = "{tool}"\npack = "desloppify"\norigin = "local"\n'
            f'sha256 = "{digest or pack_digest(self.vendored)}"\n'
            f'executable = "{self.vendored / "tools" / "desloppify"}"\n'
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
    """A real ``otto tool desloppify`` run, through the runner, in a temp dir."""

    def setUp(self) -> None:
        super().setUp()
        self.grant()

    def declared_check(self):
        declaration = load_pack(self.vendored)
        (check,) = declared_checks(declaration.contributes, pack=declaration.id)
        return check

    def test_scan_through_the_runner_writes_the_record_the_check_reads(self) -> None:
        status, out, err = self.invoke("tool", "desloppify", "scan",
                                       "--input-root", ".", "--out", RECORD, "--json")
        self.assertEqual((status, err), (0, ""), out + err)
        self.assertEqual(json.loads(out),
                         {"tool": "desloppify", "operation": "scan", "root": ".",
                          "outputs": [RECORD], "exit": 0})

        text = (self.root / RECORD).read_text(encoding="utf-8")
        document = json.loads(text)
        self.assertEqual(document["operation"], "scan")
        self.assertEqual(document["score"], MEASURED)
        self.assertEqual((self.root / RECORD).parent.parts[-1], "desloppify")
        # ``otto check`` reads it back at exactly that path, and it passes.
        self.assertEqual(recorded_results(self.root, "desloppify"), {CHECK_ID: text})
        self.assertEqual(checks.evaluate_document(self.declared_check(), text), [])

    def test_report_and_board_run_through_the_runner(self) -> None:
        report = "desloppify-report.json"
        status, out, err = self.invoke("tool", "desloppify", "report",
                                       "--input-root", ".", "--out", report)
        self.assertEqual((status, err), (0, ""), out + err)
        self.assertEqual(out.strip(), "desloppify report: exit 0")
        document = json.loads((self.root / report).read_text(encoding="utf-8"))
        self.assertEqual(document["counts"]["total"], 23)

        board = "desloppify-board.json"
        status, out, err = self.invoke("tool", "desloppify", "board",
                                       "--input-root", ".", "--out", board, "--json")
        self.assertEqual((status, err), (0, ""), out + err)
        self.assertEqual(json.loads(out)["exit"], 0)
        projection = json.loads((self.root / board).read_text(encoding="utf-8"))
        self.assertEqual(tuple(projection["progression"]), PROGRESSION)
        self.assertEqual(projection["free_slots"], 1)

    def test_the_runner_builds_the_only_argv_and_environment_a_tool_sees(self) -> None:
        declaration = tool_runner.declared_tools(load_pack(self.vendored).contributes,
                                                 pack="desloppify")[0]
        calls: list[tuple] = []

        def spawn(argv, *, env, cwd):
            calls.append((argv, env, cwd))
            return 0

        status = tool_runner.run_tool(
            "desloppify", "scan", declared=declaration, pack_root=self.vendored,
            workspace=self.root, root=".", outputs=(RECORD,),
            environ={"PATH": "/usr/bin", "VIRTUAL_ENV": "/venv", "GITHUB_TOKEN": "x",
                     "PYTHONPATH": "/tmp", "HOME": "/home/x", "LANG": "C.UTF-8"},
            spawn=spawn)
        self.assertEqual(status, 0)
        (argv, env, cwd), = calls
        self.assertEqual(argv, (str(self.vendored / "tools" / "desloppify"), "scan",
                                "--root", ".", "--out", RECORD))
        self.assertEqual(cwd, str(self.root))
        self.assertLessEqual(set(env), set(tool_runner.ENV_ALLOWLIST))
        for leaked in ("VIRTUAL_ENV", "GITHUB_TOKEN", "PYTHONPATH"):
            self.assertNotIn(leaked, env, "the child environment leaked a variable")

    def test_the_composed_workspace_takes_the_whole_pack(self) -> None:
        _, composed = self.composed()
        self.assertEqual(composed.inventory.refusals(), ())
        self.assertEqual([(c.kind, c.id) for c in composed.contributions("desloppify")],
                         [("roles", OWNER),
                          ("workstreams", "desloppify-sweep"),
                          ("workstreams", "desloppify-triage"),
                          ("readers", "deslop-findings"),
                          ("views", "deslop-board"),
                          ("boards", "deslop-sweep"),
                          ("obligations", "deslop-sweep-due"),
                          ("tools", "desloppify"),
                          ("checks", CHECK_ID)])
        self.assertEqual([c.id for c in composed.inventory.contributions("boards")],
                         ["deslop-sweep"])


class ToolRefusalTests(FixtureCase):
    """Every refusal ``otto tool desloppify`` can reach, one at a time."""

    def test_an_ungranted_tool_is_refused_before_any_process(self) -> None:
        self.commit("no grant")
        status, out, err = self.invoke("tool", "desloppify", "scan", "--input-root", ".")
        self.assertEqual(status, 1, out)
        self.assertIn("untrusted tool", err)
        self.assertIn("trust grant is missing", err)

    def test_an_empty_grant_refuses_every_tool(self) -> None:
        (self.root / ".otto" / "trust.toml").write_text(
            "schema = 1\ngrant = []\n", encoding="utf-8")
        self.commit("empty grant")
        status, out, err = self.invoke("tool", "desloppify", "scan", "--input-root", ".")
        self.assertEqual(status, 1, out)
        self.assertIn("untrusted tool", err)

    def test_byte_mismatched_pack_bytes_are_refused(self) -> None:
        self.grant(digest="0" * 64)
        status, out, err = self.invoke("tool", "desloppify", "scan", "--input-root", ".")
        self.assertEqual(status, 1, out)
        self.assertIn("untrusted bytes", err)
        self.assertIn(pack_digest(self.vendored), err)

    def test_a_grant_narrowed_to_other_operations_is_refused(self) -> None:
        self.grant(operations='["board"]')
        status, out, err = self.invoke("tool", "desloppify", "scan", "--input-root", ".")
        self.assertEqual(status, 1, out)
        self.assertIn("operation not declared", err)
        self.assertIn("approves ['board']", err)

    def test_an_undeclared_operation_is_refused_even_when_granted(self) -> None:
        self.grant(operations='["frobnicate"]')
        status, out, err = self.invoke("tool", "desloppify", "frobnicate",
                                       "--input-root", ".")
        self.assertEqual(status, 1, out)
        self.assertIn("operation not declared", err)

    def test_a_free_form_argument_is_refused(self) -> None:
        self.grant()
        status, out, err = self.invoke("tool", "desloppify", "scan", "--", "--force")
        self.assertEqual(status, 1, out)
        self.assertIn("takes no free-form arguments", err)

    def test_an_output_path_that_escapes_the_workspace_is_refused(self) -> None:
        self.grant()
        status, out, err = self.invoke("tool", "desloppify", "scan",
                                       "--input-root", ".", "--out", "../escape.json")
        self.assertEqual(status, 1, out)
        self.assertIn("output must stay inside the workspace", err)
        self.assertFalse((self.root.parent / "escape.json").exists())

    def test_an_input_root_that_escapes_the_workspace_is_refused(self) -> None:
        self.grant()
        status, out, err = self.invoke("tool", "desloppify", "scan",
                                       "--input-root", "/etc")
        self.assertEqual(status, 1, out)
        self.assertIn("root must stay inside the workspace", err)

    def test_an_unknown_tool_is_refused(self) -> None:
        self.grant()
        status, out, err = self.invoke("tool", "deslopify", "scan", "--input-root", ".")
        self.assertEqual(status, 1, out)
        self.assertIn("unknown tool", err)


class ObligationRoutingTests(FixtureCase):
    """The one generic obligation routes to exactly one owner."""

    def setUp(self) -> None:
        super().setUp()
        self.grant()

    def status(self, *extra: str) -> dict:
        status, out, err = self.invoke("packs", "status", "--json", *extra)
        self.assertEqual(status, 0, err)
        return json.loads(out)

    def test_the_sweep_obligation_routes_to_exactly_one_owner(self) -> None:
        workspace = self.workspace()
        raised = pack_cli._raised_obligations(self.root, workspace.config.packs,
                                              workspace.config)
        self.assertEqual([(item.pack, item.semantic, item.role)
                          for item in raised],
                         [("desloppify", "deslop-sweep-due", OWNER)])

        payload = self.status()
        self.assertEqual(len(payload["entries"]), 1, payload["entries"])
        (entry,) = payload["entries"]
        self.assertEqual(entry["obligation_id"], OBLIGATION)
        self.assertEqual(entry["owner_role"], OWNER)
        self.assertEqual(entry["subject"], "desloppify")
        self.assertEqual(entry["due_basis"], "declared")
        self.assertEqual(entry["escalation"], [])
        self.assertEqual(entry["escalated_from"], None)
        self.assertIsInstance(entry["evidence"], list)
        self.assertEqual(payload["held"], [])
        self.assertEqual(payload["escalated"], [])
        self.assertEqual(payload["declined"], [])

    def test_the_owner_is_named_in_the_contributed_role_set(self) -> None:
        _, composed = self.composed()
        roles = [c.id for c in composed.inventory.contributions("roles")]
        self.assertEqual(roles, [OWNER])
        self.assertEqual(self.status()["entries"][0]["owner_role"], OWNER)

    def test_the_durable_clock_survives_a_second_read(self) -> None:
        first = self.status("--now", "2026-12-28T00:00:00+00:00")
        second = self.status("--now", "2026-12-28T06:00:00+00:00")
        self.assertEqual([(e["obligation_id"], e["owner_role"], e["opened_at"])
                          for e in first["entries"]],
                         [(e["obligation_id"], e["owner_role"], e["opened_at"])
                          for e in second["entries"]])
        self.assertIsNotNone(first["entries"][0]["opened_at"])
        self.assertEqual(first["clock"], "2026-12-28T00:00:00+00:00")
        self.assertEqual(second["clock"], "2026-12-28T06:00:00+00:00")
        self.assertEqual(second["entries"][0]["overdue"], False)

    def test_a_repeated_read_at_the_same_instant_does_not_move_the_clock(self) -> None:
        self.status("--now", "2026-12-28T00:00:00+00:00")
        queue = self.root / ".otto" / "state" / "queue.toml"
        self.assertTrue(queue.is_file(), "the durable queue was not written")
        before = queue.read_text(encoding="utf-8")
        self.status("--now", "2026-12-28T00:00:00+00:00")
        self.assertEqual(queue.read_text(encoding="utf-8"), before,
                         "a repeated read at the same instant changed the queue")


class AppliedPassTests(FixtureCase):
    """PK-15-F1: an already-applied pass with unchanged inputs owes nothing.

    A shard's ``facts`` table records the pass's Facts-block and chunk digests
    *unprefixed* (``name = "facts"``, ``name = "chunk"``: contract §12), while the
    due core keys a fact as ``fact:<name>``. The two spellings name the same
    input, so ``otto packs status`` re-opens the pass only when one of them really
    moved — never as a permanent ``drift`` obligation for work already applied.
    """

    def applied_pass(self) -> "adaptations.Shard":
        """One applied pass, recorded by the real recorder: its shard and its PR."""
        target = self.root / "docs" / "deslop-scope.md"
        target.parent.mkdir(parents=True)
        target.write_text("# Scoring scope\n", encoding="utf-8")
        shard = adaptations.Shard(
            pack="desloppify", semantic="adopt-desloppify", state="applied",
            prior_revision="p" * 40, prior_digest="d" * 64,
            target_revision="t" * 40, approval="route:review-pending",
            bindings=(adaptations.BindingInputs(
                "deslop-policy",
                (adaptations.Input("binding:deslop-policy", "a" * 64),)),),
            spans=(adaptations.OwnedSpan(
                adaptations.OwnershipKey("desloppify", "adopt-desloppify", "main",
                                         "1", "1"),
                "docs/deslop-scope.md", 0, 16, before="", after="# Scoring scope\n",
                format="markdown"),),
            triggers=("select",))
        adaptations.record(self.root, shard, upstream="origin@v1 -> origin@v2")
        return adaptations.load_shard(self.root, "desloppify", "adopt-desloppify")

    def raised(self) -> list:
        workspace = self.workspace()
        return list(pack_cli._raised_obligations(self.root, workspace.config.packs,
                                                 workspace.config))

    def status(self) -> dict:
        status, out, err = self.invoke("packs", "status", "--json")
        self.assertEqual(status, 0, err)
        return json.loads(out)

    def test_an_applied_pass_with_unchanged_inputs_raises_no_drift_obligation(self):
        shard = self.applied_pass()
        self.assertEqual([item.name for item in shard.facts],
                         [adaptations.FACTS_FACT, adaptations.CHUNK_FACT])
        # The pack's declared sweep still routes; the applied pass owes nothing.
        self.assertEqual([item.semantic for item in self.raised()], ["deslop-sweep-due"])
        self.assertEqual([entry["obligation_id"] for entry in self.status()["entries"]],
                         [OBLIGATION])


class TriageOnlyTests(FixtureCase):
    """A workspace taking only ``desloppify-triage`` schedules no coordinator."""

    select = ("desloppify-triage",)

    def test_only_the_triage_workstream_is_activated(self) -> None:
        _, composed = self.composed()
        self.assertEqual(composed.inventory.refusals(), ())
        self.assertEqual([(c.kind, c.id) for c in composed.contributions("desloppify")],
                         [("workstreams", "desloppify-triage")])
        self.assertEqual(composed.inventory.contributions("roles"), ())
        self.assertEqual(composed.inventory.contributions("obligations"), ())

    def test_no_obligation_is_raised_so_no_coordinator_is_scheduled(self) -> None:
        workspace = self.workspace()
        self.assertEqual(list(pack_cli._raised_obligations(
            self.root, workspace.config.packs, workspace.config)), [])
        status, out, err = self.invoke("packs", "status", "--json")
        self.assertEqual(status, 0, err)
        payload = json.loads(out)
        self.assertEqual(payload["entries"], [])
        self.assertEqual(payload["held"], [])


class CompositionTests(FixtureCase):
    """The pack's documents compose, and none of them claims new authority."""

    def setUp(self) -> None:
        super().setUp()
        self.grant()

    def test_the_declared_documents_compose_with_no_refusals(self) -> None:
        workspace, composed = self.composed()
        self.assertEqual(composed.inventory.refusals(), ())
        documents = self.documents(workspace, composed)
        mine = {d.relative.as_posix(): d for d in documents
                if d.origin == "pack:desloppify"}
        self.assertEqual(sorted(mine),
                         ["readers/deslop-findings.md",
                          "roles/sweep-coordinator.md",
                          "views/deslop-board.md",
                          "workstreams/desloppify-sweep.md",
                          "workstreams/desloppify-triage.md"])
        self.assertEqual(mine["roles/sweep-coordinator.md"].kind, "role")
        self.assertEqual(mine["workstreams/desloppify-sweep.md"].kind, "workstream")
        self.assertEqual(mine["readers/deslop-findings.md"].kind, "reference")
        self.assertEqual(mine["views/deslop-board.md"].kind, "reference")
        for document in mine.values():
            self.assertTrue(document.description.strip(),
                            f"{document.relative} declares no description")
        # The binding's instruction is reachable where the manifest names it.
        self.assertTrue((PACK / "adapt" / "find-deslop-policy.md").is_file())

    def test_the_two_workstreams_are_triggered_procedures_for_the_owner(self) -> None:
        workspace, composed = self.composed()
        documents = self.documents(workspace, composed)
        workstreams = [d for d in documents
                       if d.kind == "workstream" and d.origin == "pack:desloppify"]
        self.assertEqual([d.relative.stem for d in workstreams],
                         ["desloppify-sweep", "desloppify-triage"])
        for document in workstreams:
            self.assertEqual(document.applies_to, (OWNER,))
            for section in ("## When to use", "## Outcome", "## Inputs",
                            "## Procedure", "## Completion"):
                self.assertIn(section, document.body)

    def test_the_role_is_a_delegation_and_the_protocol_is_declared(self) -> None:
        role = (PACK / "roles" / f"{OWNER}.md").read_text(encoding="utf-8")
        for section in ("## Responsibility", "## Authority", "## Handoff",
                        "## Red-first and `N -> X -> S`", "## Workstreams"):
            self.assertIn(section, role)
        protocol = (PACK / "references" / "sweep-protocol.md").read_text(encoding="utf-8")
        for section in ("## The red-first check set", "## Four rolling slots",
                        "## `N -> X -> S` escalation", "## `attempts/<item>.md` dossiers",
                        "## A wide comparison every four merges",
                        "## Governed parallel `investigation_batches` blind reviews",
                        "## The monotonic `objective_score` ratchet"):
            self.assertIn(section, protocol)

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
        """D-2: the pack ships declared data only; nothing adopts it here."""
        declaration = ROOT / "otto.toml"
        if declaration.is_file():
            self.assertNotIn('"desloppify"', declaration.read_text(encoding="utf-8"))
        self.assertFalse((ROOT / "bindings" / "desloppify").exists())

    def test_a_binding_answer_validates_against_the_declared_schema(self) -> None:
        (binding,) = load_pack(PACK).bindings
        schema = json.loads((PACK / binding.schema).read_text(encoding="utf-8"))
        answer = {"zones": ["mechanical", "subjective", "holistic", "test"],
                  "weights": {"mechanical": 1, "subjective": 3, "holistic": 5,
                              "test": 2},
                  "threshold": THRESHOLD,
                  "exceptions": [{"kind": "wontfix", "scope": "tests/fixtures/**",
                                  "evidence": "S-0003 dossier, attempt 2"}]}
        self.assertEqual(adaptations.validate(answer, schema), ())
        for broken in ({k: v for k, v in answer.items() if k != "threshold"},
                       {**answer, "threshold": "high"},
                       {**answer, "zones": ["mechanical", "vibes"]},
                       {**answer, "weights": {"mechanical": 0, "subjective": 3,
                                              "holistic": 5, "test": 2}},
                       {**answer, "exceptions": [{"kind": "wontfix", "scope": "x"}]},
                       {**answer, "threshold": -1},
                       {**answer, "exceptions": [{"kind": "approved", "scope": "x",
                                                  "evidence": "y"}]}):
            self.assertNotEqual(adaptations.validate(broken, schema), (),
                                f"a false answer passed: {broken}")


if __name__ == "__main__":
    unittest.main()
