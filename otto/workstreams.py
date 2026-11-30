"""Read-only, role-aware discovery of authored agent workstreams."""
from __future__ import annotations

from dataclasses import asdict, dataclass
import json
from pathlib import Path
import re
from xml.etree import ElementTree as ET

from .markdown import section
from .skills import SkillConfig
from .skills.documents import AgentDocument, discover_documents


@dataclass(frozen=True)
class Workstream:
    id: str
    title: str
    description: str
    path: str
    owner: str | None
    scope: str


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
    if shared_only and (all_roles or not include_shared):
        raise ValueError("shared-only conflicts with all-roles or no-shared")
    documents = discover_documents(root, config)
    roles = {doc.relative.stem for doc in documents if doc.kind == "role"}
    if role is not None and role not in roles:
        raise ValueError(f"unknown role {role!r}; available: {', '.join(sorted(roles)) or '(none)'}")
    scope = ("shared" if shared_only else "role" if role and not all_roles else "all")
    if not include_shared:
        scope += "-no-shared"
    matches = []
    for doc in documents:
        if doc.kind != "workstream":
            continue
        parts = doc.relative.parts
        owner = parts[1] if parts[0] == "roles" else None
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
        path = (config.source_root / doc.relative).as_posix()
        workstream = Workstream(doc.relative.stem, doc.title, doc.description,
                                path, owner, category)
        matches.append((group, tuple(-value for value in relevance), path, workstream))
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
            })
            ET.SubElement(node, "title").text = _xml_safe(item.title)
            ET.SubElement(node, "description").text = _xml_safe(item.description)
        ET.indent(root, space="  ")
        return ET.tostring(root, encoding="unicode") + "\n"
    if format == "text":
        return "".join(
            f"[{item.scope}: {item.owner or 'shared'}] {item.title}\n"
            f"  {item.description}\n  {item.path}\n"
            for item in result.workstreams
        )
    raise ValueError(f"unknown workstream output format {format!r}")
