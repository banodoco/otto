"""Backward-compatible alias for :mod:`otto.packs.delivery.release_graph` (P3-4b).

P3-4 co-located the first-party packs under ``otto/packs/**``; this module
keeps the pre-move flat path ``otto.release_graph`` importable for the ``dev/`` workspace,
which must also run under the pinned released Otto (where the flat module is
native). It re-exports and defines nothing of its own.
"""
from otto.packs.delivery.release_graph import (  # noqa: F401
    ENV_EXIT_CODE,
    ForgedBranchError,
    GRAPH_VERSION,
    GraphEnvironmentError,
    InvalidGraphError,
    InvalidShaError,
    Mapping,
    Path,
    ReleaseGraphError,
    Sequence,
    ancestry_ok,
    annotations,
    capture_graph,
    dumps,
    json,
    loads,
    re,
    read_graph,
    read_remote_branches,
    read_remote_ref,
    render_resolution,
    resolve_graph,
    subprocess,
    tempfile,
    validate_branch,
    validate_sha,
    write_graph,
)
