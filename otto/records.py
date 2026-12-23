"""Generic Markdown readers and the trusted workspace record-loader boundary."""
from __future__ import annotations

from dataclasses import dataclass, field
import posixpath
import re
from types import MappingProxyType
from typing import Mapping, TYPE_CHECKING

if TYPE_CHECKING:
    from .checks import DeclaredTable
    from .tables import LocatedRow
from urllib.parse import urlparse

from . import markdown
from .config import DeclarationSourceMap, RecordKind, Workspace, _inside
from .core.documents import REPO as _REPO
from .ids import IdResolver, LocatedError, RecordRef, SourceLocation, identity_from_path, validate_identity
from .lifecycle import DeclaredDate, parse_declared_date, parse_declared_date_range


@dataclass(frozen=True)
class Record:
    ref: RecordRef
    source: SourceLocation
    title: str | None = None
    status: str | None = None
    fields: Mapping[str, str] = field(default_factory=dict)
    field_locations: Mapping[str, SourceLocation] = field(default_factory=dict)
    empty_occurrences: frozenset[str] = field(default_factory=frozenset)

    def __post_init__(self):
        object.__setattr__(self, "fields", MappingProxyType(dict(self.fields)))
        object.__setattr__(self, "field_locations", MappingProxyType(dict(self.field_locations)))
        object.__setattr__(self, "empty_occurrences", frozenset(self.empty_occurrences))

    @property
    def status_location(self) -> SourceLocation | None:
        if self.status is None:
            return None
        return self.field_locations.get("status", self.field_locations.get("Status", self.source))

    @property
    def template_location(self) -> SourceLocation | None:
        return self.field_locations.get("Template")


@dataclass(frozen=True)
class RelationshipRow:
    """An authored row, before OT's configured graph semantics are applied."""

    source: RecordRef
    kind: str
    target: RecordRef
    role: str
    source_path: str
    source_line: int
    # Only the validated declared-row emission seam sets this marker.
    # An authored header/relationship edge keeps its ordinary pair identity.
    declared_membership: bool = field(default=False, kw_only=True)


@dataclass(frozen=True)
class RecordBatch:
    records: tuple[Record, ...] = ()
    relationships: tuple[RelationshipRow, ...] = ()
    # Declared surface exposed on the one bound batch (DS-2): per-record
    # lifecycle categories and validated dates, and the canonical external
    # issue refs actually emitted toward. All empty for undeclared kinds.
    categories: Mapping[RecordRef, Mapping[str, str]] = field(default_factory=dict)
    dates: Mapping[RecordRef, Mapping[str, DeclaredDate]] = field(default_factory=dict)
    external_refs: tuple[RecordRef, ...] = ()
    # None denotes the old, undeclared record path. An opted-in empty set is
    # distinct: no located table row is eligible for a projection.
    accepted_rows: tuple[tuple[DeclaredTable, LocatedRow], ...] | None = None

    def __post_init__(self):
        object.__setattr__(self, "categories", MappingProxyType({
            ref: MappingProxyType(dict(values)) for ref, values in self.categories.items()}))
        object.__setattr__(self, "dates", MappingProxyType({
            ref: MappingProxyType(dict(values)) for ref, values in self.dates.items()}))
        object.__setattr__(self, "external_refs", tuple(self.external_refs))
        if self.accepted_rows is not None:
            object.__setattr__(self, "accepted_rows", tuple(self.accepted_rows))

    def resolver(self) -> IdResolver:
        return IdResolver((record.ref, record.source) for record in self.records)

    def category(self, ref: RecordRef, field_name: str) -> str | None:
        return self.categories.get(ref, {}).get(field_name)

    def declared_date(self, ref: RecordRef, field_name: str) -> DeclaredDate | None:
        return self.dates.get(ref, {}).get(field_name)


def live_lines(text: str) -> list[str]:
    """Mask fenced examples, retaining exactly one slot per original line."""
    result = []
    fence = None
    width = 0
    for line in text.splitlines():
        if fence is not None:
            if re.fullmatch(r" {0,3}" + re.escape(fence) + "{" + str(width) + r",}[ \t]*", line):
                fence, width = None, 0
            result.append("")
            continue
        opening = re.match(r"^ {0,3}(" + re.escape(chr(96)) + r"{3,}|~{3,})", line)
        if opening:
            marker = opening[1]
            fence, width = marker[0], len(marker)
            result.append("")
        else:
            result.append(line)
    return result


#: Deprecated alias retained for pre-publish workspaces whose adapters still
#: reach the private name. Otto's own modules use ``live_lines``; a consumer
#: migrates on its own adoption. Remove once no workspace reaches it.
_live_lines = live_lines


def _frontmatter_error_line(text: str, message: str) -> int:
    """Locate the precise field responsible for the existing helper's refusal."""
    if message.startswith(("missing frontmatter", "unclosed frontmatter")):
        return 1
    seen = set()
    for index, line in enumerate(text.splitlines()[1:], 2):
        if line.strip() == "---":
            break
        match = re.fullmatch(r"([a-z][a-z0-9_-]*):[ ]+([^\r\n]+)", line)
        if not match or not match[2].strip() or match[1] in seen:
            return index
        seen.add(match[1])
    return 1


def _frontmatter(text: str, path: str) -> tuple[dict[str, str], dict[str, SourceLocation], int]:
    try:
        fields, _ = markdown.frontmatter(text)
    except ValueError as exc:
        message = str(exc)
        line = _frontmatter_error_line(text, message)
        if message == "duplicate frontmatter field 'status'":
            message = "duplicate status field"
        raise LocatedError(SourceLocation(path, line), message) from exc
    # The frontmatter reader permits only one-line values and one closing
    # delimiter. Count through that delimiter, including any blank body lines.
    offset = next(i + 1 for i, line in enumerate(text.splitlines()[1:], 1)
                  if line.strip() == "---")
    locations = {key: SourceLocation(path, index)
                 for index, key in enumerate(fields, 2)}
    return fields, locations, offset


def _title(live: list[str], offset: int, path: str) -> tuple[str, int]:
    index = next((i for i in range(offset, len(live)) if live[i].strip()), None)
    if index is None:
        raise LocatedError(SourceLocation(path, offset + 1 if offset < len(live) else max(1, len(live))),
                           "record document must start with a nonempty # title")
    headings = markdown.markdown_heading_anchors(live[index])
    title = headings[0][1] if headings and headings[0][0] == 1 else None
    if not title or not re.search(r"[^\s#]", title):
        raise LocatedError(SourceLocation(path, index + 1),
                           "record document must start with a nonempty # title")
    return title, index


def _header_fields(live: list[str], title_index: int, path: str,
                   fields: dict[str, str], locations: dict[str, SourceLocation]):
    """Expose bold header fields without treating body examples as metadata."""
    status_seen = "status" in fields
    for index in range(title_index + 1, len(live)):
        line = live[index]
        if any(level == 2 for level, _, _ in markdown.markdown_heading_anchors(line)):
            break
        key, separator, value = next(iter(markdown.key_value_lines(line, style="bold")), ("", "", ""))
        if not separator:
            continue
        if key == "Status":
            if status_seen:
                raise LocatedError(SourceLocation(path, index + 1), "duplicate status field")
            status_seen = True
        # Only status duplicates belong to the record reader. The template
        # loader checks the original source (including duplicate selectors).
        if key not in fields:
            fields[key] = value
            locations[key] = SourceLocation(path, index + 1)


def _relationship_rows(text: str, live: list[str], path: str, ref: RecordRef,
                       title_index: int) -> tuple[RelationshipRow, ...]:
    headings = [(i, title) for i in range(title_index + 1, len(live))
                for level, title, _ in markdown.markdown_heading_anchors(live[i]) if level == 2]
    sections = [index for index, name in headings if name == "Relationships"]

    def fail(index, suffix):
        raise LocatedError(SourceLocation(path, index + 1), f"invalid Relationships table: {suffix}")

    if not sections:
        return ()
    if len(sections) != 1:
        fail(sections[1], "duplicate Relationships section")
    start = sections[0]
    stop = next((index for index, _ in headings if index > start), len(live))
    # Deliberately use original content: a live Relationships section may
    # contain only its table, not prose or a nested fenced example.
    lines = [(i, line.strip()) for i, line in enumerate(text.splitlines())
             if start < i < stop and line.strip()]
    if not lines:
        fail(start, "expected Relation | Target | Role header")
    header = ["Relation", "Target", "Role"]

    def cells(index, line):
        if not (line.startswith("|") and line.endswith("|")):
            fail(index, "non-table content")
        raw = [cell.strip() for cell in line[1:-1].split("|")]
        if len(raw) != 3:
            fail(index, "expected exactly three cells")
        if not all(raw):
            fail(index, "blank cell")
        return markdown.split_table_row(line)

    if cells(*lines[0]) != header:
        fail(lines[0][0], "expected Relation | Target | Role header")
    if len(lines) < 2:
        fail(lines[0][0], "invalid separator row")
    separator_index, separator = lines[1]
    if (not separator.startswith("|") or not separator.endswith("|")
            or len(separator[1:-1].split("|")) != 3
            or any(not re.fullmatch(r":?-{3,}:?", value.strip())
                   for value in separator[1:-1].split("|"))):
        fail(separator_index, "invalid separator row")
    result = []
    for index, line in lines[2:]:
        values = cells(index, line)
        if values == header:
            fail(index, "expected Relation | Target | Role header")
        if all(re.fullmatch(r":?-{3,}:?", value) for value in values):
            fail(index, "invalid separator row")
        relation, target, role = values
        try:
            target_ref = RecordRef.parse(target)
        except ValueError:
            fail(index, "invalid typed target reference")
        result.append(RelationshipRow(ref, relation, target_ref, role, path, index + 1))
    return tuple(result)


def _read_source(workspace: Workspace, path: str) -> str:
    # Discovery checked containment; recheck before opening, since the working
    # tree can change between workspace discovery and record loading.
    root = workspace.root
    source_map = DeclarationSourceMap(path, MappingProxyType({(): 1}))
    relative = root / path
    _inside(root, relative, source=source_map, key=(), label=path)
    try:
        return markdown.read_text(root, relative)
    except (OSError, UnicodeError) as exc:
        raise LocatedError(SourceLocation(path, 1),
                           f"cannot read {path}: {getattr(exc, 'strerror', None) or exc}") from exc


def read_record(workspace: Workspace, kind: RecordKind, path: str) -> RecordBatch:
    """Read one discovered generic record, with line-addressed fields and rows."""
    if kind.reader == "adapter" or path not in workspace.sources.get(kind.name, ()):
        raise ValueError("read_record requires a discovered generic source")
    text = _read_source(workspace, path)
    live = live_lines(text)
    fields: dict[str, str] = {}
    locations: dict[str, SourceLocation] = {}
    offset = 0
    if kind.reader == "frontmatter":
        fields, locations, offset = _frontmatter(text, path)
        live[:offset] = [""] * offset
    title, title_index = _title(live, offset, path)
    identity = identity_from_path(kind.name, workspace.ids[kind.name], path, line=title_index + 1)
    ref = RecordRef(kind.name, identity)
    _header_fields(live, title_index, path, fields, locations)
    status = fields.get("status" if kind.reader == "frontmatter" else "Status") or None
    record = Record(ref, SourceLocation(path, title_index + 1), title, status, fields, locations)
    rows = _relationship_rows(text, live, path, ref, title_index)
    return RecordBatch((record,), rows)


def _adapter_records(workspace: Workspace) -> RecordBatch:
    registration = workspace.config.adapters
    if not registration or not registration.records:
        return RecordBatch()
    name = registration.records
    key = ("adapters", "records")
    source_map = workspace.source_map

    def invalid_batch():
        raise source_map.error(key, f"adapter export {name!r} returned an invalid RecordBatch")

    def invalid_location(ref):
        raise source_map.error(key, f"adapter export {name!r} returned invalid source location for {ref}")

    try:
        loader = workspace.export(name, declaration=key)
        result = loader(workspace)
    except LocatedError:
        raise
    except ValueError as exc:
        # RecordRef enforces its lexical identity at construction. An adapter
        # may fail there before it can return its canonical source location.
        if re.match(r"^invalid .+ identity: ", str(exc)):
            raise source_map.error(key, str(exc)) from exc
        raise source_map.error(key, f"cannot load adapter {registration.module}: {exc}") from exc
    except Exception as exc:
        raise source_map.error(key, f"cannot load adapter {registration.module}: {exc}") from exc

    if (not isinstance(result, RecordBatch) or not isinstance(result.records, tuple)
            or not isinstance(result.relationships, tuple)):
        invalid_batch()

    adapter_kinds = {kind.name for kind in workspace.record_kinds if kind.reader == "adapter"}
    all_paths = {path for paths in workspace.sources.values() for path in paths}
    line_counts = {}

    def valid_location(location, allowed):
        if (not isinstance(location, SourceLocation) or not isinstance(location.path, str)
                or location.path not in allowed or type(location.line) is not int
                or location.line < 1
                or (location.anchor is not None and
                    (not isinstance(location.anchor, str) or not location.anchor.strip()))):
            return False
        if location.path not in line_counts:
            line_counts[location.path] = len(_read_source(workspace, location.path).splitlines())
        return location.line <= line_counts[location.path]

    for record in result.records:
        if (not isinstance(record, Record) or not isinstance(record.ref, RecordRef)
                or not isinstance(record.ref.kind, str) or record.ref.kind not in adapter_kinds
                or (record.title is not None and not isinstance(record.title, str))
                or (record.status is not None and not isinstance(record.status, str))
                or any(not isinstance(k, str) or not isinstance(v, str)
                       for k, v in record.fields.items())):
            invalid_batch()
        paths = workspace.sources[record.ref.kind]
        if not valid_location(record.source, paths):
            invalid_location(record.ref)
        for key_name in record.fields:
            if key_name not in record.field_locations:
                invalid_location(record.ref)
        for location in record.field_locations.values():
            if not valid_location(location, paths):
                invalid_location(record.ref)
        validate_identity(record.ref.kind, workspace.ids[record.ref.kind], record.ref.id, record.source)
    for row in result.relationships:
        if (not isinstance(row, RelationshipRow) or not isinstance(row.source, RecordRef)
                or not isinstance(row.target, RecordRef) or not isinstance(row.kind, str)
                or not isinstance(row.source.kind, str) or not isinstance(row.target.kind, str)
                or not isinstance(row.role, str)):
            invalid_batch()
        if not valid_location(SourceLocation(row.source_path, row.source_line), all_paths):
            invalid_location(row.source)
        # The raw adapter boundary never grants the exceptional declared
        # occurrence identity. Only validated table emission may set it,
        # after this batch has been bound, whether or not tables are enabled.
        if row.declared_membership is not False:
            raise source_map.error(
                key, f"adapter export {name!r} returned reserved declared_membership "
                f"marker at {row.source_path}:{row.source_line}; "
                "only validated declared-table emission may set it")
    return result


# --- Declared field binding (DS-2) ---------------------------------------------
# One identity load produces one bound batch. For every name a kind opts in
# by declaration, the located authored occurrences in the record's header
# region alone decide: the adapter's (or raw reader's) pre-existing value and
# location for that name are never a fallback. Unbound fields survive
# unchanged with their provenance. The header region ends where the existing
# header reader ends it: the first level-2 heading after the record's
# title/owner line, or the next located record in the same document.

_EMPTY_SPELLINGS = frozenset({"", "—", "–"})
_REF_EMPTY_SPELLINGS = _EMPTY_SPELLINGS | {"-", "none"}
_QUALIFIED_ISSUE = re.compile(rf"^({_REPO})#(\d+)$")
_UNQUALIFIED_ISSUE = re.compile(r"^#(\d+)$")
_ISSUE_URL = re.compile(r"^https?://github\.com/([^/]+)/([^/]+)/issues/(\d+)/?$")
_LINK = re.compile(r"\[([^\]]*)\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
_ROLE_SUFFIX = re.compile(r"^(.*?)\s*\(([^()]*)\)$")
_ROLE_ONLY = re.compile(r"^\(([^()]*)\)$")


@dataclass(frozen=True)
class _Occurrence:
    value: str
    location: SourceLocation


def canonical_issue_id(text: str, repository: str | None = None) -> str:
    """Return the canonical `owner/repo#number` id for one issue spelling.

    Accepts `#123`, `123`, `owner/repo#123`, `issue:`-prefixed forms and
    GitHub issue URLs. Unqualified spellings take the configured default
    repository. Raises ValueError on any other shape. No live fetch occurs.
    """
    value = text.strip()
    if value.startswith("issue:"):
        value = value[len("issue:"):]
    url = _ISSUE_URL.match(value)
    if url:
        return f"{url.group(1)}/{url.group(2)}#{int(url.group(3))}"
    qualified = _QUALIFIED_ISSUE.match(value)
    if qualified:
        return f"{qualified.group(1)}#{int(qualified.group(2))}"
    unqualified = _UNQUALIFIED_ISSUE.match(value) or re.fullmatch(r"(\d+)", value)
    if unqualified:
        if repository is None:
            raise ValueError(
                f"unqualified issue reference {text!r} requires a configured default repository")
        return f"{repository}#{int(unqualified.group(1))}"
    raise ValueError(f"invalid issue reference {text!r}")


def parse_issue_reference(text: str, repository: str | None = None) -> RecordRef:
    """Canonical external issue identity for one authored spelling."""
    return RecordRef("issue", canonical_issue_id(text, repository))


def _edit_distance(left: str, right: str) -> int:
    if left == right:
        return 0
    previous = list(range(len(right) + 1))
    for i, a in enumerate(left, 1):
        current = [i]
        for j, b in enumerate(right, 1):
            current.append(min(previous[j] + 1, current[j - 1] + 1,
                               previous[j - 1] + (a != b)))
        previous = current
    return previous[-1]


def _misspelling(label: str, names) -> str | None:
    normalized = re.sub(r"[^a-z0-9]", "", label.casefold())
    for name in names:
        if re.sub(r"[^a-z0-9]", "", name.casefold()) == normalized:
            return name
    for name in names:
        limit = 2 if len(name) >= 5 else 1
        if _edit_distance(label.casefold(), name.casefold()) <= limit:
            return name
    return None


def _scan_declared(workspace: Workspace, kind: RecordKind, record: Record,
                   boundaries: Mapping[str, tuple[int, ...]]) -> dict[str, _Occurrence]:
    """Locate authored occurrences of declared names in one header region."""
    names = tuple(binding.name for binding in kind.fields)
    text = _read_source(workspace, record.source.path)
    path = record.source.path
    occurrences: dict[str, _Occurrence] = {}

    def refuse(line, message):
        raise LocatedError(SourceLocation(path, line), message)

    def note(label, value, index, indent):
        if label in names:
            if indent >= 4:
                refuse(index + 1, f"declared field {label!r} is over-indented")
            if label in occurrences:
                first = occurrences[label].location.line
                refuse(index + 1,
                       f"duplicate declared field {label!r} (first occurrence at {path}:{first})")
            occurrences[label] = _Occurrence(value, SourceLocation(path, index + 1))
            return
        declared = _misspelling(label, names)
        if declared is not None:
            refuse(index + 1,
                   f"misspelt declared field {label!r}; declared name is {declared!r}")

    if kind.reader == "frontmatter":
        lines = text.splitlines()
        if lines and lines[0].strip() == "---":
            for index, line in enumerate(lines[1:], 1):
                if line.strip() == "---":
                    break
                match = re.fullmatch(r"([a-z][a-z0-9_-]*):[ ]*(.*)", line)
                if match:
                    note(match.group(1), match.group(2).strip(), index, 0)
        return occurrences

    live = live_lines(text)
    start = record.source.line - 1
    later = [line for line in boundaries.get(path, ()) if line > record.source.line]
    stop = min(later) - 1 if later else len(live)
    for index in range(start, len(live)):
        if index >= stop:
            break
        line = live[index]
        if index > start and any(level == 2 for level, _, _ in
                                  markdown.markdown_heading_anchors(line)):
            break
        indent = len(line) - len(line.lstrip(" \t"))
        stripped = line.strip()
        exact = re.fullmatch(r"\*\*(.+?):\*\*(?:[ \t]+(.*))?", stripped)
        if exact:
            note(exact.group(1).strip(), (exact.group(2) or "").strip(), index,
                 indent + (4 if "\t" in line[:indent] else 0))
            continue
        malformed = re.fullmatch(r"\*\*([^*]+)\*\*(.*)", stripped)
        if malformed:
            label = malformed.group(1).strip()
            if label in names:
                refuse(index + 1,
                       f"malformed declared field {label!r}; write **{label}:** value")
            note(label, malformed.group(2).strip(), index, indent)
    return occurrences


def _is_empty(value: str, binding) -> bool:
    text = value.strip()
    if binding.type == "ref" and binding.many:
        return text.casefold() in _REF_EMPTY_SPELLINGS
    if binding.type == "ref":
        return text.casefold() in _REF_EMPTY_SPELLINGS
    return text in _EMPTY_SPELLINGS


def _split_plain(chunk: str):
    pieces = []
    for part in re.split(r"[,;]", chunk):
        pieces.extend(part.split())
    return pieces


def _value_tokens(value: str):
    """Tokens as (text, link target or None, authored role or None)."""
    tokens = []
    position = 0
    for match in _LINK.finditer(value):
        for piece in _split_plain(value[position:match.start()]):
            tokens.append(_token(piece, None))
        tokens.append((match.group(1).strip(), match.group(2), None))
        position = match.end()
    for piece in _split_plain(value[position:]):
        tokens.append(_token(piece, None))
    merged = []
    for text, target, role in tokens:
        only = _ROLE_ONLY.match(text) if target is None else None
        if only and merged:
            previous = merged[-1]
            merged[-1] = (previous[0], previous[1], only.group(1).strip())
        else:
            merged.append((text, target, role))
    return [(text, target, role) for text, target, role in merged if text]


def _token(piece: str, target):
    suffix = _ROLE_SUFFIX.match(piece)
    if suffix and suffix.group(1):
        return (suffix.group(1), target, suffix.group(2).strip())
    return (piece, target, None)


def _resolve_path_token(record, target, anchor, binding, by_path, location):
    path_part, _, fragment = target.partition("#")
    wanted_anchor = anchor or (fragment or None)
    joined = posixpath.normpath(
        posixpath.join(posixpath.dirname(record.source.path), path_part))
    candidates = list(by_path.get(joined, ()))
    if wanted_anchor:
        anchored = [ref for ref in candidates
                    if by_path.sources[ref].anchor == wanted_anchor]
        if anchored:
            candidates = anchored
    typed = [ref for ref in candidates if ref.kind == binding.ref]
    pool = typed or candidates
    if len(pool) == 1 and pool[0].kind == binding.ref:
        return pool[0]
    if not candidates:
        raise LocatedError(location,
                           f"field {binding.name!r} names unknown {binding.ref} at {target!r}")
    raise LocatedError(location,
                       f"field {binding.name!r} reference {target!r} is ambiguous or names the wrong kind")


class _PathIndex(dict):
    """path -> refs, plus each ref's canonical source, for link resolution."""

    def __init__(self, records):
        super().__init__()
        self.sources = {}
        for record in records:
            self.setdefault(record.source.path, []).append(record.ref)
            self.sources[record.ref] = record.source


def _issue_token(label, target, binding, workspace, location):
    repository = workspace.config.issue_repository
    if target is not None:
        url = _ISSUE_URL.match(target)
        if not url:
            raise LocatedError(location,
                               f"field {binding.name!r} issue link {target!r} is not a GitHub issue URL")
        canonical = f"{url.group(1)}/{url.group(2)}#{int(url.group(3))}"
        label_text = label.strip()
        if _QUALIFIED_ISSUE.match(label_text) or _UNQUALIFIED_ISSUE.match(label_text) \
                or re.fullmatch(r"\d+", label_text):
            try:
                labelled = canonical_issue_id(label_text, repository)
            except ValueError:
                labelled = None
            if labelled != canonical:
                raise LocatedError(location,
                                   f"issue label {label!r} disagrees with its URL {target!r}")
    else:
        try:
            canonical = canonical_issue_id(label, repository)
        except ValueError as exc:
            raise LocatedError(location, f"field {binding.name!r}: {exc}") from exc
    inventory = workspace.config.issue_inventory
    if inventory is not None and canonical not in inventory:
        raise LocatedError(location,
                           f"unknown issue issue:{canonical} outside the closed inventory")
    return RecordRef("issue", canonical)


def _bind_ref(record, binding, value, location, workspace, refs, by_path, rows, external):
    tokens = _value_tokens(value)
    if not binding.many and len(tokens) != 1:
        raise LocatedError(location,
                           f"field {binding.name!r} takes exactly one value, found {len(tokens)}")
    seen = set()
    for text, target, authored_role in tokens:
        if binding.ref == "issue":
            resolved = _issue_token(text, target, binding, workspace, location)
        elif target is not None:
            resolved = _resolve_path_token(record, target, None, binding, by_path, location)
        else:
            typed = re.fullmatch(r"([a-z0-9]+(?:-[a-z0-9]+)*):(.+)", text)
            if typed and typed.group(1) == binding.ref:
                resolved = RecordRef(binding.ref, typed.group(2))
            elif typed:
                raise LocatedError(location,
                                   f"field {binding.name!r} names kind {typed.group(1)!r}, expected {binding.ref!r}")
            elif text.endswith(".md"):
                resolved = _resolve_path_token(record, text, None, binding, by_path, location)
            else:
                resolved = RecordRef(binding.ref, text)
            if resolved not in refs:
                raise LocatedError(location,
                                   f"field {binding.name!r} names unknown {resolved}")
        if binding.relation is None:
            continue  # validation-only: checked above, emits nothing
        role = binding.role or authored_role
        if authored_role and binding.role and authored_role != binding.role:
            raise LocatedError(location,
                               f"field {binding.name!r} role {authored_role!r} disagrees with declared role {binding.role!r}")
        if role is None:
            raise LocatedError(location,
                               f"field {binding.name!r} relation {binding.relation!r} requires a role")
        identity = (resolved, role)
        if identity in seen:
            continue
        seen.add(identity)
        rows.append(RelationshipRow(record.ref, binding.relation, resolved, role,
                                    record.source.path, location.line))
        if resolved.kind == "issue":
            external.add(resolved)


def _bind_batch(workspace: Workspace, records, rows, boundaries) -> RecordBatch:
    kinds = {kind.name: kind for kind in workspace.record_kinds}
    if not any(kind.fields for kind in kinds.values()):
        return RecordBatch(records, rows)
    refs = {record.ref for record in records}
    by_path = _PathIndex(records)
    bound_rows = list(rows)
    categories: dict[RecordRef, dict[str, str]] = {}
    dates: dict[RecordRef, dict[str, DeclaredDate]] = {}
    external: set[RecordRef] = set()
    bound_records = []
    for record in records:
        kind = kinds[record.ref.kind]
        if not kind.fields:
            bound_records.append(record)
            continue
        occurrences = _scan_declared(workspace, kind, record, boundaries)
        fields = dict(record.fields)
        locations = dict(record.field_locations)
        empty = set(record.empty_occurrences)
        record_categories = {}
        record_dates = {}
        for binding in kind.fields:
            fields.pop(binding.name, None)
            locations.pop(binding.name, None)
            empty.discard(binding.name)
            occurrence = occurrences.get(binding.name)
            if occurrence is None:
                if binding.required:
                    raise LocatedError(record.source,
                                       f"missing required declared field {binding.name!r}")
                continue
            location, value = occurrence.location, occurrence.value
            if _is_empty(value, binding):
                if not binding.allow_empty:
                    raise LocatedError(location, f"declared field {binding.name!r} is empty")
                fields[binding.name] = value
                locations[binding.name] = location
                empty.add(binding.name)
                continue
            if binding.type == "one_of":
                candidate = value.split(";", 1)[0].strip()
                if candidate not in binding.one_of:
                    raise LocatedError(location,
                                       f"field {binding.name!r} value {candidate!r} is not one of "
                                       f"{', '.join(binding.one_of)}")
            elif binding.type == "url":
                parsed = urlparse(value)
                if parsed.scheme not in ("http", "https") or not parsed.netloc:
                    raise LocatedError(location,
                                       f"field {binding.name!r} value {value!r} is not an http(s) URL")
            elif binding.type == "lifecycle":
                category = binding.categories.get(value)
                if category is None:
                    raise LocatedError(location,
                                       f"field {binding.name!r} value {value!r} is not a declared state word")
                record_categories[binding.name] = category
            elif binding.type == "date":
                try:
                    record_dates[binding.name] = parse_declared_date(
                        value, roles=(binding.date_role,), unset=kind.unset)
                except ValueError as exc:
                    raise LocatedError(location, str(exc)) from exc
            elif binding.type == "date-range":
                try:
                    record_dates[binding.name] = parse_declared_date_range(value, unset=kind.unset)
                except ValueError as exc:
                    raise LocatedError(location, str(exc)) from exc
            elif binding.type == "ref":
                _bind_ref(record, binding, value, location, workspace, refs, by_path,
                          bound_rows, external)
            fields[binding.name] = value
            locations[binding.name] = location
        status = record.status
        status_name = "status" if kind.reader == "frontmatter" else "Status"
        if status_name in {binding.name for binding in kind.fields}:
            status = fields.get(status_name) or None
        bound_records.append(Record(record.ref, record.source, record.title, status,
                                    fields, locations, frozenset(empty)))
        if record_categories:
            categories[record.ref] = record_categories
        if record_dates:
            dates[record.ref] = record_dates
    return RecordBatch(tuple(bound_records), tuple(bound_rows), categories, dates,
                       tuple(sorted(external)))


def load_records(workspace: Workspace) -> RecordBatch:
    """Read the workspace's bound batch, including opt-in validated rows.

    The opt-in provider belongs to this loaded workspace and shares its one
    canonical identity load with checks, graph consumers and view renderers.
    Without declarations this retains the historical uncached reader.
    """
    provider = getattr(workspace, "_declared_provider", None)
    if provider is not None:
        return provider.served()
    return _load_bound_records(workspace)


def _load_bound_records(workspace: Workspace) -> RecordBatch:
    """Combine generic sources and one adapter batch, without graph semantics.

    Identity is loaded once; declared field bindings then produce the one
    bound batch graph, checks and views consume. Binding never reads the
    adapter's raw field map for an opted-in name.
    """
    records = []
    relationships = []
    for kind in workspace.record_kinds:
        if kind.reader == "adapter":
            continue
        for path in workspace.sources[kind.name]:
            batch = read_record(workspace, kind, path)
            records.extend(batch.records)
            relationships.extend(batch.relationships)
    adapter = _adapter_records(workspace)
    records.extend(adapter.records)
    relationships.extend(adapter.relationships)
    boundaries: dict[str, list[int]] = {}
    for record in records:
        boundaries.setdefault(record.source.path, []).append(record.source.line)
    result = _bind_batch(workspace, tuple(records), tuple(relationships),
                         {path: tuple(sorted(lines)) for path, lines in boundaries.items()})
    # Identity uniqueness is required by the bidirectional resolver. Do not
    # check graph endpoints, roles, degrees or duplicate edges in this layer.
    result.resolver()
    return result
