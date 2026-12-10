"""Generic bound effects for the transition runner.

Adapters choose paths, authored template substitutions, table headers/keys and
stable post markers. These helpers do not know a workspace's workflow or grant
authority to act. Factories and probes are read-only; apply rechecks live state.

File writers cooperate through a short-lived per-target lock and publish a
whole file atomically. An unrelated editor must still not write concurrently.
GitHub has no atomic marker-conditional POST: use one writer per marker, as for
the workflow's task reservations. A retry or a post observed before application
is skipped; this is not an exactly-once guarantee across concurrent machines.
"""
from collections.abc import Mapping
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import tempfile

from .markdown import markdown_heading_anchors
from .records import _live_lines
from .templates import TASK_ID, _cells, _tables, read_task_rows
from .transitions import Effect


def _target(root, path):
    root = Path(root).resolve(strict=True)
    relative = Path(path)
    if (not root.is_dir() or relative.is_absolute() or not relative.parts
            or ".." in relative.parts or relative.drive
            or not relative.as_posix().isprintable()):
        raise ValueError("effect path must be a relative file inside the workspace")
    current = root
    for part in relative.parts:
        current /= part
        # Reject aliases (including dangling symlinks), not just resolved escapes.
        if current.is_symlink():
            raise ValueError(f"effect path must not traverse symlinks: {relative}")
    return current, relative.as_posix()


def _read(path):
    try:
        mode = path.stat().st_mode
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(mode):
        raise ValueError("effect target must be a regular file")
    return path.read_bytes()


@contextmanager
def _lock(path):
    lock = path.with_name("." + path.name + ".otto-effect-lock")
    try:
        lock.mkdir()
    except FileExistsError as exc:
        raise ValueError(f"effect target is locked: {path.name}; inspect before retry") from exc
    try:
        yield
    finally:
        lock.rmdir()


def _publish(path, old, new):
    # The temporary file is on the same filesystem as the target. Replacing
    # never exposes a partially written row or record to readers.
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".otto-effect-",
                                         delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(new)
        if old is None:
            # Exclusive publication also refuses a non-cooperating creator.
            try:
                os.link(temporary, path)
            except FileExistsError as exc:
                if not path.is_symlink() and _read(path) == new:
                    return False
                raise ValueError("effect target appeared during creation") from exc
        else:
            if path.is_symlink() or _read(path) != old:
                raise ValueError("effect target changed during application; inspect before retry")
            os.chmod(temporary, stat.S_IMODE(path.stat().st_mode))
            os.replace(temporary, path)
        return True
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _file_effect(root, path, description, transform, *, create=False):
    # Anchor the root now so a later cwd change cannot redirect a bound effect.
    root = Path(root).resolve(strict=True)
    _, relative = _target(root, path)

    def locate():
        return _target(root, relative)[0]

    def needed():
        old = _read(locate())
        return transform(old) != old

    def apply():
        target = locate()
        old = _read(target)
        if transform(old) == old:
            return None
        if create:
            target.parent.mkdir(parents=True, exist_ok=True)
        target = locate()
        with _lock(target):
            target = locate()
            old = _read(target)
            new = transform(old)
            if new == old:
                return None
            return relative if _publish(target, old, new) else None

    return Effect(f"{description} {relative}", "change", needed, apply)


def record_from_template(root, path, template: str,
                         replacements: Mapping[str, str] | None = None, *,
                         previous: str | None = None) -> Effect:
    """Write an authored template's text with literal, one-pass substitutions.

    The adapter reads the template (which may be a packaged template), chooses
    its placeholders and passes the exact text. Unused replacement keys are an
    error. No interpolation syntax is imposed on the rest of the document.
    Without previous, create only or skip identical content. An explicit
    previous snapshot permits an update but never silently replaces other bytes.
    """
    if not isinstance(template, str) or (previous is not None and not isinstance(previous, str)):
        raise ValueError("template and previous record must be text")
    if replacements is not None and not isinstance(replacements, Mapping):
        raise ValueError("template replacements must be a mapping")
    values = dict(replacements or {})
    for key, value in values.items():
        if not isinstance(key, str) or not key or not isinstance(value, str) or key not in template:
            raise ValueError("template replacement needs a nonempty existing literal and text value")
    if values:
        # Longest first when literal keys overlap. Never substitute inside a
        # replacement inserted by this render.
        pattern = re.compile("|".join(re.escape(key) for key in sorted(values, key=len, reverse=True)))
        seen = set()

        def substitute(match):
            seen.add(match[0])
            return values[match[0]]

        template = pattern.sub(substitute, template)
        if seen != values.keys():
            raise ValueError("template replacements overlap and leave an unused key")
    desired = template.encode("utf-8")
    expected = previous.encode("utf-8") if previous is not None else None

    def transform(old):
        if old == desired or old == expected:
            return desired
        raise ValueError("record differs from template and expected previous content")

    return _file_effect(root, path, "record", transform, create=previous is None)


def _cell_value(value):
    if (not isinstance(value, str) or value != value.strip() or "|" in value
            or (value and value.splitlines() != [value])):
        raise ValueError("table cell must be trimmed, single-line text without pipes")


def _section_span(text, section):
    """(start, stop) 0-based live-line indices of one level-2 section, or None.

    Fenced code is masked by _live_lines, as in Otto's existing section rule;
    the span runs to the next heading of level 2 or higher.
    """
    if section is None:
        return None
    live = _live_lines(text)
    starts = [i for i, line in enumerate(live)
              for level, title, _ in markdown_heading_anchors(line)
              if level == 2 and title == section]
    if len(starts) != 1:
        return None
    start = starts[0]
    stop = next((i for i in range(start + 1, len(live))
                 if any(level <= 2 for level, _, _ in markdown_heading_anchors(live[i]))),
                len(live))
    return start, stop


def _row_effect(root, path, header, key, key_column, task_id, columns, change, verb,
                *, section=None, compound_key=None, expected=None):
    if (not isinstance(header, tuple) or len(header) < 2
            or not all(isinstance(value, str) and value for value in header)):
        raise ValueError("table header must be a tuple of at least two named columns")
    for value in header:
        _cell_value(value)
    if len(set(header)) != len(header):
        raise ValueError("table header has duplicate columns")
    legacy_form = key is not None
    compound_form = compound_key is not None
    if legacy_form == compound_form:
        raise ValueError("row selection needs exactly one of a single key or a compound key")
    key_columns = ()
    compound_pairs = ()
    key_index = None
    if compound_form:
        if task_id or key_column is not None:
            raise ValueError("compound key selection cannot use task_id or key_column")
        if (not isinstance(compound_key, (tuple, list)) or not compound_key):
            raise ValueError("compound key must be a nonempty sequence of (column, value) pairs")
        seen_columns = []
        for pair in compound_key:
            if (not isinstance(pair, (tuple, list)) or len(pair) != 2
                    or not isinstance(pair[0], str) or pair[0] not in header):
                raise ValueError("compound key columns must be members of the header")
            _cell_value(pair[1])
            if not pair[1]:
                raise ValueError("compound key values must not be empty")
            seen_columns.append(pair[0])
            compound_pairs += ((pair[0], pair[1]),)
        if len(set(seen_columns)) != len(seen_columns):
            raise ValueError("compound key columns must be distinct")
        key_columns = tuple(seen_columns)
    else:
        _cell_value(key)
        if not key:
            raise ValueError("table row key must not be empty")
        key_column = header[0] if key_column is None else key_column
        if key_column not in header:
            raise ValueError("unknown table key column")
        if task_id and (key_column != header[0] or not TASK_ID.fullmatch(key)):
            raise ValueError("task ID selection requires a valid ID in the first column")
        key_columns = (key_column,)
        key_index = header.index(key_column)
    if section is not None and (not isinstance(section, str) or not section
                                or section != section.strip() or "\n" in section or "\r" in section):
        raise ValueError("section must be a nonempty literal level-2 heading title")
    expected_cells = None
    if expected is not None:
        if not isinstance(expected, Mapping):
            raise ValueError("expected row values must be a mapping of column to cell text")
        expected_cells = {}
        for column, value in expected.items():
            if column not in header:
                raise ValueError("expected row values must name header columns")
            _cell_value(value)
            expected_cells[column] = value
    if not columns or any(column not in header or column in key_columns for column in columns):
        raise ValueError("table updates must name non-key columns in the header")
    compound_indexes = tuple(header.index(column) for column, _ in compound_pairs)
    key_label = compound_pairs if compound_form else key

    def transform(old):
        if old is None:
            raise ValueError("table file does not exist")
        text = old.decode("utf-8")
        lines = text.splitlines(keepends=True)
        span = _section_span(text, section) if section is not None else None
        if section is not None and span is None:
            raise ValueError(f"expected exactly one level-2 section {section!r}")
        def in_span(line_number):
            return span is None or span[0] < line_number <= span[1]
        if task_id:
            matches = [(row.line, row.well_formed) for row in read_task_rows(text, header)
                       if row.task_id == key and in_span(row.line)]
        elif compound_form:
            matches = [(line, len(cells) == len(header))
                       for found, _, rows in _tables(text) if found == header
                       for line, cells in rows if in_span(line)
                       and all(index < len(cells) for index in compound_indexes)
                       and all(cells[index] == value
                               for index, (_, value) in zip(compound_indexes, compound_pairs))]
        else:
            matches = [(line, len(cells) == len(header))
                       for found, _, rows in _tables(text) if found == header
                       for line, cells in rows if in_span(line)
                       and key_index < len(cells) and cells[key_index] == key]
        if len(matches) != 1 or not matches[0][1]:
            raise ValueError(f"expected exactly one well-formed table row for {key_label!r}")
        line_number = matches[0][0]
        line = lines[line_number - 1]
        cells = _cells(line)
        live_cells = dict(zip(header, cells[:len(header)]))
        changes = change(dict(live_cells))
        for column, value in changes.items():
            _cell_value(value)
        if all(live_cells[column] == value for column, value in changes.items()):
            return old
        if expected_cells is not None:
            for column, value in expected_cells.items():
                if live_cells[column] != value:
                    raise ValueError(
                        f"table row changed since preflight in column {column!r}; inspect before retry")
        # Retain row delimiters, indentation, each cell's surrounding spaces,
        # its line ending, and every byte outside the selected cells.
        body = line.rstrip("\r\n")
        ending = line[len(body):]
        parts = body.split("|")
        offset = int(body.lstrip().startswith("|"))
        for column, value in changes.items():
            _cell_value(value)
            index = offset + header.index(column)
            raw = parts[index]
            if raw.strip() == value:
                continue
            if raw.strip():
                left = raw[:len(raw) - len(raw.lstrip())]
                right = raw[len(raw.rstrip()):]
            else:
                left, right = raw[:1], raw[1:]
            parts[index] = left + value + right
        lines[line_number - 1] = "|".join(parts) + ending
        return "".join(lines).encode("utf-8")

    return _file_effect(root, path, f"{verb} {key} in", transform)


def update_table_row(root, path, header: tuple[str, ...], key: str | None,
                     updates: Mapping[str, str], *, key_column: str | None = None,
                     task_id: bool = False, section: str | None = None,
                     compound_key=None, expected: Mapping[str, str] | None = None) -> Effect:
    """Set named cells of one live, exact-header table row.

    The default key is an exact first-cell match. Select another key column,
    or use task_id=True to reuse Otto's leading task ID reader (including
    bold/code IDs). With compound_key, pass an ordered sequence of
    (column, value) pairs and omit key; a row matches only when every pair
    matches. section scopes the search to one level-2 section. expected is
    a preflight snapshot of named cells; when given, an intervening edit to
    any of them refuses at apply with zero writes, while unrelated edits are
    preserved. Supplying both key forms, or neither, is a ValueError.
    Ambiguous, absent and malformed target rows refuse rather than append.
    """
    if not isinstance(updates, Mapping):
        raise ValueError("table updates must be a mapping")
    updates = dict(updates)
    for value in updates.values():
        _cell_value(value)
    return _row_effect(root, path, header, key, key_column, task_id, tuple(updates),
                       lambda cells: updates, "update row",
                       section=section, compound_key=compound_key, expected=expected)


def tick_table_row(root, path, header: tuple[str, ...], key: str, *,
                   column: str = "Progress", suffix: str | None = None,
                   key_column: str | None = None, task_id: bool = False) -> Effect:
    """Set a leading [ ] to [x], preserving its suffix unless explicitly given.

    An already ticked row is unchanged with no suffix, or updated to the same
    requested completed text. The adapter supplies the required proof link or
    other record-specific suffix; this generic operation does not judge it.
    """
    if suffix is not None:
        _cell_value(suffix)

    def change(cells):
        value = cells[column]
        if not re.match(r"^\[(?: |x)\](?:\s|$)", value):
            raise ValueError("tick requires a leading [ ] or [x]")
        return {column: ("[x]" + value[3:] if suffix is None
                         else "[x]" + (" " + suffix if suffix else ""))}

    return _row_effect(root, path, header, key, key_column, task_id, (column,), change, "tick row")


def _repository_name(repo):
    """One owner/name rule for every GitHub call Otto makes."""
    if (not isinstance(repo, str)
            or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9_.-]+", repo)
            or repo.split("/")[1] in (".", "..")):
        raise ValueError("GitHub repository must be owner/name")
    return repo


def _repository(repo):
    return "/repos/" + _repository_name(repo) + "/issues"


def _single_line(value, label):
    if not isinstance(value, str) or not value or value != value.strip() or not value.isprintable():
        raise ValueError(f"{label} must be a nonempty printable line")


def _marked_body(body, marker):
    _single_line(marker, "post marker")
    if not isinstance(body, str):
        raise ValueError("post body must be text")
    if marker in body.splitlines():
        return body
    return body + ("\n\n" if body else "") + marker


def _api(method, endpoint, payload=None):
    command = ["gh", "api", "--hostname", "github.com", "--method", method, endpoint]
    if payload is not None:
        command += ["--input", "-"]
    # Do not echo body, stderr or arbitrary API response in a board receipt.
    try:
        result = subprocess.run(command, input=json.dumps(payload) if payload is not None else "",
                                capture_output=True, encoding="utf-8", timeout=60, check=False)
    except (OSError, UnicodeError, subprocess.TimeoutExpired) as exc:
        raise ValueError(f"gh api {method} {endpoint} could not complete") from exc
    if result.returncode:
        raise ValueError(f"gh api {method} {endpoint} failed (exit {result.returncode})")
    try:
        return json.loads(result.stdout)
    except ValueError as exc:
        raise ValueError(f"gh api {method} {endpoint} returned invalid JSON") from exc


def _has_marker(endpoint, marker, *, issues):
    page = 1
    while True:
        query = ("state=all&" if issues else "") + f"per_page=100&page={page}"
        items = _api("GET", endpoint + "?" + query)
        if not isinstance(items, list) or len(items) > 100:
            raise ValueError("GitHub marker lookup did not return an issue/comment page")
        for item in items:
            if not isinstance(item, dict):
                raise ValueError("GitHub marker lookup returned a malformed item")
            if issues and "pull_request" in item:
                continue
            if "body" not in item or (item["body"] is not None and not isinstance(item["body"], str)):
                raise ValueError("GitHub marker lookup returned a malformed body")
            if marker in (item["body"] or "").splitlines():
                return True
        if len(items) < 100:
            return False
        page += 1


def _post_effect(name, endpoint, payload, marker, url_pattern, *, issues):
    def needed():
        return not _has_marker(endpoint, marker, issues=issues)

    def apply():
        if not needed():
            return None
        result = _api("POST", endpoint, payload)
        url = result.get("html_url") if isinstance(result, dict) else None
        if not isinstance(url, str) or not re.fullmatch(url_pattern, url, re.IGNORECASE):
            raise ValueError("GitHub POST returned no confirmed issue/comment URL; inspect before retry")
        return url

    return Effect(name, "post", needed, apply)


def create_issue(repo: str, title: str, body: str, marker: str, *,
                 labels: tuple[str, ...] = ()) -> Effect:
    """Create an issue unless its exact marker line already exists in any issue.

    Closed issues count; pull requests do not. Markers must be stable and unique
    for the intended post. The body is sent as JSON on stdin, never shell text.
    """
    endpoint = _repository(repo)
    _single_line(title, "issue title")
    body = _marked_body(body, marker)
    if not isinstance(labels, (tuple, list)):
        raise ValueError("issue labels must be a sequence of names")
    for label in labels:
        _single_line(label, "issue label")
    payload = {"title": title, "body": body, "labels": list(labels)}
    pattern = r"https://github\.com/" + re.escape(repo) + r"/issues/[1-9][0-9]*"
    return _post_effect(f"create issue in {repo}: {marker}", endpoint, payload, marker,
                        pattern, issues=True)


def comment_issue(repo: str, number: int, body: str, marker: str) -> Effect:
    """Post one comment unless the exact marker line exists on that issue."""
    base = _repository(repo)
    if type(number) is not int or number < 1:
        raise ValueError("GitHub issue number must be a positive integer")
    body = _marked_body(body, marker)
    endpoint = f"{base}/{number}/comments"
    pattern = (r"https://github\.com/" + re.escape(repo)
               + rf"/issues/{number}#issuecomment-[1-9][0-9]*")
    return _post_effect(f"comment on {repo}#{number}: {marker}", endpoint, {"body": body},
                        marker, pattern, issues=False)
