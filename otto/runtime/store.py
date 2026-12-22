"""P4: a disposable local cache of GitHub/Git-authoritative runtime state.

GitHub and Git are the **sole source of truth** for the controller's live runtime
state -- task leases, inbox asks and the resolutions that close them.  Nothing in
this module is authoritative: what lives here is a *disposable* SQLite cache that
holds only what may be thrown away and rebuilt without changing a decision:

* the **disposable dedupe seen-set** -- a comment the controller has already
  ingested is not ingested twice;
* the **ETag / ingestion cursors**, one per board; and
* the **local wake-occurrence claims**, so one scheduled occurrence fires once,

plus a **cacheable projection** of the GitHub/Git-authoritative leases, asks and
resolutions, so a controller pass reads them quickly instead of re-deriving them
from GitHub on every call.

**Disposable, not authoritative.**  Delete the database -- including its ``-wal``
and ``-shm`` files -- mid-run and the next :meth:`SQLiteRuntimeCache.rebuild`
re-reads GitHub/Git **once** and re-materialises the projection: nothing is lost
except the speed the cache bought (at most one re-read; zero lost asks,
resolutions or leases).  No accepted transition is ever taken on this cache
alone.  The cache exposes no local-only inbox ACK: a resolution is a resolution
only because GitHub/Git records one, and :meth:`SQLiteRuntimeCache.is_resolved`
reads the projection rather than a local flag.

**One cache, not a second registry.**  This is the RS0-1-neutral seam: the
deferred DynamoDB *cache* and the relay's intake implement the same
:class:`RuntimeAuthority` read, so no caller is rewired here and a workspace that
selects nothing observes today's behaviour unchanged.
"""
from __future__ import annotations

import hashlib
import json
import math
import sqlite3
from contextlib import closing, contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator, Mapping, Protocol, runtime_checkable

__all__ = [
    "ASK_FIELDS",
    "AuthoritySnapshot",
    "DEFAULT_TTL_SECONDS",
    "FencedLease",
    "LEASE_FIELDS",
    "RESOLUTION_FIELDS",
    "RuntimeAuthority",
    "SCHEMA",
    "SQLiteRuntimeCache",
    "StoreConflict",
    "StoreRefused",
]

#: The cache's document schema, refused when it is anything else.  Bumped from
#: the durable-store draft (1): the projection is a cache of GitHub/Git, and a
#: stale cache is rebuilt rather than migrated.
SCHEMA = 2

#: How long a lease is good for when the record says nothing: long enough to
#: carry one controller pass, short enough that a machine which died is
#: replaced without an operator.
DEFAULT_TTL_SECONDS = 45 * 60.0

#: The complete field set of one Git-visible lease record.  A record carrying any
#: other field is refused rather than read, so a projected lease can never
#: quietly acquire a host id or a process identity.
LEASE_FIELDS = ("key", "holder", "operation_id", "generation", "acquired_at",
                "ttl_seconds", "released_at", "predecessor")

#: The complete field set of one Git-visible inbox ask and its resolution.
ASK_FIELDS = ("repo", "issue", "comment_id", "asked_at")
RESOLUTION_FIELDS = ("repo", "issue", "comment_id", "resolved_at")


class StoreRefused(RuntimeError):
    """A cache operation the evidence does not authorise.  Nothing follows it."""


class StoreConflict(StoreRefused):
    """GitHub/Git moved the value under this reader.  The read is refused, never guessed."""


def _text(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise StoreRefused(f"{name} must be nonempty text")
    return value.strip()


def _number(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise StoreRefused(f"{name} must be a number")
    number = float(value)
    # ``NaN`` and ``±inf`` must never reach a TTL comparison: ``NaN <= 0`` is
    # ``False``, so a NaN TTL slides past the positivity guard, and ``inf``
    # satisfies any expiry -- either would silently corrupt the lease boundary.
    if not math.isfinite(number):
        raise StoreRefused(f"{name} must be a finite number")
    return number


def _count(value: Any, name: str, *, minimum: int = 1) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise StoreRefused(f"{name} must be an integer >= {minimum}")
    return value


def _record(data: Any, fields: tuple[str, ...], kind: str) -> Mapping[str, Any]:
    """Return ``data`` as a fenced record of the given shape, or refuse it."""
    if not isinstance(data, Mapping):
        raise StoreRefused(f"a {kind} record must be a mapping")
    extra = sorted(set(data) - set(fields))
    if extra:
        raise StoreRefused(f"a {kind} record carries fields this seam does not fence: "
                           + ", ".join(extra))
    missing = [name for name in fields if name not in data]
    if missing:
        raise StoreRefused(f"a {kind} record is missing " + ", ".join(missing))
    return data


# --- one projected lease --------------------------------------------------


@dataclass(frozen=True)
class FencedLease:
    """One Git-visible lease on one key, materialised into the cache.

    ``generation`` is the fence GitHub/Git hands out: a later record for the same
    key carries the next generation, so a superseded holder can always be told
    apart from its successor.  ``predecessor`` names the holder this lease
    displaced, and is empty for a first claim.
    """

    key: str
    holder: str
    operation_id: str
    generation: int
    acquired_at: float
    ttl_seconds: float = DEFAULT_TTL_SECONDS
    released_at: float | None = None
    predecessor: str = ""

    def __post_init__(self) -> None:
        _text(self.key, "key")
        _text(self.holder, "holder")
        _text(self.operation_id, "operation_id")
        _count(self.generation, "generation")
        _number(self.acquired_at, "acquired_at")
        if _number(self.ttl_seconds, "ttl_seconds") <= 0:
            raise StoreRefused("a lease needs a positive TTL")
        if self.released_at is not None:
            _number(self.released_at, "released_at")

    @property
    def expires_at(self) -> float:
        return self.acquired_at + self.ttl_seconds

    def live(self, now: float) -> bool:
        """True while the lease is unreleased and its TTL has not lapsed."""
        return self.released_at is None and now < self.expires_at

    def is_current(self, other: "FencedLease | None") -> bool:
        """True when ``other`` is the same holder at the same generation and key."""
        return (other is not None
                and other.generation == self.generation
                and other.holder == self.holder
                and other.key == self.key)

    def to_dict(self) -> dict[str, Any]:
        return {name: getattr(self, name) for name in LEASE_FIELDS}

    @classmethod
    def from_dict(cls, data: Any) -> "FencedLease":
        return cls(**_record(data, LEASE_FIELDS, "lease"))


# --- the GitHub/Git seam --------------------------------------------------


@dataclass(frozen=True)
class AuthoritySnapshot:
    """One atomic read of GitHub/Git: the authoritative runtime records.

    ``leases`` is the append-only lease log (one mapping per transition);
    ``asks`` and ``resolutions`` are the inbox records.  ``digest`` is the read's
    ETag when the authority supplies one, so a stale cache can be told apart from
    a current one without re-reading the record bodies.
    """

    leases: tuple[Mapping[str, Any], ...] = ()
    asks: tuple[Mapping[str, Any], ...] = ()
    resolutions: tuple[Mapping[str, Any], ...] = ()
    digest: str = ""

    def etag(self) -> str:
        """The authority's own ETag when it names one, else a content hash of this read."""
        if self.digest:
            return self.digest
        blob = json.dumps({"leases": list(self.leases), "asks": list(self.asks),
                           "resolutions": list(self.resolutions)}, sort_keys=True, default=repr)
        return hashlib.sha256(blob.encode()).hexdigest()[:16]


@runtime_checkable
class RuntimeAuthority(Protocol):
    """GitHub/Git -- the sole source of truth.  The cache reads one snapshot."""

    def snapshot(self) -> AuthoritySnapshot: ...


# --- the disposable cache -------------------------------------------------


_SCHEMA_SQL = (
    # The projection of GitHub/Git: derived, so safe to wipe and rebuild.
    "CREATE TABLE IF NOT EXISTS lease ("
    " key TEXT PRIMARY KEY, holder TEXT NOT NULL, operation_id TEXT NOT NULL,"
    " generation INTEGER NOT NULL, acquired_at REAL NOT NULL, ttl_seconds REAL NOT NULL,"
    " released_at REAL, predecessor TEXT NOT NULL DEFAULT '')",
    "CREATE TABLE IF NOT EXISTS ask ("
    " repo TEXT NOT NULL, issue INTEGER NOT NULL, comment_id INTEGER NOT NULL,"
    " asked_at REAL NOT NULL, PRIMARY KEY (repo, issue, comment_id))",
    "CREATE TABLE IF NOT EXISTS resolution ("
    " repo TEXT NOT NULL, issue INTEGER NOT NULL, comment_id INTEGER NOT NULL,"
    " resolved_at REAL NOT NULL, PRIMARY KEY (repo, issue, comment_id))",
    # Local-disposable state: never derived from GitHub, simply lost with the file.
    "CREATE TABLE IF NOT EXISTS seen ("
    " repo TEXT NOT NULL, issue INTEGER NOT NULL, comment_id INTEGER NOT NULL,"
    " ingested_at REAL NOT NULL, PRIMARY KEY (repo, issue, comment_id))",
    "CREATE TABLE IF NOT EXISTS cursor ("
    " repo TEXT NOT NULL, issue INTEGER NOT NULL, position INTEGER NOT NULL,"
    " PRIMARY KEY (repo, issue))",
    "CREATE TABLE IF NOT EXISTS occurrence ("
    " occurrence_id TEXT PRIMARY KEY, holder TEXT NOT NULL, claimed_at REAL NOT NULL)",
    "CREATE TABLE IF NOT EXISTS cache_meta (k TEXT PRIMARY KEY, v TEXT NOT NULL)",
)

#: The tables rebuilt from GitHub/Git.  ``seen``, ``cursor``, ``occurrence`` and
#: ``cache_meta`` are deliberately not here: GitHub does not carry them.
PROJECTION_TABLES = ("lease", "ask", "resolution")

_LEASE_COLUMNS = ("holder", "operation_id", "generation", "acquired_at",
                  "ttl_seconds", "released_at", "predecessor")


class SQLiteRuntimeCache:
    """A disposable SQLite cache over one :class:`RuntimeAuthority`.

    Reads never create the database or its tables.  Every write runs inside
    ``BEGIN IMMEDIATE`` with ``synchronous=FULL``, so a committed write is
    durable and two writers are serialized rather than interleaved.
    """

    def __init__(self, path: str | Path, authority: RuntimeAuthority) -> None:
        # Absolute so a read-only connection can name the database as a URI.
        self.path = Path(path).resolve()
        self.authority = authority

    # -- connections ------------------------------------------------------
    @contextmanager
    def _write(self) -> Iterator[sqlite3.Connection]:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path, timeout=10.0, isolation_level=None)) as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("PRAGMA synchronous=FULL")
            db.execute("BEGIN IMMEDIATE")
            try:
                for statement in _SCHEMA_SQL:
                    db.execute(statement)
                yield db
            except BaseException:
                db.execute("ROLLBACK")
                raise
            db.execute("COMMIT")

    @contextmanager
    def _read(self, table: str) -> Iterator[sqlite3.Connection | None]:
        if not self.path.exists():
            yield None
            return
        with closing(sqlite3.connect(f"file:{self.path}?mode=ro", uri=True, timeout=10.0)) as db:
            if not self._table_exists(db, table):
                yield None
                return
            yield db

    @staticmethod
    def _table_exists(db: sqlite3.Connection, name: str) -> bool:
        row = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
                         (name,)).fetchone()
        return row is not None

    # -- the rebuild-from-GitHub/Git seam ---------------------------------
    def rebuild(self) -> int:
        """Re-read GitHub/Git **once** and re-materialise the projection.

        This is the whole seam: the projection tables are thrown away and written
        again from one snapshot, so a cache that was deleted -- file, ``-wal``
        and ``-shm`` alike -- comes back with every lease, ask and resolution it
        is entitled to.  Returns the number of authority reads (always ``1``).
        The local-disposable tables are not touched, because GitHub does not
        carry them.
        """
        snapshot = self.authority.snapshot()
        self._materialise(snapshot)
        return 1

    def _materialise(self, snapshot: AuthoritySnapshot) -> None:
        leases: dict[str, FencedLease] = {}
        for raw in snapshot.leases:
            lease = FencedLease.from_dict(raw)
            prior = leases.get(lease.key)
            if prior is None or lease.generation >= prior.generation:
                leases[lease.key] = lease
        asks = [_record(raw, ASK_FIELDS, "ask") for raw in snapshot.asks]
        resolutions = [_record(raw, RESOLUTION_FIELDS, "resolution") for raw in snapshot.resolutions]
        with self._write() as db:
            for table in PROJECTION_TABLES:
                db.execute(f"DELETE FROM {table}")
            for lease in leases.values():
                db.execute(
                    "INSERT INTO lease (key, holder, operation_id, generation, acquired_at,"
                    " ttl_seconds, released_at, predecessor) VALUES (?,?,?,?,?,?,?,?)",
                    (lease.key, lease.holder, lease.operation_id, lease.generation,
                     lease.acquired_at, lease.ttl_seconds, lease.released_at, lease.predecessor))
            for ask in asks:
                db.execute("INSERT INTO ask (repo, issue, comment_id, asked_at) VALUES (?,?,?,?)",
                           (_text(ask["repo"], "repo"), _count(ask["issue"], "issue"),
                            _count(ask["comment_id"], "comment_id"),
                            _number(ask["asked_at"], "asked_at")))
            for resolution in resolutions:
                db.execute("INSERT INTO resolution (repo, issue, comment_id, resolved_at)"
                           " VALUES (?,?,?,?)",
                           (_text(resolution["repo"], "repo"), _count(resolution["issue"], "issue"),
                            _count(resolution["comment_id"], "comment_id"),
                            _number(resolution["resolved_at"], "resolved_at")))
            self._meta(db, "schema", str(SCHEMA))
            self._meta(db, "digest", snapshot.etag())

    @staticmethod
    def _meta(db: sqlite3.Connection, key: str, value: str) -> None:
        db.execute("INSERT INTO cache_meta (k, v) VALUES (?, ?)"
                   " ON CONFLICT(k) DO UPDATE SET v=excluded.v", (key, value))

    # -- the projection reads ---------------------------------------------
    def read(self, key: str) -> FencedLease | None:
        """The projected lease for ``key``, or ``None`` when GitHub records none."""
        _text(key, "key")
        with self._read("lease") as db:
            if db is None:
                return None
            row = db.execute(
                "SELECT holder, operation_id, generation, acquired_at, ttl_seconds,"
                " released_at, predecessor FROM lease WHERE key=?", (key,)).fetchone()
            return None if row is None else FencedLease(key=key, **dict(zip(_LEASE_COLUMNS, row)))

    def generation(self, key: str) -> int:
        lease = self.read(key)
        return 0 if lease is None else lease.generation

    def authorise(self, lease: FencedLease, *, now: float) -> FencedLease:
        """Return the projected lease, or refuse a superseded or expired one."""
        now = _number(now, "now")
        current = self.read(lease.key)
        if not lease.is_current(current):
            held = ("nothing" if current is None
                    else f"generation {current.generation} held by {current.holder!r}")
            raise StoreConflict(
                f"lease generation {lease.generation} for {lease.holder!r} was superseded "
                f"by {held}; a superseded holder never acts")
        if not current.live(now):
            raise StoreRefused(
                f"lease generation {current.generation} ended at {current.expires_at:.0f} "
                f"(now {now:.0f}); an expired holder never acts")
        return current

    def pending_asks(self, repo: str, issue: int) -> tuple[int, ...]:
        """The GitHub/Git-recorded asks on one board that no resolution closes, ascending."""
        repo = _text(repo, "repo")
        issue = _count(issue, "issue")
        with self._read("ask") as db:
            if db is None:
                return ()
            rows = db.execute(
                "SELECT a.comment_id FROM ask a LEFT JOIN resolution r"
                " ON r.repo=a.repo AND r.issue=a.issue AND r.comment_id=a.comment_id"
                " WHERE a.repo=? AND a.issue=? AND r.comment_id IS NULL"
                " ORDER BY a.comment_id", (repo, issue)).fetchall()
            return tuple(row[0] for row in rows)

    def is_resolved(self, repo: str, issue: int, comment_id: int) -> bool:
        """True only when GitHub/Git records a resolution; the cache never resolves locally."""
        repo = _text(repo, "repo")
        issue = _count(issue, "issue")
        comment_id = _count(comment_id, "comment_id")
        with self._read("resolution") as db:
            if db is None:
                return False
            return db.execute("SELECT 1 FROM resolution WHERE repo=? AND issue=? AND comment_id=?",
                              (repo, issue, comment_id)).fetchone() is not None

    def digest(self) -> str:
        """The projection's ETag, or ``''`` when the cache was never rebuilt."""
        with self._read("cache_meta") as db:
            if db is None:
                return ""
            row = db.execute("SELECT v FROM cache_meta WHERE k='digest'").fetchone()
            return "" if row is None else row[0]

    # -- local-disposable state (never derived from GitHub) ---------------
    def claim_occurrence(self, occurrence_id: str, holder: str, *, now: float) -> bool:
        """Claim one scheduled occurrence exactly once.

        Returns ``True`` only for the first claim of this occurrence id; a second
        claim from any holder is a lock skip.  The claim is local: losing the
        cache re-fires nothing GitHub has already recorded, at worst one re-read.
        """
        occurrence_id = _text(occurrence_id, "occurrence_id")
        holder = _text(holder, "holder")
        now = _number(now, "now")
        with self._write() as db:
            if db.execute("SELECT 1 FROM occurrence WHERE occurrence_id=?",
                          (occurrence_id,)).fetchone() is not None:
                return False
            db.execute("INSERT INTO occurrence (occurrence_id, holder, claimed_at) VALUES (?,?,?)",
                       (occurrence_id, holder, now))
            return True

    def record_delivery(self, repo: str, issue: int, comment_id: int, *, ingested_at: float) -> bool:
        """Record one ingested comment in the disposable seen-set; ``True`` only when new."""
        repo = _text(repo, "repo")
        issue = _count(issue, "issue")
        comment_id = _count(comment_id, "comment_id")
        ingested_at = _number(ingested_at, "ingested_at")
        with self._write() as db:
            if db.execute("SELECT 1 FROM seen WHERE repo=? AND issue=? AND comment_id=?",
                          (repo, issue, comment_id)).fetchone() is not None:
                return False
            db.execute("INSERT INTO seen (repo, issue, comment_id, ingested_at) VALUES (?,?,?,?)",
                       (repo, issue, comment_id, ingested_at))
            return True

    def read_cursor(self, repo: str, issue: int) -> int:
        repo = _text(repo, "repo")
        issue = _count(issue, "issue")
        with self._read("cursor") as db:
            if db is None:
                return 0
            row = db.execute("SELECT position FROM cursor WHERE repo=? AND issue=?",
                             (repo, issue)).fetchone()
            return 0 if row is None else row[0]

    def put_cursor(self, repo: str, issue: int, position: int) -> int:
        """Advance one board's ingestion cursor; never moves it backwards."""
        repo = _text(repo, "repo")
        issue = _count(issue, "issue")
        position = _count(position, "position", minimum=0)
        with self._write() as db:
            row = db.execute("SELECT position FROM cursor WHERE repo=? AND issue=?",
                             (repo, issue)).fetchone()
            current = 0 if row is None else row[0]
            if position < current:
                raise StoreRefused(
                    f"the ingestion cursor for {repo}#{issue} is {current}; "
                    f"it never moves back to {position}")
            db.execute("INSERT INTO cursor (repo, issue, position) VALUES (?,?,?)"
                       " ON CONFLICT(repo, issue) DO UPDATE SET position=excluded.position",
                       (repo, issue, position))
            return position
