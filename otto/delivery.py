"""Backward-compatible alias for :mod:`otto.packs.delivery.delivery` (P3-4b).

P3-4 co-located the first-party packs under ``otto/packs/**``; this module
keeps the pre-move flat path ``otto.delivery`` importable for the ``dev/`` workspace,
which must also run under the pinned released Otto (where the flat module is
native). It re-exports and defines nothing of its own.
"""
from otto.packs.delivery.delivery import (  # noqa: F401
    PACKAGE_ROOT,
    Path,
    RESOURCES,
    RecordBatch,
    RecordRef,
    RelationshipIndex,
    RelationshipSchema,
    Template,
    WorkspaceReader,
    cli,
    delivery_setup,
    identity_from_path,
    load_pipeline,
    load_pipelines,
    load_records,
    re,
    read_declaration,
    read_record,
    replace,
    software_release_transitions,
    tempfile,
    tomllib,
    traverse,
)
