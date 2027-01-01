#!/usr/bin/env python3
"""Verify the exact pin diff and run a trusted workflow command with one scoped token."""
from __future__ import annotations

import argparse
import base64
from datetime import datetime
import http.client
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
import tempfile
import time
import tomllib
from urllib.parse import quote

SHA = re.compile(r"[0-9a-f]{40}")
DIGEST = re.compile(r"[0-9a-f]{64}")
NUMBER = re.compile(r"[1-9][0-9]*")
BOT = re.compile(r"([a-z0-9-]+)\[bot\]")
REPO = re.compile(r"[a-zA-Z0-9_.-]+/[a-zA-Z0-9_.-]+")
APP_TOKEN = re.compile(r"ghs_[a-zA-Z0-9_]{20,}")
BUILT_IN = "github-actions[bot]"
PERMISSIONS = {
    "publish": {"metadata": "read", "contents": "write", "pull_requests": "write"},
    "dispatch": {"metadata": "read", "contents": "read", "actions": "write"},
    "report": {"metadata": "read", "pull_requests": "write"},
    "cleanup": {"metadata": "read", "contents": "write"},
}
REGULAR_MODES = {b"100644", b"100755"}


class Refused(Exception):
    """The workflow lacks verified authority for this operation."""


def require(condition, message):
    if not condition:
        raise Refused(message)


def positive(value):
    return type(value) is int and value > 0


def numeric(value):
    require(NUMBER.fullmatch(value), "App mode needs pinned positive numeric identities")
    return int(value)


def app_config(env):
    login = BOT.fullmatch(env.get("BOT_LOGIN", ""))
    require(login and login[0] != BUILT_IN, "App mode needs a dedicated bot login")
    repo = env.get("GITHUB_REPOSITORY", "")
    require(REPO.fullmatch(repo), "App mode needs the exact caller repository")
    app = numeric(env.get("PIN_AUTHOR_APP_ID", ""))
    require(app == numeric(env.get("PIN_EXPECTED_APP_ID", "")), "Author App ID differs from reviewed configuration")
    selection = json.loads(env.get("PIN_EXPECTED_REPOSITORY_IDS", "[]"))
    repo_id = numeric(env.get("PIN_REPOSITORY_ID", ""))
    require(isinstance(selection, list) and all(positive(item) for item in selection)
            and len(selection) == len(set(selection)) and repo_id in selection,
            "App mode needs exact reviewed selected repository IDs")
    owner = numeric(env.get("PIN_EXPECTED_APP_OWNER_ID", ""))
    account = numeric(env.get("PIN_REPOSITORY_OWNER_ID", ""))
    require(owner == account, "The private Author App and caller repository must share a reviewed owner")
    return {
        "app": app, "slug": login[1], "login": login[0], "repo": repo, "repo_id": repo_id,
        "app_owner": owner,
        "bot": numeric(env.get("PIN_EXPECTED_BOT_ID", "")),
        "installation": numeric(env.get("PIN_EXPECTED_INSTALLATION_ID", "")),
        "account": account,
        "selection": set(selection),
    }


def validate_mode(mode, env):
    if mode == "built-in":
        require(not env.get("PIN_AUTHOR_APP_ID") and not env.get("PIN_AUTHOR_KEY")
                and env.get("BOT_LOGIN") == BUILT_IN,
                "Built-in mode requires github-actions[bot] and no Author credentials")
        return None
    require(mode == "app" and env.get("PIN_AUTHOR_KEY", "").strip(),
            "Choose identity_mode built-in or app and supply the App key in App mode")
    return app_config(env)


def github_api(token, path, method="GET", body=None):
    connection = http.client.HTTPSConnection("api.github.com", timeout=15)
    try:
        connection.request(method, path, body=None if body is None else json.dumps(body), headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "otto-pin-publication",
            "X-GitHub-Api-Version": "2022-11-28",
        })
        result = connection.getresponse()
        require(result.status in (200, 201, 204), f"GitHub refused {method} {path.split('?')[0]} ({result.status})")
        return None if result.status == 204 else json.loads(result.read())
    finally:
        connection.close()


def app_jwt(key, app, now):
    def b64(data):
        return base64.urlsafe_b64encode(data).rstrip(b"=")
    claims = {"iat": int(now) - 30, "exp": int(now) + 540, "iss": str(app)}
    message = b64(b'{"alg":"RS256","typ":"JWT"}') + b"." + b64(json.dumps(claims).encode())
    with tempfile.TemporaryDirectory(prefix="otto-pin-author-") as directory:
        signing_key = Path(directory) / "key.pem"
        signing_key.write_text(key, encoding="utf-8")
        signed = subprocess.run(["openssl", "dgst", "-sha256", "-sign", str(signing_key)],
                                input=message, capture_output=True, check=False)
    require(signed.returncode == 0, "Could not sign an App JWT with the provided key")
    return (message + b"." + b64(signed.stdout)).decode("ascii")


def all_pages(call, token, endpoint, key=None):
    items = []
    total = None
    for page in range(1, 31):
        result = call(token, f"{endpoint}?per_page=100&page={page}")
        if key:
            count = result.get("total_count")
            require(type(count) is int and count >= 0 and (total is None or total == count),
                    "GitHub did not supply a stable repository count")
            total = count
        batch = result.get(key) if key else result
        require(isinstance(batch, list) and len(batch) <= 100, "GitHub supplied an invalid inventory page")
        items.extend(batch)
        if key:
            if len(items) == total:
                return items
            require(len(batch) == 100 and len(items) < total, "GitHub supplied an incomplete repository inventory")
        elif len(batch) < 100:
            return items
    raise Refused("GitHub inventory exceeded the verified page limit")


def grant_token(grant):
    token = grant.get("token")
    return token if isinstance(token, str) and APP_TOKEN.fullmatch(token) else None


def verify_grant(grant, token, permissions, now):
    expiry = datetime.fromisoformat(grant.get("expires_at", "").replace("Z", "+00:00"))
    require(token and grant.get("repository_selection") == "selected"
            and grant.get("permissions") == permissions and expiry.tzinfo is not None
            and 60 <= expiry.timestamp() - now <= 65 * 60,
            "GitHub did not return the exact permissions, selection and expiry requested")


def verify_app(config, call, jwt):
    profile = call(jwt, "/app")
    require(profile.get("id") == config["app"] and profile.get("slug") == config["slug"]
            and profile.get("owner", {}).get("id") == config["app_owner"] and profile.get("public") is False,
            "The authenticated private App differs from the reviewed identity")
    installs = all_pages(call, jwt, "/app/installations")
    require(len(installs) == 1, "The App must have only the reviewed installation")
    install = installs[0]
    require(install.get("id") == config["installation"] and install.get("app_id") == config["app"]
            and install.get("account", {}).get("id") == config["account"]
            and install.get("repository_selection") == "selected"
            and "suspended_at" in install and install["suspended_at"] is None,
            "The App installation, account, selection or suspension state has drifted")


def valid_repo(repo, config):
    return (repo.get("id") == config["repo_id"] and repo.get("owner", {}).get("id") == config["account"]
            and repo.get("full_name") == config["repo"])


def verify_membership(config, call, jwt, mint_at, clock):
    read_only = {"metadata": "read"}
    grant = call(jwt, mint_at, "POST", {"permissions": read_only})
    token = grant_token(grant)
    try:
        verify_grant(grant, token, read_only, clock())
        members = all_pages(call, token, "/installation/repositories", "repositories")
        ids = [repo.get("id") for repo in members]
        require(len(ids) == len(config["selection"]) and all(positive(item) for item in ids)
                and set(ids) == config["selection"]
                and all(repo.get("owner", {}).get("id") == config["account"] for repo in members)
                and any(valid_repo(repo, config) for repo in members),
                "The App installation's selected repositories differ from reviewed membership")
    finally:
        if token:
            call(token, "/installation/token", "DELETE")


def run_verified(mode, purpose, command, env, *, call=github_api, clock=time.time,
                 sign=app_jwt, run=subprocess.run):
    config = validate_mode(mode, env)
    child_env = dict(env)
    key = child_env.pop("PIN_AUTHOR_KEY", "")
    built_in = child_env.pop("GH_TOKEN", "")
    # gh must use the exact credential supplied here, including when a later
    # workflow attempt runs on a runner with another credential in its config.
    for name in ("GITHUB_TOKEN", "GH_ENTERPRISE_TOKEN", "GITHUB_ENTERPRISE_TOKEN", "GH_HOST"):
        child_env.pop(name, None)
    if mode == "built-in":
        require(built_in, "GitHub Actions did not supply its built-in token")
        return run(command, env={**child_env, "GH_TOKEN": built_in}, check=False).returncode

    jwt = sign(key, config["app"], clock())
    mint_at = f"/app/installations/{config['installation']}/access_tokens"
    verify_app(config, call, jwt)
    verify_membership(config, call, jwt, mint_at, clock)
    permissions = PERMISSIONS[purpose]
    grant = call(jwt, mint_at, "POST", {"permissions": permissions, "repository_ids": [config["repo_id"]]})
    token = grant_token(grant)
    try:
        verify_grant(grant, token, permissions, clock())
        repositories = grant.get("repositories")
        require(isinstance(repositories, list) and len(repositories) == 1 and valid_repo(repositories[0], config),
                "GitHub did not grant access to exactly the caller repository")
        scoped = all_pages(call, token, "/installation/repositories", "repositories")
        require(len(scoped) == 1 and valid_repo(scoped[0], config), "The write token exposes an unexpected repository")
        require(valid_repo(call(token, f"/repos/{config['repo']}"), config),
                "The write token could not verify the caller repository")
        bot = call(token, f"/users/{quote(config['login'], safe='')}")
        require(bot.get("id") == config["bot"] and bot.get("type") == "Bot" and bot.get("login") == config["login"],
                "The App bot differs from the reviewed identity")
        # Detect installation, membership and grant expiry drift during minting.
        verify_app(config, call, jwt)
        verify_membership(config, call, jwt, mint_at, clock)
        verify_grant(grant, token, permissions, clock())
        print(f"::add-mask::{token}", flush=True)
        return run(command, env={**child_env, "GH_TOKEN": token}, check=False).returncode
    finally:
        if token:
            call(token, "/installation/token", "DELETE")


def safe_path(raw, *, root=False):
    require(isinstance(raw, str) and raw and not re.search(r"[\\\x00-\x1f\x7f]", raw),
            "Use exact Git repository-relative paths for pin scope")
    path = PurePosixPath(raw)
    require(not path.is_absolute() and ".." not in path.parts and (root or raw == path.as_posix())
            and (root or bool(path.parts))
            and not any(part.lower() in {".git", ".github", ".gitmodules"} for part in path.parts),
            "Use exact Git repository-relative paths outside GitHub configuration and submodules")
    return path


def scope(root, generated):
    root_path = safe_path(root, root=True)
    declaration = (root_path / "otto.toml").as_posix()
    hold = (root_path / ".otto/pin-hold").as_posix()
    files = json.loads(generated)
    require(isinstance(files, list), "generated_paths must be a JSON array")
    paths = {safe_path(path).as_posix() for path in files}
    require(len(paths) == len(files) and declaration not in paths and hold not in paths,
            "generated_paths must contain distinct generated output paths")
    return declaration, hold, paths


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), "--literal-pathspecs", *args],
                          capture_output=True, check=True).stdout


def read_blob(repo, revision, path):
    listing = git(repo, "ls-tree" if revision else "ls-files",
                  *(("--full-tree", revision) if revision else ("--stage",)), "-z", "--", path)
    if not listing:
        return None
    header, _, name = listing[:-1].partition(b"\t")
    mode = header.split()[0]
    require(name == path.encode() and mode in REGULAR_MODES, f"{path} must be a regular Git file")
    return git(repo, "show", f"{revision or ''}:{path}")


def verify_paths(repo, base, head, declaration, hold, generated):
    delta = git(repo, "diff", "--raw", "--no-abbrev", "--no-renames", "--no-ext-diff", "-z",
                *(("--cached", base) if head is None else (base, head)), "--")
    fields = delta.split(b"\0")
    require(fields.pop() == b"" and len(fields) % 2 == 0, "Could not read the complete pin diff")
    changed = set()
    for header, raw in zip(fields[::2], fields[1::2]):
        path = raw.decode("utf-8")
        require(path in {declaration, hold} or path in generated, f"Unapproved pin update path {path!r}")
        old_mode, new_mode, _, _, status = header[1:].split()
        valid = (
            (status == b"M" and old_mode == new_mode and new_mode in REGULAR_MODES)
            or (status == b"A" and new_mode == b"100644")
            or (status == b"D" and old_mode in REGULAR_MODES)
        )
        require(valid, f"Unapproved Git mode or change at pin update path {path!r}")
        changed.add(path)
    require(declaration in changed or hold in changed, "The pin update must change the declaration or hold")


def verify_hold(old, new, request, target, actor):
    if SHA.fullmatch(request):
        require(new is not None and new != old, "An explicit pin needs its matching hold update")
        parsed = tomllib.loads(new.decode("utf-8"))
        stamp = parsed.get("held_at")
        require(isinstance(stamp, str), "The explicit pin hold needs its timestamp")
        stamp = datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ").strftime("%Y-%m-%dT%H:%M:%SZ")
        reason = f"commit={target} requested" + (f" by {actor}" if actor else "")
        expected = f'commit = "{target}"\nreason = {json.dumps(reason)}\nheld_at = "{stamp}"\n'.encode()
        require(new == expected, "The explicit pin hold differs from the requested change")
    else:
        require(new is None and (request == "latest" or old is None),
                "Only an explicit pin may add a hold, and only latest may remove a hold")


def verify_diff(repo, base, head, root, generated, request, actor, plan, *, verify_target=None):
    # Reuse the canonical TOML writer from this same reviewed source checkout.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
    from bump_workspace_pin import edit_declaration, parse_declaration

    request = request.strip().lower()
    require(request in ("", "latest") or SHA.fullmatch(request), "Invalid requested pin")
    require(SHA.fullmatch(base) and plan.get("base_sha") == base, "The exact pin diff base could not be established")
    if head is not None:
        require(SHA.fullmatch(head) and git(repo, "rev-list", "--parents", "-n1", head).decode().split() == [head, base],
                "The published head must be exactly one commit on the planned base")
    else:
        require(git(repo, "rev-parse", "HEAD").decode().strip() == base, "The staged pin diff uses the wrong base")
    declaration, hold, generated = scope(root, generated)
    verify_paths(repo, base, head, declaration, hold, generated)
    old = read_blob(repo, base, declaration)
    new = read_blob(repo, head, declaration)
    require(old is not None and new is not None, "Both pin trees must contain the declaration")
    # The authoring checkout reads TOML in text mode, which can normalize CRLF
    # for a legitimate declaration move.
    source = old.decode("utf-8").replace("\r\n", "\n")
    previous, _ = parse_declaration(source)
    candidate, _ = parse_declaration(new.decode("utf-8"))
    old_pin, new_pin = previous.get("otto", {}), candidate.get("otto", {})
    current, target = old_pin.get("commit", ""), new_pin.get("commit", "")
    require(isinstance(current, str) and isinstance(target, str) and SHA.fullmatch(current) and SHA.fullmatch(target)
            and current == plan.get("current") and target == plan.get("target")
            and "tag" not in old_pin and (not SHA.fullmatch(request) or request == target),
            "The declaration does not match the approved pin request")
    edits = {("otto", "commit"): target}
    if "organisation" in previous:
        organisation = candidate.get("organisation", {})
        version, digest = organisation.get("version"), organisation.get("sha256")
        require(isinstance(version, str) and version and isinstance(digest, str) and DIGEST.fullmatch(digest),
                "The new organisation pin is malformed")
        edits.update({("organisation", "version"): version, ("organisation", "sha256"): digest})
    require(new == edit_declaration(source, edits).encode(), "The declaration contains changes outside the approved pin fields")
    verify_hold(read_blob(repo, base, hold), read_blob(repo, head, hold), request, target, actor)
    if verify_target:
        verify_target(current, target, request)


def upstream_target(current, target, request):
    from bump_workspace_pin import GitHub, OTTO_REPO, REQUIRED_CHECKS, check_runs, check_state

    github = GitHub(os.environ.get("GH_TOKEN"))
    endpoint = f"/repos/{OTTO_REPO}/compare"
    ancestry = github.get(f"{endpoint}/{target}...main")
    require(ancestry.get("status") in {"ahead", "identical"}
            and ancestry.get("merge_base_commit", {}).get("sha") == target,
            "The target is not an exact commit on Otto main")
    if not SHA.fullmatch(request) and current != target:
        advance = github.get(f"{endpoint}/{current}...{target}")
        require(advance.get("status") == "ahead" and advance.get("merge_base_commit", {}).get("sha") == current,
                "An automatic pin update must advance the existing pin")
        runs = [run for run in check_runs(github, OTTO_REPO, target)
                if (run.get("app") or {}).get("slug") == "github-actions" and run.get("head_sha") == target]
        require(check_state(runs, REQUIRED_CHECKS)[0] == "success", "The automatic target lacks Otto's required checks")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("validate-mode")
    run = commands.add_parser("run")
    run.add_argument("purpose", choices=PERMISSIONS)
    run.add_argument("command", nargs=argparse.REMAINDER)
    diff = commands.add_parser("verify-diff")
    for option in ("repo", "base", "root", "generated", "request", "actor", "plan"):
        diff.add_argument(f"--{option}", required=True)
    diff.add_argument("--head")
    diff.add_argument("--check-upstream", action="store_true")
    args = parser.parse_args(argv)
    try:
        mode = os.environ.get("PIN_IDENTITY_MODE", "")
        if args.action == "validate-mode":
            validate_mode(mode, os.environ)
        elif args.action == "run":
            command = args.command[1:] if args.command[:1] == ["--"] else args.command
            require(command, "A trusted GitHub command is required")
            return run_verified(mode, args.purpose, command, os.environ)
        else:
            plan = json.loads(Path(args.plan).read_bytes())
            verify_diff(args.repo, args.base, args.head, args.root, args.generated, args.request, args.actor,
                        plan, verify_target=upstream_target if args.check_upstream else None)
    except Refused as exc:
        print(f"::error::{exc}", file=sys.stderr)
        return 1
    except (ValueError, KeyError, TypeError, AttributeError, OSError, subprocess.SubprocessError,
            http.client.HTTPException):
        print("::error::Could not verify the pin publication, Git tree or GitHub identity evidence", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
