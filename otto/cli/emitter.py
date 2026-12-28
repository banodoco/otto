"""The one output surface for the ``otto`` CLI (P3-2).

Every migrated CLI write goes through this module instead of a bare ``print()``:
:func:`out` owns stdout, :func:`err` owns the diagnostic/refusal stream on
stderr, and :func:`document` owns the JSON document convention. A later slice
routes the remaining ``otto/*.py`` writers through the same door, so the CLI's
output convention can change in one place rather than 200.

The functions are faithful passthroughs of ``print``, so moving a call here is
byte-for-byte output-identical; the value is the single chokepoint, proved
mechanically by ``tests/test_cli_output_emitter.py``.
"""
from __future__ import annotations

import json
import sys
from typing import Any


def out(*values: Any, sep: str = " ", end: str = "\n") -> None:
    """Write ``values`` to stdout, exactly as ``print(*values, end=end)``."""
    print(*values, sep=sep, end=end)


def err(*values: Any, sep: str = " ", end: str = "\n") -> None:
    """Write ``values`` as one diagnostic line on stderr."""
    print(*values, sep=sep, end=end, file=sys.stderr)


def document(payload: Any, *, indent: int = 2, sort_keys: bool = False) -> None:
    """Write ``payload`` as one JSON document on stdout."""
    out(json.dumps(payload, indent=indent, sort_keys=sort_keys))
