"""Backward-compatible alias for :mod:`otto.packs.delivery.snapshot` (P3-4b).

P3-4 co-located the first-party packs under ``otto/packs/**``; this module
keeps the pre-move flat path ``otto.snapshot`` importable for the ``dev/`` workspace,
which must also run under the pinned released Otto (where the flat module is
native). It re-exports and defines nothing of its own.
"""
from otto.packs.delivery.snapshot import (  # noqa: F401
    ENV_EXIT_CODE,
    InvalidShaError,
    Mapping,
    Path,
    SHA_RE,
    SNAPSHOT_VERSION,
    SnapshotEnvironmentError,
    SnapshotError,
    annotations,
    capture_workspace,
    checkout_commands,
    checkout_plan,
    detect_drift,
    dumps,
    json,
    loads,
    re,
    read_snapshot,
    resolve_head_sha,
    subprocess,
    validate_sha,
    write_snapshot,
)
