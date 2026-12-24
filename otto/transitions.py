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
from argparse import ArgumentParser, Namespace
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Callable, Literal

from . import checks
from .config import Workspace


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
    """Resolved CLI arguments as sorted, stringified key/value pairs."""
    values = vars(args) if hasattr(args, "__dict__") else {}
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
    # (``application.apply``): it resolves the journal, fences every affected
    # key, checks the authority and revision, and applies each effect once, in
    # declared order. The runner only records the receipt items an apply
    # returned, so the refusal and partial-failure semantics are unchanged.
    from . import application as _application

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
    authority = _application.workspace_authority(workspace, change_set)
    journal = _application.workspace_journal(workspace)
    result = _application.apply(change_set, authority, journal.revision(authority.key),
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
