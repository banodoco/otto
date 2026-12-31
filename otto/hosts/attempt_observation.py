"""Read and assess a portable attempt observation from a verified adapter.

The adapter resolves the exact binding and source reference and verifies the
digest independently of the bytes. This module has no provider or effects.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import re
from dataclasses import dataclass, fields, replace
from datetime import datetime, timedelta

from . import worker_checkpoint, worker_recovery as recovery


SCHEMA = 1
MAX_BYTES = 64 * 1024
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:/@+-]{0,255}")
_REPO = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")
_REF = re.compile(r"(?:https://|[a-z][a-z0-9_-]*:)[A-Za-z0-9][A-Za-z0-9_.:/#-]{0,499}")
_SHA = re.compile(r"[0-9a-f]{64}")
_REV = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})")


class AttemptGap(ValueError):
    """The adapter cannot establish complete, unambiguous attempt evidence."""

    def __init__(self, code):
        self.code = code
        super().__init__(code)


def _redacted(value, pattern):
    return (isinstance(value, str) and pattern.fullmatch(value)
            and worker_checkpoint.DEFAULT_REDACTOR.redact(value) == value)


def _known(value):
    return _redacted(value, _ID) and "/../" not in f"/{value}/"


def _ref(value):
    return bool(_redacted(value, _REF))


def _utc(value):
    if not isinstance(value, str):
        raise AttemptGap("invalid-observation-time")
    try:
        result = datetime.fromisoformat(value)
    except ValueError as exc:
        raise AttemptGap("invalid-observation-time") from exc
    if result.utcoffset() != timedelta(0):
        raise AttemptGap("invalid-observation-time")
    return result


@dataclass(frozen=True)
class AttemptIdentity:
    workspace: str
    run: str
    board_run: str
    repo: str
    issue: int
    task: str
    attempt: str | None
    holder: str | None
    generation: int | None

    def __post_init__(self):
        if (not all(_known(value) for value in (self.workspace, self.run, self.board_run, self.task))
                or not _redacted(self.repo, _REPO) or self.repo != self.repo.casefold()
                or type(self.issue) is not int or self.issue <= 0):
            raise AttemptGap("invalid-attempt-identity")
        if self.attempt is None and self.holder is None and self.generation is None:
            return
        if type(self.generation) is not int or self.generation < 0:
            raise AttemptGap(recovery.MISSING_GENERATION)
        if not _known(self.attempt) or not _known(self.holder) or "/" in self.attempt or ".." in self.attempt:
            raise AttemptGap("invalid-attempt-identity")

    @property
    def subject(self):
        return self.workspace, self.run, self.board_run, self.repo, self.issue, self.task

    @property
    def target(self):
        return f"attempt-outcome:{self.repo}#{self.issue}:{self.task}"

    def recovery_operation(self):
        return recovery.recovery_event_id(self.assignment(), board_run=self.board_run)

    def assignment(self):
        return worker_checkpoint.Assignment(
            self.attempt, self.run, self.task, workspace=self.workspace, repo=self.repo,
            issue=self.issue, generation=self.generation, holder=self.holder)


@dataclass(frozen=True)
class AttemptFacts:
    # Each fact comes from the source named by the checked envelope.
    board: str
    receipt: str
    relay: str
    process: str
    runtime: str
    charge: str
    worktree: str
    proof: str
    permission: str
    effect: str

    def __post_init__(self):
        choices = {
            "board": ("held", "released", "empty"),
            "receipt": ("active", "archived", "absent"),
            "relay": ("waiting", "taken", "replied", "terminal-failed", "terminal-empty", "expired-untaken"),
            "process": ("live", "exited", "absent"),
            "runtime": ("receptive", "restartable", "one-shot"),
            "charge": ("clear", "active"),
            "worktree": ("clean", "dirty"),
            "proof": ("absent", "pending"),
            "permission": ("reply", "restart", "replace", "hold"),
            "effect": ("clear", "accepted"),
        }
        if any(getattr(self, name) not in (*values, "unknown") for name, values in choices.items()):
            raise AttemptGap("unknown-attempt-fact")
        if self.relay == "expired-untaken" and self.process == "live":
            raise AttemptGap("conflicting-attempt-facts")


@dataclass(frozen=True)
class AttemptObservation:
    identity: AttemptIdentity
    observed_at: datetime
    valid_until: datetime
    deadline: datetime
    source_ref: str
    source_revision: str
    source_digest: str
    facts: AttemptFacts
    operation_id: str | None
    grant_operation: str | None
    checkpoint_digest: str | None
    head: str | None
    predecessor: AttemptIdentity | None = None
    predecessor_operation: str | None = None


@dataclass(frozen=True)
class AttemptAssessment:
    action: str
    reason: str
    role: str
    deadline: datetime
    success: str
    recovery_decision: recovery.RecoveryDecision | None = None


@dataclass(frozen=True)
class AttemptExecution:
    """Start and later progress from a separately authorized execution reader."""

    identity: AttemptIdentity
    revision: str
    verifier: str
    started_at: datetime
    start_ref: str
    progressed_at: datetime
    progress_ref: str

    def __post_init__(self):
        if (not isinstance(self.identity, AttemptIdentity) or not self.identity.attempt
                or not _redacted(self.revision, _REV) or not _known(self.verifier)
                or not _ref(self.start_ref) or not _ref(self.progress_ref)
                or self.start_ref == self.progress_ref
                or not all(isinstance(at, datetime) and at.utcoffset() is not None
                           for at in (self.started_at, self.progressed_at))
                or self.progressed_at <= self.started_at):
            raise AttemptGap("invalid-execution-evidence")


def _json_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise AttemptGap("ambiguous-observation")
        result[key] = value
    return result


def _wire(cls, data):
    if not isinstance(data, dict) or set(data) != {field.name for field in fields(cls)}:
        raise AttemptGap("incomplete-observation")
    return cls(**data)


def read_attempt_observation(raw, *, binding, source_ref, source_digest, cutoff):
    """Decode one immutable observation for the independently resolved binding."""
    if not isinstance(raw, bytes) or len(raw) > MAX_BYTES:
        raise AttemptGap("invalid-observation-bytes")
    if (not _ref(source_ref) or not _redacted(source_digest, _SHA)
            or not hmac.compare_digest(hashlib.sha256(raw).hexdigest(), source_digest)):
        raise AttemptGap("unverified-observation")
    try:
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=_json_object)
    except (UnicodeError, json.JSONDecodeError, RecursionError) as exc:
        raise AttemptGap("invalid-observation-bytes") from exc
    if not isinstance(data, dict) or type(data.get("schema")) is not int or data["schema"] != SCHEMA:
        raise AttemptGap("unsupported-observation-version")
    keys = {"schema", "identity", "observed_at", "valid_until", "deadline",
            "source_revision", "facts", "operation_id", "grant_operation",
            "checkpoint_digest", "head", "predecessor", "predecessor_operation"}
    if data.keys() != keys:
        raise AttemptGap("incomplete-observation")
    identity = _wire(AttemptIdentity, data["identity"])
    if identity != binding:
        raise AttemptGap(recovery.IDENTITY_MISMATCH)
    seen, until, due = (_utc(data[key]) for key in ("observed_at", "valid_until", "deadline"))
    if not isinstance(cutoff, datetime) or cutoff.utcoffset() is None or not seen <= cutoff < until:
        raise AttemptGap("stale-observation")
    if not _redacted(data["source_revision"], _REV):
        raise AttemptGap("invalid-source-revision")

    facts = _wire(AttemptFacts, data["facts"])
    operation_id = identity.recovery_operation() if identity.attempt else None
    if data["operation_id"] != operation_id:
        raise AttemptGap("wrong-recovery-operation")
    if data["grant_operation"] is not None and (
            operation_id is None or data["grant_operation"] != operation_id):
        raise AttemptGap("grant-replay")
    predecessor = None
    if data["predecessor"] is not None:
        predecessor = _wire(AttemptIdentity, data["predecessor"])
        if (predecessor.subject != identity.subject or not predecessor.attempt or not identity.attempt
                or predecessor.attempt == identity.attempt
                or predecessor.generation >= identity.generation
                or data["predecessor_operation"] != predecessor.recovery_operation()):
            raise AttemptGap("invalid-predecessor-link")
    elif data["predecessor_operation"] is not None:
        raise AttemptGap("invalid-predecessor-link")
    for key, pattern in (("checkpoint_digest", _SHA), ("head", _REV)):
        if data[key] is not None and not _redacted(data[key], pattern):
            raise AttemptGap("invalid-work-revision")
    if not identity.attempt and (
            facts.process not in ("absent", "unknown") or facts.board not in ("empty", "unknown")
            or facts.receipt not in ("absent", "unknown") or facts.effect != "unknown"
            or data["checkpoint_digest"] is not None or data["head"] is not None):
        raise AttemptGap("conflicting-attempt-facts")
    return AttemptObservation(identity, seen, until, due, source_ref, data["source_revision"],
                              source_digest, facts, operation_id, data["grant_operation"],
                              data["checkpoint_digest"], data["head"],
                              predecessor, data["predecessor_operation"])


def assess_attempt(observation, *, cutoff, request=None):
    """Assess the next step from current facts; the dispatcher owns execution."""
    facts = observation.facts
    identity = observation.identity
    due = observation.deadline
    outcome = "Verify the matching attempt started and made task-specific progress"

    def decision(action, reason, role="dispatcher", success=outcome, planned=None):
        return AttemptAssessment(action, reason, role, due, success, planned)

    if not observation.observed_at <= cutoff < observation.valid_until:
        return decision("hold", "stale-observation", "supervisor")
    if not identity.attempt:
        reason = "eligible-no-worker" if facts.process == "absent" and facts.board == "empty" else "unknown-custody"
        return decision("hold", reason, "supervisor")
    if facts.effect == "accepted":
        return decision("reconcile", "accepted-effect", success="Read the operation receipt before deciding again")
    if facts.permission == "hold":
        return decision("hold", "intentional-hold")
    history = ()
    if request is not None:
        previous = replace(request.previous, host=None, holder_binding=None)
        if previous != identity.assignment():
            return decision("hold", recovery.IDENTITY_MISMATCH)
        state = {"live": recovery.State.LIVE, "exited": recovery.State.EXITED,
                 "absent": recovery.State.EXITED}.get(facts.process, recovery.State.UNKNOWN)
        try:
            reads = tuple((_utc(item.observed_at), item.state) for item in request.observations)
        except AttemptGap as exc:
            return decision("hold", exc.code, "supervisor")
        if any(at > observation.observed_at or at == observation.observed_at and read != state
               for at, read in reads):
            return decision("hold", "revalidate-observation", "supervisor")
        history = tuple(recovery.Observation(at.isoformat(), read) for at, read in reads)
    has_grant = (observation.operation_id == identity.recovery_operation()
                 and observation.grant_operation == observation.operation_id)
    if facts.process == "live":
        if facts.board == "held" and facts.runtime == "receptive" and facts.permission == "reply":
            if facts.relay == "replied":
                return decision("hold", "reply-already-delivered")
            if facts.relay == "taken" and cutoff < due:
                if facts.effect != "clear":
                    return decision("hold", "unknown-launch")
                if not has_grant:
                    return decision("hold", "missing-recovery-grant")
                return decision("reply", "live-receptive-session", success="Verify the directed reply receipt")
            return decision("hold", "reply-window-unconfirmed")
        return decision("hold", recovery.LIVE_INCUMBENT)
    if facts.process != "exited" and not (
            facts.process == "absent" and facts.relay == "expired-untaken" and cutoff >= due):
        return decision("hold", "unknown-liveness")
    if facts.proof == "pending":
        return decision("verify-proof", "stopped-awaiting-proof", "supervisor")
    if facts.proof != "absent":
        return decision("hold", "unknown-proof")
    if facts.charge != "clear":
        return decision("hold", "unresolved-charge")
    if facts.worktree != "clean":
        return decision("hold", "unresolved-worktree")
    if facts.effect != "clear":
        return decision("hold", "unknown-launch")
    if facts.permission not in ("restart", "replace") or not has_grant:
        return decision("hold", "missing-recovery-grant")
    if facts.board not in ("held", "released") or facts.receipt not in ("active", "archived"):
        return decision("hold", "unknown-custody")

    if facts.permission == "replace":
        if facts.board == "held":
            return decision("release-reservation", "board-still-held", success="Confirm release under this operation")
        if facts.receipt == "active":
            return decision("archive-receipt", "receipt-still-active", success="Confirm archival under this operation")
    elif facts.board != "held" or facts.receipt != "active":
        return decision("hold", "restart-custody-lost")
    elif facts.runtime != "restartable":
        return decision("hold", "restart-unsupported")
    if request is None:
        return decision("hold", "missing-recovery-request")
    successor = request.successor
    if successor is None or (successor.attempt_id == identity.attempt) != (facts.permission == "restart"):
        return decision("hold", "wrong-recovery-action")
    if facts.permission == "replace" and (
            not request.release or request.release.operation_id != observation.operation_id
            or not request.admission or request.admission.operation_id != observation.operation_id):
        return decision("hold", "unbound-transfer")
    if facts.permission == "restart" and observation.checkpoint_digest is None:
        return decision("hold", "missing-checkpoint")
    checked = recovery.Observation(observation.observed_at.isoformat(), recovery.State.EXITED)
    bound = replace(request, now=cutoff.isoformat(), checked_identity=True,
                    board_run=identity.board_run, observations=history + (checked,),
                    checkpoint_digest=observation.checkpoint_digest)
    try:
        planned = recovery.plan_recovery(bound)
    except recovery.RecoveryRefused as exc:
        return decision("hold", exc.code)
    if planned.outcome == recovery.Outcome.HOLD:
        return decision("hold", planned.reason)
    return decision("restart" if planned.outcome == recovery.Outcome.RESUME else "replace",
                    "recovery-authorized", planned=planned)
