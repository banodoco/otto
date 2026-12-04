"""Read-only, role-aware discovery of authored agent workstreams."""
from __future__ import annotations

from dataclasses import asdict, dataclass
import json
from pathlib import Path
import re
from xml.etree import ElementTree as ET

from .markdown import section
from .skills import SkillConfig
from .skills.documents import AgentDocument, discover_documents, role_bindings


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
                       include_shared: bool = True) -> SearchResult:
    """Discover the same sources as skill packaging; do not infer authority."""
    return select_workstreams(discover_documents(root, config), role=role, query=query,
                              all_roles=all_roles, shared_only=shared_only,
                              include_shared=include_shared)


def select_workstreams(documents: tuple[AgentDocument, ...], *,
                       role: str | None = None, query: str = "",
                       all_roles: bool = False, shared_only: bool = False,
                       include_shared: bool = True) -> SearchResult:
    """One role selector for CLI search and generated role navigation."""
    if shared_only and (all_roles or not include_shared):
        raise ValueError("shared-only conflicts with all-roles or no-shared")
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
                                doc.replaces)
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
            })
            ET.SubElement(node, "title").text = _xml_safe(item.title)
            ET.SubElement(node, "description").text = _xml_safe(item.description)
        ET.indent(root, space="  ")
        return ET.tostring(root, encoding="unicode") + "\n"
    if format == "text":
        return "".join(
            f"[{item.scope}: {item.owner or 'shared'}] {item.title}\n"
            f"  {item.description}\n  {item.path} ({item.canonical_id})\n"
            + (f"  Parent: {item.parent_id}\n" if item.parent_id else "")
            for item in result.workstreams
        )
    raise ValueError(f"unknown workstream output format {format!r}")


def _label(title: str) -> str:
    return re.sub(r"([\\\[\]])", r"\\\1", title)


def role_sections(role: str | None, documents: tuple[AgentDocument, ...], *, link=None) -> dict[str, str]:
    """Render role attention and the selected workstream graph without assigning a role."""
    from urllib.parse import quote
    by_id = {doc.canonical_id: doc for doc in documents if doc.effective}
    result = select_workstreams(tuple(by_id.values()), role=role)
    if link is None:
        link = lambda doc: quote(doc.canonical_id, safe=":/-._~")

    def row(item: Workstream, *, describe=True) -> str:
        doc = by_id[item.canonical_id]
        value = f"[{_label(item.title)}]({link(doc)})"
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
    for binding in bindings:
        if role not in binding.roles:
            continue
        target = link(binding.document) + "#" + binding.anchor
        entry = f"- [{_label(binding.title)}]({target})"
        if binding.kind == "setting" and sum(
                other.kind == "setting" and other.anchor == binding.anchor
                and role in other.roles for other in bindings) > 1:
            entry += " (default)" if binding.document.origin == "otto" else " (workspace override)"
        (settings if binding.kind == "setting" else binds).append(entry)
    own = [item for item in result.workstreams if item.owner == role]
    shared = [item for item in result.workstreams if item.owner is None]
    return {"workstreams": grouped(own),
            "shared-workstreams": grouped(shared, describe=False),
            "your-workstreams": grouped(list(result.workstreams)),
            "also-binds-you": "\n".join(binds),
            "settings-you-use": "\n".join(settings)}


def render_role_document(document: AgentDocument, inventory: tuple[AgentDocument, ...]) -> str:
    """A read-time role view; never writes into an installed resource tree."""
    if document.kind != "role" or not document.effective:
        return document.body
    sections = role_sections(document.relative.stem, inventory)
    body = document.body.rstrip("\n")
    for region, title in (("your-workstreams", "Your workstreams"),
                          ("also-binds-you", "Also binds you"),
                          ("settings-you-use", "Settings you use")):
        start, end = f"<!-- {region}:start -->", f"<!-- {region}:end -->"
        content = sections[region] or "None."
        if start in body or end in body:
            if body.count(start) != 1 or body.count(end) != 1 or body.index(start) > body.index(end):
                raise ValueError(f"{document.canonical_id}: invalid {region} markers")
            before, rest = body.split(start, 1)
            _, after = rest.split(end, 1)
            body = before + start + "\n" + content + "\n" + end + after
        else:
            body += f"\n\n## {title}\n\n{content}"
    return body + "\n"
