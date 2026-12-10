"""DS-1 experiment. Kept on the task branch; not an Otto package API yet.

The engine binds existing Record identities. It does not discover a second
registry, fetch issues, decide task readiness, authorize publication or write
files. The manager runs this module's fixtures on the exact pushed head.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, datetime, timezone
import hashlib
import posixpath
import re
from pathlib import Path, PurePosixPath
from urllib.parse import unquote
from zoneinfo import ZoneInfo

from otto.ids import LocatedError, RecordRef, SourceLocation
from otto.markdown import markdown_heading_anchors, split_table_row
from otto.records import Record, RelationshipRow
from otto.templates import read_task_rows


EMPTY = ("", "—", "-", "none")
SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
HTTP = re.compile(r"https?://\S+|\[[^\]]+\]\(https?://[^)\s]+\)")
LINK = re.compile(r"\[([^\]]+)\]\(([^)\s]+)\)")


@dataclass(frozen=True)
class Occurrence:
    name: str
    raw: str
    source: SourceLocation


@dataclass(frozen=True)
class RowAddress:
    owner: RecordRef
    table: str
    key: str


@dataclass(frozen=True)
class Row:
    owner: RecordRef
    table: str
    key: str | None
    cells: dict[str, str]
    source: SourceLocation
    header_line: int
    well_formed: bool

    @property
    def address(self):
        return None if self.key is None else RowAddress(self.owner, self.table, self.key)


@dataclass(frozen=True)
class Selection:
    rows: tuple[Row, ...]
    headers: tuple[int, ...]
    omitted: tuple[int, ...]
    orphans: tuple[int, ...]


def live_lines(text):
    """Public prototype helper: mask examples without changing line numbers."""
    result, fence, width = [], None, 0
    for line in text.splitlines():
        if fence:
            if re.fullmatch(r" {0,3}" + re.escape(fence) + "{" + str(width) + r",}[ \t]*", line):
                fence, width = None, 0
            result.append("")
        else:
            hit = re.match(r"^ {0,3}(" + chr(96) + r"{3,}|~{3,})", line)
            if hit:
                fence, width = hit[1][0], len(hit[1])
                result.append("")
            else:
                result.append(line)
    return result


def fail(source, message):
    raise LocatedError(source, message)


def occurrences(text, source, declared):
    """Read every authored bold header occurrence, before reducing to a map."""
    result = {}
    lines = live_lines(text)
    for i in range(max(source.line - 1, 0), len(lines)):
        if any(level == 2 for level, _, _ in markdown_heading_anchors(lines[i])):
            break
        hit = re.fullmatch(r"( *)\*\*([^*\n]+):\*\*[ \t]*(.*)", lines[i])
        if not hit:
            continue
        name, raw = hit[2], hit[3].rstrip()
        if name not in declared:
            continue
        here = SourceLocation(source.path, i + 1)
        if len(hit[1]) > 3:
            fail(here, f"declared field {name!r} is indented more than three spaces")
        previous = result.get(name)
        if previous:
            fail(here, f"duplicate **{name}:**; first at {previous.source.path}:{previous.source.line}")
        result[name] = Occurrence(name, raw, here)
    return result


def normalize_shapes(data):
    """Both config forms normalize by kind name; neither invents identity."""
    if data.get("version", 0) != 0:
        raise ValueError("DS-1 sidecar version must be 0")
    if "kinds" in data and "record_kinds" in data:
        raise ValueError("use one kind declaration form, not both")
    result = {name: dict(spec) for name, spec in data.get("kinds", {}).items()}
    if "record_kinds" in data:
        for spec in data["record_kinds"]:
            name = spec["name"]
            if name in result:
                raise ValueError(f"duplicate shape for {name}")
            result[name] = {key: value for key, value in spec.items() if key != "name"}
    field_keys = {"required", "allow", "empty", "one_of", "type", "ref", "syntax",
                  "many", "max", "relation", "role", "grammar", "normalize", "within", "row_ref", "date_only"}
    table_keys = {"document", "scope", "heading", "level", "header", "match", "key",
                  "columns", "layouts", "checks", "emit", "reject_orphans", "only_ids"}
    for kind, spec in result.items():
        extra = set(spec) - {"fields", "tables", "checks", "lifecycle", "only_ids"}
        if extra:
            raise ValueError(f"{kind}: unknown shape options {sorted(extra)}")
        lifecycle = spec.get("lifecycle")
        if lifecycle:
            if set(lifecycle) != {"field", "states"} or set(lifecycle["states"].values()) - {"waiting", "active", "blocked", "done", "cancelled"}:
                raise ValueError(f"{kind}: invalid lifecycle mapping")
        rules = list(spec.get("fields", {}).values())
        for name, table in spec.get("tables", {}).items():
            if set(table) - table_keys:
                raise ValueError(f"{kind}.{name}: unknown table options")
            if table.get("scope", "document") not in ("document", "heading"):
                raise ValueError("table scope must be document or heading")
            if table.get("match", "one") not in ("one", "all"):
                raise ValueError("table match must be one or all")
            rules.extend(table.get("columns", {}).values())
            for layout in table.get("layouts", []):
                if set(layout) - {"field", "values", "header", "columns"}:
                    raise ValueError("unknown layout option")
                rules.extend(layout.get("columns", {}).values())
            emit = table.get("emit")
            if emit and (set(emit) - {"column", "relation", "role", "direction", "when", "state_field", "states"}
                         or emit.get("direction", "reference-to-owner") != "reference-to-owner"):
                raise ValueError("DS-1 table emission supports only reference-to-owner")
        for rule in rules:
            if set(rule) - field_keys:
                raise ValueError(f"{kind}: unknown field rule")
            if rule.get("type") not in (None, "date", "date-range", "url"):
                raise ValueError(f"{kind}: unknown value type {rule['type']!r}")
            if rule.get("syntax", "slug") not in ("slug", "id", "markdown"):
                raise ValueError(f"{kind}: unknown reference syntax")
            if "row_ref" in rule and (set(rule["row_ref"]) - {"kind", "table", "local"}):
                raise ValueError(f"{kind}: unknown row reference option")
    return result


def date_value(value, source, *, allow=()):
    if value in allow:
        return None
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        try:
            return date.fromisoformat(value)
        except ValueError:
            fail(source, f"impossible date {value!r}")
    # A time requires an explicit offset or IANA zone; no host timezone.
    hit = re.fullmatch(r"(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2}(?::\d{2})?)(Z|[+-]\d{2}:\d{2}| [A-Za-z_]+/[A-Za-z_+-]+(?:/[A-Za-z_+-]+)?)", value)
    if not hit:
        fail(source, f"expected ISO date or date/time with explicit zone, got {value!r}")
    try:
        if not hit[3].startswith(" "):
            return datetime.fromisoformat(hit[1] + "T" + hit[2] + hit[3].replace("Z", "+00:00"))
        naive = datetime.fromisoformat(hit[1] + "T" + hit[2])
        zone = ZoneInfo(hit[3].strip())
        first, second = naive.replace(tzinfo=zone, fold=0), naive.replace(tzinfo=zone, fold=1)
        if first.utcoffset() != second.utcoffset():
            fail(source, "ambiguous or nonexistent local time; author an explicit offset")
        if first.astimezone(timezone.utc).astimezone(zone).replace(tzinfo=None) != naive:
            fail(source, "nonexistent local time")
        return first
    except (ValueError, KeyError) as exc:
        if isinstance(exc, LocatedError):
            raise
        fail(source, f"invalid date/time {value!r}: {exc}")


def date_range(value, source, *, allow=()):
    if value in allow:
        return None
    parts = value.split(" to ")
    if len(parts) != 2:
        fail(source, "date range needs exactly 'start to end'")
    start, end = (date_value(part, source) for part in parts)
    if type(start) is not type(end):
        fail(source, "range endpoints must both be dates or both zoned datetimes")
    if start > end:
        fail(source, "date range ends before it starts")
    return start, end


def issue_ref(value, source, repository, known=None):
    """Offline identity, never an assertion that GitHub has this issue."""
    hit = LINK.fullmatch(value)
    if hit:
        url = re.fullmatch(r"https://github\.com/([^/]+/[^/]+)/issues/([1-9]\d*)", hit[2])
        if not url or hit[1] != "#" + url[2]:
            fail(source, "issue label and repository URL must name the same issue")
        repo, number = url[1], url[2]
    else:
        hit = re.fullmatch(r"(?:(\w[\w.-]*/\w[\w.-]*))?#([1-9]\d*)", value)
        if not hit:
            fail(source, f"invalid issue reference {value!r}")
        repo, number = hit[1] or repository, hit[2]
    if not repo:
        fail(source, "unqualified issue reference requires a repository")
    identity = number if repo == repository else f"{repo}#{number}"
    ref = RecordRef("issue", identity)
    if known is not None and str(ref) not in known:
        fail(source, f"issue {ref} is absent from the declared offline inventory")
    return ref


def _scope(lines, spec, path):
    scope = spec.get("scope", "document")
    if scope == "document":
        return 0, len(lines)
    if scope != "heading":
        raise ValueError(f"unknown table scope {scope}")
    level, title = spec.get("level", 2), spec["heading"]
    headings = [(i, n, name) for i, line in enumerate(lines)
                for n, name, _ in markdown_heading_anchors(line)]
    matches = [i for i, n, name in headings if n == level and name == title]
    if len(matches) != 1:
        where = matches[-1] + 1 if matches else 1
        fail(SourceLocation(path, where), f"expected one heading {title!r}; locations {[i + 1 for i in matches]}")
    start = matches[0]
    stop = next((i for i, n, _ in headings if i > start and n <= level), len(lines))
    return start + 1, stop


def _cells(line):
    return split_table_row(line.strip()) if line.strip().startswith("|") else None


def _separator(cells):
    return bool(cells) and all(re.fullmatch(r":?-{3,}:?", cell) for cell in cells)


def select_table(text, owner, name, spec, path):
    """One locator for reads and proposed row writes. No hidden first match."""
    lines = live_lines(text)
    start, stop = _scope(lines, spec, path)
    wanted = list(spec["header"])
    matched, omitted, rows, consumed, header_membership = [], [], [], set(), {}
    i = start
    while i + 1 < stop:
        header, rule = _cells(lines[i]), _cells(lines[i + 1])
        if not header or not _separator(rule) or len(header) != len(rule):
            i += 1
            continue
        hline = i + 1
        header_membership[i] = header == wanted
        (matched if header == wanted else omitted).append(hline)
        consumed.update((i, i + 1))
        i += 2
        while i < stop and _cells(lines[i]) is not None:
            # Adjacent physical tables are separate selections.
            if i + 1 < stop and _separator(_cells(lines[i + 1])):
                break
            cells = _cells(lines[i])
            consumed.add(i)
            if header == wanted and not _separator(cells) and any(cells):
                values = dict(zip(wanted, cells))
                key = None
                key_spec = spec.get("key")
                if key_spec:
                    raw = values.get(key_spec["column"], "")
                    if key_spec.get("leading", False):
                        # Reuse Otto's supported leading-token grammar.
                        single = "| Task / outcome |\n| --- |\n| " + raw + " |"
                        parsed = read_task_rows(single, ("Task / outcome",))
                        key = parsed[0].task_id if parsed else None
                    else:
                        key = raw.strip() or None
                rows.append(Row(owner, name, key, values, SourceLocation(path, i + 1),
                                hline, len(cells) == len(wanted)))
            i += 1
    if not matched:
        fail(SourceLocation(path, omitted[0] if omitted else start + 1), f"no {name} table with exact header {wanted}")
    if spec.get("match", "one") == "one" and len(matched) != 1:
        fail(SourceLocation(path, matched[-1]), f"ambiguous {name} tables at {matched}")
    orphans, selected_context = [], None
    for index in range(start, stop):
        if index in header_membership:
            selected_context = header_membership[index]
        elif markdown_heading_anchors(lines[index]):
            selected_context = None
        elif (_cells(lines[index]) is not None and index not in consumed
              and selected_context is not False):
            # A prose break in an omitted table cannot create an orphan in
            # this logical table. Unattributed rows still require a refusal.
            orphans.append(index + 1)
    return Selection(tuple(rows), tuple(matched), tuple(omitted), tuple(orphans))


def validate_selection(selection, spec):
    errors, keys = [], {}
    for row in selection.rows:
        if not row.well_formed:
            errors.append(f"{row.source.path}:{row.source.line}: malformed row width")
        if spec.get("key"):
            if not row.key:
                errors.append(f"{row.source.path}:{row.source.line}: blank or invalid row key")
            elif row.key in keys:
                first = keys[row.key]
                errors.append(f"{row.source.path}:{row.source.line}: duplicate key {row.key!r}; first at {first.path}:{first.line}")
            else:
                keys[row.key] = row.source
    if spec.get("reject_orphans", True):
        path = selection.rows[0].source.path if selection.rows else spec.get("document", ".")
        errors.extend(f"{path}:{line}: orphan table row" for line in selection.orphans)
    return errors


def select_row(selection, key, spec):
    if not spec.get("key"):
        raise ValueError("an unkeyed table supports reads only")
    errors = validate_selection(selection, spec)
    if errors:
        raise ValueError("; ".join(errors))
    matches = [row for row in selection.rows if row.key == key]
    if len(matches) != 1:
        raise ValueError(f"expected one row {key!r}; locations {[r.source.line for r in matches]}")
    return matches[0]


def updated_row_text(text, owner, name, spec, path, key, updates):
    """Return proposed text only. DT owns locks, custody and conditional writes."""
    selection = select_table(text, owner, name, spec, path)
    row = select_row(selection, key, spec)
    if set(updates) - set(spec["header"]):
        raise ValueError("update names a column outside the selected table")
    if spec["key"]["column"] in updates:
        raise ValueError("key changes require an explicit migration map")
    values = {**row.cells, **updates}
    if any("\n" in v or "\r" in v or "|" in v for v in values.values()):
        raise ValueError("row values must be one line with escaped pipes")
    lines = text.splitlines(keepends=True)
    ending = "\r\n" if lines[row.source.line - 1].endswith("\r\n") else "\n"
    if not lines[row.source.line - 1].endswith(("\r", "\n")):
        ending = ""
    lines[row.source.line - 1] = "| " + " | ".join(values[column] for column in spec["header"]) + " |" + ending
    return "".join(lines)


def needs_validation(path, current_bytes, adoption):
    """Grandfather bytes, never lifecycle. Both evidence modes use SHA-256."""
    previous = adoption.get(path)
    return previous is None or hashlib.sha256(current_bytes).hexdigest() != previous


class Engine:
    def __init__(self, root, records, declaration, local=None):
        self.root = Path(root).resolve()
        self.raw_records = tuple(records)
        self.declaration = declaration
        self.shapes = normalize_shapes(declaration)
        self.local = local or {}
        self.records = tuple(self.bind_record(record) for record in self.raw_records)
        self.by_ref = {r.ref: r for r in self.records}
        if len(self.by_ref) != len(self.records):
            raise ValueError("duplicate existing record identity")

    def text(self, path):
        resolved = (self.root / path).resolve()
        if not resolved.is_relative_to(self.root):
            raise ValueError(f"source outside disposable workspace: {path}")
        return resolved.read_text(encoding="utf-8")

    def call(self, name, *args):
        if not name.startswith("local:") or name[6:] not in self.local:
            raise ValueError(f"unregistered named local function {name!r}")
        return self.local[name[6:]](*args)

    def shape(self, record):
        shape = self.shapes.get(record.ref.kind, {})
        ids = shape.get("only_ids")
        return shape if ids is None or record.ref.id in ids else {}

    def bind_record(self, record):
        fields = self.shape(record).get("fields", {})
        if not fields:
            return record
        found = occurrences(self.text(record.source.path), record.source, fields)
        values, locations = dict(record.fields), dict(record.field_locations)
        for name, occurrence in found.items():
            values[name], locations[name] = occurrence.raw, occurrence.source
        status_name = self.shape(record).get("lifecycle", {}).get("field", "Status")
        return replace(record, fields=values, field_locations=locations,
                       status=values.get(status_name, record.status))

    def location(self, record, field):
        return record.field_locations.get(field, record.source)

    def refs(self, raw, rule, source):
        if raw.strip().lower() in rule.get("empty", EMPTY):
            return []
        grammar = rule.get("grammar")
        if grammar:
            return self.call(grammar, self, raw, source, rule)
        values = [part.strip() for part in raw.split(",")] if rule.get("many") else [raw.strip()]
        result = []
        for value in values:
            target_kind = rule["ref"]
            if target_kind == "issue":
                ref = issue_ref(value, source, self.declaration.get("repository"),
                                self.declaration.get("known_issues"))
            elif rule.get("syntax", "slug") == "markdown":
                match = LINK.fullmatch(value)
                if not match:
                    fail(source, f"expected a Markdown reference to {target_kind}")
                ref = self.canonical_target(match[2], source, target_kind)
            else:
                if rule.get("syntax", "slug") == "slug" and not SLUG.fullmatch(value):
                    fail(source, f"expected lowercase slug, got {value!r}")
                ref = RecordRef(target_kind, value)
                if ref not in self.by_ref:
                    fail(source, f"unknown {ref}")
            if ref in [item[0] for item in result]:
                fail(source, f"duplicate reference {ref}")
            result.append((ref, rule.get("role", "")))
        if rule.get("max") is not None and len(result) > rule["max"]:
            fail(source, f"at most {rule['max']} references are allowed")
        return result

    def canonical_target(self, href, source, kind):
        filename, _, anchor = unquote(href).partition("#")
        canonical = (self.root / PurePosixPath(source.path).parent / filename).resolve()
        if not canonical.is_relative_to(self.root):
            fail(source, "reference leaves workspace")
        candidates = [r for r in self.records if r.ref.kind == kind
                      and (self.root / r.source.path).resolve() == canonical
                      and (not anchor or r.source.anchor == anchor)]
        if len(candidates) != 1:
            fail(source, f"link {href!r} does not name one canonical {kind} source")
        return candidates[0].ref

    def field_refs(self, record, field):
        rule = self.shape(record).get("fields", {}).get(field, {})
        if "ref" not in rule:
            return []
        return self.refs(record.fields.get(field, ""), rule, self.location(record, field))

    def value_errors(self, value, rule, source, record=None):
        errors = []
        try:
            if rule.get("required") and not value.strip():
                fail(source, "required value is missing or empty")
            if value in rule.get("allow", []):
                return []
            if "one_of" in rule and value not in rule["one_of"]:
                fail(source, f"value {value!r} must be one of {rule['one_of']}")
            normalized = self.call(rule["normalize"], value, source) if "normalize" in rule else value
            if rule.get("type") == "date":
                parsed_date = date_value(normalized, source)
                if rule.get("date_only") and isinstance(parsed_date, datetime):
                    fail(source, "expected a calendar date without a time")
            if rule.get("type") == "date-range":
                date_range(normalized, source)
            if rule.get("type") == "url" and not HTTP.fullmatch(normalized):
                fail(source, "expected HTTP(S) URL or Markdown HTTP(S) link")
            if "ref" in rule:
                refs = self.refs(value, rule, source)
                if "within" in rule:
                    permitted = {ref for ref, _ in self.field_refs(record, rule["within"])}
                    if any(ref not in permitted for ref, _ in refs):
                        fail(source, f"reference is not listed in **{rule['within']}:**")
            if "row_ref" in rule and value.strip().lower() not in EMPTY:
                options = rule["row_ref"]
                if options.get("local"):
                    address = RowAddress(record.ref, options["table"], value)
                else:
                    candidates = [(r.ref, value[len(r.ref.id) + 1:])
                                  for r in self.records if r.ref.kind == options["kind"]
                                  and value.startswith(r.ref.id + ":")]
                    if len(candidates) != 1:
                        fail(source, "row reference needs one canonical owner ID followed by ':' and a key")
                    address = RowAddress(candidates[0][0], options["table"], candidates[0][1])
                self.row(address, source)
        except LocatedError as exc:
            errors.append(str(exc))
        return errors

    def lifecycle_category(self, record):
        lifecycle = self.shape(record).get("lifecycle")
        if not lifecycle:
            return None
        return lifecycle["states"].get(record.fields.get(lifecycle["field"], ""))

    def table_spec(self, record, name):
        spec = dict(self.shape(record)["tables"][name])
        if spec.get("only_ids") is not None and record.ref.id not in spec["only_ids"]:
            raise ValueError(f"table {name} is not opted in for {record.ref}")
        if "layouts" in spec:
            matches = [layout for layout in spec.pop("layouts")
                       if record.fields.get(layout["field"], "") in layout["values"]]
            if len(matches) > 1:
                raise ValueError(f"ambiguous table layout for {record.ref}/{name}")
            if matches:
                spec["header"] = matches[0]["header"]
                spec["columns"] = {**spec.get("columns", {}), **matches[0].get("columns", {})}
        return spec

    def table_names(self, record):
        return [name for name, spec in self.shape(record).get("tables", {}).items()
                if spec.get("only_ids") is None or record.ref.id in spec["only_ids"]]

    def table(self, record, name):
        spec = self.table_spec(record, name)
        doc = spec.get("document", ".")
        path = record.source.path if doc == "." else posixpath.normpath(
            posixpath.join(posixpath.dirname(record.source.path), doc))
        return select_table(self.text(path), record.ref, name, spec, path)

    def row(self, address, source=None):
        record = self.by_ref.get(address.owner)
        try:
            if not record:
                raise ValueError(f"unknown row owner {address.owner}")
            if address.table not in self.table_names(record):
                raise ValueError(f"unknown or unselected table {address.table!r} on {address.owner}")
            spec = self.table_spec(record, address.table)
            return select_row(self.table(record, address.table), address.key, spec)
        except ValueError as exc:
            if source:
                fail(source, str(exc))
            raise

    def errors(self):
        errors = []
        for record in self.records:
            shape = self.shape(record)
            for name, rule in shape.get("fields", {}).items():
                if name in record.fields or rule.get("required"):
                    errors.extend(self.value_errors(record.fields.get(name, ""), rule,
                                                     self.location(record, name), record))
            lifecycle = shape.get("lifecycle")
            if lifecycle and self.lifecycle_category(record) is None:
                errors.append(f"{record.source.path}:{self.location(record, lifecycle['field']).line}: unknown lifecycle state")
            for name in shape.get("checks", []):
                errors.extend(self.call(name, self, record))
            for name in self.table_names(record):
                try:
                    spec = self.table_spec(record, name)
                    selection = self.table(record, name)
                    errors.extend(validate_selection(selection, spec))
                    for row in selection.rows:
                        for column, rule in spec.get("columns", {}).items():
                            errors.extend(self.value_errors(row.cells.get(column, ""), rule, row.source, record))
                        for hook in spec.get("checks", []):
                            errors.extend(self.call(hook, self, record, row))
                except (LocatedError, ValueError) as exc:
                    errors.append(str(exc))
        return errors

    def edges(self):
        result = []
        for record in self.records:
            for name, rule in self.shape(record).get("fields", {}).items():
                if "relation" not in rule:
                    continue
                source = self.location(record, name)
                for target, role in self.field_refs(record, name):
                    result.append(RelationshipRow(record.ref, rule["relation"], target, role,
                                                  source.path, source.line))
            for name in self.table_names(record):
                spec = self.table_spec(record, name)
                emit = spec.get("emit")
                if not emit:
                    continue
                if "states" in emit and record.fields.get(emit["state_field"]) not in emit["states"]:
                    continue
                gate = emit.get("when")
                if gate and not self.call(gate, self, record, name):
                    continue
                for row in self.table(record, name).rows:
                    ref = issue_ref(row.cells[emit["column"]], row.source, self.declaration["repository"])
                    result.append(RelationshipRow(ref, emit["relation"], record.ref, emit["role"],
                                                  row.source.path, row.source.line))
        return tuple(result)

    def external_records(self):
        records, seen = [], set(self.by_ref)
        for edge in self.edges():
            for ref in (edge.source, edge.target):
                if ref.kind == "issue" and ref not in seen:
                    records.append(Record(ref, SourceLocation(edge.source_path, edge.source_line)))
                    seen.add(ref)
        return tuple(records)
