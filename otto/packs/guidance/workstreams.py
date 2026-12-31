"""Read-only, role-aware discovery of authored agent workstreams."""
from __future__ import annotations

from dataclasses import asdict, dataclass, replace
import json
from pathlib import Path
import re
from urllib.parse import quote
from xml.etree import ElementTree as ET

from ...markdown import section
from ...skills import SkillConfig
from ...skills.documents import AgentDocument, discover_documents, role_bindings, package_resource_root


@dataclass(frozen=True)
class Workstream:
    id: str
    title: str
    description: str
    path: str
    owner: str | None
    scope: str
    canonical_id: str = ""
    origin: str = ""
    parent: str | None = None
    parent_id: str | None = None
    applies_to: tuple[str, ...] = ()
    skill: bool = False
    skill_name: str | None = None
    package_version: str | None = None
    content_sha256: str = ""
    replaces: str | None = None
    extends: str | None = None
    extends_id: str | None = None
    extension_chain: tuple[str, ...] = ()
    children: tuple[str, ...] = ()
    masked_sha256: str | None = None


@dataclass(frozen=True)
class SearchResult:
    role: str | None
    query: str
    scope: str
    workstreams: tuple[Workstream, ...]


def _words(text: str) -> tuple[str, ...]:
    return tuple(re.findall(r"[^\W_]+", text.casefold()))


def _normalized(text: str) -> str:
    return " ".join(text.casefold().split())


def _relevance(document: AgentDocument, query: str) -> tuple[int, ...] | None:
    terms = _words(query)
    if not query.strip():
        return (0, 0, 0, 0, 0, 0)
    names = (document.relative.stem, document.relative.name, document.title)
    exact = int(_normalized(query) in {_normalized(name) for name in names})
    if not terms:
        return (exact, 0, 0, 0, 0, 0) if exact else None
    fields = (
        _words(document.relative.stem),
        _words(document.title),
        _words(document.description),
        _words(section(document.body, "When to use")),
        _words(section(document.body, "Outcome")),
    )
    counts = [0] * len(fields)
    for term in dict.fromkeys(terms):
        hit = next((i for i, words in enumerate(fields)
                    if any(word.startswith(term) for word in words)), None)
        if hit is None:
            return (1, 0, 0, 0, 0, 0) if exact else None
        counts[hit] += 1
    return (exact, *counts)


def search_workstreams(root: Path, config: SkillConfig, *,
                       role: str | None = None, query: str = "",
                       all_roles: bool = False, shared_only: bool = False,
                       include_shared: bool = True, composed=None) -> SearchResult:
    """Discover the same sources as skill packaging; do not infer authority.

    ``composed`` is the caller's one pack composition (PK-5b), so a pack's own
    workstreams are searchable exactly as the packaging reader admits them.
    """
    return select_workstreams(discover_documents(root, config, composed=composed), role=role,
                              query=query, all_roles=all_roles, shared_only=shared_only,
                              include_shared=include_shared)


def select_workstreams(documents: tuple[AgentDocument, ...], *,
                       role: str | None = None, query: str = "",
                       all_roles: bool = False, shared_only: bool = False,
                       include_shared: bool = True) -> SearchResult:
    """One role selector for CLI search and generated role navigation."""
    if shared_only and (all_roles or not include_shared):
        raise ValueError("shared-only conflicts with all-roles or no-shared")
    documents = tuple(doc for doc in documents if doc.effective)
    roles = {doc.relative.stem for doc in documents if doc.kind == "role"}
    if role is not None and role not in roles:
        raise ValueError(f"unknown role {role!r}; available: {', '.join(sorted(roles)) or '(none)'}")
    scope = ("shared" if shared_only else "role" if role and not all_roles else "all")
    if not include_shared:
        scope += "-no-shared"
    matches = []
    by_id = {doc.canonical_id: doc for doc in documents}
    for doc in documents:
        if doc.kind != "workstream":
            continue
        owner = doc.owner
        if owner is None:
            if not include_shared:
                continue
            category = "shared"
            group = 1 if role else 0
        else:
            if shared_only or (role is not None and owner != role and not all_roles):
                continue
            category = ("own-role" if owner == role else "other-role") if role else "role"
            group = (0 if owner == role else 2) if role else 0
        relevance = _relevance(doc, query)
        if relevance is None:
            continue
        path = doc.source_path
        workstream = Workstream(doc.relative.stem, doc.title, doc.description,
                                path, owner, category, doc.canonical_id, doc.origin,
                                doc.parent, doc.parent_id, doc.applies_to,
                                doc.skill, doc.skill_name, doc.package_version, doc.content_sha256,
                                doc.replaces, doc.extends, doc.extends_id, doc.extension_chain,
                                doc.children, doc.masked_sha256)
        # Keep the existing query ranking. For equal relevance, parent and
        # child share one key and the parent precedes its children.
        parent_path = by_id[doc.parent_id].source_path if doc.parent_id else path
        ordering = (parent_path, bool(doc.parent_id), path, doc.canonical_id)
        matches.append((group, tuple(-value for value in relevance), ordering, workstream))
    matches.sort(key=lambda item: item[:3])
    return SearchResult(role, query, scope, tuple(item[3] for item in matches))


def _xml_safe(value: str) -> str:
    # ElementTree escapes markup but does not reject illegal XML 1.0 characters.
    if any(not (c in "\t\r\n" or 0x20 <= ord(c) <= 0xD7FF
                or 0xE000 <= ord(c) <= 0xFFFD or 0x10000 <= ord(c) <= 0x10FFFF)
           for c in value):
        raise ValueError("workstream output contains a character not representable in XML 1.0")
    return value


def render_workstreams(result: SearchResult, format: str = "text") -> str:
    if format == "json":
        return json.dumps(asdict(result), ensure_ascii=False, indent=2) + "\n"
    if format == "xml":
        root = ET.Element("workstreams", {
            "role": _xml_safe(result.role or ""),
            "query": _xml_safe(result.query), "scope": result.scope,
        })
        groups: dict[str, ET.Element] = {}
        for item in result.workstreams:
            parent = root
            if result.role is not None:
                tag = "other-roles" if item.scope == "other-role" else item.scope
                if tag not in groups:
                    groups[tag] = ET.SubElement(root, tag)
                parent = groups[tag]
            node = ET.SubElement(parent, "workstream", {
                "id": _xml_safe(item.id), "path": _xml_safe(item.path),
                "role": _xml_safe(item.owner or "shared"), "scope": item.scope,
                "canonical-id": _xml_safe(item.canonical_id), "origin": _xml_safe(item.origin),
                "parent": _xml_safe(item.parent or ""), "parent-id": _xml_safe(item.parent_id or ""),
                "applies-to": _xml_safe(",".join(item.applies_to)),
                "skill": "true" if item.skill else "false",
                "skill-name": _xml_safe(item.skill_name or ""),
                "package-version": _xml_safe(item.package_version or ""),
                "content-sha256": item.content_sha256,
                "replaces": _xml_safe(item.replaces or ""),
                "masked-sha256": item.masked_sha256 or "",
                "extends": _xml_safe(item.extends or ""),
                "extends-id": _xml_safe(item.extends_id or ""),
            })
            ET.SubElement(node, "title").text = _xml_safe(item.title)
            ET.SubElement(node, "description").text = _xml_safe(item.description)
            for identity in item.extension_chain:
                ET.SubElement(node, "base").text = _xml_safe(identity)
            for identity in item.children:
                ET.SubElement(node, "child").text = _xml_safe(identity)
        ET.indent(root, space="  ")
        return ET.tostring(root, encoding="unicode") + "\n"
    if format == "text":
        return "".join(
            f"[{item.scope}: {item.owner or 'shared'}] {item.title}\n"
            f"  {item.description}\n  {item.path} ({item.canonical_id})\n"
            + (f"  Parent: {item.parent_id}\n" if item.parent_id else "")
            + (f"  Extends: {' → '.join(item.extension_chain)}\n" if item.extension_chain else "")
            + (f"  Children: {', '.join(item.children)}\n" if item.children else "")
            + (f"  Masks {item.replaces} ({item.masked_sha256})\n" if item.replaces else "")
            for item in result.workstreams
        )
    raise ValueError(f"unknown workstream output format {format!r}")


def _label(title: str) -> str:
    return re.sub(r"([\\\[\]])", r"\\\1", title)


def _link(identity: str) -> str:
    return quote(identity, safe=":/-._~")


def _workspace_data(root: Path) -> dict:
    from ...config import _read_validator
    return _read_validator(root).data if (root / "otto.toml").is_file() else {}


def selected_settings(root: Path):
    """Use the same catalogue resolver as settings and the upgrade preview.

    The workspace's own ``[[packs]]`` selection is the composition the template
    is resolved from (see :func:`otto.templates.workspace_packs`), so a setting
    a selected ``git`` or ``local`` pack declares is effective.
    """
    from ...templates import organisation_bundle, workspace_packs
    selection = _workspace_data(root).get("organisation")
    if not selection:
        return {}
    # During upgrade the source files still carry the previous pin. The
    # caller has validated the selection against the proposed distribution.
    bundle = organisation_bundle(selection["name"], packs=workspace_packs(root))
    return bundle.resolve_settings(selection.get("overrides", {}))


def selected_setting_inventory(root: Path):
    """The admitted setting anchors of the selected organisation, or ``None``.

    ``None`` means no organisation is selected, so the renderer keeps the
    legacy permissive behaviour. Otherwise the returned set is exactly the
    inventory ``OrganisationBundle.resolve_settings`` enforces: a workspace
    setting heading outside it can never be an effective override.
    """
    from ...templates import organisation_bundle, workspace_packs
    selection = _workspace_data(root).get("organisation")
    if not selection:
        return None
    bundle = organisation_bundle(selection["name"], packs=workspace_packs(root))
    return frozenset(setting.anchor for setting in bundle.entry.settings)


def _chain(doc: AgentDocument, by_id, link) -> str:
    return " → ".join(f"[{_label(by_id[key].title)}]({link(by_id[key])})"
                      for key in doc.extension_chain)


def role_sections(role: str | None, documents: tuple[AgentDocument, ...], *, link=None,
                  root: Path | None = None) -> dict[str, str]:
    """Render role attention and the selected workstream graph without assigning a role."""
    by_id = {doc.canonical_id: doc for doc in documents if doc.effective}
    result = select_workstreams(tuple(by_id.values()), role=role)
    if link is None:
        link = lambda doc: _link(doc.canonical_id)

    def row(item: Workstream, *, describe=True) -> str:
        doc = by_id[item.canonical_id]
        value = f"[{_label(item.title)}]({link(doc)})"
        if doc.extension_chain:
            value += " extends " + _chain(doc, by_id, link)
        if doc.replaces:
            value += f" (masks [{_label(doc.replaces)}]({_link(doc.replaces)}) at {doc.masked_sha256})"
        return value + (f" — {item.description}" if describe else "")

    def grouped(items: list[Workstream], *, describe=True) -> str:
        members = {item.canonical_id for item in items}
        children: dict[str, list[Workstream]] = {}
        for item in items:
            if item.parent_id:
                children.setdefault(item.parent_id, []).append(item)
        rows = []
        emitted: set[str] = set()
        for item in items:
            if item.parent_id and item.parent_id in members:
                continue
            if item.parent_id:
                if item.parent_id in emitted:
                    continue
                parent = by_id[item.parent_id]
                rows.append(f"- [{_label(parent.title)}]({link(parent)}) (parent)")
                rows.extend("  - " + row(child, describe=describe)
                            for child in children[item.parent_id])
                emitted.add(item.parent_id)
                continue
            rows.append("- " + row(item, describe=describe))
            rows.extend("  - " + row(child, describe=describe)
                        for child in children.get(item.canonical_id, ()))
        return "\n".join(rows)

    bindings = role_bindings(tuple(by_id.values()))
    binds = ["- " + row(item, describe=False) for item in result.workstreams
             if item.owner is None and role in item.applies_to]
    settings = []
    selected = selected_settings(root) if root is not None else {}
    admitted_settings = selected_setting_inventory(root) if root is not None else None
    for binding in bindings:
        if role not in binding.roles:
            continue
        target = link(binding.document) + "#" + binding.anchor
        entry = f"- [{_label(binding.title)}]({target})"
        if binding.kind == "clause":
            binds.append(entry)
        default = binding.document.origin == "otto"
        setting = selected.get(binding.anchor)
        # The organisation admits only the settings it declares, so a workspace
        # heading outside that inventory is never effective: this is exactly the
        # inventory ``resolve_settings`` refuses an undeclared override against.
        admitted = admitted_settings is None or binding.anchor in admitted_settings
        if setting and default:
            effective = f"otto:settings?effective#{binding.anchor}"
            entry += (f" (default {setting.default} {setting.unit}, "
                      f"[effective {setting.value} {setting.unit}]({effective})"
                      f" from `{setting.source}`, [used here]({setting.consumer}))")
        elif setting:
            entry += " (workspace guidance only, see the selected value above)"
        elif default:
            overridden = admitted and any(
                other.kind == "setting" and other.anchor == binding.anchor
                and other.document.origin != "otto" for other in bindings)
            entry += " (default)" if overridden else " (default and effective)"
        else:
            entry += (" (effective workspace override)" if admitted
                      else " (not admitted by the selected organisation)")
        settings.append(entry)
    own = [item for item in result.workstreams if item.owner == role]
    shared = [item for item in result.workstreams if item.owner is None]
    return {"workstreams": grouped(own),
            "shared-workstreams": grouped(shared, describe=False),
            "your-workstreams": grouped(list(result.workstreams)),
            "also-binds-you": "\n".join(binds),
            "settings-you-use": "\n".join(settings)}


def render_role_document(document: AgentDocument, inventory: tuple[AgentDocument, ...],
                         *, root: Path | None = None) -> str:
    """Replace even legacy lists at read time. Never use a saved list as input."""
    from ...markdown import _heading_spans
    from ...views import _blank_fences, _index_parts

    if document.kind != "role" or not document.effective:
        return document.body
    sections = role_sections(document.relative.stem, inventory, root=root)
    body = document.body.rstrip("\n")
    legacy = False
    for region, title in (("workstreams", None), ("shared-workstreams", None),
                          ("your-workstreams", "Your workstreams"),
                          ("also-binds-you", "Also binds you"),
                          ("settings-you-use", "Settings you use")):
        start, end = f"<!-- {region}:start -->", f"<!-- {region}:end -->"
        content = sections[region] or "None."
        visible = _blank_fences(body)
        if start in visible or end in visible:
            before, after = _index_parts(visible, document.canonical_id, region)
            body = (body[:len(before)] + start + "\n" + content + "\n" + end
                    + body[len(body) - len(after):])
            legacy |= title is None
        elif title:
            # A pasted read-time page has headings but no view markers.
            spans = _heading_spans(body, 2)
            matches = [i for i, span in enumerate(spans) if span[0] == title]
            if len(matches) > 1:
                raise ValueError(f"{document.canonical_id}: duplicate {title} section")
            if matches:
                i = matches[0]
                following = spans[i + 1][1] if i + 1 < len(spans) else len(body)
                body = body[:spans[i][1]] + f"## {title}\n\n{content}\n\n" + body[following:]
            elif not (legacy and region == "your-workstreams"):
                body += f"\n\n## {title}\n\n{content}"
    return body + "\n"


@dataclass(frozen=True, order=True)
class GuidanceUse:
    kind: str
    name: str
    source: str
    rule: str


def guidance_uses(root: Path, config: SkillConfig, inventory: tuple[AgentDocument, ...],
                  *, composed=None) -> dict[str, tuple[GuidanceUse, ...]]:
    """Index data declarations only. Do not import adapters or execute registrations.

    ``composed`` is the caller's one pack composition (PK-5b): each selected
    pack's ``templates/`` layer is indexed exactly as ``discover_templates``
    admits it, so reverse navigation never disagrees with creation.
    """
    from . import agent_tests
    from ... import declarations, templates
    from ...config import read_declaration
    from ...ids import SourceLocation
    from ...skills.builder import _real_anchors
    from ...skills.documents import effective_document

    root = root.resolve()
    data = _workspace_data(root)
    package = package_resource_root().resolve()
    local = f"workspace:{config.workspace_name}"
    by_id = {doc.canonical_id: doc for doc in inventory}
    by_path = {doc.path: doc for doc in inventory}
    sources = {doc.root / doc.source_root for doc in inventory} | {root / config.source_root}
    uses: dict[str, set[GuidanceUse]] = {}

    def add(kind, name, source, ref, owner=root):
        if not isinstance(ref, str) or not ref.strip():
            raise ValueError(f"{source}: expected a rule source")
        identity, sep, anchor = ref.partition("#")
        if identity.startswith(("otto:", "workspace:", "pack:")):
            doc = by_id.get(identity)
            if doc is None:
                raise ValueError(f"{source}: missing guidance identity {identity!r}")
        else:
            path = owner / identity
            doc = by_path.get(path)
            if doc is None:
                # A guard can cite a policy outside the guidance inventory.
                if path.suffix == ".md" and any(path.is_relative_to(folder) for folder in sources):
                    raise ValueError(f"{source}: missing guidance source {ref!r}")
                return
        selected = effective_document(doc, by_id)
        if sep and anchor not in _real_anchors(selected.body):
            raise ValueError(f"{source}: missing heading {anchor!r} in {selected.canonical_id}")
        if selected.kind != "workstream":
            if kind == "Template":
                raise ValueError(f"{source}: {ref!r} is not a workstream")
            return
        rule = selected.canonical_id + sep + anchor
        use = GuidanceUse(kind, name, source, rule)
        for key in (selected.canonical_id, *selected.extension_chain):
            uses.setdefault(key, set()).add(use)

    # Enumerate the same manifests creation admits: `templates.discover_templates`
    # (and `_manifest_paths`) resolves every package and workspace manifest, so
    # reverse navigation must not narrow the inventory to a selected organisation's
    # declared `project_templates` -- that default is not an admission boundary and
    # omitting a manifest here would leave the manifest reader and generated
    # backlinks disagreeing about authority (TM R1.6).
    layers = [(package, package / "templates", "otto", package, None),
              (root, root / data.get("paths", {}).get("templates", "templates"), local, root, None)]
    for pack in (composed.packs if composed is not None else ()):
        # A pack plays the workspace's ``source_root`` role, so its origin is its
        # own ``pack:<id>`` prefix while a template's relative references still
        # resolve against the pack directory itself.
        layers.append((pack.root, pack.root / "templates", f"pack:{pack.id}",
                       pack.root.parent, pack))
    for owner, folder, origin, base, pack in layers:
        if origin == local and folder == package / "templates":
            continue
        where = SourceLocation(folder.name, 1)
        for path in templates._manifest_paths(owner, folder, origin, where):
            manifest, _ = read_declaration(path)
            source = f"{origin}:resource/{path.relative_to(base).as_posix()}"
            if not isinstance(manifest.get("workstream"), str) or manifest.get("name") != path.parent.name:
                raise ValueError(f"{source}: expected a named template and workstream")
            if pack is not None and not templates._pack_template_activated(
                    composed, pack, manifest["name"], path):
                continue
            add("Template", manifest["name"], source, manifest["workstream"], owner)

    commands, errors = declarations.discover_declarations(
        root, data.get("transitions", {}).get("directory"))
    if errors:
        raise errors[0]
    for command in commands:
        source = f"{local}:resource/{command.path}"
        if command.authority:
            add("Command", command.name, source, command.authority["source"])
        for rule in command.guards:
            add("Command", command.name, source, rule["source"])
    cases = root / agent_tests.CASES_DIR
    if any(p.is_symlink() for p in (cases, *cases.parents) if p != root and p.is_relative_to(root)):
        raise ValueError(f"unsafe agent-test directory: {cases}")
    if any(path.is_symlink() for path in cases.glob("*.md")):
        raise ValueError(f"unsafe agent-test link under {cases}")
    for case in agent_tests.load_cases(root).values():
        source = f"{local}:resource/{case.path.relative_to(root).as_posix()}"
        for ref in case.covers:
            add("Agent test", case.id, source, ref)
    return {key: tuple(sorted(rows)) for key, rows in uses.items()}


def _child_list(body: str, children: dict[str, str]) -> str:
    """Collect whole-child links in one list in the derived page only.

    Keep the wording in the prose. Anchors, replaced originals, supporting
    examples and code are independent of grouping and keep their links.
    """
    from ...skills.builder import _active_lines, _LINK, _mask_code_spans

    lines = body.splitlines(keepends=True)
    visible = "".join(line if live else re.sub(r"[^\n]", " ", line)
                      for line, live in zip(lines, _active_lines(lines)))
    parts = []
    start = 0
    for match in _LINK.finditer(_mask_code_spans(visible)):
        if match[2] in children and match[1].startswith("["):
            parts.append(body[start:match.start()])
            parts.append(body[match.start(1) + 1:match.end(1) - 1])
            start = match.end()
    parts.append(body[start:].rstrip("\n"))
    rows = [f"- [{_label(title)}]({target})" for target, title in children.items()]
    return "".join(parts) + "\n\n## Child workstreams\n\n" + "\n".join(rows) + "\n"


def render_guidance(document: AgentDocument, inventory: tuple[AgentDocument, ...],
                    root: Path, config: SkillConfig, *, portable: bool,
                    composed=None, use_index=None) -> str:
    """Render selected navigation without redirecting authored links.

    Named overlays declared in ``[guidance.overlays]`` compose after the
    document they extend, in declaration-name order. Composition is additive:
    the packaged document is never masked, so overlays stay valid across a pin
    bump and ``otto upgrade`` preserves them until their target disappears.
    """
    from ...skills.builder import _rewrite_links

    if document.kind == "role":
        document = replace(document, body=render_role_document(document, inventory, root=root))
    body = _rewrite_links(document, document.root or root, portable=portable, inventory=inventory)

    def _compose_overlays(body: str) -> str:
        targets = (document.canonical_id, document.replaces)
        bindings = sorted({(name, source) for target in targets if target
                           for name, source in config.overlays_for(target)})
        for name, source in bindings:
            text = (root / source).read_text(encoding="utf-8").strip("\n")
            body += f"\n## Overlay: {name}\n\n{text}\n"
        return body

    if document.replaced_by:
        return (f"**Superseded.** Use the [selected document]({_link(document.replaced_by)}). "
                "This original is for inspection only.\n\n" + body)
    if document.replaces:
        body = (f"**Whole-document replacement.** This masks the "
                f"[inherited default]({_link(document.replaces)}) at SHA-256 "
                f"`{document.masked_sha256}`. Check upstream changes against local work. "
                "Current decisions, holds and spent review rounds still apply.\n\n" + body)
    if document.kind != "workstream":
        return _compose_overlays(body)
    by_id = {doc.canonical_id: doc for doc in inventory}

    def link(doc: AgentDocument) -> str:
        return _link(doc.canonical_id)

    if document.children:
        children = {}
        for key in document.children:
            child = by_id[key]
            target = link(child)
            if not portable and child.root == document.root:
                target = "repo/" + quote(child.source_path, safe="/")
            children[target] = child.title
        body = _child_list(body, children)
    if document.extension_chain:
        body += "\n## Extends\n\n" + _chain(document, by_id, link) + "\n"
    if document.parent_id:
        parent = by_id[document.parent_id]
        body += f"\nParent workstream — [{_label(parent.title)}]({link(parent)})\n"
    if use_index is None:
        use_index = guidance_uses(root, config, inventory, composed=composed)
    uses = use_index.get(document.canonical_id, ())
    if uses:
        body += "\n## Used by\n\n"
        for use in uses:
            identity, sep, anchor = use.rule.partition("#")
            rule = _link(identity) + sep + quote(anchor)
            body += (f"- {use.kind} [{_label(use.name)}]({_link(use.source)})"
                     f" — [{_label(use.rule)}]({rule})\n")
    return _compose_overlays(body)


def activate() -> None:
    """Hand the role-section renderer to :mod:`otto.views`.

    §2 forbids ``engine`` from importing ``packs``, so the workstream index views
    render role sections through the seam instead of importing this module.
    Importing this module registers nothing: the composition root calls this once
    the guidance pack is in the effective PK-S selection
    (``otto.bootstrap.composition.compose_guidance``).
    """
    from ...views import register_role_sections
    register_role_sections(role_sections)
