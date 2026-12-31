"""Rebuild Pulse obligations from trusted observations and managed receipts.

This module has no storage, providers or effects. Providers establish authority,
immutable source revisions, scope and observation coverage before passing facts in.
The Pulse document adapter can establish a reported problem, but a quiet, folded
or partial document cannot establish that the problem cleared.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timedelta
from itertools import groupby
from typing import TYPE_CHECKING

from .surfaces import instant

if TYPE_CHECKING:
    from .hosts.attempt_observation import AttemptExecution, AttemptObservation

EXPECTED_DISPATCH_CONDITION = 'expected-dispatch'
ATTEMPT_OUTCOME_CONDITION = 'attempt-outcome'


@dataclass(frozen=True)
class ReviewSpec:
    """An exact, stable outcome. The authority and instruction are source refs.

    ``scope`` and ``target`` are canonical IDs, resolved by the source provider.
    ``depends_on`` names review IDs. ``supersedes`` names earlier instruction refs
    or review IDs in the same scope. A future outcome requires newly occurring
    evidence, even when the provider discovers old evidence on a later read.
    """

    workspace: str
    run: str
    condition: str
    target: str
    scope: str
    outcome: str
    assignment: str
    authority: str
    issued_at: str
    action: str = ''
    success_test: str = ''
    deadline: str = ''
    lane: str = ''
    depends_on: tuple[str, ...] = ()
    supersedes: tuple[str, ...] = ()
    instruction: str = ''
    future_work: bool = False
    dispatch: bool = False
    role: str = ''

    @property
    def id(self) -> str:
        return 'review:' + _digest((self.workspace, self.run, self.condition,
                                   self.target, self.scope, self.outcome))


@dataclass(frozen=True)
class ReviewEvidence:
    """A provider's observation of an exact success test.

    ``actor`` identifies the author of the assertion, if human-authored. An
    artifact's author need not be the provider that independently verifies it.
    ``at`` is the observation time and ``occurred_at`` is the event time when
    different. ``revision`` identifies immutable source content.
    """

    workspace: str
    run: str
    scope: str
    target: str
    outcome: str
    at: str
    source: str
    met: bool | None
    revision: str = ''
    actor: str = ''
    attempt: str = ''
    authoritative: bool = False
    complete: bool = False
    edited: bool = False
    occurred_at: str = ''
    condition: str = ''
    mechanism: str = ''
    operation_id: str | None = None
    predecessor_operation: str | None = None
    observation_ref: str = ''
    start_ref: str = ''


@dataclass(frozen=True)
class ReviewHold:
    """A provider-confirmed reason to wait for this precise step.

    ``outcome`` names the held step using the same vocabulary as the instruction.
    ``recheck`` is a bounded reporting time. ``lifted_at`` allows a replay to
    recover eligibility when the gate is removed between check-ins.
    """

    workspace: str
    run: str
    scope: str
    target: str
    outcome: str
    at: str
    source: str
    recheck: str
    reason: str
    next_actor: str
    revision: str = ''
    actor: str = ''
    verified: bool = False
    lifted_at: str = ''
    edited: bool = False


@dataclass(frozen=True)
class ReviewCustody:
    """Current authoritative admission observations for a potential dispatch.

    The adapter obtains these from normal scoped admission and provider reads.
    A reservation or launch can be carried as ``attempt`` without proving code
    progress. An explicit complete read is needed to establish an empty slot.
    """

    workspace: str
    run: str
    scope: str
    target: str
    outcome: str
    assignment: str
    at: str
    source: str
    authorized: bool | None = None
    complete: bool = False
    ready: bool | None = None
    held: bool | None = None
    lease_conflict: bool | None = None
    attempt: str = ''
    revision: str = ''


@dataclass(frozen=True)
class ReviewActor:
    """The authenticated managed pass identity, independent of any Pulse viewer."""

    workspace: str
    run: str
    assignment: str
    role: str
    scope: str
    session: str
    generation: int
    slot: str
    actor: str = ''
    repo: str = ''
    issue: int = 0


@dataclass(frozen=True)
class ReviewDelivery:
    id: str
    occurrence: str
    revision: str
    required: bool = False
    state: str = ''
    eligible_at: str = ''
    due: str = ''
    miss_eligible: bool = False


@dataclass(frozen=True)
class ReviewPass:
    actor: ReviewActor
    id: str
    at: str
    items: tuple[ReviewDelivery, ...]
    complete: bool = False
    completed: bool = False
    url: str = ''
    state: str = ''
    completed_at: str = ''


@dataclass(frozen=True)
class ReviewResponse:
    actor: ReviewActor
    finding_id: str
    occurrence: str
    revision: str
    kind: str
    at: str
    proof: str = ''
    did: str = ''
    because: str = ''
    expect: str = ''
    by: str = ''
    recheck: str = ''
    possible_systemic: str = ''
    pass_id: str = ''
    receipt: str = ''
    attempt: str = ''
    published_at: str = ''

    @property
    def checkpoint(self):
        return {'follow': self.by, 'explained': self.recheck}.get(self.kind, '')


@dataclass(frozen=True)
class ReviewFinding:
    id: str
    occurrence: str
    revision: str
    spec: ReviewSpec
    state: str
    evidence: tuple[ReviewEvidence, ...] = ()
    coverage: str = 'unknown'
    response: ReviewResponse | None = None
    action: str = ''
    reason: str = ''
    first_seen: str = ''
    eligible_at: str = ''
    due: str = ''
    verified_at: str = ''
    hold: ReviewHold | None = None
    custody: ReviewCustody | None = None
    dispatch_ready: bool = False
    response_state: str = ''
    missed_passes: tuple[str, ...] = ()
    responses: tuple[ReviewResponse, ...] = ()
    deliveries: tuple[ReviewPass, ...] = ()
    as_of: str = ''
    satisfied_responses: tuple[ReviewResponse, ...] = ()
    historical_misses: tuple[ReviewPass, ...] = ()
    miss_eligible_at: str = ''

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class ReviewRoute:
    workspace: str
    run: str
    assignment: str
    role: str
    scope: str = ''
    reports_to: str = ''
    root: bool = False
    scopes: tuple[str, ...] = ()


@dataclass(frozen=True)
class ReviewException:
    id: str
    finding_id: str
    occurrence: str
    owner: str
    recipient: str
    reason: str
    detail: str = ''
    latest_miss: str = ''


@dataclass(frozen=True)
class ReviewSystemic:
    id: str
    workspace: str
    run: str
    mechanism: str
    lanes: tuple[str, ...]
    findings: tuple[str, ...]
    sources: tuple[str, ...]


_MAX_HOLD = timedelta(hours=24)
_PR_REF = re.compile(r'(?:https://github\.com/([\w.-]+/[\w.-]+)/pull/([1-9]\d*)'
                     r'|(?:pr:)?([\w.-]+/[\w.-]+)#([1-9]\d*))', re.IGNORECASE | re.ASCII)


def review_proof_ref(value: str) -> str:
    """Normalize qualified PR spellings while keeping other proof refs intact."""
    value = value.strip()
    if match := _PR_REF.fullmatch(value):
        repo, number = (match[1], match[2]) if match[1] else (match[3], match[4])
        return f'https://github.com/{repo.casefold()}/pull/{number}'
    return value


def _digest(value) -> str:
    data = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':'))
    return hashlib.sha256(data.encode()).hexdigest()[:24]


def _record_key(record) -> str:
    return _digest(asdict(record))


def _time(value) -> datetime | None:
    try:
        return instant(value)
    except (ValueError, TypeError):
        return None


def _iso(value: datetime | None) -> str:
    return value.isoformat() if value is not None else ''


def _subject(row) -> tuple[str, ...]:
    return row.workspace, row.run, row.scope, row.target, row.outcome


def _get(row, name):
    return row.get(name) if isinstance(row, Mapping) else getattr(row, name, None)


def _pulse_concerns(document, run):
    if _get(document, 'scope') and _get(document, 'workspace'):
        for row in _get(document, 'concerns') or ():
            ident = _get(row, 'id') or ''
            if ident.startswith('hold-review:') and not ident.startswith(f'hold-review:{run}:'):
                continue
            if all(_get(row, key) for key in ('id', 'scope', 'reason')):
                yield row


def _concern_key(row) -> tuple[str, str, str]:
    condition, _, _ = _get(row, 'id').partition(':')
    return condition, _get(row, 'id'), 'review:' + condition


def _expected_dispatch_rows(document, run):
    for row in _get(document, 'expected_dispatches') or ():
        if (_get(row, 'run') == run and (_get(row, 'open') or _get(row, 'missed_at'))
                and all(_get(row, key) for key in ('expectation_id', 'scope', 'repo', 'issued_at', 'due_at'))):
            target = f"{EXPECTED_DISPATCH_CONDITION}:{_get(row, 'repo').casefold()}:{_get(row, 'expectation_id')}"
            yield row, target


def review_specs(document, *, run: str, assignments: Mapping[str, str] | None = None
                 ) -> tuple[ReviewSpec, ...]:
    """Adapt actionable rows from a full PulseV2 or its JSON representation.

    An owner label is presentation data. Only an unambiguous caller-supplied
    assignment can become the responsible managed identity.
    """
    workspace, at = _get(document, 'workspace'), _get(document, 'generated_at')
    if not workspace or not run or not _time(at):
        return ()
    assignments = assignments or {}
    result = []
    for row in _pulse_concerns(document, run):
        condition, target, outcome = _concern_key(row)
        owner = _get(row, 'owner') or ''
        result.append(ReviewSpec(workspace, run, condition, target, _get(row, 'scope'),
                                 outcome, assignments.get(owner, ''), '', at,
                                 action=_get(row, 'action') or '',
                                 success_test='Verify the condition from its source', role=owner))
    condition = EXPECTED_DISPATCH_CONDITION
    for row, target in _expected_dispatch_rows(document, run):
        dispatcher = _get(row, 'dispatcher') or ''
        result.append(ReviewSpec(
            workspace, run, condition, target, _get(row, 'scope'), 'review:' + condition,
            assignments.get(dispatcher, ''), '', _iso(_time(_get(row, 'issued_at'))),
            action=_get(row, 'action') or '', deadline=_iso(_time(_get(row, 'due_at'))),
            success_test='Independently verify the matching dispatch started and made progress',
            role=dispatcher, future_work=True))
    return tuple(sorted(result, key=lambda spec: spec.id))


def review_evidence(document, *, run: str) -> tuple[ReviewEvidence, ...]:
    """Normalize positive observations of problems reported by Pulse.

    Their disappearance supplies no evidence. In particular neither a card
    count nor a PR mentioned in the document proves the instruction's outcome.
    """
    workspace, at = _get(document, 'workspace'), _get(document, 'generated_at')
    if not workspace or not run or not _time(at):
        return ()
    result = []
    for row in _pulse_concerns(document, run):
        condition, target, outcome = _concern_key(row)
        sources = _get(row, 'refs') or ()
        refs = sorted(set(sources))
        revision = _digest((_get(row, 'reason'), refs))
        source = refs[0] if refs else 'pulse:' + target
        if condition == 'hold-review' and sources:
            source = sources[-1]  # the triggering idle report or ruling
            if basis := _get(row, 'review_basis'):
                revision = _digest((target, basis))
        result.append(ReviewEvidence(workspace, run, _get(row, 'scope'), target, outcome,
                                     at, source, False,
                                     revision=revision, authoritative=True, complete=True,
                                     condition=condition))
    condition = EXPECTED_DISPATCH_CONDITION
    for row, target in _expected_dispatch_rows(document, run):
        state = _get(row, 'state')
        refs = _get(row, 'refs') or ()
        progress_ref = _get(row, 'progress_ref')
        progress_at = _iso(_time(_get(row, 'progress_at')))
        recovered = state == 'recovered' and bool(progress_ref and progress_at)
        met = True if recovered else False if state != 'unknown' and _get(row, 'open') else None
        binding = _get(row, 'binding') or ''
        source = progress_ref if recovered else next(iter(refs), 'pulse:' + target)
        revision = _digest((state, _get(row, 'reason'), refs, binding, progress_at))
        result.append(ReviewEvidence(
            workspace, run, _get(row, 'scope'), target, 'review:' + condition,
            at, source, met, revision=revision, attempt=binding, authoritative=True,
            complete=met is not None, occurred_at=progress_at if recovered else '',
            condition=condition))
    return tuple(sorted(result, key=_record_key))


def _wire_string(row, key):
    value = row.get(key)
    return value if isinstance(value, str) else ''


def _wire_actor(binding) -> ReviewActor | None:
    if not isinstance(binding, Mapping):
        return None
    keys = ('workspace', 'run', 'assignment', 'role', 'scope', 'session', 'slot', 'actor',
            'repo')
    values = {key: _wire_string(binding, key) for key in keys}
    generation, issue = binding.get('generation'), binding.get('issue')
    if (not all(values.values()) or type(generation) is not int or generation < 0 or
            type(issue) is not int or issue < 1):
        return None
    return ReviewActor(**values, generation=generation, issue=issue)


def _wire_delivery(row):
    if isinstance(row, Mapping):
        ident = _wire_string(row, 'id') or _wire_string(row, 'finding_id')
        occurrence, revision = _wire_string(row, 'occurrence'), _wire_string(row, 'revision')
        if ident and occurrence and revision:
            return ReviewDelivery(ident, occurrence, revision, row.get('required') is True,
                                  _wire_string(row, 'state'), _wire_string(row, 'eligible_at'),
                                  _wire_string(row, 'due'), row.get('miss_eligible') is True)
    return None


def _rows(value):
    return value if isinstance(value, (tuple, list)) else ()


def _wire_pass(row, actor, *, completed=False, url='', completed_at='', state=''):
    if not isinstance(row, Mapping):
        return None
    ident, at = _wire_string(row, 'id'), _wire_string(row, 'at')
    if not ident or not _time(at):
        return None
    items = tuple(item for raw in _rows(row.get('items')) if (item := _wire_delivery(raw)))
    complete = (row.get('complete') is True and isinstance(row.get('items'), (tuple, list))
                and len(items) == len(row['items']))
    return ReviewPass(actor, ident, at, items, complete,
                      completed or row.get('completed') is True,
                      url or _wire_string(row, 'url'), _wire_string(row, 'state') or state,
                      _wire_string(row, 'completed_at') or completed_at)


def _carried_actor(binding, publishing):
    if binding is None:
        return publishing
    actor = _wire_actor(binding)
    if actor and replace(actor, slot=publishing.slot) == publishing:
        return actor
    return None


def review_records(history: Iterable[Mapping]) -> tuple[tuple[ReviewPass, ...],
                                                        tuple[ReviewResponse, ...]]:
    """Read trusted writer records, either flattened or as checked envelopes.

    The writer authenticates the binding and board permalink before handing an
    envelope here. An unaddressed, malformed or unpublished response provides
    no answer. A valid delivery receipt remains useful without a board post.
    """
    passes, responses = set(), {}
    optional = ('proof', 'did', 'because', 'expect', 'by', 'recheck', 'possible_systemic',
                'attempt')
    for row in history:
        if not isinstance(row, Mapping) or not (actor := _wire_actor(row.get('binding'))):
            continue
        receipt = row.get('receipt', row)
        if not isinstance(receipt, Mapping):
            continue
        url = _wire_string(row, 'url') or _wire_string(receipt, 'url')
        delivered_actor = _carried_actor(receipt.get('binding'), actor)
        if not delivered_actor:
            continue
        managed = _wire_pass(receipt, delivered_actor,
                             completed=row.get('completed') is True and delivered_actor == actor,
                             url=url,
                             completed_at=_wire_string(row, 'completed_at'),
                             state=_wire_string(row, 'state') if delivered_actor == actor else '')
        if not managed:
            continue
        passes.add(managed)
        delivered = defaultdict(set)
        delivered[managed.id].add(managed.actor)
        for earlier in _rows(receipt.get('prior')):
            if not isinstance(earlier, Mapping):
                continue
            prior_actor = _carried_actor(earlier.get('binding'), actor)
            prior = _wire_pass(earlier.get('receipt', earlier), prior_actor) \
                if prior_actor else None
            if prior:
                passes.add(prior)
                delivered[prior.id].add(prior.actor)
        if not url or row.get('completed') is False:
            continue
        for raw in _rows(row.get('responses')):
            if not isinstance(raw, Mapping):
                continue
            ident = _wire_string(raw, 'id') or _wire_string(raw, 'finding_id')
            required = [_wire_string(raw, key) for key in ('occurrence', 'revision', 'kind', 'at')]
            pass_id = _wire_string(raw, 'pass_id') or managed.id
            authors = delivered[pass_id]
            if not ident or not all(required) or len(authors) != 1:
                continue
            answer = ReviewResponse(next(iter(authors)), ident, *required,
                                    **{key: _wire_string(raw, key) for key in optional},
                                    pass_id=pass_id, receipt=url,
                                    published_at=_wire_string(row, 'completed_at'))
            key = replace(answer, receipt='', published_at='')
            if key not in responses or (answer.published_at, answer.receipt) < (
                    responses[key].published_at, responses[key].receipt):
                responses[key] = answer
    return tuple(sorted(passes, key=_record_key)), tuple(sorted(responses.values(), key=_record_key))


def _item_key(row):
    return row.id, row.occurrence, row.revision


def response_delivered(response: ReviewResponse, passes: Iterable[ReviewPass]) -> bool:
    """Validate response shape and the exact authenticated delivery binding."""
    answer_at = _time(response.at)
    actor = response.actor
    if not answer_at or not response.proof or not actor.assignment or actor.actor != actor.assignment:
        return False
    if response.kind == 'fixed':
        valid = bool(response.did)
    elif response.kind == 'explained':
        recheck = _time(response.recheck)
        valid = bool(response.because and recheck and answer_at < recheck <= answer_at + _MAX_HOLD)
    elif response.kind == 'follow':
        by = _time(response.by)
        valid = bool(response.did and response.expect and by and answer_at < by <= answer_at + _MAX_HOLD)
    else:
        valid = False
    if not valid:
        return False
    key = response.finding_id, response.occurrence, response.revision
    return any(managed.actor == response.actor and _time(managed.at) is not None
               and _time(managed.at) <= answer_at
               and (not response.pass_id or managed.id == response.pass_id)
               and any(item.required and _item_key(item) == key for item in managed.items)
               for managed in passes)


def _independent(actor: str, excluded: set[str]) -> bool:
    return not actor or actor.strip().lstrip('@').casefold() not in excluded


def _principal_names(*names):
    return {name.strip().lstrip('@').casefold() for name in names if name}


def _owner_names(spec, answers):
    authors = (answer.actor.actor for answer in answers if answer.actor.assignment == spec.assignment)
    return _principal_names(spec.assignment, spec.role, *authors)


def _fact_source(row):
    # The first visible check-in moves as history ages out. A specific ruling
    # is part of the revision, while a routine replacement receipt is not.
    if row.condition == 'hold-review' and row.met is False and row.revision:
        return row.target
    return row.source


def review_attempt_evidence(
    spec: ReviewSpec, observation: AttemptObservation, *, cutoff: datetime,
    execution: AttemptExecution | None = None, trusted_verifiers: Iterable[str] = (),
    worker_actors: Iterable[str] = (),
) -> ReviewEvidence | None:
    """Join checked attempt facts to a dispatch review's independent outcome.

    The provider resolves the current attempt binding and authenticates both
    sources before calling. A reply, admission, ETA or launch alone cannot
    settle the outcome. The expected-dispatch reducer handles empty slots.
    """
    identity = observation.identity
    issued = _time(spec.issued_at)
    if (spec.condition != ATTEMPT_OUTCOME_CONDITION or not spec.dispatch or not spec.authority
            or not spec.assignment or not identity.attempt or not issued
            or (spec.workspace, spec.run, spec.target) != (identity.workspace, identity.run, identity.target)
            or not issued <= observation.observed_at <= cutoff < observation.valid_until):
        return None

    facts = observation.facts
    met = None
    if (facts.process == 'exited' and facts.relay in ('terminal-failed', 'terminal-empty')
            or facts.process == 'absent' and facts.relay == 'expired-untaken'
            and observation.deadline <= observation.observed_at):
        met = False
    source = observation.source_ref
    actor, occurred_at = '', ''
    excluded = _principal_names(spec.role, spec.assignment, identity.holder, *worker_actors)
    if (met is None and execution and execution.identity == identity
            and execution.revision == observation.head
            and issued <= execution.started_at < execution.progressed_at <= observation.observed_at
            and _principal_names(execution.verifier) <= _principal_names(*trusted_verifiers)
            and _independent(execution.verifier, excluded)
            and source not in (execution.start_ref, execution.progress_ref)):
        met = True
        source = execution.progress_ref
        actor, occurred_at = execution.verifier, _iso(execution.progressed_at)
    return ReviewEvidence(
        spec.workspace, spec.run, spec.scope, spec.target, spec.outcome, _iso(observation.observed_at),
        source, met, revision=observation.source_digest, attempt=identity.attempt, actor=actor,
        authoritative=True, complete=met is not None, occurred_at=occurred_at,
        condition=ATTEMPT_OUTCOME_CONDITION, operation_id=observation.operation_id,
        predecessor_operation=observation.predecessor_operation,
        observation_ref=observation.source_ref,
        start_ref=execution.start_ref if met is True else '')


def _evidence_material(row: ReviewEvidence) -> tuple:
    material = (_fact_source(row), row.revision, row.met, row.actor, row.attempt, row.authoritative,
                row.complete, row.edited, row.occurred_at, row.condition, row.mechanism)
    if row.operation_id or row.predecessor_operation:
        return material + (row.operation_id, row.predecessor_operation, row.observation_ref, row.start_ref)
    return material


def _evidence_time(row: ReviewEvidence) -> datetime | None:
    return _time(row.occurred_at or row.at)


@dataclass(frozen=True)
class _Outcome:
    occurrence: str
    state: str
    evidence: tuple[ReviewEvidence, ...]
    first_seen: datetime
    last_change: datetime
    verified_at: datetime | None = None
    fact_changes: tuple[datetime, ...] = ()
    #: When the last recovery was verified: a duty issued after it belongs to this occurrence.
    since: datetime | None = None


def _outcome(spec, earlier, evidence, answers, now) -> _Outcome:
    """Replay definite recovery and regression; an unread interval proves neither."""
    first_seen = min(instant(row.issued_at) for row in earlier)
    issued = (first_seen if spec.condition in (EXPECTED_DISPATCH_CONDITION, ATTEMPT_OUTCOME_CONDITION)
              else instant(spec.issued_at))
    excluded = _owner_names(spec, answers)
    rows = []
    for row in evidence:
        at, occurred = _time(row.at), _evidence_time(row)
        if (row.authoritative and row.source and at and at <= now and occurred and occurred <= at
                and (not row.condition or row.condition == spec.condition)
                and _independent(row.actor, excluded)
                and (not spec.future_work or occurred >= issued)):
            rows.append(row)
    occurrence = '1'
    verified_at = None
    since = None
    retained = ()
    state = 'unknown'
    last_change = first_seen
    material = ()
    known_facts = set()
    fact_changes = []
    last_attempt_failure = None
    for at, observations in groupby(sorted(rows, key=lambda row: (instant(row.at), _record_key(row))),
                                    key=lambda row: instant(row.at)):
        def eligible(row):
            if (not last_attempt_failure or spec.condition != ATTEMPT_OUTCOME_CONDITION
                    or row.met is not True):
                return True
            failed_at, failed_operations = last_attempt_failure
            # A late observation of an older failure can arrive after a
            # verified successor already progressed. Only the exact successor
            # has this exception. A same-attempt result must postdate failure.
            if (row.operation_id and row.operation_id not in failed_operations
                    and row.predecessor_operation in failed_operations):
                return True
            return (_evidence_time(row) > failed_at
                    and (not failed_operations or row.operation_id in failed_operations))

        unique = {_evidence_material(row): row for row in observations if eligible(row)}
        if not unique:
            continue
        retained = tuple(unique[key] for key in sorted(unique, key=_digest))
        current = tuple(_evidence_material(row) for row in retained)
        if current != material:
            last_change = at
            material = current
        definite = tuple(row for row in retained if not row.edited
                         and (row.met is True or row.met is False and row.complete))
        values = {row.met for row in definite}
        failures = tuple(row for row in definite
                         if row.condition == ATTEMPT_OUTCOME_CONDITION and row.met is False)
        if failures:
            last_attempt_failure = (max(_evidence_time(row) for row in failures),
                                    {row.operation_id for row in failures if row.operation_id})
        facts = {(_fact_source(row), row.revision, row.met, row.attempt, row.occurred_at) for row in definite}
        if facts and facts != known_facts:
            # A first negative read establishes the baseline for a pending step.
            # Losing coverage and then reading the same facts leaves it intact.
            if known_facts or True in values:
                fact_changes.append(at)
            known_facts = facts
        if values == {True, False}:
            state = 'contradicted'
        elif any(row.edited or row.met is None or row.met is False and not row.complete
                 for row in retained):
            state = 'unknown'
        elif values == {True}:
            state = 'verified'
            if not verified_at:
                verified_at = at
        elif values == {False}:
            state = 'still-failing'
            if verified_at:
                occurrence = _digest((occurrence, _iso(verified_at)))
                first_seen, since, verified_at = at, verified_at, None
    return _Outcome(occurrence, state, retained, first_seen, last_change, verified_at,
                    tuple(fact_changes), since)


def _hold_window(spec, holds, answers, outcome, now):
    excluded = _owner_names(spec, answers)
    by_proof = defaultdict(list)
    for hold in holds:
        at, recheck, lifted = _time(hold.at), _time(hold.recheck), _time(hold.lifted_at)
        if (hold.verified and not hold.edited and hold.source and hold.reason and hold.next_actor
                and _independent(hold.actor, excluded) and at and at <= now and recheck
                and at < recheck <= at + _MAX_HOLD and (not hold.lifted_at or lifted and lifted >= at)):
            by_proof[hold.source, hold.revision].append((at, recheck, lifted, hold))
    active = []
    available = outcome.first_seen
    for proof in by_proof.values():
        origin = min(row[0] for row in proof)
        base = min(proof, key=lambda row: (row[0], row[1], _record_key(row[3])))[3]
        end = min(min(recheck, lifted or recheck) for _, recheck, lifted, _ in proof)
        end = next((change for change in outcome.fact_changes if origin < change < end), end)
        if end <= now:
            available = max(available, end)
        else:
            active.append((end, _record_key(base), replace(base, recheck=_iso(end))))
    return (min(active)[2] if active else None), available


def _custody(spec, rows, now):
    seen = [row for row in rows if row.assignment == spec.assignment and row.source
            and _time(row.at) and instant(spec.issued_at) <= instant(row.at) <= now]
    if not seen:
        return None
    latest = max(instant(row.at) for row in seen)
    current = {row for row in seen if instant(row.at) == latest}
    if len(current) == 1:
        return current.pop()
    return None


def _custody_issue(spec, custody):
    if not spec.assignment or spec.dispatch and (not spec.authority or custody and
                                                 custody.authorized is False):
        return 'authority-gap', 'Confirm which assignment has authority for this work'
    if not spec.dispatch:
        return '', ''
    if not custody or not custody.complete or custody.authorized is not True:
        return 'coverage-gap', 'Read current authority, holds, leases and existing attempts'
    if custody.attempt:
        return 'in-custody', 'Check the outcome of the existing attempt'
    if custody.held is True or custody.lease_conflict is True or custody.ready is False:
        return 'blocked', 'Resolve the exact admission blocker or name its next actor'
    if custody.held is not False or custody.lease_conflict is not False or custody.ready is not True:
        return 'coverage-gap', 'Read the exact readiness, hold and lease facts'
    return '', ''


def _revision(spec, outcome, dependencies, hold, custody):
    material = asdict(spec)
    if not spec.authority and not spec.instruction and not spec.future_work:
        del material['issued_at']
    for key in ('depends_on', 'supersedes'):
        material[key] = sorted(set(material[key]))
    guard = asdict(custody) if custody else {}
    guard.pop('at', None)
    return _digest((material, outcome.state, tuple(_evidence_material(row) for row in outcome.evidence),
                    dependencies, asdict(hold) if hold else None, guard))


def _pass_state(row):
    if row.state in ('folded', 'unread', 'unknown'):
        return 'coverage-gap'
    if row.state in ('interrupted', 'failed', 'aborted', 'cancelled'):
        return 'interrupted'
    if row.state == 'running':
        return 'running'
    if not row.completed:
        return 'delivered'
    return 'completed' if row.complete else 'coverage-gap'


def _coverage(finding, passes, *, now, allow_miss, owner=None, required=False, revisit=None):
    owner = finding.spec.assignment if owner is None else owner
    same = [row for row in passes if owner and row.actor.assignment == owner]
    matching = [row for row in same if any(_item_key(item) == _item_key(finding)
                                            and (item.required or not required)
                                            for item in row.items)]
    if not matching:
        return 'coverage-gap' if same else 'unknown', ()
    priority = {'interrupted': 0, 'coverage-gap': 1, 'running': 2, 'delivered': 3, 'completed': 4}
    seen = defaultdict(list)
    for row in matching:
        seen[row.actor.slot].append(row)
    slot_states = []
    eligible = _time(finding.eligible_at)
    due = _time(finding.due)
    missed = []
    for copies in seen.values():
        row = max(copies, key=lambda row: (priority[_pass_state(row)], instant(row.at),
                                           _record_key(row)))
        state = _pass_state(row)
        slot_states.append(state)
        finished = _time(row.completed_at or row.at)
        duty = any(_item_key(item) == _item_key(finding) and item.required for item in row.items)
        if (allow_miss and duty and state == 'completed' and eligible and eligible <= instant(row.at)
                and (not revisit or revisit <= instant(row.at))
                and finished and instant(row.at) <= finished <= now and (not due or due <= now)):
            missed.append((finished, row.id))
    if missed:
        return 'missed', tuple(ref for _, ref in sorted(missed))
    return max(slot_states, key=priority.get), ()


def _historical_misses(finding, answers, holds, now):
    """Replay earlier duties from their own checked pass and answer binding."""
    if finding.state in ('verified', 'superseded'):
        return ()
    misses = {}
    for delivery in finding.deliveries:
        finished = _time(delivery.completed_at)
        if (_pass_state(delivery) != 'completed' or not delivery.url or not finished
                or not instant(delivery.at) <= finished <= now):
            continue
        for item in delivery.items:
            if (item.id, item.occurrence) != (finding.id, finding.occurrence):
                continue
            if (item.revision == finding.revision
                    and delivery.actor.assignment == finding.spec.assignment):
                continue
            eligible, due = _time(item.eligible_at), _time(item.due)
            if (not item.required or not item.miss_eligible or not eligible
                    or eligible > instant(delivery.at) or item.due and (not due or due > now)):
                continue
            for answer in answers:
                if ((answer.revision, answer.pass_id, answer.actor) !=
                        (item.revision, delivery.id, delivery.actor)):
                    continue
                if answer.kind in ('follow', 'fixed'):
                    break
                if answer.kind == 'explained' and any(
                        hold.verified and not hold.edited and hold.source == answer.proof
                        and _time(hold.at) and _time(hold.recheck)
                        and instant(hold.at) <= instant(answer.at)
                        and instant(answer.recheck) <= instant(hold.recheck) for hold in holds):
                    break
            else:
                key = delivery.actor.assignment, delivery.actor.slot
                prior = misses.get(key)
                if prior is None or (finished, delivery.id) < (instant(prior.completed_at), prior.id):
                    misses[key] = delivery
    return tuple(sorted(misses.values(), key=lambda row: (instant(row.completed_at), row.id)))


def _proofs(answer, evidence, *, exact_outcome=None):
    excluded = _principal_names(answer.actor.actor, answer.actor.assignment, answer.actor.role)
    cited = review_proof_ref(answer.proof)
    by_outcome = defaultdict(list)
    for row in evidence:
        if review_proof_ref(row.source) == cited and row.authoritative:
            by_outcome[row.outcome].append(row)
    if exact_outcome is None:
        outcomes = ('reservation', 'launch', 'dispatch-request', 'follow-up')
    else:
        outcomes = (exact_outcome,)
    proven = []
    for outcome in outcomes:
        rows = by_outcome[outcome]
        if not rows:
            continue
        latest = max(instant(row.at) for row in rows)
        current = [row for row in rows if instant(row.at) == latest]
        if all(not row.edited and row.met is True and _independent(row.actor, excluded)
               and (not answer.attempt or row.attempt == answer.attempt) for row in current):
            proven.extend(current)
    return tuple(proven)


def _answer_state(finding, owner_answers, exact, context, now):
    """Return proof status, whether the reporting duty is covered, and next check.

    A checked report can answer this revision without proving its outcome.
    """
    if not owner_answers:
        return '', False, None
    answer = owner_answers[-1]
    answered = instant(answer.at)
    hold = finding.hold
    if answer.kind == 'fixed':
        if finding.state == 'verified' and _proofs(answer, exact, exact_outcome=finding.spec.outcome):
            return 'verified', True, None
        if finding.state == 'still-failing' and exact and instant(exact[0].at) > answered:
            return 'contradicted', False, None
        if answer.revision != finding.revision:
            return 'stale', False, None
        # A missing read cannot verify a repair. Keep it pending for inspection
        # without requiring the same assertion on every wake.
        deadline = _time(finding.spec.deadline)
        return 'reported-fixed', finding.state == 'unknown' and (not deadline or now < deadline), None
    if answer.kind == 'explained':
        same_proof = [instant(row.recheck) for row in owner_answers
                      if row.kind == 'explained' and row.proof == answer.proof]
        accepted = bool(hold and hold.source == answer.proof and instant(hold.at) <= answered
                        and answered < min(same_proof) <= instant(hold.recheck))
        if accepted and now < min(same_proof):
            return 'explained', True, min(same_proof)
        if min(same_proof) <= now:
            return 'recheck-due', False, min(same_proof) if accepted else None
        return 'unverified', False, None

    by = instant(answer.by)
    # A follow-up promises an observation after the answer. An older success
    # can still settle the original condition, but cannot settle this promise.
    if (finding.state == 'verified' and any(_evidence_time(row) > answered for row in exact
                                             if row.met is True and not row.edited
                                             and (not answer.attempt or row.attempt == answer.attempt))):
        return 'verified', True, None
    if answer.revision != finding.revision:
        return 'stale', False, None
    deadline = _time(finding.spec.deadline)
    if deadline and answered < deadline:
        by = min(deadline, by)
    if now >= by:
        return 'follow-due', False, by
    attempted = any(_evidence_time(row) <= answered for row in _proofs(answer, context))
    return 'follow' if attempted else 'unverified', True, by


def _subject_passes(spec, outcome, passes):
    return tuple(row for row in passes if (row.actor.workspace, row.actor.run) ==
                 (spec.workspace, spec.run) and any(
                     item.id == spec.id and item.occurrence == outcome.occurrence for item in row.items))


def _effective_specs(specs, now):
    grouped = defaultdict(list)
    for spec in specs:
        if (all(_subject(spec)) and spec.condition and _time(spec.issued_at)
                and instant(spec.issued_at) <= now):
            grouped[spec.id].append(spec)
    effective = {}
    for ident, history in grouped.items():
        latest = max(instant(spec.issued_at) for spec in history)
        current = {spec for spec in history if instant(spec.issued_at) == latest}
        choices = {(spec.assignment, spec.authority, spec.instruction) for spec in current}
        selected = min(current, key=_record_key)
        effective[ident] = selected, tuple(history), len(choices) > 1
    return effective


def _occurrence_deadline(spec, history, outcome):
    """The first deadline of the current occurrence: a re-post keeps it, a recurrence earns its own."""
    if spec.condition not in (EXPECTED_DISPATCH_CONDITION, ATTEMPT_OUTCOME_CONDITION):
        return spec
    # The first duty issued in this occurrence sets the due time, whether a later re-post
    # moves it earlier or later.
    first = min((row for row in history if _time(row.deadline)
                 and (not outcome.since or instant(row.issued_at) > outcome.since)),
                key=lambda row: (instant(row.issued_at), _time(row.deadline)), default=None)
    original = _time(first.deadline) if first else None
    return replace(spec, deadline=_iso(original)) if original else spec


def _is_superseded(spec, effective):
    for replacement, _, disputed in effective.values():
        if (not disputed and replacement.id != spec.id and replacement.authority
                and replacement.instruction and (spec.workspace, spec.run, spec.scope) ==
                (replacement.workspace, replacement.run, replacement.scope)
                and instant(spec.issued_at) < instant(replacement.issued_at)
                and (spec.id in replacement.supersedes or spec.instruction and
                     spec.instruction in replacement.supersedes)):
            return True
    return False


def reconcile_reviews(specs: Iterable[ReviewSpec], evidence: Iterable[ReviewEvidence], *,
                      now, passes: Iterable[ReviewPass] = (),
                      responses: Iterable[ReviewResponse] = (), holds: Iterable[ReviewHold] = (),
                      custody: Iterable[ReviewCustody] = ()) -> tuple[ReviewFinding, ...]:
    """Reconcile exact outcomes, delivery coverage and due actions as of ``now``.

    Keep input histories across reads. Evidence can be delivered out of order.
    Admission observations inform suggestions; any dispatch must use the normal
    live authority, lease and idempotency guards at the point of execution.
    """
    now = instant(now)
    effective = _effective_specs(specs, now)
    available_passes = []
    for row in set(passes):
        at, completed_at = _time(row.at), _time(row.completed_at)
        if at and at <= now:
            if row.completed_at and (not completed_at or not at <= completed_at <= now):
                row = replace(row, completed=False, url='', state='', completed_at='')
            available_passes.append(row)
    passes = tuple(available_passes)
    evidence_by_subject = defaultdict(list)
    holds_by_subject = defaultdict(list)
    custody_by_subject = defaultdict(list)
    evidence_by_target, answers_by_id = defaultdict(list), defaultdict(list)
    for row in set(evidence):
        evidence_by_subject[_subject(row)].append(row)
        if (_time(row.at) and instant(row.at) <= now and _evidence_time(row)
                and _evidence_time(row) <= instant(row.at)):
            evidence_by_target[_subject(row)[:-1]].append(row)
    for row in set(holds):
        holds_by_subject[_subject(row)].append(row)
    for row in set(custody):
        custody_by_subject[_subject(row)].append(row)
    for row in set(responses):
        answered, published = _time(row.at), _time(row.published_at or row.at)
        if (row.receipt and answered and published and answered <= published <= now
                and response_delivered(row, passes)):
            answers_by_id[row.finding_id].append(row)
    outcomes = {}
    for ident, (spec, earlier, _) in effective.items():
        outcomes[ident] = _outcome(spec, earlier, evidence_by_subject[_subject(spec)],
                                   answers_by_id[ident], now)
    superseded = {ident for ident, (spec, _, _) in effective.items()
                  if _is_superseded(spec, effective)}
    results = []
    for ident, (spec, earlier, disputed) in effective.items():
        outcome = outcomes[ident]
        spec = _occurrence_deadline(spec, earlier, outcome)
        answers = tuple(sorted((answer for answer in answers_by_id[ident]
                                if answer.occurrence == outcome.occurrence),
                               key=lambda answer: (instant(answer.at), _record_key(answer))))
        hold, eligible = _hold_window(spec, holds_by_subject[_subject(spec)], answers, outcome, now)
        admission = _custody(spec, custody_by_subject[_subject(spec)], now)
        dependencies = []
        for dependency in sorted(set(spec.depends_on)):
            required = outcomes.get(dependency)
            if required and dependency not in superseded and required.state == 'verified':
                dependencies.append((dependency, required.occurrence, 'verified'))
                if required.verified_at:
                    eligible = max(eligible, required.verified_at)
            else:
                dependencies.append((dependency, '', 'pending'))
        pending = any(state == 'pending' for _, _, state in dependencies)
        revision = _revision(spec, outcome, dependencies, hold, admission)
        if disputed:
            revision = _digest((revision, 'disputed'))
        state, reason, action = outcome.state, '', spec.action
        guard, guard_action = _custody_issue(spec, admission)
        if ident in superseded:
            state, reason, action = 'superseded', 'Replaced by a newer instruction', ''
        elif outcome.state == 'verified':
            action = ''
        elif disputed or guard == 'authority-gap':
            state = 'authority-gap'
            reason = 'Conflicting assignments' if disputed else 'Authority is missing or denied'
            action = guard_action or 'Resolve the responsible assignment'
        elif outcome.state == 'contradicted':
            reason, action = 'Independent sources disagree', 'Inspect the conflicting evidence'
        elif pending:
            reason, action = 'A prerequisite remains open', 'Verify the prerequisite from its source'
        elif hold:
            reason, action = hold.reason, f'Recheck the hold with {hold.next_actor}'
        elif guard:
            reason, action = guard, guard_action
        elif outcome.state == 'unknown':
            reason = 'Current proof is incomplete'

        deliveries = tuple(sorted(_subject_passes(spec, outcome, passes),
                                  key=lambda row: (instant(row.at), _record_key(row))))
        delivery_basis = min((instant(row.at) for row in deliveries
                              if row.actor.assignment == spec.assignment and any(
                                  item.id == ident and item.occurrence == outcome.occurrence
                                  and item.revision == revision and item.required for item in row.items)),
                             default=outcome.last_change)
        # A fresh independent read reestablishes the condition. An exact older
        # delivery can date when this revision was already visible to the holder.
        # The receipt cannot move the end of a hold or clear a prerequisite.
        eligibility_floor = eligible
        eligible = max(eligibility_floor, min(outcome.last_change, delivery_basis))
        deadline = _time(spec.deadline)
        if hold and not deadline:
            eligible_at = None
        else:
            eligible_at = eligible
        dispatch_ready = bool(spec.dispatch and not pending and not hold and not guard and
                              not disputed and state not in ('superseded', 'contradicted', 'verified')
                              and admission and instant(admission.at) >= max(eligible, outcome.last_change))
        finding = ReviewFinding(ident, outcome.occurrence, revision, spec, state, outcome.evidence,
                                action=action, reason=reason, first_seen=_iso(outcome.first_seen),
                                eligible_at=_iso(eligible_at), due=_iso(deadline),
                                verified_at=_iso(outcome.verified_at) if state == 'verified' else '',
                                hold=hold, custody=admission, dispatch_ready=dispatch_ready,
                                responses=answers, deliveries=deliveries, as_of=_iso(now))
        per_actor = defaultdict(list)
        for answer in answers:
            per_actor[answer.actor.assignment].append(answer)
        context = evidence_by_target[_subject(spec)[:-1]]
        answer_states = {actor: _answer_state(finding, history, outcome.evidence, context, now)
                         for actor, history in per_actor.items()}
        settled = tuple(per_actor[actor][-1] for actor in sorted(per_actor) if answer_states[actor][1])
        owner_answers = per_actor[spec.assignment]
        answer = owner_answers[-1] if owner_answers else None
        response_state, satisfied, recheck = answer_states.get(spec.assignment, ('', False, None))
        if state not in ('verified', 'superseded', 'authority-gap', 'contradicted'):
            if response_state in ('explained', 'follow', 'reported-fixed', 'contradicted'):
                state = response_state
            if response_state == 'contradicted':
                reason, action = 'The reported fix still fails', 'Inspect the response and its proof'
            elif response_state == 'reported-fixed':
                action = 'Verify the reported fix independently'
            elif response_state == 'unverified' and satisfied:
                action = 'Follow-up recorded. Verify the promised outcome'
            elif response_state == 'follow-due':
                action = 'Check the promised outcome and update the next step'
        if recheck:
            # Keep the original deadline on the spec. A late follow-up has
            # its own next check, without retroactively moving that deadline.
            due = min(deadline, recheck) if deadline and instant(answer.at) < deadline else recheck
            finding = replace(finding, due=_iso(due))
        pass_rows = tuple(row for row in passes if (row.actor.workspace, row.actor.run) ==
                          (spec.workspace, spec.run))
        # A known admission blocker still needs an answer to a stated deadline.
        # Without one, only a fully eligible cycle can establish a miss.
        allow_miss = not (satisfied or pending or guard == 'coverage-gap' or
                          state in ('verified', 'superseded', 'authority-gap', 'contradicted') or
                          not deadline and (guard or state == 'unknown') or
                          outcome.state == 'unknown' and spec.condition in
                          (EXPECTED_DISPATCH_CONDITION, ATTEMPT_OUTCOME_CONDITION))
        coverage, missed = _coverage(finding, pass_rows, now=now, allow_miss=allow_miss,
                                     revisit=recheck)
        if coverage == 'missed' and state in ('still-failing', 'unknown'):
            state = 'unanswered'
        history = _historical_misses(finding, answers, holds_by_subject[_subject(spec)], now)
        results.append(replace(finding, state=state, coverage=coverage, response=answer,
                               response_state=response_state, missed_passes=missed,
                               action=action, reason=reason, satisfied_responses=settled,
                               historical_misses=history,
                               miss_eligible_at=_iso(max(eligible_at, recheck) if recheck else eligible_at)
                               if allow_miss and eligible_at else ''))
    return tuple(sorted(results, key=lambda row: (
        row.state not in ('contradicted', 'authority-gap'), row.coverage != 'missed',
        row.state in ('verified', 'superseded'), not bool(row.due), row.due, row.id)))


def _route_parent(route, current, scope):
    by_assignment = [row for row in current if row.assignment == route.reports_to]
    candidates = by_assignment or [row for row in current if row.role == route.reports_to]
    if len(candidates) > 1:
        scoped = [row for row in candidates if scope and scope in (row.scope, *row.scopes)]
        if scoped:
            candidates = scoped
    return candidates


def review_comms_bindings(workspace):
    """A trusted owner login by itself names a viewer, not a check-in deployment."""
    bindings = getattr(getattr(getattr(workspace, "config", None), "comms", None), "bindings", {})
    if set(bindings or {}) == {"owner"}:
        owner = bindings["owner"]
        if (_get(owner, "role") == "owner" and not any(
                _get(owner, key) is not None for key in ("board", "run", "scope", "session",
                                                        "binding_id", "generation", "wake", "reports_to"))):
            return {}
    return bindings or {}


def review_parent(routes: Iterable[ReviewRoute], *, workspace: str, run: str, assignment: str,
                  scope: str = '') -> tuple[ReviewRoute | None, str]:
    """Resolve one parent within the current reporting graph, with cycle checks."""
    current = {row for row in routes if row.workspace == workspace and row.run == run}
    child = [row for row in current if row.assignment == assignment]
    if len(child) != 1 or not assignment:
        return None, 'Missing assignment route' if not child or not assignment else 'Ambiguous assignment route'
    route = child[0]
    if route.root and not route.reports_to:
        return None, ''
    if route.root:
        return None, 'The root assignment also declares a parent'
    parent = None
    seen = {assignment}
    while route.reports_to:
        candidates = _route_parent(route, current, scope)
        if len(candidates) != 1:
            if parent:
                break
            return None, 'Ambiguous reporting parent' if candidates else 'Missing reporting parent'
        route = candidates[0]
        if route.assignment in seen:
            return None, 'Cyclic reporting relationship'
        seen.add(route.assignment)
        if parent is None:
            parent = route
    return (parent, '') if parent else (None, 'Missing reporting parent')


def _exception(finding, recipient, reason, detail='', *, owner='', missed=()):
    owner = owner or finding.spec.assignment
    family = {'repeated-miss': 'missed', 'parent-repeated-miss': 'parent-missed'}.get(reason, reason)
    subject = (finding.id, finding.occurrence, recipient, family)
    if family in ('missed', 'parent-missed') or owner != finding.spec.assignment:
        subject += (owner,)
    ident = 'exception:' + _digest(subject)
    times = _miss_times(finding, owner, missed)
    return ReviewException(ident, finding.id, finding.occurrence, owner,
                           recipient, reason, detail, _iso(times[-1]) if times else '')


def _miss_times(finding, owner, missed):
    return sorted(instant(row.completed_at or row.at) for row in finding.deliveries
                  if row.actor.assignment == owner and row.id in missed and _time(row.completed_at or row.at))


def review_answered(finding, assignment, latest_miss=''):
    """A supervisor can cover their own review, never the holder's duty."""
    after = _time(latest_miss)
    return any(row.actor.assignment == assignment and (not after or instant(row.at) >= after)
               for row in finding.satisfied_responses)


def _supervisor_misses(finding, parent):
    """Visibility is passive unless a checked pass explicitly delivers review duty."""
    misses = _miss_times(finding, finding.spec.assignment, (
        *finding.missed_passes, *(row.id for row in finding.historical_misses)))
    if not misses or not finding.as_of or review_answered(finding, parent.assignment, _iso(misses[-1])):
        return ()
    completed = [row for row in finding.deliveries if row.actor.assignment == parent.assignment
                 and instant(row.at) >= misses[0]]
    answers = [a for a in finding.responses if a.actor.assignment == parent.assignment
               and a.revision == finding.revision and a.kind == 'follow']
    revisit = None
    if answers:
        # A new child omission reopens review even before the promised check.
        answer = answers[-1]
        revisit = min([instant(answer.by)] + [t for t in misses if t > instant(answer.at)])
    _, missed = _coverage(finding, completed, now=instant(finding.as_of), allow_miss=True,
                          owner=parent.assignment, required=True, revisit=revisit)
    return missed


def review_routes(findings: Iterable[ReviewFinding], routes: Iterable[ReviewRoute]
                  ) -> tuple[ReviewException, ...]:
    """Derive stable exception keys. No notices are sent by this function."""
    routes = tuple(routes)
    exceptions = {}
    for finding in findings:
        if finding.state in ('verified', 'superseded'):
            continue
        spec = finding.spec
        parent, gap = review_parent(routes, workspace=spec.workspace, run=spec.run,
                                    assignment=spec.assignment, scope=spec.scope)
        exception = None
        if gap:
            exception = _exception(finding, '', 'routing-gap', gap)
        if exception:
            exceptions[exception.id] = exception
        old_misses = defaultdict(list)
        for delivery in finding.historical_misses:
            old_misses[delivery.actor.assignment].append(delivery.id)
        owner_ids = {*finding.missed_passes, *old_misses.pop(spec.assignment, ())}
        owner_misses = {}
        for delivery in reversed(finding.deliveries):
            if delivery.actor.assignment == spec.assignment and delivery.id in owner_ids:
                owner_misses[delivery.actor.slot] = delivery.id
        owner_misses = tuple(owner_misses.values())
        for owner, missed in old_misses.items():
            previous_parent, previous_gap = review_parent(
                routes, workspace=spec.workspace, run=spec.run, assignment=owner, scope=spec.scope)
            if not previous_parent and not previous_gap:
                continue
            exception = _exception(finding, previous_parent.assignment if previous_parent else '',
                                   'missed' if previous_parent else 'routing-gap',
                                   previous_gap or 'An earlier required review remains unanswered',
                                   owner=owner, missed=missed)
            exceptions[exception.id] = exception
        if parent and (finding.state in ('contradicted', 'authority-gap') or owner_misses):
            reason = finding.state if finding.state in ('contradicted', 'authority-gap') else (
                'repeated-miss' if len(owner_misses) > 1 else 'missed')
            detail = finding.reason
            if owner_misses and not detail:
                detail = 'Change the holder or follow-up mechanism'
            exception = _exception(finding, parent.assignment, reason, detail, missed=owner_misses)
            exceptions[exception.id] = exception
            missed = _supervisor_misses(finding, parent)
            if missed:
                above, above_gap = review_parent(routes, workspace=spec.workspace, run=spec.run,
                                                 assignment=parent.assignment, scope=spec.scope)
                if above or above_gap:
                    reason = ('parent-repeated-miss' if len(missed) > 1 else 'parent-missed') \
                        if above else 'parent-routing-gap'
                    exception = _exception(finding, above.assignment if above else '', reason,
                                           above_gap or 'The responsible supervisor missed review',
                                           owner=parent.assignment, missed=missed)
                    exceptions[exception.id] = exception
    return tuple(exceptions[key] for key in sorted(exceptions))


def _verified_delivered(finding, assignment):
    return any(row.actor.assignment == assignment and _pass_state(row) == 'completed' and any(
        item.id == finding.id and item.occurrence == finding.occurrence
        and (item.state == 'verified' or item.revision == finding.revision) for item in row.items)
               for row in finding.deliveries)


def reviews_for(findings: Iterable[ReviewFinding], routes: Iterable[ReviewRoute], *, workspace: str,
                run: str, assignment: str, mode: str = 'all', fast: bool = False
                ) -> tuple[ReviewFinding, ...]:
    """Project an authorized history to the holder and their direct supervisor."""
    if mode not in ('all', 'fixed', 'pending', 'systemic'):
        raise ValueError(f'unknown Pulse review filter: {mode!r}')
    routes, findings = tuple(routes), tuple(findings)
    escalated = {row.finding_id for row in review_routes(findings, routes)
                 if row.recipient == assignment}
    result = []
    for finding in findings:
        spec = finding.spec
        if (spec.workspace, spec.run) != (workspace, run) or not assignment:
            continue
        parent, _ = review_parent(routes, workspace=workspace, run=run, assignment=spec.assignment,
                                  scope=spec.scope)
        owner = assignment == spec.assignment
        if not (owner or parent and parent.assignment == assignment or finding.id in escalated):
            continue
        fixed_claim = finding.response and finding.response.kind == 'fixed'
        if mode == 'fixed' and not (finding.state in ('verified', 'reported-fixed') or
                                    fixed_claim and finding.response_state == 'contradicted'):
            continue
        if mode == 'pending' and finding.state in ('verified', 'superseded'):
            continue
        if mode == 'systemic' and not (any(row.possible_systemic for row in finding.responses)
                                       or any(row.mechanism for row in finding.evidence)):
            continue
        if fast and finding.state == 'verified' and _verified_delivered(finding, assignment):
            continue
        if fast and not owner and finding.state not in ('verified', 'authority-gap', 'contradicted') \
                and finding.coverage != 'missed' and not finding.historical_misses:
            continue
        result.append(finding)
    return tuple(result)


def systemic_reviews(findings: Iterable[ReviewFinding]) -> tuple[ReviewSystemic, ...]:
    """Group an independently observed mechanism across at least two distinct lanes."""
    groups = defaultdict(list)
    for finding in findings:
        spec = finding.spec
        for row in finding.evidence:
            if (spec.lane and row.mechanism and row.authoritative and row.complete
                    and not row.edited and row.met is False):
                groups[spec.workspace, spec.run, row.mechanism].append((spec.lane, finding.id, row.source))
    result = []
    for (workspace, run, mechanism), group in sorted(groups.items()):
        lanes, ids, sources = (tuple(sorted(set(values))) for values in zip(*group))
        if len(lanes) > 1:
            ident = 'systemic:' + _digest((workspace, run, mechanism))
            result.append(ReviewSystemic(ident, workspace, run, mechanism, lanes, ids, sources))
    return tuple(result)
