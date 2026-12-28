"""CA-4 safe-off reconciliation: no API, token, or repository is live.

The CA-2 fixtures exercise its real read-only policy and GET transport seam.
The original donor cancellation assertion remains unchanged in Astrid Dev;
RS1-F1 requires a different shared result (manual recovery, never cancellation).
"""
import copy
from contextlib import redirect_stdout
import io
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from otto.packs.delivery.contribution import EvidenceError
from otto.packs.delivery.contribution_auto_merge import PlanningActor, _trusted_target, inspect_pull, workflow_main
from test_contribution import BASE, FakeRead, entry, fixture, permission, tree_response


class ReconcileTests(unittest.TestCase):
    def setUp(self):
        self.target = fixture()
        self.actor = PlanningActor(self.target.repository_id, 900, "planning[bot]")
        self.reader = FakeRead(self.target)
        self.ref = self.reader.prefix + "/git/ref/heads/" + self.target.base_ref
        self.reader.responses[self.ref] = {
            "ref": "refs/heads/" + self.target.base_ref,
            "object": {"type": "commit", "sha": BASE},
        }

    def owner(self, user_id=900, login="planning[bot]", kind="Bot"):
        return {"enabled_by": {"id": user_id, "login": login, "type": kind}}

    def inspect(self):
        report = inspect_pull(self.target, 7, request=self.reader, actor=self.actor)
        self.assertEqual(report.activation, "disabled by RS1-F1")
        self.assertIn("not qualified", report.required_gates)
        self.assertTrue(all(method == "GET" for method, _ in self.reader.calls))
        return report

    def test_eligible_absent_never_enables(self):
        report = self.inspect()
        self.assertEqual(report.policy_status, "eligible")
        self.assertEqual(report.request.state, "absent")
        self.assertIn("automatic enable unavailable", report.disposition)
        self.assertGreaterEqual(sum(path == self.ref for _, path in self.reader.calls), 2)

    def test_eligible_owned_repeat_is_observation_not_lifetime_enforcement(self):
        self.reader.pr["auto_merge"] = self.owner()
        a, b = self.inspect(), self.inspect()
        self.assertEqual(a, b)
        self.assertEqual(a.policy_status, "eligible")
        self.assertEqual(a.request.state, "owned")
        self.assertEqual(a.request.owner_id, 900)
        self.assertIn("verify it manually", a.disposition)

    def test_held_owned_request_is_stale_and_cancellation_unavailable(self):
        self.reader.pr["auto_merge"] = self.owner()
        self.reader.pr["labels"] = [{"name": "hold"}]
        report = self.inspect()
        self.assertEqual(report.policy_status, "held")
        self.assertEqual(report.request.state, "owned")
        self.assertIn("automatic cancellation unavailable", report.disposition)

    def test_foreign_or_unknown_request_is_never_replaced_or_cancelled(self):
        for owner, state in ((self.owner(901), "foreign"),
                             (self.owner(login="another[bot]"), "foreign"),
                             (self.owner(kind="User"), "foreign"),
                             ({"enabled_by": {"login": "planning[bot]"}}, "unknown")):
            with self.subTest(state=state, owner=owner):
                self.reader.pr["auto_merge"] = owner
                report = self.inspect()
                self.assertEqual(report.request.state, state)
                self.assertIn("preserve", report.disposition)

    def test_permission_error_reports_owned_and_preserves_foreign(self):
        # Shared successor control for donor
        # scripts/test_auto_merge_author.py::ReconcileFailureTests::
        # test_permission_error_cancels_only_own_request (original not edited).
        # The owner-approved safe-off disposition forbids its mutation even for
        # own requests; the old distinction and visible failure remain.
        self.reader.responses[self.reader.permission_path] = ValueError("fake-secret-DO-NOT-LOG")
        for owner, state in ((self.owner(), "owned"),
                             (self.owner(901, "foreign[bot]"), "foreign")):
            with self.subTest(state=state):
                self.reader.pr["auto_merge"] = owner
                report = self.inspect()
                self.assertEqual(report.policy_status, "error")
                self.assertEqual(report.request.state, state)
                self.assertNotIn("fake-secret", repr(report))
                self.assertIn("cancellation unavailable" if state == "owned" else "preserve foreign",
                              report.disposition)

    def test_revoked_author_permission_at_final_recheck_refuses(self):
        self.reader.pr["auto_merge"] = self.owner()
        self.reader.sequences[self.reader.permission_path] = [
            permission("write"), permission("write"), permission("write"), permission("read"),
        ]
        report = self.inspect()
        self.assertEqual(report.policy_status, "error")
        self.assertIn("permission changed", report.reason)
        self.assertIn("cancellation unavailable", report.disposition)

    def test_foreign_replaces_own_after_inner_snapshot(self):
        owned = copy.deepcopy(self.reader.pr)
        owned["auto_merge"] = self.owner()
        foreign = copy.deepcopy(owned)
        foreign["auto_merge"] = self.owner(901, "foreign[bot]")
        self.reader.sequences[self.reader.pr_path] = [owned, owned, owned, foreign]
        report = self.inspect()
        self.assertEqual(report.policy_status, "error")
        self.assertIn("snapshot changed", report.reason)
        self.assertEqual(report.request.state, "foreign")
        self.assertEqual(report.request.owner_id, 901)
        self.assertIn("preserve foreign", report.disposition)

    def test_foreign_inserted_when_initial_request_absent(self):
        absent = copy.deepcopy(self.reader.pr)
        foreign = copy.deepcopy(absent)
        foreign["auto_merge"] = self.owner(901, "foreign[bot]")
        self.reader.sequences[self.reader.pr_path] = [absent, absent, absent, foreign]
        report = self.inspect()
        self.assertEqual(report.policy_status, "error")
        self.assertEqual(report.request.state, "foreign")
        self.assertIn("preserve foreign", report.disposition)

    def test_unavailable_final_request_read_preserves_last_seen_identity(self):
        self.reader.pr["auto_merge"] = self.owner()
        pr = copy.deepcopy(self.reader.pr)
        self.reader.sequences[self.reader.pr_path] = [
            pr, pr, pr, OSError("fake-secret-DO-NOT-LOG"),
        ]
        report = self.inspect()
        self.assertEqual(report.policy_status, "error")
        self.assertEqual(report.request.state, "owned")
        self.assertFalse(report.request.current)
        self.assertIn("cancellation unavailable", report.disposition)
        self.assertNotIn("fake-secret", repr(report))

    def test_branch_moves_after_policy_read(self):
        first = self.reader.responses[self.ref]
        second = copy.deepcopy(first)
        second["object"]["sha"] = "9" * 40
        self.reader.sequences[self.ref] = [first, second]
        report = self.inspect()
        self.assertEqual(report.policy_status, "error")
        self.assertNotEqual(report.policy_status, "eligible")

    def test_wrong_repository_branch_number_or_actor_refuses(self):
        for field, value in (("ref", "other"), ("repo", {"id": 99, "full_name": "example/other"})):
            with self.subTest(field=field):
                original = self.reader.pr["base"][field]
                self.reader.pr["base"][field] = value
                self.reader.calls.clear()
                report = self.inspect()
                self.assertEqual(report.policy_status, "held")
                self.assertNotIn(self.reader.permission_path, [p for _, p in self.reader.calls])
                self.reader.pr["base"][field] = original
        self.reader.pr["number"] = 8
        self.assertEqual(self.inspect().policy_status, "held")
        with self.assertRaisesRegex(EvidenceError, "another repository"):
            inspect_pull(self.target, 7, request=self.reader,
                         actor=PlanningActor(99, 900, "planning[bot]"))

    def test_configured_repository_mismatch_refuses_before_pr_lookup(self):
        self.reader.responses[self.reader.prefix] = {"id": 99, "full_name": self.target.repository}
        self.assertEqual(self.inspect().policy_status, "error")
        self.assertNotIn(self.reader.pr_path, [p for _, p in self.reader.calls])

    def test_failed_checks_never_become_a_successful_gate(self):
        self.reader.responses[self.reader.checks_path] = {
            "total_count": 1,
            "check_runs": [{"id": 1, "head_sha": self.reader.pr["head"]["sha"],
                            "name": "required", "conclusion": "failure"}],
        }
        report = self.inspect()
        self.assertEqual(report.policy_status, "held")
        self.assertIn("not successful", report.reason)
        self.assertIn("not qualified", report.required_gates)


class WorkflowTests(unittest.TestCase):
    def test_workflow_read_permissions_pinned_actions_and_trusted_dispatch(self):
        path = Path(__file__).resolve().parents[1] / ".github/workflows/otto-contribution-auto-merge.yml"
        text = path.read_text(encoding="utf-8")
        self.assertIn("  workflow_call:", text)
        self.assertIn('e["GITHUB_EVENT_NAME"] == "workflow_dispatch"', text)
        self.assertIn('e["GITHUB_REF"] == "refs/heads/" + e["OTTO_BASE_REF"]', text)
        for permission in ("contents", "pull-requests", "checks", "statuses"):
            self.assertIn(f"  {permission}: read", text)
        self.assertNotIn(": write", text)
        self.assertNotIn("secrets:", text)
        self.assertNotIn("pull_request_target", text)
        self.assertNotIn("pull_request.head", text)
        self.assertNotIn("gh pr merge", text)
        self.assertNotIn("gh api", text)
        self.assertNotIn("enablePullRequestAutoMerge", text)
        self.assertNotIn("disablePullRequestAutoMerge", text)
        self.assertEqual(text.count("persist-credentials: false"), 2)
        self.assertIn("ref: ${{ inputs.otto_commit }}", text)
        self.assertIn("ref: ${{ github.sha }}", text)
        self.assertIn("GH_TOKEN: ${{ github.token }}", text)
        self.assertIn("python3 -I -c", text)
        self.assertNotIn("actions/checkout@v", text)
        self.assertLess(text.index("git\", \"ls-remote"), text.index("Checkout pinned Otto source"))
        self.assertLess(text.index("Checkout trusted dispatch base"), text.index("GH_TOKEN:"))
        self.assertIn('e["OTTO_DEFAULT_BRANCH"] == e["OTTO_BASE_REF"]', text)

    def env(self):
        return {
            "OTTO_REPOSITORY": "example/nested", "OTTO_REPOSITORY_ID": "41",
            "OTTO_BASE_REF": "main", "OTTO_PULL_NUMBER": "7", "OTTO_CODE_PIN": "a" * 40,
            "OTTO_CODE_TAG": "v1", "GITHUB_EVENT_NAME": "workflow_dispatch",
            "GITHUB_REPOSITORY": "example/nested", "GITHUB_REPOSITORY_ID": "41",
            "GITHUB_REF": "refs/heads/main", "GITHUB_SHA": "b" * 40,
            "GITHUB_WORKSPACE": "/fixture", "OTTO_EDITORIAL_SECTIONS": "{}",
            "OTTO_WORKSPACE_ROOT": "dev",
        }

    def refused(self, env):
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(workflow_main(env, request=lambda *args: self.fail("unexpected API")), 1)
        self.assertIn("Refused:", out.getvalue())
        self.assertNotIn("fake-secret", out.getvalue())

    def test_wrong_workflow_repository_branch_or_event_refuses_before_git(self):
        for key, value in (("GITHUB_REPOSITORY", "example/other"),
                           ("GITHUB_REPOSITORY_ID", "99"),
                           ("GITHUB_REF", "refs/heads/candidate"),
                           ("GITHUB_EVENT_NAME", "pull_request")):
            with self.subTest(key=key), patch(
                    "otto.packs.delivery.contribution_auto_merge.repo_setup._setup_git") as git:
                self.refused({**self.env(), key: value})
                git.assert_not_called()

    def test_wrong_full_source_pin_refuses_before_tag_or_api(self):
        with patch("otto.packs.delivery.contribution_auto_merge.repo_setup._setup_git",
                   return_value="9" * 40), \
                patch("otto.packs.delivery.contribution_auto_merge.repo_setup._verify_release_pin") as tag:
            self.refused(self.env())
            tag.assert_not_called()

    def test_tag_verification_fault_does_not_log_secret_or_read_api(self):
        with patch("otto.packs.delivery.contribution_auto_merge.repo_setup._setup_git",
                   return_value="a" * 40), \
                patch("otto.packs.delivery.contribution_auto_merge.repo_setup._verify_release_pin",
                      side_effect=ValueError("fake-secret-DO-NOT-LOG")):
            self.refused(self.env())


class TrustedProjectionTests(unittest.TestCase):
    def projection(self, nested, records=False, pin=None):
        target = fixture()
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory).resolve()
            root = repo / "dev" if nested else repo
            root.mkdir(exist_ok=True)
            declaration = (
                'version = 1\n[otto]\ncommit = "' + BASE + '"\ntag = "v1"\n'
                '[workspace]\nname = "fixture"\nskill_namespace = "fixture-"\n'
                '[adapters]\nmodule = "adapter.py"\n'
            )
            if records:
                declaration += 'records = "read_records"\n'
            (root / "otto.toml").write_text(declaration, encoding="utf-8")
            (root / "adapter.py").write_text('raise RuntimeError("workspace adapter executed")\n')
            def git(*args):
                return subprocess.check_output(["git", "-C", str(repo), *args], text=True).strip()
            git("init", "-q")
            git("add", ".")
            git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                "commit", "-qm", "scratch trusted source")
            commit, tree = git("rev-parse", "HEAD"), git("rev-parse", "HEAD^{tree}")
            prefix = "/repos/" + target.repository
            path = "dev/otto.toml" if nested else "otto.toml"
            responses = {
                prefix: {"id": target.repository_id, "full_name": target.repository},
                prefix + "/git/commits/" + commit: {"sha": commit, "tree": {"sha": tree}},
                prefix + "/git/trees/" + tree + "?recursive=1": tree_response(tree, {path: entry(declaration)}),
            }
            return _trusted_target(repo, target.repository_id, target.repository, "main", commit,
                                   "dev" if nested else ".", pin or (BASE, "v1"), {},
                                   responses.__getitem__)

    def test_root_and_nested_source_projection_never_imports_adapter(self):
        for nested in (False, True):
            with self.subTest(nested=nested):
                result = self.projection(nested)
                self.assertEqual(result.workspace_root, "dev" if nested else ".")
                self.assertEqual(result.records.records, ())
                self.assertIsNone(result.workspace._module)

    def test_adapter_record_projection_and_wrong_trusted_pin_refuse(self):
        with self.assertRaisesRegex(EvidenceError, "adapter-backed record projection unavailable"):
            self.projection(True, records=True)
        with self.assertRaisesRegex(EvidenceError, "trusted workspace pin differs"):
            self.projection(False, pin=("b" * 40, "v1"))


if __name__ == "__main__":
    unittest.main()
