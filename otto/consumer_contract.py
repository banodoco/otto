"""Backward-compatible alias for :mod:`otto.packs.delivery.consumer_contract` (P3-4b).

P3-4 co-located the first-party packs under ``otto/packs/**``; this module
keeps the pre-move flat path ``otto.consumer_contract`` importable for the ``dev/`` workspace,
which must also run under the pinned released Otto (where the flat module is
native). It re-exports and defines nothing of its own.
"""
from otto.packs.delivery.consumer_contract import (  # noqa: F401
    ContractError,
    Mapping,
    Path,
    Sequence,
    annotations,
    json,
    prove_contract,
    read_contract,
    render_verdict,
    resolve_consumers,
    resolve_producers,
)
