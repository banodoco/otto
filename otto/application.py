"""The public application seam: ``describe`` (P1-4) and ``apply`` (P2-2).

The Resolve contract's companion (technical philosophy §3). ``describe``
resolves a workspace through ``workspace.resolve`` and returns one plain,
JSON-able description of the read model — name, root, resolved paths, declared
record kinds and the planned views — as an ``Outcome``.

``apply`` is the Commit contract's single authority over the persisted records
(``tasks.md`` / ``inputs.md`` / ``plan.md``) *and* board posts. A pure
``transitions.plan()`` produces a ``ChangeSet``; ``apply`` commits it once, or
refuses it as a typed value, never a silent partial write. ``apply`` keeps four
separate identities apart and never collapses one into another:

* **revision** — ``expected_revision`` is the revision the plan was made
  against; a mismatch refuses *before* any mutation (the atomic check at commit).
* **authorization** — ``authority.permission`` is the resolved permission
  decision; possession of a resource is never authorization.
* **custody** — ``authority`` carries the independently validated holder and
  its generation, checked against the trusted :class:`AuthorityMap`; a stale
  holder, or the same normalized name in another home, refuses.
* **replay** — a durable per-``ChangeSet`` change identity names which change
  this is; a replay is recognized by it alone and is never re-applied, while a
  lost acknowledgement reconciles to the recorded outcome or fails closed.

This module imports only the public seams and the channel; it reaches no
``_``-private symbol of ``config`` or ``views``.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import closing, contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Literal, Union

from otto.outcomes import Outcome, Refused
from otto.transitions import ChangeSet, Finding, Gate
from otto.views import plan as _plan
from otto.workspace import Workspace, resolve as _resolve

__all__ = [
    "apply",
    "describe",
    "change_identity",
    "Authority",
    "AuthorityMap",
    "CommitJournal",
    "CommitResult",
    "Permission",
    "ResourceGrant",
    "ResourceKey",
]

PathLike = Union[str, Path]

#: The resolved permission decision an ``Authority`` carries. It is a decision,
#: never inferred from possession of the resource.
Permission = Literal["granted", "expired", "revoked", "denied"]


def _token(value, label):
    if (not isinstance(value, str) or not value or value != value.strip()
            or any(c.isspace() for c in value)):
        raise ValueError(f"{label} must be one nonempty token")
    return value


def _gate(code: str, message, source: str = "application.apply") -> Gate:
    """A commit refusal as a typed, one-line ``Gate`` finding."""
    return Gate(code, " ".join(str(message).split()), source=source)


# -- the Authority Map (invariant 4) ------------------------------------------


@dataclass(frozen=True)
class ResourceKey:
    """One owned slot: ``(workspace, canonical resource, owned span/key, schema)``.

    ``workspace`` is the *home* and ``resource`` its canonical relative path; a
    ``span`` names the owned region inside a shared resource (empty means the
    whole resource) and ``schema`` names the serialization the slot is committed
    under.
    """
    workspace: str
    resource: str
    span: str = ""
    schema: str = "record-md-v1"

    def __post_init__(self):
        _token(self.workspace, "workspace")
        _token(self.schema, "schema")
        _token(self.resource, "resource")
        if self.span:
            _token(self.span, "span")
        parts = self.resource.split("/")
        if (self.resource.startswith("/") or "\\" in self.resource
                or any(part in ("", ".", "..") for part in parts)):
            raise ValueError("resource must be a canonical relative '/' path")

    @property
    def name(self) -> str:
        """The normalized, home-independent name (the workspace is the home)."""
        return f"{self.resource}#{self.span}" if self.span else self.resource

    @property
    def home(self) -> str:
        return self.workspace

    def as_tuple(self) -> tuple:
        return (self.workspace, self.resource, self.span, self.schema)

    def to_dict(self) -> dict:
        return {"workspace": self.workspace, "resource": self.resource,
                "span": self.span, "schema": self.schema}


@dataclass(frozen=True)
class ResourceGrant:
    """The one named owner of a key, with its custody holder and generation."""
    owner: str
    holder: str | None = None
    generation: int = 0

    def __post_init__(self):
        _token(self.owner, "owner")
        if self.holder is not None:
            _token(self.holder, "holder")
        if type(self.generation) is not int or self.generation < 0:
            raise ValueError("generation must be a nonnegative integer")

    @property
    def current_holder(self) -> str:
        return self.owner if self.holder is None else self.holder

    def to_dict(self) -> dict:
        return {"owner": self.owner, "holder": self.holder,
                "generation": self.generation}


class AuthorityMap:
    """The Authority Map: one named owner per ``ResourceKey``.

    Two writers naming one key, or one normalized name resolving to a different
    home, are refused at registration — a competing writer is never a second
    owner. The map covers the Markdown records and board posts, and
    ``release_train``'s gate surfaces; the release-gate slot is declared here so
    the gate loader's surface has one named owner too.
    """
    RECORD_SCHEMA = "record-md-v1"
    POST_SCHEMA = "board-post-v1"
    RELEASE_SCHEMA = "release-gate-v1"
    RECORD_RESOURCES = ("tasks.md", "inputs.md", "plan.md")

    def __init__(self, entries: Iterable[tuple[ResourceKey, ResourceGrant]] = ()):
        self._entries: list[tuple[ResourceKey, ResourceGrant]] = []
        self._by_key: dict[tuple, ResourceGrant] = {}
        self._homes: dict[tuple[str, str], str] = {}
        for key, grant in entries:
            self.add(key, grant)

    @staticmethod
    def _slot(key: ResourceKey) -> tuple[str, str]:
        return (key.resource, key.span)

    def add(self, key: ResourceKey, grant: ResourceGrant) -> "AuthorityMap":
        if not isinstance(key, ResourceKey) or not isinstance(grant, ResourceGrant):
            raise Refused("invalid-authority",
                          "authority map entries must be (ResourceKey, ResourceGrant)")
        home = self._homes.get(self._slot(key))
        if home is not None and home != key.home:
            raise Refused("custody-home",
                          f"name {key.name!r} is owned in home {home!r}, not {key.home!r}")
        existing = self._by_key.get(key.as_tuple())
        if existing is not None and existing.owner != grant.owner:
            raise Refused("competing-writer",
                          f"key {key.name!r} already has owner {existing.owner!r}")
        self._by_key[key.as_tuple()] = grant
        self._homes[self._slot(key)] = key.home
        self._entries.append((key, grant))
        return self

    def covers(self, key: ResourceKey) -> bool:
        return key.as_tuple() in self._by_key

    def grant(self, key: ResourceKey) -> ResourceGrant | None:
        return self._by_key.get(key.as_tuple())

    def owner(self, key: ResourceKey) -> str | None:
        found = self.grant(key)
        return None if found is None else found.owner

    def home_for(self, key: ResourceKey) -> str | None:
        return self._homes.get(self._slot(key))

    def names(self) -> tuple[str, ...]:
        return tuple(sorted({key.name for key, _ in self._entries}))

    def to_dict(self) -> dict:
        return {"entries": [{"key": key.to_dict(), "grant": grant.to_dict()}
                            for key, grant in self._entries]}

    @classmethod
    def first_party(cls, workspace: str, *, owner: str, holder: str | None = None,
                    generation: int = 0, records: Iterable[str] = RECORD_RESOURCES,
                    posts: Iterable[str] = ()) -> "AuthorityMap":
        """Declare one owner over the first-party surfaces of ``workspace``.

        Covers the three Markdown records, the named board posts (repo/number
        identifiers) and ``otto/release_train.py``'s gate loader.
        """
        entries = [(ResourceKey(workspace, resource, "", cls.RECORD_SCHEMA),
                    ResourceGrant(owner, holder, generation)) for resource in records]
        entries += [(ResourceKey(workspace, post, "", cls.POST_SCHEMA),
                     ResourceGrant(owner, holder, generation)) for post in posts]
        entries.append((ResourceKey(workspace, "otto/release_train.py", "gates",
                                    cls.RELEASE_SCHEMA),
                        ResourceGrant(owner, holder, generation)))
        return cls(entries)


@dataclass(frozen=True)
class Authority:
    """Resource-scoped permission evidence carried by one commit.

    ``permission`` is the resolved permission decision (never inferred from
    possession), ``holder`` / ``generation`` the independently validated custody
    the resource requires, and ``writer`` the identity claiming to act. ``map``
    is the trusted :class:`AuthorityMap` the decision and the custody are
    validated against.
    """
    key: ResourceKey
    writer: str
    permission: Permission = "granted"
    holder: str | None = None
    generation: int | None = None
    map: AuthorityMap = field(default_factory=AuthorityMap)

    def __post_init__(self):
        if not isinstance(self.key, ResourceKey):
            raise ValueError("authority requires a ResourceKey")
        _token(self.writer, "writer")
        if self.permission not in ("granted", "expired", "revoked", "denied"):
            raise ValueError("permission must be granted, expired, revoked or denied")
        if self.holder is not None:
            _token(self.holder, "holder")
        if self.generation is not None and (type(self.generation) is not int
                                            or self.generation < 0):
            raise ValueError("generation must be a nonnegative integer")
        if not isinstance(self.map, AuthorityMap):
            raise ValueError("authority requires an AuthorityMap")


# -- the durable change identity and ledger -----------------------------------


def change_identity(change_set: ChangeSet) -> str:
    """The durable identity of one intended change.

    Transition, resolved arguments and the effect surface — never the
    probe-dependent ``pending`` / ``satisfied`` state, which changes as work
    completes. Two replans of one intent share this identity; a replay is
    recognized by it within one ``ResourceKey`` — the journal scopes every
    record by ``(key, identity)``, so another workspace's identical intent is
    a distinct commit.
    """
    if not isinstance(change_set, ChangeSet):
        raise ValueError("change identity requires a ChangeSet")
    canonical = {
        "transition": change_set.transition,
        "arguments": [list(pair) for pair in change_set.arguments],
        "effects": [[effect.name, effect.kind] for effect in change_set.effects],
    }
    return hashlib.sha256(json.dumps(canonical, sort_keys=True, separators=(",", ":"),
                                     ensure_ascii=True).encode("utf-8")).hexdigest()


class CommitJournal:
    """The durable commit ledger: one revision and one change identity per key.

    ``path`` names a shared SQLite database — the deployment's single commit
    authority, whose ``BEGIN IMMEDIATE`` transaction is the atomic check-and-set
    at commit. ``None`` keeps a process-local ``:memory:`` ledger for tests and
    dry runs; it is durable within the process only.
    """
    _SCHEMA = (
        "CREATE TABLE IF NOT EXISTS keys ("
        " key TEXT PRIMARY KEY, revision INTEGER NOT NULL,"
        " holder TEXT, generation INTEGER)",
        "CREATE TABLE IF NOT EXISTS commits ("
        " identity TEXT NOT NULL, key TEXT NOT NULL, revision INTEGER NOT NULL,"
        " state TEXT NOT NULL, receipt TEXT, PRIMARY KEY (key, identity))",
    )

    def __init__(self, path: PathLike | None = None):
        self.path = None if path is None else Path(path).resolve()
        self._memory = None

    def _memory_db(self):
        if self._memory is None:
            self._memory = sqlite3.connect(":memory:")
            self._memory.execute("PRAGMA synchronous=FULL")
            for statement in self._SCHEMA:
                self._memory.execute(statement)
        return self._memory

    @contextmanager
    def _write(self):
        if self.path is None:
            db = self._memory_db()
            db.execute("BEGIN IMMEDIATE")
            try:
                yield db
            except BaseException:
                db.rollback()
                raise
            db.commit()
            return
        with closing(sqlite3.connect(self.path, timeout=10)) as db:
            db.execute("PRAGMA synchronous=FULL")
            try:
                db.execute("BEGIN IMMEDIATE")
                for statement in self._SCHEMA:
                    db.execute(statement)
                self._scope_commits_by_key(db)
                yield db
            except BaseException:
                db.rollback()
                raise
            db.commit()

    @staticmethod
    def _scope_commits_by_key(db) -> None:
        """Rebuild a ledger whose ``commits`` were unique by identity alone."""
        primary = {row[1] for row in db.execute("PRAGMA table_info(commits)") if row[5]}
        if primary == {"key", "identity"}:
            return
        db.execute("ALTER TABLE commits RENAME TO commits_unscoped")
        db.execute(CommitJournal._SCHEMA[1])
        db.execute("INSERT INTO commits(identity, key, revision, state, receipt)"
                   " SELECT identity, key, revision, state, receipt FROM commits_unscoped")
        db.execute("DROP TABLE commits_unscoped")

    def _read(self):
        """Return ``(connection, owned)``; ``(None, False)`` when no ledger exists."""
        if self.path is None:
            return self._memory_db(), False
        if not self.path.exists():
            return None, False
        return sqlite3.connect(self.path.as_uri() + "?mode=ro", uri=True,
                               timeout=10), True

    @staticmethod
    def _key_id(key: ResourceKey) -> str:
        return json.dumps(list(key.as_tuple()), separators=(",", ":"))

    def revision(self, key: ResourceKey) -> int:
        db, owned = self._read()
        if db is None:
            return 0
        try:
            row = db.execute("SELECT revision FROM keys WHERE key=?",
                             (self._key_id(key),)).fetchone()
        finally:
            if owned:
                db.close()
        return 0 if row is None else int(row[0])

    def commit(self, identity: str, key: ResourceKey | None = None) -> dict | None:
        """The record of ``identity`` on ``key`` (newest across keys when omitted)."""
        db, owned = self._read()
        if db is None:
            return None
        try:
            if key is None:
                row = db.execute("SELECT key, revision, state, receipt FROM commits"
                                 " WHERE identity=? ORDER BY rowid DESC",
                                 (identity,)).fetchone()
            else:
                row = db.execute("SELECT key, revision, state, receipt FROM commits"
                                 " WHERE key=? AND identity=?",
                                 (self._key_id(key), identity)).fetchone()
        finally:
            if owned:
                db.close()
        if row is None:
            return None
        return {"key": row[0], "revision": int(row[1]), "state": row[2],
                "receipt": json.loads(row[3]) if row[3] else None}

    def reserve(self, key: ResourceKey, identity: str, expected_revision: int,
                holder: str | None, generation: int | None):
        """Atomically claim the next revision for ``identity`` on ``key`` or refuse.

        A change identity is scoped to its key: the same intent on another
        workspace's key is a distinct commit, never a replay.

        Returns ``(status, payload)``: ``"reserved"`` with the new revision,
        ``"replayed"`` with the recorded receipt, ``"partial"`` with the
        crashed revision, or ``"stale"`` with the live revision.
        """
        key_id = self._key_id(key)
        with self._write() as db:
            prior = db.execute("SELECT revision, state, receipt FROM commits"
                               " WHERE key=? AND identity=?",
                               (key_id, identity)).fetchone()
            if prior is not None:
                if prior[1] == "applied":
                    return "replayed", (json.loads(prior[2]) if prior[2] else None)
                return "partial", int(prior[0])
            row = db.execute("SELECT revision FROM keys WHERE key=?", (key_id,)).fetchone()
            current = 0 if row is None else int(row[0])
            if current != expected_revision:
                return "stale", current
            if row is None:
                db.execute("INSERT INTO keys(key, revision, holder, generation)"
                           " VALUES (?, 1, ?, ?)", (key_id, holder, generation))
            else:
                db.execute("UPDATE keys SET revision=revision+1, holder=?, generation=?"
                           " WHERE key=?", (holder, generation, key_id))
            db.execute("INSERT INTO commits(identity, key, revision, state, receipt)"
                       " VALUES (?, ?, ?, 'pending', NULL)",
                       (identity, key_id, expected_revision + 1))
            return "reserved", expected_revision + 1

    def complete(self, key: ResourceKey, identity: str, receipt: dict) -> None:
        encoded = json.dumps(receipt, sort_keys=True, separators=(",", ":"))
        with self._write() as db:
            changed = db.execute("UPDATE commits SET state='applied', receipt=?"
                                 " WHERE key=? AND identity=? AND state='pending'",
                                 (encoded, self._key_id(key), identity)).rowcount
            if changed != 1:
                raise Refused("commit-state",
                              f"commit {identity} is not pending; inspect before retry")

    def record_partial(self, key: ResourceKey, identity: str, receipt: dict) -> None:
        """Persist what a failed commit did, leaving its ``pending`` fence up."""
        encoded = json.dumps(receipt, sort_keys=True, separators=(",", ":"))
        with self._write() as db:
            db.execute("UPDATE commits SET receipt=? WHERE key=? AND identity=?",
                       (encoded, self._key_id(key), identity))


# -- the commit and its receipt -----------------------------------------------


@dataclass(frozen=True)
class CommitResult:
    """The Commit contract's receipt: what one ``apply`` committed, once."""
    identity: str
    transition: str
    revision: int
    committed: tuple[str, ...] = ()
    posted: tuple[str, ...] = ()
    skipped: tuple[str, ...] = ()
    replayed: bool = False
    findings: tuple[Finding, ...] = ()
    errors: tuple[str, ...] = ()

    @property
    def ok(self) -> bool:
        return not (self.findings or self.errors)

    @property
    def status(self) -> str:
        if self.findings:
            return "refused"
        if self.errors:
            return "failed"
        if self.replayed:
            return "reconciled"
        return "committed" if (self.committed or self.posted) else "no-op"

    def to_dict(self) -> dict:
        out = {"identity": self.identity, "transition": self.transition,
               "revision": self.revision, "status": self.status,
               "committed": list(self.committed), "posted": list(self.posted),
               "skipped": list(self.skipped), "replayed": self.replayed,
               "errors": list(self.errors), "findings": []}
        for finding in self.findings:
            out["findings"].append({
                "kind": finding.kind, "code": finding.code,
                "message": finding.message, "source": finding.source})
        return out


def _authorization_finding(authority: Authority) -> Finding | None:
    """The permission decision: an expired/revoked/absent grant refuses."""
    if authority.permission == "granted":
        return None
    code = {"expired": "expired-grant", "revoked": "revoked-grant"}.get(
        authority.permission, "no-permission")
    return _gate(code, f"writer {authority.writer!r} may not commit {authority.key.name!r}: "
                       f"permission is {authority.permission}")


def _custody_finding(authority: Authority) -> Finding | None:
    """The custody identity: the named owner, home, holder and generation."""
    key = authority.key
    grant = authority.map.grant(key)
    if grant is None:
        home = authority.map.home_for(key)
        if home is not None and home != key.home:
            return _gate("custody-home",
                         f"{key.name!r} is owned in home {home!r}, not {key.home!r}")
        return _gate("unowned-resource",
                     f"no authority-map entry owns {key.name!r} in home {key.home!r}")
    if authority.writer != grant.owner:
        return _gate("wrong-holder",
                     f"writer {authority.writer!r} is not the owner {grant.owner!r} "
                     f"of {key.name!r}")
    if authority.holder is not None and authority.holder != grant.current_holder:
        return _gate("stale-holder",
                     f"custody holder {authority.holder!r} is not the current holder "
                     f"{grant.current_holder!r} of {key.name!r}")
    if authority.generation is not None and authority.generation != grant.generation:
        return _gate("stale-generation",
                     f"custody generation {authority.generation} is stale for {key.name!r} "
                     f"(current {grant.generation})")
    return None


def apply(change_set: ChangeSet, authority: Authority, expected_revision: int, *,
          journal: "CommitJournal | PathLike | None" = None) -> CommitResult:
    """Commit ``change_set`` once, under ``authority``, at ``expected_revision``.

    The three-argument signature is constitutional and unchanged; ``journal`` is
    a keyword-only deployment detail (the shared ledger) and never a second
    positional parameter. Every refusal is a typed :class:`CommitResult` naming
    its code — a stale patch, a replay, a competing writer, a foreign home, an
    unpermitted or stale holder and a lost acknowledgement are all refused
    before mutation or fail closed, never applied partially and silently.
    """
    if not isinstance(change_set, ChangeSet):
        raise ValueError("apply requires a ChangeSet")
    if not isinstance(authority, Authority):
        raise ValueError("apply requires an Authority")
    if type(expected_revision) is not int or expected_revision < 0:
        raise ValueError("expected_revision must be a nonnegative integer")
    if journal is None:
        journal = CommitJournal()
    elif isinstance(journal, (str, Path)):
        journal = CommitJournal(journal)
    elif not isinstance(journal, CommitJournal):
        raise ValueError("journal must be a CommitJournal, a path or None")

    identity = change_identity(change_set)
    transition = change_set.transition
    if change_set.errors:
        return CommitResult(identity, transition, expected_revision,
                            errors=tuple(change_set.errors),
                            findings=(_gate("unprepared-plan",
                                            "the plan could not inspect every effect; "
                                            "nothing was committed"),))

    # The four identities, kept apart: authorization, then custody.
    finding = _authorization_finding(authority) or _custody_finding(authority)
    if finding is not None:
        return CommitResult(identity, transition, expected_revision, findings=(finding,))

    status, payload = journal.reserve(authority.key, identity, expected_revision,
                                      authority.holder, authority.generation)
    if status == "replayed":
        stored = payload or {}
        return CommitResult(identity, transition,
                            int(stored.get("revision", expected_revision)),
                            committed=tuple(stored.get("committed", ())),
                            posted=tuple(stored.get("posted", ())),
                            skipped=tuple(stored.get("skipped", ())), replayed=True)
    if status == "partial":
        return CommitResult(identity, transition, int(payload),
                            findings=(_gate("lost-ack",
                                            "a prior commit of this change never "
                                            "acknowledged; inspect the resource before "
                                            "retry"),))
    if status == "stale":
        return CommitResult(identity, transition, int(payload),
                            findings=(_gate("stale-revision",
                                            f"resource is at revision {payload}, not the "
                                            f"planned {expected_revision}"),))

    revision = int(payload)
    pending = set(change_set.pending)
    committed: list[str] = []
    posted: list[str] = []
    errors: list[str] = []
    try:
        for effect in change_set.effects:
            if effect.name not in pending:
                continue
            try:
                item = effect.apply()
            except Exception as exc:
                errors.append(f"{effect.name}: application failed; inspect its target "
                              f"before retry (it may have changed): {exc}")
                break
            if item is None:
                continue
            (committed if effect.kind == "change" else posted).append(item)
    except BaseException:
        # An interrupt cannot be turned into a silent partial state: the ledger
        # keeps this identity's pending fence up so a retry refuses.
        journal.record_partial(authority.key, identity, {"revision": revision,
                                          "committed": committed, "posted": posted})
        raise

    if errors:
        journal.record_partial(authority.key, identity, {"revision": revision,
                                          "committed": committed, "posted": posted})
        return CommitResult(identity, transition, revision,
                            committed=tuple(committed), posted=tuple(posted),
                            skipped=change_set.satisfied, errors=tuple(errors))

    receipt = {"revision": revision, "committed": committed, "posted": posted,
               "skipped": list(change_set.satisfied)}
    journal.complete(authority.key, identity, receipt)
    return CommitResult(identity, transition, revision, committed=tuple(committed),
                        posted=tuple(posted), skipped=change_set.satisfied)


def describe(target: Union[PathLike, Workspace], *,
             validate_registrations: bool = True) -> Outcome:
    """Describe the resolved read model for ``target`` as an ``Outcome``.

    ``target`` is a workspace root or an already resolved ``Workspace``.
    """
    workspace = target
    if isinstance(target, (str, Path)):
        resolution = _resolve(target, validate_registrations=validate_registrations)
        if not resolution.ok:
            return resolution
        workspace = resolution.values["workspace"]
    views = _plan(workspace)
    if not views.ok:
        return views
    description = {
        "name": workspace.name,
        "root": str(workspace.root),
        "paths": {name: str(path) for name, path in workspace.paths.items()},
        "record_kinds": [kind.name for kind in workspace.record_kinds],
        "views": [view["name"] for view in views.values["views"]],
        "view_errors": list(views.values["errors"]),
    }
    return Outcome.resolved(description=description)
