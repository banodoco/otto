"""Contract test for the provisional behaviour-improver pack.

The pack is authored at the repository root rather than under ``otto/`` because
PK-3 of ``dev/projects/interoperable-packs`` creates the pure ``otto/packs.py``
module there, which an ``otto/packs/`` package would shadow; PK-14
(``packs/desloppify/``) and PK-17 (``packs/cost-accounting/``) fix the same
repository-root ``packs/`` layout.
"""
from pathlib import Path
from urllib.parse import unquote, urlsplit
import json
import re
import tomllib
import unittest

from otto.markdown import headings, markdown_heading_anchors
from otto.skills import SkillConfig
from otto.skills.documents import discover_documents, parse_document, validate_documents

ROOT = Path(__file__).resolve().parents[1]
RELATIVE_PACK = Path("packs") / "behaviour-improver"
PACK = ROOT / RELATIVE_PACK
CONFIG = SkillConfig("behaviour-improver-", RELATIVE_PACK, Path(".generated/skills"))

FILES = (
    "pack.toml",
    "README.md",
    "workstreams/harvest-and-grade-roles.md",
    "workstreams/root-cause-and-intervene.md",
    "workstreams/verify-impact-after-3h.md",
    "references/rubric-and-taxonomy.md",
    "references/run-record-schema.json",
    "examples/2026-12-20-run-001.md",
    "examples/2026-12-20-run-001.json",
)
HARVEST = RELATIVE_PACK / "workstreams" / "harvest-and-grade-roles.md"
INTERVENE = RELATIVE_PACK / "workstreams" / "root-cause-and-intervene.md"
VERIFY = RELATIVE_PACK / "workstreams" / "verify-impact-after-3h.md"
RUBRIC = RELATIVE_PACK / "references" / "rubric-and-taxonomy.md"
WORKSTREAMS = (HARVEST, INTERVENE, VERIFY)
SECTIONS = ("When to use", "Outcome", "Inputs", "Procedure", "Completion")

# The decided provisional v1 surface (interoperable-packs plan, outcome 11).
# PK-1 owns the ratified contract, so an unratified key fails loudly here.
MANIFEST_KEYS = {"version", "applies_to", "requires"}
APPLIES_TO = ["software", "hub"]
CAPABILITIES = ["boards", "checks", "schedules"]

# The nine closed outcomes of the Root-Cause x Intervention matrix.
OUTCOMES = {
    "fix-one-home", "inform-on-board", "restart-session", "fix-tool",
    "fix-harness", "unblock-input", "upgrade-route", "escalate-owner", "no-op",
}
# The five verification verdicts; the mechanical delta is judged before grades.
VERDICTS = {"improved", "no-effect", "inconclusive", "regressed", "verify-missed"}

# Run #1's eighteen live roles and the exact grade each carried.
RUN_001_GRADES = {
    "otto-lead": "B-", "release-18-lead": "B-", "release-19-lead": "B",
    "agent-green": "A-", "molten-workspace": "A-", "templates": "B+",
    "boards-hosts": "B+", "runtime-allocation": "B+", "timeline-fit": "B",
    "timeline-format": "B-", "portable-generation": "B-", "transitions": "C+",
    "fleet": "C+", "generation-speed": "C+", "fixes": "C",
    "live-improvement-loop": "C-", "timeline-integration": "D+",
    "steerable-motion": "D",
}

_LINK = re.compile(r"!?\[[^\]]*\]\(\s*([^)\s]+)")
_GRADE = re.compile(r"^[A-F][+-]?$")


def prose(text: str) -> str:
    """Drop fenced code blocks, so an example never contributes a link."""
    kept: list[str] = []
    fence: str | None = None
    for line in text.splitlines():
        marker = re.match(r"[ ]{0,3}(`{3,}|~{3,})", line)
        if fence is None:
            if marker:
                fence = marker.group(1)
                continue
        elif marker and marker.group(1)[0] == fence[0] and len(marker.group(1)) >= len(fence):
            fence = None
            continue
        else:
            continue
        kept.append(line)
    return "\n".join(kept)


def flow(text: str) -> str:
    """Collapse wrapping and emphasis, so a phrase check is not a markup check."""
    return " ".join(text.split()).replace("*", "").casefold()


class ManifestTests(unittest.TestCase):
    def test_manifest_parses_with_only_the_decided_keys(self):
        manifest = tomllib.loads((PACK / "pack.toml").read_text(encoding="utf-8"))
        self.assertEqual(set(manifest), MANIFEST_KEYS)
        self.assertEqual(manifest["version"], 1)
        self.assertEqual(manifest["applies_to"], APPLIES_TO)
        self.assertEqual(set(manifest["requires"]), {"capabilities"})
        self.assertEqual(manifest["requires"]["capabilities"], CAPABILITIES)


class DocumentTests(unittest.TestCase):
    def test_the_pack_holds_exactly_the_declared_files(self):
        for name in FILES:
            with self.subTest(name=name):
                self.assertTrue((RELATIVE_PACK / name).is_file())

    def test_every_workstream_is_a_valid_otto_workstream(self):
        for path in WORKSTREAMS:
            with self.subTest(name=path.name):
                document = parse_document(ROOT, path, CONFIG)
                self.assertEqual(document.kind, "workstream")
                self.assertTrue(document.skill)
                self.assertEqual(document.skill_name,
                                 "behaviour-improver-" + path.stem)
                self.assertEqual(headings(document.body), list(SECTIONS))

    def test_workstreams_are_parented_in_the_workstream_graph(self):
        inventory = discover_documents(ROOT, CONFIG)
        parent = next(doc for doc in inventory
                      if doc.canonical_id == "otto:workstreams/improve")
        for path in WORKSTREAMS:
            with self.subTest(name=path.name):
                document = next(doc for doc in inventory if doc.path == ROOT / path)
                self.assertEqual(document.parent, "otto:workstreams/improve")
                self.assertEqual(document.parent_id, "otto:workstreams/improve")
                self.assertEqual(document.applies_to, ("leader", "orchestrator"))
                self.assertIn(document.canonical_id, parent.children)

    def test_no_workstream_escapes_this_test(self):
        declared = {path.relative_to(RELATIVE_PACK).as_posix() for path in WORKSTREAMS}
        found = {path.relative_to(RELATIVE_PACK).as_posix()
                 for path in (RELATIVE_PACK / "workstreams").glob("*.md")}
        self.assertEqual(found, declared)

    def test_every_pack_document_passes_the_real_validator(self):
        self.assertEqual(validate_documents(ROOT, CONFIG), [])

    def test_harvest_grounds_role_documents_first_and_names_the_two_waves(self):
        for phrase in ("ground the role documents first",
                       "wave 1", "wave 2", "deepseek", "neon",
                       "current harness environment fact",
                       "diagnose-role-behaviour.md",
                       "audit-fleet-behaviour.md",
                       "north star",
                       "layer-1 general role-behaviour principles"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, flow(parse_document(ROOT, HARVEST, CONFIG).body))

    def test_intervene_caps_runs_and_pre_registers_a_mechanical_metric(self):
        body = flow(parse_document(ROOT, INTERVENE, CONFIG).body)
        for phrase in ("cap the run at three interventions",
                       "mechanical, github-observed product metric",
                       "never an llm grade",
                       "pre-register", "baseline",
                       "consecutive", "zero mechanical product ticks",
                       "two or more runs"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, body)
        for outcome in OUTCOMES:
            with self.subTest(outcome=outcome):
                self.assertIn(outcome, body)
        # The canonical document-fix term, and its banned synonym.
        self.assertIn("fix-one-home", body)
        self.assertIn("never `fix-doc`", body)

    def test_verify_is_durable_and_judges_the_mechanical_delta_first(self):
        body = flow(parse_document(ROOT, VERIFY, CONFIG).body)
        for phrase in ("+3 hours or n role actions, whichever is later",
                       "otto schedule", "launchd", "personal-relay",
                       "never", "session-only timer",
                       "judge the mechanical delta first",
                       "delta flat while the grade rose",
                       "two or more runs",
                       "reviewed pull request"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, body)
        for verdict in VERDICTS:
            with self.subTest(verdict=verdict):
                self.assertIn(verdict, body)

    def test_rubric_carries_both_rubrics_the_matrix_and_the_soft_signals(self):
        body = flow(parse_document(ROOT, RUBRIC, CONFIG).body)
        for phrase in ("layer 1: general role-behaviour principles",
                       "lead rubric, six boxes", "orchestrator rubric, six boxes",
                       "root-cause x intervention decision matrix",
                       "environment versus behaviour",
                       "current harness environment fact",
                       "never permanent doctrine",
                       "product movement over records theatre",
                       "respect your altitude"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, body)
        for outcome in OUTCOMES:
            with self.subTest(outcome=outcome):
                self.assertIn(outcome, body)
        self.assertIn("fix-one-home", body)
        self.assertIn("never `fix-doc`", body)

    def test_readme_states_the_layer_1_principles(self):
        body = flow((RELATIVE_PACK / "README.md").read_text(encoding="utf-8"))
        for phrase in ("layer 1", "product movement over records theatre",
                       "respect your altitude", "north star"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, body)


class RunRecordTests(unittest.TestCase):
    def setUp(self):
        self.record = json.loads((PACK / "examples" / "2026-12-20-run-001.json")
                                 .read_text(encoding="utf-8"))
        self.schema = json.loads((PACK / "references" / "run-record-schema.json")
                                 .read_text(encoding="utf-8"))

    def test_schema_stays_provisional(self):
        self.assertTrue(self.schema["additionalProperties"])
        self.assertIn("$defs", self.schema)
        verification = self.schema["$defs"]["verification"]
        self.assertTrue(verification["additionalProperties"])
        self.assertEqual(set(verification["required"]),
                         {"due_after", "status", "metric_deltas", "outcome"})
        action_type = (self.schema["properties"]["interventions"]["items"]
                       ["properties"]["action_type"]["enum"])
        self.assertEqual(set(action_type), OUTCOMES)
        outcome = verification["properties"]["outcome"]
        self.assertEqual(set(outcome["enum"]) - {None}, VERDICTS)
        self.assertEqual(self.schema["properties"]["interventions"]["maxItems"], 3)

    def test_schema_and_record_carry_north_star_alignment(self):
        item = self.schema["properties"]["role_grades"]["items"]["properties"]
        self.assertEqual(item["north_star_aligned"]["type"], "boolean")
        self.assertEqual(item["north_star"]["type"], "string")
        for entry in self.record["role_grades"]:
            with self.subTest(role=entry["role"]):
                self.assertIsInstance(entry["north_star_aligned"], bool)
                self.assertTrue(entry["north_star"].strip())

    def test_run_record_grades_every_live_role(self):
        grades = {entry["role"]: entry["grade"] for entry in self.record["role_grades"]}
        self.assertEqual(grades, RUN_001_GRADES)
        for entry in self.record["role_grades"]:
            with self.subTest(role=entry["role"]):
                self.assertRegex(entry["grade"], _GRADE)
                self.assertTrue(entry["evidence"].strip())
                self.assertTrue(entry["grounded"])

    def test_run_record_caps_interventions_and_pre_registers_mechanical_metrics(self):
        interventions = self.record["interventions"]
        self.assertLessEqual(len(interventions), 3)
        ids = set()
        for intervention in interventions:
            with self.subTest(id=intervention["id"]):
                self.assertIn(intervention["action_type"], OUTCOMES)
                self.assertNotEqual(intervention["action_type"], "no-op")
                self.assertTrue(intervention["receipt"].strip())
                self.assertIn("baseline", intervention)
                metric = intervention["mechanical_metric"]
                self.assertTrue(metric["name"].strip())
                self.assertTrue(metric["source"].strip())
                self.assertIn(metric["direction"], ("up", "down"))
                self.assertIsNotNone(metric["baseline_value"])
                self.assertTrue(metric["could_move_if_idle"].strip())
                ids.add(intervention["id"])
        self.assertEqual(len(ids), len(interventions))

    def test_run_record_verification_is_verified_on_a_durable_trigger(self):
        verification = self.record["verification"]
        self.assertEqual(verification["status"], "verified")
        self.assertEqual(verification["outcome"], "improved")
        self.assertIn("+3h", verification["due_after"])
        self.assertIn(verification["scheduler"],
                      ("otto schedule", "launchd", "personal-relay"))
        self.assertEqual(
            {delta["intervention_id"] for delta in verification["metric_deltas"]},
            {intervention["id"] for intervention in self.record["interventions"]})
        for delta in verification["metric_deltas"]:
            with self.subTest(delta=delta["intervention_id"]):
                self.assertIsNotNone(delta["observed"])
                self.assertIsNotNone(delta["delta"])
        for intervention in self.record["interventions"]:
            with self.subTest(id=intervention["id"]):
                self.assertEqual(intervention["verification"]["status"], "verified")
                self.assertEqual(intervention["verification"]["outcome"], "improved")
                self.assertIsNotNone(
                    intervention["mechanical_metric"]["observed_value"])

    def test_run_record_keeps_the_nested_subagent_meta_lesson(self):
        lessons = self.record["meta_lessons"]
        self.assertTrue(lessons)
        text = " ".join(lesson["lesson"] for lesson in lessons)
        self.assertIn("Wave 1", text)
        self.assertIn("Wave 2", text)
        for lesson in lessons:
            with self.subTest(lesson=lesson["lesson"][:40]):
                self.assertTrue(lesson["evidence"].strip())
                self.assertIn("2026-12-20-run-001", lesson["runs"])

    def test_run_example_markdown_records_the_same_run(self):
        document = parse_document(ROOT, RELATIVE_PACK / "examples" / "2026-12-20-run-001.md",
                                  CONFIG)
        self.assertEqual(document.kind, "reference")
        body = document.body
        for phrase in ("verify_status", "+3h", "RUN-001-1", "RUN-001-2", "RUN-001-3"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, body)
        for grade in RUN_001_GRADES.values():
            with self.subTest(grade=grade):
                self.assertIn(grade, body)


class LinkTests(unittest.TestCase):
    def test_relative_links_resolve_to_real_files_and_headings(self):
        checked = 0
        for path in sorted(RELATIVE_PACK.rglob("*.md")):
            source = ROOT / path
            for raw in _LINK.findall(prose(source.read_text(encoding="utf-8"))):
                url = urlsplit(unquote(raw))
                if url.scheme or raw.startswith("//"):
                    continue
                self.assertFalse(url.path.startswith("/"), f"{path}: {raw!r} must be relative")
                destination = source if not url.path else source.parent / url.path
                if url.path:
                    self.assertTrue(destination.exists(),
                                    f"{path}: {raw!r} does not resolve")
                if url.fragment:
                    self.assertTrue(destination.is_file(),
                                    f"{path}: {raw!r} cannot carry a heading anchor")
                    anchors = {anchor for _, _, anchor in
                               markdown_heading_anchors(destination.read_text(encoding="utf-8"))}
                    self.assertIn(url.fragment, anchors,
                                  f"{path}: {raw!r} names a missing heading")
                checked += 1
        self.assertGreaterEqual(checked, 10, "the pack should link its own files")


class LayoutTests(unittest.TestCase):
    def test_pack_keeps_the_repository_root_layout(self):
        self.assertEqual(RELATIVE_PACK.parts, ("packs", "behaviour-improver"))

    def test_pack_does_not_shadow_the_otto_packs_module(self):
        # PK-3 moved otto/packs.py to otto/pack_cli.py, and the P3-4 GO
        # co-locates the first-party packs under otto/packs/**: that directory
        # is intended, and this repo-root example pack (packs/<name>) stays a
        # distinct path from otto/packs/<id> — neither shadows the other.
        first_party = (ROOT / "otto" / "packs").resolve()
        example = (ROOT / RELATIVE_PACK).resolve()
        self.assertTrue(first_party.is_dir(), "otto/packs is the first-party pack directory")
        self.assertEqual(RELATIVE_PACK.parts[0], "packs")
        self.assertNotEqual(first_party, example.parent)


if __name__ == "__main__":
    unittest.main()
