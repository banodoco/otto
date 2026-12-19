"""Tests for ``otto.calibration.capture`` and the Astrid corpus.toml it serves.

Three properties carry the weight here:

* the capture resolves exact, unambiguous commits and validates every name and
  relative path before it writes anything;
* the red→green control gate is real -- a case whose visible check does not
  discriminate is refused and never lands on disk;
* ``capture_from_commit`` needs nothing but an id and a brief, discovering the
  writable scope and the test overlay from the commit itself.

The final class loads the live ``astrid-model-routes-pr/scripts/worker_replay``
corpus through ``corpus.toml`` when this machine still has it checked out.

Git repositories used here are disposable trees under
``tempfile.TemporaryDirectory`` with deterministic commit identities, matching
``tests/test_calibration_providers.py``.
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from otto.calibration import capture
from otto.calibration.cli import _parse_command
from otto.calibration.corpus import _case_from_table, load_corpus
from otto.cli import _parser

IDENTITY = {
    "GIT_AUTHOR_NAME": "Capture Test",
    "GIT_AUTHOR_EMAIL": "capture@example.test",
    "GIT_COMMITTER_NAME": "Capture Test",
    "GIT_COMMITTER_EMAIL": "capture@example.test",
    "GIT_CONFIG_GLOBAL": "/dev/null",
    "GIT_CONFIG_SYSTEM": "/dev/null",
}

#: The real Astrid worker-replay corpus, if this machine still has it checked out.
REAL_ASTRID_CORPUS = Path(
    "/Users/peteromalley/Documents/Otto-Development/astrid-model-routes-pr/scripts/worker_replay"
)

#: A visible check that is red until ``solution.py`` exists, reporting JUnit XML.
CHECK_SCRIPT = """#!/bin/sh
if [ -f solution.py ]; then rc=0; mark=''; else rc=1; mark='<failure/>'; fi
report="$OTTO_CALIBRATION_REPORT"
mkdir -p "$(dirname "$report")"
printf '%s' '<testsuite><testcase classname="t" name="test_solution">'"$mark"'</testcase></testsuite>' > "$report"
exit $rc
"""


def _git(repo: Path, *args: str) -> str:
    return subprocess.check_output(["git", *args], cwd=repo, env={**os.environ, **IDENTITY},
                                   text=True).strip()


def _write(path: Path, text: str, mode: int = 0o644) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    path.chmod(mode)


def _make_repo(root: Path) -> tuple[Path, str, str]:
    """A repo whose base commit fails the visible check and whose reference passes."""
    repo = root / "origin"
    repo.mkdir()
    _git(repo, "init", "-q")
    _write(repo / "run_check.sh", CHECK_SCRIPT, 0o755)
    _write(repo / "README.txt", "base\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "base")
    base_sha = _git(repo, "rev-parse", "HEAD")
    _write(repo / "solution.py", "solved = True\n")
    _write(repo / "test_solution.py", "def test_solution():\n    assert True\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "reference")
    return repo, base_sha, _git(repo, "rev-parse", "HEAD")


class _RepoCase(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.repo, self.base_sha, self.reference_sha = _make_repo(self.root)
        self.out = self.root / "cases"


# --------------------------------------------------------------------------- #
# git plumbing and small helpers
# --------------------------------------------------------------------------- #


class GitResolutionTests(_RepoCase):
    def test_head_resolves_to_an_exact_40_hex_commit(self) -> None:
        resolved = capture._resolve_commit(self.repo, "HEAD")
        self.assertEqual(resolved, self.reference_sha)
        self.assertRegex(resolved, r"^[0-9a-f]{40}$")

    def test_a_revision_expression_resolves_to_its_commit(self) -> None:
        self.assertEqual(capture._resolve_commit(self.repo, "HEAD^1"), self.base_sha)
        self.assertEqual(capture._resolve_commit(self.repo, self.base_sha[:10]), self.base_sha)

    def test_unknown_and_empty_revisions_are_refused(self) -> None:
        with self.assertRaises(ValueError):
            capture._resolve_commit(self.repo, "no-such-revision")
        with self.assertRaises(ValueError):
            capture._resolve_commit(self.repo, "   ")

    def test_origin_url_is_read_and_absent_origin_is_empty(self) -> None:
        self.assertEqual(capture._origin_url(self.repo), "")
        _git(self.repo, "remote", "add", "origin", "https://example.test/demo.git")
        self.assertEqual(capture._origin_url(self.repo), "https://example.test/demo.git")

    def test_commit_dates_and_diff_stat_are_recorded(self) -> None:
        self.assertTrue(capture._commit_date(self.repo, self.reference_sha))
        stat = capture._diff_stat(self.repo, self.base_sha, self.reference_sha)
        self.assertIn("solution.py", stat)

    def test_test_paths_are_recognised(self) -> None:
        for path in ("tests/test_a.py", "pkg/test_b.py", "scripts/test_c.py", "a/b_test.py"):
            with self.subTest(path=path):
                self.assertTrue(capture._is_test_path(path))
        for path in ("solution.py", "run_check.sh", "src/main.py"):
            with self.subTest(path=path):
                self.assertFalse(capture._is_test_path(path))


# --------------------------------------------------------------------------- #
# capture_case: validation, payload, reloadability
# --------------------------------------------------------------------------- #


class CaptureValidationTests(_RepoCase):
    def _capture(self, **overrides):
        values = dict(
            case_id="case-1", route="Z", base_sha=self.base_sha, reference_sha=self.reference_sha,
            brief="Do the thing.\n", writable=["solution.py"], overlay=["test_solution.py"],
            visible=["/bin/sh", "run_check.sh"], hidden=None, out_dir=self.out,
            verify_controls=False,
        )
        values.update(overrides)
        return capture.capture_case(self.repo, **values)

    def test_payload_carries_every_recreatable_field(self) -> None:
        payload = self._capture()
        for key in ("id", "route", "kind", "repo_url", "base_sha", "reference_sha",
                    "base_commit_date", "reference_commit_date", "reference_diff_stat",
                    "brief", "brief_sha256", "writable", "context", "overlay", "visible",
                    "hidden", "clean_configs", "rubric", "captured_at"):
            with self.subTest(key=key):
                self.assertIn(key, payload)
        self.assertEqual(payload["base_sha"], self.base_sha)
        self.assertEqual(payload["reference_sha"], self.reference_sha)
        self.assertEqual(payload["brief_sha256"],
                         hashlib.sha256(payload["brief"].encode("utf-8")).hexdigest())
        self.assertTrue((self.out / "case-1.json").is_file())

    def test_a_bad_case_id_is_refused(self) -> None:
        for bad in ("../escape", "a/b", "..", ""):
            with self.subTest(case_id=bad):
                with self.assertRaises(ValueError):
                    self._capture(case_id=bad)

    def test_absolute_and_traversing_paths_are_refused(self) -> None:
        for field in ("writable", "overlay", "context", "clean_configs"):
            with self.subTest(field=field):
                with self.assertRaises(ValueError):
                    self._capture(**{field: ["/etc/passwd"]})
                with self.assertRaises(ValueError):
                    self._capture(**{field: ["../outside"]})

    def test_rubric_is_normalised_without_the_task_id(self) -> None:
        payload = self._capture(rubric={"summary": "s", "hard_stuff": ["h"], "watch_outs": ["w"]})
        self.assertEqual(payload["rubric"],
                         {"tier": "", "summary": "s", "hard_stuff": ["h"], "watch_outs": ["w"]})
        self.assertIsNone(self._capture()["rubric"])

    def test_a_bad_rubric_is_refused(self) -> None:
        with self.assertRaises(ValueError):
            self._capture(rubric={"summary": "s", "unexpected": True})
        with self.assertRaises(TypeError):
            self._capture(rubric="not a table")

    def test_the_written_spec_reloads_through_the_corpus_loader(self) -> None:
        payload = self._capture(
            rubric={"summary": "s", "hard_stuff": ["h"], "watch_outs": ["w"]},
            context=["README.txt"], clean_configs=["run_check.sh"])
        spec = json.loads((self.out / "case-1.json").read_text(encoding="utf-8"))
        case = _case_from_table(self.out, "case-1", spec, {})
        self.assertEqual(case.id, "case-1")
        self.assertEqual(case.base_sha, payload["base_sha"])
        self.assertEqual(case.brief_sha256, payload["brief_sha256"])
        self.assertEqual(case.visible.command, ("/bin/sh", "run_check.sh"))
        self.assertEqual(case.rubric.summary, "s")
        # ``repo_url``/``captured_at``/diff metadata survive as extra, never dropped.
        self.assertEqual(case.extra["repo_url"], payload["repo_url"])

    def test_a_non_directory_repo_is_refused(self) -> None:
        with self.assertRaises(ValueError):
            capture.capture_case(self.root / "missing", case_id="x", route="Z",
                                 base_sha=self.base_sha, reference_sha=self.reference_sha,
                                 brief="b", writable=None, overlay=None, visible=None,
                                 hidden=None, out_dir=self.out, verify_controls=False)


# --------------------------------------------------------------------------- #
# capture_from_commit: effortless capture
# --------------------------------------------------------------------------- #


class CaptureFromCommitTests(_RepoCase):
    def test_base_defaults_to_the_reference_parent(self) -> None:
        payload = capture.capture_from_commit(
            self.repo, self.reference_sha, case_id="auto", route="Z", brief="b",
            out_dir=self.out, visible=["/bin/sh", "run_check.sh"], verify_controls=False)
        self.assertEqual(payload["base_sha"], self.base_sha)

    def test_writable_and_overlay_are_discovered_from_the_commit(self) -> None:
        payload = capture.capture_from_commit(
            self.repo, self.reference_sha, case_id="auto", route="Z", brief="b",
            out_dir=self.out, visible=["/bin/sh", "run_check.sh"], verify_controls=False)
        self.assertEqual(sorted(payload["writable"]), ["solution.py", "test_solution.py"])
        self.assertEqual(payload["overlay"], ["test_solution.py"])

    def test_explicit_scope_wins_over_discovery(self) -> None:
        payload = capture.capture_from_commit(
            self.repo, self.reference_sha, case_id="auto", route="Z", brief="b",
            out_dir=self.out, writable=["solution.py"], overlay=[], visible=None,
            verify_controls=False)
        self.assertEqual(payload["writable"], ["solution.py"])
        self.assertEqual(payload["overlay"], [])


# --------------------------------------------------------------------------- #
# the red→green gate (needs the offline sandbox)
# --------------------------------------------------------------------------- #


@unittest.skipUnless(sys.platform == "darwin", "macOS sandbox-exec containment")
class CaptureControlsTests(_RepoCase):
    def _capture(self, **overrides):
        values = dict(
            case_id="gate", route="Z", base_sha=self.base_sha, reference_sha=self.reference_sha,
            brief="b", writable=["solution.py"], overlay=["test_solution.py"],
            visible=["/bin/sh", "run_check.sh"], hidden=None, out_dir=self.out,
        )
        values.update(overrides)
        return capture.capture_case(self.repo, **values)

    def test_a_discriminating_case_is_verified_and_written(self) -> None:
        payload = self._capture()
        self.assertTrue((self.out / "gate.json").is_file())
        self.assertEqual(payload["base_sha"], self.base_sha)

    def test_a_case_whose_check_is_already_green_is_refused(self) -> None:
        with self.assertRaises(RuntimeError) as ctx:
            self._capture(visible=["/bin/sh", "-c", "exit 0"])
        self.assertIn("did not discriminate", str(ctx.exception))
        self.assertFalse((self.out / "gate.json").exists())

    def test_a_refused_case_removes_a_stale_file(self) -> None:
        self._capture()
        self.assertTrue((self.out / "gate.json").is_file())
        with self.assertRaises(RuntimeError):
            self._capture(visible=["/bin/sh", "-c", "exit 0"])
        self.assertFalse((self.out / "gate.json").exists())

    def test_a_case_with_no_visible_check_is_refused(self) -> None:
        with self.assertRaises(RuntimeError):
            self._capture(visible=None)


# --------------------------------------------------------------------------- #
# the ``otto calibrate capture`` front door
# --------------------------------------------------------------------------- #


class CaptureCliTests(_RepoCase):
    def _args(self, *extra: str):
        argv = ["calibrate", "capture", "--repo", str(self.repo), "--id", "cli-1",
                "--route", "Z", "--reference", self.reference_sha, "--brief", "b",
                "--out-dir", str(self.out), *extra]
        return _parser().parse_args(argv)

    def test_flags_parse_with_verification_on_by_default(self) -> None:
        args = self._args("--base", self.base_sha, "--visible", "/bin/sh run_check.sh")
        self.assertEqual(args.command, "calibrate")
        self.assertEqual(args.calibrate_command, "capture")
        self.assertEqual(args.case_id, "cli-1")
        self.assertEqual(args.base, self.base_sha)
        self.assertEqual(args.visible, "/bin/sh run_check.sh")
        self.assertTrue(args.verify_controls)

    def test_no_verify_turns_the_gate_off(self) -> None:
        self.assertFalse(self._args("--no-verify").verify_controls)

    def test_a_brief_file_or_brief_is_required_exactly_once(self) -> None:
        base = ["calibrate", "capture", "--repo", str(self.repo), "--id", "x",
                "--route", "Z", "--reference", self.reference_sha, "--out-dir", str(self.out)]
        with self.assertRaises(SystemExit):
            _parser().parse_args([*base, "--brief", "t", "--brief-file", "f"])

    def test_run_writes_the_case(self) -> None:
        from otto.calibration import cli as calibrate_cli

        args = self._args("--base", self.base_sha, "--no-verify",
                          "--writable", "solution.py", "--overlay", "test_solution.py",
                          "--visible", "/bin/sh run_check.sh",
                          "--rubric-summary", "Solve it", "--hard-stuff", "works")
        self.assertEqual(calibrate_cli.run(args), 0)
        spec = json.loads((self.out / "cli-1.json").read_text(encoding="utf-8"))
        self.assertEqual(spec["id"], "cli-1")
        self.assertEqual(spec["rubric"]["summary"], "Solve it")

    def test_parse_command_splits_shell_words(self) -> None:
        self.assertEqual(_parse_command("python3 -m pytest -q tests/x.py"),
                         ["python3", "-m", "pytest", "-q", "tests/x.py"])
        self.assertIsNone(_parse_command(None))
        with self.assertRaises(ValueError):
            _parse_command("   ")


# --------------------------------------------------------------------------- #
# the live Astrid corpus.toml
# --------------------------------------------------------------------------- #


@unittest.skipUnless(REAL_ASTRID_CORPUS.is_dir(), f"missing {REAL_ASTRID_CORPUS}")
class RealAstridCorpusTests(unittest.TestCase):
    """``corpus.toml`` must load every Astrid task from the single file."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.corpus = load_corpus(REAL_ASTRID_CORPUS)

    def test_all_thirty_cases_load_from_the_toml(self) -> None:
        self.assertFalse(self.corpus.legacy)
        self.assertEqual(len(self.corpus.cases), 30)
        self.assertEqual(set(self.corpus.routes()), {"N", "X", "S"})
        for route in ("N", "X", "S"):
            with self.subTest(route=route):
                self.assertEqual(len(self.corpus.routed(route)), 10)

    def test_loading_a_file_matches_loading_the_directory(self) -> None:
        by_file = load_corpus(REAL_ASTRID_CORPUS / "corpus.toml")
        self.assertEqual(by_file.corpus_sha256, self.corpus.corpus_sha256)
        self.assertEqual(set(by_file.cases), set(self.corpus.cases))

    def test_every_case_has_a_brief_digest_and_a_rubric(self) -> None:
        for case in self.corpus.cases.values():
            with self.subTest(case_id=case.id):
                self.assertTrue(case.base_sha)
                self.assertTrue(case.brief.strip())
                self.assertTrue(case.brief_sha256)
                self.assertIsNotNone(case.rubric)
                self.assertTrue(case.rubric.summary.strip())

    def test_s_cases_run_through_the_bridge_runner(self) -> None:
        self.assertIn("astrid-s", self.corpus.runners)
        self.assertTrue((REAL_ASTRID_CORPUS / "s_check_bridge.py").is_file())
        for case in self.corpus.routed("S"):
            with self.subTest(case_id=case.id):
                self.assertEqual(case.visible.runner, "astrid-s")
                self.assertEqual(case.hidden.runner, "astrid-s")
                argv = case.visible.argv(self.corpus.runners)
                self.assertEqual(argv[:3], ["python3", "-B", "s_check_bridge.py"])
                self.assertEqual(argv[-1], case.id)

    def test_repositories_are_declared(self) -> None:
        self.assertEqual(self.corpus.repos.get("dev"),
                         "https://github.com/banodoco/astrid-dev.git")
        self.assertIn("agent", self.corpus.repos)
        self.assertIn("runtime", self.corpus.repos)


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
