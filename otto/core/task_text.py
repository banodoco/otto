"""Shared Markdown task rows and source locations, independent of workspace policy.

Template, record and dated-work readers use the same physical table parser.
An individual reader may impose stricter inventory or proof requirements.
"""
from __future__ import annotations

from dataclasses import dataclass
import re

from ..ids import LocatedError, SourceLocation


NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
TASK_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9]*(?:[.-][A-Za-z0-9]+)*")
LINK = re.compile(r'(?<!!)\[[^\]\n]+\]\(([^)\n]+)\)')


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


_TASK_HEADERS = ("Task / outcome", "Task", "Unit / outcome", "Unit")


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


def _task_table(header: tuple[str, ...], task_header: tuple[str, ...] | None) -> bool:
    """Whether ``header`` names one of the task tables ``read_task_rows`` reads."""
    if task_header is not None:
        return header == task_header
    return header[0] in _TASK_HEADERS or bool({"Route", "Progress"}.intersection(header))


def _table_break(text: str):
    """Yield ``(header, header line, row line)`` for a table cut from its rows by a blank line.

    ``_tables`` ends a row run at a blank line, so this shape leaves the table
    reading as empty and silently loses every row beneath it. ``otto/tables.py``'s
    ``select_table`` already refuses the equivalent shape as an orphan row at its
    own line; this names the same offender for the frozen reader. A genuinely
    empty table (prose or end of file) and a second table's header under the
    blank line are not this shape.
    """
    lines = live_lines(text)
    index = 0
    while index + 2 < len(lines):
        header = _cells(lines[index])
        separator = _cells(lines[index + 1])
        if (not header or _separator(header) or not _separator(separator)
                or len(header) != len(separator)):
            index += 1
            continue
        header_line = index + 1
        index += 2
        if lines[index].strip():
            continue
        cursor = index
        while cursor < len(lines) and not lines[cursor].strip():
            cursor += 1
        cells = _cells(lines[cursor]) if cursor < len(lines) else None
        following = _cells(lines[cursor + 1]) if cursor + 1 < len(lines) else None
        if (cells is not None and len(cells) == len(header)
                and not (_separator(following) and len(following) == len(cells))):
            yield header, header_line, cursor + 1
        index = cursor


def _tables(text: str):
    """Yield live table headers, their authored lines, and consecutive data rows."""
    lines = live_lines(text)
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


def read_task_rows(text: str, task_header: tuple[str, ...] | None = None, *,
                   path: str = "tasks.md") -> tuple[TaskRow, ...]:
    """Read live task tables, in source order, without enforcing a pack policy.

    With a header, match it exactly (including workspace-specific shapes).
    Otherwise recognize Task and Unit tables, and tables with Route or Progress
    columns, for report consumers.
    Empty, correctly sized scaffold rows are not tasks. Nonempty malformed
    rows remain visible so strict packs cannot silently lose work.
    A task table without a ``Progress`` column reads open (``[ ]``): its
    execution state lives on the task event ref, which callers overlay.
    A recognized table whose header and separator are cut from their own rows by
    a blank line is refused at that row through ``path`` rather than read as an
    empty table.
    """
    for header, header_line, row_line in _table_break(text):
        if _task_table(header, task_header):
            raise LocatedError(
                SourceLocation(path, row_line),
                f"orphan table row in {path}: the header at line {header_line} is "
                f"separated from its rows by a blank line, which would silently "
                f"read as an empty table; remove the blank line")
    result = []
    for header, _, rows in _tables(text):
        if not _task_table(header, task_header):
            continue
        for line, cells in rows:
            well_formed = len(cells) == len(header)
            if well_formed and not any(cells):
                continue
            fields = dict(zip(header, cells))
            task_id, outcome = _task_cell(cells[0])
            progress = fields.get("Progress", "[ ]" if header[0] in _TASK_HEADERS
                                  and "Focused proof" in header else "")
            result.append(TaskRow(
                task_id, outcome, fields.get("Depends on", ""),
                progress, fields.get("Focused proof", ""),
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
