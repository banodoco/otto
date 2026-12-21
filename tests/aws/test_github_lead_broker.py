"""Focused proof for the lead-only GitHub broker (``deploy/aws/github_lead_broker/``).

Scope
-----
The broker is one Lambda behind an IAM-authenticated Function URL that
approves, closes and readies pull requests, so the repository's GitHub Rulesets
and ``CODEOWNERS`` remain the only merge gate. This file is the focused proof
for the deployment, and it proves four things:

* ``index.mjs`` behaves as the security model says it does. The Node suite
  (``test_lead_broker.mjs``) drives the real handler with in-memory Secrets
  Manager, SSM and S3 clients and a routed ``fetch``; this file runs it and
  requires a clean result rather than restating its cases in Python.
* ``template.yaml`` wires the deployment the model needs: an ``AWS_IAM``
  Function URL, a per-Lead role generated from a parameter, an invoke
  permission scoped to this function alone, a kill switch created closed, a
  DynamoDB counter for the hourly cap, an append-only audit bucket, and a
  broker policy that can write the log but never delete it and can spend its
  own quota but never read it back.
* ``gh_lead_overlay.sh`` is a valid script and translates the ``gh pr`` verbs
  the way the broker expects, including refusing anything that is not
  ``pr merge|close|ready`` on a positive number with a pinned commit id.
* Nothing deployable names an organisation, an account, a repository or a
  secret. The checkout is safe to publish.

Design rationale
----------------
The Node suite already proves the handler's behaviour, so re-testing it in
Python would only create a second place to keep true. What Python adds is the
part Node cannot see: the deployment artefacts, the host-side wrapper, and the
absence of private data from every file that would be shipped to an account.

The template is checked structurally, by line, rather than through a YAML
parser: this repository declares no runtime dependencies and PyYAML is not
installed in CI (``tests/test_model_routing.py`` skips its own YAML check for
the same reason). Each assertion below names the exact line shape it needs, so
a template that drifts fails loudly instead of being silently skipped.

Every check is offline: no account, credential, socket or network is involved,
and ``node`` is the only external program required.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PACKAGE = ROOT / "deploy" / "aws" / "github_lead_broker"
NODE_SUITE = PACKAGE / "test_lead_broker.mjs"
TEMPLATE = PACKAGE / "template.yaml"
OVERLAY = PACKAGE / "gh_lead_overlay.sh"

# The files that would be deployed or run on a host: every one of them is
# checked for private data. The Node and Python suites are excluded because a
# test needs a synthetic account id to exercise ARN normalisation, and the
# value they use is the documentation range.
DEPLOYABLE = (TEMPLATE, PACKAGE / "index.mjs", OVERLAY, PACKAGE / "README.md")

# Names that must never appear: they would tie a published file to one
# organisation, person or product line.
PRIVATE_NOUNS = ("banodoco", "peteromallet", "astrid", "2nd-Renaissance",
                 "/Users/", "~/Documents")

# A 12-digit run is an account id; a realistic token or PEM header is a leak.
ACCOUNT_ID = re.compile(r"(?<!\d)\d{12}(?!\d)")
TOKEN = re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}")
PEM_HEADER = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")

PARAMETER = re.compile(r"^  ([A-Za-z][A-Za-z0-9]*):$", re.MULTILINE)
REFERENCE = re.compile(r"![Rr]ef[ \t]+\"?([^\s,;'\"\]]+)\"?")
PSEUDO = frozenset(
    f"AWS::{name}"
    for name in ("AccountId", "NotificationARNs", "NoValue", "Partition",
                 "Region", "StackId", "StackName", "URLSuffix")
)


def run(argv, **kwargs):
    """Run ``argv`` with a clean environment and capture its text streams."""
    environment = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": os.environ.get("HOME", "/tmp"),
        "LC_ALL": "C",
    }
    return subprocess.run(argv, capture_output=True, text=True, env=environment,
                          **kwargs)


class NodeBrokerSuiteTests(unittest.TestCase):
    """The handler's own proof: run it, and require it to be clean."""

    @classmethod
    def setUpClass(cls) -> None:
        if shutil.which("node") is None:
            raise unittest.SkipTest("node is required to run the broker proof")
        cls.result = run(["node", "--test", str(NODE_SUITE)], cwd=str(ROOT))

    def counts(self) -> dict:
        found = {}
        for key, value in re.findall(r"^# (tests|pass|fail) (\d+)$",
                                     self.result.stdout, re.MULTILINE):
            found[key] = int(value)
        return found

    def test_suite_passes(self) -> None:
        self.assertEqual(self.result.returncode, 0,
                         f"node --test failed\n{self.result.stdout}\n{self.result.stderr}")

    def test_suite_reports_every_case(self) -> None:
        counts = self.counts()
        self.assertEqual(counts.get("fail"), 0, self.result.stdout)
        self.assertGreaterEqual(counts.get("pass", 0), 30,
                                "the broker proof must run its whole matrix")
        self.assertEqual(counts.get("tests"), counts.get("pass"))

    def test_suite_skips_nothing(self) -> None:
        self.assertEqual(self.result.stdout.count("# skipped 0"), 1,
                         self.result.stdout)


class BrokerIdentityTests(unittest.TestCase):
    """The unforgeable-identity design must be visible in the source, too."""

    def setUp(self) -> None:
        self.source = (PACKAGE / "index.mjs").read_text(encoding="utf-8")

    def test_identity_comes_only_from_the_aws_written_context(self) -> None:
        self.assertIn("requestContext?.authorizer?.iam?.userArn", self.source)
        self.assertIn("requestContext?.identity?.userArn", self.source)
        # Nothing the caller can set is ever consulted for identity.
        for caller_supplied in ("body.lead_id", "body.role", "body.lead_role_arn",
                                "headers['x-lead-role']", "headers[\"x-lead-role\"]"):
            self.assertNotIn(caller_supplied, self.source)

    def test_the_three_operations_are_the_whole_surface(self) -> None:
        self.assertIn(
            'export const OPERATIONS = Object.freeze(["approve_and_automerge", "close_pr", "ready_pr"]);',
            self.source,
        )

    def test_no_token_is_ever_serialised_into_a_response(self) -> None:
        # The response builder is the only path to the caller, and it scrubs.
        self.assertIn("function respond(statusCode, payload)", self.source)
        self.assertIn("body: JSON.stringify(scrub(payload))", self.source)

    def test_the_sdk_is_loaded_lazily(self) -> None:
        # One top-level import, and no SDK at all: a top-level `@aws-sdk`
        # import would make the module impossible to load without the SDK.
        top_level = [line for line in self.source.splitlines() if line.startswith("import ")]
        self.assertEqual(len(top_level), 1, top_level)
        self.assertIn("node:crypto", top_level[0])
        for module in ("client-secrets-manager", "client-ssm", "client-dynamodb",
                       "client-s3"):
            self.assertIn(f'import("@aws-sdk/{module}")', self.source, module)


class TemplateTests(unittest.TestCase):
    """The deployment must express the model, not merely run."""

    def setUp(self) -> None:
        self.text = TEMPLATE.read_text(encoding="utf-8")
        self.parameters = set(PARAMETER.findall(self.text))
        self.logical_ids = set(re.findall(r"^  ([A-Za-z][A-Za-z0-9]*):$", self.text,
                                          re.MULTILINE))

    def test_every_ref_resolves(self) -> None:
        """No dangling `!Ref`, which is the failure a text check can catch."""
        allowed = self.parameters | self.logical_ids | PSEUDO | {"LeadName"}
        unresolved = sorted(
            name for name in set(REFERENCE.findall(self.text))
            # `!Ref "LeadRole${LeadName}"` names a resource the loop generates.
            if "${" not in name and name not in allowed
        )
        self.assertEqual(unresolved, [], "template refs an undeclared name")

    def test_parameters_the_broker_reads_are_all_declared(self) -> None:
        expected = {
            "GitHubApiBase", "GitHubGraphqlUrl", "GitHubLeadAppSecretId",
            "GitHubLeadAppId", "LeadRoleNames", "LeadRoleMapJson",
            "TrustedAccountId", "KillSwitchParameterName", "QuotaTableName",
            "MaxApprovalsPerHour", "DefaultMergeMethod", "AuditPrefix",
            "EnforceAppendOnlyAudit", "LambdaLogRetentionDays",
            "ReservedConcurrency",
        }
        self.assertEqual(expected - self.parameters, set())
        for variable in ("GITHUB_LEAD_APP_SECRET_ID", "LEAD_ROLE_MAP_JSON",
                         "KILL_SWITCH_PARAM", "QUOTA_TABLE", "AUDIT_BUCKET",
                         "AUDIT_PREFIX", "MAX_APPROVALS_PER_HOUR",
                         "LEAD_TRUSTED_ACCOUNT_ID"):
            self.assertIn(f"{variable}:", self.text, variable)

    def test_the_function_url_is_iam_authenticated(self) -> None:
        self.assertIn("Type: AWS::Lambda::Url", self.text)
        self.assertIn("AuthType: AWS_IAM", self.text)
        self.assertIn("FunctionUrlAuthType: AWS_IAM", self.text)
        self.assertNotIn("AuthType: NONE", self.text)
        self.assertNotIn("FunctionUrlAuthType: NONE", self.text)
        # Once for the URL permission, once per generated Lead role.
        self.assertGreaterEqual(self.text.count("Action: lambda:InvokeFunctionUrl"), 2)
        permission = self.text.split("LeadBrokerFunctionUrlPermission:", 1)[1]
        self.assertIn("Action: lambda:InvokeFunctionUrl", permission)
        self.assertIn("FunctionUrlAuthType: AWS_IAM", permission)
        # No source restriction, which would deny every caller instead of the
        # ones the broker's own allow-list rejects.
        self.assertNotIn("SourceAccount", permission)
        self.assertNotIn("SourceArn", permission)

    def test_the_function_is_node_20_with_local_code(self) -> None:
        self.assertIn("Runtime: nodejs20.x", self.text)
        self.assertIn("Handler: index.handler", self.text)
        self.assertIn("Code: github_lead_broker/", self.text)
        # No inline code and no named bucket: `aws cloudformation package` fills it.
        self.assertNotIn("ZipFile", self.text)
        self.assertNotIn("S3Bucket", self.text)

    def test_per_lead_roles_are_generated_from_a_parameter(self) -> None:
        self.assertIn("Transform: AWS::LanguageExtensions", self.text)
        self.assertIn("Fn::ForEach::LeadRoles:", self.text)
        self.assertIn("Fn::ForEach::LeadRoleOutputs:", self.text)
        self.assertIn("- !Ref LeadRoleNames", self.text)
        self.assertIn("Type: AWS::IAM::InstanceProfile", self.text)
        self.assertIn("Type: CommaDelimitedList", self.text)

    def test_a_lead_role_may_only_invoke_this_function_url(self) -> None:
        policy = self.text.split("Fn::ForEach::LeadRoles:", 1)[1].split("\nOutputs:", 1)[0]
        self.assertIn("Action: lambda:InvokeFunctionUrl", policy)
        self.assertIn("lambda:FunctionUrlAuthType: AWS_IAM", policy)
        self.assertIn("Resource: !GetAtt LeadBrokerFunction.Arn", policy)
        # A Lead host holds this role and nothing else: no secret, no bucket,
        # no second function.
        for wider in ("secretsmanager:", "s3:", "ssm:", "iam:", "kms:",
                      "lambda:*", "Resource: \"*\""):
            self.assertNotIn(wider, policy, wider)

    def test_the_broker_policy_can_append_to_the_audit_log_but_not_delete(self) -> None:
        role = self.text.split("BrokerExecutionRole:", 1)[1].split("LeadBrokerFunctionUrl:", 1)[0]
        self.assertIn("Action: s3:PutObject", role)
        # Write only: no listing, no rewriting, no removing.
        for wider in ("s3:ListBucket", "s3:DeleteObject", "s3:GetObject", "s3:*"):
            self.assertNotIn(wider, role, wider)
        self.assertIn("secretsmanager:GetSecretValue", role)
        self.assertIn("ssm:GetParameter", role)

    def test_the_hourly_cap_is_an_atomic_dynamodb_reservation(self) -> None:
        table = self.text.split("QuotaTable:", 1)[1].split("LogGroup:", 1)[0]
        self.assertIn("Type: AWS::DynamoDB::Table", table)
        self.assertIn("KeyType: HASH", table)
        self.assertIn("BillingMode: PAY_PER_REQUEST", table)
        self.assertIn("SSEEnabled: true", table)
        self.assertIn("AttributeName: ttl", table)
        self.assertIn("DeletionPolicy: Retain", table)

        role = self.text.split("BrokerExecutionRole:", 1)[1].split("LeadBrokerFunctionUrl:", 1)[0]
        self.assertIn("Action: dynamodb:UpdateItem", role)
        # The broker may spend the counter but never read, reset or replay it.
        for wider in ("dynamodb:GetItem", "dynamodb:Query", "dynamodb:Scan",
                      "dynamodb:PutItem", "dynamodb:DeleteItem", "dynamodb:*"):
            self.assertNotIn(wider, role, wider)

    def test_the_audit_bucket_is_append_only_and_retained(self) -> None:
        bucket = self.text.split("AuditBucket:", 1)[1].split("AuditBucketPolicy:", 1)[0]
        self.assertIn("DeletionPolicy: Retain", bucket)
        self.assertIn("Status: Enabled", bucket)
        self.assertIn("SSEAlgorithm: AES256", bucket)
        self.assertIn("BlockPublicAcls: true", bucket)
        self.assertIn("ObjectOwnership: BucketOwnerEnforced", bucket)

        policy = self.text.split("AuditBucketPolicy:", 1)[1].split("KillSwitchParameter:", 1)[0]
        self.assertIn("Sid: DenyEveryDelete", policy)
        self.assertIn("Principal: \"*\"", policy)
        self.assertIn("- s3:DeleteObject", policy)
        self.assertIn("- s3:DeleteObjectVersion", policy)
        self.assertIn("AppendOnly", policy)

    def test_the_kill_switch_is_created_closed(self) -> None:
        switch = self.text.split("KillSwitchParameter:", 1)[1].split("LogGroup:", 1)[0]
        self.assertIn("Type: AWS::SSM::Parameter", switch)
        self.assertIn('Value: "false"', switch)

    def test_arns_are_composed_never_spelled_out(self) -> None:
        self.assertIn("arn:${AWS::Partition}:iam::${AWS::AccountId}:role/", self.text)
        self.assertIn("arn:${AWS::Partition}:ssm:${AWS::Region}:${AWS::AccountId}:parameter", self.text)
        # A literal ARN with a real account would name the deploying account.
        self.assertNotIn("arn:aws:iam::", self.text)
        self.assertNotIn("arn:aws:lambda:", self.text)


class OverlayTests(unittest.TestCase):
    """The host-side wrapper must be valid and must refuse what it should."""

    def setUp(self) -> None:
        if shutil.which("bash") is None:
            self.skipTest("bash is required to run the overlay proof")
        self.script = str(OVERLAY)
        self.scratch = tempfile.TemporaryDirectory()
        self.addCleanup(self.scratch.cleanup)
        self.repo = Path(self.scratch.name)
        run(["git", "init", "-q", "."], cwd=str(self.repo))
        run(["git", "remote", "add", "origin",
             "git@github.com:example-org/example-repo.git"], cwd=str(self.repo))

    def overlay(self, *args, sha="a" * 40, url="https://abc.lambda-url.eu-west-1.on.aws/"):
        argv = [self.script, "--url", url, "--sha", sha, *args]
        return run(argv, cwd=str(self.repo))

    def test_script_parses(self) -> None:
        result = run(["bash", "-n", self.script])
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_help_exits_zero(self) -> None:
        result = run([self.script, "--help"])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("pr <merge|close|ready>", result.stdout)

    def test_each_verb_maps_to_its_operation(self) -> None:
        for verb, operation in (("merge", "approve_and_automerge"),
                                ("close", "close_pr"),
                                ("ready", "ready_pr")):
            with self.subTest(verb=verb):
                result = self.overlay("--dry-run", "pr", verb, "7")
                self.assertEqual(result.returncode, 0, result.stderr)
                payload = json.loads(result.stdout)
                self.assertEqual(payload["operation"], operation)
                self.assertEqual(payload["repo"], "example-org/example-repo")
                self.assertEqual(payload["pull_number"], 7)
                self.assertEqual(payload["expected_head_sha"], "a" * 40)

    def test_reason_is_carried_and_repo_can_be_overridden(self) -> None:
        result = self.overlay("--dry-run", "--repo", "other-org/other-repo",
                              "--reason", "RS1 passed", "pr", "close", "12")
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["repo"], "other-org/other-repo")
        self.assertEqual(payload["reason"], "RS1 passed")
        self.assertEqual(payload["operation"], "close_pr")

    def test_only_pr_verbs_are_served(self) -> None:
        for args in (("pr", "frobnicate", "1"), ("issue", "close", "1"),
                     ("pr", "merge"), ("pr", "merge", "1", "2")):
            with self.subTest(args=args):
                result = self.overlay(*args)
                self.assertEqual(result.returncode, 2, result.stdout)
                self.assertIn("usage:", result.stderr)

    def test_a_pull_number_must_be_a_positive_integer(self) -> None:
        for number in ("abc", "-1", "1.5", ""):
            with self.subTest(number=number):
                result = self.overlay("--dry-run", "pr", "merge", number)
                self.assertEqual(result.returncode, 2, result.stdout)

    def test_the_commit_pin_must_be_forty_lowercase_hex(self) -> None:
        for sha in ("a" * 39, "a" * 41, "A" * 40, "z" * 40, "a" * 39 + "-"):
            with self.subTest(sha=sha):
                result = self.overlay("--dry-run", "pr", "merge", "1", sha=sha)
                self.assertEqual(result.returncode, 2, result.stdout)
                self.assertIn("commit", result.stderr + result.stdout)

    def test_a_missing_commit_pin_is_refused_too(self) -> None:
        # With no --sha and no remote to read, the wrapper stops rather than
        # guessing which commit the Lead looked at.
        run(["git", "remote", "remove", "origin"], cwd=str(self.repo))
        result = self.overlay("--dry-run", "pr", "merge", "1", sha="")
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("--sha", result.stderr)

    def test_the_broker_url_must_be_present_and_https(self) -> None:
        for url in ("", "http://abc.lambda-url.eu-west-1.on.aws/",
                    "abc.lambda-url.eu-west-1.on.aws/"):
            with self.subTest(url=url):
                result = self.overlay("--dry-run", "pr", "merge", "1", url=url)
                self.assertEqual(result.returncode, 2, result.stdout)

    def test_an_unknown_option_is_refused(self) -> None:
        result = self.overlay("--dry-run", "--admin", "pr", "merge", "1")
        self.assertEqual(result.returncode, 2)
        self.assertIn("unknown option", result.stderr)

    def test_dry_run_sends_nothing(self) -> None:
        # With no credentials reachable and no network, a dry run still exits 0,
        # which is only possible if it never tried to sign or connect.
        result = self.overlay("--dry-run", "pr", "merge", "1")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("Authorization", result.stdout)


class PrivacyTests(unittest.TestCase):
    """Nothing deployable may name an organisation, an account or a secret."""

    def test_no_private_nouns(self) -> None:
        for path in DEPLOYABLE:
            text = path.read_text(encoding="utf-8")
            for noun in PRIVATE_NOUNS:
                with self.subTest(path=path.name, noun=noun):
                    self.assertNotIn(noun, text)

    def test_no_account_id(self) -> None:
        for path in DEPLOYABLE:
            with self.subTest(path=path.name):
                self.assertIsNone(ACCOUNT_ID.search(path.read_text(encoding="utf-8")),
                                  f"{path.name} contains a 12-digit account id")

    def test_no_credentials(self) -> None:
        for path in DEPLOYABLE:
            text = path.read_text(encoding="utf-8")
            with self.subTest(path=path.name):
                self.assertIsNone(TOKEN.search(text), f"{path.name} contains a token")
                self.assertIsNone(PEM_HEADER.search(text), f"{path.name} contains a key")

    def test_the_package_holds_exactly_the_documented_files(self) -> None:
        self.assertEqual(
            sorted(entry.name for entry in PACKAGE.iterdir()),
            ["README.md", "gh_lead_overlay.sh", "index.mjs", "template.yaml",
             "test_lead_broker.mjs"],
        )

    def test_every_repository_literal_is_a_placeholder(self) -> None:
        """Repository-shaped literals may only be examples, never a real one."""
        # `application/json` is a media type and `github-lead-broker/audit` the
        # default S3 key prefix; neither names a repository.
        allowed = {"example-org/example-repo", "example-org/other-repo",
                   "other-org/other-repo", "owner/name",
                   "application/json", "github-lead-broker/audit"}
        literal = re.compile(r"[\"']([A-Za-z0-9][A-Za-z0-9._-]*/[A-Za-z0-9][A-Za-z0-9._-]*)[\"']")
        for path in DEPLOYABLE:
            for found in sorted(set(literal.findall(path.read_text(encoding="utf-8")))):
                with self.subTest(path=path.name, literal=found):
                    self.assertIn(found, allowed, f"{path.name} names {found!r}")


if __name__ == "__main__":
    unittest.main()
