"""BC-1: declared branch policies and the trusted-``main`` pull-request check.

Each branch-policy kind is proved in both directions, and the trusted-``main``
resolution is proved *against* the pull-request head: a temp repository carries
a spoofed declaration on a side branch that would have passed, and the check is
shown to reject it because the policy is read from ``origin/main`` only. Every
fail-closed case (missing, malformed, unknown project, edited declaration,
unsafe path) is proved to refuse rather than default, and the standalone CLI's
exit codes are proved on a real subprocess.
"""
import json
import os
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path

from otto.policies import (DIRECT_TO_MAIN, PROJECT_BRANCH, RELEASE_TRAIN,
                           BranchPolicy, PolicyError, check_pr_base, load_policy,
                           main, parse_policy, policy_path, read_trusted_policy)

ROOT = Path(__file__).resolve().parents[1]
POLICY_PATH = ".otto/branch-policy.toml"

POLICY = """schema = 1
trunk = "main"

[default]
kind = "project-branch"

[projects.alpha]
kind = "project-branch"

[projects.trunkly]
kind = "direct-to-main"

[projects.release-2]
kind = "release-train"
release = 2
plan = 3

[projects.hotfix]
kind = "release-train"
pattern = "release/9/plan-*"
"""


def _git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], check=True,
                          capture_output=True, text=True).stdout.strip()


def _commit(repo, message):
    _git(repo, "add", "-A")
    _git(repo, "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
         "commit", "-qm", message)


class PolicyCase(unittest.TestCase):
    """A disposable Git repository whose ``origin/main`` carries a declaration."""

    def repo(self, directory, text=POLICY):
        repo = Path(directory).resolve()
        (repo / ".otto").mkdir(parents=True)
        (repo / POLICY_PATH).write_text(text, encoding="utf-8")
        _git(repo, "init", "-q", "-b", "main")
        _commit(repo, "policy")
        _git(repo, "update-ref", "refs/remotes/origin/main", "refs/heads/main")
        return repo

    def branch(self, repo, name, text):
        _git(repo, "checkout", "-q", "-b", name)
        (repo / POLICY_PATH).write_text(text, encoding="utf-8")
        _commit(repo, name)
        return repo


class ParseTests(PolicyCase):
    def test_each_kind_resolves_its_declared_base(self):
        policies = parse_policy(tomllib.loads(POLICY))
        self.assertEqual(policies.trunk, "main")
        self.assertEqual(policies.resolve("alpha")[1].base, "project/alpha")
        self.assertEqual(policies.resolve("trunkly")[1].base, "main")
        self.assertEqual(policies.resolve("release-2")[1].base, "release/2/plan-03")
        self.assertEqual(policies.resolve("hotfix")[1].base, "release/9/plan-*")
        self.assertEqual(policies.resolve("hotfix")[1].pattern, "release/9/plan-*")

    def test_unnamed_project_falls_back_to_the_default(self):
        policies = parse_policy(tomllib.loads(POLICY))
        slug, policy = policies.resolve("gamma")
        self.assertEqual((slug, policy.kind, policy.base),
                         ("gamma", PROJECT_BRANCH, "project/gamma"))

    def test_default_absent_refuses_unknown_project(self):
        policies = parse_policy({"projects": {"alpha": {"kind": DIRECT_TO_MAIN}}})
        self.assertIsNone(policies.default)
        with self.assertRaisesRegex(PolicyError, "no declared policy"):
            policies.resolve("missing")

    def test_malformed_declarations_fail_closed(self):
        cases = {
            "schema": {"schema": 2},
            "unknown-field": {"surprise": 1},
            "kind": {"projects": {"a": {"kind": "nonsense"}}},
            "slug": {"projects": {"Bad_Slug": {"kind": DIRECT_TO_MAIN}}},
            "release-train-incomplete": {"projects": {"a": {"kind": RELEASE_TRAIN, "release": 1}}},
            "release-train-both": {"projects": {"a": {"kind": RELEASE_TRAIN, "release": 1,
                                                      "plan": 1, "pattern": "release/1/plan-*"}}},
            "direct-to-main-extra": {"projects": {"a": {"kind": DIRECT_TO_MAIN, "slug": "a"}}},
            "projects-shape": {"projects": [1, 2]},
        }
        for label, data in cases.items():
            with self.subTest(label=label):
                with self.assertRaises(PolicyError):
                    parse_policy(data)

    def test_release_train_rejects_nonpositive_release_or_plan(self):
        for field in ("release", "plan"):
            for value in (0, -1, True, "3"):
                data = {"projects": {"a": {"kind": RELEASE_TRAIN, "release": 1, "plan": 1}}}
                data["projects"]["a"][field] = value
                with self.subTest(field=field, value=value):
                    with self.assertRaises(PolicyError):
                        parse_policy(data)

    def test_slug_disagreement_with_key_refuses(self):
        with self.assertRaisesRegex(PolicyError, "disagrees"):
            parse_policy({"projects": {"alpha": {"kind": PROJECT_BRANCH, "slug": "beta"}}})

    def test_unsafe_policy_path_refuses(self):
        for path in ("/etc/passwd", "../outside.toml", ".git/config", "a/../b.toml", "./x.toml"):
            with self.subTest(path=path):
                with self.assertRaises(PolicyError):
                    policy_path(path)
        self.assertEqual(policy_path(POLICY_PATH), POLICY_PATH)


class CheckTests(PolicyCase):
    def test_direct_to_main_holds_the_trunk(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = self.repo(directory)
            ok = check_pr_base("origin/main", "trunkly", "main", repo=repo)
            self.assertTrue(ok["ok"])
            self.assertEqual((ok["policy"], ok["expected_base"], ok["actual_base"]),
                             (DIRECT_TO_MAIN, "main", "main"))
            self.assertRegex(ok["trusted_sha"], r"^[0-9a-f]{40}$")
            bad = check_pr_base("origin/main", "trunkly", "develop", repo=repo)
            self.assertFalse(bad["ok"])
            self.assertIn("does not match", bad["reason"])

    def test_project_branch_matches_only_its_prefix(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = self.repo(directory)
            self.assertTrue(check_pr_base("origin/main", "alpha", "project/alpha", repo=repo)["ok"])
            for base in ("main", "project/beta", "project/alpha/extra"):
                with self.subTest(base=base):
                    self.assertFalse(check_pr_base("origin/main", "alpha", base, repo=repo)["ok"])

    def test_release_train_exact_and_configured_pattern(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = self.repo(directory)
            self.assertTrue(check_pr_base("origin/main", "release-2", "release/2/plan-03", repo=repo)["ok"])
            for base in ("release/2/plan-4", "release/2/plan-04", "release/2/plan-003", "main"):
                with self.subTest(base=base):
                    self.assertFalse(check_pr_base("origin/main", "release-2", base, repo=repo)["ok"])
            self.assertTrue(check_pr_base("origin/main", "hotfix", "release/9/plan-11", repo=repo)["ok"])
            self.assertFalse(check_pr_base("origin/main", "hotfix", "release/9/plan-11/extra",
                                           repo=repo)["ok"])
            self.assertFalse(check_pr_base("origin/main", "hotfix", "release/8/plan-11", repo=repo)["ok"])

    def test_trusted_main_rejects_a_spoofed_side_branch(self):
        spoof = """schema = 1

[projects.alpha]
kind = "direct-to-main"
"""
        with tempfile.TemporaryDirectory() as directory:
            repo = self.repo(directory)
            trusted_sha = _git(repo, "rev-parse", "origin/main^{commit}")
            self.branch(repo, "spoof", spoof)
            _git(repo, "checkout", "-q", "spoof")
            # A naive reader would have believed the side branch...
            spoofed, _ = load_policy("spoof", repo=repo)
            self.assertEqual(spoofed.resolve("alpha")[1].base, "main")
            # ...but the check reads only the trusted ref, so the spoof is refused.
            refused = check_pr_base("origin/main", "alpha", "main", "spoof", repo=repo)
            self.assertFalse(refused["ok"])
            self.assertEqual(refused["expected_base"], "project/alpha")
            self.assertEqual(refused["trusted_sha"], trusted_sha)
            self.assertEqual(refused["head_ref"], "spoof")
            self.assertTrue(check_pr_base("origin/main", "alpha", "project/alpha", repo=repo)["ok"])

    def test_trusted_root_reads_from_disk_not_the_ref(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = self.repo(directory)
            text, sha = read_trusted_policy(repo)
            self.assertIn("project-branch", text)
            self.assertEqual(sha, _git(repo, "rev-parse", "HEAD"))
            self.assertTrue(check_pr_base(repo, "alpha", "project/alpha", repo=repo)["ok"])

    def test_editing_the_declaration_in_the_diff_is_refused(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = self.repo(directory)
            refused = check_pr_base("origin/main", "alpha", "project/alpha", "feature",
                                    [".otto/branch-policy.toml", "docs/x.md"], repo=repo)
            self.assertFalse(refused["ok"])
            self.assertTrue(refused["tampered"])
            self.assertIn("modifies the trusted branch policy", refused["reason"])
            self.assertTrue(check_pr_base("origin/main", "alpha", "project/alpha", "feature",
                                          ["src/app.py"], repo=repo)["ok"])

    def test_missing_declaration_refuses_rather_than_defaults(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory).resolve()
            _git(repo, "init", "-q", "-b", "main")
            (repo / "README.md").write_text("no policy here\n", encoding="utf-8")
            _commit(repo, "empty")
            _git(repo, "update-ref", "refs/remotes/origin/main", "refs/heads/main")
            refused = check_pr_base("origin/main", "alpha", "project/alpha", repo=repo)
            self.assertFalse(refused["ok"])
            self.assertIn("missing", refused["reason"])
            self.assertEqual(refused["policy"], None)

    def test_malformed_trusted_declaration_refuses(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = self.repo(directory, text="schema = 1\n[projects.alpha]\nkind = \"nonsense\"\n")
            refused = check_pr_base("origin/main", "alpha", "main", repo=repo)
            self.assertFalse(refused["ok"])
            self.assertIn("kind must be one of", refused["reason"])

    def test_invalid_base_name_refuses(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = self.repo(directory)
            refused = check_pr_base("origin/main", "alpha", "project/alpha branch", repo=repo)
            self.assertFalse(refused["ok"])
            self.assertIn("not a valid branch name", refused["reason"])

    def test_unknown_project_refuses_before_reading_a_base(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = self.repo(directory, text="schema = 1\n[projects.alpha]\nkind = \"direct-to-main\"\n")
            refused = check_pr_base("origin/main", "nowhere", "main", repo=repo)
            self.assertFalse(refused["ok"])
            self.assertIn("no declared policy", refused["reason"])

    def test_branch_policy_matches_is_the_single_decision_point(self):
        self.assertFalse(BranchPolicy(DIRECT_TO_MAIN, "main").matches("release/1/plan-01"))
        self.assertTrue(BranchPolicy(RELEASE_TRAIN, "release/9/plan-*",
                                     pattern="release/9/plan-*").matches("release/9/plan-02"))


class CliTests(PolicyCase):
    def run_cli(self, *args, cwd=ROOT):
        env = dict(os.environ, PYTHONPATH=str(cwd))
        return subprocess.run([sys.executable, "-m", "otto.policies", *args],
                              cwd=str(cwd), env=env, capture_output=True, text=True)

    def test_pass_exits_zero_with_a_machine_readable_verdict(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = self.repo(directory)
            result = self.run_cli("check-pr", "--project", "alpha", "--base", "project/alpha",
                                  "--trusted-ref", "origin/main", "--repo", str(repo))
            self.assertEqual(result.returncode, 0, result.stderr)
            verdict = json.loads(result.stdout)
            self.assertTrue(verdict["ok"])
            self.assertEqual(verdict["policy"], PROJECT_BRANCH)
            self.assertEqual(set(verdict), {"ok", "policy", "expected_base", "actual_base",
                                            "reason", "trusted_sha", "project", "head_ref",
                                            "tampered"})

    def test_refusal_exits_two(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = self.repo(directory)
            result = self.run_cli("check-pr", "--project", "alpha", "--base", "main",
                                  "--trusted-ref", "origin/main", "--repo", str(repo))
            self.assertEqual(result.returncode, 2)
            self.assertFalse(json.loads(result.stdout)["ok"])

    def test_trusted_root_flag_and_missing_policy_exit_two(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = self.repo(directory)
            result = self.run_cli("check-pr", "--project", "hotfix", "--base",
                                  "release/9/plan-01", "--trusted-root", str(repo))
            self.assertEqual(result.returncode, 0, result.stderr)
            empty = Path(directory) / "empty"
            (empty / ".otto").mkdir(parents=True)
            _git(empty, "init", "-q", "-b", "main")
            (empty / "README.md").write_text("x\n", encoding="utf-8")
            _commit(empty, "empty")
            refused = self.run_cli("check-pr", "--project", "hotfix", "--base", "main",
                                   "--trusted-root", str(empty))
            self.assertEqual(refused.returncode, 2)
            self.assertIn("missing", json.loads(refused.stdout)["reason"])

    def test_main_returns_the_exit_code_without_a_subprocess(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = self.repo(directory)
            self.assertEqual(main(["check-pr", "--project", "trunkly", "--base", "main",
                                   "--trusted-ref", "origin/main", "--repo", str(repo)]), 0)
            self.assertEqual(main(["check-pr", "--project", "trunkly", "--base", "release/1/plan-01",
                                   "--trusted-ref", "origin/main", "--repo", str(repo)]), 2)


if __name__ == "__main__":
    unittest.main()
