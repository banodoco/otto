"""Producer-consumer contract check (MR-4).

An artifact one repository *exports* is proved against every repository that
*consumes* it, before publication, so a producer cannot land a changed
exported shape its consumer cannot read.

The proof is per artifact and per name, never flattened: a name one producer
exports never licenses a read of a different producer's artifact, and a read
of a name the producer no longer exports is refused at its line, naming the
producer, the consumer, the artifact and the missing name.

The module is pure and workspace-neutral: the caller supplies the contract it
read, and every answer is fail-closed - an unreadable contract, a contract
naming no producer or no consumer, a consumer naming an exporter that exports
nothing, or a read of a name no longer exported is a refusal, never a pass.
Name comparison is set membership only; this module adds no matcher and no
second convention beside ``otto.packs.delivery.landing_scope``.
"""
from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from pathlib import Path

__all__ = [
    "ContractError",
    "prove_contract",
    "read_contract",
    "render_verdict",
    "resolve_consumers",
    "resolve_producers",
]


class ContractError(ValueError):
    """A contract that cannot be read as producer/consumer declarations."""


def _names(value: object, where: str) -> tuple[str, ...]:
    """Read a list of nonempty, unique exported names."""
    if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
        raise ContractError(f"{where} must be a list of names, not {type(value).__name__}")
    names: list[str] = []
    for index, name in enumerate(value):
        if not isinstance(name, str) or not name.strip():
            raise ContractError(f"{where}[{index}] must be a nonempty name")
        name = name.strip()
        if name in names:
            raise ContractError(f"{where} repeats {name!r}")
        names.append(name)
    return tuple(names)


def resolve_producers(declared) -> dict[str, dict[str, tuple[str, ...]]]:
    """Normalise the exported shapes: repository -> artifact -> exported names.

    Raises :class:`ContractError` for anything that is not a repository-keyed
    mapping of artifacts to nonempty exported names.
    """
    if not isinstance(declared, Mapping):
        raise ContractError("producers must be a mapping of repository to artifacts, "
                            f"not {type(declared).__name__}")
    producers: dict[str, dict[str, tuple[str, ...]]] = {}
    for repo, artifacts in declared.items():
        if not isinstance(repo, str) or not repo.strip():
            raise ContractError("producers must key every entry on a nonempty repository "
                                f"name, not {repo!r}")
        repo = repo.strip()
        if repo in producers:
            raise ContractError(f"producers names the repository {repo} more than once")
        if not isinstance(artifacts, Mapping):
            raise ContractError(f"producers[{repo}] must be a mapping of artifact to "
                                f"exported names, not {type(artifacts).__name__}")
        shapes: dict[str, tuple[str, ...]] = {}
        for artifact, names in artifacts.items():
            if not isinstance(artifact, str) or not artifact.strip():
                raise ContractError(f"producers[{repo}] must key every artifact on a "
                                    f"nonempty name, not {artifact!r}")
            artifact = artifact.strip()
            if artifact in shapes:
                raise ContractError(f"producers[{repo}] names the artifact {artifact} "
                                    "more than once")
            shapes[artifact] = _names(names, f"producers[{repo}][{artifact}]")
        producers[repo] = shapes
    return producers


def _read(repo: str, index: int, read: object) -> dict:
    where = f"consumers[{repo}][{index}]"
    if not isinstance(read, Mapping):
        raise ContractError(f"{where} must be an object naming producer, artifact and reads")
    producer, artifact = read.get("producer"), read.get("artifact")
    if not isinstance(producer, str) or not producer.strip():
        raise ContractError(f"{where} producer must be a nonempty repository name")
    if not isinstance(artifact, str) or not artifact.strip():
        raise ContractError(f"{where} artifact must be a nonempty artifact name")
    return {"producer": producer.strip(), "artifact": artifact.strip(),
            "reads": _names(read.get("reads"), f"{where} reads")}


def resolve_consumers(declared) -> dict[str, tuple[dict, ...]]:
    """Normalise the consumed shapes: repository -> the reads it declares.

    Raises :class:`ContractError` for anything that is not a repository-keyed
    mapping of read declarations.
    """
    if not isinstance(declared, Mapping):
        raise ContractError("consumers must be a mapping of repository to reads, "
                            f"not {type(declared).__name__}")
    consumers: dict[str, tuple[dict, ...]] = {}
    for repo, reads in declared.items():
        if not isinstance(repo, str) or not repo.strip():
            raise ContractError("consumers must key every entry on a nonempty repository "
                                f"name, not {repo!r}")
        repo = repo.strip()
        if repo in consumers:
            raise ContractError(f"consumers names the repository {repo} more than once")
        if isinstance(reads, (str, bytes)) or not isinstance(reads, Sequence):
            raise ContractError(f"consumers[{repo}] must be a list of reads, "
                                f"not {type(reads).__name__}")
        consumers[repo] = tuple(_read(repo, index, read) for index, read in enumerate(reads))
    return consumers


def prove_contract(declared) -> dict:
    """Prove every consuming repository's reads against the producer's exports.

    ``declared`` names, per repository, the artifacts it exports and the
    exported names each artifact carries, and, per consuming repository, the
    producer, artifact and names it reads. The result is ``compatible`` only
    when every read names a declared producer whose artifact still exports
    every name the consumer reads.

    Every unreadable or unsatisfied read is refused at its line - one refusal
    per offending read, carrying the consumer, the producer, the artifact and
    its 1-based position in that consumer's read list - so a refusal can be
    read at its line and names the repository it broke. A contract naming no
    producer or no consumer proves nothing and is refused.
    """
    unproved = {"compatible": False, "producers": [], "consumers": [],
                "refusals": [], "reasons": []}
    if not isinstance(declared, Mapping):
        return {**unproved, "reasons": ["the contract is unreadable: it must be a mapping"]}
    try:
        producers = resolve_producers(declared.get("producers", {}))
        consumers = resolve_consumers(declared.get("consumers", {}))
    except ContractError as error:
        return {**unproved, "reasons": [f"the contract is unreadable: {error}"]}
    refusals: list[dict] = []
    reasons: list[str] = []
    if not producers:
        reasons.append("the contract names no producer artifact: nothing is exported to prove")
    if not consumers:
        reasons.append("the contract names no consumer: nothing reads the exports to prove")
    for repo in sorted(consumers):
        for line, read in enumerate(consumers[repo], start=1):
            producer, artifact = read["producer"], read["artifact"]
            shapes = producers.get(producer)
            if shapes is None:
                reason = (f"{repo} line {line}: reads {artifact!r} from {producer!r}, "
                          "which exports nothing")
            elif artifact not in shapes:
                reason = (f"{repo} line {line}: reads {artifact!r}, which {producer!r} no "
                          "longer exports")
            else:
                exported = set(shapes[artifact])
                missing = [name for name in read["reads"] if name not in exported]
                if not missing:
                    continue
                reason = (f"{repo} line {line}: {producer!r} no longer exports "
                          f"{', '.join(missing)} from {artifact!r}")
            refusals.append({"consumer": repo, "producer": producer, "artifact": artifact,
                             "line": line, "reason": reason})
            reasons.append(reason)
    return {"compatible": not reasons, "producers": sorted(producers),
            "consumers": sorted(consumers), "refusals": refusals, "reasons": reasons}


def read_contract(path: str | Path) -> dict:
    """Read a contract declaration from ``path``, refusing anything unreadable."""
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ContractError(f"{path}: not a contract JSON document: {exc}") from exc


def render_verdict(verdict: Mapping) -> str:
    """Render a verdict as deterministic text: the pair, then every refusal."""
    if verdict["compatible"]:
        producers, consumers = verdict["producers"], verdict["consumers"]
        lines = [f"compatible: {len(producers)} producer(s), {len(consumers)} consumer(s)"]
        lines += [f"  {repo} exports" for repo in producers]
        lines += [f"  {repo} reads" for repo in consumers]
    else:
        lines = ["refused:"]
        lines += [f"  {reason}" for reason in verdict["reasons"]]
    return "\n".join(lines) + "\n"
