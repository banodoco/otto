"""Server-side pull-request and merge custody with per-branch leases (C12-1).

Custody is decided where the branch lives, not by the client that asks. The
broker answers one question - may this actor take this action on this branch? -
from the facts it is handed: the actor's role, the branch's declared policy, the
pull request's check rollup, the review gate and the lane's branch lease.
Enforcement is server-side, so a client that skips a wrapper is still refused
and a decision naming any authority but the broker is refused outright.

Custody is fail-closed on four invariants:

* **Enforcement is the broker's** (a). The decision carries
  ``decided_by = "broker"``; a decision an actor produced for itself is refused.
* **A worker drafts** (b). A worker may ``push`` and open a pull request only in
  ``draft``; opening a non-draft pull request, requesting a merge or merging is
  refused for a worker, while a Lead may open a pull request and request a merge.
* **A merge meets all four together** (c). The base branch is allowlisted, the
  checks are green, the required review/Chairman gate is met on the exact head
  commit, and the lane holds the branch lease keyed by its ``lane/job`` owner
  (two slash-free tokens) - and any single miss refuses.
* **A superseded epoch refuses** (d). The lease must name the branch's current
  ``epoch``, so a stale holder cannot merge.

The module is pure, workspace-neutral and offline: the caller supplies every
fact and this module reads nothing, names no repository, account, ARN or
credential, and makes no GitHub or AWS call. The AWS broker and its IAM deploy
stay owner-gated; only this contract, its JSON schema and its offline verifier
land in-repo.

Standard library only.
"""
from __future__ import annotations

import hashlib
from collections.abc import Mapping
from dataclasses import dataclass

from .dispatch_events import (
    FormError,
    boolean,
    enum,
    nullable,
    obj,
    positive,
    repository,
    sequence,
    sha,
    text,
    token,
    version,
)

__all__ = [
    "SCHEMA",
    "BrokerError",
    "BROKER",
    "WORKER",
    "LEAD",
    "ROLES",
    "PUSH",
    "OPEN_PULL_REQUEST",
    "REQUEST_MERGE",
    "MERGE",
    "ACTIONS",
    "ADMITTED",
    "UNREADABLE_DECISION",
    "CLIENT_DECISION_REFUSED",
    "WORKER_NON_DRAFT_PULL_REQUEST",
    "WORKER_CANNOT_REQUEST_MERGE",
    "WORKER_CANNOT_MERGE",
    "BASE_NOT_ALLOWLISTED",
    "CHECKS_NOT_GREEN",
    "REVIEW_GATE_MISSING",
    "REVIEW_GATE_STALE",
    "LEASE_NOT_HELD",
    "LEASE_OWNER_MISMATCH",
    "STALE_LEASE_EPOCH",
    "Lease",
    "CustodyRequest",
    "decision_schema",
    "verify",
    "verify_capability",
    "verify_board_comment",
    "render_decision",
]

#: The decision document's schema version; a reader refuses any other.
SCHEMA = 1

BROKER = "broker"
WORKER = "worker"
LEAD = "lead"
ROLES = (WORKER, LEAD)

PUSH = "push"
OPEN_PULL_REQUEST = "open-pull-request"
REQUEST_MERGE = "request-merge"
MERGE = "merge"
ACTIONS = (PUSH, OPEN_PULL_REQUEST, REQUEST_MERGE, MERGE)

#: The fixed refusal vocabulary. A pass is ``admitted``; every other word is a
#: refusal, so a reader never has to infer a pass from the absence of a reason.
ADMITTED = "admitted"
UNREADABLE_DECISION = "unreadable-decision"
CLIENT_DECISION_REFUSED = "client-decision-refused"
WORKER_NON_DRAFT_PULL_REQUEST = "worker-non-draft-pull-request"
WORKER_CANNOT_REQUEST_MERGE = "worker-cannot-request-merge"
WORKER_CANNOT_MERGE = "worker-cannot-merge"
BASE_NOT_ALLOWLISTED = "base-not-allowlisted"
CHECKS_NOT_GREEN = "checks-not-green"
REVIEW_GATE_MISSING = "review-gate-missing"
REVIEW_GATE_STALE = "review-gate-stale"
LEASE_NOT_HELD = "lease-not-held"
LEASE_OWNER_MISMATCH = "lease-owner-mismatch"
STALE_LEASE_EPOCH = "stale-lease-epoch"

GREEN = "success"


class BrokerError(ValueError):
    """An identity, a lease or a request that cannot be trusted is refused."""


def _segment(value, path):
    """A ``lane`` or ``job`` token: nonempty, and never a ``/`` separator.

    The owner string is ``lane "/" job``, so a ``/`` inside either token would
    let two distinct requests spell one owner and collide on one branch lease.
    """
    token(value, path)
    if "/" in value:
        raise FormError(path, "expected a slash-free lane or job token")
    return value


def _lane_job(value, path):
    """A custody owner is exactly ``lane/job``: two slash-free tokens."""
    if not isinstance(value, str) or value.count("/") != 1:
        raise FormError(path, "expected lane/job")
    lane, job = value.split("/")
    _segment(lane, f"{path}/lane")
    _segment(job, f"{path}/job")
    return value


def _owner(lane, job):
    """The single place a ``lane/job`` owner is spelled, so it cannot drift."""
    return f"{lane}/{job}"


_REQUEST = obj({"repository": repository, "base": token, "actor": token,
                "role": enum(*ROLES), "action": enum(*ACTIONS),
                "lane": _segment, "job": _segment},
               {"head": token, "commit": sha, "draft": boolean})
_LEASE = obj({"repository": repository, "base": token, "owner": _lane_job, "epoch": positive})
_CHECKS = obj({"state": enum(GREEN, "failure", "pending"), "total": positive},
              {"failing": sequence(text)})
_REVIEW = obj({"gate": enum("met", "refused", "pending"), "reviewer": token, "commit": sha})
_DECISION = obj({"schema": version, "decided_by": token, "request": _REQUEST,
                 "current_epoch": positive, "allowlist": sequence(token, nonempty=True, unique=True)},
                {"lease": nullable(_LEASE), "checks": nullable(_CHECKS), "review": nullable(_REVIEW)})


@dataclass(frozen=True)
class Lease:
    """One lane's fenced hold on one branch, keyed by its ``lane/job`` owner.

    The epoch is the branch's monotonic lease counter: a later holder carries a
    higher epoch, so a superseded holder's ``Lease`` no longer matches the
    branch's current epoch and is refused.
    """

    repository: str
    base: str
    owner: str
    epoch: int

    def __post_init__(self):
        try:
            _LEASE({"repository": self.repository, "base": self.base,
                    "owner": self.owner, "epoch": self.epoch}, "/lease")
        except FormError as exc:
            raise BrokerError(str(exc)) from exc

    def to_dict(self) -> dict:
        return {"repository": self.repository, "base": self.base,
                "owner": self.owner, "epoch": self.epoch}


@dataclass(frozen=True)
class CustodyRequest:
    """One actor's request to act on one branch, as the broker reads it."""

    repository: str
    base: str
    actor: str
    role: str
    action: str
    lane: str
    job: str
    head: str | None = None
    commit: str | None = None
    draft: bool | None = None

    def __post_init__(self):
        try:
            _REQUEST(self.to_dict(), "/request")
        except FormError as exc:
            raise BrokerError(str(exc)) from exc

    @property
    def owner(self) -> str:
        return _owner(self.lane, self.job)

    def to_dict(self) -> dict:
        payload = {"repository": self.repository, "base": self.base, "actor": self.actor,
                   "role": self.role, "action": self.action,
                   "lane": self.lane, "job": self.job}
        for key in ("head", "commit", "draft"):
            value = getattr(self, key)
            if value is not None:
                payload[key] = value
        return payload


#: The JSON-Schema patterns for the decision document, one per wire form the
#: readers above accept. JSON Schema's ``pattern`` is an *unanchored* search, so
#: every pattern carries explicit ``^...$`` anchors: a bare ``[a-f0-9]{40}``
#: matches inside a longer string this module refuses.
_REPOSITORY_PATTERN = r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$"
_SHA_PATTERN = r"^[a-f0-9]{40}$"
_TOKEN_PATTERN = r"^\S+$"
_SEGMENT_PATTERN = r"^[^\s/]+$"
_OWNER_PATTERN = r"^[^\s/]+/[^\s/]+$"
_TEXT_PATTERN = r"^\S(?:[\s\S]*\S)?$"


def decision_schema() -> dict:
    """The JSON schema of the decision document ``verify`` reads, as data.

    The schema is the contract the owner-gated AWS broker is deployed from: it
    is exported so a caller can validate a decision against the same shape this
    module enforces, without importing the reader. Every ``pattern`` is anchored
    and every section ``_DECISION`` makes nullable admits ``null``, so the schema
    never refuses a decision this module reads. Its one looseness is JSON
    Schema's own: an ``integer`` admits an integral float (``1.0``) that
    ``positive`` refuses, so the schema is at most as strict as the reader and
    never stricter.
    """
    request = {"type": "object", "additionalProperties": False,
               "required": ["repository", "base", "actor", "role", "action", "lane", "job"],
               "properties": {
                   "repository": {"type": "string", "pattern": _REPOSITORY_PATTERN},
                   "base": {"type": "string", "pattern": _TOKEN_PATTERN},
                   "actor": {"type": "string", "pattern": _TOKEN_PATTERN},
                   "role": {"enum": list(ROLES)},
                   "action": {"enum": list(ACTIONS)},
                   "lane": {"type": "string", "pattern": _SEGMENT_PATTERN},
                   "job": {"type": "string", "pattern": _SEGMENT_PATTERN},
                   "head": {"type": "string", "pattern": _TOKEN_PATTERN},
                   "commit": {"type": "string", "pattern": _SHA_PATTERN},
                   "draft": {"type": "boolean"}}}
    lease = {"type": ["object", "null"], "additionalProperties": False,
             "required": ["repository", "base", "owner", "epoch"],
             "properties": {"repository": {"type": "string", "pattern": _REPOSITORY_PATTERN},
                            "base": {"type": "string", "pattern": _TOKEN_PATTERN},
                            "owner": {"type": "string", "pattern": _OWNER_PATTERN},
                            "epoch": {"type": "integer", "minimum": 1}}}
    checks = {"type": ["object", "null"], "additionalProperties": False,
              "required": ["state", "total"],
              "properties": {"state": {"enum": [GREEN, "failure", "pending"]},
                             "total": {"type": "integer", "minimum": 1},
                             "failing": {"type": "array",
                                         "items": {"type": "string", "pattern": _TEXT_PATTERN}}}}
    review = {"type": ["object", "null"], "additionalProperties": False,
              "required": ["gate", "reviewer", "commit"],
              "properties": {"gate": {"enum": ["met", "refused", "pending"]},
                             "reviewer": {"type": "string", "pattern": _TOKEN_PATTERN},
                             "commit": {"type": "string", "pattern": _SHA_PATTERN}}}
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "otto-broker-custody-decision",
        "type": "object",
        "additionalProperties": False,
        "required": ["schema", "decided_by", "request", "current_epoch", "allowlist"],
        "properties": {
            "schema": {"const": SCHEMA},
            "decided_by": {"const": BROKER},
            "request": request,
            "current_epoch": {"type": "integer", "minimum": 1},
            "allowlist": {"type": "array", "minItems": 1, "uniqueItems": True,
                          "items": {"type": "string", "pattern": _TOKEN_PATTERN}},
            "lease": lease,
            "checks": checks,
            "review": review}}


def _refused(reason: str, detail: str, request=None) -> dict:
    """One refusal, carrying the fixed word and the sentence that explains it.

    Every key the admitted verdict carries is present here too - ``None`` when
    the decision was too malformed to name the actor - so a reader never has to
    branch on which kind of verdict it holds.
    """
    verdict = {"ok": False, "reason": reason, "detail": detail, "reasons": [detail],
               "action": None, "role": None, "repository": None, "base": None, "owner": None}
    if request is not None:
        verdict.update(action=request["action"], role=request["role"],
                       repository=request["repository"], base=request["base"],
                       owner=_owner(request["lane"], request["job"]))
    return verdict


def _review_verdict(payload, request):
    """``(met, reason, detail)`` for the review/Chairman gate over the head commit."""
    review = payload.get("review")
    if review is None or review["gate"] != "met":
        return False, REVIEW_GATE_MISSING, "the required review/Chairman gate is not met"
    commit = request.get("commit")
    if commit is None:
        return False, REVIEW_GATE_MISSING, "the request names no head commit to review"
    if review["commit"] != commit:
        return (False, REVIEW_GATE_STALE,
                f"the review is over {review['commit']}, not the head {commit}")
    return True, "", ""


def verify(decision) -> dict:
    """Decide one custody request against the four invariants, entirely offline.

    ``decision`` is the broker's documented request (see :func:`decision_schema`).
    The verdict is ``ok`` only when every applicable condition holds; every miss
    is refused with one word from the fixed vocabulary and a sentence naming what
    was missing, so a refusal can be read at its line.
    """
    try:
        payload = _DECISION(decision, "/decision")
    except (FormError, TypeError, ValueError) as exc:
        return _refused(UNREADABLE_DECISION, f"the decision is unreadable: {exc}")

    request = payload["request"]
    admitted = {"ok": True, "reason": ADMITTED, "detail": "", "reasons": [],
                "action": request["action"], "role": request["role"],
                "repository": request["repository"], "base": request["base"],
                "owner": _owner(request["lane"], request["job"])}

    # (a) Enforcement is the broker's: a decision any other authority produced is
    # refused outright, whatever it claims.
    if payload["decided_by"] != BROKER:
        return _refused(CLIENT_DECISION_REFUSED,
                        f"custody is the broker's, not {payload['decided_by']!r}",
                        request=request)

    role, action = request["role"], request["action"]

    # (b) A worker drafts.
    if role == WORKER:
        if action == OPEN_PULL_REQUEST and not request.get("draft"):
            return _refused(WORKER_NON_DRAFT_PULL_REQUEST,
                            "a worker opens a pull request only in draft", request=request)
        if action == REQUEST_MERGE:
            return _refused(WORKER_CANNOT_REQUEST_MERGE,
                            "a worker may not request a merge", request=request)
        if action == MERGE:
            return _refused(WORKER_CANNOT_MERGE, "a worker may not merge", request=request)

    if action != MERGE:
        return admitted

    # (c) A merge meets all four together.
    if request["base"] not in payload["allowlist"]:
        return _refused(BASE_NOT_ALLOWLISTED,
                        f"the base {request['base']!r} is not allowlisted", request=request)
    checks = payload.get("checks")
    if checks is None or checks["state"] != GREEN or checks.get("failing"):
        return _refused(CHECKS_NOT_GREEN, "the checks are not green", request=request)
    met, reason, detail = _review_verdict(payload, request)
    if not met:
        return _refused(reason, detail, request=request)
    lease = payload.get("lease")
    if lease is None:
        return _refused(LEASE_NOT_HELD, "the lane holds no lease on the branch", request=request)
    if lease["repository"] != request["repository"] or lease["base"] != request["base"]:
        return _refused(LEASE_NOT_HELD, "the lease is for another branch", request=request)
    if lease["owner"] != _owner(request["lane"], request["job"]):
        return _refused(LEASE_OWNER_MISMATCH,
                        f"the branch lease is held by {lease['owner']!r}", request=request)
    # (d) A superseded epoch refuses.
    if lease["epoch"] != payload["current_epoch"]:
        return _refused(STALE_LEASE_EPOCH,
                        f"the lease is at epoch {lease['epoch']}, "
                        f"the branch at {payload['current_epoch']}", request=request)
    return admitted


def render_decision(verdict: Mapping) -> str:
    """Render a verdict as deterministic text: the action, then the refusal."""
    named = (verdict.get("role") and verdict.get("action")
             and verdict.get("repository") and verdict.get("base"))
    head = (f"{verdict['role']} {verdict['action']} on "
            f"{verdict['repository']}@{verdict['base']}") if named else "the request"
    if verdict["ok"]:
        return f"admitted: {head} (owner {verdict['owner']})\n"
    return f"refused [{verdict['reason']}]: {head}\n  {verdict['detail']}\n"


# This is an upper bound on a verified session's powers. The per-repository
# standing permission and current generation are checked by the broker again
# before each effect. A request never selects its principal or capability.
_AUTHOR = frozenset((PUSH, OPEN_PULL_REQUEST))
_MERGER = frozenset((REQUEST_MERGE, MERGE))
_PRINCIPAL_ACTIONS = {
    WORKER: (WORKER, {"author": _AUTHOR}),
    LEAD: (LEAD, {"author": _AUTHOR, "merge": _MERGER}),
    "chairman": (LEAD, {"author": _AUTHOR, "merge": _MERGER}),
    "pin-author": (LEAD, {"author": _AUTHOR}),
    "pin-merge": (LEAD, {"merge": _MERGER}),
}


def _short_branch(value: str | None) -> bool:
    """Conservative subset of git-check-ref-format --branch for custody."""
    if not value or value.startswith(("refs/", "-", "/")) or value.endswith(("/", ".")):
        return False
    if value in ("@", "HEAD") or any(s in value for s in ("..", "@{", "//")):
        return False
    if any(c in "~^:?*[\\" or ord(c) < 33 or ord(c) == 127 for c in value):
        return False
    return all(not p.startswith(".") and not p.endswith(".lock") for p in value.split("/"))


def verify_capability(decision, *, principal: str, capability: str,
                      repository: str) -> dict:
    """Check a server-assembled C12 decision against a trusted identity binding.

    The repository comes from the verified installation policy. A request-merge
    admission records intent only. Rebuild a fresh merge decision at execution.
    Neither display names nor the caller's JSON can supply the trusted arguments.
    """
    verdict = verify(decision)
    if not verdict["ok"]:
        return verdict
    request = decision["request"]
    if not isinstance(principal, str) or principal not in _PRINCIPAL_ACTIONS:
        return _refused("unknown-principal", "Verify this session's broker binding.", request)
    role, grants = _PRINCIPAL_ACTIONS[principal]
    if (request["role"] != role or request["actor"] != principal
            or not isinstance(capability, str)
            or request["action"] not in grants.get(capability, ())):
        return _refused("capability-refused", "Use the assigned principal and operation.", request)
    if request["repository"] != repository:
        return _refused("repository-mismatch", "Verify the selected installation.", request)
    if request["base"] not in decision["allowlist"]:
        return _refused(BASE_NOT_ALLOWLISTED, "Choose an authorized base branch.", request)
    if (not _short_branch(request.get("head")) or not _short_branch(request["base"])
            or request["head"] == request["base"] or not request.get("commit")):
        return _refused("target-mismatch", "Pin a distinct source branch and commit.", request)
    return verdict

def verify_board_comment(*, principal: str, capability: str, requested_repository: str,
                         allowed_repository: str, board_issues: list[int],
                         issue_number: int, body: str, job_board_issue: int,
                         job_board_body_sha256: str, commit: str, job_board_commit: str) -> bool:
    """Check the separate board grant after verifying the current session.

    A C12 pull request decision never confers issue write permission. The
    trusted job supplies the pre-authorized body digest and the board number.
    The broker independently checks that the issue is open and is not a PR.
    """
    if (principal not in (LEAD, "chairman") or capability != "merge"
            or commit != job_board_commit
            or requested_repository != allowed_repository or not isinstance(requested_repository, str)
            or not isinstance(board_issues, list)
            or any(type(n) is not int or n <= 0 for n in board_issues)
            or type(issue_number) is not int or type(job_board_issue) is not int
            or issue_number not in board_issues or job_board_issue != issue_number
            or not isinstance(body, str) or not body.strip()):
        return False
    try:
        repository(requested_repository, "/repository")
        sha(commit, "/commit")
        if len(body.encode("utf-16-le")) > 2 * 65536:
            return False
        return hashlib.sha256(body.encode("utf-8")).hexdigest() == job_board_body_sha256
    except (ValueError, TypeError, FormError):
        return False
