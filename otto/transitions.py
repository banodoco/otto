"""Named, guard-first transitions registered by a workspace adapter.

Declare ``[transitions] register = "register_transitions"`` in otto.toml.
That export receives the Workspace and returns a tuple of Transition objects.
Arguments use argparse, just as the CLI does; no workflow language is involved.

Guards and effect factories/probes are read-only trusted adapter callbacks.
All guards run before effects are constructed; all effects are inspected before
the first application. A guard returns every missing item, or an empty list.
It must also allow the already-completed state when repetition is appropriate.

Effects bind their arguments in the factory. ``needed()`` reads the real target
state, so a fresh process can skip completed work without a receipt ledger.
``apply()`` must itself be idempotent (including any concurrency protection it
needs) and return a safe receipt item, or None if another actor already did it.
Dry-run never calls apply. There is no cross-effect transaction or rollback:
a failure stops later effects and preserves the receipt of earlier successes.
WF-2 supplies the concrete file, table and REST posting effects on this seam.

This module also holds the delivery guards' run, completion and qualification
reads (P3-F1b): the source-snapshot preflights the ``delivery-ready``,
``delivery-completion`` and ``delivery-qualification`` guards run, plus the
record/invariant readers ``checks`` composes into the delivery checks. They used
to live in the ``delivery`` pack, which made the engine depend on a pack
(philosophy §2); the pack re-exports them so existing importers are unchanged.
"""
import hashlib
import json
import os
import re
import sqlite3
import subprocess
import tomllib
from argparse import ArgumentParser, Namespace
from collections.abc import Mapping
from contextlib import closing, contextmanager
from dataclasses import dataclass, field, replace
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory
from typing import Callable, Iterable, Literal, Union
from urllib.parse import urlsplit

from . import checks
from .config import RESERVED_NAMESPACE, Workspace, load_workspace, read_declaration
from .core.delivery import (CURRENT, HISTORY, PLACEHOLDERS, READY, RECEIPT_CONTEXT, RUN_CONTEXT,
                            SELECTION, STATES, _present, _receipt, _sha, _state,
                            validate_planning_trust)
from .core.effect import Effect, _line
from .core.resources import PACKAGE_ROOT
from .core.task_text import LINK, _tables
from .ids import RecordRef
from .markdown import named_field_matches
from .outcomes import Refused
from .records import live_lines, load_records
from .relationships import RelationshipIndex, RelationshipSchema
from .task_events import (REF_PREFIX, live_task_states, overlay_task_rows, releases, review_spent)
from .templates import check_pack_shape, read_task_rows

Check = checks.Check


_REGISTRY_FACTORY = None


def register_registry_factory(factory) -> None:
    """Declare the workspace check registry guard selection reads.

    §2 forbids ``engine`` from importing ``bootstrap``, which composes the packs
    the registry needs, so the composition root hands it over at import time.
    """
    global _REGISTRY_FACTORY
    _REGISTRY_FACTORY = factory


def _name(value, label):
    if not isinstance(value, str) or not value or any(c.isspace() for c in value):
        raise ValueError(f"{label} must be a nonempty token")


@dataclass(frozen=True)
class Guard:
    name: str
    run: Callable[[Workspace, Namespace], list[str]]

    def __post_init__(self):
        _name(self.name, "guard name")
        if not callable(self.run):
            raise ValueError("guard must be callable")

    @classmethod
    def from_check(cls, check_id: str, *, context=None, composed=None):
        """Use a registered check, with an optional (workspace, args) context factory.

        Selection is explicit: a PR check cannot silently skip itself because
        this is not ``otto check --base ...``. Its PR context must be supplied.
        Selection uses the same workspace registry as CLI discovery, retaining
        generic policies, local checks and automatically registered checks.
        A selected check also reports failures of its own prerequisites.
        ``composed`` is the invoking command's one pack composition (PK-5b):
        it is threaded to the registry so a guard reads the same layers
        ``otto check`` does, rather than the wheel-plus-workspace pair.
        """
        _name(check_id, "check id")
        if context is not None and not callable(context):
            raise ValueError("check context factory must be callable")

        def run(workspace, args):
            # Registered by the composition root (``bootstrap``): the registry
            # composes packs, and §2 forbids ``engine`` importing ``bootstrap``.
            if _REGISTRY_FACTORY is None:
                raise RuntimeError("no workspace check registry is registered")

            registry = _REGISTRY_FACTORY(workspace, include_prerequisite_errors=True,
                                         composed=composed)
            entry = next((entry for entry in registry if entry.id == check_id), None)
            if entry is None:
                return [f"unknown check {check_id!r}"]
            current = checks.Context(workspace.root) if context is None else context(workspace, args)
            if not isinstance(current, checks.Context):
                raise ValueError("check context factory must return checks.Context")
            if entry.trigger == "pr":
                missing = []
                if not current.base:
                    missing.append("PR check requires a base")
                if not (current.event or current.body_file):
                    missing.append("PR check requires an event or body file")
                if missing:
                    return missing
            return entry.run(current)

        return cls(check_id, run)


# ``Effect`` is the shared bound-action contract; it lives in ``core`` so the
# planner, the effect runner and the delivery pack's ``SendEffect`` share one
# shape without a core-path cycle (P3-3).
def _no_effects(workspace, args):
    return ()


#: The delivery package's authored lifecycle declarations, relative to the
#: package root. One file per generic task-row/board-post transition, in the
#: ordinary ``otto/declarations.py`` grammar: arguments, bindings, guards and
#: effects are data composed from named primitives, so no consumer keeps a
#: Python branch of its own. ``templates/delivery`` is the ``delivery`` pack,
#: so a delivery-selected workspace resolves the lifecycle from packaged code.
DELIVERY_LIFECYCLE = "templates/delivery/transitions"


def pack_declarations(workspace: Workspace):
    """The selected delivery pack's declared lifecycle, resolved from packaged code.

    Returns ``(declarations, errors)`` in declaration-path order. Structural
    only: discovery parses the package's declaration folder, loads no trusted
    module, runs no callback and writes nothing. A workspace that is not
    delivery-selected gets ``((), ())`` and keeps whatever it declares itself.
    """
    if not delivery_selected(workspace):
        return (), ()
    from .core.engine_seams import discover_declarations
    return discover_declarations(PACKAGE_ROOT, DELIVERY_LIFECYCLE)


def resolve_packed(workspace: Workspace, name: str):
    """Resolve one lifecycle transition the delivery pack declares, or ``None``.

    A workspace declaration, a legacy registration or another pack always wins:
    the packaged declaration is offered only for a name nobody else declares,
    so a pack can never shadow a workspace transition.
    """
    declarations, errors = pack_declarations(workspace)
    if not any(decl.name == name for decl in declarations):
        return None
    named = [e for e in errors if e.source.path.endswith(f"/{name}.toml")]
    if named:
        return None, "; ".join(str(e) for e in named)
    decl = next(d for d in declarations if d.name == name)
    return decl, None


@dataclass(frozen=True)
class Transition:
    name: str
    description: str
    arguments: Callable[[ArgumentParser], None] | None = None
    guards: tuple[Guard, ...] = ()
    effects: Callable[[Workspace, Namespace], tuple[Effect, ...]] = _no_effects

    def __post_init__(self):
        _name(self.name, "transition name")
        _line(self.description, "transition description")
        if self.arguments is not None and not callable(self.arguments):
            raise ValueError("transition arguments must be an argparse callback")
        if not isinstance(self.guards, tuple) or not all(isinstance(g, Guard) for g in self.guards):
            raise ValueError("transition guards must be a tuple of Guard objects")
        if len({g.name for g in self.guards}) != len(self.guards):
            raise ValueError("duplicate guard name")
        if not callable(self.effects):
            raise ValueError("transition effects factory must be callable")


def _argument_items(args) -> tuple[tuple[str, str], ...]:
    """Resolved CLI arguments as sorted, stringified key/value pairs.

    One canonical form for every runner: an ``argparse.Namespace`` (the
    registered path) or the resolved mapping a declaration's own parser
    produced, so a declared invocation names its arguments the same way.
    """
    if isinstance(args, Mapping):
        values = args
    elif hasattr(args, "__dict__"):
        values = vars(args)
    else:
        values = {}
    return tuple(sorted((str(key), "" if value is None else str(value))
                        for key, value in values.items()))


@dataclass(frozen=True, eq=False)
class ChangeSet:
    """A transition's intended effects as plain, deterministic data.

    ``plan()`` returns one only once every guard passes. A plan is inert: it
    is built by running the guards and each effect's read-only ``needed()``
    probe, never ``apply()``, so it performs no filesystem or network action.
    ``effects`` are the bound actions in declared order, ``pending`` and
    ``satisfied`` name the effects whose probe reported work versus none, and
    ``errors`` records any effect that could not be prepared or inspected.
    ``to_dict()``/``digest()`` project the canonical fields, so two plans over
    an unchanged workspace compare equal (equal ``digest()``).
    """
    transition: str
    effects: tuple[Effect, ...] = ()
    arguments: tuple[tuple[str, str], ...] = ()
    pending: tuple[str, ...] = ()
    satisfied: tuple[str, ...] = ()
    errors: tuple[str, ...] = ()
    root: Path | None = None

    def to_dict(self) -> dict:
        """Return a JSON-able, canonical view of the plan (no callables)."""
        return {
            "transition": self.transition,
            "arguments": [list(pair) for pair in self.arguments],
            "effects": [[effect.name, effect.kind] for effect in self.effects],
            "pending": list(self.pending),
            "satisfied": list(self.satisfied),
            "errors": list(self.errors),
        }

    def digest(self) -> str:
        """Return a stable hash of the canonical fields."""
        canonical = json.dumps(self.to_dict(), sort_keys=True,
                               separators=(",", ":"), ensure_ascii=True)
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def __eq__(self, other):
        if not isinstance(other, ChangeSet):
            return NotImplemented
        return self.digest() == other.digest()

    def __hash__(self):
        return hash(self.digest())


@dataclass(frozen=True)
class Gate:
    """A typed objective refusal from a declared transition."""
    code: str
    message: str
    source: str = ""
    role: str | None = None
    step: str | None = None
    kind: Literal["gate"] = "gate"

    def __post_init__(self):
        _name(self.code, "finding code")
        _line(self.message, "finding message")


@dataclass(frozen=True)
class Decision:
    """A typed discretionary refusal naming the deciding role and clearing step."""
    code: str
    message: str
    source: str = ""
    role: str | None = None
    step: str | None = None
    deciding_role: str | None = None
    kind: Literal["decision"] = "decision"

    def __post_init__(self):
        _name(self.code, "finding code")
        _line(self.message, "finding message")
        if not self.deciding_role:
            raise ValueError("decision requires a deciding role")
        if not self.step:
            raise ValueError("decision requires a clearing step")

    @property
    def role_name(self) -> str:
        return self.deciding_role or "operator"


Finding = Gate | Decision


def _refusal(code: str, message) -> Gate:
    """A guard's missing item as a typed, one-line refusal."""
    text = " ".join(str(message).split())
    return Gate(code, text or "(no detail)")


@dataclass(frozen=True)
class OverrideRecord:
    """An explicit, audited waiver of a guard's own waivable gates.

    ``arg`` is the declaration argument the operator supplied to clear the
    guard; ``gate_codes`` are exactly the gates it waived; ``reason`` is the
    one-line justification the argument carried.
    """
    guard_id: str
    gate_codes: tuple[str, ...]
    arg: str
    reason: str

    def __post_init__(self):
        _name(self.guard_id, "override guard id")
        _name(self.arg, "override argument")
        if not isinstance(self.reason, str) or not self.reason.isprintable() \
                or not self.reason.strip() or len(self.reason) > 1024:
            raise ValueError(
                "override reason must be one printable line of at most 1024 "
                "characters")
        if not self.gate_codes:
            raise ValueError("override must waive at least one gate code")
        for code in self.gate_codes:
            _name(code, "override gate code")


@dataclass(frozen=True)
class Receipt:
    transition: str
    dry_run: bool = False
    checked: tuple[str, ...] = ()
    missing: tuple[str, ...] = ()
    changed: tuple[str, ...] = ()
    posted: tuple[str, ...] = ()
    planned_changes: tuple[str, ...] = ()
    planned_posts: tuple[str, ...] = ()
    skipped: tuple[str, ...] = ()
    errors: tuple[str, ...] = ()
    findings: tuple[Finding, ...] = ()
    overridden: tuple[OverrideRecord, ...] = ()

    @property
    def ok(self) -> bool:
        return not (self.missing or self.errors)

    @property
    def status(self) -> str:
        if self.missing:
            return "refused"
        if self.errors:
            return "failed"
        if self.dry_run:
            return "dry-run"
        return "applied" if self.changed or self.posted else "no-op"

    def render(self) -> str:
        """Render the outcome without echoing potentially private CLI arguments."""
        lines = [f"transition {self.transition}: {self.status}"]
        for label, items in (("checked", self.checked), ("changed", self.changed),
                             ("posted", self.posted), ("missing", self.missing),
                             ("would change", self.planned_changes),
                             ("would post", self.planned_posts),
                             ("skipped", self.skipped), ("errors", self.errors)):
            if items or label in ("checked", "changed", "posted"):
                lines.append(label + ":")
                lines.extend(f"- {item}" for item in (items or ("none",)))
        if self.findings:
            lines.append("findings:")
            groups: dict[str, list] = {}
            for finding in self.findings:
                role = (finding.deciding_role if isinstance(finding, Decision)
                        else finding.role) or "operator"
                groups.setdefault(role, []).append(finding)
            for role, items in groups.items():
                lines.append(f"- {role}:")
                for finding in items:
                    detail = f"[{finding.kind}] {finding.code}: {finding.message}"
                    if isinstance(finding, Decision):
                        detail += f" (decided by {finding.deciding_role}; step: {finding.step})"
                    elif finding.step:
                        detail += f" (step: {finding.step})"
                    if finding.source:
                        detail += f" ({finding.source})"
                    lines.append(f"  - {detail}")
        if self.overridden:
            lines.append("overridden:")
            for o in self.overridden:
                lines.append(f"- {o.guard_id} ({', '.join(o.gate_codes)}) via {o.arg}: {o.reason}")
        return "\n".join(lines) + "\n"


def workspace_registry(workspace: Workspace, *, composed=None,
                       _check_ids=None) -> tuple[Transition, ...]:
    """Resolve local exports, then only the selected common delivery transitions."""
    registration = workspace.config.transitions
    entries = ()
    if registration is not None and registration.register is not None:
        declaration = ("transitions", "register")
        error = lambda message: workspace.source_map.error(declaration, message)
        factory = workspace.export(registration.register, declaration=declaration)
        try:
            entries = factory(workspace)
        except Exception as exc:
            raise error(f"cannot load adapter {workspace.config.adapters.module}: {exc}") from exc
        if not isinstance(entries, tuple) or not all(isinstance(e, Transition) for e in entries):
            raise error(f"adapter export {registration.register!r} returned an invalid transition registry")
        seen = set()
        for entry in entries:
            if entry.name in seen:
                raise error(f"duplicate transition name {entry.name!r}")
            seen.add(entry.name)
    # A declared command and a legacy registration must never silently
    # shadow each other. Filename stems identify declarations without
    # parsing or loading any registry here.
    if registration is not None and registration.directory is not None:
        from .core.engine_seams import declaration_stems
        stems = declaration_stems(workspace.root, registration.directory)
        # A packaged lifecycle declaration is a declaration too: a legacy
        # registration may not silently shadow one, exactly as for a
        # workspace-authored declaration beside it.
        packed, _ = pack_declarations(workspace)
        stems = stems | {decl.name for decl in packed}
        for entry in entries:
            if entry.name in stems:
                raise workspace.source_map.error(
                    ("transitions", "register"),
                    f"transition {entry.name!r} is both declared in "
                    f"{registration.directory!r} and legacy-registered; "
                    "remove one registration")
    if not delivery_selected(workspace):
        return entries
    common = register_transitions(workspace, composed=composed)
    common_names = {entry.name for entry in common}
    local_names = {entry.name for entry in entries}
    entries = tuple(replace(entry, description=f"{entry.description} [adapter: {workspace.config.adapters.module}]")
                    if entry.name in common_names else entry for entry in entries)
    entries += tuple(replace(entry, description=f"{entry.description} [package: otto.packs.delivery.delivery_guards]")
                     for entry in common if entry.name not in local_names)
    if _check_ids is None:
        _check_ids = {entry.id for entry in checks.workspace_registry(
            workspace, _check_delivery_clashes=False, composed=composed)}
    clashes = _check_ids & {entry.name for entry in entries}
    if clashes:
        raise workspace.source_map.error(("transitions",),
            f"check/transition name clash: {', '.join(sorted(clashes))}")
    return entries


def plan(workspace: Workspace, transition: Transition,
         args: Namespace | None = None) -> ChangeSet | tuple[Finding, ...]:
    """Compute a transition's intended effects without performing any of them.

    Runs every guard in declared order, then preflights each effect through its
    read-only ``needed()`` probe. No ``apply()`` runs and nothing is written,
    created, removed or posted, so two calls over an unchanged workspace return
    equal plans (equal ``digest()``). A refusing guard is returned as a tuple of
    typed findings instead of a plan, before any effect is constructed.
    """
    if args is None:
        args = Namespace()
    findings: list[Finding] = []
    for guard in transition.guards:
        try:
            messages = guard.run(workspace, args)
            if (not isinstance(messages, list)
                    or not all(isinstance(m, str) and m.strip() for m in messages)):
                raise ValueError("guard must return a list of nonempty strings")
        except Exception as exc:
            findings.append(_refusal(guard.name, exc))
            continue
        findings.extend(_refusal(guard.name, message) for message in messages)
    if findings:
        return tuple(findings)

    try:
        effects = transition.effects(workspace, args)
        if not isinstance(effects, tuple) or not all(isinstance(e, Effect) for e in effects):
            raise ValueError("effects factory must return a tuple of Effect objects")
        if len({e.name for e in effects}) != len(effects):
            raise ValueError("duplicate effect name")
    except Exception as exc:
        return ChangeSet(transition.name, (), _argument_items(args),
                         errors=(f"cannot prepare effects: {exc}",),
                         root=getattr(workspace, "root", None))

    pending, satisfied, errors = [], [], []
    for effect in effects:
        try:
            needed = effect.needed()
            if type(needed) is not bool:
                raise ValueError("effect probe must return a bool")
            (pending if needed else satisfied).append(effect.name)
        except Exception as exc:
            errors.append(f"{effect.name}: cannot inspect effect: {exc}")
    return ChangeSet(transition.name, effects, _argument_items(args),
                     pending=tuple(pending), satisfied=tuple(satisfied),
                     errors=tuple(errors), root=getattr(workspace, "root", None))


def run_transition(workspace: Workspace, transition: Transition,
                   args: Namespace | None = None, *, dry_run=False) -> Receipt:
    """Validate every guard, preflight every effect, then apply in declared order.

    Callers can inspect the immutable receipt without any output or posting from
    the runner. A partial failure reports only confirmed changes/posts. An
    unconfirmed failing action is named, and may need inspection before retry.
    """
    if args is None:
        args = Namespace()
    checked = tuple(guard.name for guard in transition.guards)
    planned = plan(workspace, transition, args)
    if isinstance(planned, tuple):
        missing = tuple(f"{finding.code}: {finding.message}" for finding in planned)
        return Receipt(transition.name, dry_run, checked, missing)
    receipt = Receipt(transition.name, dry_run, checked, (),
                      skipped=planned.satisfied, errors=planned.errors)
    if planned.errors:
        return receipt
    pending = [effect for effect in planned.effects if effect.name in set(planned.pending)]
    if dry_run:
        return replace(receipt,
                       planned_changes=tuple(e.name for e in pending if e.kind == "change"),
                       planned_posts=tuple(e.name for e in pending if e.kind == "post"))

    # Every pending change and post commits through the one commit authority
    # (``apply``, below): it resolves the journal, fences every affected
    # key, checks the authority and revision, and applies each effect once, in
    # declared order. The runner only records the receipt items an apply
    # returned, so the refusal and partial-failure semantics are unchanged.
    items: list[tuple[Effect, str | None]] = []
    failures: list[str] = []

    def _recorder(effect: Effect):
        def run() -> str | None:
            try:
                item = effect.apply()
                if item is not None:
                    _line(item, "effect receipt item")
            except Exception as exc:
                failures.append(
                    f"{effect.name}: application failed; inspect its target before retry "
                    f"(it may have changed): {exc}")
                raise
            items.append((effect, item))
            return item
        return run

    change_set = replace(planned, effects=tuple(replace(e, apply=_recorder(e)) for e in pending),
                         pending=tuple(e.name for e in pending))
    authority = workspace_authority(workspace, change_set)
    journal = workspace_journal(workspace)
    result = apply(change_set, authority, journal.revision(authority.key),
                   journal=journal)
    if result.findings:
        missing = tuple(f"{finding.code}: {finding.message}" for finding in result.findings)
        return replace(receipt, missing=missing, skipped=tuple(planned.satisfied))
    changed, posted = [], []
    skipped = list(planned.satisfied)
    for effect, item in items:
        if item is None:
            skipped.append(effect.name)
        else:
            _line(item, "effect receipt item")
            (changed if effect.kind == "change" else posted).append(item)
    return replace(receipt, changed=tuple(changed), posted=tuple(posted),
                   skipped=tuple(skipped),
                   errors=tuple(failures) or tuple(result.errors))


def invoke(workspace: Workspace, name: str, argv=(), *, dry_run=False,
           composed=None) -> Receipt:
    """Resolve a named transition and validate its CLI arguments before guards.

    Resolution order is workspace first, packaged code second: an authored
    declaration or a legacy registration wins, and the delivery package's own
    declaration answers for a name nobody else declares.
    """
    registration = workspace.config.transitions
    if registration is not None and registration.directory is not None:
        from .core.engine_seams import resolve_declared
        resolved = resolve_declared(workspace, name)
        if resolved is not None:
            declaration, error = resolved
            if error is not None:
                raise ValueError(
                    f"transition {name!r}: declared command cannot be invoked: {error}")
            from .core.engine_seams import invoke_declared
            return invoke_declared(workspace, declaration, argv, dry_run=dry_run,
                                   composed=composed)
    entries = workspace_registry(workspace, composed=composed)
    transition = next((entry for entry in entries if entry.name == name), None)
    if transition is None:
        # Nobody here declares it: the delivery package answers for the generic
        # task-row/board-post lifecycle it owns.
        packed = resolve_packed(workspace, name)
        if packed is not None:
            declaration, error = packed
            if error is not None:
                raise ValueError(
                    f"transition {name!r}: declared command cannot be invoked: {error}")
            # A declaration resolved from packaged code may name a rule the
            # workspace's own [transitions] rules registry does not supply: the
            # packaged software rules answer for it, workspace rules first.
            from .core.engine_seams import invoke_declared, packaged_rule_fallback
            return invoke_declared(workspace, declaration, argv, dry_run=dry_run,
                                   composed=composed,
                                   fallback_rules=packaged_rule_fallback(
                                       workspace, composed=composed))
        available = ", ".join(entry.name for entry in entries) or "none registered"
        raise ValueError(f"unknown transition {name!r}; available: {available}")
    parser = ArgumentParser(prog=f"otto transition {name}",
                            description=transition.description, allow_abbrev=False)
    parser.add_argument("--dry-run", action="store_true", help="show edits and posts without applying")
    if transition.arguments is not None:
        try:
            transition.arguments(parser)
        except Exception as exc:
            raise ValueError(f"transition {name}: invalid argument declaration: {exc}") from exc
    args = parser.parse_args(argv)
    return run_transition(workspace, transition, args, dry_run=bool(dry_run or args.dry_run))


# ---------------------------------------------------------------------------
# The commit boundary (P2-2). ``apply`` is the single authority over the
# persisted records (``tasks.md`` / ``inputs.md`` / ``plan.md``) *and* board
# posts, and it sits here, in the engine (technical philosophy §2: "transitions
# planners, effects commit boundary"), so the layered path stays strictly
# downward: ``core <- workspace <- engine <- application <- cli``. The runner
# above commits through it, and ``application`` — which may import the engine —
# re-exports the public Commit contract rather than owning a second copy.
# ---------------------------------------------------------------------------

PathLike = Union[str, Path]

#: The resolved permission decision an ``Authority`` carries. It is a decision,
#: never inferred from possession of the resource.
Permission = Literal["granted", "expired", "revoked", "denied"]


def _token(value, label):
    if (not isinstance(value, str) or not value or value != value.strip()
            or any(c.isspace() for c in value)):
        raise ValueError(f"{label} must be one nonempty token")
    return value


def _gate(code: str, message, source: str = "application.apply") -> Gate:
    """A commit refusal as a typed, one-line ``Gate`` finding."""
    return Gate(code, " ".join(str(message).split()), source=source)


# -- the Authority Map (invariant 4) ------------------------------------------


@dataclass(frozen=True)
class ResourceKey:
    """One owned slot: ``(workspace, canonical resource, owned span/key, schema)``.

    ``workspace`` is the *home* and ``resource`` its canonical relative path; a
    ``span`` names the owned region inside a shared resource (empty means the
    whole resource) and ``schema`` names the serialization the slot is committed
    under.
    """
    workspace: str
    resource: str
    span: str = ""
    schema: str = "record-md-v1"

    def __post_init__(self):
        _token(self.workspace, "workspace")
        _token(self.schema, "schema")
        _token(self.resource, "resource")
        if self.span:
            _token(self.span, "span")
        parts = self.resource.split("/")
        if (self.resource.startswith("/") or "\\" in self.resource
                or any(part in ("", ".", "..") for part in parts)):
            raise ValueError("resource must be a canonical relative '/' path")

    @property
    def name(self) -> str:
        """The normalized, home-independent name (the workspace is the home)."""
        return f"{self.resource}#{self.span}" if self.span else self.resource

    @property
    def home(self) -> str:
        return self.workspace

    def as_tuple(self) -> tuple:
        return (self.workspace, self.resource, self.span, self.schema)

    def to_dict(self) -> dict:
        return {"workspace": self.workspace, "resource": self.resource,
                "span": self.span, "schema": self.schema}


@dataclass(frozen=True)
class ResourceGrant:
    """The one named owner of a key, with its custody holder and generation."""
    owner: str
    holder: str | None = None
    generation: int = 0

    def __post_init__(self):
        _token(self.owner, "owner")
        if self.holder is not None:
            _token(self.holder, "holder")
        if type(self.generation) is not int or self.generation < 0:
            raise ValueError("generation must be a nonnegative integer")

    @property
    def current_holder(self) -> str:
        return self.owner if self.holder is None else self.holder

    def to_dict(self) -> dict:
        return {"owner": self.owner, "holder": self.holder,
                "generation": self.generation}


class AuthorityMap:
    """The Authority Map: one named owner per ``ResourceKey``.

    Two writers naming one key, or one normalized name resolving to a different
    home, are refused at registration — a competing writer is never a second
    owner. The map covers the Markdown records and board posts, and
    ``release_train``'s gate surfaces; the release-gate slot is declared here so
    the gate loader's surface has one named owner too.
    """
    RECORD_SCHEMA = "record-md-v1"
    POST_SCHEMA = "board-post-v1"
    RELEASE_SCHEMA = "release-gate-v1"
    RECORD_RESOURCES = ("tasks.md", "inputs.md", "plan.md")

    def __init__(self, entries: Iterable[tuple[ResourceKey, ResourceGrant]] = ()):
        self._entries: list[tuple[ResourceKey, ResourceGrant]] = []
        self._by_key: dict[tuple, ResourceGrant] = {}
        self._homes: dict[tuple[str, str], str] = {}
        for key, grant in entries:
            self.add(key, grant)

    @staticmethod
    def _slot(key: ResourceKey) -> tuple[str, str]:
        return (key.resource, key.span)

    def add(self, key: ResourceKey, grant: ResourceGrant) -> "AuthorityMap":
        if not isinstance(key, ResourceKey) or not isinstance(grant, ResourceGrant):
            raise Refused("invalid-authority",
                          "authority map entries must be (ResourceKey, ResourceGrant)")
        home = self._homes.get(self._slot(key))
        if home is not None and home != key.home:
            raise Refused("custody-home",
                          f"name {key.name!r} is owned in home {home!r}, not {key.home!r}")
        existing = self._by_key.get(key.as_tuple())
        if existing is not None and existing.owner != grant.owner:
            raise Refused("competing-writer",
                          f"key {key.name!r} already has owner {existing.owner!r}")
        self._by_key[key.as_tuple()] = grant
        self._homes[self._slot(key)] = key.home
        self._entries.append((key, grant))
        return self

    def covers(self, key: ResourceKey) -> bool:
        return key.as_tuple() in self._by_key

    def grant(self, key: ResourceKey) -> ResourceGrant | None:
        return self._by_key.get(key.as_tuple())

    def owner(self, key: ResourceKey) -> str | None:
        found = self.grant(key)
        return None if found is None else found.owner

    def home_for(self, key: ResourceKey) -> str | None:
        return self._homes.get(self._slot(key))

    def names(self) -> tuple[str, ...]:
        return tuple(sorted({key.name for key, _ in self._entries}))

    def to_dict(self) -> dict:
        return {"entries": [{"key": key.to_dict(), "grant": grant.to_dict()}
                            for key, grant in self._entries]}

    @classmethod
    def first_party(cls, workspace: str, *, owner: str, holder: str | None = None,
                    generation: int = 0, records: Iterable[str] = RECORD_RESOURCES,
                    posts: Iterable[str] = ()) -> "AuthorityMap":
        """Declare one owner over the first-party surfaces of ``workspace``.

        Covers the three Markdown records, the named board posts (repo/number
        identifiers) and ``otto/release_train.py``'s gate loader.
        """
        entries = [(ResourceKey(workspace, resource, "", cls.RECORD_SCHEMA),
                    ResourceGrant(owner, holder, generation)) for resource in records]
        entries += [(ResourceKey(workspace, post, "", cls.POST_SCHEMA),
                     ResourceGrant(owner, holder, generation)) for post in posts]
        entries.append((ResourceKey(workspace, "otto/release_train.py", "gates",
                                    cls.RELEASE_SCHEMA),
                        ResourceGrant(owner, holder, generation)))
        return cls(entries)


@dataclass(frozen=True)
class Authority:
    """Resource-scoped permission evidence carried by one commit.

    ``permission`` is the resolved permission decision (never inferred from
    possession), ``holder`` / ``generation`` the independently validated custody
    the resource requires, and ``writer`` the identity claiming to act. ``map``
    is the trusted :class:`AuthorityMap` the decision and the custody are
    validated against.

    ``policy`` is the resolved ``otto.permissions`` ledger the decision was read
    from, ``policy_revision`` the immutable commit it was read at, and ``action``
    the act being authorized. When a policy ledger is supplied it is the
    authority: ``apply`` re-resolves the act against it rather than trusting the
    ``permission`` string, so a policy revoked after planning refuses before the
    first mutation.
    """
    key: ResourceKey
    writer: str
    permission: Permission = "granted"
    holder: str | None = None
    generation: int | None = None
    map: AuthorityMap = field(default_factory=AuthorityMap)
    policy: object | None = None
    policy_revision: str | None = None
    action: str | None = None

    def __post_init__(self):
        if not isinstance(self.key, ResourceKey):
            raise ValueError("authority requires a ResourceKey")
        _token(self.writer, "writer")
        if self.permission not in ("granted", "expired", "revoked", "denied"):
            raise ValueError("permission must be granted, expired, revoked or denied")
        if self.holder is not None:
            _token(self.holder, "holder")
        if self.generation is not None and (type(self.generation) is not int
                                            or self.generation < 0):
            raise ValueError("generation must be a nonnegative integer")
        if not isinstance(self.map, AuthorityMap):
            raise ValueError("authority requires an AuthorityMap")
        if self.policy_revision is not None:
            _token(self.policy_revision, "policy_revision")
        if self.action is not None:
            _token(self.action, "action")


# -- the durable change identity and ledger -----------------------------------


def change_identity(change_set: ChangeSet) -> str:
    """The durable identity of one intended change.

    Transition, resolved arguments and the bound effect surface — each effect's
    canonical ``target`` and its ``payload`` content identity, never its label
    alone — but never the probe-dependent ``pending`` / ``satisfied`` state,
    which changes as work completes. Two replans of one intent share this
    identity; a replay is recognized by it within one ``ResourceKey`` — the
    journal scopes every record by ``(key, identity)``, so another workspace's
    identical intent is a distinct commit. Two different payloads written under
    one label therefore name two distinct intents instead of one receipt.
    """
    if not isinstance(change_set, ChangeSet):
        raise ValueError("change identity requires a ChangeSet")
    canonical = {
        "transition": change_set.transition,
        "arguments": [list(pair) for pair in change_set.arguments],
        "effects": [[effect.name, effect.kind,
                     list(effect.target) if effect.target else None,
                     effect.payload] for effect in change_set.effects],
    }
    return hashlib.sha256(json.dumps(canonical, sort_keys=True, separators=(",", ":"),
                                     ensure_ascii=True).encode("utf-8")).hexdigest()


class CommitJournal:
    """The durable commit ledger: one revision and one change identity per key.

    ``path`` names a shared SQLite database — the deployment's single commit
    authority, whose ``BEGIN IMMEDIATE`` transaction is the atomic check-and-set
    at commit. ``None`` keeps a process-local ``:memory:`` ledger for tests and
    dry runs; it is durable within the process only. :meth:`resolve` names the
    durable ledger a workspace root owns, so ``apply`` never silently falls back
    to a ledger that forgets every call.
    """
    _SCHEMA = (
        "CREATE TABLE IF NOT EXISTS keys ("
        " key TEXT PRIMARY KEY, revision INTEGER NOT NULL,"
        " holder TEXT, generation INTEGER)",
        # One intent is one ``(key, identity)`` at the *revision it was planned
        # against*: the revision is part of the primary key so re-issuing the
        # same content identity on top of a newer base (an ``A -> B -> A``
        # write-back) is a fresh commit, not a false replay of the earlier one.
        # A genuine retry names the same revision and still reconciles.
        "CREATE TABLE IF NOT EXISTS commits ("
        " identity TEXT NOT NULL, key TEXT NOT NULL, revision INTEGER NOT NULL,"
        " state TEXT NOT NULL, receipt TEXT,"
        " PRIMARY KEY (key, identity, revision))",
    )

    def __init__(self, path: PathLike | None = None):
        self.path = None if path is None else Path(path).resolve()
        self._memory = None

    @staticmethod
    def resolve(root: PathLike) -> "CommitJournal":
        """The shared durable ledger ``root`` owns (``<root>/.otto/commit.db``)."""
        return CommitJournal(Path(root) / ".otto" / "commit.db")

    def _memory_db(self):
        if self._memory is None:
            self._memory = sqlite3.connect(":memory:")
            self._memory.execute("PRAGMA synchronous=FULL")
            for statement in self._SCHEMA:
                self._memory.execute(statement)
        return self._memory

    @contextmanager
    def _write(self):
        if self.path is None:
            db = self._memory_db()
            db.execute("BEGIN IMMEDIATE")
            try:
                yield db
            except BaseException:
                db.rollback()
                raise
            db.commit()
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path, timeout=10)) as db:
            db.execute("PRAGMA synchronous=FULL")
            try:
                db.execute("BEGIN IMMEDIATE")
                for statement in self._SCHEMA:
                    db.execute(statement)
                self._scope_commits_by_key(db)
                yield db
            except BaseException:
                db.rollback()
                raise
            db.commit()

    @staticmethod
    def _scope_commits_by_key(db) -> None:
        """Rebuild a ledger whose ``commits`` predate the ``(key, identity, revision)`` key."""
        primary = {row[1] for row in db.execute("PRAGMA table_info(commits)") if row[5]}
        if primary == {"key", "identity", "revision"}:
            return
        db.execute("ALTER TABLE commits RENAME TO commits_unscoped")
        db.execute(CommitJournal._SCHEMA[1])
        # A re-scoped legacy row keeps its recorded revision; a duplicate
        # ``(key, identity, revision)`` would collapse, but the old key never
        # admitted one.
        db.execute("INSERT OR REPLACE INTO commits(identity, key, revision, state, receipt)"
                   " SELECT identity, key, revision, state, receipt FROM commits_unscoped")
        db.execute("DROP TABLE commits_unscoped")

    def _read(self):
        """Return ``(connection, owned)``; ``(None, False)`` when no ledger exists."""
        if self.path is None:
            return self._memory_db(), False
        if not self.path.exists():
            return None, False
        return sqlite3.connect(self.path.as_uri() + "?mode=ro", uri=True,
                               timeout=10), True

    @staticmethod
    def _key_id(key: ResourceKey) -> str:
        return json.dumps(list(key.as_tuple()), separators=(",", ":"))

    @staticmethod
    def _prior_commit(db, key_id: str, identity: str, expected_revision: int):
        """The row naming *this* intent's own commit at ``expected_revision``.

        A retry re-presents the plan it was made from, so its reservation is
        recorded at ``expected_revision`` (a replan after the commit) or
        ``expected_revision + 1`` (the same plan retried, its acknowledgement
        lost). A commit of the same content identity at any *other* revision is
        a different intent on a different base -- an ``A -> B -> A`` write-back,
        never a false replay of the earlier ``A`` -- and is left to the fresh
        reservation below.
        """
        return db.execute(
            "SELECT revision, state, receipt FROM commits"
            " WHERE key=? AND identity=? AND revision IN (?, ?)"
            " ORDER BY revision DESC LIMIT 1",
            (key_id, identity, expected_revision, expected_revision + 1)).fetchone()

    def revision(self, key: ResourceKey) -> int:
        db, owned = self._read()
        if db is None:
            return 0
        try:
            row = db.execute("SELECT revision FROM keys WHERE key=?",
                             (self._key_id(key),)).fetchone()
        finally:
            if owned:
                db.close()
        return 0 if row is None else int(row[0])

    def commit(self, identity: str, key: ResourceKey | None = None) -> dict | None:
        """The record of ``identity`` on ``key`` (its newest revision when omitted)."""
        db, owned = self._read()
        if db is None:
            return None
        try:
            if key is None:
                row = db.execute("SELECT key, revision, state, receipt FROM commits"
                                 " WHERE identity=? ORDER BY revision DESC, rowid DESC",
                                 (identity,)).fetchone()
            else:
                row = db.execute("SELECT key, revision, state, receipt FROM commits"
                                 " WHERE key=? AND identity=?"
                                 " ORDER BY revision DESC, rowid DESC",
                                 (self._key_id(key), identity)).fetchone()
        finally:
            if owned:
                db.close()
        if row is None:
            return None
        return {"key": row[0], "revision": int(row[1]), "state": row[2],
                "receipt": json.loads(row[3]) if row[3] else None}

    def reserve(self, key: ResourceKey, identity: str, expected_revision: int,
                holder: str | None, generation: int | None):
        """Atomically claim the next revision for ``identity`` on ``key`` or refuse.

        A change identity is scoped to its key: the same intent on another
        workspace's key is a distinct commit, never a replay.

        Returns ``(status, payload)``: ``"reserved"`` with the new revision,
        ``"replayed"`` with the recorded receipt, ``"partial"`` with the
        crashed revision, or ``"stale"`` with the live revision.
        """
        key_id = self._key_id(key)
        with self._write() as db:
            prior = self._prior_commit(db, key_id, identity, expected_revision)
            if prior is not None:
                if prior[1] == "applied":
                    return "replayed", (json.loads(prior[2]) if prior[2] else None)
                return "partial", int(prior[0])
            row = db.execute("SELECT revision FROM keys WHERE key=?", (key_id,)).fetchone()
            current = 0 if row is None else int(row[0])
            if current != expected_revision:
                return "stale", current
            if row is None:
                db.execute("INSERT INTO keys(key, revision, holder, generation)"
                           " VALUES (?, 1, ?, ?)", (key_id, holder, generation))
            else:
                db.execute("UPDATE keys SET revision=revision+1, holder=?, generation=?"
                           " WHERE key=?", (holder, generation, key_id))
            db.execute("INSERT INTO commits(identity, key, revision, state, receipt)"
                       " VALUES (?, ?, ?, 'pending', NULL)",
                       (identity, key_id, expected_revision + 1))
            return "reserved", expected_revision + 1

    def reserve_many(self, keys: "tuple[ResourceKey, ...]", primary: ResourceKey,
                     identity: str, expected_revision: int,
                     holder: str | None, generation: int | None):
        """Fence every affected key in one transaction, or refuse the whole commit.

        The atomic check-and-set still happens on the primary key: a competing
        intent at the same ``expected_revision`` is refused ``stale``. Every
        other affected key (a board post beside a row, say) is fenced from its
        *current* revision inside the same ``BEGIN IMMEDIATE`` transaction, so no
        concurrent writer can slip between two effects of one commit. A partial
        or applied prior commit of this identity is reported before any fence.

        Returns ``(status, payload)`` with the same statuses as
        :meth:`reserve`; ``"reserved"`` carries ``{key_id: revision}``.
        """
        primary_id = self._key_id(primary)
        ids = [self._key_id(key) for key in keys]
        with self._write() as db:
            prior = self._prior_commit(db, primary_id, identity, expected_revision)
            if prior is not None:
                if prior[1] == "applied":
                    return "replayed", (json.loads(prior[2]) if prior[2] else None)
                return "partial", int(prior[0])
            row = db.execute("SELECT revision FROM keys WHERE key=?", (primary_id,)).fetchone()
            current = 0 if row is None else int(row[0])
            if current != expected_revision:
                return "stale", current
            revisions: dict[str, int] = {}
            for key_id in ids:
                live = db.execute("SELECT revision FROM keys WHERE key=?",
                                  (key_id,)).fetchone()
                base = 0 if live is None else int(live[0])
                if key_id == primary_id:
                    base = current
                new_revision = base + 1
                revisions[key_id] = new_revision
                if live is None:
                    db.execute("INSERT INTO keys(key, revision, holder, generation)"
                               " VALUES (?, ?, ?, ?)",
                               (key_id, new_revision, holder, generation))
                else:
                    db.execute("UPDATE keys SET revision=?, holder=?, generation=?"
                               " WHERE key=?", (new_revision, holder, generation, key_id))
            for key_id in ids:
                db.execute("INSERT INTO commits(identity, key, revision, state, receipt)"
                           " VALUES (?, ?, ?, 'pending', NULL)",
                           (identity, key_id, revisions[key_id]))
            return "reserved", revisions

    def complete(self, key: ResourceKey, identity: str, receipt: dict) -> None:
        self.complete_many((key,), identity, receipt)

    def complete_many(self, keys: "tuple[ResourceKey, ...]", identity: str,
                      receipt: dict,
                      revisions: "dict[str, int] | None" = None) -> None:
        encoded = json.dumps(receipt, sort_keys=True, separators=(",", ":"))
        default_revision = int(receipt["revision"])
        with self._write() as db:
            for key in keys:
                key_id = self._key_id(key)
                revision = (int(revisions[key_id]) if revisions is not None
                            else default_revision)
                # The reservation wrote exactly one pending row per key at its
                # own new revision; state plus per-key revision name it without
                # ambiguity when an earlier revision shares the identity.
                changed = db.execute(
                    "UPDATE commits SET state='applied', receipt=?"
                    " WHERE key=? AND identity=? AND revision=? AND state='pending'",
                    (encoded, key_id, identity, revision)).rowcount
                if changed != 1:
                    raise Refused("commit-state",
                                  f"commit {identity} is not pending; inspect before retry")

    def record_partial(self, key: ResourceKey, identity: str, receipt: dict) -> None:
        """Persist what a failed commit did, leaving its ``pending`` fence up."""
        self.record_partial_many((key,), identity, receipt)

    def record_partial_many(self, keys: "tuple[ResourceKey, ...]", identity: str,
                            receipt: dict,
                            revisions: "dict[str, int] | None" = None) -> None:
        encoded = json.dumps(receipt, sort_keys=True, separators=(",", ":"))
        default_revision = int(receipt["revision"])
        with self._write() as db:
            for key in keys:
                key_id = self._key_id(key)
                revision = (int(revisions[key_id]) if revisions is not None
                            else default_revision)
                db.execute("UPDATE commits SET receipt=?"
                           " WHERE key=? AND identity=? AND revision=?",
                           (encoded, key_id, identity, revision))


# -- the commit and its receipt -----------------------------------------------


@dataclass(frozen=True)
class CommitResult:
    """The Commit contract's receipt: what one ``apply`` committed, once."""
    identity: str
    transition: str
    revision: int
    committed: tuple[str, ...] = ()
    posted: tuple[str, ...] = ()
    skipped: tuple[str, ...] = ()
    replayed: bool = False
    findings: tuple[Finding, ...] = ()
    errors: tuple[str, ...] = ()

    @property
    def ok(self) -> bool:
        return not (self.findings or self.errors)

    @property
    def status(self) -> str:
        if self.findings:
            return "refused"
        if self.errors:
            return "failed"
        if self.replayed:
            return "reconciled"
        return "committed" if (self.committed or self.posted) else "no-op"

    def to_dict(self) -> dict:
        out = {"identity": self.identity, "transition": self.transition,
               "revision": self.revision, "status": self.status,
               "committed": list(self.committed), "posted": list(self.posted),
               "skipped": list(self.skipped), "replayed": self.replayed,
               "errors": list(self.errors), "findings": []}
        for finding in self.findings:
            out["findings"].append({
                "kind": finding.kind, "code": finding.code,
                "message": finding.message, "source": finding.source})
        return out


def _authorization_finding(authority: Authority) -> Finding | None:
    """The permission decision: an expired/revoked/absent grant refuses."""
    if authority.permission == "granted":
        return None
    code = {"expired": "expired-grant", "revoked": "revoked-grant"}.get(
        authority.permission, "no-permission")
    return _gate(code, f"writer {authority.writer!r} may not commit {authority.key.name!r}: "
                       f"permission is {authority.permission}")


def _policy_finding(authority: Authority) -> Finding | None:
    """The permission *policy* decision, re-resolved at commit time.

    Omitting a ledger keeps the caller's resolved ``permission`` decision (the
    trust boundary is the caller). Supplying one makes it the authority: the act
    is re-resolved through ``otto.permissions`` at the recorded policy revision,
    so a grant revoked between planning and commit refuses before mutation
    rather than relying on the value that was true when the plan was made.
    """
    if authority.policy is None:
        return None
    resolve = getattr(authority.policy, "resolve", None)
    if not callable(resolve):
        return _gate("policy-shape",
                     "authority policy must be an otto.permissions ledger")
    try:
        decision = resolve(authority.writer, authority.action or "work.start")
    except Exception as exc:
        return _gate("policy-unresolved",
                     f"writer {authority.writer!r} act {authority.action!r} could not be "
                     f"resolved at policy revision {authority.policy_revision!r}: {exc}")
    outcome = getattr(decision, "outcome", None)
    if outcome != "GO":
        return _gate("policy-refused",
                     f"writer {authority.writer!r} act {authority.action!r} is "
                     f"{getattr(decision, 'decision', outcome)} at policy revision "
                     f"{authority.policy_revision!r}")
    return None


def _custody_finding_for(authority: Authority, key: ResourceKey) -> Finding | None:
    """One target key's custody: map coverage, owner, and required holder/generation."""
    grant = authority.map.grant(key)
    if grant is None:
        home = authority.map.home_for(key)
        if home is not None and home != key.home:
            return _gate("custody-home",
                         f"{key.name!r} is owned in home {home!r}, not {key.home!r}")
        return _gate("unowned-resource",
                     f"no authority-map entry owns {key.name!r} in home {key.home!r}")
    if authority.writer != grant.owner:
        return _gate("wrong-holder",
                     f"writer {authority.writer!r} is not the owner {grant.owner!r} "
                     f"of {key.name!r}")
    # Custody is required exactly when the grant names one; ordinary
    # non-custodial edits (no holder, generation zero) need no lease.
    required = grant.holder is not None or grant.generation > 0
    if required and authority.holder is None:
        return _gate("missing-holder",
                     f"{key.name!r} requires a custody holder; the commit omits it")
    if required and grant.generation > 0 and authority.generation is None:
        return _gate("missing-generation",
                     f"{key.name!r} requires custody generation {grant.generation}; "
                     "the commit omits it")
    if authority.holder is not None and authority.holder != grant.current_holder:
        return _gate("stale-holder",
                     f"custody holder {authority.holder!r} is not the current holder "
                     f"{grant.current_holder!r} of {key.name!r}")
    if authority.generation is not None and authority.generation != grant.generation:
        return _gate("stale-generation",
                     f"custody generation {authority.generation} is stale for {key.name!r} "
                     f"(current {grant.generation})")
    return None


def _effect_key(effect, authority: Authority) -> ResourceKey:
    """The canonical key one bound effect commits (its own, else the commit's)."""
    if effect.target is None:
        return authority.key
    return ResourceKey(*effect.target)


def workspace_journal(workspace) -> CommitJournal:
    """The shared ledger a workspace's own runner commits through.

    A workspace whose root is a real checkout shares ``<root>/.otto/commit.db``
    across processes, so two concurrent runners fence each other. A scratch
    directory that is not a checkout keeps an in-process ledger instead: the
    runner never writes runtime state into a directory it does not own.
    """
    root = getattr(workspace, "root", None)
    if root is not None and Path(root, ".git").exists():
        return CommitJournal.resolve(root)
    return CommitJournal()


def workspace_authority(workspace, change_set: ChangeSet, *,
                        writer: str | None = None) -> Authority:
    """The first-party :class:`Authority` a workspace's own runner commits under.

    The runner is the workspace's own first-party writer, so the map is declared
    over exactly the keys the plan's bound effects name (the three records when
    none is bound), with no custody lease: an ordinary non-custodial edit needs
    none. A caller that needs a stricter authority (a board post under another
    holder, a custody generation, a policy revision) builds it itself and calls
    :func:`apply` directly.
    """
    name = getattr(workspace, "name", None) or "workspace"
    keys: list[ResourceKey] = []
    seen: set[tuple] = set()
    for effect in change_set.effects:
        if effect.target is None:
            continue
        key = ResourceKey(*effect.target)
        if key.as_tuple() not in seen:
            seen.add(key.as_tuple())
            keys.append(key)
    if not keys:
        keys = [ResourceKey(name, resource, "", AuthorityMap.RECORD_SCHEMA)
                for resource in AuthorityMap.RECORD_RESOURCES]
    who = writer or f"workspace:{name}"
    return Authority(keys[0], who, "granted",
                     map=AuthorityMap([(key, ResourceGrant(who)) for key in keys]))


def _verify_finding(change_set: ChangeSet) -> Finding | None:
    """Re-read every pending target and refuse if it changed out of band.

    A plan binds the exact bytes/revision it was made against; ``verify``
    re-reads the live target just before the commit reserves anything, so an
    out-of-band edit refuses *before* the first mutation rather than writing
    over a state the plan never inspected.
    """
    pending = set(change_set.pending)
    for effect in change_set.effects:
        if effect.name not in pending or effect.verify is None:
            continue
        reason = effect.verify()
        if reason:
            return _gate("target-changed", f"{effect.name}: {reason}")
    return None


def _affected_keys(change_set: ChangeSet, authority: Authority) -> tuple[ResourceKey, ...]:
    """Every distinct key this commit fences, the commit's own key first."""
    keys = [authority.key]
    seen = {authority.key.as_tuple()}
    for effect in change_set.effects:
        key = _effect_key(effect, authority)
        if key.as_tuple() not in seen:
            seen.add(key.as_tuple())
            keys.append(key)
    return tuple(keys)


def _targets_finding(change_set: ChangeSet, authority: Authority) -> Finding | None:
    """Validate *every* bound target before the first mutation.

    An effect that commits outside the commit's own key — a board post beside a
    row — is refused ``unowned-resource`` unless the trusted map covers it and
    the writer owns it, so a row-only authority can never reach a mixed post.
    """
    seen: set[tuple] = set()
    for effect in change_set.effects:
        key = _effect_key(effect, authority)
        if key.as_tuple() in seen:
            continue
        seen.add(key.as_tuple())
        finding = _custody_finding_for(authority, key)
        if finding is not None:
            return finding
    return None


def apply(change_set: ChangeSet, authority: Authority, expected_revision: int, *,
          journal: "CommitJournal | PathLike | None" = None) -> CommitResult:
    """Commit ``change_set`` once, under ``authority``, at ``expected_revision``.

    The three-argument signature is constitutional and unchanged; ``journal`` is
    a keyword-only deployment detail (the shared ledger) and never a second
    positional parameter. Every refusal is a typed :class:`CommitResult` naming
    its code — a stale patch, a replay, a competing writer, a foreign home, an
    unpermitted or stale holder and a lost acknowledgement are all refused
    before mutation or fail closed, never applied partially and silently.

    The permission decision is re-resolved through the supplied policy ledger,
    every bound effect target is validated against the trusted map *before* the
    first mutation, and every affected key is fenced in one journal transaction.
    """
    if not isinstance(change_set, ChangeSet):
        raise ValueError("apply requires a ChangeSet")
    if not isinstance(authority, Authority):
        raise ValueError("apply requires an Authority")
    if type(expected_revision) is not int or expected_revision < 0:
        raise ValueError("expected_revision must be a nonnegative integer")
    if journal is None:
        if change_set.root is None:
            return CommitResult(
                change_identity(change_set), change_set.transition, expected_revision,
                findings=(_gate("no-journal",
                                "no shared durable ledger resolved and none was supplied; "
                                "refusing rather than forgetting this commit"),))
        journal = CommitJournal.resolve(change_set.root)
    elif isinstance(journal, (str, Path)):
        journal = CommitJournal(journal)
    elif not isinstance(journal, CommitJournal):
        raise ValueError("journal must be a CommitJournal, a path or None")

    identity = change_identity(change_set)
    transition = change_set.transition
    if change_set.errors:
        return CommitResult(identity, transition, expected_revision,
                            errors=tuple(change_set.errors),
                            findings=(_gate("unprepared-plan",
                                            "the plan could not inspect every effect; "
                                            "nothing was committed"),))

    # The four identities, kept apart, all validated before the first mutation:
    # authorization, then the policy decision at its trusted revision, then the
    # custody of *every* bound target.
    finding = (_authorization_finding(authority) or _policy_finding(authority)
               or _targets_finding(change_set, authority)
               or _verify_finding(change_set))
    if finding is not None:
        return CommitResult(identity, transition, expected_revision, findings=(finding,))

    keys = _affected_keys(change_set, authority)
    status, payload = journal.reserve_many(keys, authority.key, identity,
                                           expected_revision, authority.holder,
                                           authority.generation)
    if status == "replayed":
        stored = payload or {}
        return CommitResult(identity, transition,
                            int(stored.get("revision", expected_revision)),
                            committed=tuple(stored.get("committed", ())),
                            posted=tuple(stored.get("posted", ())),
                            skipped=tuple(stored.get("skipped", ())), replayed=True)
    if status == "partial":
        return CommitResult(identity, transition, int(payload),
                            findings=(_gate("lost-ack",
                                            "a prior commit of this change never "
                                            "acknowledged; inspect the resource before "
                                            "retry"),))
    if status == "stale":
        return CommitResult(identity, transition, int(payload),
                            findings=(_gate("stale-revision",
                                            f"resource is at revision {payload}, not the "
                                            f"planned {expected_revision}"),))

    revision = int(payload[journal._key_id(authority.key)])
    pending = set(change_set.pending)
    committed: list[str] = []
    posted: list[str] = []
    errors: list[str] = []
    try:
        for effect in change_set.effects:
            if effect.name not in pending:
                continue
            if effect.verify is not None:
                reason = effect.verify()
                if reason:
                    errors.append(f"{effect.name}: {reason}")
                    break
            try:
                item = effect.apply()
            except Exception as exc:
                errors.append(f"{effect.name}: application failed; inspect its target "
                              f"before retry (it may have changed): {exc}")
                break
            if item is None:
                continue
            (committed if effect.kind == "change" else posted).append(item)
    except BaseException:
        # An interrupt cannot be turned into a silent partial state: the ledger
        # keeps this identity's pending fence up so a retry refuses.
        journal.record_partial_many(keys, identity, {"revision": revision,
                                   "committed": committed, "posted": posted},
                                   revisions=payload)
        raise

    if errors:
        journal.record_partial_many(keys, identity, {"revision": revision,
                                   "committed": committed, "posted": posted},
                                   revisions=payload)
        return CommitResult(identity, transition, revision,
                            committed=tuple(committed), posted=tuple(posted),
                            skipped=change_set.satisfied, errors=tuple(errors))

    receipt = {"revision": revision, "committed": committed, "posted": posted,
               "skipped": list(change_set.satisfied)}
    journal.complete_many(keys, identity, receipt, revisions=payload)
    return CommitResult(identity, transition, revision, committed=tuple(committed),
                        posted=tuple(posted), skipped=change_set.satisfied)
def _selection_problem(workspace):
    """Why the canonical delivery selection is absent; None when it is selected."""
    missing = {"release", "lane", "project"} - {kind.name for kind in workspace.record_kinds}
    if missing:
        return f"record kind {', '.join(sorted(missing))} not declared"
    missing = {"has-lane", "includes-project"} - {rule["name"] for rule in workspace.relation_kinds}
    if missing:
        return f"relation {', '.join(sorted(missing))} not declared"
    resources = PACKAGE_ROOT / "templates" / "delivery"
    directory = workspace.paths.get("pipelines")
    if directory is None:
        return "no pipelines path is declared"
    path = directory / "delivery.toml"
    try:
        if not path.is_file() or path.is_symlink() or not path.resolve().is_relative_to(workspace.root):
            return f"{path.relative_to(workspace.root).as_posix()} is missing, a symlink or outside the workspace"
        defaults, location = read_declaration(resources / "declarations.toml")
        expected = RelationshipSchema.from_declarations(
            ("release", "lane", "project"), defaults["relation_kinds"], location)
        actual = RelationshipSchema.from_workspace(workspace)
        for name, rule in expected.relation_kinds.items():
            if actual.relation_kinds.get(name) != rule:
                return f"relation {name} differs from the package's declaration"
        if (tomllib.loads(path.read_text(encoding="utf-8"))
                != tomllib.loads((resources / "delivery.toml").read_text(encoding="utf-8"))):
            return (f"{path.relative_to(workspace.root).as_posix()} differs from the "
                    "package's templates/delivery/delivery.toml")
        return None
    except (OSError, UnicodeError, ValueError) as exc:
        # The ordinary declaration/conformance checks diagnose malformed local
        # pipelines; an unrecognized selection must not activate these guards.
        return f"the delivery selection cannot be read: {exc}"


def delivery_selected(workspace):
    """Use the same canonical relations and pipeline that delivery_setup selects."""
    return _selection_problem(workspace) is None


def inactive_checks(workspace):
    """A failing check when a workspace shows delivery intent but is not selected.

    Intent is a declared release or lane kind, a has-lane or includes-project
    relation, or a pipelines/delivery.toml. The guards must never switch off
    silently, for example after a package change to the canonical pipeline.
    """
    reason = _selection_problem(workspace)
    if reason is None:
        return ()
    directory = workspace.paths.get("pipelines")
    intent = ({"release", "lane"} & {kind.name for kind in workspace.record_kinds}
              or {"has-lane", "includes-project"} & {rule["name"] for rule in workspace.relation_kinds}
              or (directory is not None and os.path.lexists(directory / "delivery.toml")))
    if not intent:
        return ()
    message = (f"delivery guards are inactive: {reason}; the package's delivery checks "
               "and transitions are not registered until the workspace selects the "
               "canonical declaration in templates/delivery")
    return (Check("delivery-guards-active", "always",
                  "Check that declared delivery selects the package's delivery guards",
                  lambda context: [message]),)


def _graph(workspace):
    batch = load_records(workspace)
    index = RelationshipIndex.from_batch(
        batch, schema=RelationshipSchema.from_workspace(workspace))
    return {record.ref: record for record in batch.records}, index


def _read(workspace, path):
    target = workspace.root / path
    if not target.resolve().is_relative_to(workspace.root):
        raise ValueError(f"{path}: source outside workspace")
    return target.read_text(encoding="utf-8")


def _task_events(events_root, project):
    """The plan name and its live event states (empty without an event ref)."""
    plan = Path(project.source.path).parent.name
    return plan, live_task_states(events_root, plan) or {}


def _tasks(workspace, project, *, events_root=None, events=None):
    """``tasks.md`` rows with the plan's event ref, when present, overlaid.

    ``events_root`` names the repository that holds the ref when ``workspace``
    is an exported snapshot of committed planning source.
    """
    rows = _committed_rows(workspace, project)
    plan, states = events or _task_events(events_root or workspace.root, project)
    return overlay_task_rows(rows, states, plan)


def _committed_rows(workspace, project):
    """``tasks.md`` rows as committed, without any recorded event."""
    return read_task_rows(_read(workspace, Path(project.source.path).with_name("tasks.md")))


def _project_done(workspace, project, *, composed=None, events_root=None):
    if _state(project) != "done":
        return [f"{project.source.path}: {project.ref} is not done"]
    rows = _tasks(workspace, project, events_root=events_root)
    errors = check_pack_shape(workspace, (project,), composed=composed)
    if not rows:
        errors.append(f"{project.ref}: completion has no task evidence")
    cells = {row.task_id: row.progress for row in rows if row.task_id}
    for row in rows:
        if not row.well_formed or not row.task_id or not releases(cells, row.task_id):
            errors.append(f"{project.ref}: incomplete task at tasks.md:{row.line}")
    return errors


def _lane_done(workspace, records, index, lane, *, composed=None, events_root=None):
    return [error
            for edge in index.outgoing(lane, "includes-project")
            for error in _project_done(workspace, records[edge.target], composed=composed,
                                       events_root=events_root)]


def _invariants(workspace, records, index, *, composed=None, events_root=None):
    errors = []
    owners = {}
    for ref, record in records.items():
        state = _state(record)
        if ref.kind in {"release", "lane"} and state not in STATES:
            errors.append(f"{record.source.path}: unknown or missing delivery status {state!r}")
        if ref.kind != "lane":
            continue
        parents = [edge.source for edge in index.incoming(ref, "has-lane")]
        current = [parent for parent in parents if _state(records[parent]) in CURRENT]
        if state in CURRENT:
            if len(current) != 1:
                errors.append(f"{record.source.path}: {ref} requires one current governing release; "
                              f"found {', '.join(map(str, current)) or 'none'}")
            for edge in index.outgoing(ref, "includes-project"):
                owners.setdefault(edge.target, []).append(ref)
        # A current declaration of completion cannot hide unfinished work.
        # Historical lanes under historical releases are not re-judged using
        # today's project state; a later run may have continued that project.
        if state == "done" and current:
            errors.extend(_lane_done(workspace, records, index, ref, composed=composed,
                                     events_root=events_root))
        if state in READY:
            for parent in parents:
                if _state(records[parent]) == "done" and not current:
                    errors.append(f"{parent}: done but {ref} still active without a receiving release")
    for project, lanes in sorted(owners.items()):
        if len(lanes) > 1:
            sources = ", ".join(f"{lane} ({records[lane].source.path})" for lane in sorted(lanes))
            errors.append(f"{project}: conflicting current lanes: {sources}")
    # Project completion is checked for current governed projects only.
    for ref in sorted(owners):
        if _state(records[ref]) == "done":
            errors.extend(_project_done(workspace, records[ref], composed=composed,
                                        events_root=events_root))
    return errors


def register_checks(workspace, *, composed=None):
    def run(context):
        try:
            records, index = _graph(workspace)
            return _invariants(workspace, records, index, composed=composed)
        except (OSError, UnicodeError, ValueError) as exc:
            return [str(exc)]
    return (Check("delivery-invariants", "always",
                  "Check declared current delivery membership and completion", run),
            Check("delivery-qualification-policy", "always",
                  "Check authored release claim tables and named receivers",
                  lambda context: _qualification_policy_check(workspace)))


def _git(root, *args):
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0",
               GIT_NO_LAZY_FETCH="1", GIT_NO_REPLACE_OBJECTS="1")
    try:
        return subprocess.run(
            ["git", "-C", str(root), *args], env=env, check=True,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30).stdout
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError(f"advertised planning source cannot be verified ({args[0]})") from exc


def _source_snapshot(workspace, source, target):
    """Read the exact advertised commit, with the local policy bytes bound.

    No fetch, checkout, ref update, or execution of the advertised adapter.
    Any local adapter is already an explicitly trusted workspace policy; the
    snapshot uses an inert placeholder, never code from the selected commit.
    The copied tree is the planning records, the local policy files, and the
    workspace's vendored packs (``.otto/``): a declared ``[[packs]]`` entry
    resolves the workspace's organisation and its project templates from those
    bytes, so the snapshot's own ``load_workspace`` succeeds exactly as the
    live root does.
    """
    adapter = workspace.config.adapters
    module = adapter.module if adapter else None
    pipeline = (workspace.paths["pipelines"] / "delivery.toml").relative_to(workspace.root).as_posix()
    policy = {"otto.toml", pipeline}
    if module:
        policy.add(module)
    local_policy = {}
    for name in sorted(policy):
        path = workspace.root / name
        if path.is_symlink() or not path.is_file() or not path.resolve().is_relative_to(workspace.root):
            raise ValueError(f"{name}: unverifiable local delivery policy")
        local_policy[name] = path.read_bytes()
    declaration = tomllib.loads(local_policy["otto.toml"].decode("utf-8"))
    origins, ref = validate_planning_trust(declaration.get("delivery"))
    origin = _git(workspace.root, "remote", "get-url", "origin").decode().strip()
    if origin not in origins:
        raise ValueError("origin does not match the configured planning repository")
    advertised = _git(workspace.root, "ls-remote", "--exit-code", "origin", ref).decode().splitlines()
    if advertised != [f"{source}\t{ref}"]:
        raise ValueError("selected source does not match the advertised planning ref")
    if _git(workspace.root, "rev-parse", "--verify", source + "^{commit}").decode().strip() != source:
        raise ValueError("advertised planning source is not the selected exact commit")
    repo = Path(_git(workspace.root, "rev-parse", "--show-toplevel").decode().strip()).resolve()
    prefix = workspace.root.relative_to(repo).as_posix()
    prefix = "" if prefix == "." else prefix + "/"
    entries = _git(workspace.root, "ls-tree", "-r", "-z", "--full-tree", source,
                   *(["--", prefix] if prefix else []))
    copied = set()
    for entry in entries.split(b"\0"):
        if not entry:
            continue
        metadata, raw_path = entry.split(b"\t", 1)
        full = raw_path.decode()
        if not full.startswith(prefix):
            continue
        path = PurePosixPath(full[len(prefix):])
        name = path.as_posix()
        # The planning records (``*.md``), the policy files, and the workspace's
        # vendored packs under the reserved namespace. A declared ``[[packs]]``
        # entry resolves its organisation and project templates from those bytes,
        # so ``load_workspace`` below reads the exact advertised tree, not a
        # partial one.
        if (name not in policy and path.suffix != ".md"
                and not name.startswith(RESERVED_NAMESPACE + "/")):
            continue
        if path.is_absolute() or ".." in path.parts or metadata.split()[0] not in {b"100644", b"100755"}:
            raise ValueError(f"unverifiable planning source: {name}")
        content = _git(workspace.root, "show", f"{source}:{full}")
        if name in policy and content != local_policy[name]:
            raise ValueError(f"{name}: local delivery policy differs from advertised source")
        dest = target / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(b"" if name == module else content)
        copied.add(name)
    if not policy <= copied:
        raise ValueError("advertised planning source is missing the selected delivery policy")
    live = load_workspace(target, validate_registrations=False)
    if not delivery_selected(live):
        raise ValueError("advertised source does not select the canonical delivery declaration")
    return live


def _required(args, names):
    return [f"missing required context --{name.replace('_', '-')}"
            for name in names if not isinstance(getattr(args, name, None), str)
            or not getattr(args, name).strip()
            or getattr(args, name).strip().lower() in PLACEHOLDERS]


def _receipt_references(args, names):
    errors = []
    for name in names:
        value = getattr(args, name)
        try:
            url = urlsplit(value)
            valid = (url.scheme == "https" and bool(url.hostname) and bool(url.path.strip("/"))
                     and not url.username and not url.password
                     and not any(char.isspace() for char in value))
        except ValueError:
            valid = False
        if not valid:
            errors.append(f"--{name.replace('_', '-')} must reference a durable HTTPS receipt")
    return errors


def _ref(records, kind, value):
    ref = RecordRef.parse(value)
    if ref.kind != kind or ref not in records:
        raise ValueError(f"unknown or incorrectly typed {kind}: {value}")
    return ref


def _selection(records, index, args):
    release = _ref(records, "release", args.release)
    lane = _ref(records, "lane", args.lane)
    if lane not in {edge.target for edge in index.outgoing(release, "has-lane")}:
        raise ValueError(f"{release} does not govern {lane}")
    return release, lane


def _same_selected(local, live, paths):
    errors = []
    for path in sorted({Path(path).as_posix() for path in paths}):
        try:
            if _read(local, path) != _read(live, path):
                errors.append(f"{path}: local record differs from advertised source")
        except (OSError, UnicodeError, ValueError):
            errors.append(f"{path}: selected local record cannot be verified")
    return errors


def _has_token(value, token):
    """Match a whole ID token, never part of a longer one (s1 is not s12)."""
    return (isinstance(token, str) and bool(token) and re.search(
        rf"(?<![\w.-]){re.escape(token)}(?![\w-]|\.\w)", value) is not None)


def _run_start(workspace, project, args):
    path = Path(project.source.path).with_name("inputs.md")
    # Use the same live-line masking as the generic record reader.
    live = "\n".join(live_lines(_read(workspace, path)))
    fields = named_field_matches(live, ("Run start",))
    if len(fields) != 1:
        return [f"{path}: expected one actual Run start field"]
    value = fields[0].group(2)
    if re.match(r"(?i)\s*(pending|prepared|not launched|not authorized|held)\b", value):
        return [f"{path}: Run start is not an actual authorized start"]
    links = {match.group(1) for match in LINK.finditer(value)}
    missing = [key for key, present in (
        ("run-start", args.run_start in links),
        ("board", args.board in links),
        ("manager", _has_token(value, args.manager)),
        ("session", _has_token(value, args.session)),
    ) if not present]
    return [f"{path}: Run start does not bind {key}" for key in missing]


def _dispatch_task_readiness(workspace, project, task, *, composed=None):
    """Snapshot readiness for a dispatch-opted workspace (TD-4 provider hook).

    Returns ``None`` when the workspace has not opted in, so the caller
    keeps its existing non-dispatch policy unchanged. For an opted-in
    workspace the return is the snapshot's own verdict: ``[]`` when the
    exact task reads READY, otherwise located errors naming the readiness
    and each finding's fix. No Progress/Depends parsing happens on this
    path, and an unavailable snapshot fails closed rather than falling
    back to the legacy row parser.
    """
    if getattr(workspace.config, "dispatch", None) is None:
        return None
    label = f"{project.ref}: task {task}"
    try:
        from .core.engine_seams import Invocation, load_rule_registry
        registry = load_rule_registry(workspace, composed=composed)
        reader = registry.readers.get("dispatch.snapshot")
        if reader is None:
            return [f"{label} has no registered dispatch snapshot reader"]
        invocation = Invocation("delivery-ready", workspace.root, {}, workspace=workspace)
        snapshot = reader.func(invocation).values["snapshot"]
    except Exception as exc:
        return [f"{label} dispatch snapshot unavailable: {exc}"]
    name = str(project.ref)
    segment = name.split(":", 1)[1] if ":" in name else name
    state = snapshot.tasks.get(f"task:{segment}/{task}")
    if state is None:
        return [f"{project.ref}: unknown or ambiguous task {task}"]
    if state.readiness == "READY":
        return []
    errors = [f"{label} is {state.readiness}"]
    for finding in snapshot.findings:
        if finding.task == state.task and finding.action:
            errors.append(f"{label} {finding.code}: {finding.action}")
    return errors


def _task_ready(workspace, project, task, *, composed=None, events_root=None):
    errors = check_pack_shape(workspace, (project,), composed=composed)
    events = plan, states = _task_events(events_root or workspace.root, project)
    live = states.get(task)
    if live is not None and live.held:
        errors.append(f"{project.ref}: task {task} is held on {REF_PREFIX}{plan}"
                      + (f": {live.hold_reason}" if live.hold_reason else ""))
    spent = f"{project.ref}: task {task} already consumed its review round"
    dispatched = _dispatch_task_readiness(workspace, project, task, composed=composed)
    if dispatched is not None:
        if live is not None and live.done:
            errors.append(f"{project.ref}: task {task} is not open")
        elif review_spent(None, live):
            errors.append(spent)
        return errors + dispatched
    rows = _tasks(workspace, project, events=events)
    matches = [row for row in rows if row.task_id == task and row.well_formed]
    if len(matches) != 1:
        return errors + [f"{project.ref}: unknown or ambiguous task {task}"]
    row = matches[0]
    # An overlaid status may no longer show a badge the pack committed.
    committed = row.progress if live is None else next(
        other.progress for other in _committed_rows(workspace, project) if other.line == row.line)
    if not row.progress.startswith("[ ]"):
        errors.append(f"{project.ref}: task {task} is not open")
    elif review_spent(committed, live):
        errors.append(spent)
    if not row.scope.strip() or not row.proof.strip():
        errors.append(f"{project.ref}: task {task} lacks scope or focused proof")
    cells = {other.task_id: other.progress for other in rows if other.task_id}
    for dependency in row.depends_on.split(","):
        dependency = dependency.strip().strip("*\x60")
        if dependency in {"", "-", "—"}:
            continue
        found = [other for other in rows if other.task_id == dependency and other.well_formed]
        if len(found) != 1 or not releases(cells, dependency, task):
            errors.append(f"{project.ref}: task {task} dependency {dependency} is not complete")
    return errors


def _live_scopes(workspace, records, index, selected, *, events_root=None):
    """Authoritative open scope evidence for the manager's overlap decision.

    An overlap is a diagnostic, not automatically a conflicting assignment.
    This is not a second reservation ledger or an inferred permission.
    """
    scopes = []
    for lane, record in sorted(records.items()):
        if lane.kind != "lane" or _state(record) not in CURRENT:
            continue
        for edge in index.outgoing(lane, "includes-project"):
            project = records[edge.target]
            if project.ref == selected or _state(project) in HISTORY:
                continue
            for row in _tasks(workspace, project, events_root=events_root):
                if row.well_formed and row.task_id and row.progress.startswith("[ ]"):
                    scopes.append((str(lane), str(project.ref), row.task_id, row.scope))
    return tuple(scopes)


def inspect_current_delivery(workspace, args, *, composed=None):
    """Return (blocking findings, live scope inventory) without writing anything.

    The explicit context values point to independently accepted current
    receipts. Their presence and canonical Run start binding are checkable;
    their authenticity, hold/review and sole-writer attestations remain the
    accountable actor's responsibility, not inferred from arbitrary text.
    """
    errors = _required(args, SELECTION + RUN_CONTEXT)
    if errors:
        return errors, ()
    errors = _receipt_references(args, RECEIPT_CONTEXT)
    if errors:
        return errors, ()
    if not re.fullmatch(r"[0-9a-f]{40}", args.source):
        return ["--source must be an exact full planning commit SHA"], ()
    try:
        with TemporaryDirectory(prefix="otto-delivery-source-") as directory:
            live = _source_snapshot(workspace, args.source, Path(directory))
            records, index = _graph(live)
            # The snapshot holds committed planning; execution state stays on
            # the planning repository's local event refs.
            errors = _invariants(live, records, index, composed=composed,
                                 events_root=workspace.root)
            release, lane = _selection(records, index, args)
            project = _ref(records, "project", args.project)
            if project not in {edge.target for edge in index.outgoing(lane, "includes-project")}:
                errors.append(f"{project} is not included in {lane}")
            if _state(records[release]) not in READY or _state(records[lane]) not in READY:
                errors.append("selected release and lane must be active or running")
            if _state(records[project]) in HISTORY | {"paused", "prepared"}:
                errors.append(f"{project}: selected project is not ready to dispatch")
            pack = Path(records[project].source.path).parent
            errors.extend(_same_selected(workspace, live, (
                records[release].source.path, records[lane].source.path,
                records[project].source.path, pack / "inputs.md", pack / "tasks.md")))
            errors.extend(_run_start(live, records[project], args))
            errors.extend(_task_ready(live, records[project], args.task, composed=composed,
                                      events_root=workspace.root))
            return errors, _live_scopes(live, records, index, project,
                                        events_root=workspace.root)
    except (OSError, UnicodeError, ValueError) as exc:
        return [str(exc)], ()


def _completion(workspace, args, *, composed=None):
    errors = _required(args, SELECTION + ("completion_evidence",))
    if errors:
        return errors
    errors = _receipt_references(args, ("completion_evidence",))
    if errors:
        return errors
    if not re.fullmatch(r"[0-9a-f]{40}", args.source):
        return ["--source must be an exact full planning commit SHA"]
    try:
        with TemporaryDirectory(prefix="otto-delivery-source-") as directory:
            live = _source_snapshot(workspace, args.source, Path(directory))
            records, index = _graph(live)
            release, lane = _selection(records, index, args)
            errors = _invariants(live, records, index, composed=composed,
                                 events_root=workspace.root)
            if _state(records[release]) not in READY or _state(records[lane]) not in READY | {"done"}:
                errors.append("completion requires the current governing release and lane")
            paths = [records[release].source.path, records[lane].source.path]
            for edge in index.outgoing(lane, "includes-project"):
                path = Path(records[edge.target].source.path)
                paths.extend((path, path.with_name("inputs.md"), path.with_name("tasks.md")))
            errors.extend(_same_selected(workspace, live, paths))
            errors.extend(_lane_done(live, records, index, lane, composed=composed,
                                     events_root=workspace.root))
            return list(dict.fromkeys(errors))
    except (OSError, UnicodeError, ValueError) as exc:
        return [str(exc)]


# Generic qualification checks exact identities and the selected release's own
# authored claim table. Publication/version-source/carry policy remains local.
#
# The packaged preflight spells the bar's first column ``Gate``; the generated
# release record (``templates/delivery/release.md``) authors ``Milestone``. Both
# name the same bar, so one shared mapping reads either spelling and every
# consumer — the packaged preflight and the Final path — accepts the unchanged
# generated record instead of a hand edit. A record carrying both spellings is
# ambiguous and refused.
QUALIFICATION_HEADER = ("Gate", "Claim", "Receiver", "Requirement")
MILESTONES = ("Milestone", *QUALIFICATION_HEADER[1:])
QUALIFICATION_HEADERS = (QUALIFICATION_HEADER, MILESTONES)
IDENTITY = ("release", "gate", "source", "candidate", "tree",
            "version", "artifact", "installed")
QUALIFICATION_ARGS = IDENTITY + ("evidence_file",)


def _claim_table(text, headers, *, required=True):
    tables = [rows for columns, _, rows in _tables(text) if columns in headers]
    if len(tables) > 1:
        raise ValueError("expected one release qualification claim table")
    table = tables[0] if tables else None
    # An optional reader runs over every release, including one whose bar is not
    # filled yet; a missing or still-empty table is an error only when required.
    if not table and not required:
        return {}
    if table is None:
        raise ValueError("expected one release qualification claim table")
    claims = {}
    for line, cells in table:
        if len(cells) != len(headers[0]):
            raise ValueError(f"qualification table line {line}: malformed claim")
        gate, claim, receiver, requirement = cells
        if (not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", gate)
                or not re.fullmatch(r"[a-z0-9-]+", claim)
                or not _present(receiver) or any(c.isspace() for c in receiver)
                or requirement not in {"pass", "owner-disposition"}):
            raise ValueError(f"qualification table line {line}: invalid claim or receiver")
        rows = claims.setdefault(gate, {})
        if claim in rows:
            raise ValueError(f"duplicate qualification claim {gate}/{claim}")
        rows[claim] = (receiver, requirement)
    if not claims:
        raise ValueError("qualification claim table is empty")
    return claims


def _qualification_policy(text, *, required=True):
    claims = _claim_table(text, QUALIFICATION_HEADERS, required=required)
    for gate, rows in claims.items():
        if any(rows.get(claim, ("", ""))[1] != "pass"
               for claim in ("candidate-build", "installed-package")):
            raise ValueError(f"{gate}: missing required candidate-build or installed-package claim")
    return claims


def _qualification_policy_check(workspace):
    try:
        records, _ = _graph(workspace)
        for ref, record in records.items():
            if ref.kind == "release":
                _qualification_policy(_read(workspace, record.source.path), required=False)
        return []
    except (OSError, UnicodeError, ValueError) as exc:
        return [str(exc)]


def _unique_json(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate evidence key {key}")
        result[key] = value
    return result


def _load_qualification_evidence(path):
    # An explicit, local copy of the accountable proof receipt; never fetch
    # an arbitrary URL or echo its contents. No file or board is changed.
    with Path(path).open(encoding="utf-8") as stream:
        packet = json.load(stream, object_pairs_hook=_unique_json)
    if not isinstance(packet, dict):
        raise ValueError("qualification evidence must be an object")
    return packet


def _qualification_claims(policy, identity, packet):
    errors = []
    if packet.get("identity") != identity:
        errors.append("missing or stale qualification packet identity")
    rows = packet.get("claims")
    if not isinstance(rows, list):
        return errors + ["missing qualification claims"]
    seen = set()
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("claim"), str):
            errors.append("malformed qualification claim")
            continue
        claim = row["claim"]
        if claim in seen:
            errors.append(f"{claim}: duplicate qualification evidence")
            continue
        seen.add(claim)
        if claim not in policy:
            errors.append(f"{claim}: not a claim for selected gate")
            continue
        receiver, requirement = policy[claim]
        label = f"{claim} (receiver {receiver})"
        if row.get("identity") != identity:
            errors.append(f"{label}: stale or missing candidate/package/planning-source evidence")
        if row.get("receiver") != receiver:
            errors.append(f"{label}: wrong or missing receiver")
        if not _receipt(row.get("receipt")) or not _present(row.get("result")):
            errors.append(f"{label}: missing durable receipt or observed result")
        verdict = row.get("verdict")
        if verdict == "pass":
            if not _present(row.get("proof")):
                errors.append(f"{label}: missing proof command, venue or review reference")
            kind, count = row.get("proof_kind"), row.get("observations")
            if (kind not in ("command", "review") or type(count) is not int or count < 1
                    or (kind == "command" and
                        (type(row.get("exit")) is not int or row["exit"] != 0))):
                errors.append(f"{label}: missing, failed or zero-result proof")
            if str(row.get("result", "")).strip().lower() in {
                    "not run", "unrun", "failed", "skipped", "blocked", "0 passed"}:
                errors.append(f"{label}: result is not a pass")
        elif verdict == "accepted-limitation" and requirement == "owner-disposition":
            if not _receipt(row.get("decision")) or not _present(row.get("remaining_scope")):
                errors.append(f"{label}: missing accepted owner decision or remaining scope")
        else:
            errors.append(f"{label}: required evidence has not passed")
        # These are observed identities from the build/install venue, not
        # inferred from the package version, a tag or the supplied identity.
        if claim == "candidate-build":
            if (row.get("built_from") != identity["candidate"]
                    or row.get("built_tree") != identity["tree"]
                    or row.get("artifact_sha256") != identity["artifact"]):
                errors.append(f"{label}: build provenance does not match the candidate artifact")
        if claim == "installed-package":
            if (row.get("installed_from_sha256") != identity["artifact"]
                    or row.get("installed_record_sha256") != identity["installed"]
                    or row.get("installed_version") != identity["version"]):
                errors.append(f"{label}: installed identity does not match the candidate artifact")
    for claim, (receiver, _) in policy.items():
        if claim not in seen:
            errors.append(f"{claim} (receiver {receiver}): missing qualification evidence")
    return errors


# The named Otto publication checker (SW R1.7). A release's publication receipt
# must cover its exact tag, commit, artifact and installed identity; a bare
# boolean confirms nothing about identity. One rule serves the archived release
# and the release transition's local publication binding, so a mismatched tag,
# artifact or installation is refused rather than accepted.
PUBLICATION_IDENTITY = ("version", "commit", "artifact", "installed")


def publication_identity_errors(expected, published):
    """How a published receipt fails the release's exact published identity."""
    if not isinstance(published, dict):
        return ["publication requires an identity, not a bare result"]
    errors = []
    version = expected.get("version")
    if not _present(version) or any(c.isspace() for c in str(version)):
        errors.append("publication requires an exact version")
    if not _sha(expected.get("commit")):
        errors.append("publication requires the exact commit")
    if published.get("commit") != expected.get("commit"):
        errors.append("publication commit does not match the release cut")
    if published.get("tag") != "v" + str(version):
        errors.append("publication tag does not match the release version")
    for name in ("artifact", "installed"):
        if published.get(name) != expected.get(name) or not _sha(published.get(name), 64):
            errors.append(f"publication {name} does not match the release candidate")
    if not _receipt(published.get("receipt")):
        errors.append("publication requires a durable receipt")
    if not _receipt(published.get("decision")):
        errors.append("publication requires an authorised decision")
    return errors


def inspect_qualification(workspace, args):
    errors = _required(args, QUALIFICATION_ARGS)
    if errors:
        return errors
    identity = {name: getattr(args, name) for name in IDENTITY}
    if (not all(_sha(identity[name]) for name in ("source", "candidate", "tree"))
            or not all(_sha(identity[name], 64) for name in ("artifact", "installed"))
            or any(c.isspace() for c in identity["version"])):
        return ["qualification requires full commit/tree and package/install SHA-256 identities"]
    try:
        with TemporaryDirectory(prefix="otto-qualification-source-") as directory:
            live = _source_snapshot(workspace, identity["source"], Path(directory))
            records, index = _graph(live)
            release = _ref(records, "release", identity["release"])
            errors = _invariants(live, records, index, events_root=workspace.root)
            if _state(records[release]) not in READY:
                errors.append("qualification requires an active or running release")
            paths = [records[release].source.path]
            lanes = index.outgoing(release, "has-lane")
            if not lanes:
                errors.append("selected release has no governing lanes")
            for lane in lanes:
                paths.append(records[lane.target].source.path)
                for edge in index.outgoing(lane.target, "includes-project"):
                    path = Path(records[edge.target].source.path)
                    paths.extend((path, path.with_name("inputs.md"), path.with_name("tasks.md")))
            errors.extend(_same_selected(workspace, live, paths))
            policy = _qualification_policy(_read(live, records[release].source.path))
            if identity["gate"] not in policy:
                return errors + ["unknown selected qualification gate"]
            packet = _load_qualification_evidence(args.evidence_file)
            candidate = identity["candidate"]
            if _git(workspace.root, "rev-parse", "--verify", candidate + "^{commit}").decode().strip() != candidate:
                errors.append("selected candidate is not the exact commit")
            if _git(workspace.root, "rev-parse", "--verify", candidate + "^{tree}").decode().strip() != identity["tree"]:
                errors.append("candidate tree does not match the selected commit")
            errors.extend(_qualification_claims(policy[identity["gate"]], identity, packet))
            if packet.get("carry"):
                errors.append("carry-forward requires an explicit local qualification policy")
            return list(dict.fromkeys(errors))
    except (OSError, UnicodeError, ValueError, SyntaxError) as exc:
        return [str(exc)]


def _arguments(names):
    def declare(parser):
        for name in names:
            parser.add_argument("--" + name.replace("_", "-"))
    return declare


def register_transitions(workspace, *, composed=None):
    # The source graph is read from the advertised commit. Local selected
    # copies are checked for drift, never substituted as the planning source.
    # These preflights have no effects and authenticate no external approvals.
    return (
        Transition("delivery-ready", "Inspect a selected delivery task before dispatch",
                   arguments=_arguments(SELECTION + RUN_CONTEXT),
                   guards=(Guard("current-delivery",
                                 lambda w, a: inspect_current_delivery(w, a, composed=composed)[0]),)),
        Transition("delivery-completion", "Inspect selected lane completion prerequisites",
                   arguments=_arguments(SELECTION + ("completion_evidence",)),
                   guards=(Guard("delivery-completion",
                                 lambda w, a: _completion(w, a, composed=composed)),)),
        Transition("delivery-qualification", "Inspect exact candidate and release qualification evidence",
                   arguments=_arguments(QUALIFICATION_ARGS),
                   guards=(Guard("exact-qualification", inspect_qualification),)),
    )


def _register_engine_callables() -> None:
    """Hand this module's callables to the engine's declared seam.

    ``templates`` and ``checks`` build a workspace's check registry through
    ``workspace_registry`` / ``register_checks`` and the delivery-check
    predicates, and ``checks`` runs ``_project_done``.  §2 keeps the ``engine``
    stratum one-directional, so these arrive over the seam in
    :mod:`otto.core.engine_seams` instead of a ``templates → transitions`` /
    ``checks → transitions`` import.  The composition root reconciles it on
    first use; see ``otto.bootstrap.composition``.
    """
    from .core.engine_seams import register_transition_callables
    register_transition_callables(workspace_registry, _project_done,
                                  delivery_selected, inactive_checks, register_checks)


_register_engine_callables()
