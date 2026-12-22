"""P4: one durable runtime store behind a small fencing interface.

The controller's live runtime state -- a generation-fenced TTL lease per key,
exactly-once scheduled-occurrence claims, and a per-repository delivery inbox
whose ingestion cursor is kept apart from its delivery ACK -- lives behind the
single :class:`FenceStore` surface. :class:`SQLiteRuntimeStore` is its first
implementation: a WAL-mode SQLite database whose every accepted write runs
inside ``BEGIN IMMEDIATE``, so a crash or a lost write can neither lose an
accepted generation nor replay one.

**The fence.**  A key's *generation* is a monotonic counter the store alone
hands out.  Every accepted write advances it by exactly one, and a write that
names a generation the store has already passed is refused
(:class:`StoreConflict`) rather than applied.  A lease whose generation the
store has superseded can never be authorised to act
(:meth:`FenceStore.authorise`).  A restarted process, a stale replica and a
replayed delivery therefore cannot overwrite a successor.

**One store, not a second registry.**  This is the RS0-1-neutral seam the
deferred DynamoDB-backed store implements: no caller is rewired here, so a
workspace that selects nothing observes today's behaviour unchanged.  The
DynamoDB backend is a later card and is deliberately not built here.
"""
from __future__ import annotations
import sqlite3
from contextlib import closing, contextmanager
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Iterator, Mapping, Protocol, runtime_checkable

__all__ = [
    "DEFAULT_TTL_SECONDS",
    "FenceStore",
    "FencedLease",
    "LEASE_FIELDS",
    "SCHEMA",
    "SQLiteRuntimeStore",
    "StoreConflict",
    "StoreRefused",
]

#: The store's document schema, refused when it is anything else.
SCHEMA = 1

#: How long a lease is good for when the caller says nothing: long enough to
#: carry one controller pass, short enough that a machine which died is
#: replaced without an operator.
DEFAULT_TTL_SECONDS = 45 * 60.0

#: The complete field set of one fenced lease.  A record carrying any other
#: field is refused rather than read, so a lease can never quietly acquire a
#: host id or a process identity.
LEASE_FIELDS = ("key", "holder", "operation_id", "generation", "acquired_at",
                "ttl_seconds", "released_at", "predecessor")


class StoreRefused(RuntimeError):
    """A store operation the evidence does not authorise.  Nothing follows it."""


class StoreConflict(StoreRefused):
    """The fenced value moved under this writer.  The write is refused, never applied."""


def _text(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise StoreRefused(f"{name} must be nonempty text")
    return value.strip()


def _number(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise StoreRefused(f"{name} must be a number")
    return float(value)


def _count(value: Any, name: str, *, minimum: int = 1) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise StoreRefused(f"{name} must be an integer >= {minimum}")
    return value


# --- the generation-fenced TTL lease --------------------------------------


@dataclass(frozen=True)
class FencedLease:
    """One holder's claim on one key, fenced by generation and bounded by TTL.

    ``generation`` is the store's monotonic fence: every accepted write is the
    previous generation plus one, so a superseded holder can always be told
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
        """True when ``other`` is the same holder at the same generation."""
        return (other is not None
                and other.generation == self.generation
                and other.holder == self.holder
                and other.key == self.key)

    def to_dict(self) -> dict[str, Any]:
        return {name: getattr(self, name) for name in LEASE_FIELDS}

    @classmethod
    def from_dict(cls, data: Any) -> "FencedLease":
        if not isinstance(data, Mapping):
            raise StoreRefused("a lease record must be a mapping")
        extra = sorted(set(data) - set(LEASE_FIELDS))
        if extra:
            raise StoreRefused("a lease record carries fields this seam does not fence: "
                               + ", ".join(extra))
        missing = [name for name in LEASE_FIELDS if name not in data]
        if missing:
            raise StoreRefused("a lease record is missing " + ", ".join(missing))
        return cls(**{name: data[name] for name in LEASE_FIELDS})


# --- the store surface every backend implements ---------------------------


@runtime_checkable
class FenceStore(Protocol):
    """The one durable-state surface; no caller names the backend.

    A SQLite implementation ships here; the deferred DynamoDB store implements
    the same calls, so the controller depends on this Protocol and never on a
    database.
    """

    def read(self, key: str) -> FencedLease | None: ...

    def generation(self, key: str) -> int: ...

    def compare_and_swap(self, key: str, expected_generation: int,
                         lease: FencedLease) -> FencedLease: ...

    def authorise(self, lease: FencedLease, *, now: float) -> FencedLease: ...

    def acquire(self, key: str, holder: str, operation_id: str, *, now: float,
                ttl_seconds: float = DEFAULT_TTL_SECONDS) -> FencedLease: ...

    def renew(self, lease: FencedLease, *, now: float,
              ttl_seconds: float | None = None) -> FencedLease: ...

    def release(self, lease: FencedLease, *, now: float) -> FencedLease: ...

    def claim_occurrence(self, occurrence_id: str, holder: str, *, now: float) -> bool: ...

    def record_delivery(self, repo: str, issue: int, comment_id: int, *,
                        ingested_at: float) -> bool: ...

    def ack_delivery(self, repo: str, issue: int, comment_id: int, *, now: float) -> bool: ...

    def pending_deliveries(self, repo: str, issue: int) -> tuple[int, ...]: ...

    def put_cursor(self, repo: str, issue: int, position: int) -> int: ...

    def read_cursor(self, repo: str, issue: int) -> int: ...


# --- the SQLite implementation --------------------------------------------


_SCHEMA_SQL = (
    "CREATE TABLE IF NOT EXISTS fence ("
    " key TEXT PRIMARY KEY, generation INTEGER NOT NULL)",
    "CREATE TABLE IF NOT EXISTS lease ("
    " key TEXT PRIMARY KEY, holder TEXT NOT NULL, operation_id TEXT NOT NULL,"
    " generation INTEGER NOT NULL, acquired_at REAL NOT NULL, ttl_seconds REAL NOT NULL,"
    " released_at REAL, predecessor TEXT NOT NULL DEFAULT '')",
    "CREATE TABLE IF NOT EXISTS occurrence ("
    " occurrence_id TEXT PRIMARY KEY, holder TEXT NOT NULL, claimed_at REAL NOT NULL)",
    "CREATE TABLE IF NOT EXISTS delivery ("
    " repo TEXT NOT NULL, issue INTEGER NOT NULL, comment_id INTEGER NOT NULL,"
    " ingested_at REAL NOT NULL, acked_at REAL,"
    " PRIMARY KEY (repo, issue, comment_id))",
    "CREATE TABLE IF NOT EXISTS cursor ("
    " repo TEXT NOT NULL, issue INTEGER NOT NULL, position INTEGER NOT NULL,"
    " PRIMARY KEY (repo, issue))",
)

_LEASE_COLUMNS = ("holder", "operation_id", "generation", "acquired_at",
                  "ttl_seconds", "released_at", "predecessor")


class SQLiteRuntimeStore:
    """A durable runtime store in one WAL-mode SQLite database.

    Reads never create the database or its tables.  Every write runs inside
    ``BEGIN IMMEDIATE`` with ``synchronous=FULL``, so a committed write is
    durable and two writers are serialized rather than interleaved.

    """

    def __init__(self, path: str | Path) -> None:
        # Absolute so a read-only connection can name the database as a URI.
        self.path = Path(path).resolve()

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
    def _read(self) -> Iterator[sqlite3.Connection | None]:
        if not self.path.exists():
            yield None
            return
        with closing(sqlite3.connect(f"file:{self.path}?mode=ro", uri=True, timeout=10.0)) as db:
            if not self._table_exists(db, "lease"):
                yield None
                return
            yield db

    @staticmethod
    def _table_exists(db: sqlite3.Connection, name: str) -> bool:
        row = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
                         (name,)).fetchone()
        return row is not None

    @staticmethod
    def _row_to_lease(key: str, row: Any) -> FencedLease:
        return FencedLease(key=key, **dict(zip(_LEASE_COLUMNS, row)))

    def _current(self, db: sqlite3.Connection, key: str) -> FencedLease | None:
        row = db.execute(
            "SELECT holder, operation_id, generation, acquired_at, ttl_seconds,"
            " released_at, predecessor FROM lease WHERE key=?", (key,)).fetchone()
        return None if row is None else self._row_to_lease(key, row)

    def _store(self, db: sqlite3.Connection, lease: FencedLease) -> FencedLease:
        db.execute(
            "INSERT INTO lease (key, holder, operation_id, generation, acquired_at,"
            " ttl_seconds, released_at, predecessor) VALUES (?,?,?,?,?,?,?,?)"
            " ON CONFLICT(key) DO UPDATE SET holder=excluded.holder,"
            " operation_id=excluded.operation_id, generation=excluded.generation,"
            " acquired_at=excluded.acquired_at, ttl_seconds=excluded.ttl_seconds,"
            " released_at=excluded.released_at, predecessor=excluded.predecessor",
            (lease.key, lease.holder, lease.operation_id, lease.generation,
             lease.acquired_at, lease.ttl_seconds, lease.released_at, lease.predecessor))
        db.execute("INSERT INTO fence (key, generation) VALUES (?, ?)"
                   " ON CONFLICT(key) DO UPDATE SET generation=excluded.generation",
                   (lease.key, lease.generation))
        return lease

    # -- fences and leases ------------------------------------------------
    def read(self, key: str) -> FencedLease | None:
        _text(key, "key")
        with self._read() as db:
            return None if db is None else self._current(db, key)

    def generation(self, key: str) -> int:
        _text(key, "key")
        with self._read() as db:
            if db is None:
                return 0
            row = db.execute("SELECT generation FROM fence WHERE key=?", (key,)).fetchone()
            return 0 if row is None else row[0]

    def compare_and_swap(self, key: str, expected_generation: int,
                         lease: FencedLease) -> FencedLease:
        """Write ``lease`` iff the store's generation is ``expected_generation``.

        The write advances the fence by exactly one, so ``lease.generation``
        must be ``expected_generation + 1``.  A mismatch refuses
        (:class:`StoreConflict`) rather than overwriting a newer generation.
        """
        _text(key, "key")
        expected = _count(expected_generation, "expected_generation", minimum=0)
        if lease.key != key:
            raise StoreRefused(f"a lease for {lease.key!r} is not a lease for {key!r}")
        if lease.generation != expected + 1:
            raise StoreRefused(
                f"a compare-and-swap at generation {expected} writes generation "
                f"{expected + 1}, not {lease.generation}")
        with self._write() as db:
            current = self._current(db, key)
            held = 0 if current is None else current.generation
            if held != expected:
                raise StoreConflict(
                    f"the store holds generation {held} for {key!r}, not {expected}; "
                    "a compare-and-swap never overwrites a newer generation")
            return self._store(db, lease)

    def authorise(self, lease: FencedLease, *, now: float) -> FencedLease:
        """Return the store's current lease, or refuse a stale or expired one."""
        now = _number(now, "now")
        current = self.read(lease.key)
        if not lease.is_current(current):
            held = ("nothing" if current is None
                    else f"generation {current.generation} held by {current.holder!r}")
            raise StoreRefused(
                f"lease generation {lease.generation} for {lease.holder!r} was superseded "
                f"by {held}; a superseded holder never acts")
        if not current.live(now):
            raise StoreRefused(
                f"lease generation {current.generation} ended at {current.expires_at:.0f} "
                f"(now {now:.0f}); an expired holder never acts")
        return current

    def acquire(self, key: str, holder: str, operation_id: str, *, now: float,
                ttl_seconds: float = DEFAULT_TTL_SECONDS) -> FencedLease:
        """Join the key's lease, or refuse with the reason.

        A live holder is never displaced; a lapsed one is taken over at the
        next generation, which fences the superseded holder out.
        """
        _text(key, "key")
        holder = _text(holder, "holder")
        operation_id = _text(operation_id, "operation_id")
        now = _number(now, "now")
        ttl_seconds = _number(ttl_seconds, "ttl_seconds")
        if ttl_seconds <= 0:
            raise StoreRefused("a lease needs a positive TTL")
        with self._write() as db:
            current = self._current(db, key)
            if current is None:
                return self._store(db, FencedLease(
                    key=key, holder=holder, operation_id=operation_id, generation=1,
                    acquired_at=now, ttl_seconds=ttl_seconds))
            if current.holder == holder:
                if current.operation_id != operation_id:
                    raise StoreRefused(
                        f"holder {holder!r} already owns operation {current.operation_id!r} "
                        f"on {key!r}; it is not {operation_id!r}")
                return self._store(db, replace(
                    current, operation_id=operation_id, generation=current.generation + 1,
                    acquired_at=now, ttl_seconds=ttl_seconds, released_at=None))
            if current.live(now):
                raise StoreRefused(
                    f"key {key!r} is held by {current.holder!r} until "
                    f"{current.expires_at:.0f} (generation {current.generation}); a live holder "
                    "is never displaced")
            return self._store(db, FencedLease(
                key=key, holder=holder, operation_id=operation_id,
                generation=current.generation + 1, acquired_at=now,
                ttl_seconds=ttl_seconds, predecessor=current.holder))

    def renew(self, lease: FencedLease, *, now: float,
              ttl_seconds: float | None = None) -> FencedLease:
        """Extend one live lease at the next generation, refusing a stale holder."""
        now = _number(now, "now")
        with self._write() as db:
            current = self._current(db, lease.key)
            self._require_current(lease, current)
            if not current.live(now):
                raise StoreRefused(
                    f"lease generation {current.generation} ended at {current.expires_at:.0f}; "
                    "re-join rather than renew")
            ttl = current.ttl_seconds if ttl_seconds is None else _number(ttl_seconds, "ttl_seconds")
            if ttl <= 0:
                raise StoreRefused("a lease needs a positive TTL")
            return self._store(db, replace(
                current, generation=current.generation + 1, acquired_at=now,
                ttl_seconds=ttl, released_at=None))

    def release(self, lease: FencedLease, *, now: float) -> FencedLease:
        """Give up one held lease at the next generation, refusing a stale holder."""
        now = _number(now, "now")
        with self._write() as db:
            current = self._current(db, lease.key)
            self._require_current(lease, current)
            return self._store(db, replace(
                current, generation=current.generation + 1, released_at=now))

    @staticmethod
    def _require_current(lease: FencedLease, current: FencedLease | None) -> None:
        if not lease.is_current(current):
            held = ("nothing" if current is None
                    else f"generation {current.generation} held by {current.holder!r}")
            raise StoreRefused(
                f"lease generation {lease.generation} for {lease.holder!r} was superseded "
                f"by {held}; a superseded holder never acts")

    # -- exactly-once occurrence claims (CT-1 store) ----------------------
    def claim_occurrence(self, occurrence_id: str, holder: str, *, now: float) -> bool:
        """Claim one scheduled occurrence exactly once.

        Returns ``True`` only for the first claim of this occurrence id; a
        second claim from any holder is a lock skip and returns ``False``.
        """
        occurrence_id = _text(occurrence_id, "occurrence_id")
        holder = _text(holder, "holder")
        now = _number(now, "now")
        with self._write() as db:
            row = db.execute("SELECT holder, claimed_at FROM occurrence WHERE occurrence_id=?",
                             (occurrence_id,)).fetchone()
            if row is not None:
                return False
            db.execute("INSERT INTO occurrence (occurrence_id, holder, claimed_at) VALUES (?,?,?)",
                       (occurrence_id, holder, now))
            return True

    # -- the durable delivery inbox (CT-3 inbox) --------------------------
    def record_delivery(self, repo: str, issue: int, comment_id: int, *,
                        ingested_at: float) -> bool:
        """Record one ingested comment; ``True`` only when it is newly seen.

        The delivery is admitted un-acked: the ingestion cursor and the
        delivery ACK are separate so a re-read never re-delivers.
        """
        repo = _text(repo, "repo")
        issue = _count(issue, "issue")
        comment_id = _count(comment_id, "comment_id")
        ingested_at = _number(ingested_at, "ingested_at")
        with self._write() as db:
            row = db.execute("SELECT 1 FROM delivery WHERE repo=? AND issue=? AND comment_id=?",
                             (repo, issue, comment_id)).fetchone()
            if row is not None:
                return False
            db.execute("INSERT INTO delivery (repo, issue, comment_id, ingested_at, acked_at)"
                       " VALUES (?,?,?,?,NULL)", (repo, issue, comment_id, ingested_at))
            return True

    def ack_delivery(self, repo: str, issue: int, comment_id: int, *, now: float) -> bool:
        """Acknowledge one recorded delivery; ``False`` when it was never recorded."""
        repo = _text(repo, "repo")
        issue = _count(issue, "issue")
        comment_id = _count(comment_id, "comment_id")
        now = _number(now, "now")
        with self._write() as db:
            row = db.execute("SELECT 1 FROM delivery WHERE repo=? AND issue=? AND comment_id=?",
                             (repo, issue, comment_id)).fetchone()
            if row is None:
                return False
            db.execute("UPDATE delivery SET acked_at=? WHERE repo=? AND issue=? AND comment_id=?",
                       (now, repo, issue, comment_id))
            return True

    def pending_deliveries(self, repo: str, issue: int) -> tuple[int, ...]:
        """The recorded-but-unacked comment ids for one board, ascending."""
        repo = _text(repo, "repo")
        issue = _count(issue, "issue")
        with self._read() as db:
            if db is None or not self._table_exists(db, "delivery"):
                return ()
            rows = db.execute(
                "SELECT comment_id FROM delivery WHERE repo=? AND issue=? AND acked_at IS NULL"
                " ORDER BY comment_id", (repo, issue)).fetchall()
            return tuple(row[0] for row in rows)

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

    def read_cursor(self, repo: str, issue: int) -> int:
        repo = _text(repo, "repo")
        issue = _count(issue, "issue")
        with self._read() as db:
            if db is None or not self._table_exists(db, "cursor"):
                return 0
            row = db.execute("SELECT position FROM cursor WHERE repo=? AND issue=?",
                             (repo, issue)).fetchone()
            return 0 if row is None else row[0]
