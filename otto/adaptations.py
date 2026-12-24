"""``otto.adaptations`` — the pure snapshot, Facts, ownership and due core (PK-11a).

One pass is due exactly when a fact the trusted tree produces differs from the
fact recorded for it. This module is that comparison, and the lossless material
it compares: the reconstructible snapshot cache, the tracked provenance shard,
the lossless ownership (span) map, the per-format target adapters, the closed
per-pass state machine and the binding input-change detector.

The ``.otto/`` split (contract §4) is one namespace with exactly one
tracked-versus-gitignored line:

* ``.otto/provenance/<pack>/<semantic>.toml`` — **tracked**, authored: the
  lossless per-pass shard replay needs. A shard records the trusted prior state
  (revision + digest), the target revision, an independent approval reference,
  the fact values the pass bound to, and the inputs every binding relied on
  (contract §6). A missing shard is a *named integrity failure* — never an empty
  diff — and a **forged-but-rehashed** shard (its digest matches its bytes but
  its approval is absent) is refused: hashing proves bytes, never authorship.
* ``.otto/state/snapshots/`` — **gitignored**, runtime: a content-addressed,
  deterministically reconstructible cache. Nothing replay needs lives here.
* ``.otto/overrides/<pack>.toml`` — **tracked**, authored: version-stamped
  overrides (§5); a target that moved between the recorded and the selected
  version is a reviewable conflict, never a silent win for either side.
* ``bindings/<pack>/`` — **tracked**, authored: the workspace's answers (§9).

Ownership is one lossless map keyed by ``(pack, pass, branch, iteration,
occurrence)`` carrying before/after bytes, not whole-file hashes. Comment
markers are not the mutation format: each file format gets a target adapter with
an explicit grammar, and structured formats use a sidecar ownership record. The
closed per-pass state machine runs over ``selected``, ``applied``, ``declined``,
``superseded`` and ``retiring``, so a zero-edit result, a decline and a
self-triggering pass are all representable.

The module is *pure*: constructing a :class:`Workspace`, a :class:`SpanMap` or
an adapter makes zero LLM calls and zero network fetches, and reads no file. The
only functions that touch the filesystem are the explicit ``write_*`` /
``load_*`` / ``read_*`` helpers, and they touch only their own path.

Refusal sites (contract §14 — this module is the ``adaptations.py`` site):

* ``override-moved``      — an override's target moved between versions (§5)
* ``missing-shard``       — a shard is absent: named integrity failure (§4, §6)
* ``forged-shard``        — digest matches bytes, but the shard binds no
  independent approval, prior state or target revision (§6)
* ``shard-digest``        — a shard's bytes do not match its recorded digest
* ``binding-invalid``     — an answer fails its declared ``schema`` or ``proof``
  (§9)
* ``span-conflict``       — two passes edit one owned intent span differently
* ``duplicate-schedule``  — two obligations share one ``(id, role, due)`` identity
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Iterator, Mapping, Protocol, Sequence
import hashlib
import json
import re
import tomllib

from .outcomes import Refused

__all__ = [
    "SITE",
    "PROVENANCE_ROOT", "SNAPSHOT_ROOT", "OVERRIDE_ROOT", "BINDINGS_ROOT",
    "TRACKED_ROOTS", "GITIGNORED_ROOTS", "is_tracked", "is_gitignored",
    "AdaptationRefused",
    "STATES", "EVENTS", "TRANSITIONS", "advance",
    "TRIGGERS", "DUE_MATRIX", "due_matrix",
    "Input", "BindingInputs", "Workspace", "Pass", "Due",
    "changed_inputs", "evaluate",
    "Shard", "shard_path", "shard_digest", "render_shard", "parse_shard",
    "verify_shard", "write_shard", "load_shard",
    "snapshot_path", "write_snapshot", "read_snapshot",
    "Override", "parse_overrides", "split_against", "resolve_override",
    "resolve_overrides", "override_conflicts",
    "Span", "OwnershipKey", "OwnedSpan", "SpanMap",
    "TargetAdapter", "adapter_for", "FORMATS", "MarkdownAdapter", "TomlAdapter",
    "FACTS_START", "FACTS_END", "Facts", "render_facts", "parse_facts",
    "facts_digest", "verify_facts", "chunk_digest",
    "Answer", "load_schema", "validate", "validate_answer",
    "ScheduleIdentity", "schedule_identities", "check_schedules",
]

#: The one refusal site this module owns (contract §14).
SITE = "otto/adaptations.py"

# -- §4: the ``.otto/`` tracked-versus-gitignored split --------------------- #

PROVENANCE_ROOT = ".otto/provenance"
SNAPSHOT_ROOT = ".otto/state/snapshots"
OVERRIDE_ROOT = ".otto/overrides"
BINDINGS_ROOT = "bindings"

#: Authored, tracked paths — replay depends on them, so they are never
#: reconstructed.
TRACKED_ROOTS = (PROVENANCE_ROOT, OVERRIDE_ROOT, BINDINGS_ROOT)
#: The only gitignored runtime state: deterministically reconstructible.
GITIGNORED_ROOTS = (SNAPSHOT_ROOT,)


class AdaptationRefused(Refused):
    """A refused adaptation on the framework's one refusal channel.

    A ``Refused`` (and so a ``ValueError``) carrying a bare ``code`` from this
    module's vocabulary, the offending location in ``detail`` and the contract's
    refusal site.
    """

    site = SITE

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(code, detail, site=SITE)


def _posix(path: str | Path) -> str:
    text = Path(path).as_posix()
    return text[2:] if text.startswith("./") else text


def is_tracked(path: str | Path) -> bool:
    """Whether ``path`` is authored, tracked state (contract §4)."""
    text = _posix(path)
    return any(text == root or text.startswith(root + "/") for root in TRACKED_ROOTS)


def is_gitignored(path: str | Path) -> bool:
    """Whether ``path`` is the reconstructible, gitignored cache (contract §4)."""
    text = _posix(path)
    return any(text == root or text.startswith(root + "/") for root in GITIGNORED_ROOTS)


# -- canonical encoding ----------------------------------------------------- #

def _canonical(value: Any) -> bytes:
    """The one canonical encoding every digest here is taken over."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True).encode("utf-8")


def _digest(value: Any) -> str:
    return hashlib.sha256(_canonical(value)).hexdigest()


def digest_text(text: str) -> str:
    """The ``sha256`` of ``text`` as UTF-8 bytes."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# ========================================================================== #
# §6/§12 — the closed per-pass state machine
# ========================================================================== #

#: The closed pass states (plan: ``due`` is a closed per-pass state machine).
STATES = ("selected", "applied", "declined", "superseded", "retiring")
#: The closed event vocabulary that drives the machine.
EVENTS = ("apply", "decline", "reopen", "supersede", "retire", "release")

#: ``(state, event) -> next state``. ``applied --apply--> applied`` keeps a
#: zero-edit result representable; ``superseded`` is terminal but for
#: ``retire``; ``retiring`` releases to ``superseded`` when its spans unwind.
TRANSITIONS: Mapping[tuple[str, str], str] = {
    ("selected", "apply"): "applied",
    ("selected", "decline"): "declined",
    ("selected", "supersede"): "superseded",
    ("selected", "retire"): "retiring",
    ("applied", "apply"): "applied",
    ("applied", "reopen"): "selected",
    ("applied", "supersede"): "superseded",
    ("applied", "retire"): "retiring",
    ("declined", "reopen"): "selected",
    ("declined", "supersede"): "superseded",
    ("declined", "retire"): "retiring",
    ("superseded", "retire"): "retiring",
    ("retiring", "reopen"): "selected",
    ("retiring", "release"): "superseded",
}


def advance(state: str, event: str) -> str:
    """The next state after ``event``, or a refusal on an illegal transition.

    The machine is closed: every ``(state, event)`` pair not in
    :data:`TRANSITIONS` is refused rather than silently ignored.
    """
    if state not in STATES:
        raise AdaptationRefused("pass-state", f"unknown pass state {state!r}")
    if event not in EVENTS:
        raise AdaptationRefused("pass-event", f"unknown pass event {event!r}")
    try:
        return TRANSITIONS[(state, event)]
    except KeyError:
        raise AdaptationRefused(
            "illegal-transition", f"{state} --{event}--> refused (closed machine)") from None


# ========================================================================== #
# §6/§9 — the due matrix and binding input-change detection
# ========================================================================== #

#: The closed trigger vocabulary: the rows of the one due matrix.
TRIGGERS = ("select", "update", "base", "fact", "binding", "remove", "drift",
            "missing-history")

#: One row per trigger: what makes a pass due. A pass is due exactly when at
#: least one row fires, and is ordered deterministically by this tuple.
DUE_MATRIX: Mapping[str, str] = {
    "select": "the pack is newly selected and the pass has never run",
    "update": "a stacked pack's pinned revision moved",
    "base": "the base pack / Otto release revision moved",
    "fact": "a workspace fact value the pass bound to changed",
    "binding": "a declared binding is new, or its declaration changed",
    "remove": "the pack is no longer selected: retire its passes",
    "drift": "an owned target drifted from the recorded bytes",
    "missing-history": "no provenance shard exists: named integrity failure",
}


def due_matrix() -> Mapping[str, str]:
    """The one due matrix, keyed by trigger class."""
    return dict(DUE_MATRIX)


@dataclass(frozen=True, order=True)
class Input:
    """One input a pass relied on, and its digest when the pass was accepted.

    The name carries the class, so one change-detector serves every trigger:
    ``base:<pack>``, ``pack:<pack>``, ``fact:<name>``, ``binding:<id>`` and
    ``target:<path>`` (contract §6, "the inputs each binding relied on").
    """

    name: str
    digest: str


@dataclass(frozen=True)
class BindingInputs:
    """The inputs one binding relied on (§9): a binding re-opens on change alone."""

    binding: str
    inputs: tuple[Input, ...] = ()


@dataclass(frozen=True)
class Workspace:
    """The trusted current state a pass is evaluated against.

    ``revisions`` maps a pack id to its pinned revision, ``base`` names the one
    base pack (so its revision records as ``base:<id>`` rather than
    ``pack:<id>``), ``facts`` maps a fact name to its value digest, ``targets``
    maps an owned target path to its content digest, ``declarations`` maps a
    declared binding id to its declaration digest, and ``selected`` is the set
    of currently-selected pack ids.
    """

    base: str = ""
    revisions: Mapping[str, str] = field(default_factory=dict)
    facts: Mapping[str, str] = field(default_factory=dict)
    targets: Mapping[str, str] = field(default_factory=dict)
    declarations: Mapping[str, str] = field(default_factory=dict)
    selected: frozenset[str] = frozenset()

    def current(self) -> dict[str, str]:
        """The trusted tree's current ``name -> digest`` map (order-independent)."""
        out: dict[str, str] = {}
        for pack_id, revision in self.revisions.items():
            out[f"{'base' if pack_id == self.base else 'pack'}:{pack_id}"] = revision
        for name, value in self.facts.items():
            out[f"fact:{name}"] = value
        for path, content in self.targets.items():
            out[f"target:{path}"] = content
        for binding_id, declaration in self.declarations.items():
            out[f"binding:{binding_id}"] = declaration
        return out


@dataclass(frozen=True)
class Pass:
    """One recorded pass: its identity, its state and the inputs it relied on."""

    pack: str
    semantic: str
    state: str = "selected"
    inputs: tuple[Input, ...] = ()


@dataclass(frozen=True)
class Due:
    """The due decision for one pass: its triggers, ordered by :data:`TRIGGERS`."""

    pack: str
    semantic: str
    due: bool
    state: str
    triggers: tuple[str, ...] = ()
    changed: tuple[str, ...] = ()


_TRIGGER_BY_PREFIX = {"base": "base", "pack": "update", "fact": "fact",
                      "binding": "binding", "target": "drift"}


def _trigger_for(name: str) -> str:
    """The trigger class one recorded input name belongs to."""
    return _TRIGGER_BY_PREFIX.get(name.partition(":")[0], "drift")


def changed_inputs(recorded: Iterable[Input], current: Mapping[str, str]) -> tuple[str, ...]:
    """The names of the recorded inputs whose digest differs from ``current``.

    An input absent from ``current`` counts as changed: a vanished fact or pack
    must re-open the pass, never silently pass. Unchanged inputs make no work.
    """
    return tuple(sorted(i.name for i in recorded if current.get(i.name) != i.digest))


def evaluate(pass_: Pass, workspace: Workspace, *, history: bool = True) -> Due:
    """The one due matrix over ``select, update, base, fact, binding, remove,
    drift, missing history``.

    A pass re-opens only when a recorded input changed (or a declared binding is
    new); unchanged inputs mean no work. ``history=False`` means no shard exists
    — a named integrity failure, not an empty diff.
    """
    changed = changed_inputs(pass_.inputs, workspace.current())
    triggers: list[str] = []
    if not history:
        triggers.append("missing-history")
    located = pass_.pack in workspace.selected
    if not located:
        triggers.append("remove")
    elif pass_.state == "selected" and not pass_.inputs:
        triggers.append("select")
    triggers.extend(_trigger_for(name) for name in changed)
    recorded = {i.name[len("binding:"):] for i in pass_.inputs
                if i.name.startswith("binding:")}
    if set(workspace.declarations) - recorded:
        triggers.append("binding")
    ordered = tuple(t for t in TRIGGERS if t in triggers)
    state = "retiring" if "remove" in ordered else ("selected" if ordered else pass_.state)
    return Due(pass_.pack, pass_.semantic, bool(ordered), state, ordered, changed)


def reopened_bindings(recorded: Iterable[BindingInputs],
                      workspace: Workspace) -> tuple[str, ...]:
    """The bindings that must re-open: exactly those whose recorded inputs changed.

    A stack upgrade re-opens only the affected bindings, because only the
    inputs that actually moved change a recorded digest.
    """
    current = workspace.current()
    return tuple(sorted(b.binding for b in recorded
                        if changed_inputs(b.inputs, current)))


# ========================================================================== #
# §6 — the tracked lossless provenance shard
# ========================================================================== #

def shard_path(root: str | Path, pack: str, semantic: str) -> Path:
    """The one tracked shard path: ``.otto/provenance/<pack>/<semantic>.toml``."""
    return Path(root) / PROVENANCE_ROOT / pack / f"{semantic}.toml"


def _q(text: str) -> str:
    """One TOML basic string. JSON escaping is a valid TOML basic-string subset."""
    return json.dumps(str(text), ensure_ascii=True)


@dataclass(frozen=True)
class Shard:
    """One tracked, lossless provenance shard (contract §6).

    It records the trusted prior state (``prior_revision`` + ``prior_digest``),
    the ``target_revision``, an independent ``approval`` reference, the ``facts``
    the pass bound to, the ``bindings`` inputs it relied on and the owned
    ``spans``; ``digest`` is the shard's own canonical digest (excluded from
    equality so a re-render is byte-identical).
    """

    pack: str
    semantic: str
    state: str = "selected"
    prior_revision: str = ""
    prior_digest: str = ""
    target_revision: str = ""
    approval: str = ""
    facts: tuple[Input, ...] = ()
    bindings: tuple[BindingInputs, ...] = ()
    spans: tuple["OwnedSpan", ...] = ()
    triggers: tuple[str, ...] = ()
    digest: str = field(default="", compare=False)


def _shard_body(shard: Shard) -> dict[str, Any]:
    """The canonical body a shard's digest is taken over (the digest itself aside)."""
    return {
        "pack": shard.pack,
        "semantic": shard.semantic,
        "state": shard.state,
        "prior_revision": shard.prior_revision,
        "prior_digest": shard.prior_digest,
        "target_revision": shard.target_revision,
        "approval": shard.approval,
        "triggers": list(shard.triggers),
        "facts": [{"name": i.name, "digest": i.digest} for i in shard.facts],
        "inputs": [{"binding": b.binding, "name": i.name, "digest": i.digest}
                   for b in shard.bindings for i in b.inputs],
        "spans": [_span_row(s) for s in shard.spans],
    }


def shard_digest(shard: Shard) -> str:
    """The shard's canonical digest over its body (the digest line excluded)."""
    return _digest(_shard_body(shard))


def _inline(rows: Sequence[str]) -> str:
    return "[" + ", ".join(rows) + "]"


def _span_row(owned: "OwnedSpan") -> dict[str, Any]:
    return {"key": str(owned.key), "target": owned.target, "start": owned.start,
            "end": owned.end, "before": owned.before, "after": owned.after,
            "format": owned.format}


def render_shard(shard: Shard) -> str:
    """Render one shard as deterministic TOML, with its ``digest`` line."""
    facts = _inline([_inline_row(f"name = {_q(i.name)}", f"digest = {_q(i.digest)}")
                     for i in shard.facts])
    inputs = _inline([_inline_row(f"binding = {_q(b.binding)}", f"name = {_q(i.name)}",
                                  f"digest = {_q(i.digest)}")
                      for b in shard.bindings for i in b.inputs])
    spans = _inline([_row(_span_row(s)) for s in shard.spans])
    rows = [
        f"pack = {_q(shard.pack)}",
        f"semantic = {_q(shard.semantic)}",
        f"state = {_q(shard.state)}",
        f"prior_revision = {_q(shard.prior_revision)}",
        f"prior_digest = {_q(shard.prior_digest)}",
        f"target_revision = {_q(shard.target_revision)}",
        f"approval = {_q(shard.approval)}",
        f"digest = {_q(shard_digest(shard))}",
        f"triggers = {_inline([_q(t) for t in shard.triggers])}",
        f"facts = {facts}",
        f"inputs = {inputs}",
        f"spans = {spans}",
        "",
    ]
    return "\n".join(rows)


def _inline_row(*cells: str) -> str:
    return "{ " + ", ".join(cells) + " }"


def _row(row: Mapping[str, Any]) -> str:
    return _inline_row(*[f"{k} = {_value(v)}" for k, v in sorted(row.items())])


def _value(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    return _q(str(value))


def parse_shard(text: str) -> Shard:
    """Parse a shard's TOML back into a :class:`Shard` (byte-lossless round-trip)."""
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise AdaptationRefused("shard-digest", f"invalid shard TOML: {exc}") from exc
    grouped: dict[str, list[Input]] = {}
    for row in data.get("inputs", []):
        grouped.setdefault(str(row["binding"]), []).append(
            Input(str(row["name"]), str(row["digest"])))
    spans = tuple(OwnedSpan(OwnershipKey.parse(str(row["key"])), str(row["target"]),
                            int(row["start"]), int(row["end"]), str(row.get("before", "")),
                            str(row.get("after", "")), str(row.get("format", "")))
                  for row in data.get("spans", []))
    return Shard(
        pack=str(data.get("pack", "")),
        semantic=str(data.get("semantic", "")),
        state=str(data.get("state", "selected")),
        prior_revision=str(data.get("prior_revision", "")),
        prior_digest=str(data.get("prior_digest", "")),
        target_revision=str(data.get("target_revision", "")),
        approval=str(data.get("approval", "")),
        facts=tuple(Input(str(r["name"]), str(r["digest"])) for r in data.get("facts", [])),
        bindings=tuple(BindingInputs(b, tuple(v)) for b, v in grouped.items()),
        spans=spans,
        triggers=tuple(str(t) for t in data.get("triggers", [])),
        digest=str(data.get("digest", "")),
    )


def verify_shard(shard: Shard) -> Shard:
    """Prove a shard's bytes match its digest and that it binds trusted state.

    A shard whose bytes do not match its recorded digest is ``shard-digest``. A
    shard whose digest matches its bytes but which binds no independent approval,
    no trusted prior state or no target revision is ``forged-shard``: hashing
    proves bytes, never authorship (contract §6).
    """
    if shard.digest and shard.digest != shard_digest(shard):
        raise AdaptationRefused(
            "shard-digest",
            f"{shard.pack}/{shard.semantic}: bytes do not match the recorded digest")
    if not shard.approval or not shard.prior_revision or not shard.prior_digest \
            or not shard.target_revision:
        raise AdaptationRefused(
            "forged-shard",
            f"{shard.pack}/{shard.semantic}: digest matches bytes but the shard "
            "binds no trusted prior state, target revision and independent approval")
    return shard


def write_shard(root: str | Path, shard: Shard) -> Path:
    """Write one tracked shard, returning its path. The only shard writer."""
    path = shard_path(root, shard.pack, shard.semantic)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_shard(shard), encoding="utf-8")
    return path


def load_shard(root: str | Path, pack: str, semantic: str) -> Shard:
    """Read and verify one shard; an absent shard is a named integrity failure.

    A missing shard is refused as ``missing-shard`` — never returned as an empty
    diff, so a pass can never be silently re-run as if its history were clean.
    """
    path = shard_path(root, pack, semantic)
    if not path.is_file():
        raise AdaptationRefused(
            "missing-shard",
            f"no provenance shard at {_posix(path.relative_to(root))}: "
            "missing history is an integrity failure, not an empty diff")
    return verify_shard(parse_shard(path.read_text(encoding="utf-8")))


# ========================================================================== #
# §4 — the reconstructible, content-addressed snapshot cache
# ========================================================================== #

def snapshot_path(root: str | Path, digest: str) -> Path:
    """The content-addressed cache path for ``digest``: ``<aa>/<digest>.json``."""
    return Path(root) / SNAPSHOT_ROOT / digest[:2] / f"{digest}.json"


def write_snapshot(root: str | Path, payload: Any) -> str:
    """Cache ``payload`` by content address; return its digest.

    The cache is *reconstructible*: the address is the digest of the canonical
    bytes, so re-writing the same payload writes the same path and nothing
    replay depends on lives here (contract §4).
    """
    data = _canonical(payload)
    digest = hashlib.sha256(data).hexdigest()
    path = snapshot_path(root, digest)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return digest


def read_snapshot(root: str | Path, digest: str) -> Any:
    """Read one cached snapshot back, byte-identically."""
    return json.loads(snapshot_path(root, digest).read_bytes())


# ========================================================================== #
# §5 — version-stamped overrides
# ========================================================================== #

@dataclass(frozen=True)
class Override:
    """One version-stamped override: ``target``, the version ``against`` it, and ``set``."""

    target: str
    against: str
    set: Mapping[str, Any] = field(default_factory=dict)


def split_against(against: str) -> tuple[str, str]:
    """Split ``"pack@1.4.0"`` into ``("pack", "1.4.0")``."""
    pack, sep, version = str(against).partition("@")
    if not sep or not pack or not version:
        raise AdaptationRefused(
            "override-moved", f"against must be 'pack@version', got {against!r}")
    return pack, version


def parse_overrides(text: str) -> tuple[Override, ...]:
    """Parse ``.otto/overrides/<pack>.toml`` into its ordered overrides (§5)."""
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise AdaptationRefused("override-moved", f"invalid override TOML: {exc}") from exc
    entries = data.get("override", [])
    if not isinstance(entries, list):
        raise AdaptationRefused("override-moved", "[[override]] must be an array of tables")
    overrides = []
    for index, entry in enumerate(entries):
        if not isinstance(entry, dict) or "target" not in entry or "against" not in entry:
            raise AdaptationRefused(
                "override-moved", f"[[override]] entry {index} needs target and against")
        overrides.append(Override(str(entry["target"]), str(entry["against"]),
                                  dict(entry.get("set", {}))))
    return tuple(sorted(overrides, key=lambda o: o.target))


def resolve_override(override: Override, *, version: str,
                     moved: frozenset[str]) -> Override:
    """Return the override to apply, or refuse a moved target (§5).

    The override is authored ``against`` one version; if the target *moved*
    between that version and the selected ``version``, it is a reviewable
    conflict — refused, never a silent win. A version change that left the
    target untouched applies cleanly.
    """
    _pack, against_version = split_against(override.against)
    if against_version != version and override.target in moved:
        raise AdaptationRefused(
            "override-moved",
            f"override target {override.target!r} moved between "
            f"{override.against} and {version}")
    return override


def resolve_overrides(overrides: Iterable[Override], *, version: str,
                      moved: frozenset[str]) -> tuple[Override, ...]:
    """Resolve a pack's overrides, refusing the first moved target."""
    return tuple(resolve_override(o, version=version, moved=moved) for o in overrides)


def override_conflicts(overrides: Iterable[Override], *, version: str,
                       moved: frozenset[str]) -> tuple[Override, ...]:
    """The overrides that moved — surfaced for review, never applied."""
    found = []
    for override in overrides:
        try:
            resolve_override(override, version=version, moved=moved)
        except AdaptationRefused:
            found.append(override)
    return tuple(found)


# ========================================================================== #
# §12 — the lossless ownership (span) map and per-format target adapters
# ========================================================================== #

#: The closed adapter registry: every target format has exactly one adapter.
FORMATS = ("markdown", "toml", "text")


@dataclass(frozen=True, order=True)
class Span:
    """One region of a target file produced by an adapter, with its current bytes."""

    key: str
    start: int
    end: int
    body: str = ""


@dataclass(frozen=True, order=True)
class OwnershipKey:
    """The one ownership key: ``(pack, pass, branch, iteration, occurrence)``."""

    pack: str
    semantic: str
    branch: str
    iteration: str
    occurrence: str

    def __str__(self) -> str:
        return "/".join((self.pack, self.semantic, self.branch, self.iteration,
                         self.occurrence))

    @classmethod
    def parse(cls, text: str) -> "OwnershipKey":
        parts = str(text).split("/")
        if len(parts) != 5 or not all(parts):
            raise AdaptationRefused(
                "span-conflict", f"ownership key must be 5 non-empty parts: {text!r}")
        return cls(*parts)


@dataclass(frozen=True)
class OwnedSpan:
    """One owned intent span, with before/after bytes for a lossless replay (§12)."""

    key: OwnershipKey
    target: str
    start: int
    end: int
    before: str = ""
    after: str = ""
    format: str = ""

    def overlaps(self, other: "OwnedSpan") -> bool:
        """Whether two spans own an intersecting region of the same target."""
        return (self.target == other.target
                and self.start < other.end and other.start < self.end)


class SpanMap:
    """The lossless ownership map keyed by :class:`OwnershipKey` (contract §12).

    Two passes editing one owned span either reconcile (identical ``after``
    bytes) or refuse explicitly (``span-conflict``) — never a silent overwrite.
    """

    def __init__(self, spans: Iterable[OwnedSpan] = ()) -> None:
        self._spans: dict[OwnershipKey, OwnedSpan] = {}
        for owned in spans:
            self.add(owned)

    def add(self, owned: OwnedSpan) -> OwnedSpan:
        """Own one span, reconciling identical edits and refusing a real conflict."""
        existing = self._spans.get(owned.key)
        if existing is not None and existing != owned:
            raise AdaptationRefused(
                "span-conflict", f"{owned.key} is already owned with different bytes")
        for key, other in self._spans.items():
            if key == owned.key or not other.overlaps(owned):
                continue
            if other.after == owned.after:
                continue  # reconcile: two passes made the identical edit
            raise AdaptationRefused(
                "span-conflict",
                f"two passes edit one owned span in {owned.target}: "
                f"{key} and {owned.key}")
        self._spans[owned.key] = owned
        return owned

    def get(self, key: OwnershipKey) -> OwnedSpan | None:
        return self._spans.get(key)

    def spans(self) -> tuple[OwnedSpan, ...]:
        return tuple(self._spans[k] for k in sorted(self._spans))

    def __len__(self) -> int:
        return len(self._spans)

    def __iter__(self) -> Iterator[OwnedSpan]:
        return iter(self.spans())

    def __eq__(self, other: object) -> bool:
        return isinstance(other, SpanMap) and self.spans() == other.spans()


class TargetAdapter(Protocol):
    """A per-format target adapter: locate owned spans and rewrite one losslessly."""

    format: str

    def spans(self, text: str) -> tuple[Span, ...]:
        """Every owned span the text carries, by this format's explicit grammar."""

    def replace(self, text: str, span: Span, body: str) -> str:
        """The text with ``span``'s bytes replaced by ``body`` (lossless)."""


def _splice(text: str, span: Span, body: str) -> str:
    if span.start < 0 or span.end < span.start or span.end > len(text):
        raise AdaptationRefused(
            "span-conflict", f"span {span.key} [{span.start}:{span.end}] is out of range")
    return text[:span.start] + body + text[span.end:]


# -- markdown: a directive-comment grammar ---------------------------------- #

_MD_OPEN = re.compile(r"<!--\s*otto:span\s+(\S+)\s*-->\n?")
_MD_CLOSE = re.compile(r"<!--\s*otto:end\s+(\S+)\s*-->\n?")


class MarkdownAdapter:
    """The markdown adapter: an explicit ``<!-- otto:span id -->`` grammar.

    Comment markers are the *grammar*, not the mutation mechanism: the adapter
    locates the owned body between each directive pair and rewrites exactly those
    bytes, so any bytes outside an owned span round-trip unchanged.
    """

    format = "markdown"

    def spans(self, text: str) -> tuple[Span, ...]:
        opens = list(_MD_OPEN.finditer(text))
        found = []
        for match in opens:
            key = match.group(1)
            close = next((c for c in _MD_CLOSE.finditer(text, match.end())
                          if c.group(1) == key), None)
            if close is None:
                raise AdaptationRefused(
                    "span-conflict", f"unclosed markdown span {key!r}")
            found.append(Span(key, match.end(), close.start(), text[match.end():close.start()]))
        return tuple(sorted(found))

    def replace(self, text: str, span: Span, body: str) -> str:
        return _splice(text, span, body)


# -- toml: a sidecar ownership record + a dotted-key grammar ---------------- #

class TomlAdapter:
    """The toml adapter: a sidecar ownership record mapping key -> dotted path.

    Structured formats do not carry inline mutation markers; the sidecar names
    the owned region (a table header ``[a.b.c]`` or a top-level ``k = ...``) and
    the adapter locates it by a small, explicit line grammar.
    """

    format = "toml"

    def __init__(self, paths: Mapping[str, str] | None = None) -> None:
        self._paths = dict(paths or {})

    def spans(self, text: str) -> tuple[Span, ...]:
        found = []
        for key, path in sorted(self._paths.items()):
            located = _locate_toml(text, path)
            if located is None:
                continue
            start, end = located
            found.append(Span(key, start, end, text[start:end]))
        return tuple(sorted(found))

    def replace(self, text: str, span: Span, body: str) -> str:
        return _splice(text, span, body)


def _line_offsets(text: str) -> list[tuple[int, int, str]]:
    rows, offset = [], 0
    for line in text.splitlines(keepends=True):
        rows.append((offset, offset + len(line), line))
        offset += len(line)
    if offset < len(text):
        rows.append((offset, len(text), text[offset:]))
    return rows


def _locate_toml(text: str, path: str) -> tuple[int, int] | None:
    """The byte range of one dotted TOML path: a table header or a bare key."""
    rows = _line_offsets(text)
    bare = path.lstrip("[]")
    for index, (start, _end, line) in enumerate(rows):
        stripped = line.strip()
        if stripped in (f"[{bare}]", f"[[{bare}]]"):
            for next_start, next_end, next_line in rows[index + 1:]:
                if next_line.lstrip().startswith("["):
                    return start, next_start
            return start, len(text)
    pattern = re.compile(rf"^{re.escape(bare)}\s*=")
    for start, _end, line in rows:
        if pattern.match(line):
            return start, start + len(line)
    return None


class _TextAdapter:
    """The plain-text adapter: the whole file is one owned span."""

    format = "text"

    def spans(self, text: str) -> tuple[Span, ...]:
        return (Span("text", 0, len(text), text),)

    def replace(self, text: str, span: Span, body: str) -> str:
        return _splice(text, span, body)


def adapter_for(fmt: str, **kwargs: Any) -> TargetAdapter:
    """The one adapter for a format; an unknown format is refused by name."""
    if fmt == "markdown":
        return MarkdownAdapter()
    if fmt == "toml":
        return TomlAdapter(**kwargs)
    if fmt == "text":
        return _TextAdapter()
    raise AdaptationRefused("adapter", f"no target adapter for format {fmt!r}")

# ========================================================================== #
# §12 — Facts v1: the byte-checked generated block
# ========================================================================== #

FACTS_START = "<!-- otto-facts:start -->"
FACTS_END = "<!-- otto-facts:end -->"
_FACTS_VERSION = 1


@dataclass(frozen=True)
class Facts:
    """Facts v1: the upstream diff, every changed target and every stale target."""

    upstream: str
    changed: tuple[str, ...] = ()
    stale: tuple[str, ...] = ()
    chunk: str = ""


def chunk_digest(entries: Iterable[tuple[str, str]]) -> str:
    """The digest of a change chunk: sorted ``(target, digest)`` pairs (§12)."""
    return _digest(sorted(entries))


def _facts_lines(facts: Facts) -> list[str]:
    return [
        f"facts = {_FACTS_VERSION}",
        f"upstream = {_q(facts.upstream)}",
        f"chunk = {_q(facts.chunk)}",
        f"changed = {_inline([_q(t) for t in facts.changed])}",
        f"stale = {_inline([_q(t) for t in facts.stale])}",
    ]


def render_facts(facts: Facts) -> str:
    """Render the byte-checked ``<!-- otto-facts:start -->`` block (Facts v1)."""
    body = "\n".join(_facts_lines(facts))
    return f"{FACTS_START}\n{body}\n{FACTS_END}\n"


def facts_digest(block: str) -> str:
    """The digest the independent ``review`` route signs (contract §12)."""
    return digest_text(block)


def parse_facts(text: str) -> Facts:
    """Parse the Facts block out of ``text``, refusing an edited block by name."""
    start = text.find(FACTS_START)
    end = text.find(FACTS_END, start + 1)
    if start < 0 or end < 0:
        raise AdaptationRefused("forged-facts", "no complete otto-facts block")
    body: dict[str, Any] = {}
    for line in text[start + len(FACTS_START):end].splitlines():
        key, sep, value = line.partition("=")
        if sep:
            body[key.strip()] = value.strip()
    return Facts(
        upstream=json.loads(body.get("upstream", '""')),
        changed=tuple(json.loads(body.get("changed", "[]"))),
        stale=tuple(json.loads(body.get("stale", "[]"))),
        chunk=json.loads(body.get("chunk", '""')),
    )


def verify_facts(text: str, *, expected: str | None = None,
                 chunk: str | None = None) -> Facts:
    """Prove a Facts block: its bytes match ``expected`` and its chunk is honest.

    An edited block whose bytes no longer hash to the signed ``expected`` digest,
    or a block whose recorded chunk digest contradicts the real ``chunk``, is
    refused (contract §12: a false fact branch fails).
    """
    facts = parse_facts(text)
    if expected is not None and facts_digest(text) != expected:
        raise AdaptationRefused("forged-facts", "the otto-facts bytes changed")
    if chunk is not None and facts.chunk != chunk:
        raise AdaptationRefused(
            "forged-facts", "the facts block asserts a chunk the record contradicts")
    return facts


# ========================================================================== #
# §9 — bindings: schema/proof validation and input-change detection
# ========================================================================== #

@dataclass(frozen=True)
class Answer:
    """The workspace's answer to one binding question (contract §9)."""

    binding: str
    value: Any
    proof: str = ""


def load_schema(text: str) -> Mapping[str, Any]:
    """Parse a declared ``schemas/*.json`` answer schema (a JSON-Schema subset)."""
    try:
        schema = json.loads(text)
    except json.JSONDecodeError as exc:
        raise AdaptationRefused("binding-invalid", f"invalid answer schema: {exc}") from exc
    if not isinstance(schema, dict):
        raise AdaptationRefused("binding-invalid", "answer schema must be a JSON object")
    return schema


_TYPES = {"object": dict, "array": list, "string": str, "boolean": bool,
          "number": (int, float), "integer": int, "null": type(None)}


def validate(value: Any, schema: Mapping[str, Any], path: str = "") -> tuple[str, ...]:
    """Validate ``value`` against the declared JSON-Schema subset; empty is a pass.

    The subset is closed and dependency-free: ``type``, ``required``,
    ``properties``, ``items``, ``enum``, ``minimum`` and ``pattern``.
    """
    errors: list[str] = []
    where = path or "answer"
    expected = schema.get("type")
    if expected is not None:
        kinds = expected if isinstance(expected, list) else [expected]
        python = tuple(_TYPES[k] for k in kinds if k in _TYPES)
        if python and not isinstance(value, python):
            return (f"{where}: expected {expected}, got {type(value).__name__}",)
    if "enum" in schema and value not in schema["enum"]:
        errors.append(f"{where}: {value!r} not in {schema['enum']!r}")
    if isinstance(value, dict):
        for key in schema.get("required", []):
            if key not in value:
                errors.append(f"{where}: missing required key {key!r}")
        for key, sub in schema.get("properties", {}).items():
            if key in value:
                errors.extend(validate(value[key], sub, f"{where}.{key}"))
    if isinstance(value, list) and "items" in schema:
        for index, item in enumerate(value):
            errors.extend(validate(item, schema["items"], f"{where}[{index}]"))
    if isinstance(value, (int, float)) and "minimum" in schema and value < schema["minimum"]:
        errors.append(f"{where}: {value} below minimum {schema['minimum']}")
    if isinstance(value, str) and "pattern" in schema and not re.search(schema["pattern"], value):
        errors.append(f"{where}: {value!r} does not match {schema['pattern']!r}")
    return tuple(errors)


def validate_answer(decl: Any, answer: Answer, *,
                    schema: Mapping[str, Any] | None = None) -> Answer:
    """Prove an answer against its binding's declared ``schema`` and ``proof`` (§9).

    ``decl`` is a pack ``[[bindings]]`` declaration (``.id``, ``.schema``,
    ``.proof``). An answer that fails either is refused; the caller preserves the
    prior answer, which this function never touches.
    """
    if answer.binding != getattr(decl, "id", answer.binding):
        raise AdaptationRefused(
            "binding-invalid",
            f"answer {answer.binding!r} does not answer binding {decl.id!r}")
    proof = getattr(decl, "proof", "")
    if proof and answer.proof != proof:
        raise AdaptationRefused(
            "binding-invalid",
            f"{answer.binding}: answer proof {answer.proof!r} is not the declared "
            f"proof {proof!r}")
    if schema is not None:
        errors = validate(answer.value, schema)
        if errors:
            raise AdaptationRefused(
                "binding-invalid", f"{answer.binding}: " + "; ".join(errors))
    return answer


# ========================================================================== #
# §10/§15 — schedule identity
# ========================================================================== #

@dataclass(frozen=True, order=True)
class ScheduleIdentity:
    """One obligation's schedule identity: ``(id, role, due)`` (contract §15)."""

    id: str
    role: str
    due: str


def schedule_identities(obligations: Iterable[Any]) -> tuple[ScheduleIdentity, ...]:
    """The ordered schedule identities of a pack's declared obligations."""
    found = []
    for obligation in obligations:
        if not isinstance(obligation, Mapping):
            obligation = vars(obligation)
        missing = [k for k in ("id", "role", "due") if k not in obligation]
        if missing:
            raise AdaptationRefused(
                "duplicate-schedule",
                f"obligation is missing {', '.join(missing)}")
        found.append(ScheduleIdentity(str(obligation["id"]), str(obligation["role"]),
                                      str(obligation["due"])))
    return tuple(sorted(found))


def check_schedules(obligations: Iterable[Any]) -> tuple[ScheduleIdentity, ...]:
    """Prove a pack's obligations carry no duplicate schedule identity (§15)."""
    identities = schedule_identities(obligations)
    seen: set[ScheduleIdentity] = set()
    for identity in identities:
        if identity in seen:
            raise AdaptationRefused(
                "duplicate-schedule",
                f"two obligations share the (id, role, due) identity "
                f"({identity.id}, {identity.role}, {identity.due})")
        seen.add(identity)
    return identities
