#!/usr/bin/env bash
#
# gh_lead_overlay.sh -- the three `gh pr` verbs a Lead host is allowed to run,
# without ever holding a GitHub token.
#
# On a Lead box, `gh` is either absent or read-only: the repository's merge
# gates are enforced by GitHub Rulesets and CODEOWNERS, and the only actor
# allowed to approve, close or ready a pull request is the dedicated Lead
# GitHub App living in Secrets Manager on the broker side. This script speaks
# to that broker instead of to GitHub:
#
#   gh_lead_overlay.sh pr merge <number>   -> approve_and_automerge
#   gh_lead_overlay.sh pr close <number>   -> close_pr
#   gh_lead_overlay.sh pr ready <number>   -> ready_pr
#
# Every call is SigV4-signed with the host's own instance-profile credentials
# and POSTed to the broker's IAM-authenticated Function URL, so the broker
# learns the caller's role ARN from AWS rather than from anything this script
# says. The pull request is pinned by commit id: `expected_head_sha` is read
# from --sha, then $OTTO_LEAD_HEAD_SHA, then `gh pr view`, then
# `git ls-remote <remote> refs/pull/<n>/head` -- the last two need no write
# access and the ls-remote form needs no credential at all.
#
# The URL is validated against the Lambda Function URL shape before anything is
# signed, Python runs in isolated mode (`-I`, so nothing in the working
# directory can be imported), and no HTTP redirect is ever followed -- a
# redirect would hand this host's SigV4 Authorization header to another host.
#
# Configuration (from the environment or the flags):
#   OTTO_LEAD_BROKER_URL  the broker Function URL          (or --url)
#   OTTO_LEAD_REPO        owner/name                       (or --repo)
#   OTTO_LEAD_HEAD_SHA    commit id to pin                 (or --sha)
#   AWS_REGION / AWS_DEFAULT_REGION   defaults to the region in the URL
#   AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY, AWS_SESSION_TOKEN
#                         optional; otherwise the instance role is used
#
# Exit codes: 0 the broker reported success; 1 the broker refused or the
# request failed; 2 this script was used incorrectly.

set -euo pipefail

PROG="${0##*/}"

die_usage() {
    printf '%s: %s\n\n' "$PROG" "$1" >&2
    usage >&2
    exit 2
}

usage() {
    cat <<'USAGE'
usage: gh_lead_overlay.sh [options] pr <merge|close|ready> <pull-number>

options:
  --url URL        broker Function URL            (default $OTTO_LEAD_BROKER_URL)
  --repo OWNER/NAME  repository                  (default $OTTO_LEAD_REPO)
  --sha SHA        commit id to pin              (default $OTTO_LEAD_HEAD_SHA)
  --reason TEXT    note recorded with the call
  --dry-run        print the request that would be sent and stop
  -h, --help       this message

`pr merge` approves at the pinned commit and queues auto-merge; `pr close`
closes the pinned pull request; `pr ready` marks the pinned draft ready for
review. --squash, --merge and --rebase are accepted and ignored: the merge
method is fixed by the broker stack, not by the caller.
USAGE
}

url="${OTTO_LEAD_BROKER_URL:-}"
repo="${OTTO_LEAD_REPO:-}"
sha="${OTTO_LEAD_HEAD_SHA:-}"
reason=""
dry_run="${OTTO_LEAD_DRY_RUN:-0}"

positional=()
while [ "$#" -gt 0 ]; do
    case "$1" in
        --url) [ "$#" -ge 2 ] || die_usage "--url needs a value"; url="$2"; shift 2 ;;
        --repo) [ "$#" -ge 2 ] || die_usage "--repo needs a value"; repo="$2"; shift 2 ;;
        --sha|--expected-head-sha) [ "$#" -ge 2 ] || die_usage "$1 needs a value"; sha="$2"; shift 2 ;;
        --reason) [ "$#" -ge 2 ] || die_usage "--reason needs a value"; reason="$2"; shift 2 ;;
        -h|--help) usage; exit 0 ;;
        --dry-run) dry_run=1; shift ;;
        --squash|--merge|--rebase)
            printf '%s: note: the merge method is fixed by the broker stack, not by this flag\n' "$PROG" >&2
            shift
            ;;
        --) shift; while [ "$#" -gt 0 ]; do positional+=("$1"); shift; done ;;
        -*) die_usage "unknown option $1" ;;
        *) positional+=("$1"); shift ;;
    esac
done

[ "${#positional[@]}" -eq 3 ] || die_usage "expected 'pr <verb> <number>'"
[ "${positional[0]}" = "pr" ] || die_usage "only 'pr' subcommands are served, got '${positional[0]}'"

verb="${positional[1]}"
case "$verb" in
    merge) operation="approve_and_automerge" ;;
    close) operation="close_pr" ;;
    ready) operation="ready_pr" ;;
    *) die_usage "unknown pull request verb '$verb'" ;;
esac

number="${positional[2]}"
case "$number" in
    ''|*[!0-9]*) die_usage "pull number must be digits, got '$number'" ;;
esac
[ "$number" -ge 1 ] || die_usage "pull number must be positive"

[ -n "$url" ] || die_usage "no broker URL: set OTTO_LEAD_BROKER_URL or pass --url"
# Only a Lambda Function URL is ever a broker. Pinning the shape keeps a
# mistyped or hostile OTTO_LEAD_BROKER_URL from being signed and sent
# somewhere else with the host's own credentials attached.
broker_url_pattern='^https://[a-z0-9-]+\.lambda-url\.[a-z0-9-]+\.on\.aws(/|$)'
if [[ ! "$url" =~ $broker_url_pattern ]]; then
    die_usage "broker URL must look like https://<id>.lambda-url.<region>.on.aws[/], got '${url}'"
fi

if [ -z "$repo" ]; then
    origin="$(git config --get remote.origin.url 2>/dev/null || true)"
    case "$origin" in
        git@*:*) repo="${origin#*:}" ;;
        *://*) repo="${origin#*://}"; repo="${repo#*/}" ;;
        "") ;;
        *) repo="$origin" ;;
    esac
    repo="${repo%.git}"
fi
case "$repo" in
    */*) ;;
    *) die_usage "cannot tell which repository this is: pass --repo owner/name" ;;
esac

if [ -z "$sha" ]; then
    if command -v gh >/dev/null 2>&1; then
        sha="$(gh pr view "$number" --repo "$repo" --json headRefOid -q .headRefOid 2>/dev/null || true)"
    fi
fi
if [ -z "$sha" ]; then
    origin="$(git config --get remote.origin.url 2>/dev/null || true)"
    if [ -n "$origin" ]; then
        # refs/pull/<n>/head is readable without any credential on a public
        # repository, which is what keeps this path token-free.
        sha="$(git ls-remote "$origin" "refs/pull/${number}/head" 2>/dev/null | cut -f1 || true)"
    fi
fi
if [ -z "$sha" ]; then
    printf '%s: cannot read the pull request head commit; pass --sha <40-hex>\n' "$PROG" >&2
    exit 2
fi
case "$sha" in
    *[!0-9a-f]*|'') printf '%s: commit id must be 40 lowercase hex characters, got %s\n' "$PROG" "$sha" >&2; exit 2 ;;
esac
[ "${#sha}" -eq 40 ] || { printf '%s: commit id must be 40 hex characters\n' "$PROG" >&2; exit 2; }

command -v python3 >/dev/null 2>&1 || {
    printf '%s: python3 is required to sign the request\n' "$PROG" >&2
    exit 2
}

OTTO_OPERATION="$operation" \
OTTO_REPO="$repo" \
OTTO_NUMBER="$number" \
OTTO_SHA="$sha" \
OTTO_REASON="$reason" \
OTTO_URL="$url" \
OTTO_DRY_RUN="$dry_run" \
python3 -I - <<'PY'
"""Sign one broker request with SigV4 and print the broker's answer.

Standard library only: the AWS CLI's `s3`/`lambda` commands cannot be pointed
at a Function URL, and boto3 is not guaranteed on a host image, so the
signature is computed here.
"""

import hashlib
import hmac
import json
import os
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone


class RefuseRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect would send the SigV4 Authorization header to another host."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise urllib.error.URLError(
            f"the broker answered with a redirect to {newurl}; refusing to follow it"
        )


# Every request this script makes goes through one opener that never follows a
# redirect, so credentials can only ever reach the URL that was validated.
OPENER = urllib.request.build_opener(RefuseRedirect)


def env(name, default=""):
    return os.environ.get(name, default)


def fail(message, code=2):
    print(f"gh_lead_overlay: {message}", file=sys.stderr)
    raise SystemExit(code)


def imds(path, token=None):
    request = urllib.request.Request(f"http://169.254.169.254{path}")
    if token:
        request.add_header("X-aws-ec2-metadata-token", token)
    with OPENER.open(request, timeout=2) as response:
        return response.read().decode("utf-8")


def instance_role_credentials():
    """IMDSv2 credentials for the host's own instance profile."""
    token_request = urllib.request.Request(
        "http://169.254.169.254/latest/api/token", method="PUT"
    )
    token_request.add_header("X-aws-ec2-metadata-token-ttl-seconds", "300")
    try:
        with OPENER.open(token_request, timeout=2) as response:
            token = response.read().decode("utf-8")
    except Exception as error:  # noqa: BLE001 - any failure means "no credentials here"
        fail(f"no credentials: set AWS_ACCESS_KEY_ID/AWS_SECRET_ACCESS_KEY or run on a host with an instance profile ({error})")
    name = imds("/latest/meta-data/iam/security-credentials/", token).strip().splitlines()[0]
    payload = json.loads(imds(f"/latest/meta-data/iam/security-credentials/{name}", token))
    return payload["AccessKeyId"], payload["SecretAccessKey"], payload.get("Token", "")


def region_for(url):
    explicit = env("AWS_REGION") or env("AWS_DEFAULT_REGION")
    if explicit:
        return explicit
    match = re.search(r"lambda-url\.([a-z0-9-]+)\.on\.aws", url)
    if match:
        return match.group(1)
    fail("cannot infer the region from the broker URL; set AWS_REGION")


def sign(key, message):
    return hmac.new(key, message.encode("utf-8"), hashlib.sha256).digest()


def main():
    url = env("OTTO_URL")
    payload = json.dumps(
        {
            "operation": env("OTTO_OPERATION"),
            "repo": env("OTTO_REPO"),
            "pull_number": int(env("OTTO_NUMBER")),
            "expected_head_sha": env("OTTO_SHA"),
            "reason": env("OTTO_REASON"),
        },
        separators=(",", ":"),
    ).encode("utf-8")

    if env("OTTO_DRY_RUN") == "1":
        # Everything the broker would be asked to do, and nothing else: no
        # credential is resolved and no request leaves the host.
        print(json.dumps(json.loads(payload), indent=2, sort_keys=True))
        return 0

    access_key = env("AWS_ACCESS_KEY_ID")
    secret_key = env("AWS_SECRET_ACCESS_KEY")
    session_token = env("AWS_SESSION_TOKEN") or env("AWS_SECURITY_TOKEN")
    if not access_key or not secret_key:
        access_key, secret_key, session_token = instance_role_credentials()

    region = region_for(url)
    host = url.split("://", 1)[1].rstrip("/")
    if "/" in host:
        host = host.split("/", 1)[0]

    now = datetime.now(timezone.utc)
    amz_date = now.strftime("%Y%m%dT%H%M%SZ")
    date_stamp = now.strftime("%Y%m%d")
    payload_hash = hashlib.sha256(payload).hexdigest()

    headers = {
        "host": host,
        "x-amz-content-sha256": payload_hash,
        "x-amz-date": amz_date,
    }
    if session_token:
        headers["x-amz-security-token"] = session_token

    signed_names = sorted(headers)
    canonical_headers = "".join(f"{name}:{headers[name].strip()}\n" for name in signed_names)
    canonical_request = "\n".join(
        [
            "POST",
            "/",
            "",
            canonical_headers,
            ";".join(signed_names),
            payload_hash,
        ]
    )

    scope = f"{date_stamp}/{region}/lambda/aws4_request"
    string_to_sign = "\n".join(
        [
            "AWS4-HMAC-SHA256",
            amz_date,
            scope,
            hashlib.sha256(canonical_request.encode("utf-8")).hexdigest(),
        ]
    )

    key = f"AWS4{secret_key}".encode("utf-8")
    signature = hmac.new(
        sign(sign(sign(sign(key, date_stamp), region), "lambda"), "aws4_request"),
        string_to_sign.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()

    authorization = (
        f"AWS4-HMAC-SHA256 Credential={access_key}/{scope}, "
        f"SignedHeaders={';'.join(signed_names)}, Signature={signature}"
    )

    request = urllib.request.Request(url, data=payload, method="POST")
    request.add_header("Authorization", authorization)
    request.add_header("content-type", "application/json")
    for name in signed_names:
        if name == "host":
            continue
        request.add_header(name, headers[name])

    try:
        with OPENER.open(request, timeout=30) as response:
            body = response.read().decode("utf-8")
            status = response.status
    except urllib.error.HTTPError as error:
        body = error.read().decode("utf-8", "replace")
        status = error.code
    except urllib.error.URLError as error:
        fail(f"cannot reach the broker at {url}: {error.reason}", 1)

    try:
        pretty = json.dumps(json.loads(body), indent=2, sort_keys=True)
    except ValueError:
        pretty = body
    print(pretty)

    if status >= 400:
        raise SystemExit(1)
    try:
        if not json.loads(body).get("ok", False):
            raise SystemExit(1)
    except ValueError:
        raise SystemExit(1)
    return 0


raise SystemExit(main())
PY
