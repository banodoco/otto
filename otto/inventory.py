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

The composer is *pure*: :func:`compose` reads no file, spawns nothing, makes no
LLM call and no network fetch, and it never re-enters itself from a reader.
Declaration order — of ``[[packs]]``, of contributions inside a pack, of
``select`` — can change neither the digest nor the refusal set, because every
output is sorted before it is returned or hashed. The workspace's ``local``
layer therefore "composes last" only in the sense that it can never *override*:
a ``local`` pack that reuses a public name is a collision like any other
(contract §3).

Refusal site: this module is the ``inventory.py`` site of contract §14
(*public-name collision*), plus the composition-time refusals below. Selection
resolution that needs the host template (``applies_to``,
``requires.capabilities``) stays with ``otto/config.py`` (``PK-4a``).

:func:`resolve_pack` and :func:`compose_workspace` are the workspace entry
point over the composer (``PK-5b``): they resolve the workspace's ``[[packs]]``
entries and the bytes each names, then hand :func:`compose` the resolved
selections. They read the workspace's selections by attribute — the same
contract :func:`otto.pack_manifest.verify_selection` uses — so this engine
layer never imports the workspace layer. Only :func:`resolve_pack` reads the
pack bytes it resolves, before composition begins.

* ``name-collision``     — two entries declare one public ``(kind, id)``
* ``duplicate-pack``     — one pack id selected twice
* ``wildcard-select``    — ``select = ["*"]`` (no wildcards, contract §3)
* ``unknown-select``     — ``select`` names an id the pack never contributes
* ``origin``             — an origin outside ``wheel | git | local``
* ``contribution-id``    — a contribution with no usable ``id``
* ``manifest`` / ``symlink`` / ``requires`` / ``contributes`` — from
  :func:`otto.pack_manifest.load_pack`, raised by :func:`resolve_pack`
* ``identity`` / ``digest`` — a resolved pack's bytes disagree with the entry
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Mapping
import hashlib
import json

from . import __version__
from .core.resources import PACKS_ROOT
from .outcomes import Refused
from .pack_manifest import (BindingDecl, PackManifest, PackRefusal, PackRefused,
                            contribution_entries, contribution_name_key,
                            load_pack, pack_digest, resolve_requires)

__all__ = [
    "SITE",
    "ORIGINS",
    "PACK_KIND",
    "SELECT_SEPARATOR",
    "InventoryRefused",
    "PackSelection",
    "PackRef",
    "Contribution",
    "Inventory",
    "compose",
    "effective_items",
    "explicit_selection",
    "select_refusals",
    "ResolvedPack",
    "ComposedInventory",
    "resolve_pack",
    "compose_workspace",
    "wheel_default",
    "require_selected",
    "compose_roots",
    "activated_entries",
]

#: The one refusal site this module owns (contract §14).
SITE = "otto/inventory.py"

#: The closed origin set (contract §3).
ORIGINS = ("wheel", "git", "local")

#: ``PackRef.kind`` — every selected pack is one ``pack``; the field is carried
#: because the frozen contract sorts by ``(kind, id)``.
PACK_KIND = "pack"

#: The one separator that turns a bare ``select`` id into an unambiguous
#: ``kind:id`` pair when two kinds declare the same id (contract §11: "Persist
#: accepted contributions with unambiguous pack, kind and ID"). A bare id that
#: names more than one kind is refused rather than silently activating both.
SELECT_SEPARATOR = ":"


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


def _resolve(manifest: PackManifest, select: Iterable[str], refuse) -> set[tuple[str, str]]:
    """The ``(kind, id)`` contributions one ``select`` activates on one manifest.

    The **one** rule for what a selection means (contract §11), shared by the
    composer (:func:`_activate`) and the upgrade preview
    (:func:`otto.pack_cli.plan_update`), so a preview can never disagree with the
    installed inventory:

    - An **empty** ``select`` is the legacy all-selection: it activates every
      contribution the manifest declares ("If an omitted or empty selection meant
      all, preserve exactly that old set"). A workspace that never named its
      items keeps exactly the set it had.
    - A non-empty ``select`` names items by bare ``id`` or by unambiguous
      ``kind:id``.
    - A **wildcard**, a name the pack never contributes, and a bare id that names
      more than one kind are each **refused** by name — a new duty that shares a
      selected role's id can never silently ride in beside it.

    ``refuse(code, detail)`` collects the refusals, so a caller may pass a
    no-op to read the resolved set alone. Pure: it reads no bytes.
    """
    pack_id = manifest.id
    pairs = {(kind, ident) for kind, ident, _where in _declared_names(manifest)}
    chosen = tuple(select)
    if "*" in chosen:
        refuse("wildcard-select",
               f"pack {pack_id}: select = [\"*\"]; name each id explicitly")
        return set()
    if not chosen:
        return pairs
    by_id: dict[str, list[str]] = {}
    for kind, ident in pairs:
        by_id.setdefault(ident, []).append(kind)
    binding_ids = {binding.id for binding in manifest.bindings}
    wanted: set[tuple[str, str]] = set()
    for name in chosen:
        kind, separator, ident = name.partition(SELECT_SEPARATOR)
        if separator:
            if (kind, ident) in pairs:
                wanted.add((kind, ident))
            else:
                refuse("unknown-select", f"pack {pack_id}: select names {name!r}, "
                                         "which the pack never contributes")
            continue
        kinds = by_id.get(name, [])
        if not kinds:
            # A declared ``binding`` is activated by selecting the pack, never by
            # naming it (contract §9), so a ``select`` entry that names one is a
            # no-op rather than an unknown item.
            if name not in binding_ids:
                refuse("unknown-select", f"pack {pack_id}: select names {name!r}, "
                                         "which the pack never contributes")
        elif len(kinds) > 1:
            refuse("ambiguous-select",
                   f"pack {pack_id}: select {name!r} names {', '.join(sorted(kinds))}; "
                   f"select one by kind:id (for example {sorted(kinds)[0]}"
                   f"{SELECT_SEPARATOR}{name})")
        else:
            wanted.add((kinds[0], name))
    return wanted


def select_refusals(manifest: PackManifest,
                    select: Iterable[str] = ()) -> tuple[PackRefusal, ...]:
    """Every refusal one ``select`` list earns against one manifest (§11).

    The same rule :func:`_resolve` applies, surfaced for a reader that must
    report rather than compose — the upgrade preview refuses an ambiguous or
    unknown ``select`` at its own line instead of silently selecting nothing.
    Pure; reads no bytes.
    """
    refusals: list[PackRefusal] = []
    _resolve(manifest, select, lambda code, detail: refusals.append(PackRefusal(SITE, code, detail)))
    return tuple(refusals)


def effective_items(manifest: PackManifest,
                    select: Iterable[str] = ()) -> tuple[tuple[str, str], ...]:
    """The frozen ``(kind, id)`` set a selection activates on one manifest (§11).

    The one pure rule the composer and the upgrade preview both read, expressed
    as a set rather than a refusal list so a comparison of two revisions is a
    difference of two totals. It is :func:`_resolve`'s answer — an empty
    ``select`` therefore reports *every* declared contribution — with every
    declared ``binding`` added as ``("binding", id)``: bindings are activated by
    *selecting the pack* and are never named by ``select`` (contract §9), so
    "the previously effective bindings, including bindings coupled to selected
    contributions outside the old ID list" is what a caller sees rather than only
    the ``contributes.*`` items.

    Pure and total: a wildcard, an unknown name or a bare id that names more than
    one kind is left out rather than guessed (the composer refuses it by name),
    so the set never overstates what a composition activates.
    """
    pairs = _resolve(manifest, select, lambda code, detail: None)
    bindings = {("binding", declaration.id) for declaration in manifest.bindings}
    return tuple(sorted(pairs | bindings))


def explicit_selection(manifest: PackManifest) -> tuple[str, ...]:
    """The ``select`` ids that name *every* contribution a pack declares (§11).

    The frozen form of the legacy all-selection, written when a pack is added so
    the workspace persists the accepted contributions by pack, kind and ID
    (contract §11) instead of leaving ``select`` empty — an empty list is the
    all-selection, so a later pin move would activate whatever the pack grows.
    An id two kinds share is written ``kind:id``; any other id keeps its bare
    spelling, the form the contract's own examples use. Sorted, because
    declaration order is not meaning. Pure; reads no bytes.
    """
    pairs = [(kind, ident) for kind, ident, _where in _declared_names(manifest)]
    counts: dict[str, int] = {}
    for _kind, ident in pairs:
        counts[ident] = counts.get(ident, 0) + 1
    return tuple(sorted(
        ident if counts[ident] == 1 else f"{kind}{SELECT_SEPARATOR}{ident}"
        for kind, ident in pairs))


def _activate(sel: PackSelection, refuse) -> list[Contribution]:
    """The contributions one selection activates, refusing a malformed ``select``."""
    wanted = _resolve(sel.manifest, sel.select, refuse)
    return [c for c in _declared(sel.manifest, refuse) if (c.kind, c.id) in wanted]


def _declared_names(manifest: PackManifest) -> list[tuple[str, str, Any]]:
    """Every ``(kind, id, where)`` a manifest declares, without refusing."""
    found: list[tuple[str, str, Any]] = []
    for kind, entry in manifest.contributes.items():
        for name, _body, where in contribution_entries(kind, entry):
            if isinstance(name, str) and name:
                found.append((kind, name, where))
    return found


def _declared(manifest: PackManifest, refuse) -> list[Contribution]:
    """Every contribution a manifest declares, before ``select`` narrows them."""
    found: list[Contribution] = []
    for kind, entry in manifest.contributes.items():
        name_key = contribution_name_key(kind)
        for name, body, where in contribution_entries(kind, entry):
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


# --- PK-5b: the workspace entry point over the one composer ------------------
#
# Every reader that used to walk two roots — the wheel's own resources and the
# workspace — walks the composed layers instead: the wheel base, then each
# selected ``[[packs]]`` layer, then the workspace itself, whose ``local`` layer
# composes last. With no ``[[packs]]`` selected the layer list is exactly the
# wheel-plus-workspace pair, so the composed output is byte-identical to the
# two-root readers. Composition happens once, here; a reader only consumes the
# result and never re-enters the composer (contract §7).

#: The stable compose order of the origins: the wheel base, then vendored
#: ``git`` stacks, then the workspace's own ``local`` pack.
_ORIGIN_ORDER = {origin: index for index, origin in enumerate(ORIGINS)}


@dataclass(frozen=True)
class ResolvedPack:
    """One ``[[packs]]`` entry resolved to the bytes it names (PK-5b).

    ``manifest`` is the parsed ``pack.toml`` and its ``root`` is the pack
    directory; a reader iterates the resolved packs in compose order between
    the wheel base and the workspace's own ``local`` layer.
    """

    origin: str
    manifest: PackManifest
    version: str
    digest: str

    @property
    def id(self) -> str:
        return self.manifest.id

    @property
    def root(self) -> Path:
        return self.manifest.root

    @property
    def namespace(self) -> str:
        """The skill namespace this pack's guidance publishes under (PK-5b).

        A pack directory plays the workspace's ``source_root`` role, so its
        documents carry the pack's own namespace and pack-relative source path
        rather than the workspace's; a generated package from a pack layer must
        be validated against *this* identity, never the workspace's.
        """
        return f"{self.id}-"

    @property
    def source_root(self) -> Path:
        """The pack-relative guidance root, read exactly like the workspace's."""
        return Path(self.manifest.root.name)


@dataclass(frozen=True)
class ComposedInventory:
    """The one composed view a reader consumes (contract §7; PK-5b).

    ``inventory`` is the frozen protocol object (``packs``, ``contributions``,
    ``binding``, ``digest``, ``refusals``); ``packs`` is the ordered list of
    resolved pack layers *between* the wheel base and the workspace ``local``
    layer, so every reader iterates ``wheel → packs → workspace`` with the
    local layer composing last. A reader never composes, so the caller that
    builds this object is the only writer of the one composition.
    """

    inventory: Inventory
    packs: tuple[ResolvedPack, ...]

    def require_composable(self) -> "ComposedInventory":
        """Return ``self`` unless composition refused; raise before any write."""
        self.inventory.require_composable()
        return self

    def contributions(self, pack_id: str,
                      capability: str | None = None) -> tuple[Contribution, ...]:
        """The contributions one selected pack has activated (PK-5b).

        ``capability`` narrows to one ``contributes.*`` key (``roles``,
        ``workstreams``, ``templates``, ...); without it, every key the pack
        declares. A reader exposes exactly these, so ``[[packs]].select`` decides
        what a pack contributes rather than the pack's own tree: an item the pack
        never declared — or one it deselected — is not data the pack activated
        (contract §3, decision 2).
        """
        manifest = next((pack.manifest for pack in self.packs if pack.id == pack_id), None)
        if manifest is None:
            return ()
        keys = (capability,) if capability is not None else tuple(manifest.contributes)
        return tuple(c for key in keys for c in self.inventory.contributions(key)
                     if c.pack == pack_id)


def _wheel_pack_root(package_root: Path, pack_id: str, wheel_packs_root: Path) -> Path:
    """The directory one ``wheel`` pack's bytes live under — one resolver, two homes.

    The four first-party families ship *beside the modules*
    (``otto/packs/<id>``, :data:`otto.core.resources.PACKS_ROOT`) in a checkout
    and in an installed wheel alike, because the wheel keeps ``otto.packs``
    package data where the modules are. That is the release's own location, so
    it wins; the caller's asset root (``<package_root>/packs/<id>``, the
    checkout's authored ``packs/`` collection) stays reachable as the fallback,
    so no existing pack moves and this stays one resolver rather than two.
    """
    shipped = wheel_packs_root / pack_id
    pack_root = shipped
    if not shipped.exists() and not shipped.is_symlink():
        pack_root = package_root / "packs" / pack_id
    if pack_root.is_symlink():
        raise PackRefused("symlink", f"{pack_id}: wheel pack directory is a symlink")
    return pack_root


def resolve_pack(root: Path | str, selection: Any, *,
                 package_root: Path | None = None,
                 wheel_packs_root: Path | None = None) -> ResolvedPack:
    """Resolve one ``[[packs]]`` entry to the pack directory it names.

    ``selection`` is an ``otto.core.workspace.PackSelection``, read by attribute so this
    engine layer never imports the workspace layer. A ``wheel`` pack's bytes are
    pinned by Otto's own release and live under ``otto/packs/<id>`` beside this
    module's package — ``<package_root>/packs/<id>`` is the fallback for the
    checkout's authored collection (:func:`_wheel_pack_root`) — so a caller
    names the Otto asset root and can also supply the colocated packs from a prior
    package via ``wheel_packs_root``. A ``git`` or ``local`` pack's bytes are
    vendored under its recorded workspace-relative path. The tree is loaded and (for a
    ``git`` pack) digest-verified here, so a missing, malformed or tampered pack
    is refused by name rather than composing silently.
    """
    root = Path(root)
    if selection.origin == "wheel":
        if package_root is None:
            raise PackRefused("origin", f"{selection.id}: a wheel pack needs the "
                                       "Otto package root to resolve against")
        pack_root = _wheel_pack_root(Path(package_root), selection.id, wheel_packs_root or PACKS_ROOT)
        version = __version__
    else:
        pack_root = root / selection.vendor
        version = selection.commit or "local"
    manifest = load_pack(pack_root)
    if manifest.id != selection.id:
        raise PackRefused("identity",
                          f"{selection.id}: pack.toml declares id {manifest.id!r}")
    digest = pack_digest(pack_root)
    if selection.origin == "git" and digest != selection.sha256:
        raise PackRefused("digest", f"{selection.id}: vendored bytes hash to "
                                    f"{digest}, recorded {selection.sha256}")
    return ResolvedPack(selection.origin, manifest, version, digest)


def compose_workspace(root: Path | str, workspace: Any, *,
                      package_root: Path | None = None,
                      wheel_packs_root: Path | None = None,
                      core: Iterable[tuple[str, str]] = ()) -> ComposedInventory:
    """Compose the workspace's ``[[packs]]`` into the one reader inventory.

    ``workspace`` is an ``otto.config.Workspace``, read by attribute like
    ``selection`` above. ``core`` is the set of public ``(kind, id)`` names Otto
    itself owns, so a pack that reuses one is refused rather than shadowing it.
    The result is declaration-order independent: a reversed ``[[packs]]`` list
    yields the same layers, the same digest and the same refusal set.
    """
    root = Path(root)
    pairs = [(resolve_pack(root, entry, package_root=package_root,
                           wheel_packs_root=wheel_packs_root), entry.select)
             for entry in workspace.config.packs]
    pairs.sort(key=lambda item: (_ORIGIN_ORDER[item[0].origin], item[0].id))
    selections = tuple(
        PackSelection(pack.manifest, pack.origin, pack.version, pack.digest, select)
        for pack, select in pairs)
    return ComposedInventory(compose(selections, core=tuple(core)),
                             tuple(pack for pack, _ in pairs))


def wheel_default(wheel_packs_root: Path | None = None) -> ComposedInventory:
    """The default selection: every pack the wheel ships, composed once.

    This is the one reader of the shipped packs. The wheel's own packs are the
    base every workspace starts from, so a reader that needs the shipped
    vocabulary or catalogue (:func:`role_entries`, the template catalogue) takes
    it from here instead of walking ``otto/packs`` and parsing manifests itself.
    The wheel is identified by the release version, so no tree digest is
    computed for the base. A symlinked pack directory, a malformed manifest or a
    public-name collision refuses the whole selection.
    """
    roots = sorted((wheel_packs_root or PACKS_ROOT).glob("*/"))
    for root in roots:
        if root.is_symlink():
            raise PackRefused("symlink", f"{root.name}: wheel pack directory is a symlink")
    packs = tuple(ResolvedPack("wheel", load_pack(root), __version__, "") for root in roots)
    selections = tuple(PackSelection(pack.manifest, pack.origin, pack.version, pack.digest)
                       for pack in packs)
    return ComposedInventory(compose(selections), packs).require_composable()


def compose_roots(roots: Iterable[Path | str]) -> ComposedInventory:
    """Compose pack directories a caller names as one unfiltered ``local`` selection.

    For a caller that holds directories rather than a workspace's ``[[packs]]``:
    each is loaded through the one loader and composed with the same refusals,
    but only a workspace composition (:func:`compose_workspace`) carries item
    filters. The result is not required to be composable; the caller decides.
    """
    resolved = tuple(ResolvedPack("local", load_pack(Path(root).resolve()), "local",
                                  pack_digest(Path(root).resolve())) for root in roots)
    selections = tuple(PackSelection(pack.manifest, pack.origin, pack.version, pack.digest)
                       for pack in resolved)
    return ComposedInventory(compose(selections), resolved)


def activated_entries(composed: ComposedInventory, capability: str
                       ) -> list[tuple[str, Any, Any, str]]:
    """The ``(pack id, name, body, where)`` of every activated ``capability`` entry.

    Entries come back in each pack's declaration order, narrowed to the ids the
    composition activated (so a ``select`` that leaves one out also leaves it
    out here) and ordered by the composition's own pack order. The composition
    must already be composable, so a conflicting public name is refused before
    any entry is read, never overwritten by a later one.
    """
    composed.require_composable()
    active = {(c.pack, c.id) for c in composed.inventory.contributions(capability)}
    rows: list[tuple[str, Any, Any, str]] = []
    for pack in composed.packs:
        declaration = pack.manifest.contributes.get(capability)
        if declaration is None:
            continue
        for name, body, where in contribution_entries(capability, declaration):
            if (pack.id, name) in active:
                rows.append((pack.id, name, body, f"{pack.root.name}/pack.toml "
                                                  f"contributes.{capability}.{where}"))
    return rows


def require_selected(pack_id: str, wheel_packs_root: Path | None = None) -> None:
    """Refuse to activate a first-party provider the default selection does not hold.

    Selection and activation are one path: a provider module is imported only
    for a pack the one default selection (:func:`wheel_default`) contains, so a
    wheel without the pack, or a process that never selected it, imports none of
    its code. Raises :class:`PackRefused` (``selection``) otherwise.
    """
    if pack_id not in {pack.id for pack in wheel_default(wheel_packs_root).packs}:
        raise PackRefused("selection", f"{pack_id}: not in the effective selection; "
                                       "its provider is not activated")
