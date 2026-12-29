"""Provider-neutral, fail-closed recovery for one outbound Effect (§7).

All callers of a logical operation must use the SAME authoritative Store,
including callers in separate clones. SQLiteStore is a concrete witness for
callers sharing one durable database on a filesystem with SQLite's locking
and durability guarantees; separate clone-local databases are NOT safe.
A remote adapter may implement Store with equivalent atomic CAS semantics.

The transport is trusted adapter code: it sends exactly the supplied bytes
(including the adapter's canonical media/version manifest), never retries or
follows redirects itself, and verifies the actual provider identity, target
and content before constructing a Confirmation. A list miss is not proof.
No provider, consent policy, credential retrieval or clock is built into Otto.

The typed port carries a payload and an operation identity produced by the
calling codec — for boards that is ``otto.packs.boards.boards`` (its canonical envelope
and ``message_marker``) as the first-party codec behind the Commit contract.
This module never parses or formats a provider's message grammar itself.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import closing, contextmanager
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable, ClassVar, Mapping, Protocol
from urllib.parse import unquote, urlsplit
from uuid import uuid4

from .core.effect import Effect


_MESSAGES = {
    "invalid-spec": "invalid public send identity or payload",
    "operation-collision": "logical operation already binds different content or target",
    "custody": "operation writer is held or uncertain; inspect custody before retry",
    "store": "authoritative operation store unavailable or inconsistent",
    "authorization": "exact operation authorization refused or unavailable",
    "credentials": "destination credentials unavailable or mismatched",
    "unknown": "send outcome unknown; confirm or explicitly reconcile before retry (no resend)",
    "redirect": "transport redirect refused; no redirect followed; inspect outcome",
    "confirmation": "provider confirmation missing, inconsistent or unsafe",
    "pending": "operation is pending; reconciliation never sends",
    "not-sent": "provider proved this attempt was not sent; fresh authorization required",
    "poster-mismatch": "configured poster is not the authenticated login; a GitHub App posts "
                       "as <slug>[bot], so set OTTO_BOARD_POSTER to include the [bot] suffix; "
                       "the item may have landed, so reconcile, do not resend; run "
                       "`otto board repair-root` to canonicalise the stored board poster",
}


class SendError(ValueError):
    """Only fixed diagnostics cross the adapter boundary, never transport text."""

    def __init__(self, code: str):
        self.code = code if code in _MESSAGES else "store"
        super().__init__(f"{self.code}: {_MESSAGES[self.code]}")


def _public(value):
    if (not isinstance(value, str) or not value or value != value.strip()
            or not value.isprintable()):
        raise SendError("invalid-spec")


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def content_digest(payload: bytes) -> str:
    if type(payload) is not bytes:
        raise SendError("invalid-spec")
    return _digest(payload)


def _json(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


@dataclass(frozen=True)
class Destination:
    """Public identities only: a webhook credential URL is NOT a target."""

    provider: str
    target: str
    account: str
    poster: str

    def __post_init__(self):
        for value in (self.provider, self.target, self.account, self.poster):
            _public(value)


@dataclass(frozen=True)
class SendSpec:
    operation_id: str
    workspace: str
    record: str
    destination: Destination
    content_digest: str
    approval_id: str
    governing_timezone: str | None = None
    window: str | None = None

    def __post_init__(self):
        for value in (self.operation_id, self.workspace, self.record, self.approval_id,
                      self.content_digest):
            _public(value)
        if (not isinstance(self.destination, Destination)
                or len(self.content_digest) != 64
                or any(c not in "0123456789abcdef" for c in self.content_digest)
                or (self.governing_timezone is None) != (self.window is None)):
            raise SendError("invalid-spec")
        if self.governing_timezone is not None:
            _public(self.governing_timezone)
            _public(self.window)

    @property
    def binding_digest(self):
        return _digest(_json(asdict(self)).encode("ascii"))


@dataclass(frozen=True)
class Credentials:
    """The loader scopes secrets to this exact public destination.

    Supply individual secret components as secret_values if a value embeds
    several components (e.g. a webhook URL). Neither values nor components
    are stored, represented in receipts, or sent to a redirect.
    """

    destination: Destination
    values: tuple[tuple[str, str], ...] = field(default=(), repr=False)
    secret_values: tuple[str, ...] = field(default=(), repr=False)

    def __post_init__(self):
        if (not isinstance(self.destination, Destination)
                or type(self.values) is not tuple
                or any(type(pair) is not tuple or len(pair) != 2
                       or not all(isinstance(s, str) and s for s in pair)
                       for pair in self.values)
                or type(self.secret_values) is not tuple
                or not all(isinstance(s, str) and s for s in self.secret_values)):
            raise SendError("credentials")


@dataclass(frozen=True)
class Confirmation:
    """A provider-verified result, not a guessed URL or an acknowledgement alone."""

    operation_id: str
    binding_digest: str
    attempt_id: str
    provider_id: str
    url: str


@dataclass(frozen=True)
class Redirect:
    """A raw redirect is never a confirmed result, even to the same authority."""

    location: str = field(repr=False)
    headers: object = field(default=None, repr=False)


@dataclass(frozen=True)
class Reconciliation:
    """Public evidence reference and deciding actor; lookup must verify it.

    A human hint is not confirmation. The adapter verifies the provider result
    against the original immutable SendSpec before the store records this.
    """

    actor: str
    evidence: str
    provider_id: str

    def __post_init__(self):
        for value in (self.actor, self.evidence, self.provider_id):
            _public(value)


@dataclass(frozen=True)
class NotSent:
    """Only a synchronous, definitive provider refusal of this exact attempt.

    Never construct from a timeout, list miss or an inconclusive lookup.
    No in-flight provider action may remain. A later invocation must acquire
    custody and reauthorize; this invocation still fails without resending.
    """

    operation_id: str
    binding_digest: str
    attempt_id: str
    evidence: str


@dataclass(frozen=True)
class SendRecord:
    spec: SendSpec
    state: str
    attempt_id: str | None
    confirmation: Confirmation | None = None
    evidence: str | None = None


class Store(Protocol):
    """Authoritative, durable, linearizable per-key compare-and-set operations.

    claim atomically binds a new key or claims an identical ready record.
    release/attempt require the exact reserved writer; confirm requires its
    attempted identity (or the identical already-confirmed result).
    not_sent is only for the original synchronous writer's definitive proof.
    No timeout/takeover/lease expiry is permitted by this interface.
    """

    def read(self, operation_id: str) -> SendRecord | None: ...
    def claim(self, spec: SendSpec, attempt_id: str) -> bool: ...
    def release(self, spec: SendSpec, attempt_id: str) -> None: ...
    def attempt(self, spec: SendSpec, attempt_id: str) -> None: ...
    def confirm(self, spec: SendSpec, attempt_id: str, result: Confirmation,
                evidence: str) -> None: ...
    def not_sent(self, spec: SendSpec, attempt_id: str, evidence: str) -> None: ...


class SQLiteStore:
    """A durable CAS store. The database path must be shared, not per clone.

    The caller provisions the parent directory and never deletes/resets a live
    database. Reads do not create a database or table. A committed attempted
    state is a permanent fence against another send unless the original writer
    has definitive no-send evidence. A crash in reserved state needs explicit
    custody resolution outside this helper; no automatic takeover is safe.
    """

    def __init__(self, path):
        self.path = Path(path).resolve()

    def initialize(self):
        """Create the initial schema without sending or claiming an operation."""
        with self._write():
            pass

    @contextmanager
    def _write(self):
        with closing(sqlite3.connect(self.path, timeout=10)) as db:
            db.execute("PRAGMA synchronous=FULL")
            with db:
                db.execute("BEGIN IMMEDIATE")
                db.execute(
                    "CREATE TABLE IF NOT EXISTS sends ("
                    "operation_id TEXT PRIMARY KEY, binding TEXT NOT NULL, "
                    "state TEXT NOT NULL, attempt_id TEXT, confirmation TEXT, evidence TEXT)"
                )
                yield db

    @staticmethod
    def _row(db, operation_id):
        return db.execute(
            "SELECT binding, state, attempt_id, confirmation, evidence "
            "FROM sends WHERE operation_id=?", (operation_id,)
        ).fetchone()

    @staticmethod
    def _binding(spec):
        return _json(asdict(spec))

    def read(self, operation_id):
        if not self.path.exists():
            return None
        with closing(sqlite3.connect(self.path.as_uri() + "?mode=ro", uri=True,
                                     timeout=10)) as db:
            row = self._row(db, operation_id)
        if row is None:
            return None
        binding, state, attempt_id, result, evidence = row
        fields = json.loads(binding)
        fields["destination"] = Destination(**fields["destination"])
        return SendRecord(SendSpec(**fields), state, attempt_id,
                          Confirmation(**json.loads(result)) if result else None, evidence)

    def claim(self, spec, attempt_id):
        binding = self._binding(spec)
        with self._write() as db:
            row = self._row(db, spec.operation_id)
            if row is None:
                db.execute("INSERT INTO sends VALUES (?, ?, 'reserved', ?, NULL, NULL)",
                           (spec.operation_id, binding, attempt_id))
                return True
            if row[0] != binding:
                raise SendError("operation-collision")
            if row[1] != "ready":
                return False
            db.execute("UPDATE sends SET state='reserved', attempt_id=? WHERE operation_id=?",
                       (attempt_id, spec.operation_id))
            return True

    def _advance(self, spec, attempt_id, previous, state, evidence=None):
        with self._write() as db:
            count = db.execute(
                "UPDATE sends SET state=?, evidence=COALESCE(?, evidence) "
                "WHERE operation_id=? AND binding=? AND state=? AND attempt_id=?",
                (state, evidence, spec.operation_id, self._binding(spec), previous, attempt_id)
            ).rowcount
            if count != 1:
                raise SendError("custody")

    def release(self, spec, attempt_id):
        self._advance(spec, attempt_id, "reserved", "ready")

    def reset_reserved(self, operation_id: str, attempt_id: str, *, evidence: str) -> SendRecord:
        """Explicitly clear one orphaned pre-attempt reservation.

        A row in ``reserved`` state with ``confirmation IS NULL`` was committed
        strictly before ``attempt()`` and before any transport call. Refuses
        any missing, non-reserved, confirmed or attempt-mismatched row so an
        ``attempted`` or ``confirmed`` fence can never be cleared.
        """
        _public(operation_id)
        _public(attempt_id)
        _public(evidence)
        with self._write() as db:
            row = self._row(db, operation_id)
            if (row is None or row[1] != "reserved" or row[2] != attempt_id
                    or row[3] is not None):
                raise SendError("custody")
            count = db.execute(
                "DELETE FROM sends "
                "WHERE operation_id=? AND state='reserved' AND attempt_id=? "
                "AND confirmation IS NULL",
                (operation_id, attempt_id),
            ).rowcount
            if count != 1:
                raise SendError("custody")
        binding, state, row_attempt, _result, row_evidence = row
        fields = json.loads(binding)
        fields["destination"] = Destination(**fields["destination"])
        return SendRecord(SendSpec(**fields), state, row_attempt, None, row_evidence)

    def canonicalise_unconfirmed_bot_poster(
        self,
        *,
        provider: str,
        target: str,
        bare_poster: str,
        bot_poster: str,
        dry_run: bool = False,
    ) -> tuple[str, ...]:
        """One-way bare App slug -> canonical ``<slug>[bot]`` repair for unconfirmed rows.

        Rewrites only ``destination.account`` and ``destination.poster`` on
        unconfirmed (``confirmation IS NULL``, state in ``ready/reserved/attempted``)
        rows matching the exact provider, target and bare App slug. Preserves
        ``state``, ``attempt_id``, ``content_digest``, ``confirmation`` and
        ``evidence`` intact so an ``attempted`` fence never resends and can be
        confirmed via ``--reconcile``. Never touches confirmed or foreign rows.
        """
        _public(provider)
        _public(target)
        _public(bare_poster)
        _public(bot_poster)
        if type(dry_run) is not bool:
            raise SendError("invalid-spec")
        if not bot_poster.endswith("[bot]") or bare_poster.lower() != bot_poster[:-5].lower():
            raise SendError("invalid-spec")
        if not self.path.exists():
            return ()

        def _collect(db):
            if db.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='sends'"
            ).fetchone() is None:
                return []
            rows = db.execute(
                "SELECT operation_id, binding, state FROM sends "
                "WHERE state IN ('ready', 'reserved', 'attempted') AND confirmation IS NULL "
                "ORDER BY operation_id"
            ).fetchall()
            updates = []
            for operation_id, binding, state in rows:
                fields = json.loads(binding)
                dest = fields.get("destination")
                if not isinstance(dest, dict):
                    raise SendError("store")
                if (dest.get("provider") != provider or dest.get("target") != target
                        or not isinstance(dest.get("account"), str)
                        or not isinstance(dest.get("poster"), str)
                        or dest["account"].lower() != bare_poster.lower()
                        or dest["poster"].lower() != bare_poster.lower()):
                    continue
                updated_dest = Destination(provider, target, bot_poster, bot_poster)
                updated_spec = SendSpec(**{**fields, "destination": updated_dest})
                updates.append((operation_id, binding, state, self._binding(updated_spec)))
            return updates

        if dry_run:
            with closing(sqlite3.connect(self.path.as_uri() + "?mode=ro", uri=True,
                                         timeout=10)) as db:
                return tuple(op_id for op_id, _, _, _ in _collect(db))
        with self._write() as db:
            updates = _collect(db)
            for operation_id, old_binding, state, new_binding in updates:
                count = db.execute(
                    "UPDATE sends SET binding=? "
                    "WHERE operation_id=? AND binding=? AND state=? AND confirmation IS NULL",
                    (new_binding, operation_id, old_binding, state),
                ).rowcount
                if count != 1:
                    raise SendError("custody")
        return tuple(op_id for op_id, _, _, _ in updates)

    def attempt(self, spec, attempt_id):
        self._advance(spec, attempt_id, "reserved", "attempted")

    def not_sent(self, spec, attempt_id, evidence):
        self._advance(spec, attempt_id, "attempted", "ready", evidence)

    def confirm(self, spec, attempt_id, result, evidence):
        encoded = _json(asdict(result))
        with self._write() as db:
            row = self._row(db, spec.operation_id)
            if (row is None or row[0] != self._binding(spec) or row[2] != attempt_id):
                raise SendError("custody")
            if row[1] == "confirmed":
                if row[3] != encoded:
                    raise SendError("confirmation")
                return
            if row[1] != "attempted":
                raise SendError("custody")
            db.execute("UPDATE sends SET state='confirmed', confirmation=?, evidence=? "
                       "WHERE operation_id=?", (encoded, evidence, spec.operation_id))


class Transport(Protocol):
    """Exactly one remote request per call; never follow redirects internally.

    lookup is read-only and returns a verified Confirmation or None (unknown).
    A known_id enables direct readback after a durable confirmation; otherwise
    use authoritative operation lookup, or the explicit reconciliation hint.
    No list absence or operator guess is a Confirmation.
    """

    def send(self, spec: SendSpec, attempt_id: str, payload: bytes,
             credentials: Credentials, *, follow_redirects: bool
             ) -> Confirmation | NotSent | Redirect | None: ...

    def lookup(self, spec: SendSpec, attempt_id: str, credentials: Credentials, *,
               known_id: str | None, reconciliation: Reconciliation | None,
               follow_redirects: bool) -> Confirmation | Redirect | None: ...


def _call(code, fn, *args, **kwargs):
    # Raise outside the except block: no chained raw transport exception,
    # including nested headers, response body, URL or traceback context. A store
    # keeps its own diagnostic, and a poster mismatch — the one transport
    # misconfiguration a caller can act on — names itself across the boundary;
    # every other failure is recoded to the caller's fixed code.
    try:
        return fn(*args, **kwargs)
    except Exception as exc:
        failure = (exc.code if isinstance(exc, SendError)
                   and (code == "store" or exc.code == "poster-mismatch") else code)
    raise SendError(failure)


def _authorize(fn, *args):
    if _call("authorization", fn, *args) is not True:
        raise SendError("authorization")


def _credentials(loader, destination):
    value = _call("credentials", loader, destination)
    if not isinstance(value, Credentials) or value.destination != destination:
        raise SendError("credentials")
    return value


def _safe_public(value, credentials):
    # The adapter must supply public identities and all secret components.
    # Reject rather than redact a result: a redacted ID is not a usable ID.
    _public(value)
    decoded = unquote(unquote(value))
    secrets = tuple(v for _, v in credentials.values) + credentials.secret_values
    if any(secret in value or secret in decoded or unquote(secret) in decoded
           for secret in secrets):
        raise SendError("confirmation")


def _identity(result, spec, attempt_id):
    return (result.operation_id == spec.operation_id
            and result.binding_digest == spec.binding_digest
            and result.attempt_id == attempt_id)


def _verified(result, spec, attempt_id, credentials):
    if isinstance(result, Redirect):
        raise SendError("redirect")
    if result is None:
        raise SendError("unknown")
    if not isinstance(result, Confirmation) or not _identity(result, spec, attempt_id):
        raise SendError("confirmation")
    try:
        _safe_public(result.provider_id, credentials)
        _safe_public(result.url, credentials)
        parsed = urlsplit(result.url)
        # Consumer supplies a public permalink, not a signed/private URL.
        if (parsed.scheme != "https" or not parsed.hostname or parsed.username is not None
                or parsed.password is not None or parsed.query
                or any(c.isspace() for c in result.url)):
            raise SendError("confirmation")
    except (ValueError, UnicodeError):
        pass
    else:
        return result
    raise SendError("confirmation")


@dataclass(frozen=True)
class SendEffect(Effect):
    """Compatible with the Effect runner and declaration confirmed-result seam."""

    confirmed_result: Callable[[], Mapping[str, str] | None]
    result_fields: ClassVar[tuple[str, ...]] = (
        "url", "provider_id", "operation_id", "content_digest", "target",
        "binding_digest",
    )


def safe_send(spec: SendSpec, payload: bytes, *, store: Store, transport: Transport,
              authorize_send: Callable[[SendSpec, bytes], bool],
              authorize_lookup: Callable[[SendSpec, Reconciliation | None], bool],
              credentials: Callable[[Destination], Credentials],
              reconcile: bool = False,
              reconciliation: Reconciliation | None = None) -> SendEffect:
    """Bind an immutable operation; defer every credential/provider call to apply.

    Authorizers must re-read live exact-item consent (actual bytes/version,
    destination, poster, attachments and window) or reconciliation authority.
    A new send checks consent under custody, before credential resolution and
    again immediately before committing the attempt and calling the transport.
    The local policy also owns timezone equality in both modes.

    An attempted operation can only be looked up, never sent again, even if
    lookup says absent. Confirmations are durable before dependent writes.
    On a fresh invocation a confirmed operation is directly read back; apply
    returns None for recovery (not a new post), but exposes confirmed_result.
    Reconcile mode never claims or sends an unattempted operation.
    """
    if (not isinstance(spec, SendSpec) or content_digest(payload) != spec.content_digest
            or type(reconcile) is not bool
            or (reconciliation is not None
                and (not reconcile or not isinstance(reconciliation, Reconciliation)))):
        raise SendError("invalid-spec")
    confirmed = None

    def read():
        row = _call("store", store.read, spec.operation_id)
        if row is not None:
            if not isinstance(row, SendRecord):
                raise SendError("store")
            if row.spec != spec:
                raise SendError("operation-collision")
            if (row.state not in ("ready", "reserved", "attempted", "confirmed")
                    or not row.attempt_id
                    or (row.state == "confirmed") != (row.confirmation is not None)):
                raise SendError("store")
        return row

    def needed():
        # A local read detects collisions during all-effect preflight. Even a
        # confirmed operation needs apply for authorized direct readback.
        read()
        return True

    def result_values():
        if confirmed is None:
            return None
        return {"url": confirmed.url, "provider_id": confirmed.provider_id,
                "operation_id": spec.operation_id, "content_digest": spec.content_digest,
                "target": spec.destination.target, "binding_digest": spec.binding_digest}

    def recover(row):
        nonlocal confirmed
        _authorize(authorize_lookup, spec, reconciliation)
        known_id = row.confirmation.provider_id if row.confirmation else None
        if reconciliation is not None:
            if known_id is not None and known_id != reconciliation.provider_id:
                raise SendError("confirmation")
            known_id = reconciliation.provider_id
        creds = _credentials(credentials, spec.destination)
        result = _call("unknown", transport.lookup, spec, row.attempt_id, creds,
                       known_id=known_id, reconciliation=reconciliation,
                       follow_redirects=False)
        found = _verified(result, spec, row.attempt_id, creds)
        if ((known_id is not None and found.provider_id != known_id)
                or (row.confirmation is not None and found != row.confirmation)):
            raise SendError("confirmation")
        evidence = "provider-lookup"
        if reconciliation is not None:
            _safe_public(reconciliation.actor, creds)
            _safe_public(reconciliation.evidence, creds)
            evidence = _json({"kind": "explicit-reconciliation", **asdict(reconciliation)})
        _call("store", store.confirm, spec, row.attempt_id, found, evidence)
        confirmed = found
        return None

    def apply():
        nonlocal confirmed
        confirmed = None
        row = read()
        if row is not None:
            if row.state == "reserved":
                raise SendError("custody")
            if row.state in ("attempted", "confirmed"):
                return recover(row)
        if reconcile:
            raise SendError("pending")
        attempt_id = uuid4().hex
        if _call("store", store.claim, spec, attempt_id) is not True:
            # Do not race the winning caller. A subsequent invocation can
            # recover its result without ever creating another provider item.
            raise SendError("custody")
        try:
            _authorize(authorize_send, spec, payload)
            creds = _credentials(credentials, spec.destination)
            _authorize(authorize_send, spec, payload)
        except BaseException:
            # No transport call has been made, so releasing this reservation
            # is safe. If release fails, retain uncertain custody.
            _call("store", store.release, spec, attempt_id)
            raise
        # Commit before the remote call. An uncertain commit or a crash here
        # must not be "repaired" by automatically clearing the attempt.
        _call("store", store.attempt, spec, attempt_id)
        result = _call("unknown", transport.send, spec, attempt_id, payload, creds,
                       follow_redirects=False)
        if isinstance(result, NotSent):
            if not _identity(result, spec, attempt_id):
                raise SendError("confirmation")
            _safe_public(result.evidence, creds)
            _call("store", store.not_sent, spec, attempt_id, result.evidence)
            raise SendError("not-sent")
        found = _verified(result, spec, attempt_id, creds)
        _call("store", store.confirm, spec, attempt_id, found, "provider-ack")
        confirmed = found
        return found.url

    name = ("reconcile send " if reconcile else "send or confirm ") + spec.operation_id
    return SendEffect(name, "change" if reconcile else "post", needed, apply, result_values)
