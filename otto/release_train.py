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
(:mod:`otto.release_graph`), which the ``release-graph`` gate resolves from the
configured remotes; MR-3 and MR-4 export their own gate as
``release_train_gate`` from ``otto.landing_scope`` and
``otto.consumer_contract``.  A declared gate with no installed implementation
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
    "SCOPE_GATE",
    "CONTRACT_GATE",
    "DEFAULT_GATES",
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

# The three pre-publication gates the train composes.  ``release-graph`` is
# built here over MR-2; the other two are imported from the module that owns
# their proof.
GRAPH_GATE = "release-graph"
SCOPE_GATE = "repo-scope"
CONTRACT_GATE = "consumer-contract"
DEFAULT_GATES = (GRAPH_GATE, SCOPE_GATE, CONTRACT_GATE)
PROVIDER_MODULES = {SCOPE_GATE: "otto.landing_scope",
                    CONTRACT_GATE: "otto.consumer_contract"}
PROVIDER_ATTRIBUTE = "release_train_gate"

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
           gates: Sequence[str] = DEFAULT_GATES) -> dict:
    """Record one train over ``graph_text`` as an immutable manifest.

    The release identity is read from the graph document itself, so the train
    keeps no second copy of it that can drift.  A cyclic set of steps is
    refused here, before anything is written.
    """
    train = _text(train, "train")
    owner = _text(owner, "owner")
    graph = _release_graph_document(graph_text)
    declared = _names(gates, "gates")
    if not declared:
        raise InvalidTrainError("a release train declares at least one gate")
    body = {"version": TRAIN_VERSION, "train": train, "owner": owner,
            "release": graph["release"], "graph": {"digest": _graph_digest(graph)},
            "steps": _steps(steps), "gates": declared}
    manifest = {**body, "digest": digest_of(body)}
    ordering(manifest)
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
    """The gate names this deployment can resolve: the graph gate and providers."""
    return (GRAPH_GATE, *sorted(PROVIDER_MODULES))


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


def resolve_selected(name: str, local: Mapping | None) -> GateResolution:
    """Resolve one declared gate **once**: the graph gate built here, else a provider."""
    if name == GRAPH_GATE:
        def gate(manifest: Mapping, graph: Mapping) -> Iterable[str]:
            return release_graph_gate(manifest, graph, local=local)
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
            local: Mapping | None = None) -> dict:
    """Publish a frozen train, or refuse it with every reason why.

    The manifest is re-read and digest-verified from ``text``, the frozen graph
    ``text`` must be the one the manifest names, every step must be done, and
    every declared gate plus the owner approval gate must pass.  A refusal is a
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
                      if callable(override) else resolve_selected(name, local))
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
