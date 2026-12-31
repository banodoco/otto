"""HC-4c.5 -- the recoverable first send: one durable ``open`` for a Quick chat.

Opening a Quick chat is *create then bind*: one private issue is posted, then the
issue is bound to the thread's immutable ``(repo_id, issue_number)`` identity and
a worker seat is claimed on it.  GitHub alone is a sufficient store -- but only
with a **durable creation protocol**, because the two dangerous states are:

* a **crash before the POST**: nothing was created, so the request must be sent
  exactly once on the next attempt; and
* a **lost POST response**: the request may or may not have reached GitHub, so it
  is **unknown** and must never be sent again blind.

Matching a lost POST by *title* cannot tell those apart and can silently create a
second issue, so this module never looks at a title.  Instead, before anything is
posted, the logical request is written as a **durable creation intent** --
:class:`OpenIntent` -- carried in a named sub-document at the one shared
coordination ref, and every posted issue carries the intent's **operation marker**
in its body.  Recovery then *enumerates the authorized repository's issues*,
verifies the marker **and the creator**, and adopts the one match; it never
re-posts and never guesses.

Where the intent lives (and why it is not a second store)
--------------------------------------------------------

The intent is *not* a second coordination store and *not* a second Git
compare-and-swap implementation.  It rides the **same ref** and the **same**
:class:`otto.runtime.github_authority.GitCoordinationRef` /
:class:`otto.core.git_cas.GitTreeCas` transport the runtime authority already
uses: it is one more *named sub-document* (``quick_chat_open.json``) beside the
runtime authority's ``runtime.json`` at ``refs/otto/coordination/document``, and
every write rebuilds the whole tree it read, so one document can never be dropped
by a writer that did not touch it.  One ref, one compare-and-swap, three named
sub-documents -- the transport is injected, so this module names no token, URL or
endpoint either.

The states
----------

An intent moves through exactly three durable states, and the state is what tells
a safe retry from a blind one:

* :data:`RESERVED` -- the intent is written, and the POST has **not** been
  attempted.  This is the one state a restart may send from.
* :data:`POSTING` -- the POST has been attempted; its outcome is not yet known
  (or is ``unknown``).  A restart never sends again from here.
* :data:`BOUND` -- the issue is known, bound to its thread and its seat claimed.

A lost POST response raises :class:`IssueUnknown`, which resolves the *operation*
to :data:`UNKNOWN`; a later recovery pass enumerates and either adopts the one
issue the POST actually created or holds, but it never posts a second one.  Any
state that cannot be read fails closed rather than being treated as "nothing was
created yet".
"""
from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass, replace
from typing import Any, Callable, Iterable, Mapping, Protocol, runtime_checkable

from ..wake import WakeRoute
from .github_authority import (
    GIT_DOCUMENT_REF,
    WORKER,
    CoordinationRef,
    GitCoordinationRef,
    GitHubBackedAuthority,
    ThreadBinding,
)
from .quick_chat import (
    GENERAL_PURPOSE,
    QuickChatBinding,
    is_owner_repo_name,
    resolve_binding,
)
from .store import StoreConflict, StoreRefused

__all__ = [
    "BOUND",
    "GENERAL_PURPOSE",
    "HELD",
    "IssueRecord",
    "IssueSeam",
    "IssueUnknown",
    "MARKER_SCHEMA",
    "OPENED",
    "OPEN_BLOB",
    "OpenIntent",
    "OpenIntentStore",
    "OpenOutcome",
    "OpenRefused",
    "OpenRequest",
    "POSTING",
    "QUARANTINED",
    "RECOVERED",
    "RESERVED",
    "SCHEMA",
    "UNKNOWN",
    "general_purpose_route",
    "marker_for",
    "marked_body",
    "open_chat",
    "open_intent_ref",
    "operation_id",
    "recover",
    "reserve",
]

#: The open-intent sub-document's schema, refused when it is anything else.
SCHEMA = 1
#: The marker schema the durable creation intent carries; bumped only if the
#: marker grammar changes, so an old intent is never read as a new one.
MARKER_SCHEMA = 1
#: The blob the open-intent sub-document is written as, at the *same* ref's root
#: tree the runtime authority writes ``runtime.json`` into.
OPEN_BLOB = "quick_chat_open.json"

#: The three durable states of one creation intent.  See the module docstring:
#: only :data:`RESERVED` may be sent from.
RESERVED = "reserved"
POSTING = "posting"
BOUND = "bound"
INTENT_STATES = (RESERVED, POSTING, BOUND)

#: What one ``open`` operation settled to.  ``opened`` created the issue here;
#: ``recovered`` adopted one a prior attempt had already created; ``unknown`` is a
#: POST whose outcome cannot be read back; ``quarantined`` found more than one
#: match; ``held`` found none where a POST was already attempted.
OPENED = "opened"
RECOVERED = "recovered"
UNKNOWN = "unknown"
QUARANTINED = "quarantined"
HELD = "held"
STATUSES = (OPENED, RECOVERED, UNKNOWN, QUARANTINED, HELD)

#: How many compare-and-swap retries one intent write makes before it refuses.
#: The document is small and the writes are keyed by operation id, so a retry is
#: always a re-read of a moved ref, never a duplicate record.
_SAVE_ATTEMPTS = 5

#: The refusal vocabulary is the store's -- one transport, one set of refusals.
OpenRefused = StoreRefused
OpenConflict = StoreConflict


class IssueUnknown(OpenRefused):
    """The issue POST's outcome cannot be read back: ``unknown``, never a second post.

    Raised by the injected :class:`IssueSeam` when the request may or may not have
    reached GitHub -- a timeout, a dropped connection, a response lost after the
    write.  It is *not* a failure the operation may retry: a later recovery pass
    enumerates the repository and either adopts the one issue that landed or holds.
    """


@runtime_checkable
class IssueSeam(Protocol):
    """The GitHub issue write and enumerate, in one injected seam.

    ``create_issue`` POSTs one issue and returns it as a mapping with the fields
    :class:`IssueRecord` reads (``number``, ``repo_id``, ``author_id``, ``body``);
    it raises :class:`IssueUnknown` when the response is lost.  ``list_issues``
    enumerates the authorized repository's issues in the same shape, or raises
    when GitHub cannot be read -- an unreadable repository fails closed.
    """

    def create_issue(self, *, repository: str, title: str, body: str) -> Mapping[str, Any]:
        """POST one issue, or raise :class:`IssueUnknown` when the response is lost."""

    def list_issues(self, *, repository: str) -> Iterable[Mapping[str, Any]]:
        """Every issue in ``repository`` (marker and creator are verified here)."""


@dataclass(frozen=True)
class IssueRecord:
    """One issue as read back: its number, its repository id, its creator and body."""

    number: int
    repo_id: int
    author_id: int
    body: str


def _positive(value: Any, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise OpenRefused(f"{name} must be a positive integer")
    return value


def _text(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        raise OpenRefused(f"{name} must be one nonempty line")
    return value


def _body_digest(body: str) -> str:
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def _now(now: float | None, clock: Callable[[], float] = time.time) -> float:
    return float(clock() if now is None else now)


# --------------------------------------------------------------------------- #
# the logical request, its stable operation id and its marker
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class OpenRequest:
    """One logical open: the destination, the owner's own words and a stable nonce.

    ``request_key`` is the **caller-stable** part: a UUID the caller mints once
    (bound to the destination and body hash, per the D6 ambiguous-write rule) and
    reuses on every retry, so the same logical request maps to one
    :func:`operation_id` across retries and crashes.  Editing the draft (title or
    body) is a *new* logical request, and so mints a new operation id.
    """

    repository: str
    repo_id: int
    owner_id: int
    request_key: str
    title: str
    body: str
    run: str
    session: str = ""
    role: str = GENERAL_PURPOSE
    holder: str = ""
    #: The login(s) whose comments may wake this thread's worker.  A wake-eligible
    #: route needs at least one, so an empty trust set is refused.
    trusted: tuple[str, ...] = ()
    #: The identity the issue is posted as; the creator every recovery match is
    #: checked against.  Defaults to the owner.
    creator_id: int = 0
    instructions: str = ""

    def __post_init__(self) -> None:
        if not is_owner_repo_name(self.repository):
            raise OpenRefused(
                f"repository {self.repository!r} is not a strict owner/repo name")
        _positive(self.repo_id, "repo_id")
        _positive(self.owner_id, "owner_id")
        _text(self.request_key, "request_key")
        _text(self.run, "run")
        if not isinstance(self.title, str):
            raise OpenRefused("title must be text")
        if not isinstance(self.body, str):
            raise OpenRefused("body must be text")
        if self.creator_id and self.creator_id != _positive(self.creator_id, "creator_id"):
            raise OpenRefused("creator_id must be a positive integer")

    @property
    def creator(self) -> int:
        """The creator a recovery match must name: the explicit id, else the owner."""
        return self.creator_id or self.owner_id


def operation_id(request: OpenRequest) -> str:
    """The caller-stable id of one logical open, identical across retries and crashes.

    It is a pure function of the *request identity* -- the destination repository,
    the owner, the caller's nonce, the title and the body -- and never of the time,
    the process or the attempt.  A redelivered or restarted call therefore computes
    the same id and reaches the same durable intent; a genuinely different request
    (another destination, or an edited draft) computes a different one.
    """
    if not isinstance(request, OpenRequest):
        raise OpenRefused("an operation id needs an OpenRequest")
    payload = json.dumps({
        "schema": SCHEMA,
        "repository": request.repository,
        "repo_id": request.repo_id,
        "owner_id": request.owner_id,
        "request_key": request.request_key,
        "title": request.title,
        "body_sha256": _body_digest(request.body),
    }, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def marker_for(operation_id_value: str) -> str:
    """The operation marker embedded in the initial issue body for one operation."""
    value = _text(operation_id_value, "operation_id")
    return f"<!-- otto-quick-chat-open: {value} -->"


def marked_body(body: str, marker: str) -> str:
    """``body`` with ``marker`` on its own line; idempotent for a redelivered call."""
    if not isinstance(body, str):
        raise OpenRefused("a post body must be text")
    _text(marker, "operation marker")
    if marker in body.splitlines():
        return body
    return body + ("\n\n" if body else "") + marker


def _has_marker(body: Any, marker: str) -> bool:
    if not isinstance(body, str):
        return False
    return any(line.strip() == marker for line in body.splitlines())


# --------------------------------------------------------------------------- #
# the durable creation intent and its one sub-document at the shared ref
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class OpenIntent:
    """The durable creation intent for one logical open.

    It is written *before* the POST and is the record a restart reads: the
    ``operation_id`` and ``marker`` make the intent recognisable on GitHub, and
    ``state`` says whether a POST was already attempted.  ``title`` and
    ``body_digest`` are kept so a re-run can prove it re-derives the same request;
    the marker (not the title) is what recovery matches on.
    """

    operation_id: str
    repository: str
    repo_id: int
    owner_id: int
    title: str
    body_digest: str
    marker: str
    state: str = RESERVED
    marker_schema: int = MARKER_SCHEMA
    issue: int = 0
    created_at: float = 0.0
    updated_at: float = 0.0

    def __post_init__(self) -> None:
        _text(self.operation_id, "operation_id")
        if not is_owner_repo_name(self.repository):
            raise OpenRefused(
                f"repository {self.repository!r} is not a strict owner/repo name")
        _positive(self.repo_id, "repo_id")
        _positive(self.owner_id, "owner_id")
        if not isinstance(self.title, str):
            raise OpenRefused("title must be text")
        _text(self.body_digest, "body_digest")
        _text(self.marker, "marker")
        if self.marker_schema != MARKER_SCHEMA:
            raise OpenRefused(
                f"marker schema {self.marker_schema!r} is not {MARKER_SCHEMA}")
        if self.state not in INTENT_STATES:
            raise OpenRefused(f"unknown open-intent state {self.state!r}")
        if self.issue:
            _positive(self.issue, "issue")

    def to_dict(self) -> dict[str, Any]:
        return {
            "operation_id": self.operation_id,
            "repository": self.repository,
            "repo_id": self.repo_id,
            "owner_id": self.owner_id,
            "title": self.title,
            "body_digest": self.body_digest,
            "marker": self.marker,
            "state": self.state,
            "marker_schema": self.marker_schema,
            "issue": self.issue,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_dict(cls, data: Any) -> "OpenIntent":
        if not isinstance(data, Mapping):
            raise OpenRefused("an open intent must be a mapping")
        extra = sorted(set(data) - set(cls.__dataclass_fields__))
        if extra:
            raise OpenRefused("an open intent carries unexpected fields: "
                              + ", ".join(extra))
        missing = [name for name in ("operation_id", "repository", "repo_id", "owner_id",
                                     "title", "body_digest", "marker")
                   if name not in data]
        if missing:
            raise OpenRefused("an open intent is missing " + ", ".join(missing))
        return cls(**{name: data[name] for name in cls.__dataclass_fields__})


class OpenIntentStore:
    """The durable creation intent: one named sub-document at the shared ref.

    ``ref`` is the injected :class:`CoordinationRef` disposition over that
    sub-document (see :func:`open_intent_ref`).  A read is one ``fetch``; a write
    is one read-modify-write whose compare-and-swap lease refuses a ref that moved,
    retried a bounded number of times because the record is keyed by operation id.
    """

    def __init__(self, ref: CoordinationRef, *, clock: Callable[[], float] = time.time) -> None:
        if ref is None:
            raise OpenRefused("an open-intent store needs a coordination ref")
        self.ref = ref
        self.clock = clock

    def _fetch(self) -> tuple[str, str]:
        try:
            text, etag = self.ref.fetch()
        except StoreRefused:
            raise
        except Exception as exc:  # an unreachable ref is a refusal, never a blank read
            raise OpenRefused(f"the open-intent ref could not be read: {exc}") from exc
        return text, str(etag or "")

    def _read(self) -> dict[str, OpenIntent]:
        text, _etag = self._fetch()
        return _parse_document(text)

    def get(self, operation_id_value: str) -> OpenIntent | None:
        """The durable intent for one operation id, or ``None``."""
        return self._read().get(operation_id_value)

    def save(self, intent: OpenIntent) -> OpenIntent:
        """Write ``intent`` by operation id, one compare-and-swap, preserving siblings.

        The whole document is re-read, the one key is replaced and it is pushed
        with the etag that read produced; a ref that moved under the writer raises
        :class:`OpenConflict` and the write is retried from a fresh read.  A
        duplicate record is impossible: the key is the operation id.
        """
        if not isinstance(intent, OpenIntent):
            raise OpenRefused("only an OpenIntent is stored")
        for _ in range(_SAVE_ATTEMPTS):
            text, etag = self._fetch()
            records = _parse_document(text)
            records[intent.operation_id] = intent
            try:
                self.ref.push(_render_document(records), expected_etag=etag)
            except StoreConflict:
                continue
            except StoreRefused:
                raise
            except Exception as exc:
                raise OpenRefused(
                    f"the open-intent ref could not be written: {exc}") from exc
            return intent
        raise OpenConflict(
            "the open-intent ref moved under every attempt; nothing was written")


def open_intent_ref(remote: str, *, ref: str = GIT_DOCUMENT_REF,
                    blob: str = OPEN_BLOB) -> GitCoordinationRef:
    """The durable transport for the open-intent sub-document at the shared ref.

    It is the *same* :class:`GitCoordinationRef` (and so the same
    :class:`otto.core.git_cas.GitTreeCas`) the runtime authority uses, pointed at
    this module's blob: one ref, one compare-and-swap, and every write rebuilds the
    tree it read so ``runtime.json`` beside it is never dropped.
    """
    return GitCoordinationRef(remote, ref=ref, blob=blob)


def _parse_document(text: str) -> dict[str, OpenIntent]:
    try:
        document = json.loads(text) if text.strip() else {}
    except json.JSONDecodeError as exc:
        raise OpenRefused(f"the open-intent document is not JSON: {exc}") from exc
    if not isinstance(document, Mapping):
        raise OpenRefused("the open-intent document must be a JSON object")
    raw = document.get("intents")
    if raw is None:
        # The shared Git transport returns the runtime authority's empty document
        # when this sub-document has never been written (a missing blob).  A
        # document that carries no ``intents`` section is therefore "no open
        # request yet"; anything that does is schema-checked below.
        return {}
    if document.get("version") != SCHEMA:
        raise OpenRefused(f"unsupported open-intent document version "
                          f"{document.get('version')!r}; expected {SCHEMA}")
    unknown = sorted(set(document) - {"version", "intents"})
    if unknown:
        raise OpenRefused("the open-intent document carries unexpected keys: "
                          + ", ".join(unknown))
    if not isinstance(raw, Mapping):
        raise OpenRefused("open intents must be a mapping")
    records: dict[str, OpenIntent] = {}
    for key, record in raw.items():
        try:
            intent = OpenIntent.from_dict(record)
        except OpenRefused as exc:
            raise OpenRefused(f"open intent {key!r}: {exc}") from exc
        if intent.operation_id != key:
            raise OpenRefused(
                f"open intent keyed {key!r} names operation {intent.operation_id!r}")
        records[key] = intent
    return records


def _render_document(records: Mapping[str, OpenIntent]) -> str:
    document = {"version": SCHEMA,
                "intents": {key: intent.to_dict() for key, intent in sorted(records.items())}}
    return json.dumps(document, sort_keys=True, indent=2) + "\n"


# --------------------------------------------------------------------------- #
# the operation
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class OpenOutcome:
    """The evidenced result of one open: what it settled to, and the thread it made."""

    status: str
    operation_id: str
    repository: str
    repo_id: int
    issue: int = 0
    thread: str = ""
    seat: str = WORKER
    holder: str = ""
    generation: int = 0
    reason: str = ""
    binding: QuickChatBinding | None = None

    def to_dict(self) -> dict[str, Any]:
        route = None if self.binding is None else self.binding.route
        return {
            "status": self.status,
            "operation_id": self.operation_id,
            "repository": self.repository,
            "repo_id": self.repo_id,
            "issue": self.issue,
            "thread": self.thread,
            "seat": self.seat,
            "holder": self.holder,
            "generation": self.generation,
            "reason": self.reason,
            "route": None if route is None else {
                "role": route.role, "run": route.run, "binding_id": route.binding_id,
                "generation": route.generation, "session": route.session,
                "board": route.board, "trusted": list(route.trusted),
                "repo_id": route.repo_id},
        }


def _authorise(repository: str, authorized_repositories: Iterable[str] | None) -> None:
    if not is_owner_repo_name(repository):
        raise OpenRefused(f"repository {repository!r} is not a strict owner/repo name")
    if authorized_repositories is None:
        return
    authorized = {str(repo).strip() for repo in authorized_repositories if str(repo).strip()}
    if not authorized:
        raise OpenRefused("no repository is authorized for open")
    if repository not in authorized:
        raise OpenRefused(
            f"repository {repository!r} is not an authorized Otto repository")


def _issue_record(row: Any) -> IssueRecord:
    if not isinstance(row, Mapping):
        raise OpenRefused("an issue row must be a mapping")
    body = row.get("body") or ""
    if not isinstance(body, str):
        raise OpenRefused("an issue body must be text")
    return IssueRecord(number=_positive(row.get("number"), "issue number"),
                       repo_id=_positive(row.get("repo_id"), "repo_id"),
                       author_id=_positive(row.get("author_id"), "author_id"),
                       body=body)


def _verify(record: IssueRecord, request: OpenRequest, marker: str) -> None:
    """A match counts only when the marker **and** the creator both name this open."""
    if record.repo_id != request.repo_id:
        raise OpenRefused(
            f"issue {record.number} names repository id {record.repo_id}, not the "
            f"requested {request.repo_id}; a match is never re-pointed across a repository")
    if record.author_id != request.creator:
        raise OpenRefused(
            f"issue {record.number} was created by {record.author_id}, not the expected "
            f"creator {request.creator}; a match is never trusted on the marker alone")
    if not _has_marker(record.body, marker):
        raise OpenRefused(
            f"issue {record.number} does not carry the operation marker; it is not "
            "this request's issue")


def _enumerate(issues: IssueSeam, request: OpenRequest, marker: str) -> list[IssueRecord]:
    """Every issue in the authorized repository that carries this operation's marker.

    A repository that cannot be read fails closed -- a refusal, never an implicit
    "nothing was created".  A match is kept only when the marker **and** the
    creator both agree; the title is never consulted.
    """
    try:
        rows = list(issues.list_issues(repository=request.repository))
    except OpenRefused:
        raise
    except Exception as exc:
        raise OpenRefused(
            f"the issues of {request.repository} could not be read: {exc}") from exc
    matches = []
    for row in rows:
        record = _issue_record(row)
        if record.author_id == request.creator and _has_marker(record.body, marker):
            matches.append(record)
    return matches


def general_purpose_route(request: OpenRequest, *, repo_id: int, issue: int) -> WakeRoute:
    """The one route a newly opened Quick-chat thread carries, built from identity.

    The route names the immutable ``(repo_id, issue)`` pair, so the thread it
    binds can never be confused with another of the same title, and it is
    general-purpose: no project, lane or release.
    """
    _positive(repo_id, "repo_id")
    _positive(issue, "issue")
    return WakeRoute(role=request.role, run=request.run,
                     binding_id=f"chat:{repo_id}/{issue}", generation=1,
                     session=request.session or f"{GENERAL_PURPOSE}-{issue}",
                     board=f"{request.repository}#{issue}", trusted=request.trusted,
                     repo_id=repo_id)


def _reconstruct_route(request: OpenRequest, *, repo_id: int, issue: int,
                       routes: Any = None) -> QuickChatBinding:
    """Reconstruct the thread's binding by identity, before any seat is claimed."""
    projection = ({"version": 1, "routes": [general_purpose_route(request, repo_id=repo_id,
                                                                  issue=issue)]}
                  if routes is None else routes)
    return resolve_binding(projection, repo_id=repo_id, issue=issue,
                           repository=request.repository)


def _claim_seat(authority: GitHubBackedAuthority, binding: QuickChatBinding, *,
                holder: str, operation_id_value: str, now: float) -> Any:
    """Claim the thread's worker seat, idempotently for the *same* operation.

    A restart of the same logical open must not bump the seat a second time: when
    the current, live worker lease already names this operation, it is returned
    unchanged.  Otherwise the next generation is claimed, which is free whenever
    the previous holder released or expired.
    """
    current = authority.current(binding.thread.name, scope=WORKER)
    if (current is not None and current.operation_id == operation_id_value
            and current.released_at is None and current.live(now)):
        return current
    generation = 0 if current is None else current.generation
    return authority.claim(binding.thread.name, holder, operation_id_value,
                           scope=WORKER, expected_generation=generation, now=now)


def _settle(request: OpenRequest, record: IssueRecord, intent: OpenIntent, *,
            intents: OpenIntentStore, authority: GitHubBackedAuthority,
            routes: Any, holder: str, now: float, recovered: bool) -> OpenOutcome:
    """Bind the known issue, reconstruct the route, then claim the seat, then record."""
    _verify(record, request, intent.marker)
    # Identity first: the immutable ``(repo_id, issue)`` binding is written on the
    # one authority before any custody is taken, so a thread is never claimed
    # without a durable identity a cold host can rebuild it from.
    authority.bind_thread(ThreadBinding(repo_id=record.repo_id, issue=record.number))
    binding = _reconstruct_route(request, repo_id=record.repo_id, issue=record.number,
                                 routes=routes)
    holder_name = holder or request.holder or binding.route.session
    lease = _claim_seat(authority, binding, holder=holder_name,
                        operation_id_value=intent.operation_id, now=now)
    intents.save(replace(intent, state=BOUND, issue=record.number, updated_at=now))
    return OpenOutcome(status=RECOVERED if recovered else OPENED,
                       operation_id=intent.operation_id, repository=request.repository,
                       repo_id=record.repo_id, issue=record.number,
                       thread=binding.identity, seat=WORKER, holder=lease.holder,
                       generation=lease.generation, binding=binding,
                       reason=("adopted the issue a prior attempt created"
                               if recovered else "created one private issue"))


def _unknown(request: OpenRequest, intent: OpenIntent, reason: str) -> OpenOutcome:
    return OpenOutcome(status=UNKNOWN, operation_id=intent.operation_id,
                       repository=request.repository, repo_id=request.repo_id,
                       reason=reason)


def _held(request: OpenRequest, intent: OpenIntent, reason: str) -> OpenOutcome:
    return OpenOutcome(status=HELD, operation_id=intent.operation_id,
                       repository=request.repository, repo_id=request.repo_id,
                       reason=reason)


def reserve(request: OpenRequest, intents: OpenIntentStore, *,
            now: float | None = None) -> OpenIntent:
    """Write the durable creation intent for ``request`` *before* any POST; idempotent.

    The intent is keyed by the caller-stable :func:`operation_id`, so a redelivered
    or restarted call reads the intent it already wrote rather than writing a
    second one.  This is the step that must complete before the POST: a crash
    between it and the POST leaves :data:`RESERVED`, which is proof the request was
    never sent.
    """
    if not isinstance(request, OpenRequest):
        raise OpenRefused("reserve needs an OpenRequest")
    if intents is None:
        raise OpenRefused("reserve needs an open-intent store")
    op = operation_id(request)
    existing = intents.get(op)
    if existing is not None:
        return existing
    moment = _now(now, getattr(intents, "clock", time.time))
    intent = OpenIntent(operation_id=op, repository=request.repository,
                        repo_id=request.repo_id, owner_id=request.owner_id,
                        title=request.title, body_digest=_body_digest(request.body),
                        marker=marker_for(op), state=RESERVED,
                        created_at=moment, updated_at=moment)
    return intents.save(intent)


def open_chat(request: OpenRequest, *, issues: IssueSeam, intents: OpenIntentStore,
              authority: GitHubBackedAuthority, routes: Any = None,
              authorized_repositories: Iterable[str] | None = None,
              holder: str = "", now: float | None = None,
              allow_post: bool = True) -> OpenOutcome:
    """Open one Quick chat, recovering to exactly one logical request across a crash.

    The order is the contract:

    1. **write the durable creation intent** (:func:`reserve`) -- before anything
       is posted, so a crash before the POST is a :data:`RESERVED` intent, never a
       free slot;
    2. **enumerate the authorized repository's issues** and verify the marker and
       the creator -- a prior attempt's issue is *adopted*, never re-posted; more
       than one match is quarantined;
    3. when nothing exists **and** the intent is still :data:`RESERVED`, mark the
       attempt (:data:`POSTING`) and POST **once**;
    4. bind ``(repo_id, issue)`` on the one authority, **reconstruct the route**
       and only then claim the worker seat, then record :data:`BOUND`.

    A POST whose response is lost (:class:`IssueUnknown`) settles the operation to
    :data:`UNKNOWN`; it is never retried blind, and recovery never matches by
    title.  ``allow_post=False`` is the pure recovery pass: it adopts or holds and
    never sends.
    """
    if not isinstance(request, OpenRequest):
        raise OpenRefused("open_chat needs an OpenRequest")
    _authorise(request.repository, authorized_repositories)
    intent = reserve(request, intents, now=now)
    marker = intent.marker

    listed = _enumerate(issues, request, marker)
    if len(listed) > 1:
        return OpenOutcome(status=QUARANTINED, operation_id=intent.operation_id,
                           repository=request.repository, repo_id=request.repo_id,
                           reason=(f"{len(listed)} issues carry this operation's marker; "
                                   "the request is quarantined, not guessed"))
    if len(listed) == 1:
        return _settle(request, listed[0], intent, intents=intents, authority=authority,
                       routes=routes, holder=holder, now=_now(now), recovered=True)
    if intent.state != RESERVED:
        # The POST was already attempted (or the thread opened) yet GitHub shows no
        # issue.  The state cannot be read back: fail closed, never a second POST.
        return _held(request, intent,
                     f"no issue carries the marker but the intent is {intent.state!r}; "
                     "the outcome is not readable, so nothing is posted again")
    if not allow_post:
        return _held(request, intent,
                     "nothing carries the marker and this pass may not post; "
                     "reconcile before retrying")

    # No issue exists and no POST was attempted: this is the one safe send.
    intent = intents.save(replace(intent, state=POSTING, updated_at=_now(now)))
    try:
        created = issues.create_issue(repository=request.repository, title=request.title,
                                      body=marked_body(request.body, marker))
    except IssueUnknown as exc:
        return _unknown(request, intent,
                        f"the issue POST's response was lost: {exc}; the outcome is "
                        "unknown and is never retried blind")
    record = _issue_record(created)
    return _settle(request, record, intent, intents=intents, authority=authority,
                   routes=routes, holder=holder, now=_now(now), recovered=False)


def recover(request: OpenRequest, *, issues: IssueSeam, intents: OpenIntentStore,
            authority: GitHubBackedAuthority, routes: Any = None,
            authorized_repositories: Iterable[str] | None = None,
            holder: str = "", now: float | None = None) -> OpenOutcome:
    """The pure recovery pass: adopt the one issue a prior attempt created, else hold.

    It never posts.  A crash *before* the POST is recovered by :func:`open_chat`
    (which is allowed to send once from :data:`RESERVED`); this pass exists for the
    caller that knows a POST was attempted and must not send again.
    """
    return open_chat(request, issues=issues, intents=intents, authority=authority,
                     routes=routes, authorized_repositories=authorized_repositories,
                     holder=holder, now=now, allow_post=False)
