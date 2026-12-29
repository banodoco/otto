import unittest
from unittest.mock import patch

from scripts.github_app_inventory import Observation, gh_get, inventory


class GithubAppInventoryTests(unittest.TestCase):
    @patch("scripts.github_app_inventory.subprocess.run")
    def test_cli_can_read_paginated_output_on_older_gh(self, run):
        run.return_value.returncode = 0
        run.return_value.stdout = '{"installations":[]}\n{"installations":[{"id":123}]}'
        self.assertEqual(gh_get("orgs/acme/installations").value[1]["installations"][0]["id"], 123)
        args = run.call_args.args[0]
        self.assertIn("--paginate", args)
        self.assertNotIn("--slurp", args)
        self.assertEqual(args[args.index("--method")+1], "GET")

    def test_inventory_lists_sanitized_installations_and_rules(self):
        calls = []
        responses = {
            "orgs/acme/installations": Observation({"installations": [
                {"id": 71, "app_slug": "example-app", "repository_selection": "selected",
                 "account": {"login": "acme"}, "suspended_at": None,
                 "permissions": {"contents": "write"}, "access_tokens_url": "secretish"},
            ]}, "available"),
            "repos/acme/otto": Observation({"default_branch": "main", "visibility": "private"}, "available"),
            "repos/acme/otto/rulesets": Observation([{"name": "review", "enforcement": "active",
                                                         "target": "branch", "conditions": {"secret": "omit"}}], "available"),
            "repos/acme/otto/rules/branches/main": Observation([{"name": "review", "enforcement": "active",
                                                                  "source": "acme/otto"}], "available"),
            "repos/acme/otto/branches/main/protection": Observation({
                "required_pull_request_reviews": {"required_approving_review_count": 1,
                                                    "dismiss_stale_reviews": True},
                "required_status_checks": {"contexts": ["CI"]}, "enforce_admins": {"enabled": True},
                "url": "omit"}, "available"),
        }

        def get(endpoint):
            calls.append(endpoint)
            return responses[endpoint]

        output = inventory("acme", "otto", get=get)
        self.assertEqual(calls, list(responses))
        self.assertIn("example-app | account=acme | scope=selected | active", output)
        self.assertIn("https://github.com/organizations/acme/settings/installations/71", output)
        self.assertIn("required_approvals=1", output)
        self.assertIn("dismiss_stale=True", output)
        self.assertIn("Known registrations to KEEP:", output)
        self.assertIn("astrid-worker-c954b8f9", output)
        self.assertIn("banodoco-otto-lead", output)
        self.assertIn("astrid-dev-automation", output)
        self.assertIn("Do not delete or revoke", output)
        self.assertNotIn("secretish", output)
        self.assertNotIn("contents", output)
        self.assertNotIn("conditions", output)

    def test_empty_visible_org_result_is_not_claimed_as_no_installations_globally(self):
        def get(endpoint):
            if endpoint.endswith("/installations"):
                return Observation({"installations": []}, "available")
            if endpoint == "repos/acme/otto":
                return Observation({"default_branch": "main"}, "available")
            if endpoint.endswith("/rulesets"):
                return Observation([], "available")
            if "/rules/branches/" in endpoint:
                return Observation([], "available")
            return Observation(None, "unavailable (HTTP 404)")

        output = inventory("acme", "otto", get=get)
        self.assertIn("No organization installations were returned", output)
        self.assertIn("Personal-account installations are outside", output)
        self.assertIn("no branch protection was returned", output)

    def test_unavailable_installation_endpoint_is_partial_not_empty(self):
        def get(endpoint):
            if endpoint.endswith("/installations"):
                return Observation(None, "unavailable (HTTP 403)")
            return Observation(None, "unavailable (HTTP 404)")

        output = inventory("acme", "otto", get=get)
        self.assertIn("Installations are unknown; this does not establish that none exist", output)
        self.assertIn("Repository metadata: unavailable (HTTP 404)", output)

    def test_rejects_path_injection_in_owner_or_repository(self):
        with self.assertRaises(ValueError):
            inventory("acme/other", "otto")
        with self.assertRaises(ValueError):
            inventory("acme", "../otto")

    def test_default_branch_is_encoded_for_rules_and_protection_paths(self):
        calls = []

        def get(endpoint):
            calls.append(endpoint)
            if endpoint == "repos/acme/otto":
                return Observation({"default_branch": "release/2026", "visibility": "private"}, "available")
            return Observation([], "available")

        inventory("acme", "otto", get=get)
        self.assertIn("repos/acme/otto/rules/branches/release%2F2026", calls)
        self.assertIn("repos/acme/otto/branches/release%2F2026/protection", calls)


if __name__ == "__main__":
    unittest.main()
