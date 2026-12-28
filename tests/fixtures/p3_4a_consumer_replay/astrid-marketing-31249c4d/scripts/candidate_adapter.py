"""Candidate adapter for the Marketing witness (R1.1 evidence, disposable copy).

Production declarations through [adapters] tables/grandfather plus named
local policy (exact approval, folder exclusivity) and custom views sourced
from the canonical batch. Adapted from tests/test_ds8_installed_proof.py
CAND_MODULE shapes, with witness-actual series/layouts and no invented
critiques/ledger tables (absent from the ff9a810 witness: no Issue tables
in campaigns or pieces).
"""
import os
import re
from pathlib import PurePosixPath

from otto.checks import Check, DeclaredTable, RowRelation, GrandfatherBoundary
from otto.config import FieldBinding
from otto.records import load_records
from otto.views import View

NONE = {"", "—", "-", "none"}
URL = re.compile(r"https?://\S+|\[[^\]]+\]\(https?://[^)\s]+\)")
LABELS = {"creative-work": "Creative work", "making-of": "Making-of",
          "combined": "Creative work + making-of"}

STATUS = FieldBinding("Status", type="lifecycle",
                      categories={"draft": "waiting", "approved": "active",
                                  "posted": "done"})


def _posts_columns(package):
    cols = []
    if package:
        cols.append(FieldBinding("Deliverable", type="one_of", required=True,
                                 one_of=("creative-work", "making-of", "combined")))
    cols += [
        FieldBinding("Channel", type="ref", required=True, ref="channel"),
        FieldBinding("Planned", type="date", required=True, date_role="happens"),
        STATUS,
        FieldBinding("Approved by", allow_empty=True),
        FieldBinding("Link", allow_empty=True),
    ]
    return tuple(cols)


def _posts_table(package, series_values):
    header = (("Deliverable",) if package else ()) + \
        ("Channel", "Planned", "Status", "Approved by", "Link")
    return tuple(DeclaredTable(name="posts", header=header, owner_kind="piece",
                               heading="Posts", key_column=None,
                               columns=_posts_columns(package),
                               relations=(RowRelation("Channel", "on-channel", "planned"),),
                               unset="TBD", owner_when=(("Series", s),))
                 for s in series_values)


POSTS = _posts_table(True, ("made-with-astrid",)) + \
    _posts_table(False, ("astrid-explainers", "creative-journey", "vision-perspectives"))

TABLES = POSTS


def declared_tables(workspace):
    """Production [adapters] tables export: the declared tables."""
    return TABLES


def grandfather_boundary(workspace):
    """Production [adapters] grandfather export: empty inventory.

    The witness has no grandfathered records: the old check passes on
    the unmodified tree with no exemption mechanism, so {} is exact.
    """
    return GrandfatherBoundary(workspace.root, {})


def _empty(v):
    return v.strip().lower() in NONE


def exact_approval(workspace):
    """Named local policy: listed channel, approval and public-link rules.

    Consumes canonical batch accepted rows and header relationships
    (non-declared on-channel edges = the piece's Channels header).
    Planned format and status vocabulary are enforced by declared-table
    validation (invalid rows reach no accepted row); this check adds
    only the rules declarations cannot express, with the old
    provider's messages.
    """
    errors = []
    batch = load_records(workspace)
    listed_by_ref = {}
    for r in batch.relationships:
        if r.kind == "on-channel" and not getattr(r, "declared_membership", False):
            values = listed_by_ref.setdefault(r.source, [])
            if r.target.id not in values:
                values.append(r.target.id)
    by_ref = {record.ref: record for record in batch.records}
    for table, row in (batch.accepted_rows or ()):
        if table.name != "posts":
            continue
        record = by_ref.get(row.owner)
        if record is None:
            continue
        listed = listed_by_ref.get(record.ref, [])
        post = row.cells
        where = f"{row.source.path}:{row.source.line}:"
        if post.get("Channel", "") not in listed:
            errors.append(f"{where} post channel {post.get('Channel')!r} is not listed in this piece's **Channels:**")
        status = post.get("Status", "")
        if status == "draft" and not _empty(post.get("Approved by", "")):
            errors.append(f"{where} a draft post has no approval; write — in Approved by")
        elif status in ("approved", "posted") and (_empty(post.get("Approved by", "")) or post.get("Approved by") == "TBD"):
            errors.append(f"{where} an {status} post must name who approved this exact post")
        if status == "posted" and not URL.fullmatch(post.get("Link", "")):
            errors.append(f"{where} a posted post must link to the public post")
    return errors


def folder_exclusivity(workspace):
    """Named local policy: a project folder holds a piece or a pack, not both."""
    pieces = {PurePosixPath(path).parent for path in workspace.sources["piece"]}
    packs = {PurePosixPath(path).parent for path in workspace.sources["project"]}
    return [f"{folder}/plan.md:1: a project folder holds a piece (README.md) or a pack "
            f"(plan.md), not both" for folder in sorted(pieces & packs)]


def register_checks(workspace):
    return (
        Check("marketing-exact-approval", "always",
              "Check named exact-approval policy", lambda context: exact_approval(workspace)),
        Check("marketing-project-folders", "always",
              "Check that each project folder is either a piece or a pack",
              lambda context: folder_exclusivity(workspace)),
    )


def _cell(v):
    return v.replace("|", "&#124;")


def _link(title, source, target):
    rel = os.path.relpath(source, PurePosixPath(target).parent.as_posix() or ".")
    return f"[{_cell(title)}]({PurePosixPath(rel).as_posix()})"


def _names(ids):
    return ", ".join(ids) if ids else "—"


def _replace_block(root, target, name, body):
    from otto.views import _block_regions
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
    lines += ["| " + " | ".join(r) + " |" for r in rows]
    return "\n".join(lines)


def _accepted_posts(workspace):
    """Canonical batch accepted located Posts rows (no re-parsing)."""
    batch = load_records(workspace)
    by_ref = {record.ref: record for record in batch.records}
    rows = [(by_ref.get(row.owner), row)
            for table, row in (batch.accepted_rows or ())
            if table.name == "posts"]
    return batch, rows


def register_views(workspace):
    sources = ("projects/*/README.md", "projects/*/plan.md", "series/*/README.md",
               "channels/*.md", "campaigns/*.md")

    def graph_links(batch):
        links = {}
        for r in batch.relationships:
            values = links.setdefault((r.source, r.kind), [])
            if r.target.id not in values:
                values.append(r.target.id)
        return links

    def work_list(batch):
        pieces = sorted([r for r in batch.records if r.ref.kind == "piece"],
                        key=lambda r: r.ref.id)
        projects = sorted([r for r in batch.records if r.ref.kind == "project"],
                          key=lambda r: r.ref.id)
        return pieces + projects

    def status_of(r):
        return r.fields.get("Status", "") or "—"

    def readme(root):
        batch = load_records(workspace)
        links = graph_links(batch)
        rows = [[_link(r.title, r.source.path, "README.md"), status_of(r),
                 _names(links.get((r.ref, "in-series"), [])),
                 _names(links.get((r.ref, "on-channel"), [])),
                 _names(links.get((r.ref, "in-campaign"), []))]
                for r in work_list(batch) if r.ref.kind == "piece"]
        return _replace_block(root, "README.md", "pieces", _table(
            ["Piece", "Status", "Series", "Channels", "Campaign"], rows, "No pieces yet."))

    def series_page(record):
        def render(root):
            batch = load_records(workspace)
            links = graph_links(batch)
            rows = [[_link(r.title, r.source.path, record.source.path), status_of(r),
                     _names(links.get((r.ref, "on-channel"), [])),
                     _names(links.get((r.ref, "in-campaign"), []))]
                    for r in work_list(batch)
                    if record.ref.id in links.get((r.ref, "in-series"), [])]
            return _replace_block(root, record.source.path, "pieces", _table(
                ["Piece", "Status", "Channels", "Campaign"], rows,
                "No pieces name this series yet."))
        return render

    def campaign_page(record):
        def render(root):
            batch = load_records(workspace)
            links = graph_links(batch)
            rows = [[_link(r.title, r.source.path, record.source.path), r.ref.kind,
                     status_of(r)]
                    for r in work_list(batch)
                    if record.ref.id in links.get((r.ref, "in-campaign"), [])]
            return _replace_block(root, record.source.path, "work", _table(
                ["Work", "Kind", "Status"], rows,
                "No piece or project names this campaign yet."))
        return render

    def channel_page(record):
        def render(root):
            batch, accepted = _accepted_posts(workspace)
            links = graph_links(batch)
            rows = []
            for r in work_list(batch):
                if record.ref.id not in links.get((r.ref, "on-channel"), []):
                    continue
                posts = []
                for owner, row in accepted:
                    if owner is None or owner.ref != r.ref:
                        continue
                    p = row.cells
                    if p.get("Channel") != record.ref.id:
                        continue
                    label = LABELS.get(p.get("Deliverable"))
                    summary = f"{p['Planned']} {p['Status']}"
                    posts.append(f"{summary} — {label}" if label else summary)
                rows.append([_link(r.title, r.source.path, record.source.path),
                             status_of(r),
                             _names(links.get((r.ref, "in-series"), [])),
                             "; ".join(posts) or "none planned"])
            return _replace_block(root, record.source.path, "pieces", _table(
                ["Piece", "Status", "Series", "Posts here"], rows,
                "No pieces name this channel yet."))
        return render

    def calendar(root):
        _batch, accepted = _accepted_posts(workspace)
        rows = []
        for record, row in accepted:
            if record is None:
                continue
            post = row.cells
            label = LABELS.get(post.get("Deliverable"))
            title = f"{record.title} — {label}" if label else record.title
            rows.append(((post["Planned"] == "TBD", post["Planned"], post["Channel"],
                          record.ref.id),
                         [post["Planned"], post["Channel"],
                          _link(title, record.source.path, "views/calendar.md"),
                          post["Status"], post["Approved by"] or "—",
                          post["Link"] or "—"]))
        rows.sort(key=lambda i: i[0])
        return "\n".join(["# Posts calendar", "",
                          "Every row of every piece's Posts table, across all channels, by planned date (TBD last). Edit the piece's README, then run `otto views generate`. A row here is a plan, not permission to post: each post needs the owner's approval of that exact post first.",
                          "", _table(["Planned", "Channel", "Piece", "Status", "Approved by", "Link"],
                                     [r for _, r in rows], "No posts planned yet."), ""])

    views = [View("pieces", sources, "README.md", readme, region="block:pieces"),
             View("calendar", ("projects/*/README.md",), "views/calendar.md", calendar)]
    batch = load_records(workspace)
    for kind, render, block in (("series", series_page, "pieces"),
                                ("channel", channel_page, "pieces"),
                                ("campaign", campaign_page, "work")):
        for record in sorted([r for r in batch.records if r.ref.kind == kind],
                             key=lambda r: r.ref.id):
            views.append(View(f"{kind}-{record.ref.id}", sources, record.source.path,
                              render(record), region=f"block:{block}"))
    return tuple(views), []
