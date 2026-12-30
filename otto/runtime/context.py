"""``otto.runtime.context`` — a generalized, scoped execution context for Otto.

One :class:`ExecutionContext` carries everything a role brief needs to render
*scoped* policy: the ``workspace``, the optional ``release`` and ``lane``, every
``ProjectContext`` keyed by project id, and the ``assignment`` the role holds.
Holds accumulate across scopes; a narrower scope may add a hold or narrow a
ruling, never weaken a wider one.

Conditional policy is deliberately boring. A guidance clause may carry a single
``when:`` predicate alongside its existing ``applies_to:`` audience::

    <!-- applies_to: orchestrator, manager; when: lane.dispatch_mode=programmatic -->

The grammar is one equality on a known scope flag (``scope.flag=value``) or one
presence test (``scope.flag=*``). There is no boolean algebra: a predicate that
is not a single equality or presence check is rejected by
:func:`validate_when_predicate`. Known scopes and keys are derived from the
context dataclasses, so an unknown scope or key fails closed at parse time.

Programmatic dispatch is a safety boundary. A project or lane whose
``dispatch_mode`` is ``"programmatic"`` needs a **trusted** dispatcher
entrypoint (configured on the ``ExecutionContext``, never read from lane or
project prose); :meth:`ExecutionContext.missing_dispatcher` names every
programmatic scope that has none so a brief can refuse
(``missing_dispatcher_command``) rather than silently hand-pick one card.

Standard library only (Python 3.11+).
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, fields
from pathlib import Path
from types import MappingProxyType
from typing import Any

from ..inventory import ComposedInventory, activated_entries, compose_roots, wheel_default

__all__ = [
    "CONTEXT_SCHEMA_VERSION",
    "DISPATCH_MODES",
    "BRIEF_ROLES",
    "ROLE_ALIASES",
    "PREDICATE_SCOPES",
    "SCOPE_KEYS",
    "DEFAULT_CHECK_IN_CADENCE",
    "CHECK_IN_QUESTIONS",
    "CHECK_IN_SCOPE",
    "DISK_HYGIENE_WARN_PERCENT",
    "DISK_HYGIENE_CRITICAL_PERCENT",
    "DISK_HYGIENE_STEPS",
    "LANE_ROLES",
    "COORDINATING_ROLES",
    "ROLE_LADDER_CAPABILITY",
    "RoleLadderEntry",
    "ROLE_LADDER",
    "role_ladder_entry",
    "declared_role_ladder",
    "lane_scope_for",
    "lane_orientation_for",
    "carries_release_rubric",
    "release_row_label",
    "authors_card",
    "read_only_role",
    "fallback_role_prose",
    "escalation_role",
    "DEFAULT_BRIEF_ROLE",
    "RELEASE_RUBRIC_CADENCE",
    "WhenPredicate",
    "CheckInPolicy",
    "HostDisk",
    "WorkspaceContext",
    "ReleaseContext",
    "LaneContext",
    "ProjectContext",
    "ExecutionContext",
    "canonical_role",
    "parse_when_predicate",
    "validate_when_predicate",
    "match_predicate",
    "resolve_check_in_policy",
]

CONTEXT_SCHEMA_VERSION = "execution-context/1"

# --------------------------------------------------------------------------- #
# the declared role ladder — pack data, read through the one loader (P3-5)
# --------------------------------------------------------------------------- #
#: The one contribution capability a pack declares its role briefs under. The
#: vocabulary a brief is rendered for is *org data*: it ships as the
#: ``guidance`` pack's ``[[contributes.role_ladder]]`` declaration and is read
#: through the one PK-S loader (:mod:`otto.pack_manifest`), exactly as a
#: workspace template is. The order carries **no rank**: authorization rank
#: lives only in :mod:`otto.permissions`; this table is an unranked list of
#: role briefs (the name ``ladder`` is historical).
#:
#: What is true today: Core holds no role id, alias, cadence, route letter,
#: lane set or role prose of its own. The base table is the activated entries of
#: the one default PK-S selection (:func:`otto.inventory.wheel_default`), read
#: once and cached; a workspace's own composition is read by
#: :func:`effective_role_ladder`, which honours its filters and refuses a
#: conflicting role id. Pack directories passed to :func:`declared_role_ladder`
#: are a discovery overlay that shadows by role id and activates nothing.
#: ``otto launch`` still hardcodes its five ``--role`` names and
#: ``otto/runtime/launch.py`` still branches on ``leader``/``orchestrator``/
#: ``manager``; closing that gap (so a workspace can rename or drop a role with
#: no Core change) has no scheduled card yet (recorded as finding
#: B2 of the P3 strata review, ``evidence/rt1-round-1.md``). Nothing here activates on load and
#: nothing here grants authority.
ROLE_LADDER_CAPABILITY = "role_ladder"
#: The closed key set of one declared ladder entry.
ROLE_LADDER_KEYS = frozenset({"id", "canonical", "cadence", "scope", "lane", "lane_always",
                              "coordinates", "route", "release_rubric", "default_role",
                              "authors", "read_only", "escalation", "lane_orientation", "prose"})


@dataclass(frozen=True)
class RoleLadderEntry:
    """One role the organisation declares — pure data, never authority."""
    id: str
    canonical: str
    cadence: str
    scope: str
    lane: bool = False
    lane_always: bool = False
    coordinates: bool = False
    route: str = ""
    release_rubric: bool = False
    default_role: bool = False
    authors: bool = False
    read_only: bool = False
    escalation: bool = False
    lane_orientation: tuple[str, ...] = ()
    prose: str = ""


def _ladder_entry(body: Any, where: str) -> RoleLadderEntry:
    """Read one declared ladder entry, refusing anything unknown or malformed."""
    if not isinstance(body, Mapping):
        raise ValueError(f"{where} must be a table")
    unknown = sorted(set(body) - ROLE_LADDER_KEYS)
    if unknown:
        raise ValueError(f"{where}: unknown key(s): {', '.join(unknown)}")
    role_id = body.get("id")
    if not isinstance(role_id, str) or not role_id:
        raise ValueError(f"{where}: id must be a non-empty string")

    def text(key: str) -> str:
        value = body.get(key, "")
        if not isinstance(value, str):
            raise ValueError(f"{where}: {key} must be a string")
        return value

    def flag(key: str) -> bool:
        value = body.get(key, False)
        if not isinstance(value, bool):
            raise ValueError(f"{where}: {key} must be a boolean")
        return value

    orientation = body.get("lane_orientation", [])
    if not isinstance(orientation, list) or not all(
            isinstance(item, str) and item for item in orientation):
        raise ValueError(f"{where}: lane_orientation must be a list of paths")
    cadence, scope = text("cadence"), text("scope")
    if cadence and not scope:
        raise ValueError(f"{where}: a cadence needs the scope its window reads")
    return RoleLadderEntry(
        id=role_id, canonical=text("canonical") or role_id, cadence=cadence, scope=scope,
        lane=flag("lane"), lane_always=flag("lane_always"), coordinates=flag("coordinates"),
        route=text("route"), release_rubric=flag("release_rubric"),
        default_role=flag("default_role"), authors=flag("authors"), read_only=flag("read_only"),
        escalation=flag("escalation"),
        lane_orientation=tuple(orientation), prose=text("prose"))


def declared_role_ladder(*packs: Any) -> Mapping[str, RoleLadderEntry]:
    """Every role the shipped selection activates, in declaration order.

    The base is the one PK-S selection (:func:`otto.inventory.wheel_default`):
    the wheel's default packs composed once, a conflicting role id refused
    rather than overwritten, and only the entries that selection activates read
    (:func:`otto.inventory.activated_entries`). A caller that names no pack still
    reads the shipped ``guidance`` declaration, so Core always renders a
    complete vocabulary.

    ``packs`` are pack directories a *discovery* caller wants the vocabulary of
    (``otto packs``-style previews and the vocabulary-neutrality proofs). They
    are composed by the same composer (:func:`otto.inventory.compose_roots`) and
    laid over the base by role id; they activate nothing, because no workspace
    selected them -- a workspace's own ``[[packs]]`` reaches a reader only as a
    composed inventory (:func:`effective_role_ladder`).
    """
    entries = dict(_ladder(wheel_default()))
    if packs:
        entries.update(_ladder(compose_roots(packs)))
    return MappingProxyType(entries)


def effective_role_ladder(composed: ComposedInventory) -> Mapping[str, RoleLadderEntry]:
    """The roles a workspace's own PK-S composition activates -- the activation path.

    ``composed`` is the inventory of the workspace's ``[[packs]]`` (see
    :func:`otto.pack_cli.compose_workspace`). A selection that filters a role out
    drops it, two selected packs declaring one role id are refused as a name
    collision, and a workspace that selects no role-declaring pack has an empty
    ladder: nothing here falls back to the shipped base.
    """
    return MappingProxyType(_ladder(composed))


def _ladder(composed: ComposedInventory) -> dict[str, RoleLadderEntry]:
    entries: dict[str, RoleLadderEntry] = {}
    for _pack, name, body, where in activated_entries(composed, ROLE_LADDER_CAPABILITY):
        entry = _ladder_entry(body, where)
        if name != entry.id:
            raise ValueError(f"{where}: declared id {entry.id!r} does not name the entry")
        entries[entry.id] = entry
    return entries


#: The declared ladder itself, keyed by brief role id, in declaration order —
#: read on demand, never at import (RS3 finding 5). ``ROLE_LADDER`` and every
#: taxonomy below it resolve through :func:`__getattr__`, so importing this
#: module reads no pack: a process that never renders a brief activates nothing.
_BASE_LADDER: Mapping[str, RoleLadderEntry] | None = None


def base_role_ladder() -> Mapping[str, RoleLadderEntry]:
    """The shipped base vocabulary, read from its packs on first use and cached."""
    global _BASE_LADDER
    if _BASE_LADDER is None:
        _BASE_LADDER = declared_role_ladder()
    return _BASE_LADDER


def _derived(name: str) -> Any:
    """The one taxonomy ``name`` derives from the base ladder."""
    ladder = base_role_ladder()
    if name == "ROLE_LADDER":
        return ladder
    if name == "BRIEF_ROLES":
        # The role ids a brief may render scoped execution policy for -- the
        # workspace's declared roles. ``lead`` is the brief's spelling of the
        # guidance ``leader`` role; ``chairman`` is the machinery/fault-
        # escalation role (see ``ROLE_ALIASES``).
        return tuple(ladder)
    if name == "ROLE_ALIASES":
        return MappingProxyType({role: entry.canonical for role, entry in ladder.items()
                                 if entry.canonical != role})
    if name == "LANE_ROLES":
        # Roles a lane scope may be rendered for: each coordinates rather than
        # authors one card, so ``lane`` selects lane scope for them.
        return tuple(role for role, entry in ladder.items() if entry.lane)
    if name == "COORDINATING_ROLES":
        # The same taxonomy in canonical guidance-role spelling.
        return tuple(entry.canonical for entry in ladder.values() if entry.coordinates)
    if name == "DEFAULT_CHECK_IN_CADENCE":
        # Cadence per guidance role when the run declares none (narrower wins).
        return MappingProxyType({entry.canonical: entry.cadence
                                 for entry in ladder.values() if entry.cadence})
    if name == "CHECK_IN_SCOPE":
        # What each role's check-in window actually reads.
        return MappingProxyType({entry.canonical: entry.scope
                                 for entry in ladder.values() if entry.cadence})
    if name == "DEFAULT_BRIEF_ROLE":
        # The role a bare launch renders when the caller names none.
        return next((entry.id for entry in ladder.values() if entry.default_role), "")
    if name == "RELEASE_RUBRIC_CADENCE":
        # The cadence the release-rubric role's own check-in runs on.
        return next((entry.cadence for entry in ladder.values()
                     if entry.release_rubric and entry.cadence), "")
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


#: Every name this module derives from the declared ladder.
_DERIVED = frozenset({"ROLE_LADDER", "BRIEF_ROLES", "ROLE_ALIASES", "LANE_ROLES",
                      "COORDINATING_ROLES", "DEFAULT_CHECK_IN_CADENCE", "CHECK_IN_SCOPE",
                      "DEFAULT_BRIEF_ROLE", "RELEASE_RUBRIC_CADENCE"})


def _cached(name: str) -> Any:
    """The derived name ``name``, resolved once and kept in this module's globals."""
    value = globals().get(name)
    if value is None:
        value = _derived(name)
        globals()[name] = value
    return value


def __getattr__(name: str) -> Any:
    """Resolve a declared-vocabulary name on first access, never at import."""
    if name not in _DERIVED:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    return _cached(name)


def role_ladder_entry(role: str) -> RoleLadderEntry | None:
    """The declared entry for a brief role, or ``None`` for an undeclared one."""
    return _cached("ROLE_LADDER").get(str(role))


def lane_scope_for(role: str, *, reference_docs: object = None) -> bool:
    """Whether ``role`` renders lane scope, from the declared ladder alone.

    A declared lane role takes lane scope; the one that is declared
    ``lane_always`` takes it even when the caller supplied reference docs, so
    the distinction lives in the data rather than in a Core role literal.
    """
    entry = role_ladder_entry(role)
    return bool(entry is not None and entry.lane
                and (entry.lane_always or reference_docs is None))


def lane_orientation_for(role: str) -> tuple[str, ...]:
    """The docs a lane brief for ``role`` orients on when the caller names none."""
    entry = role_ladder_entry(role)
    return entry.lane_orientation if entry is not None else ()


def carries_release_rubric(role: str) -> bool:
    """Whether ``role``'s brief carries the release launch rubric."""
    entry = role_ladder_entry(role)
    return bool(entry is not None and entry.release_rubric)


def release_row_label() -> str:
    """The role id the release page's ``Lanes`` table labels the release row with."""
    entry = next((item for item in _cached("ROLE_LADDER").values() if item.release_rubric), None)
    return entry.id if entry is not None else ""


def authors_card(role: str) -> bool:
    """Whether ``role`` works one card and opens its PR."""
    entry = role_ladder_entry(role)
    return bool(entry is not None and entry.authors)


def read_only_role(role: str) -> bool:
    """Whether ``role``'s brief is read-only."""
    entry = role_ladder_entry(role)
    return bool(entry is not None and entry.read_only)


def fallback_role_prose(role: str) -> str:
    """The declared launch prose for ``role``, else the declared default role's.

    An undeclared role takes the entry marked ``default_role`` (never the first
    declared entry, which carries no meaning).
    """
    entry = role_ladder_entry(role)
    if entry is not None and entry.prose:
        return entry.prose
    default = role_ladder_entry(_cached("DEFAULT_BRIEF_ROLE"))
    return default.prose if default is not None else ""


def escalation_role() -> str:
    """The role id the declaration marks as the recipient of typed escalations.

    ``""`` when no role is marked; the first marked role wins when several are.
    """
    return next((item.id for item in _cached("ROLE_LADDER").values() if item.escalation), "")


#: The only two dispatch modes. ``programmatic`` demands a trusted dispatcher.
DISPATCH_MODES: tuple[str, ...] = ("manual", "programmatic")

#: The scopes a ``when:`` predicate may name, widest first.
PREDICATE_SCOPES: tuple[str, ...] = ("workspace", "release", "lane", "project")


def canonical_role(role: str) -> str:
    """The guidance role id for a brief role (``lead`` → ``leader``)."""
    return _cached("ROLE_ALIASES").get(role, role)


# --------------------------------------------------------------------------- #
# scoped context dataclasses
# --------------------------------------------------------------------------- #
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


# --------------------------------------------------------------------------- #
# execution context
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class ExecutionContext:
    """The scoped execution context a brief renders its policy under.

    Holds every scope so an orchestrator or lead overseeing mixed projects keeps
    them distinct: ``projects`` is keyed by project id and never flattened.
    ``dispatcher_command`` is the trusted dispatcher entrypoint; it is the only
    place a programmatic scope may read a command from.
    """

    workspace: WorkspaceContext = field(default_factory=WorkspaceContext)
    release: ReleaseContext | None = None
    lane: LaneContext | None = None
    projects: Mapping[str, ProjectContext] = field(
        default_factory=lambda: MappingProxyType({}))
    assignment: str | None = None
    dispatcher_command: str | None = None
    schedule_verified: bool = False

    # -- scope access ------------------------------------------------------ #
    def project_ids(self) -> tuple[str, ...]:
        """Every project id, sorted for a deterministic render."""
        return tuple(sorted(self.projects))

    def programmatic_projects(self) -> tuple[str, ...]:
        """The project ids whose ``dispatch_mode`` is ``programmatic``."""
        return tuple(pid for pid in self.project_ids()
                     if self.projects[pid].dispatch_mode == "programmatic")

    def manual_projects(self) -> tuple[str, ...]:
        """The project ids that dispatch by hand (any non-programmatic mode)."""
        return tuple(pid for pid in self.project_ids()
                     if self.projects[pid].dispatch_mode != "programmatic")

    def lane_is_programmatic(self) -> bool:
        return self.lane is not None and self.lane.dispatch_mode == "programmatic"

    def missing_dispatcher(self) -> tuple[str, ...]:
        """Every programmatic scope with no trusted dispatcher entrypoint.

        Empty when the context is safe. A non-empty result is the exact
        ``missing_dispatcher_command`` refusal a brief renders.
        """
        if (self.dispatcher_command or "").strip():
            return ()
        missing = list(self.programmatic_projects())
        if self.lane_is_programmatic():
            missing.insert(0, "lane")
        return tuple(missing)

    # -- holds ------------------------------------------------------------- #
    def effective_holds(self) -> tuple[str, ...]:
        """Every hold across scopes, widest first, de-duplicated, stable order."""
        ordered: list[str] = []
        seen: set[str] = set()

        def add(values: Sequence[str]) -> None:
            for hold in values:
                if hold not in seen:
                    seen.add(hold)
                    ordered.append(hold)

        add(self.workspace.holds)
        if self.release is not None:
            add(self.release.holds)
        if self.lane is not None:
            add(self.lane.holds)
        for pid in self.project_ids():
            add(self.projects[pid].holds)
        return tuple(ordered)

    def project_holds(self, project_id: str) -> tuple[str, ...]:
        """The holds that apply to one project (global plus its own), stable."""
        global_holds = list(self.workspace.holds)
        if self.release is not None:
            global_holds += list(self.release.holds)
        if self.lane is not None:
            global_holds += list(self.lane.holds)
        project = self.projects.get(project_id)
        if project is not None:
            global_holds += list(project.holds)
        ordered: list[str] = []
        seen: set[str] = set()
        for hold in global_holds:
            if hold not in seen:
                seen.add(hold)
                ordered.append(hold)
        return tuple(ordered)

    def check_in_cadence(self, role: str) -> str | None:
        """The narrowest declared cadence for a role, or ``None``."""
        canonical = canonical_role(role)
        for scope in (self.lane, self.release, self.workspace):
            cadence = getattr(scope, "check_in_cadence", None) if scope is not None else None
            if cadence:
                return cadence
        return _cached("DEFAULT_CHECK_IN_CADENCE").get(canonical)


# --------------------------------------------------------------------------- #
# predicate matching
# --------------------------------------------------------------------------- #
def _flag_value(ctx: ExecutionContext, scope: str, key: str, project_id: str | None):
    if scope == "workspace":
        return getattr(ctx.workspace, key, None)
    if scope == "release":
        return getattr(ctx.release, key, None) if ctx.release is not None else None
    if scope == "lane":
        return getattr(ctx.lane, key, None) if ctx.lane is not None else None
    if scope == "project":
        if project_id is None:
            return None
        project = ctx.projects.get(project_id)
        return getattr(project, key, None) if project is not None else None
    raise ValueError(f"unknown when scope {scope!r}")


def match_predicate(pred: str | WhenPredicate, ctx: ExecutionContext,
                    project_id: str | None = None) -> bool:
    """Whether ``pred`` holds for ``ctx``; ``project_id`` selects a project scope.

    A project-scoped predicate with no ``project_id`` never matches (it cannot
    be attributed), so a caller that forgets the id renders nothing rather than
    guessing. Values compare as strings; ``=*`` matches any non-empty flag.
    """
    parsed = pred if isinstance(pred, WhenPredicate) else parse_when_predicate(pred)
    value = _flag_value(ctx, parsed.scope, parsed.key, project_id)
    if parsed.presence:
        return value not in (None, "", (), [], {})
    return value is not None and str(value) == parsed.value


# --------------------------------------------------------------------------- #
# check-in policy
# --------------------------------------------------------------------------- #
#: ``DEFAULT_CHECK_IN_CADENCE`` (default cadence per guidance role when the run
#: declares none; narrower wins) and ``CHECK_IN_SCOPE`` (what each role's
#: check-in window reads) are ``__getattr__`` names above, derived from the
#: declared ladder rather than held as Core literals.

#: The four bias-to-action questions every continuing check-in answers.
#: ``{window}`` interpolates the declared cadence.
CHECK_IN_QUESTIONS: tuple[str, ...] = (
    "What concrete progress shipped in the last {window}?",
    "What are the current blockers or slowdowns?",
    "What could be done to move faster or unblock them?",
    "Why aren't we doing that right now? Cite a concrete owner hold or hard "
    "external gate; otherwise execute it immediately instead of reporting passively.",
)

#: Host-disk thresholds for the check-in disk-hygiene contract: prompt at
#: ``WARN`` percent used and switch to emergency-cleanup-first at ``CRITICAL``
#: percent used. Held here so the durable rule and any rendered block cannot
#: drift apart.
DISK_HYGIENE_WARN_PERCENT = 70
DISK_HYGIENE_CRITICAL_PERCENT = 90

#: The durable disk-hygiene rule each continuing check-in carries. When the host
#: reports disk at or above :data:`DISK_HYGIENE_WARN_PERCENT`, cleaning finished
#: worktrees and resolving dead branches is step 1 before new work -- and
#: rebuildable caches on an active live-test worktree are never deleted on a
#: timer. At :data:`DISK_HYGIENE_CRITICAL_PERCENT` the role stops starting new
#: feature work: it cleans finished/merged worktrees and re-measures first, and
#: only escalates with one ``TOOL-FAULT`` if that did not recover the disk --
#: never running into ``ENOSPC``, and never letting a gate block the cleanup.
DISK_HYGIENE_STEPS: tuple[str, ...] = (
    f"At or above {DISK_HYGIENE_WARN_PERCENT}% host disk used, step 1 (before "
    "starting new work) is to inspect the top directories and worktrees and "
    "clean finished/merged worktrees or push and resolve dead branches — never "
    "delete rebuildable caches on an active live-test worktree.",
    f"At or above {DISK_HYGIENE_CRITICAL_PERCENT}% host disk used, do not start "
    "new feature work: clean finished/merged worktrees first and re-measure "
    "`df -h /`; only if it is still at or above the floor, emit one `TOOL-FAULT` "
    "for the host and stop — never run into `ENOSPC`, and never let the gate "
    "block the cleanup it is asking for.",
)


@dataclass(frozen=True)
class HostDisk:
    """One host-disk observation a wake carries into its check-in.

    ``used_percent`` is the whole-filesystem percentage in use; ``df`` is the
    literal ``df -h /`` line; ``top`` names the largest directories or worktrees
    and ``worktrees`` the per-worktree clean/merged vs dirty/unpushed status. The
    summary is what makes the warn threshold actionable, so it travels with the
    observation rather than being re-derived. ``None`` (no facts supplied) leaves
    the runtime envelope byte-identical.
    """

    used_percent: float
    df: str = ""
    top: tuple[str, ...] = ()
    worktrees: tuple[str, ...] = ()

    @property
    def warns(self) -> bool:
        """Whether the warn threshold is met (clean before starting new work)."""
        return self.used_percent >= DISK_HYGIENE_WARN_PERCENT

    @property
    def critical(self) -> bool:
        """Whether the emergency-cleanup-first floor is met."""
        return self.used_percent >= DISK_HYGIENE_CRITICAL_PERCENT

    def render(self) -> str:
        """The compact host-disk block a check-in reads before starting work."""
        if self.critical:
            verdict = (
                f"**EMERGENCY CLEANUP FIRST** — {self.used_percent:.0f}% used "
                f"meets the {DISK_HYGIENE_CRITICAL_PERCENT}% emergency floor; do "
                "not start new feature work — clean finished/merged worktrees, "
                "re-measure `df -h /`, and only if it is still at or above the "
                "floor emit one `TOOL-FAULT` and escalate to host ops. Never run "
                "into `ENOSPC`, and never block the cleanup.")
        elif self.warns:
            verdict = (
                f"**CLEAN FIRST** — {self.used_percent:.0f}% used meets the "
                f"{DISK_HYGIENE_WARN_PERCENT}% warn threshold; step 1 before new "
                "work is to clean finished/merged worktrees or resolve dead "
                "branches (never delete caches on an active live-test worktree).")
        else:
            verdict = (f"{self.used_percent:.0f}% used — below the "
                       f"{DISK_HYGIENE_WARN_PERCENT}% warn threshold.")
        lines = [f"**Host disk:** {verdict}"]
        if self.df:
            lines.append(f"  - `df -h /`: {self.df.strip()}")
        if self.top:
            lines.append("  - Largest directories/worktrees:")
            lines.extend(f"      - {row}" for row in self.top)
        if self.worktrees:
            lines.append("  - Worktrees — clean/merged vs dirty/unpushed:")
            lines.extend(f"      - {row}" for row in self.worktrees)
        return "\n".join(lines) + "\n"


@dataclass(frozen=True)
class CheckInPolicy:
    """A continuing role's check-in contract: cadence, verification and bias to act."""

    role: str
    cadence: str
    scope: str
    questions: tuple[str, ...] = CHECK_IN_QUESTIONS
    schedule_verified: bool = False
    disk_hygiene: tuple[str, ...] = DISK_HYGIENE_STEPS

    def render(self) -> str:
        """The role's check-in block, cadence interpolated into each question."""
        status = (
            "verified — the wake path was observed on this run"
            if self.schedule_verified else
            "UNVERIFIED — prove the wake path before relying on this cadence"
        )
        lines = [
            f"Check-in — role `{self.role}`, cadence `{self.cadence}`.",
            f"  - Window reads: {self.scope}.",
            f"  - Schedule verification: {status}.",
            "  - Bias to action — answer all four, then act in this pass:",
        ]
        lines.extend(
            f"      {n}. {question.format(window=self.cadence)}"
            for n, question in enumerate(self.questions, 1)
        )
        lines.append("  - Host-disk hygiene — act on this before starting new work:")
        lines.extend(f"      - {step}" for step in self.disk_hygiene)
        return "\n".join(lines) + "\n"


def resolve_check_in_policy(role: str, ctx: ExecutionContext | None = None, *,
                            schedule_verified: bool = False) -> CheckInPolicy | None:
    """The check-in policy for a continuing role, or ``None`` for a role with none.

    Only ``lead``/``orchestrator``/``manager`` have a cadence contract; a worker
    reports milestones instead, so this returns ``None`` for any other role.
    """
    canonical = canonical_role(role)
    cadences = _cached("DEFAULT_CHECK_IN_CADENCE")
    if canonical not in cadences:
        return None
    cadence = ctx.check_in_cadence(canonical) if ctx is not None else cadences[canonical]
    verified = schedule_verified or (ctx.schedule_verified if ctx is not None else False)
    return CheckInPolicy(canonical, cadence, _cached("CHECK_IN_SCOPE")[canonical],
                         schedule_verified=verified)
