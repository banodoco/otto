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
PACKAGE_POSTS_HEADER = ["Deliverable", *POSTS_HEADER]
DELIVERABLE_LABELS = {"creative-work": "Creative work", "making-of": "Making-of",
                      "combined": "Creative work + making-of"}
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
    series = _header_values(workspace, record, ("Series",)).get("Series", (0, []))[1]
    header = PACKAGE_POSTS_HEADER if "made-with-astrid" in series else POSTS_HEADER
    if not table or split_table_row(table[0][1]) != header:
        raise LocatedError(SourceLocation(path, table[0][0] if table else start + 1),
                           "Posts table header must be | " + " | ".join(header) + " |")
    rows = []
    for line, value in table[2:]:
        cells = split_table_row(value)
        if len(cells) != len(header):
            raise LocatedError(SourceLocation(path, line),
                               f"Posts row needs {len(header)} cells")
        post = dict(zip(header, cells))
        if "Deliverable" in post and post["Deliverable"] not in DELIVERABLE_LABELS:
            raise LocatedError(SourceLocation(path, line),
                               "Deliverable must be creative-work, making-of or combined")
        rows.append((line, post))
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


def _post_label(title, post):
    label = DELIVERABLE_LABELS.get(post.get("Deliverable"))
    return f"{title} — {label}" if label else title


def _post_summary(post):
    return _post_label(f"{post['Planned']} {post['Status']}", post)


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
                posts = [_post_summary(post) for _, post in _posts(workspace, r)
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
                              _link(_post_label(record.title, post), record.source.path, target),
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


# ---------------------------------------------------------------- launch
#
# DT-6 trial section (appended; everything above is Marketing main unchanged).
#
# It registers the named rules the `campaign-launch` declaration uses:
# `marketing.launch-state` (reader), `marketing.launch-prerequisites` (guard),
# `marketing.send-discord` / `marketing.send-x` (send effects on
# `otto.send.safe_send`) and `marketing.refresh-views`. Everything runs offline:
# `DT6_TRANSPORT=fake` selects fake transports and provider state, and the clock
# is `DT6_CLOCK` or `DT6_CLOCK_FILE` (ISO-8601), else the real time in
# `Europe/Berlin`. No credential is ever read.

import hashlib
import json
from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from otto.declarations import RuleEntry, RuleRegistry, StateRead
from otto.send import Confirmation, Credentials, Destination, NotSent, SendError, SendSpec, \
    SQLiteStore, safe_send
from otto.transitions import Effect, Gate

GOVERNING_ZONE = "Europe/Berlin"  # must equal the declaration's fixed policy literal
SEND_FIELDS = ("url", "provider_id", "operation_id", "content_digest", "target",
               "binding_digest")
POSTERS = {"producer:pom-1", "owner:pom-1"}
SRC_PREREQ = "agent/roles/producer/review-content.md#procedure"
PLACEHOLDER = "placeholder"


def _dt6_root(context):
    return Path(context.invocation.workspace.root)


def _dt6_now():
    raw = os.environ.get("DT6_CLOCK") or ""
    if not raw:
        path = os.environ.get("DT6_CLOCK_FILE")
        if path and Path(path).exists():
            raw = Path(path).read_text(encoding="utf-8").strip()
    if not raw:
        return datetime.now(timezone.utc).astimezone(ZoneInfo(GOVERNING_ZONE))
    try:
        moment = datetime.fromisoformat(raw)
    except ValueError:
        raise ValueError("DT6_CLOCK must be ISO-8601") from None
    return moment if moment.tzinfo else moment.replace(tzinfo=ZoneInfo(GOVERNING_ZONE))


def _dt6_dir(context):
    return _dt6_root(context) / ".dt6"


def _dt6_store(context):
    # SQLiteStore creates nothing on read; the directory is made only when a write happens.
    store = SQLiteStore(_dt6_dir(context) / "sends.sqlite")
    original = store._write

    @contextmanager
    def _write():
        _dt6_dir(context).mkdir(parents=True, exist_ok=True)
        with original() as db:
            yield db

    store._write = _write
    return store


def _dt6_load_state(context):
    """Provider-side state of the fake transports."""
    path = _dt6_dir(context) / "fake-provider.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return {"discord": {"sends": 0, "lookups": 0, "posts": {}, "on_send": None},
            "x": {"sends": 0, "lookups": 0, "posts": {}, "on_send": None}}


def _dt6_save_state(context, state):
    _dt6_dir(context).mkdir(parents=True, exist_ok=True)
    (_dt6_dir(context) / "fake-provider.json").write_text(
        json.dumps(state, indent=1, sort_keys=True), encoding="utf-8")


def _dt6_channel(records, slug):
    rows = [r for r in records if r.ref.kind == "channel" and r.ref.id == slug]
    if len(rows) != 1:
        return None
    record = rows[0]
    match = re.search(r"`([^`]+)`", record.fields.get("Handle", ""))
    return {"slug": slug, "platform": record.fields.get("Platform", ""),
            "handle": match[1] if match else record.fields.get("Handle", "").strip(),
            "who": record.fields.get("Who may post", "")}


def _dt6_blocks(root, piece):
    """Approval blocks of a piece's direction.md: {(Deliverable, Destination, Planned): {field: value}}."""
    path = root / Path(piece.source.path).parent / "direction.md"
    blocks, current = {}, None
    field = re.compile(r" {0,3}(?:- )?\*\*([A-Za-z0-9 -]+):\*\*[ \t]*(.*?)\s*")
    for raw in path.read_text(encoding="utf-8").splitlines():
        heading = next((title for level, title, _ in markdown_heading_anchors(raw) if level == 3),
                       None)
        if heading is not None:
            current = {"_title": heading}
            blocks[heading] = current
        match = field.fullmatch(raw.strip())
        if match and current is not None:
            current[match[1]] = match[2]
    keyed = {}
    for block in blocks.values():
        if {"Deliverable", "Destination", "Planned"} <= block.keys():
            keyed.setdefault((block["Deliverable"], block["Destination"], block["Planned"]), block)
    return keyed


def _dt6_copy(root, piece, block):
    path = (root / Path(piece.source.path).parent / block.get("Copy", "")).resolve()
    if not path.is_relative_to(root.resolve()):
        return None
    try:
        return path.read_bytes()
    except OSError:
        return None


def _dt6_spec(root, records, piece, key, provider):
    """One typed SendSpec for the Posts row `key`, or None when it cannot be built."""
    block = _dt6_blocks(root, piece).get(key)
    channel = _dt6_channel(records, key[1])
    payload = _dt6_copy(root, piece, block) if block else None
    if block is None or channel is None or payload is None:
        return None
    return SendSpec(
        operation_id="dt6-" + hashlib.sha256(
            "/".join((root.name, piece.source.path, *key)).encode()).hexdigest()[:32],
        workspace=root.name,
        record=f"{piece.source.path}#posts={'/'.join(key)}",
        destination=Destination(provider, channel["slug"], channel["handle"],
                                block.get("Poster", "")),
        content_digest=hashlib.sha256(payload).hexdigest(),
        approval_id=f"{piece.source.path}/direction.md#{block['_title']}",
        governing_timezone=GOVERNING_ZONE,
        window=f"Friday; approved date {key[2]} read in {GOVERNING_ZONE}",
    )


def _dt6_read_launch_state(invocation):
    """`marketing.launch-state`: the actor, the permitted actors and both typed operations."""
    args = invocation.arguments
    session = str(args.get("session") or "")
    role, _, ident = session.partition(":")
    root, records = invocation.root, invocation.records
    piece = next((r for r in records if r.ref.kind == "piece"
                  and r.ref.id == str(args.get("piece"))), None)
    operations = {"discord": None, "x": None}
    if piece is not None:
        for name, flag in (("discord", "discord_channel"), ("x", "x_channel")):
            operations[name] = _dt6_operation_from(
                root, records, piece,
                (str(args.get("deliverable")), str(args.get(flag)), str(args.get("planned"))), name)
    return StateRead(values={
        # Fixture convention: the actor is `role:session`; the person POM is derived from it.
        "actor": (role, session) if role and ident else None,
        "allowed_actors": (("owner", "owner:pom-1"), ("producer", "producer:pom-1")),
        "discord_operation": operations["discord"],
        "x_operation": operations["x"],
    })


def _dt6_operation_from(root, records, piece, key, provider):
    spec = _dt6_spec(root, records, piece, key, provider)
    if spec is None:
        return None
    return {"spec": spec, "provider": provider, "channel": key[1],
            "row_identity": (piece.source.path, "Posts", key)}


def _dt6_gate(code, message):
    return Gate(code, message, SRC_PREREQ)


def _dt6_weekday(zone, moment):
    return moment.astimezone(ZoneInfo(zone)).strftime("%A")


def _dt6_consent(root, records, piece, row, label):
    """Every consent finding for one bound Posts row, judged against its approval block."""
    findings = []
    key = tuple(row.key)
    cells = row.cells
    channel = _dt6_channel(records, cells["Channel"])
    if cells["Status"] == "draft" or _empty(cells["Approved by"]):
        findings.append(_dt6_gate("approval-missing",
                                  f"{label} row {key} is not approved"))
        return findings
    blocks = _dt6_blocks(root, piece)
    block = blocks.get(key)
    if block is None:
        moved = [b for k, b in blocks.items() if k[0] == key[0] and k[2] == key[2]
                 and "Destination" in b]
        if moved:
            findings.append(_dt6_gate("destination-changed",
                                      f"{label} approval destination {moved[0]['Destination']!r} is not the "
                                      f"row channel {cells['Channel']!r}"))
            return findings
        findings.append(_dt6_gate("approval-missing", f"{label} row {key} has no approval block"))
        return findings
    if block.get("Status") == "withdrawn":
        findings.append(_dt6_gate("approval-withdrawn", f"{label} approval for {key} is withdrawn"))
    if block.get("Approved by") != cells["Approved by"]:
        findings.append(_dt6_gate("approval-mismatch",
                                  f"{label} row names {cells['Approved by']!r}; the approval block names "
                                  f"{block.get('Approved by')!r}"))
    if block.get("Poster") not in POSTERS:
        findings.append(_dt6_gate("poster-not-permitted",
                                  f"{label} poster {block.get('Poster')!r} is not permitted"))
    if not channel:
        findings.append(_dt6_gate("channel-unknown", f"{label} channel {cells['Channel']!r} has no record"))
    else:
        if PLACEHOLDER in channel["handle"]:
            findings.append(_dt6_gate("placeholder-handle",
                                      f"{label} channel {cells['Channel']!r} still has a placeholder handle"))
    payload = _dt6_copy(root, piece, block) if block.get("Copy") else None
    digest = hashlib.sha256(payload).hexdigest() if payload is not None else None
    if digest != block.get("Copy SHA-256"):
        findings.append(_dt6_gate("copy-changed",
                                  f"{label} copy {block.get('Copy')!r} does not match its approved SHA-256"))
    return findings


def _dt6_prerequisites(context, inputs):
    """`marketing.launch-prerequisites`: every independent launch finding in one pass."""
    findings = []
    zone, caller = inputs.get("governing_timezone"), inputs.get("caller_timezone")
    if caller != zone:
        findings.append(_dt6_gate(
            "launch-timezone-mismatch",
            f"caller timezone {caller!r} is not the governing timezone {zone!r}"))
    discord_row, x_row = inputs.get("discord"), inputs.get("x")
    if discord_row is None or x_row is None:
        findings.append(_dt6_gate("rows-unbound", "the Discord or X Posts row could not be bound"))
        return findings
    piece = inputs.get("piece").record
    now = _dt6_now()
    if inputs.get("mode") != "reconcile":
        weekday = _dt6_weekday(zone, now)
        if weekday != "Friday":
            findings.append(_dt6_gate(
                "launch-window", f"{now.date().isoformat()} is a {weekday} in {zone}; "
                                 "launches are on Fridays"))
    # RS1.5: distinct rows.
    if tuple(discord_row.key) == tuple(x_row.key):
        findings.append(_dt6_gate("aliased-post-rows",
                                  "the Discord and X arguments select the same Posts row"))
    # RS1.5: provider-compatible channels and operation-to-row mapping.
    for label, operation, row, provider in (("Discord", context.state.get("discord_operation"),
                                             discord_row, "Discord"),
                                            ("X", context.state.get("x_operation"), x_row, "X")):
        if operation is None:
            findings.append(_dt6_gate("operation-unresolved", f"{label} operation could not be built"))
            continue
        spec = operation["spec"]
        channel = _dt6_channel(context.invocation.records, operation["channel"])
        if channel is None or channel["platform"] != provider:
            findings.append(_dt6_gate("channel-platform-mismatch",
                                      f"{label} channel {operation['channel']!r} has Platform "
                                      f"{channel['platform'] if channel else 'none'!r}, not {provider}"))
        if (operation["row_identity"] != (row.owner.source_path, row.section, tuple(row.key))
                or operation["channel"] != row.cells["Channel"]):
            findings.append(_dt6_gate("operation-row-mismatch",
                                      f"{label} operation does not map to its bound Posts row"))
    # Exact-item consent for both pending sends; a row already posted needs no new consent.
    for label, row in (("Discord", discord_row), ("X", x_row)):
        if _empty(row.cells["Link"]):
            findings.extend(_dt6_consent(_dt6_root(context), context.invocation.records,
                                         piece, row, label))
    return findings


def _dt6_consent_live(root, records, spec, now):
    """Send-time recheck: exact-item consent and the governing-zone weekday, under safe-send custody."""
    piece_source, _, key_text = spec.record.partition("#posts=")
    piece = next((r for r in records if r.source.path == piece_source), None)
    row = _dt6_row(root, piece, tuple(key_text.split("/"))) if piece else None
    if row is None:
        return [_dt6_gate("row-missing", f"Posts row {key_text!r} is gone")]
    findings = _dt6_consent(root, records, piece, _RowView(key_text.split("/"), row), "send-time")
    weekday = _dt6_weekday(spec.governing_timezone, now)
    if weekday != "Friday":
        findings.append(_dt6_gate("launch-window",
                                  f"it is {weekday} in {spec.governing_timezone}; launches are on Fridays"))
    return findings


def _dt6_row(root, piece, key):
    path = root / piece.source.path
    header = PACKAGE_POSTS_HEADER
    found = None
    for hline, rows in _tables_with_section(path.read_text(encoding="utf-8"), header, "Posts"):
        for line, cells in rows:
            if len(cells) == len(header) and tuple(cells[:3]) == key:
                found = dict(zip(header, cells))
    return found


def _tables_with_section(text, header, section):
    live = _live_lines(text)
    h2 = [(i, t) for i, v in enumerate(live) for lv, t, _ in markdown_heading_anchors(v) if lv == 2]
    starts = [i for i, t in h2 if t == section]
    if len(starts) != 1:
        return
    stop = next((i for i, _ in h2 if i > starts[0]), len(live))
    rows = []
    for i in range(starts[0] + 1, stop):
        if live[i].strip().startswith("|"):
            rows.append((i + 1, split_table_row(live[i].strip())))
    if rows and rows[0][1] == header:
        yield rows[0][0], rows[2:]


def _dt6_authorize_send(context, spec, payload):
    """Runs under safe-send custody, immediately before a new send."""
    if context.arguments.get("timezone") != spec.governing_timezone:
        raise SendError("authorization")
    findings = _dt6_consent_live(_dt6_root(context), context.invocation.records, spec, _dt6_now())
    if findings:
        raise SendError("authorization")
    return True


def _dt6_authorize_lookup(context, spec, reconciliation):
    """Reconcile never sends; it still refuses a caller-selected window interpretation."""
    return context.arguments.get("timezone") == spec.governing_timezone


def _dt6_credentials(destination):
    return Credentials(destination)


def _dt6_fake_transport(context, provider):
    state = _dt6_load_state(context)

    def send(spec, attempt_id, payload, credentials, *, follow_redirects):
        state = _dt6_load_state(context)
        state[provider]["sends"] += 1
        hook = state[provider].get("on_send")
        state[provider]["on_send"] = None
        state[provider]["posts"][spec.operation_id] = attempt_id
        _dt6_save_state(context, state)
        if hook == "lose-ack":
            state = _dt6_load_state(context)
            state[provider]["ack-lost"] = True
            _dt6_save_state(context, state)
            return None
        if hook == "not-sent":
            return NotSent(spec.operation_id, spec.binding_digest, attempt_id, "fake refused")
        if hook == "advance-clock" and os.environ.get("DT6_CLOCK_FILE"):
            with open(os.environ["DT6_CLOCK_FILE"], "w", encoding="utf-8") as fh:
                fh.write("2026-12-12T00:10:00+01:00")
        return Confirmation(spec.operation_id, spec.binding_digest, attempt_id,
                            "fake-" + attempt_id[:8],
                            f"https://example.invalid/{provider}/{spec.operation_id}")

    def lookup(spec, attempt_id, credentials, *, known_id, reconciliation, follow_redirects):
        state = _dt6_load_state(context)
        state[provider]["lookups"] += 1
        _dt6_save_state(context, state)
        if spec.operation_id not in state[provider]["posts"]:
            return None
        return Confirmation(spec.operation_id, spec.binding_digest,
                            state[provider]["posts"][spec.operation_id], "fake-" + state[provider]["posts"][spec.operation_id][:8],
                            f"https://example.invalid/{provider}/{spec.operation_id}")

    return send, lookup


def _dt6_send_factory(context, provider):
    operation = context.state.get(f"{provider}_operation")
    if operation is None:
        raise ValueError(f"no {provider} operation")
    spec = operation["spec"]
    payload = _dt6_payload_of(context, spec)
    return safe_send(
        spec, payload, store=_dt6_store(context),
        transport=_FakePair(*_dt6_fake_transport(context, provider)),
        authorize_send=lambda s, p: _dt6_authorize_send(context, s, p),
        authorize_lookup=lambda s, r: _dt6_authorize_lookup(context, s, r),
        credentials=_dt6_credentials,
        reconcile=context.arguments.get("mode") == "reconcile")


class _FakePair:
    def __init__(self, send, lookup):
        self.send, self.lookup = send, lookup


def _dt6_payload_of(context, spec):
    piece = next(r for r in context.invocation.records if r.source.path == spec.record.split("#")[0])
    block = next(b for k, b in _dt6_blocks(_dt6_root(context), piece).items()
                 if f"{piece.source.path}/direction.md#{b['_title']}" == spec.approval_id)
    return _dt6_copy(_dt6_root(context), piece, block)


class _RowView:
    """A Posts row as the consent check reads it at send time (re-read from disk)."""

    def __init__(self, key, cells):
        self.key, self.cells = tuple(key), cells


def _dt6_refresh_views(context, inputs):
    """Trial fix 2: the builtin's needed() is captured before the record writes, so a first
    launch skipped both refreshes. This wrapper always applies, so it re-reads post-write state."""
    from otto import builtins

    inner = builtins.refresh_views(context.invocation.workspace, inputs.get("views", "all"))
    return replace(inner, needed=lambda: True)


def register_transition_rules(workspace):
    """The `[transitions] rules` export: every named rule the launch declaration uses."""
    return RuleRegistry(
        readers={"marketing.launch-state": RuleEntry(
            lambda invocation: _dt6_read_launch_state(invocation), source="scripts/workspace.py")},
        predicates={"marketing.launch-prerequisites": RuleEntry(
            lambda context, inputs: _dt6_prerequisites(context, inputs), source="scripts/workspace.py")},
        effects={
            # Trial fix 1: declare the result fields, or `otto check` rejects the
            # `result = "send-discord.url"` reference.
            "marketing.send-discord": RuleEntry(
                lambda context, inputs: _dt6_send_factory(context, "discord"),
                result_fields=SEND_FIELDS, source="scripts/workspace.py"),
            "marketing.send-x": RuleEntry(
                lambda context, inputs: _dt6_send_factory(context, "x"),
                result_fields=SEND_FIELDS, source="scripts/workspace.py"),
            "marketing.refresh-views": RuleEntry(
                _dt6_refresh_views, source="scripts/workspace.py"),
        },
    )
