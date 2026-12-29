"""Offline setup manifest and capability matrix tests."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from otto.packs.delivery.identity_setup import SCHEMA, SCENARIOS, SetupRefusal, preview_manifest


def cap(app_id, user_id, login):
    return {"account": "sample-org", "account_id": 100, "app_id": app_id,
            "installation_id": app_id + 100, "bot_user_id": user_id, "bot_login": login,
            "selected_repository_ids": [700], "installation_repository_ids": [700],
            "repository_names": {"700": "sample-org/project"},
            "suspended": False, "identity_verified": True,
            "install_url": f"https://github.com/apps/{login}/installations/new"}


def manifest():
    return {"schema": SCHEMA,
            "repositories": [{"repository_id": 700, "repository": "sample-org/project"}],
            "capabilities": {"author": cap(11, 21, "author-bot"),
                             "merge": cap(12, 22, "merge-bot")},
            "capability_matrix": [{"account": "sample-org", "account_id": 100,
                "visibility": "private", "plan": "Team", "rule_profile": "branch-review-v2",
                "private_repo_protections": True,
                "checks": {**{name: True for name in SCENARIOS}, "draft_pull_request": True}}]}


class IdentitySetupTests(unittest.TestCase):
    def test_workspace_neutral_org_and_personal_matrix(self):
        data = manifest()
        result = preview_manifest(data)
        self.assertTrue(result["preview_only"])
        self.assertEqual(result["repositories"][0]["repository"], "sample-org/project")
        self.assertEqual(result["capability_matrix"][0]["mode"], "candidate-for-scratch-proof")
        self.assertNotIn("banodoco", json.dumps(result).lower())
        data["capability_matrix"][0].update(account="personal-space", account_type="personal", visibility="private",
                                            plan="Free", private_repo_protections=False)
        data["repositories"][0]["repository"] = "personal-space/project"
        for capability in data["capabilities"].values():
            capability["account"] = "personal-space"
            capability["repository_names"] = {"700": "personal-space/project"}
        personal = preview_manifest(data)["capability_matrix"][0]
        self.assertEqual(personal["mode"], "human-controlled")
        self.assertIn("attribution, not enforced separation", personal["operator_note"])
        data["capability_matrix"][0]["visibility"] = "public"
        self.assertEqual(preview_manifest(data)["capability_matrix"][0]["mode"], "candidate-for-scratch-proof")

    def test_unexpected_and_missing_installations_are_actionable_refusals(self):
        for observed in ([700, 701], []):
            data = manifest()
            data["capabilities"]["author"]["installation_repository_ids"] = observed
            with self.subTest(observed=observed), self.assertRaisesRegex(SetupRefusal, "installation mismatch") as cm:
                preview_manifest(data)
            self.assertIn("https://github.com/apps/author-bot/installations/new", str(cm.exception))

    def test_named_repository_and_missing_private_protections_are_always_visible(self):
        data = manifest()
        data["capabilities"]["author"].pop("repository_names")
        data["capabilities"]["author"]["installation_repository_ids"] = []
        with self.assertRaisesRegex(SetupRefusal, "sample-org/project"):
            preview_manifest(data)
        data = manifest()
        row = data["capability_matrix"][0]
        row.update(account_type="personal", private_repo_protections=False)
        row["checks"]["draft_pull_request"] = False
        report = preview_manifest(data)["capability_matrix"][0]
        self.assertIn("attribution, not enforced separation", report["operator_note"])

    def test_identity_drift_and_shared_authority_refuse(self):
        for mutate in (
            lambda x: x.update(capability_matrix=[]),
            lambda x: x["capabilities"]["author"].update(account_id=200),
            lambda x: x["capabilities"]["author"].update(install_url="https://github.com/unrelated"),
            lambda x: x["capabilities"]["merge"].update(identity_verified=False),
            lambda x: x["capabilities"]["author"].update(suspended=True),
            lambda x: x["capabilities"]["merge"].update(app_id=11),
        ):
            data = manifest()
            mutate(data)
            with self.assertRaises(SetupRefusal):
                preview_manifest(data)

    def test_review_behavior_matrix_refuses_managed_mode_and_records_draft_separately(self):
        data = manifest()
        checks = data["capability_matrix"][0]["checks"]
        checks["self_approval_denied"] = False
        checks["draft_pull_request"] = False
        row = preview_manifest(data)["capability_matrix"][0]
        self.assertEqual(row["mode"], "refuse-managed-activation")
        self.assertIn("self_approval_denied", row["unproved"])
        self.assertIn("draft_pull_request", row["unproved"])
        self.assertEqual(row["checks"]["draft_pull_request"], False)

    def test_cli_prints_copyable_json_without_mutating_manifest(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "manifest.json"
            content = json.dumps(manifest())
            path.write_text(content)
            run = subprocess.run([sys.executable, "-m", "otto.packs.delivery.identity_setup", str(path)],
                                 check=True, capture_output=True, text=True)
            self.assertIn('"preview_only": true', run.stdout)
            self.assertEqual(path.read_text(), content)


if __name__ == "__main__":
    unittest.main()
