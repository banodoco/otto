"""The one model identity grammar (P3-R1.2).

A model id is ``vendor/team.model-name``.  A routing binding, an allocation
rail, a launch request and a calibration arm all speak about the same model, so
the comparison rule has one home: :func:`model_id_of` drops the provider
prefix, :func:`models_match` compares two ids ignoring a dotted provider/team
prefix and a trailing date stamp, and :func:`is_unknown_identity` names the
``"unknown"`` sentinel (rule O1 / case N12) that never accuses a run of
substituting.

It is pure ``re`` over strings -- no I/O and no wider ``otto`` import -- so it
lives in ``core``: the ``packs:runtime`` reading half and the
``packs:calibration`` validators reach one identity without a sibling-pack
edge.
"""
from __future__ import annotations

import re

__all__ = [
    "UNKNOWN_MODEL",
    "is_unknown_identity",
    "model_id_of",
    "models_match",
]

#: The contract's sentinel for a run that reported no model (MA-C provenance
#: split): ``observed_model`` is recorded as this literal when an executor names
#: none.  An identity of ``"unknown"`` names no concrete model, so -- exactly
#: like a missing observation -- it is the unknown identity rule O1 never pauses
#: on and never a substitution against the requested model (case N12).
UNKNOWN_MODEL = "unknown"

#: A trailing date stamp a provider appends to an already-versioned model id.
_DATE_SUFFIX = re.compile(r"[-_.](?:\d{6,}|\d{4}[-_]\d{2}[-_]\d{2})$")


def model_id_of(model: str) -> str:
    """``vendor/team.model-name`` → ``team.model-name``; a bare id is unchanged."""
    text = str(model)
    return text.split("/", 1)[1] if "/" in text else text


def _without_date(segment: str) -> str:
    """``segment`` with any trailing date stamp removed; never emptied."""
    trimmed = segment
    while True:
        shorter = _DATE_SUFFIX.sub("", trimmed)
        if not shorter or shorter == trimmed:
            return trimmed
        trimmed = shorter


def _model_segments(model) -> tuple[str, ...]:
    """A model id as its dotted path, provider prefix and date stamp removed."""
    body = model_id_of(str(model)).lower()
    return tuple(_without_date(segment) for segment in body.split("."))


def models_match(requested, observed) -> bool:
    """True when two model ids name the same model.

    A dotted provider/team prefix and a trailing date stamp are ignored, so
    ``provider/team.name-1``, ``name-1`` and ``name-1-20260101`` all agree,
    while a different version or name — ``name-2``, ``name-1-2`` — does not.
    An empty id says nothing, so it matches rather than accuses.
    """
    left, right = _model_segments(requested), _model_segments(observed)
    if not left[-1] or not right[-1]:
        return True
    if left == right:
        return True
    shorter, longer = (left, right) if len(left) <= len(right) else (right, left)
    return longer[-len(shorter):] == shorter


def is_unknown_identity(observed) -> bool:
    """Whether a reported model identity is absent or the ``"unknown"`` sentinel.

    Rule O1 / case N12: an unknown identity — no observation at all, or the
    contract's ``"unknown"`` sentinel — names no concrete model, so it cools
    nothing and is never a substitution. Compared case-insensitively after
    stripping, so a run that reports ``"Unknown"`` is still unknown, not a
    divergent model.
    """
    if observed is None:
        return True
    text = str(observed).strip()
    return not text or text.casefold() == UNKNOWN_MODEL
