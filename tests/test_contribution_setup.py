"""F-3 contribution preview controls on scratch Git roots only.

The package and GitHub settings evidence are fixtures, not a released install
or proof of real settings. No network, credential, apply or activation occurs.
"""
from dataclasses import replace
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from otto.packs.delivery.contribution import EvidenceError
from otto.packs.delivery.contribution_auto_merge import PlanningActor
from otto.packs.delivery.contribution_setup import CALLER_PATH, FUTURE_CREDENTIAL_NAMES, WORKFLOW, SettingsObservation, preview_contribution_setup, render_caller


COMMIT = "a" * 40
TAG = "v1.2.3"
REPOSITORY = "example/nested"
REPOSITORY_ID = 41
ACTOR = PlanningActor(REPOSITORY_ID, 900, "planning[bot]")
CHECKS = ("Tests", "Independent check")
PACKAGE = {
    "declared_pin": {"commit": COMMIT, "tag": TAG},
    "verified_tag_commit": COMMIT,
    "installed_vcs_commit": COMMIT,
    "qualification": "tag-and-installed-vcs-match",
}
SETTINGS = SettingsObservation(
    REPOSITORY_ID, REPOSITORY, "main", default_branch="main",
    allow_auto_merge=True, protected=True, rulesets_known=True,
    required_checks=CHECKS, required_reviews=1, dedicated_actor=ACTOR,
    installation_repository_ids=(REPOSITORY_ID,), no_bypass=True,
    credential_names=FUTURE_CREDENTIAL_NAMES,
)


class SetupPreviewTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.outer = Path(directory.name).resolve()

    def git(self, root, *args):
        return subprocess.check_output(["git", "-C", str(root), *args], text=True).strip()

    def repo(self, name, nested):
        repo = self.outer / name
        repo.mkdir()
        self.git(repo, "init", "-q", "-b", "main")
        self.git(repo, "remote", "add", "origin", "https://github.com/" + REPOSITORY + ".git")
        root = repo / "work" / "notes" if nested else repo
        root.mkdir(parents=True, exist_ok=True)
        (root / "otto.toml").write_text(
            f'[otto]\ncommit = "{COMMIT}"\ntag = "{TAG}"\n', encoding="utf-8")
        (root / "owner.md").write_text("# Owner\n", encoding="utf-8")
        (root / "intake.md").write_text("# Intake\n", encoding="utf-8")
        (repo / "local-note.txt").write_bytes(b"untouched\n")
        self.git(repo, "add", ".")
        self.git(repo, "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                 "commit", "-qm", "scratch fixture")
        return repo, root

    def snapshot(self, root):
        return {p.relative_to(root).as_posix(): p.read_bytes()
                for p in root.rglob("*")
                if p.is_file() and ".git" not in p.relative_to(root).parts}

    def preview(self, repo, root, **overrides):
        args = dict(repository_id=REPOSITORY_ID, repository=REPOSITORY, base_ref="main",
                    owner="owner.md", intake="intake.md", package=PACKAGE,
                    editorial_sections={"docs/guide.md": ("Editorial",)}, actor=ACTOR,
                    expected_checks=CHECKS, settings=SETTINGS)
        args.update(overrides)
        with patch("otto.engine.repo_setup._setup_package", return_value=args["package"]) as observed:
            result = preview_contribution_setup(repo, root, **args)
            observed.assert_called_once_with(args["package"]["declared_pin"], candidate=True)
        return result

    def test_root_and_nested_previews_use_foundation_and_never_write(self):
        for nested in (False, True):
            with self.subTest(nested=nested):
                repo, root = self.repo("nested" if nested else "root", nested)
                before = self.snapshot(repo)
                result = self.preview(repo, root)
                self.assertEqual(self.snapshot(repo), before)
                self.assertFalse((repo / CALLER_PATH).exists())
                self.assertEqual(result["preflight"], "observations complete; writes remain unavailable")
                self.assertIn("disabled", result["activation"])
                setup = result["setup"]
                self.assertEqual(setup["repository_root"], str(repo))
                self.assertEqual(setup["workspace_root"], str(root))
                self.assertEqual(setup["source"]["head"], self.git(repo, "rev-parse", "HEAD"))
                self.assertEqual(setup["source"]["tree"], self.git(repo, "rev-parse", "HEAD^{tree}"))
                self.assertEqual([(e["path"], e["state"]) for e in setup["effects"]],
                                 [(CALLER_PATH, "create")])
                self.assertEqual(setup["refusals"], [])
                self.assertIn(f'workspace_root: "{root.relative_to(repo).as_posix()}"', result["caller"])
                self.assertIn(f"uses: {WORKFLOW}@{COMMIT}", result["caller"])
                self.assertIn(f'otto_commit: "{COMMIT}"', result["caller"])
                self.assertIn("workflow_dispatch:", result["caller"])
                self.assertNotIn(": write", result["caller"])
                self.assertNotIn("secrets:", result["caller"])
                self.assertIn("outstanding requests manually", result["rollback"])

    def test_foreign_caller_preserved_and_preview_refused(self):
        repo, root = self.repo("foreign", True)
        caller = repo / CALLER_PATH
        caller.parent.mkdir(parents=True)
        caller.write_bytes(b"foreign local workflow\n")
        before = self.snapshot(repo)
        result = self.preview(repo, root)
        self.assertEqual(result["preflight"], "refused")
        self.assertEqual(result["setup"]["effects"][0]["state"], "refused")
        self.assertIn("foreign or changed destination", result["setup"]["refusals"][0])
        self.assertEqual(self.snapshot(repo), before)

    def test_identical_caller_is_unchanged_not_an_apply(self):
        repo, root = self.repo("identical", True)
        result = self.preview(repo, root)
        caller = repo / CALLER_PATH
        caller.parent.mkdir(parents=True)
        caller.write_text(result["caller"], encoding="utf-8")
        before = self.snapshot(repo)
        second = self.preview(repo, root)
        self.assertEqual(second["setup"]["effects"][0]["state"], "unchanged")
        self.assertEqual(self.snapshot(repo), before)
        self.assertIn("disabled", second["activation"])

    def test_unknown_wrong_or_incomplete_settings_are_refused(self):
        repo, root = self.repo("settings", False)
        cases = (
            None, replace(SETTINGS, repository_id=99),
            replace(SETTINGS, repository="example/other"),
            replace(SETTINGS, default_branch="candidate"),
            replace(SETTINGS, allow_auto_merge=False),
            replace(SETTINGS, protected=None),
            replace(SETTINGS, rulesets_known=None),
            replace(SETTINGS, required_checks=()),
            replace(SETTINGS, required_checks=("Tests",)),
            replace(SETTINGS, required_reviews=0),
            replace(SETTINGS, required_reviews=True),
            replace(SETTINGS, no_bypass=None),
            replace(SETTINGS, dedicated_actor=PlanningActor(99, 900, "planning[bot]")),
            replace(SETTINGS, installation_repository_ids=(REPOSITORY_ID, 99)),
            replace(SETTINGS, credential_names=("fake-secret-DO-NOT-LOG",)),
        )
        before = self.snapshot(repo)
        for settings in cases:
            with self.subTest(settings=settings):
                result = self.preview(repo, root, settings=settings)
                self.assertEqual(result["preflight"], "refused")
                self.assertTrue(result["holds"])
                self.assertIn("disabled", result["activation"])
                self.assertNotIn("fake-secret", repr(result))
        self.assertEqual(self.snapshot(repo), before)

    def test_wrong_local_repository_or_branch_refuses(self):
        repo, root = self.repo("identity", False)
        self.git(repo, "remote", "set-url", "origin", "https://github.com/example/other.git")
        result = self.preview(repo, root)
        self.assertEqual(result["preflight"], "refused")
        self.assertIn("local repository or branch identity mismatch", result["holds"])
        self.git(repo, "remote", "set-url", "origin", "https://github.com/" + REPOSITORY + ".git")
        self.git(repo, "checkout", "-qb", "candidate")
        result = self.preview(repo, root)
        self.assertEqual(result["preflight"], "refused")
        self.assertIn("local repository or branch identity mismatch", result["holds"])

    def test_wrong_pin_or_stale_foundation_package_refuses(self):
        repo, root = self.repo("pins", False)
        bad = {**PACKAGE, "verified_tag_commit": "b" * 40}
        with self.assertRaisesRegex(EvidenceError, "verified full Otto release pin"):
            preview_contribution_setup(repo, root, repository_id=REPOSITORY_ID,
                repository=REPOSITORY, base_ref="main", owner="owner.md", intake="intake.md",
                package=bad)
        with patch("otto.engine.repo_setup._setup_package", return_value={**PACKAGE, "qualification": "candidate"}):
            with self.assertRaisesRegex(ValueError, "package evidence has changed"):
                preview_contribution_setup(repo, root, repository_id=REPOSITORY_ID,
                    repository=REPOSITORY, base_ref="main", owner="owner.md", intake="intake.md",
                    package=PACKAGE)
        (root / "otto.toml").write_text(f'[otto]\ncommit = "{"b" * 40}"\ntag = "{TAG}"\n')
        with self.assertRaisesRegex(EvidenceError, "workspace release pin differs"):
            self.preview(repo, root)
        self.assertFalse((repo / CALLER_PATH).exists())

    def test_candidate_package_is_not_qualified_by_a_tag(self):
        repo, root = self.repo("candidate", False)
        result = self.preview(repo, root, package={
            **PACKAGE, "qualification": "candidate", "installed_vcs_commit": None,
        })
        self.assertEqual(result["preflight"], "refused")
        self.assertIn("installed policy provenance not qualified", result["holds"])

    def test_foundation_protected_target_refuses_without_reading_or_writing(self):
        repo, root = self.repo("protected", False)
        with self.assertRaisesRegex(ValueError, "protected setup target"):
            self.preview(repo, root, protected_paths=(CALLER_PATH,))
        self.assertFalse((repo / CALLER_PATH).exists())


class CallerTests(unittest.TestCase):
    def render(self, **overrides):
        args = dict(repository_id=REPOSITORY_ID, repository=REPOSITORY, base_ref="main",
                    workspace_root=".", commit=COMMIT, tag=TAG, editorial_sections={}, actor=ACTOR)
        args.update(overrides)
        return render_caller(**args).decode()

    def test_exact_repository_scoped_read_only_caller(self):
        text = self.render()
        self.assertIn(f"uses: {WORKFLOW}@{COMMIT}", text)
        self.assertIn('repository_id: "41"', text)
        self.assertIn('repository: "example/nested"', text)
        self.assertIn('base_ref: "main"', text)
        self.assertIn('actor_id: "900"', text)
        self.assertIn('actor_login: "planning[bot]"', text)
        self.assertIn("pull_number: ${{ inputs.pull_number }}", text)
        self.assertNotIn("secrets:", text)
        self.assertNotIn(": write", text)
        self.assertNotIn("pull_request_target", text)
        self.assertNotIn("enablePullRequestAutoMerge", text)

    def test_wrong_actor_moving_pin_and_workflow_expression_data_refuse(self):
        for kwargs in (
            {"actor": PlanningActor(99, 900, "planning[bot]")},
            {"commit": "main"}, {"workspace_root": "../other"},
            {"editorial_sections": {"docs/guide.md": ("${{ secrets.BAD }}",)}},
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises(EvidenceError):
                self.render(**kwargs)


if __name__ == "__main__":
    unittest.main()
