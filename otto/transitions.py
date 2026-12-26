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
"""
import hashlib
import json
import sqlite3
from argparse import ArgumentParser, Namespace
from collections.abc import Mapping
from contextlib import closing, contextmanager
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Callable, Iterable, Literal, Union

from . import checks
from .config import Workspace
from .outcomes import Refused


def _line(value, label):
    if (not isinstance(value, str) or not value.strip()
            or any(c in value for c in "\r\n")):
        raise ValueError(f"{label} must be one nonempty line")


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
            # Import at selection time: cli imports transitions for dispatch.
            from .cli import _workspace_registry

            registry = _workspace_registry(workspace, include_prerequisite_errors=True,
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


@dataclass(frozen=True)
class Effect:
    """A bound action: read-only state probe, then an idempotent application.

    The name describes the pending edit/post in dry-run. A successful apply
    returns the actual changed item or posted URL; None means no change.

    ``target``, ``payload`` and ``verify`` bind the action to the commit
    authority so a plan is not identified by its label alone. ``target`` is the
    canonical ``(workspace, resource, span, schema)`` slot the effect commits;
    ``payload`` is the exact content identity it will write or post; and
    ``verify`` re-reads the target at mutation and returns a reason if it
    changed out of band since planning. They are keyword-only so a bound
    :class:`otto.transitions.Effect` stays construction-compatible with the
    effect runner and the ``SendEffect`` subclass.
    """
    name: str
    kind: Literal["change", "post"]
    needed: Callable[[], bool]
    apply: Callable[[], str | None]
    target: tuple[str, str, str, str] | None = field(default=None, kw_only=True)
    payload: str | None = field(default=None, kw_only=True)
    verify: Callable[[], str | None] | None = field(default=None, kw_only=True)

    def __post_init__(self):
        _line(self.name, "effect name")
        if self.kind not in ("change", "post"):
            raise ValueError("effect kind must be change or post")
        if not callable(self.needed) or not callable(self.apply):
            raise ValueError("effect probe and application must be callable")
        if self.target is not None:
            if (not isinstance(self.target, tuple) or len(self.target) != 4
                    or not all(isinstance(part, str) for part in self.target)):
                raise ValueError("effect target must be a (workspace, resource, span, schema) tuple")
        if self.payload is not None and not isinstance(self.payload, str):
            raise ValueError("effect payload must be a string identity or None")
        if self.verify is not None and not callable(self.verify):
            raise ValueError("effect verify must be callable or None")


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
    from . import delivery_guards
    if not delivery_guards.delivery_selected(workspace):
        return (), ()
    from .declarations import discover_declarations
    from .templates import PACKAGE_ROOT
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
        from .declarations import declaration_stems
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
    from . import delivery_guards
    if not delivery_guards.delivery_selected(workspace):
        return entries
    common = delivery_guards.register_transitions(workspace, composed=composed)
    common_names = {entry.name for entry in common}
    local_names = {entry.name for entry in entries}
    entries = tuple(replace(entry, description=f"{entry.description} [adapter: {workspace.config.adapters.module}]")
                    if entry.name in common_names else entry for entry in entries)
    entries += tuple(replace(entry, description=f"{entry.description} [package: otto.delivery_guards]")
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
        from .declarations import resolve_declared
        resolved = resolve_declared(workspace, name)
        if resolved is not None:
            declaration, error = resolved
            if error is not None:
                raise ValueError(
                    f"transition {name!r}: declared command cannot be invoked: {error}")
            from .declarations import invoke_declared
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
            from .declarations import invoke_declared, packaged_rule_fallback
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
