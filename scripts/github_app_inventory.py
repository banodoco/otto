"""Read-only GitHub App and branch protection inventory for an owner/repository.

Requires GitHub CLI authentication with permission to read the organization
installations and repository settings. This tool never changes GitHub state.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote


KNOWN_APPS = (
    ("astrid-worker-c954b8f9", "KEEP — Author capability"),
    ("banodoco-otto-lead", "KEEP — Merge capability"),
    ("astrid-dev-automation", "KEEP — isolated local refresh exception"),
)


@dataclass(frozen=True)
class Observation:
    value: Any | None
    status: str


def gh_get(endpoint: str) -> Observation:
    """Fetch one GET endpoint, suppressing potentially sensitive CLI errors."""
    args = ["gh", "api", endpoint, "--method", "GET", "--header", "Accept: application/vnd.github+json"]
    if endpoint.endswith(("/installations", "/rulesets")):
        args.append("--paginate")
    result = subprocess.run(
        args,
        capture_output=True, text=True, check=False,
    )
    if result.returncode:
        # Only expose a coarse status. stderr may contain response/request details.
        match = re.search(r"\b(401|403|404|429|5\d\d)\b", result.stderr)
        code = match.group(1) if match else "unknown"
        return Observation(None, f"unavailable (HTTP {code})")
    try:
        # Older gh versions stream adjacent JSON documents for --paginate.
        pages, data = [], result.stdout.strip()
        decoder = json.JSONDecoder()
        while data:
            page, end = decoder.raw_decode(data)
            pages.append(page)
            data = data[end:].lstrip()
        if not pages:
            return Observation(None, "unavailable (empty response)")
        return Observation(pages[0] if len(pages) == 1 else pages, "available")
    except (ValueError, TypeError):
        return Observation(None, "unavailable (invalid JSON)")


def _items(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        if payload and any(isinstance(item, list) or
                           (isinstance(item, dict) and any(key in item for key in ("installations", "rulesets", "branches")))
                           for item in payload):
            flattened = []
            for item in payload:
                flattened.extend(_items(item))
            return flattened
        return [item for item in payload if isinstance(item, dict)]
    if isinstance(payload, dict):
        for key in ("installations", "rulesets", "branches"):
            if isinstance(payload.get(key), list):
                return [item for item in payload[key] if isinstance(item, dict)]
    return []


def _branch_summary(payload: Any) -> str:
    if not isinstance(payload, dict):
        return "unavailable"
    reviews = payload.get("required_pull_request_reviews") or {}
    checks = payload.get("required_status_checks") or {}
    check_names = checks.get("contexts", []) if isinstance(checks, dict) else []
    admins = payload.get("enforce_admins")
    if isinstance(admins, dict):
        admins = admins.get("enabled")
    return (f"protected={bool(payload)}; required_approvals={reviews.get('required_approving_review_count', 0) if isinstance(reviews, dict) else 0}; "
            f"dismiss_stale={bool(reviews.get('dismiss_stale_reviews', False)) if isinstance(reviews, dict) else False}; "
            f"checks={len(check_names) if isinstance(check_names, list) else 0}; enforce_admins={admins if admins is not None else 'unknown'}")


def inventory(owner: str, repository: str, *, get=gh_get) -> str:
    """Return a safe text inventory. Owner and repository are explicit inputs."""
    if not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?", owner):
        raise ValueError("owner must be a GitHub login")
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", repository) or repository in (".", ".."):
        raise ValueError("repository must be a repository name")
    repo_path = f"repos/{owner}/{repository}"
    org = get(f"orgs/{owner}/installations")
    repo = get(repo_path)
    rules = get(f"{repo_path}/rulesets")
    effective_rules = None
    if isinstance(repo.value, dict) and repo.value.get("default_branch"):
        branch_segment = quote(str(repo.value["default_branch"]), safe="")
        effective_rules = get(f"{repo_path}/rules/branches/{branch_segment}")
    lines = [f"GitHub.com read-only inventory: {owner}/{repository}",
             f"Organization installations: {org.status}"]
    installs = _items(org.value)
    if org.value is not None:
        if installs:
            for item in installs:
                app = item.get("app_slug") or "unknown app"
                account = item.get("account") or {}
                login = account.get("login", "unknown account") if isinstance(account, dict) else "unknown account"
                selection = item.get("repository_selection", "unknown scope")
                suspended = "suspended" if item.get("suspended_at") else "active"
                installation_id = item.get("id")
                manage = (f"https://github.com/organizations/{owner}/settings/installations/{installation_id}"
                          if isinstance(installation_id, int) else
                          f"https://github.com/organizations/{owner}/settings/installations")
                lines.append(f"  {app} | account={login} | scope={selection} | {suspended} | manage={manage}")
        else:
            lines.append("  No organization installations were returned by the readable endpoint.")
            lines.append("  Personal-account installations are outside this endpoint's visibility.")
    else:
        lines.append("  Installations are unknown; this does not establish that none exist.")
    lines.append(f"Repository metadata: {repo.status}")
    default_branch = "unknown"
    if isinstance(repo.value, dict):
        default_branch = repo.value.get("default_branch") or "unknown"
        lines.append(f"  visibility={repo.value.get('visibility', 'unknown')} | default_branch={default_branch}")
    lines.append(f"Rulesets: {rules.status}")
    if rules.value is not None:
        found = _items(rules.value)
        lines.append(f"  count={len(found)}")
        for item in found:
            lines.append(f"  {item.get('name', 'unnamed')} | enforcement={item.get('enforcement', 'unknown')} | target={item.get('target', 'unknown')}")
    lines.append(f"Effective rules for default branch: {effective_rules.status if effective_rules else 'unknown'}")
    if effective_rules and effective_rules.value is not None:
        found = _items(effective_rules.value)
        lines.append(f"  count={len(found)}")
        for item in found:
            kind = item.get("type", "unknown")
            params = item.get("parameters", {})
            lines.append(f"  {kind} | source={item.get('ruleset_source', 'unknown')}")
            if kind == "pull_request":
                lines.append(f"    approvals={params.get('required_approving_review_count')} "
                             f"code_owners={params.get('require_code_owner_review')} "
                             f"last_push={params.get('require_last_push_approval')} "
                             f"stale_dismissal={params.get('dismiss_stale_reviews_on_push')}")
            elif kind == "required_status_checks":
                for check in params.get("required_status_checks", []):
                    lines.append(f"    check={check.get('context')} | source_app={check.get('integration_id')}")
    lines.append(f"Default branch protection ({default_branch}):")
    if default_branch != "unknown":
        branch_segment = quote(str(default_branch), safe="")
        branch = get(f"{repo_path}/branches/{branch_segment}/protection")
        if branch.value is not None:
            lines.append(f"  {branch.status} | {_branch_summary(branch.value)}")
        elif "404" in branch.status:
            lines.append("  no branch protection was returned (HTTP 404)")
        else:
            lines.append(f"  {branch.status}; protection is unknown")
    else:
        lines.append("  unknown because repository metadata is unavailable")
    lines.extend(["Repository settings URL: https://github.com/{}/{}/settings/rules".format(owner, repository),
                  "Known registrations to KEEP:"])
    lines.extend(f"  {app}: {disposition}" for app, disposition in KNOWN_APPS)
    lines.append("Do not delete or revoke any App, installation, key, or workflow before RS3 names the safe retirement and the owner authorizes GI-10.")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--owner", required=True, help="GitHub organization login")
    parser.add_argument("--repository", required=True, help="repository name within the owner")
    args = parser.parse_args(argv)
    try:
        print(inventory(args.owner, args.repository))
    except FileNotFoundError:
        parser.error("Install GitHub CLI (gh) and sign in to github.com first.")
    except ValueError as exc:
        parser.error(str(exc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
