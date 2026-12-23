"""``otto.inventory`` — the pure, order-independent N-origin composer (PK-5a).

One composition over the selected packs of every origin (``wheel``, ``git``
and ``local``), implementing the thin ``Inventory`` protocol the contract
freezes (§7). Given the packs a workspace selected — already loaded through
:func:`otto.pack_manifest.load_pack` and resolved by selection (``PK-4a``) —
:func:`compose` returns an :class:`Inventory` that answers:

* ``packs()`` — the selected packs as :class:`PackRef`, sorted by ``(kind, id)``;
* ``contributions(capability)`` — the active contributions of one capability,
  sorted by ``(pack, kind, id)``;
* ``binding(pack, id)`` — the pack's declared binding question;
* ``digest()`` — a stable digest of the composition;
* ``refusals()`` — every closed-surface refusal as a ``(site, code, detail)``
  triple. **Empty is the only pass**: a caller MUST NOT write anything derived
  from an inventory whose refusals are non-empty, and
  :meth:`Inventory.require_composable` raises on exactly that condition.

The composer is *pure*: it reads no file, spawns nothing, makes no LLM call and
no network fetch, and it never re-enters itself from a reader. Declaration
order — of ``[[packs]]``, of contributions inside a pack, of ``select`` — can
change neither the digest nor the refusal set, because every output is sorted
before it is returned or hashed. The workspace's ``local`` layer therefore
"composes last" only in the sense that it can never *override*: a ``local``
pack that reuses a public name is a collision like any other (contract §3).

Refusal site: this module is the ``inventory.py`` site of contract §14
(*public-name collision*), plus the composition-time refusals below. Selection
resolution that needs the host template (``applies_to``,
``requires.capabilities``) stays with ``otto/config.py`` (``PK-4a``).

* ``name-collision``     — two entries declare one public ``(kind, id)``
* ``duplicate-pack``     — one pack id selected twice
* ``wildcard-select``    — ``select = ["*"]`` (no wildcards, contract §3)
* ``unknown-select``     — ``select`` names an id the pack never contributes
* ``origin``             — an origin outside ``wheel | git | local``
* ``contribution-id``    — a contribution with no usable ``id``
* ``unmet-requires`` / ``incompatible-requires`` — from
  :func:`otto.pack_manifest.resolve_requires`, never auto-activated
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable, Mapping
import hashlib
import json

from .outcomes import Refused
from .pack_manifest import BindingDecl, PackManifest, PackRefusal, resolve_requires

__all__ = [
    "SITE",
    "ORIGINS",
    "PACK_KIND",
    "InventoryRefused",
    "PackSelection",
    "PackRef",
    "Contribution",
    "Inventory",
    "compose",
]

#: The one refusal site this module owns (contract §14).
SITE = "otto/inventory.py"

#: The closed origin set (contract §3).
ORIGINS = ("wheel", "git", "local")

#: ``PackRef.kind`` — every selected pack is one ``pack``; the field is carried
#: because the frozen contract sorts by ``(kind, id)``.
PACK_KIND = "pack"

#: The key that names an entry in an array-form contribution, by capability.
#: ``extensions`` are named by their ``step`` (contract §10); every other array
#: entry by ``id``.
_NAME_KEY = {"extensions": "step"}


class InventoryRefused(Refused):
    """A composition refused as a whole; carries every refusal triple."""

    site = SITE

    def __init__(self, refusals: tuple[PackRefusal, ...]) -> None:
        self.refusals = tuple(refusals)
        detail = "; ".join(f"{r.code}: {r.detail}" for r in self.refusals)
        super().__init__("composition", detail, site=SITE)


@dataclass(frozen=True)
class PackSelection:
    """One resolved ``[[packs]]`` entry handed to the composer.

    ``version`` is the pack's own version string (the wheel's release version,
    a git ``commit``, or the workspace's ``local`` stamp); ``digest`` is
    :func:`otto.pack_manifest.pack_digest` of the vendored tree. ``select``
    narrows the pack's contributions to the named ids; empty means all of them.
    """

    manifest: PackManifest
    origin: str
    version: str
    digest: str
    select: tuple[str, ...] = ()


@dataclass(frozen=True, order=True)
class PackRef:
    """A selected pack: ``(kind, id, origin, version, digest)`` (contract §7)."""

    kind: str
    id: str
    origin: str
    version: str
    digest: str


@dataclass(frozen=True, order=True)
class Contribution:
    """One active contribution: ``(pack, kind, id, source)`` (contract §7).

    ``kind`` is the capability key in ``pack.toml`` (``roles``, ``checks``, …);
    ``source`` is the entry's own ``source`` path when it declares one, else its
    address inside the manifest.
    """

    pack: str
    kind: str
    id: str
    source: str


class Inventory:
    """The composed, immutable, order-independent view over the selected packs."""

    __slots__ = ("_packs", "_contributions", "_bindings", "_refusals", "_digest")

    def __init__(self, packs: tuple[PackRef, ...],
                 contributions: tuple[Contribution, ...],
                 bindings: Mapping[tuple[str, str], BindingDecl],
                 refusals: tuple[PackRefusal, ...]) -> None:
        self._packs = packs
        self._contributions = contributions
        self._bindings = dict(bindings)
        self._refusals = refusals
        self._digest = _digest(packs, contributions, self._bindings)

    def packs(self) -> tuple[PackRef, ...]:
        """Selected packs, sorted by ``(kind, id)``."""
        return self._packs

    def contributions(self, capability: str) -> tuple[Contribution, ...]:
        """Active contributions of one capability, sorted by ``(pack, kind, id)``."""
        return tuple(c for c in self._contributions if c.kind == capability)

    def binding(self, pack: str, binding_id: str) -> BindingDecl | None:
        """The pack's declared question; the answer lives in ``bindings/<pack>/``."""
        return self._bindings.get((pack, binding_id))

    def digest(self) -> str:
        """Stable digest of the composition. Order-independent."""
        return self._digest

    def refusals(self) -> tuple[PackRefusal, ...]:
        """Every closed-surface refusal, sorted. Empty is the only pass."""
        return self._refusals

    def require_composable(self) -> "Inventory":
        """Return ``self`` when there is no refusal; raise before any write otherwise."""
        if self._refusals:
            raise InventoryRefused(self._refusals)
        return self


def compose(selections: Iterable[PackSelection], *,
            core: Iterable[tuple[str, str]] = ()) -> Inventory:
    """Compose the selected packs into one order-independent :class:`Inventory`.

    ``core`` is the set of public ``(kind, id)`` names Otto itself owns, so a
    pack that reuses one is refused rather than shadowing it. The result is the
    same for any permutation of ``selections``.
    """
    selections = tuple(selections)
    refusals: list[PackRefusal] = []

    def refuse(code: str, detail: str) -> None:
        refusals.append(PackRefusal(SITE, code, detail))

    packs: list[PackRef] = []
    for sel in selections:
        if sel.origin not in ORIGINS:
            refuse("origin", f"pack {sel.manifest.id}: origin {sel.origin!r} is not one of "
                             f"{', '.join(ORIGINS)}")
        packs.append(PackRef(PACK_KIND, sel.manifest.id, sel.origin, sel.version, sel.digest))

    by_id: dict[str, list[PackSelection]] = {}
    for sel in selections:
        by_id.setdefault(sel.manifest.id, []).append(sel)
    for pack_id, group in by_id.items():
        if len(group) > 1:
            origins = ", ".join(sorted(f"{s.origin}@{s.version}" for s in group))
            refuse("duplicate-pack", f"pack {pack_id} selected more than once ({origins})")

    # ``requires.packs`` is checked against what is selected, never activated.
    # Two selections of one id (already refused above) resolve to the lowest
    # version string so the answer does not depend on declaration order.
    versions = {pack_id: min(s.version for s in group) for pack_id, group in by_id.items()}
    for sel in selections:
        refusals.extend(resolve_requires(sel.manifest, versions))

    contributions: list[Contribution] = []
    for sel in selections:
        contributions.extend(_activate(sel, refuse))

    owners: dict[tuple[str, str], list[str]] = {}
    for kind, name in core:
        owners.setdefault((kind, name), []).append("otto")
    for c in contributions:
        owners.setdefault((c.kind, c.id), []).append(c.pack)
    for (kind, name), who in owners.items():
        if len(who) > 1:
            refuse("name-collision",
                   f"name collision: {kind}.{name} declared by {', '.join(sorted(who))}")

    bindings = {(sel.manifest.id, b.id): b for sel in selections for b in sel.manifest.bindings}
    return Inventory(
        tuple(sorted(packs)),
        tuple(sorted(contributions)),
        bindings,
        tuple(sorted(set(refusals), key=lambda r: (r.site, r.code, r.detail))))


def _activate(sel: PackSelection, refuse) -> list[Contribution]:
    """The contributions one selection activates, refusing a malformed ``select``."""
    pack_id = sel.manifest.id
    declared = _declared(sel.manifest, refuse)
    names = {c.id for c in declared}
    chosen = tuple(sel.select)
    if "*" in chosen:
        refuse("wildcard-select", f"pack {pack_id}: select = [\"*\"]; name each id explicitly")
        return []
    unknown = sorted(set(chosen) - names)
    for name in unknown:
        refuse("unknown-select", f"pack {pack_id}: select names {name!r}, "
                                 "which the pack never contributes")
    if not chosen:
        return declared
    return [c for c in declared if c.id in set(chosen)]


def _declared(manifest: PackManifest, refuse) -> list[Contribution]:
    """Every contribution a manifest declares, before ``select`` narrows them."""
    found: list[Contribution] = []
    for kind, entry in manifest.contributes.items():
        name_key = _NAME_KEY.get(kind, "id")
        if isinstance(entry, list):
            items = [(item.get(name_key), item, index) for index, item in enumerate(entry)]
        else:
            items = [(key, body, key) for key, body in entry.items()]
        for name, body, where in items:
            if not isinstance(name, str) or not name:
                refuse("contribution-id",
                       f"pack {manifest.id}: contributes.{kind}[{where}] has no usable "
                       f"{name_key!r}")
                continue
            found.append(Contribution(manifest.id, kind, name, _source(manifest, kind, name, body)))
    return found


def _source(manifest: PackManifest, kind: str, name: str, body: Any) -> str:
    source = body.get("source") if isinstance(body, dict) else None
    if isinstance(source, str) and source:
        return source
    return f"pack.toml#contributes.{kind}.{name}"


def _digest(packs: tuple[PackRef, ...], contributions: tuple[Contribution, ...],
            bindings: Mapping[tuple[str, str], BindingDecl]) -> str:
    """Canonical digest over the already-sorted composition (refusals excluded)."""
    document = {
        "packs": [[p.kind, p.id, p.origin, p.version, p.digest] for p in packs],
        "contributions": [[c.pack, c.kind, c.id, c.source] for c in contributions],
        "bindings": [[pack, b.id, b.instructions, b.schema, b.proof]
                     for (pack, _), b in sorted(bindings.items())],
    }
    text = json.dumps(document, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
