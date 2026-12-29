"""CA-4 disabled repository wiring, composed through the F-3 preview seam.

This is not a second installer, an enrollment API or an apply command.
The generated caller can inspect one PR manually with read permissions only.
Neither supplied observations nor a qualified pin can enable planning writes.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import re
from typing import Mapping

from ...engine import repo_setup
from ...config import read_declaration
from .contribution import EvidenceError, _branch, _number, _path, _repo, _sha
from .contribution_auto_merge import PlanningActor


CALLER_PATH = ".github/workflows/otto-contribution-inspect.yml"
WORKFLOW = "banodoco/otto/.github/workflows/otto-contribution-auto-merge.yml"
FUTURE_CREDENTIAL_NAMES = ("OTTO_PLANNING_APP_ID", "OTTO_PLANNING_APP_PRIVATE_KEY")


@dataclass(frozen=True)
class SettingsObservation:
    """Explicit operator observations, not proof of live GitHub settings.

    No secret values, token objects or unstructured API response are accepted
    or emitted by this interface. The independent settings/authority venue is
    still a separate gate.
    """
    repository_id: int
    repository: str
    base_ref: str
    default_branch: str | None = None
    allow_auto_merge: bool | None = None
    protected: bool | None = None
    rulesets_known: bool | None = None
    required_checks: tuple[str, ...] | None = None
    required_reviews: int | None = None
    dedicated_actor: PlanningActor | None = None
    installation_repository_ids: tuple[int, ...] | None = None
    no_bypass: bool | None = None
    credential_names: tuple[str, ...] | None = None


def _rules(editorial_sections: Mapping[str, tuple[str, ...]]):
    result = {}
    for path, sections in editorial_sections.items():
        _path(path)
        if (not path.endswith(".md") or not isinstance(sections, tuple) or not sections
                or any(not isinstance(s, str) or not s.strip() or s != s.strip()
                       or not s.isprintable() for s in sections)
                or len(set(sections)) != len(sections)):
            raise EvidenceError("invalid explicit editorial document rule")
        # These are caller-selected candidates for CA-2's stricter policy;
        # this rendering check is not eligibility or authority classification.
        result[path] = list(sections)
    return result


def render_caller(*, repository_id: int, repository: str, base_ref: str,
                  workspace_root: str, commit: str, tag: str,
                  editorial_sections: Mapping[str, tuple[str, ...]],
                  actor: PlanningActor | None = None) -> bytes:
    _repo({"id": repository_id, "full_name": repository})
    _branch(base_ref)
    _sha(commit)
    if not isinstance(tag, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", tag):
        raise EvidenceError("exact released Otto tag required")
    if workspace_root != ".":
        _path(workspace_root)
    if actor is not None and actor.repository_id != repository_id:
        raise EvidenceError("planning actor belongs to another repository")
    rules = _rules(editorial_sections)
    # Use JSON strings as YAML scalar literals, never concatenate into shell.
    # Expressions in the trusted caller are GitHub expressions even inside
    # quoted YAML; prohibit them in interpolated data.
    inputs = {
        "repository_id": str(repository_id), "repository": repository,
        "base_ref": base_ref, "workspace_root": workspace_root,
        "otto_commit": commit, "otto_tag": tag,
        "editorial_sections": json.dumps(rules, sort_keys=True, ensure_ascii=True),
        "actor_id": str(actor.user_id) if actor else "",
        "actor_login": actor.login if actor else "",
    }
    if any("$" + "{{" in value for value in inputs.values()):
        raise EvidenceError("workflow expressions are not permitted in setup data")
    return (
        "# Planning writes are disabled (RS1-F1). Manual read-only inspection only.\n"
        "name: Otto contribution inspection\n"
        "on:\n"
        "  workflow_dispatch:\n"
        "    inputs:\n"
        "      pull_number:\n"
        "        description: Exact pull request number to inspect\n"
        "        required: true\n"
        "        type: string\n"
        "permissions:\n"
        "  contents: read\n"
        "  pull-requests: read\n"
        "  checks: read\n"
        "  statuses: read\n"
        "jobs:\n"
        "  inspect:\n"
        f"    uses: {WORKFLOW}@{commit}\n"
        "    with:\n"
        "      pull_number: ${{ inputs.pull_number }}\n"
        + "".join(f"      {key}: {json.dumps(value, ensure_ascii=True)}\n"
                  for key, value in inputs.items())
    ).encode("utf-8")


def _settings_holds(repository_id, repository, base_ref, actor, expected_checks, settings):
    if not isinstance(settings, SettingsObservation):
        return ["repository settings and required protections unknown"]
    holds = []
    if (type(settings.repository_id) is not int
            or (settings.repository_id, settings.repository, settings.base_ref) != (
                repository_id, repository, base_ref)
            or settings.default_branch != base_ref):
        holds.append("repository or default branch observation mismatch")
    if settings.allow_auto_merge is not True:
        holds.append("repository auto-merge setting not observed enabled")
    if settings.protected is not True or settings.rulesets_known is not True:
        holds.append("branch protection or applicable rulesets unknown")
    if (not isinstance(expected_checks, tuple) or not expected_checks
            or any(not isinstance(name, str) or not name.strip() for name in expected_checks)
            or len(set(expected_checks)) != len(expected_checks)
            or not isinstance(settings.required_checks, tuple)
            or settings.required_checks != expected_checks):
        holds.append("exact required checks unknown or mismatched")
    if type(settings.required_reviews) is not int or settings.required_reviews < 1:
        holds.append("independent required review not observed")
    if (actor is None or settings.dedicated_actor != actor
            or not isinstance(settings.installation_repository_ids, tuple)
            or any(type(value) is not int for value in settings.installation_repository_ids)
            or settings.installation_repository_ids != (repository_id,)
            or settings.no_bypass is not True):
        holds.append("dedicated repository-scoped no-bypass identity not observed")
    if settings.credential_names != FUTURE_CREDENTIAL_NAMES:
        holds.append("future dedicated credential names not observed")
    return holds


def preview_contribution_setup(repo_root: Path, workspace_root: Path, *,
                               repository_id: int, repository: str, base_ref: str,
                               owner: str, intake: str, package: dict,
                               editorial_sections: Mapping[str, tuple[str, ...]] | None = None,
                               actor: PlanningActor | None = None,
                               expected_checks: tuple[str, ...] = (),
                               settings: SettingsObservation | None = None,
                               protected_paths: tuple[str, ...] = ()) -> dict:
    """Compose the exact root-owned caller bytes and invoke F-3 dry-run only.

    The caller must pass actual F-3 package evidence, not a homemade
    qualification. The existing preview re-observes it and owns protection,
    custody, paths, no-overwrite and rollback. No apply entrypoint exists.
    """
    repo_root, workspace_root = repo_setup._setup_root(repo_root), repo_setup._setup_root(workspace_root)
    if not workspace_root.is_relative_to(repo_root):
        raise EvidenceError("workspace must be within its repository root")
    relative = workspace_root.relative_to(repo_root).as_posix()
    pin = package.get("declared_pin")
    if (not isinstance(pin, dict) or set(pin) != {"commit", "tag"}
            or package.get("verified_tag_commit") != pin["commit"]):
        raise EvidenceError("verified full Otto release pin required for contribution caller preview")
    caller = render_caller(repository_id=repository_id, repository=repository, base_ref=base_ref,
                           workspace_root=relative, commit=pin["commit"], tag=pin["tag"],
                           editorial_sections=editorial_sections or {}, actor=actor)
    preview = repo_setup.preview_setup(
        repo_root, workspace_root, {CALLER_PATH: caller}, owner=owner, intake=intake, package=package,
        context={"capability": "planning inspection only; writes disabled",
                 "repository_id": repository_id, "repository": repository,
                 "base_ref": base_ref, "workflow_commit": pin["commit"]},
        protected_paths=protected_paths,
    )
    # F-3 has already checked the declaration's containment and protected-path
    # policy. Use its existing declaration reader; never load the local adapter.
    declaration_path = repo_setup._setup_path(workspace_root, "otto.toml")
    if declaration_path.is_symlink():
        raise EvidenceError("workspace declaration must be a plain file")
    declaration, _ = read_declaration(declaration_path)
    if declaration.get("otto") != pin:
        raise EvidenceError("workspace release pin differs from workflow pin")
    holds = _settings_holds(repository_id, repository, base_ref, actor, expected_checks, settings)
    if (package.get("qualification") != "tag-and-installed-vcs-match"
            or package.get("installed_vcs_commit") != pin["commit"]):
        holds.append("installed policy provenance not qualified")
    source = preview["source"]
    if source.get("origin_identity") != repository or source.get("ref") != "refs/heads/" + base_ref:
        holds.append("local repository or branch identity mismatch")
    if not source.get("head") or not source.get("tree"):
        holds.append("local source commit or tree unavailable")
    return {
        "activation": "disabled by RS1-F1; no automatic enable or cancellation",
        "preflight": "refused" if holds or preview["refusals"] else "observations complete; writes remain unavailable",
        "holds": holds,
        "setup": preview,
        "caller": caller.decode("utf-8"),
        "future_credential_names": list(FUTURE_CREDENTIAL_NAMES),
        "required_authority": "current owner/intake custody, independent reviewer and separately accepted settings/venue",
        "rollback": ("discard this preview; if separately approved and installed, disable/remove only the "
                     "reviewed unchanged caller and restore prior pin through ordinary review; "
                     "inspect outstanding requests manually, since secret revocation is not cancellation"),
    }
