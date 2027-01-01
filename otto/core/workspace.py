"""The pure data model of a workspace declaration (P3-3a).

Every value here is plain data: frozen, stdlib-only, and free of any reader.
``otto/config.py`` owns reading ``otto.toml`` into these values, the grammar
that validates their authored shape, and the registration that composes them.
Nothing in this module imports the wider ``otto`` package, so the declaration
model is reachable from any stratum — a consumer that only needs *what a
workspace declares* no longer imports the reader that produced it.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Mapping


@dataclass(frozen=True)
class PackSelection:
    """One ``[[packs]]`` entry over the three origins (pack contract §3).

    ``select`` names the data explicitly activated; an empty ``select`` makes
    the pack available but contributes nothing. ``vendor`` is the workspace-
    relative directory holding a ``git`` or ``local`` pack's bytes (``None`` for
    ``wheel``, whose bytes are pinned by Otto's own release). This layer only
    declares and validates their shape; :func:`otto.inventory.resolve_pack` and
    :func:`otto.inventory.compose_workspace` resolve and compose them.
    """
    id: str
    origin: str
    select: tuple[str, ...] = ()
    repo: str | None = None
    commit: str | None = None
    sha256: str | None = None
    vendor: str | None = None


# Runtime declaration (C8). A workspace declares *what* runtime it needs and an
# operator declares *where* work runs; nothing here names a cloud account, ARN,
# endpoint or host, so a checkout stays publishable. The capability vocabulary
# is the one schema an image layer is validated against
# (`deploy/aws/image/image.py`), never a second list.
DEFAULT_ISOLATION = "dedicated"
RUNTIME_ISOLATIONS = ("dedicated", "shared")
DEFAULT_CHECK_IN = "3h"
RUNTIME_CAPABILITIES = (
    "browser",
    "docker",
    "gpu",
    "network",
    "ssm-agent",
)


def runtime_capability_schema() -> frozenset[str]:
    """The capability vocabulary every runtime or image layer is checked against."""

    return frozenset(RUNTIME_CAPABILITIES)


@dataclass(frozen=True)
class FieldBinding:
    """One declared header field of a record kind (DS-2, both config forms).

    `type` is one of text, one_of, date, date-range, url, ref or lifecycle.
    A `ref` binding without `relation` is validation-only. A `lifecycle`
    binding maps authored state words onto the shared categories. Dates
    declare their role; a range provides starts and ends.
    """

    name: str
    type: str = "text"
    required: bool = False
    allow_empty: bool = False
    one_of: tuple[str, ...] = ()
    ref: str | None = None
    relation: str | None = None
    role: str | None = None
    many: bool = False
    date_role: str | None = None
    categories: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self):
        object.__setattr__(self, "one_of", tuple(self.one_of))
        object.__setattr__(self, "categories", MappingProxyType(dict(self.categories)))


@dataclass(frozen=True)
class RecordKind:
    name: str
    root: str
    files: tuple[str, ...]
    reader: str = "headers"
    pack: bool = False
    label: str | None = None
    fields: tuple[FieldBinding, ...] = ()
    unset: str | None = None

    def __post_init__(self):
        # Graph identities keep their stable kind name when a workspace
        # chooses another word for people and agents to use.
        if self.label is None:
            object.__setattr__(self, "label", self.name)
        object.__setattr__(self, "fields", tuple(self.fields))

    @property
    def field_bindings(self) -> Mapping[str, FieldBinding]:
        return MappingProxyType({binding.name: binding for binding in self.fields})

    @property
    def template_field(self) -> str:
        """Use the reader's field spelling for a record template selection."""
        return "template" if self.reader == "frontmatter" else "Template"


@dataclass(frozen=True)
class Pin:
    commit: str
    tag: str | None = None


@dataclass(frozen=True)
class OrganisationSelection:
    """The chosen bundle has its own identity, independent of the Otto pin."""

    name: str
    version: str
    sha256: str


@dataclass(frozen=True)
class EffectiveSetting:
    value: int
    source: str
    default: int
    default_source: str
    consumer: str
    unit: str
    overridable: bool
    overridden: bool


@dataclass(frozen=True)
class AdapterRegistration:
    module: str
    records: str | None = None
    tables: str | None = None
    grandfather: str | None = None


@dataclass(frozen=True)
class CheckRegistration:
    register: str


@dataclass(frozen=True)
class ViewRegistration:
    register: str
    marker_prefix: str | None = None
    hint: str = "regenerate the view"


@dataclass(frozen=True)
class TransitionRegistration:
    register: str | None = None
    directory: str | None = None
    rules: str | None = None
    packaged: str | None = None


@dataclass(frozen=True)
class DispatchRegistration:
    manifest: str


@dataclass(frozen=True)
class RuntimeConfig:
    """What runtime a workspace needs, with no cloud identifier in it.

    A workspace that declares no ``[runtime]`` block resolves these defaults
    locally; only an operator profile can move the work elsewhere.
    """

    isolation: str = DEFAULT_ISOLATION
    capabilities: tuple[str, ...] = ()
    git_lfs: bool = False
    setup_cmd: str | None = None
    #: WR-9: how long an idle host is kept warm for reuse before it is stopped
    #: ([runtime].warm_minutes). ``None`` is a workspace that declared nothing,
    #: which keeps today's behaviour: nothing is kept warm.
    warm_minutes: int | None = None


class UnverifiedRuntime(ValueError):
    """A workspace declared repositories but no runtime to prepare them."""


@dataclass(frozen=True)
class OrchestrationConfig:
    """How often a lane is expected to check in."""

    check_in: str = DEFAULT_CHECK_IN


@dataclass(frozen=True)
class ContributionConfig:
    """Whether this workspace activates the SW-6 planning auto-merge effect.

    Default off: a workspace opts in with an explicit ``[contribution]
    auto_merge = true`` table and the scoped caller reads the resolved value
    rather than hardcoding activation. Absence keeps today's refusal (RS1-F1).
    """

    auto_merge: bool = False


#: D2: the public visibility of a generated report. ``none`` is the owner's
#: default — a public repository emits no comment and no issue-body block — and
#: it is the only mode decided today, so any other word is refused rather than
#: silently treated as "not none".
DEFAULT_PUBLIC_SUMMARY = "none"


@dataclass(frozen=True)
class AccountingConfig:
    """The workspace's declared local-accounting policy (CA-1a).

    ``bases`` are the enabled cost bases, ``credit_pools`` the pools this
    workspace's reports may draw on (empty is an explicit "none"), ``breaker``
    the live-spend mode, and ``backup`` the off-machine ledger mirror. A
    workspace that declares no ``[accounting]`` block is not enrolled and keeps
    today's behaviour exactly; the local store paths (``~/.otto/pricing.yaml``,
    ``~/.otto/accounting/``) stay operator-side, so nothing here names a cloud
    account, endpoint or host and the checkout stays publishable (C8).
    """

    bases: tuple[str, ...]
    credit_pools: tuple[str, ...]
    breaker: str
    backup: str
    public_summary: str = DEFAULT_PUBLIC_SUMMARY


@dataclass(frozen=True)
class CommsLine:
    """One declared abstract line: who a role may message, and how hard."""

    name: str
    to: str
    purpose: str
    tier: str
    when: str
    reply_within: str | None = None
    interrupt_kinds: tuple[str, ...] = ()


@dataclass(frozen=True)
class IntakeSelector:
    """One assignment's read-only discovery selector (CL-5).

    ``repo`` names a repository as ``owner/name`` and ``label`` the one label an
    issue must carry to be discovered.  A selector is a *query*, never a
    subscription: it holds no cursor, no ACK, no wake owner and no approval, and
    resolving the immutable ``repo_id`` it names is the whole of its power, so an
    assignment's issues become discoverable without a second poller or inbox.
    """

    repo: str
    label: str

    @property
    def key(self) -> tuple[str, str]:
        """The declared identity an identical row is deduplicated by."""
        return (self.repo, self.label)


@dataclass(frozen=True)
class CommsBinding:
    """One concrete assignment: its abstract role and the projection's facts."""

    assignment: str
    role: str
    board: str | None = None
    wake_owner: str | None = None
    run: str | None = None
    binding_id: str | None = None
    generation: int | None = None
    session: str | None = None
    timezone: str | None = None
    due_minutes: tuple[int, ...] = ()
    trusted: tuple[str, ...] = ()
    wake: bool | None = None
    governs: tuple[str, ...] = ()
    # CL-4a: the three schedule fields the relay projection carries that the
    # route facts do not — so one binding is the whole HB-3 row, not a subset.
    scope: str | None = None
    resource_policy: str | None = None
    check_in: str | None = None
    # §7 Phase 3: the parent this assignment reports to — the relay's escalation
    # chain. Optional; carried straight onto the generated route row, so a relay
    # schedule that names ``reports_to`` is generated from the binding, never
    # typed twice.
    reports_to: str | None = None
    #: The repository's immutable numeric id (HC-4b.6): a Quick-chat route
    #: resolves by ``(repo_id, issue)``, so ``#12`` in one repository can never
    #: bind to ``#12`` in another.
    repo_id: int | None = None
    #: CL-5: this assignment's read-only discovery selectors.  Empty for an
    #: assignment that declares none, so such a binding discovers nothing.
    intake: tuple[IntakeSelector, ...] = ()


@dataclass(frozen=True)
class CommsConfig:
    """The workspace's declared line policy and assignment bindings (CL-1).

    ``lines`` maps an abstract role to its declared lines; ``bindings`` maps an
    assignment to its concrete facts. Both are empty for a workspace that
    declares neither, so such a workspace resolves exactly as it does today.
    """

    lines: Mapping[str, tuple[CommsLine, ...]] = field(
        default_factory=lambda: MappingProxyType({}))
    bindings: Mapping[str, CommsBinding] = field(
        default_factory=lambda: MappingProxyType({}))

    def intake_selectors(self, assignment: str | None = None) -> tuple[IntakeSelector, ...]:
        """Every declared discovery selector, in assignment then declared order.

        The selectors are read off the bindings and never cached, so reassigning
        an assignment re-targets discovery with no stale target left behind, and
        a row declared twice — in one assignment or across two — is deduplicated
        and selects its issues once.  ``assignment`` restricts the read to one
        assignment; ``None`` reads them all.
        """
        rows: list[IntakeSelector] = []
        for name, binding in self.bindings.items():
            if assignment is not None and name != assignment:
                continue
            for selector in binding.intake:
                if selector not in rows:
                    rows.append(selector)
        return tuple(rows)


@dataclass(frozen=True)
class Clock:
    """One atomic choice of when a binding wakes (URS-1).

    ``kind`` is ``"cron"``, ``"interval"`` or ``"at"`` and ``value`` the text
    the declaration wrote.  A schedule names exactly one, so a ``(binding, id)``
    delta replaces the clock whole and can never leave another form's fields
    behind.
    """

    kind: str
    value: str


@dataclass(frozen=True)
class CheckIn:
    """One inherited ``[role.<id>.check_ins.<name>]`` default (URS-1).

    A default, never an executable schedule: it names the workstream the binding
    reports to, the message document it is asked to write, one optional clock and
    whether it is on.  ``clock`` is ``None`` while nothing has supplied one yet —
    a template fragment's inert default, or a default a ``[[schedules]]`` delta
    is about to time.
    """

    name: str
    workstream: str
    message: str
    clock: Clock | None = None
    enabled: bool = True


@dataclass(frozen=True)
class Schedule:
    """One schedule a binding instantiates, after the ``(binding, id)`` delta rule (URS-1)."""

    binding: str
    id: str
    workstream: str
    message: str
    clock: Clock | None = None
    enabled: bool = True


@dataclass(frozen=True)
class ScheduleConfig:
    """What a workspace declares about when its bindings wake (URS-1).

    ``check_ins`` maps each role to the defaults it declares; ``resolved`` is the
    one merge of those defaults with the workspace's ``[[schedules]]`` deltas,
    keyed by ``(binding, id)`` — so a delta moves exactly one binding's check-in
    and can never shadow a sibling by table order or a generic deep merge.  Both
    are empty for a workspace that declares neither surface, so such a workspace
    resolves exactly as it does today.
    """

    check_ins: Mapping[str, tuple[CheckIn, ...]] = field(
        default_factory=lambda: MappingProxyType({}))
    resolved: Mapping[tuple[str, str], Schedule] = field(
        default_factory=lambda: MappingProxyType({}))

    def for_binding(self, binding: str) -> tuple[Schedule, ...]:
        """Every schedule ``binding`` instantiates, in declared order."""
        return tuple(row for (name, _), row in self.resolved.items() if name == binding)
