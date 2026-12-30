"""Backward-compatible alias for the declared delivery-navigation views (P3-F1k).

P3-F1k lifted the view builders into the engine (:mod:`otto.views`) so the
engine never imports this pack — §2 keeps ``engine`` from importing ``packs``.
The pack keeps the pre-move path importable for its own runtime
(``otto.packs.delivery.delivery``), ``bootstrap`` and the ``dev/`` workspace,
which must also run under the pinned released Otto. It re-exports and defines
nothing of its own.
"""
from pathlib import Path
from urllib.parse import quote
import os

from otto.records import load_records
from otto.relationships import RelationshipIndex, RelationshipSchema
from otto.views import (
    LINKS,
    MAP,
    PROJECTS,
    SOURCES,
    View,
    block,
    block_regions,
    delivery_views,
    enabled,
    marked,
    refresh_after_creation,
    seed_record_links,
)
