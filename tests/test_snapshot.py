"""Tests for the multi-repo workspace snapshot lockfile (MR-1).

Exercised against disposable temporary git repositories created under a
``tempfile.TemporaryDirectory`` with deterministic commit identities.
"""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from otto.snapshot import (
    ENV_EXIT_CODE,
    InvalidShaError,
    SnapshotEnvironmentError,
    capture_workspace,
    checkout_commands,
    checkout_plan,
    detect_drift,
    dumps,
    loads,
    read_snapshot,
    resolve_head_sha,
    validate_sha,
    write_snapshot,
)

IDENTITY = {
    "GIT_AUTHOR_NAME": "Snapshot Test",
    "GIT_AUTHOR_EMAIL": "snapshot@example.test",
    "GIT_COMMITTER_NAME": "Snapshot Test",
    "GIT_COMMITTER_EMAIL": "snapshot@example.test",
    "GIT_CONFIG_GLOBAL": "/dev/null",
    "GIT_CONFIG_SYSTEM": "/dev/null",
}


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, **IDENTITY}
    return subprocess.run(
        ["git", *args], cwd=repo, text=True, capture_output=True, check=True, env=env
    )


class SnapshotTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def make_repo(self, name: str, content: str = "one\n") -> Path:
        repo = self.root / name
        repo.mkdir()
        _git(repo, "init", "-q", "-b", "main")
        (repo / "file.txt").write_text(content, encoding="utf-8")
        _git(repo, "add", "file.txt")
        _git(repo, "commit", "-q", "-m", "init")
        return repo

    def commit(self, repo: Path, content: str) -> str:
        (repo / "file.txt").write_text(content, encoding="utf-8")
        _git(repo, "add", "file.txt")
        _git(repo, "commit", "-q", "-m", "update")
        return resolve_head_sha(repo)

    # -- capture / round-trip -------------------------------------------------

    def test_capture_records_sorted_repos(self) -> None:
        a = self.make_repo("alpha")
        b = self.make_repo("beta")
        snapshot = capture_workspace({"beta": b, "alpha": a})
        self.assertEqual(list(snapshot["repos"]), ["alpha", "beta"])
        self.assertEqual(snapshot["repos"]["alpha"]["sha"], resolve_head_sha(a))
        self.assertEqual(snapshot["repos"]["beta"]["sha"], resolve_head_sha(b))

    def test_dump_is_canonical_and_round_trips(self) -> None:
        snapshot = capture_workspace(
            {"alpha": self.make_repo("alpha"), "beta": self.make_repo("beta")}
        )
        text = dumps(snapshot)
        # Deterministic: re-serialising the parsed document is byte-identical.
        self.assertEqual(dumps(loads(text)), text)
        self.assertEqual(loads(text), snapshot)
        # Sorted keys: top-level and per-repo keys appear in order.
        self.assertLess(text.index('"repos"'), text.index('"version"'))
        self.assertLess(text.index('"path"'), text.index('"sha"'))

    def test_dump_is_order_independent(self) -> None:
        a = self.make_repo("alpha")
        b = self.make_repo("beta")
        first = capture_workspace({"alpha": a, "beta": b})
        second = capture_workspace({"beta": b, "alpha": a})
        self.assertEqual(dumps(first), dumps(second))

    def test_write_read_snapshot_round_trips_unchanged(self) -> None:
        snapshot = capture_workspace(
            {"alpha": self.make_repo("alpha"), "beta": self.make_repo("beta")}
        )
        target = self.root / "snapshot.json"
        write_snapshot(target, snapshot)
        self.assertEqual(read_snapshot(target), snapshot)
        self.assertEqual(target.read_text(encoding="utf-8"), dumps(snapshot))

    # -- drift ----------------------------------------------------------------

    def test_clean_workspace_reports_no_drift(self) -> None:
        workspace = {"alpha": self.make_repo("alpha"), "beta": self.make_repo("beta")}
        snapshot = capture_workspace(workspace)
        drift = detect_drift(snapshot, workspace)
        self.assertEqual(drift, {"moved": [], "missing": [], "dirty": [], "clean": True})

    def test_drift_moved_repo(self) -> None:
        alpha = self.make_repo("alpha")
        workspace = {"alpha": alpha, "beta": self.make_repo("beta")}
        snapshot = capture_workspace(workspace)
        self.commit(alpha, "two\n")
        drift = detect_drift(snapshot, workspace)
        self.assertEqual(drift["moved"], ["alpha"])
        self.assertFalse(drift["clean"])

    def test_drift_missing_repo(self) -> None:
        workspace = {"alpha": self.make_repo("alpha"), "beta": self.make_repo("beta")}
        snapshot = capture_workspace(workspace)
        shutil.rmtree(workspace["beta"])
        drift = detect_drift(snapshot, workspace)
        self.assertEqual(drift["missing"], ["beta"])
        self.assertFalse(drift["clean"])

    def test_drift_dirty_repo(self) -> None:
        alpha = self.make_repo("alpha")
        workspace = {"alpha": alpha, "beta": self.make_repo("beta")}
        snapshot = capture_workspace(workspace)
        (alpha / "untracked.txt").write_text("wip\n", encoding="utf-8")
        drift = detect_drift(snapshot, workspace)
        self.assertEqual(drift["dirty"], ["alpha"])
        self.assertEqual(drift["moved"], [])
        self.assertFalse(drift["clean"])

    def test_drift_reports_multiple_categories_together(self) -> None:
        alpha = self.make_repo("alpha")
        beta = self.make_repo("beta")
        gamma = self.make_repo("gamma")
        workspace = {"alpha": alpha, "beta": beta, "gamma": gamma}
        snapshot = capture_workspace(workspace)
        self.commit(alpha, "two\n")  # moved
        shutil.rmtree(gamma)  # missing
        (beta / "file.txt").write_text("edited\n", encoding="utf-8")  # dirty
        drift = detect_drift(snapshot, workspace)
        self.assertEqual(drift["moved"], ["alpha"])
        self.assertEqual(drift["missing"], ["gamma"])
        self.assertEqual(drift["dirty"], ["beta"])

    # -- checkout building / sha validation -----------------------------------

    def test_checkout_commands_reproduce_snapshot(self) -> None:
        workspace = {"alpha": self.make_repo("alpha"), "beta": self.make_repo("beta")}
        snapshot = capture_workspace(workspace)
        commands = checkout_commands(snapshot)
        self.assertEqual(
            commands,
            [
                ["git", "checkout", snapshot["repos"]["alpha"]["sha"]],
                ["git", "checkout", snapshot["repos"]["beta"]["sha"]],
            ],
        )
        plan = checkout_plan(snapshot)
        self.assertEqual([step["name"] for step in plan], ["alpha", "beta"])
        self.assertEqual(plan[0]["command"], ["git", "checkout", snapshot["repos"]["alpha"]["sha"]])

    def test_checkout_command_actually_restores_revision(self) -> None:
        alpha = self.make_repo("alpha")
        snapshot = capture_workspace({"alpha": alpha})
        self.commit(alpha, "two\n")
        command = checkout_commands(snapshot)[0]
        _git(alpha, *command[1:])
        self.assertEqual(resolve_head_sha(alpha), snapshot["repos"]["alpha"]["sha"])

    def test_validate_sha_accepts_lowercase_hex(self) -> None:
        sha = "0" * 40
        self.assertEqual(validate_sha(sha), sha)
        self.assertEqual(validate_sha("a1b2c3d4e5f6" + "0" * 28).__len__(), 40)

    def test_validate_sha_rejects_bad_values(self) -> None:
        bad = [
            "",
            "abc",
            "g" * 40,  # non-hex
            "A" * 40,  # uppercase
            "0" * 39,
            "0" * 41,
            " " + "0" * 39,
            40,
            None,
        ]
        for value in bad:
            with self.subTest(value=value):
                with self.assertRaises(InvalidShaError):
                    validate_sha(value)

    def test_checkout_plan_refuses_invalid_sha(self) -> None:
        snapshot = {"version": 1, "repos": {"alpha": {"path": "/tmp/alpha", "sha": "DEADBEEF"}}}
        with self.assertRaises(InvalidShaError):
            checkout_commands(snapshot)

    # -- environment exit code ------------------------------------------------

    def test_env_exit_code_is_three(self) -> None:
        self.assertEqual(ENV_EXIT_CODE, 3)

    def test_env_exit_code_distinct_from_assertion_failure(self) -> None:
        self.assertNotEqual(ENV_EXIT_CODE, 0)
        self.assertNotEqual(ENV_EXIT_CODE, 1)  # unittest assertion-failure code
        self.assertFalse(isinstance(InvalidShaError("x"), SnapshotEnvironmentError))

    def test_missing_repo_is_environment_failure(self) -> None:
        with self.assertRaises(SnapshotEnvironmentError) as ctx:
            capture_workspace({"ghost": self.root / "does-not-exist"})
        self.assertEqual(ctx.exception.exit_code, ENV_EXIT_CODE)

    def test_non_git_directory_is_environment_failure(self) -> None:
        plain = self.root / "plain"
        plain.mkdir()
        with self.assertRaises(SnapshotEnvironmentError):
            resolve_head_sha(plain)


if __name__ == "__main__":
    unittest.main()
