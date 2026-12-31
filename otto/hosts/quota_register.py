"""MQ-6: the redacted Machine Allocations register, published from Fleet and never into it.

Fleet is the record. This module renders a *view* of it for one audience: one issue
summary and one comment per allocation on a single configured Hub destination.
Publication reads Fleet through the store's read-only methods and holds no writer,
provider or authority, so no retry, outage, deletion or rotation can start a
machine, move a charge or change a permission. A workspace with no destination
publishes nothing and reaches no Hub: its Fleet decisions and history are the same.

What a reader sees
------------------

* The **summary** (the issue body's publisher block): Fleet revision, last
  successful sync, coverage, unresolved discrepancies, the distinct fleet total
  once, running machines apart from held reservations and pending cleanup, and
  one row per enabled scope. Scope rows overlap by design (a parent holds what its
  children hold), so nothing here ever sums them.
* One **comment per allocation**, found by its stable ``message_id:`` marker. The
  same comment is edited through binding, extension, stop, handoff, release and
  final disposition and kept after retirement. A replacement is a new allocation
  that links its predecessor.

Publication rules
-----------------

Updates are serialized per destination. Given a ``state_dir`` the serialization is an
``fcntl.flock`` file lock, so independent publisher processes queue instead of racing, and the
publication state (pending revisions, consecutive failures, the open escalation, the last
synced revision and time) is kept in an atomically replaced JSON file, so a publisher restarted
during an outage still owes what it owed. Before any write the publisher checks that the Hub
authenticates it as the destination's authorized writer, and refuses with no Hub write otherwise.
Before any post the comments are scanned
for the allocation's marker, so a reply lost after the Hub accepted the write
never produces a second comment. An older revision never overwrites a newer one,
only comments the publisher wrote are edited or deleted, and when several carry one marker
the one with the highest ``fleet_revision`` stands: only older copies are removed. A missed revision
stays *pending* until the register has been compared with Fleet. After an outage
one pass restores every active, unresolved and retained retired allocation,
including one that started and finished while the Hub was down. A deleted comment
is rebuilt from Fleet. A rotated thread is followed along its verified
``otto-board-continuation`` chain, so there is one current destination. A changed
destination or visibility is refused until the audience is verified again. A
persistent fault becomes one repair escalation, delivered through an injected
callback to the destination's recovery contact.

Privacy
-------

Only allowlisted fields leave Fleet: opaque ids, role aliases, approved run
references, times, status and links. Provider identifiers, access details,
private briefs and sensitive costs have no field to travel in, and every body is
checked by :func:`assert_redacted` before it is sent.

Privacy follows the whole ancestry of a scope. A lane key does not name its release, so one lane can
sit under a public and a private release. A scope is withheld when any scope that could sit above it
is private; where the ancestry is ambiguous and a private scope exists, it is withheld too, and a
parent is never guessed. A withheld entry carries no configured links and only a generic status.
"""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
import threading
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Iterable, Iterator, Mapping, Protocol, Sequence

from ..core.board_reader import (
    MESSAGE_ID_MARKER,
    BoardReadError,
    continuation_line,
    continuation_link,
    message_marker,
)
from ..core.machine_quotas import LEVELS, QuotaError, ScopePath
from .fleet_quota_writer import FleetAllocation, FleetQuotaStore

DEFAULT_ADDRESS = "utility:machine-allocations"
MARKER_PREFIX = "alloc-reg-"
SUMMARY_START = "<!-- machine-allocations:start -->"
SUMMARY_END = "<!-- machine-allocations:end -->"
ESCALATE_AFTER = 3
"""Consecutive failed passes before one repair escalation is raised."""

_REPOSITORY = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9_.-]+")
_MARKER_LINE = re.compile(rf"^{re.escape(MESSAGE_ID_MARKER)}({MARKER_PREFIX}[0-9a-f]+)[ \t]*$", re.MULTILINE)
_REVISION_LINE = re.compile(r"^fleet_revision: (\d+)[ \t]*$", re.MULTILINE)
_LINK = re.compile(r"https://(?P<host>[A-Za-z0-9.-]+)/[A-Za-z0-9._~:/#@!&'()*+,;=%-]*")


# --------------------------------------------------------------------------- #
# Errors
# --------------------------------------------------------------------------- #

class RegisterRefused(QuotaError):
    """Publication refused, closed. Nothing was written to the Hub."""


class PrivacyViolation(RegisterRefused):
    """A body held something the audience may not see. It was never sent."""

    def __init__(self, label: str) -> None:
        super().__init__("privacy-violation", f"refused to publish: {label}")


class StaleRevision(RegisterRefused):
    """An older revision tried to replace a newer one. The newer one stands."""

    def __init__(self, marker: str, offered: int, current: int) -> None:
        self.marker = marker
        super().__init__("stale-revision", f"{marker}: revision {offered} is older than {current}")


class HubError(Exception):
    """The Hub could not complete a call."""


class HubOutageError(HubError):
    """The Hub was unreachable. The call had no effect."""


class HubReplyLost(HubError):
    """The call may have taken effect. Read the Hub before repeating it."""


# --------------------------------------------------------------------------- #
# Destination and audience
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class RegisterDestination:
    """The one Hub issue the register is published to, with everything its owner pinned."""

    repository: str
    issue: int
    hub_owner: str
    approved_audience: str
    authorized_writer: str
    recovery_contact: str
    address: str = DEFAULT_ADDRESS
    stale_after_seconds: int = 900

    def __post_init__(self) -> None:
        if _REPOSITORY.fullmatch(self.repository or "") is None:
            raise RegisterRefused("invalid-destination", "repository must be owner/name")
        if type(self.issue) is not int or self.issue < 1:
            raise RegisterRefused("invalid-destination", "issue must be a positive integer")
        for name in ("hub_owner", "approved_audience", "authorized_writer", "recovery_contact", "address"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value or value != value.strip() or " " in value:
                raise RegisterRefused("invalid-destination", f"{name} must be one non-empty word")
        if type(self.stale_after_seconds) is not int or self.stale_after_seconds < 1:
            raise RegisterRefused("invalid-destination", "stale_after_seconds must be a positive integer")

    @property
    def fingerprint(self) -> str:
        """Identity of what the audience check covered. The refresh window is not part of it."""

        parts = (self.address, self.repository, str(self.issue), self.hub_owner, self.approved_audience,
                 self.authorized_writer, self.recovery_contact)
        return hashlib.sha256("|".join(parts).encode()).hexdigest()


class AudiencePolicy:
    """Who may read the register, which scopes it must hide, and who verified it.

    Publication needs a current verification: one made for this exact destination,
    against the visibility the Hub reports now. A change of either invalidates it
    until :meth:`verify` is called again.
    """

    def __init__(self, *, role_aliases: Mapping[str, str] | None = None,
                 private_scopes: Iterable[str] = (), links: Mapping[str, Sequence[str]] | None = None,
                 safe_link_hosts: Iterable[str] = ("github.com",), opaque_salt: str = DEFAULT_ADDRESS) -> None:
        self.role_aliases = dict(role_aliases or {})
        self.private_scopes = frozenset(private_scopes)
        self.links = {key: tuple(value) for key, value in (links or {}).items()}
        self.safe_link_hosts = frozenset(safe_link_hosts)
        self.opaque_salt = opaque_salt
        self._verified: tuple[str, str] | None = None
        self.verified_by: str | None = None

    @property
    def verified(self) -> bool:
        return self._verified is not None

    def verify(self, destination: RegisterDestination, *, observed_visibility: str, verified_by: str) -> None:
        """Record that ``verified_by`` confirmed the Hub shows this destination only to its approved audience."""

        if observed_visibility != destination.approved_audience:
            raise RegisterRefused(
                "audience-unverified",
                f"the Hub shows {destination.address} to {observed_visibility!r}, not {destination.approved_audience!r}")
        self._verified = (destination.fingerprint, observed_visibility)
        self.verified_by = verified_by

    def check(self, destination: RegisterDestination, observed_visibility: str) -> None:
        """Fail closed. A visibility that moved revokes the verification until it is repeated."""

        if self._verified is None or self._verified[0] != destination.fingerprint:
            raise RegisterRefused("audience-unverified",
                                  f"verify the audience of {destination.address} before publishing")
        if observed_visibility != self._verified[1]:
            self._verified = None
            raise RegisterRefused("audience-unverified",
                                  f"the Hub now shows {destination.address} to {observed_visibility!r}")

    def opaque(self, kind: str, value: str, length: int = 12) -> str:
        return hashlib.sha256(f"{self.opaque_salt}|{kind}|{value}".encode()).hexdigest()[:length]

    def alias(self, actor: str | None) -> str:
        if actor is None:
            return "unknown"
        return self.role_aliases.get(actor) or f"role-{self.opaque('actor', actor, 8)}"

    def is_private(self, scope_key: str, ancestors: Iterable[str] = ()) -> bool:
        """A scope is private when it, a parent, or its workspace is. ``ancestors`` are the parents known to the caller.

        A release or lane key names its workspace, so a private workspace hides them even when no
        parent link is known.
        """

        level, _, rest = scope_key.partition(":")
        keys = {scope_key, *ancestors}
        if level in ("release", "lane"):
            keys.add(f"workspace:{rest.split('/')[0]}")
        return not keys.isdisjoint(self.private_scopes)

    def scope_ref(self, scope_key: str, ancestors: Iterable[str] = ()) -> str:
        if self.is_private(scope_key, ancestors):
            return f"restricted:{self.opaque('scope', scope_key, 8)}"
        return scope_key

    def safe_links(self, key: str, extra: Iterable[str] = ()) -> tuple[str, ...]:
        """Only https links to approved hosts. Anything else is dropped, not rewritten."""

        kept = []
        for link in (*self.links.get(key, ()), *extra):
            found = _LINK.fullmatch(link)
            if found and found["host"] in self.safe_link_hosts and "@" not in link and "?" not in link:
                kept.append(link)
        return tuple(kept)


# --------------------------------------------------------------------------- #
# The privacy fence
# --------------------------------------------------------------------------- #

_FORBIDDEN = (
    ("a provider instance id", re.compile(r"\bi-[0-9a-f]{8,17}\b")),
    ("an ARN", re.compile(r"arn:aws[a-z-]*:")),
    ("an account id", re.compile(r"(?<![\w:-])\d{12}(?![\w-])")),
    ("a long hex token", re.compile(r"\b[0-9a-f]{32,}\b")),
    ("an access key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("a GitHub token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{16,}\b")),
    ("remote access details", re.compile(r"(?i)\bssh\b|\bssm\b|ssh-(?:rsa|ed25519)|-----BEGIN")),
    ("a provider client token", re.compile(r"(?i)client[ _-]?token|provider[ _-]?token")),
    ("a private brief", re.compile(r"(?i)private[ _-]?brief")),
    ("a raw cost", re.compile(r"\$\s?\d|(?i:\busd\b)")),
)


def assert_redacted(text: str, *, secrets: Iterable[str] = ()) -> str:
    """Return ``text`` if it carries nothing outside the allowlist; otherwise raise.

    ``secrets`` are exact values (a provider token, a host id) that must not appear
    however they are spelled. The error names the kind of leak, never the value.
    """

    for label, pattern in _FORBIDDEN:
        if pattern.search(text):
            raise PrivacyViolation(label)
    for secret in secrets:
        if secret and secret in text:
            raise PrivacyViolation("an exact provider value")
    return text


# --------------------------------------------------------------------------- #
# Fleet readings
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class FleetSnapshot:
    """One consistent reading of Fleet.

    ``revisions`` is each allocation's last history sequence and ``births`` its first,
    which orders allocations that were reserved within the same second.
    """

    at: float
    allocations: tuple[FleetAllocation, ...]
    events: Mapping[str, tuple[str, ...]]
    revisions: Mapping[str, int]
    births: Mapping[str, int]
    fleet_revision: int
    ceilings: Mapping[str, int]

    @property
    def live(self) -> tuple[FleetAllocation, ...]:
        return tuple(a for a in self.allocations if a.counted)


def read_fleet(store: FleetQuotaStore, ceilings: Mapping[str, int], now: float) -> FleetSnapshot:
    """Read allocations and history without writing. Retries until no allocation changed under the read."""

    for _ in range(5):
        first = store.allocations()
        history = {a.allocation_id: store.history(a.allocation_id) for a in first}
        if store.allocations() == first:
            revisions = {key: events[-1].sequence if events else 0 for key, events in history.items()}
            births = {key: events[0].sequence if events else 0 for key, events in history.items()}
            return FleetSnapshot(
                now, first, {key: tuple(e.event for e in events) for key, events in history.items()},
                revisions, births, max(revisions.values(), default=0), dict(ceilings))
    raise RegisterRefused("snapshot-inconsistent", "Fleet kept changing while it was read; try again")


@dataclass(frozen=True)
class HandoffRecord:
    """An earlier handoff (for example MQ-0A or MQ-0W) that has no Fleet reservation.

    Missing facts stay ``None`` and are shown as unknown rather than guessed.
    """

    handoff_id: str
    project_ref: str
    status: str
    revision: int
    run_ref: str | None = None
    requester: str | None = None
    holder: str | None = None
    accountable_scope: str | None = None
    cleanup_owner: str | None = None
    started_at: float | None = None
    lease_expires_at: float | None = None
    links: tuple[str, ...] = ()
    #: Scope keys known to sit above ``accountable_scope``. They add to what Fleet's own ancestry says.
    ancestors: tuple[str, ...] = ()


# --------------------------------------------------------------------------- #
# The allowlisted view
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class RedactedAllocationEntry:
    """Everything one comment may say. There is no field for anything else."""

    allocation_id: str
    kind: str
    project_ref: str
    run_ref: str
    requester: str
    scope_ref: str
    holder: str
    started_at: float | None
    lease_expires_at: float | None
    status: str
    cleanup_owner: str
    predecessor: str | None
    links: tuple[str, ...]
    revision: int
    evidence: str
    restricted: bool
    #: ``"Released at"`` or ``"Cancelled at"`` once the allocation is retired; then the holder is the last one.
    closed_label: str | None = None
    closed_at: float | None = None

    @property
    def marker_id(self) -> str:
        return MARKER_PREFIX + self.allocation_id.removeprefix("alloc-")


_HELD = {"reserved": "held (reserved, not started)", "booting": "held (starting)",
         "stopped_assigned": "held (stopped)", "uncertain": "held (launch outcome unknown)"}


def phase(allocation: FleetAllocation, now: float) -> tuple[str, str]:
    """``(category, words)``: the one classification the summary counts and every comment shows.

    Category is running, held, cleanup or retired. A machine whose lease has ended, or that is being
    released, is pending cleanup whatever Fleet's state says; it is never shown as running.
    """

    if allocation.state == "released":
        return "retired", f"released ({allocation.disposition or 'disposition unknown'})"
    if not allocation.counted:
        return "retired", allocation.state.replace("_", " ")
    if allocation.state == "draining":
        return "cleanup", "pending cleanup (release requested)"
    if allocation.lease_expires_at is not None and allocation.lease_expires_at <= now:
        return "cleanup", "pending cleanup (lease expired)"
    if allocation.state == "active":
        return "running", "running"
    return "held", _HELD.get(allocation.state, f"held ({allocation.state.replace('_', ' ')})")


#: What a withheld entry may say about its phase. Nothing else crosses: no disposition, no free text.
_RESTRICTED_PHASE = {"running": "running", "held": "held", "cleanup": "pending cleanup", "retired": "retired"}
#: The closed set of words a withheld handoff's own status may be mapped to, by its first word.
_RESTRICTED_HANDOFF = {"ready": "ready", "waiting": "waiting", "blocked": "blocked", "cleared": "cleared",
                       "closed": "closed", "complete": "complete", "completed": "complete",
                       "cancelled": "cancelled", "canceled": "cancelled"}


def _generic_handoff_status(status: str) -> str:
    words = re.findall(r"[a-z]+", status.lower())
    return _RESTRICTED_HANDOFF.get(words[0], "withheld") if words else "withheld"


class _Ancestry:
    """What sits above each scope. Lane and release keys do not name their parent, so this is learned.

    :meth:`chain` is the ancestry that limits a scope's headroom: the parents Fleet has seen, else
    the scopes that could be its parent. :meth:`above` is the ancestry privacy must consider: those,
    plus every possible parent whenever the parent level holds more than one scope. A parent is never guessed.

    ``hidden`` are scopes Fleet may no longer show but that once could have been a parent: the audience's private
    scopes and the ancestry earlier handoffs recorded. They count as possible parents for :meth:`above` only, so a
    lane that once served a private release stays withheld after that release leaves the current ceilings.
    """

    def __init__(self, snapshot: "FleetSnapshot", hidden: Iterable[str] = ()) -> None:
        self._observed: dict[str, set[str]] = {}
        self._hidden = set(hidden)
        self._universe = set(snapshot.ceilings)
        for allocation in snapshot.allocations:
            for path in (allocation.scope, allocation.donor_scope):
                if path is None:
                    continue
                keys = list(path.keys().values())
                self._universe.update(keys)
                self._observed.setdefault(keys[0], set())
                for parent, child in zip(keys, keys[1:]):
                    self._observed.setdefault(child, set()).add(parent)
        self._memo: dict[tuple[str, bool], frozenset[str]] = {}

    def _options(self, key: str, cautious: bool) -> set[str]:
        level, _, rest = key.partition(":")
        if level not in LEVELS:
            return set()
        workspace = None if level == "portfolio" else rest.split("/")[0]
        universe = self._universe | self._hidden if cautious else self._universe
        for broader in reversed(LEVELS[:LEVELS.index(level)]):
            options = {k for k in universe if k.partition(":")[0] == broader
                       and (broader == "portfolio" or k.partition(":")[2].split("/")[0] == workspace)}
            if options:
                return options
        return set()

    def _parents(self, key: str, cautious: bool) -> set[str]:
        observed = self._observed.get(key)
        if observed is None:
            return self._options(key, cautious)
        if cautious:
            options = self._options(key, True)
            if len(options) > 1:
                return observed | options
        return observed

    def _walk(self, key: str, cautious: bool) -> frozenset[str]:
        found = self._memo.get((key, cautious))
        if found is None:
            seen: set[str] = set()
            todo = [key]
            while todo:
                for parent in self._parents(todo.pop(), cautious):
                    if parent != key and parent not in seen:
                        seen.add(parent)
                        todo.append(parent)
            found = self._memo[(key, cautious)] = frozenset(seen)
        return found

    def chain(self, key: str) -> frozenset[str]:
        return self._walk(key, False)

    def above(self, key: str) -> frozenset[str]:
        return self._walk(key, True)

    def above_path(self, *paths: ScopePath | None) -> frozenset[str]:
        return frozenset(a for path in paths if path is not None
                         for key in path.keys().values() for a in self.above(key))


def _handoff_ancestors(records: Iterable[HandoffRecord]) -> tuple[str, ...]:
    """Every ancestor any supplied handoff recorded, whether or not Fleet still shows it."""

    return tuple(key for record in records for key in record.ancestors)


def _evidence(allocation: FleetAllocation, events: Sequence[str]) -> str:
    if not events:
        return "partial: no Fleet history retained for this allocation"
    if allocation.state == "released" and "release" not in events:
        return "partial: final disposition not corroborated by Fleet history"
    if allocation.state == "cancelled_before_launch" and "cancelled" not in events:
        return "partial: cancellation not corroborated by Fleet history"
    return "complete"


def redact_allocation(allocation: FleetAllocation, *, revision: int, events: Sequence[str], now: float,
                      audience: AudiencePolicy, predecessor: str | None = None,
                      ancestors: Iterable[str] = ()) -> RedactedAllocationEntry:
    """Project one Fleet allocation onto the allowlist. A scope private to this audience is withheld.

    ``ancestors`` are further scopes that could sit above the allocation's scopes; one private among them withholds it.
    """

    keys = tuple(allocation.scope.keys().values())
    donor = tuple(allocation.donor_scope.keys().values()) if allocation.donor_scope else ()
    above = tuple(ancestors)
    restricted = any(audience.is_private(key, above) for key in (*keys, *donor))
    opaque = audience.opaque("allocation", allocation.allocation_id)
    category, words = phase(allocation, now)
    closed = category == "retired"
    return RedactedAllocationEntry(
        allocation_id=f"alloc-{opaque}", kind="allocation",
        project_ref=(f"restricted:{audience.opaque('project', allocation.demand.workspace, 8)}"
                     if restricted else allocation.demand.workspace),
        run_ref=(f"restricted:{audience.opaque('run', str(allocation.demand), 8)}"
                 if restricted else f"{allocation.demand.project_run}/{allocation.demand.slot_name}"),
        requester=audience.alias(allocation.requester),
        scope_ref=(f"restricted:{audience.opaque('scope', allocation.scope.key, 8)}" if restricted
                   else allocation.scope.key),
        holder=audience.alias(allocation.holder),
        started_at=allocation.first_launch_at, lease_expires_at=allocation.lease_expires_at,
        status=_RESTRICTED_PHASE[category] if restricted else words,
        cleanup_owner=audience.alias(allocation.cleanup_owner),
        predecessor=predecessor, links=() if restricted else audience.safe_links(allocation.allocation_id),
        revision=revision, evidence=_evidence(allocation, events), restricted=restricted,
        closed_label=("Released at" if allocation.state == "released" else "Cancelled at") if closed else None,
        closed_at=(allocation.released_at if allocation.state == "released" else allocation.updated_at)
        if closed else None)


def redact_handoff(record: HandoffRecord, audience: AudiencePolicy,
                   ancestors: Iterable[str] = ()) -> RedactedAllocationEntry:
    """Project one earlier handoff onto the allowlist.

    A handoff whose scope is unknown or not a scope key has no ancestry to check, so it is withheld whenever
    the audience has any private scope. A withheld handoff names no link and maps its status to a generic word.
    """

    scope = record.accountable_scope
    if scope is None or scope.partition(":")[0] not in LEVELS:
        restricted = bool(audience.private_scopes)
    else:
        restricted = audience.is_private(scope, (*record.ancestors, *ancestors))
    return RedactedAllocationEntry(
        allocation_id=f"alloc-{audience.opaque('handoff', record.handoff_id)}", kind="handoff",
        project_ref=(f"restricted:{audience.opaque('project', record.project_ref, 8)}" if restricted
                     else record.project_ref),
        run_ref=(f"restricted:{audience.opaque('run', record.run_ref or record.handoff_id, 8)}" if restricted
                 else record.run_ref or "unknown"),
        requester=audience.alias(record.requester),
        scope_ref=(f"restricted:{audience.opaque('scope', scope or record.handoff_id, 8)}" if restricted
                   else scope or "unknown"),
        holder=audience.alias(record.holder), started_at=record.started_at,
        lease_expires_at=record.lease_expires_at,
        status=_generic_handoff_status(record.status) if restricted else record.status,
        cleanup_owner=audience.alias(record.cleanup_owner), predecessor=None,
        links=() if restricted else audience.safe_links(record.handoff_id, record.links),
        revision=record.revision,
        evidence="partial: earlier handoff recorded outside Fleet; no Fleet reservation backs it",
        restricted=restricted)


def utc(timestamp: float | None) -> str:
    if timestamp is None:
        return "unknown"
    return datetime.fromtimestamp(timestamp, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def render_entry(entry: RedactedAllocationEntry, *, predecessor_url: str | None = None) -> str:
    """The body of one allocation comment. Its first lines are the stable marker and the revision."""

    started = "not started" if entry.started_at is None and entry.kind == "allocation" else utc(entry.started_at)
    lines = [
        "<!-- otto-machine-allocation -->",
        message_marker(entry.marker_id),
        f"fleet_revision: {entry.revision}",
        "",
        f"### {'Earlier handoff' if entry.kind == 'handoff' else 'Machine allocation'} `{entry.allocation_id}`"
        f" - **{entry.status}**",
        "",
        "| Field | Value |",
        "| --- | --- |",
        f"| Project | {entry.project_ref} |",
        f"| Run | {entry.run_ref} |",
        f"| Requester | {entry.requester} |",
        f"| Accountable scope | {entry.scope_ref} |",
        *([f"| Last holder | {entry.holder} |"] if entry.closed_label else [f"| Current holder | {entry.holder} |"]),
        f"| Started | {started} |",
        *([f"| {entry.closed_label} | {utc(entry.closed_at)} |"] if entry.closed_label
          else [f"| Lease expires | {utc(entry.lease_expires_at)} |"]),
        f"| Status | {entry.status} |",
        f"| Cleanup owner | {entry.cleanup_owner} |",
    ]
    if entry.predecessor:
        target = f"[{entry.predecessor}]({predecessor_url})" if predecessor_url else entry.predecessor
        lines.append(f"| Replaces | {target} |")
    for link in entry.links:
        lines.append(f"| Link | {link} |")
    lines.append(f"| Evidence | {entry.evidence} |")
    if entry.restricted:
        lines += ["", "Details for this scope are restricted and withheld from this audience."]
    lines += ["", "Check the issue summary above for last sync time and freshness; comments here are not requests.",
              "", "_A view of Fleet. Fleet is the record; this comment starts, stops and changes nothing._"]
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# The issue summary
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class ScopeRow:
    """One enabled scope. ``remaining`` is the tightest headroom of the scope and its parents."""

    scope: str
    ceiling: int | None
    held: int
    remaining: int | None
    effective_ceiling: int | None
    next_limiting_scope: str | None
    withheld: bool = False


@dataclass(frozen=True)
class RegisterSummary:
    at: float
    fleet_revision: int
    last_sync_at: float | None
    stale_after_seconds: int
    coverage_notes: tuple[str, ...]
    discrepancies: tuple[str, ...]
    pending: tuple[str, ...]
    rows: tuple[ScopeRow, ...]
    distinct_total: int
    running: int
    held: int
    pending_cleanup: int
    retired: int
    retired_storage_pending: int
    handoffs: int
    previous_threads: tuple[str, ...] = ()
    escalation: str | None = None

    @property
    def coverage(self) -> str:
        return "incomplete" if self.coverage_notes else "complete"

    @property
    def stale(self) -> bool:
        return self.last_sync_at is None or self.at - self.last_sync_at > self.stale_after_seconds


def build_summary(snapshot: FleetSnapshot, *, destination: RegisterDestination, audience: AudiencePolicy,
                  last_sync_at: float | None, discrepancies: Sequence[str] = (), pending: Sequence[str] = (),
                  handoffs: int = 0, previous_threads: Sequence[str] = (),
                  escalation: str | None = None, handoff_ancestors: Iterable[str] = ()) -> RegisterSummary:
    now, live = snapshot.at, snapshot.live
    held = {key: sum(1 for a in live if key in a.charged_keys)
            for key in {*snapshot.ceilings, *(k for a in live for k in a.charged_keys)}}
    ancestry = _Ancestry(snapshot, (*audience.private_scopes, *handoff_ancestors))

    def lineage(key: str) -> list[str]:
        """The scope and what limits it, narrowest first."""

        return sorted((key, *ancestry.chain(key)), key=lambda k: (-LEVELS.index(k.partition(":")[0]), k))

    rows = []
    for key in sorted({*snapshot.ceilings, *(k for k, n in held.items() if n)},
                      key=lambda k: (LEVELS.index(k.partition(":")[0]), k)):
        own = snapshot.ceilings.get(key)
        if not own and not held.get(key):
            continue                                   # a scope with a zero ceiling is not enabled
        if audience.is_private(key, ancestry.above(key)):
            rows.append(ScopeRow(audience.scope_ref(key, ancestry.above(key)), None, 0, None, None, None,
                                 withheld=True))
            continue
        limiting = None
        for step in lineage(key):                      # narrowest first; a tie goes to the broadest
            if step in snapshot.ceilings:
                room = snapshot.ceilings[step] - held.get(step, 0)
                if limiting is None or room <= limiting[0]:
                    limiting = (room, step)
        remaining = max(0, limiting[0]) if limiting else None
        rows.append(ScopeRow(
            key, own, held.get(key, 0), remaining,
            None if remaining is None else held.get(key, 0) + remaining,
            audience.scope_ref(limiting[1], ancestry.above(limiting[1])) if limiting else None))

    private = {key for key in (*snapshot.ceilings, *(k for a in snapshot.allocations for k in a.scope.keys().values()))
               if audience.is_private(key, ancestry.above(key))}
    notes = []
    if private:
        notes.append(f"incomplete coverage: {len(private)} private scope(s) redacted")
    if pending:
        notes.append(f"incomplete: {len(pending)} revision(s) pending publication")
    if discrepancies:
        notes.append(f"incomplete: {len(discrepancies)} unresolved discrepancy(ies)")

    categories = {a.allocation_id: phase(a, now)[0] for a in live}
    retired = [a for a in snapshot.allocations if not a.counted]
    return RegisterSummary(
        at=now, fleet_revision=snapshot.fleet_revision, last_sync_at=last_sync_at,
        stale_after_seconds=destination.stale_after_seconds, coverage_notes=tuple(notes),
        discrepancies=tuple(discrepancies), pending=tuple(pending), rows=tuple(rows),
        distinct_total=len(live),
        running=sum(1 for c in categories.values() if c == "running"),
        held=sum(1 for c in categories.values() if c == "held"),
        pending_cleanup=sum(1 for c in categories.values() if c == "cleanup"), retired=len(retired),
        retired_storage_pending=sum(1 for a in retired if a.retained_storage_gib > 0),
        handoffs=handoffs, previous_threads=tuple(previous_threads), escalation=escalation)


def render_summary(summary: RegisterSummary) -> str:
    """The publisher block of the issue body."""

    fresh = ("Not yet synced. Treat this page as STALE and ask Fleet." if summary.last_sync_at is None
             else f"Current until {utc(summary.last_sync_at + summary.stale_after_seconds)}. After that, treat "
                  "this page as STALE and ask Fleet, even if no banner appears.")
    lines = [SUMMARY_START, fresh, "", "## Machine Allocations - register summary", ""]
    if summary.stale:
        since = ("no successful sync yet" if summary.last_sync_at is None
                 else f"last successful sync {utc(summary.last_sync_at)}")
        lines += [f"> **STALE** - {since}; the refresh window is {summary.stale_after_seconds} seconds. "
                  "Do not rely on this view. Ask Fleet.", ""]
    lines += [
        f"- **Fleet revision:** {summary.fleet_revision}",
        f"- **Last successful sync:** {utc(summary.last_sync_at) if summary.last_sync_at is not None else 'never'}"
        + ("" if summary.last_sync_at is None
           else f" (stale after {utc(summary.last_sync_at + summary.stale_after_seconds)})"),
        f"- **Coverage:** {'; '.join(summary.coverage_notes) if summary.coverage_notes else 'complete'}",
        "- **Unresolved discrepancies:** " + ("none" if not summary.discrepancies
                                              else f"{len(summary.discrepancies)}"),
    ]
    lines += [f"  - {item}" for item in summary.discrepancies]
    lines.append("- **Pending publication:** " + ("none" if not summary.pending else f"{len(summary.pending)}"))
    lines += [f"  - {item}" for item in summary.pending]
    if summary.escalation:
        lines.append(f"- **Repair escalation open:** {summary.escalation}")
    lines += [
        "", "### Distinct fleet total", "",
        f"**{summary.distinct_total} machine(s)** hold a slot. This is the one fleet total: scope rows below "
        "overlap because a parent holds what its children hold, so they are never added together.", "",
        "| Kind | Machines |", "| --- | --- |",
        f"| Running | {summary.running} |",
        f"| Held reservations (reserved, starting, stopped or unsettled) | {summary.held} |",
        f"| Pending cleanup | {summary.pending_cleanup} |", "",
        f"Retired allocations kept in this register: {summary.retired}"
        f" ({summary.retired_storage_pending} with retained storage awaiting cleanup).",
    ]
    if summary.handoffs:
        lines.append(f"Earlier handoffs listed (not Fleet reservations): {summary.handoffs}.")
    lines += ["", "### Scopes", "",
              "| Scope | Ceiling | Slots used | Remaining | Effective ceiling | Next limiting scope |",
              "| --- | --- | --- | --- | --- | --- |"]
    for row in summary.rows:
        if row.withheld:
            lines.append(f"| {row.scope} | withheld | withheld | withheld | withheld | withheld |")
        else:
            show = lambda value: "none set" if value is None else value
            lines.append(f"| {row.scope} | {show(row.ceiling)} | {row.held} | {show(row.remaining)} | "
                         f"{show(row.effective_ceiling)} | {row.next_limiting_scope or 'none'} |")
    if summary.previous_threads:
        lines += ["", "Previous threads: " + ", ".join(summary.previous_threads)]
    lines += ["", "Comments here are not requests. Send capacity requests on the appropriate role board.",
              "", "_A redacted view of Fleet. Fleet is the record and is checked before any machine is bought._",
              SUMMARY_END]
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# The Hub port and its fixture
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class HubIssue:
    body: str
    visibility: str


@dataclass(frozen=True)
class HubComment:
    comment_id: int
    author: str
    body: str
    url: str


class Hub(Protocol):
    """What publication needs from GitHub. Every call may raise :class:`HubError`."""

    def authenticated_writer(self) -> str:
        """The identity every write of this client is made as."""
        ...

    def read_issue(self, repository: str, issue: int) -> HubIssue: ...

    def write_issue_body(self, repository: str, issue: int, body: str) -> None: ...

    def list_comments(self, repository: str, issue: int) -> tuple[HubComment, ...]: ...

    def create_comment(self, repository: str, issue: int, body: str) -> HubComment: ...

    def edit_comment(self, repository: str, issue: int, comment_id: int, body: str) -> HubComment: ...

    def delete_comment(self, repository: str, issue: int, comment_id: int) -> None: ...


@dataclass
class _Issue:
    body: str
    visibility: str
    comments: list[HubComment] = field(default_factory=list)


class FixtureHub:
    """An in-memory Hub with GitHub's observable behaviour and deterministic faults.

    ``writer`` is the identity the publisher authenticates as. Other people write
    through :meth:`post_as`, :meth:`edit_as` and :meth:`human_delete`.

    Faults (:meth:`inject`): ``outage`` (every call raises :class:`HubOutageError`
    until :meth:`recover`), ``lost_reply_after_post`` (the next create or edit
    lands, then the caller sees :class:`HubReplyLost`), ``duplicate_delivery`` (the
    next create is delivered twice), ``reordered_revision`` (the next edit is
    held and lands only at :meth:`deliver_delayed`, after any newer edit),
    ``comment_deleted`` (removes the comment carrying ``marker=``) and
    ``visibility_changed`` (``to=`` the new audience).
    """

    def __init__(self, *, writer: str, repository: str, issue: int = 1, visibility: str,
                 body: str = "Machine Allocations register.") -> None:
        self.writer = writer
        self.calls: list[str] = []
        self._issues = {(repository, issue): _Issue(body, visibility)}
        self._next_id = 1000
        self._down = False
        self._armed: dict[str, int] = {}
        self._delayed: list[tuple[tuple[str, int], int, str]] = []
        self._mutex = threading.Lock()

    # ----- the port ------------------------------------------------------------

    def authenticated_writer(self) -> str:
        with self._mutex:
            self._enter("authenticated_writer")
            return self.writer

    def _enter(self, operation: str) -> None:
        self.calls.append(operation)
        if self._down:
            raise HubOutageError(f"{operation}: the Hub is unreachable")

    def _fires(self, fault: str) -> bool:
        if self._armed.get(fault, 0) > 0:
            self._armed[fault] -= 1
            return True
        return False

    def _issue(self, repository: str, issue: int) -> _Issue:
        return self._issues[(repository, issue)]

    def read_issue(self, repository: str, issue: int) -> HubIssue:
        with self._mutex:
            self._enter("read_issue")
            found = self._issue(repository, issue)
            return HubIssue(found.body, found.visibility)

    def write_issue_body(self, repository: str, issue: int, body: str) -> None:
        with self._mutex:
            self._enter("write_issue_body")
            self._issue(repository, issue).body = body

    def list_comments(self, repository: str, issue: int) -> tuple[HubComment, ...]:
        with self._mutex:
            self._enter("list_comments")
            return tuple(self._issue(repository, issue).comments)

    def _store(self, repository: str, issue: int, author: str, body: str) -> HubComment:
        self._next_id += 1
        comment = HubComment(self._next_id, author, body,
                             f"https://github.com/{repository}/issues/{issue}#issuecomment-{self._next_id}")
        self._issue(repository, issue).comments.append(comment)
        return comment

    def create_comment(self, repository: str, issue: int, body: str) -> HubComment:
        with self._mutex:
            self._enter("create_comment")
            comment = self._store(repository, issue, self.writer, body)
            if self._fires("duplicate_delivery"):
                self._store(repository, issue, self.writer, body)
            if self._fires("lost_reply_after_post"):
                raise HubReplyLost("create_comment: no reply, but the comment was created")
            return comment

    def _replace(self, repository: str, issue: int, comment_id: int, body: str) -> HubComment:
        comments = self._issue(repository, issue).comments
        for index, comment in enumerate(comments):
            if comment.comment_id == comment_id:
                comments[index] = replace(comment, body=body)
                return comments[index]
        raise HubError(f"comment {comment_id} no longer exists")

    def edit_comment(self, repository: str, issue: int, comment_id: int, body: str) -> HubComment:
        with self._mutex:
            self._enter("edit_comment")
            if self._fires("reordered_revision"):
                self._delayed.append(((repository, issue), comment_id, body))
                raise HubReplyLost("edit_comment: no reply; the edit is still in flight")
            comment = self._replace(repository, issue, comment_id, body)
            if self._fires("lost_reply_after_post"):
                raise HubReplyLost("edit_comment: no reply, but the comment was edited")
            return comment

    def delete_comment(self, repository: str, issue: int, comment_id: int) -> None:
        with self._mutex:
            self._enter("delete_comment")
            comments = self._issue(repository, issue).comments
            comments[:] = [c for c in comments if c.comment_id != comment_id]

    # ----- the world outside the publisher -------------------------------------

    def inject(self, fault: str, *, times: int = 1, **options) -> None:
        with self._mutex:
            if fault == "outage":
                self._down = True
            elif fault in ("lost_reply_after_post", "duplicate_delivery", "reordered_revision"):
                self._armed[fault] = self._armed.get(fault, 0) + times
            elif fault == "comment_deleted":
                for found in self._issues.values():
                    found.comments[:] = [c for c in found.comments if options["marker"] not in c.body]
            elif fault == "visibility_changed":
                for found in self._issues.values():
                    found.visibility = options["to"]
            else:
                raise ValueError(f"unknown fault {fault!r}")

    def recover(self) -> None:
        with self._mutex:
            self._down = False

    def deliver_delayed(self) -> int:
        """Land every held edit now, as a late network delivery would."""

        with self._mutex:
            held, self._delayed = self._delayed, []
            for (repository, issue), comment_id, body in held:
                self._replace(repository, issue, comment_id, body)
            return len(held)

    def post_as(self, author: str, repository: str, issue: int, body: str) -> HubComment:
        with self._mutex:
            return self._store(repository, issue, author, body)

    def edit_as(self, repository: str, issue: int, comment_id: int, body: str) -> None:
        with self._mutex:
            self._replace(repository, issue, comment_id, body)

    def human_delete(self, repository: str, issue: int, comment_id: int) -> None:
        with self._mutex:
            comments = self._issue(repository, issue).comments
            comments[:] = [c for c in comments if c.comment_id != comment_id]

    def rotate(self, repository: str, issue: int, *, board: str, run: str) -> int:
        """Start the successor thread of ``issue`` and link both ways, as board rotation does."""

        with self._mutex:
            number = max(n for r, n in self._issues if r == repository) + 1
            old = self._issue(repository, issue)
            self._issues[(repository, number)] = _Issue(
                continuation_line("predecessor", key=f"{repository}#{issue}", board=board, run=run),
                old.visibility)
            old.body += "\n" + continuation_line("successor", key=f"{repository}#{number}", board=board, run=run)
            return number

    def set_visibility(self, repository: str, issue: int, audience: str) -> None:
        with self._mutex:
            self._issue(repository, issue).visibility = audience

    def comments_of(self, repository: str, issue: int) -> tuple[HubComment, ...]:
        with self._mutex:
            return tuple(self._issue(repository, issue).comments)

    def body_of(self, repository: str, issue: int) -> str:
        with self._mutex:
            return self._issue(repository, issue).body

    def dump(self) -> str:
        """Every byte the Hub holds, for a leak search."""

        with self._mutex:
            return "\n".join(part for found in self._issues.values()
                             for part in (found.body, *(c.body for c in found.comments)))


# --------------------------------------------------------------------------- #
# Publication
# --------------------------------------------------------------------------- #

_LOCKS: dict[str, threading.Lock] = {}
_LOCKS_GUARD = threading.Lock()


def _destination_key(destination: RegisterDestination) -> str:
    return f"{destination.repository}|{destination.address}"


def _destination_lock(destination: RegisterDestination) -> threading.Lock:
    with _LOCKS_GUARD:
        return _LOCKS.setdefault(_destination_key(destination), threading.Lock())


@dataclass(frozen=True)
class RepairEscalation:
    """One persistent publication fault, routed once to the destination's recovery contact."""

    fault: str
    route: str
    since: float
    attempts: int
    pending: tuple[str, ...]
    text: str


@dataclass(frozen=True)
class SyncReport:
    """What one pass did. ``current`` is true only after the register matched Fleet."""

    ok: bool
    current: bool
    boardless: bool = False
    fault: str | None = None
    thread: str | None = None
    created: tuple[str, ...] = ()
    edited: tuple[str, ...] = ()
    unchanged: tuple[str, ...] = ()
    deduplicated: tuple[str, ...] = ()
    rejected: tuple[str, ...] = ()
    pending: tuple[str, ...] = ()
    discrepancies: tuple[str, ...] = ()
    summary: str | None = None


@dataclass
class _Target:
    entry: RedactedAllocationEntry
    secrets: tuple[str, ...]


@dataclass
class _Ledger:
    published: dict[str, int] = field(default_factory=dict)
    wanted: dict[str, int] = field(default_factory=dict)
    last_success_at: float | None = None
    last_synced_revision: int | None = None
    failures: int = 0
    first_failure_at: float | None = None
    open_escalation: RepairEscalation | None = None

    def to_state(self) -> dict:
        return {"version": 1, "pending_revisions": self.wanted, "published_revisions": self.published,
                "consecutive_failures": self.failures, "first_failure_at": self.first_failure_at,
                "escalated": None if self.open_escalation is None else asdict(self.open_escalation),
                "last_synced_revision": self.last_synced_revision, "last_synced_at": self.last_success_at}

    @classmethod
    def from_state(cls, state: Mapping) -> "_Ledger":
        escalated = state["escalated"]
        return cls(
            published={str(k): int(v) for k, v in state["published_revisions"].items()},
            wanted={str(k): int(v) for k, v in state["pending_revisions"].items()},
            last_success_at=state["last_synced_at"], last_synced_revision=state["last_synced_revision"],
            failures=int(state["consecutive_failures"]), first_failure_at=state["first_failure_at"],
            open_escalation=None if escalated is None
            else RepairEscalation(**{**escalated, "pending": tuple(escalated["pending"])}))


class MachineAllocationsPublisher:
    """Publish the redacted register from Fleet to one destination, or to none.

    It is given a store to read and nothing that can buy, stop or authorise: its
    reach into Fleet is ``allocations()`` and ``history()``. ``destination=None``
    is a boardless workspace: every method returns without a Hub call.

    Without a ``state_dir`` the ledger lives in memory and is conservative: a restarted
    publisher knows nothing is published, so it scans the Hub by marker, adopts what is
    there and edits only what differs from Fleet. With one, each destination has a lock
    file (``fcntl.flock``, so other processes wait their turn) and a durable state file
    holding the pending revisions, consecutive failures, open escalation and last sync,
    read again at the start of every locked pass and replaced atomically at its end.
    """

    def __init__(self, *, store: FleetQuotaStore, ceilings: Mapping[str, int],
                 destination: RegisterDestination | None, audience: AudiencePolicy | None = None,
                 hub: Hub | None = None, clock: Callable[[], float],
                 escalate: Callable[[RepairEscalation], None] | None = None,
                 escalate_after: int = ESCALATE_AFTER, state_dir: Path | str | None = None) -> None:
        if destination is not None and (hub is None or audience is None):
            raise RegisterRefused("invalid-destination", "a destination needs a Hub and an audience policy")
        self._store, self._ceilings = store, dict(ceilings)
        self._destination, self._audience, self._hub = destination, audience, hub
        self._clock, self._escalate, self._escalate_after = clock, escalate, escalate_after
        self._state_dir = None if state_dir is None else Path(state_dir)
        if self._state_dir is not None:
            self._state_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        self._ledger = self._read_state(destination)
        self.escalations: list[RepairEscalation] = []
        self._resolved_thread: tuple[str, int] | None = None

    # ----- durable state -------------------------------------------------------

    def _state_paths(self, destination: RegisterDestination) -> tuple[Path, Path]:
        digest = hashlib.sha256(_destination_key(destination).encode()).hexdigest()[:24]
        return self._state_dir / f"{digest}.lock", self._state_dir / f"{digest}.state.json"

    def _read_state(self, destination: RegisterDestination | None) -> _Ledger:
        """The ledger as last saved for ``destination``; a fresh one if nothing was saved or there is no state_dir."""

        if self._state_dir is None or destination is None:
            return _Ledger()
        try:
            return _Ledger.from_state(json.loads(self._state_paths(destination)[1].read_text("utf-8")))
        except FileNotFoundError:
            return _Ledger()
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise RegisterRefused("state-unreadable", f"the publication state cannot be read: {error}") from error

    def _save(self) -> None:
        """Replace the state file atomically, so a crash leaves the old state or the new, never half of one."""

        destination = self._destination
        if self._state_dir is None or destination is None:
            return
        path = self._state_paths(destination)[1]
        temporary = path.with_name(f"{path.name}.{os.getpid()}.tmp")
        with open(os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb") as handle:
            handle.write(json.dumps(self._ledger.to_state(), sort_keys=True).encode("utf-8"))
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
        directory = os.open(self._state_dir, os.O_RDONLY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)

    @contextmanager
    def _serialized(self, destination: RegisterDestination | None) -> Iterator[None]:
        """Hold the destination against every other thread and, with a state_dir, every other process."""

        if destination is None:
            yield
            return
        with _destination_lock(destination):
            if self._state_dir is None:
                yield
                return
            with open(self._state_paths(destination)[0], "a+b") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX)
                try:
                    self._ledger = self._read_state(destination)
                    yield
                finally:
                    fcntl.flock(lock, fcntl.LOCK_UN)

    # ----- destination ---------------------------------------------------------

    @property
    def destination(self) -> RegisterDestination | None:
        return self._destination

    def retarget(self, destination: RegisterDestination | None) -> None:
        """Move to another destination. Publishing there waits for a fresh audience verification."""

        with self._serialized(self._destination):
            self._destination = destination
            self._resolved_thread = None
        with self._serialized(destination):
            self._ledger.published.clear()
            self._save()

    # ----- what is waiting -----------------------------------------------------

    def _peek(self) -> _Ledger:
        """The ledger for a read outside a pass: what is saved, which another process may have moved on."""

        return self._ledger if self._state_dir is None else self._read_state(self._destination)

    @staticmethod
    def _unconfirmed(ledger: _Ledger) -> tuple[str, ...]:
        return tuple(sorted(f"{marker} rev {wanted} (published {ledger.published.get(marker, 'never')})"
                            for marker, wanted in ledger.wanted.items()
                            if ledger.published.get(marker, -1) < wanted))

    def pending(self) -> tuple[str, ...]:
        """Marker ids whose current Fleet revision the register has not yet confirmed."""

        return self._unconfirmed(self._peek())

    def stale(self, now: float | None = None) -> bool:
        destination = self._destination
        if destination is None:
            return False
        last = self._peek().last_success_at
        return last is None or (self._clock() if now is None else now) - last > destination.stale_after_seconds

    @property
    def last_success_at(self) -> float | None:
        return self._peek().last_success_at

    @property
    def consecutive_failures(self) -> int:
        return self._peek().failures

    @property
    def open_escalation(self) -> RepairEscalation | None:
        """The repair escalation already raised for the fault that is still going on, if any."""

        return self._peek().open_escalation

    # ----- targets -------------------------------------------------------------

    def _targets(self, snapshot: FleetSnapshot, handoffs: Iterable[HandoffRecord]) -> list[_Target]:
        audience, targets, previous = self._audience, [], {}
        handoffs = tuple(handoffs)
        ancestry = _Ancestry(snapshot, (*audience.private_scopes, *_handoff_ancestors(handoffs)))
        for allocation in sorted(snapshot.allocations, key=lambda a: (a.created_at, snapshot.births[a.allocation_id],
                                                                    a.allocation_id)):
            demand = str(allocation.demand)
            predecessor = previous.get(demand)
            previous[demand] = audience.opaque("allocation", allocation.allocation_id)
            entry = redact_allocation(
                allocation, revision=snapshot.revisions[allocation.allocation_id],
                events=snapshot.events[allocation.allocation_id], now=snapshot.at, audience=audience,
                predecessor=None if predecessor is None else f"{MARKER_PREFIX}{predecessor}",
                ancestors=ancestry.above_path(allocation.scope, allocation.donor_scope))
            targets.append(_Target(entry, tuple(v for v in (allocation.provider_token, allocation.provider_host_id,
                                                           allocation.config_digest) if v)))
        targets += [_Target(redact_handoff(record, audience, ancestry.above(record.accountable_scope)
                                           if record.accountable_scope else ()), ()) for record in handoffs]
        return targets

    # ----- the Hub -------------------------------------------------------------

    def _current_thread(self) -> tuple[tuple[str, int], tuple[str, ...]]:
        """Follow the verified successor chain from the root to the one current thread."""

        destination, hub = self._destination, self._hub
        repository, issue = destination.repository, destination.issue
        chain, seen = [], {(repository, issue)}
        while True:
            body = hub.read_issue(repository, issue).body
            chain.append(f"{repository}#{issue}")
            try:
                link = continuation_link(body, "successor")
            except BoardReadError as error:
                raise RegisterRefused("continuation-unverified", str(error)) from error
            if link is None:
                break
            if link["repository"] != repository or link["board"] != destination.address:
                raise RegisterRefused("continuation-unverified", "the successor link leaves this register")
            target = (link["repository"], link["issue"])
            if target in seen:
                raise RegisterRefused("continuation-unverified", "the thread chain loops")
            try:
                back = continuation_link(hub.read_issue(*target).body, "predecessor")
            except BoardReadError as error:
                raise RegisterRefused("continuation-unverified", str(error)) from error
            if back is None or (back["repository"], back["issue"]) != (repository, issue):
                raise RegisterRefused("continuation-unverified",
                                      f"{target[0]}#{target[1]} does not link back to its predecessor")
            seen.add(target)
            repository, issue = target
        return (repository, issue), tuple(chain[:-1])

    def _owned(self, comments: Iterable[HubComment]) -> dict[str, list[HubComment]]:
        owned: dict[str, list[HubComment]] = {}
        for comment in comments:
            found = _MARKER_LINE.search(comment.body)
            if found and comment.author == self._destination.authorized_writer:
                owned.setdefault(found.group(1), []).append(comment)
        for group in owned.values():
            group.sort(key=lambda c: c.comment_id)
        return owned

    @staticmethod
    def _revision_of(comment: HubComment) -> int:
        found = _REVISION_LINE.search(comment.body)
        return int(found.group(1)) if found else -1

    @classmethod
    def _survivor(cls, group: Sequence[HubComment]) -> tuple[HubComment, list[HubComment]]:
        """The comment of one marker that stands, and the copies to remove.

        The highest ``fleet_revision`` stands, so newer evidence is never deleted. Equal revisions are one
        delivery repeated: the earliest comment id stands. Every copy returned is older or a repeat.
        """

        keep = max(group, key=lambda c: (cls._revision_of(c), -c.comment_id))
        return keep, [c for c in group if c.comment_id != keep.comment_id]

    def _post(self, thread, marker: str, body: str) -> HubComment:
        hub = self._hub
        try:
            return hub.create_comment(*thread, body)
        except HubReplyLost:
            found = self._owned(hub.list_comments(*thread)).get(marker)
            if found:
                return self._survivor(found)[0]
            raise

    def _edit(self, thread, comment: HubComment, body: str) -> HubComment:
        hub = self._hub
        try:
            return hub.edit_comment(*thread, comment.comment_id, body)
        except HubReplyLost:
            now = {c.comment_id: c for c in hub.list_comments(*thread)}.get(comment.comment_id)
            if now is not None and now.body == body:
                return now
            raise

    def _apply(self, thread, target: _Target, owned, urls: Mapping[str, str], outcome: dict) -> None:
        """Bring one allocation's comment to Fleet's revision. Never creates a second one."""

        entry, ledger = target.entry, self._ledger
        marker = entry.marker_id
        body = assert_redacted(render_entry(entry, predecessor_url=urls.get(entry.predecessor)),
                               secrets=target.secrets)
        known = ledger.published.get(marker)
        if known is not None and entry.revision < known:
            raise StaleRevision(marker, entry.revision, known)
        existing = owned.get(marker, [])
        if not existing:
            comment = self._post(thread, marker, body)
            outcome["created"].append(marker)
        else:
            comment, extras = self._survivor(existing)
            for extra in extras:
                self._hub.delete_comment(*thread, extra.comment_id)
                outcome["deduplicated"].append(marker)
            owned[marker] = [comment]
            seen = self._revision_of(comment)
            if seen > entry.revision:
                ledger.published[marker] = seen
                raise StaleRevision(marker, entry.revision, seen)
            if comment.body == body:
                outcome["unchanged"].append(marker)
            else:
                comment = self._edit(thread, comment, body)
                outcome["edited"].append(marker)
        owned[marker] = [comment]
        urls[marker] = comment.url
        ledger.published[marker] = entry.revision

    def publish(self, entry: RedactedAllocationEntry, *, secrets: Iterable[str] = ()) -> SyncReport:
        """Publish one entry by itself. An older revision than one already published is rejected."""

        destination = self._destination
        if destination is None:
            return SyncReport(ok=True, current=False, boardless=True)
        with self._serialized(destination):
            thread, _ = self._guarded_thread()
            outcome = _outcome()
            owned = self._owned(self._hub.list_comments(*thread))
            try:
                self._apply(thread, _Target(entry, tuple(secrets)), owned, {}, outcome)
            except StaleRevision as stale:
                outcome["rejected"].append(stale.detail)
            finally:
                self._save()
            return SyncReport(ok=not outcome["rejected"], current=False, thread="%s#%d" % thread,
                              **{key: tuple(value) for key, value in outcome.items()})

    def _verify_writer(self) -> None:
        """Refuse before any write unless the Hub authenticates this publisher as the authorized writer."""

        if self._hub.authenticated_writer() != self._destination.authorized_writer:
            raise RegisterRefused("unauthorized-writer",
                                  f"the Hub does not authenticate this publisher as the authorized writer "
                                  f"of {self._destination.address}; nothing was written")

    def _guarded_thread(self):
        destination = self._destination
        self._verify_writer()
        thread, previous = self._current_thread()
        self._audience.check(destination, self._hub.read_issue(*thread).visibility)
        return thread, previous

    # ----- one pass ------------------------------------------------------------

    def sync(self, handoffs: Iterable[HandoffRecord] = ()) -> SyncReport:
        """Reconcile the register with Fleet. Backfills everything Fleet still knows, in one pass.

        Raises :class:`RegisterRefused` when the audience is unverified (fail closed). A Hub
        failure returns a report with ``ok=False``: nothing is lost, the revisions stay pending.
        """

        destination = self._destination
        if destination is None:
            return SyncReport(ok=True, current=False, boardless=True)
        with self._serialized(destination):
            now = self._clock()
            snapshot = read_fleet(self._store, self._ceilings, now)
            records = tuple(handoffs)
            targets = self._targets(snapshot, records)
            for target in targets:
                self._ledger.wanted[target.entry.marker_id] = target.entry.revision
            self._save()
            try:
                return self._pass(snapshot, targets, len(records), _handoff_ancestors(records), now)
            except HubError as error:
                return self._failed(type(error).__name__, targets, now)
            except RegisterRefused as refusal:
                self._failed(refusal.code, targets, now)
                raise
            finally:
                self._save()

    def _pass(self, snapshot: FleetSnapshot, targets: list[_Target], handoffs: int,
              handoff_ancestors: tuple[str, ...], now: float) -> SyncReport:
        destination, hub, ledger = self._destination, self._hub, self._ledger
        thread, previous = self._guarded_thread()
        outcome, urls, refused = _outcome(), {}, set()
        owned = self._owned(hub.list_comments(*thread))
        for target in targets:
            try:
                self._apply(thread, target, owned, urls, outcome)
            except StaleRevision as stale:
                outcome["rejected"].append(stale.detail)
                refused.add(stale.marker)

        # Compare the register with Fleet before calling it current.
        after = self._owned(hub.list_comments(*thread))
        wanted = {t.entry.marker_id: t for t in targets}
        for marker, group in after.items():     # a delivery repeated by the Hub: keep the newest, drop our older copies
            if marker in wanted and len(group) > 1:
                keep, extras = self._survivor(group)
                for extra in extras:
                    hub.delete_comment(*thread, extra.comment_id)
                outcome["deduplicated"].append(marker)
                after[marker] = [keep]
        problems = list(outcome["rejected"])
        for marker, target in wanted.items():
            found = after.get(marker, [])
            if marker in refused:
                continue
            if len(found) != 1:
                problems.append(f"{marker}: {len(found)} comments, expected 1")
                ledger.published.pop(marker, None)
            elif found[0].body != render_entry(target.entry, predecessor_url=urls.get(target.entry.predecessor)):
                problems.append(f"{marker}: comment differs from Fleet")
                ledger.published.pop(marker, None)
        problems += [f"{marker}: published by this writer but unknown to Fleet"
                     for marker in sorted(set(after) - set(wanted))]
        pending = self._unconfirmed(ledger)
        current = not problems and not pending
        resolved = ledger.open_escalation
        last = now if current else ledger.last_success_at
        summary = build_summary(
            snapshot, destination=destination, audience=self._audience, last_sync_at=last, discrepancies=problems,
            pending=pending, handoffs=handoffs, previous_threads=previous, handoff_ancestors=handoff_ancestors,
            escalation=None if current or resolved is None else resolved.route)
        text = assert_redacted(render_summary(summary), secrets=[s for t in targets for s in t.secrets])
        issue = hub.read_issue(*thread)
        hub.write_issue_body(*thread, _with_block(issue.body, text))
        if current:
            ledger.last_success_at, ledger.last_synced_revision = now, snapshot.fleet_revision
        ledger.failures, ledger.first_failure_at = 0, None
        ledger.open_escalation = None if current else ledger.open_escalation
        return SyncReport(ok=True, current=current, thread="%s#%d" % thread, pending=pending,
                          discrepancies=tuple(problems), summary=text,
                          **{key: tuple(value) for key, value in outcome.items() if key != "rejected"},
                          rejected=tuple(outcome["rejected"]))

    def _failed(self, fault: str, targets: list[_Target], now: float) -> SyncReport:
        """Keep the missed revisions pending and raise one repair escalation if the fault persists."""

        ledger = self._ledger
        ledger.failures += 1
        ledger.first_failure_at = now if ledger.first_failure_at is None else ledger.first_failure_at
        pending = self._unconfirmed(ledger)
        if ledger.failures >= self._escalate_after and ledger.open_escalation is None:
            destination = self._destination
            text = (f"Publication to {destination.address} has failed {ledger.failures} times ({fault}) since "
                    f"{utc(ledger.first_failure_at)}. {len(pending)} revision(s) are pending. Fleet is unaffected. "
                    "Link the affected projects on one repair issue and verify the repair once.")
            escalation = RepairEscalation(f"{fault}:{destination.address}", destination.recovery_contact,
                                          ledger.first_failure_at, ledger.failures, pending,
                                          assert_redacted(text, secrets=[s for t in targets for s in t.secrets]))
            ledger.open_escalation = escalation
            self.escalations.append(escalation)
            if self._escalate is not None:
                self._escalate(escalation)
        return SyncReport(ok=False, current=False, fault=fault, pending=pending)


def _outcome() -> dict[str, list[str]]:
    return {"created": [], "edited": [], "unchanged": [], "deduplicated": [], "rejected": []}


def _with_block(body: str, block: str) -> str:
    """Replace only the publisher's block. Everything else in the issue, links included, is kept."""

    start, end = body.find(SUMMARY_START), body.find(SUMMARY_END)
    if start != -1 and end > start:
        return body[:start] + block + body[end + len(SUMMARY_END):]
    return (body.rstrip("\n") + "\n\n" if body else "") + block + "\n"
