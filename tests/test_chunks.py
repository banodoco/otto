"""CP-1 and MR-3: mechanical chunk classification, the immutable chunk SHA and re-checks.

The classifier is proved on every condition it claims, in both directions:
`routine` only when it is proved, `complex` for anything else. The chunk SHA
is proved to survive a cosmetic reflow and to break on a material edit, since
that is what makes an acceptance invalidate itself. The two authored templates
are proved present, parseable and admissible. MR-3 adds the repo-qualified
extension: a declared scope is proved per repository, never as one flat set.
"""
import re
import tempfile
import tomllib
import unittest
from pathlib import Path

from otto.packs.delivery.chunks import CHUNK_COMPLEX, CHUNK_ROUTINE, DEFAULT_PROTECTED_PATHS, ROUTINE_DELETION_LIMIT, canonical_chunk_text, chunk_sha256, classify_chunk, matches_protected_path, recheck_pr_diff, recheck_pr_scope, resolve_protected_paths, verify_chunk_admission
from otto.config import load_workspace
from otto.declarations import (EFFECT_BUILTINS, GUARD_BUILTINS, discover_declarations,
                               validate_declarations)

ROOT = Path(__file__).resolve().parents[1]
RUBRIC = "templates/contribution/chunk-check.md"
ADMISSION = "templates/dispatch/chunk-admit.toml"
REVIEW_FORM = "templates/contribution/implementation-review.md"
CHUNK_RECORD = "dev/projects/live-improvement-loop/chunks/C1-chunk-primitive.md"
BOUNDARY = "guidance/workstreams/building-on-otto.md"
REPO = "banodoco/otto"
LANE = "live-improvement-loop"
CONFIG = """version = 1
[workspace]
name = "chunks"
skill_namespace = "chunks-"
[paths]
chunks = "chunks"
[[record_kinds]]
name = "chunk"
root = "chunks"
files = ["chunk.md"]
reader = "headers"
[ids.chunk]
policy = "slug"
source = "parent"
[adapters]
module = "rules.py"
[transitions]
directory = "transitions"
rules = "rules"
"""
RULES = """from otto.declarations import RuleEntry, RuleRegistry


def rules(workspace):
    return RuleRegistry(readers={"software.lifecycle": RuleEntry(lambda invocation: None)})
"""


def classify(**overrides):
    values = {"touched_paths": ["src/app.py"], "repos": [REPO], "lanes": [LANE]}
    values.update(overrides)
    return classify_chunk(**values)


def text(relative):
    return (ROOT / relative).read_text(encoding="utf-8")


class ClassifyChunkTests(unittest.TestCase):
    def test_one_repo_one_lane_one_small_additive_change_is_routine(self):
        result = classify()
        self.assertEqual(result["class"], CHUNK_ROUTINE)
        self.assertFalse(result["requires_sense_check"])
        self.assertIn("one repository, one lane", result["reasons"][0])

    def test_every_default_protected_path_is_complex(self):
        for pattern, path in (("otto/**", "otto/chunks.py"),
                              ("guidance/**", "guidance/workstreams/plan.md"),
                              ("templates/**", "templates/dispatch/chunk-admit.toml"),
                              ("otto.toml", "otto.toml"),
                              (".github/workflows/**", ".github/workflows/test.yml"),
                              ("deploy/**", "deploy/release.toml")):
            with self.subTest(pattern=pattern):
                self.assertEqual(matches_protected_path(path), pattern)
                result = classify(touched_paths=[path, "src/app.py"])
                self.assertEqual(result["class"], CHUNK_COMPLEX)
                self.assertTrue(result["requires_sense_check"])
                self.assertIn(f"protected path {path} matches {pattern}", result["reasons"])

    def test_an_ordinary_sibling_file_is_not_protected(self):
        self.assertIsNone(matches_protected_path("src/app.py"))
        self.assertIsNone(matches_protected_path("dev/projects/example.md"))
        self.assertEqual(classify(touched_paths=["dev/projects/example.md"])["class"], CHUNK_ROUTINE)

    def test_a_second_repository_or_lane_is_complex(self):
        self.assertEqual(classify(repos=[REPO, "banodoco/other"])["class"], CHUNK_COMPLEX)
        self.assertEqual(classify(lanes=[LANE, "other-lane"])["class"], CHUNK_COMPLEX)
        reasons = classify(lanes=[])["reasons"]
        self.assertTrue(any("lanes names 0 lanes" in reason for reason in reasons))

    def test_the_deletion_limit_is_inclusive_and_anything_past_it_is_complex(self):
        self.assertEqual(classify(deleted_lines=ROUTINE_DELETION_LIMIT)["class"], CHUNK_ROUTINE)
        over = classify(deleted_lines=ROUTINE_DELETION_LIMIT + 1)
        self.assertEqual(over["class"], CHUNK_COMPLEX)
        self.assertTrue(any("exceeds the routine limit" in reason for reason in over["reasons"]))

    def test_a_change_to_authority_or_schema_is_always_complex(self):
        result = classify(changes_authority_or_schema=True)
        self.assertEqual(result["class"], CHUNK_COMPLEX)
        self.assertTrue(any("authority or schema" in reason for reason in result["reasons"]))

    def test_unknown_empty_or_ambiguous_input_fails_closed(self):
        for label, overrides in (
            ("no paths", {"touched_paths": []}),
            ("no repositories", {"repos": []}),
            ("no lanes", {"lanes": []}),
            ("paths not a list", {"touched_paths": "src/app.py"}),
            ("blank path", {"touched_paths": [""]}),
            ("non-string path", {"touched_paths": [7]}),
            ("repeated repository", {"repos": [REPO, REPO]}),
            ("repeated path", {"touched_paths": ["src/app.py", "src/app.py"]}),
            ("negative deletions", {"deleted_lines": -1}),
            ("boolean deletions", {"deleted_lines": True}),
            ("string deletions", {"deleted_lines": "0"}),
            ("unknown authority", {"changes_authority_or_schema": None}),
        ):
            with self.subTest(case=label):
                result = classify(**overrides)
                self.assertEqual(result["class"], CHUNK_COMPLEX, result)
                self.assertTrue(result["requires_sense_check"])
                self.assertTrue(result["reasons"])

    def test_a_workspace_declares_its_own_protected_paths_over_the_defaults(self):
        declared = resolve_protected_paths(["src/contracts/**", "otto/**"])
        self.assertEqual(declared[:len(DEFAULT_PROTECTED_PATHS)], DEFAULT_PROTECTED_PATHS)
        self.assertEqual(declared.count("otto/**"), 1)
        self.assertIn("src/contracts/**", declared)
        result = classify(touched_paths=["src/contracts/api.py"], protected_paths=declared)
        self.assertEqual(result["class"], CHUNK_COMPLEX)
        self.assertIn("src/contracts/**", result["reasons"][0])
        self.assertEqual(classify_chunk(touched_paths=["src/app.py"], repos=[REPO], lanes=[LANE],
                                       protected_paths=("src/**",))["class"], CHUNK_COMPLEX)
        with self.assertRaises(ValueError):
            resolve_protected_paths([""])


class ChunkShaTests(unittest.TestCase):
    def test_the_digest_is_stable_domain_separated_and_hex(self):
        digest = chunk_sha256("Row | A\nRow | B\n")
        self.assertEqual(digest, chunk_sha256("Row | A\nRow | B\n"))
        self.assertEqual(len(digest), 64)
        self.assertNotEqual(digest, chunk_sha256("Row | A\nRow | C\n"))

    def test_a_cosmetic_reflow_does_not_change_the_digest(self):
        digest = chunk_sha256("# C1\n\nrows\n")
        for reflowed in ("# C1\r\n\r\nrows\r\n", "# C1  \n\nrows\t\n", "# C1\n\nrows\n\n\n"):
            with self.subTest(reflowed=reflowed):
                self.assertEqual(chunk_sha256(reflowed), digest)

    def test_a_material_edit_changes_the_digest(self):
        base = "# C1\n\n**pr_base:** main\n"
        for edited in (base.replace("main", "release"), base.replace("C1", "C2"),
                       base + "| C1-4 Extra | N | — | scope | proof | [ ] |\n"):
            with self.subTest(edited=edited):
                self.assertNotEqual(chunk_sha256(edited), chunk_sha256(base))

    def test_empty_or_non_string_text_is_refused(self):
        for value in ("", "   ", "\n\n", None, 7):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    chunk_sha256(value)

    def test_canonical_text_is_one_line_ending_normalised_record(self):
        self.assertEqual(canonical_chunk_text("a\r\nb\r\n"), "a\nb\n")
        self.assertEqual(canonical_chunk_text("a\n\nb\n\n\n"), "a\n\nb\n")


class AdmissionTests(unittest.TestCase):
    def setUp(self):
        self.text = "# C1\n\nrows, banodoco/otto, pr_base main\n"
        self.digest = chunk_sha256(self.text)
        self.complex = classify(touched_paths=["otto/chunks.py"])
        self.routine = classify()

    def test_a_routine_chunk_is_admitted_by_its_classification_alone(self):
        result = verify_chunk_admission(self.text, classification=self.routine)
        self.assertTrue(result["admitted"])
        self.assertFalse(result["requires_receipt"])
        self.assertEqual(result["chunk_sha256"], self.digest)

    def test_a_complex_chunk_is_admitted_only_by_a_receipt_bound_to_its_sha(self):
        refused = verify_chunk_admission(self.text, classification=self.complex)
        self.assertFalse(refused["admitted"])
        self.assertTrue(refused["requires_receipt"])
        admitted = verify_chunk_admission(self.text, classification=self.complex,
                                          verdict_record={"verdict": "ACCEPT",
                                                          "chunk_sha256": self.digest})
        self.assertTrue(admitted["admitted"])
        self.assertEqual(admitted["class"], CHUNK_COMPLEX)

    def test_a_material_edit_invalidates_the_acceptance(self):
        receipt = {"verdict": "ACCEPT", "chunk_sha256": self.digest}
        edited = self.text + "| C1-4 Extra | N | — | scope | proof | [ ] |\n"
        self.assertNotEqual(chunk_sha256(edited), self.digest)
        for chunk in (edited, self.text.replace("pr_base main", "pr_base release")):
            with self.subTest(chunk=chunk):
                result = verify_chunk_admission(chunk, classification=self.complex,
                                                verdict_record=receipt)
                self.assertFalse(result["admitted"])
                self.assertTrue(any("material edit invalidates acceptance" in reason
                                    for reason in result["reasons"]))

    def test_a_hold_stale_or_malformed_receipt_is_refused(self):
        for label, receipt, expected in (
            ("hold", {"verdict": "HOLD", "chunk_sha256": self.digest}, "not ACCEPT"),
            ("missing sha", {"verdict": "ACCEPT"}, "material edit"),
            ("missing verdict", {"chunk_sha256": self.digest}, "not ACCEPT"),
            ("not a table", "ACCEPT", "must be a table"),
        ):
            with self.subTest(case=label):
                result = verify_chunk_admission(self.text, classification=self.complex,
                                                verdict_record=receipt)
                self.assertFalse(result["admitted"], result)
                self.assertTrue(any(expected in reason for reason in result["reasons"]), result)

    def test_a_receipt_that_conflicts_is_refused_even_for_a_routine_chunk(self):
        stale = {"verdict": "ACCEPT", "chunk_sha256": chunk_sha256("other text\n")}
        result = verify_chunk_admission(self.text, classification=self.routine, verdict_record=stale)
        self.assertFalse(result["admitted"])

    def test_an_unknown_or_inconsistent_classification_is_refused(self):
        for classification in (None, {}, {"class": "trivial"}, {"class": "routine"},
                               {"class": "routine", "requires_sense_check": True}):
            with self.subTest(classification=classification):
                result = verify_chunk_admission(self.text, classification=classification)
                self.assertFalse(result["admitted"], result)
        forced = verify_chunk_admission(self.text,
                                        classification={"class": "routine",
                                                        "requires_sense_check": True},
                                        verdict_record={"verdict": "ACCEPT",
                                                        "chunk_sha256": self.digest})
        self.assertTrue(forced["admitted"])
        self.assertTrue(forced["requires_receipt"])


class RecheckPrDiffTests(unittest.TestCase):
    def test_a_routine_admission_that_touched_a_protected_path_escalates(self):
        result = recheck_pr_diff(["otto/chunks.py", "src/app.py"], admitted_class=CHUNK_ROUTINE)
        self.assertTrue(result["escalated"])
        self.assertTrue(result["requires_review"])
        self.assertEqual(result["reasons"], ["routine admission touched protected path "
                                             "otto/chunks.py matching otto/**"])

    def test_a_routine_admission_that_deleted_too_much_escalates(self):
        result = recheck_pr_diff(["src/app.py"], admitted_class=CHUNK_ROUTINE,
                                 deleted_lines=ROUTINE_DELETION_LIMIT + 1)
        self.assertTrue(result["escalated"])
        self.assertTrue(any("over the limit" in reason for reason in result["reasons"]))
        self.assertFalse(recheck_pr_diff(["src/app.py"], admitted_class=CHUNK_ROUTINE,
                                         deleted_lines=ROUTINE_DELETION_LIMIT)["escalated"])

    def test_a_complex_admission_that_was_already_reviewed_does_not_escalate(self):
        result = recheck_pr_diff(["otto/chunks.py", "templates/dispatch/chunk-admit.toml"],
                                 admitted_class=CHUNK_COMPLEX, deleted_lines=900)
        self.assertEqual(result, {"escalated": False, "requires_review": False, "reasons": []})

    def test_an_unreadable_diff_or_unknown_class_escalates(self):
        for label, paths, klass, expected in (
            ("no paths", [], CHUNK_ROUTINE, "cannot be read"),
            ("paths not a list", "src/app.py", CHUNK_ROUTINE, "must be a list"),
            ("unknown class", ["src/app.py"], "medium", "neither routine nor complex"),
            ("missing class", ["src/app.py"], None, "neither routine nor complex"),
        ):
            with self.subTest(case=label):
                result = recheck_pr_diff(paths, admitted_class=klass)
                self.assertTrue(result["escalated"], result)
                self.assertTrue(any(expected in reason for reason in result["reasons"]), result)

    def test_a_workspace_diff_is_rechecked_against_its_own_protected_paths(self):
        declared = resolve_protected_paths(["src/contracts/**"])
        result = recheck_pr_diff(["src/contracts/api.py"], admitted_class=CHUNK_ROUTINE,
                                 protected_paths=declared)
        self.assertTrue(result["escalated"])
        self.assertIn("src/contracts/**", result["reasons"][0])


class ChunkTemplateTests(unittest.TestCase):
    def test_the_rubric_asks_the_six_questions_in_both_hands(self):
        rubric = text(RUBRIC)
        for question in ("**1. Prior art**", "**2. Layer home**", "**3. Lane / project home**",
                         "**4. Bounded scope**", "**5. Authority and invariants**",
                         "**6. Proof and rollback**"):
            with self.subTest(question=question):
                self.assertIn(question, rubric)
        self.assertEqual(rubric.count("`[ ] planner`"), 6)
        self.assertEqual(rubric.count("`[ ] sense-checker`"), 6)
        self.assertIn("otto:workstreams/building-on-otto", rubric)
        self.assertIn("core, template or workspace", rubric)
        self.assertIn("shadow lane", rubric)
        self.assertIn("one to three exact `tasks.md` rows", rubric)
        self.assertIn("`pr_base`", rubric)
        self.assertIn("chunk_sha256", rubric)

    def test_both_the_before_and_after_checks_require_the_layer_boundary(self):
        boundary = text(BOUNDARY)
        self.assertIn("| **Core** |", boundary)
        self.assertIn("| **Packs** |", boundary)
        self.assertIn("| **Workspace** |", boundary)
        for relative in ("guidance/workstreams/sense-check.md", "guidance/workstreams/plan.md",
                         REVIEW_FORM):
            with self.subTest(document=relative):
                document = text(relative)
                self.assertIn("building-on-otto", document)
                self.assertIn("declared boundary document", document)
                self.assertIn("after", document)

    def test_the_admission_declaration_is_discovered_and_uses_admitted_builtins(self):
        self.assertTrue((ROOT / ADMISSION).is_file())
        declarations, errors = discover_declarations(ROOT, "templates/dispatch")
        self.assertEqual([str(error) for error in errors], [])
        admission, = (declaration for declaration in declarations
                      if declaration.name == "chunk-admit")
        self.assertEqual(admission.state_reader, "software.lifecycle")
        self.assertEqual([binding["name"] for binding in admission.bindings], ["chunk"])
        self.assertEqual(admission.bindings[0]["record_kind"], "chunk")
        self.assertIn("planner", admission.authority["roles"])
        guard_ids = [guard["id"] for guard in admission.guards]
        self.assertEqual(guard_ids, ["chunk-identity", "chunk-class", "chunk-sha",
                                     "admitted", "admission"])
        for guard in admission.guards:
            self.assertIn(guard["builtin"], GUARD_BUILTINS)
        effect, = admission.effects
        self.assertEqual(effect["builtin"], "set-field")
        self.assertIn(effect["builtin"], EFFECT_BUILTINS)
        self.assertEqual(effect["inputs"]["target"], {"binding": "chunk"})
        self.assertEqual(effect["inputs"]["field"], {"literal": "Admission"})
        self.assertEqual(effect["inputs"]["value"], {"state": "evidence.admission"})

    def test_the_declaration_is_admissible_in_a_workspace_that_declares_the_kind(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "chunks").mkdir()
            (root / "otto.toml").write_text(CONFIG, encoding="utf-8")
            (root / "rules.py").write_text(RULES, encoding="utf-8")
            declarations, errors = discover_declarations(ROOT, "templates/dispatch")
            self.assertEqual([str(error) for error in errors], [])
            admission, = (declaration for declaration in declarations
                          if declaration.name == "chunk-admit")
            failures = validate_declarations(load_workspace(root), (admission,))
            self.assertEqual([str(failure) for failure in failures], [])

    def test_the_first_chunk_record_classifies_itself(self):
        record = text(CHUNK_RECORD)
        self.assertIn("| Task / outcome | Route | Depends on | Scope | Focused proof | Progress |",
                      record)
        self.assertEqual(len([line for line in record.splitlines() if line.startswith("| C1-")]), 3)
        for label in ("**1. Prior art.**", "**2. Layer home.**", "**3. Lane / project home.**",
                      "**4. Bounded scope.**", "**5. Authority and invariants.**",
                      "**6. Proof and rollback.**"):
            self.assertIn(label, record)
        self.assertIn("**Target repository:** `banodoco/otto`", record)
        self.assertIn("`pr_base`:** `main`", record)
        block = re.search(r"```toml\n(.*?)```", record, re.S).group(1)
        inputs = tomllib.loads(block)
        self.assertEqual(inputs["repos"], [REPO])
        self.assertEqual(inputs["lanes"], [LANE])
        result = classify_chunk(**inputs)
        self.assertEqual(result["class"], CHUNK_COMPLEX)
        self.assertTrue(any("otto/**" in reason for reason in result["reasons"]))
        self.assertTrue(any("templates/**" in reason for reason in result["reasons"]))
        self.assertTrue(any("guidance/**" in reason for reason in result["reasons"]))
        self.assertIn("complex", record)
        self.assertEqual(recheck_pr_diff(inputs["touched_paths"],
                                         admitted_class=result["class"]), {
            "escalated": False, "requires_review": False, "reasons": []})



class RepoQualifiedClassificationTests(unittest.TestCase):
    def test_a_single_repository_declared_scope_stays_routine(self):
        result = classify_chunk(touched_paths=["src/app.py"], repos=[REPO], lanes=[LANE],
                                declared_scope={REPO: ["src/**"]})
        self.assertEqual(result["class"], CHUNK_ROUTINE)
        self.assertEqual(result["declared_scope"], {REPO: ("src/**",)})

    def test_a_multi_repository_declared_scope_is_complex(self):
        result = classify_chunk(touched_paths=["src/app.py"], repos=[REPO, "banodoco/other"],
                                lanes=[LANE],
                                declared_scope={REPO: ["src/**"], "banodoco/other": ["src/**"]})
        self.assertEqual(result["class"], CHUNK_COMPLEX)

    def test_a_declared_scope_naming_other_repositories_than_repos_is_complex(self):
        result = classify_chunk(touched_paths=["src/app.py"], repos=[REPO], lanes=[LANE],
                                declared_scope={"banodoco/other": ["src/**"]})
        self.assertEqual(result["class"], CHUNK_COMPLEX)
        self.assertTrue(any("declared_scope names" in reason for reason in result["reasons"]))

    def test_an_unreadable_declared_scope_is_complex(self):
        result = classify_chunk(touched_paths=["src/app.py"], repos=[REPO], lanes=[LANE],
                                declared_scope=["src/**"])
        self.assertEqual(result["class"], CHUNK_COMPLEX)
        self.assertTrue(any("declared_scope" in reason for reason in result["reasons"]))


class RecheckPrScopeTests(unittest.TestCase):
    SCOPE = {REPO: ("otto/**", "tests/**"), "banodoco/astrid-dev": ("scripts/**",)}

    def test_a_multi_repository_diff_inside_its_declaration_does_not_escalate(self):
        result = recheck_pr_scope({REPO: ["otto/chunks.py", "tests/test_chunks.py"],
                                   "banodoco/astrid-dev": ["scripts/dev.py"]},
                                  declared_scope=self.SCOPE, admitted_class=CHUNK_COMPLEX)
        self.assertEqual(result, {"escalated": False, "requires_review": False, "reasons": [], "advisories": []})

    def test_a_path_outside_the_declaration_in_one_repository_is_for_the_reviewer(self):
        result = recheck_pr_scope({REPO: ["otto/chunks.py"], "banodoco/astrid-dev": ["README.md"]},
                                  declared_scope=self.SCOPE, admitted_class=CHUNK_COMPLEX)
        self.assertFalse(result["escalated"])
        self.assertFalse(result["requires_review"])
        self.assertIn("banodoco/astrid-dev", result["advisories"][0]["reason"])
        self.assertIn("README.md", result["advisories"][0]["reason"])

    def test_a_path_declared_in_one_repository_never_passes_in_another(self):
        result = recheck_pr_scope({REPO: ["scripts/dev.py"], "banodoco/astrid-dev": []},
                                  declared_scope=self.SCOPE, admitted_class=CHUNK_COMPLEX)
        self.assertFalse(result["escalated"])
        self.assertFalse(result["requires_review"])
        self.assertIn(REPO, result["advisories"][0]["reason"])
        self.assertIn("scripts/dev.py", result["advisories"][0]["reason"])

    def test_advisory_does_not_mask_repository_or_protected_path_checks(self):
        for changed in ({REPO: ["templates/x.toml"]},
                        {REPO: ["src/new.py"], "other": ["src/app.py"]}):
            result = recheck_pr_scope(changed, declared_scope={REPO: ["src/app.py"]},
                                      admitted_class=CHUNK_ROUTINE)
            self.assertTrue(result["escalated"])
            self.assertTrue(result["reasons"])
            self.assertEqual(result["advisories"][0]["repo"], REPO)

    def test_a_routine_admission_that_touched_a_protected_path_in_any_repository_escalates(self):
        result = recheck_pr_scope({REPO: ["src/app.py"],
                                   "banodoco/astrid-dev": ["templates/x.toml"]},
                                  declared_scope={REPO: ("src/**",),
                                                  "banodoco/astrid-dev": ("templates/**",)},
                                  admitted_class=CHUNK_ROUTINE)
        self.assertTrue(result["escalated"])
        self.assertTrue(any("banodoco/astrid-dev" in reason and "protected path" in reason
                            for reason in result["reasons"]), result)

    def test_a_routine_admission_that_deleted_too_much_escalates(self):
        scope = {REPO: ("src/**",)}
        self.assertTrue(recheck_pr_scope({REPO: ["src/app.py"]}, declared_scope=scope,
                                         admitted_class=CHUNK_ROUTINE,
                                         deleted_lines=ROUTINE_DELETION_LIMIT + 1)["escalated"])
        self.assertFalse(recheck_pr_scope({REPO: ["src/app.py"]}, declared_scope=scope,
                                          admitted_class=CHUNK_ROUTINE,
                                          deleted_lines=ROUTINE_DELETION_LIMIT)["escalated"])

    def test_an_unreadable_diff_or_unknown_class_escalates(self):
        for label, changed, klass, expected in (
            ("no paths", {}, CHUNK_ROUTINE, "cannot be proved"),
            ("diff not a mapping", ["otto/chunks.py"], CHUNK_ROUTINE, "must be a mapping"),
            ("missing declaration", {REPO: ["otto/chunks.py"]}, CHUNK_ROUTINE, "must be a mapping"),
            ("unknown class", {REPO: ["otto/chunks.py"]}, "medium", "neither routine nor complex"),
        ):
            with self.subTest(case=label):
                declared = None if label == "missing declaration" else self.SCOPE
                result = recheck_pr_scope(changed, declared_scope=declared, admitted_class=klass)
                self.assertTrue(result["escalated"], result)
                self.assertTrue(any(expected in reason for reason in result["reasons"]), result)


if __name__ == "__main__":
    unittest.main()
