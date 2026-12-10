"""Three bounded projections over DS-1 records/rows; no query language."""
from pathlib import PurePosixPath
import posixpath
import re

from otto.views import View
from shapes import live_lines


def cell(value):
    return str(value).replace("|", "&#124;")


def link(title, source, target):
    relative = posixpath.relpath(source, str(PurePosixPath(target).parent))
    return f"[{cell(title)}]({relative})"


def replace_block(text, target, region, body):
    """Prototype's public block helper. Otto still owns final marker/write checks."""
    start, end = f"<!-- {region}:start -->", f"<!-- {region}:end -->"
    # Ignore marker examples while keeping original offsets for the write.
    masked = "".join(raw if live else re.sub(r"[^\r\n]", " ", raw)
                     for raw, live in zip(text.splitlines(keepends=True), live_lines(text)))
    starts = list(re.finditer(r"^" + re.escape(start) + r"$", masked, re.M))
    ends = list(re.finditer(r"^" + re.escape(end) + r"$", masked, re.M))
    if len(starts) != 1 or len(ends) != 1 or starts[0].end() >= ends[0].start():
        raise ValueError(f"{target}: expected exactly one ordered {region} marker pair")
    return text[:starts[0].end()] + "\n" + body.rstrip("\n") + "\n" + text[ends[0].start():]


def table(headers, rows, empty):
    if not rows:
        return empty
    return "\n".join(["| " + " | ".join(headers) + " |",
                      "|" + " --- |" * len(headers),
                      *["| " + " | ".join(row) + " |" for row in rows]])


def work(engine, kinds):
    # Explicit kind ordering, then ID; never a set or incidental dict order.
    return [record for kind in kinds
            for record in sorted(engine.records, key=lambda r: r.ref.id)
            if record.ref.kind == kind]


def relation_ids(engine, record, name):
    return [edge.target.id for edge in engine.edges()
            if edge.source == record.ref and edge.kind == name]


def row_label(title, row, column):
    label = column.get("labels", {}).get(row.cells.get(column.get("label_column", "")))
    return f"{title} — {label}" if label else title


def value(engine, record, row, subject, target, column):
    kind = column["type"]
    empty = column.get("empty", "—")
    if kind == "link":
        title = row_label(record.title or record.ref.id, row, column) if row else record.title or record.ref.id
        return link(title, record.source.path, target)
    if kind == "kind":
        return record.ref.kind
    if kind == "field":
        return cell(record.fields.get(column["field"], "") or empty)
    if kind == "row":
        return cell(row.cells.get(column["column"], "") or empty)
    if kind == "relation":
        return cell(", ".join(relation_ids(engine, record, column["relation"])) or empty)
    if kind == "row-count":
        rows = engine.table(record, column["table"]).rows
        return str(sum(r.cells.get(column["column"]) in column["values"] for r in rows))
    if kind == "rows-summary":
        rows = engine.table(record, column["table"]).rows
        rows = [r for r in rows if r.cells.get(column["match_column"]) == subject.ref.id]
        labels = [row_label(" ".join(r.cells.get(key, "") for key in column["parts"]), r, column)
                  for r in rows]
        return cell("; ".join(labels) or empty)
    raise ValueError(f"unknown projection column {kind!r}")


def render(engine, spec, subject, target):
    if spec["type"] not in ("list", "backlinks", "calendar"):
        raise ValueError(f"unknown projection type {spec['type']!r}")
    records = work(engine, spec["kinds"])
    if "categories" in spec:
        records = [r for r in records if engine.lifecycle_category(r) in spec["categories"]]
    if spec["type"] == "backlinks":
        records = [r for r in records if subject.ref.id in relation_ids(engine, r, spec["relation"])]
    entries = []
    if spec["type"] == "calendar":
        for record in records:
            for row in engine.table(record, spec["table"]).rows:
                # Date is validated by shapes; preserve authored date bytes.
                planned = row.cells[spec["date"]]
                key = (planned == spec.get("unset", "TBD"), planned,
                       *(row.cells.get(column, "") for column in spec.get("sort_columns", [])),
                       record.ref.id)
                entries.append((key, record, row))
        entries.sort(key=lambda item: item[0])
    else:
        entries = [((), record, None) for record in records]
    rows = [[value(engine, record, row, subject, target, column)
             for column in spec["columns"]] for _, record, row in entries]
    content = table(spec["header"], rows, spec["empty"])
    if spec.get("preamble") is not None:
        content = spec["preamble"].rstrip("\n") + "\n\n" + content + "\n"
    if spec.get("region"):
        return replace_block(engine.text(target), target, spec["region"], content)
    return content


def declared_views(engine):
    result = []
    names, destinations = set(), set()
    for spec in engine.declaration.get("projections", []):
        subjects = work(engine, [spec["for_kind"]]) if spec.get("for_kind") else [None]
        for subject in subjects:
            name = spec["name"].replace("{id}", subject.ref.id) if subject else spec["name"]
            target = subject.source.path if spec.get("target") == "$record" else spec["target"]
            destination = (target, spec.get("region"))
            if name in names or destination in destinations:
                raise ValueError(f"duplicate projection name or destination {name}: {destination}")
            names.add(name)
            destinations.add(destination)
            result.append(View(name, tuple(spec["sources"]), target,
                               lambda root, s=spec, owner=subject, dest=target: render(engine, s, owner, dest),
                               region=spec.get("region")))
    return tuple(result), []
