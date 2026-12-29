"""Deployment, host invocation and reusable workflow invariants. No live calls."""
import json
import textwrap
from pathlib import Path
import re
import runpy
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[2]
# Exercise the standalone renderer without importing the optional deploy
# package into the test process shared with wheel-only command tests.
_renderer = runpy.run_path(str(ROOT / "deploy/aws/github_lead_broker/identity_stack.py"))
invocation_guard = _renderer["invocation_guard"]
render = _renderer["render"]


class IdentityStackTests(unittest.TestCase):
    def setUp(self):
        self.config = json.loads((ROOT / "examples/github-identity/stack.json").read_text())
        self.resources = render(self.config)["Resources"]

    def test_isolated_signers_and_control_rows(self):
        for cap, other in (("Author", "Merge"), ("Merge", "Author")):
            props = self.resources[cap + "Function"]["Properties"]
            self.assertEqual(props["Handler"], cap.lower() + "_v1.handler")
            self.assertEqual(props["Role"]["Fn::GetAtt"][0], cap + "Runtime")
            self.assertEqual(props["Environment"]["Variables"]["BROKER_V1_ENABLED"], "false")
            self.assertEqual(self.resources[cap + "Url"]["Properties"]["AuthType"], "AWS_IAM")
            runtime = self.resources[cap + "Runtime"]["Properties"]
            rules = runtime["Policies"][0]["PolicyDocument"]["Statement"]
            self.assertIn(self.config[cap.lower()]["secret_arn"], json.dumps(rules))
            self.assertNotIn(self.config[other.lower()]["secret_arn"], json.dumps(rules))
            for rule in rules:
                if rule["Action"] in ("dynamodb:UpdateItem", "dynamodb:PutItem"):
                    self.assertNotIn("control/", json.dumps(rule))
                    self.assertIn("dynamodb:LeadingKeys", json.dumps(rule))
                if rule["Action"] == "s3:PutObject":
                    self.assertIn(f"/v1/{cap.lower()}/", rule["Resource"])
                    self.assertEqual(rule["Condition"]["StringEquals"]["s3:if-none-match"], "*")
            self.assertTrue(any("iam:*" in r["Action"] and "lambda:*" in r["Action"]
                                for r in rules if r["Effect"] == "Deny"))

    def test_cleanup_warning_log_streams_are_isolated_and_retained(self):
        for label in ("Author", "Merge"):
            group = self.resources[label + "Logs"]
            function = self.resources[label + "Function"]["Properties"]["FunctionName"]
            self.assertEqual(group["Properties"]["LogGroupName"], "/aws/lambda/" + function)
            self.assertEqual(group["DeletionPolicy"], "Retain")
            rules = self.resources[label + "Runtime"]["Properties"]["Policies"][0]["PolicyDocument"]["Statement"]
            logs = [rule for rule in rules if "logs:" in str(rule["Action"])]
            self.assertEqual(logs, [{"Action": ["logs:CreateLogStream", "logs:PutLogEvents"], "Effect": "Allow",
                                     "Resource": {"Fn::GetAtt": [label + "Logs", "Arn"]}}])

    def test_invocation_guard_covers_unqualified_and_qualified_functions(self):
        rules = invocation_guard(self.config)["Statement"]
        self.assertEqual(len(rules), 4)
        for direct, roles in zip(rules[::2], rules[1::2]):
            self.assertEqual(direct["Effect"], "Deny")
            self.assertEqual(direct["Condition"]["BoolIfExists"]["lambda:InvokedViaFunctionUrl"], "false")
            arn, qualified = direct["Resource"]
            self.assertEqual(qualified, arn + ":*")
            self.assertEqual(roles["Effect"], "Deny")
            self.assertEqual(roles["Resource"], direct["Resource"])
            self.assertTrue(roles["Condition"]["ArnNotEquals"]["aws:PrincipalArn"])
        self.config["author"]["secret_version"] = "AWSCURRENT"
        with self.assertRaises(ValueError):
            render(self.config)

    def test_operator_recovery_rows_cannot_be_written_by_either_runtime(self):
        for label in ("Author", "Merge"):
            rules = self.resources[label + "Runtime"]["Properties"]["Policies"][0]["PolicyDocument"]["Statement"]
            for operation in ("dynamodb:UpdateItem", "dynamodb:PutItem", "dynamodb:DeleteItem"):
                allowed, denied = [], []
                for rule in rules:
                    if operation not in rule["Action"]:
                        continue
                    if rule["Effect"] == "Deny":
                        denied.extend(rule["Condition"]["ForAnyValue:StringLike"]["dynamodb:LeadingKeys"])
                    else:
                        allowed.extend(rule["Condition"]["ForAllValues:StringLike"]["dynamodb:LeadingKeys"])
                self.assertIn("v1/*/recovery/*", denied)
                self.assertTrue(all("/recovery/" not in path for path in allowed))

    def test_conflicting_principals_absent_checks_and_unsupported_federation_refuse(self):
        callers = self.config["author"]["policy"]["callers"]
        merge = self.config["merge"]["policy"]["callers"]
        worker = next(iter(callers))
        lead = next(iter(merge))
        callers[lead] = callers.pop(worker)
        with self.assertRaisesRegex(ValueError, "different principals"):
            render(self.config)
        callers[worker] = callers.pop(lead)
        callers[worker]["principal"] = "pin-author"
        with self.assertRaisesRegex(ValueError, "does not hold"):
            render(self.config)
        callers[worker]["principal"] = "worker"
        grant = next(iter(merge[lead]["repositories"].values()))
        check = grant["required_checks"][0]
        for checks in (None, [], [check, check], [{**check, "source_id": True}], [{**check, "name": ""}]):
            grant["required_checks"] = checks
            with self.assertRaisesRegex(ValueError, "source-bound"):
                render(self.config)

    def test_workflow_trust_and_direct_invocation_fence(self):
        pin = next(r["Properties"] for r in self.resources.values()
                   if r["Properties"].get("RoleName") == "sample-pin-merge")
        trust = pin["AssumeRolePolicyDocument"]["Statement"][0]
        self.assertEqual(trust["Action"], "sts:AssumeRoleWithWebIdentity")
        claims = trust["Condition"]["StringEquals"]
        self.assertEqual({k.rsplit(":", 1)[1] for k in claims},
                         {"aud", "sub", "ref", "repository_id", "repository_owner_id",
                          "environment", "job_workflow_ref"})
        self.assertEqual(claims["token.actions.githubusercontent.com:aud"], "sts.amazonaws.com")
        self.assertNotIn("*", json.dumps(claims))
        rules = pin["Policies"][0]["PolicyDocument"]["Statement"]
        self.assertTrue(any(r["Effect"] == "Deny" and r["Action"] == "lambda:InvokeFunction"
                            and "BoolIfExists" in r["Condition"] for r in rules))
        self.assertIn("iam:PassRole", json.dumps(rules))

    def test_refuse_shared_signer_moving_ref_and_wrong_caller(self):
        arn = next(iter(self.config["workflows"]))
        for key in ("secret_arn", "policy"):
            with self.assertRaises(ValueError):
                render({**self.config, "merge": {**self.config["merge"], key: self.config["author"][key]}})
        for field, value in (("job_workflow_ref", "owner/project/.github/workflows/otto-pin-bump.yml@main"),
                             ("repository_id", 701), ("repository_owner_id", 101), ("ref", "*")):
            config = {**self.config, "workflows": {arn: {**self.config["workflows"][arn], field: value}}}
            with self.subTest(field=field), self.assertRaises(ValueError):
                render(config)

    def test_workflow_separates_publication_and_merge(self):
        workflow = (ROOT / ".github/workflows/otto-pin-bump.yml").read_text()
        publish = workflow
        self.assertNotIn("id-token:", publish)
        workflow = (ROOT / ".github/workflows/otto-pin-merge.yml").read_text()
        self.assertIn("uses: ./.github/workflows/otto-pin-bump.yml", workflow)
        _, rest = workflow.split("\n  independent-merge:\n")
        merge, cleanup = rest.split("\n  cleanup:\n")
        self.assertEqual(workflow.count("id-token: write"), 1)
        self.assertIn("id-token: write", merge)
        self.assertIn("github.event_name == 'schedule'", merge)
        self.assertIn("github.event_name == 'workflow_dispatch'", merge)
        self.assertIn("github.event.repository.default_branch", merge)
        for word in ("download-artifact", "checkout@", "app_private_key", "github.token", "inputs.prove"):
            self.assertNotIn(word, merge)
        self.assertNotIn("merge_app", workflow)
        self.assertIn("inputs.identity_mode == 'built-in' && steps.wait.outputs.state", publish)
        self.assertNotIn("outputs.token || github.token", publish)
        self.assertIn("verify-diff --repo . --base", publish)
        self.assertIn('run cleanup', cleanup)
        self.assertIn("gh workflow run", publish)
        self.assertIn("--force-with-lease", cleanup)
        self.assertNotIn("ref: main", publish.split("\n  publish:\n")[1])
        for version in re.findall(r"uses: [^@\s]+@(\S+)", workflow + publish):
            self.assertRegex(version, "^[a-f0-9]{40}$")
        scripts = re.findall(r"^        run: [|]\n((?:          [^\n]*\n)+)", workflow + "\n" + publish, re.M)
        self.assertGreater(len(scripts), 8)
        for script in scripts:
            subprocess.run(["bash", "-n"], input=textwrap.dedent(script), text=True, check=True)
        planning = (ROOT / ".github/workflows/otto-contribution-auto-merge.yml").read_text()
        for word in ("id-token:", ": write", "enablePullRequestAutoMerge", "disablePullRequestAutoMerge"):
            self.assertNotIn(word, planning)
