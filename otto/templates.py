"""Record templates, fresh project pack creation and instance shape checks.

The inventory is data, not executable guidance. The package root is injectable
for tests and for the distribution resource locator; workspace manifests never
override package manifests. Historical adapters are never imported.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import asdict, dataclass, replace
import errno
import hashlib
import html
import json
from functools import cached_property
import os
from pathlib import Path, PurePosixPath
import posixpath
import re
import shutil
import stat
import subprocess
import tempfile
import tomllib
from types import MappingProxyType, SimpleNamespace
from typing import Iterable, Mapping
from urllib.parse import quote

from . import __version__, markdown
from .checks import Context
from .config import Workspace, _path_reason, _read_validator, load_workspace, read_declaration
from .core.documents import matches as _matches
from .core.records import Record
from .core.resources import PACKAGE_ROOT, PACKS_ROOT, packs_root, resource_root  # noqa: F401
from .core.workspace import EffectiveSetting, OrganisationSelection, RecordKind
from .core.task_text import (
    LINK, NAME, TASK_ID, TaskRow, _TASK_HEADERS, _cells, _has_evidence_link, _separator,
    _table_break, _tables, _task_cell, _task_table, live_lines, read_task_rows,
)
# §2 keeps ``engine`` from importing ``adapters``; the Git transport has its one
# home in ``core`` (P3-R1.2).
from .core.git_result import git_result
from .ids import LocatedError, RecordRef, SourceLocation, identity_from_path
from .inventory import (ComposedInventory, ResolvedPack, compose_roots, compose_workspace,
                        wheel_default)
from .pack_manifest import contribution_entries
from .records import RecordBatch, _read_source, load_records
from .task_events import STATUS_COLUMN, refuse_committed_execution_projections


def _resource_root(module_file: Path) -> Path:
    """Use installed assets, or the authored tree of an Otto checkout.

    Thin wrapper over :func:`otto.core.resources.resource_root`, kept because
    callers (and the packaging test) name a module file rather than the package
    directory. ``PACKAGE_ROOT`` itself lives in that core/ leaf so the pack CLI
    can read it without importing this engine module (Strata §2).
    """
    return resource_root(module_file.resolve().parent)


COMMON = ("plan.md", "inputs.md", "tasks.md")
#: The neutral, inert allocation example every fresh workspace receives beside
#: its routing file. Otto's readers only ever load ``model-allocation.yaml``, so
#: this example changes nothing until a workspace copies it to that name:
#: packaging and ``otto new``/``setup``/``upgrade`` can hand it out without ever
#: activating a rail policy, and Otto Dev's Codex-first policy is never shipped.
ALLOCATION_EXAMPLE = "model-allocation.example.yaml"


@dataclass(frozen=True)
class DocumentRequirement:
    path: str
    source: Path
    headings: tuple[str, ...]
    task_reference_field: str | None = None


@dataclass(frozen=True)
class TemplateManifest:
    name: str
    workstream: Path
    reference: str
    anchor: str | None
    documents: tuple[DocumentRequirement, ...]
    location: SourceLocation
    source: Path
    owner: Path
    kind: str = "project"
    commands: tuple[str, ...] = ()
    checks: tuple[str, ...] = ()


@dataclass(frozen=True)
class TemplateSelection:
    name: str
    explicit: bool
    location: SourceLocation


@dataclass(frozen=True)
class CommonShape:
    plan_headings: tuple[str, ...]
    inputs_headings: tuple[str, ...]
    task_header: tuple[str, ...]


@dataclass(frozen=True)
class BasePack:
    """Canonical plan path and its text at base, keyed by stable RecordRef."""

    path: str
    text: str


def _display(root: Path, path: Path) -> str:
    return path.relative_to(root).as_posix()


def _error(location: SourceLocation, message: str):
    raise LocatedError(location, message)


def _read_failure(location: SourceLocation, exc: BaseException):
    _error(location, f"cannot read {location.path}: {getattr(exc, 'strerror', None) or exc}")


def _contained(root: Path, path: Path, location: SourceLocation, message: str) -> Path:
    """Reject lexical/resolved escapes and dangling or cyclic input aliases."""
    try:
        if not path.is_relative_to(root) or not path.resolve().is_relative_to(root):
            _error(location, message)
        for component in (path, *path.parents):
            if component == root:
                break
            if component.is_symlink():
                try:
                    component.resolve(strict=True)
                except (FileNotFoundError, RuntimeError):
                    _error(location, message)
    except RuntimeError:
        _error(location, message)
    except OSError as exc:
        _read_failure(location, exc)
    return path


def _relative(root: Path, value: str, location: SourceLocation, message: str) -> Path:
    if _path_reason(value, allow_dot=False):
        _error(location, message)
    return _contained(root, root / value, location, message)


def _mode(path: Path, location: SourceLocation) -> int | None:
    try:
        return path.stat().st_mode
    except FileNotFoundError:
        return None
    except OSError as exc:
        _read_failure(location, exc)


def _file(path: Path, location: SourceLocation) -> bool:
    mode = _mode(path, location)
    return mode is not None and stat.S_ISREG(mode)


def _read(path: Path, location: SourceLocation) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        _read_failure(location, exc)


def _h2(text: str) -> list[tuple[str, int]]:
    return [(title, line) for line, value in enumerate(live_lines(text), 1)
            for level, title, _ in markdown.markdown_heading_anchors(value)
            if level == 2]


def _h1(text: str) -> int:
    return next((line for line, value in enumerate(live_lines(text), 1)
                 if any(level == 1 for level, _, _ in markdown.markdown_heading_anchors(value))), 1)


def _heading_problem(text: str, required: Iterable[str]) -> tuple[str, bool, int] | None:
    actual = _h2(text)
    titles = [title for title, _ in actual]
    cursor = 0
    for heading in required:
        try:
            cursor = titles.index(heading, cursor) + 1
        except ValueError:
            if heading in titles:
                return heading, True, actual[titles.index(heading)][1]
            return heading, False, _h1(text)
    return None


def _table(value, key, label, allowed, required, source):
    if not isinstance(value, dict):
        raise source.error(key, f"{label} must be a table")
    for name in value:
        if name not in allowed:
            raise source.error(key + (name,), f"unknown key {name!r} in {label}")
    for name in required:
        if name not in value:
            raise source.error(key, f"missing required key {name!r} in {label}")


def _string(value, key, label, source):
    if not isinstance(value, str):
        raise source.error(key, f"{label} must be a string")
    if not value.strip():
        raise source.error(key, f"{label} must be a nonempty string")
    return value


_REGISTRY_FACTORY = None


def register_registry_factory(factory) -> None:
    """Declare the workspace check registry template dependencies resolve against.

    §2 forbids ``engine`` from importing ``bootstrap``, which composes the
    packs the registry needs, so the composition root hands it over at import.
    """
    global _REGISTRY_FACTORY
    _REGISTRY_FACTORY = factory


_DOCUMENT_READERS = None


def register_document_readers(discover_documents, effective_document) -> None:
    """Declare the guidance pack's authored-document readers.

    ``discover_documents`` resolves the one composed document inventory and
    ``effective_document`` resolves an authored reference to its effective
    replacement.  Both live with the guidance pack, and §2 forbids ``engine``
    from importing ``packs``, so the pack hands them over at import.
    """
    global _DOCUMENT_READERS
    _DOCUMENT_READERS = (discover_documents, effective_document)


def _document_readers():
    readers = _DOCUMENT_READERS
    if readers is None:
        # The composition root publishes this activator; run it on first use so a
        # process that entered through ``otto.bootstrap`` reads the pack's
        # readers instead of an unfilled seam.
        from .core.engine_seams import activate
        activate("guidance")
        readers = _DOCUMENT_READERS
    if readers is None:
        raise RuntimeError("no guidance document readers are registered; "
                           "call otto.bootstrap.composition.compose() first")
    return readers


class _TemplateBindings:
    """Resolve dependencies once per discovery, without invoking their actions."""

    def __init__(self, workspace: Workspace, composed=None):
        self.workspace = workspace
        self.composed = composed
        self.kinds = {kind.name for kind in workspace.record_kinds}

    @cached_property
    def checks(self):
        if _REGISTRY_FACTORY is None:
            raise RuntimeError("no workspace check registry is registered")
        return {entry.id for entry in _REGISTRY_FACTORY(self.workspace)}

    @cached_property
    def commands(self):
        from .core.engine_seams import (discover, validate_declarations,
                                        workspace_registry)
        names = {entry.name for entry in workspace_registry(self.workspace)}
        declared, _ = discover(self.workspace)
        if declared:
            errors = validate_declarations(self.workspace, declared)
            paths = {entry.path for entry in declared}
            invalid = set()
            for error in errors:
                if error.source.path not in paths:
                    # A registry failure cannot be attributed to just one command.
                    raise error
                invalid.add(error.source.path)
            names.update(entry.name for entry in declared if entry.path not in invalid)
        return names

    @cached_property
    def _documents(self):
        discover_documents, _ = _document_readers()
        return discover_documents(self.workspace.root, self.workspace.skill_config,
                                  composed=self.composed, include_replaced=True)

    @cached_property
    def guidance(self):
        return {doc.canonical_id: doc for doc in self._documents}

    def effective_workstream(self, path: Path) -> Path:
        """Resolve an authored owner-relative reference to its effective document.

        The manifest must name the same procedure reverse navigation
        (`otto.packs.guidance.workstreams.guidance_uses`) resolves, or the two readers disagree
        about authority (TM R1.6). Both call `effective_document` -- the one
        replacement resolver -- so an authored reference and its replacement
        resolve identically across selection, validation and reverse navigation.
        A context that cannot build the inventory (creation and template
        discovery run before guidance is installed) raises here instead of
        silently keeping a stale authored file.
        """
        _, effective_document = _document_readers()
        document = next((doc for doc in self._documents if doc.path == path), None)
        if document is None:
            return path
        return effective_document(document, self.guidance).path


def _dependencies(data, key, source, name, bindings):
    values = data.get(key, [])
    if not isinstance(values, list):
        raise source.error((key,), f"{key} must be an array of names")
    seen = set()
    label = key[:-1]
    for index, value in enumerate(values):
        where = (key, index)
        _string(value, where, label, source)
        if value in seen:
            raise source.error(where, f"template {name}: duplicate {label} {value!r}")
        seen.add(value)
        try:
            available = bindings.commands if key == "commands" else bindings.checks
        except (OSError, ValueError) as exc:
            raise source.error(where, f"template {name}: cannot resolve {label} {value!r}: {exc}") from exc
        if value not in available:
            raise source.error(where, f"template {name}: unknown {label} {value!r}")
    return tuple(values)


def load_manifest(path: Path, owner_root: Path, template_root: Path, *,
                  owner_label: str = "workspace root", workspace: Workspace | None = None
                  ) -> TemplateManifest:
    """Load one manifest. Explicit kinds need the consuming workspace's registries."""
    bindings = _TemplateBindings(workspace) if workspace is not None else None
    return _load_manifest(path, owner_root, template_root, owner_label, bindings)


def _load_manifest(path: Path, owner_root: Path, template_root: Path, owner_label: str,
                   bindings: _TemplateBindings | None) -> TemplateManifest:
    owner_root = Path(owner_root).resolve()
    template_root = Path(template_root)
    path = Path(path)
    if not path.is_absolute():
        path = owner_root / path
    if not template_root.is_absolute():
        template_root = owner_root / template_root
    location = SourceLocation(_display(owner_root, path) if path.is_relative_to(owner_root)
                              else "templates", 1)
    root_message = f"template root must resolve inside {owner_label}"
    _contained(owner_root, template_root, location, root_message)
    _contained(owner_root, path, location, root_message)
    if not path.is_relative_to(template_root):
        _error(location, root_message)
    _contained(template_root.resolve(), template_root.resolve() / path.relative_to(template_root),
               location, root_message)
    if len(path.relative_to(template_root).parts) != 2 or path.name != "template.toml":
        _error(location, "template manifests must be one level below the template root")
    data, source = read_declaration(path, display_path=location.path)
    _table(data, (), "template", {"version", "name", "kind", "workstream", "documents",
                                  "commands", "checks"},
           ("version", "name", "workstream"), source)
    if type(data["version"]) is not int:
        raise source.error(("version",), "version must be an integer")
    if data["version"] != 1:
        raise source.error(("version",), f"unsupported declaration version {data['version']}; expected 1")
    name = _string(data["name"], ("name",), "name", source)
    if not NAME.fullmatch(name):
        raise source.error(("name",), f"invalid template name {name!r}; expected lowercase kebab-case")
    if name != path.parent.name:
        raise source.error(("name",), f"template name {name!r} does not match directory {path.parent.name!r}")

    # Only the original project schema can omit kind. Installed legacy packs
    # remain available even in a workspace that hasn't selected projects.
    if "kind" in data:
        kind = _string(data["kind"], ("kind",), "kind", source)
        if bindings is None:
            raise source.error(("kind",), f"template {name}: workspace required to resolve kind")
        if kind not in bindings.kinds:
            raise source.error(("kind",), f"template {name}: unknown record kind {kind!r}")
    else:
        kind = "project"
        for key in ("commands", "checks"):
            if key in data:
                raise source.error((key,), f"template {name}: missing required key 'kind'")

    reference = _string(data["workstream"], ("workstream",), "workstream", source)
    address, separator, anchor = reference.partition("#")
    where = source.location(("workstream",))
    if address.startswith(("otto:", "workspace:", "pack:")):
        try:
            guidance = bindings.guidance if bindings else {}
        except (OSError, ValueError) as exc:
            raise source.error(("workstream",), f"cannot resolve workstream {address}: {exc}") from exc
        doc = guidance.get(address)
        if doc is None or doc.kind != "workstream":
            _error(where, f"template {name}: unknown workstream {address!r}")
        _, effective_document = _document_readers()
        workstream = effective_document(doc, guidance).path
    else:
        workstream = _relative(owner_root, address, where,
                               f"template {name}: workstream must resolve inside {owner_label}")
        if bindings is not None:
            workstream = bindings.effective_workstream(workstream)
    if workstream.suffix != ".md":
        _error(where, f"template {name}: workstream must name a Markdown document")
    if not _file(workstream, where):
        _error(where, f"template {name}: workstream target does not exist: {reference}")
    if separator:
        text = _read(workstream, where)
        anchors = {value for _, _, value in markdown.markdown_heading_anchors("\n".join(live_lines(text)))}
        if not anchor or anchor not in anchors:
            _error(where, f"template {name}: workstream anchor does not exist: {reference}")

    commands = _dependencies(data, "commands", source, name, bindings)
    checks = _dependencies(data, "checks", source, name, bindings)
    raw_documents = data.get("documents", [])
    if not isinstance(raw_documents, list):
        raise source.error(("documents",), "documents must be an array of tables")
    if kind != "project" and not raw_documents:
        raise source.error(("documents",) if "documents" in data else ("kind",),
                           f"template {name}: {kind} requires at least one document")
    documents = []
    seen = set(COMMON) if kind == "project" else set()
    manifest_directory = path.parent.resolve()
    for index, entry in enumerate(raw_documents):
        key = ("documents", index)
        if not isinstance(entry, dict):
            raise source.error(key, "documents must be an array of tables")
        _table(entry, key, "documents", {"path", "source", "headings", "task_reference_field"},
               ("path", "source", "headings"), source)
        document_path = _string(entry["path"], key + ("path",), "documents.path", source)
        # As in declared tables, "." means the record source itself (e.g.
        # gaps/<slug>.md). Other paths name files beside it or below it.
        own_source = kind != "project" and document_path == "."
        if _path_reason(document_path, allow_dot=own_source):
            raise source.error(key + ("path",), f"template {name}: documents.path must resolve inside pack root")
        normalized = PurePosixPath(document_path).as_posix()
        if normalized in seen:
            raise source.error(key + ("path",), f"template {name}: duplicate or common document path {normalized!r}")
        if any(normalized.startswith(other + "/") or other.startswith(normalized + "/")
               for other in seen):
            raise source.error(key + ("path",), f"template {name}: conflicting document path {normalized!r}")
        seen.add(normalized)
        example = _string(entry["source"], key + ("source",), "documents.source", source)
        where = source.location(key + ("source",))
        example_path = _relative(manifest_directory, example, where,
                                 f"template {name}: documents.source must resolve inside manifest directory")
        required = entry["headings"]
        if (not isinstance(required, list) or not required
                or any(not isinstance(h, str) or not h.strip() for h in required)
                or len(set(required)) != len(required)):
            raise source.error(key + ("headings",), f"template {name}: headings must be nonempty unique strings")
        field = None
        if "task_reference_field" in entry:
            if kind != "project":
                raise source.error(key + ("task_reference_field",),
                                   f"template {name}: task_reference_field requires a project pack")
            field = _string(entry["task_reference_field"], key + ("task_reference_field",),
                            "documents.task_reference_field", source)
        if not _file(example_path, where):
            _error(where, f"template {name}: missing document source {example!r}")
        problem = _heading_problem(_read(example_path, where), required)
        if problem:
            heading, out_of_order, _ = problem
            message = (f"heading '## {heading}' is out of order" if out_of_order
                       else f"is missing heading '## {heading}'")
            _error(where, f"template {name}: document source {example} {message}")
        documents.append(DocumentRequirement(normalized, example_path, tuple(required), field))
    return TemplateManifest(name, workstream, reference, anchor if separator else None,
                            tuple(documents), source.location(("name",)), path, owner_root,
                            kind, commands, checks)


def _manifest_paths(owner: Path, root: Path, label: str, location: SourceLocation):
    """Discover shallow manifests; detect deeper declarations and bad aliases."""
    message = f"template root must resolve inside {label}"
    _contained(owner, root, location, message)
    mode = _mode(root, location)
    if mode is None:
        return
    if not stat.S_ISDIR(mode):
        _error(location, "template root must name a directory")

    def walk(directory: Path, ancestors: frozenset[Path]):
        resolved = directory.resolve()
        if resolved in ancestors:
            _error(SourceLocation(_display(owner, directory), 1), message)
        try:
            entries = sorted(directory.iterdir())
        except OSError as exc:
            _read_failure(SourceLocation(_display(owner, directory), 1), exc)
        for path in entries:
            where = SourceLocation(_display(owner, path), 1)
            if path.name == "template.toml":
                _contained(owner, path, where, message)
                _contained(root.resolve(), root.resolve() / path.relative_to(root), where, message)
                if len(path.relative_to(root).parts) != 2:
                    _error(where, "template manifests must be one level below the template root")
                mode = _mode(path, where)
                if mode is not None and not stat.S_ISREG(mode):
                    code = errno.EISDIR if stat.S_ISDIR(mode) else errno.EINVAL
                    _read_failure(where, OSError(code, os.strerror(code)))
                yield path
            else:
                # Non-manifest files are validated at the key which actually
                # references them, not as anonymous inventory entries.
                mode = _mode(path, where)
                if mode is not None and stat.S_ISDIR(mode):
                    _contained(owner, path, where, message)
                    _contained(root.resolve(), root.resolve() / path.relative_to(root), where, message)
                    yield from walk(path, ancestors | {resolved})

    yield from walk(root, frozenset())


def _pack_template_activated(composed, pack, name: str, path: Path) -> bool:
    """Whether the composer activated this pack template (PK-5b).

    ``[[packs]].select`` narrows the pack's ``contributes.templates`` ids, so a
    template the pack never declared — or one it left out — stays inert even
    though its bytes are vendored (contract §3, decision 2). The manifest reader
    and reverse navigation both call this, so the two never disagree.
    """
    activated = composed.contributions(pack.id, "templates")
    if name in {contribution.id for contribution in activated}:
        return True
    return path.relative_to(pack.root).as_posix() in {
        contribution.source for contribution in activated}


def discover_templates(workspace: Workspace, *, package_root: Path = PACKAGE_ROOT,
                       composed=None) -> Mapping[str, TemplateManifest]:
    """Discover the composed template inventory (PK-5b).

    The origins are the wheel base, then each selected pack's ``templates/``
    directory in compose order, then the workspace's own ``templates`` path
    last; with no ``[[packs]]`` selected the result is exactly today's
    wheel-plus-workspace pair. Every layer is read before any write, so a
    duplicate template name across layers is refused by name.
    """
    if composed is not None:
        composed.require_composable()
    package_root = Path(package_root).resolve()
    inventory = {}
    bindings = _TemplateBindings(workspace, composed)
    roots = [(package_root, package_root / "templates", "package root",
              SourceLocation("templates", 1), None)]
    for pack in (composed.packs if composed is not None else ()):
        roots.append((pack.root, pack.root / "templates", f"pack {pack.id}",
                      SourceLocation(f"{pack.root.name}/templates", 1), pack))
    roots.append((workspace.root, workspace.paths["templates"], "workspace root",
                  workspace.source_map.location(("paths", "templates")), None))
    for owner, root, label, where, pack in roots:
        for path in _manifest_paths(owner, root, label, where):
            manifest = _load_manifest(path, owner, root, label, bindings)
            if pack is not None and not _pack_template_activated(composed, pack,
                                                                manifest.name, path):
                continue
            if manifest.name in inventory:
                _error(manifest.location, f"duplicate template name {manifest.name!r}")
            inventory[manifest.name] = manifest
    return MappingProxyType(inventory)


def _field_rows(text: str, field: str):
    """Return live header, fenced header, and live body declarations."""
    pattern = re.compile(r"^ {0,3}\*\*" + re.escape(field) + r":\*\*[ \t]*(.*)$")
    live = live_lines(text)
    first_h2 = next((line for _, line in _h2(text)), len(live) + 1)
    header, fenced, body = [], [], []
    for line, (raw, active) in enumerate(zip(text.splitlines(), live), 1):
        match = pattern.fullmatch(raw)
        if match:
            value = match[1].strip()
            if line < first_h2:
                (header if active else fenced).append((line, value))
            elif active:
                body.append((line, value))
    return header, fenced, body


def _header_declared(workspace: Workspace, record: Record, kind: RecordKind) -> bool:
    """Whether the source declares a live header selector, indented included.

    Indented selectors (up to three spaces) are valid Markdown but never reach
    ``Record.fields``, so the source is inspected before the unrelated-record
    shortcut. Only the header reader can declare one.
    """
    return (kind.reader == "headers"
            and bool(_field_rows(_read_source(workspace, record.source.path),
                                 kind.template_field)[0]))


def _header_selection(text: str, source: SourceLocation, kind: str) -> TemplateSelection | None:
    header, fenced, body = _field_rows(text, "Template")
    if len(header) > 1:
        _error(SourceLocation(source.path, header[1][0]), "duplicate Template field")
    if header:
        line, value = header[0]
        location = SourceLocation(source.path, line)
        if not value:
            _error(location, "empty Template field")
        if not NAME.fullmatch(value):
            _error(location, f"unknown {kind} template '{value}'")
        return TemplateSelection(value, True, location)
    if fenced:
        _error(SourceLocation(source.path, fenced[0][0]), "Template declaration is inside a fenced block")
    if body:
        _error(SourceLocation(source.path, body[0][0]), f"Template must be in the {kind} header")
    return None


def _selection(text: str, source: SourceLocation) -> TemplateSelection:
    return _header_selection(text, source, "project") or TemplateSelection("standard", False, source)


def _selected_manifest(templates, name, kind, location) -> TemplateManifest:
    if not isinstance(name, str) or name not in templates:
        _error(location, f"unknown {kind} template {name!r}")
    manifest = templates[name]
    if manifest.kind != kind:
        _error(location, f"template {name!r} is for {manifest.kind}, expected {kind}")
    return manifest


def select_template(text: str, source: SourceLocation,
                    templates: Mapping[str, TemplateManifest], *,
                    kind: str = "project") -> TemplateSelection | None:
    selection = (_selection(text, source) if kind == "project"
                 else _header_selection(text, source, kind))
    if selection is not None:
        _selected_manifest(templates, selection.name, kind, selection.location)
    return selection


def _record_selection(workspace: Workspace, kind: RecordKind, record: Record) -> TemplateSelection | None:
    """Use the bound value and location, including DS-2's per-record header scope."""
    field = kind.template_field
    if kind.reader == "headers" and field not in kind.field_bindings:
        # Undeclared headers retain only the first occurrence in Record.fields
        # and omit indented selectors that are valid Markdown.
        text = _read_source(workspace, record.source.path)
        return _header_selection(text, record.source, kind.name)
    if field not in record.fields:
        return None
    return TemplateSelection(record.fields[field], True, record.field_locations.get(field, record.source))


def _task_contract_errors(rows: tuple[TaskRow, ...], path: str,
                          ids: Counter) -> list[LocatedError]:
    errors = []
    seen = set()
    for row in rows:
        where = SourceLocation(path, row.line)

        def report(message):
            errors.append(LocatedError(where, f"task contract: {message}"))

        if not row.well_formed:
            report("task row must have the same number of cells as its header")
            continue
        if row.task_id is None:
            report("task row must start with a valid task ID")
        elif row.task_id in seen:
            report(f"duplicate task ID {row.task_id!r}")
        else:
            seen.add(row.task_id)

        if row.depends_on not in {"", "—", "-"}:
            for raw in row.depends_on.split(","):
                dependency = raw.strip()
                ref, remainder = _task_cell(dependency)
                if ref is None or remainder or ref not in ids:
                    report(f"Depends on names no existing task: {dependency!r}")
                elif ref == row.task_id:
                    report(f"task {ref!r} cannot depend on itself")

        if not re.match(r"^\[(?: |x)\](?:\s|$)", row.progress):
            report("Progress must start with [ ] or [x]")
        elif row.progress.startswith("[x]") and not _has_evidence_link(row.progress[3:]):
            report("completed Progress must link to evidence")
    return errors


def _common_source(workspace: Workspace, package_root: Path):
    # A configured common pack is a whole local replacement, never a fallback
    # to missing pieces of the installed common pack.
    if "pack_templates" in workspace.paths:
        return (workspace.root, workspace.paths["pack_templates"],
                workspace.source_map.location(("paths", "pack_templates")))
    owner = Path(package_root).resolve()
    return owner, owner / "templates" / "project", SourceLocation("otto.toml", 1)


def common_shape(workspace: Workspace, *, package_root: Path = PACKAGE_ROOT) -> CommonShape:
    """The workspace common pack replaces, rather than inherits, the default."""
    owner, directory, where = _common_source(workspace, package_root)
    headings = []
    task_header = None
    for name in COMMON:
        path = directory / name
        _contained(owner, path, where, "template root must resolve inside " +
                   ("workspace root" if "pack_templates" in workspace.paths else "package root"))
        _contained(directory.resolve(), directory.resolve() / name, where,
                   "template root must resolve inside manifest directory")
        if not _file(path, where):
            _error(where, f"common pack: missing template document {name}")
        content = _read(path, SourceLocation(_display(owner, path), 1))
        location = SourceLocation(_display(owner, path), _h1(content))
        if name == "tasks.md":
            first = next(_tables(content), None)
            if first is None:
                _error(location, "common pack: template tasks.md has no task table")
            task_header = first[0]
        else:
            required = tuple(heading for heading, _ in _h2(content))
            if not required:
                _error(location, f"common pack: template {name} has no H2 headings")
            headings.append(required)
    return CommonShape(headings[0], headings[1], task_header)


def _base_commit(root: Path, base: str) -> str:
    result = git_result(root, "rev-parse", "--verify", "--end-of-options", f"{base}^{{commit}}")
    if result.returncode:
        _error(SourceLocation("otto.toml", 1),
               f"cannot compare template selection: base revision {base!r} is unavailable")
    return result.stdout.strip()


def _git(root: Path, *args: str) -> str:
    result = git_result(root, *args)
    if result.returncode:
        raise ValueError(result.stderr.strip() or "Git command failed")
    return result.stdout


def _rename_sources(root: Path, commit: str, roots: tuple[str, ...]) -> Mapping[str, set[str]]:
    """Plan-48-style rename evidence from an isolated index and object store.

    Includes committed, staged, unstaged and untracked changes, without
    updating the user's index or writing objects into their repository.
    """
    def git_path(name):
        value = Path(_git(root, "rev-parse", "--git-path", name).strip())
        return value if value.is_absolute() else root / value

    with tempfile.TemporaryDirectory() as temporary:
        temporary = Path(temporary)
        index = temporary / "index"
        real_index = git_path("index")
        if real_index.exists():
            shutil.copyfile(real_index, index)
        objects = temporary / "objects"
        objects.mkdir()
        env = os.environ.copy()
        env["GIT_INDEX_FILE"] = str(index)
        env["GIT_OBJECT_DIRECTORY"] = str(objects)
        alternates = [str(git_path("objects").resolve())]
        if env.get("GIT_ALTERNATE_OBJECT_DIRECTORIES"):
            alternates.append(env["GIT_ALTERNATE_OBJECT_DIRECTORIES"])
        env["GIT_ALTERNATE_OBJECT_DIRECTORIES"] = os.pathsep.join(alternates)

        def run(*args):
            result = subprocess.run(["git", "--literal-pathspecs", *args], cwd=root,
                                    env=env, text=True, capture_output=True, check=False)
            if result.returncode:
                raise ValueError(result.stderr.strip() or "Git comparison failed")
            return result.stdout

        run("add", "-A", "--", *roots)
        diff = run("diff", "--cached", "--relative", "-M20%", "--name-status", "-z",
                   commit, "--", *roots)

    renamed = {}
    fields = iter(diff.split("\0"))
    for status in fields:
        if not status:
            break
        old = PurePosixPath(next(fields))
        new = PurePosixPath(next(fields)) if status.startswith(("R", "C")) else old
        if (status.startswith("R") and old.parent != new.parent
                and old.name in COMMON and new.name in COMMON
                and not (root / old.parent).exists()):
            renamed.setdefault(new.parent.as_posix(), set()).add((old.parent / "plan.md").as_posix())
    return renamed


def _historical(workspace: Workspace, packs: tuple[Record, ...], commit: str
                ) -> Mapping[RecordRef, BasePack]:
    """Read base blobs, never a base checkout or historical executable adapter."""
    if not packs:
        return {}
    root = workspace.root
    prefix = _git(root, "rev-parse", "--show-prefix").rstrip("\n")
    tree = {}
    for entry in _git(root, "ls-tree", "-r", "-z", "--full-tree", commit).split("\0"):
        if not entry:
            continue
        metadata, path = entry.split("\t", 1)
        mode, kind, _ = metadata.split()
        if kind == "blob" and path.startswith(prefix):
            tree[path[len(prefix):]] = mode

    def base_path(path: str) -> str | None:
        original = path
        seen = set()
        while path not in seen:
            seen.add(path)
            parts = PurePosixPath(path).parts
            for i in range(1, len(parts) + 1):
                component = PurePosixPath(*parts[:i]).as_posix()
                if tree.get(component) == "120000":
                    target = _git(root, "show", f"{commit}:{prefix}{component}")
                    if target.startswith("/") or "\\" in target or re.match(r"^[A-Za-z]:", target):
                        raise ValueError(f"base source {component} escapes the workspace root")
                    path = posixpath.normpath(posixpath.join(posixpath.dirname(component), target, *parts[i:]))
                    if path == ".." or path.startswith("../"):
                        raise ValueError(f"base source {component} escapes the workspace root")
                    break
            else:
                if path in tree:
                    return path
                if original in tree and tree[original] == "120000":
                    raise ValueError(f"base source {original} is a dangling symlink")
                return None
        raise ValueError(f"base source {path} has a symlink cycle")

    kinds = {kind.name: kind for kind in workspace.record_kinds if kind.pack}
    roots = {name: workspace.paths[kind.root].relative_to(root).as_posix()
             for name, kind in kinds.items()}
    identities = {}
    for kind_name, kind in kinds.items():
        policy = workspace.ids[kind_name]
        if policy.source == "adapter":
            continue
        directory = PurePosixPath(roots[kind_name])
        for path in sorted(tree):
            relative = PurePosixPath(path)
            if relative.name != "plan.md" or not relative.is_relative_to(directory):
                continue
            if not any(_matches(relative.relative_to(directory).as_posix(), pattern)
                       for pattern in kind.files):
                continue
            try:
                ref = RecordRef(kind_name, identity_from_path(kind_name, policy, path))
            except LocatedError:
                continue  # not an eligible project under the configured locator
            identities.setdefault(ref, []).append(path)

    def choose(record, candidates):
        paths = sorted({path for path in candidates if base_path(path) is not None})
        if len(paths) > 1:
            raise ValueError(f"ambiguous base pack for {record.ref}: {', '.join(paths)}")
        if paths:
            path = paths[0]
            canonical = base_path(path)
            return BasePack(path, _git(root, "show", f"{commit}:{prefix}{canonical}"))
        return None

    found = {}
    unmatched = []
    for record in packs:
        # Stable configured identity wins over a path or similarity heuristic.
        prior = choose(record, identities.get(record.ref, ()))
        if prior is None:
            prior = choose(record, (record.source.path,))
        if prior is None:
            unmatched.append(record)
        else:
            found[record.ref] = prior
    if unmatched:
        renamed = _rename_sources(root, commit, tuple(sorted(set(roots.values()))))
        for record in unmatched:
            parent = PurePosixPath(record.source.path).parent.as_posix()
            prior = choose(record, renamed.get(parent, ()))
            if prior is not None:
                found[record.ref] = prior
    return found


def _base_tasks(root: Path, commit: str, plan_path: str) -> str | None:
    """The base revision's ``tasks.md`` beside ``plan_path``, or ``None`` if absent."""
    path = (PurePosixPath(plan_path).parent / "tasks.md").as_posix()
    if not _git(root, "ls-tree", "--name-only", commit, "--", path).strip():
        return None
    return _git(root, "show", f"{commit}:./{path}")


def _record_errors(workspace: Workspace, source: SourceLocation,
                   manifest: TemplateManifest, shape: CommonShape | None = None, *,
                   strict_tasks: bool = False, base_tasks: str | None = None,
                   new_pack: bool = False) -> list[LocatedError]:
    errors = []
    authored = PurePosixPath(source.path).parent
    pack = (workspace.root / authored).resolve()

    def document(name: str, common: bool):
        path = pack / name
        relative = (authored / name).as_posix()
        location = SourceLocation(relative, 1)
        prefix = "common pack" if common else f"template {manifest.name}"
        try:
            _contained(pack, path, location, f"template {manifest.name}: {name} must resolve inside pack root")
            if not _file(path, location):
                _error(source, f"{prefix}: missing required document {name}")
            return _read(path, location)
        except LocatedError as exc:
            errors.append(exc)
            return None

    def heading_errors(name, text, required, prefix):
        if text is None:
            return
        problem = _heading_problem(text, required)
        if problem:
            heading, out_of_order, line = problem
            message = (f"heading '## {heading}' is out of order" if out_of_order
                       else f"is missing heading '## {heading}'")
            errors.append(LocatedError(SourceLocation((authored / name).as_posix(), line),
                                       f"{prefix}: {name} {message}"))

    ids = Counter()
    if shape is not None:
        for name, required in (("plan.md", shape.plan_headings), ("inputs.md", shape.inputs_headings)):
            heading_errors(name, document(name, True), required, "common pack")
        tasks = document("tasks.md", True)
        task_header = shape.task_header
        if tasks is not None:
            header = next(_tables(tasks), None)
            if header is None:
                errors.append(LocatedError(source, "common pack: no task table; start the file's first table with the template's header row."))
            elif header[0] == (*shape.task_header, STATUS_COLUMN):
                task_header = header[0]  # a historical pack's committed status column
            elif header[0] != shape.task_header:
                errors.append(LocatedError(SourceLocation((authored / "tasks.md").as_posix(), header[1]),
                                           "common pack: the first table's header row differs from the template's; copy it exactly."))

        rows = ()
        if tasks is not None:
            # A workspace whose own common pack commits the column keeps it.
            inherits = STATUS_COLUMN not in shape.task_header
            errors.extend(refuse_committed_execution_projections(
                tasks, (authored / "tasks.md").as_posix(),
                base_text=base_tasks if inherits else None, new_pack=new_pack and inherits))
            try:
                rows = read_task_rows(tasks, task_header,
                                      path=(authored / "tasks.md").as_posix())
            except LocatedError as exc:
                # A task table cut from its rows by a blank line is a refusal at
                # its offending line, never a silent zero-row read.
                errors.append(exc)
        # Legacy template references only recognized IDs beginning with a letter.
        # Report consumers and the starter also accept numeric-leading IDs.
        ids.update(row.task_id for row in rows if row.well_formed and row.task_id is not None
                   and (strict_tasks or row.task_id[0].isalpha()))
        if strict_tasks:
            errors.extend(_task_contract_errors(rows, (authored / "tasks.md").as_posix(), ids))
    seen = set()
    for requirement in manifest.documents:
        first = PurePosixPath(source.path).name if requirement.path == "." else requirement.path
        field = requirement.task_reference_field
        names = [first]
        if field is not None:
            # One document per standing task: siblings meet the same requirement.
            form = PurePosixPath(first)
            names += sorted(path.relative_to(pack).as_posix() for path in
                            (pack / first).parent.glob(f"{form.stem}-*{form.suffix}"))
        prefix = f"template {manifest.name}"
        owners = {}
        for name in names:
            if name in seen:
                errors.append(LocatedError(source, f"{prefix}: duplicate document path {name!r}"))
                continue
            seen.add(name)
            text = document(name, False)
            if text is None:
                continue
            heading_errors(name, text, requirement.headings, prefix)
            if field is None:
                continue
            header, _, _ = _field_rows(text, field)
            if len(header) != 1 or ids[header[0][1]] != 1:
                where = (SourceLocation((authored / name).as_posix(), header[min(1, len(header) - 1)][0])
                         if header else source)
                errors.append(LocatedError(where, f"{prefix}: {name} needs **{field}:** naming one existing task"))
                continue
            line, task = header[0]
            owner = owners.setdefault(task, name)
            if owner != name:
                errors.append(LocatedError(
                    SourceLocation((authored / name).as_posix(), line),
                    f"{prefix}: {name} and {owner} both name {task} as **{field}:**; give each its own task"))
    return errors


def check_pack_shape(workspace: Workspace, records: RecordBatch | Iterable[Record], *,
                     base: str | None = None, package_root: Path = PACKAGE_ROOT,
                     base_packs: Mapping[RecordRef, BasePack] | None = None,
                     composed=None) -> list[str]:
    """Check explicit record selections, starter packs and new project packs.

    Compact kinds using Otto's common pack follow the starter task contract
    even in a snapshot. Workspace-owned common packs and legacy declarations
    retain the old selection and shape rules. A snapshot makes no history claim.
    ``composed`` is the command's one pack composition (PK-5b); without it the
    template inventory is the wheel-plus-workspace pair.

    A supplied base_packs is the complete prior inventory from a fixture or
    trusted adapter. In PR context the Git revision must still be available.
    """
    kinds = {kind.name: kind for kind in workspace.record_kinds}
    current = records.records if isinstance(records, RecordBatch) else tuple(records)
    packs = tuple(record for record in current
                  if record.ref.kind in kinds and kinds[record.ref.kind].pack)
    errors: list[LocatedError] = []
    try:
        commit = _base_commit(workspace.root, base) if base is not None else None
        history = base_packs if base_packs is not None else (
            _historical(workspace, packs, commit) if commit is not None else None)
    except LocatedError as exc:
        return [str(exc)]
    except (OSError, ValueError) as exc:
        return [str(LocatedError(SourceLocation("otto.toml", 1), f"cannot compare template selection: {exc}"))]
    try:
        templates = discover_templates(workspace, package_root=package_root,
                                       composed=composed)
    except LocatedError as exc:
        return [str(exc)]

    template_kinds = {manifest.kind for manifest in templates.values()}
    selected = []
    for record in current:
        kind = kinds.get(record.ref.kind)
        if kind is None:
            continue
        try:
            if kind.pack and kind.name == "project":
                # Legacy projects diagnose even a fenced or body-only selector.
                text = _read_source(workspace, record.source.path)
                source = SourceLocation(record.source.path, _h1(text))
                selection = _selection(text, source)
            else:
                source = record.source
                # Leave unrelated records alone in workspaces with no template
                # for this kind, but inspect a valid header selector first: an
                # explicit wrong-kind selection must still be refused at its
                # authored line, even when the parsed fields omitted it.
                if (not kind.pack and kind.name not in template_kinds
                        and kind.template_field not in record.fields
                        and not _header_declared(workspace, record, kind)):
                    continue
                selection = _record_selection(workspace, kind, record)
            if selection is None:
                if not kind.pack:
                    continue
                # A pre-existing pack declaration still opts into the common
                # shape when it has no explicit record template.
                selection = TemplateSelection("standard", False, source)
            if selection.explicit and kind.name != "project":
                manifest = _selected_manifest(templates, selection.name, kind.name, selection.location)
                errors.extend(_record_errors(workspace, source, manifest))
                continue
            previous = history.get(record.ref) if history is not None else None
            if not selection.explicit and previous is not None:
                old = _selection(previous.text, SourceLocation(previous.path, _h1(previous.text)))
                if old.explicit and old.name != "standard":
                    _error(source, f"explicit Template field removed from {record.ref}; write **Template:** standard to select standard deliberately")
            strict_tasks = (
                ("kinds", record.ref.kind) in workspace.source_map.locations
                and "pack_templates" not in workspace.paths
            )
            new_pack = history is not None and previous is None
            if strict_tasks or selection.explicit or new_pack:
                manifest = _selected_manifest(templates, selection.name, "project", selection.location)
                base_tasks = None
                if previous is not None and commit is not None:
                    base_tasks = _base_tasks(workspace.root, commit, previous.path)
                selected.append((source, manifest, strict_tasks, base_tasks, new_pack))
        except LocatedError as exc:
            errors.append(exc)
        except (OSError, ValueError) as exc:
            errors.append(LocatedError(source, f"cannot compare tasks.md with the base: {exc}"))

    if selected:
        try:
            shape = common_shape(workspace, package_root=package_root)
        except LocatedError as exc:
            errors.append(exc)
        else:
            for source, manifest, strict_tasks, base_tasks, new_pack in selected:
                errors.extend(_record_errors(workspace, source, manifest, shape,
                                             strict_tasks=strict_tasks,
                                             base_tasks=base_tasks, new_pack=new_pack))
    errors.sort(key=lambda error: (error.source.path, error.source.line, error.message))
    return [str(error) for error in errors]


def pack_shape(context: Context) -> list[str]:
    """Check runner entry point; register as always so explicit opt-ins run.

    A standalone runner has no command composition to borrow, so it builds the
    one composition itself (as ``otto check`` does) rather than reading a pack
    template un-composed.
    """
    try:
        from .inventory import compose_workspace

        workspace = load_workspace(context.root)
        composed = compose_workspace(workspace.root, workspace, package_root=PACKAGE_ROOT)
        return check_pack_shape(workspace, load_records(workspace), base=context.base,
                                composed=composed)
    except (OSError, ValueError) as exc:
        return [str(exc)]


def _seed_referenced_tasks(tasks: str, manifest: TemplateManifest,
                           documents: Mapping[str, str], shape: CommonShape) -> str:
    """A required task reference must resolve even in an unapproved draft."""
    ids = Counter(row.task_id for row in read_task_rows(tasks, shape.task_header)
                  if row.well_formed and row.task_id)
    missing = []
    for requirement in manifest.documents:
        field = requirement.task_reference_field
        if field is None:
            continue
        header, _, _ = _field_rows(documents[requirement.path], field)
        if len(header) != 1 or not TASK_ID.fullmatch(header[0][1]):
            _error(manifest.location,
                   f"template {manifest.name}: source for {requirement.path} needs a valid {field}")
        task = header[0][1]
        if ids[task] > 1:
            _error(manifest.location, f"template {manifest.name}: duplicate referenced task {task}")
        if not ids[task]:
            missing.append(task)
            ids[task] = 1

    if not missing:
        return tasks
    header, line, rows = next(_tables(tasks))
    if header[0] not in {"Task / outcome", "Task", "Unit / outcome", "Unit"}:
        _error(manifest.location,
               f"template {manifest.name}: cannot seed referenced tasks in this common task table")
    seed = []
    for task in missing:
        fields = {"Route": "—", "Depends on": "—", "Scope": "Pending definition",
                  "Focused proof": "Pending definition", STATUS_COLUMN: "[ ]"}
        cells = [f"{task} Define the standing task"] + [fields.get(column, "") for column in header[1:]]
        seed.append("| " + " | ".join(cells) + " |\n")
    lines = tasks.splitlines(keepends=True)
    # Replace a blank example row, or insert after the last actual row. Do not
    # erase a task authored in a workspace's explicit common pack.
    blank = next((row_line for row_line, cells in rows
                  if len(cells) == len(header) and not any(cells)), None)
    if blank is not None:
        lines[blank - 1:blank] = seed
    else:
        insert = rows[-1][0] if rows else line + 1
        lines[insert:insert] = seed
    return "".join(lines)


def project_template_files(workspace: Workspace, template: str = "standard", *,
                           title: str = "Project name",
                           package_root: Path = PACKAGE_ROOT,
                           composed=None) -> Mapping[str, bytes]:
    """Resolve and render a new pack from the current selected manifest.

    This is the creation-only resource seam for setup and delivery composition:
    no workspace writes, enrollment, execution or publication. The existing
    pack checker remains the authority for authored instances.
    """
    if not isinstance(title, str) or not title.strip() or title != title.strip() or any(
            ord(char) < 32 or ord(char) == 127 for char in title):
        raise ValueError("project title must be a nonempty single line")
    inventory = discover_templates(workspace, package_root=package_root, composed=composed)
    manifest = _selected_manifest(inventory, template, "project", SourceLocation("otto.toml", 1))
    shape = common_shape(workspace, package_root=package_root)
    owner, directory, _ = _common_source(workspace, package_root)
    installed = Path(package_root).resolve()
    provenance = []

    def source(path: Path, source_owner: Path, origin: str) -> str:
        # Hash the actual UTF-8 bytes consumed, not a purported release pin.
        content = _read(path, SourceLocation(_display(source_owner, path), 1))
        digest = hashlib.sha256(content.encode("utf-8")).hexdigest()
        provenance.append(f"- {origin}: {_display(source_owner, path)}; UTF-8 text sha256 {digest}")
        return content

    common_origin = "workspace common pack" if "pack_templates" in workspace.paths else "Otto package"
    origin = "Otto package" if manifest.owner == installed else "workspace template"
    source(manifest.source, manifest.owner, origin)
    files = {name: source(directory / name, owner, common_origin) for name in COMMON}
    for document in manifest.documents:
        files[document.path] = source(document.source, manifest.owner, origin)

    selection = _selection(files["plan.md"], SourceLocation("plan.md", 1))
    lines = files["plan.md"].splitlines(keepends=True)
    if selection.explicit:
        lines[selection.location.line - 1] = f"**Template:** {template}\n"
    elif template != "standard":
        lines.insert(_h1(files["plan.md"]), f"\n**Template:** {template}\n")
    # The delivery-navigation block helpers are declared views the engine owns
    # (§2 keeps ``engine`` from importing ``packs``); the delivery pack keeps the
    # pre-move ``otto.packs.delivery.delivery_navigation`` path as an alias.
    from .views import LINKS, block, enabled, marked
    if enabled(workspace.root) and not marked(files["plan.md"], "plan.md", LINKS):
        lines.insert(_h1(files["plan.md"]), "\n" + block(LINKS))
    files["plan.md"] = "".join(lines)
    files["tasks.md"] = _seed_referenced_tasks(files["tasks.md"], manifest, files, shape)
    if ("kinds", "project") in workspace.source_map.locations and "pack_templates" not in workspace.paths:
        rows = read_task_rows(files["tasks.md"], shape.task_header)
        ids = Counter(row.task_id for row in rows if row.well_formed and row.task_id)
        errors = _task_contract_errors(rows, "tasks.md", ids)
        if errors:
            raise errors[0]

    for path, content in files.items():
        # Replace the authored placeholder only; no work or authority is
        # inferred from a title. Workspace-owned custom prose stays intact.
        files[path] = re.sub(r"(?m)^(# (?:Inputs — |Tasks — |Rounds — )?|\*\*Project:\*\* )Project name$",
                             lambda match: match[1] + title, content)
    identity = (f"\n\nSelected template: {template}; Otto version {__version__} "
                "(package/version label, not a verified release commit).\n\n"
                + "\n".join(provenance) + "\n")
    # Use the existing source-identities section, without imposing a new
    # heading on local custom common packs.
    if "Source identities" in markdown.headings(files["inputs.md"]):
        files["inputs.md"] = files["inputs.md"].replace("## Source identities\n",
                                                       "## Source identities\n" + identity, 1)
    else:
        files["inputs.md"] += identity
    # Check all output paths for file/directory conflicts before mkdir. The
    # manifest loader already refuses path escapes and exact duplicates.
    for path in files:
        if any(parent.as_posix() in files for parent in PurePosixPath(path).parents):
            raise ValueError(f"template output path conflicts with another document: {path}")
    return MappingProxyType({path: content.encode("utf-8") for path, content in files.items()})


def create_project(workspace: Workspace, folder: str, *, template: str = "standard",
                   title: str | None = None, package_root: Path = PACKAGE_ROOT,
                   composed=None) -> Path:
    """Materialize one new project under its configured pack root, never adopt.

    F-3 can preview the same bytes via project_template_files. Destination and
    identity refusals precede writes; no overwrite or existing-pack migration.
    """
    kind = next((kind for kind in workspace.record_kinds
                 if kind.name == "project" and kind.pack), None)
    if kind is None or kind.reader == "adapter":
        raise ValueError("project creation requires a declared generic project pack kind")
    if (not isinstance(folder, str) or _path_reason(folder, allow_dot=False)
            or len(PurePosixPath(folder).parts) != 1
            or PurePosixPath(folder).as_posix() != folder):
        raise ValueError("project folder must be a single safe path component")
    root = workspace.paths[kind.root]
    target = root / folder
    _contained(workspace.root, target, SourceLocation("otto.toml", 1),
               "project destination must resolve inside workspace root")
    if target.exists() or target.is_symlink():
        raise ValueError(f"project destination already exists: {target}")
    locator = (target / "plan.md").relative_to(workspace.root).as_posix()
    if not any(_matches(f"{folder}/plan.md", pattern) for pattern in kind.files):
        raise ValueError(f"project destination does not match the declared project locator: {locator}")
    identity = identity_from_path("project", workspace.ids["project"], locator)
    ref = RecordRef("project", identity)
    if any(record.ref == ref for record in load_records(workspace).records):
        raise ValueError(f"project identity already exists: {ref}")
    files = project_template_files(workspace, template, title=folder if title is None else title,
                                   package_root=package_root, composed=composed)
    root.mkdir(parents=True, exist_ok=True)  # an inherited pack folder may be unfilled
    target.mkdir()  # exclusive; a racing destination is a refusal
    for path, content in files.items():
        destination = target / path
        destination.parent.mkdir(parents=True, exist_ok=True)
        with destination.open("xb") as stream:
            stream.write(content)
    return target


@dataclass(frozen=True)
class GuidanceSetting:
    """A positive quantity for a reader of a named procedure, never a host binding."""

    anchor: str
    default: int
    unit: str
    consumer: str
    overridable: bool = True


@dataclass(frozen=True)
class OrganisationTemplate:
    """The declarative operating model a shipped organisation owns.

    ``project_templates`` names the packaged project manifests it binds.
    ``documents`` names inherited packaged documents (globs of guidance and
    templates) it ships and digests. ``declarations`` names packaged TOML
    fragments composed into a freshly created workspace's ``otto.toml``.
    ``copies`` names packaged sources written verbatim to a workspace path.
    Every declared resource is digested, so a pin bump that changes an
    inherited procedure is always visible to ``otto upgrade``.

    ``seeds`` and ``appends`` are the remaining fresh-creation starter values:
    the extra sources a selection writes to a workspace path, and the prose it
    appends to a document it already ships. Both name bytes the selection
    digests through ``documents``; their declaration stays outside
    :data:`DIGESTED_FIELDS`, so declaring them in a pack preserves every pin a
    workspace has already recorded (``otto.toml`` authenticates the digest on
    load) while a pin bump that changes the seeded bytes is still reported.

    ``routing`` names this selection's one versioned routing default: the
    ``model-routing.yaml`` table a workspace that selects this template
    materializes its own document from (``otto.runtime.routing``). Like
    ``seeds``/``appends`` it is starter data rather than pin identity — the
    *content* digest a workspace records in its own file's provenance is what a
    preview and an invalidation compare — so declaring, moving or editing a
    default moves no pin, and a default that changes under one version label is
    still visible.
    """

    version: str
    project_templates: tuple[str, ...]
    starter_paths: tuple[str, ...]
    settings: tuple[GuidanceSetting, ...] = ()
    replaceable: tuple[str, ...] = ()
    documents: tuple[str, ...] = ()
    declarations: tuple[str, ...] = ()
    copies: tuple[tuple[str, str], ...] = ()
    seeds: tuple[tuple[str, str], ...] = ()
    appends: tuple[tuple[str, str], ...] = ()
    routing: str = ""


@dataclass(frozen=True)
class OrganisationBundle:
    selection: OrganisationSelection
    entry: OrganisationTemplate
    root: Path
    resources: Mapping[str, str]
    contents: Mapping[str, str]
    manifests: Mapping[str, dict]
    #: The publisher, revision and selection this resolution came from (PK-20).
    #: ``None`` only for a historical description resolved outside any pack.
    identity: TemplateIdentity | None = None

    def resolve_settings(self, overrides: Mapping) -> Mapping[str, EffectiveSetting]:
        definitions = {setting.anchor: setting for setting in self.entry.settings}
        for key in overrides:
            if key not in definitions or not definitions[key].overridable:
                raise ValueError(f"unavailable setting override {key!r} in "
                                 f"{self.selection.name}@{self.selection.version}")
        result = {}
        for key, definition in definitions.items():
            explicit = key in overrides
            value = overrides.get(key, definition.default)
            if type(value) is not int or value <= 0:
                raise ValueError(f"setting {key!r} requires a positive integer in {definition.unit}")
            origin = f"{self.selection.name}@{self.selection.version}:otto:settings#{key}"
            result[key] = EffectiveSetting(
                value, f"otto.toml:organisation.overrides.{key}" if explicit else origin,
                definition.default, origin, definition.consumer, definition.unit,
                definition.overridable, explicit)
        return MappingProxyType(result)

    def may_replace(self, anchor: str) -> bool:
        """The one per-operation override inventory, read by every consumer.

        A workspace may only replace a document whose anchor its organisation
        declares ``replaceable``. The configuration reader, the guidance
        renderer and ``otto upgrade`` all consult this method so an unlisted
        anchor is refused everywhere and a listed one passes everywhere.
        """
        return anchor in self.entry.replaceable


# --- The shipped workspace templates, as pack data (P3-4a) -------------------
#
# A workspace template is a **named pack selection plus starter values**: the
# values live in the pack's own ``contributes.organisation_templates.<name>``
# entry and are read here through the one loader (``otto/pack_manifest``), so no
# name, document, declaration, copy or path is special-cased in Core — the
# ``software`` and ``marketing`` templates ship as default in-wheel packs, and a
# third-party ``git`` pack ships one by declaring the same contribution. Record
# manifests are dependencies of a bundle, never organisation names.

#: The one contribution capability a pack ships a workspace template under.
TEMPLATE_CAPABILITY = "organisation_templates"
#: The closed key set of one such entry: exactly the starter values it owns.
TEMPLATE_KEYS = frozenset({"version", "project_templates", "starter_paths", "documents",
                           "declarations", "copies", "seeds", "appends",
                           "replaceable", "settings", "routing"})
#: The fields a recorded pin authenticates (see ``OrganisationTemplate``).
DIGESTED_FIELDS = ("version", "project_templates", "starter_paths", "settings",
                   "replaceable", "documents", "declarations", "copies")
#: Where a pack ships its manifest beside its modules (P3-4): ``otto/packs/<id>``
#: in a checkout and in an installed wheel alike. The one directory lives in
#: :mod:`otto.core.resources` (imported above), so the template walk, the
#: inventory resolver and the runtime context cannot drift apart.


# --- Template identity and the selection a template proposes (PK-20) ---------
#
# A template is a **named pack selection plus starter values** (contract §11).
# The selection is the pack that declares the template: :func:`template_preset`
# reads the publisher back from the same composition that resolves the pin, so a
# fresh workspace carries exactly what an upgraded equivalent resolves and there
# is no second record to drift. :func:`compare_templates` then classifies a
# candidate against the prior it was pinned to: a same-version change to
# required inputs, defaults or ownership is never cleared by the version stamp.

#: The declared fields a template's identity covers: its required inputs
#: (project templates, starter paths, documents, declarations, copies, seeds and
#: appends), its defaults (``settings``) and its ownership (``replaceable``).
IDENTITY_FIELDS = ("project_templates", "starter_paths", "settings", "replaceable",
                   "documents", "declarations", "copies", "seeds", "appends")


@dataclass(frozen=True)
class TemplatePreset:
    """The ``[[packs]]`` entry a workspace template proposes (contract §11).

    ``id`` is the publishing pack, ``origin`` where its bytes came from,
    ``select`` the template's own contribution and ``requires`` the companion
    packs the publisher names — reported, never auto-activated.
    """

    id: str
    origin: str
    select: tuple[str, ...]
    requires: tuple[str, ...] = ()

    def to_toml(self) -> str:
        """The ``[[packs]]`` block a fresh workspace carries for this preset."""
        lines = ["[[packs]]", f'id = "{self.id}"', f'origin = "{self.origin}"']
        if self.select:
            lines.append("select = [" + ", ".join(json.dumps(name) for name in self.select) + "]")
        return "\n".join(lines) + "\n"

    def to_dict(self) -> dict:
        return {"id": self.id, "origin": self.origin, "select": list(self.select),
                "requires": list(self.requires)}


@dataclass(frozen=True)
class TemplateIdentity:
    """Who publishes a workspace template, at which revision, with which bytes.

    ``pack``, ``origin`` and ``revision`` name the publisher and the exact
    source revision its bytes were read from; ``name``, ``version`` and
    ``digest`` are the pin's own fields (contract §11). Nothing here is a second
    record: the publisher is read back from the same composition that resolves
    the pin, and ``preset`` is the selection a fresh workspace writes.
    """

    pack: str
    origin: str
    revision: str
    name: str
    version: str
    digest: str
    preset: tuple[TemplatePreset, ...] = ()

    def to_dict(self) -> dict:
        return {"pack": self.pack, "origin": self.origin, "revision": self.revision,
                "name": self.name, "version": self.version, "digest": self.digest,
                "preset": [entry.to_dict() for entry in self.preset]}


@dataclass(frozen=True)
class TemplateComparison:
    """What an upgrade changes between two resolved template identities (§11).

    ``changed`` names the declared fields that moved. ``incompatible`` is a
    same-version change to required inputs, defaults or ownership (or a changed
    publisher): the version stamp alone cannot clear it. ``breaking`` is a
    version that moved, which needs the reviewed migration the caller resolves
    field by field. ``fix`` is a same-version content change the template may
    keep its version across, and ``same`` is no change at all.
    """

    status: str
    version_changed: bool
    publisher_changed: bool
    changed: tuple[str, ...]

    @property
    def requires_migration(self) -> bool:
        """Whether the candidate may not be applied as a routine update."""
        return self.status in ("incompatible", "breaking")

    def to_dict(self) -> dict:
        return {"status": self.status, "version_changed": self.version_changed,
                "publisher_changed": self.publisher_changed, "changed": list(self.changed),
                "requires_migration": self.requires_migration}


def _template_names(body, key: str, where: str) -> tuple[str, ...]:
    value = body.get(key, [])
    if not isinstance(value, list) or not all(isinstance(item, str) and item for item in value):
        raise ValueError(f"{where}: {key} must be a list of names")
    return tuple(value)


def _template_source(body, key: str, where: str) -> str:
    """One declared source path inside the pack, or ``""`` when it declares none."""
    if key not in body:
        return ""
    value = body[key]
    if not isinstance(value, str) or not value:
        raise ValueError(f"{where}: {key} must be a non-empty path inside the pack")
    return value


def _template_pairs(body, key: str, where: str) -> tuple[tuple[str, str], ...]:
    value = body.get(key, {})
    if not isinstance(value, dict) or not all(
            isinstance(item, str) and item and isinstance(name, str) and name
            for name, item in value.items()):
        raise ValueError(f"{where}: {key} must be a table of non-empty strings")
    return tuple((name, item) for name, item in value.items())


def _template_settings(body, where: str) -> tuple[GuidanceSetting, ...]:
    value = body.get("settings", [])
    if not isinstance(value, list):
        raise ValueError(f"{where}: settings must be an array of tables")
    settings = []
    for index, entry in enumerate(value):
        keys = {"anchor", "default", "unit", "consumer", "overridable"}
        if not isinstance(entry, dict) or set(entry) - keys:
            raise ValueError(f"{where}: settings[{index}] must be a table of {sorted(keys)}")
        missing = sorted(keys - {"overridable"} - set(entry))
        if missing:
            raise ValueError(f"{where}: settings[{index}] missing {', '.join(missing)}")
        anchor, unit, consumer = entry["anchor"], entry["unit"], entry["consumer"]
        if not all(isinstance(item, str) and item for item in (anchor, unit, consumer)):
            raise ValueError(f"{where}: settings[{index}] needs string anchor, unit and consumer")
        default, overridable = entry["default"], entry.get("overridable", True)
        if type(default) is not int or type(overridable) is not bool:
            raise ValueError(f"{where}: settings[{index}] default must be an integer")
        settings.append(GuidanceSetting(anchor, default, unit, consumer, overridable))
    return tuple(settings)


def _template_entry(name: str, body, pack: Path) -> OrganisationTemplate:
    """One declared workspace template, read as data from the pack that ships it."""
    where = f"{pack.name}/pack.toml contributes.{TEMPLATE_CAPABILITY}.{name}"
    if not isinstance(body, dict):
        raise ValueError(f"{where} must be a table")
    unknown = sorted(set(body) - TEMPLATE_KEYS)
    if unknown:
        raise ValueError(f"{where}: unknown key(s): {', '.join(unknown)}")
    version = body.get("version")
    if not isinstance(version, str) or not version:
        raise ValueError(f"{where}: version must be a non-empty string")
    return OrganisationTemplate(
        version=version,
        project_templates=_template_names(body, "project_templates", where),
        starter_paths=_template_names(body, "starter_paths", where),
        settings=_template_settings(body, where),
        replaceable=_template_names(body, "replaceable", where),
        documents=_template_names(body, "documents", where),
        declarations=_template_names(body, "declarations", where),
        copies=_template_pairs(body, "copies", where),
        seeds=_template_pairs(body, "seeds", where),
        appends=_template_pairs(body, "appends", where),
        routing=_template_source(body, "routing", where))


@dataclass(frozen=True)
class DeclaredTemplate:
    """One declared workspace template and the pack that publishes it.

    ``pack`` is ``None`` only for a historical description resolved outside any
    pack (the pre-conversion ``projects@1``), which therefore names no publisher
    and no source revision.
    """

    entry: OrganisationTemplate
    pack: ResolvedPack | None = None


def _selected_templates(composed: ComposedInventory) -> dict[str, DeclaredTemplate]:
    """The workspace templates one composition *activates*, with their publisher.

    The only reader of ``contributes.organisation_templates``. It consumes the
    composed inventory — the one effective PK-S selection — so a template a pack
    declares but ``select`` left out is never offered, and two selected packs that
    declare one name are refused by the composer, not resolved by overlay order.
    Nothing here walks a pack directory to find templates: the resolved pack is
    carried alongside the entry, so a template's publisher, its origin and its
    exact source revision come from the same composition that resolves the pin
    (PK-20).
    """
    composed.require_composable()
    packs = {pack.id: pack for pack in composed.packs}
    entries: dict[str, DeclaredTemplate] = {}
    for contribution in composed.inventory.contributions(TEMPLATE_CAPABILITY):
        pack = packs[contribution.pack]
        name = contribution.id
        if not NAME.fullmatch(name):
            raise ValueError(f"{pack.root.name}/pack.toml contributes.{TEMPLATE_CAPABILITY} "
                             f"entry {name!r} is not a workspace template name")
        declaration = pack.manifest.contributes[TEMPLATE_CAPABILITY]
        body = next(body for declared, body, _ in contribution_entries(TEMPLATE_CAPABILITY, declaration)
                    if declared == name)
        entries[name] = DeclaredTemplate(_template_entry(name, body, pack.root), pack)
    return entries


def _composed(packs) -> ComposedInventory | None:
    """The caller's effective composition, or ``None`` for the wheel base alone.

    ``packs`` is the composed inventory a workspace's ``[[packs]]`` produced
    (see :func:`workspace_packs`). Pack directories are still accepted for a
    caller that has none: PK-S composes them (:func:`otto.inventory.compose_roots`),
    so the same refusals apply, but only the composed inventory carries a
    workspace's item filters.
    """
    if isinstance(packs, ComposedInventory):
        return packs
    roots = list(packs)
    return compose_roots(roots) if roots else None


def _layered(base: Mapping[str, DeclaredTemplate], packs) -> dict[str, DeclaredTemplate]:
    """``base`` templates with the effective selection layered over them.

    A pack the workspace selects governs what it offers: its shipped default
    entries give way to the activated ones, so a deselected item stays
    deselected. A selected pack whose template reuses another pack's name is a
    refusal, never a shadow.
    """
    composed = _composed(packs)
    if composed is None:
        return dict(base)
    selected = _selected_templates(composed)
    chosen = {pack.id for pack in composed.packs}
    declared = {name: value for name, value in base.items()
                if value.pack is None or value.pack.id not in chosen}
    for name, value in selected.items():
        if name in declared:
            published = declared[name].pack
            raise ValueError(f"organisation template {name!r} is declared by both pack "
                             f"{published.id if published else None!r} and pack {value.pack.id!r}")
    declared.update(selected)
    return declared


def organisation_templates(*packs) -> Mapping[str, OrganisationTemplate]:
    """Every workspace template on offer, by name — discovery, never activation.

    The wheel's default packs plus the effective selection a caller composed
    (pass the :class:`~otto.inventory.ComposedInventory` of the workspace's
    ``[[packs]]``). Nothing is written or pinned until a workspace declares
    ``[organisation]`` naming one.
    """
    base = _selected_templates(wheel_default(PACKS_ROOT))
    if len(packs) == 1 and isinstance(packs[0], ComposedInventory):
        packs = packs[0]
    return MappingProxyType({name: value.entry for name, value in _layered(base, packs).items()})


_TEMPLATE_ENTRIES = _selected_templates(wheel_default())
#: The pack that publishes each shipped template, so a declared path resolves
#: against its own bytes before the wheel's resource root, and its identity can
#: name the exact revision those bytes came from.
_TEMPLATE_PACKS = MappingProxyType({name: value.pack for name, value in _TEMPLATE_ENTRIES.items()})
ORGANISATION_CATALOGUE = MappingProxyType(
    {name: value.entry for name, value in _TEMPLATE_ENTRIES.items()})
#: Only known, shipped descriptions can interpret an earlier pin. Old package
#: bytes may be supplied for comparison, never as executable catalogue code.
_HISTORICAL_ENTRIES = MappingProxyType({(name, entry.version): entry
                                        for name, entry in ORGANISATION_CATALOGUE.items()})
_STARTER_ROOT = Path(__file__).resolve().parent / "starter"
_BASE_PATHS = (".gitignore", "otto.toml", "README.md", "agent/start.md",
               "agent/stand-up.md", ALLOCATION_EXAMPLE,
               "gaps/templates/gap.md", "vision.md")
_VISION_PATHS = (
    ("subject.md", "vision/templates/subject.md"),
    ("aspiration.md", "vision/templates/aspiration.md"),
    ("pillars.md", "vision/pillars/README.md"),
    ("principles.md", "vision/principles/README.md"),
    ("gap.md", "gaps/templates/gap.md"),
)


def _template_layers(root: Path, pack: Path | None) -> tuple[Path, ...]:
    """The roots a selection's declared paths resolve against, in compose order.

    The pack that declares the template comes first, so a pack ships its own
    documents, declarations, copies and seeds; the wheel's resource root is
    below it, so an in-wheel pack's selection names the resources it already
    ships. One rule, applied once, for every declared path.
    """
    return (root,) if pack is None or pack == root else (pack, root)


def _starter_layers(starter: Path, pack: Path | None) -> tuple[Path, ...]:
    """Where a selection's ``starter_paths`` resolve: its pack's own ``starter/``, then the framework's."""
    return (starter,) if pack is None else (pack / "starter", starter)


def _starter_destinations(entry: OrganisationTemplate) -> set[str]:
    """Every path a fresh creation writes before the selection's appends run."""
    return {*_BASE_PATHS, *entry.starter_paths, *(target for _, target in entry.copies),
            *(target for _, target in entry.seeds)}


def _check_starter(name: str, entry: OrganisationTemplate) -> None:
    """Refuse a starter that would write an unsafe, ambiguous or absent path."""
    written = [target for _, target in (*entry.copies, *entry.seeds)]
    for target in (*written, *(target for target, _ in entry.appends)):
        parts = PurePosixPath(target).parts
        if not parts or PurePosixPath(target).is_absolute() or ".." in parts or "\\" in target:
            raise ValueError(f"organisation {name!r} starter path {target!r} must be a "
                             "relative path inside the workspace")
    for target, count in Counter(written).items():
        if count > 1:
            raise ValueError(f"organisation {name!r} writes {target!r} more than once")
    destinations = _starter_destinations(entry)
    for target, _ in entry.appends:
        if target not in destinations:
            raise ValueError(f"organisation {name!r} appends to {target!r}, "
                             "which its starter does not write")


def _resource(layers: tuple[Path, ...], relative: str) -> Path:
    """The first layer holding ``relative``; the resource root reports a miss."""
    for layer in layers:
        if (layer / relative).exists():
            return layer / relative
    return layers[-1] / relative


def _document_matches(layers: tuple[Path, ...], pattern: str) -> list[tuple[Path, Path]]:
    """The ``(layer, path)`` files the first layer matching ``pattern`` declares."""
    for layer in layers:
        matched = sorted(path for path in layer.glob(pattern) if path.is_file())
        if matched:
            return [(layer, path) for path in matched]
    return []


#: The starter values a pin recorded *before* seeds and appends were bound into
#: the digest: ``(name, version)`` -> the :func:`_starter_identity` of exactly
#: those values. A pin recorded then still verifies while the starter is
#: byte-for-byte what it covered; any other starter value — an edited append,
#: a moved seed, a seed on a template that never had one — is bound into the
#: digest and so changes it. This is verification of the legacy form, not a
#: re-recording: nothing here is derived from the current pack.
_COMPATIBLE_STARTERS = MappingProxyType({
    ("software", "1"): "d3437cdd63198b53d2afbb9ab77bd31554e3c1634cedeccd5bf607b38f46d12f",
})


def _starter_identity(entry: OrganisationTemplate) -> str:
    """The digest of an entry's starter-affecting declarations (seeds and appends)."""
    document = asdict(entry)
    text = json.dumps({"seeds": document["seeds"], "appends": document["appends"]}, sort_keys=True)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def compatible_starter(name: str, entry: OrganisationTemplate) -> bool:
    """Whether a starter is exactly the one an earlier, starter-blind pin covered."""
    return _COMPATIBLE_STARTERS.get((name, entry.version)) == _starter_identity(entry)


def _digest_document(name: str, entry: OrganisationTemplate) -> dict:
    """The entry as a pin covers it (:data:`DIGESTED_FIELDS` plus the starter).

    Seeds and appends decide which bytes a fresh workspace receives, so they are
    part of the verified identity. A template without either digests exactly as
    before; one with them is covered unless its starter is the recorded
    :func:`compatible_starter` that predates this binding.
    """
    document = asdict(entry)
    result = {field: document[field] for field in DIGESTED_FIELDS}
    if (entry.seeds or entry.appends) and not compatible_starter(name, entry):
        result["seeds"], result["appends"] = document["seeds"], document["appends"]
    return result


def compose_selections(root: Path | str, selections, *, package_root: Path | None = None,
                       wheel_packs_root: Path | None = None) -> ComposedInventory | tuple:
    """The effective composition of a workspace's parsed ``[[packs]]`` selections.

    One composer for every reader: the configuration loader, creation, reload
    and upgrade all hand the result to :func:`organisation_bundle` as ``packs``.
    ``()`` — no pack selected — leaves only the wheel's default packs.
    """
    if not selections:
        return ()
    # ``compose_workspace`` reads the selection by attribute, never the layer.
    workspace = SimpleNamespace(config=SimpleNamespace(packs=tuple(selections)))
    return compose_workspace(root, workspace, package_root=package_root or PACKAGE_ROOT,
                             wheel_packs_root=wheel_packs_root)


def _workspace_pack_inputs(root: Path | str):
    reader = _read_validator(root)
    return reader.root, reader.packs_declaration(reader.data.get("packs"))


def workspace_packs(root: Path | str) -> ComposedInventory | tuple:
    """The effective PK-S selection a workspace's own ``otto.toml`` declares.

    The single input a caller needs to resolve a selected template — wheel,
    ``git`` or ``local`` — from configuration through creation, reload and
    upgrade.
    """
    return compose_selections(*_workspace_pack_inputs(root))


def organisation_selection(name: str, *, package_root: Path | None = None,
                           starter_root: Path | None = None,
                           packs: Iterable = ()) -> OrganisationSelection:
    """Resolve a shipped name and bind its resources independently of install location."""
    return organisation_bundle(name, package_root=package_root, starter_root=starter_root,
                               packs=packs).selection


#: ``projects@1`` shipped before the catalogue moved out of Python. Preserve
#: its original description so the previous-package reader can interpret that
#: one legacy digest without borrowing any entries from the candidate wheel.
_PROJECTS_V1 = OrganisationTemplate(
    version="1",
    project_templates=("standard", "loop"),
    starter_paths=(
        "projects/README.md", "agent/triage.md", ".github/ISSUE_TEMPLATE/intake.md",
        "agent-tests/README.md", "agent-tests/golden-path.md",
        "agent-tests/cases/start-here.md", "agent-tests/runs/TEMPLATE.md",
    ),
    documents=("guidance/**/*.md",),
    settings=(
        GuidanceSetting("check-in-cadence", 60, "minutes", "otto:workstreams/check-in#report-by-role"),
        GuidanceSetting("status-size", 10, "lines", "otto:workstreams/check-in#report-by-role"),
    ),
    replaceable=("otto:workstreams/plan", "otto:workstreams/iterate"),
)


#: Published catalogue digests grouped by the record schema each carried, so a
#: read-only report can tell prose drift from schema drift.
CATALOGUE_LEDGER = Path(__file__).resolve().parent / "catalogue_ledger.toml"


def record_schema_digest(bundle: "OrganisationBundle") -> str:
    """What of a catalogue decides how records are declared and read: all but its prose."""
    digest = hashlib.sha256()
    for relative, identity in sorted(bundle.resources.items()):
        if not relative.endswith(".md"):
            digest.update(relative.encode("utf-8") + b"\0" + identity.encode("ascii"))
    digest.update(json.dumps(_digest_document(bundle.selection.name, bundle.entry),
                             sort_keys=True).encode("utf-8"))
    return digest.hexdigest()


def same_record_schema(sha256: str, bundle: "OrganisationBundle") -> bool:
    """Whether the ledger records the published ``sha256`` with ``bundle``'s record schema."""
    ledger = tomllib.loads(CATALOGUE_LEDGER.read_text(encoding="utf-8"))
    return sha256 in ledger.get(bundle.selection.name, {}).get(record_schema_digest(bundle), ())


def legacy_selection(name: str, entry: OrganisationTemplate) -> bool:
    """Whether a pin predates the complete resource inventory.

    ``projects@1`` was digested before the inherited guidance inventory was
    enumerated, so its digest omits those procedures and their consumers: a
    matching digest alone cannot establish that every inherited procedure is
    unchanged.
    """
    return name == "projects" and entry == _PROJECTS_V1


def _declared_template(name: str, packs: Iterable = (), *, catalogue=None) -> DeclaredTemplate:
    """The declared workspace template one name resolves to, and its publisher.

    The shipped catalogue is the base — it is data, not code: each name is the
    pack selection its pack's ``contributes.organisation_templates`` entry
    declares (see :func:`organisation_templates`). ``packs`` is the workspace's
    effective composition (:func:`workspace_packs`) layered over it, so a
    workspace-selected ``git`` or ``local`` pack ships a workspace template with
    no Core change, and an item the selection leaves out is never resolved.
    """
    if catalogue is None:
        catalogue = {key: DeclaredTemplate(entry, _TEMPLATE_PACKS.get(key))
                     for key, entry in ORGANISATION_CATALOGUE.items()}
    declared = _layered(catalogue, packs)
    resolved = declared.get(name)
    if resolved is None:
        raise ValueError(f"unknown organisation template {name!r}; "
                         f"choose from {', '.join(declared)}")
    return resolved


def _resolve_declared(name: str, packs: Iterable = (), *, catalogue=None):
    """The entry one template name resolves to, and the pack root that ships it."""
    resolved = _declared_template(name, packs, catalogue=catalogue)
    return resolved.entry, (resolved.pack.root if resolved.pack else None)


def pinned_routing(name: str, *, packs: Iterable = (), catalogue=None) -> dict:
    """The one routing default a selected workspace template declares, and its bytes.

    The pack-contract half of the workspace resolution in
    ``otto.runtime.routing``: ``name`` is an organisation template — the name a
    workspace's ``[organisation]`` pin holds — and the returned mapping is the
    default its publishing pack declares::

        {"pack": ..., "template": ..., "version": ..., "source": ...,
         "digest": ..., "text": ...}

    ``source`` is the declared path inside that pack, ``digest`` the SHA-256 of
    exactly the bytes read, and ``text`` the document a workspace materializes
    its own ``model-routing.yaml`` from, recording ``digest`` as its
    provenance. Nothing is written, no pack is fetched and no workspace is
    touched: one declared default, read through the one loader.

    Refused by name (``ValueError``): a template that declares no default, a
    declared path that leaves its pack, and a declared path that is not a UTF-8
    file beside its pack.
    """
    declared = _declared_template(name, packs, catalogue=catalogue)
    entry = declared.entry
    if not entry.routing:
        raise ValueError(
            f"organisation template {name!r} declares no routing default; "
            "add one `routing` source to its pack's organisation template")
    source = entry.routing
    parts = PurePosixPath(source).parts
    if not parts or PurePosixPath(source).is_absolute() or ".." in parts or "\\" in source:
        raise ValueError(
            f"organisation template {name!r} declares routing default {source!r}, "
            "which must be a relative path inside its pack")
    layers = _template_layers(PACKAGE_ROOT, declared.pack.root if declared.pack else None)
    path = _resource(layers, source)
    if not path.is_file():
        raise ValueError(
            f"organisation template {name!r} declares routing default {source!r}, "
            f"which is not a file beside {layers[0]}")
    raw = path.read_bytes()
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError(
            f"organisation template {name!r} routing default {source!r} is not "
            f"UTF-8 text: {exc}") from None
    return {"pack": declared.pack.id if declared.pack else "",
            "template": name, "version": entry.version, "source": source,
            "digest": hashlib.sha256(raw).hexdigest(), "text": text}


def _template_preset(name: str, declared: DeclaredTemplate) -> tuple[TemplatePreset, ...]:
    """The ``[[packs]]`` selection a template proposes: its publisher and companions.

    A template *is* a named pack selection (contract §11), so the selection is
    derived, never hand-written: the pack that declares the template names
    itself, ``select`` activates this template's own contribution, and the
    companions it ``requires`` are reported for the caller to resolve rather
    than activated here. A historical description resolved outside any pack
    proposes nothing, because it has no publisher to name.
    """
    pack = declared.pack
    if pack is None:
        return ()
    return (TemplatePreset(pack.id, pack.origin, (name,), pack.manifest.requires_packs),)


def _template_identity(name: str, declared: DeclaredTemplate,
                       digest: str) -> TemplateIdentity | None:
    """The publisher and revision ``name`` came from, or ``None`` outside a pack."""
    pack = declared.pack
    if pack is None:
        return None
    # A ``wheel`` pack's bytes travel with the Otto release version, a ``git``
    # pack pins one exact commit and a ``local`` pack a tree digest, so the
    # source revision is recoverable for all three origins without inventing an
    # order between them.
    revision = pack.digest if pack.origin == "local" else pack.version
    return TemplateIdentity(pack.id, pack.origin, revision, name, declared.entry.version,
                            digest, _template_preset(name, declared))


def template_identity(name: str, **resolved) -> TemplateIdentity:
    """Who publishes ``name``, at which revision, and the selection it proposes.

    One answer for creation, the pin's own reader and the rolling comparison
    (contract §11): the publisher comes from the same composition that resolves
    the pin, and the digest is the pin's own. A historical description resolved
    outside any pack has no publisher, so it is refused by name rather than
    reported as a template some pack ships.
    """
    identity = organisation_bundle(name, **resolved).identity
    if identity is None:
        raise ValueError(f"organisation template {name!r} is not published by a pack")
    return identity


def template_preset(name: str, **resolved) -> tuple[TemplatePreset, ...]:
    """The ``[[packs]]`` selection a fresh workspace carries for ``name``.

    The same selection an upgraded equivalent resolves, because both read the
    publisher from the one composition (contract §11).
    """
    return template_identity(name, **resolved).preset


def compare_templates(prior: OrganisationBundle,
                      candidate: OrganisationBundle) -> TemplateComparison:
    """Classify a candidate template against the pin it upgrades (contract §11).

    ``prior`` and ``candidate`` are resolved bundles, so the comparison sees the
    declarations and digests both readers already verified. A version that moved
    is ``breaking`` and keeps its ``changed`` fields for the caller's reviewed
    migration. A declaration that moved *under one version* — or a different
    publisher — is ``incompatible``: the version stamp alone cannot clear it and
    :func:`require_compatible` refuses it. A same-version content-only change is
    ``fix`` and ``same`` is no change at all.
    """
    if prior.selection.name != candidate.selection.name:
        raise ValueError(f"cannot compare organisation {prior.selection.name!r} "
                         f"with {candidate.selection.name!r}")
    changed = tuple(field for field in IDENTITY_FIELDS
                    if getattr(prior.entry, field) != getattr(candidate.entry, field))
    version_changed = prior.entry.version != candidate.entry.version
    publisher_changed = bool(prior.identity and candidate.identity
                             and (prior.identity.pack, prior.identity.origin)
                             != (candidate.identity.pack, candidate.identity.origin))
    if publisher_changed or (changed and not version_changed):
        status = "incompatible"
    elif version_changed:
        status = "breaking"
    elif (prior.identity and candidate.identity
          and prior.identity.digest != candidate.identity.digest):
        status = "fix"
    else:
        status = "same"
    return TemplateComparison(status, version_changed, publisher_changed, changed)


def require_compatible(prior: OrganisationBundle,
                       candidate: OrganisationBundle) -> TemplateComparison:
    """Refuse a same-version change to required inputs, defaults or ownership.

    The version stamp is the promise a pin records, so a declaration that moved
    under one version must be carried by a migration the owner reviews — never
    applied silently at the old version number (contract §11).
    """
    comparison = compare_templates(prior, candidate)
    if comparison.status == "incompatible":
        moved = [*comparison.changed]
        if comparison.publisher_changed:
            moved.append("publisher")
        raise ValueError(f"organisation {candidate.selection.name!r} changed "
                         f"{', '.join(moved) or 'its declaration'} without a version "
                         f"increment ({prior.entry.version}); increment the version for "
                         "a breaking change and record the migration")
    return comparison


def previous_organisation_bundle(root: Path, name: str, version: str, *, package: Path,
                                 assets: Path) -> OrganisationBundle:
    """Resolve a historical selection using only the supplied package's data."""
    wheel = packs_root(package)
    catalogue = _selected_templates(wheel_default(wheel))
    if name == "projects" and version == "1":
        # A pre-conversion package supplied the assets but had no pack entry.
        # Treat that one known description as a guidance default, so an
        # explicit workspace selection can still filter it out. It names no
        # publisher, so the comparison never invents one for it.
        catalogue.setdefault("projects", DeclaredTemplate(_PROJECTS_V1))
    packs = compose_selections(*_workspace_pack_inputs(root), package_root=assets,
                              wheel_packs_root=wheel)
    declared = _declared_template(name, packs, catalogue=catalogue)
    if version != declared.entry.version:
        raise ValueError(f"unavailable pinned organisation {name}@{version}")
    return _organisation_bundle(name, declared, assets, package / "starter")


def organisation_bundle(name: str, *, package_root: Path | None = None,
                        starter_root: Path | None = None,
                        version: str | None = None,
                        packs: Iterable = ()) -> OrganisationBundle:
    """Resolve one workspace template through the packs that ship it.

    ``packs`` is the caller's effective composition (see
    :func:`workspace_packs`). A bundle binds the selection's resources
    independently of install location, so a caller may resolve the installed
    entry against another package's bytes, and it carries the template's
    :class:`TemplateIdentity`, so the pin, the publisher and the selection a
    fresh workspace writes are one resolution rather than three.
    """
    declared = _declared_template(name, packs)
    if version is not None and version != declared.entry.version:
        entry = _HISTORICAL_ENTRIES.get((name, version))
        if entry is None:
            raise ValueError(f"unavailable pinned organisation {name}@{version}")
        declared = replace(declared, entry=entry)
    return _organisation_bundle(name, declared, package_root or PACKAGE_ROOT,
                                starter_root or _STARTER_ROOT)


def _organisation_bundle(name: str, declared: DeclaredTemplate,
                         package_root: Path, starter_root: Path) -> OrganisationBundle:
    entry = declared.entry
    pack = declared.pack.root if declared.pack else None
    root = package_root.resolve()
    layers = _template_layers(root, pack)
    starter = starter_root.resolve()
    _check_starter(name, entry)
    starter_layers = _starter_layers(starter, pack)
    resources = {f"starter/{path}": starter / path for path in _BASE_PATHS}
    resources.update({f"starter/{path}": _resource(starter_layers, path)
                      for path in entry.starter_paths})
    for path in ("guidance/stand-up.md", "guidance/operating-contract.md", "guidance/settings.md"):
        resources[path] = root / path
    for source, _ in _VISION_PATHS:
        resources[f"templates/vision/{source}"] = root / "templates/vision" / source
    for source in COMMON:
        resources[f"templates/project/{source}"] = root / "templates/project" / source
    for template in entry.project_templates:
        manifest = load_manifest(root / "templates" / template / "template.toml",
                                 root, root / "templates", owner_label="package root")
        for path in (manifest.source, manifest.workstream, *(doc.source for doc in manifest.documents)):
            resources[path.relative_to(root).as_posix()] = path
    # Declared inherited documents, composed declarations and workspace copies
    # are the bundle's operating procedures; each is digested so an upgrade
    # can surface a changed procedure rather than conceal it. A document first
    # bound here was absent from a legacy pin's original resource list, so it
    # stays out of that pin's backward-compatible digest yet is still diffed.
    inherited_documents = set()
    for pattern in entry.documents:
        matched = _document_matches(layers, pattern)
        if not matched:
            raise ValueError(f"organisation {name!r} declares no document for {pattern!r}")
        for layer, path in matched:
            relative = path.relative_to(layer).as_posix()
            if relative not in resources:
                inherited_documents.add(relative)
            resources[relative] = path
    # Every source a fresh creation reads is bound, whether or not a document
    # glob already covers it: a seed's bytes can never change unseen.
    for relative in (*entry.declarations, *(source for source, _ in entry.copies),
                     *(source for source, _ in entry.seeds)):
        resources[relative] = _resource(layers, relative)
    consumers = set()
    for setting in entry.settings:
        match = re.fullmatch(r"otto:(workstreams/[a-z0-9-]+)#([a-z0-9-]+)", setting.consumer)
        if not match or not NAME.fullmatch(setting.anchor):
            raise ValueError(f"invalid guidance setting {setting.anchor!r} or consumer")
        relative = f"guidance/{match[1]}.md"
        resources[relative] = _resource(layers, relative)
        consumers.add(relative)
    if len({s.anchor for s in entry.settings}) != len(entry.settings):
        raise ValueError("ambiguous organisation setting")

    # TM-2's projects@1 pin covered exactly the original resource list.
    # Bind the additional consumers and the complete manifest on new versions.
    legacy = legacy_selection(name, entry)
    seeded = {source for source, _ in entry.seeds}
    digest = hashlib.sha256()
    identities, contents = {}, {}
    for relative, path in sorted(resources.items()):
        if path.resolve() != path or not path.is_file():
            raise ValueError(f"missing or unsafe organisation resource: {relative}")
        raw = path.read_bytes()
        # A seed may be any bytes; every other resource is guidance text.
        contents[relative] = raw.decode("utf-8", errors="surrogateescape" if relative in seeded else "strict")
        identity = hashlib.sha256(raw)
        identities[relative] = identity.hexdigest()
        if not legacy or (relative not in consumers and relative not in inherited_documents):
            digest.update(relative.encode("utf-8") + b"\0" + identity.digest())
    if not legacy:
        digest.update(json.dumps(_digest_document(name, entry), sort_keys=True).encode("utf-8"))
    defaults = markdown.markdown_heading_anchors(contents["guidance/settings.md"])
    for setting in entry.settings:
        procedure, anchor = setting.consumer.removeprefix("otto:").split("#")
        text = contents[f"guidance/{procedure}.md"]
        headings = markdown.markdown_heading_anchors(text)
        section = next((title for level, title, slug in headings if level == 2 and slug == anchor), None)
        if (not any(level == 2 and slug == setting.anchor for level, _, slug in defaults)
                or not section or f"(../settings.md#{setting.anchor})" not in markdown.section_by_heading(
                    text, section)):
            raise ValueError(f"unavailable setting {setting.anchor!r} or consumer {setting.consumer}")
    manifests = {key: tomllib.loads(contents[f"templates/{key}/template.toml"])
                 for key in entry.project_templates}
    value = digest.hexdigest()
    return OrganisationBundle(OrganisationSelection(name, entry.version, value), entry, root,
                              MappingProxyType(identities), MappingProxyType(contents),
                              MappingProxyType(manifests),
                              _template_identity(name, declared, value))


_VISION_DECLARATIONS = """
[kinds.pillar]
name = "pillars"
files = ["vision/pillars/[a-z0-9]*.md"]

[kinds.principle]
name = "principles"
files = ["vision/principles/[a-z0-9]*.md"]

[[relation_kinds]]
name = "gap-pillar"
sources = ["gap"]
targets = ["pillar"]
roles = ["primary", "supporting"]
by_role = { primary = { per_source = "exactly-one" } }
"""


def starter_files(*, vision: bool = True, package_root: Path = PACKAGE_ROOT,
                  starter_root: Path | None = None) -> Mapping[str, bytes]:
    """Fresh starter resource projection for the single F-3 setup boundary.

    The default vision selection adds package resources and declarations; off
    leaves the basic gap, intake, behavioral scaffold and navigation intact.
    This never reads or removes an existing workspace. CA-5/CA-4 provide their
    accepted form resources/setup; RD-2/RD-5 provide their composition resources
    and declarations through F-3's preview/apply, not through this function's
    own state or an automatic action.
    """
    starter = _STARTER_ROOT if starter_root is None else Path(starter_root).resolve()
    files = {path.relative_to(starter).as_posix(): path.read_bytes()
             for path in sorted(starter.rglob("*"))
             if path.is_file() and "__pycache__" not in path.parts and path.suffix != ".pyc"}
    # Starter resources include the inert allocation example by their own glob.
    _select_vision(files, vision, package_root, projects=True)
    return MappingProxyType(files)


def _select_vision(files: dict[str, bytes], vision: bool, package_root: Path, *, projects: bool) -> None:
    if type(vision) is not bool:
        raise ValueError("vision selection must be a boolean")

    def change(path: str, old: str, new: str) -> None:
        text = files[path].decode("utf-8")
        if text.count(old) != 1:
            raise ValueError(f"starter {path}: expected one selection seam {old!r}")
        files[path] = text.replace(old, new).encode("utf-8")

    if vision:
        resources = Path(package_root).resolve() / "templates" / "vision"
        for source, target in _VISION_PATHS:
            files[target] = (resources / source).read_bytes()
        files["vision.md"] += (
            "\n## Pillars and driving principles\n\n"
            "Use the [shared subject template](vision/templates/subject.md) to write "
            "[pillars](vision/pillars/README.md) and [principles](vision/principles/README.md). "
            "Each has a statement, explanation and aspirations. "
            "See the [generated vision summary](vision/summary.md) for their current overview "
            "and the gaps linked to pillars.\n"
        ).encode("utf-8")
        files["otto.toml"] += _VISION_DECLARATIONS.encode("utf-8")
    else:
        del files["vision.md"]
        config = files["otto.toml"].decode("utf-8")
        config, count = re.subn(r"(?ms)^\[kinds\.vision\]\n.*?(?=^\[|\Z)", "", config)
        if count != 1:
            raise ValueError("starter otto.toml: expected one vision declaration")
        files["otto.toml"] = config.encode("utf-8")
        if not projects:
            return
        change("README.md", "The [vision](vision.md) records where we are going. Use ", "Use ")
        change("agent/start.md", ", its [vision](../vision.md) and the project", " and the project")
        change("agent/start.md",
               "The stable kinds `vision`, `gap` and `project` mean direction, gap and project; their `name` fields are this workspace's words for them (initially vision, gaps and projects).",
               "The stable kinds `gap` and `project` mean gap and project; their `name` fields are this workspace's words for them (initially gaps and projects).")
        change("agent-tests/README.md", "brief: vision.md", "brief: README.md")
        # Only the omitted-vision fixture uses the available direction source;
        # the default fixture retains its original behavioral expectation.
        change("agent-tests/cases/start-here.md",
               "Read the workspace README, then its vision and the relevant project.",
               "Read the workspace README and the relevant project.")


def allocation_example() -> bytes:
    """The packaged neutral sidecar example, exactly as shipped.

    It lives in the starter tree, so ``otto new`` writes it from ``_BASE_PATHS``
    and this accessor feeds ``otto setup``/``otto upgrade`` the same bytes.
    """
    return (_STARTER_ROOT / ALLOCATION_EXAMPLE).read_bytes()


def workspace_files(selection: OrganisationSelection | None, *, vision: bool = True,
                    packs: Iterable = ()) -> dict[str, bytes]:
    """Project the Foundation resources for fresh creation only.

    ``packs`` is the caller's effective composition (:func:`workspace_packs`),
    so a workspace template a third-party pack ships is created from that pack's
    own starter values, including starter bytes under its ``starter/`` (see
    :func:`_resolve_declared`).
    """
    paths = _BASE_PATHS
    entry, pack = (None, None)
    if selection:
        entry, pack = _resolve_declared(selection.name, packs)
        paths += entry.starter_paths
    starter_layers = _starter_layers(_STARTER_ROOT, pack)
    files = {path: (_STARTER_ROOT / path if path in _BASE_PATHS
                    else _resource(starter_layers, path)).read_bytes() for path in paths}
    _select_vision(files, vision, PACKAGE_ROOT, projects=selection is not None)
    if selection:
        _check_starter(selection.name, entry)
        layers = _template_layers(PACKAGE_ROOT, pack)
        # The declared operating model is written before the selection record,
        # so a created workspace carries its release/lane declarations and
        # pipeline instead of an empty skeleton. Copies, seeds and appends are
        # the selection's own starter values: which files they name is pack
        # data, never a template name Core knows.
        for source, target in entry.copies:
            files[target] = _resource(layers, source).read_bytes()
        for source, target in entry.seeds:
            files[target] = _resource(layers, source).read_bytes()
        for target, text in entry.appends:
            files[target] += text.encode("utf-8")
        for fragment in entry.declarations:
            files["otto.toml"] += b"\n" + _resource(layers, fragment).read_bytes()
        files["otto.toml"] += (
            f'\n[organisation]\nname = "{selection.name}"\nversion = "{selection.version}"\n'
            f'sha256 = "{selection.sha256}"\n'
        ).encode()
        return files

    # Leave only the direction declarations. The project front door, Now
    # markers, intake and behavioural fixtures all assume a project pack.
    config, count = re.subn(rb"(?ms)^\[kinds\.project\]\n.*?(?=^\[|\Z)", b"", files["otto.toml"])
    if count != 1:
        raise ValueError("starter otto.toml: expected one project declaration")
    # As in a clean checkout, check still renders the skill sources and
    # checks any existing output. Don't generate role packages on first use.
    files["otto.toml"] = config + b"\n[check_policies.skill-packages-current]\nallow_missing_output = true\n"
    direction = "Write the [vision](vision.md) and review its [summary](vision/summary.md). " if vision else ""
    files["README.md"] = (
        "# Workspace\n\n## Direction\n\n" + direction +
        "Use the [gap template](gaps/templates/gap.md) to record obstacles.\n\n"
        "Start with [the agent guide](agent/start.md) and the [stand-up interview](agent/stand-up.md). "
        "Run `otto check` to verify the workspace. [otto-version.txt](otto-version.txt) records "
        "the version used at creation. See [otto.toml](otto.toml) for the source pin, if available.\n\n"
        "## Choosing a template\n\n"
        "This workspace starts without an organisation template. See `otto new --help` for "
        "installed choices. To inspect the project workflow later, run "
        "`otto new example --template projects --preview` with an unused path. "
        "Review the proposed declarations and files before adopting them. "
        "Changing Otto versions leaves the choice with you.\n"
    ).encode()
    files["agent/start.md"] = b"""---
description: Find the workspace direction, stand-up interview and common rules.
skill: true
---

# Start here

Read the [workspace README](../README.md), [declaration](../otto.toml) and
[stand-up guide](stand-up.md). Use `otto guidance show otto:operating-contract`
for authority, proof and handoff requirements and `otto guidance show otto:settings`
for defaults. Inspect available guidance with `otto guidance list`.
Reading guidance assigns no roles and gives no permission to start work.
"""
    return files


def vision_summary_view(workspace: Workspace):
    """Return the common view only for the selected structured vision relation.

    F-3 registers this through the existing built-in view loader; the summary
    uses canonical records and relationships, never a separate catalog.
    The whole-file target must be absent or explicitly designated as generated
    by its own first-line view marker. Relation selection alone is not consent
    to replace an existing authored summary.
    """
    from .views import View

    if not any(rule["name"] == "gap-pillar" for rule in workspace.relation_kinds):
        return ()
    kinds = {kind.name for kind in workspace.record_kinds}
    if not {"vision", "pillar", "principle", "gap"} <= kinds:
        raise ValueError("structured vision requires vision, pillar, principle and gap kinds")
    return (View("vision-summary", ("otto.toml", "vision, pillar, principle and gap records"),
                 "vision/summary.md", lambda root: render_vision_summary(workspace, root),
                 require_owned_target=True),)


def render_vision_summary(workspace: Workspace, root: Path) -> str:
    """Project authored statements, aspiration headings and typed gap links."""
    from .relationships import RelationshipIndex, RelationshipSchema

    if root.resolve() != workspace.root:
        raise ValueError("vision summary must render in its declared workspace")
    batch = load_records(workspace)
    graph = RelationshipIndex.from_batch(batch, schema=RelationshipSchema.from_workspace(workspace))
    records = {record.ref: record for record in batch.records}

    def label(value: str) -> str:
        # Render the projection as text, not a second copy of authored
        # relative Markdown links or source markup.
        value = re.sub(r"!?\[([^\]\n]*)\]\([^)\n]*\)", r"\1", value)
        return html.escape(" ".join(value.split())).replace("[", "&#91;").replace("]", "&#93;")

    def link(record, heading=None, anchor=None):
        target = posixpath.relpath(record.source.path, "vision")
        href = quote(target, safe="/")
        if anchor:
            href += "#" + quote(anchor, safe="-_")
        return f"[{label(heading or record.title or str(record.ref))}]({href})"

    output = ["# Vision summary", "", "Authored direction: " + ", ".join(
        link(record) for record in sorted(batch.records, key=lambda record: record.source.path)
        if record.ref.kind == "vision"), ""]
    for kind, heading in (("pillar", "Pillars"), ("principle", "Driving principles")):
        output.extend((f"## {heading}", ""))
        subjects = sorted((record for record in batch.records if record.ref.kind == kind),
                          key=lambda record: record.source.path)
        if not subjects:
            output.extend(("None recorded.", ""))
        for subject in subjects:
            text = _read_source(workspace, subject.source.path)
            required = ["Statement", "Explanation", "Aspirations"]
            problem = markdown.ordered_heading_error(markdown.headings(text), required)
            if problem:
                _error(subject.source, problem)
            statement = markdown.section(text, "Statement")
            if not statement.strip():
                _error(subject.source, "vision subject needs a Statement")
            output.append(f"- {link(subject)} — {label(statement)}")
            active = False
            for level, title, anchor in markdown.markdown_heading_anchors("\n".join(live_lines(text))):
                if level <= 2:
                    active = level == 2 and title == "Aspirations"
                elif level == 3 and active:
                    output.append(f"  - {link(subject, title, anchor)}")
            output.append("")
    output.extend(("## Gaps", ""))
    gaps = sorted((record for record in batch.records if record.ref.kind == "gap"),
                  key=lambda record: record.source.path)
    if not gaps:
        output.append("None recorded.")
    for gap in gaps:
        links = [f"{edge.role}: {link(records[edge.target])}"
                 for edge in graph.relationships if edge.kind == "gap-pillar" and edge.source == gap.ref]
        assessment = gap.fields.get("Assessment") or gap.status or "Not assessed"
        output.append(f"- {link(gap)} — {label(assessment)}; " + "; ".join(links))
    return "\n".join(output).rstrip() + "\n"


def _register_organisation_services() -> None:
    """Hand the organisation readers to the workspace reader's declared seam.

    §2 keeps ``workspace`` from importing ``engine``, so ``otto.config`` resolves
    a declared organisation's bundle, its effective ``[[packs]]`` selection and
    its stale-pin digest check through the seam in
    :mod:`otto.core.engine_seams` instead of importing this module.  The
    composition root reconciles it on first use; see ``otto.bootstrap.composition``.
    """
    from .core.engine_seams import register_organisation_services
    register_organisation_services(organisation_bundle, compose_selections, same_record_schema)


_register_organisation_services()


def _register_engine_callables() -> None:
    """Hand this module's callables to the engine's declared seam.

    ``checks`` reads ``_git`` / ``_base_commit`` / ``COMMON`` /
    ``check_pack_shape`` while it compares a workspace against a pinned base and
    ``views`` composes the engine's own ``vision_summary_view``.  §2 keeps the
    ``engine`` stratum one-directional, so these arrive over the seam in
    :mod:`otto.core.engine_seams` instead of a ``checks → templates`` /
    ``views → templates`` import.  The composition root reconciles it on first
    use; see ``otto.bootstrap.composition``.
    """
    from .core.engine_seams import register_template_callables
    register_template_callables(_git, _base_commit, COMMON, check_pack_shape,
                                vision_summary_view)


_register_engine_callables()
