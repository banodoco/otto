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
* ``gh_lead_overlay.sh`` is a valid script and translates the ``gh pr`` and
  ``gh issue comment`` verbs the way the broker expects: it refuses anything
  that is not ``pr merge|close|ready`` or ``issue comment`` on a positive
  number, and requires a commit pin for every pull request verb.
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
V1_SOURCES = ("author_v1.mjs", "aws_v1.mjs", "broker_v1.mjs", "custody_v1.mjs",
              "github_v1.mjs", "identity_stack.py", "merge_v1.mjs", "publish_v1.mjs")
DEPLOYABLE = (TEMPLATE, PACKAGE / "index.mjs", OVERLAY, PACKAGE / "README.md",
              *(PACKAGE / name for name in V1_SOURCES))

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


def uncommented(text):
    """Drop ``#`` comments, so a comment can neither create nor hide a reference."""
    return "\n".join(re.sub(r"(?:^|\s)#.*$", "", line) for line in text.splitlines())


def blocks(text, type_name):
    """Every resource block whose ``Type:`` is ``type_name``, keyed to its id."""
    lines = text.splitlines()
    found = []
    for index, line in enumerate(lines):
        if line.strip() != f"Type: {type_name}":
            continue
        type_indent = len(line) - len(line.lstrip())
        start = index
        for above in range(index - 1, -1, -1):
            candidate = lines[above]
            indent = len(candidate) - len(candidate.lstrip())
            if candidate.strip() and indent < type_indent and candidate.rstrip().endswith(":"):
                start = above
                break
        identifier = re.match(r"^(\s*)(-\s+)?\S", lines[start])
        id_indent = len(identifier.group(1)) + (2 if identifier.group(2) else 0)
        end = index + 1
        while end < len(lines):
            candidate = lines[end]
            if candidate.strip():
                indent = len(candidate) - len(candidate.lstrip())
                if indent <= id_indent:
                    break
            end += 1
        found.append("\n".join(lines[start:end]))
    return found


def action_statements(text, action):
    """Every policy statement whose ``Action:`` is exactly ``action``."""
    lines = text.splitlines()
    found = []
    for index, line in enumerate(lines):
        if not re.match(rf"^\s+(?:- )?Action: {re.escape(action)}\s*$", line):
            continue
        indent = len(line) - len(line.lstrip())
        end = index + 1
        while end < len(lines):
            candidate = lines[end]
            if candidate.strip():
                inner = len(candidate) - len(candidate.lstrip())
                if inner < indent or (inner <= indent and candidate.lstrip().startswith("- ")):
                    break
            end += 1
        found.append("\n".join(lines[index:end]))
    return found


def top_level_resources(text):
    """Map every logical id under ``Resources:`` to the text of its block."""
    lines = text.splitlines()
    start = next(i for i, line in enumerate(lines) if line == "Resources:")
    found = {}
    name = None
    body = []
    for line in lines[start + 1:]:
        match = re.match(r"^  (\S+):\s*$", line)
        if match:
            if name is not None:
                found[name] = "\n".join(body)
            name = match.group(1)
            body = []
        elif line and not line.startswith(" "):
            break
        else:
            body.append(line)
    if name is not None:
        found[name] = "\n".join(body)
    return found


def referenced_names(block):
    """Every name a block reads via ``!Ref``, ``!GetAtt``, ``!Sub`` or ``DependsOn``."""
    names = set()
    for pattern in (r"![Rr]ef[ \t]+\"?([^\s,;'\"\]}]+)",
                    r"![Gg]etAtt[ \t]+\"?([^\s,;'\"\]}]+)"):
        for raw in re.findall(pattern, block):
            names.add(raw.split(".")[0])
    for raw in re.findall(r"DependsOn:\s*\[?([^\n\]]+)", block):
        names.update(piece.strip().strip("\"'") for piece in raw.split(","))
    for raw in re.findall(r"\$\{([^}]+)\}", block):
        names.add(raw.split(".")[0])
    return {name for name in names if re.fullmatch(r"[A-Za-z][A-Za-z0-9]*", name)}


def run(argv, **kwargs):
    """Run ``argv`` with a clean environment and capture its text streams."""
    environment = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": os.environ.get("HOME", "/tmp"),
        "LC_ALL": "C",
    }
    return subprocess.run(argv, capture_output=True, text=True, env=environment,
                          **kwargs)


# TAP is the one reporter every supported Node prints the same way, so it is
# the only output this file can parse. The default moved from ``tap`` to
# ``spec`` at Node 22, and ``spec`` prints no summary of its own, so a run that
# left the choice to the runner parsed on one machine and found nothing on
# another. Naming the reporter also makes the runner wrap the handler's JSON
# log lines as ``#`` comments, which keeps the footer the only summary in the
# stream.
TAP_REPORTER = "--test-reporter=tap"
TAP_FOOTER = re.compile(r"^# (tests|pass|fail|skipped) (\d+)$", re.MULTILINE)


class NodeBrokerSuiteTests(unittest.TestCase):
    """The handler's own proof: run it, and require it to be clean."""

    @classmethod
    def setUpClass(cls) -> None:
        if shutil.which("node") is None:
            raise unittest.SkipTest("node is required to run the broker proof")
        # Run the node:test file directly. Nested runners can collapse the
        # entire suite into one file-level test and lose the case count.
        cls.result = run(["node", TAP_REPORTER, str(NODE_SUITE)],
                         cwd=str(ROOT))

    def counts(self) -> dict:
        """The TAP footer's counters, keyed by name; empty when it is missing."""
        return {key: int(value)
                for key, value in TAP_FOOTER.findall(self.result.stdout)}

    def test_suite_passes(self) -> None:
        self.assertEqual(self.result.returncode, 0,
                         f"node --test failed\n{self.result.stdout}\n{self.result.stderr}")

    def test_suite_reports_every_case(self) -> None:
        counts = self.counts()
        self.assertEqual(sorted(counts), ["fail", "pass", "skipped", "tests"],
                         f"no TAP footer in the run output\n{self.result.stdout}")
        self.assertEqual(counts["fail"], 0, self.result.stdout)
        self.assertGreaterEqual(counts["pass"], 30,
                                "the broker proof must run its whole matrix")
        self.assertEqual(counts["tests"], counts["pass"])

    def test_identity_brokers(self) -> None:
        for suite in ("test_broker_v1.mjs", "test_preflight_v1.mjs"):
            with self.subTest(suite=suite):
                result = run(["node", TAP_REPORTER, str(PACKAGE / suite)], cwd=str(ROOT))
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                counts = dict(TAP_FOOTER.findall(result.stdout))
                self.assertGreater(int(counts["pass"]), 0)
                self.assertEqual(counts["tests"], counts["pass"])
                self.assertEqual(counts["skipped"], "0")

    def test_suite_skips_nothing(self) -> None:
        self.assertEqual(self.counts().get("skipped"), 0, self.result.stdout)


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

    def test_the_operation_surface_is_the_five_broker_verbs(self) -> None:
        match = re.search(
            r"export const OPERATIONS = Object\.freeze\(\[(.*?)\]\);", self.source, re.S
        )
        self.assertIsNotNone(match, "OPERATIONS must be a frozen literal array")
        self.assertEqual(
            re.findall(r'"([a-z_]+)"', match.group(1)),
            ["approve_and_automerge", "close_pr", "ready_pr", "post_board_comment",
             "comment_pr"],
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
            "EnforceAppendOnlyAudit", "FunctionName", "LambdaLogRetentionDays",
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
        # Once in the Lead role policy, once in each generated URL permission.
        self.assertGreaterEqual(self.text.count("Action: lambda:InvokeFunctionUrl"), 2)

    def test_no_lambda_permission_names_a_wildcard_principal(self) -> None:
        permissions = blocks(uncommented(self.text), "AWS::Lambda::Permission")
        self.assertGreaterEqual(len(permissions), 1, "the Function URL needs a permission")
        for permission in permissions:
            self.assertIn("Action: lambda:InvokeFunctionUrl", permission)
            self.assertIn("FunctionUrlAuthType: AWS_IAM", permission)
            # A `*` principal would let any account invoke the URL; every one of
            # these is scoped to one named Lead role ARN instead.
            self.assertNotIn('Principal: "*"', permission)
            self.assertRegex(
                permission,
                r'Principal: !Sub "arn:\$\{AWS::Partition\}:iam::\$\{AWS::AccountId\}:role/',
            )

    def test_the_url_permission_is_generated_per_lead_role(self) -> None:
        loop = self.text.split("Fn::ForEach::LeadRoles:", 1)[1]
        self.assertIn("LeadBrokerFunctionUrlPermission${LeadName}:", loop)
        self.assertIn("Type: AWS::Lambda::Permission", loop)
        self.assertNotIn('Principal: "*"', loop)
        # No standalone wildcard permission is left outside the loop.
        outside = self.text.split("Fn::ForEach::LeadRoles:", 1)[0]
        self.assertNotIn("AWS::Lambda::Permission", outside)

    def test_the_url_permission_follows_its_role_and_the_function_url(self) -> None:
        """Without both orderings, CloudFormation races the permission."""
        permissions = blocks(uncommented(self.text), "AWS::Lambda::Permission")
        self.assertEqual(len(permissions), 2)
        for permission in permissions:
            self.assertIn("DependsOn: LeadBrokerFunctionUrl", permission)
            # `DependsOn` cannot name a loop's resource, so the role is ordered
            # by a reference, which CloudFormation honours in Metadata.
            self.assertRegex(permission.split("Properties:", 1)[0],
                             r'Metadata:\s+LeadRole:\s+Ref:\s+Fn::Sub: "LeadRole\$\{LeadName\}"')

    def test_no_loop_identifier_sits_where_it_is_not_substituted(self) -> None:
        """`DependsOn` and bare `!Ref` strings keep `${LeadName}` literally."""
        for line in uncommented(self.text).splitlines():
            if "DependsOn:" in line or "!Ref " in line:
                self.assertNotIn("${", line)

    def test_only_a_host_lead_role_gets_the_host_baseline(self) -> None:
        text = uncommented(self.text)
        leads, hosts = text.split("Fn::ForEach::LeadRoles:", 1)[1].split("Fn::ForEach::HostLeadRoles:", 1)
        hosts = hosts.split("\nOutputs:\n", 1)[0]
        for grant in ("ManagedPolicyArns", "Tags:"):
            self.assertNotIn(grant, leads)
            self.assertIn(grant, hosts)
        self.assertIn("- !Ref HostLeadRoleNames", hosts)
        self.assertIn("ManagedPolicyArns: !Ref HostManagedPolicyArns", hosts)
        # The broker grant itself must not drift between the two loops.
        def invoke_policy(loop):
            policy = loop.split("Policies:", 1)[1].split("LeadInstanceProfile", 1)[0]
            return [line for line in policy.splitlines() if line.strip()]
        self.assertEqual(invoke_policy(leads), invoke_policy(hosts))

    def test_every_plain_invoke_allow_is_conditioned_on_the_function_url(self) -> None:
        self.assertIn("Sid: InvokeBrokerFunction", self.text)
        # `lambda:InvokedViaFunctionUrl` is written by the service on the
        # Function URL path and cannot be set by a caller, so the Allow is what
        # keeps a bare InvokeFunction API call from reaching the broker.
        statements = [
            statement
            for statement in action_statements(uncommented(self.text), "lambda:InvokeFunction")
            if "Bool:" in statement
        ]
        self.assertGreaterEqual(len(statements), 1, "an InvokeFunction Allow is URL-conditioned")
        for statement in statements:
            self.assertIn("Resource: !GetAtt LeadBrokerFunction.Arn", statement)
            self.assertIn('lambda:InvokedViaFunctionUrl: "true"', statement)

    def test_a_direct_invoke_is_explicitly_denied(self) -> None:
        """Even a future broad Allow cannot enable a bare InvokeFunction."""
        self.assertIn("Sid: DenyDirectInvoke", self.text)
        self.assertIn("Effect: Deny", self.text)
        # `BoolIfExists` (not `Bool`) is the point: an absent key -- a bare
        # InvokeFunction API call -- reads as "false" and is denied.
        statements = [
            statement
            for statement in action_statements(uncommented(self.text), "lambda:InvokeFunction")
            if "BoolIfExists:" in statement
        ]
        self.assertGreaterEqual(
            len(statements), 1, "a direct InvokeFunction must be explicitly denied"
        )
        for statement in statements:
            self.assertIn("Action: lambda:InvokeFunction", statement)
            self.assertIn("Resource: !GetAtt LeadBrokerFunction.Arn", statement)
            self.assertIn('lambda:InvokedViaFunctionUrl: "false"', statement)

    def test_the_function_is_node_22_with_local_code(self) -> None:
        self.assertIn("Runtime: nodejs22.x", self.text)
        self.assertIn("Handler: index.handler", self.text)
        match = re.search(r"^\s*Code:\s*(\S+)\s*$", self.text, re.MULTILINE)
        self.assertIsNotNone(match)
        # `aws cloudformation package` resolves the path relative to this
        # template, so it must name this directory itself: `github_lead_broker/`
        # would look for a nested copy that does not exist.
        self.assertEqual((PACKAGE / match.group(1)).resolve(), PACKAGE.resolve())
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
        # Fn::ForEach interpolates its loop identifier with `${Identifier}`, not
        # `!Ref Identifier`; the latter would become a literal, unresolved ref.
        self.assertNotIn("!Ref LeadName", self.text)
        self.assertIn('RoleName: !Sub "${LeadName}"', self.text)
        self.assertIn('InstanceProfileName: !Sub "${LeadName}"', self.text)
        # Only alphanumerics: the name is pasted into a logical id in the loop.
        self.assertIn('AllowedPattern: "[A-Za-z0-9]+"', self.text)

    def test_every_output_description_is_a_plain_string(self) -> None:
        """CloudFormation rejects an intrinsic function in an Output Description."""
        outputs = self.text.split("\nOutputs:\n", 1)[1]
        for line in outputs.splitlines():
            if line.strip().startswith("Description:"):
                with self.subTest(line=line.strip()):
                    self.assertNotIn("!", line)
                    self.assertNotIn("Fn::", line)

    def test_a_lead_role_may_only_invoke_this_function_url(self) -> None:
        role = self.text.split("Fn::ForEach::LeadRoles:", 1)[1]
        role = role.split("LeadInstanceProfile${LeadName}:", 1)[0]
        actions = sorted(re.findall(r"^\s+(?:- )?Action:\s*(\S+)\s*$", role, re.MULTILINE))
        # The EC2 trust policy, the two invoke actions, and the explicit Deny
        # that refutes any direct InvokeFunction.
        self.assertEqual(actions, ["lambda:InvokeFunction", "lambda:InvokeFunction",
                                   "lambda:InvokeFunctionUrl", "sts:AssumeRole"])
        self.assertIn("lambda:FunctionUrlAuthType: AWS_IAM", role)
        self.assertIn("Resource: !GetAtt LeadBrokerFunction.Arn", role)
        self.assertIn('lambda:InvokedViaFunctionUrl: "true"', role)
        self.assertIn("Effect: Deny", role)
        self.assertIn('lambda:InvokedViaFunctionUrl: "false"', role)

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

    def test_the_log_group_name_does_not_reference_the_function(self) -> None:
        """A log group that read the function would close a CFN dependency circle."""
        groups = blocks(uncommented(self.text), "AWS::Logs::LogGroup")
        self.assertEqual(len(groups), 1)
        self.assertIn('LogGroupName: !Sub "/aws/lambda/${FunctionName}"', groups[0])
        self.assertNotIn("LeadBrokerFunction", groups[0])

    def test_the_resource_graph_has_no_cycle(self) -> None:
        resources = top_level_resources(uncommented(self.text))
        self.assertIn("LeadBrokerFunction", resources)
        self.assertGreaterEqual(len(resources), 8)
        edges = {
            name: {ref for ref in referenced_names(block) if ref in resources and ref != name}
            for name, block in resources.items()
        }
        # Depth-first search for a back edge. CloudFormation rejects a template
        # whose resources reference each other in a circle, so the graph the
        # deployment describes must be acyclic.
        WHITE, GREY, BLACK = 0, 1, 2
        colour = dict.fromkeys(resources, WHITE)
        cycle = None
        for root in resources:
            if colour[root] != WHITE:
                continue
            colour[root] = GREY
            stack = [(root, iter(sorted(edges[root])))]
            path = [root]
            while stack and cycle is None:
                node, children = stack[-1]
                advanced = False
                for child in children:
                    if colour[child] == GREY:
                        cycle = " -> ".join(path[path.index(child):] + [child])
                        break
                    if colour[child] == WHITE:
                        colour[child] = GREY
                        path.append(child)
                        stack.append((child, iter(sorted(edges[child]))))
                        advanced = True
                        break
                if not advanced and cycle is None:
                    colour[node] = BLACK
                    stack.pop()
                    path.pop()
            if cycle is not None:
                break
        self.assertIsNone(cycle, f"CloudFormation dependency cycle: {cycle}")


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
        self.assertIn("pr <merge|close|ready|comment>", result.stdout)

    def test_pr_comment_maps_to_comment_pr_without_a_commit_pin(self) -> None:
        result = self.overlay("--dry-run", "pr", "comment", "7", "--body", "superseded", sha="")
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["operation"], "comment_pr")
        self.assertEqual(payload["pull_number"], 7)
        self.assertEqual(payload["comment"], "superseded")
        self.assertNotIn("expected_head_sha", payload)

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

    def test_issue_comment_maps_to_post_board_comment(self) -> None:
        result = self.overlay("--dry-run", "--repo", "example-org/example-repo",
                              "issue", "comment", "174", "--body", "RS1 passed")
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["operation"], "post_board_comment")
        self.assertEqual(payload["repo"], "example-org/example-repo")
        self.assertEqual(payload["issue_number"], 174)
        self.assertEqual(payload["comment"], "RS1 passed")
        # A board comment carries no commit pin, because it cannot merge.
        self.assertNotIn("expected_head_sha", payload)
        self.assertNotIn("pull_number", payload)

    def test_issue_comment_reads_the_body_from_a_file(self) -> None:
        body = Path(self.scratch.name) / "comment.md"
        body.write_text("line one\nline two\n", encoding="utf-8")
        result = self.overlay("--dry-run", "--repo", "example-org/example-repo",
                              "issue", "comment", "174", "--body-file", str(body))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["comment"], "line one\nline two")

    def test_issue_comment_needs_a_body_and_a_positive_number(self) -> None:
        for args in (("issue", "comment", "174"),
                     ("issue", "comment", "0", "--body", "x"),
                     ("issue", "comment", "abc", "--body", "x"),
                     ("issue", "comment", "1.5", "--body", "x")):
            with self.subTest(args=args):
                result = self.overlay("--dry-run", "--repo", "example-org/example-repo", *args)
                self.assertEqual(result.returncode, 2, result.stdout)

    def test_a_board_comment_is_not_pinned_to_a_commit(self) -> None:
        # The commit resolution is skipped for a board comment, so an
        # unresolvable remote and an empty --sha cannot fail the call.
        run(["git", "remote", "remove", "origin"], cwd=str(self.repo))
        result = self.overlay("--dry-run", "--repo", "example-org/example-repo",
                              "issue", "comment", "174", "--body", "x", sha="")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_reason_is_carried_and_repo_can_be_overridden(self) -> None:
        result = self.overlay("--dry-run", "--repo", "other-org/other-repo",
                              "--reason", "RS1 passed", "pr", "close", "12")
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["repo"], "other-org/other-repo")
        self.assertEqual(payload["reason"], "RS1 passed")
        self.assertEqual(payload["operation"], "close_pr")

    def test_only_the_served_verbs_reach_the_broker(self) -> None:
        for args in (("pr", "frobnicate", "1"), ("issue", "close", "1"),
                     ("issue", "open", "1"), ("board", "comment", "1"),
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

    def test_the_broker_url_must_be_a_lambda_function_url(self) -> None:
        # A URL that is not a Lambda Function URL must never be signed: the
        # request would carry this host's own credentials.
        for url in ("https://evil.example.com/",
                    "https://abc.lambda-url.eu-west-1.on.aws.evil.example.com/",
                    "https://abc.lambda-url.eu-west-1.amazonaws.com/",
                    "https://abc.lambda-url.eu-west-1.on.aws /"):
            with self.subTest(url=url):
                result = self.overlay("--dry-run", "pr", "merge", "1", url=url)
                self.assertEqual(result.returncode, 2, result.stdout)
                self.assertIn("lambda-url", result.stderr)

    def test_a_lambda_function_url_is_accepted_with_or_without_a_slash(self) -> None:
        for url in ("https://abc.lambda-url.eu-west-1.on.aws/",
                    "https://abc.lambda-url.eu-west-1.on.aws"):
            with self.subTest(url=url):
                result = self.overlay("--dry-run", "pr", "merge", "1", url=url)
                self.assertEqual(result.returncode, 0, result.stderr)

    def test_python_runs_isolated_and_never_follows_a_redirect(self) -> None:
        text = OVERLAY.read_text(encoding="utf-8")
        # `-I` keeps the working directory off `sys.path`, so a file dropped
        # beside the checkout cannot be imported in place of a stdlib module.
        self.assertIn("python3 -I -", text)
        self.assertIn("urllib.request.HTTPRedirectHandler", text)
        self.assertIn("redirect_request", text)
        self.assertIn("OPENER = urllib.request.build_opener(", text)
        self.assertNotIn("urllib.request.urlopen(", text)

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

    def test_the_standard_gh_merge_flags_are_accepted(self) -> None:
        """The shim must stand in for `gh pr merge`, flags and all."""
        for flag in ("--auto", "--delete-branch", "-d", "--squash", "-s",
                     "--merge", "-m", "--rebase", "-r"):
            with self.subTest(flag=flag):
                result = self.overlay(flag, "--dry-run", "pr", "merge", "7")
                self.assertEqual(result.returncode, 0, result.stderr)
                payload = json.loads(result.stdout)
                self.assertEqual(payload["operation"], "approve_and_automerge")
                self.assertEqual(payload["pull_number"], 7)

    def test_repo_can_be_selected_with_the_gh_short_flag(self) -> None:
        result = self.overlay("--dry-run", "-R", "other-org/other-repo", "pr", "merge", "7")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["repo"], "other-org/other-repo")

    def test_the_sha_fallback_asks_github_not_the_local_remote(self) -> None:
        text = OVERLAY.read_text(encoding="utf-8")
        # The commit pin must come from GitHub over HTTPS, never from whatever
        # `origin` happens to point at (a fork, a mirror, an internal host).
        self.assertIn('"https://github.com/${repo}.git"', text)
        self.assertNotIn('git ls-remote "$origin"', text)

    def test_the_exit_codes_distinguish_terminal_from_retryable(self) -> None:
        text = OVERLAY.read_text(encoding="utf-8")
        # The mapping is what lets an agent decide whether to retry: 3 is a
        # terminal refusal, 4 a retryable transient error.
        self.assertIn("return 4 if retryable else 3", text)
        self.assertIn('retryable = parsed.get("retryable")', text)
        # A refusal carries a crisp one-line summary on stderr.
        self.assertIn("success_summary", text)
        self.assertIn("approved + auto-merge queued", text)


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
            sorted(entry.name for entry in PACKAGE.iterdir()
                   if not (entry.is_dir() and entry.name == "__pycache__")),
            sorted([path.name for path in DEPLOYABLE] + ["test_lead_broker.mjs", "test_broker_v1.mjs", "test_preflight_v1.mjs"]),
        )

    def test_every_repository_literal_is_a_placeholder(self) -> None:
        """Repository-shaped literals may only be examples, never a real one."""
        # `application/json` is a media type and `github-lead-broker/audit` the
        # default S3 key prefix; neither names a repository.
        allowed = {"example-org/example-repo", "example-org/other-repo",
                   "other-org/other-repo", "owner/name",
                   "application/json", "github-lead-broker/audit",
                   "owner/repository", "chore/otto-pin-bump"}
        literal = re.compile(r"[\"']([A-Za-z0-9][A-Za-z0-9._-]*/[A-Za-z0-9][A-Za-z0-9._-]*)[\"']")
        for path in DEPLOYABLE:
            for found in sorted(set(literal.findall(path.read_text(encoding="utf-8")))):
                with self.subTest(path=path.name, literal=found):
                    self.assertIn(found, allowed, f"{path.name} names {found!r}")


if __name__ == "__main__":
    unittest.main()
