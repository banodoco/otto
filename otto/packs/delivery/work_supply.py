"""LS-3: the Lead's continuous supply from approved work.

A Lead is supplied from records that already exist. The owner writes one
**ordered approved-project reference list** in ``strategy.md`` -- the section
:data:`ORDER_HEADING`, whose accountable writer is named beside it. This reader
joins that order to the workspace's own **accepted scope**, **current lane
membership**, **prerequisites**, **holds** and **custody**, and resolves it
against **trusted effective authority**: ``otto.permissions`` read through
``otto.packs.delivery.software_lifecycle.trusted_delegation``, never ``.otto/permissions.toml``
directly, which is inert while the declaration does not enrol a ledger.

The supply signal is the existing ``FEED`` check-in word
(``otto.packs.boards.checkin.FLOW_DECISIONS``, parsed by ``otto.packs.boards.checkin.parse_flow``);
:func:`route_flow` reads it, it does not re-declare it. ``FEED`` is a
**non-authorizing signal and ask**: it names the reference a Lead could place,
and the placement is authorized only by the workspace's trusted effective
delegation, never by the ``FEED`` word itself. ``DRAIN`` wins, and an unknown or
absent measurement authorizes nothing. A missing, expired or revoked delegation
refuses with no silent default. No second ledger, state, signal or review
authority is introduced.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING
import re

from ..boards.checkin import FLOW_DECISIONS, parse_flow

if TYPE_CHECKING:  # pragma: no cover - typing only
    from .software_lifecycle import Delegation

#: The one section the owner writes the ordered references in, and the label
#: that names the accountable writer beside it.
ORDER_HEADING = "Approved project references"
WRITER_LABEL = "Accountable writer"
#: The document the order is authored in, read from the workspace root.
STRATEGY_DOCUMENT = "strategy.md"

#: The canonical project link a reference is written with
#: (``projects/<slug>/plan.md``).
_PROJECT_LINK = re.compile(r"\([^)]*?\bprojects/(?P<slug>[a-z0-9][a-z0-9-]*)/plan\.md\)")
#: A backticked project id, the fallback shape for a reference with no link.
_TICKED = re.compile(r"`(?P<slug>[a-z0-9][a-z0-9-]*)`")
#: One ordered-list row, with its authored position.
_ORDERED = re.compile(r"^[ \t]*(?P<number>\d+)\.[ \t]+(?P<body>\S.*?)[ \t]*$", re.MULTILINE)
#: The bold writer label and its inline value.
_WRITER = re.compile(r"^\*\*" + WRITER_LABEL + r":?\*\*[ \t]*(?P<value>\S.*?)[ \t]*$",
                     re.MULTILINE)


@dataclass(frozen=True)
class ApprovedReference:
    """One ordered approved-project reference the owner writes.

    ``position`` is its authored order (1-based); ``project`` is the project
    identity it names, or ``None`` when the row names no project the reader can
    resolve -- such a row is surfaced, never silently dropped.
    """

    position: int
    project: str | None
    text: str


@dataclass(frozen=True)
class SupplyCandidate:
    """One approved reference joined to the workspace's own records.

    The join is read-only and derives only from what the workspace already
    authored: ``scope`` is the project's accepted ``Status``; ``lane`` is its
    current lane membership (``None`` when it sits in no current lane, or the
    sorted names when membership is ambiguous); ``prerequisites`` are the
    ``waits-on`` targets it declares; ``holds`` are the open decision rows that
    hold it; ``custody`` is the project's declared ``Owner``. A candidate is
    ``eligible`` when it names an accepted, unheld project, and ``authorized``
    when the workspace's trusted effective delegation additionally authorizes
    the lead's placement.
    """

    reference: ApprovedReference
    project: str | None
    scope: str | None
    lane: str | None
    prerequisites: tuple[str, ...]
    holds: tuple[str, ...]
    custody: str | None
    eligible: bool
    authorized: bool


@dataclass(frozen=True)
class SupplyRead:
    """The whole supply read: the order, its join, and the delegation folded in."""

    writer: str | None
    order: tuple[ApprovedReference, ...]
    candidates: tuple[SupplyCandidate, ...]
    delegation: "Delegation"

    @property
    def authorized(self) -> bool:
        """Whether the workspace's trusted effective delegation is live.

        Resolved by ``otto.packs.delivery.software_lifecycle.trusted_delegation`` alone, so an
        absent, expired or revoked grant is ``False`` with no silent default.
        """
        return self.delegation.authorized

    @property
    def eligible_candidate(self) -> SupplyCandidate | None:
        """The first eligible reference in authored order, or ``None``."""
        return next((candidate for candidate in self.candidates if candidate.eligible), None)

    @property
    def authorized_candidate(self) -> SupplyCandidate | None:
        """The first eligible reference the trusted delegation authorizes, or ``None``."""
        return self.eligible_candidate if self.authorized else None


def read_order(text: str) -> tuple[str | None, tuple[ApprovedReference, ...]]:
    """The accountable writer and the ordered references in one ``strategy.md``.

    The section is read between :data:`ORDER_HEADING` and the next ``## ``.
    An absent section reads as no order (``None``, ``()``), so a workspace that
    has not authored the list supplies nothing rather than failing.
    """
    body = _section(text or "", ORDER_HEADING)
    if body is None:
        return None, ()
    match = _WRITER.search(body)
    writer = match.group("value").strip() if match else None
    references = tuple(
        ApprovedReference(number, _project_of(found.group("body")),
                          found.group("body").strip())
        for number, found in enumerate(_ORDERED.finditer(body), 1)
    )
    return writer, references


def _section(text: str, heading: str) -> str | None:
    """The body lines of ``## <heading>``, or ``None`` when the section is absent."""
    lines = text.splitlines()
    start = None
    for index, line in enumerate(lines):
        if line.strip() == f"## {heading}":
            start = index + 1
            break
    if start is None:
        return None
    body: list[str] = []
    for line in lines[start:]:
        if line.startswith("## "):
            break
        body.append(line)
    return "\n".join(body)


def _project_of(row: str) -> str | None:
    """The project identity a reference row names, or ``None``."""
    match = _PROJECT_LINK.search(row)
    if match:
        return match.group("slug")
    match = _TICKED.search(row)
    return match.group("slug") if match else None


def read_supply(root, *, at=None, strategy: str | None = None) -> SupplyRead:
    """The supply read for one workspace root.

    The order is read from ``<root>/strategy.md`` (or ``strategy`` when a caller
    supplies the text), joined to the workspace's records and resolved against
    its trusted effective delegation. Read-only: it writes nothing and reads no
    live ledger the declaration does not enrol.
    """
    from ...config import load_workspace
    from .delivery_guards import _graph

    root = Path(root)
    if strategy is None:
        path = root / STRATEGY_DOCUMENT
        strategy = path.read_text(encoding="utf-8") if path.is_file() else ""
    writer, order = read_order(strategy)
    delegation = _delegation(root, at=at)
    try:
        workspace = load_workspace(root)
        records, index = _graph(workspace)
    except (OSError, UnicodeError, ValueError):
        records, index = {}, None
    candidates = tuple(
        _candidate(reference, records, index, root, delegation) for reference in order)
    return SupplyRead(writer, order, candidates, delegation)


def _delegation(root, *, at=None):
    from .software_lifecycle import trusted_delegation

    return trusted_delegation(root, at=at)


def _candidate(reference, records, index, root, delegation) -> SupplyCandidate:
    from ...ids import RecordRef

    project = reference.project
    if project is None:
        return SupplyCandidate(reference, None, None, None, (), (), None, False, False)
    ref = RecordRef("project", project)
    record = records.get(ref)
    scope = _status(record)
    lane = _current_lane(ref, records, index)
    prerequisites = _prerequisites(ref, index)
    holds = _holds(root, project, delegation)
    custody = None
    if record is not None:
        custody = (record.fields.get("Owner") or "").strip() or None
    eligible = record is not None and scope is not None and scope in _ACCEPTED and not holds
    authorized = eligible and delegation.authorized
    return SupplyCandidate(reference, project, scope, lane, prerequisites, holds,
                           custody, eligible, authorized)


def _status(record) -> str | None:
    return ((record.status or "").strip().lower() or None) if record is not None else None


def _current_lane(ref, records, index) -> str | None:
    """The current lane membership of one project, or ``None``.

    A project reached by one current lane names it; a project reached by several
    current lanes is ambiguous and read as the sorted names rather than an
    arbitrary edge, so a caller sees the conflict rather than a guess.
    """
    if index is None:
        return None
    from .delivery_guards import CURRENT

    lanes = sorted({str(edge.source) for edge in index.incoming(ref, "includes-project")
                    if _status(records.get(edge.source)) in CURRENT})
    if not lanes:
        return None
    return lanes[0] if len(lanes) == 1 else ", ".join(lanes)


def _prerequisites(ref, index) -> tuple[str, ...]:
    if index is None:
        return ()
    return tuple(sorted({str(edge.target) for edge in index.outgoing(ref, "waits-on")}))


def _holds(root, project, delegation) -> tuple[str, ...]:
    """The open decision rows that hold one project, read through LS-2's reader.

    An unscoped read (``scope=None``) surfaces every hold rather than guessing
    one, so a candidate carrying an unresolved decision is never read as free.
    The workspace's trusted effective delegation is threaded through, so an
    open **lead** row under a live delegation is resolved as the lead's own and
    does not hold the project, while an **owner** row -- and a lead row with no
    live delegation -- still does.
    """
    from .software_lifecycle import owner_decision_findings

    path = Path(root) / "projects" / project / "inputs.md"
    if not path.is_file():
        return ()
    read = owner_decision_findings(path.read_text(encoding="utf-8"),
                                   f"projects/{project}/inputs.md",
                                   delegation=delegation)
    return tuple(finding.message for finding in read.findings)


#: A project ``Status`` the supply read treats as accepted (drawn from the
#: workspace's own lifecycle vocabulary, not a second state).
_ACCEPTED = frozenset({"queued", "active", "running", "prepared"})


@dataclass(frozen=True)
class SupplyRoute:
    """The routing of one ``FEED``/``DRAIN`` measurement over a supply read.

    ``signal`` is the measurement word (``"FEED"``, ``"DRAIN"`` or ``None``): a
    signal only, never an authorization. ``ask`` is the non-authorizing ask
    ``FEED`` surfaces to the Lead. ``placement`` is the reference a delegated
    placement may launch; it is ``None`` unless the measurement reads ``FEED``,
    an eligible reference exists **and** the workspace's trusted effective
    delegation is live -- so ``FEED`` alone, ``DRAIN`` and an unknown
    measurement all authorize nothing.
    """

    signal: str | None
    ask: str | None
    placement: str | None
    reason: str


def flow_decision(measurement) -> str | None:
    """The ``FEED``/``DRAIN`` word one measurement reads, or ``None``.

    Accepts an authored ``FLOW:`` line or a check-in body (parsed by
    ``otto.packs.boards.checkin.parse_flow``) or a mapping carrying ``decision``. Anything
    else -- a malformed line, an unknown word, a missing measurement -- is
    ``None``, so an unknown measurement never reads as a decision.
    """
    if measurement is None:
        return None
    if isinstance(measurement, Mapping):
        word = str(measurement.get("decision", "")).strip().upper()
        return word if word in FLOW_DECISIONS else None
    parsed = parse_flow(str(measurement))
    return parsed["decision"] if parsed else None


def route_flow(measurement, *, supply: SupplyRead) -> SupplyRoute:
    """Route one ``FEED``/``DRAIN`` measurement over a supply read.

    ``DRAIN`` wins: the lane drains and nothing is placed, whatever the order
    holds. ``FEED`` is a non-authorizing signal and ask, and its ask names the
    reference the Lead would consider; a placement is authorized only by the
    workspace's trusted effective delegation (``supply.authorized``), so an
    absent, expired or revoked grant refuses with no silent default. An unknown
    or absent measurement authorizes nothing.
    """
    decision = flow_decision(measurement)
    if decision is None:
        return SupplyRoute(
            None, None, None,
            "no FLOW measurement reads as FEED or DRAIN: an unknown or absent "
            "measurement authorizes no launch")
    if decision == "DRAIN":
        return SupplyRoute(
            "DRAIN", None, None,
            "DRAIN wins: the lane drains, so nothing is placed whatever the "
            "order holds")
    eligible = supply.eligible_candidate
    if eligible is None:
        return SupplyRoute(
            "FEED", "the order holds no eligible reference to place", None,
            "FEED is a non-authorizing ask, and no eligible reference is "
            "available, so no launch is authorized")
    if not supply.authorized:
        return SupplyRoute(
            "FEED", f"consider placing {eligible.project}", None,
            "FEED is a non-authorizing ask, and the workspace's trusted "
            "effective authority carries no live, bounded delegation for the "
            "lead's placement, so no launch is authorized")
    return SupplyRoute(
        "FEED", f"consider placing {eligible.project}", eligible.project,
        "FEED names the next approved reference; the workspace's trusted "
        "effective delegation authorizes the placement")
