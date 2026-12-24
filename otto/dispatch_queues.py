"""Role queues: typed signals routed to one owning role each (TD-6b).

The builder consumes one immutable ``DispatchSnapshot`` plus the typed
signals already derived from it (TD-7 ``ScopeSignal`` facts, TD-4 pulse
``Signal`` flags, known-red validity findings and the snapshot's own
findings). It performs no board read, no native-message parsing and no
authority reconstruction: an obligation exists exactly while its opening
predicate holds in that snapshot, and ends only when the snapshot shows
the predicate ended (a verified scope resolution, a moved task state, a
release). Replies, relays and session handoffs discharge nothing.

Every base obligation has exactly one owning role. When an obligation is
overdue, the next role up its declared escalation chain also sees the
*same* obligation identity labelled with ``escalated_from``; that copy is
visibility, never a second owner and never permission to act in place of
the decider. When a workspace supplies obligation declarations, every
emitted signal must route through one (`signal-obligation-missing`).
"""
from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
import re

from .adaptations import (Input, changed_inputs, check_schedules, period_seconds,
                          winning_cause)
from .dispatch_types import EventRef, Obligation, canonical_scope, frozen, utc


def _slug(flag_id):
    return re.sub(r"[^a-z0-9]+", "-", str(flag_id).lower()).strip("-")


_FLAG_ALIASES = {
    "TOOL-FAULT": ("tool-fault",),
    "UNANSWERED ASK": ("unanswered-ask", "ask"),
    "EXPIRED KNOWN RED": ("known-red-expired", "expired-known-red", "known-red"),
    "INVALID KNOWN RED": ("known-red-invalid", "invalid-known-red", "known-red"),
    "ORCHESTRATOR NEXT MOVER": ("orchestrator-next-mover", "next-mover"),
    "READINESS CHECK": ("readiness-check", "check"),
}


def signal_candidates(flag_id):
    """Declaration signal ids that may route one emitted flag kind."""
    text = str(flag_id)
    result = []
    for candidate in (text, _slug(text), screen_name(text),
                      *_FLAG_ALIASES.get(text.upper(), ())):
        if candidate and candidate not in result:
            result.append(candidate)
    # Known-red finding codes route by their suffix as well.
    if text.startswith("known-red-"):
        result.append(text)
    return tuple(result)


def screen_name(text):
    return re.sub(r"[^A-Za-z0-9]+", "-", text).strip("-")


_PERMISSION_CODES = {"permission-refused", "permission-decision", "owner-permission"}

#: The one refusal this pack wiring adds: a snapshot whose recorded input
#: digests have moved since an obligation relied on them cannot route on stale
#: facts, so it is refused by name rather than served.
STALE_VIEW = "stale-view"


def _field(value, name, default=None):
    if isinstance(value, Mapping):
        return value.get(name, default)
    return getattr(value, name, default)


@dataclass(frozen=True)
class QueueEntry:
    """One base obligation in one role queue, with its routing facts."""
    obligation: Obligation
    scope: str
    subject: object
    signal_id: str
    escalation: tuple = ()
    due_basis: str | None = None
    served_slots: int | None = None
    overdue: bool = False

    def __post_init__(self):
        object.__setattr__(self, "escalation", tuple(self.escalation))
        object.__setattr__(self, "subject", frozen(self.subject))

    @property
    def identity(self):
        return self.obligation.identity

    @property
    def obligation_id(self):
        return ":".join(str(part) for part in self.obligation.identity)

    @property
    def owner_role(self):
        return self.obligation.owner_role

    @property
    def action(self):
        return self.obligation.action

    @property
    def escalated_from(self):
        return self.obligation.escalated_from

    def next_up(self):
        """The single role above the owner in the declared chain, if any."""
        chain = self.escalation
        if not chain:
            return None
        if self.owner_role in chain:
            index = chain.index(self.owner_role)
            return chain[index + 1] if index + 1 < len(chain) else None
        return chain[0]


@dataclass(frozen=True)
class QueueView:
    """All base obligations for one snapshot, filterable by role and span."""
    entries: tuple
    now: object = None
    coverage: str = "unknown"
    graph: object = None

    def __post_init__(self):
        object.__setattr__(self, "entries", tuple(self.entries))
        if self.now is not None:
            object.__setattr__(self, "now", utc(self.now))

    @property
    def complete(self):
        return self.coverage == "complete"

    def _in_scope(self, entry, scope):
        if scope is None:
            return True
        if self.graph is None:
            return entry.scope == scope
        return entry.scope in self.graph.descendants(canonical_scope(scope))

    def for_scope(self, scope=None, owed_by=None):
        """Base entries inside one span (project, lane, release, workspace)."""
        entries = [e for e in self.entries if self._in_scope(e, scope)]
        if owed_by is not None:
            entries = [e for e in entries if e.owner_role == owed_by]
        return tuple(entries)

    def for_role(self, role, scope=None):
        """One role's queue: its base obligations plus overdue escalations."""
        result = []
        for entry in self.entries:
            if not self._in_scope(entry, scope):
                continue
            if entry.owner_role == role:
                result.append(entry)
            elif entry.overdue and entry.next_up() == role:
                result.append(QueueEntry(
                    replace(entry.obligation, escalated_from=entry.owner_role),
                    entry.scope, entry.subject, entry.signal_id,
                    entry.escalation, entry.due_basis, entry.served_slots,
                    entry.overdue))
        return tuple(result)

    def counts_by_owner(self):
        counts = {}
        for entry in self.entries:
            counts[entry.owner_role] = counts.get(entry.owner_role, 0) + 1
        return counts


class _Router:
    def __init__(self, obligations):
        self.supplied = obligations is not None
        self.by_signal = {}
        for key, decl in (obligations or {}).items():
            signal = _field(decl, "signal", key)
            self.by_signal[signal] = decl

    def route(self, candidates, label, default_owner, default_action):
        decl = None
        for candidate in candidates:
            if candidate in self.by_signal:
                decl = self.by_signal[candidate]
                break
        if decl is None and self.supplied:
            raise ValueError(
                f"signal-obligation-missing: {label} has no obligation declaration")
        signal_id = _field(decl, "signal", candidates[0]) if decl is not None else _slug(candidates[0])
        owner = _field(decl, "owner", default_owner) if decl is not None else default_owner
        action = _field(decl, "action", default_action) if decl is not None else default_action
        if owner is None:
            raise ValueError(f"signal-obligation-missing: {label} has no owning role")
        due = _field(decl, "due") if decl is not None else None
        escalation = tuple(_field(decl, "escalation", ()) or ()) if decl is not None else ()
        return signal_id, owner, action, (dict(due) if due else None), escalation


def _due_state(due, opened_at, elapsed_count, now):
    """(due_at, due_basis, overdue) for one opened obligation."""
    if not due:
        return None, None, False
    if "seconds" in due:
        due_at = opened_at + timedelta(seconds=due["seconds"])
        return due_at, "seconds", now >= due_at
    if "elapsed_opportunities" in due:
        required = due["elapsed_opportunities"]
        return None, "elapsed_opportunities", (
            elapsed_count is not None and elapsed_count >= required)
    return None, None, False


def _elapsed_for(elapsed_opportunities, *keys):
    if not isinstance(elapsed_opportunities, Mapping) or not elapsed_opportunities:
        return None
    for key in keys:
        if key in elapsed_opportunities:
            return elapsed_opportunities[key]
    return None


def _opened_for_flag(snapshot, flag):
    subject = flag.subject
    events = {e.event_id: e for e in snapshot.events}
    if isinstance(subject, EventRef):
        event = events.get(subject.event_id)
        return event.evidence.created_at if event else snapshot.identity.observed_at
    state = snapshot.tasks.get(subject) if isinstance(subject, str) else None
    if state is not None:
        if flag.identity[3] == "PROOF WAITING" and state.proof is not None:
            return state.proof.evidence.created_at
        root = state.proof or state.reservation
        if root is not None:
            return root.evidence.created_at
        if state.current_stop is not None and state.current_stop.event_id in events:
            return events[state.current_stop.event_id].evidence.created_at
    return snapshot.identity.observed_at


def _scope_of(snapshot, task):
    project = snapshot.scope.project_of(task) if task else None
    return project or snapshot.scope.workspace


def build_queue(snapshot, obligations=None, *, flags=None, now=None,
                known_red_entries=(), known_red_steward=None,
                authorized_deciders=None, queued_projects=(),
                next_mover_opportunities=None, served_slots=None,
                elapsed_opportunities=None, health=None, window=None,
                invocation=None):
    """Route every open typed signal in one snapshot to exactly one owner.

    `obligations` is the manifest obligation mapping (or None to take
    each signal's own owner/action). `flags` defaults to the real TD-4
    pulse flags for this snapshot. Known-red `known_red_entries` are
    validated by TD-6a's own findings; expired entries belong to their
    repair owner and unowned/invalid ones to the register steward.
    The ordinary command's elapsed_opportunities resolver counts the declared
    deadline role at the opening anchor. Explicit maps remain supported.
    """
    from .dispatch_views import Window, pulse_view

    moment = utc(now) if now is not None else utc(snapshot.identity.observed_at)
    router = _Router(obligations)
    entries, seen = [], set()
    schedule_unknown = any(n is None for counts in (next_mover_opportunities, elapsed_opportunities)
                           if isinstance(counts, Mapping) for n in counts.values())

    def add(entry):
        if entry.identity not in seen:
            seen.add(entry.identity)
            entries.append(entry)

    def finish(identity, signal, scope, subject, opened_at, candidates, label,
               default_owner, default_action, evidence, coverage,
               elapsed_count=None, served=None):
        signal_id, owner, action, due, escalation = router.route(
            candidates, label, default_owner, default_action)
        nonlocal schedule_unknown
        if due and "elapsed_opportunities" in due:
            if callable(elapsed_opportunities):
                elapsed_count = elapsed_opportunities(due["role"], scope, subject, opened_at, label)
            schedule_unknown = schedule_unknown or elapsed_count is None
        due_at, basis, overdue = _due_state(due, opened_at, elapsed_count, moment)
        add(QueueEntry(Obligation(
            identity, signal, owner, action, opened_at, due_at,
            elapsed_count, None, tuple(evidence), coverage),
            scope, subject, signal_id, escalation, basis, served, overdue))

    # TD-7 non-task scope signals: exact root subject, snapshot owner.
    scope_subjects = {}
    for signal in snapshot.scope_signals:
        if signal.resolution is not None:
            continue
        candidates = (signal.signal_kind, _slug(signal.signal_kind))
        finish(("obligation", *signal.identity), signal, signal.scope,
               signal.subject, signal.opening_event.evidence.created_at,
               candidates, signal.signal_kind, signal.owner_role,
               signal.clearing_action, signal.opening_evidence_refs,
               signal.coverage,
               _elapsed_for(elapsed_opportunities, signal.subject, signal.scope,
                            signal.signal_kind))
        scope_subjects[(signal.signal_kind, signal.subject)] = signal

    # Known-red register findings (TD-6a owns validity and ownership).
    known_red_ids = set()
    if known_red_entries:
        if not known_red_steward:
            raise ValueError("known-red queue routing requires the register steward")
        from .dispatch_known_red import validity_findings
        by_id = {}
        for entry in known_red_entries:
            by_id.setdefault(entry.id, entry)
        for finding in validity_findings(tuple(known_red_entries), now=moment,
                                         steward=known_red_steward,
                                         authorized_deciders=authorized_deciders):
            entry = by_id.get(finding.source)
            status = finding.code.removeprefix("known-red-") or "invalid"
            known_red_ids.add(finding.source)
            opened = entry.expires_at if status == "expired" and entry else (
                entry.created_at if entry else moment)
            finish((f"known-red:{finding.source}:{status}",), finding,
                   _scope_of(snapshot, finding.task), finding.task, opened,
                   (finding.code, "known-red-invalid" if status != "expired" else "known-red-expired",
                    "known-red"),
                   finding.code, finding.owner, finding.action,
                   (finding.source,), "complete",
                   _elapsed_for(elapsed_opportunities, finding.task, finding.source))

    # Permission refusals stay with their decider (snapshot findings).
    for finding in snapshot.findings:
        if finding.code not in _PERMISSION_CODES or not finding.task:
            continue
        finish((f"permission:{finding.task}",), finding,
               _scope_of(snapshot, finding.task), finding.task, moment,
               ("permission", "permission-decision"), finding.code,
               finding.owner, finding.action, (finding.source,), "unknown",
               _elapsed_for(elapsed_opportunities, finding.task))

    # TD-4 flags (computed from this snapshot unless supplied).
    caller_flags = flags
    if flags is None:
        effective_window = window or Window.ending_at(moment)
        flags = pulse_view(snapshot, effective_window, health=health,
                           invocation=invocation, queued_projects=queued_projects,
                           next_mover_opportunities=next_mover_opportunities).flags
    flag_subjects = set()
    for flag in flags:
        flag_id = flag.identity[3]
        flag_subjects.add((_slug(flag_id), flag.subject))
        if flag_id in {"TOOL-FAULT", "UNANSWERED ASK"} and isinstance(flag.subject, EventRef):
            kind = "tool-fault" if flag_id == "TOOL-FAULT" else "unanswered-ask"
            if (kind, flag.subject) in scope_subjects:
                continue  # already routed once from the typed ScopeSignal
        if flag_id in {"EXPIRED KNOWN RED", "INVALID KNOWN RED"}:
            evidence_ids = {str(e) for e in flag.opening_evidence}
            if evidence_ids & known_red_ids:
                continue  # already routed once from the register entry
        opened = _opened_for_flag(snapshot, flag)
        elapsed = _elapsed_for(elapsed_opportunities, flag.subject, flag_id, _slug(flag_id))
        if elapsed is None and isinstance(flag.subject, str):
            elapsed = _elapsed_for(next_mover_opportunities, flag.subject)
        served = _elapsed_for(served_slots, flag.subject, flag_id) \
            if isinstance(served_slots, Mapping) else served_slots
        finish(("obligation", *flag.identity), flag, flag.scope, flag.subject,
               opened, signal_candidates(flag_id), flag_id, flag.owner_role,
               flag.required_transition, flag.opening_evidence, "unknown",
               elapsed, served)

    # Basic start duty from each card's substantive mover: exactly one
    # obligation per open unheld/released card. A READY card's start
    # belongs to its dispatcher; an explicit gate owner's owner-only
    # card (WAITING while no earlier blocker stands) belongs to that
    # owner, never to a generic orchestrator flag. Terminal cards have
    # no mover and no duty. Card-less states given an explicit flag set
    # keep that set exact: their mover has no card to derive from.
    for task in sorted(snapshot.tasks):
        state = snapshot.tasks[task]
        if state.lifecycle == "done" \
                or state.phase not in ("unheld", "released"):
            continue
        card = state.card
        if card is None and caller_flags:
            continue
        gate_owner = getattr(card, "gate_owner", None) if card else None
        dispatcher = getattr(card, "dispatcher", None) if card else None
        location = getattr(card, "location", None) if card else None
        if card is not None and not location:
            location = (card.fields or {}).get("execution_location")
        owner_only = gate_owner is not None or location == "owner-computer"
        mover = (gate_owner or state.next_mover) if owner_only else (
            dispatcher or state.next_mover)
        if mover is None:
            continue
        if owner_only:
            if state.readiness not in ("WAITING", "READY"):
                continue
            prefix, candidates, label, action = (
                "owner-task-start", ("owner-task-start", "task-start-owner"),
                "OWNER TASK START", "start-owner-task")
        else:
            if state.readiness != "READY":
                continue
            prefix, candidates, label, action = (
                "task-start", ("task-start", "start-task"),
                "TASK START", "admit-ready-work")
        root = state.proof or state.reservation
        root_id = root.event_id if root else (
            state.current_stop.event_id if state.current_stop else task)
        opened = root.evidence.created_at if root else moment
        owner_role = mover.role_ref.rsplit("/", 1)[-1] \
            if hasattr(mover, "role_ref") else str(mover)
        mover_ref = mover.ref if hasattr(mover, "ref") else str(mover)
        finish((prefix, task, root_id), state, _scope_of(snapshot, task),
               task, opened, candidates, label, owner_role, action,
               (root_id, mover_ref), "unknown")

    # Orchestrator next mover for two elapsed opportunities (Q05). The
    # deadline counts elapsed schedule opportunities alone; served ticks
    # are recorded as evidence only and never satisfy the due rule.
    for task, count in (next_mover_opportunities or {}).items():
        if count is None or count < 2 or (_slug("ORCHESTRATOR NEXT MOVER"), task) in flag_subjects:
            continue
        state = snapshot.tasks.get(task)
        if state is None or state.next_mover is None \
                or "orchestrator" not in state.next_mover.role_ref:
            continue
        root = state.proof or state.reservation
        root_id = root.event_id if root else (
            state.current_stop.event_id if state.current_stop else task)
        opened = root.evidence.created_at if root else moment
        served = served_slots.get(task) if isinstance(served_slots, Mapping) else served_slots
        finish(("orchestrator-next-mover", task, root_id), state,
               _scope_of(snapshot, task), task, opened,
               ("orchestrator-next-mover", "next-mover"), "ORCHESTRATOR NEXT MOVER",
               "orchestrator", "perform-named-transition-or-release",
               (root_id,), "unknown", count, served)

    coverage = ("complete" if not schedule_unknown
                and all(c.complete for c in snapshot.coverage.values()) else "unknown")
    ordered = tuple(sorted(entries, key=lambda e: (
        str(e.owner_role), str(e.scope), e.obligation_id)))
    return QueueView(ordered, moment, coverage, snapshot.scope)


def build_obligations(snapshot, obligations=None, **kwargs):
    """The base queue entries for one snapshot (see `build_queue`)."""
    return build_queue(snapshot, obligations, **kwargs).entries


def _stale_inputs(snapshot, evidence):
    """The recorded inputs whose digest moved under an obligation's evidence.

    Reuses the one change-detector, :func:`otto.adaptations.changed_inputs`, so
    the pack wiring cannot drift from the due core: an input the snapshot does
    not record counts as changed, and re-opens the pass rather than silently
    passing on stale facts.
    """
    recorded = snapshot.identity.digests or {}
    return changed_inputs((Input(str(name), str(digest))
                           for name, digest in (evidence or ())), recorded)


def raise_pack_obligations(snapshot, raised, *, now=None):
    """Route every *raised* pack obligation to exactly one owning role.

    ``raised`` is the due queue a selected pack raises (contract §15): an
    iterable of mappings carrying ``id``, ``role``, ``due`` and ``clear``. Two
    rows sharing one ``(id, role, due)`` schedule identity are refused by name
    (:class:`otto.adaptations.AdaptationRefused`, ``duplicate-schedule``); one
    entry is emitted per identity otherwise, so a repeated read of one snapshot
    and row set returns the same single entry, a cleared obligation
    (``open=False``) is absent, and a reopened one is present exactly once. A
    snapshot whose recorded input digests moved under the obligation's
    ``evidence`` — or that does not record one of them — is refused
    (:data:`STALE_VIEW`) rather than routed on stale facts. Only the raised set
    routes: a contradictory engine reminder never moves an owner.
    """
    moment = utc(now) if now is not None else utc(snapshot.identity.observed_at)
    open_rows = []
    for item in raised:
        row = item if isinstance(item, Mapping) else vars(item)
        if not row.get("open", True):
            continue
        missing = [key for key in ("id", "role", "due", "clear") if not row.get(key)]
        if missing:
            raise ValueError("obligation-missing: a raised pack obligation is "
                             f"missing {', '.join(missing)}")
        open_rows.append(row)
    check_schedules(open_rows)
    entries = []
    for row in open_rows:
        stale = _stale_inputs(snapshot, row.get("evidence"))
        if stale:
            raise ValueError(f"{STALE_VIEW}: the view moved under obligation "
                             f"{row['id']} ({', '.join(stale)}); re-read before routing")
        identity = ("obligation", str(row["id"]), str(row["role"]), str(row["due"]))
        evidence = tuple(row.get("evidence") or ())
        entries.append(QueueEntry(
            Obligation(identity, None, str(row["role"]), str(row["clear"]),
                       utc(row.get("opened_at", moment)), None, None, None,
                       evidence, "complete"),
            row.get("scope") or snapshot.scope.workspace, str(row["id"]),
            str(row["id"]), (), "declared", None, False))
    return tuple(sorted(entries, key=lambda e: (str(e.owner_role), e.scope, e.obligation_id)))


#: The one purpose the escalation copy is resolved through. Comms owns the line
#: policy, so the pack wiring never names a board or a session itself.
ESCALATION_PURPOSE = "report"

#: The durable pass states this router shows: a pending pass, or one being retired.
ROUTED_STATES = ("selected", "retiring")


def route_adaptation_queue(queue, *, scope="workspace:workspace", line=None, session=None,
                           escalation=None, lease=None, wake=None, now=None):
    """Route the durable adaptation queue to exactly one owner per identity.

    ``queue`` is :class:`otto.adaptations.Queue`, the durable record the clock in
    ``otto.adaptations`` maintains. This function is a *read*: it produces the
    one existing base queue (:class:`QueueView` of :class:`QueueEntry`) and adds
    **no second queue and no scheduler** — the period that makes an obligation
    due is the declared ``due`` rule read through the due core, and nothing here
    ticks or wakes.

    The routing readers are injected, so neither module reads the workspace layer:

    * ``line``/``session`` are comms readers (``otto.correspondence`` resolves a
      line; the workspace directory resolves a session), and ``escalation`` the
      declared chain above a role. The escalated copy is addressed to the
      resolved chain, never to an invented recipient.
    * ``lease``/``wake`` are runtime readers (``otto.wake``). An owner that
      already holds a live lease is being worked, so its obligation carries no
      chain and :meth:`QueueView.for_role` therefore raises no copy for it, and a
      wake observation is carried as evidence.

    Escalation is **per cause**: only the winning cause
    (:data:`otto.adaptations.CAUSE_PRECEDENCE`) escalates, and only while the
    durable record lists it in ``escalated`` — a set — so the same cause never
    escalates twice and a repeated read is byte-identical. A clear or reopen ends
    the copy exactly as the durable clock says.
    """
    moment = utc(now) if now is not None else utc(datetime.now(timezone.utc))
    place = canonical_scope(scope)
    entries = []
    for item in queue.items:
        if item.state not in ROUTED_STATES:
            continue  # a declined or superseded pass owes nothing
        opened = utc(item.opened_at) if item.opened_at else moment
        due_at = item.due_at() if item.opened_at else opened + timedelta(
            seconds=period_seconds(item.due))
        evidence = []
        if callable(line):
            resolved = line(item.role, ESCALATION_PURPOSE)
            if resolved:
                evidence.append(f"line:{resolved}")
        if callable(session):
            resolved = session(item.role)
            if resolved:
                evidence.append(f"session:{resolved}")
        held = lease(item.role, place) if callable(lease) else None
        observed = wake(item.role, place) if callable(wake) else None
        if observed is not None:
            evidence.append(f"wake:{observed}")
        cause = winning_cause(item.causes)
        escalating = bool(cause) and cause in item.escalated and held is None
        chain = tuple(str(role) for role in (
            escalation(item.role) if escalating and callable(escalation) else ()))
        entries.append(QueueEntry(
            Obligation(("obligation", item.pack, item.semantic, item.due), None,
                       item.role, item.clear, opened, due_at, None, None,
                       tuple(evidence), "complete"),
            place, item.pack, f"adaptation-due:{item.pack}/{item.semantic}",
            chain, "declared", None, moment >= due_at))
    ordered = tuple(sorted(entries, key=lambda e: (
        str(e.owner_role), str(e.scope), e.obligation_id)))
    return QueueView(ordered, moment, "complete", None)


def role_queue(view, role, scope=None):
    """One role's queue from a built `QueueView` (escalations labelled)."""
    return view.for_role(role, scope)


def _plain(value):
    if isinstance(value, EventRef):
        return {"logical_board": value.logical_board, "event_id": value.event_id}
    if hasattr(value, "isoformat") and hasattr(value, "tzinfo"):
        return value.isoformat()
    if isinstance(value, Mapping):
        return {str(k): _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    if hasattr(value, "__dataclass_fields__"):
        return {name: _plain(getattr(value, name)) for name in value.__dataclass_fields__}
    return value


def entry_to_dict(entry):
    return {
        "identity": _plain(entry.identity),
        "obligation_id": entry.obligation_id,
        "signal_id": entry.signal_id,
        "scope": entry.scope,
        "subject": _plain(entry.subject),
        "owner_role": entry.owner_role,
        "action": entry.action,
        "opened_at": entry.obligation.opened_at.isoformat(),
        "due_at": entry.obligation.due_at.isoformat() if entry.obligation.due_at else None,
        "due_basis": entry.due_basis,
        "elapsed_opportunities": entry.obligation.elapsed_opportunities,
        "served_slots": entry.served_slots,
        "overdue": entry.overdue,
        "escalated_from": entry.escalated_from,
        "escalation": list(entry.escalation),
        "evidence": _plain(entry.obligation.evidence),
        "coverage": entry.obligation.coverage,
    }


def queue_to_dict(view):
    return {
        "now": view.now.isoformat() if view.now else None,
        "coverage": view.coverage,
        "counts_by_owner": view.counts_by_owner(),
        "entries": [entry_to_dict(e) for e in view.entries],
    }


def render_queue(entries):
    lines = []
    for entry in entries:
        line = (f"OBLIGATION {entry.obligation_id} signal={entry.signal_id} "
                f"scope={entry.scope} subject={entry.subject} "
                f"owner={entry.owner_role} action={entry.action} "
                f"opened={entry.obligation.opened_at.isoformat()} "
                f"due={entry.obligation.due_at.isoformat() if entry.obligation.due_at else copy_due(entry)} "
                f"overdue={str(entry.overdue).lower()}")
        if entry.escalated_from:
            line += f" escalated_from={entry.escalated_from}"
        lines.append(line)
    return ("\n".join(lines) + "\n") if lines else ""


def copy_due(entry):
    if entry.due_basis == "elapsed_opportunities":
        return (f"elapsed_opportunities={entry.obligation.elapsed_opportunities} "
                f"served_slots={entry.served_slots if entry.served_slots is not None else 'n/a'}")
    return "n/a"
