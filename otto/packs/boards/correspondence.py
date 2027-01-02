"""Read-only outstanding-mail view for one assignment (OC-3).

Composes the existing board and health readers with supplied bindings and an
optional dispatch snapshot at the board command boundary. This module never
posts: it reads one normalised observation set and returns an assignment-scoped
list of outstanding correspondence.

Boundaries, per the OC reader contract (``dev/projects/organisational-
communication/contract.md``):

* Ordinary answer and supersession matching stays in :mod:`otto.packs.boards.health`
  (``ask_threads``); this module only joins, groups and orders the result.
* A guarded dispatch thread keeps the dispatch result authoritative. The caller
  passes the accepted snapshot as data (a ``DispatchSnapshot`` or its JSON
  projection); a guard that health reads as answered but dispatch leaves
  unsettled is shown as a discrepancy and never clears the ask.
* Missing, wrong-run or unverifiable evidence yields partial coverage -- never
  a silent all-clear.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path

from .health import FIXTURE_CLASSIFICATION, ask_threads, settings_run_scope
from .boards import INTERRUPT_TYPES
from ...core.board_vocabulary import LINE_PURPOSES  # noqa: F401  (re-export)
from ...ids import SourceLocation

# Reporting lines are read in this order, so a reader sees its obligations
# first, its own waiting requests next and subscribed reports last.
GROUPS = ("needs-reply", "waiting", "reports")
_DIRECTIONS = {"needs-reply": "incoming", "waiting": "outgoing",
               "reports": "subscribed"}


class CorrespondenceError(ValueError):
    """The assignment, its bindings or its snapshot are malformed."""


@dataclass(frozen=True)
class Row:
    """One obligation or subscribed report, expandable to its original."""

    group: str
    message_id: str
    run: str
    kind: str
    subject: str
    opened_at: str | None
    reason_open: str
    next_actor: str
    root_ref: str
    evidence: tuple
    guarded: str | None
    coverage: str
    verified: bool

    @property
    def direction(self):
        return _DIRECTIONS[self.group]

    @property
    def identity(self):
        return (self.run, self.message_id)

    @property
    def exception(self):
        """An urgent exception outranks ordinary mail within its group."""
        return (self.guarded in ("rejected", "open")
                or self.coverage != "complete" or not self.verified)

    @property
    def order(self):
        # Urgent exceptions first, then oldest open item, then stable identity.
        return (0 if self.exception else 1, self.opened_at or "", self.message_id)

    def to_dict(self):
        return {"group": self.group, "direction": self.direction,
                "message_id": self.message_id, "run": self.run, "kind": self.kind,
                "subject": self.subject, "opened_at": self.opened_at,
                "reason_open": self.reason_open, "next_actor": self.next_actor,
                "root_ref": self.root_ref, "evidence": list(self.evidence),
                "guarded": self.guarded, "coverage": self.coverage,
                "verified": self.verified, "exception": self.exception}


def _utc(value):
    if value is None:
        return None
    if isinstance(value, str):
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            raise CorrespondenceError("outstanding: --now needs an offset")
        return parsed.astimezone(timezone.utc)
    return value


def _guard_entry(state, *, resolution=None, authority=None, coverage="unknown"):
    return {"state": state, "resolution": resolution, "authority": authority,
            "coverage": coverage}


def _native_key(run, native):
    """The explicit board identity a guard joins on: ``(run, "native", issue, comment)``.

    Dispatch's ``subject.event_id`` and the board's ``message_id`` are two ID
    systems; the contract forbids inferring that they coincide ("One exchange,
    one accountable answer"). The only sound join is the evidence reference
    (``EventEvidence.native`` / ``ScopeSignal.opening_native``) that points at
    the exact board comment. ``None`` means no mapping is available, so the
    caller holds rather than falling back to ordinary mail."""
    if isinstance(native, Mapping):
        issue, comment = native.get("issue"), native.get("comment")
    else:
        issue = getattr(native, "issue", None)
        comment = getattr(native, "comment", None)
    if run is None or issue is None or comment is None:
        return None
    return (run, "native", issue, comment)


def _object_guard(signal):
    opening = getattr(signal, "opening_event", None)
    evidence = getattr(opening, "evidence", None)
    native = getattr(evidence, "native", None) or getattr(signal, "opening_native", None)
    resolution = getattr(signal, "resolution", None)
    guard = _guard_entry(
        "resolved" if resolution is not None else "open",
        resolution=getattr(resolution, "event_id", None),
        authority=getattr(signal, "resolution_authority", None),
        coverage=getattr(signal, "coverage", "unknown"))
    return _native_key(getattr(opening, "run", None), native), guard


def _mapping_guard(entry):
    if not isinstance(entry, Mapping):
        # A malformed entry still carries a guard: surface it, never drop it.
        return None, _guard_entry("open")
    opening = entry.get("opening_event") or {}
    native = entry.get("native") or entry.get("opening_native")
    if native is None and isinstance(opening, Mapping):
        evidence = opening.get("evidence")
        if isinstance(evidence, Mapping):
            native = evidence.get("native")
    resolution = entry.get("resolution")
    guard = _guard_entry(
        "resolved" if resolution is not None else "open",
        resolution=(resolution or {}).get("event_id")
        if isinstance(resolution, Mapping) else None,
        authority=entry.get("resolution_authority"),
        coverage=entry.get("coverage", "unknown"))
    run = opening.get("run") if isinstance(opening, Mapping) else None
    return _native_key(run, native), guard


class GuardIndex(dict):
    """Board identity -> guard entry, plus ``unmapped`` guards.

    ``unmapped`` holds guards whose required evidence mapping is unavailable;
    the reader must surface them and hold rather than clear on ordinary mail."""

    def __init__(self, *args, unmapped=(), **kwargs):
        super().__init__(*args, **kwargs)
        self.unmapped = tuple(unmapped)


def guarded_resolutions(snapshot):
    """Index a supplied snapshot's guarded threads by their board identity.

    Accepts a ``DispatchSnapshot`` (object with ``scope_signals``) or its JSON
    projection: either ``{"scope_signals": [...]}`` in the dataclass field names,
    or a flat ``{"<run>|<message_id>": {...}}`` guard map whose key is the
    caller's declared board identity. Dispatch ``subject.event_id`` is never used
    as a board ``message_id``: the object form joins on the explicit evidence
    reference (``EventEvidence.native``/``opening_native``). A guard with no
    usable mapping is returned in ``GuardIndex.unmapped``. No dispatcher is
    imported and no network read happens here."""
    index = GuardIndex()
    if snapshot is None:
        return index
    if isinstance(snapshot, Mapping):
        flat = snapshot.get("guarded")
        if isinstance(flat, Mapping):
            for key, value in flat.items():
                value = value or {}
                run, _, message_id = str(key).partition("|")
                index[(run, message_id)] = _guard_entry(
                    value.get("state", "open"), resolution=value.get("resolution"),
                    authority=value.get("authority"),
                    coverage=value.get("coverage", "unknown"))
            return index
        for entry in snapshot.get("scope_signals") or ():
            key, guard = _mapping_guard(entry)
            if key is not None:
                index[key] = guard
            elif guard is not None:
                index.unmapped = (*index.unmapped, guard)
        return index
    for signal in getattr(snapshot, "scope_signals", ()) or ():
        key, guard = _object_guard(signal)
        if key is None:
            index.unmapped = (*index.unmapped, guard)
        else:
            index[key] = guard
    return index


def _verified(item):
    return item.author is not None or item.classification == FIXTURE_CLASSIFICATION


def _handoff_note(message_session, session):
    """A named session restriction is displayed, never silently retargeted."""
    if message_session is None or message_session == "all":
        return None
    if session is None:
        # The ask names an exact session but the reader is unbound: surface the
        # restriction and hold, rather than telling the role to answer in its own
        # name. An unbound replacement sees the original session and the hold.
        return (f"exact session {message_session}; this reader is unbound — hold "
                "and confirm the addressed session before answering")
    if message_session == session:
        return None
    return f"exact session {message_session}; confirm handoff to {session}"


def _ask_row(group, thread, session):
    opener = thread.opener
    message = opener.message
    reason = (f"{message.to_role} answers {message.message_id} (reply_to it), "
              "or the asker supersedes it explicitly")
    if group == "waiting":
        reason = f"waiting on {message.to_role} to answer {message.message_id}"
    note = _handoff_note(message.to_session, session) if group == "needs-reply" else None
    if note:
        reason = f"{note}; {reason}"
    return Row(
        group=group, message_id=message.message_id, run=message.run,
        kind=message.message_type, subject=f"{message.from_role} -> {message.to_role}",
        opened_at=opener.observed_at.isoformat() if opener.observed_at else None,
        reason_open=reason, next_actor=message.to_role, root_ref=opener.evidence,
        evidence=(opener.evidence,), guarded=None,
        coverage="unknown" if opener.observed_at is None else "complete",
        verified=_verified(opener))


def _replace_guard(row, guard):
    if guard is None or guard["state"] == "resolved":
        return row
    return replace(row, guarded=guard["state"],
                   coverage="partial" if guard["coverage"] != "complete"
                   else row.coverage)


def _discrepancy(message, guard, thread):
    answer = thread.answer or thread.supersession
    return {
        "message_id": message.message_id, "run": message.run,
        "subject": f"{message.from_role} -> {message.to_role}",
        "health": (f"answered by {answer.message.message_id}") if answer
        else "no declared answer",
        "dispatch": guard["state"], "authority": guard["authority"],
        "coverage": guard["coverage"], "evidence": [thread.opener.evidence],
        "next_action": ("reconcile the guarded thread with its authority; the "
                        "original ask stays open until dispatch resolves it"),
    }


def _unmapped_discrepancy(guard):
    """A guarded subject with no board evidence mapping: hold, never clear."""
    return {
        "message_id": "unmapped-guard", "run": None,
        "subject": "guarded subject with no board evidence mapping",
        "health": "no board thread aligned",
        "dispatch": guard["state"], "authority": guard["authority"],
        "coverage": guard["coverage"], "evidence": [],
        "next_action": ("supply the dispatch evidence mapping (opening native "
                        "reference) before clearing; the guard cannot be aligned "
                        "to a board thread"),
    }


def _report_rows(observations, settings, role, run, seen):
    """Subscribed reports: non-ask messages addressed to this role, last."""
    ask_types = set(settings.get("ask_types"))
    rows, latest, excluded, unverified = [], {}, set(), 0
    for item in observations:
        message = item.message
        if message is None or message.message_type in ask_types:
            continue
        if run is not None and message.run != run:
            excluded.add(message.run)
            continue
        identity = (message.run, message.message_id)
        if identity in seen or identity in latest or message.to_role != role:
            continue
        latest[identity] = item
        if not _verified(item):
            unverified += 1
    for item in latest.values():
        message = item.message
        rows.append(Row(
            group="reports", message_id=message.message_id, run=message.run,
            kind=message.message_type,
            subject=f"{message.from_role} -> {message.to_role}",
            opened_at=item.observed_at.isoformat() if item.observed_at else None,
            reason_open="informational; no reply owed", next_actor="-",
            root_ref=item.evidence, evidence=(item.evidence,), guarded=None,
            coverage="unknown" if item.observed_at is None else "complete",
            verified=_verified(item)))
    return rows, excluded, unverified


def _coverage(run, matched_run, excluded_runs, unverified, missing_sources):
    notes, partial = [], False
    if missing_sources:
        partial = True
        notes.append("declared board(s) not read: "
                     + ", ".join(sorted(missing_sources)))
    if run is not None and not matched_run:
        partial = True
        notes.append(f"no observations for run {run!r}")
    if excluded_runs:
        # Reading a shared board may surface another run's traffic. It is
        # reported, but an unread assignment run is what breaks coverage.
        notes.append("observations excluded from another run: "
                     + ", ".join(sorted(excluded_runs)))
    if unverified:
        partial = True
        notes.append(f"{unverified} row(s) carry no verifiable author evidence")
    return ("partial" if partial else "complete"), notes


def outstanding(observations, settings, *, role, session=None, run=None,
                board=None, now=None, snapshot=None, sources=(),
                missing_sources=(), board_repo=None, lead_of=None):
    """Outstanding correspondence for one assignment, grouped and deduplicated.

    ``observations`` is one normalised set (``load_fixture`` offline or
    ``collect_from_board`` live); the same logical message seen through two
    subscriptions collapses to one row. ``snapshot`` is an optional accepted
    dispatch snapshot (object or JSON mapping). ``sources`` names the boards
    read; ``missing_sources`` names declared boards that could not be read."""
    now = _utc(now) or datetime.now(timezone.utc)
    # Same admissibility and as-of rules health applies, before any ask is
    # joined: an inadmissible observation, or one observed after the evaluation
    # time, is never evidence and cannot discharge an ask. An eligible, timely
    # reply still can.
    observations = tuple(
        item for item in observations
        if getattr(item, "eligible", True)
        and (item.observed_at is None or item.observed_at <= now))
    if not role:
        raise CorrespondenceError("outstanding: a role (--to) is required")
    guarded = guarded_resolutions(snapshot)
    seen, excluded_runs = set(), set()
    rows, discrepancies, unverified = [], [], 0
    rerouted = rerouted_entries(observations, role=role, run=run,
                                repo=board_repo, lead_of=lead_of, now=now)
    # A rerouted entry is reported once, under its reroute status: drop it from
    # the ordinary ask join so the sender sees the reroute, not a stale wait.
    seen.update((row["run"], row["message_id"]) for row in rerouted)
    report_rows, report_excluded, report_unverified = _report_rows(
        observations, settings, role, run, seen)
    rows.extend(report_rows)
    excluded_runs |= report_excluded
    unverified += report_unverified
    matched_run = run is None or any(
        item.message is not None and item.message.run == run
        for item in observations)
    for thread in ask_threads(observations, settings):
        message = thread.opener.message
        if run is not None and message.run != run:
            excluded_runs.add(message.run)
            continue
        identity = (message.run, message.message_id)
        if identity in seen:
            continue
        seen.add(identity)
        opener = thread.opener
        # Join only through the caller's declared board identity (flat map) or
        # the explicit evidence reference (object form); dispatch ``event_id``
        # is never assumed to be a board ``message_id``.
        guard = guarded.get(identity)
        if guard is None:
            guard = guarded.get((message.run, "native",
                                 opener.segment_issue, opener.comment_id))
        answered = thread.answer is not None or thread.supersession is not None
        if guard is not None:
            if guard["state"] == "resolved":
                continue
            if answered:
                # Health reads an answer, but the guarded thread is unsettled:
                # keep the ask open and surface the mismatch for reconciliation.
                discrepancies.append(_discrepancy(message, guard, thread))
                guard = {**guard, "state": "rejected"}
        elif answered:
            continue
        group = ("needs-reply" if message.to_role == role else
                 "waiting" if message.from_role == role else None)
        if group is None:
            continue
        row = _replace_guard(_ask_row(group, thread, session), guard)
        rows.append(row)
        if not row.verified:
            unverified += 1
    rows.sort(key=lambda r: (GROUPS.index(r.group), r.order))
    coverage, notes = _coverage(run, matched_run, excluded_runs, unverified,
                                missing_sources)
    # A guard whose evidence mapping is unavailable cannot be aligned to a board
    # thread, so it may hide an open ask: hold (never all-clear) and surface it.
    if guarded.unmapped:
        coverage = "partial"
        notes.append(f"{len(guarded.unmapped)} guarded subject(s) carry no "
                     "evidence mapping to a board thread; hold until each is "
                     "aligned")
        discrepancies.extend(_unmapped_discrepancy(guard)
                             for guard in guarded.unmapped)
    held = held_checkins(observations, role=role, run=run, repo=board_repo,
                         now=now, seen=seen)
    report = {
        "schema": 1, "observed_at": now.isoformat(),
        "scope": settings_run_scope(observations, expected_run=run,
                                    logical_board=board),
        "assignment": {"run": run, "role": role, "session": session,
                       "board": board},
        "coverage": coverage, "notes": notes,
        "counts": {group: sum(1 for r in rows if r.group == group)
                   for group in GROUPS},
        "rows": [row.to_dict() for row in rows],
        "discrepancies": discrepancies,
        "held_checkins": held,
        "rerouted": rerouted,
        "sources": sorted(sources),
    }
    report["all_clear"] = (coverage == "complete" and not rows
                           and not discrepancies and not rerouted)
    return report


def render_outstanding(report):
    assignment = report["assignment"]
    who = assignment["role"] + (f"/{assignment['session']}"
                                if assignment["session"] else "")
    lines = [f"outstanding ({who} · run {assignment['run'] or 'unknown'}): "
             f"{len(report['rows'])} row(s); coverage: {report['coverage']}"]
    for group in GROUPS:
        entries = [r for r in report["rows"] if r["group"] == group]
        lines.append(f"{group}:")
        if not entries:
            lines.append("- none")
        for row in entries:
            guard = f" guarded={row['guarded']}" if row["guarded"] else ""
            lines.append(f"- {row['subject']} {row['message_id']} ({row['kind']})"
                         f"{guard} [{row['coverage']}]: {row['reason_open']} "
                         f"· {row['root_ref']}")
    for note in report["notes"]:
        lines.append(f"coverage note: {note}")
    for item in report["discrepancies"]:
        lines.append(f"discrepancy [{item['dispatch']}] {item['message_id']}: "
                     f"health={item['health']}; next: {item['next_action']}")
    for item in report.get("held_checkins", ()):
        lines.append(f"held check-in {item['message_id']} ({item['kind']}): "
                     f"{item['reason_open']} · {item['root_ref']}")
    for item in report.get("rerouted", ()):
        lines.append(f"rerouted {item['subject']} {item['message_id']} "
                     f"({item['kind']}) status: {item['status']} -> "
                     + " -> ".join(item["reroute"])
                     + f": {item['reason_open']} · {item['root_ref']}")
    if report["all_clear"]:
        lines.append("all clear: no outstanding mail on complete coverage")
    return "\n".join(lines) + "\n"


def add_arguments(parser):
    parser.add_argument(
        "ref", nargs="?",
        help="board reference: owner/repo#number or a GitHub issue URL (live mode; "
             "alternative to --repo/--issue)")
    parser.add_argument("--fixture", type=Path,
                        help="JSON fixture board with observed_at times (offline mode)")
    parser.add_argument("--repo", help="owner/name of the board repository (live mode)")
    parser.add_argument("--issue", type=int, help="root board issue number (live mode)")
    parser.add_argument("--run", help="expected run in the board envelope")
    parser.add_argument("--board", help="logical board id, when the chain declares one")
    parser.add_argument("--to", required=True, dest="recipient_role",
                        help="the assignment's role")
    parser.add_argument("--to-session", help="the reader's exact session, when bound")
    parser.add_argument("--cache-dir", type=Path,
                        help="conditional-request cache directory (live mode)")
    parser.add_argument("--trusted-author", action="append",
                        help="allowlisted GitHub login; repeat as needed")
    parser.add_argument("--settings", type=Path,
                        help="JSON health settings overriding the in-module defaults")
    parser.add_argument("--snapshot", type=Path,
                        help="accepted dispatch snapshot (JSON) for guarded threads")
    parser.add_argument("--source", action="append", default=[],
                        help="a board the reader did read; repeat as needed")
    parser.add_argument("--missing-source", action="append", default=[],
                        help="a declared board the reader could not read; repeat as needed")
    parser.add_argument("--now", help="ISO 8601 evaluation time (default: now, UTC)")
    parser.add_argument("--json", action="store_true")


def _resolve_board_target(args):
    """Resolve a board from a positional ``owner/repo#number`` ref, or --repo/--issue.

    ``otto board outstanding {ref} --to <role> --run <run-id>`` is the command the
    run brief renders (``runtime/brief.py`` DEFAULT_COMMANDS), so the ref spelling
    must reach the reader with the same repository and root issue the flags would
    supply."""
    repo = getattr(args, "repo", None)
    issue = getattr(args, "issue", None)
    ref = getattr(args, "ref", None)
    if ref:
        from ...hosts.session_index import parse_board_url
        try:
            ref_repo, ref_issue = parse_board_url(ref)
        except ValueError as exc:
            raise CorrespondenceError(str(exc)) from exc
        if (repo and repo != ref_repo) or (issue and issue != ref_issue):
            raise CorrespondenceError(
                f"board outstanding: board ref {ref!r} conflicts with --repo/--issue")
        repo, issue = ref_repo, ref_issue
    if not (repo and issue):
        raise CorrespondenceError(
            "board outstanding needs --fixture, or a board reference "
            "(owner/repo#number) or --repo/--issue")
    return repo, issue


def run_outstanding_command(args):
    import json
    from .health import (board_type_extensions, collect_from_board, load_fixture,
                         load_settings)

    root = getattr(args, "root", None)
    if root is not None and not Path(root).is_dir():
        # A ``--root`` that does not exist would otherwise be read as a workspace
        # declaring no board types of its own, silently dropping declared answer
        # types and reporting a settled assignment as still owing a reply.
        raise CorrespondenceError(f"workspace root is not an existing directory: {root}")
    settings = load_settings(args.root, settings_file=args.settings)
    extra_types = board_type_extensions(args.root)
    board_repo = None
    if getattr(args, "fixture", None) is not None:
        observations = load_fixture(args.fixture, extra_types=extra_types)
    else:
        repo, issue = _resolve_board_target(args)
        board_repo = repo
        if not args.run:
            raise CorrespondenceError(
                "board outstanding needs --fixture, or a board reference "
                "(owner/repo#number) with --run")
        from .boards import default_board_reader
        observations, _ = collect_from_board(
            default_board_reader(cache_dir=args.cache_dir, repository=repo,
                                 cwd=getattr(args, "root", None)),
            repository=repo, root_issue=issue, run=args.run,
            logical_board=args.board, extra_types=extra_types,
            trusted_authors=args.trusted_author)
    snapshot = None
    if getattr(args, "snapshot", None) is not None:
        snapshot = json.loads(args.snapshot.read_text())
    report = outstanding(
        observations, settings, role=args.recipient_role,
        session=args.to_session, run=args.run, board=args.board, now=args.now,
        snapshot=snapshot, sources=args.source, missing_sources=args.missing_source,
        board_repo=board_repo)
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print(render_outstanding(report), end="")
    # Never clear on partial coverage or an outstanding row or discrepancy.
    return 0 if report["all_clear"] else 1


# --------------------------------------------------------------------------- #
# OC-4 -- resolve a purpose to a relative recipient and destination.
#
# "Resolve only ambiguous lines": a sender's ``purpose`` is resolved against its
# scope from the selected relationship and template readers first. A scope that
# yields exactly one recipient and destination resolves from those alone; a
# declared line is consulted only to break a genuine tie, so removing a
# declaration restores the derived behaviour and no schema is added. Ambiguity,
# a cycle (self-escalation), an attempt to widen authority past the scope's
# governed boards, and a reserved relative term the scope's tables do not map all
# refuse, naming the responsible source; so does an explicit empty ``governs``.
# Nothing here posts or reads the network; the caller supplies the resolved
# bindings as data, as ``outstanding`` does.
# --------------------------------------------------------------------------- #
#: ``LINE_PURPOSES`` is the declared line-purpose vocabulary, whose one home is
#: :mod:`otto.core.board_vocabulary` (P3-F1l); it is re-exported here so
#: ``otto.packs.boards.correspondence.LINE_PURPOSES`` keeps its name.
#: Purposes that must reach someone other than the sender; a line resolving one
#: of these back to the sender is a cycle, not a valid route.
_ESCALATING = frozenset({"ask", "exception", "approve"})

#: Relative recipient terms the ``roles`` table must map; ``self`` alone may
#: fall back to the sender's own role.
_RECIPIENT_TERMS = frozenset({"self", "parent"})
#: Relative destination rules the ``boards`` table must map; ``own`` alone may
#: fall back to the sender's own board.
_DESTINATION_TERMS = frozenset({"own", "parent", "campaign"})


@dataclass(frozen=True)
class Recipient:
    """One recipient/destination pair the existing readers yield for a scope.

    ``recipient`` and ``destination`` may be relative terms (``self``,
    ``parent``, ``peer:<name>``, ``campaign``) resolved through ``scope``, or
    already-concrete values. ``source`` is the record the pair was read from."""

    recipient: str
    destination: str
    forms: tuple = ()
    source: SourceLocation | None = None


@dataclass(frozen=True)
class Line:
    """A declared optional line, consulted only to break a tie."""

    purpose: str
    recipient: str
    destination: str
    forms: tuple = ()
    source: SourceLocation | None = None


@dataclass(frozen=True)
class Resolution:
    """The one recipient and destination a purpose resolves to in a scope."""

    purpose: str
    recipient: str
    destination: str
    forms: tuple
    via: str
    source: SourceLocation | None = None

    def to_dict(self):
        source = self.source
        return {"purpose": self.purpose, "recipient": self.recipient,
                "destination": self.destination, "forms": list(self.forms),
                "via": self.via,
                "source": None if source is None else f"{source.path}:{source.line}"}


def _owner(source):
    return "the scope binding" if source is None else f"{source.path}:{source.line}"


def _term(value, table, own_term, fallback, reserved):
    """Resolve one relative term through ``table``.

    A mapped term wins; otherwise ``own_term`` (``self`` for a recipient, ``own``
    for a destination) uses the sender's own role or board when the scope
    supplies one. A reserved relative term left unmapped, or a relative
    ``name:...`` term, is ``None`` so the caller refuses it instead of resolving
    the literal; a bare concrete name is itself."""
    if value in table:
        return table[value]
    if value == own_term and fallback is not None:
        return fallback
    if ":" in value or value in reserved:
        return None
    return value


def _resolve_pair(pair, scope):
    roles = scope.get("roles") or {}
    boards = scope.get("boards") or {}
    recipient = _term(pair.recipient, roles, "self", scope.get("role"),
                      _RECIPIENT_TERMS)
    destination = _term(pair.destination, boards, "own", scope.get("board"),
                        _DESTINATION_TERMS)
    if recipient is None:
        raise CorrespondenceError(
            f"resolve_line: unknown recipient {pair.recipient!r} at {_owner(pair.source)}")
    if destination is None:
        raise CorrespondenceError(
            f"resolve_line: unknown destination rule {pair.destination!r} "
            f"at {_owner(pair.source)}")
    return recipient, destination, tuple(pair.forms or ())


def _outcomes(pairs, scope):
    """Distinct ``(recipient, destination)`` a set of pairs resolves to, keeping
    the first-seen forms and the responsible source for each."""
    out = {}
    for pair in pairs:
        recipient, destination, forms = _resolve_pair(pair, scope)
        out.setdefault((recipient, destination), (forms, pair.source))
    return out


def _ambiguous(purpose, count, resolved):
    sources = ", ".join(sorted(_owner(source) for _, source in resolved.values()))
    return CorrespondenceError(
        f"resolve_line: {purpose!r} resolves to {count} recipients in this scope; "
        f"the responsible sources are {sources}")


def resolve_line(purpose, *, scope, candidates=(), declared=()):
    """Resolve ``purpose`` for a sender, or ``None`` for prior behaviour.

    ``scope`` describes the sender: ``role`` and ``board``, a ``roles`` table of
    relative recipient terms (``parent``, ``peer:<name>``), a ``boards`` table
    of destination rules (``own``, ``parent``, ``campaign``) and ``governs``,
    the boards the sender may address. ``candidates`` are the pairs the selected
    relationship and template readers yield for this scope; ``declared`` are any
    optional lines. Derivation wins when it is unambiguous; a declared line is
    consulted only to break a tie. Returns ``None`` when nothing applies."""
    if purpose not in LINE_PURPOSES:
        raise CorrespondenceError(
            f"resolve_line: unknown purpose {purpose!r}; expected one of "
            + ", ".join(LINE_PURPOSES))
    derived = _outcomes((c for c in candidates if getattr(c, "purpose", purpose) == purpose),
                        scope)
    lines = [line for line in declared if line.purpose == purpose]
    declared_map = _outcomes(lines, scope)
    if len(derived) == 1:
        (recipient, destination), (forms, source) = next(iter(derived.items()))
        via = "derived"
    elif len(derived) > 1:
        matches = [key for key in declared_map if key in derived]
        if len(matches) != 1:
            raise _ambiguous(purpose, len(derived), derived)
        (recipient, destination) = matches[0]
        forms, source = declared_map[matches[0]]
        via = "declared"
    elif len(declared_map) == 1:
        (recipient, destination), (forms, source) = next(iter(declared_map.items()))
        via = "declared"
    elif len(declared_map) > 1:
        raise _ambiguous(purpose, len(declared_map), declared_map)
    else:
        return None
    if purpose in _ESCALATING and recipient == scope.get("role"):
        raise CorrespondenceError(
            f"resolve_line: {purpose!r} would escalate to the sender itself "
            f"({recipient!r}) at {_owner(source)}")
    governs = scope.get("governs")
    if governs is not None and destination not in tuple(governs):
        raise CorrespondenceError(
            f"resolve_line: destination {destination!r} is outside the sender's "
            f"governed boards at {_owner(source)}")
    return Resolution(purpose, recipient, destination, forms, via, source)


# --------------------------------------------------------------------------- #
# CL-1 -- the declared line policy (``[[role.<abstract>.lines]]``) resolved
# over the workspace bindings (``[bindings.<assignment>]``).
#
# ``templates/hub/declarations.toml`` says *who a role may message and how
# hard*; the workspace's ``[bindings.<assignment>]`` table says which concrete
# board and session those roles actually are. Resolution joins the two through
# the machinery above (``resolve_line``) so a declared line maps onto an
# existing purpose instead of inventing a vocabulary, and every failure is
# loud: the selected line name filters the candidate set *before* resolution
# (an out-of-scope name is refused, never resolved to a neighbour's target), a
# recipient role that binds to no board or to more than one is refused rather
# than guessed, the sender binding's ``governs`` scope is enforced, and a
# declared ``to`` that disagrees with what ``resolve_line`` derives is refused,
# never silently preferred.
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class LineResolution:
    """One declared line resolved for a sender: the concrete recipient role,
    its board, and the policy the line carries."""

    name: str
    purpose: str
    tier: str
    recipient: str
    destination: str
    reply_within: str | None
    interrupt_kinds: tuple[str, ...]
    via: str = "declared"

    def to_dict(self):
        return {"name": self.name, "purpose": self.purpose, "tier": self.tier,
                "recipient": self.recipient, "destination": self.destination,
                "reply_within": self.reply_within,
                "interrupt_kinds": list(self.interrupt_kinds), "via": self.via}


def binding_for_session(config, session):
    """The one assignment a session names, or a loud refusal for none or two.

    A session carries exactly one binding; zero or more than one is refused
    rather than resolved to an arbitrary candidate, so a session whose
    assignment resolves to none, or to two, never silently picks one."""
    matches = sorted((binding for binding in config.bindings.values()
                      if binding.session is not None and binding.session == session),
                     key=lambda binding: binding.assignment)
    if len(matches) != 1:
        raise CorrespondenceError(
            f"binding_for_session: session {session!r} resolves to "
            f"{len(matches)} assignments; exactly one is required")
    return matches[0]


def _bound_board(role, bindings):
    """The one board a recipient role binds to, or ``None`` for none or many."""
    boards = sorted({binding.board for binding in bindings.values()
                     if binding.role == role and binding.board})
    return boards[0] if len(boards) == 1 else None


def resolve_declared_line(name, *, config, role, binding=None, scope=None,
                          candidates=()):
    """Resolve one declared line ``name`` for ``role`` to exactly one recipient
    and destination, or refuse loudly (CL-1).

    ``config`` is the workspace ``CommsConfig`` (``lines`` per abstract role,
    ``bindings`` keyed by assignment). ``role`` is the sender's abstract role
    and ``binding`` its optional concrete binding (supplying the sender's own
    board and its ``governs`` scope). ``scope`` carries the relative
    ``roles``/``boards`` tables a line term resolves through, exactly as
    ``resolve_line`` reads them; ``candidates`` are any pairs the relationship
    readers yield. The selected ``name`` filters the candidate set *before*
    resolution, so two lines of one purpose with distinct targets each resolve
    to their own target and a name the role does not declare is refused before
    any resolution. The line's ``to`` then resolves to exactly one recipient
    role whose bound board is the destination, the sender's ``governs`` is
    enforced, and a declared ``to`` that disagrees with what ``resolve_line``
    derives is refused, never silently preferred."""
    lines = tuple(config.lines.get(role) or ())
    chosen = [line for line in lines if line.name == name]
    if not chosen:
        declared = ", ".join(sorted(line.name for line in lines)) or "none"
        raise CorrespondenceError(
            f"resolve_declared_line: role {role!r} declares no line {name!r}; "
            f"declared lines: {declared}")
    line = chosen[0]
    scope = dict(scope or {})
    if binding is not None:
        if binding.board:
            scope.setdefault("board", binding.board)
        if binding.governs:
            scope.setdefault("governs", binding.governs)

    # The selected name filters the candidate set *before* resolution: a
    # candidate that names a different line is dropped here, so a same-purpose
    # sibling line can never resolve to this line's target, while an anonymous
    # derived pair is passed through for the ``to`` agreement cross-check below.
    roles = dict(scope.get("roles") or {})
    filtered = tuple(
        candidate for candidate in candidates
        if getattr(candidate, "purpose", line.purpose) == line.purpose
        and getattr(candidate, "name", name) == name)

    recipient = _term(line.to, roles, "self", role, _RECIPIENT_TERMS)
    if recipient is None:
        raise CorrespondenceError(
            f"resolve_declared_line: line {name!r} names unknown recipient "
            f"{line.to!r}; the scope maps no such relative term")
    destination = _bound_board(recipient, config.bindings)
    if destination is None:
        boards = sorted({binding.board for binding in config.bindings.values()
                         if binding.role == recipient and binding.board})
        raise CorrespondenceError(
            f"resolve_declared_line: line {name!r} recipient role {recipient!r} "
            + ("binds to no board" if not boards
               else f"binds to {len(boards)} boards ({', '.join(boards)})")
            + "; an assignment must resolve to exactly one board")

    # Resolve through the shared machinery: the line's own term maps both its
    # recipient and its destination, so ``resolve_line`` enforces the governed
    # scope and the ``to`` agreement the pack names.
    resolution = resolve_line(
        line.purpose,
        scope={**scope, "role": role,
               "roles": {**roles, line.to: recipient},
               "boards": {**(scope.get("boards") or {}), line.to: destination}},
        candidates=filtered,
        declared=(Line(line.purpose, line.to, line.to),))
    if resolution is None:
        raise CorrespondenceError(
            f"resolve_declared_line: line {name!r} resolves to no recipient "
            "in this scope")
    if resolution.recipient != recipient or resolution.destination != destination:
        raise CorrespondenceError(
            f"resolve_declared_line: line {name!r} declares to {line.to!r} "
            f"({recipient!r} @ {destination!r}) but the resolver derives "
            f"{resolution.recipient!r} @ {resolution.destination!r}")
    return LineResolution(
        name=line.name, purpose=line.purpose, tier=line.tier,
        recipient=recipient, destination=destination,
        reply_within=line.reply_within, interrupt_kinds=line.interrupt_kinds)


# --------------------------------------------------------------------------- #
# Phase B -- the role directory and the bounded reroute chain.
#
# A fresh session must find every recipient from its rendered Turn-1 brief and
# ``otto board outstanding`` alone: no role document owns a board list and no
# lane is named by a literal issue number. The projection below is pure and
# offline-safe -- it joins the derived assignment routes (``derive_routes`` over
# the lane briefs) with the relative lines a scope resolves (``resolve_line``)
# and classifies each role's mail. Delivery state is *observed*, never guessed:
# with no controller evidence it is ``UNKNOWN``.
# --------------------------------------------------------------------------- #

#: Types that interrupt a live, off-turn session when addressed to it. The one
#: authoritative home is :mod:`otto.packs.boards.boards` (reliability architecture §6.1); a
#: copy here is how the fleet drifted to three different answers.
#: Types a bound session reads on its next natural turn (a ``to: all`` too).
CHECKIN_TYPES = ("STATUS", "CLAIM", "RECEIPT", "NOTE")
#: Delivery states a route may report; ``UNKNOWN`` is the offline default.
DELIVERY_STATES = ("LIVE_INTERRUPT", "SCHEDULED_CHECKIN", "STOPPED_WAKEABLE",
                   "PAUSED", "COMPLETED")
UNKNOWN_DELIVERY = "UNKNOWN"
#: The terminal hop of a reroute chain when no live holder remains.
BLOCKED = "BLOCKED"
#: A delivery record's status once a timed-out recipient's interrupt rerouted.
REROUTED = "rerouted"


def message_semantics(message_type, *, to_role=None):
    """``"interrupt"``, ``"check-in"`` or ``None`` for one board message type.

    An addressed ``interrupt`` type wakes a live session off-turn. A ``to: all``
    broadcast is always a ``check-in`` -- read on each recipient's next natural
    turn, waking no one -- as is every other declared type here. A type the
    vocabulary does not declare has no semantics (``None``), never a guess."""
    if to_role in (None, "all"):
        return "check-in"
    if message_type in INTERRUPT_TYPES:
        return "interrupt"
    if message_type in CHECKIN_TYPES:
        return "check-in"
    return None


def reroute_chain(target, *, lead_of=None, chairman="chairman", blocked=BLOCKED):
    """The loop-free ``PAUSED + INTERRUPT`` reroute chain for one paused target.

    A paused target that still owes an interrupt reroutes
    ``target -> accountable Lead -> ... -> Chairman -> BLOCKED``, following
    ``lead_of`` **transitively**: an orchestrator's Lead is a Release Lead whose
    own Lead is the Initiative Lead, so a climb that stopped after one hop would
    never surface a Release-Lead outage to the Initiative Lead (reliability
    architecture §7 Phase 3, matching the relay's escalation chain). ``lead_of``
    names the accountable Lead for a role (a mapping or a callable); a hop
    already on the chain, an absent Lead, or the Chairman itself ends the climb,
    so a cyclic or mis-declared relation can never loop and the chain always
    ends in ``blocked``."""
    if not target:
        raise CorrespondenceError("reroute_chain: a target role is required")
    parent = lead_of if callable(lead_of) else (lead_of or {}).get
    chain = [target]
    seen = {target}
    role = parent(target)
    while role and role not in seen and role != chairman:
        chain.append(role)
        seen.add(role)
        role = parent(role)
    for role in (chairman, blocked):
        if role and role not in seen:
            chain.append(role)
            seen.add(role)
    if chain[-1] != blocked:
        chain.append(blocked)
    return tuple(chain)


def _route_rows(routes):
    """Normalise ``derive_routes``' result (a mapping or a list) to plain rows."""
    if isinstance(routes, Mapping):
        routes = routes.get("routes") or ()
    return [dict(route) for route in routes if isinstance(route, Mapping)]


def _directory_lead(role, scope):
    """The accountable Lead a role escalates to, resolved via ``resolve_line``.

    The scope's relative ``roles``/``boards`` tables decide it; a scope that
    maps no ``parent`` term yields ``None`` (the chain then skips to the
    Chairman), never a guessed role."""
    scope = dict(scope or {})
    try:
        resolved = resolve_line("ask", scope={**scope, "role": role},
                                candidates=(Recipient("parent", "parent"),))
    except CorrespondenceError:
        return None
    return None if resolved is None else resolved.recipient


def _route_delivery(route, observed=()):
    """The observed delivery state of one route, or ``UNKNOWN`` with no evidence."""
    for record in observed or ():
        entry = dict(record) if isinstance(record, Mapping) else {}
        if entry.get("binding_id") != route.get("binding_id"):
            continue
        if entry.get("generation") not in (None, route.get("generation")):
            continue
        if entry.get("state") in DELIVERY_STATES:
            return entry["state"]
    return UNKNOWN_DELIVERY


@dataclass(frozen=True)
class DirectoryRow:
    """One recipient in the role directory: role, board, reach and reroute."""

    role: str
    board: str | None
    sessions: tuple
    reach: str
    reroute: tuple
    delivery: str
    source: str | None = None

    def to_dict(self):
        return {"role": self.role, "board": self.board,
                "sessions": list(self.sessions), "reach": self.reach,
                "reroute": list(self.reroute), "delivery": self.delivery,
                "source": self.source}


def role_directory(routes, *, scope=None, observed=(), chairman="chairman"):
    """The role directory a fresh session renders, from routes and relations.

    Pure and offline-safe. ``routes`` is ``derive_routes``' ``{"routes": [...]}``
    (or its list); ``scope`` holds the relative ``roles``/``boards`` tables a
    sender resolves through. One row per assignment role carries the recipient
    role, the canonical board, the reach (``interrupt`` when the route's ``wake``
    is enabled, else ``check-in``), the loop-free reroute chain and the observed
    delivery state (``UNKNOWN`` with no controller evidence)."""
    rows = []
    for route in _route_rows(routes):
        role = route.get("role")
        if not role:
            continue
        rows.append(DirectoryRow(
            role=role,
            board=route.get("board"),
            sessions=tuple(s for s in (route.get("session"),) if s),
            reach="interrupt" if route.get("wake", True) else "check-in",
            reroute=reroute_chain(
                role, lead_of=lambda r: _directory_lead(r, scope),
                chairman=chairman),
            delivery=_route_delivery(route, observed),
            source=route.get("source")))
    rows.sort(key=lambda row: (row.role, row.board or ""))
    return {"version": 1, "rows": [row.to_dict() for row in rows]}


def render_directory(directory):
    lines = [f"role directory: {len(directory['rows'])} role(s)"]
    for row in directory["rows"]:
        lines.append(f"- {row['role']} -> {row['board'] or 'no board'} "
                     f"[{row['reach']}, {row['delivery']}]: reroute "
                     + " -> ".join(row["reroute"]))
    return "\n".join(lines) + "\n"


def held_checkins(observations, *, role, run=None, repo=None, now=None, seen=()):
    """Held check-ins for ``role``, deduplicated by board-native identity.

    A continuing role's ``STATUS``/``CLAIM`` -- or a ``to: all`` broadcast -- is
    surfaced on wake, so a fresh session inherits the last one instead of losing
    it at a handoff. Rows dedupe on ``(repo, issue, comment_id)``, so the same
    comment read through two subscriptions is one row, and on the logical
    ``(run, message_id)`` identity ``seen`` already holds. The newest observation
    per identity wins; a row carries no obligation (``next_actor`` is ``-``)."""
    now = _utc(now) or datetime.now(timezone.utc)
    seen = set(seen)
    latest = {}
    for item in observations:
        message = item.message
        if message is None or message.message_type not in CHECKIN_TYPES:
            continue
        if message.to_role not in (role, "all"):
            continue
        if not getattr(item, "eligible", True):
            continue
        if item.observed_at is not None and item.observed_at > now:
            continue
        if run is not None and message.run != run:
            continue
        if (message.run, message.message_id) in seen:
            continue
        latest[(repo, item.segment_issue, item.comment_id)] = item
    rows = []
    for item in latest.values():
        message = item.message
        rows.append({
            "group": "held", "direction": "held",
            "message_id": message.message_id, "run": message.run,
            "kind": message.message_type,
            "subject": f"{message.from_role} -> {message.to_role}",
            "opened_at": item.observed_at.isoformat() if item.observed_at else None,
            "reason_open": "held check-in; read on wake before acting",
            "next_actor": "-", "root_ref": item.evidence,
            "evidence": [item.evidence], "guarded": None,
            "coverage": "unknown" if item.observed_at is None else "complete",
            "verified": _verified(item), "exception": False})
    rows.sort(key=lambda row: (row["opened_at"] or "", row["message_id"]))
    return rows


def _observation_status(item):
    """An observation's observed delivery status, or ``None`` (never guessed).

    The status is read from a ``status`` attribute -- an ``ObservedMessage`` a
    later controller decorates -- or a ``status`` mapping key; a missing or
    non-string status is ``None``, so nothing is inferred."""
    status = getattr(item, "status", None)
    if status is None and isinstance(item, Mapping):
        status = item.get("status")
    return status if isinstance(status, str) and status else None


def rerouted_entries(observations, *, role, lead_of=None, run=None, repo=None,
                     chairman="chairman", now=None):
    """Entries ``role`` sent whose observed delivery status is ``rerouted``.

    A timed-out recipient's interrupt is rerouted once along ``target ->
    accountable Lead -> Chairman -> BLOCKED`` (``reroute_chain``); the entry
    nonetheless stays in the *sender's* ``otto board outstanding``, carrying
    ``status: rerouted`` and the chain it took, so a reroute never silently
    drops the sender's mail. The status is *observed*, never guessed, and rows
    dedupe on ``(repo, issue, comment_id)`` exactly as ``held_checkins`` does."""
    now = _utc(now) or datetime.now(timezone.utc)
    latest = {}
    for item in observations:
        message = item.message
        if (message is None or _observation_status(item) != REROUTED
                or message.from_role != role):
            continue
        if run is not None and message.run != run:
            continue
        if not getattr(item, "eligible", True):
            continue
        if item.observed_at is not None and item.observed_at > now:
            continue
        latest[(repo, item.segment_issue, item.comment_id)] = item
    rows = []
    for item in latest.values():
        message = item.message
        rows.append({
            "group": "rerouted", "status": REROUTED, "direction": "rerouted",
            "message_id": message.message_id, "run": message.run,
            "kind": message.message_type,
            "subject": f"{message.from_role} -> {message.to_role}",
            "opened_at": item.observed_at.isoformat() if item.observed_at else None,
            "reason_open": ("sent entry was rerouted: the addressed recipient is "
                            "paused, so its interrupt rerouted along the "
                            "accountable chain"),
            "reroute": list(reroute_chain(message.to_role, lead_of=lead_of,
                                          chairman=chairman)),
            "next_actor": "-", "root_ref": item.evidence,
            "evidence": [item.evidence], "guarded": None,
            "coverage": "unknown" if item.observed_at is None else "complete",
            "verified": _verified(item), "exception": False})
    rows.sort(key=lambda row: (row["opened_at"] or "", row["message_id"]))
    return rows
