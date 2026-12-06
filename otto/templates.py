"""Template declarations, fresh pack creation and project pack shape checks.

The inventory is data, not executable guidance. The package root is injectable
for tests and for the distribution resource locator; workspace manifests never
override package manifests. Historical adapters are never imported.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import errno
import hashlib
import html
from fnmatch import fnmatchcase
import os
from pathlib import Path, PurePosixPath
import posixpath
import re
import shutil
import stat
import subprocess
import tempfile
import tomllib
from types import MappingProxyType
from typing import Iterable, Mapping
from urllib.parse import quote

from . import __version__, markdown
from .checks import Context, LINK
from .config import Workspace, _path_reason, load_workspace, read_declaration
from .git import git_result
from .ids import LocatedError, RecordRef, SourceLocation, identity_from_path
from .records import Record, RecordBatch, _live_lines, _read_source, load_records


def _resource_root(module_file: Path) -> Path:
    """Use installed assets, or the authored tree of an Otto checkout."""
    package = module_file.resolve().parent
    installed = package / "_assets"
    if installed.exists() or installed.is_symlink():
        return installed

    # Never fall back to the working directory or to unrelated templates
    # and guidance alongside a package in site-packages.
    checkout = package.parent
    try:
        with (checkout / "pyproject.toml").open("rb") as stream:
            project = tomllib.load(stream).get("project")
    except (OSError, ValueError):
        return installed
    if isinstance(project, dict) and project.get("name") == "banodoco-otto":
        return checkout
    # Missing installed resources stay missing; the existing readers
    # diagnose them rather than consulting another distribution's data.
    return installed


PACKAGE_ROOT = _resource_root(Path(__file__))
COMMON = ("plan.md", "inputs.md", "tasks.md")
NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
TASK_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9]*(?:[.-][A-Za-z0-9]+)*")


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
    anchor: str | None
    documents: tuple[DocumentRequirement, ...]
    location: SourceLocation
    source: Path
    owner: Path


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
class TaskRow:
    """One authored task row, including its line and unmodified status cells.

    Dependencies stay as authored text: older packs may contain prose rather
    than a list of IDs. A malformed row is retained for starter diagnostics,
    but does not count as a real task in legacy template references.
    """

    task_id: str | None
    outcome: str
    depends_on: str
    progress: str
    proof: str
    route: str
    scope: str
    line: int
    well_formed: bool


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
    return [(title, line) for line, value in enumerate(_live_lines(text), 1)
            for level, title, _ in markdown.markdown_heading_anchors(value)
            if level == 2]


def _h1(text: str) -> int:
    return next((line for line, value in enumerate(_live_lines(text), 1)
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


def load_manifest(path: Path, owner_root: Path, template_root: Path, *,
                  owner_label: str = "workspace root") -> TemplateManifest:
    """Load and validate one manifest and its referenced authored sources."""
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
    _table(data, (), "template", {"version", "name", "workstream", "documents"},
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

    reference = _string(data["workstream"], ("workstream",), "workstream", source)
    address, separator, anchor = reference.partition("#")
    where = source.location(("workstream",))
    workstream = _relative(owner_root, address, where,
                           f"template {name}: workstream must resolve inside {owner_label}")
    if workstream.suffix != ".md":
        _error(where, f"template {name}: workstream must name a Markdown document")
    if not _file(workstream, where):
        _error(where, f"template {name}: workstream target does not exist: {reference}")
    if separator:
        text = _read(workstream, where)
        anchors = {value for _, _, value in markdown.markdown_heading_anchors("\n".join(_live_lines(text)))}
        if not anchor or anchor not in anchors:
            _error(where, f"template {name}: workstream anchor does not exist: {reference}")

    raw_documents = data.get("documents", [])
    if not isinstance(raw_documents, list):
        raise source.error(("documents",), "documents must be an array of tables")
    documents = []
    seen = set(COMMON)
    manifest_directory = path.parent.resolve()
    for index, entry in enumerate(raw_documents):
        key = ("documents", index)
        if not isinstance(entry, dict):
            raise source.error(key, "documents must be an array of tables")
        _table(entry, key, "documents", {"path", "source", "headings", "task_reference_field"},
               ("path", "source", "headings"), source)
        document_path = _string(entry["path"], key + ("path",), "documents.path", source)
        # A pack-relative path is validated lexically here and against the
        # actual pack's resolved root when the document is checked.
        if _path_reason(document_path, allow_dot=False):
            raise source.error(key + ("path",), f"template {name}: documents.path must resolve inside pack root")
        normalized = PurePosixPath(document_path).as_posix()
        if normalized in seen:
            raise source.error(key + ("path",), f"template {name}: duplicate or common document path {normalized!r}")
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
    return TemplateManifest(name, workstream, anchor if separator else None,
                            tuple(documents), source.location(("name",)), path, owner_root)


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


def discover_templates(workspace: Workspace, *, package_root: Path = PACKAGE_ROOT
                       ) -> Mapping[str, TemplateManifest]:
    package_root = Path(package_root).resolve()
    inventory = {}
    roots = (
        (package_root, package_root / "templates", "package root", SourceLocation("templates", 1)),
        (workspace.root, workspace.paths["templates"], "workspace root",
         workspace.source_map.location(("paths", "templates"))),
    )
    for owner, root, label, where in roots:
        for path in _manifest_paths(owner, root, label, where):
            manifest = load_manifest(path, owner, root, owner_label=label)
            if manifest.name in inventory:
                _error(manifest.location, f"duplicate template name {manifest.name!r}")
            inventory[manifest.name] = manifest
    return MappingProxyType(inventory)


def _field_rows(text: str, field: str):
    """Return live header, fenced header, and live body declarations."""
    pattern = re.compile(r"^ {0,3}\*\*" + re.escape(field) + r":\*\*[ \t]*(.*)$")
    live = _live_lines(text)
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


def _selection(text: str, source: SourceLocation) -> TemplateSelection:
    header, fenced, body = _field_rows(text, "Template")
    if len(header) > 1:
        _error(SourceLocation(source.path, header[1][0]), "duplicate Template field")
    if header:
        line, value = header[0]
        location = SourceLocation(source.path, line)
        if not value:
            _error(location, "empty Template field")
        if not NAME.fullmatch(value):
            _error(location, f"unknown project template '{value}'")
        return TemplateSelection(value, True, location)
    if fenced:
        _error(SourceLocation(source.path, fenced[0][0]), "Template declaration is inside a fenced block")
    if body:
        _error(SourceLocation(source.path, body[0][0]), "Template must be in the project header")
    return TemplateSelection("standard", False, source)


def select_template(text: str, source: SourceLocation,
                    templates: Mapping[str, TemplateManifest]) -> TemplateSelection:
    selection = _selection(text, source)
    if selection.name not in templates:
        _error(selection.location, f"unknown project template {selection.name!r}")
    return selection


def _cells(line: str) -> tuple[str, ...] | None:
    line = line.strip()
    if "|" not in line:
        return None
    if line.startswith("|"):
        line = line[1:]
    if line.endswith("|"):
        line = line[:-1]
    return tuple(cell.strip() for cell in line.split("|"))


def _separator(cells: tuple[str, ...] | None) -> bool:
    return bool(cells) and all(re.fullmatch(r":?-{1,}:?", cell) for cell in cells)


def _tables(text: str):
    """Yield live table headers, their authored lines, and consecutive data rows."""
    lines = _live_lines(text)
    index = 0
    while index + 1 < len(lines):
        header = _cells(lines[index])
        separator = _cells(lines[index + 1])
        if not header or _separator(header) or not _separator(separator) or len(header) != len(separator):
            index += 1
            continue
        header_line = index + 1
        index += 2
        rows = []
        while index < len(lines):
            cells = _cells(lines[index])
            if cells is None:
                break
            if (index + 1 < len(lines) and _separator(_cells(lines[index + 1]))
                    and len(cells) == len(_cells(lines[index + 1]))):
                break
            if not _separator(cells) and cells != header:
                rows.append((index + 1, cells))
            index += 1
        yield header, header_line, rows


def _task_cell(cell: str) -> tuple[str | None, str]:
    """Read the leading ID, retaining the existing bold/code span syntax."""
    marker_match = re.match(r"^(\*\*|" + re.escape(chr(96)) + r"+)", cell)
    tail = ""
    if marker_match:
        marker = marker_match[1]
        close = cell.find(marker, len(marker))
        tail = cell[close + len(marker):] if close != -1 else ""
        if close == -1 or (tail and not tail[0].isspace()):
            return None, cell
        cell = cell[len(marker):close]
    parts = cell.split(maxsplit=1)
    if not parts or not TASK_ID.fullmatch(parts[0]):
        return None, (cell + tail).strip()
    outcome = " ".join(part for part in (parts[1] if len(parts) > 1 else "", tail.strip()) if part)
    return parts[0], outcome


def read_task_rows(text: str, task_header: tuple[str, ...] | None = None) -> tuple[TaskRow, ...]:
    """Read live task tables, in source order, without enforcing a pack policy.

    With a header, match it exactly (including workspace-specific shapes).
    Otherwise recognize Task and Unit tables, and tables with Route or Progress
    columns, for report consumers.
    Empty, correctly sized scaffold rows are not tasks. Nonempty malformed
    rows remain visible so strict packs cannot silently lose work.
    """
    result = []
    for header, _, rows in _tables(text):
        if task_header is not None:
            if header != task_header:
                continue
        elif (header[0] not in {"Task / outcome", "Task", "Unit / outcome", "Unit"}
              and not {"Route", "Progress"}.intersection(header)):
            continue
        for line, cells in rows:
            well_formed = len(cells) == len(header)
            if well_formed and not any(cells):
                continue
            fields = dict(zip(header, cells))
            task_id, outcome = _task_cell(cells[0])
            result.append(TaskRow(
                task_id, outcome, fields.get("Depends on", ""),
                fields.get("Progress", ""), fields.get("Focused proof", ""),
                fields.get("Route", ""), fields.get("Scope", ""), line, well_formed,
            ))
    return tuple(result)


def _has_evidence_link(progress: str) -> bool:
    # A literal example in an inline code span or an escaped '[' is not a link.
    live = re.sub(r"(?<!\x60)(\x60+)(?!\x60).*?(?<!\x60)\1(?!\x60)", "", progress)
    for hit in LINK.finditer(live):
        prefix = live[:hit.start()]
        if (len(prefix) - len(prefix.rstrip("\\"))) % 2 == 0 and hit.group(1).strip():
            return True
    return False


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


def _matches(path: str, pattern: str) -> bool:
    parts = PurePosixPath(path).parts
    patterns = tuple(part for part in pattern.split("/") if part not in {"", "."})

    def match(i, j):
        if j == len(patterns):
            return i == len(parts)
        if patterns[j] == "**":
            return match(i, j + 1) or (i < len(parts) and match(i + 1, j))
        return i < len(parts) and fnmatchcase(parts[i], patterns[j]) and match(i + 1, j + 1)

    return match(0, 0)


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


def _pack_errors(workspace: Workspace, source: SourceLocation,
                 manifest: TemplateManifest, shape: CommonShape, *,
                 strict_tasks: bool = False) -> list[LocatedError]:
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

    for name, required in (("plan.md", shape.plan_headings), ("inputs.md", shape.inputs_headings)):
        heading_errors(name, document(name, True), required, "common pack")
    tasks = document("tasks.md", True)
    if tasks is not None:
        header = next(_tables(tasks), None)
        if header is None:
            errors.append(LocatedError(source, "common pack: no task table; start the file's first table with the template's header row."))
        elif header[0] != shape.task_header:
            errors.append(LocatedError(SourceLocation((authored / "tasks.md").as_posix(), header[1]),
                                       "common pack: the first table's header row differs from the template's; copy it exactly."))

    rows = read_task_rows(tasks, shape.task_header) if tasks is not None else ()
    # Legacy template references only recognized IDs beginning with a letter.
    # Report consumers and the starter also accept numeric-leading IDs.
    ids = Counter(row.task_id for row in rows if row.well_formed and row.task_id is not None
                  and (strict_tasks or row.task_id[0].isalpha()))
    if strict_tasks:
        errors.extend(_task_contract_errors(rows, (authored / "tasks.md").as_posix(), ids))
    for requirement in manifest.documents:
        name = requirement.path
        text = document(name, False)
        if text is None:
            continue
        prefix = f"template {manifest.name}"
        heading_errors(name, text, requirement.headings, prefix)
        field = requirement.task_reference_field
        if field is not None:
            header, _, _ = _field_rows(text, field)
            if len(header) != 1 or ids[header[0][1]] != 1:
                where = (SourceLocation((authored / name).as_posix(), header[min(1, len(header) - 1)][0])
                         if header else source)
                errors.append(LocatedError(where, f"{prefix}: {name} needs **{field}:** naming one existing task"))
    return errors


def check_pack_shape(workspace: Workspace, records: RecordBatch | Iterable[Record], *,
                     base: str | None = None, package_root: Path = PACKAGE_ROOT,
                     base_packs: Mapping[RecordRef, BasePack] | None = None) -> list[str]:
    """Check starter packs, explicit opt-ins and new packs.

    Compact kinds using Otto's common pack follow the starter task contract
    even in a snapshot. Workspace-owned common packs and legacy declarations
    retain the old selection and shape rules. A snapshot makes no history claim.

    A supplied base_packs is the complete prior inventory from a fixture or
    trusted adapter. In PR context the Git revision must still be available.
    """
    kinds = {kind.name for kind in workspace.record_kinds if kind.pack}
    packs = tuple(record for record in (records.records if isinstance(records, RecordBatch) else records)
                  if record.ref.kind in kinds)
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
        templates = discover_templates(workspace, package_root=package_root)
    except LocatedError as exc:
        return [str(exc)]

    selected = []
    for record in packs:
        try:
            text = _read_source(workspace, record.source.path)
            source = SourceLocation(record.source.path, _h1(text))
            selection = _selection(text, source)
            previous = history.get(record.ref) if history is not None else None
            if not selection.explicit and previous is not None:
                old = _selection(previous.text, SourceLocation(previous.path, _h1(previous.text)))
                if old.explicit and old.name != "standard":
                    _error(source, f"explicit Template field removed from {record.ref}; write **Template:** standard to select standard deliberately")
            strict_tasks = (
                ("kinds", record.ref.kind) in workspace.source_map.locations
                and "pack_templates" not in workspace.paths
            )
            if strict_tasks or selection.explicit or (history is not None and previous is None):
                if selection.name not in templates:
                    _error(selection.location, f"unknown project template {selection.name!r}")
                selected.append((source, templates[selection.name], strict_tasks))
        except LocatedError as exc:
            errors.append(exc)

    if selected:
        try:
            shape = common_shape(workspace, package_root=package_root)
        except LocatedError as exc:
            errors.append(exc)
        else:
            for source, manifest, strict_tasks in selected:
                errors.extend(_pack_errors(workspace, source, manifest, shape,
                                           strict_tasks=strict_tasks))
    errors.sort(key=lambda error: (error.source.path, error.source.line, error.message))
    return [str(error) for error in errors]


def pack_shape(context: Context) -> list[str]:
    """Check runner entry point; register as always so explicit opt-ins run."""
    try:
        workspace = load_workspace(context.root)
        return check_pack_shape(workspace, load_records(workspace), base=context.base)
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
    if header[0] not in {"Task / outcome", "Task", "Unit / outcome", "Unit"} or "Progress" not in header:
        _error(manifest.location,
               f"template {manifest.name}: cannot seed referenced tasks in this common task table")
    seed = []
    for task in missing:
        fields = {"Route": "—", "Depends on": "—", "Scope": "Pending definition",
                  "Focused proof": "Pending definition", "Progress": "[ ]"}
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
                           package_root: Path = PACKAGE_ROOT) -> Mapping[str, bytes]:
    """Resolve and render a new pack from the current selected manifest.

    This is the creation-only resource seam for setup and delivery composition:
    no workspace writes, enrollment, execution or publication. The existing
    pack checker remains the authority for authored instances.
    """
    if not isinstance(title, str) or not title.strip() or title != title.strip() or any(
            ord(char) < 32 or ord(char) == 127 for char in title):
        raise ValueError("project title must be a nonempty single line")
    inventory = discover_templates(workspace, package_root=package_root)
    if not isinstance(template, str) or template not in inventory:
        _error(SourceLocation("otto.toml", 1), f"unknown project template {template!r}")
    manifest = inventory[template]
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
                   title: str | None = None, package_root: Path = PACKAGE_ROOT) -> Path:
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
                                   package_root=package_root)
    target.mkdir()  # exclusive; a racing destination is a refusal
    for path, content in files.items():
        destination = target / path
        destination.parent.mkdir(parents=True, exist_ok=True)
        with destination.open("xb") as stream:
            stream.write(content)
    return target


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
    if type(vision) is not bool:
        raise ValueError("vision selection must be a boolean")
    starter = (Path(__file__).resolve().parent / "starter" if starter_root is None
               else Path(starter_root).resolve())
    files = {path.relative_to(starter).as_posix(): path.read_bytes()
             for path in sorted(starter.rglob("*"))
             if path.is_file() and "__pycache__" not in path.parts and path.suffix != ".pyc"}

    def change(path: str, old: str, new: str) -> None:
        text = files[path].decode("utf-8")
        if text.count(old) != 1:
            raise ValueError(f"starter {path}: expected one selection seam {old!r}")
        files[path] = text.replace(old, new).encode("utf-8")

    if vision:
        resources = Path(package_root).resolve() / "templates" / "vision"
        for source, target in (
            ("subject.md", "vision/templates/subject.md"),
            ("aspiration.md", "vision/templates/aspiration.md"),
            ("pillars.md", "vision/pillars/README.md"),
            ("principles.md", "vision/principles/README.md"),
            ("gap.md", "gaps/templates/gap.md"),
        ):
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
        config, count = re.subn(r"(?ms)^\[kinds\.vision\]\n.*?(?=^\[)", "", config)
        if count != 1:
            raise ValueError("starter otto.toml: expected one vision declaration")
        files["otto.toml"] = config.encode("utf-8")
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
    return MappingProxyType(files)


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
            for level, title, anchor in markdown.markdown_heading_anchors("\n".join(_live_lines(text))):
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
