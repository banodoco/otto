"""Read the closed workspace declaration and retain its authored source locations.

This layer validates declaration shape and discovers contained source files.
Relation semantics, pipeline traversal, template validation and check/view
factory assembly belong to their respective consumers, not to configuration.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
import errno
from fnmatch import fnmatchcase
import importlib.util
import keyword
import os
from pathlib import Path
import re
import stat
from string import Formatter
import sys
import tomllib
from uuid import uuid4
from types import MappingProxyType, ModuleType
from typing import TYPE_CHECKING, Callable, Iterable, Mapping, Union

from .core.board_codec import DEFAULT_BOARD_TYPES, DEFAULT_ISSUE_TYPES, board_types, issue_types
# The structural grammar (``F``, ``Shape``, ``GRAMMAR_WILDCARD``) and its one
# walker, ``check``, have their one home in ``core`` (P3-F1n): this reader walks
# ``otto.toml`` against grammars it builds from them and §2 keeps ``workspace``
# from importing ``engine``.
from .core.declaration_grammar import GRAMMAR_WILDCARD, F, Shape, check
# The engine-owned callables this reader composes -- ``CheckPolicy`` and
# ``_DeclaredBatchProvider`` (``checks``), ``rule_factory`` (``declarations``)
# and the organisation trio (``templates``) -- arrive over the declared seam in
# ``otto/core/engine_seams.py`` rather than an illegal ``workspace -> engine``
# import.  ``CheckPolicy`` names one in a deferred annotation only.
if TYPE_CHECKING:  # pragma: no cover - typing only, never imported at runtime
    from .core.engine_seams import CheckPolicy
from .core.lifecycle import CATEGORIES, DATE_ROLES
from .ids import ID_PRESETS, ID_SOURCES, IdPolicy, LocatedError, SourceLocation
# §2 keeps ``workspace`` from importing ``packs``; the ``[skills]`` schema has
# its one home in ``core`` (P3-R1.2), beside the ``otto.toml`` grammar.
from .core.skill_config import (
    SkillConfig, _checkout_relative_path, _legacy_path, _single_name,
    _validate_generated_header,
)
from .repos import REF_PATTERN, RepositoryRegistry, UnlistedRepository
from .surfaces import STEPS, Surface
from .core.declaration_text import (
    DeclarationSourceMap,
    KeyPath,
    parse_declaration,
    read_declaration,
)
#: §2 keeps ``workspace`` from importing ``packs``, so the ``[dispatch]``
#: declaration reader is not a pack import side effect: it lives in ``core``
#: beneath both this module and the pack's runtime (P3-F1i), and every entry
#: point that reads a workspace declaration reaches it the same way.
from .core.dispatch_manifest import load_manifest, validate_board_forms
from .core.inputs import capture_workspace_inputs
from .core.workspace import (
    DEFAULT_CHECK_IN, DEFAULT_ISOLATION, DEFAULT_PUBLIC_SUMMARY,
    RUNTIME_CAPABILITIES, RUNTIME_ISOLATIONS,
    AdapterRegistration, AccountingConfig, CheckIn, CheckRegistration, Clock,
    CommsBinding, CommsConfig, CommsLine, ContributionConfig,
    DispatchRegistration, EffectiveSetting, FieldBinding, IntakeSelector,
    OrchestrationConfig, OrganisationSelection, PackSelection, Pin, RecordKind,
    RuntimeConfig, Schedule, ScheduleConfig, TransitionRegistration,
    UnverifiedRuntime, ViewRegistration, runtime_capability_schema,
)
from .outcomes import Outcome, Refused

PathLike = Union[str, Path]

_NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
#: One ``[[packs]].select`` entry: a bare ``id`` or the unambiguous ``kind:id``
#: pair that disambiguates an id two ``contributes.*`` kinds declare (contract
#: §11). The kind is a ``contributes`` key (``roles``, ``workstreams``, ...),
#: the id the composed name, so both keep the kebab-case id shape.
_SELECT_NAME = re.compile(r"[a-z0-9]+(?:[-_][a-z0-9]+)*(?::[a-z0-9]+(?:-[a-z0-9]+)*)?")
_NAMESPACE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*-")
_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f]")
_DEFAULT_PATHS = {
    "agent": "agent",
    "skills_output": ".generated/skills",
    "pipelines": "pipelines",
    "templates": "templates",
}
_RESERVED_PATHS = frozenset((*_DEFAULT_PATHS, "pack_templates"))
#: ``.otto/`` is one reserved namespace (pack contract §4): no declared path or
#: record kind may resolve at or under it. It is refused by resolved location,
#: not by key name, because ``_RESERVED_PATHS`` names the *keys* a ``[paths]``
#: table may carry without a record kind.
RESERVED_NAMESPACE = ".otto"

#: The kind of the one non-fatal diagnostic a read-only load raises for a stale
#: ``[organisation]`` pin.
CATALOGUE_SKEW = "catalogue_skew"
_CATALOGUE_MISMATCH = "does not match the installed catalogue"
PACK_ORIGINS = ("wheel", "git", "local")
_PACK_KEYS = {
    "wheel": frozenset({"id", "origin", "select"}),
    "git": frozenset({"id", "origin", "select", "repo", "commit", "vendor", "sha256"}),
    "local": frozenset({"id", "origin", "select", "path"}),
}
_PACK_REQUIRED = {"wheel": ("id", "origin"),
                  "git": ("id", "origin", "repo", "commit", "vendor", "sha256"),
                  "local": ("id", "origin", "path")}
_FLOATING_REF_KEYS = frozenset({"branch", "tag", "ref", "head", "rev", "version"})
_EXACT_COMMIT = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})")
_SHA256 = re.compile(r"[0-9a-f]{64}")


def pack_vendor_path(pack_id: str) -> str:
    """The one workspace-relative home of a vendored or local pack's bytes."""
    return f"{RESERVED_NAMESPACE}/packs/{pack_id}"

# -- the ``[[packs]]`` selection's one text editor (PK-4b-core) --------------- #
#
# ``otto packs remove`` deselects a pack and ``otto packs update`` re-pins one,
# and both land through the one multi-file transaction. The two edits below are
# the *structural* mirror of :meth:`WorkspaceReader.packs_declaration`: they
# touch exactly the lines of one ``[[packs]]`` table and leave every other byte
# of the declaration — comments, spacing, key order — exactly as authored, so a
# reviewed diff shows the selection change and nothing else.


def pack_table_span(text: str, pack_id: str, *, display: str = "otto.toml") -> tuple[int, int]:
    """The 1-based inclusive line span of one ``[[packs]]`` table in ``text``.

    A TOML array-of-tables element owns every line from its ``[[packs]]`` header
    to the line before the next declaration it does not contain, so the span is
    read from the parsed structure rather than guessed from the text: the
    parser's own source map names the header line and the first line of whatever
    follows.
    """
    data, source = parse_declaration(text, display)
    entries = data.get("packs") or []
    index = next((i for i, entry in enumerate(entries)
                  if isinstance(entry, Mapping) and entry.get("id") == pack_id), None)
    if index is None:
        raise ValueError(f"no [[packs]] entry for {pack_id!r}")
    start = source.line(("packs", index))
    following = [line for path, line in source.locations.items()
                 if line > start and path[:2] != ("packs", index)]
    return start, (min(following) - 1 if following else len(text.splitlines()))


def drop_pack_selection(text: str, pack_id: str, *, display: str = "otto.toml") -> str:
    """``text`` without one ``[[packs]]`` table, and nothing else changed.

    Only the removed table's own lines and the single blank separator it was
    written with are dropped; the document ends as it began, so a selection
    change reads as an insertion or a deletion of one table.
    """
    start, end = pack_table_span(text, pack_id, display=display)
    lines = text.splitlines(keepends=True)
    before, after = lines[:start - 1], lines[end:]
    if before and before[-1].strip() == "" and (not after or after[0].strip() == ""):
        before = before[:-1]
    return "".join(before + after)


def repin_pack_selection(text: str, pack_id: str, *, commit: str, sha256: str,
                         display: str = "otto.toml") -> str:
    """``text`` with one ``git`` table's ``commit`` and ``sha256`` re-pinned.

    Both values are validated here, exactly as the reader validates them, so a
    re-pin can never write a floating ref or a malformed digest into the one
    selection key; every other line of the table is left untouched.
    """
    if not _EXACT_COMMIT.fullmatch(commit):
        raise ValueError(f"commit {commit!r} is not an exact commit (40 or 64 lowercase hex)")
    if not _SHA256.fullmatch(sha256):
        raise ValueError("bad digest: sha256 must be 64 lowercase hex characters")
    start, end = pack_table_span(text, pack_id, display=display)
    lines = text.splitlines(keepends=True)
    wanted = {"commit": commit, "sha256": sha256}
    for key, value in wanted.items():
        pattern = re.compile(rf"^([ \t]*){key}([ \t]*=[ \t]*)(.*?)(\r?\n)?$")
        for index in range(start - 1, end):
            match = pattern.match(lines[index])
            if match:
                lines[index] = f"{match.group(1)}{key}{match.group(2)}\"{value}\"{match.group(4) or ''}"
                break
        else:
            raise ValueError(f"the [[packs]] entry for {pack_id!r} declares no {key}")
    return "".join(lines)


_DURATION = re.compile(r"^[1-9]\d*[smhd]$")
_PRIVILEGE = ("sudo", "doas", "su", "pkexec")


def _setup_command_reason(command: str) -> str | None:
    """Why ``command`` cannot run as one unprivileged setup command, else ``None``.

    The one validator the declaration loader and the preflight boundary share, so
    a workspace cannot declare a command a controller cannot pass to a process: a
    blank command, a multi-line command, a command carrying control characters
    (an escaped NUL from a TOML basic string included) and a privileged first
    token are each refused. Fail-closed — an unusable command never verifies.
    """

    if not command.strip():
        return "must be a nonempty string"
    if "\n" in command or "\r" in command:
        return "must be one line"
    if _CONTROL.search(command):
        return "must not contain control characters"
    if command.split()[0] in _PRIVILEGE:
        return "must run unprivileged"
    return None


def _undeclared_repository(ref: object) -> UnlistedRepository:
    """The WR-1 preflight refusal, naming the actionable ``repos`` field."""

    return UnlistedRepository(
        f"repository {ref!r} is not declared under 'repos' in otto.toml; "
        "a controller cannot start from an undeclared repository")

@dataclass(frozen=True)
class RuntimePreflight:
    """The facts a controller starts from: the declared repositories and runtime.

    ``repositories`` is the one :class:`~otto.repos.RepositoryRegistry` the
    workspace declared, so a controller keeps no ``PR_REPOS`` or
    ``REPOSITORIES`` list of its own; ``require`` refuses an undeclared
    repository before the controller writes.
    """

    repositories: RepositoryRegistry
    runtime: RuntimeConfig

    def require(self, repository: str) -> str:
        """The exact declared repository, or a refusal — never a guess."""

        try:
            return self.repositories.require(repository)
        except UnlistedRepository:
            raise _undeclared_repository(repository) from None


def preflight_runtime(workspace: "Workspace",
                      repositories: Iterable[str] = ()) -> RuntimePreflight:
    """Verify the declared repositories and runtime before a controller writes.

    Refuses a repository the declaration does not name
    (:class:`~otto.repos.UnlistedRepository`) and a declared repository set
    whose ``[runtime].setup_cmd`` is absent, blank or unusable
    (:class:`UnverifiedRuntime`) — the
    bare-``python3`` fallback this declaration removes. Reads only the
    workspace's own declaration: no network, no cloud call, no write.
    """

    if isinstance(repositories, (str, bytes)):
        raise TypeError(
            "repositories must be an iterable of repository refs, not a bare "
            f"{type(repositories).__name__}")
    registry = workspace.repositories
    for ref in repositories:
        try:
            registry.require(ref)
        except UnlistedRepository:
            raise _undeclared_repository(ref) from None
    runtime = workspace.runtime
    if runtime.setup_cmd is not None:
        reason = _setup_command_reason(runtime.setup_cmd)
        if reason:
            raise UnverifiedRuntime(
                f"workspace declares an unusable runtime.setup_cmd ({reason}); "
                "a controller cannot start from an undeclared runtime")
    if registry.refs and runtime.setup_cmd is None:
        raise UnverifiedRuntime(
            "workspace declares repositories but no usable runtime.setup_cmd; "
            "a controller cannot start from an undeclared runtime")
    return RuntimePreflight(registry, runtime)


# The local-accounting enrolment (CA-1a, decisions D1-D8). This is a *closed*
# block: the keys below are the whole vocabulary, and a workspace that declares
# ``[accounting]`` owes every required one of them — nothing is defaulted except
# ``public_summary``, whose safe default is the owner's ``none``.
#
# The *values* of the pricing bases and the credit pools belong to the
# accounting pack: their one home is ``otto.accounting.schema`` (CA-1a.0), and
# technical philosophy §2 forbids a ``workspace`` module importing a ``packs``
# module, so this block holds the workspace's policy and never a second copy of
# that schema's vocabulary. The pack that reads this block resolves the names
# against the schema; the seam is pinned by ``tests/test_config_accounting.py``.
ACCOUNTING_KEYS = frozenset({"bases", "credit_pools", "public_summary",
                             "breaker", "backup"})
#: The keys ``[accounting]`` must carry. Only ``public_summary`` is optional.
ACCOUNTING_REQUIRED = ("bases", "credit_pools", "breaker", "backup")
PUBLIC_SUMMARY_MODES = ("none",)
#: D5a: the live-spend breaker mode. ``observe`` logs ``would_have_paused`` and
#: ``unpriced_share`` for the one-week rollout; ``enforce`` acts on them. Both
#: fail safe on a missing or unpriced reader.
BREAKER_MODES = ("observe", "enforce")


#: CL-1: the three communication-line tiers. Machinery and tool faults are a
#: message *kind*, never a tier, so this vocabulary stays exactly three wide.
COMMS_TIERS = ("standard", "peer", "escalation")
#: The purposes on a ``standard`` line whose sender expects an answer, so the
#: line must carry a machine-readable ``reply_within`` window.
_ANSWER_PURPOSES = frozenset({"ask", "coordinate", "approve"})
#: The keys one declared line may carry. ``wake_owner`` is deliberately absent:
#: it is a concrete instance fact, declared on the assignment binding, never on
#: an abstract line.
COMMS_LINE_KEYS = frozenset({"name", "to", "purpose", "tier", "when",
                             "reply_within", "interrupt_kinds"})
#: The keys one ``intake`` row may carry — exactly two, a repository and a label.
#: A row is a read-only *query*, never ingestion authority: no transport, cursor,
#: ACK, wake owner or approval may be declared here, because those stay with the
#: controller (``CT-3``/``CT-7``, see plan §Out of scope), and the closed set is
#: how that refusal is enforced.
COMMS_INTAKE_KEYS = frozenset({"repo", "label"})
#: The complete field set one assignment binding may carry — exactly what the
#: generated relay/wake projection reads.
COMMS_BINDING_KEYS = frozenset({"role", "board", "wake_owner", "run", "binding_id",
                                "generation", "session", "timezone", "due_minutes",
                                "trusted", "wake", "governs",
                                "scope", "resource_policy", "check_in",
                                "reports_to", "repo_id", "intake"})
#: The relative recipient terms a declared ``to`` may name beside a bound role.
COMMS_RELATIVE_TERMS = frozenset({"self", "parent"})

#: Every key a ``[role.<id>]`` body may carry: the abstract comms lines (CL-1)
#: and the inherited check-in defaults (URS-1). One home, because both readers
#: walk the one table.
ROLE_KEYS = frozenset({"lines", "check_ins"})
#: The clock selectors, in canonical order. A check-in names exactly one — or
#: none, while a ``[[schedules]]`` delta is still to supply it.
CHECK_IN_CLOCKS = ("cron", "interval", "at")
#: Every key a ``[role.<id>.check_ins.<name>]`` inherited default may carry.
CHECK_IN_KEYS = frozenset({"workstream", "message", *CHECK_IN_CLOCKS, "enabled"})
#: The identity a binding already owns. A persisted ``[[schedules]]`` row names
#: the binding and the check-in, and never repeats one of these.
SCHEDULE_IDENTITY_KEYS = ("role", "scope", "board", "host", "session", "grant", "generation")
#: Every key a ``[[schedules]]`` row may carry: the ``(binding, id)`` it moves,
#: and the deltas it moves. Nothing else, so no row can restate an assignment.
SCHEDULE_KEYS = frozenset({"binding", "id", *CHECK_IN_CLOCKS, "message", "enabled"})

#: The five cron fields, in order, and the inclusive range a value of each names.
_CRON_FIELDS = (("minute", 0, 59), ("hour", 0, 23), ("day of month", 1, 31),
                ("month", 1, 12), ("day of week", 0, 7))


def _cron_term_error(term: str, low: int, high: int) -> str | None:
    """Why one comma-separated cron term is unreadable, or ``None`` when it is."""
    body, sep, step = term.partition("/")
    if sep and (not step.isdigit() or int(step) < 1):
        return f"has a step {step!r} that is not a positive number"
    if body == "*":
        return None
    first, dash, last = body.partition("-")
    for text in (first, last) if dash else (first,):
        if not text.isdigit():
            return f"names {text!r}, which is not a number"
        if not low <= int(text) <= high:
            return f"names a value outside {low}..{high}"
    if dash and int(first) > int(last):
        return f"runs backwards from {first!r} to {last!r}"
    return None


def _cron_error(expression: str) -> str | None:
    """Why ``expression`` is not a five-field cron, or ``None`` when it is.

    The dialect is the numeric one the packaged rows and the controller's
    staggered-schedule reader already read (``*``, ``N``, ``N-M``, ``N,M``,
    ``/S``, with ``0``/``7`` Sunday); a name, a six-field expression or an
    out-of-range value is refused here rather than half-read by a consumer.
    """
    fields = expression.split()
    if len(fields) != 5:
        return f"expected five fields, got {len(fields)}"
    for (name, low, high), text in zip(_CRON_FIELDS, fields):
        for term in text.split(","):
            if not term:
                return f"{name} field {text!r} has an empty term"
            reason = _cron_term_error(term, low, high)
            if reason is not None:
                return f"{name} field {text!r} {reason}"
    return None


def _instant_error(value: str) -> str | None:
    """Why ``value`` is not a UTC ISO-8601 instant, or ``None`` when it is."""
    try:
        moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return "is not an ISO-8601 instant such as '2027-01-01T14:00:00Z'"
    if moment.tzinfo is None or moment.utcoffset() != timedelta(0):
        return "must name UTC, as a trailing 'Z' or '+00:00'"
    return None


@dataclass(frozen=True)
class WorkspaceConfig:
    name: str
    skill_namespace: str
    paths: Mapping[str, Path]
    ids: Mapping[str, IdPolicy]
    record_kinds: tuple[RecordKind, ...]
    relation_kinds: tuple[Mapping, ...]
    otto: Pin | None = None
    adapters: AdapterRegistration | None = None
    checks: CheckRegistration | None = None
    views: ViewRegistration | None = None
    skills: SkillConfig | None = None
    link_anchor_target_pattern: str | None = None
    issue_types: Mapping[str, str] = field(default_factory=lambda: DEFAULT_ISSUE_TYPES)
    board_types: Mapping[str, str] = field(default_factory=lambda: DEFAULT_BOARD_TYPES)
    check_policies: Mapping[str, CheckPolicy] = field(default_factory=lambda: MappingProxyType({}))
    transitions: TransitionRegistration | None = None
    # External issue endpoint (DS-2): the configured default repository
    # qualifies unqualified references, and a supplied inventory selects
    # closed mode. None inventory means open syntactic mode (no live fetch).
    issue_repository: str | None = None
    issue_inventory: tuple[str, ...] | None = None
    # The workspace's Deep Dive log (CL-4): the one open issue every role posts
    # its ``type: DEEP`` record to, written ``owner/repo#N``. ``None`` means the
    # workspace declares none, and a ``DEEP`` record is then refused rather than
    # guessed onto a role board.
    deep_dive_log: str | None = None
    dispatch: DispatchRegistration | None = None
    organisation: OrganisationSelection | None = None
    # The ``CATALOGUE_SKEW`` diagnostic of a read-only, declaration-only load that
    # tolerated a stale ``[organisation]`` pin; ``None`` whenever the pin matched.
    catalogue_skew: str | None = None
    settings: Mapping[str, EffectiveSetting] = field(default_factory=lambda: MappingProxyType({}))
    # The workspace's runtime need and its expected cadence (C8). Both are
    # declarative and cloud-free; the operator's host profile selects where
    # the work actually runs.
    runtime: RuntimeConfig = field(default_factory=RuntimeConfig)
    orchestration: OrchestrationConfig = field(default_factory=OrchestrationConfig)
    # The workspace-configured activation of the SW-6 planning auto-merge
    # effect (SW R1.6); default off, so absence preserves today's refusal.
    contribution: ContributionConfig = field(default_factory=ContributionConfig)
    # The declared comms lines and their assignment bindings (CL-1); empty for
    # a workspace that declares neither, which keeps today's behaviour.
    comms: CommsConfig = field(default_factory=CommsConfig)
    # The inherited check-in defaults and the schedules they resolve to (URS-1);
    # empty for a workspace that declares neither surface.
    schedules: ScheduleConfig = field(default_factory=ScheduleConfig)
    # The workspace's declared standing-permission ledger (SP-1): the path this
    # workspace enrols, or ``None`` to resolve the packaged nested-pyramid
    # defaults. Absence is the unenrolled case and changes nothing.
    permissions: str | None = None
    # The authoritative remote task events publish to (``[task_events]``);
    # ``None`` declares a single offline checkout that writes its local ref only.
    task_events_remote: str | None = "origin"
    # The repositories this workspace's fleet spans (WR-1), resolved into the
    # one registry in ``otto.repos``; empty when the workspace declares none.
    repositories: RepositoryRegistry = field(default_factory=RepositoryRegistry)
    surfaces: tuple[Surface, ...] = ()
    # The workspace's one pack selection (``[[packs]]``, PK-4a), in declared
    # order; order is never meaning, composition sorts by ``(kind, id)``.
    packs: tuple[PackSelection, ...] = ()
    # The workspace's local-accounting enrolment (CA-1a); ``None`` is the
    # unenrolled case, which keeps today's behaviour exactly.
    accounting: AccountingConfig | None = None

    def __post_init__(self):
        if self.issue_inventory is not None:
            object.__setattr__(self, "issue_inventory", tuple(self.issue_inventory))

    @property
    def issue_type_extensions(self) -> Mapping[str, str]:
        return MappingProxyType({name: description for name, description in self.issue_types.items()
                                 if name not in DEFAULT_ISSUE_TYPES})

    @property
    def board_type_extensions(self) -> Mapping[str, str]:
        return MappingProxyType({name: description for name, description in self.board_types.items()
                                 if name not in DEFAULT_BOARD_TYPES})


def parse_local_hook(value: str) -> str:
    """Return the bare export name named by a `local:<name>` declaration.

    The value is only inspected, never evaluated: anything other than the
    `local:` prefix followed by one bare identifier (not a keyword) is
    refused, including qualified names and expression-shaped strings.
    """
    if not isinstance(value, str) or not value.startswith("local:"):
        raise ValueError(f"local hook {value!r} must have the form 'local:<name>'")
    name = value[len("local:"):]
    if not name.isidentifier() or keyword.iskeyword(name):
        raise ValueError(
            f"local hook {value!r} must name one bare callable export; "
            "qualified names and expressions are not evaluated")
    return name


@dataclass(frozen=True)
class Workspace:
    """Resolved root, immutable declaration, and sorted discovered sources.

    Paths in config.paths are resolved absolute paths. The absence of
    pack_templates means the package default (owned by the template loader).
    Sources retain root-relative authored paths, including contained aliases.
    """
    root: Path
    config: WorkspaceConfig
    source_map: DeclarationSourceMap
    sources: Mapping[str, tuple[str, ...]]
    _module: ModuleType | None = field(default=None, repr=False, compare=False)
    _declared_provider: object = field(default=None, init=False, repr=False, compare=False)
    _adapter_input_reads: Mapping = field(default_factory=dict, init=False, repr=False, compare=False)
    _registration_input_reads: Mapping = field(default_factory=dict, init=False, repr=False, compare=False)
    skill_config: SkillConfig = field(init=False, repr=False)

    def __post_init__(self):
        # Loaded declarations already contain the resolved value. Preserve the
        # positional constructor for callers assembling a workspace directly.
        resolved = self.config.skills
        if resolved is None:
            resolved = SkillConfig(
                self.config.skill_namespace,
                self.config.paths["agent"].relative_to(self.root),
                self.config.paths["skills_output"].relative_to(self.root),
                workspace_name=self.config.name,
                declared_pin=((self.config.otto.commit, self.config.otto.tag)
                              if self.config.otto else None),
            )
        object.__setattr__(self, "skill_config", resolved)

    @property
    def name(self) -> str:
        return self.config.name

    @property
    def skill_namespace(self) -> str:
        return self.config.skill_namespace

    @property
    def paths(self) -> Mapping[str, Path]:
        return self.config.paths

    @property
    def ids(self) -> Mapping[str, IdPolicy]:
        return self.config.ids

    @property
    def record_kinds(self) -> tuple[RecordKind, ...]:
        return self.config.record_kinds

    @property
    def relation_kinds(self) -> tuple[Mapping, ...]:
        return self.config.relation_kinds

    @property
    def runtime(self) -> RuntimeConfig:
        return self.config.runtime

    @property
    def repositories(self) -> RepositoryRegistry:
        return self.config.repositories

    @property
    def orchestration(self) -> OrchestrationConfig:
        return self.config.orchestration

    @property
    def contribution(self) -> ContributionConfig:
        return self.config.contribution

    @property
    def issue_repository(self) -> str | None:
        return self.config.issue_repository

    @property
    def issue_inventory(self) -> tuple[str, ...] | None:
        return self.config.issue_inventory

    @property
    def accounting(self) -> AccountingConfig | None:
        return self.config.accounting

    def export(self, name: str, *, declaration: KeyPath) -> Callable:
        """Resolve a callable in the already loaded, explicitly named module."""
        try:
            value = getattr(self._module, name, None)
        except Exception as exc:
            module = self.config.adapters.module if self.config.adapters else ''
            raise self.source_map.error(declaration, f"cannot load adapter {module}: {exc}") from exc
        if not callable(value):
            raise self.source_map.error(declaration,
                                        f"adapter export {name!r} is missing or not callable")
        return value

    def local_hook(self, value: str, *, declaration: KeyPath) -> Callable:
        """Resolve a `local:<name>` hook to a callable of the loaded module.

        Only the named bare export of the already-loaded workspace module is
        resolved; the declaration value is never evaluated and no module is
        imported from it. An invalid, missing or non-callable name fails
        closed with a located refusal at the declaration, never a pass.
        """
        try:
            name = parse_local_hook(value)
        except ValueError as exc:
            raise self.source_map.error(declaration, str(exc)) from exc
        if self._module is None:
            raise self.source_map.error(
                declaration,
                f"local hook {value!r} cannot resolve: no workspace module is loaded")
        try:
            hook = getattr(self._module, name, None)
        except Exception as exc:
            raise self.source_map.error(
                declaration, f"local hook {value!r} cannot resolve: {exc}") from exc
        if not callable(hook):
            raise self.source_map.error(
                declaration,
                f"local hook {value!r} does not name a callable export of the workspace module")
        return hook


def _freeze(value):
    if isinstance(value, dict):
        return MappingProxyType({key: _freeze(item) for key, item in value.items()})
    if isinstance(value, list):
        return tuple(_freeze(item) for item in value)
    return value


def _path_reason(value: str, *, allow_dot: bool) -> str | None:
    if not value.strip():
        return "empty path"
    if value.startswith("/") or re.match(r"^[A-Za-z]:", value):
        return "absolute paths are not allowed"
    if "\\" in value:
        return "backslashes are not allowed"
    if _CONTROL.search(value):
        return "control characters are not allowed"
    if ".." in value.split("/"):
        return "parent components are not allowed"
    if not allow_dot and all(part in {"", "."} for part in value.split("/")):
        return "must name a path below the root"
    return None


def _portable_skill_name(value: str, field_name: str) -> str:
    """TOML-only filename safety; direct SkillConfig callers keep their grammar."""
    _single_name(value, field_name)
    # A declaration is portable across checkout hosts, including Windows.
    # Do not accept a name that aliases a device or loses a trailing character.
    device = value.split(".", 1)[0].rstrip(" ")
    if (not value.strip() or value.endswith((".", " "))
            or re.fullmatch(r"(?:CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|COM[1-9¹²³]|LPT[1-9¹²³])",
                            device, re.IGNORECASE)):
        raise ValueError(f"{field_name} must be a nonempty portable filename or prefix")
    return value


def _read_error(source: DeclarationSourceMap, key: KeyPath, path: str,
                exc: BaseException) -> LocatedError:
    return source.error(key, f"cannot read {path}: {getattr(exc, 'strerror', None) or exc}")


def _inside(root: Path, path: Path, *, source: DeclarationSourceMap,
            key: KeyPath, label: str, output: bool = False) -> Path:
    """Check resolved containment and dangling aliases, with strict output paths."""
    try:
        for parent in reversed((path, *path.parents)):
            if parent == root or root not in parent.parents:
                continue
            if parent.is_symlink():
                if output:
                    raise source.error(key, f"{label} must not be or pass through a symlink")
                resolved = parent.resolve(strict=False)
                if not resolved.is_relative_to(root):
                    raise source.error(key, f"{label} must resolve inside the workspace root")
                # Do not silently treat dangling aliases as absent optional paths.
                try:
                    parent.stat()
                except OSError as exc:
                    raise _read_error(source, key, parent.relative_to(root).as_posix(), exc) from exc
        resolved = path.resolve(strict=False)
        if not resolved.is_relative_to(root):
            raise source.error(key, f"{label} must resolve inside the workspace root")
        return resolved
    except (OSError, RuntimeError) as exc:
        raise _read_error(source, key, str(path), exc) from exc


def _directory(root: Path, path: Path, *, required: bool,
               source: DeclarationSourceMap, key: KeyPath, label: str):
    try:
        mode = path.stat().st_mode
    except FileNotFoundError:
        if required:
            raise source.error(key, f"{label} must name a directory") from None
        return
    except OSError as exc:
        raise _read_error(source, key, path.relative_to(root).as_posix(), exc) from exc
    if not stat.S_ISDIR(mode):
        raise source.error(key, f"{label} must name a directory")
    try:
        # Probe the directory without creating it or treating permission
        # failures as empty inventories (Path.glob can suppress such errors).
        with os.scandir(path) as entries:
            next(entries, None)
    except OSError as exc:
        raise _read_error(source, key, path.relative_to(root).as_posix(), exc) from exc


def organisation_declarations(bundle) -> dict:
    """The declarations a selected organisation contributes as defaults.

    Every declaration fragment the organisation ships is collected here — the
    same bytes a fresh creation writes into ``otto.toml`` — and the base record
    kinds those fragments depend on are resolved from the organisation's
    starter declaration, so a later selection composes the same operating model
    fresh creation writes instead of an empty skeleton. Compact kinds merge by
    name (an entry the workspace authors wins); relation kinds merge by name
    (authored entries first); every other section is a default the workspace may
    override.
    """
    merged: dict = {}
    for fragment in bundle.entry.declarations:
        text = bundle.contents.get(fragment)
        if text is None:
            continue
        for section, value in tomllib.loads(text).items():
            if section == "kinds":
                bucket = merged.setdefault("kinds", {})
                for name, declaration in value.items():
                    bucket.setdefault(name, declaration)
            elif section == "relation_kinds":
                bucket = merged.setdefault("relation_kinds", [])
                known = {entry.get("name") for entry in bucket}
                for declaration in value:
                    if declaration.get("name") not in known:
                        bucket.append(declaration)
                        known.add(declaration.get("name"))
            else:
                merged.setdefault(section, value)
    _resolve_dependent_base_kinds(merged, bundle)
    return merged


def _resolve_dependent_base_kinds(declarations: dict, bundle) -> None:
    """Add the base record kinds a fragment's relations depend on.

    A fragment (``templates/delivery/declarations.toml``) names base kinds such
    as ``project`` in its relations without declaring them; the kind lives in
    the organisation's starter declaration, which a fresh creation keeps. Adding
    the referenced base kinds here keeps a later selection's inventory equal to a
    fresh creation's instead of leaving a dangling relation.
    """
    relations = declarations.get("relation_kinds")
    if not relations:
        return
    starter = bundle.contents.get("starter/otto.toml")
    if starter is None:
        return
    base = tomllib.loads(starter).get("kinds")
    if not isinstance(base, dict):
        return
    kinds = declarations.setdefault("kinds", {})
    for relation in relations:
        for referenced in (*relation.get("sources", []), *relation.get("targets", [])):
            if referenced not in kinds and referenced in base:
                kinds[referenced] = base[referenced]


def organisation_default_kinds(bundle) -> frozenset[str]:
    """Compact kinds an organisation declares as defaults.

    These are defaults, not authored policy: an explicit ``[[record_kinds]]``
    schema in the workspace replaces them atomically.
    """
    return frozenset(organisation_declarations(bundle).get("kinds", {}))


def organisation_default_relations(bundle) -> frozenset[str]:
    """Relation kinds an organisation declares as defaults.

    These are the same defaults as the compact kinds and go with them: an
    explicit legacy schema that drops the kinds must drop the relations too, or
    a composed relation names a kind the surviving schema does not declare.
    """
    declarations = organisation_declarations(bundle).get("relation_kinds", ())
    return frozenset(entry.get("name") for entry in declarations
                     if isinstance(entry, dict))


def compose_organisation_declarations(data: dict, bundle) -> dict:
    """Layer the selected organisation's declarations beneath the workspace's.

    The result is the single effective model read by discovery, check runs and
    upgrade, so a workspace that selects an organisation later resolves the
    same record inventory a fresh creation wrote instead of an empty skeleton.
    A malformed authored value is left untouched for the existing validators to
    refuse at its own line.
    """
    declarations = organisation_declarations(bundle)
    if not declarations:
        return data
    composed = dict(data)
    fragment_kinds = declarations.get("kinds")
    if fragment_kinds:
        authored = composed.get("kinds")
        if authored is None:
            composed["kinds"] = dict(fragment_kinds)
        elif isinstance(authored, dict):
            composed["kinds"] = {**fragment_kinds, **authored}
    fragment_relations = declarations.get("relation_kinds")
    if fragment_relations:
        authored = composed.get("relation_kinds")
        if authored is None:
            composed["relation_kinds"] = list(fragment_relations)
        elif isinstance(authored, list):
            named = {entry.get("name") for entry in authored if isinstance(entry, dict)}
            composed["relation_kinds"] = [
                *authored,
                *(entry for entry in fragment_relations if entry.get("name") not in named)]
    fragment_role = declarations.get("role")
    if isinstance(fragment_role, Mapping):
        composed["role"] = _compose_role_defaults(fragment_role, composed.get("role"))
    for section, value in declarations.items():
        if section not in ("kinds", "relation_kinds", "role"):
            composed.setdefault(section, value)
    return composed


def _compose_role_defaults(fragment: Mapping, authored) -> dict:
    """Compose ``[role.<id>]`` defaults by role ID, then by named row.

    A template ships a role's inherited check-in defaults once and every
    workspace that binds the role inherits the same rows; a workspace that names
    the same role adds or overrides only what it writes, so one role's delta
    never shadows a sibling's rows. ``check_ins`` compose by name and then by
    field — an authored check-in names only the fields it moves and keeps the
    inherited clock or message it does not — and ``lines`` compose by name, a
    fragment line with an unclaimed name being inherited. Every other key the
    authored body names wins whole. An authored value that is not a table is
    left untouched for the existing validators to refuse at its own line.
    """
    if authored is None:
        return {name: dict(body) if isinstance(body, Mapping) else body
                for name, body in fragment.items()}
    if not isinstance(authored, Mapping):
        return authored
    merged: dict = {name: dict(body) if isinstance(body, Mapping) else body
                    for name, body in fragment.items()}
    for name, body in authored.items():
        inherited = merged.get(name)
        if isinstance(inherited, Mapping) and isinstance(body, Mapping):
            merged[name] = _compose_role_body(inherited, body)
        else:
            merged[name] = body
    return merged


def _compose_role_body(fragment: Mapping, authored: Mapping) -> dict:
    """Merge one role: authored fields win, named rows compose by name."""
    merged = dict(fragment)
    for key, value in authored.items():
        if key == "check_ins" and isinstance(value, Mapping) \
                and isinstance(merged.get(key), Mapping):
            inherited = merged[key]
            composed_ins = dict(inherited)
            for name, body in value.items():
                base = inherited.get(name)
                composed_ins[name] = (_compose_check_in(base, body)
                                      if isinstance(base, Mapping)
                                      and isinstance(body, Mapping) else body)
            merged[key] = composed_ins
        elif key == "lines" and isinstance(value, list) \
                and isinstance(merged.get(key), list):
            claimed = {row.get("name") for row in value if isinstance(row, Mapping)}
            merged[key] = [
                *value,
                *(row for row in merged[key]
                  if not isinstance(row, Mapping) or row.get("name") not in claimed)]
        else:
            merged[key] = value
    return merged


def _compose_check_in(fragment: Mapping, authored: Mapping) -> dict:
    """Merge one inherited check-in: authored fields win, the clock stays atomic.

    An authored check-in names only the fields it moves. When it names a clock
    the inherited selector is dropped rather than kept beside it, so a moved
    ``cron`` never leaves a stale ``at`` or ``interval`` behind — the one atomic
    choice the resolver and ``otto check`` both enforce.
    """
    merged = {**fragment, **authored}
    if any(name in authored for name in CHECK_IN_CLOCKS):
        for name in CHECK_IN_CLOCKS:
            if name not in authored:
                merged.pop(name, None)
    return merged


class WorkspaceReader:
    def __init__(self, root: Path, data: dict, source: DeclarationSourceMap, *,
                 allow_catalogue_skew: bool = False):
        self.root, self.data, self.source = root, data, source
        self.allow_catalogue_skew = allow_catalogue_skew
        self._catalogue_skew: str | None = None
        self._record_schema_verified = False
        self._origins: dict[KeyPath, KeyPath] = {}
        self._kind_labels: dict[str, str] = {}
        self._inherited_kind_roots: frozenset[str] = frozenset()

    def fail(self, key: KeyPath, message: str):
        raise self.source.error(key, message)

    def label(self, key: KeyPath) -> str:
        for size in range(len(key), 0, -1):
            if key[:size] in self._origins:
                key = self._origins[key[:size]] + key[size:]
                break
        return ".".join(str(part) for part in key if not isinstance(part, int)) or "otto.toml"

    def walk(self, value, grammar, key: KeyPath):
        """Run the one structural walker; raise the first refusal it reports."""
        value, errors = check(value, grammar, key=key, source=self.source,
                              label=self.label)
        if errors:
            raise errors[0]
        return value

    def table(self, value, key: KeyPath, allowed=None, required=()) -> dict:
        fields = tuple(allowed) if allowed is not None else ((GRAMMAR_WILDCARD, F("value")),)
        return self.walk(value, Shape(fields, tuple(required)), key)

    def tables(self, value, key: KeyPath) -> list[dict]:
        self.walk(value, F("array", items=Shape(((GRAMMAR_WILDCARD, F("value")),))), key)
        return value

    def string(self, value, key: KeyPath, *, nonempty: bool = True) -> str:
        return self.walk(value, F("str", nonempty=nonempty), key)

    def strings(self, value, key: KeyPath, *, nonempty: bool = True) -> tuple[str, ...]:
        return self.walk(value, F("array", nonempty=nonempty), key)

    def boolean(self, value, key: KeyPath) -> bool:
        return self.walk(value, F("bool"), key)

    def path(self, value, key: KeyPath, *, output=False, allow_dot=True) -> Path:
        value = self.string(value, key)
        label = self.label(key)
        if _path_reason(value, allow_dot=allow_dot):
            self.fail(key, f"{label} must resolve inside the workspace root")
        return _inside(self.root, self.root / value, source=self.source,
                       key=key, label=label, output=output)

    def compact_kinds(self, data: dict, *, inherited: frozenset[str] = frozenset(),
                      inherited_relations: frozenset[str] = frozenset(),
                      authored_schema: bool = False,
                      authored_relations: frozenset[str] = frozenset()) -> dict:
        """Expand the compact spelling once, before the existing validators.

        Retain authored locations for every derived field. Neither discovery
        nor downstream consumers need a second record or identity model.

        ``inherited`` names the compact kinds an organisation's own declaration
        fragments supply as defaults, and ``inherited_relations`` the relation
        kinds supplied beside them. Adopting such an organisation while keeping
        an explicit legacy ``[[record_kinds]]`` + ``[ids.*]`` schema replaces
        those composed defaults as one unit — the compact kinds, the relations
        that run between them, and the ids and paths derived from them — so the
        explicit schema stands alone instead of failing as a mixed dialect or
        leaving a relation that names a kind it does not declare.

        The replacement is exactly for the composed defaults: a workspace that
        authors a compact ``[kinds]`` of its own beside an explicit schema
        (``authored_schema``) is still refused, and a relation it authors
        itself survives even when its name collides with a default.
        """
        if "kinds" not in data:
            return data
        raw = self.table(data["kinds"], ("kinds",))
        explicit = "record_kinds" in data and "ids" in data
        if explicit and set(raw) and not authored_schema:
            # Every kind here is the organisation's own composed default, not
            # the workspace's: drop them as one unit, and stop claiming their
            # folders — a root the surviving schema names is the workspace's own
            # and still owes its directory. A relation the workspace authored
            # itself is kept even when its name collides with a default.
            self._inherited_kind_roots = frozenset()
            dropped = {key: value for key, value in data.items() if key != "kinds"}
            relations = dropped.get("relation_kinds")
            if isinstance(relations, list):
                kept = [entry for entry in relations
                        if not (isinstance(entry, dict)
                                and entry.get("name") in inherited_relations
                                and entry.get("name") not in authored_relations)]
                if kept:
                    dropped["relation_kinds"] = kept
                else:
                    dropped.pop("relation_kinds")
            return dropped
        for legacy in ("record_kinds", "ids"):
            if legacy in data:
                self.fail((legacy,), f"kinds cannot be combined with {legacy}")
        paths = dict(self.table(data.get("paths", {}), ("paths",)))
        records, ids = [], {}
        locations = dict(self.source.locations)

        def alias(target: KeyPath, authored: KeyPath):
            self._origins[target] = authored
            locations[target] = self.source.line(authored)
            for key, line in self.source.locations.items():
                if key[:len(authored)] == authored:
                    locations[target + key[len(authored):]] = line

        for name, value in raw.items():
            key = ("kinds", name)
            if not _NAME.fullmatch(name):
                self.fail(key, f"invalid record kind name {name!r}; expected lowercase kebab-case")
            self.table(value, key, {"name", "folder", "files", "reader", "pack", "id", "fields", "unset"}, ("name",))
            label = self.string(value["name"], key + ("name",))
            if label != label.strip() or _CONTROL.search(label):
                self.fail(key + ("name",), f"{self.label(key)}.name must be a trimmed single-line name")
            folder = "folder" in value
            if folder == ("files" in value):
                self.fail(key + (("files",) if folder else ()),
                          f"kind {name} requires exactly one of folder or files")
            location = key + ("folder" if folder else "files",)
            # Internal path keys cannot collide with reserved skill/pipeline
            # paths, even when a workspace declares a kind named 'agent'.
            root = f"kinds.{name}"
            if root in paths:
                self.fail(("paths", root), f"path {root!r} is reserved for compact kind {name}")
            paths[root] = value["folder"] if folder else "."
            reader = value.get("reader", "headers")
            policy = self.table(value.get("id", {}), key + ("id",),
                                {"policy", "source", "pattern"})
            ids[name] = {"policy": "slug",
                         "source": "adapter" if reader == "adapter" else "parent" if folder else "stem",
                         **policy}
            record_key = ("record_kinds", len(records))
            normalized = {"name": name, "root": root,
                          "files": ["*/plan.md"] if folder else value["files"],
                          "reader": reader, "pack": value.get("pack", folder)}
            if "fields" in value:
                normalized["fields"] = value["fields"]
            if "unset" in value:
                normalized["unset"] = value["unset"]
            records.append(normalized)
            self._kind_labels[name] = label
            alias(record_key, key)
            alias(record_key + ("name",), key)
            alias(record_key + ("root",), location)
            alias(record_key + ("files",), location)
            if "fields" in value:
                alias(record_key + ("fields",), key + ("fields",))
            if "unset" in value:
                alias(record_key + ("unset",), key + ("unset",))
            alias(("paths", root), location)
            alias(("ids", name), key + ("id",))
        self.source = DeclarationSourceMap(self.source.path, MappingProxyType(locations))
        self.data = {**data, "paths": paths, "record_kinds": records, "ids": ids}
        del self.data["kinds"]
        return self.data

    def field_bindings(self, raw, key: KeyPath) -> tuple[FieldBinding, ...]:
        """Parse one kind's declared header fields (DS-2, both config forms)."""
        table = self.table(raw, key)
        result = []
        for name, value in table.items():
            where = key + (name,)
            if (not isinstance(name, str) or not name.strip() or name != name.strip()
                    or "\n" in name or "\r" in name or _CONTROL.search(name)
                    or "*" in name or ":" in name):
                self.fail(where, f"invalid declared field name {name!r}")
            binding_table = self.table(value, where, {
                "type", "required", "allow_empty", "one_of", "ref", "relation",
                "role", "many", "date_role", "categories"})
            declared_type = None
            if "type" in binding_table:
                declared_type = self.string(binding_table["type"], where + ("type",), nonempty=False)
                if declared_type not in ("text", "one_of", "date", "date-range", "url", "ref", "lifecycle"):
                    self.fail(where + ("type",),
                              f"unknown field type {declared_type!r} for field {name!r}")
            required = self.boolean(binding_table.get("required", False), where + ("required",)) \
                if "required" in binding_table else False
            allow_empty = self.boolean(binding_table.get("allow_empty", False), where + ("allow_empty",)) \
                if "allow_empty" in binding_table else False
            many = self.boolean(binding_table.get("many", False), where + ("many",)) \
                if "many" in binding_table else False
            one_of = ()
            if "one_of" in binding_table:
                one_of = self.strings(binding_table["one_of"], where + ("one_of",))
                if not one_of:
                    self.fail(where + ("one_of",), f"field {name!r} one_of must be nonempty")
                if len(set(one_of)) != len(one_of):
                    self.fail(where + ("one_of",), f"field {name!r} one_of repeats a value")
            ref = self.string(binding_table["ref"], where + ("ref",), nonempty=False) \
                if "ref" in binding_table else None
            relation = self.string(binding_table["relation"], where + ("relation",), nonempty=False) \
                if "relation" in binding_table else None
            role = self.string(binding_table["role"], where + ("role",), nonempty=False) \
                if "role" in binding_table else None
            date_role = self.string(binding_table["date_role"], where + ("date_role",), nonempty=False) \
                if "date_role" in binding_table else None
            categories = {}
            if "categories" in binding_table:
                raw_categories = self.table(binding_table["categories"], where + ("categories",))
                for word, category in raw_categories.items():
                    cat_where = where + ("categories", word)
                    if not isinstance(word, str) or not word.strip():
                        self.fail(cat_where, f"field {name!r} categories need nonempty state words")
                    category = self.string(category, cat_where, nonempty=False)
                    if category not in CATEGORIES:
                        self.fail(cat_where,
                                  f"field {name!r} category {category!r} is not one of {', '.join(CATEGORIES)}")
                    categories[word] = category
            if declared_type is None:
                if ref is not None:
                    declared_type = "ref"
                elif "one_of" in binding_table:
                    declared_type = "one_of"
                elif categories:
                    declared_type = "lifecycle"
                elif date_role is not None:
                    declared_type = "date"
                else:
                    declared_type = "text"
            # Closed per-type key discipline.
            if declared_type != "one_of" and one_of:
                self.fail(where + ("one_of",), f"one_of is only valid for one_of field {name!r}")
            if declared_type == "one_of" and not one_of:
                self.fail(where, f"one_of field {name!r} requires one_of values")
            if declared_type == "ref":
                if not ref:
                    self.fail(where, f"ref field {name!r} requires ref (the target kind, or 'issue')")
            elif ref is not None or relation is not None or role is not None or many:
                self.fail(where, f"ref/relation/role/many are only valid for ref field {name!r}")
            if relation is not None and declared_type != "ref":
                self.fail(where + ("relation",), f"relation is only valid for ref field {name!r}")
            if declared_type == "lifecycle":
                if not categories:
                    self.fail(where, f"lifecycle field {name!r} requires a nonempty categories map")
            elif categories:
                self.fail(where + ("categories",), f"categories is only valid for lifecycle field {name!r}")
            if declared_type == "date":
                if date_role is None:
                    self.fail(where, f"date field {name!r} requires date_role ({', '.join(DATE_ROLES)})")
                if date_role not in DATE_ROLES:
                    self.fail(where + ("date_role",),
                              f"date field {name!r} date_role {date_role!r} is not one of {', '.join(DATE_ROLES)}")
            elif declared_type == "date-range":
                if date_role is not None:
                    self.fail(where + ("date_role",),
                              f"date-range field {name!r} provides starts and ends; date_role is not declared")
            elif date_role is not None:
                self.fail(where + ("date_role",), f"date_role is only valid for date field {name!r}")
            if many and declared_type != "ref":
                self.fail(where + ("many",), f"many is only valid for ref field {name!r}")
            result.append(FieldBinding(name, declared_type, required, allow_empty, one_of,
                                       ref, relation, role, many, date_role, categories))
        return tuple(result)

    def records(self, raw) -> tuple[RecordKind, ...]:
        result = []
        seen = set()
        for i, value in enumerate(self.tables(raw, ("record_kinds",))):
            key = ("record_kinds", i)
            self.table(value, key, {"name", "root", "files", "reader", "pack", "fields", "unset"},
                       ("name", "root", "files", "reader"))
            name = self.string(value["name"], key + ("name",))
            if not _NAME.fullmatch(name):
                self.fail(key + ("name",),
                          f"invalid record kind name {name!r}; expected lowercase kebab-case")
            if name in seen:
                self.fail(key + ("name",), f"duplicate record kind {name!r}")
            seen.add(name)
            root = self.string(value["root"], key + ("root",))
            files = self.strings(value["files"], key + ("files",), nonempty=False)
            if not files:
                self.fail(key + ("files",), f"record kind {name} requires at least one source pattern")
            for j, pattern in enumerate(files):
                reason = _path_reason(pattern, allow_dot=False)
                if reason is None and any("**" in part and part != "**" for part in pattern.split("/")):
                    reason = "'**' must be a complete path component"
                if reason:
                    self.fail(key + ("files", j), f"invalid source pattern {pattern!r}: {reason}")
            reader = self.string(value["reader"], key + ("reader",), nonempty=False)
            if reader not in {"headers", "frontmatter", "adapter"}:
                self.fail(key + ("reader",),
                          f"unknown reader {reader!r}; expected headers, frontmatter or adapter")
            pack = self.boolean(value.get("pack", False), key + ("pack",))
            bindings = self.field_bindings(value.get("fields", {}), key + ("fields",))
            unset = self.string(value["unset"], key + ("unset",)) if "unset" in value else None
            if unset is not None and ("\n" in unset or "\r" in unset):
                self.fail(key + ("unset",), f"record kind {name} unset word must be one line")
            result.append(RecordKind(name, root, tuple(dict.fromkeys(files)), reader, pack,
                                     self._kind_labels.get(name), bindings, unset))
        return tuple(result)

    def bind_field_references(self, kinds, relations) -> None:
        """Cross-check declared refs/relations against kinds and relation kinds."""
        known = {kind.name for kind in kinds} | {"issue"}
        declared = {}
        for i, raw in enumerate(relations):
            declared[raw["name"]] = (i, raw)
        for kind in kinds:
            for binding in kind.fields:
                where = ("record_kinds", [k.name for k in kinds].index(kind.name), "fields", binding.name)
                if binding.type != "ref":
                    continue
                if binding.ref not in known:
                    self.fail(where + ("ref",),
                              f"field {binding.name!r} of kind {kind.name!r} references unknown kind {binding.ref!r}")
                if binding.relation is None:
                    if binding.role is not None:
                        self.fail(where + ("role",),
                                  f"field {binding.name!r} declares a role without a relation")
                    continue
                if binding.relation not in declared:
                    self.fail(where + ("relation",),
                              f"field {binding.name!r} names unknown relation kind {binding.relation!r}")
                _, raw = declared[binding.relation]
                if kind.name not in raw.get("sources", ()) or binding.ref not in raw.get("targets", ()):
                    self.fail(where + ("relation",),
                              f"relation {binding.relation!r} does not run from {kind.name!r} to {binding.ref!r}")
                if binding.role is not None and binding.role not in raw.get("roles", ()):
                    self.fail(where + ("role",),
                              f"relation {binding.relation!r} has no role {binding.role!r}")

    def ids(self, raw, kinds: tuple[RecordKind, ...]) -> Mapping[str, IdPolicy]:
        self.table(raw, ("ids",))
        known = {kind.name: kind for kind in kinds}
        policies = {}
        for name, value in raw.items():
            key = ("ids", name)
            if name not in known:
                self.fail(key, f"ID policy names unknown kind {name!r}")
            self.table(value, key, {"policy", "source", "pattern"}, ("policy", "source"))
            policy = self.string(value["policy"], key + ("policy",), nonempty=False)
            if policy not in ID_PRESETS:
                self.fail(key + ("policy",), f"unknown ID policy {policy!r}")
            source = self.string(value["source"], key + ("source",), nonempty=False)
            if source not in ID_SOURCES:
                self.fail(key + ("source",),
                          f"unknown ID source {source!r}; expected {', '.join(ID_SOURCES)}")
            reader = known[name].reader
            if (source == "adapter") != (reader == "adapter"):
                self.fail(key + ("source",),
                          f"ID source {source!r} is incompatible with reader {reader!r}")
            pattern = None
            if policy == "regex":
                self.table(value, key, required=("pattern",))
                pattern = self.string(value["pattern"], key + ("pattern",), nonempty=False)
                try:
                    re.compile(pattern)
                except re.error as exc:
                    self.fail(key + ("pattern",), f"invalid ID regex for {name}: {exc}")
            elif "pattern" in value:
                self.fail(key + ("pattern",), "pattern is only valid for regex ID policy")
            policies[name] = IdPolicy(policy, source, pattern)
        for index, kind in enumerate(kinds):
            if kind.name not in policies:
                self.fail(("record_kinds", index, "name"), f"missing ID policy for kind {kind.name}")
        return MappingProxyType(policies)

    def relations(self, raw) -> tuple[Mapping, ...]:
        """Check the closed declaration structure; OT-8 binds its semantics."""
        result = []
        for i, value in enumerate(self.tables(raw, ("relation_kinds",))):
            key = ("relation_kinds", i)
            self.table(value, key,
                       {"name", "sources", "targets", "roles", "per_source", "per_target", "by_role"},
                       ("name", "sources", "targets", "roles"))
            self.string(value["name"], key + ("name",))
            for name in ("sources", "targets", "roles"):
                self.strings(value[name], key + (name,))
            for name in ("per_source", "per_target"):
                if name in value:
                    self.string(value[name], key + (name,))
            if "by_role" in value:
                by_role = self.table(value["by_role"], key + ("by_role",))
                for role, rule in by_role.items():
                    role_key = key + ("by_role", role)
                    self.string(role, role_key)
                    self.table(rule, role_key, {"per_source", "per_target"})
                    for name, token in rule.items():
                        self.string(token, role_key + (name,))
            result.append(_freeze(value))
        return tuple(result)

    def pin(self, raw) -> Pin:
        key = ("otto",)
        self.table(raw, key, {"commit", "tag"})
        if "tag" in raw and "commit" not in raw:
            self.fail(key + ("tag",), "otto.tag requires otto.commit")
        self.table(raw, key, required=("commit",))
        commit = self.string(raw["commit"], key + ("commit",), nonempty=False)
        if not re.fullmatch(r"[0-9a-f]{40}", commit):
            self.fail(key + ("commit",), "otto.commit must be 40 lowercase hex characters")
        tag = None
        if "tag" in raw:
            tag = self.string(raw["tag"], key + ("tag",), nonempty=False)
            if not tag.strip():
                self.fail(key + ("tag",), "otto.tag must be nonempty")
        return Pin(commit, tag)

    def organisation(self, raw, bundle):
        from .core.engine_seams import compose_selections, organisation_bundle, same_record_schema

        key = ("organisation",)
        fields = ("name", "version", "sha256")
        self.table(raw, key, (*fields, "overrides"), fields)
        name = self.string(raw["name"], key + ("name",))
        try:
            # The template is resolved from the workspace's effective ``[[packs]]``
            # selection — the same composition every other reader consumes — so a
            # selected ``git`` or ``local`` pack's template loads exactly like a
            # wheel one, and a deselected or removed pack's template is refused.
            bundle = bundle or organisation_bundle(
                name, packs=compose_selections(
                    self.root, self.packs_declaration(self.data.get("packs"))))
            selected = bundle.selection
        except (OSError, ValueError) as exc:
            self.fail(key + ("name",), str(exc))
        skewed, verified = [], True
        for field in fields:
            value = self.string(raw[field], key + (field,))
            installed = getattr(selected, field)
            if value == installed:
                continue
            # Only a well-formed stale pin is skew; a mistyped digest stays refused.
            if not (self.allow_catalogue_skew
                    and (field == "version" or field == "sha256" and _SHA256.fullmatch(value))):
                self.fail(key + (field,), f"organisation {name!r} {field} {_CATALOGUE_MISMATCH}")
            skewed.append(f"{field} differs from installed otto "
                          f"(declared {value[:8]}, installed {installed[:8]})")
            verified = verified and field == "sha256" and same_record_schema(value, bundle)
        if skewed:
            self._catalogue_skew = (f"{CATALOGUE_SKEW}: organisation {name!r} catalogue "
                                    + "; ".join(skewed))
            self._record_schema_verified = verified
        overrides = self.table(raw.get("overrides", {}), key + ("overrides",))
        try:
            settings = bundle.resolve_settings(overrides)
        except ValueError as exc:
            self.fail(key + ("overrides",), str(exc))
        return bundle, settings

    def overlay_bindings(self, raw, bundle, source_root: Path):
        """Named additive overlays over known upstream guidance documents.

        An overlay appends workspace guidance to one packaged document. It is
        additive by construction, so it never consumes the narrow
        ``replaceable`` whitelist, and its target must be a document the
        installed catalogue actually ships: a target that disappeared with a
        pin (an orphan) is refused instead of silently composing nothing.

        ``source_root`` is the guidance tree: an overlay source is a fragment,
        not a discovered document, so keeping it outside avoids a second
        identity for the same bytes.
        """
        table = self.table(raw, ("guidance", "overlays"))
        shipped = None
        if bundle is not None:
            shipped = {relative[len("guidance/"):-len(".md")] for relative in bundle.contents
                       if relative.startswith("guidance/") and relative.endswith(".md")}
        bindings = []
        for name, value in table.items():
            key = ("guidance", "overlays", name)
            if not _NAME.fullmatch(name):
                self.fail(key, f"invalid overlay name {name!r}; expected lowercase kebab-case")
            entry = self.table(value, key, {"target", "source"}, ("target", "source"))
            target = self.string(entry["target"], key + ("target",))
            relative = target[len("otto:"):] if target.startswith("otto:") else ""
            if relative.endswith(".md"):
                relative = relative[:-len(".md")]
            parts = Path(relative).parts
            if not relative or not all(_NAME.fullmatch(part) for part in parts):
                self.fail(key + ("target",),
                          f"overlay {name!r} must target a packaged guidance document "
                          "ID such as 'otto:workstreams/plan'")
            if shipped is not None:
                if relative not in shipped:
                    self.fail(key + ("target",),
                              f"overlay {name!r} is an orphan: {target!r} is not shipped by "
                              f"organisation {bundle.selection.name!r}@{bundle.selection.version}")
            else:
                self.upstream_document(relative, key + ("target",), name)
            source = self.path(entry["source"], key + ("source",), allow_dot=False)
            if source.suffix != ".md" or source.is_symlink() or not source.is_file():
                self.fail(key + ("source",),
                          f"overlay {name!r} source must be an authored Markdown file")
            if source.is_relative_to(source_root):
                self.fail(key + ("source",),
                          f"overlay {name!r} source must sit outside the guidance source root "
                          f"{source_root.name!r}: it is a fragment, not a document")
            bindings.append((name, target, Path(self.string(entry["source"], key + ("source",))).as_posix()))
        return tuple(sorted(bindings))

    def upstream_document(self, relative: str, key: KeyPath, name: str) -> None:
        """Prove a packaged guidance document exists without a catalogue entry."""
        from .core.resources import PACKAGE_ROOT

        candidate = PACKAGE_ROOT / "guidance" / f"{relative}.md"
        if candidate.is_symlink() or not candidate.is_file():
            self.fail(key, f"overlay {name!r} is an orphan: 'otto:{relative}' is not shipped")

    def export_name(self, value, key: KeyPath) -> str:
        name = self.string(value, key, nonempty=False)
        if not name.isidentifier() or keyword.iskeyword(name):
            self.fail(key, f"adapter export name {name!r} must be a bare identifier")
        return name

    def registrations(self, kinds):
        data = self.data
        if "delivery" in data:
            from .core.delivery import validate_planning_trust
            try:
                validate_planning_trust(data["delivery"])
            except ValueError as exc:
                self.fail(("delivery",), str(exc))
        adapters = checks = views = transitions = None
        adapter_path = None
        if "adapters" in data:
            key = ("adapters",)
            raw = self.table(data["adapters"], key, {"module", "records", "tables", "grandfather"})
            if "grandfather" in raw and "tables" not in raw:
                self.fail(key + ("grandfather",), "adapters.grandfather requires adapters.tables")
            if "module" not in raw:
                if any(kind.reader == "adapter" for kind in kinds):
                    self.fail(key, "adapter record kinds require adapters.module and adapters.records")
                transition_raw = data.get("transitions") if isinstance(data.get("transitions"), dict) else {}
                needs_adapter = (isinstance(transition_raw, dict)
                                 and ("register" in transition_raw
                                      or _adapter_rules_name(transition_raw) is not None))
                if (any(name in raw for name in ("records", "tables", "grandfather"))
                        or "checks" in data or "views" in data or needs_adapter):
                    self.fail(key, "registrations require adapters.module")
                self.table(raw, key, required=("module",))
            module = self.string(raw["module"], key + ("module",))
            adapter_path = self.path(module, key + ("module",), allow_dot=False)
            if Path(module).suffix != ".py" or adapter_path.suffix != ".py":
                self.fail(key + ("module",), "adapters.module must name a .py file inside the workspace")
            records = (self.export_name(raw["records"], key + ("records",))
                       if "records" in raw else None)
            tables = (self.export_name(raw["tables"], key + ("tables",))
                      if "tables" in raw else None)
            grandfather = (self.export_name(raw["grandfather"], key + ("grandfather",))
                           if "grandfather" in raw else None)
            adapters = AdapterRegistration(module, records, tables, grandfather)
        if any(kind.reader == "adapter" for kind in kinds) and (not adapters or not adapters.records):
            self.fail(("adapters",), "adapter record kinds require adapters.module and adapters.records")
        if "checks" in data:
            key = ("checks",)
            raw = self.table(data["checks"], key, {"register"}, ("register",))
            checks = CheckRegistration(self.export_name(raw["register"], key + ("register",)))
            if not adapters:
                self.fail(key + ("register",), "registrations require adapters.module")
        if "views" in data:
            key = ("views",)
            raw = self.table(data["views"], key, {"register", "marker_prefix", "hint"}, ("register",))
            views = ViewRegistration(
                self.export_name(raw["register"], key + ("register",)),
                self.string(raw["marker_prefix"], key + ("marker_prefix",), nonempty=False)
                if "marker_prefix" in raw else None,
                self.string(raw["hint"], key + ("hint",), nonempty=False)
                if "hint" in raw else "regenerate the view")
            if not adapters:
                self.fail(key + ("register",), "registrations require adapters.module")
        if "transitions" in data:
            key = ("transitions",)
            raw = self.table(data["transitions"], key, {"register", "directory", "rules"})
            if "directory" not in raw and "register" not in raw:
                self.fail(key, "transitions missing required key: at least one of directory or register is required")
            register = (self.export_name(raw["register"], key + ("register",))
                        if "register" in raw else None)
            if register is not None and not adapters:
                self.fail(key + ("register",), "registrations require adapters.module")
            rules, packaged = _rules_registration(self, raw, key)
            if rules is not None and not adapters:
                self.fail(key + ("rules",), "registrations require adapters.module")
            directory = None
            if "directory" in raw:
                authored = self.string(raw["directory"], key + ("directory",))
                self.path(authored, key + ("directory",), allow_dot=False)
                parts = [part for part in authored.split("/") if part not in {"", "."}]
                directory = "/".join(parts)
            transitions = TransitionRegistration(register, directory, rules, packaged)
        return adapters, adapter_path, checks, views, transitions

    def paths(self, raw, kinds):
        self.table(raw, ("paths",))
        used = {kind.root for kind in kinds}
        for i, kind in enumerate(kinds):
            if kind.root not in raw:
                self.fail(("record_kinds", i, "root"),
                          f"record kind {kind.name} names unknown root {kind.root!r}")
        for name in raw:
            if name not in _RESERVED_PATHS and name not in used:
                self.fail(("paths", name), f"unused record root {name!r}")
        declared = {**_DEFAULT_PATHS, **raw}
        resolved = {}
        authored = {}
        for name, value in declared.items():
            key = ("paths", name)
            output = name == "skills_output"
            path = self.path(value, key, output=output, allow_dot=not output)
            if (path == self.root / RESERVED_NAMESPACE
                    or path.is_relative_to(self.root / RESERVED_NAMESPACE)):
                self.fail(key, f"path reserved: {RESERVED_NAMESPACE}/ is the pack namespace, "
                               f"and {self.label(key)} may not resolve under it")
            resolved[name] = path
            authored[name] = self.root / value
            _directory(self.root, path,
                       required=(name in used and name not in self._inherited_kind_roots)
                       or name == "pack_templates",
                       source=self.source, key=key, label=self.label(key))
        source, output = resolved["agent"], resolved["skills_output"]
        if source.is_relative_to(output) or output.is_relative_to(source):
            key = ("paths", "skills_output" if "skills_output" in raw else "agent")
            self.fail(key, "skill source and output roots must not overlap")
        return MappingProxyType(resolved), authored

    def skills(self, raw, namespace: str, paths: Mapping[str, Path]) -> SkillConfig:
        key = ("skills",)
        names = ("lock_name_override", "lock_stage_prefix_override",
                 "probe_stage_prefix_override", "build_stage_prefix_override")
        self.table(raw, key, {*names, "generated_header", "legacy_owned_dirs",
                              "legacy_retire_names", "path_based_link_ownership"})
        values = {}

        def checked(location, validate, *args):
            try:
                return validate(*args)
            except ValueError as exc:
                raise self.source.error(location, str(exc)) from exc

        if "generated_header" in raw:
            location = key + ("generated_header",)
            header = self.string(raw["generated_header"], location, nonempty=False)
            checked(location, _validate_generated_header, header)
            values["generated_header"] = header
        for name in names:
            if name in raw:
                location = key + (name,)
                value = self.string(raw[name], location, nonempty=False)
                values[name] = checked(location, _portable_skill_name, value, name)

        for name in ("legacy_owned_dirs", "legacy_retire_names"):
            if name not in raw:
                continue
            location = key + (name,)
            entries = self.strings(raw[name], location)
            normalized = []
            for index, value in enumerate(entries):
                item = location + (index,)
                if name == "legacy_owned_dirs":
                    path = checked(item, _legacy_path, value)
                    # Keep legacy ownership roots lexical. In particular,
                    # resolving a symlink here could grant foreign ownership.
                    for part in value.split("/"):
                        checked(item, _portable_skill_name, part, name)
                    normalized.append(path)
                else:
                    normalized.append(checked(item, _portable_skill_name, value, name))
            values[name] = tuple(normalized)
        if "path_based_link_ownership" in raw:
            name = "path_based_link_ownership"
            values[name] = self.boolean(raw[name], key + (name,))

        source_root = checked(("paths", "agent"), _checkout_relative_path,
                              paths["agent"].relative_to(self.root), "source_root")
        output = checked(("paths", "skills_output"), _checkout_relative_path,
                          paths["skills_output"].relative_to(self.root), "output")
        config = SkillConfig(namespace, source_root, output, **values)
        if config.lock_name_override is not None:
            lock = paths["skills_output"].parent / config.lock_name
            # Do not create/open anything here or follow an existing lock
            # symlink. The builder independently validates lock identity.
            protected = (paths["agent"], paths["skills_output"],
                         self.root / "otto.toml", (self.root / "otto.toml").resolve())
            if any(path.is_relative_to(lock) or lock.is_relative_to(path)
                   for path in protected):
                self.fail(key + ("lock_name_override",),
                          "skills.lock_name_override conflicts with a skill root or otto.toml")
        return config

    def discover(self, kinds, authored) -> Mapping[str, tuple[str, ...]]:
        sources = {}
        for i, kind in enumerate(kinds):
            matches: set[str] = set()
            directory = authored[kind.root]
            if kind.root in self._inherited_kind_roots and not directory.is_dir():
                # An organisation-supplied folder the workspace has not created
                # is an empty inventory, not a missing source to refuse.
                sources[kind.name] = ()
                continue
            # Recover the actual occurrence for a deduplicated pattern.
            raw_patterns = self.data["record_kinds"][i]["files"]
            for pattern in kind.files:
                key = ("record_kinds", i, "files", raw_patterns.index(pattern))
                label = self.label(("paths", kind.root))
                for path in _discover_pattern(self.root, directory, pattern,
                                              self.source, key, label):
                    relative = path.relative_to(self.root).as_posix()
                    if kind.pack and path.name != "plan.md":
                        self.fail(key, f"record kind {kind.name} sets pack = true but its pattern matched {relative!r}, which is not named plan.md")
                    matches.add(relative)
            sources[kind.name] = tuple(sorted(matches))
        return MappingProxyType(sources)

    def link_anchor_target_pattern(self) -> str | None:
        key = ("link_anchors",)
        raw = self.table(self.data.get("link_anchors", {}), key, {"target_pattern"})
        if "target_pattern" not in raw:
            return None
        key += ("target_pattern",)
        pattern = self.string(raw["target_pattern"], key)
        try:
            re.compile(pattern)
        except (re.error, OverflowError, RecursionError, ValueError) as exc:
            self.fail(key, f"link_anchors.target_pattern must be a valid regex: {exc}")
        return pattern

    def check_policies(self) -> Mapping[str, CheckPolicy]:
        """Read optional per-check policy, independently of adapter registration."""
        from .core.engine_seams import CheckPolicy

        section = ("check_policies",)
        raw = self.table(self.data.get("check_policies", {}), section)
        result = {}
        for id, declaration in raw.items():
            key = section + (id,)
            values = self.table(declaration, key, {
                "trigger", "description", "files", "exclude", "required_files",
                "located", "message", "changed_only", "allow_missing_output"})
            policy = {}
            for name in ("trigger", "description", "message"):
                if name in values:
                    location = key + (name,)
                    value = self.string(values[name], location)
                    if "\n" in value or "\r" in value:
                        self.fail(location, f"{self.label(location)} must be one line")
                    policy[name] = value
            if "trigger" in policy and policy["trigger"] not in ("always", "pr"):
                self.fail(key + ("trigger",), "check trigger must be always or pr")
            for name in ("files", "exclude", "required_files"):
                if name not in values:
                    continue
                location = key + (name,)
                patterns = self.strings(values[name], location)
                if name == "files" and not patterns:
                    self.fail(location, "files must contain at least one source pattern")
                for i, pattern in enumerate(patterns):
                    reason = _path_reason(pattern, allow_dot=False)
                    if reason is None and any(p in ("", ".") for p in pattern.split("/")):
                        reason = "use slash-separated path components without empty or dot components"
                    if reason is None and any("**" in p and p != "**" for p in pattern.split("/")):
                        reason = "** must be an entire path component"
                    if reason is None and name == "required_files":
                        if any(char in pattern for char in "*?[") or not pattern.endswith(".md"):
                            reason = "required files must be literal Markdown paths"
                    if reason:
                        self.fail(location + (i,), f"invalid check source pattern {pattern!r}: {reason}")
                policy[name] = patterns
            for name in ("located", "changed_only", "allow_missing_output"):
                if name in values:
                    policy[name] = self.boolean(values[name], key + (name,))
            if "message" in policy:
                location = key + ("message",)
                allowed = {"message"}
                if id in ("markdown-links", "link-anchors"):
                    allowed.update(("path", "line", "target"))
                if id == "link-anchors":
                    allowed.add("fragment")
                fields = set()
                try:
                    for _, field_name, spec, conversion in Formatter().parse(policy["message"]):
                        if field_name is not None:
                            if field_name not in allowed or spec or conversion is not None:
                                raise ValueError(f"unsupported message field {field_name!r}; use only {', '.join(sorted(allowed))} without format modifiers")
                            fields.add(field_name)
                except ValueError as exc:
                    self.fail(location, f"invalid check message template: {exc}")
                required = {"path", "target"} | ({"fragment"} if id == "link-anchors" else set())
                if "message" not in fields and (not required <= fields or id not in ("markdown-links", "link-anchors")):
                    self.fail(location, "check message must retain the finding via {message} or the link's path and target (and fragment for headings)")
            result[id] = CheckPolicy(**policy)
        return MappingProxyType(result)

    def vocabulary(self, section: str, resolve: Callable, extra=()) -> Mapping[str, str]:
        key = (section,)
        table = self.table(self.data.get(section, {}), key, {"types", *extra})
        key += ("types",)
        extensions = self.table(table.get("types", {}), key)
        resolved = resolve()
        for name, description in extensions.items():
            try:
                resolved[name] = resolve({name: description})[name]
                if section == "boards":
                    # Validate the optional field declaration at its authored
                    # type location, using the same registry as post/read.
                    from .core.board_codec import body_form_registry
                    body_form_registry({name: description})
            except ValueError as exc:
                self.fail(key + (name,), str(exc))
        return MappingProxyType(resolved)

    def declaration(self, *, bundle=None):
        """Resolve the declaration without discovery or executing adapters."""
        data = self.table(self.data, (), {
            "version", "otto", "workspace", "paths", "ids", "record_kinds", "kinds",
            "relation_kinds", "adapters", "checks", "views", "transitions", "skills", "link_anchors",
            "issues", "boards", "check_policies", "guidance", "delivery", "dispatch", "organisation",
            "runtime", "orchestration", "repos", "surfaces", "role", "bindings", "schedules",
            "contribution", "permissions", "packs", "accounting", "task_events"},
            ("version", "workspace"))
        if type(data["version"]) is not int:
            self.fail(("version",), "version must be an integer")
        if data["version"] != 1:
            self.fail(("version",), f"unsupported declaration version {data['version']}; expected 1")
        key = ("workspace",)
        workspace = self.table(data["workspace"], key, {"name", "skill_namespace"},
                               ("name", "skill_namespace"))
        name = self.string(workspace["name"], key + ("name",), nonempty=False)
        if not _NAME.fullmatch(name):
            self.fail(key + ("name",),
                      f"invalid workspace name {name!r}; expected lowercase kebab-case")
        namespace = self.string(workspace["skill_namespace"], key + ("skill_namespace",), nonempty=False)
        if not _NAMESPACE.fullmatch(namespace):
            self.fail(key + ("skill_namespace",),
                      "skill namespace must be lowercase kebab-case with a trailing hyphen")
        pin = self.pin(data["otto"]) if "otto" in data else None
        organisation, settings = None, MappingProxyType({})
        inherited_kinds: frozenset[str] = frozenset()
        inherited_relations: frozenset[str] = frozenset()
        declared = data.get("kinds")
        authored_kinds = frozenset(declared) if isinstance(declared, dict) else frozenset()
        # Whether the workspace authored a compact ``[kinds]`` table at all: an
        # explicit legacy schema replaces the organisation's *composed* defaults
        # but still refuses a compact kind the workspace writes itself.
        authored_schema = "kinds" in data
        declared_relations = data.get("relation_kinds")
        authored_relations = (
            frozenset(entry["name"] for entry in declared_relations
                      if isinstance(entry, dict) and isinstance(entry.get("name"), str))
            if isinstance(declared_relations, list) else frozenset())
        self._inherited_kind_roots = frozenset()
        if "organisation" in data:
            bundle, settings = self.organisation(data["organisation"], bundle)
            organisation = bundle.selection
            inherited_kinds = organisation_default_kinds(bundle)
            inherited_relations = organisation_default_relations(bundle)
            # A kind the organisation supplies and the workspace does not author
            # is the organisation's model, not a directory the workspace
            # promised: its folder may be filled later. A workspace that authors
            # the same kind still owes its directory.
            self._inherited_kind_roots = frozenset(
                f"kinds.{name}" for name in inherited_kinds - authored_kinds)
            # Compose the declared operating model before resolving kinds,
            # relations and manifest dependencies, so a later selection yields
            # the same effective model a fresh creation writes.
            data = compose_organisation_declarations(data, bundle)
            self.data = data
        data = self.compact_kinds(data, inherited=inherited_kinds,
                                  inherited_relations=inherited_relations,
                                  authored_schema=authored_schema,
                                  authored_relations=authored_relations)
        kinds = self.records(data.get("record_kinds", []))
        ids = self.ids(data.get("ids", {}), kinds)
        paths, authored = self.paths(data.get("paths", {}), kinds)
        relations = self.relations(data.get("relation_kinds", []))
        adapters, adapter_path, checks, views, transitions = self.registrations(kinds)
        skills = self.skills(data.get("skills", {}), namespace, paths)
        guidance = self.table(data.get("guidance", {}), ("guidance",), {"replacements", "overlays"})
        replacements = self.table(guidance.get("replacements", {}), ("guidance", "replacements"))
        pairs = tuple((source, self.string(target, ("guidance", "replacements", source)))
                      for source, target in replacements.items())
        overlays = self.overlay_bindings(guidance.get("overlays", {}),
                                         bundle if organisation else None, paths["agent"])
        if organisation:
            for source, target in pairs:
                if not bundle.may_replace(source):
                    self.fail(("guidance", "replacements", source),
                              f"organisation {organisation.name!r} does not allow replacing {source!r}")
            if len({target for _, target in pairs}) != len(pairs):
                self.fail(("guidance", "replacements"), "ambiguous guidance replacement")
        # The chosen operating model is the selected organisation's declared
        # guidance. With no organisation selected, an established workspace that
        # already declares guidance replacements or overlays keeps the legacy
        # inheritance so unreplaced inherited guidance stays active until it
        # adopts a template; a fresh empty base activates nothing, so its
        # inherited roles and workstreams stay available for inspection but are
        # not generated until a template is deliberately chosen (TM-1 §4.1).
        if organisation:
            activated = frozenset(
                "otto:" + relative[len("guidance/"):-len(".md")]
                for relative in bundle.resources
                if relative.startswith("guidance/") and relative.endswith(".md")
            )
        elif pairs or overlays:
            activated = None
        else:
            activated = frozenset()
        skills = replace(skills, workspace_name=name, replacements=pairs, overlays=overlays,
                         replaceable=frozenset(bundle.entry.replaceable) if organisation else None,
                         activation=activated,
                         declared_pin=(pin.commit, pin.tag) if pin else None)
        pattern = self.link_anchor_target_pattern()
        self.bind_field_references(kinds, relations)
        issue_repository, issue_inventory = self.issue_endpoint()
        config = WorkspaceConfig(name, namespace, paths, ids, kinds, relations,
                                 pin, adapters, checks, views, skills,
                                 organisation=organisation, settings=settings,
                                 catalogue_skew=self._catalogue_skew,
                                 link_anchor_target_pattern=pattern,
                                 issue_types=self.vocabulary("issues", issue_types,
                                                             ("repository", "inventory")),
                                 board_types=self.vocabulary("boards", board_types,
                                                             ("deep_dive_log",)),
                                 check_policies=self.check_policies(), transitions=transitions,
                                 issue_repository=issue_repository,
                                 issue_inventory=issue_inventory,
                                 deep_dive_log=self.deep_dive_log(),
                                 runtime=self.runtime_declaration(data.get("runtime", {})),
                                 orchestration=self.orchestration_declaration(
                                     data.get("orchestration", {})),
                                 contribution=self.contribution_declaration(
                                     data.get("contribution", {})),
                                 accounting=self.accounting_declaration(
                                     data.get("accounting")),
                                 repositories=self.repos_declaration(data.get("repos")),
                                 surfaces=self.surfaces_declaration(data.get("surfaces", [])),
                                 comms=self.comms_declaration(data.get("role"),
                                                              data.get("bindings")),
                                 schedules=self.role_schedules_declaration(
                                     data.get("role"), data.get("bindings"),
                                     data.get("schedules")),
                                 dispatch=self.dispatch_registration(data["dispatch"], transitions)
                                 if "dispatch" in data else None,
                                 permissions=self.permissions_declaration(data.get("permissions")),
                                 task_events_remote=self.task_events_declaration(
                                     data.get("task_events", {})),
                                 packs=self.packs_declaration(data.get("packs")))
        return config, authored, adapter_path

    def task_events_declaration(self, raw) -> str | None:
        """``[task_events]``: the authoritative remote, or ``None`` for ``local = true``."""
        key = ("task_events",)
        raw = self.table(raw, key, {"remote", "local"})
        local = raw.get("local", False)
        if type(local) is not bool:
            self.fail(key + ("local",), "local must be true or false")
        if local:
            if "remote" in raw:
                self.fail(key + ("remote",), "a local workspace declares no remote")
            return None
        remote = self.string(raw.get("remote", "origin"), key + ("remote",))
        if not re.fullmatch(r"[A-Za-z0-9][\w./-]*", remote):
            self.fail(key + ("remote",), f"invalid remote name {remote!r}")
        return remote

    def permissions_declaration(self, raw) -> str | None:
        """Read the optional top-level ``permissions`` enrolment key (SP-1).

        Absence is the **unenrolled** case: the ledger reader resolves the
        packaged nested-pyramid defaults and nothing is refused. A declared key
        binds a safe checkout-relative path (refused by
        :func:`otto.permissions.permissions_path` if unsafe), whose ledger is
        then read from the trusted source.
        """

        if raw is None:
            return None
        key = ("permissions",)
        value = self.string(raw, key)
        from .permissions import PermissionError, permissions_path
        try:
            return permissions_path(value)
        except PermissionError as exc:
            self.fail(key, str(exc))

    def repos_declaration(self, raw) -> RepositoryRegistry:
        """Read the optional ``repos`` / ``[[repos]]`` declaration into one registry.

        A workspace declares the repositories its fleet spans once — as bare
        ``owner/name`` strings or as ``[[repos]]`` tables carrying ``ref`` — and
        every controller, relay and driver reads that declaration instead of
        hardcoding its own list. The grammar and the refusal are
        :mod:`otto.repos`'s: the validated entries resolve into its one
        ``RepositoryRegistry``, so there is no second list to drift, and an
        undeclared repository is refused by ``RepositoryRegistry.require`` at
        the point a controller acts, never guessed. A workspace that declares
        nothing keeps today's behaviour.
        """

        key = ("repos",)
        if raw is None:
            return RepositoryRegistry()
        if not isinstance(raw, list):
            self.fail(key, "repos must be an array of repositories")
        if not raw:
            self.fail(key, "repos must name at least one repository")
        refs: list[str] = []
        for index, entry in enumerate(raw):
            location = key + (index,)
            if isinstance(entry, Mapping):
                table = self.table(entry, location, {"ref", "role", "control"}, ("ref",))
                if table.get("role", "deliverable") not in ("deliverable", "control"):
                    self.fail(location + ("role",), "repos.role must be deliverable or control")
                if "control" in table:
                    patterns = self.strings(table["control"], location + ("control",))
                    for i, pattern in enumerate(patterns):
                        if _path_reason(pattern, allow_dot=False) or any(
                                "**" in part and part != "**" for part in pattern.split("/")):
                            self.fail(location + ("control", i), "expected a relative control glob")
                value, location = table["ref"], location + ("ref",)
            else:
                value = entry
            ref = self.string(value, location)
            if not REF_PATTERN.fullmatch(ref):
                self.fail(location,
                          f"invalid repository ref {ref!r}; expected owner/name")
            if ref in refs:
                self.fail(location, f"duplicate repository {ref!r}")
            refs.append(ref)
        return RepositoryRegistry.from_document({"repos": raw})

    def surfaces_declaration(self, raw) -> tuple[Surface, ...]:
        """Bind record statuses or the rows of a registered read-only reader."""
        result = []
        for i, row in enumerate(self.tables(raw, ("surfaces",))):
            key = ("surfaces", i)
            self.table(row, key, {"kind", "steps", "reader"})
            reader = self.string(row["reader"], key + ("reader",)) if "reader" in row else None
            if not reader or "kind" in row or "steps" in row:
                self.table(row, key, required=("kind", "steps"))
            kind = self.string(row["kind"], key + ("kind",)) if "kind" in row else reader
            if any(surface.kind == kind for surface in result):
                self.fail(key, f"duplicate surface {kind!r}")
            steps = self.table(row.get("steps", {}), key + ("steps",))
            if "steps" in row and not steps:
                self.fail(key + ("steps",), "expected at least one status mapping")
            for status, step in steps.items():
                if not status.strip() or step not in STEPS:
                    self.fail(key + ("steps", status), f"expected one of {', '.join(STEPS)}")
            result.append(Surface(kind, _freeze(steps), reader))
        return tuple(result)

    def packs_declaration(self, raw) -> tuple[PackSelection, ...]:
        """Read the optional ``[[packs]]`` selection (pack contract §3).

        The one closed selection key. A floating ref (``branch``, ``tag``,
        ``HEAD``) or a non-exact commit, a malformed digest, a wildcard in
        ``select`` and a duplicate id are each refused at their own line. This
        parse is pure: it reads no pack bytes — ``otto.pack_manifest`` verifies
        the vendored tree against the recorded ``sha256``.
        """
        key = ("packs",)
        if raw is None:
            return ()
        if not isinstance(raw, list):
            self.fail(key, "packs must be an array of [[packs]] tables")
        selections: list[PackSelection] = []
        for index, entry in enumerate(raw):
            where = key + (index,)
            if isinstance(entry, Mapping):
                for name in entry:
                    if isinstance(name, str) and name.lower() in _FLOATING_REF_KEYS:
                        self.fail(where + (name,),
                                  f"floating ref {name!r} refused: pin an exact commit")
            origin = entry.get("origin") if isinstance(entry, Mapping) else None
            if origin is not None and origin not in PACK_ORIGINS:
                self.fail(where + ("origin",),
                          f"unknown pack origin {origin!r}; expected one of {', '.join(PACK_ORIGINS)}")
            if origin is None and isinstance(entry, Mapping) and "origin" in entry:
                self.fail(where + ("origin",), "origin must be a string")
            if origin is None:
                self.table(entry, where, set().union(*_PACK_KEYS.values()), ("id", "origin"))
            body = self.table(entry, where, _PACK_KEYS[origin], _PACK_REQUIRED[origin])
            pack_id = self.string(body["id"], where + ("id",))
            if not _NAME.fullmatch(pack_id):
                self.fail(where + ("id",),
                          f"invalid pack id {pack_id!r}; expected lowercase kebab-case")
            if any(existing.id == pack_id for existing in selections):
                self.fail(where + ("id",), f"duplicate pack {pack_id!r}")
            select = ()
            if "select" in body:
                select = self.strings(body["select"], where + ("select",), nonempty=False)
                for name in select:
                    if not _SELECT_NAME.fullmatch(name):
                        self.fail(where + ("select",),
                                  f"select entry {name!r} must name one contribution; "
                                  "wildcards and implicit activation are refused")
                if len(set(select)) != len(select):
                    self.fail(where + ("select",), "duplicate select entry")
            fields: dict = {}
            if origin == "git":
                fields["repo"] = self.string(body["repo"], where + ("repo",))
                commit = self.string(body["commit"], where + ("commit",))
                if not _EXACT_COMMIT.fullmatch(commit):
                    self.fail(where + ("commit",),
                              f"commit {commit!r} is not an exact commit "
                              "(40 or 64 lowercase hex); a ref or abbreviation is refused")
                fields["commit"] = commit
                digest = self.string(body["sha256"], where + ("sha256",))
                if not _SHA256.fullmatch(digest):
                    self.fail(where + ("sha256",),
                              "bad digest: sha256 must be 64 lowercase hex characters")
                fields["sha256"] = digest
            if origin in ("git", "local"):
                vendor_key = "vendor" if origin == "git" else "path"
                vendor = self.string(body[vendor_key], where + (vendor_key,))
                if vendor.rstrip("/") != pack_vendor_path(pack_id):
                    self.fail(where + (vendor_key,),
                              f"{origin} pack {pack_id!r} must live at {pack_vendor_path(pack_id)}")
                fields["vendor"] = vendor.rstrip("/")
            selections.append(PackSelection(pack_id, origin, select, **fields))
        return tuple(selections)

    def runtime_declaration(self, raw) -> RuntimeConfig:
        """Read the optional declarative ``[runtime]`` block.

        The block carries no cloud identifier: it names the isolation, the
        capability layers the workspace needs, whether it clones large files,
        one unprivileged setup command and -- WR-9 -- how many whole minutes an
        idle host is kept warm for reuse before it is stopped. A workspace
        without the block resolves the documented defaults locally, and a
        workspace that declares no ``warm_minutes`` keeps today's behaviour.
        """

        key = ("runtime",)
        table = self.table(raw, key,
                           {"isolation", "capabilities", "git_lfs", "setup_cmd",
                            "warm_minutes"})
        isolation = DEFAULT_ISOLATION
        if "isolation" in table:
            isolation = self.string(table["isolation"], key + ("isolation",))
            if isolation not in RUNTIME_ISOLATIONS:
                self.fail(key + ("isolation",),
                          "isolation must be " + " or ".join(RUNTIME_ISOLATIONS))
        capabilities: tuple[str, ...] = ()
        if "capabilities" in table:
            location = key + ("capabilities",)
            capabilities = self.strings(table["capabilities"], location)
            schema = runtime_capability_schema()
            seen: set[str] = set()
            for index, capability in enumerate(capabilities):
                if capability not in schema:
                    self.fail(location + (index,),
                              f"unknown capability {capability!r}; expected one of "
                              + ", ".join(sorted(schema)))
                if capability in seen:
                    self.fail(location + (index,), f"duplicate capability {capability!r}")
                seen.add(capability)
        git_lfs = False
        if "git_lfs" in table:
            git_lfs = self.boolean(table["git_lfs"], key + ("git_lfs",))
        setup_cmd = None
        if "setup_cmd" in table:
            location = key + ("setup_cmd",)
            setup_cmd = self.string(table["setup_cmd"], location)
            reason = _setup_command_reason(setup_cmd)
            if reason:
                self.fail(location, f"runtime.setup_cmd {reason}")
        warm_minutes = None
        if "warm_minutes" in table:
            location = key + ("warm_minutes",)
            # A window is a whole number of minutes: the one structural walker
            # refuses a string, a float, a boolean and an array, naming the
            # field, and the range check below refuses a window that would run
            # backwards. Absent, nothing is kept warm.
            warm_minutes = self.walk(table["warm_minutes"], F("int"), location)
            if warm_minutes < 0:
                self.fail(location, "runtime.warm_minutes must not be negative")
        return RuntimeConfig(isolation=isolation, capabilities=capabilities,
                             git_lfs=git_lfs, setup_cmd=setup_cmd,
                             warm_minutes=warm_minutes)

    def orchestration_declaration(self, raw) -> OrchestrationConfig:
        """Read the optional ``[orchestration]`` block; ``check_in`` is a duration."""

        key = ("orchestration",)
        table = self.table(raw, key, {"check_in"})
        check_in = DEFAULT_CHECK_IN
        if "check_in" in table:
            location = key + ("check_in",)
            check_in = self.string(table["check_in"], location)
            if not _DURATION.fullmatch(check_in):
                self.fail(location,
                          "orchestration.check_in must be a duration such as '3h' or '30m'")
        return OrchestrationConfig(check_in=check_in)

    def accounting_declaration(self, raw) -> AccountingConfig | None:
        """Read the optional closed ``[accounting]`` block (CA-1a, D1-D8).

        Absence is the unenrolled case and changes nothing. Presence is
        fail-closed: the key set is exactly :data:`ACCOUNTING_KEYS`, every key in
        :data:`ACCOUNTING_REQUIRED` must be authored (a missing one refuses,
        never defaults), and the two policy words this block owns are checked
        here — ``breaker`` against :data:`BREAKER_MODES` and ``public_summary``
        against :data:`PUBLIC_SUMMARY_MODES`.

        The bases, the credit pools and the backup target are held as authored
        and resolved against the accounting schema by the pack that owns it
        (technical philosophy §2 forbids a workspace module importing a pack
        module); ``tests/test_config_accounting.py`` pins that seam.
        """
        if raw is None:
            return None
        key = ("accounting",)
        table = self.table(raw, key, ACCOUNTING_KEYS, ACCOUNTING_REQUIRED)
        bases = self.strings(table["bases"], key + ("bases",))
        if not bases:
            self.fail(key + ("bases",),
                      "accounting.bases must enable at least one basis")
        self._distinct(bases, key + ("bases",), "basis")
        pools = self.strings(table["credit_pools"], key + ("credit_pools",),
                             nonempty=False)
        self._distinct(pools, key + ("credit_pools",), "credit pool")
        breaker = self.string(table["breaker"], key + ("breaker",))
        if breaker not in BREAKER_MODES:
            self.fail(key + ("breaker",),
                      f"accounting.breaker must be one of {', '.join(BREAKER_MODES)}")
        backup = self.string(table["backup"], key + ("backup",))
        summary = DEFAULT_PUBLIC_SUMMARY
        if "public_summary" in table:
            summary = self.string(table["public_summary"], key + ("public_summary",))
            if summary not in PUBLIC_SUMMARY_MODES:
                self.fail(key + ("public_summary",),
                          "accounting.public_summary must be "
                          f"{' or '.join(repr(mode) for mode in PUBLIC_SUMMARY_MODES)}")
        return AccountingConfig(bases=tuple(bases), credit_pools=tuple(pools),
                                breaker=breaker, backup=backup,
                                public_summary=summary)

    def _distinct(self, values, key: KeyPath, label: str) -> None:
        """Refuse a repeated ``values`` entry, naming its authored location."""
        seen = set()
        for index, value in enumerate(values):
            if value in seen:
                self.fail(key + (index,), f"duplicate {label} {value!r}")
            seen.add(value)

    def contribution_declaration(self, raw) -> ContributionConfig:
        """Read the optional ``[contribution]`` block; ``auto_merge`` is a flag.

        Default off: only an explicit ``auto_merge = true`` activates the
        scoped caller's effect, so absence and ``false`` are the same refusal
        and an undeclared workspace keeps RS1-F1's read-only behaviour.
        """

        key = ("contribution",)
        table = self.table(raw, key, {"auto_merge"})
        auto_merge = False
        if "auto_merge" in table:
            auto_merge = self.boolean(table["auto_merge"], key + ("auto_merge",))
        return ContributionConfig(auto_merge=auto_merge)

    def comms_declaration(self, raw_role, raw_bindings) -> CommsConfig:
        """Read the declared line policy and its assignment bindings (CL-1).

        Two tables, one resolver, zero second truth: ``[[role.<abstract>.lines]]``
        is the abstract policy (``name``, ``to``, ``purpose``, ``tier``, ``when``,
        ``reply_within``, ``interrupt_kinds``) and ``[bindings.<assignment>]`` the
        concrete instance facts, each naming its abstract role. Every refusal
        here fires when the workspace is instantiated and on ``otto check``,
        never at send time: an unbound role, an unknown ``to``, a fourth tier, a
        missing or empty ``when``, a missing or zero ``reply_within`` on a
        ``standard`` line that expects an answer, an unknown or empty
        ``interrupt_kinds``, ``wake_owner`` on a line, a duplicate line name, and
        an unknown or missing ``purpose``. A binding's ``intake`` rows (CL-5,
        ``{repo, label}``) are read here too, refusing a malformed repository
        ref, an empty, padded or multi-line label, a missing key, and any third
        key — so no transport, cursor, ACK, wake owner or approval can be
        declared beside the two discovery fields. A workspace that declares
        neither table keeps today's behaviour exactly.
        """

        from .core.board_vocabulary import INTERRUPT_TYPES, LINE_PURPOSES
        from .core.schedules import WAKE_OWNERS

        role_key = ("role",)
        role_table = self.table(raw_role if raw_role is not None else {}, role_key)
        lines: dict[str, tuple[CommsLine, ...]] = {}
        for abstract, entry in role_table.items():
            location = role_key + (abstract,)
            body = self.table(entry, location, ROLE_KEYS, ("lines",))
            declared = self.tables(body["lines"], location + ("lines",))
            seen: set[str] = set()
            parsed: list[CommsLine] = []
            for index, item in enumerate(declared):
                where = location + ("lines", index)
                if "wake_owner" in item:
                    self.fail(where + ("wake_owner",),
                              "wake_owner is an instance fact: declare it on the "
                              "assignment binding, never on a line")
                line = self.table(item, where, COMMS_LINE_KEYS,
                                  ("name", "to", "purpose", "tier", "when"))
                name = self.string(line["name"], where + ("name",))
                if name in seen:
                    self.fail(where + ("name",),
                              f"duplicate line name {name!r} for role {abstract!r}")
                seen.add(name)
                to = self.string(line["to"], where + ("to",))
                if (to not in COMMS_RELATIVE_TERMS and not to.startswith("peer:")
                        and to not in role_table):
                    self.fail(where + ("to",),
                              f"unknown recipient {to!r}; expected a declared role "
                              "or a relative term (self, parent, peer:<name>)")
                purpose = self.string(line["purpose"], where + ("purpose",))
                if purpose not in LINE_PURPOSES:
                    self.fail(where + ("purpose",),
                              f"unknown purpose {purpose!r}; expected one of "
                              + ", ".join(LINE_PURPOSES))
                tier = self.string(line["tier"], where + ("tier",))
                if tier not in COMMS_TIERS:
                    self.fail(where + ("tier",),
                              f"unknown tier {tier!r}; expected one of "
                              + ", ".join(COMMS_TIERS))
                when = self.string(line["when"], where + ("when",))
                reply_within = None
                if "reply_within" in line:
                    reply_within = self.string(line["reply_within"],
                                               where + ("reply_within",))
                    if not _DURATION.fullmatch(reply_within):
                        self.fail(where + ("reply_within",),
                                  "reply_within must be a duration such as '3h' or '30m'")
                elif tier == "standard" and purpose in _ANSWER_PURPOSES:
                    self.fail(where + ("reply_within",),
                              f"a standard {purpose!r} line expects an answer: "
                              "declare a machine-readable reply_within")
                interrupt_kinds: tuple[str, ...] = ()
                if "interrupt_kinds" in line:
                    kinds_key = where + ("interrupt_kinds",)
                    interrupt_kinds = self.strings(line["interrupt_kinds"], kinds_key)
                    if not interrupt_kinds:
                        self.fail(kinds_key,
                                  f"{self.label(kinds_key)} must name at least one kind")
                    for position, kind in enumerate(interrupt_kinds):
                        if kind not in INTERRUPT_TYPES:
                            self.fail(kinds_key + (position,),
                                      f"unknown interrupt kind {kind!r}; expected one of "
                                      + ", ".join(INTERRUPT_TYPES))
                parsed.append(CommsLine(name, to, purpose, tier, when,
                                        reply_within, interrupt_kinds))
            lines[abstract] = tuple(parsed)

        binding_key = ("bindings",)
        binding_table = self.table(raw_bindings if raw_bindings is not None else {},
                                   binding_key)
        bindings: dict[str, CommsBinding] = {}
        for assignment, entry in binding_table.items():
            location = binding_key + (assignment,)
            body = self.table(entry, location, COMMS_BINDING_KEYS, ("role",))
            raw_role_value = body["role"]
            if not isinstance(raw_role_value, str):
                self.fail(location + ("role",),
                          f"assignment {assignment!r} binds exactly one abstract "
                          "role, named as one string")
            role = self.string(raw_role_value, location + ("role",))
            if role not in lines:
                self.fail(location + ("role",),
                          f"assignment {assignment!r} names unknown role {role!r}; "
                          "declare it as [role.<name>] or fix the name")
            bindings[assignment] = CommsBinding(
                assignment=assignment,
                role=role,
                board=self.string(body["board"], location + ("board",))
                if "board" in body else None,
                wake_owner=self._comms_wake_owner(
                    body.get("wake_owner"), location + ("wake_owner",), WAKE_OWNERS),
                run=self.string(body["run"], location + ("run",))
                if "run" in body else None,
                binding_id=self.string(body["binding_id"], location + ("binding_id",))
                if "binding_id" in body else None,
                generation=self._comms_generation(body.get("generation"),
                                                  location + ("generation",)),
                session=self.string(body["session"], location + ("session",))
                if "session" in body else None,
                timezone=self.string(body["timezone"], location + ("timezone",))
                if "timezone" in body else None,
                due_minutes=self._comms_due_minutes(body.get("due_minutes"),
                                                    location + ("due_minutes",)),
                trusted=self.strings(body["trusted"], location + ("trusted",))
                if "trusted" in body else (),
                wake=self.boolean(body["wake"], location + ("wake",))
                if "wake" in body else None,
                governs=self.strings(body["governs"], location + ("governs",))
                if "governs" in body else (),
                scope=self.string(body["scope"], location + ("scope",))
                if "scope" in body else None,
                resource_policy=self.string(body["resource_policy"],
                                            location + ("resource_policy",))
                if "resource_policy" in body else None,
                check_in=self._comms_check_in(body.get("check_in"),
                                              location + ("check_in",)),
                reports_to=self.string(body["reports_to"],
                                       location + ("reports_to",))
                if "reports_to" in body else None,
                repo_id=self._comms_repo_id(body.get("repo_id"),
                                            location + ("repo_id",)),
                intake=self._comms_intake(body.get("intake"),
                                          location + ("intake",)))
        bound = {binding.role for binding in bindings.values()}
        for abstract, declared in lines.items():
            if declared and abstract not in bound:
                self.fail(role_key + (abstract,),
                          f"role {abstract!r} declares lines but no assignment binds it")
        return CommsConfig(lines=MappingProxyType(lines),
                           bindings=MappingProxyType(bindings))

    def _comms_generation(self, raw, key):
        if raw is None:
            return None
        if type(raw) is not int or raw < 1:
            self.fail(key, f"{self.label(key)} must be an integer >= 1")
        return raw

    def _comms_repo_id(self, raw, key):
        """A binding's immutable repository id, or ``None`` when it names none."""
        if raw is None:
            return None
        if type(raw) is not int or raw < 1:
            self.fail(key, f"{self.label(key)} must be a positive repository id")
        return raw

    def _comms_intake(self, raw, key) -> tuple[IntakeSelector, ...]:
        """Read one assignment's ``intake = [{repo, label}]`` discovery selector.

        A row is a *query*, never ingestion authority: it names a repository as
        ``owner/name`` and one label, and nothing else — the closed key set is
        what refuses a transport, cursor, ACK, wake owner or approval declared
        beside them (see plan §Out of scope).  The name is resolved to its
        immutable ``repo_id`` before anything is selected, never trusted alone,
        and identical rows are deduplicated in declared order so a row declared
        twice selects its issues once.  A malformed repository ref, an empty,
        padded or multi-line label, and a missing key are refused here, at
        instantiation, never at discovery time.
        """
        if raw is None:
            return ()
        rows: list[IntakeSelector] = []
        for index, entry in enumerate(self.tables(raw, key)):
            where = key + (index,)
            table = self.table(entry, where, COMMS_INTAKE_KEYS, ("repo", "label"))
            repo = self.string(table["repo"], where + ("repo",))
            if not REF_PATTERN.fullmatch(repo):
                self.fail(where + ("repo",),
                          f"invalid repository ref {repo!r}; expected owner/name")
            label = self.string(table["label"], where + ("label",))
            if label != label.strip() or any(char in label for char in "\r\n"):
                self.fail(where + ("label",),
                          f"{self.label(where + ('label',))} must be one unpadded line")
            selector = IntakeSelector(repo, label)
            if selector not in rows:
                rows.append(selector)
        return tuple(rows)

    def _comms_wake_owner(self, raw, key, owners):
        if raw is None:
            return None
        value = self.string(raw, key)
        if value not in owners:
            self.fail(key, f"unknown wake_owner {value!r}; expected one of "
                      + ", ".join(owners))
        return value

    def _comms_due_minutes(self, raw, key) -> tuple[int, ...]:
        if raw is None:
            return ()
        if not isinstance(raw, list):
            self.fail(key, f"{self.label(key)} must be an array of minutes")
        minutes: list[int] = []
        for index, item in enumerate(raw):
            if type(item) is not int or not 0 <= item <= 59:
                self.fail(key + (index,),
                          f"{self.label(key)} must be minutes 0-59, not {item!r}")
            minutes.append(item)
        return tuple(minutes)

    def _comms_check_in(self, raw, key):
        if raw is None:
            return None
        value = self.string(raw, key)
        if not _DURATION.fullmatch(value):
            self.fail(key, f"{self.label(key)} must be a duration such as '3h' or '30m'")
        return value

    def role_schedules_declaration(self, raw_role, raw_bindings, raw_schedules) -> ScheduleConfig:
        """Read the inherited check-in defaults and their ``[[schedules]]`` deltas (URS-1).

        Two surfaces, one resolver, zero second truth.  ``[role.<id>.check_ins.<name>]``
        is the inherited default — ``workstream``, ``message``, at most one clock
        and ``enabled`` — so a pinned template can tell every binding of a role
        what to do and when without naming an assignment.  ``[[schedules]]`` is
        the workspace's delta: a row names one ``binding`` and one ``id`` and the
        fields it moves, and never an identity fact the binding already owns.
        Deltas merge **by ``(binding, id)``**, never by table order or a generic
        deep merge, so one binding's change leaves every sibling's row identical.

        Every refusal here fires when the workspace is instantiated and on
        ``otto check``, never at wake time: an unknown ``binding``, a check-in its
        role does not declare, a repeated identity field, a second clock selector
        on one row, an unknown key, a cron that is not five numeric fields, an
        interval that is not a duration, an ``at`` that is not one UTC instant,
        and a declared **active** check-in with no remaining clock (a check-in
        that is off is parked, and one no binding instantiates is inert).  A
        workspace that declares neither surface keeps today's behaviour exactly.
        """

        role_key = ("role",)
        role_table = self.table(raw_role if raw_role is not None else {}, role_key)
        check_ins: dict[str, tuple[CheckIn, ...]] = {}
        for abstract, entry in role_table.items():
            location = role_key + (abstract,)
            body = self.table(entry, location, ROLE_KEYS)
            declared = self.table(body.get("check_ins", {}), location + ("check_ins",))
            parsed: list[CheckIn] = []
            for name, raw in declared.items():
                parsed.append(self._check_in_default(name, raw, location + ("check_ins", name)))
            check_ins[abstract] = tuple(parsed)

        binding_key = ("bindings",)
        binding_table = self.table(raw_bindings if raw_bindings is not None else {},
                                   binding_key)
        roles: dict[str, str] = {}
        for assignment, entry in binding_table.items():
            location = binding_key + (assignment,)
            body = self.table(entry, location, COMMS_BINDING_KEYS, ("role",))
            roles[assignment] = self.string(body["role"], location + ("role",))

        # Resolve the inherited defaults first, so every binding of a role starts
        # from the same rows and only a named ``(binding, id)`` can move one.
        resolved: dict[tuple[str, str], Schedule] = {}
        for assignment, role in roles.items():
            for default in check_ins.get(role, ()):
                resolved[(assignment, default.name)] = Schedule(
                    binding=assignment, id=default.name, workstream=default.workstream,
                    message=default.message, clock=default.clock, enabled=default.enabled)

        rows = self.tables(raw_schedules if raw_schedules is not None else [],
                           ("schedules",))
        for index, entry in enumerate(rows):
            where = ("schedules", index)
            self._refuse_schedule_identity(entry, where)
            row = self.table(entry, where, SCHEDULE_KEYS, ("binding", "id"))
            binding = self.string(row["binding"], where + ("binding",))
            if binding not in roles:
                self.fail(where + ("binding",),
                          f"{self.label(where + ('binding',))} names unknown binding "
                          f"{binding!r}; declare it as [bindings.{binding}]")
            name = self.string(row["id"], where + ("id",))
            role = roles[binding]
            declared = check_ins.get(role, ())
            if name not in {default.name for default in declared}:
                self.fail(where + ("id",),
                          f"{self.label(where + ('id',))} names unknown check-in {name!r}; "
                          f"role {role!r} declares "
                          + (", ".join(default.name for default in declared) or "none"))
            inherited = resolved[(binding, name)]
            resolved[(binding, name)] = replace(
                inherited,
                message=self.walk(row["message"], F("str", line=True), where + ("message",))
                if "message" in row else inherited.message,
                clock=self._clock(row, where) or inherited.clock,
                enabled=self.boolean(row["enabled"], where + ("enabled",))
                if "enabled" in row else inherited.enabled)

        for (binding, name), schedule in resolved.items():
            if schedule.enabled and schedule.clock is None:
                key = ("role", roles[binding], "check_ins", name)
                self.fail(key, f"{self.label(key)} is an active check-in for binding "
                               f"{binding!r} with no clock; name cron, interval or at, "
                               "or set enabled = false")
        return ScheduleConfig(check_ins=MappingProxyType(check_ins),
                              resolved=MappingProxyType(resolved))

    def _check_in_default(self, name, raw, where: KeyPath) -> CheckIn:
        """One ``[role.<id>.check_ins.<name>]`` default, with no executable form."""
        table = self.table(raw, where, CHECK_IN_KEYS, ("workstream", "message"))
        return CheckIn(
            name=name,
            workstream=self.string(table["workstream"], where + ("workstream",)),
            message=self.walk(table["message"], F("str", line=True), where + ("message",)),
            clock=self._clock(table, where),
            enabled=self.boolean(table["enabled"], where + ("enabled",))
            if "enabled" in table else True)

    def _clock(self, table: Mapping, where: KeyPath) -> Clock | None:
        """The one atomic clock a row names, or ``None`` while it names none."""
        declared = [name for name in table if name in CHECK_IN_CLOCKS]
        if len(declared) > 1:
            # The selector written last is the extra one, so the refusal names
            # the field a reader can delete.
            key = where + (declared[1],)
            self.fail(key, f"{self.label(key)} is a second clock selector; a schedule "
                           "names exactly one of " + ", ".join(CHECK_IN_CLOCKS[:-1])
                           + " or " + CHECK_IN_CLOCKS[-1])
        if not declared:
            return None
        name = declared[0]
        key = where + (name,)
        value = self.string(table[name], key)
        if name == "cron":
            reason = _cron_error(value)
            if reason is not None:
                self.fail(key, f"{self.label(key)} is not a five-field cron "
                               f"expression: {reason}")
        elif name == "interval":
            if not _DURATION.fullmatch(value):
                self.fail(key, f"{self.label(key)} must be a duration such as '30m' or '3h'")
        else:
            reason = _instant_error(value)
            if reason is not None:
                self.fail(key, f"{self.label(key)} {reason}")
        return Clock(name, value)

    def _refuse_schedule_identity(self, entry: Mapping, where: KeyPath) -> None:
        """A persisted schedule names its binding and id, and restates no identity."""
        for name in SCHEDULE_IDENTITY_KEYS:
            if name in entry:
                key = where + (name,)
                self.fail(key, f"{self.label(key)} is an identity field: a persisted "
                               "schedule names its binding and id and repeats no role, "
                               "scope, board, host, session, grant or generation")

    def dispatch_registration(self, raw, transitions):
        key = ("dispatch",)
        table = self.table(raw, key, {"manifest"}, ("manifest",))
        authored = self.string(table["manifest"], key + ("manifest",))
        path = self.path(authored, key + ("manifest",), allow_dot=False)
        if (transitions is None or transitions.directory is None
                or (transitions.rules is None and transitions.packaged is None)):
            self.fail(key, "dispatch requires a declared transitions directory and rules registration")
        directory = (self.root / transitions.directory).resolve()
        try:
            relative = path.resolve().relative_to(directory)
        except ValueError:
            self.fail(key + ("manifest",), "dispatch manifest must be beneath the transitions directory")
        if len(relative.parts) < 2 or path.suffix != ".toml" or not path.is_file():
            self.fail(key + ("manifest",), "dispatch manifest must be a nested TOML file, not a transition command")
        manifest = load_manifest(path, display_path=authored)
        try:
            validate_board_forms(manifest.forms, self.data.get("boards", {}).get("types", {}))
        except ValueError as exc:
            self.fail(key + ("manifest",), str(exc))
        return DispatchRegistration(authored)

    def deep_dive_log(self) -> str | None:
        """Read the workspace's Deep Dive log address (CL-4), or ``None``.

        ``[boards] deep_dive_log`` names the one open issue every role posts its
        ``type: DEEP`` record to, written ``owner/repo#N``. It is validated at
        its authored location with the same ``owner/repo`` grammar the issue
        endpoint uses, so a malformed address is refused where it is written and
        never silently accepted as a role board."""
        key = ("boards",)
        raw = self.data.get("boards", {})
        if "deep_dive_log" not in raw:
            return None
        value = self.string(raw["deep_dive_log"], key + ("deep_dive_log",), nonempty=False)
        if not re.fullmatch(r"[A-Za-z0-9_.\-]+/[A-Za-z0-9_.\-]+#\d+", value):
            self.fail(key + ("deep_dive_log",),
                      f"boards.deep_dive_log {value!r} must look like 'owner/repo#number'")
        return value

    def issue_endpoint(self):
        """Read the external issue endpoint declaration (DS-2).

        `[issues] repository` is the configured default repository that
        qualifies unqualified `#123` references. `[issues] inventory`, when
        supplied (even empty), selects closed mode: references outside the
        canonical inventory are refused. Absent inventory is open mode.
        """
        key = ("issues",)
        raw = self.table(self.data.get("issues", {}), key, {"types", "repository", "inventory"})
        repository = None
        if "repository" in raw:
            repository = self.string(raw["repository"], key + ("repository",), nonempty=False)
            if not re.fullmatch(r"[A-Za-z0-9_.\-]+/[A-Za-z0-9_.\-]+", repository):
                self.fail(key + ("repository",),
                          f"issues.repository {repository!r} must look like 'owner/repo'")
        inventory = None
        if "inventory" in raw:
            entries = self.strings(raw["inventory"], key + ("inventory",), nonempty=False)
            canonical = []
            for index, entry in enumerate(entries):
                where = key + ("inventory", index)
                text = entry.strip()
                qualified = re.fullmatch(r"([A-Za-z0-9_.\-]+)/([A-Za-z0-9_.\-]+)#(\d+)", text)
                unqualified = re.fullmatch(r"#(\d+)", text)
                if qualified:
                    canonical.append(f"{qualified.group(1)}/{qualified.group(2)}#{int(qualified.group(3))}")
                elif unqualified and repository is not None:
                    canonical.append(f"{repository}#{int(unqualified.group(1))}")
                else:
                    self.fail(where, f"issues.inventory entry {entry!r} must be 'owner/repo#number'"
                                     + ("" if repository else " or '#number' with issues.repository"))
            inventory = tuple(dict.fromkeys(canonical))
        return repository, inventory

    def declaration_only(self, config: WorkspaceConfig, authored, adapter_path,
                         adapter_state: str) -> Workspace:
        """A stale pin's PROVISIONAL read: the declaration and plain records, no workspace code.

        The diagnostic says why the adapter is left out and which records that leaves unread.
        """
        note = "PROVISIONAL " + config.catalogue_skew
        if config.adapters:
            if not adapter_path.is_file():
                self.fail(("adapters", "module"),
                          f"adapter module does not exist: {config.adapters.module}")
            note += f"; adapter {config.adapters.module} {adapter_state}"
            if unread := [kind.name for kind in config.record_kinds if kind.reader == "adapter"]:
                note += f": {', '.join(unread)} records unread"
        transitions = config.transitions and replace(config.transitions, register=None, rules=None)
        config = replace(config, catalogue_skew=note, adapters=None, checks=None, views=None,
                         transitions=transitions)
        return Workspace(self.root, config, self.source,
                         self.discover(config.record_kinds, authored))

    def validate(self, *, validate_registrations=True) -> Workspace:
        config, authored, adapter_path = self.declaration()
        if not config.catalogue_skew:
            return self._with_adapter(config, authored, adapter_path, validate_registrations)
        if not self._record_schema_verified:
            return self.declaration_only(config, authored, adapter_path, "not run")
        verified = replace(config, catalogue_skew=config.catalogue_skew + "; record schema unchanged")
        # The adapter gets this validated config; whatever it re-reads itself stays strict.
        try:
            return self._with_adapter(verified, authored, adapter_path, validate_registrations)
        except LocatedError as exc:
            if _CATALOGUE_MISMATCH not in str(exc):
                raise
        return self.declaration_only(config, authored, adapter_path, "refused the stale pin")

    def _with_adapter(self, config: WorkspaceConfig, authored, adapter_path,
                      validate_registrations) -> Workspace:
        sources = self.discover(config.record_kinds, authored)
        adapters, checks, views = config.adapters, config.checks, config.views
        captured_inputs = {} if adapters and adapters.tables is not None else None
        module = (_load_adapter(self.root, adapter_path, adapters.module, self.source,
                                captured_inputs=captured_inputs)
                  if adapters else None)
        result = Workspace(self.root, config, self.source, sources, module)
        if captured_inputs is not None:
            object.__setattr__(result, "_adapter_input_reads", MappingProxyType(captured_inputs))
        if adapters and adapters.records:
            result.export(adapters.records, declaration=("adapters", "records"))
        if adapters and adapters.tables is not None:
            # One provider per loaded workspace, including the workspace passed
            # to trusted factories and their renderers. No opt-in, no cache.
            from .core.engine_seams import _DeclaredBatchProvider
            provider = _DeclaredBatchProvider(result)
            object.__setattr__(result, "_declared_provider", provider)
            provider.load_declarations()
        if validate_registrations and checks:
            result.export(checks.register, declaration=("checks", "register"))
        if validate_registrations and views:
            result.export(views.register, declaration=("views", "register"))
        if validate_registrations and config.transitions:
            if config.transitions.register:
                result.export(config.transitions.register, declaration=("transitions", "register"))
            if config.transitions.rules or config.transitions.packaged:
                from .core.engine_seams import rule_factory
                rule_factory(result)
        return result


def _discover_pattern(root: Path, directory: Path, pattern: str,
                      source: DeclarationSourceMap, key: KeyPath, label: str):
    """Walk relative glob components, surfacing errors instead of hiding them.

    Contained symlink aliases are permitted for input, but recursion cannot
    revisit an ancestor through a symlink. Only matching source paths are read.
    """
    parts = tuple(part for part in pattern.split("/") if part not in {"", "."})

    def entries(path):
        try:
            return sorted(path.iterdir())
        except OSError as exc:
            raise _read_error(source, key, path.relative_to(root).as_posix(), exc) from exc

    def contained(path):
        return _inside(root, path, source=source, key=key, label=label)

    def mode(path):
        try:
            return path.stat().st_mode
        except OSError as exc:
            raise _read_error(source, key, path.relative_to(root).as_posix(), exc) from exc

    def walk(path, index, ancestors):
        if index == len(parts):
            contained(path)
            if not stat.S_ISREG(mode(path)):
                code = errno.EISDIR if path.is_dir() else errno.EINVAL
                raise _read_error(source, key, path.relative_to(root).as_posix(),
                                  OSError(code, os.strerror(code)))
            yield path
            return
        part = parts[index]
        if part == "**":
            # A terminal ** matches files under this directory, not the
            # containing directories. Other ** components can match zero dirs.
            if index + 1 < len(parts):
                yield from walk(path, index + 1, ancestors)
            for child in entries(path):
                actual = contained(child)
                child_mode = mode(child)
                if stat.S_ISDIR(child_mode):
                    if actual in ancestors:
                        raise source.error(key, f"invalid source pattern {pattern!r}: recursive symlink cycle")
                    yield from walk(child, index, ancestors | {actual})
                elif index + 1 == len(parts):
                    yield from walk(child, index + 1, ancestors)
            return
        for child in entries(path):
            if not fnmatchcase(child.name, part):
                continue
            actual = contained(child)
            if index + 1 == len(parts):
                yield from walk(child, index + 1, ancestors)
            elif stat.S_ISDIR(mode(child)):
                yield from walk(child, index + 1, ancestors | {actual})

    yield from walk(directory, 0, {contained(directory)})


_PACKAGED_RULES_PREFIX = "packaged:"


def _adapter_rules_name(transition_raw: dict):
    """Return the adapter export a `[transitions].rules` value needs, or None.

    `packaged:<name>` names a rules factory shipped in the otto package and
    needs no workspace adapter; every other value is an export name of the
    adapter module, including a non-string that fails validation later.
    """
    value = transition_raw.get("rules")
    if isinstance(value, str) and value.startswith(_PACKAGED_RULES_PREFIX):
        return None
    return value


def _rules_registration(validator, raw: dict, key: KeyPath):
    """Split `[transitions].rules` into (adapter export name, packaged name)."""
    if "rules" not in raw:
        return None, None
    value = raw["rules"]
    if isinstance(value, str) and value.startswith(_PACKAGED_RULES_PREFIX):
        name = value[len(_PACKAGED_RULES_PREFIX):]
        return None, validator.export_name(name, key + ("rules",))
    return validator.export_name(value, key + ("rules",)), None


def _load_adapter(root: Path, path: Path, declared: str,
                  source: DeclarationSourceMap, *, captured_inputs=None) -> ModuleType:
    key = ("adapters", "module")
    try:
        mode = path.stat().st_mode
    except FileNotFoundError:
        raise source.error(key, f"adapter module does not exist: {declared}") from None
    except OSError as exc:
        raise _read_error(source, key, declared, exc) from exc
    if not stat.S_ISREG(mode):
        raise source.error(key, "adapters.module must name a .py file inside the workspace")
    try:
        code = compile(path.read_bytes(), str(path), "exec")
    except OSError as exc:
        raise _read_error(source, key, declared, exc) from exc
    except Exception as exc:
        raise source.error(key, f"cannot load adapter {declared}: {exc}") from exc
    # Execute the exact file rather than searching sys.path or using a stale
    # bytecode cache. Avoid writing __pycache__ for this module. Workspace
    # code and its own imports are trusted, not sandboxed.
    name = f"_otto_workspace_{uuid4().hex}"
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        if captured_inputs is None:
            exec(code, module.__dict__)
        else:
            with capture_workspace_inputs(root) as reads:
                exec(code, module.__dict__)
            captured_inputs.update((path, frozenset(versions))
                                   for path, versions in reads.items())
    except Exception as exc:
        sys.modules.pop(name, None)
        raise source.error(key, f"cannot load adapter {declared}: {exc}") from exc
    return module


def _read_validator(root: Path | str, *, allow_catalogue_skew: bool = False) -> "WorkspaceReader":
    root = Path(root)
    try:
        if not root.is_dir():
            raise ValueError(f"workspace root is not an existing directory: {root}")
        root = root.resolve()
    except (OSError, RuntimeError) as exc:
        raise ValueError(f"cannot read {root}: {getattr(exc, 'strerror', None) or exc}") from exc
    path = root / "otto.toml"
    try:
        path.lstat()
    except FileNotFoundError:
        raise ValueError(f"no otto.toml found in {root}") from None
    except OSError as exc:
        raise LocatedError(SourceLocation("otto.toml", 1),
                           f"cannot read otto.toml: {exc.strerror or exc}") from exc
    # The declaration itself must belong to the selected workspace.
    preliminary = DeclarationSourceMap("otto.toml", MappingProxyType({(): 1}))
    _inside(root, path, source=preliminary, key=(), label="otto.toml")
    data, source = read_declaration(path, display_path="otto.toml")
    return WorkspaceReader(root, data, source, allow_catalogue_skew=allow_catalogue_skew)


def load_skill_config(root: Path | str) -> SkillConfig:
    """Resolve skill settings without discovering records or importing adapters.

    Consumer modules may call this during adapter import. It uses the same
    declaration and path validation as load_workspace, but never executes
    a workspace module or its registration factories.
    """
    config, _, _ = _read_validator(root).declaration()
    assert config.skills is not None
    return config.skills


#: A value :func:`set_declaration_value` may splice: one bare TOML literal token
#: with every character a pin, digest, tag, vendor path or ``owner/repo`` URL
#: actually carries (``/`` and ``:``), and none of the characters that would
#: change the line's meaning (quote, whitespace, ``#``, ``=``, brackets).
_SETTABLE_LITERAL = re.compile(r"[A-Za-z0-9._:/@+-]+")


def set_declaration_value(text: str, source: DeclarationSourceMap, path: KeyPath,
                          value: str, *, current: str | None = None) -> str:
    """Rewrite exactly one standalone string value, addressed by its key path.

    The editor is structural: the line comes from the declaration's own source
    map, so the same call reaches a dotted table key (``("organisation",
    "version")``) and a value inside an array-of-tables entry (``("packs", 0,
    "commit")``), and every other byte of the document is returned unchanged. The
    call is refused at its own line, never spliced in, when the located line is
    not a standalone single- or double-quoted string, when its literal does not
    equal ``current``, or when ``value`` is not a bare TOML literal token.
    """
    lines = text.splitlines(keepends=True)
    index = source.line(path) - 1
    key = path[-1]
    match = re.fullmatch(rf"([ \t]*{re.escape(str(key))}[ \t]*=[ \t]*)(['\"])([^'\"\r\n]*)\2"
                         r"([ \t]*(?:#[^\r\n]*)?\r?\n?)", lines[index])
    if (not match or (current is not None and match[3] != current)
            or not _SETTABLE_LITERAL.fullmatch(value)):
        label = ".".join(str(part) for part in path if not isinstance(part, int))
        raise source.error(path, f"upgrade needs a standalone {label} string")
    lines[index] = match[1] + match[2] + value + match[2] + match[4]
    return "".join(lines)


def upgrade_declaration(root: Path, text: str, current, proposed, pin: Pin | None):
    """Validate both resolutions without importing workspace code or rewriting TOML.

    Only simple, independently authored pin lines are editable. A full reparse
    also proves that the edited document means exactly the requested delta.
    """
    data, source = parse_declaration(text)
    before, _, _ = WorkspaceReader(root, data, source).declaration(bundle=current)
    edited = text

    def update(section, key, value):
        nonlocal edited
        if data[section][key] == value:
            return
        edited = set_declaration_value(edited, source, (section, key), value,
                                       current=data[section][key])
        data[section][key] = value

    if proposed:
        if current.selection.name != proposed.selection.name:
            raise ValueError("upgrade cannot change the selected organisation")
        update("organisation", "version", proposed.selection.version)
        update("organisation", "sha256", proposed.selection.sha256)
    if pin and pin != before.otto:
        if before.otto is None or bool(pin.tag) != bool(before.otto.tag):
            raise ValueError("upgrade requires compatible existing Otto pin fields")
        update("otto", "commit", pin.commit)
        if pin.tag:
            update("otto", "tag", pin.tag)
    parsed, locations = parse_declaration(edited)
    if parsed != data:
        raise ValueError("upgrade would change unrelated declarations")
    after, _, _ = WorkspaceReader(root, parsed, locations).declaration(bundle=proposed)
    for key, setting in before.settings.items():
        if setting.overridden and (setting.unit, setting.consumer) != (
                after.settings[key].unit, after.settings[key].consumer):
            raise ValueError(f"incompatible setting override {key!r}")
    return (Workspace(root, before, source, MappingProxyType({})),
            Workspace(root, after, locations, MappingProxyType({})), edited.encode("utf-8"))


def load_workspace(root: Path | str, *, validate_registrations=True,
                   allow_catalogue_skew: bool = False) -> Workspace:
    """Select exactly this root; validate the declaration and its contained inputs.

    ``allow_catalogue_skew`` is for read-only reporting only (``otto pulse``): an
    ``[organisation]`` version or digest that differs from the installed
    catalogue is named in ``config.catalogue_skew`` instead of refused. The
    adapter runs only when the ledger shows the record schema is unchanged;
    otherwise the workspace is declaration-only and marked PROVISIONAL. Never set
    it for a command that checks or writes.
    """
    return _read_validator(root, allow_catalogue_skew=allow_catalogue_skew).validate(
        validate_registrations=validate_registrations)


def resolve(root: "PathLike", *, validate_registrations: bool = True) -> Outcome:
    """Resolve ``root`` into a ``Workspace`` as an ``Outcome`` on the channel.

    A malformed declaration surfaces as a ``LocatedError`` (a ``Refused``) with
    its ``path:line``; a missing root or an absent ``otto.toml`` is the loader's
    own ``ValueError``. Both become a refused ``Outcome``, so a caller guards a
    single shape and never a bare exception.

    This is the P1-4 Resolve seam; ``otto.workspace`` publishes it beside
    ``Workspace`` (the public type of a resolved root). It lives here, with the
    loader it wraps, so a consumer that resolves a root imports no other layer.
    """
    try:
        workspace = load_workspace(root, validate_registrations=validate_registrations)
    except Refused as refusal:
        return Outcome.from_refused(refusal)
    except ValueError as exc:
        return Outcome.refused("unresolved-binding", str(exc))
    return Outcome.resolved(workspace=workspace)
