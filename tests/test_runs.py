"""HB-6: read-only run prepare/check-start against the pinned delivery source."""
from argparse import Namespace
from contextlib import redirect_stdout, redirect_stderr
import io
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from otto import cli, runs
from otto.config import load_workspace
from otto.packs.delivery.delivery import delivery_setup
from otto.templates import create_project


HEADER = "| Relation | Target | Role |\n| --- | --- | --- |\n"
BOARD = "https://github.com/banodoco/otto/issues/61"
START = BOARD + "#issuecomment-1"
RECEIPT = BOARD + "#issuecomment-2"


class RunTests(unittest.TestCase):
    def setUp(self):
        self.make_fixture()

    def make_fixture(self):
        temp = tempfile.TemporaryDirectory(prefix="otto-runs-")
        self.addCleanup(temp.cleanup)
        self.outer = Path(temp.name).resolve()
        self.repo = self.outer / "different-planning-repository"
        self.repo.mkdir()
        self.root = self.repo / "nested"
        self.origin = self.outer / "advertised.git"
        self.git(self.repo, "init", "-q", "-b", "main")
        self.git(self.outer, "init", "-q", "--bare", str(self.origin))
        self.git(self.repo, "remote", "add", "origin", self.origin.as_uri())
        (self.repo / "custody.md").write_text("# Fixture custody\n", encoding="utf-8")
        self.commit()
        output, error = io.StringIO(), io.StringIO()
        # TM-1 §4. Runs inspect an existing delivery. Its projects must
        # already be declared before delivery setup can select their packs.
        with redirect_stdout(output), redirect_stderr(error):
            code = cli.main(["new", str(self.root), "--name", "different-studio",
                             "--template", "projects", "--repo-root", str(self.repo)])
        self.assertEqual(code, 0, (output.getvalue(), error.getvalue()))
        for project in ("first", "second"):
            create_project(load_workspace(self.root), project, template="standard")
            inputs = self.root / f"projects/{project}/inputs.md"
            text = inputs.read_text()
            start = next(line for line in text.splitlines() if line.startswith("**Run start:**"))
            inputs.write_text(text.replace(start,
                f"**Run start:** Launched manager-one session-one; [Run start]({START}); board [61]({BOARD})."))
            tasks = self.root / f"projects/{project}/tasks.md"
            text = tasks.read_text()
            tasks.write_text(text.replace("| | | | | | |",
                "| A-1 Work | N | — | src/shared.py | test proof | [ ] |"))
        self.commit()
        config = self.root / "otto.toml"
        opts = dict(release="current", lane="continuing", projects=("first", "second"),
                    owner="README.md", intake="agent/triage.md", candidate=True,
                    create_records=True,
                    planning_origins=[self.origin.as_uri()], planning_ref="refs/heads/main",
                    reviewed_updates={config.relative_to(self.repo).as_posix(): {
                        "before": cli._setup_observe(config), "owner": "README.md",
                        "authority": "fixture approved declaration"}})
        preview = delivery_setup(self.repo, self.root, **opts)
        self.assertEqual(preview["refusals"], [])
        result = delivery_setup(self.repo, self.root, preview_id=preview["preview_id"], **opts)
        self.assertEqual(result["status"], "applied", result)
        self.write("releases/current.md", "# current\n\n**Status:** active\n\n"
                         "## Relationships\n\n" + HEADER +
                         "| has-lane | lane:continuing | delivery |\n")
        self.write("releases/current/briefs/continuing.md", "# continuing\n\n**Status:** active\n\n"
                         "## Relationships\n\n" + HEADER +
                         "| includes-project | project:first | included |\n"
                         "| includes-project | project:second | included |\n")
        self.head = self.commit()
        self.git(self.repo, "push", "-q", "origin", "main")
        self.context = dict(
            release="release:current", lane="lane:continuing", project="project:first",
            task="A-1", source=self.head, run_start=START, authority=RECEIPT,
            manager="manager-one", session="session-one", board=BOARD,
            reservation=RECEIPT, custody=RECEIPT, hold_clearance=RECEIPT,
            review_allowance=RECEIPT, host="verified fixture", proof_owner="manager-one",
            proof_venue="fixture checkout", proof_command="python -m unittest")

    def git(self, root, *args):
        return subprocess.run(["git", "-C", str(root), *args], check=True,
                              capture_output=True, text=True).stdout.strip()

    def commit(self):
        self.git(self.repo, "add", ".")
        self.git(self.repo, "-c", "user.name=Fixture", "-c",
                 "user.email=fixture@example.invalid", "commit", "-qm", "fixture")
        return self.git(self.repo, "rev-parse", "HEAD")

    def publish(self):
        self.context["source"] = self.commit()
        self.git(self.repo, "push", "-q", "origin", "main")

    def write(self, path, text):
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)
        return target

    def snapshot(self):
        return {p.relative_to(self.root).as_posix(): p.read_bytes()
                for p in self.root.rglob("*") if p.is_file()}

    def record(self, path=None, **changes):
        record = dict(repository=self.origin.as_uri(), ref="refs/heads/main", **self.context)
        record.update(changes)
        target = Path(path) if path else self.outer / "record.json"
        target.write_text(json.dumps(record), encoding="utf-8")
        return target

    def prepare(self, **changes):
        values = dict(self.context, owner_decision=[])
        values.update(changes)
        return runs.prepare_run(load_workspace(self.root), Namespace(**values))

    def check_start(self, record_path):
        return runs.check_start(load_workspace(self.root), Namespace(record=record_path))

    def test_prepare_ready_when_context_matches_pinned_source(self):
        before = self.snapshot()
        report = self.prepare()
        self.assertFalse(report["refused"], report)
        self.assertEqual(report["blockers"], [])
        self.assertEqual(report["owner_decisions"], [])
        self.assertEqual(report["candidate"]["ref"], "refs/heads/main")
        self.assertEqual(report["candidate"]["source"], self.head)
        self.assertTrue(any("project:second" in item for item in report["diagnostics"]))
        self.assertEqual(self.snapshot(), before)

    def test_prepare_separates_blockers_from_owner_decisions(self):
        stale = self.head
        (self.root / "README.md").write_text(
            (self.root / "README.md").read_text() + "\nMoved on.\n")
        self.publish()
        before = self.snapshot()
        report = self.prepare(source=stale,
                              owner_decision=["D-launch|owner|post the launch GO"])
        self.assertTrue(report["refused"], report)
        self.assertTrue(any("does not match the advertised planning ref" in item
                            for item in report["blockers"]), report["blockers"])
        self.assertEqual(report["owner_decisions"], [{
            "id": "D-launch", "deciding_role": "owner",
            "clearing_step": "post the launch GO"}])
        self.assertFalse(any("D-launch" in item for item in report["blockers"]))
        self.assertEqual(self.snapshot(), before)

    def test_prepare_reports_every_missing_context_in_one_pass(self):
        report = self.prepare(release=None, lane=None, project=None, task=None,
                              source=None, run_start=None, authority=None, custody=None)
        joined = "\n".join(report["blockers"])
        for name in ("--release", "--lane", "--project", "--task", "--source",
                     "--run-start", "--authority", "--custody"):
            self.assertIn(f"missing required context {name}", joined)

    def test_check_start_accepts_a_matching_record(self):
        before = self.snapshot()
        report = self.check_start(self.record())
        self.assertFalse(report["refused"], report)
        self.assertEqual(report["candidate"]["repositories"], [self.origin.as_uri()])
        self.assertEqual(self.snapshot(), before)

    def test_check_start_refuses_a_record_when_the_ref_moved(self):
        record = self.record()
        (self.root / "README.md").write_text(
            (self.root / "README.md").read_text() + "\nMoved on.\n")
        self.publish()
        before = self.snapshot()
        report = self.check_start(record)
        self.assertTrue(report["refused"], report)
        self.assertTrue(any("does not match the advertised planning ref" in item
                            for item in report["blockers"]), report["blockers"])
        self.assertEqual(self.snapshot(), before)

    def test_check_start_refuses_wrong_session_repository_and_ref(self):
        cases = (
            (dict(session="other-session"), "Run start does not bind session"),
            (dict(repository="https://example.invalid/other.git"),
             "does not match the configured trusted repository"),
            (dict(ref="refs/heads/other"), "does not match the configured ref"),
        )
        for changes, diagnostic in cases:
            with self.subTest(changes=changes):
                report = self.check_start(self.record(**changes))
                self.assertTrue(report["refused"], report)
                self.assertTrue(any(diagnostic in item for item in report["blockers"]),
                                report["blockers"])

    def test_check_start_separates_record_owner_decisions_from_blockers(self):
        path = self.record(
            session="other-session",
            owner_decisions=[{"id": "D-go", "deciding_role": "owner",
                              "clearing_step": "record the GO decision",
                              "evidence": RECEIPT}])
        report = self.check_start(path)
        self.assertTrue(report["refused"], report)
        self.assertTrue(any("Run start does not bind session" in item
                            for item in report["blockers"]), report["blockers"])
        self.assertEqual([item["id"] for item in report["owner_decisions"]], ["D-go"])
        self.assertFalse(any("D-go" in item for item in report["blockers"]))

    def test_check_start_refuses_unknown_fields_and_malformed_decisions(self):
        path = self.record(extra="surprise",
                           owner_decisions=[{"id": "D-bad", "deciding_role": "owner"}])
        report = self.check_start(path)
        self.assertTrue(report["refused"], report)
        joined = "\n".join(report["blockers"])
        self.assertIn("unknown field extra", joined)
        self.assertIn("malformed", joined)
        self.assertEqual(report["owner_decisions"], [])

    def cli_run(self, *argv):
        output, error = io.StringIO(), io.StringIO()
        with redirect_stdout(output), redirect_stderr(error):
            code = cli.main(["--root", str(self.root), "run", *argv])
        self.assertEqual(error.getvalue(), "")
        return code, output.getvalue()

    def test_cli_prepare_and_check_start_entry_points(self):
        record = self.record()
        code, text = self.cli_run("check-start", "--record", str(record), "--json")
        self.assertEqual(code, 0, text)
        self.assertFalse(json.loads(text)["refused"])

        code, text = self.cli_run("check-start", "--record", str(record))
        self.assertEqual(code, 0, text)
        self.assertIn("run check-start: ready (read-only)", text)
        self.assertIn("blockers:\n- none", text)
        self.assertIn("owner decisions:\n- none", text)

        arguments = [item for key, value in self.context.items()
                     for item in ("--" + key.replace("_", "-"), value)]
        code, text = self.cli_run("prepare", *arguments,
                                  "--owner-decision", "D-go|owner|record the GO")
        self.assertEqual(code, 1, text)
        self.assertIn("run prepare: refused (read-only)", text)
        self.assertIn("owner decisions:\n- D-go (deciding role: owner): record the GO", text)
        self.assertNotIn("D-go", text.split("owner decisions:")[0])

        bad = self.record(session="other-session")
        code, text = self.cli_run("check-start", "--record", str(bad))
        self.assertEqual(code, 1, text)
        self.assertIn("Run start does not bind session", text)
        self.assertEqual(self.git(self.repo, "status", "--porcelain"), "")


if __name__ == "__main__":
    unittest.main()
