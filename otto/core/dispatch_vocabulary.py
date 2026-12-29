"""The values the ``[dispatch]`` declaration is written in: coercions and closed vocabularies.

P3-F1i lifted the ``[dispatch]`` manifest *reader* out of the ``delivery`` pack
into :mod:`otto.core.dispatch_manifest`; §2 forbids a ``workspace`` module
importing a ``packs`` module, and ``otto.config`` (workspace) must still read a
``[dispatch]`` manifest at load, so the reader has one home in ``core``.  The
reader is written in the small values below, and the ``delivery`` pack reads the
same values at runtime, so — exactly like :mod:`otto.core.board_codec` for the
board grammar — philosophy §2 gives the leaf one home here: ``frozen``/
``canonical_scope``/``canonical_task``/``utc`` (immutability and the canonical
task/scope grammars), ``GATE_PREFIX`` (the command-decision gate vocabulary) and
``valid_owner_ref`` (the known-red owner grammar).  Nothing here imports the
wider ``otto`` package, so every stratum can reach it.
"""
from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timezone
import re
from types import MappingProxyType


def frozen(value):
    if isinstance(value, Mapping):
        return MappingProxyType({k: frozen(v) for k, v in value.items()})
    if isinstance(value, (list, tuple)):
        return tuple(frozen(v) for v in value)
    if isinstance(value, (set, frozenset)):
        return frozenset(value)
    return value


def utc(value):
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if not isinstance(value, datetime) or value.utcoffset() is None or value.utcoffset().total_seconds() != 0:
        raise ValueError("expected an explicit UTC instant")
    return value.astimezone(timezone.utc)


def canonical_task(value):
    if not isinstance(value, str) or not re.fullmatch(r"task:[^:/\s]+/[^:/\s]+", value):
        raise ValueError("expected fully qualified TaskRef")
    return value


def canonical_scope(value):
    if not isinstance(value, str) or not re.fullmatch(r"(workspace|release|lane|project):[^:\s]+", value):
        raise ValueError("expected exact canonical scope")
    return value


#: The command-owned decision kinds and the gate namespace each one owns.
GATE_PREFIX = {"no-new-failures": "proof-result/", "forward-proof": "proof-binding/",
               "holder-chain": "proof-author/", "claims-carried": "claims/"}


_ACTOR = re.compile(r"actor:[^/\s]+/[^/\s]+/[^/\s]+/g[0-9]+")
_ROLE = re.compile(r"role:[^/\s]+(?:/[^/\s]+)?")
_SHA = re.compile(r"[0-9a-f]{4,64}")


def _text(value, field):
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        raise ValueError(f"known-red entry: expected nonempty string for {field}")
    return value


def _valid_owner(value):
    return isinstance(value, str) and (_ROLE.fullmatch(value) or _ACTOR.fullmatch(value))


def valid_owner_ref(value):
    """A repair owner or register steward is a canonical role or actor ref."""
    return _valid_owner(value)
