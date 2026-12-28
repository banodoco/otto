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
                           BranchPolicy, PolicyError, check_pr_base, claimants,
                           load_policy, main, parse_policy, policy_path,
                           read_source_policy, resolve_project_lane, trusted_policies)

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

    def test_aliases_name_one_project_or_none(self):
        policies = parse_policy({"aliases": {"feat/pulse-*": "pulse", "feat/*-ui": "ui",
                                             "feat/up[0-9]-*": "pulse"}})
        self.assertEqual(policies.alias_for("feat/pulse-render"), "pulse")
        self.assertEqual(policies.alias_for("feat/up5-live"), "pulse")
        # Two projects claim it, a deeper path is another branch, and an alias is no base.
        self.assertIsNone(policies.alias_for("feat/pulse-ui"))
        self.assertIsNone(policies.alias_for("feat/pulse-render/part"))
        self.assertFalse(policies.integrates("feat/pulse-render"))
        for aliases in ({"feat/x": "Not A Slug"}, {"/feat/x": "pulse"}, ["pulse"]):
            with self.subTest(aliases=aliases), self.assertRaises(PolicyError):
                parse_policy({"aliases": aliases})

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
            expected_commit = _git(repo, "rev-parse", "origin/main^{commit}")
            self.branch(repo, "spoof", spoof)
            _git(repo, "checkout", "-q", "spoof")
            # A naive reader would have believed the side branch...
            spoofed, _ = load_policy("spoof", repo=repo)
            self.assertEqual(spoofed.resolve("alpha")[1].base, "main")
            # ...but the check reads only the trusted ref, so the spoof is refused.
            refused = check_pr_base("origin/main", "alpha", "main", "spoof", repo=repo)
            self.assertFalse(refused["ok"])
            self.assertEqual(refused["expected_base"], "project/alpha")
            self.assertEqual(refused["trusted_sha"], expected_commit)
            self.assertEqual(refused["head_ref"], "spoof")
            self.assertTrue(check_pr_base("origin/main", "alpha", "project/alpha", repo=repo)["ok"])

    def test_trusted_root_reads_from_disk_not_the_ref(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = self.repo(directory)
            text, sha = read_source_policy(repo)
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


class AttributionTests(PolicyCase):
    POLICIES = parse_policy({"trunk": "trunk", "projects": {
        "alpha": {"kind": RELEASE_TRAIN, "release": 19, "plan": 4},
        "beta": {"kind": RELEASE_TRAIN, "pattern": "release/19/plan-*"},
        "delta": {"kind": RELEASE_TRAIN, "pattern": "release/19/main"},
        "epsilon": {"kind": RELEASE_TRAIN, "pattern": "release/19/main"},
        "direct": {"kind": DIRECT_TO_MAIN}}})
    SCOPES = tuple(f"project:{slug}" for slug in ("alpha", "beta", "delta", "epsilon", "direct"))

    def claims(self, base, head):
        return [scope.split(":")[1] for scope in claimants(self.POLICIES, self.SCOPES, base, head)]

    def test_a_shared_or_overlapping_base_belongs_to_no_single_project(self):
        self.assertEqual(self.claims("release/19/main", "feat/x"), ["delta", "epsilon"])
        self.assertEqual(self.claims("release/19/plan-04", "feat/x"), ["alpha", "beta"])
        self.assertEqual(self.claims("release/19/plan-07", "feat/x"), ["beta"])
        self.assertEqual(self.claims("release/19/plan-04", "alpha/x"), ["alpha"])
        self.assertEqual(self.claims("release/19/main", "epsilon/x"), ["epsilon"])
        self.assertEqual(self.claims("trunk", "direct/x"), ["direct"])
        self.assertEqual(self.claims("trunk", "feat/x"), [])

    def test_a_projects_records_and_review_branches_name_it(self):
        scopes = ("project:alpha", "lane:alpha-train")

        def named(head):
            return claimants(None, scopes, "trunk", head)

        # A workspace writes a project's records and its reviews under the
        # project's own slug; both are its work, not unassigned work.
        self.assertEqual(named("records/alpha"), ("project:alpha",))
        self.assertEqual(named("records/alpha/rs1"), ("project:alpha",))
        self.assertEqual(named("review/alpha/A-1"), ("project:alpha",))
        self.assertEqual(named("lane/alpha-train/one"), ("lane:alpha-train",))
        # A branch that names no scope is unassigned, never guessed.
        self.assertEqual(named("feat/unlabelled"), ())
        self.assertEqual(named("alphabet"), ())

    def test_every_declared_base_is_a_valid_integration_base(self):
        for branch in ("release/19/main", "release/19/plan-04", "release/19/plan-11"):
            with self.subTest(branch=branch):
                self.assertTrue(self.POLICIES.integrates(branch))
        for branch in ("trunk", "main", "feat/x", "release/20/main", "project/alpha"):
            with self.subTest(branch=branch):
                self.assertFalse(self.POLICIES.integrates(branch))
        template = parse_policy({"default": {"kind": PROJECT_BRANCH},
                                 "projects": {"alpha": {"kind": DIRECT_TO_MAIN}}})
        self.assertTrue(template.integrates("project/gamma"))
        self.assertFalse(template.integrates("project/alpha"))
        self.assertFalse(template.integrates("project/gamma/extra"))


class TrustedPolicyTests(PolicyCase):
    def test_only_the_trusted_ref_is_read(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = self.repo(directory)
            (repo / POLICY_PATH).write_text("schema = 1\ntrunk = \"feature\"\n", encoding="utf-8")
            self.assertEqual(trusted_policies(repo).trunk, "main")

    def test_a_custom_trunk_is_read_from_the_remote_default_branch(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = self.repo(directory, text="schema = 1\ntrunk = \"trunk\"\n")
            _git(repo, "update-ref", "refs/remotes/origin/trunk", "HEAD")
            _git(repo, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/trunk")
            _git(repo, "update-ref", "-d", "refs/remotes/origin/main")
            self.assertEqual(trusted_policies(repo).trunk, "trunk")

    def test_a_workspace_below_the_repository_root_reads_its_own_declaration(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = self.repo(directory)
            workspace = repo / "dev"
            (workspace / ".otto").mkdir(parents=True)
            self.assertIsNone(trusted_policies(workspace))
            (workspace / POLICY_PATH).write_text("schema = 1\ntrunk = \"dev\"\n", encoding="utf-8")
            self.assertIsNone(trusted_policies(workspace))  # uncommitted: not declared
            _commit(repo, "dev policy")
            _git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
            self.assertEqual(trusted_policies(workspace).trunk, "dev")

    def test_an_unverifiable_declaration_is_refused_and_an_absent_one_is_none(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            self.assertIsNone(trusted_policies(root))
            (root / ".otto").mkdir()
            (root / POLICY_PATH).write_text(POLICY, encoding="utf-8")
            with self.assertRaisesRegex(PolicyError, "cannot be trusted"):
                trusted_policies(root)


class CliTests(PolicyCase):
    def run_cli(self, *args, cwd=ROOT):
        env = dict(os.environ, PYTHONPATH=str(cwd))
        return subprocess.run([sys.executable, "-m", "otto.policies", *args],
                              cwd=str(cwd), env=env, capture_output=True, text=True)

    def test_pass_exits_zero_with_a_machine_readable_verdict(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = self.repo(directory)
            result = self.run_cli("check-pr", "--project", "alpha", "--base", "project/alpha",
                                  "--policy-ref", "origin/main", "--repo", str(repo))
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
                                  "--policy-ref", "origin/main", "--repo", str(repo))
            self.assertEqual(result.returncode, 2)
            self.assertFalse(json.loads(result.stdout)["ok"])

    def test_trusted_root_flag_and_missing_policy_exit_two(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = self.repo(directory)
            result = self.run_cli("check-pr", "--project", "hotfix", "--base",
                                  "release/9/plan-01", "--policy-root", str(repo))
            self.assertEqual(result.returncode, 0, result.stderr)
            empty = Path(directory) / "empty"
            (empty / ".otto").mkdir(parents=True)
            _git(empty, "init", "-q", "-b", "main")
            (empty / "README.md").write_text("x\n", encoding="utf-8")
            _commit(empty, "empty")
            refused = self.run_cli("check-pr", "--project", "hotfix", "--base", "main",
                                   "--policy-root", str(empty))
            self.assertEqual(refused.returncode, 2)
            self.assertIn("missing", json.loads(refused.stdout)["reason"])

    def test_main_returns_the_exit_code_without_a_subprocess(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = self.repo(directory)
            self.assertEqual(main(["check-pr", "--project", "trunkly", "--base", "main",
                                   "--policy-ref", "origin/main", "--repo", str(repo)]), 0)
            self.assertEqual(main(["check-pr", "--project", "trunkly", "--base", "release/1/plan-01",
                                   "--policy-ref", "origin/main", "--repo", str(repo)]), 2)


class ProjectLaneTests(unittest.TestCase):
    """Plans 67, 116, 90 and 121 sat in the Release 16/17 lanes h3, dependable and core."""

    RETIRED = {"lane:core": ["project:121"], "lane:dependable": ["project:90"],
               "lane:h3": ["project:67", "project:116"]}
    ACTIVE = {"lane:steerable-motion": [], "lane:fixes": []}
    RELEASES = {"release:17": list(RETIRED), "release:19": list(ACTIVE)}

    def lane(self, project, lanes, **options):
        return resolve_project_lane(project, lane_projects=lanes, release_lanes=self.RELEASES,
                                    active_lanes=self.ACTIVE, **options)

    def test_a_retired_lane_never_claims_current_work(self):
        for project in ("project:67", "project:116", "project:90", "project:121"):
            with self.subTest(project=project):
                lanes = {**self.RETIRED, **self.ACTIVE}
                self.assertIsNone(self.lane(project, lanes))
                self.assertIsNone(self.lane(project, lanes, release_scope="release:19"))

    def test_the_active_lane_carrying_the_project_beats_a_retired_one_sorting_first(self):
        lanes = {**self.RETIRED, "lane:steerable-motion": ["project:67", "project:116"],
                 "lane:fixes": ["project:90", "project:121"]}
        found = {project: self.lane(project, lanes, release_scope="release:19")
                 for project in ("project:67", "project:116", "project:90", "project:121")}
        self.assertEqual(found, {"project:67": "lane:steerable-motion",
                                 "project:116": "lane:steerable-motion",
                                 "project:90": "lane:fixes", "project:121": "lane:fixes"})

    def test_work_of_a_release_keeps_that_releases_lane_even_once_retired(self):
        lanes = {**self.RETIRED, "lane:steerable-motion": ["project:67"]}
        self.assertEqual(self.lane("project:67", lanes, release_scope="release:17"), "lane:h3")
        self.assertEqual(self.lane("project:67", lanes, release_scope="release:19"),
                         "lane:steerable-motion")
        # A release none of whose lanes carries the project says nothing about it.
        self.assertEqual(self.lane("project:67", lanes, release_scope="release:20"),
                         "lane:steerable-motion")
        self.assertEqual(self.lane("project:67", lanes), "lane:steerable-motion")

    def test_two_lanes_that_both_qualify_name_none(self):
        both = {"lane:fixes": ["project:67"], "lane:steerable-motion": ["project:67"]}
        self.assertIsNone(self.lane("project:67", both))
        self.assertIsNone(self.lane("project:67", both, release_scope="release:19"))
        # Two lanes of one release: the only active one of them, and never an outsider.
        releases = {"release:19": ["lane:h3", "lane:fixes"]}
        lanes = {"lane:h3": ["project:67"], "lane:fixes": ["project:67"],
                 "lane:steerable-motion": ["project:67"]}
        self.assertEqual(resolve_project_lane(
            "project:67", release_scope="release:19", lane_projects=lanes,
            release_lanes=releases, active_lanes=self.ACTIVE), "lane:fixes")


if __name__ == "__main__":
    unittest.main()
