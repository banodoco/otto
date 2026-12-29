"""``otto.pack_manifest`` — the pure ``pack.toml`` data layer (PK-3).

One pack carries one ``pack.toml`` whose schema is **closed** (contract §2).
This module parses that manifest, refuses a malformed or unsafe pack and
computes the pack digest. It is *pure*: importing it and loading a pack makes
zero LLM calls, zero network fetches and zero subprocess spawns, and the loader
never re-enters composition.

Later cards own the layers above this one: selection and vendoring
(``PK-4a``), the order-independent composer and its collision refusal
(``PK-5a``) and execution authority (``PK-7``). ``requires.packs`` is
*resolved and checked* here, by :func:`resolve_requires`, and is **never
auto-activated** — a declared dependency is data, not a second selection.

Refusal sites (contract §14 — this module is the ``pack_manifest.py`` site):

* unknown ``pack.toml`` key                — :func:`load_pack` (``unknown-key``)
* symlink in the pack tree                 — :func:`load_pack` (``symlink``)
* a declared path escaping the pack root   — :func:`load_pack` (``escape``)
* malformed manifest / bad version or id   — :func:`load_pack` (``manifest``)
* unmet or version-incompatible ``requires.packs`` — :func:`resolve_requires`
* a vendored tree that is not the recorded one — :func:`verify_selection`
  (``digest``, ``symlink``, ``escape``, ``missing``, ``identity``)
* a malformed/unknown ``[[contributes.checks]]`` declaration — :func:`declared_checks`
  (``check-declaration``, ``unknown-key``)
"""
from __future__ import annotations
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Iterator, Mapping
from difflib import unified_diff
import hashlib
import json
import os
import re
import tomllib

from .outcomes import Refused

__all__ = [
    "SCHEMA_VERSION",
    "SITE",
    "PackRefused",
    "PackRefusal",
    "BindingDecl",
    "PackManifest",
    "load_pack",
    "pack_digest",
    "diff_pack_trees",
    "declared_items",
    "contribution_name_key",
    "contribution_entries",
    "resolve_requires",
    "verify_selection",
    "plan_remove",
    "admit",
    "HOST_CAPABILITIES",
    "APPLIES_TO",
    "UNMET_CAPABILITY",
    "MISSING_ROLE",
    "CheckDecl",
    "declared_checks",
    "CHECK_KEYS",
    "CHECK_KINDS",
    "RATCHET_DIRECTIONS",
    "FORBIDDEN_REVIEW_OPERATIONS",
    "RATCHET_PATH",
    "FORBIDDEN_OPERATION",
    "OWNER_APPROVAL_REQUIRED",
    "refused_review_operation",
    "ratchet_state",
    "ratchet_scope",
    "ratchet_removal_scope",
    "SELECTION_SCHEMA",
    "PACK_BYTES_SCHEMA",
    "PACK_PHASES",
    "FileStep",
    "PackTransaction",
    "file_digest",
    "transaction_digest",
    "tree_files",
]

#: The one refusal site this module owns (contract §14).
SITE = "otto/pack_manifest.py"



#: The canonical ``schema`` names a pack transaction's resource keys carry.
SELECTION_SCHEMA = "selection-toml-v1"
PACK_BYTES_SCHEMA = "pack-bytes-v1"

#: The ordered phases one pack transaction commits (plan principle 9): the
#: selection changes first, the derived state is recomputed from the new
#: composition, the prose a removal must unwind is reverted before anything it
#: described is released, and only then are the pack's bytes released. A
#: removal and a pin move are the same phases over different steps — one
#: transaction, one reviewed diff, never a second write path.
PACK_PHASES = ("deselect", "repin", "regenerate", "unwind", "finalize")


def file_digest(path: os.PathLike[str] | str) -> str:
    """``sha256`` of one file's bytes, or ``""`` when no file is there.

    The one content identity a transaction binds: absent, so that "delete this"
    and "write exactly these bytes" are both decided by comparing digests, and a
    plan can be re-derived from the tree instead of remembered.
    """
    try:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()
    except (FileNotFoundError, IsADirectoryError, NotADirectoryError):
        return ""


def transaction_digest(steps: Iterable["FileStep"]) -> str:
    """The stable identity of one transaction's ordered, bound steps.

    The reviewed preview token: it changes exactly when a step, a target or the
    bytes on either side of it change, so ``--apply --expect`` refuses a plan
    made against any other state without writing anything.
    """
    canonical = [[step.phase, step.action, step.path, step.before, step.after]
                 for step in steps]
    return hashlib.sha256(json.dumps(canonical, separators=(",", ":"),
                                     ensure_ascii=True).encode("utf-8")).hexdigest()


def _token(value: Any, label: str) -> str:
    """One nonempty token with no surrounding whitespace (as ``ResourceKey`` demands)."""
    if (not isinstance(value, str) or not value or value != value.strip()
            or any(character.isspace() for character in value)):
        raise PackRefused("token", f"{label} must be a nonempty token, got {value!r}")
    return value


@dataclass(frozen=True)
class FileStep:
    """One file a pack transaction writes or deletes, as inert, bound data.

    ``path`` is workspace-relative; ``before``/``after`` are the content
    identities either side of the step (``""`` for an absent file), so a probe
    re-reads the tree rather than trusting the plan. ``content`` is the exact
    bytes a write lands, held in memory so the step is applied by one atomic
    replacement and never streams from a source that could move underneath it.
    """
    phase: str
    action: str
    path: str
    before: str = ""
    after: str = ""
    content: bytes = b""
    schema: str = PACK_BYTES_SCHEMA
    span: str = ""

    def __post_init__(self):
        _token(self.phase, "step phase")
        if self.phase not in PACK_PHASES:
            raise PackRefused("step-phase", f"unknown transaction phase {self.phase!r}")
        if self.action not in ("write", "delete"):
            raise PackRefused("step-action", f"unknown step action {self.action!r}")
        parts = self.path.split("/")
        if (not self.path or self.path.startswith("/") or "\\" in self.path
                or any(part in ("", ".", "..") for part in parts)):
            raise PackRefused("step-path", f"step path must be canonical, relative: {self.path!r}")
        for label, digest in (("before", self.before), ("after", self.after)):
            if digest and not re.fullmatch(r"[0-9a-f]{64}", digest):
                raise PackRefused("step-digest", f"step {label} is not a sha256: {digest!r}")
        if self.action == "write":
            if not isinstance(self.content, bytes):
                raise PackRefused("step-content", "a write step carries the bytes it lands")
        elif self.content:
            raise PackRefused("step-content", "a delete step carries no bytes")

    @property
    def name(self) -> str:
        """The one step name: its phase and target, so a receipt names both."""
        return f"{self.phase}:{self.path}"

    def probe(self, root: os.PathLike[str] | str) -> bool:
        """Whether this step still has work: the live bytes differ from ``after``."""
        return file_digest(Path(root) / self.path) != self.after

    def stale(self, root: os.PathLike[str] | str) -> str | None:
        """A reason the target moved out of band since the plan, or ``None``."""
        live = file_digest(Path(root) / self.path)
        if live == self.before:
            return None
        return (f"the target changed out of band since the plan "
                f"(planned {self.before[:12] or 'absent'}, found {live[:12] or 'absent'})")

    def to_dict(self) -> dict[str, Any]:
        return {"phase": self.phase, "action": self.action, "path": self.path,
                "before": self.before, "after": self.after, "schema": self.schema,
                "span": self.span, "bytes": len(self.content)}


@dataclass(frozen=True)
class PackTransaction:
    """One generic multi-file pack transaction: its ordered, bound file steps.

    ``operation`` is ``remove`` or ``update`` and ``pack`` the one pack it acts
    on; ``refusals`` names what must not proceed (a pass that still owes
    Semantic adaptation, a pack another selection requires). The steps are pure
    data, so the same plan can be printed, reviewed, resumed and committed
    without a second description of the operation anywhere.
    """
    operation: str
    pack: str
    steps: tuple[FileStep, ...] = ()
    refusals: tuple[str, ...] = ()

    def __post_init__(self):
        _token(self.operation, "operation")
        _token(self.pack, "pack")
        names = [step.name for step in self.steps]
        if len(set(names)) != len(names):
            raise PackRefused("step-name", "two steps of one transaction name one target")

    @property
    def preview(self) -> str:
        """The reviewed preview token this transaction must be applied by."""
        return transaction_digest(self.steps)

    def phases(self) -> tuple[str, ...]:
        """The phases this transaction touches, in the order it commits them."""
        return tuple(dict.fromkeys(step.phase for step in self.steps))

    def pending(self, root: os.PathLike[str] | str) -> tuple[FileStep, ...]:
        """The steps that still have work, re-derived from the live tree.

        This is what makes an interrupted transaction resumable without a
        second ledger: a step already landed probes ``False`` and drops out, so
        a replan after a failure commits only the remainder.
        """
        return tuple(step for step in self.steps if step.probe(root))

    def landed(self, root: os.PathLike[str] | str) -> tuple[FileStep, ...]:
        """The steps already applied, in declaration order."""
        return tuple(step for step in self.steps if not step.probe(root))

    def to_dict(self) -> dict[str, Any]:
        return {"operation": self.operation, "pack": self.pack,
                "preview": self.preview, "phases": list(self.phases()),
                "steps": [step.to_dict() for step in self.steps],
                "refusals": list(self.refusals)}


def tree_files(directory: os.PathLike[str] | str) -> tuple[str, ...]:
    """Every file under ``directory`` as a sorted pack-relative path, refusing symlinks."""
    root = Path(directory)
    if not root.is_dir():
        return ()
    return tuple(rel for rel, is_dir in _walk(root) if not is_dir)


#: The single ``pack.toml`` schema version this loader understands.
SCHEMA_VERSION = 1

#: The closed top-level key set; an unknown key is refused by name.
TOP_LEVEL_KEYS = frozenset(
    {"version", "id", "name", "applies_to", "requires", "contributes", "bindings"})
#: The closed ``[requires]`` key set.
REQUIRES_KEYS = frozenset({"capabilities", "packs", "rules"})
#: The closed ``[[bindings]]`` key set — all four are required (contract §9).
BINDING_KEYS = frozenset({"id", "instructions", "schema", "proof"})

#: The closed ``[[contributes.checks]]`` key set (PK-8). The contract fixes
#: ``id``, ``kind`` and ``operation`` (§2, §15); the card adds exactly the
#: modifiers its pack checks need — ``floor``/``direction`` for the ratchet and
#: ``for_each``/``only_changed`` for the changed-only fan-out — and nothing
#: else, so the surface stays a refusal site rather than an open table.
CHECK_KEYS = frozenset(
    {"id", "kind", "operation", "floor", "direction", "for_each", "only_changed"})
#: The two check engines a pack may declare: a provider call and a backend assert.
CHECK_KINDS = frozenset({"assert_backend", "provider_call"})
#: The ratchet directions; ``raise`` may only keep or lift the floor.
RATCHET_DIRECTIONS = frozenset({"raise", "lower"})

#: Governed blind-review operations a pack may **never** declare or run itself.
#: Otto alone dispatches ``investigation_batches`` through governed routes, and
#: only its own ``review-start``/``review-verdict`` lifecycle governs candidate
#: rounds, independence and allowance (plan, "Robustness repairs").
FORBIDDEN_REVIEW_OPERATIONS = frozenset(
    {"run-batches", "external-start", "external-submission"})
#: The tracked ratchet state: one floor per ``(pack, check)`` (contract §4).
RATCHET_PATH = ".otto/ratchet.toml"
#: Refusal/finding codes the check surfaces carry.
FORBIDDEN_OPERATION = "forbidden-operation"
OWNER_APPROVAL_REQUIRED = "owner-approval-required"

#: Keys whose string values name a file *inside* the pack; each must resolve
#: within the pack root, or the pack is refused (``escape``).
_PATH_KEYS = ("source", "instructions", "schema")
#: Version operators recognised in a ``requires.packs`` entry, longest first so
#: ``>=`` is never read as ``>``.
_OPERATORS = ("==", "!=", ">=", "<=", ">", "<")
_ID_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


class PackRefused(Refused):
    """A refused pack manifest or pack tree, on the framework's one refusal channel.

    A ``Refused`` (and so a ``ValueError``) carrying a bare ``code`` from this
    module's vocabulary and the offending location in ``detail``. The ``site``
    extra names the contract's refusal site.
    """

    site = SITE

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(code, detail, site=SITE)


@dataclass(frozen=True)
class PackRefusal:
    """One refusal as the contract's ``(site, code, detail)`` triple (contract §7)."""

    site: str
    code: str
    detail: str

    def __iter__(self) -> Iterator[str]:
        return iter((self.site, self.code, self.detail))


@dataclass(frozen=True)
class CheckDecl:
    """One ``[[contributes.checks]]`` entry — **data, never authority** (PK-8).

    ``kind`` selects the engine (:data:`CHECK_KINDS`), ``operation`` names the
    declared operation or backend it runs, ``floor`` is the below-floor the
    result must not fall under, ``direction`` is the ratchet (``raise`` may only
    keep or lift the floor), and ``for_each``/``only_changed`` fan a check out
    over changed files. A declaration only says *what* may be asserted; running
    it is the out-of-process, granted path (``otto.tool_runner``).
    """

    id: str
    kind: str
    operation: str = ""
    floor: float | None = None
    direction: str = "raise"
    for_each: tuple[str, ...] = ()
    only_changed: bool = False
    pack: str = ""

    @property
    def ratchet(self) -> bool:
        """Whether this check carries a floor whose ratchet is enforced."""
        return self.floor is not None


def refused_review_operation(operation: str) -> str | None:
    """The refusal detail for a governed blind-review operation, or ``None``.

    A pack declares checks; it never governs a candidate round. The three
    governed operations — running blind batches, starting an external review and
    submitting outward — are refused by name, whatever else is declared.
    """
    if operation in FORBIDDEN_REVIEW_OPERATIONS:
        return (f"forbidden operation {operation!r} [{FORBIDDEN_OPERATION}]: a pack "
                "may not run or submit a blind review; only Otto review-start/"
                "review-verdict govern candidate rounds")
    return None


def ratchet_state(root: os.PathLike[str] | str) -> tuple[
        dict[str, dict[str, float]], list[str]]:
    """Read the tracked ratchet state as ``pack -> check -> floor``."""
    path = Path(root) / RATCHET_PATH
    if not path.is_file():
        return {}, []
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        return {}, [f"{RATCHET_PATH}: {exc}"]
    return parse_ratchet_state(text)


def parse_ratchet_state(text: str) -> tuple[dict[str, dict[str, float]], list[str]]:
    """Parse ratchet-state TOML: ``pack -> check -> floor``.

    Only floors live here. An approval is **never** read from this file: the one
    authority a floor change may cite is the out-of-band, host-attested record
    the ``packs-ratchet`` check verifies (D-1), so a table of free-text approvals
    in the pull request's own tree can never move a floor.
    """
    try:
        data = tomllib.loads(text)
    except (OSError, ValueError) as exc:
        return {}, [f"{RATCHET_PATH}: {exc}"]
    state: dict[str, dict[str, float]] = {}
    for pack, checks in data.items():
        if not isinstance(checks, dict):
            return {}, [f"{RATCHET_PATH}: {pack} must be a table of check floors"]
        floors: dict[str, float] = {}
        for name, value in checks.items():
            if isinstance(value, (dict, list)):  # a nested table is not a floor
                return {}, [f"{RATCHET_PATH}: {pack}.{name} is not a floor"]
            try:
                floors[str(name)] = float(value)
            except (TypeError, ValueError):
                return {}, [f"{RATCHET_PATH}: {pack}.{name} is not a floor"]
        state[str(pack)] = floors
    return state, []


#: The declared ``action`` a ratchet-floor approval is bound to.
RATCHET_APPROVAL_ACTION = "pack.ratchet"


def ratchet_scope(pack: str, check: str, from_floor: float, to_floor: float) -> str:
    """The canonical ``scope`` binding one approval to exactly one floor change.

    One home for the string a writer records and a verifier checks, so the two
    can never drift: ``<pack>.<check>:<from>-><to>`` with ``%g`` floors.
    """
    return f"{pack}.{check}:{from_floor:g}->{to_floor:g}"


def ratchet_removal_scope(pack: str, check: str, from_floor: float) -> str:
    """The canonical ``scope`` authorizing the outright removal of a floor.

    A floor recorded at the base may be lowered (with approval) but never
    silently deleted — a deletion would erase the ratchet and hand the next
    change a free floor — so a removal is a floor change that needs the same
    approval, bound here to ``<pack>.<check>:<from>->removed``.
    """
    return f"{pack}.{check}:{from_floor:g}->removed"


@dataclass(frozen=True)
class BindingDecl:
    """One ``[[bindings]]`` question the workspace answers (contract §9)."""

    id: str
    instructions: str
    schema: str
    proof: str


@dataclass(frozen=True)
class PackManifest:
    """The parsed, validated ``pack.toml`` of one pack (contract §2).

    ``contributes`` is kept as the raw declaration table: composition, not
    parsing, decides which contributions activate (contract decision 2), so the
    loader normalises only the closed key sets and the declared in-pack paths.
    ``root`` is the pack directory and is excluded from equality so two
    checkouts of identical bytes compare equal.
    """

    version: int
    id: str
    name: str
    applies_to: tuple[str, ...]
    requires_capabilities: tuple[str, ...]
    requires_packs: tuple[str, ...]
    requires_rules: tuple[str, ...]
    contributes: Mapping[str, Any]
    bindings: tuple[BindingDecl, ...]
    root: Path = field(compare=False)

    @property
    def universal(self) -> bool:
        """Whether the pack may be hosted by any organisation template."""
        return self.applies_to == ("*",)


def load_pack(source: os.PathLike[str] | str) -> PackManifest:
    """Parse and validate one pack, refusing a malformed or unsafe pack.

    ``source`` is the pack directory (containing ``pack.toml``) or the
    ``pack.toml`` file itself. A refusal raises :class:`PackRefused`; a valid
    pack returns a :class:`PackManifest`. No I/O beyond reading the manifest
    and walking the tree to prove it holds no symlink.
    """
    source = Path(source)
    if source.is_dir():
        root, manifest_path = source, source / "pack.toml"
    else:
        root, manifest_path = source.parent, source
    if manifest_path.is_symlink():
        raise PackRefused("symlink", f"pack.toml is a symlink: {manifest_path}")
    if not manifest_path.is_file():
        raise PackRefused("manifest", f"no pack.toml at {manifest_path}")
    try:
        data = tomllib.loads(manifest_path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise PackRefused("manifest", f"{manifest_path}: invalid TOML: {exc}") from exc
    manifest = _build(data, manifest_path, root)
    _refuse_escapes(manifest)
    _walk(root)  # refuses any symlink in the tree
    return manifest


def pack_digest(root: os.PathLike[str] | str) -> str:
    """A stable, order-independent ``sha256`` digest over every byte in the pack.

    Directory entries carry a trailing ``/``; file entries hash their contents,
    so a moved file, an added symlink or a changed byte all change the digest,
    and declaration order never does.
    """
    root = Path(root)
    rows = []
    for rel, is_dir in _walk(root):
        if is_dir:
            rows.append(f"{rel}/")
        else:
            digest = hashlib.sha256((root / rel).read_bytes()).hexdigest()
            rows.append(f"{rel}\0{digest}")
    return hashlib.sha256("\n".join(sorted(rows)).encode("utf-8")).hexdigest()


def _tree_files(root: Path) -> dict[str, bytes]:
    """Every file byte under ``root`` by pack-relative posix path (``{}`` if none)."""
    if root.is_symlink() or not root.is_dir():
        return {}
    return {rel: (root / rel).read_bytes() for rel, is_dir in _walk(root) if not is_dir}


def diff_pack_trees(before: os.PathLike[str] | str,
                    after: os.PathLike[str] | str) -> list[dict[str, Any]]:
    """The per-file diff between two pack trees, in stable path order. Reads only.

    ``before`` is a pack's currently vendored bytes and ``after`` the bytes a pin
    move would bring; the same function serves an ``update`` preview and a
    wheel pack's installed tree. A path present on one side only is ``added`` or
    ``removed``; an unchanged byte is not a row, so an empty result means the two
    trees are identical. Directories are never rows of their own. Nothing is
    written, and a symlink in either tree is refused by :func:`_walk`.
    """
    old, new = _tree_files(Path(before)), _tree_files(Path(after))
    rows: list[dict[str, Any]] = []
    for rel in sorted(set(old) | set(new)):
        was, now = old.get(rel), new.get(rel)
        if was == now:
            continue
        rows.append({
            "path": rel,
            "status": "added" if was is None else "removed" if now is None else "changed",
            "before_sha256": hashlib.sha256(was).hexdigest() if was is not None else None,
            "after_sha256": hashlib.sha256(now).hexdigest() if now is not None else None,
            "diff": list(unified_diff(
                (was or b"").decode("utf-8", "replace").splitlines(keepends=True),
                (now or b"").decode("utf-8", "replace").splitlines(keepends=True),
                fromfile=f"before/{rel}", tofile=f"after/{rel}", n=2)),
        })
    return rows


def contribution_name_key(kind: str) -> str:
    """The key that names an entry of ``contributes.<kind>``.

    ``extensions`` are named by their ``step`` (contract §10); every other
    capability names an array entry by ``id``. This is the composer's own rule
    (:func:`otto.inventory.compose`), kept here — one layer down — so the update
    preview and the composer read names the same way rather than each walking
    the table for itself.
    """
    return "step" if kind == "extensions" else "id"


def contribution_entries(kind: str, entry: Any) -> list[tuple[Any, Any, Any]]:
    """Every ``(name, body, where)`` a ``contributes.<kind>`` entry declares.

    The one walker for both contract forms: an **array of tables**
    (``[[contributes.tools]]``, ``[[contributes.extensions]]``) named by
    :func:`contribution_name_key`, and a **table keyed by name**
    (``[contributes.roles.accountant]``). ``name`` is ``None`` when an entry
    carries no usable name, and ``where`` is the array index or the table key,
    so a caller can refuse it by position. Declaration order is preserved.
    """
    if isinstance(entry, list):
        key = contribution_name_key(kind)
        return [(item.get(key), item, index) for index, item in enumerate(entry)]
    if isinstance(entry, dict):
        return [(name, body, name) for name, body in entry.items()]
    return []


def declared_items(manifest: PackManifest) -> list[dict[str, str]]:
    """Every selectable item a pack declares, in stable ``(kind, id)`` order.

    Bindings are the top-level ``[[bindings]]``; every other contribution is read
    through :func:`contribution_entries`, so the ``kind`` keys and the names are
    exactly what the composer (:func:`otto.inventory.compose`) activates —
    ``contributes.roles`` yields kind ``roles``, and an ``[[contributes.extensions]]``
    entry is named by its ``step``. Data only — an item is *available* to select
    and is never activated by being listed here.
    """
    items = [{"kind": "binding", "id": declaration.id}
             for declaration in manifest.bindings]
    for kind, entry in manifest.contributes.items():
        items.extend({"kind": kind, "id": name}
                     for name, _, _ in contribution_entries(kind, entry)
                     if isinstance(name, str) and name)
    return sorted(items, key=lambda item: (item["kind"], item["id"]))


def resolve_requires(manifest: PackManifest,
                     versions: Mapping[str, str]) -> tuple[PackRefusal, ...]:
    """Check ``requires.packs`` against the packs actually selected.

    ``versions`` maps a selected pack id to its version. A dependency that is
    not selected is refused *by name* (``unmet-requires``) and is **never
    activated** — this function only reports; it neither loads nor selects the
    dependency. An entry is ``name`` or ``name<op>version`` for ``op`` in
    ``== != >= <= > <``; ``==``/``!=`` compare the dotted version exactly and
    the orderings compare it numerically segment by segment.
    """
    refusals = []
    for entry in manifest.requires_packs:
        name, op, spec = _parse_requires(entry)
        if name not in versions:
            refusals.append(PackRefusal(
                SITE, "unmet-requires", f"unmet requires.packs: {name}"))
            continue
        if op is not None and not _satisfies(versions[name], op, spec):
            refusals.append(PackRefusal(
                SITE, "incompatible-requires",
                f"incompatible requires.packs: {name} {op} {spec} "
                f"(selected {versions[name]})"))
    return tuple(refusals)


#: The capabilities every Otto workspace provides its hosted packs (contract §2).
#: Otto's declaration surface always supports release records and their gates,
#: the declared check registry and declared boards, so a universal pack hosted
#: here fails closed only on a capability outside this set. A host that adds a
#: capability passes its own names beside these.
HOST_CAPABILITIES = ("boards", "checks", "releases")


#: The refusal codes the one admission predicate returns (contract §2, §14).
APPLIES_TO = "applies-to"
UNMET_CAPABILITY = "unmet-capability"
MISSING_ROLE = "missing-role"


def admit(manifest: PackManifest, *, host: str | None = None,
          capabilities: Iterable[str] = (), roles: Iterable[str] = (),
          versions: Mapping[str, str] | None = None,
          select: Iterable[str] = ()) -> tuple[PackRefusal, ...]:
    """The one admission predicate: may this pack be hosted and activated here?

    Every closed compatibility surface of ``pack.toml`` (contract §2) is decided
    *here*, before a caller writes anything, and this is the single predicate a
    selection reader and the tool runner both consult, so a reader and a runner
    can never disagree about which pack is admissible:

    * ``applies-to`` — ``applies_to`` does not name ``host``. A universal pack
      (``applies_to = "*"``) names no template and is admitted; a workspace that
      names no host template (``host is None``) has no host to be *wrong*, so
      eligibility is enforced only against a declared host.
    * ``unmet-capability`` — ``requires.capabilities`` names a capability the
      host does not provide.
    * ``unmet-requires`` / ``incompatible-requires`` — ``requires.packs``
      (:func:`resolve_requires`), resolved against ``versions`` and never
      auto-activated.
    * ``missing-role`` — a **selected** contribution binds a ``role`` that
      neither the host nor the pack's own selected roles provide. Selecting the
      pack's workstreams alone (a triage with no coordinator) therefore stays
      admissible: only the ids ``select`` actually names are checked, and an
      empty ``select`` is the legacy all-selection.

    Pure: it reads no bytes and activates nothing, and it never raises — the
    caller decides what a non-empty result means. Empty is the only pass.
    """
    refusals: list[PackRefusal] = []
    if not manifest.universal and host is not None and host not in manifest.applies_to:
        declared = ", ".join(manifest.applies_to)
        refusals.append(PackRefusal(
            SITE, APPLIES_TO,
            f"applies-to: pack {manifest.id} declares applies_to [{declared}], but this "
            f"workspace is hosted by {host!r}"))
    provided = set(capabilities)
    for capability in manifest.requires_capabilities:
        if capability not in provided:
            refusals.append(PackRefusal(
                SITE, UNMET_CAPABILITY,
                f"unmet-capability: pack {manifest.id} requires capability {capability!r}, "
                f"which its host does not provide"))
    refusals.extend(resolve_requires(manifest, versions or {}))
    refusals.extend(_missing_roles(manifest, set(roles), select))
    return tuple(refusals)


def _missing_roles(manifest: PackManifest, host_roles: set[str],
                   select: Iterable[str]) -> list[PackRefusal]:
    """The ``missing-role`` refusals for the ``role`` bindings ``select`` activates.

    A pack's ``[[contributes.obligations]]`` names the role that owns it. The
    obligation activates only when its id is selected (or ``select`` is empty,
    the all-selection); its ``role`` is then satisfied by a role the pack itself
    contributes and selected, or by a host role. An obligation that is not
    selected is never checked, so a participating workspace may take a pack's
    triage workstream alone without scheduling the pack's coordinator role.
    """
    selected = _selected_pairs(manifest, select)
    selected_roles = {name for kind, name in selected if kind == "roles"}
    available = selected_roles | host_roles
    refusals: list[PackRefusal] = []
    entry = manifest.contributes.get("obligations")
    for name, body, _where in contribution_entries("obligations", entry):
        if ("obligations", name) not in selected or not isinstance(body, dict):
            continue
        role = body.get("role")
        if isinstance(role, str) and role and role not in available:
            refusals.append(PackRefusal(
                SITE, MISSING_ROLE,
                f"missing-role: obligation {name!r} binds role {role!r}, which neither "
                f"this pack nor its host provides"))
    return refusals


def _selected_pairs(manifest: PackManifest,
                    select: Iterable[str]) -> set[tuple[str, str]]:
    """The ``(kind, id)`` contributions a ``select`` list activates (pure).

    The same naming the composer uses (``contribution_entries`` /
    ``contribution_name_key``), so this module can apply the role rule without
    importing ``otto.inventory`` back into the layer beneath it. An empty
    ``select`` is the all-selection; a wildcard, an unknown name or a bare id
    shared by two kinds is left out rather than guessed (the composer refuses
    them by name).
    """
    pairs = {(kind, name)
             for kind, entry in manifest.contributes.items()
             for name, _body, _where in contribution_entries(kind, entry)
             if isinstance(name, str) and name}
    chosen = tuple(select)
    if not chosen:
        return pairs
    wanted: set[tuple[str, str]] = set()
    for name in chosen:
        kind, separator, ident = name.partition(":")
        if separator:
            if (kind, ident) in pairs:
                wanted.add((kind, ident))
            continue
        matches = [pair for pair in pairs if pair[1] == name]
        if len(matches) == 1:
            wanted.add(matches[0])
    return wanted


def _build(data: Any, manifest_path: Path, root: Path) -> PackManifest:
    if not isinstance(data, dict):
        raise PackRefused("manifest", f"{manifest_path}: pack.toml must be a table")
    unknown = sorted(set(data) - TOP_LEVEL_KEYS)
    if unknown:
        raise PackRefused(
            "unknown-key", f"{manifest_path}: unknown pack.toml key(s): {', '.join(unknown)}")
    version = data.get("version")
    if version != SCHEMA_VERSION:
        raise PackRefused(
            "version",
            f"{manifest_path}: unsupported pack.toml version {version!r} "
            f"(expected {SCHEMA_VERSION})")
    pack_id = data.get("id")
    if not isinstance(pack_id, str) or not _ID_RE.match(pack_id):
        raise PackRefused(
            "id", f"{manifest_path}: id must be a lowercase kebab-case name")
    if root.name and root.name != pack_id:
        raise PackRefused(
            "id", f"{manifest_path}: id {pack_id!r} does not match folder {root.name!r}")
    applies_to = _applies_to(data.get("applies_to"), manifest_path)
    capabilities, packs, rules = _requires(data.get("requires", {}), manifest_path)
    contributes = _contributes(data.get("contributes", {}), manifest_path)
    bindings = _bindings(data.get("bindings", []), manifest_path)
    name = data.get("name", pack_id)
    if not isinstance(name, str) or not name:
        raise PackRefused("manifest", f"{manifest_path}: name must be a non-empty string")
    return PackManifest(version, pack_id, name, applies_to, capabilities, packs,
                        rules, contributes, bindings, root)


def _applies_to(value: Any, manifest_path: Path) -> tuple[str, ...]:
    if value == "*":
        return ("*",)
    if (isinstance(value, list) and value
            and all(isinstance(v, str) and _ID_RE.match(v) for v in value)):
        return tuple(value)
    raise PackRefused(
        "applies-to",
        f"{manifest_path}: applies_to must be \"*\" or a non-empty list of template names")


def _requires(value: Any, manifest_path: Path) -> tuple[tuple[str, ...], ...]:
    if not isinstance(value, dict):
        raise PackRefused("requires", f"{manifest_path}: [requires] must be a table")
    unknown = sorted(set(value) - REQUIRES_KEYS)
    if unknown:
        raise PackRefused(
            "unknown-key", f"{manifest_path}: unknown [requires] key(s): {', '.join(unknown)}")

    def names(key: str) -> tuple[str, ...]:
        raw = value.get(key, [])
        if not isinstance(raw, list) or not all(isinstance(v, str) and v for v in raw):
            raise PackRefused(
                "requires", f"{manifest_path}: requires.{key} must be a list of names")
        return tuple(raw)

    return names("capabilities"), names("packs"), names("rules")


def _contributes(value: Any, manifest_path: Path) -> Mapping[str, Any]:
    if not isinstance(value, dict):
        raise PackRefused("contributes", f"{manifest_path}: [contributes] must be a table")
    for key, entry in value.items():
        if isinstance(entry, list):
            if not all(isinstance(v, dict) for v in entry):
                raise PackRefused(
                    "contributes",
                    f"{manifest_path}: contributes.{key} entries must be tables")
        elif not isinstance(entry, dict):
            raise PackRefused(
                "contributes",
                f"{manifest_path}: contributes.{key} must be a table or an array of tables")
    return value


def _bindings(value: Any, manifest_path: Path) -> tuple[BindingDecl, ...]:
    if not isinstance(value, list):
        raise PackRefused(
            "bindings", f"{manifest_path}: [[bindings]] must be an array of tables")
    declarations = []
    seen = set()
    for index, entry in enumerate(value):
        if not isinstance(entry, dict):
            raise PackRefused(
                "bindings", f"{manifest_path}: [[bindings]] entry {index} must be a table")
        unknown = sorted(set(entry) - BINDING_KEYS)
        if unknown:
            raise PackRefused(
                "unknown-key",
                f"{manifest_path}: unknown [[bindings]] key(s): {', '.join(unknown)}")
        missing = sorted(BINDING_KEYS - set(entry))
        if missing:
            raise PackRefused(
                "bindings",
                f"{manifest_path}: [[bindings]] entry {index} missing {', '.join(missing)}")
        binding_id = str(entry["id"])
        if binding_id in seen:
            raise PackRefused(
                "bindings", f"{manifest_path}: duplicate binding id {binding_id!r}")
        seen.add(binding_id)
        declarations.append(BindingDecl(
            binding_id, str(entry["instructions"]), str(entry["schema"]),
            str(entry["proof"])))
    return tuple(declarations)


def declared_checks(contributes: Mapping[str, Any] | None, *,
                    pack: str = "") -> tuple[CheckDecl, ...]:
    """Read ``[[contributes.checks]]`` out of one pack manifest, as inert data.

    The key set is closed (``unknown-key``), the kind must be one of
    :data:`CHECK_KINDS`, the direction one of :data:`RATCHET_DIRECTIONS`, a
    ``floor`` must be numeric, and ``for_each`` a non-empty list of globs; a
    duplicate id is refused rather than silently ordered, and a governed
    blind-review operation is refused by name (:data:`FORBIDDEN_REVIEW_OPERATIONS`).
    Nothing is executed here — a declaration only says what *may* be asserted.
    """
    if not contributes:
        return ()
    entries = contributes.get("checks")
    if entries is None:
        return ()
    if not isinstance(entries, list):
        raise PackRefused(
            "check-declaration",
            f"{pack or 'pack'}: contributes.checks must be an array of tables")
    declarations: list[CheckDecl] = []
    seen: set[str] = set()
    for index, entry in enumerate(entries):
        where = f"{pack or 'pack'} contributes.checks[{index}]"
        if not isinstance(entry, dict):
            raise PackRefused("check-declaration", f"{where} must be a table")
        unknown = sorted(set(entry) - CHECK_KEYS)
        if unknown:
            raise PackRefused(
                "unknown-key", f"{where}: unknown key(s): {', '.join(unknown)}")
        missing = sorted({"id", "kind"} - set(entry))
        if missing:
            raise PackRefused(
                "check-declaration", f"{where}: missing {', '.join(missing)}")
        check_id = str(entry["id"])
        if check_id in seen:
            raise PackRefused(
                "check-declaration", f"{where}: duplicate check id {check_id!r}")
        seen.add(check_id)
        kind = entry["kind"]
        if kind not in CHECK_KINDS:
            raise PackRefused(
                "check-declaration",
                f"{where}: unknown check kind {kind!r}; expected one of "
                f"{sorted(CHECK_KINDS)}")
        operation = str(entry.get("operation", ""))
        if not operation:
            raise PackRefused(
                "check-declaration", f"{where}: {kind} check needs an operation")
        if operation in FORBIDDEN_REVIEW_OPERATIONS:
            raise PackRefused(
                FORBIDDEN_OPERATION,
                f"{where}: {refused_review_operation(operation)}")
        floor = entry.get("floor")
        if floor is not None and (not isinstance(floor, (int, float))
                                  or isinstance(floor, bool)):
            raise PackRefused("check-declaration", f"{where}: floor must be a number")
        direction = str(entry.get("direction", "raise"))
        if direction not in RATCHET_DIRECTIONS:
            raise PackRefused(
                "check-declaration",
                f"{where}: direction must be one of {sorted(RATCHET_DIRECTIONS)}")
        patterns = entry.get("for_each", [])
        if not isinstance(patterns, list) or not all(
                isinstance(p, str) and p for p in patterns):
            raise PackRefused(
                "check-declaration",
                f"{where}: for_each must be a non-empty list of glob strings")
        declarations.append(CheckDecl(
            check_id, str(kind), operation,
            None if floor is None else float(floor), direction,
            tuple(patterns), bool(entry.get("only_changed", False)), pack))
    return tuple(declarations)


def _declared_paths(manifest: PackManifest) -> list[str]:
    """Every in-pack path the manifest declares, in a stable order."""
    found: list[str] = []

    def visit(node: Any) -> None:
        if isinstance(node, Mapping):
            for key, value in node.items():
                if key in _PATH_KEYS and isinstance(value, str):
                    found.append(value)
                else:
                    visit(value)
        elif isinstance(node, (list, tuple)):
            for value in node:
                visit(value)

    visit(manifest.contributes)
    for binding in manifest.bindings:
        found.extend((binding.instructions, binding.schema))
    return found


def _refuse_escapes(manifest: PackManifest) -> None:
    if not manifest.root.is_dir():
        return
    base = manifest.root.resolve()
    for rel in _declared_paths(manifest):
        resolved = (base / rel).resolve()
        if resolved != base and base not in resolved.parents:
            raise PackRefused(
                "escape",
                f"{manifest.id}: declared path escapes the pack root: {rel}")


#: Byte-code caches are never pack bytes. A first-party pack ships Python beside
#: its ``pack.toml``, so importing it would otherwise put a machine- and
#: run-dependent ``__pycache__`` under the pack root and move ``pack_digest``.
_CACHE_DIR = "__pycache__"


def _walk(root: Path) -> list[tuple[str, bool]]:
    """Every entry under ``root`` as ``(relative posix path, is_dir)``, sorted.

    Refuses any symlink — Otto never resolves a pack path outside the pack — and
    never follows one, so a link into another tree cannot contribute bytes. The
    interpreter's own byte-code cache is skipped for the same reason it is not
    authored: it is derived, machine-dependent, and would make a pack's digest
    depend on who imported it.
    """
    rows: list[tuple[str, bool]] = []
    stack: list[tuple[str, Path]] = [("", root)]
    while stack:
        prefix, current = stack.pop()
        with os.scandir(current) as entries:
            for entry in sorted(entries, key=lambda e: e.name):
                rel = f"{prefix}{entry.name}"
                if entry.is_symlink():
                    raise PackRefused("symlink", f"symlink in pack tree: {rel}")
                if entry.is_dir(follow_symlinks=False):
                    if entry.name == _CACHE_DIR:
                        continue
                    rows.append((rel, True))
                    stack.append((f"{rel}/", Path(entry.path)))
                elif not entry.name.endswith(".pyc"):
                    rows.append((rel, False))
    return sorted(rows)


def _parse_requires(entry: str) -> tuple[str, str | None, str]:
    for op in _OPERATORS:
        name, sep, spec = entry.partition(op)
        if sep:
            return name.strip(), op, spec.strip()
    return entry.strip(), None, ""


def _version_key(text: str) -> tuple[tuple[int, Any], ...]:
    return tuple((0, int(part)) if part.isdigit() else (1, part)
                 for part in str(text).split("."))


def _satisfies(version: str, op: str, spec: str) -> bool:
    left, right = _version_key(version), _version_key(spec)
    return {"==": left == right, "!=": left != right, ">=": left >= right,
            "<=": left <= right, ">": left > right, "<": left < right}[op]


def verify_selection(root: os.PathLike[str] | str, selection: Any) -> tuple[PackRefusal, ...]:
    """Check one ``[[packs]]`` entry's bytes against what the workspace recorded.

    ``selection`` is an ``otto.core.workspace.PackSelection`` (read by attribute so this
    engine layer never imports the workspace layer). A ``wheel`` pack's bytes are
    pinned by Otto's own release and are not re-read here. A ``git`` pack must
    be present at its vendor path, load as a valid pack of the recorded id, and
    hash to the recorded ``sha256`` (a bad digest, a symlink or an escape is
    refused). A ``local`` pack must be present and valid but has no digest: it is
    the workspace's own and is never overwritten by an upgrade. Reads only; an
    unselected-but-vendored pack is checked the same, because it is still bytes
    the workspace tracks.
    """
    if selection.origin == "wheel":
        return ()
    root = Path(root)
    vendor = root / selection.vendor
    pack_id = selection.id

    def refused(code: str, detail: str) -> tuple[PackRefusal, ...]:
        return (PackRefusal(SITE, code, f"{pack_id}: {detail}"),)

    for parent in (root / ".otto", root / ".otto" / "packs", vendor):
        if parent.is_symlink():
            return refused("symlink", f"{parent.relative_to(root).as_posix()} is a symlink")
    if not vendor.is_dir():
        return refused("missing", f"{selection.vendor} is absent")
    try:
        manifest = load_pack(vendor)
        digest = pack_digest(vendor)
    except PackRefused as exc:
        return refused(exc.code, exc.detail)
    if manifest.id != pack_id:
        return refused("identity", f"{selection.vendor}/pack.toml declares id {manifest.id!r}")
    if selection.origin == "git" and digest != selection.sha256:
        return refused("digest", f"vendored bytes hash to {digest}, recorded {selection.sha256}")
    return ()


def plan_remove(root: os.PathLike[str] | str, selections: tuple[Any, ...],
                pack_id: str, *, vendor: str | None = None) -> dict[str, Any]:
    """Preview removing one pack, selected or mid-retirement. Reads only.

    The preview names what an apply would touch and what it must refuse: the
    selection entry, the vendored (or local, workspace-authored) tree, the
    pack's override file, and the tracked ``bindings/<pack>/`` answers the
    workspace owns. A selected pack another selected pack ``requires`` blocks
    removal; a pack with active ``select`` entries must be deselected first.

    ``vendor`` is the pack's vendor path (``config.pack_vendor_path``), which the
    engine layer may not derive itself. It is consulted only when the pack is
    *not* selected: an unselected pack whose bytes are still on disk is a
    retirement an interruption left half-applied, and its plan is the remainder
    — the one state a resumable transaction must be able to re-derive without a
    second ledger. A pack that is neither selected nor present is refused.
    """
    root = Path(root)
    chosen = next((entry for entry in selections if entry.id == pack_id), None)
    if chosen is None and (vendor is None or not (root / vendor).is_dir()):
        raise PackRefused("unselected", f"no [[packs]] entry for {pack_id!r}")
    blockers: list[str] = []
    for other in selections:
        if other.id != pack_id and other.vendor and (root / other.vendor / "pack.toml").is_file():
            try:
                requires = load_pack(root / other.vendor).requires_packs
            except PackRefused:
                continue
            if any(_parse_requires(entry)[0] == pack_id for entry in requires):
                blockers.append(f"{other.id} requires {pack_id}")
    tree: list[str] = []
    directory = chosen.vendor if chosen is not None else vendor
    if directory and (root / directory).is_dir() and not (root / directory).is_symlink():
        tree = [f"{directory}/{rel}" for rel in tree_files(root / directory)]
    overrides = f".otto/overrides/{pack_id}.toml"
    bindings = f"bindings/{pack_id}"
    return {
        "id": pack_id,
        "origin": chosen.origin if chosen is not None else None,
        "selected": list(chosen.select) if chosen is not None else [],
        "resume": chosen is None,
        "would_delete": tree,
        "would_delete_override": overrides if (root / overrides).is_file() else None,
        "workspace_owned_kept": bindings if (root / bindings).is_dir() else None,
        "local_pack_is_workspace_authored": chosen is not None and chosen.origin == "local",
        "blockers": blockers,
        "deselect_first": chosen is not None and bool(chosen.select),
        "applies": False,
    }
