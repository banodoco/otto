"""Deployment-owned sender settings. Never infer a journal from a checkout or board."""
from __future__ import annotations

from contextlib import closing, contextmanager
from contextvars import ContextVar
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import tempfile
import tomllib


# Context is per invocation. In particular a multi-role process never changes
# os.environ or a sibling role's selected sender.
_current = ContextVar("board_sender", default=None)
_LOGIN = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]*(?:\[bot\])?")


@contextmanager
def assignment(name, session, trusted=()):
    token = _current.set((name, session, trusted))
    try:
        yield
    finally:
        _current.reset(token)


def _path(name):
    if not isinstance(name, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]*", name):
        raise ValueError("Invalid board sender assignment")
    return Path.home() / ".config" / "otto" / "board-senders" / (name + ".toml")


def _safe(info):
    return info.st_uid in (0, os.geteuid()) and not info.st_mode & 0o022


def _profile(name, session, repo):
    file = _path(name)
    try:
        info = file.lstat()
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(info.st_mode) or not _safe(info) or info.st_mode & 0o077:
        raise ValueError("Board sender profile must be a private, owned regular file")
    for parent in (file.parent, file.parent.parent, file.parent.parent.parent):
        if not _safe(parent.lstat()) or parent.is_symlink():
            raise ValueError("Unsafe board sender directory")
    with file.open("rb") as stream:
        row = tomllib.load(stream)
    keys = {"version", "session", "repo", "poster", "store"}
    if (set(row) != keys or type(row["version"]) is not int or row["version"] != 1
            or not all(isinstance(row[k], str) and row[k] for k in keys - {"version"})):
        raise ValueError("Malformed board sender profile")
    if row["session"].startswith("i-"):
        actual = Path("/var/lib/cloud/data/instance-id").read_text().strip()
        if actual != row["session"]:
            raise ValueError("Board sender profile belongs to another host")
    elif not session:
        raise ValueError("Board sender requires the bound actor session")
    if ((session and row["session"] != session) or not repo
            or row["repo"].casefold() != repo.casefold()):
        raise ValueError("Board sender profile does not match the session and repository")
    return row


def verify_store(path):
    """Probe an existing journal without opening a new SQLite database."""
    if not path.is_file() or not os.access(path, os.R_OK | os.W_OK) or not os.access(
            path.parent, os.W_OK | os.X_OK):
        raise ValueError("Board send journal is missing or inaccessible")
    try:
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=1)) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            if db.execute("SELECT type FROM sqlite_master WHERE name='sends'").fetchone() != ("table",):
                raise ValueError("Board send journal has no sends table")
            db.execute("SELECT operation_id,binding,state,attempt_id,confirmation,evidence FROM sends LIMIT 0")
    except sqlite3.Error:
        raise ValueError("Cannot read the board send journal schema") from None


def resolve(repo=None, *, installing=None, initialize=False):
    """Resolve the same pair for preflight, apply, replay and readback."""
    name, session, trusted = _current.get() or (os.getenv("OTTO_LANE_ROLE"), None, ())
    raw = os.getenv("OTTO_BOARD_SEND_STORE")
    poster = os.getenv("OTTO_BOARD_POSTER")
    try:
        profile = _profile(name, session, repo) if name and repo else None
    except (OSError, UnicodeError, tomllib.TOMLDecodeError):
        raise ValueError("Cannot verify the host board sender profile") from None
    if initialize:
        if profile or raw is not None:
            raise ValueError("Existing board deployment. Check its journal before enrollment")
        raw = str(Path.home() / ".local" / "state" / "otto" / "board-send.sqlite3")
    if installing is not None:
        if raw is not None and raw != installing:
            raise ValueError("Board send journal conflicts with the deployment")
        raw = installing
    if profile:
        if ((raw is not None and raw != profile["store"]) or
                (poster is not None and poster.lower() != profile["poster"].lower())):
            raise ValueError("Board environment conflicts with the bound sender profile")
        raw, poster = profile["store"], profile["poster"]
    allowed = {login.lower() for login in trusted if isinstance(login, str)}
    if poster is None and len(allowed) == 1 and next(iter(allowed)).endswith("[bot]"):
        poster = next(iter(allowed))
    missing = []
    if not poster or not _LOGIN.fullmatch(poster):
        missing.append("OTTO_BOARD_POSTER (permitted GitHub login)")
    if not raw or not Path(raw).is_absolute():
        missing.append("OTTO_BOARD_SEND_STORE (absolute shared operation database)")
    if missing:
        raise ValueError("Configure " + " and ".join(missing) + " or provision the host board sender")
    if trusted and poster.lower() not in allowed:
        raise ValueError("Check OTTO_BOARD_POSTER against the exact review assignment before sending")
    try:
        path = Path(raw).resolve()
        if initialize:
            if path != Path(raw) or path.exists() or path.is_symlink():
                raise ValueError("Board store exists or is redirected. Verify it and use --install")
        elif not path.parent.is_dir() or path.is_dir():
            raise ValueError("shared board operation database parent is unavailable")
        if profile or installing is not None:
            verify_store(path)
    except (OSError, RuntimeError):
        raise ValueError("Cannot verify the board send journal location") from None
    return path, poster.lower()


def initialize_store(path, name):
    """First deployment only. Claim both fresh locations without replacing any state."""
    from ..send import SQLiteStore
    if _path(name).exists():
        raise ValueError("Sender already provisioned")
    path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    if path != path.resolve() or not _safe(path.parent.lstat()):
        raise ValueError("Unsafe board sender directory")
    try:
        # Use the normal store schema. Even concurrent initializers never open
        # a previous deployment's file as a fresh journal.
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        os.close(fd)
    except FileExistsError:
        raise ValueError("Board send journal already exists. Verify it and use --install") from None
    try:
        SQLiteStore(path).initialize()
    except sqlite3.Error:
        raise ValueError("Board send journal initialization failed. Inspect before retry") from None
    verify_store(path)


def provision(name, session, repo, path, poster):
    """Install a verified role binding once. No tokens, new journal or replacement."""
    file = _path(name)
    row = dict(version=1, session=session, repo=repo, store=str(path), poster=poster)
    file.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    for parent in (file.parent, file.parent.parent, file.parent.parent.parent):
        if not _safe(parent.lstat()) or parent.is_symlink():
            raise ValueError("Unsafe board sender directory")
    with tempfile.NamedTemporaryFile(dir=file.parent, mode="w") as tmp:
        tmp.write("".join(f"{key} = {json.dumps(value)}\n" for key, value in row.items()))
        tmp.flush()
        os.fsync(tmp.fileno())
        try:
            os.link(tmp.name, file)
        except FileExistsError:
            if _profile(name, session, repo) != row:
                raise ValueError("Existing board sender differs. Reconcile custody before rotation") from None
