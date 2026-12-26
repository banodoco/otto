"""Canonical Markdown-first agent document discovery and validation.

Only `skill: true` opts a source document into packaging. Directories describe
ownership, not its skill name; the stem supplies a stable namespaced name.
This source reader intentionally has no knowledge of legacy SKILL.md packages.
"""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, replace
from functools import cached_property
from hashlib import sha256
from pathlib import Path
import re
import os
from collections.abc import Mapping

from otto.markdown import frontmatter, headings, section, markdown_heading_anchors
from . import SkillConfig


SKILL_NAME_MAX_LENGTH = 64

_NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*\Z")
_SECTION_NAMES = {
    "role": ("Responsibility", "Authority", "Responsibilities", "Handoff"),
    "workstream": ("When to use", "Outcome", "Inputs", "Procedure", "Completion"),
}


def routing_table_headers(text: str) -> tuple[int, ...]:
    """Locate real route-to-model-family tables, not role/mode tables or examples.

    Column names identify the contract; model-family values stay in the authored
    policy. Offsets let generated-view validation distinguish an owned copy from
    another authored table elsewhere in the same document.
    """
    found: list[int] = []
    previous: tuple[int, list[str]] | None = None
    fence: str | None = None
    fence_size = 0
    offset = 0
    family_columns = {"claude", "codex", "model", "models", "family", "model family", "model families"}
    for line in text.splitlines(keepends=True):
        start, offset = offset, offset + len(line)
        plain = line.rstrip("\r\n")
        if fence is not None:
            if re.fullmatch(r"[ ]{0,3}" + re.escape(fence) + "{" + str(fence_size) + r",}[ \t]*", plain):
                fence, fence_size = None, 0
            previous = None
            continue
        opening = re.match(r"^[ ]{0,3}(`{3,}|~{3,})", plain)
        if opening:
            marker = opening.group(1)
            fence, fence_size = marker[0], len(marker)
            previous = None
            continue
        if plain.startswith(("    ", "\t")) or "|" not in plain:
            previous = None
            continue
        cells = [cell.strip() for cell in re.split(r"(?<!\\)\|", plain.strip().strip("|"))]
        if (previous is not None and len(cells) == len(previous[1])
                and all(re.fullmatch(r":?-+:?", cell) for cell in cells)):
            columns = {re.sub(r"[`*_]", "", cell).strip().casefold() for cell in previous[1]}
            if "route" in columns and columns.intersection(family_columns):
                found.append(previous[0])
        previous = (start, cells)
    return tuple(found)


@dataclass(frozen=True)
class AgentDocument:
    path: Path
    relative: Path
    title: str
    description: str
    body: str
    kind: str
    skill: bool
    namespace: str
    origin: str = ""
    root: Path | None = None
    source_root: Path | None = None
    content_sha256: str = ""
    source_text: str = ""
    parent: str | None = None
    parent_id: str | None = None
    applies_to: tuple[str, ...] = ()
    replaces: str | None = None
    replaced_by: str | None = None
    package_version: str | None = None
    declared_pin: tuple[str, str | None] | None = None
    extends: str | None = None
    extension_chain: tuple[str, ...] = ()
    children: tuple[str, ...] = ()
    masked_sha256: str | None = None
    # Availability (``effective``) and activation are distinct. A role or
    # workstream is active only when its organisation chose it — the selected
    # template's declared operating model, or a document this workspace authors.
    # Everything else stays available in the inventory for inspection.
    active: bool = True

    @property
    def extends_id(self) -> str | None:
        return self.extension_chain[0] if self.extension_chain else None

    @cached_property
    def canonical_id(self) -> str:
        return self.origin + ":" + self.relative.with_suffix("").as_posix()

    @property
    def source_path(self) -> str:
        return (self.source_root / self.relative).as_posix()

    @property
    def owner(self) -> str | None:
        parts = self.relative.parts
        if parts[0] == "roles" and len(parts) >= 2:
            return self.relative.stem if len(parts) == 2 else parts[1]
        return None

    @property
    def effective(self) -> bool:
        return self.replaced_by is None

    @property
    def skill_name(self) -> str | None:
        return self.namespace + self.path.stem if self.skill else None


def _kind(relative: Path, sections: list[str], metadata: dict[str, str]) -> str:
    parts = relative.parts
    if len(parts) == 2 and parts[0] == "workstreams":
        # A plain supporting note in the flat layout has no procedure
        # structure. Even a partial procedure must pass all five checks.
        if (set(sections).intersection(_SECTION_NAMES["workstream"])
                or metadata.keys() & {"parent", "extends", "applies_to"}):
            return "workstream"
        return "reference"
    if len(parts) == 2 and parts[0] == "roles":
        return "role"
    if ((len(parts) == 3 and parts[0] == "roles")
            or (len(parts) == 3 and parts[:2] == ("shared", "workstreams"))):
        return "workstream"
    return "reference"


def package_resource_root() -> Path:
    """The same owned resource locator as the template reader, never the CWD."""
    from otto.templates import PACKAGE_ROOT
    return PACKAGE_ROOT


def _audience(value: str) -> tuple[str, ...]:
    roles = tuple(item.strip() for item in value.split(","))
    if (any(not _NAME.fullmatch(role) or role == "all" for role in roles)
            or len(set(roles)) != len(roles)):
        raise ValueError("applies_to must name distinct role IDs, not all")
    return roles


def parse_document(root: Path, path: Path, config: SkillConfig, *,
                   origin: str | None = None) -> AgentDocument:
    """Parse one authored document; reject symlinks and unsupported metadata."""
    root = Path(root).resolve()
    path = Path(path)
    if not path.is_absolute():
        path = root / path
    if path.is_symlink() or not path.is_file():
        raise ValueError("source must be a regular Markdown file, not a symlink")
    # Resolve the source as well as root: /var and /private/var alias on macOS.
    path = path.resolve()
    try:
        relative = path.relative_to(root / config.source_root)
    except ValueError as exc:
        raise ValueError(f"source must be under {config.source_root.as_posix()}/") from exc
    if not relative.parts or ".." in relative.parts or path.suffix != ".md":
        raise ValueError(f"source must be a regular .md document under {config.source_root.as_posix()}/")
    if not path.resolve().is_relative_to(root / config.source_root):
        raise ValueError(f"source resolves outside {config.source_root.as_posix()}/")

    raw = path.read_bytes()
    source_text = raw.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
    metadata, body = frontmatter(source_text)
    if set(metadata) - {"description", "skill", "parent", "extends", "applies_to"}:
        raise ValueError("only description, optional skill, parent, extends and applies_to metadata are supported")
    description = metadata.get("description", "")
    forbidden = next((char for char in description if char in "[]<>|\t\r\n"), None)
    if not description:
        reason = "empty"
    elif len(description) > 240:
        reason = "exceeds 240 characters"
    elif description != description.strip():
        reason = "leading or trailing whitespace"
    elif not description.endswith((".", "!", "?")):
        reason = "must end with '.', '!', or '?'"
    elif forbidden is not None:
        reason = f"contains forbidden character {forbidden!r}"
    else:
        reason = None
    if reason is not None:
        raise ValueError(
            f"{(config.source_root / relative).as_posix()}: description must be one plain-text "
            f"sentence of at most 240 characters ({reason})"
        )
    flag = metadata.get("skill", "false")
    if flag not in ("true", "false"):
        raise ValueError("skill must be the literal boolean true or false")
    if flag == "true" and any(part in (".", "..") or any(c in part for c in "\\\r\n")
                              for part in relative.parts[:-1]):
        raise ValueError("skill source directory cannot be represented by an ownership marker")
    if flag == "true" and not _NAME.fullmatch(path.stem):
        raise ValueError("skill filename must be a lowercase kebab-case name")
    if flag == "true":
        skill_name = config.namespace + path.stem
        if len(skill_name) > SKILL_NAME_MAX_LENGTH:
            raise ValueError(
                f"{(config.source_root / relative).as_posix()}: generated skill name "
                f"'{skill_name}' is {len(skill_name)} characters; limit is {SKILL_NAME_MAX_LENGTH}"
            )

    lines = [line for line in body.splitlines() if line.strip()]
    title = lines[0] if lines else ""
    if not title.startswith("# ") or not title[2:].strip():
        raise ValueError("document must start with a nonempty # title")
    actual = headings(body, 2)
    kind = _kind(relative, actual, metadata)
    parent = metadata.get("parent")
    if parent is not None and (kind != "workstream" or parent != parent.strip()):
        raise ValueError(f"{relative}: parent must be one workstream identity")
    extends = metadata.get("extends")
    if extends is not None and (kind != "workstream" or extends != extends.strip()):
        raise ValueError(f"{relative}: extends must name one workstream identity")
    audience = _audience(metadata["applies_to"]) if "applies_to" in metadata else ()
    if audience and (kind != "workstream" or relative.parts[0] == "roles"):
        raise ValueError(f"{relative}: applies_to is only for shared workstreams")
    cursor = 0
    for required in _SECTION_NAMES.get(kind, ()):
        try:
            pos = actual.index(required, cursor)
        except ValueError as exc:
            raise ValueError(f"missing or out-of-order section '## {required}'") from exc
        instructions = section(body, required)
        if not instructions:
            raise ValueError(f"section '## {required}' must contain actual instructions")
        if kind == "workstream" and (len(instructions) < 12 or instructions in ("TBD", "TODO")):
            raise ValueError(f"section '## {required}' needs substantive instructions (at least 12 characters)")
        cursor = pos + 1

    from otto import __version__
    origin = origin or f"workspace:{config.workspace_name}"
    return AgentDocument(path, relative, title[2:].strip(), description,
                         body, kind, flag == "true", config.namespace,
                         origin, root, config.source_root, sha256(raw).hexdigest(), source_text,
                         parent=parent, extends=extends, applies_to=audience,
                         package_version=__version__ if origin == "otto" else None,
                         declared_pin=config.declared_pin)


def _discover_origin(root: Path, config: SkillConfig, origin: str, *,
                     required: bool = False) -> tuple[AgentDocument, ...]:
    """Read one contained source tree using the canonical parser."""
    root = Path(root).resolve()
    agent_root = root / config.source_root
    # A dangling directory symlink has exists() == False; refuse it before
    # treating an absent agent source tree as an empty, removable package set.
    if any(item.is_symlink() for item in (agent_root, *agent_root.parents) if item != root and item.is_relative_to(root)):
        raise ValueError(f"{config.source_root.as_posix()}/ must be a real directory")
    if not agent_root.exists():
        if required:
            raise ValueError(f"missing packaged guidance source: {agent_root}")
        return ()
    if not agent_root.is_dir():
        raise ValueError(f"{config.source_root.as_posix()}/ must be a real directory")
    documents: list[AgentDocument] = []
    names: dict[str, Path] = {}
    # Refuse incomplete inventories before deriving stale package names.
    def traversal_error(error: OSError) -> None:
        raise error

    paths: list[Path] = []
    for directory, dirs, files in os.walk(agent_root, followlinks=False, onerror=traversal_error):
        for name in dirs + files:
            entry = Path(directory) / name
            if entry.is_symlink() and (name in dirs or not entry.exists()):
                raise ValueError(f"source tree contains a directory or dangling symlink: {entry}")
        paths.extend(Path(directory) / name for name in files if name.endswith(".md"))
    paths.sort()
    for path in paths:
        document = parse_document(root, path, config, origin=origin)
        name = document.skill_name
        if name is not None:
            if name in names:
                raise ValueError(
                    f"duplicate skill name {name}: {names[name]} and {document.relative}"
                )
            names[name] = document.relative
        documents.append(document)
    return tuple(documents)


@dataclass(frozen=True)
class RoleBinding:
    """One section-local audience annotation on a clause or setting.

    ``roles`` is the ``applies_to`` audience. ``when`` is an optional single
    ``scope.flag=value`` / ``scope.flag=*`` predicate: when present the binding
    is *conditional* and only a caller that supplies a matching
    :class:`otto.runtime.context.ExecutionContext` renders it. It defaults to
    ``None`` so every existing annotation keeps its unconditional meaning.
    """

    document: AgentDocument
    title: str
    anchor: str
    roles: tuple[str, ...]
    kind: str
    when: str | None = None


#: ``<!-- applies_to: <roles>[; when: <predicate>] -->`` — the only annotation form.
_APPLIES_TO = re.compile(
    r"<!-- applies_to: (?P<roles>[^;\n]+?)(?:; when: (?P<when>[^\n]+?))?"
    r" -->[ \t]*\r?\n?")


def _when(value: str | None, document: AgentDocument) -> str | None:
    """Validate one conditional ``when:`` predicate, or ``None`` when absent.

    The grammar and the known scopes/flags live with the runtime context; this
    reader only attaches the validated predicate, so an invalid annotation is
    reported against its document and fails the build closed.
    """
    if value is None:
        return None
    from otto.runtime.context import validate_when_predicate
    try:
        return validate_when_predicate(value)
    except ValueError as exc:
        raise ValueError(f"{document.canonical_id}: {exc}") from exc


def _bindings(document: AgentDocument) -> tuple[RoleBinding, ...]:
    """Read section-local audiences at stable headings, not examples in fences."""
    if document.relative not in (Path("operating-contract.md"), Path("settings.md")):
        return ()
    from .builder import _active_lines
    lines = document.body.splitlines(keepends=True)
    visible = [line if active else "\n"
               for line, active in zip(lines, _active_lines(lines))]
    headings_by_line = []
    for index, line in enumerate(visible):
        if re.match(r"^ {0,3}#{1,6}[ \t]+", line):
            headings_by_line.append(index)
    anchors = markdown_heading_anchors("".join(visible))
    if len(anchors) != len(headings_by_line):
        raise ValueError(f"{document.canonical_id}: cannot resolve heading anchors")
    seen: set[str] = set()
    rows: list[RoleBinding] = []
    annotated: set[int] = set()
    for index, (level, title, anchor) in zip(headings_by_line, anchors):
        raw = markdown_heading_anchors(visible[index])[0][2]
        if not raw or raw in seen:
            raise ValueError(f"{document.canonical_id}: duplicate or empty stable anchor {raw!r}")
        seen.add(raw)
        following = index + 1
        if following >= len(visible):
            continue
        annotation = _APPLIES_TO.fullmatch(visible[following])
        if annotation:
            if level == 1:
                raise ValueError(f"{document.canonical_id}: applies_to must name a clause or setting")
            annotated.add(following)
            rows.append(RoleBinding(
                document, title, anchor, _audience(annotation.group("roles")),
                "setting" if document.relative.name == "settings.md" else "clause",
                _when(annotation.group("when"), document)))
    if any(re.search(r"<!--\s*(?:applies_to|when)\b", line) and index not in annotated
           for index, line in enumerate(visible)):
        raise ValueError(f"{document.canonical_id}: malformed or misplaced applies_to annotation")
    return tuple(rows)


def role_bindings(documents: tuple[AgentDocument, ...]) -> tuple[RoleBinding, ...]:
    bindings = [binding for doc in documents for binding in _bindings(doc)]
    common = next((doc for doc in documents if doc.origin == "otto"
                   and doc.relative == Path("settings.md")), None)
    if common is not None:
        from .builder import _active_lines
        common_lines = common.body.splitlines(keepends=True)
        visible_common = "".join(line if active else "\n"
                                 for line, active in zip(common_lines, _active_lines(common_lines)))
        anchors = {anchor for level, _, anchor in markdown_heading_anchors(visible_common) if level > 1}
        defaults = {binding.anchor: binding for binding in bindings
                    if binding.kind == "setting" and binding.document == common}
        for doc in documents:
            if doc.origin == "otto" or doc.relative != Path("settings.md"):
                continue
            # The H1 names the page; subsequent headings identify overrides.
            lines = doc.body.splitlines(keepends=True)
            visible = "".join(line if active else "\n"
                              for line, active in zip(lines, _active_lines(lines)))
            overrides = {anchor: title for level, title, anchor in markdown_heading_anchors(visible)
                         if level > 1}
            unknown = overrides.keys() - anchors
            if unknown:
                raise ValueError(f"{doc.canonical_id}: unknown setting anchors: {', '.join(sorted(unknown))}")
            explicit = {binding.anchor: binding for binding in bindings
                        if binding.document == doc}
            for anchor, title in overrides.items():
                if anchor in defaults:
                    if anchor in explicit and set(explicit[anchor].roles) != set(defaults[anchor].roles):
                        raise ValueError(f"{doc.canonical_id}#{anchor}: a setting override cannot change its audience")
                    if anchor not in explicit:
                        bindings.append(RoleBinding(doc, title, anchor,
                                                    defaults[anchor].roles, "setting",
                                                    defaults[anchor].when))
    return tuple(bindings)


def _lookup(documents: tuple[AgentDocument, ...], identity: str) -> AgentDocument:
    if ":" in identity:
        matches = [doc for doc in documents if doc.canonical_id == identity]
    else:
        matches = [doc for doc in documents if doc.effective and doc.relative.stem == identity]
    if len(matches) != 1:
        choices = ", ".join(doc.canonical_id for doc in matches)
        raise ValueError(f"{'ambiguous' if matches else 'missing'} guidance identity {identity!r}"
                         + (f": {choices}" if choices else ""))
    return matches[0]


def effective_document(document: AgentDocument,
                       by_id: Mapping[str, AgentDocument]) -> AgentDocument:
    """Return the document that stands for ``document`` after permitted replacements.

    A replaced original resolves to its replacement; an effective document
    resolves to itself. This is the one resolver the manifest reader
    (``otto.templates``), selection, validation and reverse navigation
    (``otto.workstreams``) share, so they cannot disagree about which procedure
    an authored reference names (TM R1.6). ``by_id`` must be the inventory built
    with ``include_replaced=True``; a ``replaced_by`` target is present by
    construction, so a miss is a broken inventory and raises rather than
    silently falling back.
    """
    return by_id[document.replaced_by or document.canonical_id]


def qualified_source_target(documents: tuple[AgentDocument, ...], identity: str, *,
                            workspace: tuple[str, Path] | None = None) -> Path:
    """Resolve an exact original document or a contained resource of its origin.

    Resource targets are links to supporting files, not effective guidance rows.
    Neither lookup follows a replacement or guesses another source root.
    """
    matches = [doc for doc in documents if doc.canonical_id == identity]
    if len(matches) == 1:
        return matches[0].path
    if matches:
        raise ValueError(f"ambiguous guidance link {identity!r}")
    origins = {doc.origin: doc.root for doc in documents}
    if workspace:
        origins[workspace[0]] = workspace[1].resolve()
    for origin, root in origins.items():
        prefix = origin + ":resource/"
        if not identity.startswith(prefix):
            continue
        path = Path(identity[len(prefix):])
        if path.is_absolute() or not path.parts or ".." in path.parts or "\\" in path.as_posix():
            raise ValueError(f"unsafe guidance resource {identity!r}")
        target = root / path
        if any(part.is_symlink() for part in (target, *target.parents)
               if part != root and part.is_relative_to(root)):
            raise ValueError(f"unsafe guidance resource {identity!r}")
        resolved = target.resolve()
        if not resolved.is_relative_to(root) or not resolved.exists():
            raise ValueError(f"missing or unsafe guidance resource {identity!r}")
        return resolved
    raise ValueError(f"missing guidance identity {identity!r}")


def _pack_documents(pack, config: SkillConfig, activated) -> tuple[AgentDocument, ...]:
    """Read one selected pack's guidance tree as its own origin (PK-5b).

    A pack directory plays the workspace's ``source_root`` role, so a pack's
    ``roles/``/``workstreams/`` layout is read exactly like the workspace's and
    its documents carry a distinct ``pack:<id>`` origin, which keeps a pack
    name from ever shadowing a wheel or workspace one. ``activated`` is what the
    composer activated for this pack, so a document the pack never declared — or
    one ``[[packs]].select`` left out — stays inert (contract §3, decision 2).
    """
    pack_config = SkillConfig(f"{pack.id}-", Path(pack.root.name), config.output,
                              declared_pin=config.declared_pin)
    documents = _discover_origin(pack.root.parent, pack_config, f"pack:{pack.id}")
    declared = {(contribution.kind, contribution.id) for contribution in activated}
    sources = {contribution.source for contribution in activated}
    return tuple(
        document for document in documents
        if document.relative.as_posix() in sources
        or (document.relative.parts[0], document.relative.stem) in declared)


_snapshot = ContextVar("guidance_snapshot", default=None)


@contextmanager
def document_snapshot():
    """Share one guidance inventory across a read-only batch of renderers.

    Only wrap comparisons of the same stable inputs. Exit before publishing
    or refreshing files. Pack compositions keep their own validation cycle.
    """
    token = _snapshot.set({})
    try:
        yield
    finally:
        _snapshot.reset(token)


def discover_documents(root: Path, config: SkillConfig, *, composed=None,
                       include_replaced: bool = False) -> tuple[AgentDocument, ...]:
    """Read the selected guidance, sharing only within an explicit snapshot."""
    snapshot = _snapshot.get()
    if snapshot is None or composed is not None:
        return _discover_documents(root, config, composed=composed, include_replaced=include_replaced)
    key = (Path(root).resolve(), config, package_resource_root(), include_replaced)
    if key not in snapshot:
        snapshot[key] = _discover_documents(root, config, include_replaced=include_replaced)
    return snapshot[key]


def _discover_documents(root: Path, config: SkillConfig, *, composed=None,
                        include_replaced: bool = False) -> tuple[AgentDocument, ...]:
    """Resolve the one composed inventory, then validate the selected graph.

    The origins are the wheel base, then each selected pack (``composed``), then
    the workspace's own ``local`` layer last; with no ``[[packs]]`` selected the
    result is exactly today's wheel-plus-workspace pair. A replaced document
    remains an original source for qualified reads, never a second effective
    node. Relative Markdown links do not follow replacements.
    """
    if composed is not None:
        composed.require_composable()
    root = Path(root).resolve()
    package_root = package_resource_root()
    if package_root.is_symlink() or not package_root.is_dir():
        raise ValueError(f"missing or unsafe packaged guidance resource root: {package_root}")
    package_root = package_root.resolve()
    inherited = _discover_origin(
        package_root, SkillConfig("otto-", Path("guidance"), config.output,
                                  declared_pin=config.declared_pin),
        "otto", required=True)
    packs = tuple(doc for pack in (composed.packs if composed is not None else ())
                  for doc in _pack_documents(pack, config, composed.contributions(pack.id)))
    # A direct reader of the package's own source tree is not a second origin.
    # This identity comparison applies equally to installed and source layouts.
    if root / config.source_root == package_root / "guidance":
        local = ()
    else:
        local = _discover_origin(root, config, f"workspace:{config.workspace_name}")
    all_docs = (*inherited, *packs, *local)
    by_id = {doc.canonical_id: doc for doc in all_docs}
    if len(by_id) != len(all_docs):
        raise ValueError("duplicate canonical guidance IDs")
    replacements: dict[str, str] = {}
    claimed: set[str] = set()
    protected = {Path("operating-contract.md"), Path("run-contract.md"),
                 Path("settings.md"), Path("principles.md")}
    for source, target in config.replacements:
        original, selected = by_id.get(source), by_id.get(target)
        if (original is None or selected is None or original.origin != "otto"
                or selected.origin != f"workspace:{config.workspace_name}"
                or source in replacements or target in claimed
                or (config.replaceable is not None and source not in config.replaceable)
                or original.kind != selected.kind or original.owner != selected.owner
                or (original.kind == "role" and original.relative.stem != selected.relative.stem)
                or original.relative in protected or selected.relative in protected):
            raise ValueError(f"invalid guidance replacement {source!r} -> {target!r}")
        replacements[source] = target
        claimed.add(target)
    for source, target in replacements.items():
        by_id[source] = replace(by_id[source], replaced_by=target)
        by_id[target] = replace(by_id[target], replaces=source,
                                masked_sha256=by_id[source].content_sha256)
    effective = tuple(doc for doc in by_id.values() if doc.effective)

    roles: dict[str, str] = {}
    names: dict[str, str] = {}
    titles: dict[str, set[str]] = {}
    for doc in effective:
        if doc.kind == "role":
            role = doc.relative.stem
            if role in roles:
                raise ValueError(f"duplicate role {role!r}: {roles[role]} and {doc.canonical_id}; "
                                 "declare an explicit replacement")
            roles[role] = doc.canonical_id
        if doc.skill_name is not None:
            if doc.skill_name in names:
                raise ValueError(f"duplicate skill name {doc.skill_name}: "
                                 f"{names[doc.skill_name]} and {doc.canonical_id}")
            names[doc.skill_name] = doc.canonical_id

    # A renamed or differently opted-in byte-equivalent body is still an
    # authored copy, not a local policy overlay. This is a narrow exact-body
    # guard, not a semantic similarity or authority checker.
    package_bodies = {doc.body.strip(): doc.canonical_id
                      for doc in inherited}
    for doc in local:
        original_id = package_bodies.get(doc.body.strip())
        if original_id is not None:
            raise ValueError(f"copied inherited guidance: {doc.canonical_id} duplicates {original_id}")

    streams = tuple(doc for doc in effective if doc.kind == "workstream")

    def resolve(doc: AgentDocument, relation: str, identity: str) -> AgentDocument:
        target = _lookup(tuple(by_id.values()) if ":" in identity else streams, identity)
        selected = by_id[target.replaced_by or target.canonical_id]
        if selected.kind != "workstream":
            raise ValueError(f"{doc.canonical_id}: {relation} is not an effective workstream")
        return selected

    edges: dict[str, str] = {}
    extensions: dict[str, str] = {}
    children: dict[str, list[str]] = {}
    for doc in effective:
        if doc.kind == "workstream" and doc.owner is not None:
            if doc.owner not in roles:
                raise ValueError(f"{doc.relative}: role {doc.owner!r} has no definition")
            title = doc.title[0].upper() + doc.title[1:]
            seen = titles.setdefault(doc.owner, set())
            if title in seen:
                raise ValueError(f"{doc.relative}: duplicate workstream title {title!r} "
                                 f"under roles/{doc.owner}.md")
            seen.add(title)
        unknown = set(doc.applies_to) - roles.keys()
        if unknown:
            raise ValueError(f"{doc.canonical_id}: unknown roles in applies_to: {', '.join(sorted(unknown))}")
        if doc.parent:
            parent = resolve(doc, "parent", doc.parent)
            edges[doc.canonical_id] = parent.canonical_id
            children.setdefault(parent.canonical_id, []).append(doc.canonical_id)
        if doc.extends:
            base = resolve(doc, "extends", doc.extends)
            if base.owner is not None and base.owner != doc.owner:
                raise ValueError(f"{doc.canonical_id}: extends crosses role ownership")
            extensions[doc.canonical_id] = base.canonical_id
    for child, parent in edges.items():
        if child == parent or parent in edges:
            raise ValueError(f"{child}: self, cyclic or nested parent {parent}; only one level is allowed")
        by_id[child] = replace(by_id[child], parent_id=parent)
    for parent, members in children.items():
        by_id[parent] = replace(by_id[parent], children=tuple(sorted(members)))

    # Specialization is independent of grouping. Resolve only selected edges,
    # including self-edges created by a whole-document replacement.
    for start in extensions:
        chain = []
        seen = {start}
        node = start
        while node in extensions:
            node = extensions[node]
            if node in seen:
                raise ValueError(f"{start}: cyclic extends through {node}")
            seen.add(node)
            chain.append(node)
        by_id[start] = replace(by_id[start], extension_chain=tuple(chain))

    # Availability and activation stay separate. A role or workstream is active
    # only when it is chosen: a document this workspace authors is a deliberate
    # local choice, and an inherited document is active only when the selected
    # organisation's declared operating model names it. ``None`` keeps the legacy
    # unmanaged behaviour (every available document active) for callers that
    # build a configuration without a selection; an empty selection activates no
    # inherited role or workstream, while every document stays available here.
    activation = config.activation
    for identifier, doc in tuple(by_id.items()):
        # ``None`` keeps the legacy unmanaged behaviour: every available document
        # is active, but a replaced document never is — its local replacement
        # stands in for it. An explicit selection activates only the chosen
        # inherited call sites; everything else stays available for inspection.
        chosen = (activation is None
                  or doc.kind not in ("role", "workstream") or doc.origin != "otto"
                  or identifier in activation)
        by_id[identifier] = replace(doc, active=doc.effective and chosen)
    for binding in role_bindings(effective):
        unknown = set(binding.roles) - roles.keys()
        if unknown:
            raise ValueError(f"{binding.document.canonical_id}#{binding.anchor}: "
                             f"unknown roles in applies_to: {', '.join(sorted(unknown))}")
    return tuple(doc for doc in by_id.values() if include_replaced or doc.effective)


def document_provenance(doc: AgentDocument) -> dict:
    """Portable identity; a declared pin is not evidence that it is installed."""
    return {
        "id": doc.canonical_id, "origin": doc.origin, "path": doc.source_path,
        "kind": doc.kind, "owner": doc.owner, "title": doc.title,
        "description": doc.description, "skill": doc.skill,
        "skill_name": doc.skill_name, "effective": doc.effective, "active": doc.active,
        "package_version": doc.package_version,
        "declared_pin": ({"commit": doc.declared_pin[0], "tag": doc.declared_pin[1]}
                         if doc.declared_pin else None),
        "verified_commit": None, "content_sha256": doc.content_sha256,
        "replaces": doc.replaces, "replaced_by": doc.replaced_by,
        "parent": doc.parent, "parent_id": doc.parent_id,
        "children": list(doc.children), "masked_sha256": doc.masked_sha256,
        "extends": doc.extends, "extends_id": doc.extends_id,
        "extension_chain": list(doc.extension_chain),
        "applies_to": list(doc.applies_to),
    }


def read_document(root: Path, config: SkillConfig, identity: str, *,
                  composed=None) -> AgentDocument:
    inventory = discover_documents(root, config, composed=composed, include_replaced=True)
    doc = _lookup(inventory, identity)
    from .builder import _rewrite_links
    if doc.kind == "role" and doc.effective:
        from otto.workstreams import render_role_document
        doc = replace(doc, body=render_role_document(doc, inventory, root=Path(root)))
    _rewrite_links(doc, doc.root, inventory=inventory)
    return doc


def validate_documents(root: Path, config: SkillConfig, *, composed=None) -> list[str]:
    """One fail-closed validation entry for repository checks."""
    from otto.workstreams import guidance_uses
    try:
        inventory = discover_documents(root, config, composed=composed, include_replaced=True)
        guidance_uses(Path(root), config, inventory, composed=composed)
    except (OSError, UnicodeError, ValueError) as exc:
        return [f"agent documents: {exc}"]
    return []
