"""Submit GitHub custody operations to an IAM signed broker.

The host supplies repository/job identity through its trusted environment. No
GitHub token is accepted or returned; AWS credentials are used only for SigV4.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import urllib.error
import urllib.request
from typing import Any

from .. import exits


MAX_BUNDLE = 2 * 1024 * 1024
MAX_BODY = 3 * 1024 * 1024
MAX_RESPONSE = 1024 * 1024
AUTHOR_URL = "OTTO_AUTHOR_BROKER_URL"
MERGE_URL = "OTTO_MERGE_BROKER_URL"
_ACTIONS = {"push", "open-pull-request", "request-merge", "merge", "post_board_comment"}


class CustodyError(ValueError):
    pass


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise urllib.error.HTTPError(req.full_url, code, "broker redirect refused", headers, fp)


def _positive(value: Any, label: str) -> int:
    if type(value) is not int or value < 1:
        raise CustodyError(f"{label} must be a positive integer")
    return value


def _text(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        raise CustodyError(f"{label} is required")
    return value


def _repo(value: Any) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", value):
        raise CustodyError("repository must use owner/name form")
    return value


def _url(value: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(
            r"https://[a-z0-9-]+\.lambda-url\.[a-z0-9-]+\.on\.aws/?", value):
        raise CustodyError("broker URL must be an HTTPS AWS Lambda Function URL without ports or extra paths")
    return value


def _run_git(root: Path, *args: str, limit: int | None = None) -> bytes:
    try:
        result = subprocess.run(["git", "-C", str(root), *args], check=True,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    except (OSError, subprocess.CalledProcessError) as exc:
        raise CustodyError("local Git verification or bundle creation failed") from exc
    if limit is not None and len(result.stdout) > limit:
        raise CustodyError("Git bundle exceeds the 2 MiB limit")
    return result.stdout


def create_bundle(repo_root: Path, base_commit: str, commit: str) -> str:
    """Return a bounded bundle after verifying both immutable commit tips."""
    if not re.fullmatch(r"[0-9a-f]{40}", base_commit) or not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise CustodyError("base_commit and commit must be full 40-character hexadecimal commit IDs")
    root = Path(repo_root).resolve()
    verified = _run_git(root, "rev-parse", "--verify", "HEAD^{commit}").decode().strip()
    if verified != commit:
        raise CustodyError("local HEAD does not match the requested commit")
    try:
        subprocess.run(["git", "-C", str(root), "merge-base", "--is-ancestor", base_commit, commit],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.CalledProcessError) as exc:
        raise CustodyError("base commit is not an ancestor of the requested commit") from exc
    bundle = _run_git(root, "bundle", "create", "--version=2", "-", "HEAD", f"^{base_commit}", limit=MAX_BUNDLE)
    if not bundle.startswith(b"# v"):
        raise CustodyError("Git did not produce a valid bundle")
    return base64.b64encode(bundle).decode("ascii")


def build_request(action: str, *, repository: str, base: str, head: str, commit: str,
                  lane: str, job: str, generation: int, draft: bool | None = None,
                  title: str | None = None, body: str | None = None,
                  pull_number: int | None = None, issue_number: int | None = None,
                  bundle: str | None = None) -> dict:
    if action not in _ACTIONS:
        raise CustodyError("unsupported custody action")
    request = {"schema": 1, "action": action, "repository": _repo(repository),
               "base": _text(base, "base"), "head": _text(head, "head"),
               "commit": _text(commit, "commit"), "lane": _text(lane, "lane"),
               "job": _text(job, "job"), "generation": _positive(generation, "generation")}
    if not re.fullmatch(r"[0-9a-f]{40}", request["commit"]):
        raise CustodyError("commit must be a full 40-character hexadecimal commit ID")
    if action == "push":
        if not isinstance(bundle, str) or not bundle:
            raise CustodyError("push requires a Git bundle")
        try:
            decoded = base64.b64decode(bundle, validate=True)
        except (ValueError, TypeError) as exc:
            raise CustodyError("push bundle must be base64") from exc
        if len(decoded) > MAX_BUNDLE:
            raise CustodyError("push bundle exceeds the 2 MiB limit")
        request["bundle"] = bundle
    elif action == "post_board_comment":
        if not isinstance(body, str) or not body.strip() or len(body.encode("utf-16-le")) > 2 * 65536:
            raise CustodyError("post_board_comment requires the exact authorized comment body")
        request.update(issue_number=_positive(issue_number, "issue_number"), body=body)
    elif action == "open-pull-request":
        if type(draft) is not bool:
            raise CustodyError("open-pull-request requires an explicit draft boolean")
        if not isinstance(title, str) or not title.strip():
            raise CustodyError("open-pull-request requires a title")
        request.update(draft=draft, title=title, body=body if body is not None else "")
        if not isinstance(request["body"], str):
            raise CustodyError("pull request body must be text")
    else:
        request["pull_number"] = _positive(pull_number, "pull_number")
    return request


def _credentials():
    try:
        from botocore.session import Session
    except ImportError as exc:
        raise CustodyError("botocore is required on the trusted host for AWS SigV4") from exc
    session = Session()
    credentials = session.get_credentials()
    if credentials is None:
        raise CustodyError("trusted host AWS credentials are unavailable")
    return credentials.get_frozen_credentials(), session.get_config_variable("region") or os.getenv("AWS_REGION")


def _safe_result(status: int, payload: Any) -> dict:
    if not isinstance(payload, dict) or type(payload.get("schema")) is not int or payload["schema"] != 1:
        raise CustodyError(f"broker returned an invalid response (HTTP {status})")
    if payload.get("ok") is False:
        allowed = {"schema", "ok", "error", "message", "effect_id"}
        if set(payload) - allowed or not isinstance(payload.get("error"), str) or not isinstance(payload.get("message"), str):
            raise CustodyError("broker refusal response failed validation")
        if "effect_id" in payload and (not isinstance(payload["effect_id"], str)
                                       or not re.fullmatch(r"[a-f0-9]{64}", payload["effect_id"])):
            raise CustodyError("invalid effect identifier")
        return payload
    state = payload.get("state")
    fields = {"published": "commit", "opened": "pull_number", "merged": "merge_commit",
              "commented": "comment_id"}
    required = {"schema", "ok", "state", "effect_id", "receipt"}
    if (status not in (200, 202) or payload.get("ok") is not True
            or not isinstance(state, str) or state not in (*fields, "pending")
            or not isinstance(payload.get("effect_id"), str) or not payload["effect_id"]
            or set(payload) != (required if state == "pending" else required | {"github"})):
        raise CustodyError("broker success response failed validation")
    if state == "pending":
        if payload["receipt"] is not None:
            raise CustodyError("unexpected pending receipt")
        return {**payload, "message": "Merge is pending. No merge has occurred."}
    if not isinstance(payload["receipt"], str) or not payload["receipt"]:
        raise CustodyError("Check the broker audit record for this operation. The receipt is missing.")
    github = payload["github"]
    key = fields[state]
    if not isinstance(github, dict) or set(github) != {key}:
        raise CustodyError("broker GitHub summary contains unsupported fields")
    if state in ("opened", "commented"):
        _positive(github[key], key)
    elif not isinstance(github[key], str) or not re.fullmatch(r"[a-f0-9]{40}", github[key]):
        raise CustodyError("expected an exact commit in the GitHub summary")
    return payload


def invoke(url: str, request: dict, *, opener=None, credentials=None, region=None) -> dict:
    url = _url(url)
    payload = json.dumps(request, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    if len(payload) > MAX_BODY:
        raise CustodyError("broker JSON request exceeds the configured size limit")
    if credentials is None:
        credentials, detected_region = _credentials()
        region = region or detected_region
    region = region or os.getenv("AWS_DEFAULT_REGION")
    if not region:
        raise CustodyError("AWS region is unavailable on the trusted host")
    try:
        from botocore.auth import SigV4Auth
        from botocore.awsrequest import AWSRequest
    except ImportError as exc:
        raise CustodyError("botocore is required on the trusted host for AWS SigV4") from exc
    signed = AWSRequest(method="POST", url=url, data=payload,
                        headers={"content-type": "application/json",
                                 "x-amz-content-sha256": hashlib.sha256(payload).hexdigest()})
    SigV4Auth(credentials, "lambda", region).add_auth(signed)
    request_obj = urllib.request.Request(url, data=payload, method="POST", headers=dict(signed.headers.items()))
    opener = opener or urllib.request.build_opener(_NoRedirect())
    try:
        response = opener.open(request_obj, timeout=100)
        status = response.status
        raw = response.read(MAX_RESPONSE + 1)
        response.close()
    except urllib.error.HTTPError as exc:
        status = exc.code
        raw = exc.read(MAX_RESPONSE + 1)
        exc.close()
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise CustodyError("broker request failed before a verified response; reconcile before retrying") from exc
    if len(raw) > MAX_RESPONSE:
        raise CustodyError("broker response exceeds the 1 MiB limit")
    try:
        parsed = json.loads(raw)
    except (ValueError, UnicodeDecodeError) as exc:
        raise CustodyError(f"broker returned invalid JSON (HTTP {status})") from exc
    result = _safe_result(status, parsed)
    if result["ok"]:
        expected = {"push": "published", "open-pull-request": "opened",
                    "request-merge": "pending", "merge": "merged", "post_board_comment": "commented"}
        if (result["state"] != expected[request["action"]]
                or (request["action"] == "push" and result["github"]["commit"] != request["commit"])):
            raise CustodyError("Broker response does not match the requested operation. Reconcile before retrying.")
    return result


def trusted_request(action: str, *, env=None, repo_root: Path | None = None,
                    draft=None, title=None, body=None, pull_number=None, issue_number=None) -> tuple[str, dict]:
    env = os.environ if env is None else env
    url_key = AUTHOR_URL if action in ("push", "open-pull-request") else MERGE_URL
    url = _text(env.get(url_key), url_key)
    repository = _repo(env.get("OTTO_REPOSITORY"))
    base = _text(env.get("OTTO_BASE"), "OTTO_BASE")
    head = _text(env.get("OTTO_HEAD"), "OTTO_HEAD")
    commit = _text(env.get("OTTO_COMMIT"), "OTTO_COMMIT")
    lane, job = _text(env.get("OTTO_LANE"), "OTTO_LANE"), _text(env.get("OTTO_JOB"), "OTTO_JOB")
    try:
        generation = int(env.get("OTTO_GENERATION", ""))
    except (TypeError, ValueError) as exc:
        raise CustodyError("OTTO_GENERATION must be a positive integer") from exc
    bundle = None
    if action == "push":
        try:
            base_commit = env["OTTO_BASE_COMMIT"]
        except KeyError as exc:
            raise CustodyError("OTTO_BASE_COMMIT is required for push") from exc
        bundle = create_bundle(repo_root or Path.cwd(), base_commit, commit)
    return url, build_request(action, repository=repository, base=base, head=head, commit=commit,
                              lane=lane, job=job, generation=generation, draft=draft, title=title,
                              body=body, pull_number=pull_number, issue_number=issue_number, bundle=bundle)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=sorted(_ACTIONS))
    parser.add_argument("--draft", action="store_true", help="open a draft pull request (default)")
    parser.add_argument("--ready", action="store_true", help="open a non-draft pull request")
    parser.add_argument("--title")
    parser.add_argument("--body", default="")
    parser.add_argument("--pull-number", type=int)
    parser.add_argument("--issue-number", type=int)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    args = parser.parse_args(argv)
    try:
        if args.draft and args.ready:
            raise CustodyError("choose only one of --draft and --ready")
        url, request = trusted_request(args.action, env=os.environ, repo_root=args.root,
                                       draft=(not args.ready) if args.action == "open-pull-request" else None,
                                       title=args.title, body=args.body, pull_number=args.pull_number,
                                       issue_number=args.issue_number)
        result = invoke(url, request)
    except CustodyError as exc:
        print(json.dumps({"schema": 1, "ok": False, "error": "refused", "message": str(exc)}))
        return exits.USAGE
    print(json.dumps(result, sort_keys=True))
    return exits.OK if result.get("ok") else exits.FAILURE


if __name__ == "__main__":
    exits.run(main)
