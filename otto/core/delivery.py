"""The delivery guards' shared vocabulary and the one pure trust validator.

P3-F1a lifted the pure project-lifecycle vocabulary out of the ``delivery`` pack
into ``core``; this module does the same for the constants, the planning-trust
validator and the small field helpers that the ``core``/``workspace``/``engine``
strata *and* the ``delivery`` pack all read.  Nothing here imports the wider
``otto`` package, so every stratum can reach it (philosophy §2: the leaf
primitive more than one stratum needs — ``config`` (workspace) reaches the trust
validator, ``runs``/``transitions``/``checks`` (engine) reach the run context and
the field helpers, and the pack reads them all).
"""
from __future__ import annotations

from urllib.parse import urlsplit
import re


def validate_planning_trust(raw):
    """Validate the explicitly declared trust; absence is never a default."""
    if raw is None:
        raise ValueError("missing delivery trust declaration [delivery]")
    if not isinstance(raw, dict):
        raise ValueError("delivery trust declaration must be a table")
    unknown = set(raw) - {"planning_origins", "planning_ref"}
    if unknown:
        raise ValueError(f"unknown delivery trust field: {sorted(unknown)[0]}")
    origins = raw.get("planning_origins")
    if (not isinstance(origins, list) or not origins
            or not all(isinstance(value, str) for value in origins)
            or len(set(origins)) != len(origins)):
        raise ValueError("delivery.planning_origins must be a nonempty array of distinct repository URLs")
    for value in origins:
        valid = False
        if value and not any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in value):
            try:
                url = urlsplit(value)
                if url.scheme in {"https", "http", "ssh", "git"}:
                    valid = (bool(url.hostname) and bool(url.path.strip("/"))
                             and not url.password and not url.query and not url.fragment)
                    if url.scheme in {"https", "http", "git"} and url.username:
                        valid = False
                    _ = url.port
                elif url.scheme == "file":
                    valid = (url.netloc in {"", "localhost"} and url.path.startswith("/")
                             and bool(url.path.strip("/")) and not url.query and not url.fragment)
                else:
                    # Git's ordinary SCP-style SSH URL (not a remote helper).
                    valid = bool(re.fullmatch(r"[A-Za-z0-9_.-]+@[A-Za-z0-9.-]+:[^\s:]+", value))
            except ValueError:
                valid = False
        if not valid:
            raise ValueError("delivery.planning_origins contains a malformed repository URL")
    ref = raw.get("planning_ref")
    if (not isinstance(ref, str) or not ref.startswith("refs/")
            or len(ref.split("/")) < 3 or ref.endswith(".")
            or ".." in ref or "@{" in ref
            or any(not part or part.startswith(".") or part.endswith(".lock")
                   for part in ref.split("/"))
            or any(c.isspace() or ord(c) < 32 or ord(c) == 127 or c in "~^:?*[\\"
                   for c in ref)):
        raise ValueError("delivery.planning_ref must be a full, literal Git ref")
    return frozenset(origins), ref


CURRENT = {"active", "running", "paused", "prepared"}
READY = {"active", "running"}
HISTORY = {"done", "closed", "published", "historical", "released",
           "superseded", "archived", "cancelled"}
STATES = CURRENT | HISTORY | {"queued", "draft"}
SELECTION = ("release", "lane", "source")
# Run-record *wire keys* (CLI flag, JSON field, Namespace attribute), not role
# obligations: Core fixes the key spelling and never consults which role, under
# which vocabulary, holds the run. The Run start line is bound by the value the
# caller supplies for that key, so a renamed holder resolves unchanged.
# tests/test_p3_r1_7_core_role_neutrality.py pins this as the one declared
# exception to the neutrality scan.
RUN_CONTEXT = ("project", "task", "run_start", "authority", "manager",
               "session", "board", "reservation", "custody", "hold_clearance",
               "review_allowance", "host", "proof_owner", "proof_venue",
               "proof_command")
PLACEHOLDERS = {"pending", "unknown", "not assigned", "unassigned", "tbd",
                "none", "-", "—", "not available", "unavailable", "unverified",
                "not verified", "refused", "not authorized", "not launched", "n/a"}
RECEIPT_CONTEXT = ("run_start", "authority", "board", "reservation", "custody",
                   "hold_clearance", "review_allowance")


def _state(record):
    return (record.status or "").strip().lower()


def _present(value):
    return (isinstance(value, str) and bool(value.strip())
            and value.strip().lower() not in PLACEHOLDERS)


def _sha(value, length=40):
    return isinstance(value, str) and re.fullmatch(rf"[0-9a-f]{{{length}}}", value) is not None


def _receipt(value):
    if not _present(value):
        return False
    try:
        url = urlsplit(value)
        return (url.scheme == "https" and bool(url.hostname)
                and bool(url.path.strip("/")) and not url.username
                and not url.password and not any(c.isspace() for c in value))
    except ValueError:
        return False
