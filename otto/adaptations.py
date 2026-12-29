"""``otto.adaptations`` — the pure snapshot, Facts, ownership and due core (PK-11a).

One pass is due exactly when a fact the trusted tree produces differs from the
fact recorded for it. This module is that comparison, and the lossless material
it compares: the reconstructible snapshot cache, the tracked provenance shard,
the lossless ownership (span) map, the per-format target adapters, the closed
per-pass state machine and the binding input-change detector.
The *route* (§15) completes the queue's surface: one owner per obligation,
derived from the durable queue with the comms and runtime readers injected.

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
* ``.otto/state/queue.toml`` — **gitignored**, runtime: the adaptation queue's
  durable clock (PK-11b). A lost queue restarts escalation clocks and loses no
  record, because the queue is recomputed from the tree and every decline is a
  tracked ``.otto/provenance/`` shard.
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

from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable, Iterator, Mapping, Protocol, Sequence
import difflib
import fcntl
import hashlib
import json
import os
import re
import tempfile
import time
import tomllib

from .outcomes import Refused

__all__ = [
    "SITE",
    "PROVENANCE_ROOT", "SNAPSHOT_ROOT", "OVERRIDE_ROOT", "BINDINGS_ROOT",
    "TRACKED_ROOTS", "GITIGNORED_ROOTS", "is_tracked", "is_gitignored",
    "AdaptationRefused",
    "STATES", "EVENTS", "TRANSITIONS", "advance", "released_state",
    "HELD", "QUEUE_STATES",
    "TRIGGERS", "DUE_MATRIX", "due_matrix",
    "Input", "BindingInputs", "Workspace", "Pass", "Due", "canonical_input_name",
    "changed_inputs", "evaluate",
    "Shard", "shard_path", "shard_digest", "render_shard", "parse_shard",
    "verify_shard", "write_shard", "load_shard",
    "snapshot_path", "write_snapshot", "read_snapshot",
    "Override", "parse_overrides", "split_against", "resolve_override",
    "resolve_overrides", "override_conflicts",
    "Span", "OwnershipKey", "OwnedSpan", "SpanMap",
    "TargetAdapter", "adapter_for", "unwind_text", "FORMATS", "MarkdownAdapter",
    "TomlAdapter",
    "FACTS_START", "FACTS_END", "Facts", "render_facts", "parse_facts",
    "facts_digest", "verify_facts", "chunk_digest", "facts_block",
    "SEMANTICS_ROOT", "ContextPacket", "packet_path", "packet_digest",
    "render_packet", "parse_packet", "changed_regions", "foreign_regions",
    "tree_chunk", "record", "recorded_fact", "FACTS_FACT", "CHUNK_FACT",
    "Answer", "load_schema", "validate", "validate_answer",
    "ScheduleIdentity", "schedule_identities", "check_schedules",
    "STATE_ROOT", "QUEUE_FILE", "queue_path", "PERIODS", "period_seconds",
    "CAUSE_PRECEDENCE", "winning_cause", "QueueItem", "Queue",
    "render_queue", "read_queue", "write_queue", "advance_queue",
    "adaptation_queue", "ADAPTATION_OBLIGATION",
    "ESCALATION_PURPOSE", "DEFAULT_SCOPE", "canonical_scope", "RuntimeLease",
    "read_runtime_lease", "runtime_lease_readers",
    "RoutedPass", "RoutedQueue", "route_adaptation_queue",
    "decline_pass", "reopen_pass", "declined_passes",
    "ReviewInputs", "live_inputs", "review_inputs", "review_input_set",
    "reviewed_set", "reopened_reviews",
]

#: The one refusal site this module owns (contract §14).
SITE = "otto/adaptations.py"

# -- §4: the ``.otto/`` tracked-versus-gitignored split --------------------- #

PROVENANCE_ROOT = ".otto/provenance"
#: The plan's runtime namespace: ``.otto/state/`` is the one gitignored
#: ``.otto/`` root. ``snapshots/`` is PK-11a's reconstructible cache and
#: ``queue.toml`` is PK-11b's durable adaptation queue — both are runtime state,
#: never authored or tracked.
STATE_ROOT = ".otto/state"
SNAPSHOT_ROOT = f"{STATE_ROOT}/snapshots"
QUEUE_FILE = f"{STATE_ROOT}/queue.toml"
OVERRIDE_ROOT = ".otto/overrides"
BINDINGS_ROOT = "bindings"
#: The tracked, authored Semantic PR documents: ``semantic-prs/<pack>/<semantic>.md``.
#: A Semantic PR carries the generated Facts v1 block and the intent spans the
#: pass owns (contract §12); it is the *reviewable* form of the same record the
#: ``.otto/provenance/`` shard keeps in lossless TOML.
SEMANTICS_ROOT = "semantic-prs"

#: Authored, tracked paths — replay depends on them, so they are never
#: reconstructed.
TRACKED_ROOTS = (PROVENANCE_ROOT, OVERRIDE_ROOT, BINDINGS_ROOT, SEMANTICS_ROOT)
#: The gitignored runtime state: the reconstructible snapshot cache and the
#: adaptation queue's durable clock.
GITIGNORED_ROOTS = (STATE_ROOT,)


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

#: The one **queue** state that is not a pass state (contract §14, "absent role
#: binding"; plan: an unbound route enters ``held`` rather than being silently
#: downgraded). A *declared* obligation (contract §15) is not a pass — it owns no
#: provenance shard and never enters the machine above — so an obligation whose
#: named owner role no contribution provides is parked ``held``: visible, and
#: routed to nobody, until a contribution provides the role.
HELD = "held"
#: The closed queue-state vocabulary: the pass states plus the one parked state.
#: :func:`advance_queue` accepts exactly this, so an unknown state is still
#: refused by name.
QUEUE_STATES = STATES + (HELD,)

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


def released_state(state: str) -> str:
    """The state a removal drives a pass to once its spans are unwound (§6, §12).

    A removal *retires* every pass whose state still owns workspace bytes and
    then *releases* its spans, so ``retiring --release--> superseded`` is the
    one legal release; the closed machine refuses a state that can reach
    neither, so an unknown or terminal-only state is refused by name.
    """
    retired = state if state == "retiring" else advance(state, "retire")
    return advance(retired, "release")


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


def canonical_input_name(name: str) -> str:
    """The canonical spelling of one recorded input name.

    A recorded input name carries its class — ``base:<pack>``, ``pack:<pack>``,
    ``fact:<name>``, ``binding:<id>``, ``target:<path>`` — which is exactly the
    vocabulary :meth:`Workspace.current` keys the trusted state by. A shard's
    ``facts`` table is the one writer that records a name *unprefixed*
    (``name = "facts"``, ``name = "chunk"``: the Facts-block and chunk digests,
    §12), so an unprefixed name is canonically a fact name: it resolves to the
    ``fact:`` key the matching trusted state serves rather than to no key at
    all, which would read as permanent drift.
    """
    return name if ":" in name else f"fact:{name}"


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
# §6/§12 — live review inputs (PK-24): what a review signed, recomputed
# ========================================================================== #


@dataclass(frozen=True)
class ReviewInputs:
    """One pass's **live review inputs**: what its independent review signed.

    ``recorded`` is exactly the inputs the pass's shard relied on (§6); ``live``
    is the same names resolved against the trusted tree *now*; ``changed`` is the
    difference. ``absent`` names the recorded inputs the tree resolves to nothing
    — a removed target, a vanished pack — which is a *named* absence, never an
    empty diff. A review is ``current`` only while nothing moved: one moved input
    re-opens exactly its own review and leaves every other review current.
    """

    pack: str
    semantic: str
    state: str
    recorded: tuple[Input, ...] = ()
    live: tuple[Input, ...] = ()
    changed: tuple[str, ...] = ()
    absent: tuple[str, ...] = ()
    triggers: tuple[str, ...] = ()

    @property
    def ref(self) -> str:
        """The ``<pack>/<semantic>`` identity one review is signed against."""
        return f"{self.pack}/{self.semantic}"

    @property
    def current(self) -> bool:
        """True while every recorded input still resolves to its recorded digest."""
        return not self.triggers

    def to_dict(self) -> dict[str, Any]:
        return {"pack": self.pack, "pass": self.semantic, "state": self.state,
                "current": self.current, "changed": list(self.changed),
                "absent": list(self.absent), "triggers": list(self.triggers)}


def live_inputs(recorded: Iterable[Input],
                current: Mapping[str, str]) -> tuple[Input, ...]:
    """The recorded inputs re-read against ``current``, in the recorded order.

    A name ``current`` does not resolve keeps the empty digest, and
    :func:`changed_inputs` counts that as changed, so an unreadable target or a
    vanished pack can never read as review-clean: an absent input is named, never
    silently treated as agreement.
    """
    return tuple(Input(item.name, current.get(item.name, "")) for item in recorded)


def review_inputs(pass_: Pass, workspace: Workspace, *,
                  history: bool = True) -> ReviewInputs:
    """Compute one pass's live review inputs over the trusted tree ``workspace``.

    ``history=False`` means the pass has no tracked shard at all: a *named
    integrity failure* (``missing-history``), never an empty diff and never a
    silent pass. Otherwise every verdict is the one due matrix's.
    """
    current = workspace.current()
    recorded = tuple(pass_.inputs)
    due = evaluate(pass_, workspace, history=history)
    return ReviewInputs(
        pack=pass_.pack, semantic=pass_.semantic, state=due.state,
        recorded=recorded, live=live_inputs(recorded, current),
        changed=due.changed,
        absent=tuple(sorted(item.name for item in recorded if item.name not in current)),
        triggers=due.triggers)


def review_input_set(passes: Iterable[Pass], workspace: Workspace, *,
                     history: bool = True) -> tuple[ReviewInputs, ...]:
    """Every pass's live review inputs, ordered by ``<pack>/<semantic>``."""
    return tuple(sorted((review_inputs(pass_, workspace, history=history)
                         for pass_ in passes), key=lambda row: row.ref))


def reviewed_set(passes: Iterable[Pass], workspace: Workspace, *,
                 history: bool = True) -> tuple[str, ...]:
    """Exactly the reviews that are current: the set a release may publish.

    Read together with :func:`reopened_reviews`, this is the whole comparison a
    release hold needs. A pass in neither set has no review at all, because
    ``history=False`` puts it in the reopened set with a named
    ``missing-history`` trigger.
    """
    return tuple(row.ref for row in review_input_set(passes, workspace, history=history)
                 if row.current)


def reopened_reviews(passes: Iterable[Pass], workspace: Workspace, *,
                     history: bool = True) -> tuple[ReviewInputs, ...]:
    """Exactly the reviews a change re-opens, ordered by ``<pack>/<semantic>``.

    One moved input re-opens only the passes that recorded it: a changed binding
    declaration, a masked target at an unchanged template version, a sibling
    pack's pin and a nested ratchet base each move one name, so each re-opens its
    own reviews and leaves every other review current.
    """
    return tuple(row for row in review_input_set(passes, workspace, history=history)
                 if not row.current)


def declaration_digest(decl: object) -> str:
    """The canonical digest of one ``[[bindings]]`` declaration (contract §9).

    The digest covers exactly the four declared fields, so a *changed*
    declaration — new instructions, schema or proof — moves ``binding:<id>`` and
    re-opens precisely the reviews that relied on it, while an unchanged
    declaration re-opens nothing. ``decl`` is anything carrying the four
    attributes (``otto.pack_manifest.BindingDecl`` at the composition seam).
    """
    return digest_text(json.dumps(
        {"id": str(getattr(decl, "id", "")),
         "instructions": str(getattr(decl, "instructions", "")),
         "schema": str(getattr(decl, "schema", "")),
         "proof": str(getattr(decl, "proof", ""))},
        sort_keys=True))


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

    A shard whose bytes do not match its recorded digest — and a shard that
    carries **no** digest at all — is ``shard-digest``: the check is never
    skipped, so deleting the ``digest`` line cannot bypass it. A shard whose
    digest matches its bytes but which binds no independent approval, no trusted
    prior state or no target revision is ``forged-shard``: hashing proves bytes,
    never authorship (contract §6).
    """
    if not shard.digest or shard.digest != shard_digest(shard):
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


def _atomic_write(path: Path, text: str) -> None:
    """Write ``text`` through a temp file and a rename, so no reader sees a partial file.

    The one write primitive the tracked shards and the runtime queue share. A
    rename into place is atomic, so two processes writing the same path
    *serialize* on it: a reader gets one writer's whole file or the other's, and
    never a half-written record.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.name}.")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            stream.write(text)
        os.replace(temporary, path)
    except BaseException:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


def write_shard(root: str | Path, shard: Shard) -> Path:
    """Write one tracked shard, returning its path. The only shard writer.

    Atomic, so two passes writing *separate* shards never conflict (they are
    separate files) and two writers of one shard serialize on its rename rather
    than interleaving records.
    """
    path = shard_path(root, shard.pack, shard.semantic)
    _atomic_write(path, render_shard(shard))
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


def unwind_text(text: str, spans: Iterable["OwnedSpan"]) -> str:
    """Revert one pack's owned intent spans in ``text`` to their ``before`` bytes (§12).

    Only the bytes *inside* an owned span move, and each moves through its own
    ``format`` adapter, so human prose and every sibling pack's span outside them
    are byte-identical afterwards. The revert is idempotent — a span already
    holding its ``before`` bytes is left untouched — so a resumed removal
    re-derives the same result instead of reverting twice. A span whose live
    bytes match neither its recorded ``after`` nor its ``before`` has moved under
    the record, so the pass is **not yet unwound** and the revert is refused by
    name rather than guessed at.
    """
    result = text
    for owned in sorted(spans, key=lambda span: span.start, reverse=True):
        result = _reverted(result, adapter_for(owned.format), owned)
    return result


def _reverted(text: str, adapter: "TargetAdapter", owned: "OwnedSpan") -> str:
    """``text`` with ``owned``'s bytes restored to ``before``; a re-run changes nothing.

    A format whose grammar names the ownership inline (markdown) locates the
    span through the adapter, so an edit elsewhere in the file cannot move it;
    every other format falls back to the recorded byte range, which is the
    lossless record the shard keeps.

    Only *exactly* the recorded ``before`` bytes prove a located span already
    unwound. A mere prefix match does not: an insertion whose ``before`` is
    empty prefixes every possible live value, and an edit that appends to the
    prior bytes prefixes them too, so either would read as "already unwound"
    while the human's bytes still sit inside the pack's span — and the pack's
    bytes and its ownership record would be released underneath them. Such a
    span is refused by name instead. The one exception is a span located from
    the recorded byte range alone (a format with no inline grammar), whose
    extent a revert has already invalidated: there the non-empty prior bytes
    at its start remain the most the record can still prove.
    """
    located = next((span for span in adapter.spans(text) if span.key == str(owned.key)), None)
    if located is None:
        if owned.start < 0 or owned.end < owned.start or owned.end > len(text):
            raise AdaptationRefused(
                "unwind", f"{owned.key} [{owned.start}:{owned.end}] is out of range "
                          f"in {owned.target}")
        start, end = owned.start, owned.end
    else:
        start, end = located.start, located.end
    live = text[start:end]
    if live == owned.before:
        return text  # already unwound: the prior bytes are back, byte for byte
    if live != owned.after:
        # A format with no inline grammar records only a byte range, and a revert
        # shortens the file, so that range is stale on a resumed removal: there
        # the prior bytes at its start are the most the record can still prove,
        # and only while the prior text is non-empty. An insertion prefixes every
        # value it could ever hold, so an empty ``before`` proves nothing and is
        # refused like any other span the record cannot account for.
        if (located is None and owned.before
                and text[start:start + len(owned.before)] == owned.before):
            return text
        raise AdaptationRefused(
            "unwind", f"{owned.key} in {owned.target} is not yet unwound: "
                      f"{_unproven_reason(owned, live)}")
    return adapter.replace(text, Span(str(owned.key), start, end, live), owned.before)


def _unproven_reason(owned: "OwnedSpan", live: str) -> str:
    """Why ``live`` proves neither the recorded edit nor a reverted span.

    An insertion has no prior text at all, and an appended edit *contains* the
    prior text, so in both cases the span now carries human-authored bytes
    interleaved with, or instead of, the pack's. Reverting it would delete them
    and releasing it would strand them, so the refusal names which it is.
    """
    if not owned.before:
        return ("its prior text is empty and the span now holds other bytes, so the "
                "insertion was edited rather than reverted")
    if live.startswith(owned.before):
        return ("its bytes begin with the prior text but carry an edit beyond it, so "
                "the span is only partly unwound")
    return "its bytes match neither the recorded edit nor the bytes before it"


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
# §12 — the deterministic context packet and the adaptation record
# ========================================================================== #
#
# A Semantic PR carries **Facts v1** and its intent spans (contract §12). The
# packet below *is* that claim, made bytes-deterministic: the generated
# ``<!-- otto-facts:start -->`` block, the owned intent spans and the one
# trigger that opened the pass. ``record`` writes it once at adaptation time and
# stores the two digests the independent ``review`` route signs — the **Facts
# digest** over the block's bytes and the **chunk digest** over the changed
# targets — in the tracked shard, so ``otto/checks.py``'s ``adapt-facts`` proves
# after the fact that neither was edited.

#: The two fact names one adaptation records in its shard (contract §12).
FACTS_FACT = "facts"
CHUNK_FACT = "chunk"


def facts_block(text: str) -> str:
    """The exact bytes of the ``<!-- otto-facts:start -->`` block in ``text``.

    The block is located by its two markers and keeps its trailing newline, so
    the digest is taken over the same bytes however much prose surrounds it: the
    byte check never depends on where the block sits in the document.
    """
    start = text.find(FACTS_START)
    end = text.find(FACTS_END, start + 1)
    if start < 0 or end < 0:
        raise AdaptationRefused("forged-facts", "no complete otto-facts block")
    end += len(FACTS_END)
    if text[end:end + 1] == "\n":
        end += 1
    return text[start:end]


def tree_chunk(root: str | Path, targets: Iterable[str]) -> str:
    """The chunk digest of ``targets``' bytes on disk, in the record's own order.

    The one place the chunk digest is computed: :func:`record` writes it into
    the Facts block and the ``adapt-facts`` check recomputes it, so a block that
    asserts a branch the tree contradicts is refused (contract §12).
    """
    directory = Path(root)
    return chunk_digest(
        (target, digest_text((directory / target).read_text(encoding="utf-8")))
        for target in sorted(set(targets)))


def recorded_fact(shard: Shard, name: str) -> str | None:
    """The digest ``shard`` records for the fact ``name``, or ``None``."""
    return next((entry.digest for entry in shard.facts if entry.name == name), None)


@dataclass(frozen=True)
class ContextPacket:
    """One Semantic PR's deterministic context packet (contract §12).

    It is exactly what the PR claims: the generated Facts block, the intent
    spans the pass owns and the trigger that opened it. Identical inputs render
    the identical packet, so :func:`packet_digest` is stable across runs.
    """

    pack: str
    semantic: str
    facts: Facts
    spans: tuple[OwnedSpan, ...] = ()
    triggers: tuple[str, ...] = ()

    def targets(self) -> tuple[str, ...]:
        """Every target the pass owns — the targets of its intent spans."""
        return tuple(sorted({span.target for span in self.spans}))


def _packet_body(packet: ContextPacket) -> dict[str, Any]:
    """The canonical body a packet's digest is taken over."""
    return {
        "pack": packet.pack,
        "semantic": packet.semantic,
        "upstream": packet.facts.upstream,
        "changed": list(packet.facts.changed),
        "stale": list(packet.facts.stale),
        "chunk": packet.facts.chunk,
        "triggers": list(packet.triggers),
        "spans": [_span_row(span) for span in packet.spans],
    }


def packet_digest(packet: ContextPacket) -> str:
    """The packet's canonical digest over its body (stable across runs)."""
    return _digest(_packet_body(packet))


def packet_path(root: str | Path, pack: str, semantic: str) -> Path:
    """The one Semantic PR document path: ``semantic-prs/<pack>/<semantic>.md``."""
    return Path(root) / SEMANTICS_ROOT / pack / f"{semantic}.md"


def render_packet(packet: ContextPacket) -> str:
    """Render one context packet as deterministic Markdown (contract §12).

    The generated Facts block is embedded verbatim, so :func:`facts_block`,
    :func:`parse_facts` and :func:`facts_digest` read back exactly the bytes
    :func:`record` wrote.
    """
    return (
        f"# Semantic PR: {packet.pack}/{packet.semantic}\n"
        "\n"
        f"{render_facts(packet.facts)}"
        "\n"
        f"pack = {_q(packet.pack)}\n"
        f"semantic = {_q(packet.semantic)}\n"
        f"packet_digest = {_q(packet_digest(packet))}\n"
        f"triggers = {_inline([_q(trigger) for trigger in packet.triggers])}\n"
        f"spans = {_inline([_row(_span_row(span)) for span in packet.spans])}\n"
    )


def parse_packet(text: str) -> ContextPacket:
    """Parse a rendered context packet back (byte-lossless round-trip, §12)."""
    fields: dict[str, Any] = {}
    for line in text.splitlines():
        key, sep, value = line.partition(" = ")
        if sep and key in ("pack", "semantic", "triggers", "spans"):
            fields[key] = tomllib.loads(f"{key} = {value}")[key]
    spans = tuple(
        OwnedSpan(OwnershipKey.parse(str(row["key"])), str(row["target"]),
                  int(row["start"]), int(row["end"]), str(row.get("before", "")),
                  str(row.get("after", "")), str(row.get("format", "")))
        for row in fields.get("spans", ()))
    return ContextPacket(
        pack=str(fields.get("pack", "")),
        semantic=str(fields.get("semantic", "")),
        facts=parse_facts(text),
        spans=spans,
        triggers=tuple(str(trigger) for trigger in fields.get("triggers", ())))


def changed_regions(before: str, after: str) -> tuple[tuple[int, int], ...]:
    """The byte regions of ``after`` that differ from ``before`` (deterministic).

    A line-aligned diff: every ``replace``/``insert``/``delete`` opcode yields
    the region of ``after`` it covers, so a pure deletion yields an empty region
    at the deletion point.
    """
    offsets = _line_offsets(after)
    matcher = difflib.SequenceMatcher(
        None, before.splitlines(keepends=True), after.splitlines(keepends=True),
        autojunk=False)
    regions = []
    for tag, _i1, _i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            continue
        start = offsets[j1][0] if j1 < len(offsets) else len(after)
        regions.append((start, offsets[j2 - 1][1] if j2 > j1 else start))
    return tuple(regions)


def foreign_regions(before: str, after: str,
                    spans: Iterable[OwnedSpan]) -> tuple[tuple[int, int], ...]:
    """The changed regions of ``after`` that no owned intent span covers (§12).

    An **intent span** is an owned region of a target; an edit at a region
    outside every one of them is a *foreign-span edit* and is refused.
    """
    owned = tuple((span.start, span.end) for span in spans)
    return tuple(region for region in changed_regions(before, after)
                 if not any(start <= region[0] and region[1] <= end
                            for start, end in owned))


def record(root: str | Path, shard: Shard, *, upstream: str,
           stale: Iterable[str] = ()) -> ContextPacket:
    """Record one adaptation: emit its context packet and write its shard (§12).

    The changed targets are derived from the shard's **owned intent spans**, so
    the Facts block can never declare a target the pass does not own, and the
    chunk digest is computed from the bytes on disk, so the block can never
    assert a branch the tree contradicts. The Semantic PR document is written at
    :func:`packet_path`, and the shard records the Facts digest and the chunk
    digest — which is what the ``adapt-facts`` check proves after the fact.
    """
    root = Path(root)
    changed = tuple(sorted({span.target for span in shard.spans}))
    packet = ContextPacket(
        pack=shard.pack,
        semantic=shard.semantic,
        facts=Facts(upstream=upstream, changed=changed,
                    stale=tuple(sorted(set(stale))),
                    chunk=tree_chunk(root, changed)),
        spans=shard.spans,
        triggers=shard.triggers,
    )
    document = render_packet(packet)
    _atomic_write(packet_path(root, shard.pack, shard.semantic), document)
    write_shard(root, replace(shard, facts=(
        Input(FACTS_FACT, facts_digest(facts_block(document))),
        Input(CHUNK_FACT, packet.facts.chunk)), digest=""))
    return packet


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


# ========================================================================== #
# §6/§15 — the durable adaptation queue: the clock, escalation, clear, reopen
# ========================================================================== #

#: The closed period vocabulary a declared ``due`` may name (contract §15). The
#: host planner still accepts hourly slots only, so a period-aware due rule is
#: proved here rather than silently substituted (plan: the accounting example).
PERIODS: Mapping[str, int] = {"hourly": 3_600, "daily": 86_400, "weekly": 604_800}

#: The one obligation the adaptation queue itself raises, per due pass (plan:
#: the Orchestrator owns the generic ``obligation`` primitive that
#: ``adaptation-due`` and the Desloppify sweep raise).
ADAPTATION_OBLIGATION: Mapping[str, str] = {
    "id": "adaptation-due",
    "role": "orchestrator",
    "due": "daily",
    "clear": "adaptation-applied",
}

#: Cause precedence — **the one place the order is written**. The *first* cause
#: in this tuple that raised an obligation names it, and only that cause
#: escalates, so which cause "won" is never a matter of set iteration order. The
#: order is by severity, not by the due matrix's own order: a missing shard is a
#: named integrity failure and outranks everything, a removal outranks a pin
#: move, a moved pin outranks a changed fact, a declaration change outranks
#: drift from the recorded bytes, and a plain new selection is last.
CAUSE_PRECEDENCE: tuple[str, ...] = (
    "missing-history", "remove", "update", "base", "fact", "binding", "drift", "select",
)


def winning_cause(causes: Iterable[str]) -> str:
    """The one cause ``causes`` attributes an obligation to, or ``""`` for none.

    The order is :data:`CAUSE_PRECEDENCE` and nowhere else, so two callers — the
    durable clock that records the escalation and the router that labels it —
    can never disagree on which cause won, and a cause that is not in the closed
    vocabulary is refused by name rather than silently ranked last.
    """
    found = {str(cause) for cause in causes}
    unknown = sorted(found - set(CAUSE_PRECEDENCE))
    if unknown:
        raise AdaptationRefused(
            "cause",
            f"unknown cause {unknown[0]!r}; expected one of "
            + ", ".join(CAUSE_PRECEDENCE))
    for cause in CAUSE_PRECEDENCE:
        if cause in found:
            return cause
    return ""


def period_seconds(due: Any) -> int:
    """The declared period in seconds; an unknown rule is refused by name."""
    if isinstance(due, Mapping):
        due = due.get("seconds", due.get("period", ""))
    if isinstance(due, int) and not isinstance(due, bool) and due > 0:
        return due
    text = str(due)
    if text in PERIODS:
        return PERIODS[text]
    raise AdaptationRefused(
        "due-rule",
        f"unknown due rule {due!r}; expected one of "
        + ", ".join(sorted(PERIODS)) + ", or a positive number of seconds")


def _iso(now: Any) -> str:
    """One UTC instant at second precision: the clock every queue record carries."""
    if isinstance(now, datetime):
        moment = now
    elif isinstance(now, str):
        moment = datetime.fromisoformat(now.replace("Z", "+00:00"))
    elif isinstance(now, (int, float)) and not isinstance(now, bool):
        moment = datetime.fromtimestamp(float(now), tz=timezone.utc)
    else:
        raise AdaptationRefused(
            "clock", f"the queue clock must be a UTC instant, not {now!r}")
    if moment.tzinfo is None or moment.utcoffset() != timedelta(0):
        raise AdaptationRefused(
            "clock", f"the queue clock must be an explicit UTC instant, not {now!r}")
    return moment.astimezone(timezone.utc).replace(microsecond=0).isoformat()


def _moment(stamp: str) -> datetime:
    """Parse one record's stored clock back to an aware UTC instant."""
    try:
        return datetime.fromisoformat(stamp.replace("Z", "+00:00")).astimezone(timezone.utc)
    except ValueError as exc:
        raise AdaptationRefused(
            "clock", f"unreadable queue clock {stamp!r}: {exc}") from exc


@dataclass(frozen=True, order=True)
class QueueItem:
    """One durable adaptation-queue record: a pass's identity, clock and state.

    ``opened_at`` is the **durable clock**: the instant this opening was first
    observed. It does not move while the item stays open, so a repeated or
    concurrent read can never reset an escalation deadline. ``state`` is the
    closed per-pass state (:data:`STATES`); ``causes`` are the due-matrix rows
    that raised it, and ``escalated`` the causes whose escalation has already
    been recorded — a *set*, so one cause can never escalate twice.
    """

    pack: str
    semantic: str
    role: str = ""
    due: str = "daily"
    clear: str = ""
    opened_at: str = ""
    state: str = "selected"
    causes: tuple[str, ...] = ()
    escalated: tuple[str, ...] = ()
    recorded_at: str = ""

    def __post_init__(self):
        object.__setattr__(self, "causes", tuple(str(c) for c in self.causes))
        object.__setattr__(self, "escalated", tuple(str(c) for c in self.escalated))

    @property
    def identity(self) -> tuple[str, str]:
        """The one queue identity: the pack and the pass it belongs to."""
        return (self.pack, self.semantic)

    @property
    def cause(self) -> str:
        """The winning cause (:data:`CAUSE_PRECEDENCE`), or ``""`` for none."""
        return winning_cause(self.causes)

    def due_at(self) -> datetime:
        """The instant this opening's declared period elapses (the 24h boundary)."""
        return _moment(self.opened_at) + timedelta(seconds=period_seconds(self.due))

    def overdue(self, *, now: Any) -> bool:
        """Whether the opening has stood for its whole period by ``now``."""
        return _moment(_iso(now)) >= self.due_at()


@dataclass(frozen=True)
class Queue:
    """The durable adaptation queue: the records a recomputation last observed.

    One identity — ``(pack, semantic)`` — is owned by exactly one record, so
    "the obligation routes to one owner" is a property of the queue itself and
    not of any reader: two records for one identity are refused by name, never
    silently de-duplicated into whichever sorted first.
    """

    items: tuple[QueueItem, ...] = ()

    def __post_init__(self):
        object.__setattr__(self, "items", tuple(sorted(self.items)))
        seen: set[tuple[str, str]] = set()
        for item in self.items:
            if item.identity in seen:
                raise AdaptationRefused(
                    "duplicate-identity",
                    f"{item.pack}/{item.semantic}: two queue records claim one "
                    "identity, so its owner would not be unique")
            seen.add(item.identity)

    def get(self, pack: str, semantic: str) -> QueueItem | None:
        """One record by identity, or ``None``."""
        for item in self.items:
            if item.identity == (pack, semantic):
                return item
        return None

    def open(self) -> tuple[QueueItem, ...]:
        """The records that still owe work: a pending pass, or one being retired.

        A ``held`` record is deliberately **not** here: it owes work to no one
        the selection provides a role for, so routing is never asked to invent an
        owner for it. It stays visible through :meth:`held`.
        """
        return tuple(item for item in self.items if item.state in ("selected", "retiring"))

    def declined(self) -> tuple[QueueItem, ...]:
        """The records whose pass was skipped: visible, never silently dropped."""
        return tuple(item for item in self.items if item.state == "declined")

    def held(self) -> tuple[QueueItem, ...]:
        """The records parked because no contribution provides their owner role.

        Contract §14 ("absent role binding") with the plan's own remedy: an
        unbound route enters ``held`` rather than being routed with empty
        ownership, so the item is neither silently downgraded nor worked by
        nobody. Binding the role moves it back to the open queue; deselecting
        its pack clears it like any other ended cause.
        """
        return tuple(item for item in self.items if item.state == HELD)


def queue_path(root: str | Path) -> Path:
    """The one durable queue path: ``.otto/state/queue.toml`` (runtime state)."""
    return Path(root) / QUEUE_FILE


def render_queue(queue: Queue) -> str:
    """Render the queue as deterministic TOML (one ``[[item]]`` per record)."""
    rows: list[str] = []
    for item in queue.items:
        rows.append("[[item]]")
        rows += [
            f"pack = {_q(item.pack)}",
            f"semantic = {_q(item.semantic)}",
            f"role = {_q(item.role)}",
            f"due = {_q(item.due)}",
            f"clear = {_q(item.clear)}",
            f"opened_at = {_q(item.opened_at)}",
            f"state = {_q(item.state)}",
            f"recorded_at = {_q(item.recorded_at)}",
            f"causes = {_inline([_q(c) for c in item.causes])}",
            f"escalated = {_inline([_q(c) for c in item.escalated])}",
        ]
    return "\n".join(rows) + ("\n" if rows else "")


def read_queue(root: str | Path) -> Queue:
    """Read the durable queue. An absent file is an empty queue, never a refusal.

    The queue is *runtime* state (``.otto/state/``), not provenance: losing it
    restarts escalation clocks and loses no record, because the queue is
    recomputed from the tree and every decline is a tracked shard.
    """
    path = queue_path(root)
    if not path.is_file():
        return Queue()
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise AdaptationRefused(
            "queue", f"{_posix(queue_path(root))}: unreadable queue: {exc}") from exc
    items = []
    for row in data.get("item", []):
        missing = [key for key in ("pack", "semantic") if not row.get(key)]
        if missing:
            raise AdaptationRefused(
                "queue", f"a queue record is missing {', '.join(missing)}")
        items.append(QueueItem(
            pack=str(row["pack"]), semantic=str(row["semantic"]),
            role=str(row.get("role", "")), due=str(row.get("due", "daily")),
            clear=str(row.get("clear", "")), opened_at=str(row.get("opened_at", "")),
            state=str(row.get("state", "selected")),
            causes=tuple(str(c) for c in row.get("causes", [])),
            escalated=tuple(str(c) for c in row.get("escalated", [])),
            recorded_at=str(row.get("recorded_at", ""))))
    return Queue(tuple(items))


@contextmanager
def _queue_lock(path: Path):
    """Take the queue's exclusive writer lock for the duration of one write."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path.with_name(path.name + ".lock"), "a+", encoding="utf-8") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def write_queue(root: str | Path, queue: Queue, *,
                previous: Queue | None = None) -> Path:
    """Write the durable queue; the only queue writer.

    Serialized under an exclusive lock and *merged*, so parallel shards and
    parallel processes never conflict and never lose a record:

    * a record a concurrent writer landed is never lost, and the **earlier**
      ``opened_at`` always wins — whether or not this reader saw the identity in
      ``previous`` — so no racing writer can move the clock forward;
    * an identity present in ``previous`` but absent from ``queue`` is *cleared*:
      its caller proved the cause ended, so it leaves the open queue (a decline
      is not here at all — it is a tracked shard, and a queue write cannot drop
      it);
    * ``escalated`` only ever grows, so a racing writer cannot un-escalate a
      cause that already escalated.
    """
    previous = previous if previous is not None else Queue()
    path = queue_path(root)
    with _queue_lock(path):
        on_disk = {item.identity: item for item in read_queue(root).items}
        known = {item.identity for item in previous.items}
        ended = known - {item.identity for item in queue.items}
        merged = {}
        for identity, item in on_disk.items():
            if identity in ended:
                continue
            merged[identity] = item
        for item in queue.items:
            prior = merged.get(item.identity)
            if prior is not None:
                # The merge is the same for a record this reader saw and one a
                # racing writer landed: the earlier clock wins, and the union of
                # the escalated causes is kept.
                clocks = [c for c in (prior.opened_at, item.opened_at) if c]
                item = replace(item, opened_at=min(clocks) if clocks else "",
                               escalated=tuple(sorted(
                                   set(item.escalated) | set(prior.escalated))))
            merged[item.identity] = item
        _atomic_write(path, render_queue(Queue(tuple(merged.values()))))
    return path


def advance_queue(previous: Queue, raised: Iterable[QueueItem], *, now: Any) -> Queue:
    """The durable clock: keep every open item's ``opened_at``; open new ones at ``now``.

    The clock is *durable*: an identity already in ``previous`` keeps the
    ``opened_at`` it was first observed at, so a repeated or concurrent read can
    never reset a deadline, while a genuinely new opening starts at ``now``. An
    identity absent from ``raised`` is cleared by the write (its cause ended).

    The winning cause (:data:`CAUSE_PRECEDENCE`) is recorded once, when the item
    has stood for its whole declared period — the 24-hour boundary for ``daily``
    — so the same cause never escalates twice and a later advance cannot escalate
    it again.

    ``state`` is validated against the closed queue vocabulary
    (:data:`QUEUE_STATES`): the pass states, plus ``held`` for an obligation no
    contribution provides a role for. A held item is kept and clocked like any
    other — binding its role later moves it, and deselecting its pack clears it.
    """
    moment = _iso(now)
    prior = {item.identity: item for item in previous.items}
    items = []
    for item in raised:
        if item.state not in QUEUE_STATES:
            raise AdaptationRefused(
                "pass-state",
                f"{item.pack}/{item.semantic}: unknown queue state {item.state!r}")
        old = prior.get(item.identity)
        opened = old.opened_at if old is not None and old.opened_at else (
            item.opened_at or moment)
        causes = tuple(sorted(set(item.causes)))
        escalated = set(item.escalated) | (set(old.escalated) if old is not None else set())
        cause = winning_cause(causes)
        if cause and moment >= _iso(_moment(opened) + timedelta(seconds=period_seconds(item.due))):
            escalated.add(cause)
        items.append(replace(item, opened_at=opened, causes=causes,
                             escalated=tuple(sorted(escalated)), recorded_at=moment))
    return Queue(tuple(items))


def adaptation_queue(passes: Iterable[Pass], workspace: Workspace, *, history: bool = True,
                     obligation: Mapping[str, str] | None = None) -> tuple[QueueItem, ...]:
    """The recomputed adaptation queue: one item per due pass, from the tree.

    A pass is due exactly when :func:`evaluate` says so, so the queue is
    *computed* rather than kept in a second ledger: unchanged inputs raise
    nothing. The owner, the period and the clear condition are the declared
    ``obligation`` (plan: the Orchestrator owns the generic primitive
    ``adaptation-due`` raises), and the causes are the due matrix's own rows.
    """
    declared = dict(obligation or ADAPTATION_OBLIGATION)
    items = []
    for pass_ in passes:
        due = evaluate(pass_, workspace, history=history)
        if not due.due:
            continue
        items.append(QueueItem(
            pack=due.pack, semantic=due.semantic, role=str(declared["role"]),
            due=str(declared["due"]), clear=str(declared["clear"]),
            state=due.state, causes=due.triggers))
    check_schedules([{"id": item.semantic, "role": item.role, "due": item.due}
                     for item in items])
    return tuple(sorted(items))


# -- §15: the route — one owner per obligation (PK-11b) -------------------- #
#
# The route is a *read* over the durable queue above: it decides which open pass
# is owed by which role, what ends it, and which role above the owner sees the
# same identity once the winning cause has escalated. It is the engine's because
# every caller that returns it — the CLI's ``packs`` verbs today — sits at or
# above the application stratum, while the engine is where the obligation's own
# primitive lives. Nothing here stores a second queue and nothing ticks: the
# readers are injected ports, so this module still reads no workspace and no
# runtime of its own.

#: The one escalation purpose a role's line is resolved with. Comms owns the line
#: policy, so the route never names a board or a session itself.
ESCALATION_PURPOSE = "report"

#: The scope a route labels its records with when its caller names none.
DEFAULT_SCOPE = "workspace:workspace"

_SCOPE = re.compile(r"(workspace|release|lane|project):[^:\s]+")

#: The runtime's lease-store document, as the runtime writes it (:mod:`otto.wake`
#: owns the write side): one JSON document ``{"schema": 1, "lease": {...}}``. A
#: route reads it at source — the runtime is a *provider* of the observation, not
#: a caller — so the read model lives with the route that consults it.
LEASE_SCHEMA = 1
#: A hold that names no TTL is good for one cold boot (``otto.wake``'s default).
LEASE_TTL_SECONDS = 15 * 60.0


def canonical_scope(value: Any) -> str:
    """The one canonical scope spelling, or a refusal by name.

    ``otto.dispatch_types`` owns this contract for the dispatch views; the route
    labels its own records, and a scope it cannot spell is refused rather than
    served (a test binds the two spellings).
    """
    if not isinstance(value, str) or not _SCOPE.fullmatch(value):
        raise AdaptationRefused(
            "scope", f"expected an exact canonical scope, not {value!r}")
    return value


@dataclass(frozen=True)
class RuntimeLease:
    """The runtime's current hold on one role, as a route reads it.

    A *read model*, not a second lease: the runtime acquires, renews and releases
    the record, and a route only ever asks whether an owner is already being
    worked. Nothing here is written, and no observation is invented for a store
    that cannot be read.
    """

    role: str
    wake_id: str
    acquired_at: float
    ttl_seconds: float = LEASE_TTL_SECONDS
    released_at: float | None = None

    @property
    def expires_at(self) -> float:
        return self.acquired_at + self.ttl_seconds

    def live(self, now: float) -> bool:
        """True while the hold is unreleased and inside its TTL."""
        return self.released_at is None and now < self.expires_at


def _number(value: Any) -> float | None:
    """One finite number, or ``None`` for anything else (``bool`` is not a number)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    if number != number or number in (float("inf"), float("-inf")):
        return None
    return number


def read_runtime_lease(path: str | Path | None) -> RuntimeLease | None:
    """The runtime's current hold, or ``None`` when the store proves nothing.

    An absent, unreadable, unparsable or foreign-schema store — and one whose
    holder record is incomplete — yields no observation rather than an invented
    one: a verb that cannot read the runtime's record must never conclude that a
    role is idle.
    """
    if path is None:
        return None
    try:
        document = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(document, Mapping) or document.get("schema") != LEASE_SCHEMA:
        return None
    holder = document.get("lease")
    if not isinstance(holder, Mapping):
        return None
    role, wake_id = holder.get("role"), holder.get("wake_id")
    acquired = _number(holder.get("acquired_at"))
    ttl = _number(holder.get("ttl_seconds", LEASE_TTL_SECONDS))
    released = holder.get("released_at")
    if not isinstance(role, str) or not isinstance(wake_id, str) or acquired is None \
            or ttl is None or ttl <= 0:
        return None
    if released is None:
        return RuntimeLease(role, wake_id, acquired, ttl, None)
    moment = _number(released)
    # An unreadable release time never reads as "still held".
    return None if moment is None else RuntimeLease(role, wake_id, acquired, ttl, moment)


def runtime_lease_readers(path: str | Path | None):
    """The runtime readers a route consults: ``(lease, wake)``, from one store.

    Both readers project the one document (the hold names its ``wake_id``)
    through the *same* liveness test, so a lapsed or released hold is neither a
    holder nor evidence and the two can never disagree about the same record.
    ``None`` reads no store at all, and a store that cannot be read yields no
    observation.
    """
    if path is None:
        return None, None

    def current() -> RuntimeLease | None:
        return read_runtime_lease(path)

    def held_by(role) -> RuntimeLease | None:
        held = current()
        return held if held is not None and held.role == role \
            and held.live(time.time()) else None

    def lease(role, scope):
        return held_by(role)

    def wake(role, scope):
        held = held_by(role)
        return None if held is None else f"{held.wake_id}@{int(held.acquired_at)}"

    return lease, wake


@dataclass(frozen=True)
class RoutedPass:
    """One open pass, routed to its one owner, with the facts the queue shows.

    The record *wraps* the durable :class:`QueueItem` it was routed from, so the
    identity, the owner, the declared ``due`` rule, the clear condition and the
    durable ``opened_at`` clock are the queue's own and nothing is stored twice.
    ``escalation`` is the declared chain above the owner, resolved only once the
    winning cause (:data:`CAUSE_PRECEDENCE`) has escalated and the owner holds no
    live lease; ``escalated_from`` marks a copy, which is *visibility* only and
    never a second owner.
    """

    item: QueueItem
    scope: str = DEFAULT_SCOPE
    now: datetime | None = None
    escalation: tuple[str, ...] = ()
    evidence: tuple[str, ...] = ()
    escalated_from: str | None = None

    def __post_init__(self):
        object.__setattr__(self, "escalation", tuple(str(r) for r in self.escalation))
        object.__setattr__(self, "evidence", tuple(str(e) for e in self.evidence))
        if self.now is not None:
            object.__setattr__(self, "now", _moment(_iso(self.now)))

    @property
    def identity(self) -> tuple[str, str, str, str]:
        """The one obligation identity: what the route is keyed by."""
        return ("obligation", self.item.pack, self.item.semantic, self.item.due)

    @property
    def obligation_id(self) -> str:
        return ":".join(self.identity)

    @property
    def signal_id(self) -> str:
        return f"adaptation-due:{self.item.pack}/{self.item.semantic}"

    @property
    def owner_role(self) -> str:
        return self.item.role

    @property
    def action(self) -> str:
        """The declared clear condition: what ends the obligation."""
        return self.item.clear

    @property
    def opened_at(self) -> datetime | None:
        """The durable clock: the instant this opening was first observed."""
        return _moment(self.item.opened_at) if self.item.opened_at else self.now

    @property
    def due_at(self) -> datetime | None:
        """The declared period's boundary, measured from the durable opening."""
        if self.item.opened_at:
            return self.item.due_at()
        opened = self.opened_at
        if opened is None:
            return None
        return opened + timedelta(seconds=period_seconds(self.item.due))

    @property
    def overdue(self) -> bool:
        """Whether the opening has stood for its whole period by the route's clock."""
        due = self.due_at
        if due is None or self.now is None:
            return False
        return _moment(_iso(self.now)) >= due

    def next_up(self) -> str | None:
        """The single role above the owner in the declared chain, if any."""
        chain = self.escalation
        if not chain:
            return None
        if self.owner_role in chain:
            index = chain.index(self.owner_role)
            return chain[index + 1] if index + 1 < len(chain) else None
        return chain[0]

    def escalated_copy(self) -> "RoutedPass":
        """The *same* identity, labelled for the next role up the chain."""
        return replace(self, escalated_from=self.owner_role)

    def to_dict(self) -> dict[str, Any]:
        """The record's plain projection: the queue's own fields, and the route's."""
        opened = self.opened_at
        due = self.due_at
        return {
            "identity": list(self.identity),
            "obligation_id": self.obligation_id,
            "signal_id": self.signal_id,
            "scope": self.scope,
            "subject": self.item.pack,
            "owner_role": self.owner_role,
            "action": self.action,
            "opened_at": opened.isoformat() if opened else None,
            "due_at": due.isoformat() if due else None,
            "due_basis": "declared",
            "elapsed_opportunities": None,
            "served_slots": None,
            "overdue": self.overdue,
            "escalated_from": self.escalated_from,
            "escalation": list(self.escalation),
            "evidence": list(self.evidence),
            "coverage": "complete",
        }


@dataclass(frozen=True)
class RoutedQueue:
    """One route of the durable queue: the open passes, one record per identity."""

    entries: tuple[RoutedPass, ...] = ()
    now: datetime | None = None

    def __post_init__(self):
        object.__setattr__(self, "entries", tuple(self.entries))

    def counts_by_owner(self) -> Mapping[str, int]:
        """How many identities each role owes."""
        counts: dict[str, int] = {}
        for entry in self.entries:
            counts[entry.owner_role] = counts.get(entry.owner_role, 0) + 1
        return counts

    def for_scope(self, scope: str | None = None) -> tuple[RoutedPass, ...]:
        """The records inside one span (``None`` is every record)."""
        if scope is None:
            return self.entries
        return tuple(entry for entry in self.entries if entry.scope == scope)

    def for_role(self, role: str, scope: str | None = None) -> tuple[RoutedPass, ...]:
        """One role's queue: its own obligations plus its overdue escalations."""
        result = []
        for entry in self.for_scope(scope):
            if entry.owner_role == role:
                result.append(entry)
            elif entry.overdue and entry.next_up() == role:
                result.append(entry.escalated_copy())
        return tuple(result)

    def escalations(self) -> tuple[RoutedPass, ...]:
        """Every escalation copy this route raises, grouped by the role that sees it."""
        roles = sorted({role for role in (e.next_up() for e in self.entries) if role})
        return tuple(copy for role in roles for copy in self.for_role(role)
                     if copy.escalated_from)


def route_adaptation_queue(queue: Queue, *, scope: str = DEFAULT_SCOPE, line=None,
                           session=None, escalation=None, lease=None, wake=None,
                           now: Any = None) -> RoutedQueue:
    """Route the durable queue to exactly one owner per identity.

    ``queue`` is *this* module's durable record, and the route adds **no second
    queue and no scheduler**: the period that makes an obligation due is the
    declared ``due`` rule read through the due core, and nothing here ticks or
    wakes. A declined or superseded pass owes nothing, so only the queue's open
    records (:meth:`Queue.open`) route at all.

    Every reader is an injected port, so the route reads no workspace and no
    runtime of its own: ``line``/``session`` resolve a role's board and session
    from the comms projection and ``escalation`` its declared chain, while
    ``lease``/``wake`` observe the runtime (see :func:`runtime_lease_readers`).
    An owner that already holds a live lease is being worked, so its obligation
    carries no chain and :meth:`RoutedQueue.for_role` therefore raises no copy for
    it, and a wake observation is carried as evidence.

    Escalation is **per cause**: only the winning cause escalates, and only while
    the durable record lists it in ``escalated`` — a set — so the same cause never
    escalates twice and a repeated read is identical.
    """
    moment = _moment(_iso(now if now is not None else datetime.now(timezone.utc)))
    place = canonical_scope(scope)
    entries = []
    for item in queue.open():
        evidence = []
        if callable(line):
            resolved = line(item.role, ESCALATION_PURPOSE)
            if resolved:
                evidence.append(f"line:{resolved}")
        if callable(session):
            resolved = session(item.role)
            if resolved:
                evidence.append(f"session:{resolved}")
        held = lease(item.role, place) if callable(lease) else None
        observed = wake(item.role, place) if callable(wake) else None
        if observed is not None:
            evidence.append(f"wake:{observed}")
        cause = winning_cause(item.causes)
        escalating = bool(cause) and cause in item.escalated and held is None
        chain = tuple(str(role) for role in (
            escalation(item.role) if escalating and callable(escalation) else ()))
        entries.append(RoutedPass(
            item, place, moment, chain, tuple(evidence), None))
    ordered = tuple(sorted(entries, key=lambda e: (
        str(e.owner_role), str(e.scope), e.obligation_id)))
    return RoutedQueue(ordered, moment)


# -- §6/§15: the per-pass decline, the one legal skip ---------------------- #

def decline_pass(root: str | Path, shard: Shard, *, authority: str) -> Path:
    """Record the only legal skip: a shard in state ``declined`` with its authority.

    A decline is *visible*: it is a tracked ``.otto/provenance/`` shard, a queue
    advance can never drop it, and nothing silently returns the pass to work —
    only :func:`reopen_pass` (``declined --reopen--> selected``) ends it. An
    empty authority is refused, because a skip names who authorized it, and an
    illegal transition is refused by the closed state machine.
    """
    if not str(authority).strip():
        raise AdaptationRefused(
            "decline-authority",
            f"{shard.pack}/{shard.semantic}: a decline names the owner authority "
            "that authorized the skip")
    declined = replace(shard, state=advance(shard.state, "decline"),
                       approval=str(authority), digest="")
    return write_shard(root, declined)


def reopen_pass(root: str | Path, pack: str, semantic: str) -> Shard:
    """Reopen a pass: ``declined``/``applied``/``retiring`` ``--reopen--> selected``.

    The reopened pass is due again, and its next queue opening starts a fresh
    clock (the durable clock belongs to an *opening*, not to the pass).
    """
    shard = load_shard(root, pack, semantic)
    reopened = replace(shard, state=advance(shard.state, "reopen"),
                       triggers=("reopen",), digest="")
    write_shard(root, reopened)
    return reopened


def declined_passes(root: str | Path) -> tuple[Shard, ...]:
    """Every pass currently declined: the skips that stay visible.

    A shard whose bytes do not match its digest, or that binds no trusted state,
    is refused rather than skipped, so a decline can never be hidden by
    corruption.
    """
    directory = Path(root) / PROVENANCE_ROOT
    found = []
    for pack_dir in sorted(p for p in directory.glob("*") if p.is_dir()):
        for path in sorted(pack_dir.glob("*.toml")):
            shard = verify_shard(parse_shard(path.read_text(encoding="utf-8")))
            if shard.state == "declined":
                found.append(shard)
    return tuple(sorted(found, key=lambda s: (s.pack, s.semantic)))
