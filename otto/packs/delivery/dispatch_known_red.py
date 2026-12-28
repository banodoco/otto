"""Known-red register: canonical entries, exact matcher and validity findings (TD-6a).

One entry records one known check/test failure with id, reason, repair owner
and expiry, keyed to explicit (TaskRef, gate, candidate SHA or exact
run+attempt) bindings. A satisfying entry passes only its named gate; the
observed test result itself stays red. This module records no waiver, changes
no proof outcome, and implements neither TD-3 commands nor TD-6b queues:
expired entries open a repair-owner obligation and unowned entries a
register-steward obligation, both surfaced as findings for their consumers.
"""
from collections.abc import Mapping
from dataclasses import dataclass
import re

from .dispatch_types import Finding, canonical_task, utc


_ACTOR = re.compile(r"actor:[^/\s]+/[^/\s]+/[^/\s]+/g[0-9]+")
_ROLE = re.compile(r"role:[^/\s]+(?:/[^/\s]+)?")
_SHA = re.compile(r"[0-9a-f]{4,64}")


def _text(value, field):
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        raise ValueError(f"known-red entry: expected nonempty string for {field}")
    return value


def _valid_owner(value):
    return isinstance(value, str) and (_ROLE.fullmatch(value) or _ACTOR.fullmatch(value))


def valid_owner_ref(value):
    """A repair owner or register steward is a canonical role or actor ref."""
    return _valid_owner(value)


@dataclass(frozen=True)
class KnownRedBinding:
    """One exact subject an entry may satisfy; no wildcards or floating heads."""

    task: str
    gate: str
    candidate_sha: str | None = None
    run: str | None = None
    attempt: int | None = None

    def __post_init__(self):
        canonical_task(self.task)
        _text(self.gate, "gate")
        by_head = self.candidate_sha is not None
        by_run = self.run is not None or self.attempt is not None
        if by_head == by_run:
            raise ValueError("known-red binding requires candidate_sha or exact run+attempt, not both")
        if by_head and not _SHA.fullmatch(_text(self.candidate_sha, "candidate_sha")):
            raise ValueError("known-red binding: candidate_sha must be a full hex SHA")
        if by_run and (not _text(self.run, "run") or type(self.attempt) is not int or self.attempt < 1):
            raise ValueError("known-red binding: run+attempt requires a run id and positive attempt")

    def matches(self, observation):
        if self.task != observation.task or self.gate != observation.gate:
            return False
        if self.candidate_sha is not None:
            return observation.candidate_sha == self.candidate_sha
        return observation.run == self.run and observation.attempt == self.attempt


@dataclass(frozen=True)
class KnownRedEntry:
    id: str
    repository: str
    check_id: str
    test_ids: tuple
    failure_signature: str
    reason: str
    evidence: str
    repair_owner: str | None
    decider: str
    authority_source: str | None
    authority_verified: bool
    created_at: object
    expires_at: object
    revoked: bool
    bindings: tuple
    steward: str | None = None
    source: str = ""

    def __post_init__(self):
        object.__setattr__(self, "test_ids", tuple(self.test_ids))
        object.__setattr__(self, "bindings", tuple(self.bindings))
        object.__setattr__(self, "created_at", utc(self.created_at))
        object.__setattr__(self, "expires_at", utc(self.expires_at))
        for field in ("id", "repository", "check_id", "failure_signature", "reason", "evidence"):
            _text(getattr(self, field), field)
        if not self.test_ids or len(set(self.test_ids)) != len(self.test_ids):
            raise ValueError("known-red entry: test_ids must be a nonempty duplicate-free array")
        for test_id in self.test_ids:
            _text(test_id, "test_ids")
        if self.repair_owner is not None:
            _text(self.repair_owner, "repair_owner")
        if not _ACTOR.fullmatch(self.decider or ""):
            raise ValueError("known-red entry: decider must be a canonical actor ref")
        if self.authority_source is not None:
            _text(self.authority_source, "authority_source")
        if type(self.authority_verified) is not bool or type(self.revoked) is not bool:
            raise ValueError("known-red entry: authority_verified and revoked must be booleans")
        if self.expires_at <= self.created_at:
            raise ValueError("known-red entry: expires_at must follow created_at")
        if not self.bindings:
            raise ValueError("known-red entry: at least one exact binding required")
        for binding in self.bindings:
            if not isinstance(binding, KnownRedBinding):
                raise ValueError("known-red entry: bindings must be KnownRedBinding values")

    @property
    def owned(self):
        return _valid_owner(self.repair_owner)

    def authorized(self, authorized_deciders=None):
        # authority_verified is the trusted register reader's verification
        # result for this decider, never a self-assertion the register text
        # alone can supply to a production consumer.
        return bool(self.authority_verified
                    and (authorized_deciders is None or self.decider in authorized_deciders))


_ENTRY_FIELDS = {"id", "repository", "check_id", "test_ids", "failure_signature", "reason",
                 "evidence", "repair_owner", "decider", "authority_verified", "created_at",
                 "expires_at", "revoked", "bindings"}
_ENTRY_OPTIONAL = {"authority_source", "steward", "source"}


def entry_from_mapping(raw):
    if not isinstance(raw, Mapping):
        raise ValueError("known-red entry must be a table")
    for key in raw:
        if key not in _ENTRY_FIELDS and key not in _ENTRY_OPTIONAL:
            raise ValueError(f"known-red entry: unknown field {key!r}")
    missing = _ENTRY_FIELDS - set(raw)
    if missing:
        raise ValueError(f"known-red entry: missing required field {sorted(missing)[0]!r}")
    bindings = []
    for binding in raw["bindings"]:
        if not isinstance(binding, Mapping):
            raise ValueError("known-red binding must be a table")
        unknown = set(binding) - {"task", "gate", "candidate_sha", "run", "attempt"}
        if unknown:
            raise ValueError(f"known-red binding: unknown field {sorted(unknown)[0]!r}")
        if "task" not in binding or "gate" not in binding:
            raise ValueError("known-red binding: task and gate are required")
        bindings.append(KnownRedBinding(
            binding["task"], binding["gate"], binding.get("candidate_sha"),
            binding.get("run"), binding.get("attempt")))
    return KnownRedEntry(
        raw["id"], raw["repository"], raw["check_id"], raw["test_ids"],
        raw["failure_signature"], raw["reason"], raw["evidence"], raw["repair_owner"],
        raw["decider"], raw.get("authority_source"), raw["authority_verified"],
        raw["created_at"], raw["expires_at"], raw["revoked"], tuple(bindings),
        raw.get("steward"), raw.get("source", ""))


def parse_register(raw):
    """Parse canonical register entries. Structural errors raise; semantic
    validity (owner, expiry, authority, revocation) is reported separately
    by validity_findings so unowned entries still parse."""
    if not isinstance(raw, (list, tuple)):
        raise ValueError("known-red register must be an array of entries")
    return tuple(entry_from_mapping(entry) for entry in raw)


def _conflicted(entries):
    by_id = {}
    for entry in entries:
        by_id.setdefault(entry.id, set()).add(entry)
    return {ident for ident, group in by_id.items() if len(group) > 1}, by_id


def dedupe_register(entries):
    """One canonical entry per id; conflicting duplicates fail closed."""
    conflicted, by_id = _conflicted(entries)
    kept = tuple(next(iter(group)) for ident, group in sorted(by_id.items())
                 if ident not in conflicted)
    return kept, frozenset(conflicted)


def validity_findings(entries, *, now, steward, authorized_deciders=None):
    """One finding per invalid entry. Expired entries belong to their repair
    owner; unowned, malformed-owner, unauthorized and conflicting entries
    belong to the register steward."""
    moment = utc(now)
    if not _valid_owner(steward):
        raise ValueError("known-red register steward must be a canonical actor or role ref")
    kept, conflicted = dedupe_register(entries)
    findings = []
    for ident in sorted(conflicted):
        findings.append(Finding(
            "known-red-conflict", "known-red-register",
            f"conflicting register entries share id {ident!r}", steward,
            "register steward reconciles the conflicting entries", None))
    for entry in kept:
        owner = entry.repair_owner if entry.owned else steward
        if not entry.owned:
            code, detail = "known-red-unowned", "entry has no valid repair owner"
            findings.append(Finding(code, entry.id, detail, steward,
                                    "register steward records a valid repair owner", entry.bindings[0].task))
        elif entry.revoked:
            findings.append(Finding("known-red-revoked", entry.id, "entry is revoked", owner,
                                    "repair owner records an evidence-bearing revision",
                                    entry.bindings[0].task))
        elif not entry.authorized(authorized_deciders):
            findings.append(Finding("known-red-authority", entry.id,
                                    "decider authority is not verified for this entry", steward,
                                    "register steward records an authorized decider ruling",
                                    entry.bindings[0].task))
        elif moment >= entry.expires_at:
            findings.append(Finding("known-red-expired", entry.id,
                                    "entry expired at its exact expiry instant", entry.repair_owner,
                                    "repair owner repairs the failure or records an authorized renewal",
                                    entry.bindings[0].task))
        elif moment < entry.created_at:
            findings.append(Finding("known-red-not-yet-valid", entry.id,
                                    "entry validity has not begun", owner,
                                    "repair owner records an evidence-bearing revision",
                                    entry.bindings[0].task))
    return tuple(findings)


@dataclass(frozen=True)
class KnownRedObservation:
    repository: str
    check_id: str
    test_ids: tuple
    failure_signature: str
    task: str
    gate: str
    candidate_sha: str | None = None
    run: str | None = None
    attempt: int | None = None
    run_completed: bool = True

    def __post_init__(self):
        canonical_task(self.task)
        object.__setattr__(self, "test_ids", tuple(self.test_ids))
        for field in ("repository", "check_id", "failure_signature", "gate"):
            _text(getattr(self, field), field)
        if (self.candidate_sha is None) == (self.run is None and self.attempt is None):
            raise ValueError("known-red observation requires candidate_sha or exact run+attempt")
        if type(self.run_completed) is not bool:
            raise ValueError("known-red observation: run_completed must be boolean")


@dataclass(frozen=True)
class KnownRedResult:
    satisfied: bool
    entry_ids: tuple = ()
    findings: tuple = ()
    covered_ids: tuple = ()
    refused_ids: tuple = ()
    test_result: str = "red"

    def __post_init__(self):
        object.__setattr__(self, "entry_ids", tuple(self.entry_ids))
        object.__setattr__(self, "findings", tuple(self.findings))
        object.__setattr__(self, "covered_ids", tuple(self.covered_ids))
        object.__setattr__(self, "refused_ids", tuple(self.refused_ids))


def evaluate_known_red(entries, observation, *, now, steward, authorized_deciders=None):
    """Match one observed failure against the register exactly.

    Returns satisfying entry IDs and validity findings; a satisfying entry
    passes only its named gate and never reports the test green. An
    unrelated new failure, a different card/gate/repository/head/run, a
    missing run, an expired/unowned/revoked/unauthorized entry, or a
    conflicting duplicate id all refuse.
    """
    moment = utc(now)
    findings = list(validity_findings(entries, now=moment, steward=steward,
                                       authorized_deciders=authorized_deciders))
    if not observation.run_completed:
        findings.append(Finding("known-red-missing-run", observation.check_id,
                                "known-red cannot cover a missing or incomplete run", steward,
                                "register steward supplies the completed run evidence",
                                observation.task))
        return KnownRedResult(False, (), tuple(findings), (), tuple(observation.test_ids))
    kept, _ = dedupe_register(entries)
    invalid = {finding.source for finding in findings}
    satisfied, covered, refused = [], (), tuple(observation.test_ids)
    for entry in kept:
        if entry.id in invalid:
            continue
        if (entry.repository != observation.repository or entry.check_id != observation.check_id
                or entry.failure_signature != observation.failure_signature):
            continue
        if not any(binding.matches(observation) for binding in entry.bindings):
            continue
        entry_covered = tuple(t for t in observation.test_ids if t in entry.test_ids)
        entry_refused = tuple(t for t in observation.test_ids if t not in entry.test_ids)
        if entry_refused:
            # The entry covers only its named failures; a new failure beside
            # them still refuses acceptance (K04).
            if len(entry_covered) > len(covered):
                covered, refused = entry_covered, entry_refused
            continue
        satisfied.append(entry.id)
        covered, refused = entry_covered, ()
    if satisfied:
        return KnownRedResult(True, tuple(satisfied), tuple(findings), covered, ())
    return KnownRedResult(False, (), tuple(findings), covered, refused)


def known_red_decision(context, inputs):
    """DT-2 decision-reader adapter for the `known-red` kind.

    `inputs` carries `entries`, `observation`, `now`, `steward` and optional
    `authorized_deciders`. TD-3 composes this reader into accept; TD-6a
    itself records no waiver and performs no effect.
    """
    from ...declarations import DecisionEvidence, MissingDecision
    result = evaluate_known_red(
        inputs["entries"], inputs["observation"], now=inputs["now"],
        steward=inputs["steward"], authorized_deciders=inputs.get("authorized_deciders"))
    if result.satisfied:
        return DecisionEvidence(",".join(result.entry_ids))
    reasons = "; ".join(sorted({finding.code for finding in result.findings})) or "no exact known-red entry"
    return MissingDecision(f"known-red does not satisfy this gate: {reasons}")
