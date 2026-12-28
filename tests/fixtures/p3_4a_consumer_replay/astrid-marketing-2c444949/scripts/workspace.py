"""Astrid Marketing workspace code for Otto v0.3.0.

Otto loads this module through `[adapters]` in otto.toml. It does three things:

1. `load_header_links` turns the upward header lines a record writes about
   itself (`**Series:**`, `**Channels:**`, `**Campaign:**` on a piece,
   `**Campaign:**` on a project, `**Default channels:**` on a series) into
   typed edges. Otto then checks that every named target exists and that the
   cardinalities in otto.toml and pipelines/ hold.
2. `register_checks` adds the local checks: the Posts table in each piece,
   the required header fields of series, channels and campaigns, and one
   record per project folder.
3. `register_views` adds the generated lists: pieces in the README, on each
   series, channel and campaign page, and the posts calendar.

Reading is read-only. Nothing here posts, contacts anyone or fetches anything.
"""
from __future__ import annotations

import os
import re
from pathlib import PurePosixPath

from otto.checks import Check
from otto.ids import LocatedError, RecordRef, SourceLocation
from otto.markdown import markdown_heading_anchors, split_table_row
from otto.records import RecordBatch, RelationshipRow, _live_lines, read_record
from otto.views import View, _block_regions

SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
NONE = {"", "—", "-", "none"}

# field -> (relation, target kind, role), per source kind.
LINK_FIELDS = {
    "piece": {
        "Series": ("in-series", "series", "member"),
        "Channels": ("on-channel", "channel", "planned"),
        "Campaign": ("in-campaign", "campaign", "included"),
    },
    "project": {
        "Campaign": ("in-campaign", "campaign", "included"),
    },
    "series": {
        "Default channels": ("defaults-to", "channel", "default"),
    },
}

# Header fields each kind must state. `TBD` is an honest value.
REQUIRED_FIELDS = {
    "piece": ("Status",),
    "series": ("Format", "Length", "Voice", "Tone", "Default channels"),
    "channel": ("Platform", "Owner", "Handle", "Aspect ratio", "Max length", "Who may post"),
    "campaign": ("Status", "Dates", "Owner"),
}
CHANNEL_OWNERS = ("Astrid", "POM")

POSTS_HEADER = ["Channel", "Planned", "Status", "Approved by", "Link"]
POST_STATUSES = ("draft", "approved", "posted")
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
URL = re.compile(r"https?://\S+|\[[^\]]+\]\(https?://[^)\s]+\)")


# ---------------------------------------------------------------- reading


def _kind(workspace, name):
    return next(kind for kind in workspace.record_kinds if kind.name == name)


def _records(workspace, name):
    kind = _kind(workspace, name)
    return sorted((record for path in workspace.sources[name]
                   for record in read_record(workspace, kind, path).records),
                  key=lambda record: record.ref.id)


def _text(workspace, path):
    return (workspace.root / path).read_text(encoding="utf-8")


def _header(text, title_line):
    """Yield (line number, live line) from the title to the first H2."""
    live = _live_lines(text)
    for index in range(title_line, len(live)):
        if any(level == 2 for level, _, _ in markdown_heading_anchors(live[index])):
            return
        yield index + 1, live[index]


def _header_values(workspace, record, fields):
    """Return {field: (line, [slugs])} for the named header fields."""
    found = {}
    pattern = re.compile(r" {0,3}\*\*(" + "|".join(map(re.escape, fields)) + r"):\*\*[ \t]*(.*?)\s*")
    for line, value in _header(_text(workspace, record.source.path), record.source.line):
        match = pattern.fullmatch(value)
        if not match:
            continue
        where = SourceLocation(record.source.path, line)
        field, raw = match[1], match[2]
        if field in found:
            raise LocatedError(where, f"duplicate **{field}:** line")
        slugs = [] if raw.strip().lower() in NONE else [part.strip() for part in raw.split(",")]
        for slug in slugs:
            if not SLUG.fullmatch(slug):
                raise LocatedError(where, f"**{field}:** expects comma-separated lowercase IDs "
                                          f"(or —), got {slug!r}")
        if len(set(slugs)) != len(slugs):
            raise LocatedError(where, f"**{field}:** names the same ID twice")
        found[field] = (line, slugs)
    return found


def load_header_links(workspace):
    """Adapter records export: edges only; generic readers own the records."""
    rows = []
    for kind, fields in LINK_FIELDS.items():
        for record in _records(workspace, kind):
            for field, (line, slugs) in _header_values(workspace, record, fields).items():
                relation, target, role = fields[field]
                rows.extend(RelationshipRow(record.ref, relation, RecordRef(target, slug), role,
                                            record.source.path, line) for slug in slugs)
    return RecordBatch((), tuple(rows))


def _posts(workspace, record):
    """Parse a piece's Posts table: [(line, {column: value})]."""
    path = record.source.path
    text = _text(workspace, path)
    live = _live_lines(text)
    h2 = [(index, title) for index, value in enumerate(live)
          for level, title, _ in markdown_heading_anchors(value) if level == 2]
    sections = [index for index, title in h2 if title == "Posts"]
    if len(sections) != 1:
        raise LocatedError(SourceLocation(path, record.source.line),
                           "a piece needs exactly one '## Posts' section with the posts table")
    start = sections[0]
    stop = next((index for index, _ in h2 if index > start), len(live))
    table = [(index + 1, live[index].strip()) for index in range(start + 1, stop)
             if live[index].strip().startswith("|")]
    if not table or split_table_row(table[0][1]) != POSTS_HEADER:
        raise LocatedError(SourceLocation(path, table[0][0] if table else start + 1),
                           "Posts table header must be | " + " | ".join(POSTS_HEADER) + " |")
    rows = []
    for line, value in table[2:]:
        cells = split_table_row(value)
        if len(cells) != len(POSTS_HEADER):
            raise LocatedError(SourceLocation(path, line),
                               f"Posts row needs {len(POSTS_HEADER)} cells")
        rows.append((line, dict(zip(POSTS_HEADER, cells))))
    return rows


def _empty(value):
    return value.strip().lower() in NONE


# ---------------------------------------------------------------- checks


def _located(error):
    return f"{error.source.path}:{error.source.line}: {error.message}"


def _posts_errors(workspace):
    errors = []
    for record in _records(workspace, "piece"):
        try:
            channels = _header_values(workspace, record, ("Channels",)).get("Channels", (0, []))[1]
            rows = _posts(workspace, record)
        except LocatedError as exc:
            errors.append(_located(exc))
            continue
        for line, post in rows:
            where = f"{record.source.path}:{line}:"
            status = post["Status"]
            if post["Channel"] not in channels:
                errors.append(f"{where} post channel {post['Channel']!r} is not listed in this piece's **Channels:**")
            if not (DATE.fullmatch(post["Planned"]) or post["Planned"] == "TBD"):
                errors.append(f"{where} Planned must be YYYY-MM-DD or TBD")
            if status not in POST_STATUSES:
                errors.append(f"{where} post status {status!r} must be one of {', '.join(POST_STATUSES)}")
            elif status == "draft" and not _empty(post["Approved by"]):
                errors.append(f"{where} a draft post has no approval; write — in Approved by")
            elif status != "draft" and (_empty(post["Approved by"]) or post["Approved by"] == "TBD"):
                errors.append(f"{where} an {status} post must name who approved this exact post")
            if status == "posted" and not URL.fullmatch(post["Link"]):
                errors.append(f"{where} a posted post must link to the public post")
    return errors


def _field_errors(workspace):
    errors = []
    for kind, required in REQUIRED_FIELDS.items():
        for record in _records(workspace, kind):
            where = f"{record.source.path}:{record.source.line}:"
            for field in required:
                if not record.fields.get(field, "").strip():
                    errors.append(f"{where} {kind} {record.ref.id} needs a **{field}:** header line (TBD is fine)")
            owner = record.fields.get("Owner")
            if kind == "channel" and owner is not None and owner not in CHANNEL_OWNERS:
                location = record.field_locations["Owner"]
                errors.append(f"{location.path}:{location.line}: channel Owner must be one of "
                              f"{', '.join(CHANNEL_OWNERS)}")
    return errors


def _folder_errors(workspace):
    pieces = {PurePosixPath(path).parent for path in workspace.sources["piece"]}
    packs = {PurePosixPath(path).parent for path in workspace.sources["project"]}
    return [f"{folder}/plan.md:1: a project folder holds a piece (README.md) or a pack "
            f"(plan.md), not both" for folder in sorted(pieces & packs)]


def register_checks(workspace):
    return (
        Check("marketing-posts", "always",
              "Check each piece's Posts table: channels it names, dates, status and approval",
              lambda context: _posts_errors(workspace)),
        Check("marketing-fields", "always",
              "Check required header lines on pieces, series, channels and campaigns",
              lambda context: _field_errors(workspace)),
        Check("marketing-project-folders", "always",
              "Check that each project folder is either a piece or a pack",
              lambda context: _folder_errors(workspace)),
    )


# ---------------------------------------------------------------- views


def _cell(value):
    return value.replace("|", "&#124;")


def _link(title, source, target):
    rel = os.path.relpath(source, PurePosixPath(target).parent.as_posix() or ".")
    return f"[{_cell(title)}]({PurePosixPath(rel).as_posix()})"


def _graph(workspace):
    """Pieces and projects with their upward links, from the authored lines."""
    links = {}
    for row in load_header_links(workspace).relationships:
        links.setdefault((row.source, row.kind), []).append(row.target.id)
    work = _records(workspace, "piece") + _records(workspace, "project")
    return work, links


def _names(ids):
    return ", ".join(ids) if ids else "—"


def _replace_block(root, target, name, body):
    text = (root / target).read_text(encoding="utf-8")
    regions = _block_regions(text, target)
    if ("block", name) not in regions:
        raise ValueError(f"{target} must contain one <!-- block:{name}:start --> and one "
                         f"<!-- block:{name}:end --> line; restore them")
    _, start, end, _ = regions[("block", name)]
    return text[:start] + "\n" + body.rstrip("\n") + "\n" + text[end:]


def _table(header, rows, empty):
    if not rows:
        return empty
    lines = ["| " + " | ".join(header) + " |", "|" + " --- |" * len(header)]
    lines += ["| " + " | ".join(row) + " |" for row in rows]
    return "\n".join(lines)


def register_views(workspace):
    sources = ("projects/*/README.md", "projects/*/plan.md", "series/*/README.md",
               "channels/*.md", "campaigns/*.md")

    def readme(root):
        work, links = _graph(workspace)
        rows = [[_link(r.title, r.source.path, "README.md"), r.status or "—",
                 _names(links.get((r.ref, "in-series"), [])),
                 _names(links.get((r.ref, "on-channel"), [])),
                 _names(links.get((r.ref, "in-campaign"), []))]
                for r in work if r.ref.kind == "piece"]
        return _replace_block(root, "README.md", "pieces", _table(
            ["Piece", "Status", "Series", "Channels", "Campaign"], rows, "No pieces yet."))

    def series_page(record):
        def render(root):
            work, links = _graph(workspace)
            rows = [[_link(r.title, r.source.path, record.source.path), r.status or "—",
                     _names(links.get((r.ref, "on-channel"), [])),
                     _names(links.get((r.ref, "in-campaign"), []))]
                    for r in work if record.ref.id in links.get((r.ref, "in-series"), [])]
            return _replace_block(root, record.source.path, "pieces", _table(
                ["Piece", "Status", "Channels", "Campaign"], rows, "No pieces name this series yet."))
        return render

    def channel_page(record):
        def render(root):
            work, links = _graph(workspace)
            rows = []
            for r in work:
                if record.ref.id not in links.get((r.ref, "on-channel"), []):
                    continue
                posts = [f"{post['Planned']} {post['Status']}" for _, post in _posts(workspace, r)
                         if post["Channel"] == record.ref.id]
                rows.append([_link(r.title, r.source.path, record.source.path), r.status or "—",
                             _names(links.get((r.ref, "in-series"), [])),
                             "; ".join(posts) or "none planned"])
            return _replace_block(root, record.source.path, "pieces", _table(
                ["Piece", "Status", "Series", "Posts here"], rows, "No pieces name this channel yet."))
        return render

    def campaign_page(record):
        def render(root):
            work, links = _graph(workspace)
            rows = [[_link(r.title, r.source.path, record.source.path), r.ref.kind, r.status or "—"]
                    for r in work if record.ref.id in links.get((r.ref, "in-campaign"), [])]
            return _replace_block(root, record.source.path, "work", _table(
                ["Work", "Kind", "Status"], rows, "No piece or project names this campaign yet."))
        return render

    def calendar(root):
        target = "views/calendar.md"
        rows = []
        for record in _records(workspace, "piece"):
            for _, post in _posts(workspace, record):
                rows.append(((post["Planned"] == "TBD", post["Planned"], post["Channel"], record.ref.id),
                             [post["Planned"], post["Channel"],
                              _link(record.title, record.source.path, target),
                              post["Status"], post["Approved by"] or "—", post["Link"] or "—"]))
        rows.sort(key=lambda item: item[0])
        return "\n".join([
            "# Posts calendar",
            "",
            "Every row of every piece's Posts table, across all channels, by planned date "
            "(TBD last). Edit the piece's README, then run `otto views generate`. "
            "A row here is a plan, not permission to post: each post needs the owner's "
            "approval of that exact post first.",
            "",
            _table(["Planned", "Channel", "Piece", "Status", "Approved by", "Link"],
                   [row for _, row in rows], "No posts planned yet."),
            "",
        ])

    views = [View("pieces", sources, "README.md", readme, region="block:pieces"),
             View("calendar", ("projects/*/README.md",), "views/calendar.md", calendar)]
    for kind, render, block in (("series", series_page, "pieces"), ("channel", channel_page, "pieces"),
                                ("campaign", campaign_page, "work")):
        for record in _records(workspace, kind):
            views.append(View(f"{kind}-{record.ref.id}", sources, record.source.path,
                              render(record), region=f"block:{block}"))
    return tuple(views), []
