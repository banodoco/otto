"""The ``[when]`` scoped-context grammar — scopes, dataclasses and the predicate.

A guidance clause may carry one ``when:`` predicate beside its ``applies_to:``
audience (``<!-- applies_to: manager; when: lane.dispatch_mode=programmatic -->``).
The grammar is one equality on a known scope flag (``scope.flag=value``) or one
presence test (``scope.flag=*``); there is no boolean algebra. Known scopes and
keys are derived from the context dataclasses below, so an unknown scope or key
fails closed at parse time.

The grammar sits in ``core`` because **two** strata read it: the ``guidance``
pack's document reader validates each authored annotation
(:mod:`otto.skills.documents`) and the ``runtime`` pack renders policy under the
context dataclasses (:mod:`otto.runtime.context`). P3-R1.2b lifted it here so
neither pack has to import the other's module; :mod:`otto.runtime.context`
re-exports every name, so its importers are unchanged.

Standard library only.
"""
from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, fields
from types import MappingProxyType

#: The only two dispatch modes. ``programmatic`` demands a trusted dispatcher.
DISPATCH_MODES: tuple[str, ...] = ("manual", "programmatic")

#: The scopes a ``when:`` predicate may name, widest first.
PREDICATE_SCOPES: tuple[str, ...] = ("workspace", "release", "lane", "project")


@dataclass(frozen=True)
class WorkspaceContext:
    """The workspace a run executes in; the widest scope."""

    name: str = ""
    check_in_cadence: str | None = None
    holds: tuple[str, ...] = ()


@dataclass(frozen=True)
class ReleaseContext:
    """The governing release, when the run serves one."""

    name: str = ""
    check_in_cadence: str | None = None
    holds: tuple[str, ...] = ()


@dataclass(frozen=True)
class LaneContext:
    """The accountable lane; it may itself dispatch programmatically."""

    name: str = ""
    dispatch_mode: str = "manual"
    check_in_cadence: str | None = None
    holds: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        _check_dispatch_mode("lane", self.dispatch_mode)


@dataclass(frozen=True)
class ProjectContext:
    """One canonical project inside the lane, keyed by its id."""

    name: str = ""
    dispatch_mode: str = "manual"
    template: str | None = None
    branch_policy: str | None = None
    pr_base: str | None = None
    holds: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        _check_dispatch_mode("project", self.dispatch_mode)


def _check_dispatch_mode(scope: str, mode: str) -> None:
    """Refuse an unknown dispatch mode: a typo must never weaken the gate."""
    if mode not in DISPATCH_MODES:
        raise ValueError(
            f"unknown {scope} dispatch_mode {mode!r}: expected one of "
            f"{', '.join(DISPATCH_MODES)}")


def _field_names(cls) -> tuple[str, ...]:
    return tuple(item.name for item in fields(cls))


#: Scope → the flags a ``when:`` predicate may name on it (the context fields).
SCOPE_KEYS: Mapping[str, tuple[str, ...]] = MappingProxyType({
    "workspace": _field_names(WorkspaceContext),
    "release": _field_names(ReleaseContext),
    "lane": _field_names(LaneContext),
    "project": _field_names(ProjectContext),
})

#: Flags whose value set is closed; an unknown value fails closed.
_CLOSED_VALUES: Mapping[str, tuple[str, ...]] = MappingProxyType({
    "dispatch_mode": DISPATCH_MODES,
})

#: ``scope.key=value`` — one equality, or ``*`` for presence. Nothing else.
_PREDICATE = re.compile(
    r"^(?P<scope>[a-z]+)\.(?P<key>[a-z][a-z0-9_]*)=(?P<value>\*|[A-Za-z0-9][\w.\-]*)$"
)


@dataclass(frozen=True)
class WhenPredicate:
    """One parsed ``scope.key=value`` predicate; ``presence`` is ``value == "*"``."""

    scope: str
    key: str
    value: str

    @property
    def presence(self) -> bool:
        return self.value == "*"

    def render(self) -> str:
        return f"{self.scope}.{self.key}={self.value}"


def parse_when_predicate(pred: str) -> WhenPredicate:
    """Parse and validate one ``when:`` predicate, or raise :class:`ValueError`.

    Rejects malformed syntax (anything but ``scope.key=value``), an unknown
    scope, an unknown flag for the scope, and — for a closed-value flag such as
    ``dispatch_mode`` — a value outside its registered set.
    """
    if not isinstance(pred, str):
        raise ValueError(f"when predicate must be a string, not {type(pred).__name__}")
    text = pred.strip()
    if not text:
        raise ValueError("when predicate must not be empty")
    match = _PREDICATE.fullmatch(text)
    if match is None:
        raise ValueError(
            f"malformed when predicate {pred!r}: expected '<scope>.<flag>=<value>' "
            f"or '<scope>.<flag>=*'")
    scope, key, value = match.group("scope"), match.group("key"), match.group("value")
    if scope not in SCOPE_KEYS:
        raise ValueError(
            f"unknown when scope {scope!r}: expected one of {', '.join(PREDICATE_SCOPES)}")
    if key not in SCOPE_KEYS[scope]:
        raise ValueError(
            f"unknown when flag {scope}.{key}: "
            f"expected one of {', '.join(SCOPE_KEYS[scope])}")
    closed = _CLOSED_VALUES.get(key)
    if closed is not None and value != "*" and value not in closed:
        raise ValueError(
            f"unknown value {value!r} for {scope}.{key}: expected one of {', '.join(closed)}")
    return WhenPredicate(scope, key, value)


def validate_when_predicate(pred: str) -> str:
    """Validate one predicate and return it stripped; raise on any problem.

    The single entry point a document parser uses so invalid annotations fail
    closed at build time, before a brief ever reads them.
    """
    return parse_when_predicate(pred).render()
