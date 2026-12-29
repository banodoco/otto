"""Optional release train (MR-5).

One deliberately selected template, ``templates/release-train``, carries a
release whose change spans several repositories.  This module owns the three
invariants that template cannot express as prose:

* **A frozen manifest.**  ``freeze`` records one canonical manifest document
  and its SHA-256 digest; ``read_manifest`` re-reads it and refuses any later
  edit, because a digest that no longer matches its body is a rewritten
  manifest, not a re-read one.
* **Readiness with cycle rejection.**  ``ordering`` resolves the manifest's
  steps into one deterministic order, names what is ready, what is blocked and
  which unfinished steps more than one other unfinished step waits on
  (chokepoints).  A cyclic manifest is refused by :class:`CycleError`, from
  ``freeze`` as well as from every later read.
* **An owner approval gate.**  ``publish`` refuses until the manifest's owner
  has approved that exact frozen digest, and until every declared gate passes.

Composition
-----------
The train never re-implements the proofs it composes.  The manifest's
``graph`` digest names the frozen release graph of MR-2
(:mod:`otto.packs.delivery.release_graph`), which the ``release-graph`` gate resolves from the
configured remotes; MR-3 and MR-4 export their own gate as
``release_train_gate`` from ``otto.packs.delivery.landing_scope`` and
``otto.packs.delivery.consumer_contract``.  A declared gate with no installed implementation
is refused, never skipped: an unproved publication is not a publication.
"""
from __future__ import annotations

import hashlib
import importlib
import importlib.util
import json
import sys
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from . import release_graph
from .release_graph import GRAPH_VERSION, ReleaseGraphError

__all__ = [
    "TRAIN_VERSION",
    "MANIFEST_NAME",
    "GRAPH_GATE",
    "PACK_GATE",
    "SCOPE_GATE",
    "CONTRACT_GATE",
    "CORE_GATES",
    "DEFAULT_GATES",
    "ACTIVE",
    "RETIRING",
    "MILESTONE_HEADERS",
    "PackState",
    "ReleaseTrainError",
    "InvalidTrainError",
    "ManifestMutationError",
    "CycleError",
    "digest_of",
    "freeze",
    "dumps",
    "loads",
    "write_manifest",
    "read_manifest",
    "ordering",
    "release_graph_gate",
    "packs_adapted_gate",
    "adapted_packs",
    "pack_states",
    "milestone_rows",
    "insert_milestones",
    "publish",
    "GateResolution",
    "resolve_gate",
    "gate_problems",
    "available_gates",
]

# On-disk schema version for the frozen manifest document.
TRAIN_VERSION = 1

# The manifest is written beside the pack it governs.
MANIFEST_NAME = "manifest.json"

# The pre-publication gates the train composes.  ``release-graph`` is built
# here over MR-2, ``packs-adapted`` (PK-9b) joins the pack adaptation queue and
# the trust adapter, and ``repo-scope``/``consumer-contract`` are imported from
# the modules that own their proof.
GRAPH_GATE = "release-graph"
PACK_GATE = "packs-adapted"
SCOPE_GATE = "repo-scope"
CONTRACT_GATE = "consumer-contract"
# The gates the train builds itself.  Neither needs a provider module -- the
# "unimplemented default providers" MR-4 warns about are exactly the provider
# gates above -- so a train that declares only these resolves and publishes with
# no plugin installed.  A caller's ``gates=`` argument can add a gate or name a
# core gate again, but can never drop one.
CORE_GATES = (GRAPH_GATE, PACK_GATE)
DEFAULT_GATES = (GRAPH_GATE, SCOPE_GATE, CONTRACT_GATE)
PROVIDER_MODULES = {SCOPE_GATE: "otto.packs.delivery.landing_scope",
                    CONTRACT_GATE: "otto.packs.delivery.consumer_contract"}
PROVIDER_ATTRIBUTE = "release_train_gate"

# The two states a selected pack's adaptation is in, as the release gate reads
# them: an active pack (its passes are due or done) and a ``retiring`` pack whose
# spans are not yet unwound.
ACTIVE = "active"
RETIRING = "retiring"

# The one ``Milestone`` table ``templates/delivery/release.md`` authors.  The
# packaged preflight spells the same bar with a ``Gate`` first column
# (``otto.packs.delivery.delivery_guards.MILESTONES``); a test pins the two spellings together
# so the join cannot drift from the qualification reader.
MILESTONE_HEADERS = ("Milestone", "Claim", "Receiver", "Requirement")

APPROVED = "approved"

# A gate answers with the problems it found; an empty answer passes.  A gate
# receives the frozen manifest and the release graph document it names.
Gate = Callable[[Mapping, Mapping], Iterable[str]]


class ReleaseTrainError(Exception):
    """Base class for release-train failures."""


class InvalidTrainError(ReleaseTrainError, ValueError):
    """A release train is malformed; it must be repaired, not silently ignored."""


class ManifestMutationError(ReleaseTrainError, ValueError):
    """A frozen manifest no longer matches the digest it was frozen with."""


class CycleError(InvalidTrainError):
    """The manifest's steps depend on each other in a cycle."""


@dataclass(frozen=True)
class PackState:
    """One selected pack's adaptation state for a release (PK-9b).

    ``due`` names the outstanding rows of the one due matrix
    (:data:`otto.adaptations.TRIGGERS`) -- ``update``, ``base``, ``fact``,
    ``binding``, ``drift`` and ``missing-history`` are the ones a release waits
    on; ``state`` is the pass state machine's own (``active`` or ``retiring``);
    ``held`` marks a pass whose owner role holds a live runtime lease;
    ``trusted`` is the trust adapter's verdict for the pack's declared tools;
    and ``semantic`` marks a pack whose retirement needs the Semantic-PR engine
    ``PK-4b-semantic`` has not shipped.  Nothing here is a second queue, a
    scheduler or a trust model: every field is read from the layer that owns it.
    """

    pack: str
    state: str = ACTIVE
    due: tuple[str, ...] = ()
    held: bool = False
    trusted: bool = True
    semantic: bool = False
    #: ``False`` marks a pack whose *live* review inputs are stale or absent
    #: (PK-24): ``freeze``/``publish`` refuse it by name rather than publish a
    #: pack whose independent review no longer describes the tree.
    reviewed: bool = True

    def __post_init__(self):
        object.__setattr__(self, "due", tuple(str(trigger) for trigger in self.due))

    @property
    def retiring(self) -> bool:
        return self.state == RETIRING


def pack_state(value: object) -> PackState:
    """Coerce one manifest-recorded or caller-built pack state to :class:`PackState`.

    A caller may hand ``freeze``/``publish`` either the dataclass or the plain
    mapping a JSON reader produced, so the join never depends on which surface
    named the pack.
    """
    if isinstance(value, PackState):
        return value
    if not isinstance(value, Mapping):
        raise InvalidTrainError(f"pack state {value!r} is not a PackState or an object")
    pack = _text(value.get("pack"), "pack state pack")
    state = value.get("state", ACTIVE)
    if state not in (ACTIVE, RETIRING):
        raise InvalidTrainError(
            f"pack {pack!r} state {state!r} is not {ACTIVE!r} or {RETIRING!r}")
    due = value.get("due", ())
    if not isinstance(due, Sequence) or isinstance(due, (str, bytes)):
        raise InvalidTrainError(f"pack {pack!r} due must be an array of trigger names")
    return PackState(pack, state=state, due=tuple(due),
                     held=bool(value.get("held", False)),
                     trusted=bool(value.get("trusted", True)),
                     semantic=bool(value.get("semantic", False)),
                     reviewed=bool(value.get("reviewed", True)))


def _pack_states(packs: object) -> list[PackState]:
    """Every pack state, coerced once, ordered by pack id."""
    states = [pack_state(value) for value in packs or ()]
    seen: set[str] = set()
    for state in states:
        if state.pack in seen:
            raise InvalidTrainError(f"pack state repeats {state.pack!r}")
        seen.add(state.pack)
    return sorted(states, key=lambda state: state.pack)


def _retained_gates(declared: list[str], packs: Sequence[PackState]) -> list[str]:
    """``declared`` with the mandatory core gates retained, in a stable order.

    ``release-graph`` is retained on every train; ``packs-adapted`` is retained
    once the train covers a pack (a train that covers none owes no pack gate, so
    a workspace with no selected packs freezes byte-for-byte as it did before).
    A caller's ``gates=`` argument may name a core gate again or add provider
    gates, but never drop a core gate.
    """
    ordered = list(declared)
    for gate in CORE_GATES:
        if gate == PACK_GATE and not packs:
            continue
        if gate not in ordered:
            ordered.append(gate)
    return ordered


# -- the frozen document ------------------------------------------------------


def _canonical(body: Mapping) -> str:
    return json.dumps(body, sort_keys=True, indent=2, ensure_ascii=True) + "\n"


def digest_of(body: Mapping) -> str:
    """The SHA-256 of ``body``'s canonical serialisation."""
    return hashlib.sha256(_canonical(body).encode("utf-8")).hexdigest()


def _text(value: object, where: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise InvalidTrainError(f"{where} must be a nonempty string")
    return value


def _names(value: object, where: str) -> list[str]:
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
        raise InvalidTrainError(f"{where} must be an array of names")
    names = []
    for index, name in enumerate(value):
        name = _text(name, f"{where}[{index}]")
        if name in names:
            raise InvalidTrainError(f"{where} repeats {name!r}")
        names.append(name)
    return names


def _release_graph_document(text: object) -> dict:
    """Re-read a release graph document, refusing anything that is not one."""
    if not isinstance(text, str):
        raise InvalidTrainError("a release graph document must be text")
    try:
        document = release_graph.loads(text)
    except json.JSONDecodeError as exc:
        raise InvalidTrainError(f"not a release graph document: {exc}") from exc
    if not isinstance(document, dict) or document.get("version") != GRAPH_VERSION:
        raise InvalidTrainError("not a release graph document: unsupported version")
    if not isinstance(document.get("release"), str) or not document["release"].strip():
        raise InvalidTrainError("release graph document records no release")
    if not isinstance(document.get("repositories"), list) or not document["repositories"]:
        raise InvalidTrainError("release graph document records no repositories")
    return document


def _graph_digest(document: Mapping) -> str:
    """The digest of a graph document, independent of serialisation choices."""
    return digest_of(release_graph.loads(release_graph.dumps(document)))


def _steps(value: object) -> list[dict]:
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)) or not value:
        raise InvalidTrainError("a release train needs at least one step")
    steps, seen = [], set()
    for index, entry in enumerate(value):
        where = f"step #{index}"
        if not isinstance(entry, Mapping):
            raise InvalidTrainError(f"{where} is not an object")
        step_id = _text(entry.get("id"), f"{where} id")
        if step_id in seen:
            raise InvalidTrainError(f"duplicate step id: {step_id!r}")
        seen.add(step_id)
        steps.append({"id": step_id,
                      "repository": _text(entry.get("repository"),
                                          f"step {step_id!r} repository"),
                      "needs": _names(entry.get("needs", ()), f"step {step_id!r} needs")})
    for step in steps:
        for need in step["needs"]:
            if need == step["id"]:
                raise InvalidTrainError(f"step {step['id']!r} needs itself")
            if need not in seen:
                raise InvalidTrainError(f"step {step['id']!r} needs unknown step {need!r}")
    return steps


def freeze(train: str, graph_text: str, *, steps: Sequence[Mapping], owner: str,
           gates: Sequence[str] = DEFAULT_GATES,
           packs: Sequence[object] = (),
           reviewed: Iterable[str] | None = None) -> dict:
    """Record one train over ``graph_text`` as an immutable manifest.

    The release identity is read from the graph document itself, so the train
    keeps no second copy of it that can drift.  A cyclic set of steps is
    refused here, before anything is written, and so is a train that covers a
    pack whose adaptation is not finished (PK-9b): ``freeze`` refuses while any
    selected pass is due, held or retiring, or any selected pack's tool trust is
    missing, naming each pack.  A train that covers no pack carries no pack gate
    and freezes exactly as it did before.  ``reviewed`` is the pack ids whose
    **live** review inputs are current (PK-24); it is checked here as well as at
    ``publish``, so neither verb trusts the other's verdict.
    """
    train = _text(train, "train")
    owner = _text(owner, "owner")
    graph = _release_graph_document(graph_text)
    states = _pack_states(packs)
    declared = _names(gates, "gates")
    if not declared:
        raise InvalidTrainError("a release train declares at least one gate")
    declared = _retained_gates(declared, states)
    body = {"version": TRAIN_VERSION, "train": train, "owner": owner,
            "release": graph["release"], "graph": {"digest": _graph_digest(graph)},
            "steps": _steps(steps), "gates": declared}
    manifest = {**body, "digest": digest_of(body)}
    ordering(manifest)
    problems = packs_adapted_gate(manifest, graph, packs=states, reviewed=reviewed)
    if problems:
        raise InvalidTrainError(f"{PACK_GATE}: " + "; ".join(problems))
    return manifest


def dumps(manifest: Mapping) -> str:
    """Serialise a manifest canonically: sorted keys, stable separators."""
    return _canonical(manifest)


def loads(text: str) -> dict:
    """Parse a manifest document and prove it still matches its own digest."""
    try:
        manifest = json.loads(text)
    except json.JSONDecodeError as exc:
        raise InvalidTrainError(f"not a release train manifest: {exc}") from exc
    if not isinstance(manifest, dict) or manifest.get("version") != TRAIN_VERSION:
        raise InvalidTrainError(
            f"unsupported release train version: {manifest.get('version')!r}"
            if isinstance(manifest, dict) else "not a release train manifest")
    digest = manifest.get("digest")
    if not isinstance(digest, str) or not digest:
        raise InvalidTrainError("release train manifest records no digest")
    body = {key: value for key, value in manifest.items() if key != "digest"}
    if digest_of(body) != digest:
        raise ManifestMutationError(
            f"frozen manifest digest {digest} does not match its content "
            f"{digest_of(body)}; a frozen manifest is read, never rewritten")
    _text(manifest.get("train"), "train")
    _text(manifest.get("owner"), "owner")
    _text(manifest.get("release"), "release")
    graph = manifest.get("graph")
    if not isinstance(graph, Mapping) or not isinstance(graph.get("digest"), str):
        raise InvalidTrainError("release train manifest records no release graph digest")
    _names(manifest.get("gates"), "gates")
    manifest["steps"] = _steps(manifest.get("steps"))
    return manifest


def write_manifest(path: str | Path, manifest: Mapping) -> None:
    """Write ``manifest`` to ``path`` as canonical JSON."""
    Path(path).write_text(dumps(manifest), encoding="utf-8")


def read_manifest(path: str | Path) -> dict:
    """Re-read a frozen manifest from ``path``, refusing any later edit."""
    return loads(Path(path).read_text(encoding="utf-8"))


# -- readiness, chokepoints and cycles ----------------------------------------


def _cycle(steps: Sequence[Mapping], remaining: set[str]) -> str:
    """Name one real cycle among ``remaining``, deterministically."""
    needs = {step["id"]: [need for need in step["needs"] if need in remaining]
             for step in steps if step["id"] in remaining}
    path, seen = [], {}
    node = min(remaining)
    while node is not None and node not in seen:
        seen[node] = len(path)
        path.append(node)
        node = needs[node][0] if needs[node] else None
    if node is None:
        return " -> ".join(path)
    return " -> ".join([*path[seen[node]:], node])


def _topological(steps: Sequence[Mapping]) -> list[str]:
    """Kahn's algorithm in authored order, or :class:`CycleError`."""
    settled, order = set(), []
    while len(order) < len(steps):
        layer = [step["id"] for step in steps
                 if step["id"] not in settled and set(step["needs"]) <= settled]
        if not layer:
            raise CycleError(f"step dependency cycle: "
                             f"{_cycle(steps, {step['id'] for step in steps} - settled)}")
        order.extend(layer)
        settled.update(layer)
    return order


def ordering(manifest: Mapping, *, done: Iterable[str] = ()) -> dict:
    """Resolve one manifest's steps into order, readiness and chokepoints.

    ``done`` names the steps already complete.  ``ready`` holds the steps that
    can start now, ``blocked`` names each step's unfinished needs, and
    ``chokepoints`` holds the unfinished steps at least two other unfinished
    steps wait on -- the ones whose own completion gates the most of the train.
    """
    steps = _steps(manifest.get("steps"))
    done = {_text(item, "done") for item in done}
    known = {step["id"] for step in steps}
    unknown = done - known
    if unknown:
        raise InvalidTrainError(f"done names unknown step: {sorted(unknown)[0]!r}")

    needs = {step["id"]: list(step["needs"]) for step in steps}
    order = _topological(steps)
    blocked = {step["id"]: [need for need in needs[step["id"]] if need not in done]
               for step in steps
               if step["id"] not in done and any(need not in done for need in needs[step["id"]])}

    # Forward reachability, resolved from the sinks back so every dependency
    # set is final before the step that owns it is read.
    reach = {step["id"]: set() for step in steps}
    for step_id in reversed(order):
        for need in needs[step_id]:
            reach[need] |= reach[step_id] | {step_id}
    chokepoints = sorted(step_id for step_id in known - done
                         if len(reach[step_id] - done) > 1)

    return {"order": order,
            "ready": [step_id for step_id in order
                      if step_id not in done and not blocked.get(step_id)],
            "blocked": blocked,
            "chokepoints": chokepoints,
            "done": [step["id"] for step in steps if step["id"] in done]}


# -- publication --------------------------------------------------------------


def release_graph_gate(manifest: Mapping, graph: Mapping, *, local: Mapping | None = None
                       ) -> list[str]:
    """Resolve the frozen release graph from the remotes (MR-2's own reader)."""
    try:
        resolution = release_graph.resolve_graph(graph, local=local)
    except ReleaseGraphError as exc:
        return [f"release graph: {exc}"]
    return [f"{problem} (graph digest {manifest['graph']['digest'][:12]})"
            for problem in resolution["problems"]]


# -- the pack adaptation join (PK-9b) -----------------------------------------
#
# The ``packs-adapted`` core gate refuses a release while any selected pack's
# adaptation is unfinished, so "no release ships stale" (plan invariant 10).
# Every verdict it renders is read from the layer that owns it -- the one due
# matrix (otto/adaptations.py), the one pass state machine and the one trust
# adapter (otto/tool_runner.py) -- and nothing here keeps a second queue, a
# scheduler or a trust model.

#: The due-matrix rows a release waits on: every trigger but ``remove``, which
#: the retiring branch already refuses.  A test pins this to
#: :data:`otto.adaptations.TRIGGERS`, so the join cannot invent a second
#: trigger vocabulary.
RELEASE_TRIGGERS = ("select", "update", "base", "fact", "binding", "drift",
                    "missing-history")


def packs_adapted_gate(manifest: Mapping, graph: Mapping, *,
                       packs: Sequence[object] = (),
                       reviewed: Iterable[str] | None = None) -> list[str]:
    """The ``packs-adapted`` core gate: refuse a release over unadapted packs.

    ``packs`` is the released selection's adaptation state (:class:`PackState`
    values, or their plain mappings).  Each problem names the pack it refuses, so
    an operator sees exactly which pack owes work.  A gate over no packs passes
    vacuously -- a train that covers nothing has nothing to adapt.

    ``reviewed`` is the set of pack ids whose **live** review inputs are current
    (PK-24: ``otto.adaptations.reviewed_set`` read over the trusted tree by the
    caller that owns the reader).  It is the one comparison a release hold needs
    -- *active and retiring work alike* -- and it is checked here, in the gate,
    so ``freeze`` and ``publish`` each enforce it independently rather than one
    trusting the other's verdict.  ``None`` means the caller supplied no reviewed
    set, which is refused by name rather than read as agreement: a release that
    covers packs must say which of them an independent review has signed.
    """
    states = _pack_states(packs)
    reviewed_set = None if reviewed is None else frozenset(str(item) for item in reviewed)
    problems: list[str] = []
    if reviewed_set is not None:
        # A pack the release covers and an independent review has signed, but for
        # which no live pack state was supplied, is *omitted state*: the join
        # refuses it by name rather than passing vacuously over it.
        stated = {state.pack for state in states}
        problems.extend(
            f"{pack}: is in the reviewed set but supplies no pack state; the "
            "release cannot prove its active or retiring work"
            for pack in sorted(reviewed_set - stated))
    for state in states:
        if not state.reviewed:
            problems.append(f"{state.pack}: has no current independent review of "
                            "its live inputs")
        elif reviewed_set is None:
            # No reviewed set was supplied: *refused by name* rather than read as
            # agreement, because a release that covers packs must say which of
            # them an independent review has signed.
            problems.append(f"{state.pack}: no reviewed set was supplied; a release "
                            "that covers packs must say which of them an independent "
                            "review has signed")
        elif state.pack not in reviewed_set:
            problems.append(f"{state.pack}: is not in the reviewed set -- its live "
                            "review inputs are stale or absent")
        if state.retiring or state.semantic:
            problems.append(
                f"{state.pack}: is retiring and still owes Semantic adaptation; a "
                "pack whose spans are not unwound is refused until PK-4b-semantic "
                "exists")
        if state.due:
            problems.append(f"{state.pack}: is due ({', '.join(state.due)})")
        if state.held:
            problems.append(f"{state.pack}: is held by a live runtime lease")
        if not state.trusted:
            problems.append(f"{state.pack}: its declared tool is not trusted "
                            "(no ref-only .otto/trust.toml grant)")
    return problems


def adapted_packs(packs: Sequence[object]) -> tuple[str, ...]:
    """Exactly the packs a release may name as adapted: the ones the gate clears.

    This join carries no live reviewed set of its own, so each pack stands in for
    its own reviewed id: the review dimension is neutral here and a pack is
    decided by its recorded verdict (``PackState.reviewed``) and its other
    dimensions.  A *release* still supplies the live set through ``reviewed`` and
    refuses a pack it does not name (PK-24).
    """
    return tuple(state.pack for state in _pack_states(packs)
                 if not packs_adapted_gate({}, {}, packs=[state],
                                           reviewed=(state.pack,)))


def pack_states(root: str | Path, selection: Sequence[object] = (), *,
                raised: Iterable[object], trust: Callable[[object], bool],
                lease_store: object | None = None) -> tuple[PackState, ...]:
    """Assemble the released selection's release state from the layers that own it.

    ``selection`` is the resolved ``[[packs]]`` list (``otto.core.workspace.PackSelection``
    values, read by attribute).  The two verdicts this module's stratum may not
    read are **injected**, never imported: ``otto/release_train.py`` is a
    ``packs:delivery`` module, and ``philosophy §2`` forbids a pack reaching the
    ``application`` stratum (``tests/test_strata_dag.py`` ratchets that baseline
    down only) -- while the due queue and the trust step each have exactly one
    owner.

    * ``raised`` is the one queue the trusted tree raises for the selection, as
      :func:`otto.pack_cli._raised_obligations` returns it: its ``causes`` are the
      due-matrix rows, intersected here with :data:`RELEASE_TRIGGERS`, and its
      ``role`` is the owner the runtime lease is checked under.
    * ``trust(entry)`` is the application layer's own verdict for one selected
      pack, exactly the step ``otto tool`` honours
      (:func:`otto.pack_cli._trust_step` over the pack's declared tools).  A pack
      the workspace cannot read is ``False``, so it is refused by name rather
      than passed.

    Nothing here is a second queue, a scheduler or a trust model: the state
    machine is read from the pack's own tracked provenance shards through
    :mod:`otto.adaptations` (which verifies each shard's digest on load) and the
    hold verdict from :func:`otto.adaptations.runtime_lease_readers`.
    """
    root = Path(root)
    items = tuple(raised)
    states: list[PackState] = []
    for entry in selection:
        mine = tuple(item for item in items if getattr(item, "pack", None) == entry.id)
        due = tuple(sorted({cause for item in mine for cause in item.causes}
                           & set(RELEASE_TRIGGERS)))
        # A ``retiring`` pass owes no *due* row -- its ``remove`` trigger is not
        # in RELEASE_TRIGGERS -- so the state machine is read from the tracked
        # shards directly, never inferred from the due queue.
        retiring = RETIRING in _shard_states(root, entry.id).values()
        held = bool(_held_roles(mine, lease_store=lease_store))
        states.append(PackState(entry.id, state=RETIRING if retiring else ACTIVE,
                                due=due, held=held, trusted=bool(trust(entry)),
                                semantic=retiring))
    return tuple(sorted(states, key=lambda state: state.pack))


def _held_roles(raised: Sequence[object], *,
                lease_store: object | None = None) -> tuple[str, ...]:
    """The owner roles of ``raised`` that hold a live runtime lease right now.

    Reuses :func:`otto.adaptations.runtime_lease_readers`, the one runtime read
    model, exactly as ``otto packs status`` does: a role the runtime is already
    working is *held*, and a release may not freeze under it.
    """
    import time
    from ... import adaptations

    lease, _wake = adaptations.runtime_lease_readers(lease_store)
    if not callable(lease):  # no lease store: no role is held, nothing is invented
        return ()
    return tuple(sorted({item.role for item in raised
                         if lease(item.role, adaptations.DEFAULT_SCOPE) is not None}))


def _shard_states(root: Path, pack_id: str) -> dict[str, str]:
    """Each tracked provenance shard's recorded pass state, by pass name.

    Read through :mod:`otto.adaptations`, which verifies every shard's bytes
    against its digest on load, so a tampered shard is refused rather than read
    as a benign state.
    """
    from ... import adaptations

    directory = adaptations.shard_path(root, pack_id, "").parent
    if not directory.is_dir():
        return {}
    return {path.name[: -len(".toml")]:
            adaptations.load_shard(root, pack_id, path.name[: -len(".toml")]).state
            for path in sorted(directory.glob("*.toml"))}


def milestone_rows(packs: Sequence[object], *, milestone: str,
                   receiver: str) -> list[tuple[str, str, str, str]]:
    """One delivery ``Milestone`` row per *adapted* pack, sorted by pack id.

    The rows are the release Qualification bar: the release's own ``milestone``
    (its gate) claims each adapted pack, ``receiver`` is the accountable actor
    and the requirement is ``pass``.  A pack the gate refuses is never named --
    the table lists exactly what the release adapted.
    """
    return [(milestone, pack, receiver, "pass") for pack in adapted_packs(packs)]


def insert_milestones(record: str, rows: Sequence[Sequence[str]]) -> str:
    """Insert ``rows`` into the record's single ``Milestone`` table, mechanically.

    The table is located by its exact header (``templates/delivery/release.md``
    authors one) and every claim is written immediately below its separator, in
    claim order, so the table stays one contiguous claim table the qualification
    reader accepts and the same inputs always land the same bytes.  Insertion is
    idempotent: a claim already present is replaced, never duplicated, so a
    re-run is a no-op.  A record with no ``Milestone`` table, or more than one,
    is refused rather than guessed at.
    """
    from ...core.task_text import _cells, _separator

    lines = record.splitlines()
    located = [index for index in range(len(lines) - 1)
               if _cells(lines[index]) == MILESTONE_HEADERS
               and _separator(_cells(lines[index + 1]))]
    if len(located) != 1:
        raise InvalidTrainError(
            f"expected one {MILESTONE_HEADERS[0]!r} table in the release record, "
            f"found {len(located)}")
    start = located[0] + 2
    end = start
    claims: dict[str, tuple] = {}
    while end < len(lines):
        cells = _cells(lines[end])
        if (cells is None or len(cells) != len(MILESTONE_HEADERS)
                or _separator(cells) or cells == MILESTONE_HEADERS):
            break
        claims[cells[1]] = cells
        end += 1
    for row in rows:
        cells = tuple(str(cell) for cell in row)
        if len(cells) != len(MILESTONE_HEADERS):
            raise InvalidTrainError(
                f"milestone row {cells!r} does not fill {len(MILESTONE_HEADERS)} columns")
        claims[cells[1]] = cells
    table = ["| " + " | ".join(claims[claim]) + " |" for claim in sorted(claims)]
    tail = "\n" if record.endswith("\n") else ""
    return "\n".join([*lines[:start], *table, *lines[end:]]) + tail


@dataclass(frozen=True)
class GateResolution:
    """One gate name's resolution: its implementation, or why it is absent.

    ``status`` is ``installed`` (``gate`` is the callable), or one of the three
    non-installed cases: ``unselected`` (explicit nonselection — the only case a
    caller may skip), ``missing`` (selected, but no module implements it) and
    ``broken`` (selected and present, but exporting no callable gate). A
    present-but-broken proof is never a silent pass.
    """
    name: str
    status: str
    gate: Gate | None = None
    detail: str = ""

    @property
    def installed(self) -> bool:
        return self.status == "installed"

    @property
    def may_skip(self) -> bool:
        return self.status == "unselected"

    def to_dict(self) -> dict:
        return {"name": self.name, "status": self.status, "detail": self.detail}


def available_gates() -> tuple[str, ...]:
    """The gate names this deployment can resolve: the core gates and the providers."""
    return (*CORE_GATES, *sorted(PROVIDER_MODULES))


def resolve_gate(name: str, *, selected: bool = True) -> GateResolution:
    """Resolve one gate name to its implementation, distinguishing three cases.

    Only ``selected=False`` — explicit nonselection — may be skipped. A selected
    gate is resolved to a callable, or refused as ``missing`` (its module is not
    installed) or ``broken`` (its module is present but exports no callable
    gate). The two are kept apart precisely so an ``ImportError`` can never
    silently drop a required gate.
    """
    if not selected:
        return GateResolution(name, "unselected")
    module_name = PROVIDER_MODULES.get(name)
    if module_name is None:
        return GateResolution(name, "missing",
                              detail=f"no provider module is registered for {name!r}")
    present = module_name in sys.modules
    if not present:
        try:
            present = importlib.util.find_spec(module_name) is not None
        except (ImportError, ValueError):
            present = False
    if not present:
        return GateResolution(name, "missing",
                              detail=f"provider module {module_name!r} is not installed")
    try:
        module = importlib.import_module(module_name)
    except Exception as exc:
        return GateResolution(name, "broken",
                              detail=f"provider module {module_name!r} failed to import: {exc}")
    gate = getattr(module, PROVIDER_ATTRIBUTE, None)
    if not callable(gate):
        return GateResolution(name, "broken",
                              detail=f"provider module {module_name!r} exports no callable "
                                     f"{PROVIDER_ATTRIBUTE!r}")
    return GateResolution(name, "installed", gate=gate)


def gate_problems(name: str, manifest: Mapping, graph: Mapping, *,
                  gate: Gate | None = None, selected: bool = True,
                  resolution: "GateResolution | None" = None) -> tuple[dict, list[str]]:
    """Run one *already resolved* gate; return ``(verdict, problems)``.

    A caller that resolved the gate itself passes its :class:`GateResolution`,
    so the module is never imported twice for one publication: the case and its
    diagnostic are retained from the one resolution, never recomputed (a
    provider that raised ``ImportError`` once can never read as installed on a
    second attempt). An explicitly unselected gate is skipped — the only case a
    caller may skip — and a selected gate with no installed implementation
    refuses visibly with the manifest-declared message, before any write.
    """
    if resolution is None:
        resolution = (GateResolution(name, "installed", gate=gate) if callable(gate)
                      else resolve_gate(name, selected=selected))
    if resolution.status == "unselected":
        return ({"name": name, "ok": True, "case": "unselected",
                 "skipped": True, "problems": []}, [])
    if not resolution.installed:
        problem = (f"gate {name!r} is declared by the manifest but no "
                   f"implementation is installed")
        return ({"name": name, "ok": False, "case": resolution.status,
                 "problems": [problem]}, [problem])
    found = [str(problem) for problem in resolution.gate(manifest, graph)]
    return {"name": name, "ok": not found, "case": "installed", "problems": found}, found


def resolve_selected(name: str, local: Mapping | None, *,
                     packs: Sequence[object] = (),
                     reviewed: Iterable[str] | None = None) -> GateResolution:
    """Resolve one declared gate **once**: a core gate built here, else a provider.

    The two core gates are installed by construction, so neither can ever read
    as a missing or broken provider: ``release-graph`` is MR-2's reader and
    ``packs-adapted`` is the join above, bound to the released ``packs`` and the
    live ``reviewed`` set (PK-24).
    """
    if name == GRAPH_GATE:
        def gate(manifest: Mapping, graph: Mapping) -> Iterable[str]:
            return release_graph_gate(manifest, graph, local=local)
        return GateResolution(name, "installed", gate=gate)
    if name == PACK_GATE:
        def gate(manifest: Mapping, graph: Mapping) -> Iterable[str]:
            return packs_adapted_gate(manifest, graph, packs=packs, reviewed=reviewed)
        return GateResolution(name, "installed", gate=gate)
    return resolve_gate(name)


def _approval_problems(manifest: Mapping, approval: object) -> list[str]:
    """The owner approval gate: an approval of this exact frozen digest."""
    label = f"owner approval gate ({manifest['owner']})"
    if approval is None:
        return [f"{label}: publication requires the owner's approval of digest "
                f"{manifest['digest']}"]
    if not isinstance(approval, Mapping):
        return [f"{label}: approval must record decision, digest and actor"]
    problems = []
    decision = approval.get("decision")
    if not isinstance(decision, str) or decision.strip().lower() != APPROVED:
        problems.append(f"{label}: approval decision {decision!r} is not {APPROVED!r}")
    if approval.get("digest") != manifest["digest"]:
        problems.append(f"{label}: approval binds {approval.get('digest')!r}, "
                        f"not this frozen manifest {manifest['digest']}")
    actor = approval.get("actor")
    if not isinstance(actor, str) or actor != manifest["owner"]:
        problems.append(f"{label}: {actor!r} is not the manifest owner "
                        f"{manifest['owner']!r}")
    return problems


def publish(text: str, *, graph_text: str, gates: Mapping | None = None,
            approval: object = None, done: Iterable[str] = (),
            local: Mapping | None = None, packs: Sequence[object] = (),
            reviewed: Iterable[str] | None = None) -> dict:
    """Publish a frozen train, or refuse it with every reason why.

    The manifest is re-read and digest-verified from ``text``, the frozen graph
    ``text`` must be the one the manifest names, every step must be done, and
    every declared gate plus the owner approval gate must pass.  ``packs`` is the
    released selection's adaptation state, bound into the ``packs-adapted`` gate
    (:func:`pack_states`); a caller may replace that gate's implementation
    through ``gates`` but can never drop a declared gate from the manifest's own
    list.  ``reviewed`` is the live reviewed set (PK-24), re-checked here over
    the supplied ``packs`` rather than inherited from ``freeze``.  A refusal is a
    verdict, never an exception: the caller sees ``published`` false and the
    problems that refused it.
    """
    manifest = loads(text)
    graph = _release_graph_document(graph_text)
    problems: list[str] = []
    recorded = manifest["graph"]["digest"]
    supplied = _graph_digest(graph)
    if supplied != recorded:
        problems.append(f"the frozen manifest names release graph digest {recorded} "
                        f"but the supplied graph reads {supplied}")

    resolved = ordering(manifest, done=done)
    landed = set(resolved["done"])
    for step in manifest["steps"]:
        if step["id"] in landed:
            continue
        unmet = resolved["blocked"].get(step["id"])
        problems.append(f"step {step['id']!r} is not ready: needs {', '.join(unmet)}"
                        if unmet else f"step {step['id']!r} has not landed")

    overrides = dict(gates or {})
    verdicts = []
    # Every gate the manifest declares is selected and resolved exactly once: a
    # caller-supplied gate is already installed, and a provider module is
    # imported once for this publication. The one resolution's case and
    # diagnostic are retained, so a provider that fails its first import can
    # never read as installed on a second attempt and lose the refusal.
    for name in manifest["gates"]:
        override = overrides.get(name)
        resolution = (GateResolution(name, "installed", gate=override)
                      if callable(override) else resolve_selected(
                          name, local, packs=packs, reviewed=reviewed))
        verdict, _found = gate_problems(name, manifest, graph, resolution=resolution)
        verdicts.append(verdict)

    approval_problems = _approval_problems(manifest, approval)
    for verdict in verdicts:
        problems.extend(f"{verdict['name']}: {problem}" for problem in verdict["problems"])
    problems.extend(approval_problems)

    return {"train": manifest["train"], "release": manifest["release"],
            "digest": manifest["digest"], "owner": manifest["owner"],
            "order": resolved["order"], "ready": resolved["ready"],
            "chokepoints": resolved["chokepoints"],
            "gates": [*verdicts, {"name": "owner-approval", "ok": not approval_problems,
                                  "problems": approval_problems}],
            "problems": problems, "ok": not problems, "published": not problems}
