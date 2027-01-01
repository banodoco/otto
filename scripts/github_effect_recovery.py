#!/usr/bin/env python3
"""Build an offline DynamoDB transaction preview for one reconciled broker effect.

Input is operator-supplied JSON. Evidence references are assertions, not fetched or
verified here; independently reconcile them and fence all writers before use.
The output is a TransactWriteItems request, never submitted by this program.
"""

import argparse
import hashlib
import json
import re
import sys


def compact(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def digest(value):
    return hashlib.sha256(compact(value).encode("utf-8")).hexdigest()


def fields(value, expected, name):
    if not isinstance(value, dict) or set(value) != set(expected):
        raise ValueError(f"{name} must contain exactly: {', '.join(expected)}")


def string(value, name):
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        raise ValueError(f"{name} must be a nonempty string without surrounding whitespace")
    return value


def branch(value, name):
    string(value, name)
    if (value in ("@", "HEAD") or value.startswith(("-", "refs/"))
            or ".." in value or "@{" in value or re.search(r"[\x00-\x20\x7f~^:?*\[\\]", value)
            or any(ch.isspace() or "\x1c" <= ch <= "\x1f" for ch in value)
            or value.endswith(".") or any(not part or part.startswith(".") or part.endswith(".lock") for part in value.split("/"))):
        raise ValueError(f"invalid {name} branch")
    return value


def sha(value, name):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value):
        raise ValueError(f"{name} must be a lowercase SHA-256 digest")
    return value


def S(value):
    return {"S": value}


def build_preview(data):
    comment = isinstance(data, dict) and data.get("action") == "post_board_comment"
    extra = ("issue_number", "board_body_sha256") if comment else ()
    fields(data, ("table", "capability", "repository_id", "action", "head", "base", "commit",
                  "pull_number", "input_digest", "expected_state", "attempt", "writer_revision", "writer_record",
                  "outcome", "operator", "evidence", *extra), "input")
    table = string(data["table"], "table")
    if not re.fullmatch(r"[A-Za-z0-9_.-]{3,255}", table):
        raise ValueError("table must be a DynamoDB table name")
    cap = data["capability"]
    if cap not in ("author", "merge"):
        raise ValueError("invalid capability")
    repo = data["repository_id"]
    if type(repo) is not int or repo <= 0 or repo > 9007199254740991:
        raise ValueError("repository_id must be a positive safe integer")
    action = data["action"]
    if action not in ({"push", "open-pull-request"} if cap == "author" else {"request-merge", "merge", "post_board_comment"}):
        raise ValueError("invalid capability/action")
    head = branch(data["head"], "head")
    base = branch(data["base"], "base")
    if head == base:
        raise ValueError("head and base must differ")
    commit = data["commit"]
    if not isinstance(commit, str) or not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("commit must be a lowercase 40-character SHA")
    number = data["pull_number"]
    if action in ("merge", "request-merge"):
        if type(number) is not int or number <= 0 or number > 9007199254740991:
            raise ValueError("pull_number must be a positive safe integer")
    elif number is not None:
        raise ValueError("pull_number must be null for this action")
    state = data["expected_state"]
    if state not in ("reserved", "applying", "unknown"):
        raise ValueError("expected_state must be unresolved")
    if data["outcome"] not in ("applied", "not-applied"):
        raise ValueError("outcome must be conclusively reconciled")
    attempt = data["attempt"]
    if type(attempt) is not int or not 1 <= attempt <= 9007199254740991:
        raise ValueError("attempt must identify one exact reservation")
    input_digest = sha(data["input_digest"], "input_digest")
    revision = string(data["writer_revision"], "writer_revision")
    raw_record = string(data["writer_record"], "writer_record")
    try:
        record = json.loads(raw_record)
    except (ValueError, TypeError) as exc:
        raise ValueError("writer_record must be the exact JSON string stored in DynamoDB") from exc
    if not isinstance(record, dict) or record.get("enabled") is not False or record.get("repository_id") != repo or type(record.get("repository_id")) is not int:
        raise ValueError("writer_record must disable this exact repository writer")
    operator = string(data["operator"], "operator")
    evidence = data["evidence"]
    fields(evidence, ("github", "audit"), "evidence")
    refs = []
    for name in ("github", "audit"):
        item = evidence[name]
        fields(item, ("bucket", "key", "version_id", "sha256"), f"evidence.{name}")
        for part in ("bucket", "key", "version_id"):
            string(item[part], f"evidence.{name}.{part}")
        if item["version_id"] == "null":
            raise ValueError("evidence must use an immutable S3 version ID")
        sha(item["sha256"], f"evidence.{name}.sha256")
        refs.append((item["bucket"], item["key"], item["version_id"]))
    if refs[0] == refs[1]:
        raise ValueError("GitHub and audit evidence must be independent references")

    issue, body_digest = None, None
    if comment:
        issue = data["issue_number"]
        if type(issue) is not int or issue <= 0 or issue > 9007199254740991:
            raise ValueError("issue_number must be a positive safe integer")
        body_digest = sha(data["board_body_sha256"], "board_body_sha256")
    identity = [cap, repo, action, head, None if action == "push" else base, commit, number, issue, body_digest]
    effect = f"v1/{cap}/effects/{digest(identity)}"
    lock = f"v1/{cap}/effects/ref/{digest([repo, head])}"
    writer = f"v1/{cap}/control/writer/{digest([repo])}"
    # Only the operator can record a release outside the broker's write grants.
    recovery = f"v1/{cap}/recovery/{digest(identity)}/{attempt}"
    terminal = "released" if data["outcome"] == "not-applied" else "reconciled"
    details = compact({"schema": 1, "effect": effect, "attempt": attempt, "input_digest": input_digest,
                       "previous_state": state, "outcome": data["outcome"], "operator": operator,
                       "writer_revision": revision, "evidence": evidence})
    key = lambda pk: {"pk": S(pk)}
    return {"TransactItems": [
        {"ConditionCheck": {"TableName": table, "Key": key(writer),
                            "ConditionExpression": "revision = :revision AND #record = :record",
                            "ExpressionAttributeNames": {"#record": "record"},
                            "ExpressionAttributeValues": {":revision": S(revision), ":record": S(raw_record)}}},
        {"Update": {"TableName": table, "Key": key(effect),
                    "UpdateExpression": "SET #state = :terminal, #recovery = :recovery",
                    "ConditionExpression": "digest = :digest AND #attempt = :attempt AND #state = :expected AND attribute_not_exists(#recovery) AND attribute_not_exists(#result)",
                    "ExpressionAttributeNames": {"#state": "state", "#result": "result",
                                                 "#attempt": "attempt", "#recovery": "recovery"},
                    "ExpressionAttributeValues": {":terminal": S(terminal), ":recovery": S(recovery),
                                                  ":attempt": {"N": str(attempt)},
                                                  ":digest": S(input_digest), ":expected": S(state)}}},
        {"Update": {"TableName": table, "Key": key(lock), "UpdateExpression": "REMOVE held_by, held_attempt",
                    "ConditionExpression": "held_by = :effect AND held_attempt = :attempt",
                    "ExpressionAttributeValues": {":effect": S(effect), ":attempt": {"N": str(attempt)}}}},
        {"Put": {"TableName": table, "Item": {"pk": S(recovery), "record": S(details),
                                            "digest": S(input_digest), "outcome": S(data["outcome"])},
                 "ConditionExpression": "attribute_not_exists(pk)"}},
    ]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", help="operator-prepared JSON input file")
    args = parser.parse_args()
    try:
        with open(args.input, encoding="utf-8") as source:
            data = json.load(source)
        print(json.dumps(build_preview(data), indent=2, ensure_ascii=False))
    except (OSError, ValueError, TypeError) as exc:
        print(f"recovery preview refused: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
