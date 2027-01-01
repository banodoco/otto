"""Render a disabled pair of broker functions for one AWS account.

No network, account credentials or deployments. Code and Git layer versions,
the two existing Secrets Manager ARNs, and the trusted control table and audit
bucket are operator inputs. Runtime roles cannot update the trusted rows.
"""
import argparse
import json
from pathlib import Path
import re


def exact(value, pattern, label):
    if not isinstance(value, str) or not re.fullmatch(pattern, value):
        raise ValueError(f"Expected a pinned {label}")
    return value


def statement(actions, resource, condition=None, effect="Allow"):
    rule = {"Effect": effect, "Action": actions, "Resource": resource}
    if condition:
        rule["Condition"] = condition
    return rule


def policy(*statements):
    return {"Version": "2012-10-17", "Statement": list(statements)}


def workflow_trust(account, binding):
    """The job must separately check event eligibility before obtaining credentials."""
    issuer = "token.actions.githubusercontent.com"
    name = exact(binding["repository"], r"[\w.-]+/[\w.-]+", "owner/repository")
    ref = exact(binding["ref"], r"refs/heads/[\w./-]+", "protected ref")
    env = exact(binding["environment"], r"[\w.-]+", "environment")
    workflow = exact(binding["job_workflow_ref"],
                     r"[\w.-]+/[\w.-]+/\.github/workflows/otto-pin-merge\.yml@[a-f0-9]{40}",
                     "reusable workflow SHA")
    claims = {"aud": "sts.amazonaws.com", "sub": f"repo:{name}:environment:{env}",
              "repository_id": exact(str(binding["repository_id"]), r"[1-9]\d*", "repository ID"),
              "repository_owner_id": exact(str(binding["repository_owner_id"]), r"[1-9]\d*", "owner ID"),
              "ref": ref, "environment": env, "job_workflow_ref": workflow}
    return policy({"Effect": "Allow", "Action": "sts:AssumeRoleWithWebIdentity",
                   "Principal": {"Federated": f"arn:aws:iam::{account}:oidc-provider/{issuer}"},
                   "Condition": {"StringEquals": {f"{issuer}:{k}": v for k, v in claims.items()}}})


def runtime_policy(cap, secret, table, bucket, log_group):
    prefix = f"v1/{cap}/"

    def rows(*suffixes):
        return {"ForAllValues:StringLike": {"dynamodb:LeadingKeys": [prefix + s + "/*" for s in suffixes]},
                "Null": {"dynamodb:LeadingKeys": "false"}}

    return policy(
        statement(["logs:CreateLogStream", "logs:PutLogEvents"], {"Fn::GetAtt": [log_group, "Arn"]}),
        statement("secretsmanager:GetSecretValue", secret),
        {"Effect": "Deny", "Action": "secretsmanager:GetSecretValue", "NotResource": secret},
        statement(["dynamodb:GetItem", "dynamodb:ConditionCheckItem"], table, rows("control", "effects", "recovery")),
        statement("dynamodb:PutItem", table, rows("effects", "attempts")),
        statement("dynamodb:UpdateItem", table, rows("effects", "quota")),
        # A release for a reconciled non-write must come from the operator.
        statement(["dynamodb:PutItem", "dynamodb:UpdateItem", "dynamodb:DeleteItem",
                   "dynamodb:BatchWriteItem", "dynamodb:PartiQLInsert", "dynamodb:PartiQLUpdate",
                   "dynamodb:PartiQLDelete"], table, {"ForAnyValue:StringLike":
                   {"dynamodb:LeadingKeys": ["v1/*/recovery/*", "v1/*/control/*"]}}, "Deny"),
        statement("s3:PutObject", f"arn:aws:s3:::{bucket}/{prefix}*",
                  {"StringEquals": {"s3:if-none-match": "*"}}),
        statement(["iam:*", "sts:AssumeRole*", "lambda:*", "kms:Sign",
                   "secretsmanager:PutSecretValue", "secretsmanager:UpdateSecret*",
                   "s3:DeleteObject*", "s3:PutBucketPolicy"], "*", effect="Deny"))


def function_name(config, cap):
    prefix = exact(config["function_prefix"], r"[A-Za-z0-9_-]{1,55}", "function prefix")
    return f"{prefix}-{cap}"


def invocation_guard(config):
    """Render an Organizations SCP for a *member* account. Never attach it here.

    Do not rely on the intended caller's identity policy to deny a direct
    invocation made through a different role with a broader grant.
    """
    render(config)  # Reject unvalidated ARN, role, region and account inputs.
    rules = []
    for cap in ("author", "merge"):
        arn = (f"arn:aws:lambda:{config['region']}:{config['account']}:function:"
               + function_name(config, cap))
        targets = [arn, arn + ":*"]
        rules.append(statement("lambda:InvokeFunction", targets,
                               {"BoolIfExists": {"lambda:InvokedViaFunctionUrl": "false"}}, "Deny"))
        callers = sorted(config[cap]["policy"]["callers"])
        rules.append(statement(["lambda:InvokeFunction", "lambda:InvokeFunctionUrl"], targets,
                               {"ArnNotEquals": {"aws:PrincipalArn": callers}}, "Deny"))
    return policy(*rules)


def render(config):
    account = exact(config["account"], r"\d{12}", "AWS account")
    region = exact(config["region"], r"[a-z]+-[a-z]+-\d+", "region")
    table = exact(config["table"], r"[\w.-]{3,255}", "control table")
    table_arn = f"arn:aws:dynamodb:{region}:{account}:table/{table}"
    bucket = exact(config["audit_bucket"], r"[a-z0-9.-]{3,63}", "audit bucket")
    code = config["code"]
    artifact = {key: exact(code[key], r"[a-zA-Z0-9._/+=-]+", key)
                for key in ("S3Bucket", "S3Key", "S3ObjectVersion")}
    if artifact["S3ObjectVersion"] == "null":
        raise ValueError("A versioned deployment artifact is required")
    layer = exact(config["git_layer"], rf"arn:aws:lambda:{region}:{account}:layer:[\w-]+:[1-9]\d*", "Git layer")
    resources, outputs = {}, {}
    secrets, app_ids, bots, installs = set(), set(), set(), set()
    role_principals = {}
    for cap in ("author", "merge"):
        binding = config[cap]
        secret = exact(binding["secret_arn"],
                       rf"arn:aws:secretsmanager:{region}:{account}:secret:[\w/+=.@-]+-[A-Za-z0-9]{{6}}",
                       "same-account App secret ARN")
        app = binding["policy"]["app"]
        for seen, values in ((secrets, [secret]), (app_ids, [app["id"]]),
                             (bots, [app["bot_id"]]), (installs, app["installation_ids"])):
            if not isinstance(values, list) or not values:
                raise ValueError("Expected at least one selected installation")
            for value in values:
                if seen is not secrets and (type(value) is not int or value < 1):
                    raise ValueError("App, bot and installation IDs must be positive integers")
                if value in seen:
                    raise ValueError("Author and Merge require distinct keys, Apps, bots and installations")
                seen.add(value)
        if len(app["installation_ids"]) != 1:
            raise ValueError("A private App must pin one installation for this domain")
        ids = app["repository_ids"]
        if (not isinstance(ids, list) or not ids or any(type(n) is not int or n < 1 for n in ids)
                or len(ids) != len(set(ids))):
            raise ValueError("Expected distinct selected repository IDs")
        if cap == "merge" and (app["owner_id"] != config["author"]["policy"]["app"]["owner_id"]
                               or set(ids) != set(config["author"]["policy"]["app"]["repository_ids"])):
            raise ValueError("Author and Merge must describe one account and selection")
        label = cap.title()
        role, function = label + "Runtime", label + "Function"
        log_group = label + "Logs"
        resources[log_group] = {"Type": "AWS::Logs::LogGroup", "DeletionPolicy": "Retain",
                                "UpdateReplacePolicy": "Retain", "Properties": {
                                    "LogGroupName": "/aws/lambda/" + function_name(config, cap)}}
        resources[role] = {"Type": "AWS::IAM::Role", "Properties": {
            "AssumeRolePolicyDocument": policy({"Effect": "Allow", "Action": "sts:AssumeRole",
                                                 "Principal": {"Service": "lambda.amazonaws.com"}}),
            "Policies": [{"PolicyName": "Custody", "PolicyDocument":
                          runtime_policy(cap, secret, table_arn, bucket, log_group)}]}}
        env = {"BROKER_V1_ENABLED": "false",
               "BROKER_V1_SECRET_VERSION": exact(binding["secret_version"], r"[a-zA-Z0-9-]{32,64}", "key version"), "BROKER_V1_WRITER": exact(config["writer"], r"[\w.-]+", "writer"),
               "BROKER_V1_POLICY_JSON": json.dumps(binding["policy"], separators=(",", ":")),
               "BROKER_V1_CONTROL_TABLE": table, "BROKER_V1_SECRET_ARN": secret,
               "BROKER_V1_AUDIT_BUCKET": bucket}
        if sum(len(k) + len(v) for k, v in env.items()) > 4096:
            raise ValueError("Policy exceeds the Lambda environment limit. Split the deployment.")
        props = {"FunctionName": function_name(config, cap), "Runtime": "nodejs22.x", "Role": {"Fn::GetAtt": [role, "Arn"]},
                 "Handler": cap + "_v1.handler", "Code": artifact, "Timeout": 90,
                 "MemorySize": 1024, "Environment": {"Variables": env}}
        if cap == "author":
            props["Layers"] = [layer]
        resources[function] = {"Type": "AWS::Lambda::Function", "Properties": props}
        resources[label + "Url"] = {"Type": "AWS::Lambda::Url", "Properties": {
            "AuthType": "AWS_IAM", "TargetFunctionArn": {"Fn::GetAtt": [function, "Arn"]}}}
        outputs[label + "Url"] = {"Value": {"Fn::GetAtt": [label + "Url", "FunctionUrl"]}}
        # Same-account identity policies suffice. No public Lambda resource grant.
        callers = binding["policy"]["callers"]
        if not callers:
            raise ValueError("Each capability needs at least one named caller")
        for i, (arn, caller) in enumerate(sorted(callers.items())):
            exact(arn, rf"arn:aws:iam::{account}:role/[\w+=,.@-]+", "same-account role ARN")
            name = arn.rsplit("/", 1)[1]
            principal = caller["principal"]
            if role_principals.setdefault(arn.casefold(), principal) != principal:
                raise ValueError("One IAM role cannot represent different principals")
            if not caller["repositories"]:
                raise ValueError("Caller needs a nonempty repository grant")
            for grant in caller["repositories"].values():
                if (grant["account_id"] != app["owner_id"] or grant["repository_id"] not in ids
                        or grant["installation_id"] != app["installation_ids"][0]):
                    raise ValueError("Caller grant differs from the private installation")
                if principal == "pin-merge" and grant.get("author_bot_id") != config["author"]["policy"]["app"]["bot_id"]:
                    raise ValueError("Pin merge must require the pinned publication bot")
                if cap == "merge":
                    checks = grant.get("required_checks")
                    if (not isinstance(checks, list) or not checks or any(
                            not isinstance(check, dict) or set(check) != {"kind", "name", "source_id"}
                            or check["kind"] not in ("check_run", "status")
                            or not isinstance(check["name"], str) or not check["name"].strip()
                            or check["name"].strip() != check["name"]
                            or type(check["source_id"]) is not int or not 1 <= check["source_id"] <= 9007199254740991
                            for check in checks)
                            or len({(c["kind"], c["name"], c["source_id"]) for c in checks}) != len(checks)):
                        raise ValueError("Merge requires distinct, source-bound required checks")
            # Only the independent merge job has a federated broker identity.
            if principal not in ({"lead", "chairman", "worker"} if cap == "author"
                                 else {"lead", "chairman", "pin-merge"}):
                raise ValueError("Caller does not hold this capability")
            function_arn = {"Fn::GetAtt": [function, "Arn"]}
            via = "lambda:InvokedViaFunctionUrl"
            invoke = policy(
                statement("lambda:InvokeFunctionUrl", function_arn,
                          {"StringEquals": {"lambda:FunctionUrlAuthType": "AWS_IAM"}}),
                statement("lambda:InvokeFunction", function_arn, {"Bool": {via: "true"}}),
                statement("lambda:InvokeFunction", function_arn, {"BoolIfExists": {via: "false"}}, "Deny"),
                statement(["iam:PassRole", "lambda:UpdateFunction*", "lambda:AddPermission",
                           "lambda:RemovePermission", "lambda:CreateFunctionUrlConfig",
                           "lambda:DeleteFunctionUrlConfig", "sts:AssumeRole*",
                           "secretsmanager:GetSecretValue", "kms:Sign"], "*", effect="Deny"))
            item = {"PolicyName": "Invoke" + label, "PolicyDocument": invoke}
            if principal == "pin-merge":
                workflow = config.get("workflows", {}).get(arn)
                if not isinstance(workflow, dict):
                    raise ValueError("No matching pin merge workflow binding")
                if (set(caller["repositories"]) != {workflow["repository"]}
                        or caller["repositories"][workflow["repository"]]["repository_id"] != workflow["repository_id"]
                        or caller["repositories"][workflow["repository"]]["account_id"] != workflow["repository_owner_id"]):
                    raise ValueError("Workflow identity does not match the repository grant")
                resources[f"{label}Caller{i}"] = {"Type": "AWS::IAM::Role", "Properties": {
                    "RoleName": name, "AssumeRolePolicyDocument": workflow_trust(account, workflow),
                    "Policies": [item]}}
            else:
                # The host authority owns these roles. Never modify production
                # instance profiles as a side effect of rendering a broker.
                resources[f"{label}Caller{i}"] = {"Type": "AWS::IAM::ManagedPolicy",
                                                    "Properties": {"PolicyDocument": invoke}}
                outputs[f"{label}Caller{i}Policy"] = {"Value": {"Ref": f"{label}Caller{i}"},
                                                      "Description": f"Review before binding to {arn}"}
    if set(config.get("workflows", {})) != {arn for arn, caller in config["merge"]["policy"]["callers"].items()
                                           if caller["principal"] == "pin-merge"}:
        raise ValueError("Only pin merge roles can have a workflow binding")
    return {"AWSTemplateFormatVersion": "2010-09-09", "Resources": resources, "Outputs": outputs}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", type=Path)
    parser.add_argument("--guard", action="store_true", help="render the member-account invocation SCP")
    args = parser.parse_args()
    try:
        config = json.loads(args.config.read_text())
        print(json.dumps(invocation_guard(config) if args.guard else render(config), indent=2))
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.error(str(error))
