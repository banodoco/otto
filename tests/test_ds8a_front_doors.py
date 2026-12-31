"""DS-8a: ordinary installed front doors, one emitted batch and accepted rows."""
from contextlib import redirect_stdout
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
import venv
import zipfile

# Enter the one composition root first: ``views`` reads the guidance documents
# and role sections through a declared seam the guidance pack fills (see the
# note below), and the root publishes that pack's gated activator.
import otto.bootstrap  # noqa: F401
from otto import views
from otto.config import load_workspace
from otto.ids import RecordRef
# The engine reads guidance documents through a declared seam that the guidance
# pack fills when its readers are imported (§2: the engine never imports packs),
# so a caller that drives ``views`` directly composes it first.
from otto.packs.guidance import workstreams as _guidance_readers  # noqa: F401
from otto.records import load_records
from otto.tables import select_table

SOURCE = Path(__file__).resolve().parents[1]
BASE = "4365cde1425bafee2ccabd50a6d9ba2b87a5b9dd"

CONFIG = '''version = 1
[workspace]
name = "ds8a"
skill_namespace = "ds8a-"
[paths]
campaigns = "campaigns"
channels = "channels"
[ids.campaign]
policy = "slug"
source = "stem"
[ids.channel]
policy = "slug"
source = "stem"
[[record_kinds]]
name = "campaign"
root = "campaigns"
files = ["*.md"]
reader = "headers"
[[record_kinds]]
name = "channel"
root = "channels"
files = ["*.md"]
reader = "headers"
[[relation_kinds]]
name = "raises"
sources = ["campaign"]
targets = ["issue"]
roles = ["critique"]
per_source = "exactly-one"
[issues]
repository = "owner/repo"
[check_policies.skill-packages-current]
allow_missing_output = true
[adapters]
module = "workspace.py"
records = "read_records"
{tables}
[views]
register = "register_views"
'''

ADAPTER = '''from otto.checks import DeclaredTable, RowRelation, GrandfatherBoundary
from otto.config import FieldBinding
from otto.ids import RecordRef
from otto.records import RecordBatch, load_records
from otto.views import View, RowReference, backlinks_view, calendar_view
import json

loads = 0
table_loads = 0
boundary_loads = 0
def read_records(workspace):
    global loads
    loads += 1
    return RecordBatch()

def allow_row(owner, row):
    return row.cells["Note"] != "local-gated"
allow_row.otto_coordinate_independent = True

HEADER = ("Issue", "Channel", "Date", "State", "Note")
COLUMNS = (
    FieldBinding("Issue", type="ref", ref="issue", required=True, many=True),
    FieldBinding("Channel", type="ref", ref="channel", required=True),
    FieldBinding("Date", type="date", date_role="due", required=True),
    FieldBinding("State", type="one_of", one_of=("ready", "draft")),
    FieldBinding("Note", required=True),
)
RELATIONS = (RowRelation("Issue", "raises", "critique"),)
TABLES = (
    DeclaredTable("critiques", HEADER, "campaign", heading="Critiques",
        key_column="Note", columns=COLUMNS, relations=RELATIONS,
        owner_emit_states=("Active",), row_state_column="State",
        row_emit_states=("ready",), gate="local:allow_row"),
    DeclaredTable("owner-gated", HEADER, "campaign", heading="Owner gated",
        key_column="Note", columns=COLUMNS, relations=RELATIONS,
        owner_emit_states=("Inactive",)),
    DeclaredTable("dates", ("Date", "Note"), "campaign", heading="Dates",
        key_column="Note", columns=(
            FieldBinding("Date", type="date", date_role="due", required=True),
            FieldBinding("Note", required=True))),
    DeclaredTable("validation", ("Channel", "Date", "Note"), "campaign",
        heading="Validation only", key_column="Note", columns=(
            FieldBinding("Channel", type="ref", ref="channel", required=True),
            FieldBinding("Date", type="date", date_role="due", required=True),
            FieldBinding("Note", required=True))),
)

def declared_tables(workspace):
    global table_loads
    table_loads += 1
    return TABLES

def grandfather_boundary(workspace):
    global boundary_loads
    boundary_loads += 1
    return GrandfatherBoundary(workspace.root, json.loads(
        (workspace.root / "inventory.json").read_text(encoding="utf-8")))

def grandfather_from_base(workspace):
    global boundary_loads
    boundary_loads += 1
    return GrandfatherBoundary.from_base(workspace.root, "HEAD", ("campaigns/tires.md",))

def register_views(workspace):
    opted = getattr(workspace.config.adapters, "tables", None) is not None
    batch = load_records(workspace)
    pairs = getattr(batch, "accepted_rows", None) or ()
    rows = tuple(row for table, row in pairs)

    def edges(root):
        served = load_records(workspace)
        if opted:
            assert served is batch and loads == table_loads == 1
            assert boundary_loads == int(workspace.config.adapters.grandfather is not None)
        return "".join(f"{e.source} {e.kind}/{e.role} {e.target} "
                       f"{e.source_path}:{e.source_line}\\n" for e in served.relationships)

    def accepted(root):
        served = load_records(workspace)
        if opted:
            assert served is batch and loads == 1
        return "".join(f"{table.name}: {row.key} at {row.source.path}:{row.source.line}\\n"
                       for table, row in (getattr(served, "accepted_rows", None) or ()))

    return (
        View("edges", ("campaigns/tires.md",), "edges.md", edges),
        View("accepted", ("campaigns/tires.md",), "accepted.md", accepted),
        backlinks_view(workspace, "backlinks", "backlinks.md",
            RecordRef("channel", "scratch"), rows=rows,
            row_references=(RowReference("Channel", "channel"),)),
        calendar_view(workspace, "calendar", "calendar.md",
            rows=rows, date_column="Date"),
    ), []
'''

STATEFUL_GATE = '''
from otto.ids import LocatedError, SourceLocation

gate_calls = {}
def allow_row(owner, row):
    key = (owner.ref, row.key)
    gate_calls[key] = gate_calls.get(key, 0) + 1
    if gate_calls[key] > 1:
        raise LocatedError(SourceLocation("workspace.py", 1), "second gate call")
    if row.key == "local-gated":
        raise LocatedError(row.source, "first-pass authored gate refusal")
    if row.key == "outside-gated":
        raise LocatedError(SourceLocation("workspace.py", 1), "first-pass outside gate refusal")
    return True
allow_row.otto_coordinate_independent = True

# Exercise the supported subset from the ordinary installed view factory
# too, not only from a focused direct invocation of the helper.
from otto.checks import check_grandfathered_tables, check_declared_tables, emit_declared_tables
_original_stateful_boundary = grandfather_boundary
registered_boundary = None
def grandfather_boundary(workspace):
    global registered_boundary
    registered_boundary = _original_stateful_boundary(workspace)
    return registered_boundary

_original_stateful_views = register_views
def register_views(workspace):
    registered, errors = _original_stateful_views(workspace)
    subset = check_grandfathered_tables(workspace, (TABLES[0],), registered_boundary)
    assert subset[0] == "workspace.py:1: first-pass outside gate refusal"
    batch = load_records(workspace)
    raw = check_declared_tables(workspace, batch, TABLES)
    assert raw == check_declared_tables(workspace, batch, (TABLES[0],))
    assert len(raw) == 2 and emit_declared_tables(workspace, batch, TABLES) is batch
    assert sorted(gate_calls.values()) == [1, 1, 1]
    return registered, errors
'''

REGION_ADAPTER = '''
_original_gate = allow_row
region_gate_calls = {}
def allow_row(owner, row):
    key = (owner.ref, row.key)
    region_gate_calls[key] = region_gate_calls.get(key, 0) + 1
    if region_gate_calls[key] != 1:
        raise AssertionError("source relocation revalidated a row")
    return _original_gate(owner, row)
allow_row.otto_coordinate_independent = True

_original_views = register_views
def register_views(workspace):
    registered, errors = _original_views(workspace)
    batch = load_records(workspace)
    def region(name, note):
        def render(root):
            assert load_records(workspace) is batch and loads == table_loads == 1
            text = (root / "campaigns/tires.md").read_text(encoding="utf-8")
            start = f"<!-- block:{name}:start -->"
            end = f"<!-- block:{name}:end -->"
            before, rest = text.split(start)
            _, after = rest.split(end)
            row = next(row for _, row in batch.accepted_rows if row.key == note)
            # Even a renderer that captures the batch and displays a source
            # coordinate in an authored file must see the final provenance.
            return (before + start + f"\\nGenerated summary for {note}.\\n"
                    f"Final authored line: {row.source.line}\\nAnother generated line.\\n"
                    + end + after)
        return View(name, ("campaigns/tires.md",), "campaigns/tires.md",
                    render, region="block:" + name)
    # Deliberately register the source regions AFTER all projection targets.
    return registered + (region("overview", "valid"), region("dates-summary", "date-only")), errors
'''

DEPENDENCY_ADAPTER = '''
_original_gate = allow_row
dependency_gate_calls = {}
def allow_row(owner, row):
    key = (owner.ref, row.key)
    dependency_gate_calls[key] = dependency_gate_calls.get(key, 0) + 1
    if dependency_gate_calls[key] != 1:
        raise AssertionError("dependency settlement revalidated a row")
    return _original_gate(owner, row)
allow_row.otto_coordinate_independent = True

_original_views = register_views
def register_views(workspace):
    registered, errors = _original_views(workspace)
    def summary(root):
        return (root / "summary-source.md").read_text(encoding="utf-8")
    def overview(root):
        text = (root / "campaigns/tires.md").read_text(encoding="utf-8")
        start = "<!-- block:overview:start -->"
        end = "<!-- block:overview:end -->"
        before, rest = text.split(start)
        _, after = rest.split(end)
        # Read the actual generated whole-file target, not its raw input.
        body = (root / "summary.md").read_text(encoding="utf-8").split("\\n", 1)[1]
        return before + start + "\\n" + body + end + after
    summary_view = View("summary", ("summary-source.md",), "summary.md", summary)
    overview_view = View("overview", ("summary.md",), "campaigns/tires.md",
                         overview, region="block:overview")
    # The summary is registered late, but BEFORE its consuming source
    # region. Source-first ordering reverses that ordinary dependency.
    return registered + (summary_view, overview_view), errors
'''

HEADER = "| Issue | Channel | Date | State | Note |\n| --- | --- | --- | --- | --- |\n"
VALID = (
    "# Tires\n**Status:** Active\n\n## Critiques\n\n" + HEADER
    + "| #7 (critique) | scratch | 2026-01-01 | ready | valid |\n"
    + "| #10 | scratch | 2026-01-10 | draft | row-gated |\n"
    + "| #11 | scratch | 2026-01-11 | ready | local-gated |\n"
    + "\n## Owner gated\n\n" + HEADER
    + "| #12 | scratch | 2026-01-12 | ready | owner-gated |\n"
    + "\n## Dates\n\n| Date | Note |\n| --- | --- |\n"
    + "| 2026-01-02 | date-only |\n"
    + "\n## Validation only\n\n| Channel | Date | Note |\n| --- | --- | --- |\n"
    + "| scratch | 2026-01-03 | validation-only |\n"
)
REFUSED = "| #8 (critique), #9 (idea) | scratch | 2026-01-08 | ready | refused |\n"
INVALID = VALID.replace("| #10 |", REFUSED + "| #10 |", 1)
LEGACY = (VALID + "\n## Relationships\n\n| Relation | Target | Role |\n"
          "| --- | --- | --- |\n| raises | issue:owner/repo#77 | critique |\n")
STATEFUL = VALID.replace("| #11 |", "| #13 | scratch | 2026-01-13 | ready | outside-gated |\n| #11 |", 1)
REGION_SOURCE = VALID.replace("\n## Critiques", "\n<!-- block:overview:start -->\n<!-- block:overview:end -->\n\n## Critiques", 1).replace(
    "\n## Dates", "\n<!-- block:dates-summary:start -->\n<!-- block:dates-summary:end -->\n\n## Dates", 1)
TARGETS = ("edges.md", "accepted.md", "backlinks.md", "calendar.md")
ROW_PATH = "campaigns/tires.md"


def make_workspace(root, *, tables=True, grandfather=False):
    root.mkdir(parents=True, exist_ok=True)
    (root / "campaigns").mkdir()
    (root / "channels").mkdir()
    (root / "channels/scratch.md").write_text("# Scratch\n", encoding="utf-8")
    (root / ROW_PATH).write_text(VALID if tables else LEGACY, encoding="utf-8")
    (root / "workspace.py").write_text(ADAPTER, encoding="utf-8")
    configure(root, tables=tables, grandfather=grandfather)


def configure(root, *, tables=True, grandfather=False):
    keys = 'tables = "declared_tables"\n' if tables else ""
    if grandfather:
        keys += 'grandfather = "grandfather_boundary"\n'
    config = CONFIG.format(tables=keys)
    (root / "otto.toml").write_text(config, encoding="utf-8")
    return config


def plant_stateful_gate(root):
    (root / ROW_PATH).write_text(STATEFUL, encoding="utf-8")
    (root / "workspace.py").write_text(ADAPTER + STATEFUL_GATE, encoding="utf-8")
    inventory = {ROW_PATH: hashlib.sha256((root / ROW_PATH).read_bytes()).hexdigest()}
    (root / "inventory.json").write_text(json.dumps(inventory), encoding="utf-8")
    configure(root, grandfather=True)


def plant_source_regions(root):
    (root / ROW_PATH).write_text(REGION_SOURCE, encoding="utf-8")
    (root / "workspace.py").write_text(ADAPTER + REGION_ADAPTER, encoding="utf-8")


def plant_content_dependency(root, *, grow=False, reverse=False, other_shift=False,
                             captured_path=False, module_relative=False):
    # The stale and current bodies can have the same line count; a fix that
    # refreshes source renderers only when coordinates move misses this case.
    overview = ("<!-- block:overview:start -->\n"
                "<!-- Generated view: overview; sources: summary.md. Do not edit. -->\n"
                "old summary\n"
                "<!-- block:overview:end -->\n")
    initial = VALID.replace("\n## Critiques", "\n" + overview + "\n## Critiques", 1)
    if other_shift:
        initial = initial.replace("\n## Dates", "\n<!-- block:extra:start -->\n"
                                  "<!-- block:extra:end -->\n\n## Dates", 1)
    (root / ROW_PATH).write_text(initial, encoding="utf-8")
    (root / "summary.md").write_text(
        "<!-- Generated view: summary; sources: summary-source.md. Do not edit. -->\n"
        "old summary\n", encoding="utf-8")
    body = "current summary\n" + ("extra summary line\n" if grow else "")
    (root / "summary-source.md").write_text(body, encoding="utf-8")
    adapter = DEPENDENCY_ADAPTER
    if module_relative:
        adapter = "from pathlib import Path\n" + adapter
    if captured_path:
        anchor = "Path(__file__).parent" if module_relative else "workspace.root"
        adapter = adapter.replace("    def overview(root):",
                                  f'    summary_path = {anchor} / "summary.md"\n'
                                  "    def overview(root):")
        adapter = adapter.replace('(root / "summary.md").read_text',
                                  'summary_path.read_text')
    elif module_relative:
        adapter = adapter.replace('(root / "summary.md").read_text',
                                  '(Path(__file__).parent / "summary.md").read_text')
    if reverse:
        adapter = adapter.replace("(summary_view, overview_view)",
                                  "(overview_view, summary_view)")
    if other_shift:
        adapter += '''
_dependency_views = register_views
def register_views(workspace):
    registered, errors = _dependency_views(workspace)
    def extra(root):
        text = (root / "campaigns/tires.md").read_text(encoding="utf-8")
        start = "<!-- block:extra:start -->"
        end = "<!-- block:extra:end -->"
        before, rest = text.split(start)
        _, after = rest.split(end)
        return before + start + "\\nextra layout line\\n" + end + after
    return registered + (View("extra", ("otto.toml",), "campaigns/tires.md",
                              extra, region="block:extra"),), errors
'''
    (root / "workspace.py").write_text(ADAPTER + adapter, encoding="utf-8")
    return initial, body


def read_targets(root):
    return {name: (root / name).read_bytes() for name in TARGETS}


def workspace_bytes(root):
    return {path.relative_to(root).as_posix(): path.read_bytes()
            for path in root.rglob("*")
            if path.is_file() and ".git" not in path.relative_to(root).parts}


def row_line(content, fragment):
    return next(i for i, line in enumerate(content.splitlines(), 1) if fragment in line)


def diagnostic(content):
    return (f"ERROR declared-tables: {ROW_PATH}:{row_line(content, '| refused |')}: "
            "column 'Issue' role 'idea' disagrees with declared role 'critique'")



# R08–R16, R20–R21: use actual canonical selected objects, not raw equality.
OCCURRENCE_ADAPTER = '''
from dataclasses import replace
from otto.checks import check_declared_tables, emit_declared_tables
from otto.views import calendar_entries, grouped_backlinks
first = TABLES[0]
if MODE == "same":
    second = first
elif MODE == "different":
    second = replace(first, owner_emit_states=("Active", "Inactive"))
else:
    second = replace(first)
TABLES = (first, second) + TABLES[1:]
occurrence_calls = {}
def allow_row(owner, row):
    count = occurrence_calls.get(row.key, 0)
    occurrence_calls[row.key] = count + 1
    assert count < 2, "re-evaluated occurrence"
    return OUTCOMES[count] if row.key == "valid" else False
allow_row.otto_coordinate_independent = True

_occurrence_views = register_views
def register_views(workspace):
    registered, errors = _occurrence_views(workspace)
    batch = load_records(workspace)
    provider = workspace._declared_provider
    assert check_declared_tables(workspace, batch, TABLES) == []
    assert emit_declared_tables(workspace, batch, TABLES) is batch
    rows = tuple(row for ordinal, _, selected in provider._evaluation.located_tables
                 if ordinal < 2 for row in selected.rows)
    candidates = tuple(replace(row) for row in rows) + rows
    subject = RecordRef("channel", "scratch")
    refs = (RowReference("Channel", "channel"),)
    selected = tuple(row for row in rows if row.key == "valid")
    assert len(selected) == 2 and selected[0] is not selected[1]
    accepted_only = tuple(row for row, passed in zip(selected, OUTCOMES) if passed)
    refused_only = tuple(row for row, passed in zip(selected, OUTCOMES) if not passed)
    # Even the both-accepted case has canonical gate-refused objects.
    refused_only += tuple(row for row in rows if row.key == "local-gated")

    def selection_views(prefix, selection, expected_rows):
        def structured(root):
            served = load_records(workspace)
            groups = grouped_backlinks(served, subject, rows=selection, row_references=refs)
            backlinks = [entry.row for group in groups.values() for entry in group if entry.row]
            entries = calendar_entries(selection, batch=served, date_of=lambda row: row.cells["Date"])
            assert len(backlinks) == len(entries) == len(expected_rows)
            assert all(row is expected for row, expected in zip(backlinks, expected_rows))
            assert all(entry.row is expected for entry, expected in zip(entries, expected_rows))
            return "".join(f"{row.source.path}:{row.source.line}\\n" for row in backlinks)
        return (
            View(prefix + "structured", ("otto.toml",), prefix + "structured.md", structured),
            backlinks_view(workspace, prefix + "row-backlinks", prefix + "row-backlinks.md",
                           subject, rows=selection, row_references=refs),
            calendar_view(workspace, prefix + "row-calendar", prefix + "row-calendar.md",
                          rows=selection, date_column="Date"),
        )
    return (registered + selection_views("", candidates, accepted_only)
            + selection_views("accepted-only-", accepted_only, accepted_only)
            + selection_views("refused-only-", refused_only, ())), errors
'''

REGION_HELPER = '''
def region_view(path, name, body):
    def render(root):
        text = (root / path).read_text(encoding="utf-8")
        start = f"<!-- block:{name}:start -->"
        end = f"<!-- block:{name}:end -->"
        before, rest = text.split(start, 1)
        _, after = rest.split(end, 1)
        return before + start + "\\n" + body + "\\n" + end + after
    return View(name, ("otto.toml",), path, render, region="block:" + name)
'''

OCCURRENCE_REGIONS = '''
_moving_occurrence_views = register_views
def register_views(workspace):
    registered, errors = _moving_occurrence_views(workspace)
    extra = (region_view("campaigns/tires.md", "overview", "plain prose"),)
    if MOVEMENT == "multi":
        extra += (region_view("campaigns/tires.md", "dates-summary", "more prose"),
                  region_view("channels/scratch.md", "channel-region", "channel prose"))
    return registered + extra, errors
'''

OCCURRENCE_TARGETS = ("structured.md", "row-backlinks.md", "row-calendar.md")
OCCURRENCE_ACCEPTED_TARGETS = tuple("accepted-only-" + name for name in OCCURRENCE_TARGETS)
OCCURRENCE_REFUSED_TARGETS = tuple("refused-only-" + name for name in OCCURRENCE_TARGETS)


def plant_occurrences(root, mode, outcomes, movement="none"):
    initial = VALID
    code = ADAPTER + f"\nMODE = {mode!r}\nOUTCOMES = {outcomes!r}\n"
    code += OCCURRENCE_ADAPTER
    if movement != "none":
        initial = REGION_SOURCE
        if movement == "shrink":
            initial = initial.replace("<!-- block:overview:start -->\n",
                                      "<!-- block:overview:start -->\n" + "old prose\n" * 7)
        if movement == "multi":
            (root / "channels/scratch.md").write_text(
                "# Scratch\n<!-- block:channel-region:start -->\n"
                "<!-- block:channel-region:end -->\n**Category:** Channel\n", encoding="utf-8")
        code += f"\nMOVEMENT = {movement!r}\n" + REGION_HELPER + OCCURRENCE_REGIONS
    (root / ROW_PATH).write_text(initial, encoding="utf-8")
    (root / "workspace.py").write_text(code, encoding="utf-8")
    return initial


SEPARATE_DEPENDENCY = '''
from pathlib import Path
from functools import lru_cache
import os
@lru_cache(maxsize=None)
def captured_summary(root):
    if CACHED_DIR_FD:
        directory = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
        try:
            descriptor = os.open("summary.md", os.O_RDONLY, dir_fd=directory)
            with os.fdopen(descriptor, encoding="utf-8") as stream:
                return stream.read().split("\\n", 1)[1]
        finally:
            os.close(directory)
    return (root / "summary.md").read_text(encoding="utf-8").split("\\n", 1)[1]

if MODULE_CAPTURE:
    MODULE_SUMMARY = (Path(__file__).parent / "summary.md").read_text(
        encoding="utf-8").split("\\n", 1)[1]

_separate_views = register_views
def register_views(workspace):
    registered, errors = _separate_views(workspace)
    def summary(root):
        return (root / "summary-source.md").read_text(encoding="utf-8")
    if CACHED_CAPTURE:
        captured = captured_summary(workspace.root)
    elif CAPTURE:
        captured = (workspace.root / "summary.md").read_text(encoding="utf-8").split("\\n", 1)[1]
    def overview(root):
        if MODULE_CAPTURE:
            return MODULE_SUMMARY
        return captured if (CAPTURE or CACHED_CAPTURE) else (root / "summary.md").read_text(encoding="utf-8").split("\\n", 1)[1]
    summary_view = View("summary", ("summary-source.md",), "summary.md", summary)
    overview_view = View("overview", ("summary.md",), "overview.md", overview)
    extra = (overview_view, summary_view) if REVERSE else (summary_view, overview_view)
    if SHIFT:
        extra += (region_view("campaigns/tires.md", "overview-region", "layout prose"),)
    return registered + extra, errors
'''


def plant_separate_dependency(root, *, reverse=False, capture=False, missing=False,
                              grow=False, shift=False, module_capture=False,
                              cached_capture=False, cached_dir_fd=False):
    if not missing:
        (root / "summary.md").write_text(
            "<!-- Generated view: summary; sources: summary-source.md. Do not edit. -->\n"
            "old summary\n", encoding="utf-8")
    (root / "summary-source.md").write_text(
        "current summary\n" + ("extra line\n" if grow else ""), encoding="utf-8")
    if shift:
        (root / ROW_PATH).write_text(
            REGION_SOURCE.replace("block:overview:", "block:overview-region:"),
            encoding="utf-8")
    (root / "workspace.py").write_text(
        ADAPTER + REGION_HELPER
        + f"\nREVERSE={reverse!r}\nCAPTURE={capture!r}\nSHIFT={shift!r}\nMODULE_CAPTURE={module_capture!r}\n"
        + f"CACHED_CAPTURE={cached_capture!r}\nCACHED_DIR_FD={cached_dir_fd!r}\n"
        + SEPARATE_DEPENDENCY, encoding="utf-8")


COORDINATE_DEPENDENCY = '''
_coordinate_views = register_views
def register_views(workspace):
    registered, errors = _coordinate_views(workspace)
    batch = load_records(workspace)
    row = next(row for _, row in batch.accepted_rows if row.key == "valid")
    def summary(root):
        body = f"Final authored line: {row.source.line}\\n"
        if UNSTABLE and row.source.line != ORIGINAL:
            body += "extra coordinate-dependent line\\n"
        return body
    if CAPTURE:
        captured = (workspace.root / "coordinate.md").read_text(encoding="utf-8").split("\\n", 1)[1]
    def overview(root):
        text = (root / "campaigns/tires.md").read_text(encoding="utf-8")
        start, end = "<!-- block:overview:start -->", "<!-- block:overview:end -->"
        before, rest = text.split(start, 1)
        _, after = rest.split(end, 1)
        body = captured if CAPTURE else (root / "coordinate.md").read_text(encoding="utf-8").split("\\n", 1)[1]
        return before + start + "\\n" + body + end + after
    return registered + (
        View("coordinate", ("campaigns/tires.md",), "coordinate.md", summary),
        View("overview", ("coordinate.md",), "campaigns/tires.md", overview,
             region="block:overview"),
    ), errors
'''


def plant_coordinate_dependency(root, *, capture=False, unstable=False):
    (root / ROW_PATH).write_text(REGION_SOURCE, encoding="utf-8")
    old = row_line(REGION_SOURCE, "| valid |")
    (root / "coordinate.md").write_text(
        "<!-- Generated view: coordinate; sources: campaigns/tires.md. Do not edit. -->\n"
        f"Final authored line: {old}\n", encoding="utf-8")
    (root / "workspace.py").write_text(
        ADAPTER + f"\nORIGINAL={old}\nCAPTURE={capture!r}\nUNSTABLE={unstable!r}\n"
        + COORDINATE_DEPENDENCY, encoding="utf-8")


def append_adapter(root, code):
    path = root / "workspace.py"
    path.write_text(path.read_text(encoding="utf-8") + code, encoding="utf-8")


def plant_guard_region(root, initial, body, *, target=ROW_PATH):
    (root / target).write_text(initial, encoding="utf-8")
    append_adapter(root, REGION_HELPER + f"\nGUARD_PATH={target!r}\nGUARD_BODY={body!r}\n" + '''
_guard_views = register_views
def register_views(workspace):
    registered, errors = _guard_views(workspace)
    return registered + (region_view(GUARD_PATH, "guard", GUARD_BODY),), errors
''')


def plant_guard_case(root, case):
    start, end = "<!-- block:guard:start -->\n", "<!-- block:guard:end -->\n"
    if case == "heading-insert":
        initial = VALID.replace("# Tires\n", "# Tires\n" + start + "prose\n" + end, 1)
        plant_guard_region(root, initial, "## Generated boundary")
    elif case == "heading-remove":
        initial = VALID.replace("# Tires\n", "# Tires\n" + start + "## Old boundary\n" + end, 1)
        plant_guard_region(root, initial, "prose")
    elif case == "field":
        config = root / "otto.toml"
        config.write_text(config.read_text(encoding="utf-8").replace(
            'reader = "headers"\n[[record_kinds]]',
            'reader = "headers"\nfields = { Priority = {type="text"} }\n[[record_kinds]]', 1),
            encoding="utf-8")
        initial = VALID.replace("# Tires\n", "# Tires\n" + start + "prose\n" + end, 1)
        plant_guard_region(root, initial, "**Priority:** High")
    elif case == "relationship":
        initial = LEGACY.replace("## Relationships\n", start + "prose\n" + end
                                 + "## Relationships\n", 1)
        plant_guard_region(root, initial, "## Relationships")
    elif case == "tracked":
        initial = VALID.replace("## Critiques\n", start + "## Critiques\n", 1).replace(
            "\n## Owner gated", "\n" + end + "\n## Owner gated", 1)
        body = initial.split(start, 1)[1].split(end, 1)[0].replace("| valid |", "| changed |")
        plant_guard_region(root, initial, body.rstrip("\n"))
    elif case in ("crlf", "mixed"):
        plant_source_regions(root)
        data = (root / ROW_PATH).read_bytes()
        (root / ROW_PATH).write_bytes(data.replace(b"\n", b"\r\n", -1 if case == "crlf" else 3))
    elif case == "alias":
        alias = root / "channels/scratch.md"
        alias.unlink()
        (root / "physical.md").write_text("# Scratch\n" + start + "prose\n" + end,
                                           encoding="utf-8")
        alias.symlink_to("../physical.md")
        plant_guard_region(root, "# Scratch\n" + start + "prose\n" + end,
                           "new prose", target="physical.md")
    elif case == "new-source":
        append_adapter(root, '''
_new_views = register_views
def register_views(workspace):
    registered, errors = _new_views(workspace)
    return registered + (View("new-source", ("otto.toml",), "channels/generated.md",
                              lambda root: "# Generated\\n"),), errors
''')
    else:
        raise AssertionError(case)


def plant_coordinate_gate(root, *, moving, marker=None):
    if moving:
        plant_source_regions(root)
    append_coordinate_gate(root, marker=marker)


def append_coordinate_gate(root, *, marker=None):
    old = row_line((root / ROW_PATH).read_text(encoding="utf-8"), "| valid |")
    append_adapter(root, f"\nGATE_LINE={old}\n" + '''
coordinate_gate_calls = {}
def allow_row(owner, row):
    coordinate_gate_calls[row.key] = coordinate_gate_calls.get(row.key, 0) + 1
    assert coordinate_gate_calls[row.key] == 1
    return row.key == "valid" and row.source.line == GATE_LINE
''')
    if marker is not None:
        append_adapter(root, f"\nallow_row.otto_coordinate_independent = {marker!r}\n")


def plant_gate_dependency(root, *, grow, grandfather=False, captured_path=False,
                          module_relative=False):
    """The producer must run before the source-region consumer."""
    initial, body = plant_content_dependency(root, grow=grow, captured_path=captured_path,
                                             module_relative=module_relative)
    append_coordinate_gate(root)
    # Include both an existing would-be overwrite and absent generated files.
    (root / "edges.md").write_text("stale edge output\n", encoding="utf-8")
    if grandfather:
        (root / "inventory.json").write_text(json.dumps({
            ROW_PATH: hashlib.sha256(initial.encode("utf-8")).hexdigest()}),
            encoding="utf-8")
        configure(root, grandfather=True)
    return initial, body


def workspace_tree(root):
    """Also witness directory creation and symlink changes, not just files."""
    return {path.relative_to(root).as_posix():
            ("link", os.readlink(path)) if path.is_symlink() else
            ("dir",) if path.is_dir() else ("file", path.read_bytes())
            for path in root.rglob("*")
            if ".git" not in path.relative_to(root).parts}


def plant_initial_registration_refusal(root):
    plant_separate_dependency(root, capture=True, missing=True)
    (root / ROW_PATH).write_text(INVALID, encoding="utf-8")
    append_adapter(root, '''
_original_f3_gate = allow_row
f3_gate_calls = {}
def allow_row(owner, row):
    f3_gate_calls[row.key] = f3_gate_calls.get(row.key, 0) + 1
    assert f3_gate_calls[row.key] == 1
    return _original_f3_gate(owner, row)
allow_row.otto_coordinate_independent = True
''')


def plant_cached_registration(root, *, changed, directory_relative=False):
    plant_separate_dependency(root, cached_capture=True, cached_dir_fd=directory_relative)
    if not changed:
        (root / "summary-source.md").write_text("old summary\n", encoding="utf-8")
    append_adapter(root, '''
_original_n1_gate = allow_row
n1_gate_calls = {}
def allow_row(owner, row):
    n1_gate_calls[row.key] = n1_gate_calls.get(row.key, 0) + 1
    assert n1_gate_calls[row.key] == 1
    return _original_n1_gate(owner, row)
allow_row.otto_coordinate_independent = True
''')


def plant_late_settlement_refusal(root, *, grandfather=False, provisional=False,
                                  private=False):
    if private:
        # A nonmoving candidate can reach final-byte grandfather
        # reconsideration, then fail a retained-input witness. Its
        # diagnostics must not be published with the unchanged real tree.
        assert grandfather
        plant_gate_dependency(root, grow=False, captured_path=True)
        append_adapter(root, '''
from pathlib import Path
_old_summary = (Path(__file__).parent / "summary.md").read_text(encoding="utf-8")
''')
    elif provisional:
        plant_content_dependency(root, reverse=True, other_shift=True)
        # Place the independent growing region before the refused critique,
        # so the first pass certifies new diagnostic coordinates even
        # though the forward content dependency cannot settle.
        path = root / ROW_PATH
        extra = "\n<!-- block:extra:start -->\n<!-- block:extra:end -->\n"
        text = path.read_text(encoding="utf-8").replace(extra, "", 1)
        path.write_text(text.replace("\n## Critiques", extra + "\n## Critiques", 1),
                        encoding="utf-8")
    else:
        plant_coordinate_dependency(root, capture=False, unstable=True)
    path = root / ROW_PATH
    initial = path.read_text(encoding="utf-8").replace("| #10 |", REFUSED + "| #10 |", 1)
    path.write_text(initial, encoding="utf-8")
    append_adapter(root, '''
_original_n3_gate = allow_row
n3_gate_calls = {}
def allow_row(owner, row):
    n3_gate_calls[row.key] = n3_gate_calls.get(row.key, 0) + 1
    assert n3_gate_calls[row.key] == 1
    allowed = _original_n3_gate(owner, row)
    # The invalid role is refused by the evaluator, not by this gate.
    return allowed or row.key == "refused"
if getattr(_original_n3_gate, "otto_coordinate_independent", False) is True:
    allow_row.otto_coordinate_independent = True
''')
    if grandfather:
        (root / "inventory.json").write_text(json.dumps({
            ROW_PATH: hashlib.sha256(initial.encode("utf-8")).hexdigest()}),
            encoding="utf-8")
        configure(root, grandfather=True)
    return initial


def plant_raw_adapter_membership(root, *, case, marker):
    """Ordinary loader fixture, deliberately separate from declared Raises."""
    roles = {"single": ("primary",),
             "duplicate": ("primary", "primary"),
             "conflict": ("primary", "supporting")}[case]
    path = root / ROW_PATH
    authored = path.read_text(encoding="utf-8") + "\n## Adapter relationships\n\n"
    edges = []
    for ordinal, role in enumerate(roles):
        line = len(authored.splitlines()) + 1
        authored += f"- {role} tag scratch (entry {ordinal + 1})\n"
        # Test both the reserved value and the ordinary default on the
        # exact same otherwise valid authored occurrences.
        edges.append((role, line, marker if ordinal == len(roles) - 1 else False))
    path.write_text(authored, encoding="utf-8")
    config_path = root / "otto.toml"
    config = config_path.read_text(encoding="utf-8").replace(
        "[issues]\n", '[[relation_kinds]]\nname = "tags"\n'
        'sources = ["campaign"]\ntargets = ["channel"]\n'
        'roles = ["primary", "supporting"]\n[issues]\n', 1)
    config_path.write_text(config, encoding="utf-8")
    append_adapter(root, f"\nRAW_EDGES = {edges!r}\n" + '''
from otto.records import RelationshipRow

def read_records(workspace):
    global loads
    loads += 1
    return RecordBatch(relationships=tuple(
        RelationshipRow(RecordRef("campaign", "tires"), "tags",
                        RecordRef("channel", "scratch"), role,
                        "campaigns/tires.md", line, declared_membership=marker)
        for role, line, marker in RAW_EDGES))
''')
    source_line = row_line(config, 'records = "read_records"')
    last_line = edges[-1][1]
    reserved = (
        f"otto.toml:{source_line}: adapter export 'read_records' returned reserved "
        f"declared_membership marker at {ROW_PATH}:{last_line}; "
        "only validated declared-table emission may set it")
    ordinary_conflict = (
        f"{ROW_PATH}:{last_line}: {ROW_PATH}: duplicate or contradictory tags "
        "campaign:tires -> channel:scratch")
    return reserved, ordinary_conflict


class DeclaredFrontDoorTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="otto-ds8a-focused-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        make_workspace(self.root)

    def test_adapter_declaration_errors_are_located(self):
        config = (self.root / "otto.toml").read_text()
        adapter = self.root / "workspace.py"
        toml = self.root / "otto.toml"
        cases = [
            ("tables", 'tables = "x.y"', ADAPTER, "bare identifier"),
            ("tables", 'tables = "missing"', ADAPTER, "missing or not callable"),
            ("tables", 'tables = "bad"', ADAPTER + "\nbad = 4\n", "missing or not callable"),
            ("tables", 'tables = "bad"', ADAPTER + "\ndef bad(workspace): raise RuntimeError('broken factory')\n", "broken factory"),
            ("tables", 'tables = "bad"', ADAPTER + "\ndef bad(workspace): return []\n", "expected a tuple"),
            ("tables", 'tables = "bad"', ADAPTER + "\ndef bad(workspace): return (42,)\n", "expected a tuple"),
            ("grandfather", 'grandfather = "grandfather_boundary"', ADAPTER, "requires adapters.tables"),
            ("grandfather", 'tables = "declared_tables"\ngrandfather = "bad.name"', ADAPTER, "bare identifier"),
            ("grandfather", 'tables = "declared_tables"\ngrandfather = "missing"', ADAPTER, "missing or not callable"),
            ("grandfather", 'tables = "declared_tables"\ngrandfather = "bad"', ADAPTER + "\nbad = 4\n", "missing or not callable"),
            ("grandfather", 'tables = "declared_tables"\ngrandfather = "bad"', ADAPTER + "\ndef bad(workspace): raise RuntimeError('broken boundary')\n", "broken boundary"),
            ("grandfather", 'tables = "declared_tables"\ngrandfather = "bad"', ADAPTER + "\ndef bad(workspace): return {}\n", "expected a GrandfatherBoundary"),
            ("grandfather", 'tables = "declared_tables"\ngrandfather = "bad"', ADAPTER + "\ndef bad(workspace): return GrandfatherBoundary(workspace.root.parent, {})\n", "belongs to another workspace"),
        ]
        for key, registration, code, message in cases:
            with self.subTest(registration=registration, message=message):
                text = config.replace('tables = "declared_tables"', registration)
                toml.write_text(text, encoding="utf-8")
                adapter.write_text(code, encoding="utf-8")
                line = row_line(text, key + " =")
                for validate in (True, False):
                    with self.assertRaises(ValueError) as caught:
                        load_workspace(self.root, validate_registrations=validate)
                    self.assertTrue(str(caught.exception).startswith(f"otto.toml:{line}: "),
                                    str(caught.exception))
                    self.assertIn(message, str(caught.exception))

    def test_one_batch_and_accepted_row_inputs(self):
        (self.root / ROW_PATH).write_text(INVALID, encoding="utf-8")
        workspace = load_workspace(self.root)
        batch = load_records(workspace)
        self.assertIs(batch, load_records(workspace))
        self.assertEqual([r.key for _, r in batch.accepted_rows],
                         ["valid", "date-only", "validation-only"])
        self.assertEqual([(edge.target, edge.source_line) for edge in batch.relationships],
                         [(RecordRef("issue", "owner/repo#7"), row_line(INVALID, "| valid |"))])
        self.assertEqual(batch.external_refs, (RecordRef("issue", "owner/repo#7"),))
        self.assertEqual(workspace._declared_provider.findings(),
                         [diagnostic(INVALID).removeprefix("ERROR declared-tables: ")])
        registered, errors = views.load_views(workspace)
        self.assertEqual(errors, [])
        for view in registered:
            views.expected(view, self.root)
        self.assertEqual(workspace._module.loads, 1)
        self.assertEqual(workspace._module.table_loads, 1)
        # Even an explicitly supplied rejected or gated input cannot reach
        # the opted-in row projection. This raw selection is a negative test,
        # not how the ordinary registered view obtains its row inputs.
        owner = next(r for r in batch.records if r.ref.kind == "campaign")
        table = workspace._module.TABLES[0]
        raw = select_table(INVALID, owner=owner, table=table.name,
                           header=table.header, heading=table.heading,
                           key_column=table.key_column).rows
        grouped = views.grouped_backlinks(
            batch, RecordRef("channel", "scratch"), rows=raw,
            row_references=(views.RowReference("Channel", "channel"),))
        self.assertEqual(grouped, {})
        canonical = tuple(row for _, row in batch.accepted_rows)
        grouped = views.grouped_backlinks(
            batch, RecordRef("channel", "scratch"), rows=raw + canonical,
            row_references=(views.RowReference("Channel", "channel"),))
        self.assertEqual([entry.row.key for entry in grouped[owner.ref]],
                         ["valid", "validation-only"])
        calendar = views.calendar_view(workspace, "test", "test.md",
                                       rows=raw + canonical, date_column="Date")
        rendered = calendar.render(self.root)
        self.assertIn("2026-01-01", rendered)
        self.assertEqual(views.calendar_entries(raw, batch=batch,
                         date_of=lambda row: row.cells["Date"]), ())
        self.assertEqual([entry.raw for entry in views.calendar_entries(
            raw + canonical, batch=batch, date_of=lambda row: row.cells["Date"])],
            ["2026-01-01", "2026-01-02", "2026-01-03"])
        for day in ("08", "10", "11"):
            self.assertNotIn("2026-01-" + day, rendered)
        self.assertIs(batch, load_records(workspace))

    def test_structured_calendar_mixed_record_and_refused_rows(self):
        content = INVALID.replace("**Status:** Active\n", "**Status:** Active\n**Due:** 2026-01-01\n")
        content = content.replace("| #10 |",
            "| #14 | nonexistent | 2026-01-04 | ready | missing-channel |\n| #10 |", 1)
        (self.root / ROW_PATH).write_text(content, encoding="utf-8")
        workspace = load_workspace(self.root)
        batch = load_records(workspace)
        owner = next(r for r in batch.records if r.ref.kind == "campaign")
        table = workspace._module.TABLES[0]
        raw = select_table(content, owner=owner, table=table.name, header=table.header,
                           heading=table.heading, key_column=table.key_column).rows
        canonical = tuple(row for _, row in batch.accepted_rows)
        from otto.tables import LocatedRow
        mixed = views.calendar_entries((owner,) + raw + canonical, batch=batch,
            date_of=lambda item: item.cells["Date"] if isinstance(item, LocatedRow) else item.fields["Due"])
        self.assertIs(mixed[0].record, owner)
        self.assertEqual([entry.raw for entry in mixed],
                         ["2026-01-01", "2026-01-01", "2026-01-02", "2026-01-03"])
        self.assertEqual([entry.row.key for entry in mixed[1:]],
                         ["valid", "date-only", "validation-only"])
        record_calendar = views.calendar_view(workspace, "records", "records.md",
                                             kind="campaign", date_field="Due")
        self.assertIn("2026-01-01", record_calendar.render(self.root))
        self.assertNotIn("2026-01-04", views.calendar_view(workspace, "rows", "rows.md",
                         rows=raw + canonical, date_column="Date").render(self.root))
        self.assertEqual(workspace._module.loads, 1)

    def test_zero_edge_invalid_date_is_not_accepted(self):
        content = VALID.replace("| 2026-01-02 | date-only |",
                                "| 2026-01-02 | date-only |\n| 2026-02-31 | bad-date |")
        (self.root / ROW_PATH).write_text(content, encoding="utf-8")
        workspace = load_workspace(self.root)
        batch = load_records(workspace)
        self.assertEqual([r.key for _, r in batch.accepted_rows],
                         ["valid", "date-only", "validation-only"])
        findings = workspace._declared_provider.findings()
        self.assertEqual(len(findings), 1, findings)
        self.assertTrue(findings[0].startswith(
            f"{ROW_PATH}:{row_line(content, '| bad-date |')}: "), findings)
        registered, errors = views.load_views(workspace)
        self.assertEqual(errors, [])
        for view in registered:
            content = views.expected(view, self.root)
            self.assertNotIn("bad-date", content)
            self.assertNotIn("2026-02-31", content)
        self.assertEqual(workspace._module.loads, 1)

    def test_grandfather_uses_the_authoritative_gate_outcomes(self):
        plant_stateful_gate(self.root)
        for exempt in (True, False):
            with self.subTest(exempt=exempt):
                if not exempt:
                    (self.root / ROW_PATH).write_text(STATEFUL + "\n", encoding="utf-8")
                workspace = load_workspace(self.root)
                batch = load_records(workspace)
                provider = workspace._declared_provider
                self.assertEqual([r.key for _, r in batch.accepted_rows],
                                 ["valid", "date-only", "validation-only"])
                self.assertEqual([edge.target for edge in batch.relationships],
                                 [RecordRef("issue", "owner/repo#7")])
                self.assertEqual(batch.external_refs, (RecordRef("issue", "owner/repo#7"),))
                expected = ["workspace.py:1: first-pass outside gate refusal"]
                if not exempt:
                    expected.append(f"{ROW_PATH}:{row_line(STATEFUL, '| local-gated |')}: "
                                    "first-pass authored gate refusal")
                self.assertEqual(provider.findings(), expected)
                registered, errors = views.load_views(workspace)
                self.assertEqual(errors, [])
                for view in registered:
                    content = views.expected(view, self.root)
                    self.assertNotIn("outside-gated", content)
                    self.assertNotIn("local-gated", content)
                    self.assertNotIn("2026-01-13", content)
                self.assertEqual(provider.findings(), expected)
                from otto.checks import check_grandfathered_tables
                self.assertEqual(check_grandfathered_tables(
                    workspace, provider.tables, provider.boundary), expected)
                # The reviewer's existing scoped public entry point must
                # filter the same outcomes; it must not re-enter the gate.
                self.assertEqual(check_grandfathered_tables(
                    workspace, (workspace._module.TABLES[0],), provider.boundary), expected)
                self.assertIs(load_records(workspace), batch)
                self.assertEqual(workspace._module.loads, 1)
                self.assertEqual(sorted(workspace._module.gate_calls.values()), [1, 1, 1])

    def test_registered_explicit_check_and_emission_do_not_reenter_gate(self):
        from dataclasses import replace
        from otto.checks import (DeclaredTableSubsetError, check_declared_tables,
                                 emit_declared_tables)
        plant_stateful_gate(self.root)
        workspace = load_workspace(self.root)
        batch = load_records(workspace)
        provider = workspace._declared_provider
        expected = [f"{ROW_PATH}:{row_line(STATEFUL, '| local-gated |')}: "
                    "first-pass authored gate refusal",
                    "workspace.py:1: first-pass outside gate refusal"]
        # The public check reports raw validation findings, not waivers.
        expected = list(reversed(expected))
        for _ in range(2):
            self.assertEqual(check_declared_tables(workspace, batch, provider.tables), expected)
            self.assertEqual(check_declared_tables(workspace, batch, (provider.tables[0],)), expected)
            self.assertEqual(check_declared_tables(workspace, batch, ()), [])
            self.assertIs(emit_declared_tables(workspace, batch, provider.tables), batch)
        for requested in ((provider.tables[0],), (replace(provider.tables[0], name="unknown"),)):
            with self.assertRaises(DeclaredTableSubsetError):
                emit_declared_tables(workspace, batch, requested)
        with self.assertRaises(DeclaredTableSubsetError):
            check_declared_tables(workspace, replace(batch), provider.tables)
        self.assertEqual(sorted(workspace._module.gate_calls.values()), [1, 1, 1])
        self.assertEqual(workspace._module.loads, 1)

    def test_registered_check_factory_and_view_factory_share_explicit_outcomes(self):
        from otto.checks import workspace_registry, Context
        plant_stateful_gate(self.root)
        toml = self.root / "otto.toml"
        toml.write_text(toml.read_text(encoding="utf-8") +
                        '\n[checks]\nregister = "explicit_checks"\n', encoding="utf-8")
        append_adapter(self.root, '''
from otto.checks import Check, check_declared_tables, emit_declared_tables
def explicit_checks(workspace):
    batch = load_records(workspace)
    def run(context):
        assert check_declared_tables(workspace, batch, TABLES) == check_declared_tables(
            workspace, batch, (TABLES[0],))
        assert emit_declared_tables(workspace, batch, TABLES) is batch
        assert sorted(gate_calls.values()) == [1, 1, 1]
        return []
    return (Check("explicit", "always", "Explicit registered outcomes", run),)
''')
        workspace = load_workspace(self.root)
        registry = workspace_registry(workspace)
        explicit = next(check for check in registry if check.id == "explicit")
        self.assertEqual(explicit.run(Context(self.root)), [])
        self.assertEqual(workspace._module.loads, 1)

    def test_registered_subsets_filter_original_ordinals_and_reject_unknowns(self):
        from dataclasses import replace
        from otto.checks import (DeclaredTableSubsetError, GrandfatherBoundary,
                                 check_grandfathered_tables)
        plant_stateful_gate(self.root)
        content = STATEFUL.replace("| 2026-01-02 | date-only |",
                                   "| 2026-01-02 | date-only |\n| 2026-02-31 | bad-date |")
        (self.root / ROW_PATH).write_text(content, encoding="utf-8")
        workspace = load_workspace(self.root)
        provider = workspace._declared_provider
        batch = load_records(workspace)
        tables = provider.tables
        boundary = provider.boundary
        full = provider.findings()
        outside = "workspace.py:1: first-pass outside gate refusal"
        authored = f"{ROW_PATH}:{row_line(content, '| local-gated |')}: first-pass authored gate refusal"
        date = next(message for message in full if "2026-02-31" in message)
        self.assertEqual(full, [outside, authored, date])
        scoped = lambda requested, adoption=boundary: check_grandfathered_tables(
            workspace, requested, adoption)
        self.assertEqual(scoped((tables[0],)), [outside, authored])
        self.assertEqual(scoped((tables[2],)), [date])
        self.assertEqual(scoped((tables[2], tables[0])), [date, outside, authored])
        self.assertEqual(scoped((replace(tables[0]),)), [outside, authored])
        self.assertEqual(scoped(()), [])
        self.assertEqual(scoped(tables), full)
        adopted = GrandfatherBoundary(self.root, {
            ROW_PATH: hashlib.sha256(content.encode("utf-8")).hexdigest()})
        self.assertEqual(scoped((tables[0],), adopted), [outside])
        self.assertEqual(scoped((tables[2],), adopted), [])
        for requested in ((replace(tables[0], name="unsupported"),),
                          (tables[0], tables[0]), (object(),)):
            with self.subTest(requested=requested):
                with self.assertRaises(DeclaredTableSubsetError):
                    scoped(requested)
        self.assertIs(batch, load_records(workspace))
        self.assertEqual(workspace._module.loads, 1)
        self.assertEqual(sorted(workspace._module.gate_calls.values()), [1, 1, 1])

    def test_equal_registered_declarations_keep_distinct_occurrence_outcomes(self):
        from dataclasses import replace
        from otto.checks import DeclaredTableSubsetError, check_grandfathered_tables
        plant_stateful_gate(self.root)
        adapter = self.root / "workspace.py"
        adapter.write_text(adapter.read_text(encoding="utf-8") +
                           "\nfrom dataclasses import replace\nTABLES += (replace(TABLES[0]),)\n",
                           encoding="utf-8")
        workspace = load_workspace(self.root)
        provider = workspace._declared_provider
        batch = load_records(workspace)
        first, later = provider.tables[0], provider.tables[-1]
        self.assertEqual(first, later)
        self.assertIsNot(first, later)
        scoped = lambda requested: check_grandfathered_tables(
            workspace, requested, provider.boundary)
        outside = "workspace.py:1: first-pass outside gate refusal"
        repeated = "workspace.py:1: second gate call"
        self.assertEqual(scoped((first,)), [outside])
        self.assertEqual(scoped((later,)), [repeated] * 3)
        self.assertEqual(scoped((later, first)), [repeated] * 3 + [outside])
        self.assertEqual(scoped(provider.tables), [outside] + [repeated] * 3)
        with self.assertRaisesRegex(DeclaredTableSubsetError, "ambiguous"):
            scoped((replace(first),))
        self.assertEqual([edge.target for edge in batch.relationships],
                         [RecordRef("issue", "owner/repo#7")])
        self.assertEqual([row.key for _, row in batch.accepted_rows],
                         ["valid", "date-only", "validation-only"])
        self.assertEqual(sorted(workspace._module.gate_calls.values()), [2, 2, 2])
        self.assertEqual(workspace._module.loads, 1)

    def test_source_regions_relocate_without_reloading_or_revalidating(self):
        plant_source_regions(self.root)
        workspace = load_workspace(self.root)
        batch = load_records(workspace)
        registered, errors = views.load_views(workspace)
        self.assertEqual(errors, [])
        changed = views.sync(self.root, registered, workspace=workspace)
        self.assertEqual(changed, list(TARGETS) + [ROW_PATH])
        final = (self.root / ROW_PATH).read_text(encoding="utf-8")
        relocated = load_records(workspace)
        self.assertEqual(workspace._module.loads, 1)
        self.assertEqual(workspace._module.table_loads, 1)
        self.assertEqual(sorted(workspace._module.region_gate_calls.values()), [1, 1])
        self.assertEqual(batch.records, relocated.records)
        self.assertEqual([r.key for _, r in batch.accepted_rows],
                         [r.key for _, r in relocated.accepted_rows])
        for _, row in relocated.accepted_rows:
            self.assertEqual(row.source.line, row_line(final, "| " + row.key + " |"))
        self.assertEqual(relocated.relationships[0].source_line, row_line(final, "| valid |"))
        self.assertIn(f"Final authored line: {row_line(final, '| valid |')}\n", final)
        self.assertIn(f"Final authored line: {row_line(final, '| date-only |')}\n", final)
        fresh = load_workspace(self.root)
        declarations, errors = views.load_views(fresh)
        self.assertEqual(views.check_registered(fresh, declarations, errors), [])
        before = workspace_bytes(self.root)
        self.assertEqual(views.sync(self.root, declarations, workspace=fresh), [])
        self.assertEqual(workspace_bytes(self.root), before)

    def test_generated_source_change_reactivates_grandfathered_row_refusal(self):
        plant_source_regions(self.root)
        initial = REGION_SOURCE.replace("| #10 |", REFUSED + "| #10 |", 1)
        (self.root / ROW_PATH).write_text(initial, encoding="utf-8")
        (self.root / "inventory.json").write_text(json.dumps({
            ROW_PATH: hashlib.sha256(initial.encode("utf-8")).hexdigest()}), encoding="utf-8")
        configure(self.root, grandfather=True)
        workspace = load_workspace(self.root)
        provider = workspace._declared_provider
        self.assertEqual(provider.findings(), [])
        registered, errors = views.load_views(workspace)
        self.assertEqual(errors, [])
        self.assertEqual(views.sync(self.root, registered, workspace=workspace),
                         list(TARGETS) + [ROW_PATH])
        final = (self.root / ROW_PATH).read_text(encoding="utf-8")
        expected = diagnostic(final).removeprefix("ERROR declared-tables: ")
        self.assertEqual(provider.findings(), [expected])
        self.assertEqual(sorted(workspace._module.region_gate_calls.values()), [1, 1, 1])
        self.assertEqual(workspace._module.loads, 1)
        fresh = load_workspace(self.root)
        self.assertEqual(fresh._declared_provider.findings(), [expected])
        registered, errors = views.load_views(fresh)
        self.assertEqual(views.check_registered(fresh, registered, errors), [])
        before = workspace_bytes(self.root)
        self.assertEqual(views.sync(self.root, registered, workspace=fresh), [])
        self.assertEqual(workspace_bytes(self.root), before)

    def test_unresolved_table_source_is_not_rewritten_during_relocation(self):
        plant_source_regions(self.root)
        # A second exact header is an unresolved table selection, not a row
        # outcome that can be moved by guessing from its rendered diagnostics.
        initial = REGION_SOURCE.replace("| #10 |", "\n" + HEADER + "| #10 |", 1)
        (self.root / ROW_PATH).write_text(initial, encoding="utf-8")
        workspace = load_workspace(self.root)
        provider = workspace._declared_provider
        self.assertTrue(provider.findings())
        # Use a minimal region-only view so the fixture's normal overview
        # renderer need not assume a valid accepted critique.
        def render(root):
            text = (root / ROW_PATH).read_text(encoding="utf-8")
            return text.replace("<!-- block:overview:start -->\n",
                                "<!-- block:overview:start -->\nnew generated line\n")
        view = views.View("overview", ("otto.toml",), ROW_PATH, render,
                          region="block:overview")
        with self.assertRaisesRegex(ValueError, "cannot relocate an unresolved declared table"):
            views.sync(self.root, (view,), workspace=workspace)
        self.assertEqual((self.root / ROW_PATH).read_text(encoding="utf-8"), initial)

    def test_content_dependencies_keep_declaration_order_with_and_without_relocation(self):
        for grow in (False, True):
            with self.subTest(grow=grow):
                initial, body = plant_content_dependency(self.root, grow=grow)
                workspace = load_workspace(self.root)
                registered, errors = views.load_views(workspace)
                self.assertEqual(errors, [])
                self.assertEqual(views.sync(self.root, registered, workspace=workspace),
                                 list(TARGETS) + ["summary.md", ROW_PATH])
                final = (self.root / ROW_PATH).read_text(encoding="utf-8")
                self.assertIn(body, final)
                self.assertNotIn("old summary", final)
                self.assertEqual(row_line(final, "| valid |"),
                                 row_line(initial, "| valid |") + int(grow))
                batch = load_records(workspace)
                self.assertEqual(batch.relationships[0].source_line, row_line(final, "| valid |"))
                self.assertEqual(sorted(workspace._module.dependency_gate_calls.values()), [1, 1])
                self.assertEqual(workspace._module.loads, 1)
                fresh = load_workspace(self.root)
                registered, errors = views.load_views(fresh)
                self.assertEqual(views.check_registered(fresh, registered, errors), [])
                before = workspace_bytes(self.root)
                self.assertEqual(views.sync(self.root, registered, workspace=fresh), [])
                self.assertEqual(workspace_bytes(self.root), before)
                # Reset only the independent generated outputs for the next
                # first-generation assertion; the next fixture resets source.
                for target in TARGETS:
                    (self.root / target).unlink()

    def test_unsettled_forward_dependency_is_a_typed_refusal(self):
        for other_shift in (False, True):
            with self.subTest(other_shift=other_shift):
                plant_content_dependency(self.root, reverse=True, other_shift=other_shift)
                workspace = load_workspace(self.root)
                registered, errors = views.load_views(workspace)
                self.assertEqual(errors, [])
                # Ordinary order genuinely cannot consume the new summary.
                # Even an unrelated coordinate shift is not authority for
                # silently repairing it with an extra content pass.
                with self.assertRaisesRegex(views.ViewDependencyError,
                                            "overview: cannot settle .* in declaration order"):
                    views.sync(self.root, registered, workspace=workspace)
                self.assertEqual(workspace._module.loads, 1)
                self.assertEqual(sorted(workspace._module.dependency_gate_calls.values()), [1, 1])


    def settled(self, root, *, sync_without_workspace=False):
        workspace = load_workspace(root)
        registered, errors = views.load_views(workspace)
        self.assertEqual(errors, [])
        kwargs = {} if sync_without_workspace else {"workspace": workspace}
        changed = views.sync(root, registered, **kwargs)
        fresh = load_workspace(root)
        registry, errors = views.load_views(fresh)
        self.assertEqual(views.check_registered(fresh, registry, errors), [])
        before = workspace_bytes(root)
        self.assertEqual(views.sync(root, registry, workspace=fresh), [])
        self.assertEqual(workspace_bytes(root), before)
        return workspace, changed

    def test_occurrence_authority_all_orders_and_relocations(self):
        from dataclasses import replace
        from otto.checks import (DeclaredTableSubsetError, GrandfatherBoundary,
                                 check_declared_tables, check_grandfathered_tables)
        for mode in ("equal", "same", "different"):
            for outcomes in ((True, False), (False, True), (True, True)):
                for movement in ("none", "grow", "shrink", "multi"):
                    with self.subTest(mode=mode, outcomes=outcomes, movement=movement):
                        with tempfile.TemporaryDirectory() as directory:
                            root = Path(directory)
                            make_workspace(root)
                            initial = plant_occurrences(root, mode, outcomes, movement)
                            workspace, _ = self.settled(root, sync_without_workspace=True)
                            batch = load_records(workspace)
                            provider = workspace._declared_provider
                            selected = [next(row for row in table.rows if row.key == "valid")
                                        for ordinal, _, table in provider._evaluation.located_tables
                                        if ordinal < 2]
                            expected = [row for row, passed in zip(selected, outcomes) if passed]
                            actual = [row for _, row in batch.accepted_rows if row.key == "valid"]
                            self.assertEqual(len(actual), len(expected))
                            self.assertTrue(all(a is b for a, b in zip(actual, expected)))
                            self.assertEqual(workspace._module.occurrence_calls,
                                             {"valid": 2, "local-gated": 2})
                            self.assertEqual(workspace._module.loads, 1)
                            final = (root / ROW_PATH).read_text(encoding="utf-8")
                            line = row_line(final, "| valid |")
                            if movement == "shrink":
                                self.assertLess(line, row_line(initial, "| valid |"))
                            elif movement != "none":
                                self.assertGreater(line, row_line(initial, "| valid |"))
                            for _, row in batch.accepted_rows:
                                self.assertEqual(row.source.line, row_line(final, "| " + row.key + " |"))
                            if movement == "multi":
                                channel = next(r for r in batch.records if r.ref.kind == "channel")
                                self.assertEqual(channel.field_locations["Category"].line, row_line(
                                    (root / "channels/scratch.md").read_text(), "**Category:**"))
                            for name in OCCURRENCE_TARGETS + OCCURRENCE_ACCEPTED_TARGETS:
                                output = (root / name).read_text(encoding="utf-8")
                                self.assertEqual(output.count(f"{ROW_PATH}:{line}"), sum(outcomes))
                                self.assertNotIn("2026-01-10", output)
                                self.assertNotIn("2026-01-11", output)
                            for name in OCCURRENCE_REFUSED_TARGETS:
                                output = (root / name).read_text(encoding="utf-8")
                                self.assertEqual(output.split("\n", 1)[1], "")
                            # Reconstructed rows remain usable for the standalone
                            # sorter, but not for a batch-authorized row projection.
                            copies = tuple(replace(row) for row in selected)
                            self.assertEqual(len(views.calendar_entries(
                                copies, date_of=lambda r: r.cells["Date"])), 2)
                            self.assertEqual(views.calendar_entries(
                                copies, batch=batch, date_of=lambda r: r.cells["Date"]), ())
                            if mode == "same":
                                self.assertEqual(check_declared_tables(workspace, batch, provider.tables), [])
                                with self.assertRaisesRegex(DeclaredTableSubsetError, "ambiguous"):
                                    check_declared_tables(workspace, batch, (provider.tables[0],))
                                boundary = GrandfatherBoundary(root, {})
                                self.assertEqual(check_grandfathered_tables(
                                    workspace, provider.tables, boundary), [])
                                with self.assertRaisesRegex(DeclaredTableSubsetError, "ambiguous"):
                                    check_grandfathered_tables(workspace, (provider.tables[0],), boundary)

    def test_separate_targets_capture_missing_and_forward_dependencies(self):
        for reverse in (False, True):
            for capture in (False, True):
                for grow in (False, True):
                    for shift in (False, True):
                        with self.subTest(reverse=reverse, capture=capture, grow=grow, shift=shift):
                            with tempfile.TemporaryDirectory() as directory:
                                root = Path(directory)
                                make_workspace(root)
                                plant_separate_dependency(root, reverse=reverse, capture=capture,
                                                          grow=grow, shift=shift)
                                if reverse or capture:
                                    workspace = load_workspace(root)
                                    registry, errors = views.load_views(workspace)
                                    self.assertEqual(errors, [])
                                    with self.assertRaises(views.ViewDependencyError):
                                        views.sync(root, registry)
                                    self.assertEqual(workspace._module.loads, 1)
                                else:
                                    self.settled(root, sync_without_workspace=True)
                                    self.assertIn("current summary", (root / "overview.md").read_text())
        for reverse in (False, True):
            with self.subTest(missing=True, reverse=reverse):
                with tempfile.TemporaryDirectory() as directory:
                    root = Path(directory)
                    make_workspace(root)
                    plant_separate_dependency(root, reverse=reverse, missing=True)
                    if reverse:
                        workspace = load_workspace(root)
                        registry, errors = views.load_views(workspace)
                        self.assertEqual(errors, [])
                        with self.assertRaisesRegex(views.ViewDependencyError, "missing dependency"):
                            views.sync(root, registry)
                    else:
                        self.settled(root)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            make_workspace(root)
            plant_separate_dependency(root, capture=True, missing=True)
            with self.assertRaises(views.ViewDependencyError):
                views.load_views(load_workspace(root))

    def test_coordinate_dependent_summary_and_final_witness(self):
        for capture, unstable in ((False, False), (True, False), (False, True)):
            with self.subTest(capture=capture, unstable=unstable):
                with tempfile.TemporaryDirectory() as directory:
                    root = Path(directory)
                    make_workspace(root)
                    plant_coordinate_dependency(root, capture=capture, unstable=unstable)
                    if capture or unstable:
                        workspace = load_workspace(root)
                        registry, errors = views.load_views(workspace)
                        self.assertEqual(errors, [])
                        with self.assertRaises(views.ViewDependencyError):
                            views.sync(root, registry)
                        self.assertEqual(workspace._module.loads, 1)
                    else:
                        self.settled(root)
                        final = (root / ROW_PATH).read_text(encoding="utf-8")
                        self.assertIn(f"Final authored line: {row_line(final, '| valid |')}\n", final)

    def test_source_semantics_membership_and_exact_byte_refusals(self):
        for case in ("heading-insert", "heading-remove", "field", "relationship",
                     "tracked", "alias", "new-source", "crlf", "mixed"):
            with self.subTest(case=case):
                with tempfile.TemporaryDirectory() as directory:
                    root = Path(directory)
                    make_workspace(root)
                    plant_guard_case(root, case)
                    target = root / ("physical.md" if case == "alias" else ROW_PATH)
                    before = target.read_bytes()
                    workspace = load_workspace(root)
                    registry, errors = views.load_views(workspace)
                    self.assertEqual(errors, [])
                    with self.assertRaisesRegex(ValueError, {
                        "tracked": "would change an authored occurrence",
                        "alias": "aliases an authored source",
                        "new-source": "source membership",
                        "crlf": "outside-region bytes",
                        "mixed": "outside-region bytes",
                    }.get(case, "authored source semantics")):
                        views.sync(root, registry)
                    self.assertEqual(target.read_bytes(), before)
                    self.assertFalse((root / "channels/generated.md").exists())
                    self.assertEqual(workspace._module.loads, 1)
        # A genuinely separate new destination remains supported.
        self.settled(self.root)

    def test_coordinate_sensitive_gate_moving_and_nonmoving(self):
        from otto.ids import LocatedError
        for moving in (False, True):
            for marker in (None, False, "true"):
                with self.subTest(moving=moving, marker=marker):
                    with tempfile.TemporaryDirectory() as directory:
                        root = Path(directory)
                        make_workspace(root)
                        plant_coordinate_gate(root, moving=moving, marker=marker)
                        if not moving:
                            workspace, _ = self.settled(root)
                        else:
                            (root / "edges.md").write_text("old output\n", encoding="utf-8")
                            before = workspace_tree(root)
                            workspace = load_workspace(root)
                            registry, errors = views.load_views(workspace)
                            self.assertEqual(errors, [])
                            with self.assertRaisesRegex(LocatedError,
                                                        "otto_coordinate_independent=True"):
                                views.sync(root, registry)
                            self.assertEqual(workspace_tree(root), before)
                        self.assertEqual(workspace._module.coordinate_gate_calls,
                                         {"valid": 1, "local-gated": 1})
                        self.assertEqual(workspace._module.loads, 1)
        # The marked, stateful region gate must still run once, even though
        # final coordinates move and registration is witnessed again.
        plant_source_regions(self.root)
        workspace, _ = self.settled(self.root)
        self.assertEqual(sorted(workspace._module.region_gate_calls.values()), [1, 1])

    def test_gate_sensitive_ordered_source_layout_prepublication(self):
        from otto.ids import LocatedError
        for grandfather in (False, True):
            for grow in (False, True):
                with self.subTest(grandfather=grandfather, grow=grow):
                    with tempfile.TemporaryDirectory() as directory:
                        root = Path(directory)
                        make_workspace(root)
                        initial, body = plant_gate_dependency(root, grow=grow,
                                                             grandfather=grandfather)
                        before = workspace_tree(root)
                        if grow:
                            workspace = load_workspace(root)
                            registry, errors = views.load_views(workspace)
                            self.assertEqual(errors, [])
                            with self.assertRaisesRegex(LocatedError, "otto_coordinate_independent=True"):
                                views.sync(root, registry)
                            self.assertEqual(workspace_tree(root), before)
                        else:
                            workspace, _ = self.settled(root)
                            final = (root / ROW_PATH).read_text(encoding="utf-8")
                            self.assertIn(body, final)
                            self.assertEqual(row_line(final, "| valid |"),
                                             row_line(initial, "| valid |"))
                            self.assertEqual(workspace._declared_provider.findings(), [])
                        self.assertEqual(workspace.root, root.resolve())
                        self.assertEqual(workspace._module.loads, 1)
                        self.assertEqual(workspace._module.table_loads, 1)
                        self.assertEqual(workspace._module.coordinate_gate_calls,
                                         {"valid": 1, "local-gated": 1})

    def test_module_captured_dependency_same_process(self):
        for capture, changed in ((False, True), (True, True), (True, False)):
            with self.subTest(capture=capture, changed=changed):
                with tempfile.TemporaryDirectory() as directory:
                    root = Path(directory)
                    make_workspace(root)
                    plant_separate_dependency(root, module_capture=capture)
                    if not changed:
                        (root / "summary-source.md").write_text("old summary\n", encoding="utf-8")
                    workspace = load_workspace(root)
                    module = workspace._module
                    batch = load_records(workspace)
                    registry, errors = views.load_views(workspace)
                    self.assertEqual(errors, [])
                    if capture and changed:
                        with self.assertRaisesRegex(views.ViewDependencyError,
                                                    r"summary\.md: cannot settle .*adapter initialization.*captured input changed"):
                            views.sync(root, registry)
                        self.assertIn("current summary", (root / "summary.md").read_text())
                        self.assertIn("old summary", (root / "overview.md").read_text())
                    else:
                        views.sync(root, registry)
                        expected = "current summary" if changed else "old summary"
                        self.assertIn(expected, (root / "overview.md").read_text())
                        self.assertIs(load_records(workspace), batch)
                        self.assertEqual(views.check_registered(workspace, registry, errors), [])
                        before = workspace_tree(root)
                        self.assertEqual(views.sync(root, registry), [])
                        self.assertEqual(workspace_tree(root), before)
                    # In particular the successful producer/consumer witness
                    # did not reload a module, record loader or gate.
                    self.assertIs(workspace._module, module)
                    self.assertEqual(module.loads, 1)
                    self.assertEqual(module.table_loads, 1)

    def test_initial_registration_cached_input_witness(self):
        for changed in (False, True):
            with self.subTest(changed=changed):
                with tempfile.TemporaryDirectory() as directory:
                    root = Path(directory)
                    make_workspace(root)
                    plant_cached_registration(root, changed=changed)
                    workspace = load_workspace(root)
                    module = workspace._module
                    # The first registration performs the canonical identity
                    # load AND caches the generated dependency's actual bytes.
                    registry, errors = views.load_views(workspace)
                    self.assertEqual(errors, [])
                    batch = load_records(workspace)
                    self.assertEqual(module.captured_summary.cache_info().misses, 1)
                    self.assertEqual(module.captured_summary.cache_info().hits, 0)
                    self.assertNotIn("summary.md", workspace._adapter_input_reads)
                    self.assertIn("summary.md", workspace._registration_input_reads)
                    self.assertNotIn(ROW_PATH, workspace._registration_input_reads)
                    if changed:
                        with self.assertRaisesRegex(views.ViewDependencyError,
                                                    r"summary\.md: cannot settle .*registration inputs.*captured input changed"):
                            views.sync(root, registry)
                        self.assertIn("current summary", (root / "summary.md").read_text())
                        self.assertIn("old summary", (root / "overview.md").read_text())
                        fresh = load_workspace(root)
                        fresh_registry, errors = views.load_views(fresh)
                        self.assertTrue(views.check_registered(fresh, fresh_registry, errors))
                    else:
                        views.sync(root, registry)
                        self.assertIn("old summary", (root / "overview.md").read_text())
                        self.assertIs(load_records(workspace), batch)
                        before = workspace_tree(root)
                        self.assertEqual(views.sync(root, registry), [])
                        self.assertEqual(workspace_tree(root), before)
                        fresh = load_workspace(root)
                        fresh_registry, errors = views.load_views(fresh)
                        self.assertEqual(views.check_registered(fresh, fresh_registry, errors), [])
                    # Re-registration actually hit the retained cache; no
                    # per-registration module/identity reload masks this case.
                    self.assertGreaterEqual(module.captured_summary.cache_info().hits, 1)
                    self.assertEqual(module.captured_summary.cache_info().misses, 1)
                    self.assertIs(workspace._module, module)
                    self.assertEqual(module.loads, 1)
                    self.assertEqual(module.table_loads, 1)
                    self.assertEqual(module.n1_gate_calls, {"valid": 1, "local-gated": 1})

    def test_directory_relative_registration_cache_nested(self):
        # The repository cwd also has a file with the same relative name;
        # that decoy is not the selected workspace's descriptor-relative input.
        for changed in (False, True):
            with self.subTest(changed=changed):
                with tempfile.TemporaryDirectory() as directory:
                    repo = Path(directory).resolve()
                    root = repo / "work" / "nested"
                    make_workspace(root)
                    plant_cached_registration(root, changed=changed, directory_relative=True)
                    (repo / "summary.md").write_text("decoy\n", encoding="utf-8")
                    original_digest = hashlib.sha256((root / "summary.md").read_bytes()).hexdigest()
                    original_cwd = Path.cwd()
                    native_open = os.open
                    try:
                        os.chdir(repo)
                        workspace = load_workspace(root)
                        module = workspace._module
                        registry, errors = views.load_views(workspace)
                        self.assertEqual(errors, [])
                        batch = load_records(workspace)
                        self.assertEqual(workspace._registration_input_reads["summary.md"],
                                         frozenset({original_digest}))
                        self.assertIs(os.open, native_open)
                        self.assertEqual(module.captured_summary.cache_info().misses, 1)
                        if changed:
                            with self.assertRaisesRegex(views.ViewDependencyError,
                                                        r"summary\.md: cannot settle .*registration inputs"):
                                views.sync(root, registry)
                            self.assertIn("current summary", (root / "summary.md").read_text())
                            self.assertIn("old summary", (root / "overview.md").read_text())
                            fresh = load_workspace(root)
                            fresh_registry, errors = views.load_views(fresh)
                            self.assertTrue(views.check_registered(fresh, fresh_registry, errors))
                            # Fresh registration witnesses Current, repairs the
                            # refused stale overview and then settles exactly.
                            views.sync(root, fresh_registry)
                            self.assertIn("current summary", (root / "overview.md").read_text())
                        else:
                            views.sync(root, registry)
                            self.assertIs(load_records(workspace), batch)
                            self.assertIn("old summary", (root / "overview.md").read_text())
                        checked = load_workspace(root)
                        checked_registry, errors = views.load_views(checked)
                        self.assertEqual(views.check_registered(checked, checked_registry, errors), [])
                        before = workspace_tree(root)
                        self.assertEqual(views.sync(root, checked_registry), [])
                        self.assertEqual(workspace_tree(root), before)
                        self.assertEqual((repo / "summary.md").read_text(), "decoy\n")
                        self.assertGreaterEqual(module.captured_summary.cache_info().hits, 1)
                        self.assertEqual(module.captured_summary.cache_info().misses, 1)
                        self.assertIs(workspace._module, module)
                        self.assertEqual(module.loads, 1)
                        self.assertEqual(module.table_loads, 1)
                        self.assertEqual(module.n1_gate_calls, {"valid": 1, "local-gated": 1})
                        self.assertIs(os.open, native_open)
                    finally:
                        os.chdir(original_cwd)

    def test_unwitnessed_relative_os_open_refuses_provenance(self):
        import fcntl
        import sys
        from unittest.mock import patch
        from otto.core.inputs import (capture_workspace_inputs, _directory_open_origin,
                                      InputReadProvenanceError)
        root = self.root
        (root / "summary.md").write_text("old\n", encoding="utf-8")
        saved_open = os.open
        directory = saved_open(root, os.O_RDONLY | os.O_DIRECTORY)
        try:
            self.assertEqual(_directory_open_origin(directory), root.resolve())
            with self.assertRaises(InputReadProvenanceError):
                _directory_open_origin(-1)
            regular = saved_open(root / "summary.md", os.O_RDONLY)
            try:
                with self.assertRaises(InputReadProvenanceError):
                    _directory_open_origin(regular)
            finally:
                os.close(regular)

            # Exercise the Darwin pathname result independently of the
            # presence of descriptor symlinks on the test host. A correct
            # kernel-reported path must match the open directory's identity.
            wrong = root / "other-directory"
            wrong.mkdir()
            resolve = Path.resolve
            descriptor_paths = {Path("/proc/self/fd") / str(directory),
                                Path("/dev/fd") / str(directory)}

            def without_fd_links(path, *args, **kwargs):
                if path in descriptor_paths:
                    raise FileNotFoundError(path)
                return resolve(path, *args, **kwargs)

            def path_reply(path):
                return os.fsencode(path).ljust(1024, b"\0")

            with patch.object(sys, "platform", "darwin"), \
                    patch.object(fcntl, "F_GETPATH", 50, create=True), \
                    patch.object(fcntl, "fcntl") as getpath, \
                    patch.object(Path, "resolve", without_fd_links):
                getpath.return_value = path_reply(root.resolve())
                self.assertEqual(_directory_open_origin(directory), root.resolve())
                getpath.assert_called_once_with(directory, fcntl.F_GETPATH, b"\0" * 1024)
                for unproved in (path_reply(wrong.resolve()), b"relative\0",
                                 b"\0" * 1024, b"x" * 1024):
                    with self.subTest(unproved=unproved[:32]):
                        getpath.return_value = unproved
                        with self.assertRaises(InputReadProvenanceError):
                            _directory_open_origin(directory)
                getpath.side_effect = OSError("descriptor path unavailable")
                with self.assertRaises(InputReadProvenanceError):
                    _directory_open_origin(directory)

            with capture_workspace_inputs(root):
                # The pre-existing alias omits the companion origin. Its
                # audit event must not silently guess the process cwd.
                with self.assertRaisesRegex(InputReadProvenanceError,
                                            "cannot establish directory-relative input read provenance"):
                    saved_open("summary.md", os.O_RDONLY, dir_fd=directory)
            self.assertIs(os.open, saved_open)
        finally:
            os.close(directory)

    def test_private_layout_live_module_relative_path(self):
        from otto.ids import LocatedError
        for grandfather in (False, True):
            for captured_path in (False, True):
                for grow in (False, True):
                    with self.subTest(grandfather=grandfather, captured_path=captured_path, grow=grow):
                        with tempfile.TemporaryDirectory() as directory:
                            root = Path(directory)
                            make_workspace(root)
                            initial, body = plant_gate_dependency(
                                root, grow=grow, grandfather=grandfather,
                                captured_path=captured_path, module_relative=True)
                            before = workspace_tree(root)
                            workspace = load_workspace(root)
                            module = workspace._module
                            original_file = module.__file__
                            registry, errors = views.load_views(workspace)
                            self.assertEqual(errors, [])
                            batch = load_records(workspace)
                            if grow:
                                with self.assertRaisesRegex(LocatedError,
                                                            "otto_coordinate_independent=True"):
                                    views.sync(root, registry)
                                self.assertEqual(workspace_tree(root), before)
                            else:
                                views.sync(root, registry)
                                final = (root / ROW_PATH).read_text(encoding="utf-8")
                                self.assertIn(body, final)
                                self.assertIn(body, (root / "summary.md").read_text())
                                self.assertNotIn("old summary", final)
                                self.assertEqual(row_line(final, "| valid |"),
                                                 row_line(initial, "| valid |"))
                                self.assertIs(load_records(workspace), batch)
                                self.assertEqual(workspace._declared_provider.findings(), [])
                                fresh = load_workspace(root)
                                fresh_registry, errors = views.load_views(fresh)
                                self.assertEqual(views.check_registered(fresh, fresh_registry, errors), [])
                                settled = workspace_tree(root)
                                self.assertEqual(views.sync(root, fresh_registry), [])
                                self.assertEqual(workspace_tree(root), settled)
                            self.assertIs(workspace._module, module)
                            self.assertEqual(module.__file__, original_file)
                            self.assertEqual(workspace.root, root.resolve())
                            self.assertEqual(module.loads, 1)
                            self.assertEqual(module.table_loads, 1)
                            self.assertEqual(module.coordinate_gate_calls,
                                             {"valid": 1, "local-gated": 1})

    def test_private_layout_live_captured_path(self):
        from otto.ids import LocatedError
        for grandfather in (False, True):
            for grow in (False, True):
                with self.subTest(grandfather=grandfather, grow=grow):
                    with tempfile.TemporaryDirectory() as directory:
                        root = Path(directory)
                        make_workspace(root)
                        initial, body = plant_gate_dependency(
                            root, grow=grow, grandfather=grandfather, captured_path=True)
                        before = workspace_tree(root)
                        workspace = load_workspace(root)
                        module = workspace._module
                        registry, errors = views.load_views(workspace)
                        self.assertEqual(errors, [])
                        batch = load_records(workspace)
                        if grow:
                            with self.assertRaisesRegex(LocatedError, "otto_coordinate_independent=True"):
                                views.sync(root, registry)
                            self.assertEqual(workspace_tree(root), before)
                        else:
                            views.sync(root, registry)
                            final = (root / ROW_PATH).read_text(encoding="utf-8")
                            self.assertIn(body, final)
                            self.assertIn(body, (root / "summary.md").read_text(encoding="utf-8"))
                            self.assertNotIn("old summary", final)
                            self.assertEqual(row_line(final, "| valid |"),
                                             row_line(initial, "| valid |"))
                            self.assertIs(load_records(workspace), batch)
                            self.assertEqual(workspace._declared_provider.findings(), [])
                            fresh = load_workspace(root)
                            fresh_registry, errors = views.load_views(fresh)
                            self.assertEqual(views.check_registered(fresh, fresh_registry, errors), [])
                            settled = workspace_tree(root)
                            self.assertEqual(views.sync(root, fresh_registry), [])
                            self.assertEqual(workspace_tree(root), settled)
                        self.assertIs(workspace._module, module)
                        self.assertEqual(workspace.root, root.resolve())
                        self.assertEqual(module.loads, 1)
                        self.assertEqual(module.table_loads, 1)
                        self.assertEqual(module.coordinate_gate_calls,
                                         {"valid": 1, "local-gated": 1})

    def test_late_refusal_uses_latest_certified_diagnostics(self):
        from argparse import Namespace
        from otto.cli import _dispatch
        for grandfather in (False, True):
            for provisional in (False, True):
                with self.subTest(grandfather=grandfather, provisional=provisional):
                    with tempfile.TemporaryDirectory() as directory:
                        root = Path(directory)
                        make_workspace(root)
                        initial = plant_late_settlement_refusal(
                            root, grandfather=grandfather, provisional=provisional)
                        workspace = load_workspace(root)
                        provider = workspace._declared_provider
                        initial_finding = diagnostic(initial).removeprefix("ERROR declared-tables: ")
                        self.assertEqual(provider.findings(), [] if grandfather else [initial_finding])
                        output = io.StringIO()
                        with redirect_stdout(output):
                            with self.assertRaises(views.ViewDependencyError):
                                _dispatch(Namespace(command="views"), workspace)
                        final = (root / ROW_PATH).read_text(encoding="utf-8")
                        expected = diagnostic(final)
                        self.assertNotEqual(expected, diagnostic(initial))
                        self.assertEqual(output.getvalue().splitlines(), [expected])
                        self.assertEqual(provider.certified_findings(),
                                         (expected.removeprefix("ERROR declared-tables: "),))
                        self.assertEqual(workspace._module.loads, 1)
                        self.assertEqual(workspace._module.table_loads, 1)
                        self.assertEqual(workspace._module.n3_gate_calls,
                                         {"valid": 1, "refused": 1, "local-gated": 1})
                        with self.assertRaises(views.ViewDependencyError):
                            load_records(workspace)
                        fresh = load_workspace(root)
                        self.assertEqual(fresh._declared_provider.findings(),
                                         [expected.removeprefix("ERROR declared-tables: ")])
                        for name in TARGETS:
                            if (root / name).exists():
                                self.assertNotIn("refused", (root / name).read_text(encoding="utf-8"))

    def test_private_refusal_does_not_publish_candidate_diagnostics(self):
        from argparse import Namespace
        from otto.cli import _dispatch
        initial = plant_late_settlement_refusal(self.root, grandfather=True, private=True)
        workspace = load_workspace(self.root)
        provider = workspace._declared_provider
        self.assertEqual(provider.findings(), [])
        self.assertEqual(provider._evaluation.errors,
                         [diagnostic(initial).removeprefix("ERROR declared-tables: ")])
        before = workspace_tree(self.root)
        output = io.StringIO()
        with redirect_stdout(output):
            with self.assertRaisesRegex(views.ViewDependencyError, "captured input changed"):
                _dispatch(Namespace(command="views"), workspace)
        self.assertEqual(output.getvalue(), "")
        self.assertEqual(provider.certified_findings(), ())
        self.assertEqual(workspace_tree(self.root), before)
        self.assertEqual(workspace._module.loads, 1)
        self.assertEqual(workspace._module.n3_gate_calls,
                         {"valid": 1, "refused": 1, "local-gated": 1})

    def test_initial_registration_refusal_retains_authoritative_diagnostic(self):
        from argparse import Namespace
        from otto.cli import _dispatch
        plant_initial_registration_refusal(self.root)
        workspace = load_workspace(self.root)
        before = workspace_tree(self.root)
        output = io.StringIO()
        with redirect_stdout(output):
            with self.assertRaises(views.ViewDependencyError):
                _dispatch(Namespace(command="views"), workspace)
        self.assertIn(diagnostic(INVALID), output.getvalue().splitlines())
        self.assertEqual(workspace_tree(self.root), before)
        self.assertEqual(workspace._module.loads, 1)
        self.assertEqual(workspace._module.table_loads, 1)
        self.assertEqual(workspace._module.f3_gate_calls,
                         {"valid": 1, "refused": 1, "local-gated": 1})
        self.assertEqual(workspace._declared_provider.findings(),
                         [diagnostic(INVALID).removeprefix("ERROR declared-tables: ")])
        self.assertEqual(workspace._module.f3_gate_calls,
                         {"valid": 1, "refused": 1, "local-gated": 1})

    def test_relocation_retains_grandfather_subset_and_alternate_boundary(self):
        from otto.checks import GrandfatherBoundary, check_grandfathered_tables
        plant_source_regions(self.root)
        initial = REGION_SOURCE.replace("| #10 |", REFUSED + "| #10 |", 1)
        (self.root / ROW_PATH).write_text(initial, encoding="utf-8")
        (self.root / "inventory.json").write_text(json.dumps({
            ROW_PATH: hashlib.sha256(initial.encode("utf-8")).hexdigest()}), encoding="utf-8")
        configure(self.root, grandfather=True)
        append_adapter(self.root, '''
from otto.checks import check_grandfathered_tables
_subsets_in_view_factory = register_views
def register_views(workspace):
    registered, errors = _subsets_in_view_factory(workspace)
    provider = workspace._declared_provider
    boundary = provider.boundary
    assert check_grandfathered_tables(workspace, (TABLES[0],), boundary) == provider.findings()
    return registered, errors
''')
        workspace = load_workspace(self.root)
        provider = workspace._declared_provider
        registry, errors = views.load_views(workspace)
        self.assertEqual(errors, [])
        views.sync(self.root, registry)
        final = (self.root / ROW_PATH).read_text(encoding="utf-8")
        expected = diagnostic(final).removeprefix("ERROR declared-tables: ")
        self.assertEqual(check_grandfathered_tables(
            workspace, (provider.tables[0],), provider.boundary), [expected])
        adopted = GrandfatherBoundary(self.root, {
            ROW_PATH: hashlib.sha256(final.encode("utf-8")).hexdigest()})
        self.assertEqual(check_grandfathered_tables(
            workspace, (provider.tables[0],), adopted), [])
        self.assertEqual(sorted(workspace._module.region_gate_calls.values()), [1, 1, 1])
        self.assertEqual(workspace._module.loads, 1)

    def test_equal_declaration_grandfather_outcomes_survive_moving_source(self):
        from otto.checks import GrandfatherBoundary, check_grandfathered_tables
        plant_source_regions(self.root)
        append_adapter(self.root, '''
from dataclasses import replace
from otto.ids import LocatedError
TABLES += (replace(TABLES[0]),)
equal_calls = {}
def allow_row(owner, row):
    count = equal_calls.get(row.key, 0)
    equal_calls[row.key] = count + 1
    assert count < 2
    if row.key == "valid" and count == 1:
        raise LocatedError(row.source, "second occurrence refused")
    return row.key == "valid"
allow_row.otto_coordinate_independent = True
''')
        initial = (self.root / ROW_PATH).read_bytes()
        (self.root / "inventory.json").write_text(json.dumps({
            ROW_PATH: hashlib.sha256(initial).hexdigest()}), encoding="utf-8")
        configure(self.root, grandfather=True)
        workspace = load_workspace(self.root)
        provider = workspace._declared_provider
        self.assertEqual(provider.findings(), [])
        registry, errors = views.load_views(workspace)
        self.assertEqual(errors, [])
        views.sync(self.root, registry)
        final = (self.root / ROW_PATH).read_text(encoding="utf-8")
        message = f"{ROW_PATH}:{row_line(final, '| valid |')}: second occurrence refused"
        self.assertEqual(provider.findings(), [message])
        first, later = provider.tables[0], provider.tables[-1]
        self.assertEqual(check_grandfathered_tables(workspace, (first,), provider.boundary), [])
        self.assertEqual(check_grandfathered_tables(workspace, (later,), provider.boundary), [message])
        adopted = GrandfatherBoundary(self.root, {
            ROW_PATH: hashlib.sha256(final.encode("utf-8")).hexdigest()})
        self.assertEqual(check_grandfathered_tables(workspace, (later, first), adopted), [])
        batch = load_records(workspace)
        self.assertEqual([row.key for _, row in batch.accepted_rows],
                         ["valid", "date-only", "validation-only"])
        self.assertEqual(workspace._module.equal_calls, {"valid": 2, "local-gated": 2})
        self.assertEqual(workspace._module.loads, 1)
        fresh = load_workspace(self.root)
        self.assertEqual(fresh._declared_provider.findings(), [message])
        declarations, errors = views.load_views(fresh)
        self.assertEqual(views.check_registered(fresh, declarations, errors), [])
        before = workspace_bytes(self.root)
        self.assertEqual(views.sync(self.root, declarations), [])
        self.assertEqual(workspace_bytes(self.root), before)

    def test_opted_in_target_ownership_and_symlink_preflight(self):
        workspace = load_workspace(self.root)
        target = self.root / "owned.md"
        target.write_text("authored\n", encoding="utf-8")
        protected = views.View("protected", ("otto.toml",), "owned.md",
                               lambda root: "generated\n", require_owned_target=True)
        with self.assertRaisesRegex(ValueError, "ownership marker"):
            views.sync(self.root, (protected,), workspace=workspace)
        self.assertEqual(target.read_text(encoding="utf-8"), "authored\n")
        (self.root / "alias.md").symlink_to("owned.md")
        unsafe = views.View("unsafe", ("otto.toml",), "alias.md", lambda root: "generated\n")
        with self.assertRaisesRegex(ValueError, "contains symlink"):
            views.sync(self.root, (unsafe,), workspace=workspace)
        self.assertEqual(target.read_text(encoding="utf-8"), "authored\n")

    def test_raw_adapter_membership_refused_before_graph_in_both_loader_modes(self):
        from unittest.mock import patch
        from otto import checks
        from otto.ids import LocatedError
        from otto.relationships import RelationshipIndex

        for tables in (False, True):
            for case in ("single", "duplicate", "conflict"):
                for marker in (True, False):
                    with self.subTest(tables=tables, case=case, marker=marker):
                        with tempfile.TemporaryDirectory() as directory:
                            root = Path(directory).resolve()
                            make_workspace(root, tables=tables)
                            reserved, ordinary_conflict = plant_raw_adapter_membership(
                                root, case=case, marker=marker)
                            workspace = load_workspace(root)
                            self.assertEqual(workspace._declared_provider is not None, tables)
                            if marker:
                                before = workspace_bytes(root)
                                with self.assertRaises(LocatedError) as caught:
                                    load_records(workspace)
                                self.assertEqual(str(caught.exception), reserved)
                                # The real registry must report the input
                                # refusal without ever handing these edges
                                # to its special graph identity machinery.
                                with patch.object(RelationshipIndex, "from_batch") as graph:
                                    registry = checks.workspace_registry(workspace)
                                    entry = next(e for e in registry if e.id == "relationship-validity")
                                    self.assertEqual(entry.run(checks.Context(root)), [reserved])
                                    graph.assert_not_called()
                                self.assertEqual(workspace_bytes(root), before)
                            else:
                                batch = load_records(workspace)
                                raw = [r for r in batch.relationships if r.kind == "tags"]
                                self.assertEqual(len(raw), 1 if case == "single" else 2)
                                self.assertTrue(all(r.declared_membership is False for r in raw))
                                if tables:
                                    declared = [r for r in batch.relationships if r.kind == "raises"]
                                    self.assertEqual(len(declared), 1)
                                    self.assertIs(declared[0].declared_membership, True)
                                    self.assertIs(load_records(workspace), batch)
                                registry = checks.workspace_registry(workspace)
                                entry = next(e for e in registry if e.id == "relationship-validity")
                                self.assertEqual(entry.run(checks.Context(root)),
                                                 [] if case == "single" else [ordinary_conflict])

    def test_raw_adapter_membership_requires_exact_false(self):
        from otto.ids import LocatedError

        for tables in (False, True):
            for marker in (None, 0, 1, "False"):
                with self.subTest(tables=tables, marker=marker):
                    with tempfile.TemporaryDirectory() as directory:
                        root = Path(directory).resolve()
                        make_workspace(root, tables=tables)
                        reserved, _ = plant_raw_adapter_membership(
                            root, case="single", marker=marker)
                        workspace = load_workspace(root)
                        with self.assertRaises(LocatedError) as caught:
                            load_records(workspace)
                        self.assertEqual(str(caught.exception), reserved)

    def test_no_declaration_retains_uncached_reader(self):
        configure(self.root, tables=False)
        workspace = load_workspace(self.root)
        a, b = load_records(workspace), load_records(workspace)
        self.assertIsNot(a, b)
        self.assertEqual(a, b)
        self.assertIsNone(a.accepted_rows)
        self.assertEqual(workspace._module.loads, 2)


# DS-8 graph prerequisite only. This is the exact full Marketing witness
# data and candidate adapter from DS-8 task 01c9a6f67402cd0c9deb6d1489c72fa66d96f39b,
# tests/test_ds8_installed_proof.py (blob b50e096e97485b9222c6dc249ecaba202796c4e8).
# The candidate configuration permanently activates the two production
# exports. Keep the repeated sample Posts and critiques, header links and
# frozen ledger intact; do not substitute DS-8's unique-pair graph witness.
# This proof does not qualify or repair the other seven DS-8 findings.
_REPEATED_MARKETING_CONFIG = '''version = 1
[otto]
commit = "2c444949cf8a691431345c2199ca7df08ca8b65c"
tag = "v0.3.0"
[workspace]
name = "ds8-witness"
skill_namespace = "ds8-witness-"
[paths]
projects = "projects"
pieces = "pieces"
series = "series"
channels = "channels"
campaigns = "campaigns"
shipments = "shipments"
agent = "agent"
skills_output = ".generated/skills"
[ids.piece]
policy = "slug"
source = "parent"
[ids.project]
policy = "slug"
source = "parent"
[ids.series]
policy = "slug"
source = "parent"
[ids.channel]
policy = "slug"
source = "stem"
[ids.campaign]
policy = "slug"
source = "stem"
[ids.shipment]
policy = "slug"
source = "stem"
[[record_kinds]]
name = "piece"
root = "pieces"
files = ["*/README.md"]
reader = "headers"
fields = {Status = {type = "lifecycle", required = true, categories = {active = "active", draft = "waiting", approved = "active", posted = "done"}}, Series = {type = "ref", ref = "series", required = true, relation = "in-series", role = "member"}, Channels = {type = "ref", ref = "channel", many = true, allow_empty = true, relation = "on-channel", role = "planned"}}

[[record_kinds]]
name = "project"
root = "projects"
files = ["*/plan.md"]
reader = "headers"
pack = true
fields = {Status = {type = "lifecycle", required = true, categories = {active = "active", planned = "waiting", complete = "done"}}}

[[record_kinds]]
name = "series"
root = "series"
files = ["*/README.md"]
reader = "headers"
fields = {Format = {type = "text", required = true}, Length = {type = "text", required = true}, Voice = {type = "text", required = true}, Tone = {type = "text", required = true}, "Default channels" = {type = "ref", ref = "channel", many = true, allow_empty = true, relation = "defaults-to", role = "default"}}

[[record_kinds]]
name = "channel"
root = "channels"
files = ["*.md"]
reader = "headers"
fields = {Platform = {type = "text", required = true}, Owner = {type = "one_of", required = true, one_of = ["Astrid", "POM"]}, Handle = {type = "text", required = true}, "Aspect ratio" = {type = "text", required = true}, "Max length" = {type = "text", required = true}, "Who may post" = {type = "text", required = true}}

[[record_kinds]]
name = "campaign"
root = "campaigns"
files = ["*.md"]
reader = "headers"
fields = {Status = {type = "lifecycle", required = true, categories = {active = "active", draft = "waiting"}}, Dates = {type = "date-range", required = true}, Owner = {type = "text", required = true}}

[[record_kinds]]
name = "shipment"
root = "shipments"
files = ["*.md"]
reader = "headers"
fields = {Status = {type = "lifecycle", required = true, categories = {Frozen = "active", Pulled = "cancelled"}}}

[[relation_kinds]]
name = "in-series"
sources = ["piece"]
targets = ["series"]
roles = ["member"]
[[relation_kinds]]
name = "on-channel"
sources = ["piece"]
targets = ["channel"]
roles = ["planned"]
[[relation_kinds]]
name = "in-campaign"
sources = ["piece", "project"]
targets = ["campaign"]
roles = ["included"]
[[relation_kinds]]
name = "defaults-to"
sources = ["series"]
targets = ["channel"]
roles = ["default"]
[[relation_kinds]]
name = "listed-in"
sources = ["issue"]
targets = ["shipment"]
roles = ["frozen"]
[[relation_kinds]]
name = "raises"
sources = ["campaign"]
targets = ["issue"]
roles = ["critique", "idea"]

[adapters]
module = "local_policy.py"
tables = "declared_tables"
grandfather = "grandfather_boundary"

[checks]
register = "register_checks"
[views]
register = "register_views"
[issues]
repository = "owner/repo"
'''

def _repeated_marketing_piece(title, series, channels, header, rows, status="active"):
    lines = [f"# {title}", "", f"**Status:** {status}", f"**Series:** {series}",
             f"**Channels:** {channels}", "", "## Posts", "",
             "| " + " | ".join(header) + " |",
             "|" + " --- |" * len(header)]
    lines += ["| " + " | ".join(row) + " |" for row in rows]
    return "\n".join(lines) + "\n"


_REPEATED_MARKETING_PKG = ["Deliverable", "Channel", "Planned", "Status", "Approved by", "Link"]
_REPEATED_MARKETING_ORD = ["Channel", "Planned", "Status", "Approved by", "Link"]

_REPEATED_MARKETING_FILES = {
    "channels/pom-x.md": "# POM on X\n\n**Platform:** X\n**Owner:** POM\n**Handle:** @pom\n**Aspect ratio:** 16:9\n**Max length:** 280\n**Who may post:** POM\n\n## Pieces\n\n<!-- block:pieces:start -->\nOld\n<!-- block:pieces:end -->\n",
    "channels/pom-instagram.md": "# POM on Instagram\n\n**Platform:** Instagram\n**Owner:** POM\n**Handle:** @pomig\n**Aspect ratio:** 4:5\n**Max length:** 2205\n**Who may post:** POM\n\n## Pieces\n\n<!-- block:pieces:start -->\nOld\n<!-- block:pieces:end -->\n",
    "series/made-with-astrid/README.md": "# Made with Astrid\n\n**Format:** package\n**Length:** 1\n**Voice:** plain\n**Tone:** warm\n**Default channels:** pom-x\n\n## Pieces\n\n<!-- block:pieces:start -->\nOld\n<!-- block:pieces:end -->\n",
    "series/astrid-explainers/README.md": "# Astrid Explainers\n\n**Format:** explainer\n**Length:** 3\n**Voice:** plain\n**Tone:** warm\n**Default channels:** pom-x\n\n## Pieces\n\n<!-- block:pieces:start -->\nOld\n<!-- block:pieces:end -->\n",
    "series/creative-journey/README.md": "# Creative Journey\n\n**Format:** journey\n**Length:** 4\n**Voice:** plain\n**Tone:** warm\n**Default channels:** pom-x\n\n## Pieces\n\n<!-- block:pieces:start -->\nOld\n<!-- block:pieces:end -->\n",
    "pieces/sample/README.md": _repeated_marketing_piece("Sample", "made-with-astrid", "pom-x", _REPEATED_MARKETING_PKG, [
        ["creative-work", "pom-x", "2026-12-07", "approved", "POM", "—"],
        ["making-of", "pom-x", "2026-12-07", "draft", "—", "—"],
        ["combined", "pom-x", "TBD", "draft", "—", "—"]]),
    "pieces/ordinary/README.md": _repeated_marketing_piece("Ordinary", "astrid-explainers", "pom-x", _REPEATED_MARKETING_ORD, [
        ["pom-x", "2026-12-07", "draft", "—", "—"]]),
    "pieces/creative/README.md": _repeated_marketing_piece("Creative", "creative-journey", "pom-x", _REPEATED_MARKETING_ORD, [
        ["pom-x", "TBD", "draft", "—", "—"]]),
    "pieces/quiet/README.md": _repeated_marketing_piece("Quiet", "astrid-explainers", "", _REPEATED_MARKETING_ORD, []),
    "pieces/paused/README.md": _repeated_marketing_piece("Paused", "astrid-explainers", "pom-x", _REPEATED_MARKETING_ORD, [
        ["pom-x", "TBD", "draft", "—", "—"]], status="draft"),
    "campaigns/tires.md": "# Tires\n\n**Status:** active\n**Dates:** 2026-12-01..2026-12-31\n**Owner:** POM\n\n## Critiques\n\n| Issue | Note |\n| --- | --- |\n| #42 | first |\n| owner/repo#42 | qualified |\n| other/repo#42 | distinct |\n\n## Work\n\n<!-- block:work:start -->\nOld\n<!-- block:work:end -->\n",
    "campaigns/quiet.md": "# Quiet Campaign\n\n**Status:** draft\n**Dates:** 2027-01-01..2027-01-31\n**Owner:** POM\n\n## Critiques\n\n| Issue | Note |\n| --- | --- |\n\n## Work\n\n<!-- block:work:start -->\nOld\n<!-- block:work:end -->\n",
    "shipments/r1.md": "# R1\n\n**Status:** Frozen\n\n## Issues\n\n| Issue | Stamp |\n| --- | --- |\n| #7 | Frozen on 2026-01-01 |\n| #8 | Draft |\n",
    "shipments/r2.md": "# R2\n\n**Status:** Pulled\n\n## Issues\n\n| Issue | Stamp |\n| --- | --- |\n| #9 | Frozen on 2026-01-01 |\n",
    "projects/alpha/plan.md": "# Alpha\n\n**Status:** active\n",
    "projects/alpha/inputs.md": "# Alpha inputs\n\n## Owner decisions\n\n- [ ] Approve the launch.\n",
    "projects/alpha/tasks.md": "# Tasks\n\n## Milestones\n\n| Milestone | Outcome | Type | State | Due | Prerequisites | Evidence |\n| --- | --- | --- | --- | --- | --- | --- |\n| design | Design it | delivery | complete | 2026-12-01 |  |  |\n| build | Build it | delivery | active | 2026-12-05 | design |  |\n| launch | Launch it | delivery | planned | TBD | build |  |\n",
    "projects/beta/plan.md": "# Beta\n\n**Status:** planned\n",
    "projects/beta/inputs.md": "# Beta inputs\n\n## Owner decisions\n",
    "projects/beta/tasks.md": "# Tasks\n\n## Milestones\n\n| Milestone | Outcome | Type | State | Due | Prerequisites | Evidence |\n| --- | --- | --- | --- | --- | --- | --- |\n",
    "README.md": "# Witness\n\n<!-- block:now:start -->\nOld now\n<!-- block:now:end -->\n\n<!-- block:pieces:start -->\nOld\n<!-- block:pieces:end -->\n",
    "agent/start.md": "---\ndescription: Witness front door.\nskill: true\n---\n\n# Start\n\nRead the vision and the project.\n",
    "views/calendar.md": "# Posts calendar\n\nOld calendar.\n",
}

_REPEATED_MARKETING_README_EXTRA = ("\n<!-- block:now-lifecycle:start -->\nOld lifecycle now\n"
                     "<!-- block:now-lifecycle:end -->\n")

_REPEATED_MARKETING_ADAPTER = r'''
import re
from otto.checks import Check, DeclaredTable, RowRelation, check_declared_tables, check_grandfathered_tables, GrandfatherBoundary
from otto.config import FieldBinding
from otto.ids import RecordRef
from otto.records import load_records
from otto.tables import select_table
from otto.views import View, list_view, backlinks_view
from otto.packs.delivery.milestones import MilestoneTable, milestone_view

NONE = {"", "—", "-", "none"}
URL = re.compile(r"https?://\S+|\[[^\]]+\]\(https?://[^)]+\)")
LABELS = {"creative-work": "Creative work", "making-of": "Making-of", "combined": "Creative work + making-of"}

def ledger_frozen(owner, row):
    return row.cells.get("Stamp", "").startswith("Frozen on ")

STATUS = FieldBinding("Status", type="lifecycle", categories={"draft": "waiting", "approved": "active", "posted": "done"})

def _posts_columns(package):
    cols = []
    if package:
        cols.append(FieldBinding("Deliverable", type="one_of", required=True, one_of=("creative-work", "making-of", "combined")))
    cols += [
        FieldBinding("Channel", type="ref", required=True, ref="channel"),
        FieldBinding("Planned", type="date", required=True, date_role="happens"),
        STATUS,
        FieldBinding("Approved by", allow_empty=True),
        FieldBinding("Link", allow_empty=True),
    ]
    return tuple(cols)

def _posts_table(package, series_values):
    header = (("Deliverable",) if package else ()) + ("Channel", "Planned", "Status", "Approved by", "Link")
    return tuple(DeclaredTable(name="posts", header=header, owner_kind="piece", heading="Posts",
        key_column=None, columns=_posts_columns(package),
        relations=(RowRelation("Channel", "on-channel", "planned"),),
        unset="TBD", owner_when=(("Series", s),)) for s in series_values)

POSTS = _posts_table(True, ("made-with-astrid",)) + _posts_table(False, ("astrid-explainers", "creative-journey"))

CRITIQUES = DeclaredTable(name="critiques", header=("Issue", "Note"), owner_kind="campaign", heading="Critiques",
    columns=(FieldBinding("Issue", type="ref", required=True, ref="issue"), FieldBinding("Note", allow_empty=True)),
    relations=(RowRelation("Issue", "raises", "critique"),))

LEDGER = DeclaredTable(name="ledger", header=("Issue", "Stamp"), owner_kind="shipment", heading="Issues",
    columns=(FieldBinding("Issue", type="ref", required=True, ref="issue"), FieldBinding("Stamp", required=True)),
    relations=(RowRelation("Issue", "listed-in", "frozen", direction="in"),),
    owner_emit_states=("Frozen",), gate="local:ledger_frozen")

TABLES = POSTS + (CRITIQUES, LEDGER)

MILESTONES = MilestoneTable(name="milestones", owner_kind="project",
    header=("Milestone", "Outcome", "Type", "State", "Due", "Prerequisites", "Evidence"),
    categories={"planned": "waiting", "active": "active", "complete": "done"},
    types=("delivery",), unset="TBD", document="tasks.md", heading="Milestones")

def _empty(v): return v.strip().lower() in NONE

def exact_approval(workspace):
    """Named local policy: listed channel, approval and public-link rules."""
    errors = []
    batch = load_records(workspace)
    tables = {t.header: t for t in POSTS}
    for record in batch.records:
        if record.ref.kind != "piece" or _exempt(workspace, record): continue
        table = next((t for t in POSTS if t.applies_to(record)), None)
        if table is None: continue
        text = (workspace.root / record.source.path).read_text(encoding="utf-8")
        try:
            located = select_table(text, owner=record, table="posts", header=table.header, heading="Posts")
        except Exception:
            continue
        listed = {r.target.id for r in batch.relationships if r.source == record.ref and r.kind == "on-channel"}
        # Header Channels occurrence is authoritative for listing.
        listed = set()
        raw = record.fields.get("Channels", "")
        if raw.strip().lower() not in NONE:
            listed = {p.strip() for p in raw.split(",") if p.strip()}
        for row in located.rows:
            post = row.cells; where = f"{row.source.path}:{row.source.line}:"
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

def _inventory(workspace):
    import json
    from pathlib import Path
    path = Path(workspace.root) / "grandfathering.json"
    if not path.is_file(): return None
    return {k: v for k, v in json.loads(path.read_text(encoding="utf-8")).items()}

def _grandfathered(workspace):
    inventory = _inventory(workspace)
    if inventory is None: return []
    return check_grandfathered_tables(workspace, TABLES, GrandfatherBoundary(workspace.root, inventory))

def _exempt(workspace, record):
    import hashlib
    from pathlib import Path
    inventory = _inventory(workspace)
    if not inventory: return False
    digest = inventory.get(record.source.path)
    if digest is None: return False
    data = (Path(workspace.root) / record.source.path).read_bytes()
    return hashlib.sha256(data).hexdigest() == digest

def register_checks(workspace):
    def declared(context):
        if _inventory(workspace) is not None:
            return _grandfathered(workspace)
        return check_declared_tables(workspace, load_records(workspace), TABLES)
    def local_policy(context):
        return exact_approval(workspace)
    return (
        Check("ds8-declared-tables", "always", "Check declared tables", declared),
        Check("ds8-exact-approval", "always", "Check named exact-approval policy", local_policy),
    )

def _cell(v): return v.replace("|", "&#124;")
def _link(title, source, target):
    import os
    from pathlib import PurePosixPath
    rel = os.path.relpath(source, PurePosixPath(target).parent.as_posix() or ".")
    return f"[{_cell(title)}]({PurePosixPath(rel).as_posix()})"
def _names(ids): return ", ".join(ids) if ids else "—"
def _replace_block(root, target, name, body):
    from otto.views import block_regions
    text = (root / target).read_text(encoding="utf-8")
    regions = block_regions(text, target)
    _, start, end, _ = regions[("block", name)]
    return text[:start] + "\n" + body.rstrip("\n") + "\n" + text[end:]
def _table(header, rows, empty):
    if not rows: return empty
    lines = ["| " + " | ".join(header) + " |", "|" + " --- |" * len(header)]
    lines += ["| " + " | ".join(r) + " |" for r in rows]
    return "\n".join(lines)

PLANNED_OK = re.compile(r"\d{4}-\d{2}-\d{2}")
POST_STATUSES = ("draft", "approved", "posted")

def _posts_rows(workspace, record):
    """Located Posts rows that reach projections.

    Invalid rows reach no projection: a row without an actual listed
    channel, an unknown deliverable, a malformed Planned value or an
    undeclared status is excluded here, matching the declared checks
    (the custom renderer must not bypass validation).
    """
    table = next((t for t in POSTS if t.applies_to(record)), None)
    if table is None: return []
    text = (workspace.root / record.source.path).read_text(encoding="utf-8")
    try:
        located = select_table(text, owner=record, table="posts", header=table.header, heading="Posts")
    except Exception:
        return []
    raw = record.fields.get("Channels", "")
    listed = set() if raw.strip().lower() in NONE else {p.strip() for p in raw.split(",") if p.strip()}
    rows = []
    for row in located.rows:
        post = row.cells
        if post.get("Channel", "").strip().lower() in NONE: continue
        if post.get("Channel", "") not in listed: continue
        if "Deliverable" in post and post.get("Deliverable") not in LABELS: continue
        planned = post.get("Planned", "")
        if not (PLANNED_OK.fullmatch(planned) or planned == "TBD"): continue
        if post.get("Status", "") not in POST_STATUSES: continue
        rows.append((row.source.line, post))
    return rows

def register_views(workspace):
    sources = ("projects/*/README.md", "projects/*/plan.md", "series/*/README.md", "channels/*.md", "campaigns/*.md")
    def graph_links(batch):
        links = {}
        for r in batch.relationships: links.setdefault((r.source, r.kind), []).append(r.target.id)
        return links
    def readme(root):
        batch = load_records(workspace); links = graph_links(batch)
        work = sorted([r for r in batch.records if r.ref.kind in ("piece", "project")], key=lambda r: (r.ref.kind, r.ref.id))
        # old ordering: pieces sorted by id within _records(piece); projects appended, readme filters pieces
        pieces = sorted([r for r in batch.records if r.ref.kind == "piece"], key=lambda r: r.ref.id)
        rows = [[_link(r.title, r.source.path, "README.md"), r.fields.get("Status", "") or "—", _names(links.get((r.ref, "in-series"), [])), _names(links.get((r.ref, "on-channel"), [])), _names(links.get((r.ref, "in-campaign"), []))] for r in pieces]
        return _replace_block(root, "README.md", "pieces", _table(["Piece", "Status", "Series", "Channels", "Campaign"], rows, "No pieces yet."))
    def series_page(record):
        def render(root):
            batch = load_records(workspace); links = graph_links(batch)
            work = sorted([r for r in batch.records if r.ref.kind == "piece"], key=lambda r: r.ref.id) + sorted([r for r in batch.records if r.ref.kind == "project"], key=lambda r: r.ref.id)
            rows = [[_link(r.title, r.source.path, record.source.path), r.fields.get("Status", "") or "—", _names(links.get((r.ref, "on-channel"), [])), _names(links.get((r.ref, "in-campaign"), []))] for r in work if record.ref.id in links.get((r.ref, "in-series"), [])]
            return _replace_block(root, record.source.path, "pieces", _table(["Piece", "Status", "Channels", "Campaign"], rows, "No pieces name this series yet."))
        return render
    def campaign_page(record):
        def render(root):
            batch = load_records(workspace); links = graph_links(batch)
            work = sorted([r for r in batch.records if r.ref.kind == "piece"], key=lambda r: r.ref.id) + sorted([r for r in batch.records if r.ref.kind == "project"], key=lambda r: r.ref.id)
            rows = [[_link(r.title, r.source.path, record.source.path), r.ref.kind, r.fields.get("Status", "") or "—"] for r in work if record.ref.id in links.get((r.ref, "in-campaign"), [])]
            return _replace_block(root, record.source.path, "work", _table(["Work", "Kind", "Status"], rows, "No piece or project names this campaign yet."))
        return render
    def channel_page(record):
        def render(root):
            batch = load_records(workspace); links = graph_links(batch)
            rows = []
            for r in sorted([x for x in batch.records if x.ref.kind in ("piece", "project")], key=lambda x: x.ref.id):
                if record.ref.id not in links.get((r.ref, "on-channel"), []): continue
                posts = []
                for _, p in _posts_rows(workspace, r):
                    if p.get("Channel") != record.ref.id: continue
                    label = LABELS.get(p.get("Deliverable"))
                    summary = f"{p['Planned']} {p['Status']}"
                    posts.append(f"{summary} — {label}" if label else summary)
                rows.append([_link(r.title, r.source.path, record.source.path), r.fields.get("Status", "") or "—", _names(links.get((r.ref, "in-series"), [])), "; ".join(posts) or "none planned"])
            return _replace_block(root, record.source.path, "pieces", _table(["Piece", "Status", "Series", "Posts here"], rows, "No pieces name this channel yet."))
        return render
    def calendar(root):
        batch = load_records(workspace)
        rows = []
        for record in sorted([r for r in batch.records if r.ref.kind == "piece"], key=lambda r: r.ref.id):
            for _, post in _posts_rows(workspace, record):
                label = LABELS.get(post.get("Deliverable"))
                title = f"{record.title} — {label}" if label else record.title
                rows.append(((post["Planned"] == "TBD", post["Planned"], post["Channel"], record.ref.id), [post["Planned"], post["Channel"], _link(title, record.source.path, "views/calendar.md"), post["Status"], post["Approved by"] or "—", post["Link"] or "—"]))
        rows.sort(key=lambda i: i[0])
        return "\n".join(["# Posts calendar", "", "Every row of every piece's Posts table, across all channels, by planned date (TBD last). Edit the piece's README, then run `otto views generate`. A row here is a plan, not permission to post: each post needs the owner's approval of that exact post first.", "", _table(["Planned", "Channel", "Piece", "Status", "Approved by", "Link"], [r for _, r in rows], "No posts planned yet."), ""])
    def _backlink_rows():
        from otto.views import RowReference
        rows = []
        batch_now = load_records(workspace)
        for record in batch_now.records:
            if record.ref.kind != "piece": continue
            table = next((t for t in POSTS if t.applies_to(record)), None)
            if table is None: continue
            text = (workspace.root / record.source.path).read_text(encoding="utf-8")
            try:
                located = select_table(text, owner=record, table="posts", header=table.header, heading="Posts")
            except Exception:
                continue
            rows.extend(located.rows)
        refs = (RowReference("Channel", "channel", relation="on-channel", role="planned"),)
        return backlinks_view(workspace, "channel-pom-x-backlinks", "backlinks-pom-x.md",
                              RecordRef("channel", "pom-x"), rows=tuple(rows),
                              row_references=refs)
    views = [View("pieces", sources, "README.md", readme, region="block:pieces"),
             View("calendar", ("projects/*/README.md",), "views/calendar.md", calendar),
             # Frozen as-of in the past: due/overdue flags differ from
             # any wall clock at run time (December 2026), so a renderer
             # reading the clock instead of as_of fails this fixture.
             milestone_view(workspace, "milestones", "views/milestones.md", (MILESTONES,), as_of="2020-06-01"),
             list_view(workspace, "pieces-list", "pieces-list.md", "piece", columns=("Series",)),
             _backlink_rows()]
    batch = load_records(workspace)
    for record in sorted([r for r in batch.records if r.ref.kind == "channel"], key=lambda r: r.ref.id):
        views.append(View(f"channel-{record.ref.id}", sources, record.source.path, channel_page(record), region="block:pieces"))
    for record in sorted([r for r in batch.records if r.ref.kind == "series"], key=lambda r: r.ref.id):
        views.append(View(f"series-{record.ref.id}", sources, record.source.path, series_page(record), region="block:pieces"))
    for record in sorted([r for r in batch.records if r.ref.kind == "campaign"], key=lambda r: r.ref.id):
        views.append(View(f"campaign-{record.ref.id}", sources, record.source.path, campaign_page(record), region="block:work"))
    return tuple(views), []

# Production DS-8a declarations: the activation used by the dispatcher
# reproduction is permanent in this witness, not a temporary test edit.
def declared_tables(workspace):
    return TABLES

def grandfather_boundary(workspace):
    return GrandfatherBoundary(workspace.root, _inventory(workspace) or {})
'''


def plant_repeated_marketing(root, head, version):
    for name, body in _REPEATED_MARKETING_FILES.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")
    (root / "README.md").write_text(
        _REPEATED_MARKETING_FILES["README.md"] + _REPEATED_MARKETING_README_EXTRA,
        encoding="utf-8")
    config = _REPEATED_MARKETING_CONFIG.replace(
        'commit = "2c444949cf8a691431345c2199ca7df08ca8b65c"',
        f'commit = "{head}"').replace('tag = "v0.3.0"', f'tag = "v{version}"')
    (root / "otto.toml").write_text(config, encoding="utf-8")
    (root / "local_policy.py").write_text(_REPEATED_MARKETING_ADAPTER,
                                          encoding="utf-8")


class InstalledFrontDoorTests(unittest.TestCase):
    """Build and install actual base and candidate wheels outside the checkout."""

    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory(prefix="otto-ds8a-installed-")
        cls.addClassCleanup(temp.cleanup)
        cls.scratch = Path(temp.name).resolve()
        cls.env = dict(os.environ)
        for key in ("PYTHONPATH", "PYTHONHOME"):
            cls.env.pop(key, None)
        cls.env["PYTHONDONTWRITEBYTECODE"] = "1"
        candidate = cls.scratch / "candidate-source"
        candidate.mkdir()
        # The wheel must represent the exact task (or merged) HEAD. Refuse a
        # dirty authored package rather than qualifying an uncommitted copy.
        package_paths = ("pyproject.toml", "README.md", "LICENSE",
                         "otto", "templates", "guidance", "docs")
        dirty = subprocess.check_output(
            ["git", "-C", str(SOURCE), "status", "--porcelain", "--untracked-files=normal",
             "--", *package_paths], text=True)
        if dirty:
            raise AssertionError("candidate package source is not clean:\n" + dirty)
        head = subprocess.check_output(
            ["git", "-C", str(SOURCE), "rev-parse", "HEAD"], text=True).strip()
        candidate_archive = subprocess.check_output(
            ["git", "-C", str(SOURCE), "archive", "--format=zip", head, "--", *package_paths])
        with zipfile.ZipFile(io.BytesIO(candidate_archive)) as source:
            source.extractall(candidate)
        cls.candidate_head = head
        print("DS-8a installed candidate HEAD:", head)
        baseline = cls.scratch / "baseline-source"
        baseline.mkdir()
        # A shallow Actions merge checkout names but does not contain the
        # baseline object. Fetch only that exact commit in that case; normal
        # development checkouts build the baseline without network access.
        if subprocess.run(
            ["git", "-C", str(SOURCE), "cat-file", "-e", f"{BASE}^{{commit}}"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        ).returncode:
            subprocess.run(
                ["git", "-C", str(SOURCE), "fetch", "--depth=1", "origin", BASE],
                check=True,
            )
        archive = subprocess.check_output(
            ["git", "-C", str(SOURCE), "archive", "--format=zip", BASE, "--",
             "pyproject.toml", "README.md", "LICENSE", "otto", "templates", "guidance", "docs"])
        with zipfile.ZipFile(io.BytesIO(archive)) as source:
            source.extractall(baseline)
        cls.candidate = cls.install(candidate, "candidate")
        cls.baseline = cls.install(baseline, "baseline")

    @classmethod
    def install(cls, source, name):
        environment = cls.scratch / (name + "-venv")
        venv.EnvBuilder(with_pip=True).create(environment)
        scripts = environment / ("Scripts" if os.name == "nt" else "bin")
        python = scripts / ("python.exe" if os.name == "nt" else "python")
        otto = scripts / ("otto.exe" if os.name == "nt" else "otto")
        wheels = cls.scratch / (name + "-wheel")
        wheels.mkdir()
        def checked(*args):
            result = subprocess.run([str(x) for x in args], cwd=cls.scratch,
                                    env=cls.env, capture_output=True, text=True,
                                    timeout=300)
            if result.returncode:
                raise AssertionError(f"{args}\n{result.stdout}\n{result.stderr}")
            return result
        checked(python, "-m", "pip", "wheel", "--no-deps", "--wheel-dir", wheels, source)
        artifacts = list(wheels.glob("banodoco_otto-*.whl"))
        if len(artifacts) != 1:
            raise AssertionError(artifacts)
        wheel = artifacts[0]
        checked(python, "-m", "pip", "install", "--no-index", "--no-deps", wheel)
        checked(python, "-I", "-c",
                "import otto, sys, importlib.metadata, hashlib, json; from pathlib import Path; "
                "p=Path(sys.argv[1]).resolve(); d=importlib.metadata.distribution('banodoco-otto'); "
                "assert Path(otto.__file__).resolve().is_relative_to(Path(sys.prefix).resolve()); "
                "u=json.loads(d.read_text('direct_url.json')); assert u['url']==p.as_uri(); "
                "a=u['archive_info']; h=a.get('hashes',{}).get('sha256') or a.get('hash','').removeprefix('sha256='); "
                "assert h==hashlib.sha256(p.read_bytes()).hexdigest()", wheel)
        # Verify the authored Python code installed in the wheel matches
        # the exact source copy, not a package cache or a checkout import.
        with zipfile.ZipFile(wheel) as archive:
            # The candidate ships the dismantled otto/cli/ package; the pinned
            # baseline release still ships the single otto/cli.py module.
            cli = ("otto/cli/__init__.py" if (source / "otto/cli/__init__.py").exists()
                   else "otto/cli.py")
            for path in ("otto/config.py", "otto/records.py", "otto/checks.py",
                         "otto/views.py", cli, "otto/relationships.py"):
                if archive.read(path) != (source / path).read_bytes():
                    raise AssertionError(f"wheel source mismatch: {path}")
        return otto

    def invoke(self, otto, repo, root, *args):
        command = [str(otto)]
        if root != repo:
            command += ["--root", str(root.relative_to(repo))]
        result = subprocess.run(command + list(args), cwd=repo, env=self.env,
                                capture_output=True, text=True, timeout=120)
        return result.returncode, result.stdout, result.stderr

    def new(self, label, nested, *, tables=True):
        repo = self.scratch / label
        repo.mkdir()
        subprocess.run(["git", "init", "-q", str(repo)], check=True,
                       capture_output=True)
        root = repo / "work" / "nested" if nested else repo
        make_workspace(root, tables=tables)
        return repo, root

    def assert_outputs(self, root, content):
        outputs = {key: value.decode("utf-8") for key, value in read_targets(root).items()}
        self.assertIn(f"campaign:tires raises/critique issue:owner/repo#7 "
                      f"{ROW_PATH}:{row_line(content, '| valid |')}\n", outputs["edges.md"])
        self.assertEqual(len(outputs["edges.md"].splitlines()), 2)
        for key in ("valid", "date-only", "validation-only"):
            self.assertIn(key + " at " + ROW_PATH, outputs["accepted.md"])
        self.assertEqual(len(outputs["accepted.md"].splitlines()), 4)
        self.assertIn("row valid at " + ROW_PATH, outputs["backlinks.md"])
        self.assertIn("row validation-only at " + ROW_PATH, outputs["backlinks.md"])
        for day in ("01", "02", "03"):
            self.assertIn("2026-01-" + day, outputs["calendar.md"])
        for output in outputs.values():
            for absent in ("refused", "row-gated", "local-gated", "owner-gated",
                           "issue:owner/repo#8", "issue:owner/repo#9",
                           "issue:owner/repo#10", "issue:owner/repo#11", "issue:owner/repo#12",
                           "2026-01-08", "2026-01-10", "2026-01-11", "2026-01-12",
                           "outside-gated", "issue:owner/repo#13", "2026-01-13"):
                self.assertNotIn(absent, output)
        return read_targets(root)

    def test_installed_activated_marketing_repeated_membership_integrated_gate(self):
        # Permanent reproduction of the failing DS-8 integrated gate's
        # exact _prepare sequence, on the full repeated-listing witness.
        # Neither the production registry nor the witness is narrowed to
        # unique relationship pairs. No injected compatibility registry.
        for nested in (False, True):
            with self.subTest(nested=nested):
                repo = self.scratch / f"marketing-repeated-{nested}"
                repo.mkdir()
                subprocess.run(["git", "init", "-q", str(repo)], check=True,
                               capture_output=True)
                root = repo / "work" / "nested" if nested else repo
                python = self.candidate.with_name(
                    "python.exe" if os.name == "nt" else "python")
                version = subprocess.check_output(
                    [str(python), "-I", "-c", "from otto import __version__; print(__version__)"],
                    cwd=repo, env=self.env, text=True).strip()
                plant_repeated_marketing(root, self.candidate_head, version)
                run = lambda *args: self.invoke(self.candidate, repo, root, *args)

                def prepare():
                    for args in (("views", "generate"), ("skills", "build"), ("check",)):
                        result = run(*args)
                        self.assertEqual(result[0], 0, (args, result))

                # This exact sequence previously failed in check before
                # reaching any of the integrated gate's own assertions.
                prepare()
                probe = """
try:
    import otto.bootstrap  # noqa: F401
except ModuleNotFoundError:
    pass
import json, sys
from pathlib import Path
from unittest.mock import patch
from otto.config import load_workspace
from otto.checks import Context, workspace_registry
from otto.records import load_records
from otto.relationships import RelationshipIndex

ws = load_workspace(Path(sys.argv[1]))
assert ws.config.adapters.tables == "declared_tables"
assert ws.config.adapters.grandfather == "grandfather_boundary"
provider = ws._declared_provider
assert provider is not None and provider.boundary is not None
batch = load_records(ws)
assert batch.accepted_rows is not None
captured = []
real = RelationshipIndex.from_batch

def capture(served, *, schema, enablers=()):
    assert served is batch
    graph = real(served, schema=schema, enablers=enablers)
    captured.append(graph)
    return graph

with patch.object(RelationshipIndex, "from_batch", side_effect=capture):
    registry = workspace_registry(ws)
    findings = {entry.id: entry.run(Context(ws.root)) for entry in registry
                if entry.id in ("declared-tables", "relationship-validity")}
assert set(findings) == {"declared-tables", "relationship-validity"}
assert findings["relationship-validity"] == []
assert len(captured) == 1
graph = captured[0]
def edges(rows):
    return [[str(r.source), r.kind, str(r.target), r.role,
             r.source_path, r.source_line, r.declared_membership] for r in rows]
print(json.dumps({
    "findings": findings,
    "batch_edges": edges(batch.relationships),
    "index_edges": edges(graph.relationships),
    "external": [str(r) for r in batch.external_refs],
    "batch_records": [str(r.ref) for r in batch.records],
    "index_records": sorted(str(r) for r in graph.records),
}))
"""

                def actual_graph():
                    result = subprocess.run(
                        [str(python), "-I", "-c", probe, str(root)], cwd=repo,
                        env=self.env, capture_output=True, text=True, timeout=120)
                    self.assertEqual(result.returncode, 0,
                                     (result.stdout, result.stderr))
                    observed = json.loads(result.stdout)
                    self.assertCountEqual(observed["batch_edges"], observed["index_edges"])
                    return observed

                sample_path = "pieces/sample/README.md"
                sample = (root / sample_path).read_text(encoding="utf-8")
                header = ["piece:sample", "on-channel", "channel:pom-x", "planned",
                          sample_path, row_line(sample, "**Channels:**"), False]
                listings = [
                    ["piece:sample", "on-channel", "channel:pom-x", "planned",
                     sample_path, line, True] for line in (11, 12, 13)]
                critiques = [
                    ["campaign:tires", "raises", target, "critique",
                     "campaigns/tires.md", line, True]
                    for line, target in ((11, "issue:owner/repo#42"),
                                         (12, "issue:owner/repo#42"),
                                         (13, "issue:other/repo#42"))]
                frozen = ["issue:owner/repo#7", "listed-in", "shipment:r1",
                          "frozen", "shipments/r1.md", 9, True]

                def assert_memberships(observed, refused=False):
                    self.assertCountEqual(
                        [e for e in observed["index_edges"]
                         if e[:3] == header[:3]],
                        [header, *[e for e in listings if not refused or e[5] != 12]])
                    for edge in critiques + [frozen]:
                        self.assertEqual(observed["index_edges"].count(edge), 1)
                    self.assertEqual(observed["external"].count("issue:owner/repo#42"), 1)
                    self.assertEqual(observed["index_records"].count("issue:owner/repo#42"), 1)
                    self.assertFalse(any(r.startswith("issue:") for r in observed["batch_records"]))
                    for issue in ("issue:owner/repo#8", "issue:owner/repo#9"):
                        self.assertNotIn(issue, observed["external"])
                        self.assertNotIn(issue, observed["index_records"])
                        self.assertFalse(any(issue in (e[0], e[2])
                                             for e in observed["index_edges"]))

                observed = actual_graph()
                self.assertEqual(observed["findings"]["declared-tables"], [])
                assert_memberships(observed)
                # Reach the first planted case of the original integrated
                # gate with the real production provider and a live index.
                path = root / sample_path
                saved = path.read_bytes()
                self.assertEqual(sample.count("| making-of | pom-x |"), 1)
                path.write_text(sample.replace("| making-of | pom-x |",
                                               "| making-of |  |"), encoding="utf-8")
                rejected = run("check")
                self.assertNotEqual(rejected[0], 0, rejected)
                self.assertIn(f"ERROR declared-tables: {sample_path}:12:",
                              rejected[1] + rejected[2])
                self.assertIn("required and empty", rejected[1] + rejected[2])
                refused = actual_graph()
                self.assertTrue(refused["findings"]["declared-tables"])
                assert_memberships(refused, refused=True)
                path.write_bytes(saved)
                prepare()
                self.assertEqual(actual_graph(), observed)
                before = workspace_bytes(root)
                self.assertEqual(run("views", "generate"), (0, "", ""))
                self.assertEqual(workspace_bytes(root), before)
                self.assertEqual(run("check")[0], 0)

    def test_installed_raw_adapter_membership_boundary(self):
        for nested in (False, True):
            for tables in (False, True):
                for case in ("single", "duplicate", "conflict"):
                    for marker in (True, False):
                        with self.subTest(nested=nested, tables=tables, case=case, marker=marker):
                            repo, root = self.new(
                                f"raw-membership-{nested}-{tables}-{case}-{marker}",
                                nested, tables=tables)
                            reserved, ordinary_conflict = plant_raw_adapter_membership(
                                root, case=case, marker=marker)
                            run = lambda *args: self.invoke(self.candidate, repo, root, *args)
                            if marker:
                                before = workspace_bytes(root)
                                for args in (("check",), ("views", "generate")):
                                    result = run(*args)
                                    self.assertNotEqual(result[0], 0, (args, result))
                                    self.assertIn(reserved, result[1] + result[2])
                                    if args == ("check",):
                                        self.assertIn("ERROR relationship-validity: " + reserved,
                                                      result[1].splitlines())
                                self.assertEqual(workspace_bytes(root), before)
                            else:
                                generated = run("views", "generate")
                                self.assertEqual(generated[0], 0, generated)
                                result = run("check")
                                if case == "single":
                                    self.assertEqual(result, (0, "", ""))
                                else:
                                    self.assertNotEqual(result[0], 0, result)
                                    self.assertIn("ERROR relationship-validity: " + ordinary_conflict,
                                                  result[1].splitlines())
                                self.assertNotIn("reserved declared_membership", result[1] + result[2])

    def test_real_installed_commands_root_and_nested(self):
        for nested in (False, True):
            with self.subTest(nested=nested):
                repo, root = self.new(f"declared-{nested}", nested)
                run = lambda *args: self.invoke(self.candidate, repo, root, *args)
                self.assertEqual(run("views", "generate"), (0, "\n".join(TARGETS) + "\n", ""))
                before = self.assert_outputs(root, VALID)
                self.assertEqual(run("check"), (0, "", ""))
                self.assertEqual(run("views", "generate"), (0, "", ""))
                self.assertEqual(read_targets(root), before)
                # The actual graph needs exactly one campaign -> issue edge;
                # missing declared wiring fails relationship-validity.
                (root / ROW_PATH).write_text(INVALID, encoding="utf-8")
                refused = diagnostic(INVALID)
                status, output, error = run("check")
                self.assertEqual((status, error), (1, ""))
                self.assertIn(refused, output.splitlines())
                self.assertNotIn("ERROR relationship-validity:", output)
                self.assertIn("ERROR generated-views:", output)
                status, output, error = run("views", "generate")
                self.assertEqual((status, error), (1, ""))
                self.assertIn(refused, output.splitlines())
                regenerated = self.assert_outputs(root, INVALID)
                self.assertEqual(run("check"), (1, refused + "\n", ""))
                self.assertEqual(run("views", "generate"), (1, refused + "\n", ""))
                self.assertEqual(read_targets(root), regenerated)

                # Grandfathering exempts diagnostics on the exact bytes,
                # never includes the refused row or changes projection bytes.
                inventory = {ROW_PATH: hashlib.sha256((root / ROW_PATH).read_bytes()).hexdigest()}
                (root / "inventory.json").write_text(json.dumps(inventory), encoding="utf-8")
                configure(root, grandfather=True)
                self.assertEqual(run("check"), (0, "", ""))
                self.assertEqual(run("views", "generate"), (0, "", ""))
                self.assertEqual(read_targets(root), regenerated)
                (root / ROW_PATH).write_text(INVALID + "\n", encoding="utf-8")
                self.assertEqual(run("check"), (1, refused + "\n", ""))
                self.assertEqual(run("views", "generate"), (1, refused + "\n", ""))
                self.assertEqual(read_targets(root), regenerated)
                (root / ROW_PATH).write_text(INVALID, encoding="utf-8")
                self.assertEqual(run("check"), (0, "", ""))
                # The same adapter interface can supply the existing pinned
                # Git-base boundary; nested workspace paths remain relative.
                subprocess.run(["git", "-C", str(repo), "add", "."],
                               check=True, capture_output=True)
                subprocess.run(["git", "-C", str(repo), "-c", "user.name=Test",
                                "-c", "user.email=test@example.invalid",
                                "-c", "commit.gpgsign=false", "commit", "-qm", "adoption"],
                               check=True, capture_output=True)
                config = root / "otto.toml"
                config.write_text(config.read_text(encoding="utf-8").replace(
                    'grandfather = "grandfather_boundary"',
                    'grandfather = "grandfather_from_base"'), encoding="utf-8")
                self.assertEqual(run("check"), (0, "", ""))
                self.assertEqual(run("views", "generate"), (0, "", ""))
                self.assertEqual(read_targets(root), regenerated)
                (root / ROW_PATH).write_text(INVALID + "\n", encoding="utf-8")
                self.assertEqual(run("check"), (1, refused + "\n", ""))
                self.assertEqual(run("views", "generate"), (1, refused + "\n", ""))
                (root / ROW_PATH).write_text(INVALID, encoding="utf-8")
                self.assertEqual(run("check"), (0, "", ""))
                # Stale generated bytes are still refused under grandfathering.
                with (root / "calendar.md").open("a", encoding="utf-8") as target:
                    target.write("planted stale output\n")
                status, output, error = run("check")
                self.assertEqual((status, error), (1, ""))
                self.assertIn("ERROR generated-views: view calendar:", output)
                self.assertNotIn("ERROR declared-tables:", output)
                self.assertEqual(run("views", "generate"), (0, "calendar.md\n", ""))
                self.assertEqual(read_targets(root), regenerated)
                self.assertEqual(run("check"), (0, "", ""))
                self.assertEqual(run("views", "generate"), (0, "", ""))
                self.assertEqual(read_targets(root), regenerated)

    def test_installed_stateful_grandfather_outcomes_root_and_nested(self):
        for nested in (False, True):
            with self.subTest(nested=nested):
                repo, root = self.new(f"stateful-{nested}", nested)
                plant_stateful_gate(root)
                run = lambda *args: self.invoke(self.candidate, repo, root, *args)
                outside = "ERROR declared-tables: workspace.py:1: first-pass outside gate refusal"
                self.assertEqual(run("views", "generate"),
                                 (1, outside + "\n" + "\n".join(TARGETS) + "\n", ""))
                before = self.assert_outputs(root, STATEFUL)
                self.assertEqual(run("check"), (1, outside + "\n", ""))
                self.assertEqual(run("views", "generate"), (1, outside + "\n", ""))
                self.assertEqual(read_targets(root), before)
                (root / ROW_PATH).write_text(STATEFUL + "\n", encoding="utf-8")
                authored = (f"ERROR declared-tables: {ROW_PATH}:"
                            f"{row_line(STATEFUL, '| local-gated |')}: first-pass authored gate refusal")
                self.assertEqual(run("check"), (1, authored + "\n" + outside + "\n", ""))
                self.assertEqual(run("views", "generate"),
                                 (1, authored + "\n" + outside + "\n", ""))
                self.assertEqual(read_targets(root), before)

    def test_installed_source_region_locations_root_and_nested(self):
        for nested in (False, True):
            with self.subTest(nested=nested):
                repo, root = self.new(f"regions-{nested}", nested)
                plant_source_regions(root)
                run = lambda *args: self.invoke(self.candidate, repo, root, *args)
                self.assertEqual(run("views", "generate"),
                                 (0, "\n".join(TARGETS + (ROW_PATH,)) + "\n", ""))
                final = (root / ROW_PATH).read_text(encoding="utf-8")
                self.assertGreater(row_line(final, "| valid |"), row_line(REGION_SOURCE, "| valid |"))
                self.assertGreater(row_line(final, "| date-only |"), row_line(REGION_SOURCE, "| date-only |"))
                self.assert_outputs(root, final)
                for note in ("valid", "date-only", "validation-only"):
                    line = row_line(final, "| " + note + " |")
                    self.assertIn(f"{note} at {ROW_PATH}:{line}",
                                  (root / "accepted.md").read_text(encoding="utf-8"))
                    self.assertIn(f"{ROW_PATH}:{line}",
                                  (root / "calendar.md").read_text(encoding="utf-8"))
                    if note != "date-only":
                        self.assertIn(f"row {note} at {ROW_PATH}:{line}",
                                      (root / "backlinks.md").read_text(encoding="utf-8"))
                    if note != "validation-only":
                        self.assertIn(f"Final authored line: {line}\n", final)
                self.assertEqual(run("check"), (0, "", ""))
                before = workspace_bytes(root)
                self.assertEqual(run("views", "generate"), (0, "", ""))
                self.assertEqual(workspace_bytes(root), before)
                self.assertEqual(run("check"), (0, "", ""))

    def test_installed_content_dependencies_root_and_nested(self):
        for nested in (False, True):
            for grow in (False, True):
                with self.subTest(nested=nested, grow=grow):
                    repo, root = self.new(f"dependencies-{nested}-{grow}", nested)
                    initial, body = plant_content_dependency(root, grow=grow)
                    run = lambda *args: self.invoke(self.candidate, repo, root, *args)
                    self.assertEqual(run("views", "generate"),
                        (0, "\n".join(TARGETS + ("summary.md", ROW_PATH)) + "\n", ""))
                    final = (root / ROW_PATH).read_text(encoding="utf-8")
                    self.assertIn(body, final)
                    self.assertNotIn("old summary", final)
                    self.assertEqual(row_line(final, "| valid |"),
                                     row_line(initial, "| valid |") + int(grow))
                    self.assert_outputs(root, final)
                    for key in ("valid", "date-only", "validation-only"):
                        line = row_line(final, "| " + key + " |")
                        self.assertIn(f"{key} at {ROW_PATH}:{line}",
                                      (root / "accepted.md").read_text(encoding="utf-8"))
                        self.assertIn(f"{ROW_PATH}:{line}",
                                      (root / "calendar.md").read_text(encoding="utf-8"))
                        if key != "date-only":
                            self.assertIn(f"row {key} at {ROW_PATH}:{line}",
                                          (root / "backlinks.md").read_text(encoding="utf-8"))
                    self.assertEqual(run("check"), (0, "", ""))
                    before = workspace_bytes(root)
                    self.assertEqual(run("views", "generate"), (0, "", ""))
                    self.assertEqual(workspace_bytes(root), before)
                    self.assertEqual(run("check"), (0, "", ""))


    def assert_installed_settled(self, run, root):
        status, output, error = run("views", "generate")
        self.assertEqual((status, error), (0, ""), (output, error))
        self.assertEqual(run("check"), (0, "", ""))
        before = workspace_bytes(root)
        self.assertEqual(run("views", "generate"), (0, "", ""))
        self.assertEqual(workspace_bytes(root), before)
        self.assertEqual(run("check"), (0, "", ""))

    def test_installed_occurrence_matrix_root_and_nested(self):
        for nested in (False, True):
            for mode in ("equal", "same", "different"):
                for outcomes, movement in (((True, False), "grow"),
                                           ((False, True), "shrink"),
                                           ((True, True), "multi"),
                                           ((True, False), "none")):
                    with self.subTest(nested=nested, mode=mode, outcomes=outcomes, movement=movement):
                        repo, root = self.new(f"occurrence-{nested}-{mode}-{outcomes}-{movement}", nested)
                        plant_occurrences(root, mode, outcomes, movement)
                        run = lambda *args: self.invoke(self.candidate, repo, root, *args)
                        self.assert_installed_settled(run, root)
                        final = (root / ROW_PATH).read_text(encoding="utf-8")
                        line = row_line(final, "| valid |")
                        for target in OCCURRENCE_TARGETS + OCCURRENCE_ACCEPTED_TARGETS:
                            output = (root / target).read_text(encoding="utf-8")
                            self.assertEqual(output.count(f"{ROW_PATH}:{line}"), sum(outcomes))
                        for target in OCCURRENCE_REFUSED_TARGETS:
                            output = (root / target).read_text(encoding="utf-8")
                            self.assertEqual(output.split("\n", 1)[1], "")

    def test_installed_separate_and_coordinate_dependencies_root_and_nested(self):
        for nested in (False, True):
            for label, kwargs, success in (
                ("settled", {}, True),
                ("settled-missing", {"missing": True}, True),
                ("settled-mixed", {"shift": True, "grow": True}, True),
                ("forward", {"reverse": True}, False),
                ("forward-missing", {"reverse": True, "missing": True}, False),
                ("capture", {"capture": True}, False),
                ("capture-reverse-mixed", {"capture": True, "reverse": True, "shift": True}, False),
                ("capture-mixed", {"capture": True, "shift": True}, False),
            ):
                with self.subTest(nested=nested, label=label):
                    repo, root = self.new(f"separate-{nested}-{label}", nested)
                    plant_separate_dependency(root, **kwargs)
                    run = lambda *args: self.invoke(self.candidate, repo, root, *args)
                    if success:
                        self.assert_installed_settled(run, root)
                        self.assertIn("current summary", (root / "overview.md").read_text())
                    else:
                        result = run("views", "generate")
                        self.assertNotEqual(result[0], 0, result)
                        self.assertIn("cannot settle", result[1] + result[2])
            for capture, unstable in ((False, False), (True, False), (False, True)):
                with self.subTest(nested=nested, capture=capture, unstable=unstable):
                    repo, root = self.new(f"coordinate-{nested}-{capture}-{unstable}", nested)
                    plant_coordinate_dependency(root, capture=capture, unstable=unstable)
                    run = lambda *args: self.invoke(self.candidate, repo, root, *args)
                    if capture or unstable:
                        result = run("views", "generate")
                        self.assertNotEqual(result[0], 0, result)
                    else:
                        self.assert_installed_settled(run, root)
                        final = (root / ROW_PATH).read_text(encoding="utf-8")
                        self.assertIn(f"Final authored line: {row_line(final, '| valid |')}\n", final)

    def test_installed_source_guard_and_gate_boundary_root_and_nested(self):
        for nested in (False, True):
            for case in ("heading-insert", "heading-remove", "field", "relationship",
                         "tracked", "alias", "new-source", "crlf", "mixed"):
                with self.subTest(nested=nested, case=case):
                    repo, root = self.new(f"guard-{nested}-{case}", nested)
                    plant_guard_case(root, case)
                    target = root / ("physical.md" if case == "alias" else ROW_PATH)
                    before = target.read_bytes()
                    result = self.invoke(self.candidate, repo, root, "views", "generate")
                    self.assertNotEqual(result[0], 0, result)
                    self.assertEqual(target.read_bytes(), before)
                    self.assertFalse((root / "channels/generated.md").exists())
            for moving in (False, True):
                repo, root = self.new(f"unmarked-{nested}-{moving}", nested)
                plant_coordinate_gate(root, moving=moving)
                run = lambda *args: self.invoke(self.candidate, repo, root, *args)
                if moving:
                    (root / "edges.md").write_text("old output\n", encoding="utf-8")
                    before = workspace_tree(root)
                    result = run("views", "generate")
                    self.assertNotEqual(result[0], 0, result)
                    self.assertIn("otto_coordinate_independent=True", result[1] + result[2])
                    self.assertEqual(workspace_tree(root), before)
                else:
                    self.assert_installed_settled(run, root)

    def test_installed_gate_prepublication_with_ordered_dependency(self):
        for nested in (False, True):
            for grandfather in (False, True):
                for grow in (False, True):
                    with self.subTest(nested=nested, grandfather=grandfather, grow=grow):
                        repo, root = self.new(f"prepublication-{nested}-{grandfather}-{grow}", nested)
                        initial, body = plant_gate_dependency(root, grow=grow,
                                                             grandfather=grandfather)
                        run = lambda *args: self.invoke(self.candidate, repo, root, *args)
                        if grow:
                            before = workspace_tree(root)
                            result = run("views", "generate")
                            self.assertNotEqual(result[0], 0, result)
                            self.assertIn("otto_coordinate_independent=True", result[1] + result[2])
                            self.assertEqual(workspace_tree(root), before)
                        else:
                            self.assert_installed_settled(run, root)
                            final = (root / ROW_PATH).read_text(encoding="utf-8")
                            self.assertIn(body, final)
                            self.assertEqual(row_line(final, "| valid |"),
                                             row_line(initial, "| valid |"))

    def test_installed_module_captured_and_live_dependencies(self):
        for nested in (False, True):
            for capture, changed in ((False, True), (True, True), (True, False)):
                with self.subTest(nested=nested, capture=capture, changed=changed):
                    repo, root = self.new(f"module-capture-{nested}-{capture}-{changed}", nested)
                    plant_separate_dependency(root, module_capture=capture)
                    if not changed:
                        (root / "summary-source.md").write_text("old summary\n", encoding="utf-8")
                    run = lambda *args: self.invoke(self.candidate, repo, root, *args)
                    if capture and changed:
                        result = run("views", "generate")
                        self.assertNotEqual(result[0], 0, result)
                        self.assertIn("summary.md: cannot settle", result[1] + result[2])
                        self.assertIn("captured input changed", result[1] + result[2])
                        # A fresh check sees the actual stale overview.
                        self.assertNotEqual(run("check")[0], 0)
                    else:
                        self.assert_installed_settled(run, root)
                        self.assertIn("current summary" if changed else "old summary",
                                      (root / "overview.md").read_text())

    def test_installed_cached_registration_dependency(self):
        for nested in (False, True):
            for changed in (False, True):
                with self.subTest(nested=nested, changed=changed):
                    repo, root = self.new(f"cached-registration-{nested}-{changed}", nested)
                    plant_cached_registration(root, changed=changed)
                    run = lambda *args: self.invoke(self.candidate, repo, root, *args)
                    if changed:
                        result = run("views", "generate")
                        self.assertNotEqual(result[0], 0, result)
                        self.assertIn("summary.md: cannot settle", result[1] + result[2])
                        self.assertIn("registration inputs", result[1] + result[2])
                        self.assertNotEqual(run("check")[0], 0)
                    else:
                        self.assert_installed_settled(run, root)
                        self.assertIn("old summary", (root / "overview.md").read_text())

    def test_installed_directory_relative_cached_registration_nested(self):
        for changed in (False, True):
            with self.subTest(changed=changed):
                repo, root = self.new(f"dir-fd-registration-nested-{changed}", True)
                plant_cached_registration(root, changed=changed, directory_relative=True)
                (repo / "summary.md").write_text("decoy\n", encoding="utf-8")
                run = lambda *args: self.invoke(self.candidate, repo, root, *args)
                if changed:
                    result = run("views", "generate")
                    self.assertNotEqual(result[0], 0, result)
                    self.assertIn("summary.md: cannot settle", result[1] + result[2])
                    self.assertIn("registration inputs", result[1] + result[2])
                    self.assertIn("current summary", (root / "summary.md").read_text())
                    self.assertIn("old summary", (root / "overview.md").read_text())
                    self.assertNotEqual(run("check")[0], 0)
                    # Current is now the actual retained input. A fresh
                    # ordinary generation repairs and settles, not a loop
                    # in the refused command.
                    self.assert_installed_settled(run, root)
                    self.assertIn("current summary", (root / "overview.md").read_text())
                else:
                    self.assert_installed_settled(run, root)
                    self.assertIn("old summary", (root / "overview.md").read_text())
                self.assertEqual((repo / "summary.md").read_text(), "decoy\n")

    def test_installed_private_layout_live_module_relative_path(self):
        for nested in (False, True):
            for captured_path in (False, True):
                for grow in (False, True):
                    with self.subTest(nested=nested, captured_path=captured_path, grow=grow):
                        repo, root = self.new(f"module-path-{nested}-{captured_path}-{grow}", nested)
                        initial, body = plant_gate_dependency(
                            root, grow=grow, grandfather=True,
                            captured_path=captured_path, module_relative=True)
                        run = lambda *args: self.invoke(self.candidate, repo, root, *args)
                        if grow:
                            before = workspace_tree(root)
                            result = run("views", "generate")
                            self.assertNotEqual(result[0], 0, result)
                            self.assertIn("otto_coordinate_independent=True", result[1] + result[2])
                            self.assertEqual(workspace_tree(root), before)
                        else:
                            self.assert_installed_settled(run, root)
                            final = (root / ROW_PATH).read_text(encoding="utf-8")
                            self.assertIn(body, final)
                            self.assertIn(body, (root / "summary.md").read_text())
                            self.assertNotIn("old summary", final)
                            self.assertEqual(row_line(final, "| valid |"),
                                             row_line(initial, "| valid |"))

    def test_installed_private_layout_live_captured_path(self):
        for nested in (False, True):
            for grandfather in (False, True):
                for grow in (False, True):
                    with self.subTest(nested=nested, grandfather=grandfather, grow=grow):
                        repo, root = self.new(f"live-path-{nested}-{grandfather}-{grow}", nested)
                        initial, body = plant_gate_dependency(
                            root, grow=grow, grandfather=grandfather, captured_path=True)
                        run = lambda *args: self.invoke(self.candidate, repo, root, *args)
                        if grow:
                            before = workspace_tree(root)
                            result = run("views", "generate")
                            self.assertNotEqual(result[0], 0, result)
                            self.assertIn("otto_coordinate_independent=True", result[1] + result[2])
                            self.assertEqual(workspace_tree(root), before)
                        else:
                            self.assert_installed_settled(run, root)
                            final = (root / ROW_PATH).read_text(encoding="utf-8")
                            self.assertIn(body, final)
                            self.assertNotIn("old summary", final)
                            self.assertEqual(row_line(final, "| valid |"),
                                             row_line(initial, "| valid |"))

    def test_installed_late_settlement_diagnostic_provenance(self):
        for nested in (False, True):
            for grandfather in (False, True):
                for provisional in (False, True):
                    with self.subTest(nested=nested, grandfather=grandfather, provisional=provisional):
                        repo, root = self.new(
                            f"late-diagnostics-{nested}-{grandfather}-{provisional}", nested)
                        initial = plant_late_settlement_refusal(
                            root, grandfather=grandfather, provisional=provisional)
                        run = lambda *args: self.invoke(self.candidate, repo, root, *args)
                        result = run("views", "generate")
                        self.assertNotEqual(result[0], 0, result)
                        final = (root / ROW_PATH).read_text(encoding="utf-8")
                        expected = diagnostic(final)
                        self.assertNotEqual(expected, diagnostic(initial))
                        self.assertEqual(result[1].splitlines(), [expected])
                        checked = run("check")
                        self.assertNotEqual(checked[0], 0, checked)
                        self.assertIn(expected, checked[1].splitlines())
                        self.assertNotIn(diagnostic(initial), checked[1].splitlines())
            with self.subTest(nested=nested, private=True):
                repo, root = self.new(f"private-diagnostics-{nested}", nested)
                plant_late_settlement_refusal(root, grandfather=True, private=True)
                before = workspace_tree(root)
                result = self.invoke(self.candidate, repo, root, "views", "generate")
                self.assertNotEqual(result[0], 0, result)
                self.assertIn("captured input changed", result[1] + result[2])
                self.assertEqual(result[1], "")
                self.assertEqual(workspace_tree(root), before)

    def test_installed_initial_registration_refusal_retains_diagnostic(self):
        for nested in (False, True):
            with self.subTest(nested=nested):
                repo, root = self.new(f"registration-refusal-{nested}", nested)
                plant_initial_registration_refusal(root)
                run = lambda *args: self.invoke(self.candidate, repo, root, *args)
                before = workspace_tree(root)
                generated = run("views", "generate")
                checked = run("check")
                self.assertNotEqual(generated[0], 0, generated)
                self.assertNotEqual(checked[0], 0, checked)
                self.assertIn(diagnostic(INVALID), generated[1].splitlines())
                self.assertIn(diagnostic(INVALID), checked[1].splitlines())
                self.assertIn("cannot load adapter", generated[1] + generated[2])
                self.assertEqual(workspace_tree(root), before)

    def test_installed_grandfather_reactivation_after_source_edit(self):
        for nested in (False, True):
            with self.subTest(nested=nested):
                repo, root = self.new(f"adoption-edit-{nested}", nested)
                plant_source_regions(root)
                initial = REGION_SOURCE.replace("| #10 |", REFUSED + "| #10 |", 1)
                (root / ROW_PATH).write_text(initial, encoding="utf-8")
                (root / "inventory.json").write_text(json.dumps({
                    ROW_PATH: hashlib.sha256(initial.encode("utf-8")).hexdigest()}), encoding="utf-8")
                configure(root, grandfather=True)
                run = lambda *args: self.invoke(self.candidate, repo, root, *args)
                result = run("views", "generate")
                final = (root / ROW_PATH).read_text(encoding="utf-8")
                expected = diagnostic(final)
                self.assertEqual((result[0], result[2]), (1, ""), result)
                self.assertIn(expected, result[1].splitlines())
                self.assert_outputs(root, final)
                self.assertEqual(run("check"), (1, expected + "\n", ""))
                before = workspace_bytes(root)
                self.assertEqual(run("views", "generate"), (1, expected + "\n", ""))
                self.assertEqual(workspace_bytes(root), before)
                self.assertEqual(run("check"), (1, expected + "\n", ""))

    def test_no_declaration_installed_base_parity_root_and_nested(self):
        for nested in (False, True):
            with self.subTest(nested=nested):
                old_repo, old_root = self.new(f"plain-base-{nested}", nested, tables=False)
                new_repo, new_root = self.new(f"plain-candidate-{nested}", nested, tables=False)
                for args in (("list",), ("views", "generate"), ("check",),
                             ("views", "generate"), ("check",)):
                    old = self.invoke(self.baseline, old_repo, old_root, *args)
                    new = self.invoke(self.candidate, new_repo, new_root, *args)
                    self.assertEqual(old[0], 0, old)
                    if args == ("list",):
                        # Eight checks joined the fixed generic order after the
                        # pinned base: the workspace routing-table and
                        # allocation-sidecar checks (docs/contract.md), the P1-7
                        # executable-prose detector, the P1-7 agent-test
                        # coverage ratchet, the PR-only shrinkage guard (placed
                        # before model-routing), the PK-8 packs-ratchet guard and
                        # the PK-12 packs-isolation and adapt-facts guards.
                        # A plain workspace produces no finding from any of them,
                        # so the candidate inventory is the base's own list with
                        # those eight lines appended and nothing else moved.
                        added = ("shrinkage pr Check the diff deletes no test, "
                                 "adds no skip and weakens no criterion\n"
                                 "model-routing always Check the workspace "
                                 "routing table\n"
                                 "allocation-valid always Check the workspace "
                                 "allocation sidecar\n"
                                 "permissions-ledger always Check the workspace "
                                 "standing-permission ledger (SP-1)\n"
                                 "packs-current always Check every [[packs]] entry's "
                                 "bytes match what it records (PK-4a)\n"
                                 "packs-ratchet always Check selected packs' "
                                 "declared checks and the objective_score ratchet (PK-8)\n"
                                 "packs-isolation pr Check an adaptation PR edits "
                                 "only its declared targets and owned spans (PK-12)\n"
                                 "adapt-facts pr Check a Semantic PR's Facts block "
                                 "bytes match its recorded digest (PK-12)\n"
                                 "executable-prose always Check prose commands "
                                 "resolve against the live parser\n"
                                 "agent-test-coverage-floor always Check agent-test "
                                 "coverage has not regressed below its floor\n")
                        self.assertEqual(new, (old[0], old[1] + added, old[2]))
                    else:
                        self.assertEqual(new, old)
                self.assertEqual(read_targets(new_root), read_targets(old_root))
                self.assertEqual(workspace_bytes(new_root), workspace_bytes(old_root))
                # Nontrivial legacy graph and generated bytes, not just empty
                # views: both packages must project the authored header edge.
                self.assertIn(b"campaign:tires raises/critique issue:owner/repo#77",
                              (new_root / "edges.md").read_bytes())
                self.assertNotIn(b"issue:owner/repo#7 ",
                                 (new_root / "edges.md").read_bytes())
                self.assertNotIn(b"declared-tables", self.invoke(
                    self.candidate, new_repo, new_root, "list")[1].encode())


if __name__ == "__main__":
    unittest.main()
