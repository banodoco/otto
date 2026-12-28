"""TD-3 closed, exact-subject command decisions. No generic exception flag."""
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
import json
import re

from ...declarations import DecisionEvidence, MissingDecision
from .dispatch_types import frozen, utc
from .dispatch_ports import resolve_actor
from .dispatch_events import plain

COMMON = frozenset({"id", "kind", "version", "task", "gate", "decider",
                    "authority_source", "issued_at", "expires_at", "evidence_refs",
                    "conditions", "revoked", "supersedes"})
SUBJECTS = {
    "no-new-failures": frozenset({"repository", "attempt", "candidate_sha", "run",
        "run_attempt", "workflow", "base_sha", "base_run", "base_attempt", "failure_ids",
        "base_failure_ids"}),
    "forward-proof": frozenset({"repository", "attempt", "candidate_sha", "run",
        "run_attempt", "workflow", "plan_parent", "task_parent", "proof"}),
    "holder-chain": frozenset({"repository", "attempt", "candidate_sha", "run",
        "run_attempt", "proof", "old_attempt", "new_attempt", "old_holder", "new_holder",
        "transfer"}),
    "claims-carried": frozenset({"repository", "attempt", "candidate_sha", "run",
        "run_attempt", "claims_digest", "claim_ids", "receiving_owner", "responsibility"}),
}
GATE_PREFIX = {"no-new-failures": "proof-result/", "forward-proof": "proof-binding/",
               "holder-chain": "proof-author/", "claims-carried": "claims/"}


def claims_digest(claims):
    return sha256(json.dumps(plain(claims), ensure_ascii=False, sort_keys=True,
                            separators=(",", ":")).encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class RunObservation:
    repository: str
    run: str
    attempt: int
    workflow: str
    head: str
    completed: bool
    conclusion: str
    failures: tuple
    check_id: str = ""
    failure_signature: str = ""

    def __post_init__(self):
        object.__setattr__(self, "failures", tuple(self.failures))
        if (type(self.attempt) is not int or self.attempt < 1 or
                type(self.completed) is not bool or not self.run or not self.workflow or
                not isinstance(self.repository, str) or not re.fullmatch(r"[a-z0-9_.-]+/[a-z0-9_.-]+", self.repository) or
                not isinstance(self.head, str) or not re.fullmatch(r"[0-9a-f]{40}", self.head) or
                not isinstance(self.conclusion, str) or not self.conclusion or
                len(set(self.failures)) != len(self.failures) or
                not all(isinstance(t, str) and t for t in self.failures)):
            raise ValueError("invalid run observation")

    @property
    def green(self):
        return self.completed and self.conclusion == "success" and not self.failures

    @property
    def red(self):
        return self.completed and self.conclusion == "failure" and bool(self.failures)


def exact_run(run, repository, head, run_id, attempt, workflow):
    return (isinstance(run, RunObservation) and run.completed and
            (run.repository, run.head, run.run, run.attempt, run.workflow) ==
            (repository, head, run_id, attempt, workflow))


def no_new_failures_subject(task, gate, attempt, candidate, base):
    """Actual completed run observations, not the conclusion of a wrapper."""
    if (not isinstance(candidate, RunObservation) or not candidate.red or
            not isinstance(base, RunObservation) or not base.completed or
            base.repository != candidate.repository or base.workflow != candidate.workflow or
            not (base.green or base.red) or
            not set(candidate.failures) <= set(base.failures)):
        return None
    return {"task": task, "gate": gate, "repository": candidate.repository,
            "attempt": attempt, "candidate_sha": candidate.head, "run": candidate.run,
            "run_attempt": candidate.attempt, "workflow": candidate.workflow,
            "base_sha": base.head, "base_run": base.run, "base_attempt": base.attempt,
            "failure_ids": sorted(candidate.failures), "base_failure_ids": sorted(base.failures)}


def forward_subject(task, gate, attempt, repository, candidate, plan_parent, task_parent,
                    parents, proof_ref):
    if (not isinstance(candidate, RunObservation) or not candidate.completed or
            candidate.repository != repository or tuple(parents) != (plan_parent, task_parent)):
        return None
    return {"task": task, "gate": gate, "repository": repository, "attempt": attempt,
            "candidate_sha": candidate.head, "run": candidate.run, "run_attempt": candidate.attempt,
            "workflow": candidate.workflow, "plan_parent": plan_parent,
            "task_parent": task_parent, "proof": proof_ref}


def match_decision(kind, subject, references, *, invocation, snapshot, manifest, authority):
    """Resolve the current declared kind and exactly one live recorded ruling."""
    declaration = manifest.decision_kinds.get(kind)
    if (kind not in SUBJECTS or not isinstance(subject, Mapping) or
            set(subject) != SUBJECTS[kind] | {"task", "gate"} or declaration is None or
            subject["gate"] not in declaration.allowed_gate_ids or
            not subject["gate"].startswith(GATE_PREFIX[kind])):
        return MissingDecision("no declared exact-subject decision gate")
    scope = snapshot.scope.project_of(subject["task"])
    candidates, inactive = {}, set()
    for ref in references:
        try:
            row = authority.lookup(invocation, ref, snapshot)
            if (not isinstance(row, Mapping) or set(row) != COMMON | SUBJECTS[kind] or
                    row["id"] != ref or row["kind"] != kind or type(row["version"]) is not int or
                    row["version"] != 1 or type(row["revoked"]) is not bool or
                    not all(plain(row[k]) == plain(v) for k, v in subject.items()) or
                    not utc(row["issued_at"]) <= snapshot.identity.observed_at < utc(row["expires_at"])):
                continue
            decider = resolve_actor(snapshot.actors, row["decider"], scope)
            if decider is None or row["decider"] != decider.ref or not row["authority_source"]:
                continue
            # The authority port verifies the declared current deciding role,
            # authentic original evidence, and revocation/supersession.
            if kind in {"no-new-failures", "forward-proof"} and decider.role_ref.rsplit("/", 1)[-1] != "orchestrator":
                continue
            if authority.authorize(invocation, row, snapshot, decider) is not True:
                continue
            evidence = row["evidence_refs"]
            if (not isinstance(evidence, (tuple, list)) or not evidence or
                    len(set(evidence)) != len(evidence) or
                    not all(authority.evidence(invocation, r, row, snapshot) is True for r in evidence) or
                    not isinstance(row["conditions"], (tuple, list)) or
                    not all(authority.conditions(invocation, c, row, snapshot) is True
                            for c in row["conditions"])):
                continue
            if row["revoked"]:
                inactive.add(ref)
            else:
                candidates[ref] = row
                if row["supersedes"]:
                    inactive.add(row["supersedes"])
        except (ValueError, KeyError, TypeError, AttributeError, OSError):
            continue
    active = set(candidates) - inactive
    if len(active) != 1:
        return MissingDecision("missing, conflicting or unverified exact ruling")
    return DecisionEvidence(next(iter(active)))


def decision_rule(kind):
    """Adapter for DT-2 named registrations; caller binds one gate at a time."""
    def evaluate(context, inputs):
        return match_decision(kind, inputs.get("subject"), inputs.get("references", ()),
            invocation=context.invocation, snapshot=context.state["snapshot"],
            manifest=context.state["dispatch_ports"].manifest, authority=inputs["authority"])
    return evaluate
