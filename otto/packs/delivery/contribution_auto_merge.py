"""Pinned planning inspection and the SW-6 disposable auto-merge effect.

GitHub remains read-only under RS1-F1. Only a disposable venue can stage a
conditional request and settle it under its own protected branch rules.
CA-2 owns eligibility. Existing requests stay with their operators.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, replace
from functools import partial
import json
import os
from pathlib import Path
import re
import subprocess
from typing import Callable
from urllib.parse import quote
from uuid import uuid4

from ... import exits
from ...engine import repo_setup
from ...config import Workspace, _read_validator
from .contribution import (
    EvidenceError, PullIdentity, Target, _branch, _identity, _inspect, _number,
    _path, _plain, _repo, _sha, _snapshot, _text_sha, _tree, _verified_author,
)
from ...effects import github_api
from ...records import load_records
from ...send import Credentials, Destination
from ...transitions import Effect, Guard, Transition, run_transition


@dataclass(frozen=True)
class PlanningActor:
    """Trusted, repository-scoped bot *user* identity (not an App ID or token)."""
    repository_id: int
    user_id: int
    login: str

    def __post_init__(self):
        _number(self.repository_id)
        _number(self.user_id)
        if not isinstance(self.login, str) or not re.fullmatch(
                r"[A-Za-z0-9-]{1,39}\[bot\]", self.login):
            raise EvidenceError("dedicated planning bot identity unavailable")


@dataclass(frozen=True)
class RequestObservation:
    state: str
    owner_id: int | None = None
    owner_login: str | None = None
    current: bool = False
    request_id: str | None = None


@dataclass(frozen=True)
class Inspection:
    identity: PullIdentity | None
    policy_status: str
    reason: str
    request: RequestObservation
    disposition: str
    activation: str = "disabled by RS1-F1"
    required_gates: str = "not qualified; required checks and independent reviews remain authoritative"
    author: tuple[int, str] | None = None
    permission: str | None = None
    checks: tuple[tuple[str, str], ...] = ()
    reviews: tuple[tuple[str, str, str | None], ...] = ()


def _request(pr, actor):
    """Only exact observed ID, login and Bot type can identify an owned request."""
    if "auto_merge" not in pr:
        return RequestObservation("unknown", current=True)
    data = pr["auto_merge"]
    if data is None:
        return RequestObservation("absent", current=True)
    owner = data.get("enabled_by") if isinstance(data, dict) else None
    if not isinstance(owner, dict):
        return RequestObservation("unknown", current=True)
    user_id, login, kind = owner.get("id"), owner.get("login"), owner.get("type")
    if (type(user_id) is not int or user_id <= 0 or not isinstance(login, str)
            or not re.fullmatch(r"[A-Za-z0-9-]{1,39}(?:\[bot\])?", login)
            or kind not in ("User", "Bot")):
        return RequestObservation("unknown", current=True)
    state = ("owned" if actor is not None and kind == "Bot"
             and (user_id, login) == (actor.user_id, actor.login)
             else "foreign" if actor is not None else "unclassified")
    ticket = data.get("id") if data.get("merge_method") == "squash" else None
    if not isinstance(ticket, str) or not re.fullmatch(r"[0-9a-f]{32}", ticket):
        ticket = None
    return RequestObservation(state, user_id, login, True, ticket)


def _receipt(identity, status, reason, observation):
    if observation.state == "owned":
        action = ("owned request observed; operator must verify it manually"
                  if status == "eligible" and observation.current else
                  "stale or unverified owned request; automatic cancellation unavailable; contact its operator")
    elif observation.state == "foreign":
        action = "preserve foreign request; contact its current owner/operator if needed"
    elif observation.state in ("unknown", "unclassified"):
        action = "preserve request; ownership unavailable or unconfigured; inspect manually"
    elif observation.state == "absent" and observation.current:
        action = "no request observed; automatic enable unavailable"
    else:
        action = "current request state unavailable; inspect manually before any action"
    return Inspection(identity, status, reason, observation, action)


def _read_only(request):
    def get(endpoint):
        try:
            return request("GET", endpoint)
        except (ValueError, OSError, RuntimeError) as exc:
            # Never include transport exception text, API body, or credentials.
            raise EvidenceError("GitHub read failed; inspect scoped access") from exc
    return get


def _check_destination(target, get, *, expected_commit=None):
    prefix = f"/repos/{target.repository}"
    if _repo(get(prefix)) != (target.repository_id, target.repository):
        raise EvidenceError("configured repository identity mismatch")
    branch = "refs/heads/" + target.base_ref
    ref = get(prefix + "/git/ref/heads/" + quote(target.base_ref, safe="/"))
    if (not isinstance(ref, dict) or ref.get("ref") != branch
            or not isinstance(ref.get("object"), dict)
            or ref["object"].get("type") != "commit"
            or _sha(ref["object"].get("sha")) != (expected_commit or target.source_commit)):
        raise EvidenceError("trusted base branch moved or is unavailable")


def _exact_target(target, identity, number):
    return (identity.number == number
            and identity.base_repository == (target.repository_id, target.repository)
            and identity.base_ref == target.base_ref)


def inspect_pull(target: Target, number: int, *, request: Callable,
                 actor: PlanningActor | None = None) -> Inspection:
    """Inspect one exact PR using a caller-owned repository-scoped read transport.

    The caller supplies the trusted CA-2 Target, not a candidate-selected
    policy. Compare the first and final metadata/permission/source in addition
    to CA-2's pagination-time recheck. This is observation, not an atomic gate.
    Never assume absence when a read fails; retain last-seen ownership explicitly.
    """
    _number(number)
    if actor is not None and actor.repository_id != target.repository_id:
        raise EvidenceError("planning actor belongs to another repository")
    get = _read_only(request)
    prefix = f"/repos/{target.repository}"
    endpoint = f"{prefix}/pulls/{number}"
    identity = None
    observation = RequestObservation("unavailable")
    final_attempted = False
    try:
        # Establish repository identity before interpreting any PR or owner.
        if _repo(get(prefix)) != (target.repository_id, target.repository):
            raise EvidenceError("configured repository identity mismatch")
        first = get(endpoint)
        identity = _identity(first)
        if not _exact_target(target, identity, number):
            return _receipt(identity, "held", "unexpected destination repository or branch", observation)
        observation = _request(first, actor)
        first_snapshot = _snapshot(first)
        _check_destination(target, get)
        if identity.base_sha != target.source_commit:
            return _receipt(identity, "held", "trusted workspace source differs from PR base", observation)
        permission_path = f"{prefix}/collaborators/{quote(first['user']['login'], safe='')}/permission"
        permission = get(permission_path)
        _verified_author(first, permission)
        # CA-2 checks its own pair of reads. Bind those reads to the outer
        # observation too, including a temporary change and restoration.
        def consistent_get(path):
            value = get(path)
            if path == endpoint and _snapshot(value) != first_snapshot:
                raise EvidenceError("PR snapshot changed during inspection")
            if path == permission_path and value != permission:
                raise EvidenceError("author permission changed during inspection")
            return value

        decision = _inspect(target, consistent_get, number, identity)

        # A failed middle inspection is not permission to reconcile a stale
        # owner. Try to observe the current request even when CA-2 returned error.
        observation = replace(observation, current=False)
        final_attempted = True
        last = get(endpoint)
        last_identity = _identity(last)
        if not _exact_target(target, last_identity, number) or last_identity.node_id != identity.node_id:
            return _receipt(identity, "error", "PR target or node identity changed", observation)
        observation = _request(last, actor)
        if first_snapshot != _snapshot(last) or decision.identity != identity:
            return _receipt(identity, "error", "PR snapshot changed during inspection", observation)
        latest_permission = get(permission_path)
        _verified_author(last, latest_permission)
        if (permission["permission"], permission["user"]["id"], permission["user"]["login"]) != (
                latest_permission["permission"], latest_permission["user"]["id"], latest_permission["user"]["login"]):
            return _receipt(identity, "error", "author permission changed during inspection", observation)
        _check_destination(target, get)
        return replace(_receipt(identity, decision.status, decision.reason, observation),
                       author=decision.author, permission=permission["permission"],
                       checks=decision.checks, reviews=decision.reviews)
    except (ValueError, KeyError, TypeError, AttributeError, OSError, RuntimeError) as exc:
        # If authorization/source failed before the final observation, attempt
        # exactly one fresh owner read on the same target. No retry after an
        # unavailable final read, and no effect in either case.
        if not final_attempted and identity is not None and _exact_target(target, identity, number):
            observation = replace(observation, current=False)
            try:
                current = get(endpoint)
                current_identity = _identity(current)
                if (_exact_target(target, current_identity, number)
                        and current_identity.node_id == identity.node_id):
                    observation = _request(current, actor)
            except (ValueError, KeyError, TypeError, AttributeError, OSError, RuntimeError):
                pass
        reason = (str(exc) if isinstance(exc, EvidenceError)
                  else "incomplete, changed or invalid inspection evidence")
        return _receipt(identity, "error", reason, observation)


def auto_merge(target: Target, number: int, *, expected_head: str, actor: PlanningActor,
               required_checks: tuple[str, ...], venue, enabled=False, dry_run=False):
    """Rehearse a single squash auto-merge on a disposable, transactional venue.

    The venue supplies authenticated actor, policy, protections and scoped GETs.
    Its transaction stages a request only if absent. Normal exit lets the venue
    settle it through mandatory checks and independent reviews on that exact
    revision. Any competing change or exception must discard the tentative
    request. Nothing may remain armed. Readback is keyed by attempt, including
    after lost acknowledgements. A provider with only a head precondition
    cannot implement this contract. No GitHub writer is bound here.
    """
    # Setup imports PlanningActor. Reuse its settings guard after module load.
    from .contribution_setup import _settings_holds

    def observe(source, ticket=None):
        if (source.disposable is not True or source.actor != actor
                or source.target != target or source.settings != settings):
            raise EvidenceError("venue, actor or trusted policy changed")
        report = inspect_pull(target, number, request=source.request, actor=actor)
        expected = (RequestObservation("absent", current=True) if ticket is None else
                    RequestObservation("owned", actor.user_id, actor.login, True, ticket))
        if report.request != expected:
            raise EvidenceError("preserve existing or uncertain request")
        if (report.policy_status != "eligible" or report.identity is None
                or report.identity.head_sha != expected_head or report.author is None):
            raise EvidenceError("exact head or current contribution eligibility unavailable")
        # CA-2 rejects unsuccessful observations but an empty list can pass.
        # This is only a preflight. The venue still enforces the actual rules.
        if any(report.checks.count((name, "success")) != 1 for name in required_checks):
            raise EvidenceError("required check missing or ambiguous on inspected head")
        if sum(state == "APPROVED" and sha == expected_head
               for _, state, sha in report.reviews) < settings.required_reviews:
            raise EvidenceError("required review missing on inspected head")
        return report

    def guard(workspace, args):
        nonlocal settings, inspected
        if enabled is not True or not isinstance(actor, PlanningActor):
            return ["auto-merge disabled or dedicated actor unavailable"]
        try:
            _sha(expected_head)
            settings = venue.settings
            holds = _settings_holds(target.repository_id, target.repository, target.base_ref,
                                    actor, required_checks, settings)
            if holds:
                return holds
            inspected = observe(venue)
            return []
        except EvidenceError as exc:
            return [str(exc)]
        except Exception:
            return ["disposable venue or trusted evidence unavailable"]

    def recheck(source, ticket=None):
        current = observe(source, ticket)
        if (current.identity != inspected.identity or current.author != inspected.author
                or current.permission != inspected.permission or current.checks != inspected.checks
                or current.reviews != inspected.reviews):
            raise EvidenceError("inspected identity, permission or evidence changed")

    def needed():
        try:
            recheck(venue)
        except Exception:
            raise EvidenceError("inspection changed during preflight") from None
        return True

    def apply():
        identity = inspected.identity
        ticket = uuid4().hex
        attempted = authorized = False
        try:
            with venue.transaction(identity) as current:
                recheck(current)
                attempted = True
                current.enable_squash(identity, actor, ticket)
                recheck(current, ticket)
                authorized = True
        except Exception:
            if not attempted:
                raise EvidenceError("current inspection or venue refused before enable") from None
        # A timeout can follow settlement. Never retry, cancel or fall back
        # to a direct merge. Only exact venue readback can confirm.
        unknown = f"unconfirmed auto-merge {ticket}, operator must reconcile before retry"
        try:
            landed = venue.readback(identity, ticket)
            commit = _sha(landed["merge_commit_sha"])
            if (not authorized or landed["request_id"] != ticket or _identity(landed) != identity
                    or landed["state"] != "closed" or landed["merged"] is not True
                    or (_number(landed["user"]["id"]), landed["user"]["login"]) != inspected.author
                    or landed["merged_by"] != {"id": actor.user_id, "login": actor.login, "type": "Bot"}
                    or landed["auto_merge"] is not None or commit == identity.base_sha):
                raise EvidenceError(unknown)
            _check_destination(target, _read_only(venue.request), expected_commit=commit)
        except Exception:
            raise EvidenceError(unknown) from None
        return f"{target.repository}#{number} {expected_head} merged as {commit}"

    settings = inspected = None
    transition = Transition(
        "contribution-auto-merge", "Rehearse protected planning auto-merge",
        guards=(Guard("trusted-inspection", guard),),
        effects=lambda workspace, args: (
            Effect(f"squash auto-merge {target.repository}#{number} at {expected_head}",
                   "change", needed, apply),
        ),
    )
    return run_transition(target.workspace, transition, dry_run=dry_run)


def _trusted_target(repo_root, repository_id, repository, base_ref, source_commit,
                    workspace_root, pin, editorial_sections, get):
    """Resolve plain records from a clean, exact trusted-base checkout only.

    Use the declaration-only validator seam; load_workspace imports adapters
    even with validate_registrations=False. Adapter record projection is
    explicitly unsupported here; no workspace code is imported.
    """
    _repo({"id": repository_id, "full_name": repository})
    _branch(base_ref)
    _sha(source_commit)
    if workspace_root != ".":
        _path(workspace_root)
    repo_root = repo_setup._setup_root(repo_root)
    root = repo_setup._setup_root(repo_root / workspace_root)
    if (not root.is_relative_to(repo_root)
            or Path(repo_setup._setup_git(root, "rev-parse", "--show-toplevel")).resolve() != repo_root
            or repo_setup._setup_git(repo_root, "rev-parse", "HEAD") != source_commit
            or repo_setup._setup_git(repo_root, "status", "--porcelain", "--untracked-files=all")):
        raise EvidenceError("trusted source checkout identity unavailable or dirty")
    if _repo(get(f"/repos/{repository}")) != (repository_id, repository):
        raise EvidenceError("configured repository identity mismatch")
    entries = _tree(get, repository, source_commit)

    def verify(path):
        _path(path)
        repo_path = path if workspace_root == "." else workspace_root + "/" + path
        sha = _plain(entries, repo_path)
        local = repo_setup._setup_path(root, path)
        if not local.is_file() or local.is_symlink() or local.resolve() != local.absolute():
            raise EvidenceError("trusted source path is not a plain file")
        if local.stat().st_size > 1024 * 1024 or _text_sha(local.read_bytes()) != sha:
            raise EvidenceError("trusted source blob does not match exact tree")
        return sha

    declaration = verify("otto.toml")
    validator = _read_validator(root)
    config, authored, _ = validator.declaration()
    if config.otto is None or (config.otto.commit, config.otto.tag) != pin:
        raise EvidenceError("trusted workspace pin differs from caller pin")
    if (config.adapters and config.adapters.records
            or any(kind.reader == "adapter" for kind in config.record_kinds)):
        raise EvidenceError("adapter-backed record projection unavailable")
    sources = validator.discover(config.record_kinds, authored)
    for paths in sources.values():
        for path in paths:
            verify(path)
    workspace = Workspace(root, config, validator.source, sources)
    records = load_records(workspace)
    return Target(repository_id, repository, base_ref, source_commit, declaration,
                  workspace_root, workspace, records, editorial_sections)


def workflow_main(env=None, *, request=None, disposable=None):
    """Manual reusable-workflow entrypoint; fixed diagnostics, no secret output.

    The workflow checks out only reviewed Otto and the caller's trusted base,
    both by full SHA. It supplies its repository-scoped READ GitHub token in
    the inspection step only. Never invoke this from a PR checkout. The
    in-process rehearsal binding cannot be supplied by dispatch inputs.
    """
    env = os.environ if env is None else env
    try:
        repository = env["OTTO_REPOSITORY"]
        repository_id = _number(int(env["OTTO_REPOSITORY_ID"]))
        base_ref = _branch(env["OTTO_BASE_REF"])
        if (env["GITHUB_EVENT_NAME"] != "workflow_dispatch"
                or env["GITHUB_REPOSITORY"] != repository
                or env["GITHUB_REPOSITORY_ID"] != str(repository_id)
                or env["GITHUB_REF"] != "refs/heads/" + base_ref):
            raise EvidenceError("workflow caller repository or branch mismatch")
        number = _number(int(env["OTTO_PULL_NUMBER"]))
        source_commit = _sha(env["GITHUB_SHA"])
        commit, tag = _sha(env["OTTO_CODE_PIN"]), env["OTTO_CODE_TAG"]
        checkout = Path(env["GITHUB_WORKSPACE"]) / "_otto-source"
        if repo_setup._setup_git(checkout, "rev-parse", "HEAD") != commit:
            raise EvidenceError("Otto source pin mismatch")
        # Use the foundation's release-pin verification; no moving ref install.
        repo_setup._verify_release_pin(commit, tag)
        raw = json.loads(env["OTTO_EDITORIAL_SECTIONS"])
        if not isinstance(raw, dict) or any(not isinstance(value, list) for value in raw.values()):
            raise EvidenceError("invalid explicit editorial sections")
        rules = {path: tuple(sections) for path, sections in raw.items()}
        actor_id, login = env.get("OTTO_ACTOR_ID", ""), env.get("OTTO_ACTOR_LOGIN", "")
        actor = PlanningActor(repository_id, int(actor_id), login) if actor_id or login else None
        expected_head = env.get("OTTO_EXPECTED_HEAD", "")
        if expected_head:
            _sha(expected_head)
        if disposable is not None:
            if request is not None or disposable.disposable is not True:
                raise EvidenceError("ambiguous rehearsal binding")
            request = disposable.request
        elif request is None:
            destination = Destination("github", repository, str(repository_id), "github-actions[bot]")
            credentials = Credentials(destination, (("token", env["GH_TOKEN"]),))
            request = partial(github_api, credentials=credentials)
        get = _read_only(request)
        remote = get(f"/repos/{repository}")
        if _repo(remote) != (repository_id, repository) or remote.get("default_branch") != base_ref:
            raise EvidenceError("trusted caller must run on configured default branch")
        target = _trusted_target(Path(env["GITHUB_WORKSPACE"]) / "_otto-workspace",
                                 repository_id, repository, base_ref, source_commit,
                                 env["OTTO_WORKSPACE_ROOT"], (commit, tag), rules, get)
        if disposable is not None:
            checks = json.loads(env["OTTO_REQUIRED_CHECKS"])
            if not isinstance(checks, list):
                raise EvidenceError("expected an explicit list of required checks")
            # SW R1.6: activation is workspace-declared ([contribution]
            # auto_merge), never a dispatch input or an ambient flag; an
            # undeclared workspace resolves to the default-off refusal.
            receipt = auto_merge(target, number, expected_head=expected_head, actor=actor,
                                 required_checks=tuple(checks), venue=disposable,
                                 enabled=target.workspace.config.contribution.auto_merge)
            print(receipt.render())
            return int(not receipt.ok)
        report = inspect_pull(target, number, request=request, actor=actor)
        if expected_head and (report.identity is None or report.identity.head_sha != expected_head):
            raise EvidenceError("inspected head differs from caller")
    except (ValueError, KeyError, TypeError, AttributeError, OSError, RuntimeError,
            subprocess.CalledProcessError):
        # Do not log environment, raw Git stderr, exception text or API data.
        print("Refused: trusted caller, pin, source or scoped read evidence unavailable; planning writes disabled.")
        return 1
    summary = asdict(report)
    # Keep arbitrary check names and review text out of workflow logs.
    del summary["checks"], summary["reviews"]
    print(json.dumps(summary, sort_keys=True))
    return int(report.policy_status == "error")


if __name__ == "__main__":
    exits.run(workflow_main)
