"""The only bridge between dispatch, DT-2 and HB.

Adapters supply trusted, invocation-scoped observations through named rules.
No board cursor, effect application, host launch or capacity-store mutation is
performed by this module's read path.
"""
from collections.abc import Mapping, Callable
from dataclasses import dataclass, field
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from typing import Protocol

from ...core.board_codec import (BoardFormatError, BoardMessage, board_types,
                                 body_form_registry, format_message, parse_message,
                                 validate_body_form)
from ...core.board_reader import (BoardRead, BoardReadError, ConditionalBoardReader,
                                  default_board_reader, read_board)
from ...core.board_vocabulary import EDIT_CONFLICT, LOGICAL_CONFLICT, UNVERIFIED_ORIGINAL
from ... import effects
from ...declarations import RuleRegistry, RuleEntry, StateRead, DecisionEvidence, MissingDecision
from .dispatch_config import load_manifest
from .dispatch_events import FormError, parse_payload
from .dispatch_types import (
    ActorBinding, ActorKey, BoardBinding, BoardCoverage, CapacityObservation,
    Card, DispatchIdentity, EventEvidence, NativeRef, EventRef, Finding,
    ScopeGraph, frozen, utc,
)


@dataclass(frozen=True)
class CardObservation:
    identity: DispatchIdentity
    scope: ScopeGraph
    cards: tuple[Card, ...]
    decision_stamps: tuple = ()
    initial_status: str = "unheld"

    def __post_init__(self):
        object.__setattr__(self, "cards", tuple(self.cards))
        object.__setattr__(self, "decision_stamps", frozen(self.decision_stamps))


@dataclass(frozen=True)
class AuthorityGrant:
    actor: ActorKey
    scope: str
    kind: str
    subject: object
    authority_ref: str
    task: str | None = None
    attempt: str | None = None
    event_ref: EventRef | None = None
    payload_digest: str | None = None

    def __post_init__(self):
        object.__setattr__(self, "subject", frozen(self.subject))


@dataclass(frozen=True)
class EvidenceGrant:
    """Trusted adapter result for an exact purpose and subject."""
    ref: str
    purpose: str
    scope: str
    subject: object
    actor: ActorKey | None = None
    task: str | None = None
    attempt: str | None = None
    event_ref: EventRef | None = None
    payload_digest: str | None = None

    def __post_init__(self):
        object.__setattr__(self, "subject", frozen(self.subject))


class AuthorityPort(Protocol):
    def authorize(self, invocation, event, scope: str) -> AuthorityGrant | None: ...
    def condition_authority(self, invocation, condition: Mapping) -> Mapping | None: ...
    def condition_evidence(self, invocation, evidence_ref: str) -> Mapping | None: ...
    def condition_predicate(self, invocation, predicate: str, condition: Mapping) -> bool: ...


class ProofPort(Protocol):
    def evidence(self, invocation, ref: str, purpose: str, event, scope: str) -> EvidenceGrant | None: ...
    def closure(self, invocation, card, event) -> EvidenceGrant | None: ...


@dataclass(frozen=True)
class ProofPortAdapter:
    """Consumer of the workspace's verified proof and closure evidence."""
    evidence: Callable
    closure: Callable
    run: Callable
    proof: Callable


@dataclass(frozen=True)
class PromotionPort:
    """Exact registered workspace ref effects and readbacks; never a Git implementation."""
    select: Callable
    prepare: Callable
    readback: Callable
    post_no_effect: Callable


@dataclass(frozen=True)
class DecisionAuthorityPort:
    """Trusted, invocation-local recorded decision and authority adapters.

    The workspace verifies original board provenance and the current scoped
    deciding role. It returns no record on incomplete, disputed or stale
    evidence. The consumer additionally matches the closed exact subject.
    """
    lookup: Callable
    authorize: Callable
    evidence: Callable
    conditions: Callable


def command_port(ports, invocation, name, expected):
    binding = ports.manifest.bindings.get(name)
    factory = ports.rules.get(binding)
    if not callable(factory):
        raise ValueError(f"unbound dispatch command port: {name}")
    value = factory(invocation)
    if not isinstance(value, expected):
        raise ValueError(f"unverified dispatch command port: {name}")
    return value


class CapacityObservationPort(Protocol):
    def observe_capacity(self, invocation, pool_ref: str,
                         board_frontiers: Mapping) -> CapacityObservation: ...


@dataclass(frozen=True)
class HealthObservation:
    """HB-4 health input for dispatch views, normalized from one report.

    ``coverage`` is ``complete`` only when HB-4 measured every applicable
    signal; ``partial``, ``unavailable`` and any unevaluable quiet signal
    stay explicit unknowns and never read as a healthy empty board.
    ``findings`` are HB-4 finding dicts (signal/subject/coverage/…).
    """
    coverage: str
    findings: tuple = ()
    unevaluable_signals: tuple = ()
    roster: tuple = ()
    errors: tuple = ()

    def __post_init__(self):
        if self.coverage not in {"complete", "partial", "unavailable", "unknown"}:
            raise ValueError("unknown health coverage")
        for name in ("findings", "unevaluable_signals", "roster", "errors"):
            object.__setattr__(self, name, frozen(getattr(self, name)))

    @property
    def quiet_unknown(self):
        return self.coverage != "complete" or "quiet" in self.unevaluable_signals


class HealthPort(Protocol):
    def observe_health(self, invocation) -> HealthObservation: ...


def health_observation_from_report(report):
    """Normalize one landed HB-4 ``board_health`` report dict; no HB-4
    calculation is copied or recomputed here."""
    if not isinstance(report, Mapping):
        return HealthObservation("unavailable", errors=("HB-4 health report is not a mapping",))
    coverage = report.get("coverage")
    if coverage not in {"complete", "partial"}:
        coverage = "partial" if coverage else "unknown"
    return HealthObservation(coverage,
        tuple(report.get("findings", ())), tuple(report.get("unevaluable_signals", ())),
        tuple(report.get("roster", ())), tuple(report.get("errors", ())))


class HB4HealthPort:
    """Adapt a workspace-supplied producer of landed HB-4 health reports.

    The producer owns board observation (HB-2a/HB-4); this adapter only
    normalizes its report. A producer failure is an unavailable
    observation, never a healthy result.
    """
    def __init__(self, report_for):
        self._report_for = report_for

    def observe_health(self, invocation):
        try:
            return health_observation_from_report(self._report_for(invocation))
        except Exception as exc:  # HB-4 refusal stays explicit unknown coverage.
            return HealthObservation("unavailable", errors=(str(exc),))


@dataclass(frozen=True)
class SlotFact:
    """One declared HB-3 slot occurrence for an exact binding generation.

    ``latest_expected`` is ``scheduled_for`` plus HB-3's measured expected
    delay when a measurement is supplied; without one it stays ``None``
    (unknown), never an invented bound, so elapsed-opportunity counting
    stays unknown rather than healthy-empty.
    """
    binding_id: str
    generation: int
    slot_id: str
    scheduled_for: object
    latest_expected: object | None
    schedule_version: str


class HostSchedulePort(Protocol):
    """Consume HB-3's one slot table by reference (TD-2a binding)."""
    def plan(self, binding): ...
    def slots_between(self, binding, start, end, expected_delay=None): ...


class HB3SchedulePort:
    """Adapt landed HB-3 ``otto.hosts.schedule.plan_schedule`` unchanged.

    The workspace supplies the one declared slot table once; every
    cadence fact (due minutes, timezone, schedule version, launch
    prompt) comes from HB-3's ``SchedulePlan``. This adapter authors no
    schedule, copies no minutes into dispatch configuration and installs
    nothing. Slot occurrences are enumerated arithmetically from the
    plan's declared hourly due minutes; HB-3 landed code ships no
    measured expected-delay API, so ``latest_expected`` is present only
    when the caller supplies the measured delay.
    """
    def __init__(self, table):
        self._table = table

    def plan(self, binding):
        from ...hosts.schedule import plan_schedule
        return plan_schedule(binding, self._table)

    def slots_between(self, binding, start, end, expected_delay=None):
        from datetime import timedelta
        from zoneinfo import ZoneInfo
        plan = self.plan(binding)
        tz = ZoneInfo(plan.timezone)
        start_utc, end_utc = utc(start), utc(end)
        facts, seen = [], set()
        bucket = start_utc.astimezone(tz).replace(
            minute=0, second=0, microsecond=0, tzinfo=None) - timedelta(hours=1)
        last = end_utc.astimezone(tz).replace(
            minute=0, second=0, microsecond=0, tzinfo=None) + timedelta(hours=1)
        while bucket <= last:
            for minute in plan.due_minutes:
                local = datetime(bucket.year, bucket.month, bucket.day,
                                 bucket.hour, minute, tzinfo=tz)
                scheduled = utc(local)
                if scheduled in seen or not start_utc <= scheduled <= end_utc:
                    continue
                seen.add(scheduled)
                slot_id = f"{plan.binding_id}/{scheduled.isoformat().replace('+00:00', 'Z')}"
                latest = scheduled + expected_delay if expected_delay is not None else None
                facts.append(SlotFact(plan.binding_id, plan.generation, slot_id,
                                      scheduled, latest, plan.schedule_version))
            bucket += timedelta(hours=1)
        return tuple(sorted(facts, key=lambda f: f.scheduled_for))


class CommandSchedule:
    """One command's declared HB slot table, snapshot and observation clock.

    The named cadence reader supplies HB-3's normalized table (the same
    shape used by host schedule). An optional row-level slot_lateness_minutes
    is the measured bound supplied by that source, as in HB health; it is
    not a dispatch setting. Missing or conflicting binding/bound evidence
    is unknown for that actor, without hiding other actors' known slots.
    """
    def __init__(self, snapshot, window, table):
        self.snapshot, self.window = snapshot, window
        self.table = table
        self.port = HB3SchedulePort(table) if table is not None else None
        self.events = {event.ref: event for event in snapshot.events}
        # Never restart an older obligation at a rolling window boundary.
        self.start = min((window.start, *(e.evidence.created_at for e in snapshot.events)))
        self._slots = {}

    def _anchor(self, state):
        if state.phase == "proof" and state.proof is not None:
            return state.proof.evidence.created_at
        if state.phase == "released":
            return max((e.evidence.created_at for e in self.snapshot.events
                        if e.task == state.task and e.kind == "released"), default=None)
        if state.phase == "unheld":
            return None
        ref = state.instruction if state.phase == "resume-waiting" else state.current_stop
        if ref is not None:
            event = self.events.get(ref)
            return event.evidence.created_at if event is not None else None
        if state.phase in {"blocked", "proof", "resume-waiting"}:
            return None
        return state.reservation.evidence.created_at if state.reservation else None

    @staticmethod
    def _matches_role(key, role):
        return key is not None and (key.role_ref == role or
            key.role_ref.rsplit("/", 1)[-1] == role.removeprefix("role:"))

    def _actor_slots(self, key, start):
        from datetime import timedelta
        from types import SimpleNamespace
        if self.port is None:
            return None
        actors = [a for a in self.snapshot.actors if a.key == key]
        if len(actors) != 1:
            return None
        actor = actors[0]
        rows = [r for r in self.table["slots"]
                if r.get("run") == self.snapshot.identity.run
                and r.get("role") == actor.header_role
                and r.get("session") == actor.header_session
                and r.get("generation") == key.binding_generation]
        if len(rows) != 1:
            return None
        row = rows[0]
        minutes = row.get("slot_lateness_minutes")
        if minutes is not None and (type(minutes) is not int or minutes < 0):
            return None
        binding = SimpleNamespace(actor=actor.header_role, run=self.snapshot.identity.run,
                                  binding_id=row.get("binding_id"), session=actor.header_session,
                                  generation=key.binding_generation)
        try:
            delay = timedelta(minutes=minutes) if minutes is not None else None
            if ("schedule_version" in row
                    and self.port.plan(binding).schedule_version != row["schedule_version"]):
                return None
            facts = self.port.slots_between(binding, start, self.window.end, expected_delay=delay)
        except (ValueError, TypeError, KeyError, AttributeError, OSError, OverflowError):
            return None
        return facts, delay

    def _count(self, key, since):
        from .dispatch_holders import elapsed_opportunities
        if key is None or since is None or since > self.window.end:
            return None
        start = min(self.start, since)
        cache_key = (key, start)
        if cache_key not in self._slots:
            self._slots[cache_key] = self._actor_slots(key, start)
        observation = self._slots[cache_key]
        if observation is None:
            return None
        slots, delay = observation
        count = elapsed_opportunities(slots, since=since, observe_at=self.window.end)
        return count if delay is not None else None

    def next_mover_counts(self):
        return {task: self._count(state.next_mover, self._anchor(state))
                for task, state in self.snapshot.tasks.items()
                if state.next_mover is not None and
                "orchestrator" in state.next_mover.role_ref and state.lifecycle != "done"}

    def deadline_count(self, role, scope, subject, opened_at, label):
        """Count the declared deadline role, not the queue owner or a tick."""
        state = self.snapshot.tasks.get(subject) if isinstance(subject, str) else None
        if state is not None and label == "ORCHESTRATOR NEXT MOVER":
            opened_at = self._anchor(state)
        if state is not None and self._matches_role(state.next_mover, role):
            return self._count(state.next_mover, opened_at)
        graph = self.snapshot.scope
        candidates = [actor.key for actor in self.snapshot.actors
                      if self._matches_role(actor.key, role)
                      and any(bound == scope or
                              (bound in graph.scopes and scope in graph.descendants(bound))
                              for bound in actor.scopes)]
        return self._count(candidates[0], opened_at) if len(candidates) == 1 else None


def read_command_schedule(registry, manifest, invocation, snapshot, window):
    """Read the declared cadence source once, only for queue/pulse commands."""
    cadence = manifest.other.get("cadence")
    if cadence is None:
        # Legacy workspaces need not declare a cadence, but no deadline can
        # be proved from an absent declaration.
        return CommandSchedule(snapshot, window, None)
    if window.end != snapshot.identity.observed_at:
        raise ValueError("schedule coverage unknown: command and snapshot clocks differ")
    reader = registry.readers.get(cadence.slot_table)
    if reader is None:
        raise ValueError(f"schedule coverage unknown: {cadence.slot_table!r} is not registered")
    try:
        table = reader.func(invocation)
    except Exception as exc:
        raise ValueError(f"schedule coverage unknown: {cadence.slot_table!r} is unreadable") from exc
    if isinstance(table, StateRead):
        table = table.values
    if (not isinstance(table, Mapping) or not isinstance(table.get("slots"), (tuple, list))
            or any(not isinstance(row, Mapping) for row in table["slots"])):
        raise ValueError("schedule coverage unknown: invalid declared HB slot table")
    # Normalize the declared rows to HB-3's existing input shape, never
    # infer minutes or manufacture a latency bound.
    rows = [dict(row) for row in table["slots"]]
    for row in rows:
        if isinstance(row.get("due_minutes"), tuple):
            row["due_minutes"] = list(row["due_minutes"])
    table = {**table, "slots": rows}
    return CommandSchedule(snapshot, window, table)


def bind_capacity_store(registry, factory, *, name="dispatch.capacity-store", context_for=None):
    """Register the TD-2b observer through TD-7's existing named binding.

    Call from the trusted workspace rules factory before bind_dispatch_rules.
    A factory supplies the verified coordinator for this invocation; neither
    registration nor the read adapter provisions or writes its stores.
    """
    from .dispatch_capacity import CapacityStore

    if not isinstance(registry, RuleRegistry):
        raise ValueError("capacity store requires DT-2 RuleRegistry")
    if not callable(factory) and not isinstance(factory, CapacityStore):
        raise ValueError("capacity store requires a verified store/factory")
    readers = dict(registry.readers)
    names = (name, "dispatch.admission-context") if context_for is not None else (name,)
    if len(set(names)) != len(names) or any(
            key in coll for key in names for coll in
            (registry.readers, registry.predicates, registry.effects, registry.decisions)):
        raise ValueError("duplicate capacity/admission registration")

    class Observer:
        def __init__(self, invocation):
            self.invocation, self.store, self.error = invocation, None, None

        def observe_capacity(self, invocation, pool_ref, board_frontiers):
            if invocation is not self.invocation:
                return CapacityObservation(pool_ref, None, None, None, None, "unavailable",
                                           errors=("observer invocation mismatch",))
            if self.store is None and self.error is None:
                try:
                    value = factory(invocation) if callable(factory) else factory
                    if not isinstance(value, CapacityStore):
                        raise ValueError("capacity store factory returned no verified store")
                    self.store = value
                except (OSError, ValueError, TypeError, AttributeError) as exc:
                    self.error = str(exc)
            if self.store is None:
                return CapacityObservation(pool_ref, None, None, None, None, "unavailable",
                                           errors=(self.error or "coordinator unavailable",))
            return self.store.observe_capacity(invocation, pool_ref, board_frontiers)

    readers[name] = RuleEntry(Observer, source="dispatch.capacity")
    if context_for is not None:
        if not callable(context_for):
            raise ValueError("admission context must be a trusted invocation reader")
        def context_reader(invocation):
            from .dispatch_admission import AdmissionContext
            value = context_for(invocation)
            if not isinstance(value, AdmissionContext):
                raise ValueError("admission context unavailable")
            return StateRead(frozen({"context": value}))
        readers["dispatch.admission-context"] = RuleEntry(context_reader, source="dispatch.capacity")
    return RuleRegistry(frozen(readers), registry.predicates, registry.effects, registry.decisions)


@dataclass(frozen=True)
class DispatchPorts:
    manifest: object
    read_cards: Callable
    read_actors: Callable
    read_boards: Callable
    read_authority: Callable
    read_proofs: Callable
    observe_board: Callable
    prepare_board_post: Callable
    capacity_observer: CapacityObservationPort | None = None
    read_retained: Callable = lambda invocation: ()
    rules: Mapping = field(default_factory=dict)
    extra_types: Mapping = field(default_factory=dict)
    fresh_factory: Callable | None = None

    def __post_init__(self):
        object.__setattr__(self, "extra_types", frozen(self.extra_types))
        object.__setattr__(self, "rules", frozen(self.rules))

    def fresh_for(self, invocation):
        """Obtain fresh invocation-local ports, never reuse a preview HB memo.

        The trusted registered factory creates the HB reader and binds the
        capacity observer to this invocation. An unavailable factory is
        an unknown observation, not permission to reuse old ports.
        """
        if not callable(self.fresh_factory):
            raise ValueError("fresh dispatch ports factory is not bound")
        fresh = self.fresh_factory(invocation)
        if (not isinstance(fresh, DispatchPorts) or fresh is self
                or fresh.observe_board == self.observe_board):
            raise ValueError("fresh dispatch ports did not renew the board reader")
        prior_hb = getattr(self.observe_board, "__self__", None)
        current_hb = getattr(fresh.observe_board, "__self__", None)
        if isinstance(current_hb, HBPort):
            reader = current_hb.reader
            if (isinstance(prior_hb, HBPort) and reader is prior_hb.reader
                    or isinstance(reader, ConditionalBoardReader) and reader.stats["requests"]):
                raise ValueError("fresh dispatch ports reused a board reader")
        return fresh


class HBPort:
    """Adapt HB's existing read/post APIs without adding another transport."""
    def __init__(self, reader, extra_types, forms, *, receipt_policy=None):
        self.reader = reader
        self.extra_types = frozen(extra_types)
        self.forms = forms
        self.receipt_policy = receipt_policy
        validate_board_forms(forms, extra_types)

    def observe(self, binding):
        return read_board(
            self.reader, repository=binding.repository, root_issue=binding.root_issue,
            run=binding.run, logical_board=binding.logical_board,
            recipient_role=binding.recipient_role, recipient_session=binding.recipient_session,
            trusted_authors=binding.trusted_authors, extra_types=self.extra_types,
            actionable_types=self.forms.board_types, informational_types={"STATUS", "ACK"} - self.forms.board_types,
            receipt_policy=self.receipt_policy,
        )

    def prepare(self, binding, message, sender):
        return effects.post_message(binding.repository, binding.root_issue, message,
                                    run=binding.run, actor=sender.header_role,
                                    actor_session=sender.header_session,
                                    extra_types=self.extra_types)


def validate_board_forms(forms, extra_types):
    registered = board_types(extra_types)
    presence = body_form_registry(extra_types)
    for name in forms.board_types:
        if name not in registered:
            raise FormError("/forms/board_type", f"HB board type {name!r} is not registered")
        if name in presence and presence[name].required_fields != ("payload",):
            raise FormError("/forms/board_type", f"{name!r}: HB presence form must require payload")


def resolve_actor(bindings, label, scope=None):
    """Aliases are trusted record bindings, never inferred from text."""
    matches = {b.key for b in bindings if isinstance(b, ActorBinding)
               and label in (b.key.ref, *b.aliases)
               and (scope is None or scope in b.scopes)}
    return next(iter(matches)) if len(matches) == 1 else None


def resolve_sender(bindings, message, provider_author, actor_label, scope):
    key = resolve_actor(bindings, actor_label, scope)
    matches = [b for b in bindings if b.key == key and scope in b.scopes
               and b.provider_author == provider_author
               and b.header_role == message.from_role and b.header_session == message.from_session]
    return matches[0] if len(matches) == 1 else None


def resolve_addressee(bindings, message, role, scope):
    matches = [b for b in bindings if b.key.role_ref == role and scope in b.scopes
               and b.header_role == message.to_role and b.header_session == message.to_session]
    return matches[0] if len(matches) == 1 else None


def read_wire_payload(forms, message, extra_types):
    # HB's last presence gate runs unchanged. A type without an authored
    # presence form uses the direct JSON object (the E13 native wire).
    fields = validate_body_form(message, extra_types=extra_types)
    if fields is not None:
        if set(fields) != {"payload"}:
            raise FormError("/payload", "expected only the canonical payload field")
        body = fields["payload"]
    else:
        body = message.body
        # Direct JSON reservations may carry an exact canonical JSON line
        # followed by a blank line and opaque prose. Preserve the existing
        # strict whole-body parser for all other messages and old wire forms.
        try:
            return forms.validate(message.message_type, parse_payload(body))
        except FormError:
            typed, sep, note = body.partition("\n\n")
            if not sep or not note:
                raise
            checked = forms.validate(message.message_type, parse_payload(typed))
            if checked["kind"] != "reserved" or forms.render(message.message_type, checked) != typed:
                raise
            return checked
    return forms.validate(message.message_type, parse_payload(body))


def render_dispatch_body(ports, message_type, payload, *, note=""):
    """One exact wire body for preparation and safe-send identity."""
    body = ports.manifest.forms.render(message_type, payload)
    if not isinstance(note, str) or (note and payload["kind"] != "reserved"):
        raise FormError("/note", "only reservations may append opaque note text")
    if message_type in body_form_registry(ports.extra_types):
        body = "payload: " + body
    return body + ("\n\n" + note if note else "")


def prepare_dispatch_post(ports, binding, message_type, payload, sender, *,
                          to_role, to_session, reply_to=None, note=""):
    """Check all closed fields and envelope identity BEFORE board port call.

    The return is HB's prepared effect; only the owning DT transition may
    apply it. No provider or board invocation is used to validate malformed
    typed input.
    """
    body = render_dispatch_body(ports, message_type, payload, note=note)
    if payload["run"] != binding.run:
        raise FormError("/run", "does not match the authorized board run")
    if payload["actor"] not in (sender.key.ref, *sender.aliases):
        raise FormError("/actor", "does not match the trusted sender")
    if sender.provider_author not in binding.trusted_authors:
        raise FormError("/actor", "sender is not bound to this board")
    scope = payload.get("scope")
    if scope is None:
        scope = "project:" + payload["task"].split("/", 1)[0][5:]
    if scope not in (binding.scope, *binding.allowed_descendants) or scope not in sender.scopes:
        raise FormError("/scope" if "scope" in payload else "/task", "outside board or actor authority scope")
    message = BoardMessage(
        run=binding.run, message_id=payload["event_id"], from_role=sender.header_role,
        from_session=sender.header_session, to_role=to_role, to_session=to_session,
        message_type=message_type, reply_to=reply_to, body=body,
    )
    # Validate envelope before the port; the real HB port still validates
    # independently as the final gate.
    format_message(message, extra_types=ports.extra_types)
    return ports.prepare_board_post(binding, message, sender)


def observe_board(ports, binding):
    try:
        result = ports.observe_board(binding)
        if not isinstance(result, BoardRead):
            raise ValueError("HB did not return BoardRead")
        coverage = BoardCoverage(binding.logical_board, result.segments,
                                 result.proposed_scan, result.complete, result.coverage)
        return result.messages, coverage, None
    except (BoardReadError, OSError, ValueError) as exc:
        return (), BoardCoverage(binding.logical_board, (), {}, False, {"error": str(exc)}), str(exc)


def original_evidence(binding, comment):
    """Check HB provider provenance against the exact observed bytes.

    An edited or unverifiable observation is never reconstructed as a
    verified original. This also applies when HB classified the comment as
    addressed to another session (dispatch is a logical-board reader, not
    the per-recipient wake consumer).
    """
    msg, p = comment.message, comment.provenance
    if msg is None or p is None or p.status != "verified_original":
        return None
    if comment.classification in {EDIT_CONFLICT, UNVERIFIED_ORIGINAL, LOGICAL_CONFLICT}:
        return None
    actual = sha256(comment.body.encode("utf-8")).hexdigest()
    if (p.repository != binding.repository or p.segment_issue != comment.segment_issue
            or p.comment_id != comment.comment_id or p.author != comment.author
            or p.digest != comment.digest or actual != comment.digest
            or p.author not in binding.trusted_authors):
        return None
    try:
        created = utc(p.created_at)
        if utc(p.updated_at) != created:
            return None
    except (ValueError, TypeError):
        return None
    return EventEvidence(EventRef(binding.logical_board, msg.message_id),
                         NativeRef(binding.repository, comment.segment_issue, comment.comment_id),
                         created, p.author, actual, comment.body, p.status, msg.reply_to)


def read_retained_evidence(binding, evidence, extra_types):
    """Only prior verified observation bytes retained by the consumer."""
    if (not isinstance(evidence, EventEvidence) or evidence.provenance != "verified_original"
            or evidence.ref.logical_board != binding.logical_board
            or evidence.native.repository != binding.repository
            or evidence.provider_author not in binding.trusted_authors
            or sha256(evidence.body.encode("utf-8")).hexdigest() != evidence.digest):
        return None
    try:
        msg = parse_message(evidence.body, extra_types=extra_types)
    except BoardFormatError:
        return None
    if msg.run != binding.run or msg.message_id != evidence.ref.event_id or msg.reply_to != evidence.reply_to:
        return None
    return msg


def _func(value):
    return value.func if isinstance(value, RuleEntry) else value


def bind_dispatch_rules(workspace, registry, *, hb_reader=None, read_retained=lambda invocation: ()):
    """Called by the workspace's existing DT-2 rules factory.

    No DT loader edit. The opt-in registers one invocation reader and
    predicates/condition decision reader over that snapshot, not another
    runner. Consumers of the snapshot do not call any input port again.
    """
    registration = workspace.config.dispatch
    if registration is None:
        return registry
    if not isinstance(registry, RuleRegistry):
        raise ValueError("dispatch requires DT-2 RuleRegistry")
    manifest = load_manifest(workspace.root / registration.manifest,
                             display_path=registration.manifest)
    if hb_reader is not None and not callable(hb_reader):
        raise ValueError("hb_reader must be an invocation-local reader factory")
    extra_types = workspace.config.board_type_extensions
    validate_board_forms(manifest.forms, extra_types)
    readers, predicates = dict(registry.readers), dict(registry.predicates)
    effects, decisions = dict(registry.effects), dict(registry.decisions)
    from .dispatch_state import (read_dispatch, task_ready_predicate, actor_predicate,
                                 capacity_predicate, condition_decision, default_rules)
    rules = default_rules()
    for coll in (readers, predicates, decisions):
        for name, value in coll.items():
            if name in rules:
                raise ValueError(f"{manifest.path}: duplicate dispatch rule {name!r}")
            rules[name] = _func(value)

    def lookup(name, path):
        func = rules.get(name)
        if not callable(func):
            raise ValueError(f"{manifest.path}:{path}: unresolved registration {name!r}")
        return func

    for name, binding in manifest.bindings.items():
        if name != "source":
            lookup(binding, "bindings." + name)
    for status in manifest.statuses.values():
        lookup(status.next_mover, status.source)
        lookup(status.charge, status.source)
    for move in manifest.moves:
        lookup(move.guard, move.source)
    for rule in manifest.readiness["rules"]:
        lookup(rule, "readiness.rules")
    for kind in manifest.decision_kinds.values():
        if kind.id != "condition-confirmed":
            lookup(kind.resolver, kind.source)
        lookup(kind.authority, kind.source)
    def ports_for(invocation):
        # HB memoization is invocation-local, never retained by the registry.
        # A caller injecting HB must supply an invocation-local reader factory.
        hb = HBPort(hb_reader() if hb_reader is not None
                    else default_board_reader(cwd=getattr(invocation, "root", None)),
                    extra_types, manifest.forms)
        capacity_name = manifest.bindings.get("capacity_observer")
        observer = lookup(capacity_name, "bindings.capacity_observer")(invocation) if capacity_name else None
        return DispatchPorts(manifest, *(lookup(manifest.bindings[name], name)
            for name in ("cards", "actors", "boards", "authority", "proofs")),
            hb.observe, hb.prepare, observer, read_retained, rules, extra_types,
            fresh_factory=ports_for)

    def reader(invocation):
        ports = ports_for(invocation)
        snapshot = read_dispatch(invocation, ports)
        # Consumers of a custody-changing effect may use these trusted ports
        # to acquire a fresh set under the guard, not reuse the preview reader.
        return StateRead(frozen({"snapshot": snapshot, "dispatch": snapshot,
                                 "dispatch_ports": ports}))
    for collection, name, func in (
        (readers, "dispatch.snapshot", reader),
        (predicates, "dispatch.task-ready", task_ready_predicate),
        (predicates, "dispatch.actor-matches", actor_predicate),
        (predicates, "dispatch.capacity-known", capacity_predicate),
        (decisions, "dispatch.condition-confirmed", condition_decision),
    ):
        if name in readers or name in predicates or name in decisions or name in effects:
            raise ValueError(f"{manifest.path}: duplicate rule {name}")
        collection[name] = RuleEntry(func, source=manifest.path)
    return RuleRegistry(frozen(readers), frozen(predicates), frozen(effects), frozen(decisions))
