"""Read the latest locally committed observation at the Pulse cutoff.

No initialization, clock tick, network, checkout or dispatcher action on read.
This directory is operator state. No workspace document grants authority.
"""
from __future__ import annotations

from dataclasses import asdict
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3
import stat

from .core.tool_readiness import ToolReadiness
from .pulse_expected import DispatchEvidence, ExpectedDispatch, ExpectedDispatchSnapshot, HostObservation

DIRECTORY = "OTTO_PULSE_EXPECTED_DIR"
MAX_BYTES = 8 * 1024 * 1024


def timestamp(value):
    result = datetime.fromisoformat(value)
    if result.utcoffset() is None:
        raise ValueError("observation needs an absolute time")
    return result.astimezone(timezone.utc)


def safe_json(path, limit=MAX_BYTES):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o022 or info.st_uid not in (0, os.getuid()):
        raise ValueError("unsafe dispatch source")
    with path.open("rb") as stream:
        raw = stream.read(limit + 1)
    if len(raw) > limit:
        raise ValueError("dispatch source exceeds read limit")
    return json.loads(raw)


def source(root):
    root = Path(root).resolve()
    directory = Path(os.environ[DIRECTORY])
    info = directory.lstat()
    if (not directory.is_absolute() or not stat.S_ISDIR(info.st_mode)
            or info.st_uid != os.getuid() or info.st_mode & 0o077
            or directory.resolve().is_relative_to(root)):
        raise ValueError("use a private operator directory outside the workspace")
    config = safe_json(directory / "source.json", 16384)
    if Path(config["workspace"]) != root or not config["verifier"].strip():
        raise ValueError("dispatch source is not bound to this workspace")
    proof = Path(config["execution"])
    if not proof.is_absolute() or proof.resolve().is_relative_to(root):
        raise ValueError("expected an independent execution source outside the workspace")
    database = directory / "observations.sqlite"
    if database.is_symlink():
        raise ValueError("invalid dispatch database")
    return database, config["verifier"], proof


def encode(snapshot):
    payload = asdict(snapshot)
    payload.pop("trusted_verifiers")
    raw = json.dumps(payload, default=datetime.isoformat, separators=(",", ":"), sort_keys=True).encode()
    if len(raw) > MAX_BYTES:
        raise ValueError("dispatch inventory exceeds read limit")
    return raw


def _expectation(row):
    for key in ("issued_at", "due_at", "missed_at", "hold_until"):
        if row.get(key) is not None:
            row[key] = timestamp(row[key])
    return ExpectedDispatch(**{**row, "refs": tuple(row["refs"])})


def host(data):
    """The host observation a stored snapshot carries, or ``None``.

    A snapshot written before tool readiness existed has no such key, and reads
    as an unknown readiness rather than a ready one.
    """
    observation = data.get("host")
    if observation is None:
        return None
    reported = observation.get("tool_readiness")
    return HostObservation(**{**observation, "observed_at": timestamp(observation["observed_at"]),
                             "tool_readiness": None if reported is None
                             else ToolReadiness.from_dict(reported)})


def latest(db, root, verifier, end):
    cutoff = end.astimezone(timezone.utc).isoformat(timespec="microseconds")
    row = db.execute(
        "SELECT workspace, verifier, length(body), substr(body, 1, ?) FROM inventory "
        "WHERE observed <= ? ORDER BY observed DESC LIMIT 1", (MAX_BYTES, cutoff),
    ).fetchone()
    if row is None:
        return None
    if row[:2] != (str(Path(root).resolve()), verifier) or row[2] > MAX_BYTES:
        raise ValueError("incompatible observation")
    data = json.loads(row[3])
    return ExpectedDispatchSnapshot(
        timestamp(data["observed_at"]), timestamp(data["valid_until"]), data["complete"],
        tuple(_expectation(item) for item in data["expectations"]),
        tuple(DispatchEvidence(**{**event, "observed_at": timestamp(event["observed_at"])})
              for event in data["evidence"]),
        frozenset({verifier}),
        host(data),
    )


def read_expected_dispatches(workspace, end, historical=False):
    """Both historical and live Pulse use the same as-of snapshot."""
    if DIRECTORY not in os.environ:
        return None
    unknown = ExpectedDispatchSnapshot(end, end, False)
    try:
        path, verifier, _ = source(workspace.root)
        db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=0.15)
        try:
            return latest(db, workspace.root, verifier, end) or unknown
        finally:
            db.close()
    except (OSError, sqlite3.Error, TypeError, KeyError, ValueError, AttributeError,
            RecursionError, OverflowError, RuntimeError):
        return unknown
