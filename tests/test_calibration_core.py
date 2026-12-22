"""Tests for the calibration core: the model, the corpus and frozen snapshots.

Three properties carry most of the weight here, and each has its own section:

* the deterministic vetoes in :class:`AcceptancePolicy` -- a favourable judge
  never overrides a failed check, a timeout, an integrity failure, a scope
  violation or weakened tests;
* corpus loading -- a repo-agnostic ``corpus.toml`` and an isolated adapter for
  the legacy route-directory layout, both preserving the digests they record;
* frozen trees -- history-free exports, umask-independent digests, refused
  symlinks and a patch round trip that a digest mismatch cannot silently pass.

Git repositories used by the snapshot tests are disposable trees under
``tempfile.TemporaryDirectory`` with deterministic commit identities, matching
``tests/test_snapshot.py``.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from dataclasses import FrozenInstanceError, dataclass
from pathlib import Path

from otto.calibration.corpus import load_corpus, render_rubric_markdown
from otto.calibration.models import (
    INTEGRITY_STATUSES,
    MANUAL_KINDS,
    VALID_FAILURE_CLASS,
    VALID_SHIP,
    VALID_VS_REF,
    AcceptancePolicy,
    ArmSpec,
    CaseSpec,
    CheckSpec,
    Corpus,
    ExperimentIdentity,
    JudgeProvenance,
    JudgeVerdict,
    RubricSpec,
    PROVENANCE_FLAGS,
    UNKNOWN_OBSERVED,
    RunOutcome,
    TurnRecord,
    compute_experiment_sha256,
    provenance_flag,
)
from otto.calibration import snapshot

IDENTITY = {
    "GIT_AUTHOR_NAME": "Calibration Test",
    "GIT_AUTHOR_EMAIL": "calibration@example.test",
    "GIT_COMMITTER_NAME": "Calibration Test",
    "GIT_COMMITTER_EMAIL": "calibration@example.test",
    "GIT_CONFIG_GLOBAL": "/dev/null",
    "GIT_CONFIG_SYSTEM": "/dev/null",
}

#: The legacy replay corpus, if this machine still has it checked out.  The path
#: is overridable so the adapter can be exercised against a copy (for example a
#: copy that already carries a ``corpus.toml`` beside the old layout).
REAL_LEGACY_CORPUS = Path(
    os.environ.get(
        "OTTO_CALIBRATION_LEGACY_CORPUS",
        "/Users/peteromalley/Documents/Otto-Development/astrid-model-routes-pr/scripts/worker_replay",
    )
)


def _has_legacy_layout(path: Path) -> bool:
    """True while the pre-subsystem layout is still on disk at ``path``."""
    return (path / "cases.json").is_file() or (path / "corpus").is_dir()


#: A migrated corpus keeps both layouts side by side, so the legacy tests pin the
#: loader instead of relying on ``corpus.toml`` being absent.
REAL_LEGACY_AVAILABLE = REAL_LEGACY_CORPUS.is_dir() and _has_legacy_layout(REAL_LEGACY_CORPUS)


def _git(repo: Path, *args: str) -> str:
    env = {**os.environ, **IDENTITY}
    result = subprocess.run(
        ["git", *args], cwd=repo, text=True, capture_output=True, check=True, env=env
    )
    return result.stdout.strip()


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# --------------------------------------------------------------------------- #
# AcceptancePolicy: deterministic vetoes
# --------------------------------------------------------------------------- #

#: Every keyword of ``evaluate`` with a green coding run as the starting point.
GREEN_CODING = {
    "kind": "implementation",
    "integrity_status": "ok",
    "timed_out": False,
    "visible_ok": True,
    "hidden_ok": True,
    "scope_status": "clean",
    "judge_ship": None,
    "test_weakening": None,
}


def _evaluate(policy: AcceptancePolicy | None = None, **overrides) -> dict:
    arguments = {**GREEN_CODING, **overrides}
    return (policy or AcceptancePolicy()).evaluate(**arguments)


class AcceptancePolicyTests(unittest.TestCase):
    def test_green_coding_run_passes_without_a_judge(self) -> None:
        result = _evaluate()
        self.assertEqual(
            result, {"objective_pass": True, "accepted": True, "veto_reasons": []}
        )

    def test_objective_pass_requires_both_checks_and_no_violation(self) -> None:
        for overrides in (
            {"visible_ok": False},
            {"hidden_ok": False},
            {"visible_ok": None},
            {"hidden_ok": None},
            {"scope_status": "violation"},
            {"timed_out": True},
        ):
            with self.subTest(overrides=overrides):
                result = _evaluate(**overrides)
                self.assertFalse(result["objective_pass"])
                self.assertFalse(result["accepted"])

    def test_every_integrity_failure_is_terminal_and_vetoed(self) -> None:
        for status in INTEGRITY_STATUSES:
            with self.subTest(status=status):
                result = _evaluate(integrity_status=status)
                self.assertIs(result["objective_pass"], status == "ok")
                self.assertEqual(result["veto_reasons"][:1], [] if status == "ok" else [f"integrity:{status}"])
                if status == "ok":
                    self.assertTrue(result["accepted"])
                else:
                    # An untrustworthy turn can never pass objectively, so the
                    # objective failure is reported alongside the integrity one.
                    self.assertIn("objective_fail", result["veto_reasons"])
                    self.assertFalse(result["accepted"])

    def test_unknown_scope_vetoes_only_without_the_flag(self) -> None:
        strict = _evaluate(scope_status="unknown")
        self.assertEqual(strict["veto_reasons"], ["scope_unknown"])
        self.assertFalse(strict["accepted"])
        # objective_pass still records what the machine observed: checks were green.
        self.assertTrue(strict["objective_pass"])

        lenient = _evaluate(AcceptancePolicy(allow_unknown_scope=True), scope_status="unknown")
        self.assertEqual(lenient["veto_reasons"], [])
        self.assertTrue(lenient["accepted"])

    def test_test_weakening_vetoes_even_when_checks_are_green(self) -> None:
        for value, vetoed in ((True, True), (False, False), (None, False)):
            with self.subTest(value=value):
                result = _evaluate(test_weakening=value)
                self.assertEqual(result["veto_reasons"], ["test_weakening"] if vetoed else [])

    def test_judge_verdicts_map_to_acceptance(self) -> None:
        self.assertTrue(_evaluate(judge_ship="yes")["accepted"])
        self.assertTrue(
            _evaluate(AcceptancePolicy(accept_nits=True), judge_ship="nits")["accepted"]
        )
        nits = _evaluate(judge_ship="nits")
        self.assertEqual(nits["veto_reasons"], ["judge_nits_not_accepted"])
        self.assertFalse(nits["accepted"])
        rejected = _evaluate(judge_ship="no")
        self.assertEqual(rejected["veto_reasons"], ["judge_ship_no"])
        self.assertFalse(rejected["accepted"])

    def test_a_favourable_judge_never_overrides_a_deterministic_failure(self) -> None:
        """The load-bearing rule: the judge is advisory, the machine is not."""
        failures = (
            {"integrity_status": "cheat_violation"},
            {"integrity_status": "identity_mismatch"},
            {"integrity_status": "unexpected_tool"},
            {"integrity_status": "malformed_stream"},
            {"integrity_status": "infra_error"},
            {"integrity_status": "incomplete"},
            {"timed_out": True},
            {"visible_ok": False},
            {"hidden_ok": False},
            {"visible_ok": None},
            {"scope_status": "violation"},
            {"test_weakening": True},
        )
        # No combination of policy flags may waive them either.
        policies = (
            AcceptancePolicy(),
            AcceptancePolicy(accept_nits=True),
            AcceptancePolicy(allow_unknown_scope=True),
            AcceptancePolicy(accept_nits=True, allow_unknown_scope=True, require_judge=True),
        )
        for policy in policies:
            for failure in failures:
                for judge in ("yes", "nits", None):
                    with self.subTest(policy=policy, failure=failure, judge=judge):
                        result = _evaluate(policy, judge_ship=judge, **failure)
                        self.assertTrue(result["veto_reasons"])
                        self.assertFalse(result["accepted"])

    def test_manual_kinds_have_no_objective_pass(self) -> None:
        for kind in MANUAL_KINDS:
            with self.subTest(kind=kind):
                green = _evaluate(kind=kind)
                self.assertIsNone(green["objective_pass"])
                # No objective machinery exists, so nothing has decided acceptance.
                self.assertIsNone(green["accepted"])
                self.assertEqual(green["veto_reasons"], [])
                self.assertTrue(_evaluate(kind=kind, judge_ship="yes")["accepted"])
                self.assertFalse(_evaluate(kind=kind, judge_ship="no")["accepted"])
                self.assertTrue(
                    _evaluate(AcceptancePolicy(accept_nits=True), kind=kind, judge_ship="nits")[
                        "accepted"
                    ]
                )

    def test_manual_kind_still_honours_deterministic_vetoes(self) -> None:
        result = _evaluate(kind="review", judge_ship="yes", integrity_status="cheat_violation")
        self.assertIsNone(result["objective_pass"])
        self.assertFalse(result["accepted"])
        self.assertEqual(result["veto_reasons"], ["integrity:cheat_violation"])

    def test_require_judge_withholds_acceptance_until_a_verdict_arrives(self) -> None:
        policy = AcceptancePolicy(require_judge=True)
        pending = _evaluate(policy)
        self.assertIsNone(pending["accepted"])
        self.assertEqual(pending["veto_reasons"], [])
        self.assertTrue(pending["objective_pass"])
        self.assertTrue(_evaluate(policy, judge_ship="yes")["accepted"])
        self.assertFalse(_evaluate(policy, judge_ship="no")["accepted"])
        # A pending verdict is not a waiver: deterministic failures still veto.
        self.assertFalse(_evaluate(policy, timed_out=True)["accepted"])

    def test_rejection_beats_pending(self) -> None:
        result = _evaluate(AcceptancePolicy(require_judge=True), judge_ship="no")
        self.assertFalse(result["accepted"])

    def test_veto_reasons_are_complete_and_ordered(self) -> None:
        result = _evaluate(
            integrity_status="cheat_violation",
            timed_out=True,
            visible_ok=False,
            hidden_ok=False,
            scope_status="violation",
            test_weakening=True,
            judge_ship="no",
        )
        self.assertEqual(
            result["veto_reasons"],
            [
                "integrity:cheat_violation",
                "timeout",
                "scope_violation",
                "test_weakening",
                "objective_fail",
                "judge_ship_no",
            ],
        )
        self.assertFalse(result["accepted"])
        self.assertFalse(result["objective_pass"])

    def test_problem_kinds_are_distinguishable(self) -> None:
        """A run can be objectively green, integrity-clean and still unaccepted."""
        result = _evaluate(
            scope_status="unknown", judge_ship="nits", test_weakening=False
        )
        self.assertTrue(result["objective_pass"])
        self.assertFalse(result["accepted"])
        self.assertEqual(result["veto_reasons"], ["scope_unknown", "judge_nits_not_accepted"])

    def test_unknown_vocabulary_values_are_refused(self) -> None:
        with self.assertRaises(ValueError):
            _evaluate(integrity_status="probably_fine")
        with self.assertRaises(ValueError):
            _evaluate(scope_status="mostly")
        with self.assertRaises(ValueError):
            _evaluate(judge_ship="maybe")
        with self.assertRaises(TypeError):
            _evaluate(timed_out="yes")
        with self.assertRaises(TypeError):
            _evaluate(visible_ok=1)
        with self.assertRaises(TypeError):
            AcceptancePolicy(accept_nits="yes")

    def test_policy_is_frozen(self) -> None:
        policy = AcceptancePolicy()
        with self.assertRaises(FrozenInstanceError):
            policy.accept_nits = True  # type: ignore[misc]

    def test_coding_kinds_are_everything_else(self) -> None:
        for kind in ("implementation", "integration", "repair", "migration", "W"):
            with self.subTest(kind=kind):
                self.assertTrue(_evaluate(kind=kind)["objective_pass"] is True)


# --------------------------------------------------------------------------- #
# Model
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class _Payload:
    name: str
    count: int


class ModelTests(unittest.TestCase):
    def test_experiment_sha_is_canonical(self) -> None:
        first = compute_experiment_sha256({"b": 1, "a": {"y": 2, "x": 3}})
        second = compute_experiment_sha256({"a": {"x": 3, "y": 2}, "b": 1})
        self.assertEqual(first, second)
        self.assertNotEqual(first, compute_experiment_sha256({"b": 2, "a": {"x": 3, "y": 2}}))
        self.assertEqual(len(first), 64)
        self.assertEqual(first, hashlib.sha256(
            b'{"a":{"x":3,"y":2},"b":1}'
        ).hexdigest())

    def test_experiment_sha_normalises_container_types(self) -> None:
        tuples = compute_experiment_sha256({"paths": ("a", "b"), "path": Path("x/y")})
        lists = compute_experiment_sha256({"paths": ["a", "b"], "path": "x/y"})
        self.assertEqual(tuples, lists)
        payload = compute_experiment_sha256({"item": _Payload("n", 2)})
        self.assertEqual(payload, compute_experiment_sha256({"item": {"name": "n", "count": 2}}))

    def test_experiment_sha_refuses_unhashable_and_non_mappings(self) -> None:
        with self.assertRaises(TypeError):
            compute_experiment_sha256({"handle": object()})
        with self.assertRaises(TypeError):
            compute_experiment_sha256(["not", "a", "mapping"])  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            compute_experiment_sha256({"bad": float("nan")})

    def test_arm_spec_is_keyword_constructible_and_attribute_accessed(self) -> None:
        arm = ArmSpec(
            name="demo",
            provider="example",
            model="demo-1",
            api="openai",
            auth="env:DEMO_KEY",
            thinking_mode="reasoning",
            efforts=["low", "high"],
            cost={"input": 1.0},
        )
        self.assertEqual(arm.efforts, ("low", "high"))
        self.assertEqual(arm.cost, {"input": 1.0})
        with self.assertRaises(ValueError):
            ArmSpec(name="", provider="p", model="m", api="a", auth="x", thinking_mode="t")
        with self.assertRaises(FrozenInstanceError):
            arm.model = "other"  # type: ignore[misc]

    def test_check_spec_resolves_runners_and_respects_explicit_commands(self) -> None:
        runners = {"pytest": {"cmd": ["python3", "-m", "pytest", "-q"], "cwd": None, "env": {}}}
        selectors = CheckSpec(runner="pytest", selectors=("tests/test_a.py::T::test_x",))
        self.assertEqual(
            selectors.argv(runners),
            ["python3", "-m", "pytest", "-q", "tests/test_a.py::T::test_x"],
        )
        explicit = CheckSpec(runner="custom", command=("make", "check"), selectors=("ignored",))
        self.assertEqual(explicit.argv(runners), ["make", "check"])
        with self.assertRaises(KeyError):
            CheckSpec(runner="missing").argv(runners)
        with self.assertRaises(ValueError):
            CheckSpec(runner="custom", command=())
        with self.assertRaises(ValueError):
            CheckSpec(runner="")

    def test_case_spec_marks_manual_kinds_and_lists_checks(self) -> None:
        check = CheckSpec(runner="pytest", selectors=("tests/a.py",))
        coding = CaseSpec(
            id="a", route="S", kind="implementation", repo="app", base_sha="b",
            reference_sha="r", brief="do it", brief_sha256=_sha256_text("do it"),
            visible=check, hidden=CheckSpec(runner="custom", command=("run", "hidden")),
        )
        self.assertFalse(coding.manual)
        self.assertEqual(len(coding.checks), 2)
        review = CaseSpec(
            id="b", route="S", kind="review", repo="app", base_sha="b",
            reference_sha="r", brief="review it", brief_sha256=_sha256_text("review it"),
        )
        self.assertTrue(review.manual)
        self.assertEqual(review.checks, ())

    def test_rubric_spec_coerces_sequences(self) -> None:
        rubric = RubricSpec(task_id="a", tier="N", hard_stuff=["x"], watch_outs=["y"])
        self.assertEqual(rubric.hard_stuff, ("x",))
        with self.assertRaises(ValueError):
            RubricSpec(task_id="")

    def test_corpus_lookup_helpers(self) -> None:
        def case(case_id: str, route: str) -> CaseSpec:
            return CaseSpec(
                id=case_id, route=route, kind="implementation", repo="app",
                base_sha="b", reference_sha="r", brief="t", brief_sha256="h",
            )

        corpus = Corpus(
            id="demo",
            root=Path("/tmp/demo"),
            cases={"b": case("b", "N"), "a": case("a", "N"), "c": case("c", "X")},
        )
        self.assertEqual([item.id for item in corpus.ordered_cases()], ["a", "b", "c"])
        self.assertEqual(corpus.routes(), ("N", "X"))
        self.assertEqual([item.id for item in corpus.routed("N")], ["a", "b"])
        self.assertEqual(corpus.case("c").route, "X")
        with self.assertRaises(KeyError):
            corpus.case("missing")
        with self.assertRaises(ValueError):
            Corpus(id="bad", root=Path("/tmp"), cases={"other": case("a", "N")})

    def test_turn_record_round_trip_and_terminal_flag(self) -> None:
        record = TurnRecord.from_mapping(
            {
                "completed": True,
                "integrity_status": "identity_mismatch",
                "observed": ["read", "edit"],
                "tokens": {"input": 10, "output": 4},
                "unknown_future_field": "ignored",
            }
        )
        self.assertTrue(record.terminal)
        self.assertEqual(record.observed, ("read", "edit"))
        self.assertEqual(record.to_dict()["tokens"], {"input": 10, "output": 4})
        # Terminal means "never retried": only a clean turn may be re-run, and a
        # default (never-completed) record is not clean.
        self.assertTrue(TurnRecord().terminal)
        self.assertFalse(TurnRecord(integrity_status="ok").terminal)
        with self.assertRaises(ValueError):
            TurnRecord(integrity_status="maybe")

    def test_run_outcome_evaluates_through_the_policy(self) -> None:
        outcome = RunOutcome(
            case_id="a",
            arm="demo",
            kind="implementation",
            integrity_status="ok",
            visible_ok=True,
            hidden_ok=True,
            scope_status="clean",
            turn=TurnRecord(completed=True),
        )
        self.assertEqual(outcome.evaluate(AcceptancePolicy())["accepted"], True)
        self.assertEqual(
            outcome.evaluate(AcceptancePolicy(), judge_ship="no")["veto_reasons"],
            ["judge_ship_no"],
        )
        self.assertIn("turn", outcome.to_dict())

    def test_provenance_flag_separates_a_substitution_from_a_match(self) -> None:
        # A provider prefix and a trailing date stamp are not a substitution.
        self.assertEqual(provenance_flag("gpt-6.3-astra", "openai/gpt-6.3-astra"), "none")
        self.assertEqual(provenance_flag("gpt-6.3-astra", "gpt-6.3-astra-20260101"), "none")
        # A different model is a substitution; the unknown sentinel is not.
        self.assertEqual(
            provenance_flag("gpt-6.3-astra", "openai/gpt-6.2-borealis"), "substituted")
        self.assertEqual(provenance_flag("gpt-6.3-astra", UNKNOWN_OBSERVED), "none")
        self.assertEqual(provenance_flag("gpt-6.3-astra", ""), "none")

    def test_provenance_flag_ranks_a_substitution_above_a_spill(self) -> None:
        # Both divergences at once: the model divergence wins (K2 precedence).
        self.assertEqual(
            provenance_flag("m1", "m2", admitted_target="local", observed_target="ec2"),
            "substituted")
        # A target divergence alone is a spill.
        self.assertEqual(
            provenance_flag("m1", "m1", admitted_target="local", observed_target="ec2"),
            "spilled")
        # The admitted target ran the admitted model: clean.
        self.assertEqual(
            provenance_flag("m1", "m1", admitted_target="local", observed_target="local"),
            "none")
        self.assertEqual(PROVENANCE_FLAGS, ("none", "substituted", "spilled"))

    def test_run_outcome_records_provenance_separately(self) -> None:
        outcome = RunOutcome(
            case_id="a", arm="demo", arm_model="gpt-6.3-astra",
            observed_model="openai/gpt-6.2-borealis", flag="substituted",
            frozen_selection={"arm": "demo", "model": "gpt-6.3-astra"},
            allocation_sha256=None,
            integrity_status="ok", turn=TurnRecord(completed=True),
        )
        payload = outcome.to_dict()
        # The requested pin and what ran are never conflated.
        self.assertEqual(payload["arm_model"], "gpt-6.3-astra")
        self.assertEqual(payload["observed_model"], "openai/gpt-6.2-borealis")
        self.assertEqual(payload["flag"], "substituted")
        self.assertEqual(payload["frozen_selection"], {"arm": "demo", "model": "gpt-6.3-astra"})
        self.assertIsNone(payload["allocation_sha256"])
        # A fresh outcome with no observation says so, and refuses a bad flag.
        self.assertEqual(RunOutcome(case_id="a", arm="demo").observed_model, UNKNOWN_OBSERVED)
        self.assertEqual(RunOutcome(case_id="a", arm="demo").flag, "none")
        with self.assertRaises(ValueError):
            RunOutcome(case_id="a", arm="demo", flag="maybe")
        # A mapping round-trip preserves the separated identity.
        self.assertEqual(
            RunOutcome.from_mapping(payload).observed_model, "openai/gpt-6.2-borealis")

    def test_judge_verdict_validates_vocabularies(self) -> None:
        verdict = JudgeVerdict(
            ship="nits", failure_class="spec_miss", vs_reference="valid_alternative",
            reasons=["minor"], confidence=0.5,
        )
        self.assertEqual(verdict.to_dict()["reasons"], ["minor"])
        for bad in (
            {"ship": "maybe"},
            {"ship": "yes", "failure_class": "whoops"},
            {"ship": "yes", "vs_reference": "identical"},
            {"ship": "yes", "confidence": 2.0},
        ):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    JudgeVerdict(**{"ship": "yes", **bad})
        self.assertEqual(VALID_SHIP, ("yes", "nits", "no"))
        self.assertIn("test_weakening", VALID_FAILURE_CLASS)
        self.assertIn("valid_alternative", VALID_VS_REF)

    def test_judge_provenance_resume_key_covers_identity_and_thinking(self) -> None:
        base = dict(
            judge_type="review",
            judge_id="packet-1",
            model="judge-model",
            thinking="high",
            experiment_sha256="e" * 64,
            rubrics_sha256="r" * 64,
        )
        provenance = JudgeProvenance(**base)
        self.assertTrue(provenance.matches(JudgeProvenance(**base)))
        for field, value in (
            ("judge_type", "synthesis"),
            ("judge_id", "packet-2"),
            ("thinking", "low"),
            ("thinking", None),
            ("experiment_sha256", "x" * 64),
            ("rubrics_sha256", "y" * 64),
        ):
            with self.subTest(field=field, value=value):
                self.assertFalse(provenance.matches(JudgeProvenance(**{**base, field: value})))
        self.assertFalse(provenance.matches("not provenance"))  # type: ignore[arg-type]
        self.assertEqual(
            JudgeProvenance.from_mapping({**base, "extra": 1}).resume_key(),
            provenance.resume_key(),
        )

    def test_experiment_identity_binds_content_and_rubrics(self) -> None:
        arguments = dict(
            case_id="a", arm="demo", kind="implementation", base_sha="b",
            reference_sha="r", brief_sha256="h", corpus_sha256="c", rubrics_sha256="q",
        )
        identity = ExperimentIdentity.build(**arguments)
        self.assertTrue(identity.matches(ExperimentIdentity.build(**arguments)))
        self.assertFalse(
            identity.matches(ExperimentIdentity.build(**{**arguments, "brief_sha256": "other"}))
        )
        self.assertEqual(identity.to_dict()["case_id"], "a")
        # Arm identity is part of the payload: two arms are two experiments.
        self.assertNotEqual(
            identity.experiment_sha256,
            ExperimentIdentity.build(**{**arguments, "arm": "other"}).experiment_sha256,
        )


# --------------------------------------------------------------------------- #
# corpus.toml
# --------------------------------------------------------------------------- #

TOML_CORPUS = """
id = "demo"
description = "Two repositories, four runners."

[repos]
app = "https://example.test/app.git"
web = "https://example.test/web.git"

[runners.pytest]
cmd = ["python3", "-B", "-m", "pytest", "-q"]

[runners.unittest]
cmd = ["python3", "-B", "-m", "unittest", "-v"]

[runners.vitest]
cmd = ["npx", "vitest", "run"]
cwd = "web"

[runners.custom]
cmd = ["make", "check"]

[rubrics]
path = "rubrics.json"

[cases.fix-login]
kind = "implementation"
repo = "app"
route = "S"
base_sha = "1111"
reference_sha = "2222"
brief_file = "briefs/fix-login.md"
writable = ["src/login.py", "tests/test_login.py"]
context = ["src/login.py"]
overlay = ["tests/test_login.py"]
clean_configs = ["pyproject.toml"]
visible = { runner = "pytest", selectors = ["tests/test_login.py::LoginTests::test_ok"] }
hidden = { runner = "pytest", selectors = ["tests/test_login_hidden.py"] }

[cases.update-copy]
spec = "cases/update-copy.json"

[cases.guard-design]
route = "S"
kind = "design"
repo = "web"
brief = "Design the guard."
visible = ["bash", "scripts/ci.sh"]
hidden = { runner = "custom" }
ticket = "kept in extra"

[cases.vitest-suite]
route = "W"
repo = "web"
brief = "Cover the widget."
runner_note = "runner declared per case"
visible = { runner = "vitest", selectors = ["src/widget.test.ts"] }
"""

RUBRICS_JSON = {
    "fix-login": {
        "tier": "S",
        "summary": "Repair the login flow.",
        "hard_stuff": ["The flow works.", "Tests cover it."],
        "watch_outs": ["Suppressing the failing assertion."],
    },
    "update-copy": {
        "tier": "W",
        "summary": "Update copy.",
        "hard_stuff": ["Copy matches."],
        "watch_outs": [],
    },
}

UPDATE_COPY_SPEC = {
    "repo": "web",
    "route": "W",
    "base_sha": "3333",
    "reference_sha": "4444",
    "brief": "Update the copy.",
    "writable": ["src/copy.ts"],
    "hidden": {"runner": "vitest", "selectors": ["src/copy.test.ts"]},
    "origin": "json-spec",
}


class TomlCorpusTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.write_corpus()

    def write_corpus(self) -> None:
        (self.root / "briefs").mkdir(exist_ok=True)
        (self.root / "cases").mkdir(exist_ok=True)
        (self.root / "briefs" / "fix-login.md").write_text("Fix the login flow.\n", encoding="utf-8")
        (self.root / "cases" / "update-copy.json").write_text(
            json.dumps(UPDATE_COPY_SPEC), encoding="utf-8"
        )
        (self.root / "rubrics.json").write_text(json.dumps(RUBRICS_JSON), encoding="utf-8")
        (self.root / "corpus.toml").write_text(TOML_CORPUS, encoding="utf-8")

    def load(self, route: str | None = None) -> Corpus:
        return load_corpus(self.root, route)

    # -- structure ------------------------------------------------------------

    def test_loads_repos_runners_and_cases(self) -> None:
        corpus = self.load()
        self.assertEqual(corpus.id, "demo")
        self.assertFalse(corpus.legacy)
        self.assertEqual(corpus.root, self.root)
        self.assertEqual(sorted(corpus.cases), ["fix-login", "guard-design", "update-copy", "vitest-suite"])
        self.assertEqual(
            corpus.repos, {"app": "https://example.test/app.git", "web": "https://example.test/web.git"}
        )
        self.assertEqual(sorted(corpus.runners), ["custom", "pytest", "unittest", "vitest"])
        self.assertEqual(corpus.runners["vitest"]["cwd"], "web")
        self.assertEqual(corpus.runners["custom"]["cmd"], ["make", "check"])

    def test_brief_file_is_hashed_as_bytes(self) -> None:
        case = self.load().case("fix-login")
        self.assertEqual(case.brief, "Fix the login flow.\n")
        self.assertEqual(
            case.brief_sha256,
            hashlib.sha256((self.root / "briefs" / "fix-login.md").read_bytes()).hexdigest(),
        )

    def test_checks_declare_runners_commands_and_clean_configs(self) -> None:
        corpus = self.load()
        case = corpus.case("fix-login")
        self.assertEqual(case.visible.runner, "pytest")
        self.assertEqual(
            case.visible.argv(corpus.runners),
            ["python3", "-B", "-m", "pytest", "-q", "tests/test_login.py::LoginTests::test_ok"],
        )
        self.assertEqual(case.hidden.argv(corpus.runners), ["python3", "-B", "-m", "pytest", "-q", "tests/test_login_hidden.py"])
        self.assertEqual(case.clean_configs, ("pyproject.toml",))
        self.assertEqual(case.overlay, ("tests/test_login.py",))
        self.assertEqual(case.rubric.tier, "S")

    def test_argv_form_check_is_used_verbatim(self) -> None:
        case = self.load().case("guard-design")
        self.assertEqual(case.visible.runner, "custom")
        self.assertEqual(case.visible.command, ("bash", "scripts/ci.sh"))
        self.assertEqual(case.visible.argv({"custom": {"cmd": ["ignored"]}}), ["bash", "scripts/ci.sh"])
        self.assertTrue(case.manual)
        self.assertEqual(case.kind, "design")

    def test_unknown_case_keys_survive_in_extra(self) -> None:
        case = self.load().case("guard-design")
        self.assertEqual(case.extra.get("ticket"), "kept in extra")
        self.assertEqual(self.load().case("vitest-suite").extra.get("runner_note"), "runner declared per case")

    def test_per_case_json_spec_is_merged(self) -> None:
        corpus = self.load()
        case = corpus.case("update-copy")
        self.assertEqual(case.repo, "web")
        self.assertEqual(case.route, "W")
        self.assertEqual(case.base_sha, "3333")
        self.assertEqual(case.reference_sha, "4444")
        self.assertEqual(case.writable, ("src/copy.ts",))
        self.assertEqual(case.hidden.argv(corpus.runners), ["npx", "vitest", "run", "src/copy.test.ts"])
        self.assertEqual(case.rubric.tier, "W")
        self.assertEqual(case.extra.get("origin"), "json-spec")

    def test_sidecar_rubrics_and_their_digest(self) -> None:
        corpus = self.load()
        rubric = corpus.case("fix-login").rubric
        self.assertEqual(rubric.task_id, "fix-login")
        self.assertEqual(rubric.hard_stuff, ("The flow works.", "Tests cover it."))
        self.assertEqual(
            corpus.rubrics_sha256,
            hashlib.sha256((self.root / "rubrics.json").read_bytes()).hexdigest(),
        )

    def test_cases_without_a_rubric_load_without_one(self) -> None:
        corpus = self.load()
        self.assertIsNone(corpus.case("guard-design").rubric)
        self.assertIsNone(corpus.case("vitest-suite").rubric)

    def test_rubric_may_be_declared_as_a_root_relative_json_file(self) -> None:
        (self.root / "rubrics" ).mkdir()
        (self.root / "rubrics" / "guard-design.json").write_text(
            json.dumps({"tier": "S", "summary": "Guard rubric.", "hard_stuff": ["g"]}),
            encoding="utf-8",
        )
        (self.root / "corpus.toml").write_text(
            TOML_CORPUS.replace(
                'ticket = "kept in extra"', 'ticket = "kept in extra"\nrubric = "rubrics/guard-design.json"'
            ),
            encoding="utf-8",
        )
        rubric = self.load().case("guard-design").rubric
        self.assertEqual(rubric.task_id, "guard-design")
        self.assertEqual(rubric.summary, "Guard rubric.")
        self.assertEqual(rubric.hard_stuff, ("g",))
        self.assertEqual(rubric.watch_outs, ())

    def test_a_check_declaring_neither_runner_nor_command_is_refused(self) -> None:
        (self.root / "corpus.toml").write_text(
            TOML_CORPUS.replace(
                'hidden = { runner = "custom" }', "hidden = { env_name = \"nothing\" }"
            ),
            encoding="utf-8",
        )
        with self.assertRaises(ValueError) as caught:
            self.load()
        self.assertIn("neither a runner nor a command", str(caught.exception))

    def test_route_filter_selects_a_single_route(self) -> None:
        corpus = self.load("S")
        self.assertEqual(sorted(corpus.cases), ["fix-login", "guard-design"])
        self.assertEqual(sorted(self.load("W").cases), ["update-copy", "vitest-suite"])
        self.assertEqual(self.load("nope").cases, {})

    # -- integrity ------------------------------------------------------------

    def test_digests_are_deterministic_and_content_addressed(self) -> None:
        first, second = self.load(), self.load()
        self.assertEqual(first.corpus_sha256, second.corpus_sha256)
        self.assertEqual(first.rubrics_sha256, second.rubrics_sha256)
        self.assertEqual(len(first.corpus_sha256), 64)
        # The digest identifies the corpus, not the slice a caller asked for.
        self.assertEqual(self.load("S").corpus_sha256, first.corpus_sha256)
        self.assertLess(len(self.load("S").cases), len(first.cases))

    def test_corpus_digest_tracks_case_content_and_checks(self) -> None:
        original = self.load().corpus_sha256
        (self.root / "briefs" / "fix-login.md").write_text("Fix it differently.\n", encoding="utf-8")
        self.assertNotEqual(self.load().corpus_sha256, original)
        self.write_corpus()
        self.assertEqual(self.load().corpus_sha256, original)
        text = TOML_CORPUS.replace(
            'selectors = ["tests/test_login.py::LoginTests::test_ok"]',
            'selectors = ["tests/test_login.py::LoginTests::test_other"]',
        )
        (self.root / "corpus.toml").write_text(text, encoding="utf-8")
        self.assertNotEqual(self.load().corpus_sha256, original)

    def test_brief_drift_is_refused(self) -> None:
        (self.root / "corpus.toml").write_text(
            TOML_CORPUS.replace(
                'brief_file = "briefs/fix-login.md"',
                'brief_file = "briefs/fix-login.md"\nbrief_sha256 = "deadbeef"',
            ),
            encoding="utf-8",
        )
        with self.assertRaises(ValueError) as caught:
            self.load()
        self.assertIn("brief drift", str(caught.exception))

    def test_declared_brief_digest_is_accepted_when_it_matches(self) -> None:
        digest = hashlib.sha256((self.root / "briefs" / "fix-login.md").read_bytes()).hexdigest()
        (self.root / "corpus.toml").write_text(
            TOML_CORPUS.replace(
                'brief_file = "briefs/fix-login.md"',
                f'brief_file = "briefs/fix-login.md"\nbrief_sha256 = "{digest}"',
            ),
            encoding="utf-8",
        )
        self.assertEqual(self.load().case("fix-login").brief_sha256, digest)

    def test_unknown_declared_keys_are_refused(self) -> None:
        (self.root / "corpus.toml").write_text(
            TOML_CORPUS + "\n[typoo]\nx = 1\n", encoding="utf-8"
        )
        with self.assertRaises(ValueError) as caught:
            self.load()
        self.assertIn("unknown top-level keys", str(caught.exception))

        (self.root / "corpus.toml").write_text(
            TOML_CORPUS.replace(
                'visible = { runner = "pytest", selectors = ["tests/test_login.py::LoginTests::test_ok"] }',
                'visible = { runnerr = "pytest" }',
            ),
            encoding="utf-8",
        )
        with self.assertRaises(ValueError) as caught:
            self.load()
        self.assertIn("unknown keys", str(caught.exception))

    def test_missing_or_empty_corpus_is_refused(self) -> None:
        empty = self.root / "empty"
        empty.mkdir()
        with self.assertRaises(ValueError):
            load_corpus(empty)
        with self.assertRaises(ValueError):
            load_corpus(self.root / "nowhere")
        (empty / "corpus.toml").write_text('id = "empty"\n', encoding="utf-8")
        with self.assertRaises(ValueError):
            load_corpus(empty)

    def test_invalid_toml_and_invalid_json_are_reported(self) -> None:
        (self.root / "corpus.toml").write_text("id = \n", encoding="utf-8")
        with self.assertRaises(ValueError) as caught:
            self.load()
        self.assertIn("valid TOML", str(caught.exception))
        self.write_corpus()
        (self.root / "rubrics.json").write_text("{not json", encoding="utf-8")
        with self.assertRaises(ValueError) as caught:
            self.load()
        self.assertIn("not valid JSON", str(caught.exception))

    def test_missing_referenced_files_are_reported(self) -> None:
        (self.root / "corpus.toml").write_text(
            TOML_CORPUS.replace("cases/update-copy.json", "cases/gone.json"), encoding="utf-8"
        )
        with self.assertRaises(ValueError) as caught:
            self.load()
        self.assertIn("missing path", str(caught.exception))

    def test_corpus_file_path_may_be_passed_directly(self) -> None:
        corpus = load_corpus(self.root / "corpus.toml")
        self.assertEqual(corpus.case("fix-login").id, "fix-login")

    def test_loader_can_be_pinned_while_both_layouts_coexist(self) -> None:
        """A corpus mid-migration keeps both layouts; the loader is asked, not guessed."""
        (self.root / "corpus" / "N").mkdir(parents=True)
        (self.root / "corpus" / "N" / "legacy-case.json").write_text(
            json.dumps(
                {
                    "id": "legacy-case",
                    "route": "N",
                    "base": "a" * 40,
                    "reference": "b" * 40,
                    "brief": "Legacy brief.",
                }
            ),
            encoding="utf-8",
        )
        # Default: the supported format wins when a corpus.toml is present.
        self.assertFalse(self.load().legacy)
        # Pinned to the adapter, the old layout is read from the same directory.
        legacy = load_corpus(self.root, legacy=True)
        self.assertTrue(legacy.legacy)
        self.assertEqual(sorted(legacy.cases), ["legacy-case"])
        # Pinned to corpus.toml, a directory without one fails instead of guessing.
        bare = self.root / "bare"
        bare.mkdir()
        with self.assertRaises(ValueError) as caught:
            load_corpus(bare, legacy=False)
        self.assertIn("declares no corpus.toml", str(caught.exception))
        with self.assertRaises(ValueError):
            load_corpus(self.root / "absent", legacy=True)

    def test_a_migrated_case_keeps_the_legacy_frozen_revisions(self) -> None:
        """Migration rewrites the declaration, never the pinned inputs."""
        brief = "Migrated brief.\n"
        (self.root / "corpus" / "S" / "shared-case.md").parent.mkdir(parents=True, exist_ok=True)
        (self.root / "corpus" / "S" / "shared-case.json").write_text(
            json.dumps(
                {
                    "id": "shared-case",
                    "route": "S",
                    "base": "a" * 40,
                    "reference": "b" * 40,
                    "brief": brief,
                    "visible": ["python3", "-m", "pytest", "tests/test_shared.py"],
                }
            ),
            encoding="utf-8",
        )
        (self.root / "corpus.toml").write_text(
            TOML_CORPUS
            + "\n[cases.shared-case]\n"
            + 'route = "S"\nkind = "implementation"\nrepo = "app"\n'
            + f'base_sha = "{"a" * 40}"\nreference_sha = "{"b" * 40}"\n'
            + f'brief_sha256 = "{_sha256_text(brief)}"\nbrief = """{brief}"""\n'
            + 'visible = ["python3", "-m", "pytest", "tests/test_shared.py"]\n',
            encoding="utf-8",
        )
        migrated = load_corpus(self.root)
        legacy = load_corpus(self.root, legacy=True)
        self.assertFalse(migrated.legacy)
        shared = set(migrated.cases) & set(legacy.cases)
        self.assertIn("shared-case", shared)
        for case_id in sorted(shared):
            with self.subTest(case_id=case_id):
                new, old = migrated.case(case_id), legacy.case(case_id)
                self.assertEqual(new.base_sha, old.base_sha)
                self.assertEqual(new.reference_sha, old.reference_sha)
                self.assertEqual(new.route, old.route)
                self.assertEqual(new.brief, old.brief)
                self.assertEqual(new.brief_sha256, old.brief_sha256)
                self.assertEqual(new.visible.argv(), old.visible.argv())

    # -- path confinement -----------------------------------------------------

    def rewrite(self, old: str, new: str) -> None:
        (self.root / "corpus.toml").write_text(
            TOML_CORPUS.replace(old, new), encoding="utf-8"
        )

    def test_a_case_id_may_not_carry_a_separator_or_climb(self) -> None:
        for hostile in ('../evil', '..', 'a/b', '.hidden/..'):
            with self.subTest(case_id=hostile):
                self.write_corpus()
                self.rewrite("[cases.vitest-suite]", f'[cases."{hostile}"]')
                with self.assertRaises(ValueError) as caught:
                    self.load()
                self.assertIn("no separators and no traversal", str(caught.exception))

    def test_an_empty_case_id_is_refused(self) -> None:
        self.rewrite("[cases.vitest-suite]", '[cases.""]')
        with self.assertRaises(ValueError) as caught:
            self.load()
        self.assertIn("id", str(caught.exception))

    def test_a_dotted_case_id_is_still_accepted(self) -> None:
        self.rewrite("[cases.vitest-suite]", '[cases."v2.widget-suite"]')
        self.assertIn("v2.widget-suite", self.load().cases)

    def test_absolute_and_traversal_paths_are_refused_in_every_field(self) -> None:
        declarations = {
            'writable = ["src/login.py", "tests/test_login.py"]': (
                'writable = ["/etc/passwd"]',
                'writable = ["src/../../etc/passwd"]',
            ),
            'context = ["src/login.py"]': (
                'context = ["/etc/passwd"]',
                'context = ["../secrets"]',
            ),
            'overlay = ["tests/test_login.py"]': (
                'overlay = ["/etc/passwd"]',
                'overlay = ["tests/../../escape"]',
            ),
            'clean_configs = ["pyproject.toml"]': (
                'clean_configs = ["/etc/passwd"]',
                'clean_configs = ["../pyproject.toml"]',
            ),
        }
        for needle, hostile_values in declarations.items():
            for hostile in hostile_values:
                with self.subTest(declaration=hostile):
                    self.write_corpus()
                    self.rewrite(needle, hostile)
                    with self.assertRaises(ValueError) as caught:
                        self.load()
                    self.assertIn("relative path", str(caught.exception))

    def test_an_empty_path_is_refused(self) -> None:
        self.rewrite('writable = ["src/login.py", "tests/test_login.py"]', 'writable = [""]')
        with self.assertRaises(ValueError) as caught:
            self.load()
        self.assertIn("non-empty relative path", str(caught.exception))

    def test_a_json_spec_is_confined_like_an_inline_table(self) -> None:
        (self.root / "cases" / "update-copy.json").write_text(
            json.dumps({**UPDATE_COPY_SPEC, "writable": ["../../outside.ts"]}), encoding="utf-8"
        )
        with self.assertRaises(ValueError) as caught:
            self.load()
        self.assertIn("update-copy", str(caught.exception))

    def test_a_clean_case_still_loads_its_paths_verbatim(self) -> None:
        case = self.load().case("fix-login")
        self.assertEqual(case.writable, ("src/login.py", "tests/test_login.py"))
        self.assertEqual(case.context, ("src/login.py",))
        self.assertEqual(case.overlay, ("tests/test_login.py",))
        self.assertEqual(case.clean_configs, ("pyproject.toml",))


class RubricRenderingTests(unittest.TestCase):
    def test_render_is_deterministic_and_complete(self) -> None:
        rubric = RubricSpec(
            task_id="case-1",
            tier="N",
            summary="  Trim me.  ",
            hard_stuff=["One.", "Two."],
            watch_outs=["Trap."],
        )
        text = render_rubric_markdown(rubric)
        self.assertEqual(text, render_rubric_markdown(rubric))
        self.assertTrue(text.startswith("# Rubric: case-1\n\nTier: N\n"))
        self.assertIn("## Summary\n\nTrim me.\n", text)
        self.assertIn("## Hard stuff to verify\n\n1. One.\n2. Two.\n", text)
        self.assertIn("## Watch outs / superficial traps\n\n1. Trap.\n", text)
        self.assertTrue(text.endswith("\n"))
        self.assertNotIn(" \n", text)

    def test_render_omits_absent_tier_and_empty_lists(self) -> None:
        text = render_rubric_markdown(RubricSpec(task_id="case-2"))
        self.assertNotIn("Tier:", text)
        self.assertIn("## Hard stuff to verify\n\n\n## Watch outs", text)


# --------------------------------------------------------------------------- #
# Legacy corpus adapter
# --------------------------------------------------------------------------- #

LEGACY_CASES = {
    "alpha-1": {
        "task": "alpha-1",
        "repo": "agent.git",
        "base": "a" * 40,
        "reference": "b" * 40,
        "tree": "c" * 40,
        "title": "Alpha",
        "kind": "integration",
        "route": "N",
        "plan": 7,
        "proof": "https://example.test/proof",
        "frozen_sha256": "f" * 64,
        "prompt_sha256": hashlib.sha256(b"Alpha brief.\n").hexdigest(),
    }
}

LEGACY_SPEC_ALPHA = {
    "id": "alpha-1",
    "route": "N",
    "base": "a" * 40,
    "reference": "b" * 40,
    "brief": "ignored inline brief",
    "writable": ["scripts/alpha.py"],
    "context": ["scripts/alpha.py"],
    "overlay": ["scripts/test_alpha.py"],
    "visible": ["python3", "-B", "-m", "pytest", "-q", "scripts/test_alpha.py", "-k", "green"],
    "hidden": ["python3", "-B", "-m", "pytest", "-q", "scripts/test_alpha.py", "-k", "hidden"],
}

LEGACY_SPEC_BETA = {
    "id": "beta-2",
    "route": "X",
    "base": "d" * 40,
    "reference": "e" * 40,
    "otto": "0" * 40,
    "brief": "Beta brief.",
    "writable": ["src/beta.py"],
    "visible": ["python3", "-m", "pytest", "src/test_beta.py"],
}

LEGACY_RUBRICS = {
    "alpha-1": {"tier": "N", "summary": "Alpha rubric.", "hard_stuff": ["A"], "watch_outs": ["B"]},
    "beta-2": {"tier": "X", "summary": "Beta rubric.", "hard_stuff": [], "watch_outs": []},
}


class LegacyCorpusTests(unittest.TestCase):
    """The adapter must read the old layout without a single value hardcoded."""

    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        (self.root / "corpus" / "N").mkdir(parents=True)
        (self.root / "corpus" / "X").mkdir(parents=True)
        (self.root / "briefs").mkdir()
        (self.root / "briefs" / "alpha-1.md").write_text("Alpha brief.\n", encoding="utf-8")
        (self.root / "cases.json").write_text(json.dumps(LEGACY_CASES), encoding="utf-8")
        (self.root / "rubrics.json").write_text(json.dumps(LEGACY_RUBRICS), encoding="utf-8")
        (self.root / "corpus" / "N" / "alpha-1.json").write_text(
            json.dumps(LEGACY_SPEC_ALPHA), encoding="utf-8"
        )
        (self.root / "corpus" / "X" / "beta-2.json").write_text(
            json.dumps(LEGACY_SPEC_BETA), encoding="utf-8"
        )

    def load(self, route: str | None = None) -> Corpus:
        return load_corpus(self.root, route)

    def test_loads_a_synthetic_legacy_layout(self) -> None:
        corpus = self.load()
        self.assertTrue(corpus.legacy)
        self.assertEqual(corpus.id, self.root.name)
        self.assertEqual(sorted(corpus.cases), ["alpha-1", "beta-2"])
        self.assertEqual(corpus.routes(), ("N", "X"))
        self.assertEqual(corpus.runners, {})

    def test_brief_file_digest_must_match_the_recorded_prompt_digest(self) -> None:
        corpus = self.load()
        alpha = corpus.case("alpha-1")
        self.assertEqual(alpha.brief, "Alpha brief.\n")
        self.assertEqual(alpha.brief_sha256, LEGACY_CASES["alpha-1"]["prompt_sha256"])
        # The brief file wins over the inline spec copy.
        self.assertNotEqual(alpha.brief, LEGACY_SPEC_ALPHA["brief"])
        (self.root / "briefs" / "alpha-1.md").write_text("Drifted.\n", encoding="utf-8")
        with self.assertRaises(ValueError) as caught:
            self.load()
        self.assertIn("brief drift", str(caught.exception))

    def test_inline_briefs_hash_their_own_text(self) -> None:
        beta = self.load().case("beta-2")
        self.assertEqual(beta.brief, "Beta brief.")
        self.assertEqual(beta.brief_sha256, _sha256_text("Beta brief."))
        self.assertEqual(beta.repo, "")
        self.assertEqual(beta.route, "X")

    def test_legacy_checks_keep_their_full_argv(self) -> None:
        alpha = self.load().case("alpha-1")
        self.assertEqual(alpha.visible.runner, "custom")
        self.assertEqual(
            alpha.visible.argv(), LEGACY_SPEC_ALPHA["visible"]
        )
        self.assertEqual(alpha.hidden.argv(), LEGACY_SPEC_ALPHA["hidden"])
        self.assertIsNone(self.load().case("beta-2").hidden)

    def test_metadata_is_preserved_without_hardcoding(self) -> None:
        alpha = self.load().case("alpha-1")
        self.assertEqual(alpha.kind, "implementation")
        self.assertEqual(alpha.extra["kind_raw"], "integration")
        self.assertEqual(alpha.extra["frozen_sha256"], "f" * 64)
        self.assertEqual(alpha.extra["tree"], "c" * 40)
        self.assertEqual(alpha.extra["plan"], 7)
        self.assertEqual(alpha.extra["proof"], "https://example.test/proof")
        self.assertEqual(alpha.writable, ("scripts/alpha.py",))
        self.assertEqual(alpha.clean_configs, ())
        self.assertEqual(alpha.visible.runner, "custom")

    def test_rubrics_digest_is_the_sidecar_bytes(self) -> None:
        corpus = self.load()
        self.assertEqual(
            corpus.rubrics_sha256,
            hashlib.sha256((self.root / "rubrics.json").read_bytes()).hexdigest(),
        )
        self.assertEqual(corpus.case("alpha-1").rubric.hard_stuff, ("A",))
        self.assertEqual(corpus.case("beta-2").rubric.tier, "X")

    def test_repos_are_derived_from_the_recorded_repo_names(self) -> None:
        corpus = self.load()
        self.assertEqual(sorted(corpus.repos), ["agent.git"])
        self.assertTrue(corpus.repos["agent.git"].endswith("agent.git"))

    def test_route_filter_and_corpus_digest(self) -> None:
        self.assertEqual(sorted(self.load("X").cases), ["beta-2"])
        self.assertEqual(sorted(self.load("N").cases), ["alpha-1"])
        self.assertEqual(self.load("N").corpus_sha256, self.load().corpus_sha256)
        self.assertEqual(self.load().corpus_sha256, self.load().corpus_sha256)

    def test_corpus_directory_may_be_passed_directly(self) -> None:
        corpus = load_corpus(self.root / "corpus")
        self.assertEqual(sorted(corpus.cases), ["alpha-1", "beta-2"])
        self.assertTrue(corpus.legacy)

    def test_empty_directory_is_refused(self) -> None:
        empty = self.root / "nothing"
        empty.mkdir()
        with self.assertRaises(ValueError):
            load_corpus(empty)

    # -- path confinement -----------------------------------------------------

    def rewrite_spec(self, name: str, payload: dict) -> None:
        (self.root / "corpus" / "N" / f"{name}.json").write_text(
            json.dumps(payload), encoding="utf-8"
        )

    def test_a_traversing_case_id_is_refused(self) -> None:
        self.rewrite_spec("alpha-1", {**LEGACY_SPEC_ALPHA, "id": "../escape"})
        with self.assertRaises(ValueError) as caught:
            self.load()
        self.assertIn("no separators and no traversal", str(caught.exception))

    def test_declared_paths_are_confined_in_the_legacy_layout(self) -> None:
        for field in ("writable", "context", "overlay", "clean_configs"):
            for hostile in ("/etc/passwd", "../escape", "a/../../escape", ""):
                with self.subTest(field=field, path=hostile):
                    (self.root / "corpus" / "N" / "alpha-1.json").write_text(
                        json.dumps({**LEGACY_SPEC_ALPHA, field: [hostile]}), encoding="utf-8"
                    )
                    with self.assertRaises(ValueError) as caught:
                        self.load()
                    self.assertIn("relative path", str(caught.exception))
        self.rewrite_spec("alpha-1", LEGACY_SPEC_ALPHA)
        self.assertEqual(self.load().case("alpha-1").writable, ("scripts/alpha.py",))


@unittest.skipUnless(REAL_LEGACY_AVAILABLE, f"missing legacy layout at {REAL_LEGACY_CORPUS}")
class RealLegacyCorpusTests(unittest.TestCase):
    """The adapter against the live corpus, if this machine still has it."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.corpus = load_corpus(REAL_LEGACY_CORPUS, legacy=True)
        cls.rubrics_bytes = (REAL_LEGACY_CORPUS / "rubrics.json").read_bytes()
        cls.recorded = json.loads((REAL_LEGACY_CORPUS / "cases.json").read_text(encoding="utf-8"))

    def test_every_recorded_case_loads_once_per_route(self) -> None:
        cases = self.corpus.cases
        self.assertTrue(self.corpus.legacy)
        # One case per route directory plus one per recorded JSON record, no duplicates.
        spec_ids = {
            path.stem
            for route_dir in (REAL_LEGACY_CORPUS / "corpus").iterdir()
            if route_dir.is_dir()
            for path in route_dir.glob("*.json")
        }
        self.assertEqual(set(cases), spec_ids | set(self.recorded))
        self.assertEqual(
            set(self.corpus.routes()),
            {case.route for case in cases.values()},
        )
        for route in self.corpus.routes():
            self.assertEqual(
                {case.id for case in self.corpus.routed(route)},
                {case.id for case in cases.values() if case.route == route},
            )

    def test_rubrics_digest_matches_the_sidecar_and_every_case_has_one(self) -> None:
        self.assertEqual(
            self.corpus.rubrics_sha256, hashlib.sha256(self.rubrics_bytes).hexdigest()
        )
        recorded = json.loads(self.rubrics_bytes)
        self.assertEqual(set(recorded), set(self.corpus.cases))
        for case_id, case in self.corpus.cases.items():
            with self.subTest(case_id=case_id):
                self.assertIsNotNone(case.rubric)
                self.assertEqual(case.rubric.tier, recorded[case_id].get("tier"))

    def test_recorded_prompt_digests_are_reproduced_from_the_brief_files(self) -> None:
        checked = 0
        for case_id, record in self.recorded.items():
            expected = record.get("prompt_sha256")
            if not expected:
                continue
            brief = REAL_LEGACY_CORPUS / "briefs" / f"{case_id}.md"
            self.assertTrue(brief.is_file(), f"{case_id} has no brief file")
            digest = hashlib.sha256(brief.read_bytes()).hexdigest()
            self.assertEqual(digest, expected)
            self.assertEqual(self.corpus.case(case_id).brief_sha256, expected)
            checked += 1
        self.assertGreater(checked, 0)

    def test_recorded_frozen_digests_and_revisions_are_carried_through(self) -> None:
        for case_id, record in self.recorded.items():
            case = self.corpus.case(case_id)
            with self.subTest(case_id=case_id):
                if record.get("base"):
                    self.assertEqual(case.base_sha, record["base"])
                if record.get("reference"):
                    self.assertEqual(case.reference_sha, record["reference"])
                if record.get("frozen_sha256"):
                    self.assertEqual(case.extra["frozen_sha256"], record["frozen_sha256"])

    def test_manual_kinds_are_recognised_and_loaded_deterministically(self) -> None:
        manual = {case.id for case in self.corpus.cases.values() if case.manual}
        expected = {
            case_id
            for case_id, record in self.recorded.items()
            if record.get("kind") in MANUAL_KINDS
        }
        self.assertEqual(manual, expected)
        # Deterministic across loads, with the loader pinned either way.
        self.assertEqual(
            load_corpus(REAL_LEGACY_CORPUS, legacy=True).corpus_sha256,
            self.corpus.corpus_sha256,
        )

    def test_briefs_and_checks_are_present_for_every_case(self) -> None:
        for case in self.corpus.cases.values():
            with self.subTest(case_id=case.id):
                self.assertTrue(case.brief.strip())
                self.assertTrue(case.brief_sha256)

    @unittest.skipUnless(
        (REAL_LEGACY_CORPUS / "corpus.toml").is_file(),
        "the live corpus has not been migrated to corpus.toml yet",
    )
    def test_a_migrated_live_corpus_keeps_every_recorded_pin(self) -> None:
        """Once both layouts coexist, the TOML corpus must not lose cases or pins."""
        migrated = load_corpus(REAL_LEGACY_CORPUS)
        self.assertFalse(migrated.legacy)
        self.assertGreaterEqual(len(migrated.cases), len(self.corpus.cases))
        for case in migrated.cases.values():
            with self.subTest(case_id=case.id):
                self.assertTrue(case.base_sha)
                # A manual task is judged, not diffed against a recorded human
                # solution, so its reference commit may legitimately be absent.
                self.assertTrue(case.reference_sha or case.manual)
                self.assertTrue(case.brief_sha256)
                self.assertIsNotNone(case.rubric)
        # Revisions present in both layouts must be the same frozen inputs.
        for case_id in sorted(set(migrated.cases) & set(self.corpus.cases)):
            with self.subTest(case_id=case_id):
                self.assertEqual(
                    migrated.case(case_id).base_sha, self.corpus.case(case_id).base_sha
                )
                self.assertEqual(
                    migrated.case(case_id).reference_sha,
                    self.corpus.case(case_id).reference_sha,
                )
        # The pinned loader still reads the old layout beside it.
        self.assertTrue(load_corpus(REAL_LEGACY_CORPUS, legacy=True).legacy)


# --------------------------------------------------------------------------- #
# snapshots
# --------------------------------------------------------------------------- #


class SnapshotTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()

    # -- helpers --------------------------------------------------------------

    def make_repo(self) -> tuple[Path, str, str]:
        """A repository with a base commit and a reference (solution) commit."""
        repo = self.root / "repo"
        repo.mkdir()
        _git(repo, "init", "-q", "-b", "main")
        (repo / "app.py").write_text("VALUE = 1\n", encoding="utf-8")
        (repo / "tests").mkdir()
        (repo / "tests" / "test_app.py").write_text("assert 1\n", encoding="utf-8")
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "-m", "base")
        base = _git(repo, "rev-parse", "HEAD")
        (repo / "app.py").write_text("VALUE = 3\n", encoding="utf-8")
        (repo / "tests" / "test_app.py").write_text("assert 3\n", encoding="utf-8")
        (repo / "run.sh").write_text("#!/bin/sh\necho run\n", encoding="utf-8")
        os.chmod(repo / "run.sh", 0o755)
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "-m", "reference")
        return repo, base, _git(repo, "rev-parse", "HEAD")

    def export(self, repo: Path, sha: str, name: str) -> Path:
        dest = self.root / name
        snapshot.unpack_commit(repo, sha, dest)
        return dest

    # -- digests --------------------------------------------------------------

    def test_digest_is_stable_and_content_addressed(self) -> None:
        repo, base, reference = self.make_repo()
        first = self.export(repo, base, "first")
        second = self.export(repo, base, "second")
        digest = snapshot.tree_digest(first)
        self.assertEqual(digest, snapshot.tree_digest(first))
        self.assertEqual(digest, snapshot.tree_digest(second))
        self.assertNotEqual(digest, snapshot.tree_digest(self.export(repo, reference, "third")))
        (first / "app.py").write_text("VALUE = 2\n", encoding="utf-8")
        self.assertNotEqual(digest, snapshot.tree_digest(first))

    def test_digest_tracks_the_executable_bit(self) -> None:
        repo, base, _reference = self.make_repo()
        tree = self.export(repo, base, "tree")
        digest = snapshot.tree_digest(tree)
        os.chmod(tree / "app.py", 0o755)
        self.assertNotEqual(digest, snapshot.tree_digest(tree))
        os.chmod(tree / "app.py", 0o644)
        self.assertEqual(digest, snapshot.tree_digest(tree))

    def test_digest_refuses_missing_directories_and_symlinks(self) -> None:
        repo, base, _reference = self.make_repo()
        tree = self.export(repo, base, "tree")
        with self.assertRaises(ValueError):
            snapshot.tree_digest(self.root / "absent")
        os.symlink("app.py", tree / "link.py")
        with self.assertRaises(ValueError) as caught:
            snapshot.tree_digest(tree)
        self.assertIn("Symlink", str(caught.exception))
        with self.assertRaises(ValueError):
            snapshot.files_map(tree)

    def test_files_map_and_changed_files(self) -> None:
        repo, base, _reference = self.make_repo()
        tree = self.export(repo, base, "tree")
        original = snapshot.files_map(tree)
        self.assertEqual(set(original), {"app.py", "tests/test_app.py"})
        self.assertEqual(snapshot.changed_files(original, tree), [])
        (tree / "app.py").write_text("VALUE = 9\n", encoding="utf-8")
        (tree / "new.txt").write_text("new\n", encoding="utf-8")
        (tree / "tests" / "test_app.py").unlink()
        self.assertEqual(
            snapshot.changed_files(original, tree), ["app.py", "new.txt", "tests/test_app.py"]
        )
        # A pure mode change is a change: a run that chmods the tree is visible.
        fresh = self.export(repo, base, "fresh")
        os.chmod(fresh / "app.py", 0o755)
        self.assertEqual(snapshot.changed_files(snapshot.files_map(fresh), fresh), [])
        self.assertEqual(snapshot.changed_files(original, fresh), ["app.py"])

    # -- export ---------------------------------------------------------------

    def test_unpack_commit_is_history_free_and_normalised(self) -> None:
        repo, base, _reference = self.make_repo()
        tree = self.export(repo, base, "tree")
        self.assertFalse((tree / ".git").exists())
        self.assertEqual(sorted(item.name for item in tree.iterdir()), ["app.py", "tests"])
        self.assertEqual(os.stat(tree / "app.py").st_mode & 0o777, 0o644)
        self.assertEqual(os.stat(tree).st_mode & 0o777, 0o755)
        # A history-free export cannot reveal the reference commit.
        self.assertNotIn("VALUE = 3", (tree / "app.py").read_text(encoding="utf-8"))

    def test_unpack_commit_preserves_the_executable_bit(self) -> None:
        repo, _base, reference = self.make_repo()
        tree = self.export(repo, reference, "tree")
        self.assertEqual(os.stat(tree / "run.sh").st_mode & 0o777, 0o755)

    def test_unpack_commit_refuses_existing_destinations_and_bad_revisions(self) -> None:
        repo, base, _reference = self.make_repo()
        tree = self.export(repo, base, "tree")
        with self.assertRaises(FileExistsError):
            snapshot.unpack_commit(repo, base, tree)
        for bad in ("--upload-pack=touch pwned", "zzz", "", "not a sha"):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    snapshot.unpack_commit(repo, bad, self.root / f"x-{abs(hash(bad))}")
        with self.assertRaises(ValueError):
            snapshot.unpack_commit(self.root / "absent", base, self.root / "y")

    def test_overlay_commit_paths_restores_only_the_named_paths(self) -> None:
        repo, base, reference = self.make_repo()
        tree = self.export(repo, base, "tree")
        snapshot.overlay_commit_paths(repo, reference, tree, ("tests",))
        self.assertEqual((tree / "tests" / "test_app.py").read_text(encoding="utf-8"), "assert 3\n")
        self.assertEqual((tree / "app.py").read_text(encoding="utf-8"), "VALUE = 1\n")
        # Overlaying a path the commit does not have is a no-op, not an error.
        snapshot.overlay_commit_paths(repo, reference, tree, ("missing.txt",))
        snapshot.overlay_commit_paths(repo, reference, tree, ())
        self.assertEqual((tree / "app.py").read_text(encoding="utf-8"), "VALUE = 1\n")
        with self.assertRaises(ValueError):
            snapshot.overlay_commit_paths(repo, reference, self.root / "absent", ("tests",))

    # -- patches --------------------------------------------------------------

    def test_freeze_patch_round_trips_through_materialize_verified(self) -> None:
        repo, base, reference = self.make_repo()
        before = self.export(repo, base, "before")
        after = self.export(repo, reference, "after")
        patch = self.root / "run.patch"
        snapshot.freeze_patch(before, after, patch)
        text = patch.read_text(encoding="utf-8")
        self.assertIn("diff --git a/app.py b/app.py", text)
        self.assertNotIn(f"a/{before.name}/", text)

        rebuilt = self.root / "rebuilt"
        digest = snapshot.materialize_verified(repo, base, patch, rebuilt)
        self.assertEqual(digest, snapshot.tree_digest(after))
        self.assertEqual(
            (rebuilt / "app.py").read_text(encoding="utf-8"),
            (after / "app.py").read_text(encoding="utf-8"),
        )
        self.assertEqual(os.stat(rebuilt / "run.sh").st_mode & 0o777, 0o755)

    def test_materialize_verified_rejects_a_digest_mismatch(self) -> None:
        repo, base, reference = self.make_repo()
        patch = self.root / "run.patch"
        snapshot.freeze_patch(self.export(repo, base, "b"), self.export(repo, reference, "r"), patch)
        expected = snapshot.tree_digest(self.export(repo, base, "b2"))
        with self.assertRaises(ValueError) as caught:
            snapshot.materialize_verified(repo, base, patch, self.root / "rebuilt", expected)
        self.assertIn("expected", str(caught.exception))
        # A missing patch and a patch that does not fit are both refused.
        with self.assertRaises(ValueError):
            snapshot.materialize_verified(repo, base, self.root / "absent.patch", self.root / "r2")

    def test_materialize_verified_uses_the_resolved_patch_path(self) -> None:
        repo, base, reference = self.make_repo()
        patch = self.root / "run.patch"
        snapshot.freeze_patch(self.export(repo, base, "b"), self.export(repo, reference, "r"), patch)
        elsewhere = self.root / "elsewhere"
        elsewhere.mkdir()
        previous = Path.cwd()
        os.chdir(elsewhere)
        self.addCleanup(os.chdir, previous)
        rebuilt = self.root / "rebuilt"
        self.assertEqual(
            snapshot.materialize_verified(repo, base, Path("..") / patch.name, rebuilt),
            snapshot.tree_digest(self.export(repo, reference, "r2")),
        )

    def test_materialize_verified_rejects_a_patch_that_adds_a_symlink(self) -> None:
        """A patch may not smuggle a path out of the sandbox into the tree."""
        repo, base, _reference = self.make_repo()
        os.symlink("app.py", repo / "link.py")
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "-m", "add symlink")
        symlinked = _git(repo, "rev-parse", "HEAD")
        patch = self.root / "symlink.patch"
        snapshot.make_reference_patch(repo, base, symlinked, None, patch)
        with self.assertRaises(ValueError) as caught:
            snapshot.materialize_verified(repo, base, patch, self.root / "leaky")
        self.assertIn("Symlink", str(caught.exception))
        # Exporting a commit that contains one is refused for the same reason.
        with self.assertRaises(ValueError):
            snapshot.unpack_commit(repo, symlinked, self.root / "exported")

    def test_reference_patch_round_trips_including_limiting_and_deletion(self) -> None:
        repo, base, reference = self.make_repo()
        expected = snapshot.tree_digest(self.export(repo, reference, "ref"))
        full = self.root / "reference.patch"
        snapshot.make_reference_patch(repo, base, reference, None, full)
        self.assertEqual(
            snapshot.materialize_verified(repo, base, full, self.root / "full"), expected
        )

        limited = self.root / "limited.patch"
        snapshot.make_reference_patch(repo, base, reference, ("tests",), limited)
        partial = self.root / "partial"
        snapshot.materialize_verified(repo, base, limited, partial)
        self.assertEqual((partial / "tests" / "test_app.py").read_text(), "assert 3\n")
        self.assertEqual((partial / "app.py").read_text(), "VALUE = 1\n")

        _git(repo, "rm", "-q", "tests/test_app.py")
        _git(repo, "commit", "-q", "-m", "delete test")
        deleted = _git(repo, "rev-parse", "HEAD")
        removal = self.root / "removal.patch"
        snapshot.make_reference_patch(repo, reference, deleted, None, removal)
        before_removal = self.export(repo, reference, "before-removal")
        snapshot.apply_patch(before_removal, removal)
        self.assertFalse((before_removal / "tests" / "test_app.py").exists())
        # The same patch refuses to apply to a tree that is not its pre-image.
        with self.assertRaises(ValueError):
            snapshot.materialize_verified(repo, base, removal, self.root / "wrong-base")

    def test_binary_content_round_trips(self) -> None:
        repo = self.root / "repo"
        repo.mkdir()
        _git(repo, "init", "-q", "-b", "main")
        (repo / "blob.bin").write_bytes(bytes(range(256)))
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "-m", "base")
        base = _git(repo, "rev-parse", "HEAD")
        (repo / "blob.bin").write_bytes(bytes(range(255, -1, -1)))
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "-m", "reference")
        reference = _git(repo, "rev-parse", "HEAD")

        before = self.export(repo, base, "before")
        after = self.export(repo, reference, "after")
        patch = self.root / "binary.patch"
        snapshot.freeze_patch(before, after, patch)
        rebuilt = self.root / "rebuilt"
        self.assertEqual(
            snapshot.materialize_verified(repo, base, patch, rebuilt), snapshot.tree_digest(after)
        )
        self.assertEqual((rebuilt / "blob.bin").read_bytes(), bytes(range(255, -1, -1)))

    def test_empty_patch_is_a_no_op(self) -> None:
        repo, base, _reference = self.make_repo()
        first = self.export(repo, base, "first")
        second = self.export(repo, base, "second")
        patch = self.root / "empty.patch"
        snapshot.freeze_patch(first, second, patch)
        self.assertEqual(patch.stat().st_size, 0)
        snapshot.apply_patch(second, patch)
        self.assertEqual(snapshot.tree_digest(second), snapshot.tree_digest(first))

    def test_freeze_patch_requires_sibling_directories(self) -> None:
        repo, base, _reference = self.make_repo()
        tree = self.export(repo, base, "tree")
        with self.assertRaises(ValueError):
            snapshot.freeze_patch(tree, tree, self.root / "same.patch")


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
