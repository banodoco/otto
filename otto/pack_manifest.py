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
from typing import Any, Iterator, Mapping
import hashlib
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
    "resolve_requires",
    "verify_selection",
    "plan_remove",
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
    "lower_ratchet",
]

#: The one refusal site this module owns (contract §14).
SITE = "otto/pack_manifest.py"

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
        dict[str, dict[str, float]], dict[str, str], list[str]]:
    """Read the tracked ratchet state as ``pack -> check -> floor`` and its approvals."""
    path = Path(root) / RATCHET_PATH
    if not path.is_file():
        return {}, {}, []
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        return {}, {}, [f"{RATCHET_PATH}: {exc}"]
    return parse_ratchet_state(text)


def parse_ratchet_state(text: str) -> tuple[
        dict[str, dict[str, float]], dict[str, str], list[str]]:
    """Parse ratchet-state TOML: ``pack -> check -> floor`` plus ``[approvals]``."""
    try:
        data = tomllib.loads(text)
    except (OSError, ValueError) as exc:
        return {}, {}, [f"{RATCHET_PATH}: {exc}"]
    state: dict[str, dict[str, float]] = {}
    approvals: dict[str, dict[str, str]] = {}
    for pack, checks in data.items():
        if not isinstance(checks, dict):
            return {}, {}, [f"{RATCHET_PATH}: {pack} must be a table of check floors"]
        if pack == "approvals":
            approvals = {str(k): str(v) for k, v in checks.items()}
            continue
        floors: dict[str, float] = {}
        for name, value in checks.items():
            if isinstance(value, dict):  # a bound approval record, not a floor
                approvals[f"{pack}.{name}"] = "; ".join(
                    f"{key}={value[key]}" for key in APPROVAL_KEYS if key in value)
                continue
            try:
                floors[str(name)] = float(value)
            except (TypeError, ValueError):
                return {}, {}, [f"{RATCHET_PATH}: {pack}.{name} is not a floor"]
        state[str(pack)] = floors
    return state, approvals, []


#: The fields a bound ratchet approval must carry (contract D-1; inputs.md
#: "Integration constraints" — a floor change is an authorized exception that
#: names its evidence, owner, scope and revision).
APPROVAL_KEYS = ("owner", "ref", "action", "pack", "check",
                 "from_floor", "to_floor", "revision", "expires")

#: The declared ``action`` a ratchet-floor approval is bound to.
RATCHET_APPROVAL_ACTION = "pack.ratchet"


def ratchet_scope(pack: str, check: str, from_floor: float, to_floor: float) -> str:
    """The canonical ``scope`` binding one approval to exactly one floor change.

    One home for the string a writer records and a verifier checks, so the two
    can never drift: ``<pack>.<check>:<from>-><to>`` with ``%g`` floors.
    """
    return f"{pack}.{check}:{from_floor:g}->{to_floor:g}"


@dataclass(frozen=True)
class RatchetApproval:
    """One owner decision that authorizes lowering a ``(pack, check)`` floor."""

    owner: str
    ref: str
    pack: str
    check: str
    from_floor: float
    to_floor: float
    revision: int
    action: str = "pack.ratchet"
    expires: str = ""

    def expired(self, today: str) -> bool:
        """Whether the approval's expiry date is before ``today`` (ISO dates)."""
        return bool(self.expires) and self.expires < today

    def covers(self, pack: str, check: str, current: float, proposed: float) -> bool:
        """Whether this approval names exactly this lowering."""
        return (self.action == "pack.ratchet" and self.pack == pack
                and self.check == check and self.from_floor == current
                and self.to_floor == proposed)


def parse_ratchet_approval(text: str) -> RatchetApproval:
    """Parse a ``key=value; ...`` owner approval, refusing anything incomplete.

    The approval must name its owner, its evidence ``ref``, its pack and check,
    the ``from_floor``/``to_floor`` it authorizes and a positive ``revision``;
    an optional ``expires`` date bounds it.
    """
    fields: dict[str, str] = {}
    for part in str(text or "").split(";"):
        if not part.strip():
            continue
        key, sep, value = part.partition("=")
        if not sep:
            raise PackRefused(OWNER_APPROVAL_REQUIRED,
                              f"owner approval field {part.strip()!r} must be key=value")
        fields[key.strip()] = value.strip()
    unknown = sorted(set(fields) - set(APPROVAL_KEYS))
    if unknown:
        raise PackRefused(OWNER_APPROVAL_REQUIRED,
                          f"unknown owner approval field(s): {', '.join(unknown)}")
    missing = sorted({"owner", "ref", "pack", "check", "from_floor", "to_floor",
                      "revision"} - set(fields))
    if missing:
        raise PackRefused(OWNER_APPROVAL_REQUIRED,
                          f"owner approval missing {', '.join(missing)}")
    try:
        from_floor, to_floor = float(fields["from_floor"]), float(fields["to_floor"])
        revision = int(fields["revision"])
    except ValueError as exc:
        raise PackRefused(OWNER_APPROVAL_REQUIRED,
                          f"owner approval has a non-numeric field: {exc}") from exc
    if revision < 1 or not fields["owner"] or not fields["ref"]:
        raise PackRefused(OWNER_APPROVAL_REQUIRED,
                          "owner approval needs a non-empty owner and ref and revision >= 1")
    return RatchetApproval(fields["owner"], fields["ref"], fields["pack"], fields["check"],
                           from_floor, to_floor, revision,
                           fields.get("action", "pack.ratchet"), fields.get("expires", ""))


def lower_ratchet(current: float | None, proposed: float, *, pack: str = "",
                  check: str = "", approval: RatchetApproval | None = None,
                  seen: "frozenset[str] | set[str]" = frozenset(),
                  today: str = "") -> float:
    """Return the new ratchet floor, refusing a lowering without a bound approval.

    Raising (or setting an initial floor) is free; lowering is a floor change,
    which the project's integration constraints authorize only through a dated
    owner decision, so it is refused by name until a **bound** approval names
    exactly this (pack, check, from_floor, to_floor) — one that is not expired
    and whose ``ref`` has not already been replayed.
    """
    if current is None or proposed >= current:
        return proposed
    code = OWNER_APPROVAL_REQUIRED
    if not isinstance(approval, RatchetApproval):
        raise PackRefused(
            code, f"lowering the ratchet from {current:g} to {proposed:g} requires a "
            "bound owner approval (owner/ref/pack/check/from_floor/to_floor/revision)")
    if approval.ref in seen:
        raise PackRefused(code, f"owner approval {approval.ref!r} has already been used")
    if approval.expired(today):
        raise PackRefused(code, f"owner approval {approval.ref!r} expired on "
                                f"{approval.expires}")
    if not approval.covers(pack, check, current, proposed):
        raise PackRefused(
            code, f"owner approval {approval.ref!r} names "
            f"{approval.pack}.{approval.check} {approval.from_floor:g}->{approval.to_floor:g}, "
            f"not {pack}.{check} {current:g}->{proposed:g}")

    return proposed


def recorded_approval_refs(approvals: Mapping[str, str]) -> set[str]:
    """The refs already recorded in ``[approvals]``, for the replay guard."""
    refs: set[str] = set()
    for record in approvals.values():
        try:
            refs.add(parse_ratchet_approval(record).ref)
        except PackRefused:
            continue
    return refs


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


def _walk(root: Path) -> list[tuple[str, bool]]:
    """Every entry under ``root`` as ``(relative posix path, is_dir)``, sorted.

    Refuses any symlink — Otto never resolves a pack path outside the pack — and
    never follows one, so a link into another tree cannot contribute bytes.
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
                    rows.append((rel, True))
                    stack.append((f"{rel}/", Path(entry.path)))
                else:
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

    ``selection`` is an ``otto.config.PackSelection`` (read by attribute so this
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
                pack_id: str) -> dict[str, Any]:
    """Preview removing one selected pack. Reads only; writes nothing.

    The destructive apply and its deselect-before-delete proof belong to the
    safe-removal transaction (``PK-4b-core``), not to this preview. The preview
    names what an apply would touch and what it must refuse: the selection entry,
    the vendored (or local, workspace-authored) tree, the pack's override file,
    and the tracked ``bindings/<pack>/`` answers the workspace owns. A selected
    pack another selected pack ``requires`` blocks removal; a pack with active
    ``select`` entries must be deselected first.
    """
    root = Path(root)
    chosen = next((entry for entry in selections if entry.id == pack_id), None)
    if chosen is None:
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
    if chosen.vendor and (root / chosen.vendor).is_dir() and not (root / chosen.vendor).is_symlink():
        tree = [f"{chosen.vendor}/{rel}" for rel, is_dir in _walk(root / chosen.vendor) if not is_dir]
    overrides = f".otto/overrides/{pack_id}.toml"
    bindings = f"bindings/{pack_id}"
    return {
        "id": pack_id,
        "origin": chosen.origin,
        "selected": list(chosen.select),
        "would_delete": tree,
        "would_delete_override": overrides if (root / overrides).is_file() else None,
        "workspace_owned_kept": bindings if (root / bindings).is_dir() else None,
        "local_pack_is_workspace_authored": chosen.origin == "local",
        "blockers": blockers,
        "deselect_first": bool(chosen.select),
        "applies": False,
    }
