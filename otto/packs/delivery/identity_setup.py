"""Offline, workspace-neutral preview for GitHub Author and Merge capabilities.

Input is an operator-authored JSON manifest containing public identifiers and
observations only. This module never installs an App, reads credentials, or
changes GitHub state. Run with ``python -m otto.packs.delivery.identity_setup``.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
from typing import Any
from urllib.parse import quote

from ... import exits


SCHEMA = "otto.github-identity-setup.v1"
SCENARIOS = (
    "bot_authored_pr", "self_approval_denied", "last_pusher_refused",
    "stale_approval_dismissed", "human_owned_paths_enforced",
    "missing_checks_blocked", "multiple_reviews_enforced",
    "human_authored_pr_supported",
)


class SetupRefusal(ValueError):
    """Manifest is inconsistent or proves a required identity mismatch."""


def _id(value: Any, label: str) -> int:
    if type(value) is not int or value < 1:
        raise SetupRefusal(f"{label} must be a positive immutable numeric ID")
    return value


def _slug(value: Any, label: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", value):
        raise SetupRefusal(f"{label} must be a GitHub account or repository name")
    return value


def _capability(value: Any, kind: str, names: dict[int, str]) -> dict:
    if not isinstance(value, dict):
        raise SetupRefusal(f"{kind} capability registration is missing")
    account = _slug(value.get("account"), f"{kind} account")
    account_id = _id(value.get("account_id"), f"{kind} account_id")
    app_id = _id(value.get("app_id"), f"{kind} app_id")
    installation_id = _id(value.get("installation_id"), f"{kind} installation_id")
    user_id = _id(value.get("bot_user_id"), f"{kind} bot_user_id")
    login = _slug(value.get("bot_login"), f"{kind} bot_login")
    selected = value.get("selected_repository_ids")
    installed = value.get("installation_repository_ids")
    if (not isinstance(selected, list) or not selected or
            any(type(n) is not int or n < 1 for n in selected) or len(set(selected)) != len(selected)):
        raise SetupRefusal(f"{kind} selected repository IDs must be a nonempty unique list")
    if (not isinstance(installed, list) or any(type(n) is not int or n < 1 for n in installed)
            or len(set(installed)) != len(installed)):
        raise SetupRefusal(f"{kind} observed installation repository IDs are invalid")
    url = f"https://github.com/apps/{login}/installations/new"
    if value.get("install_url") != url:
        raise SetupRefusal(f"{kind} installation page must be {url}")
    if set(installed) != set(selected):
        def describe(values):
            return ", ".join(names.get(n, f"repository ID {n}") for n in sorted(values)) or "none"
        missing = describe(set(selected) - set(installed))
        extra = describe(set(installed) - set(selected))
        raise SetupRefusal(f"{kind} installation mismatch. Missing {missing}. "
                           f"Unexpected {extra}. Review {url}")
    if value.get("suspended") is not False:
        raise SetupRefusal(f"{kind} App or installation suspension state is not confirmed clear")
    if value.get("identity_verified") is not True:
        raise SetupRefusal(f"{kind} immutable App, installation, account, repository and bot identity not verified")
    return {"account": account, "account_id": account_id, "app_id": app_id,
            "installation_id": installation_id, "bot_user_id": user_id,
            "bot_login": login, "selected_repository_ids": sorted(selected),
            "installation_repository_ids": sorted(installed), "install_url": url}


def _matrix(entry: Any) -> dict:
    if not isinstance(entry, dict):
        raise SetupRefusal("capability matrix must be an object")
    account = _slug(entry.get("account"), "matrix account")
    account_id = _id(entry.get("account_id"), "matrix account_id")
    account_type = entry.get("account_type", "organization")
    if account_type not in ("organization", "personal"):
        raise SetupRefusal(f"{account}: account_type must be organization or personal")
    if entry.get("visibility") not in ("public", "private", "internal"):
        raise SetupRefusal(f"{account}: visibility must be public, private, or internal")
    if not isinstance(entry.get("plan"), str) or not entry["plan"].strip():
        raise SetupRefusal(f"{account}: plan is required")
    if not isinstance(entry.get("rule_profile"), str) or not entry["rule_profile"].strip():
        raise SetupRefusal(f"{account}: rule_profile is required")
    checks = entry.get("checks")
    if (not isinstance(checks, dict) or set(checks) != set((*SCENARIOS, "draft_pull_request"))
            or any(type(checks[name]) is not bool for name in (*SCENARIOS, "draft_pull_request"))):
        raise SetupRefusal(f"{account}: matrix checks must explicitly record each supported scenario")
    draft = checks.get("draft_pull_request")
    missing = [name for name in SCENARIOS if checks.get(name) is not True]
    blockers = [name for name in ("self_approval_denied", "last_pusher_refused", "stale_approval_dismissed",
                                    "human_owned_paths_enforced", "missing_checks_blocked")
                if checks.get(name) is not True]
    private_protection = (entry["visibility"] != "private" or account_type != "personal"
                          or entry.get("private_repo_protections") is True)
    if draft is not True:
        missing.append("draft_pull_request")
    if not private_protection:
        missing.append("private_repository_protections_unavailable")
    if blockers or draft is not True:
        mode = "refuse-managed-activation"
        explanation = "Required approval, protection, or draft behavior is unproved; keep this account human-controlled."
    elif missing:
        mode = "human-controlled"
        explanation = "Some review behaviors are not proved; keep pull-request approval and merge under human control."
    else:
        mode = "candidate-for-scratch-proof"
        explanation = "Fixture observations are complete; this is not live proof or authorization to activate a writer."
    if not private_protection:
        explanation += " This plan lacks private-repository protections. Bots provide attribution, not enforced separation."
    return {"account": account, "account_id": account_id, "account_type": account_type,
            "visibility": entry["visibility"],
            "plan": entry["plan"], "rule_profile": entry["rule_profile"], "checks": checks,
            "unproved": missing, "mode": mode, "operator_note": explanation}


def preview_manifest(manifest: dict) -> dict:
    """Validate declared identity/installation observations and summarize readiness."""
    if not isinstance(manifest, dict) or manifest.get("schema") != SCHEMA:
        raise SetupRefusal(f"manifest schema must be {SCHEMA}")
    def reject_secrets(value: Any) -> None:
        forbidden = {"token", "access_token", "private_key", "private_key_pem", "secret", "credential"}
        if isinstance(value, dict):
            if any(str(key).lower() in forbidden for key in value):
                raise SetupRefusal("manifest must contain public identifiers and observations only; credential fields are forbidden")
            for child in value.values():
                reject_secrets(child)
        elif isinstance(value, list):
            for child in value:
                reject_secrets(child)
    reject_secrets(manifest)
    repositories = manifest.get("repositories")
    if not isinstance(repositories, list) or not repositories:
        raise SetupRefusal("at least one repository is required")
    repos = []
    ids = set()
    for r in repositories:
        if not isinstance(r, dict):
            raise SetupRefusal("repository entries must be objects")
        rid, name = _id(r.get("repository_id"), "repository_id"), r.get("repository")
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", name):
            raise SetupRefusal("repository must use owner/name form")
        owner, repo = name.split("/", 1)
        if rid in ids:
            raise SetupRefusal(f"duplicate repository ID {rid}")
        ids.add(rid)
        repos.append({"repository_id": rid, "repository": name,
                      "install_url": f"https://github.com/{quote(owner)}/{quote(repo)}/settings/installations"})
    caps = manifest.get("capabilities", {})
    if not isinstance(caps, dict) or set(caps) != {"author", "merge"}:
        raise SetupRefusal("Provide exactly the Author and Merge capabilities")
    names = {r["repository_id"]: r["repository"] for r in repos}
    if len(set(name.casefold() for name in names.values())) != len(names):
        raise SetupRefusal("Each repository name must have exactly one ID")
    author = _capability(caps["author"], "Author", names)
    merge = _capability(caps["merge"], "Merge", names)
    expected = sorted(ids)
    for kind, cap in (("Author", author), ("Merge", merge)):
        if cap["selected_repository_ids"] != expected:
            raise SetupRefusal(f"{kind} selected repository IDs do not exactly match the workspace manifest")
    if (author["app_id"] == merge["app_id"] or author["bot_user_id"] == merge["bot_user_id"]
            or author["installation_id"] == merge["installation_id"]
            or author["bot_login"].casefold() == merge["bot_login"].casefold()):
        raise SetupRefusal("Author and Merge must use distinct App, installation and bot identities")
    repo_owners = {r["repository"].split("/", 1)[0].casefold() for r in repos}
    if (len(repo_owners) != 1 or author["account_id"] != merge["account_id"]
            or any(cap["account"].casefold() not in repo_owners for cap in (author, merge))):
        raise SetupRefusal("capability account must match each selected repository owner")
    matrix = manifest.get("capability_matrix")
    if not isinstance(matrix, list) or not matrix:
        raise SetupRefusal("Record at least one capability matrix row")
    rows = [_matrix(row) for row in matrix]
    registered_accounts = {cap["account"].casefold(): cap["account_id"] for cap in (author, merge)}
    for row in rows:
        if registered_accounts.get(row["account"].casefold()) != row["account_id"]:
            raise SetupRefusal(f"capability matrix account identity does not match registered account {row['account']}")
    return {"schema": SCHEMA, "preview_only": True,
            "activation": "not authorized; preview performs no GitHub changes",
            "repositories": repos, "capabilities": {"author": author, "merge": merge},
            "capability_matrix": rows,
            "next_steps": ["Confirm account and repository IDs in GitHub.",
                           "Install each App only on the listed repositories using its install_url.",
                           "Re-export installation membership and rerun preview.",
                           "Use a separately authorized scratch venue to prove matrix behaviors."]}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path, help="operator JSON manifest; no credential fields")
    args = parser.parse_args(argv)
    try:
        manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
        result = preview_manifest(manifest)
    except (OSError, json.JSONDecodeError, SetupRefusal) as exc:
        exits.refuse(f"Refused: {exc}")
    print(json.dumps(result, indent=2, sort_keys=True))
    return exits.OK


if __name__ == "__main__":
    exits.run(main)
