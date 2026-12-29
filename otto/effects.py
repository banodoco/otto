"""Generic bound effects for the transition runner.

Adapters choose paths, authored template substitutions, table headers/keys and
stable post markers. These helpers do not know a workspace's workflow or grant
authority to act. Factories and probes are read-only; apply rechecks live state.

File writers cooperate through a short-lived per-target lock and publish a
whole file atomically. An unrelated editor must still not write concurrently.
GitHub writes use the safe-send attempt fence. The deployment must supply
one durable authoritative operation database shared by every caller; a
marker scan is discovery only, never proof that an attempt did not occur.

The board grammar itself lives in exactly one place: :mod:`otto.core.board_codec`
owns parsing, formatting and validation of a board message and
:mod:`otto.core.board_reader` owns the canonical markers and continuation
grammar; this module imports them rather than re-deriving them, and owns the
board write transport (:func:`post_message`). The public transport/credential
seam for board I/O is
:func:`github_api`, :func:`github_cli_api`, :func:`board_transport_mode`,
:func:`board_credentials`, :func:`gh_board_credentials` and
:func:`board_binding`; no ``_``-private transport or binding is reached.
"""
from collections.abc import Iterable, Mapping
from contextlib import closing, contextmanager
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import subprocess
import tempfile

from .ids import RecordRef, SourceLocation
from .tables import select_table
from .templates import TASK_ID
from .transitions import Effect, ResourceKey
from .send import (Confirmation, Credentials, Destination, SendEffect, SendError,
                   SendRecord, SendSpec, SQLiteStore, content_digest, safe_send)
from .core.board_codec import (BoardFormatError, BoardMessage, _validate_header_value,
                               format_message, validate_body_form, validate_task_field)
from .core.board_reader import message_marker

#: The pack's promotion-readback validator, declared at import (§2 forbids
#: ``engine`` from importing ``packs``).  See :func:`register_promotion_outcome`.
_PROMOTION_OUTCOME = None


def register_promotion_outcome(reader) -> None:
    """Declare the pack validator binding a MERGED citation to a readback."""
    global _PROMOTION_OUTCOME
    _PROMOTION_OUTCOME = reader


__all__ = [
    "board_binding",
    "board_credentials",
    "board_transport",
    "board_transport_mode",
    "comment_issue",
    "create_issue",
    "gh_board_credentials",
    "github_api",
    "github_cli_api",
    "logical_board_comment",
    "post_message",
    "record_from_template",
    "record_revision",
    "register_promotion_outcome",
    "software_run_citation",
    "span_effect",
    "tick_table_row",
    "update_table_row",
]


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


def _file_effect(root, path, description, transform, *, create=False,
                 workspace=None, span="", schema="record-md-v1"):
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

    # The durable change identity of a file effect names the exact content it
    # intends to write -- never its label alone. A file write with a new payload
    # is therefore a new intent (``change_identity`` folds ``payload`` in),
    # while an unchanged replan of the same bytes keeps its identity and
    # reconciles under the durable journal.
    try:
        intended = transform(_read(locate()))
    except Exception:
        intended = None
    payload = (hashlib.sha256(intended).hexdigest()
               if isinstance(intended, (bytes, bytearray)) else None)

    # ``target`` is bound only when the caller names the record's home: the
    # effect never invents one, so an effect built without a workspace keeps
    # committing on its commit's own key exactly as before. ``workspace`` names
    # the home so distinct workspaces never share a slot (see ``ResourceKey``).
    target_key = None
    if workspace is not None:
        try:
            target_key = ResourceKey(workspace, relative, span, schema).as_tuple()
        except ValueError:
            target_key = None

    return Effect(f"{description} {relative}", "change", needed, apply,
                  target=target_key, payload=payload)


def record_revision(path) -> str:
    """The content digest that names a record's revision (``absent`` if missing)."""
    data = _read(Path(path))
    return "absent" if data is None else hashlib.sha256(data).hexdigest()


def span_effect(root, path, span: str, transform, *, verb: str = "rewrite") -> Effect:
    """Rewrite only ``span``'s delimited region of a shared record.

    The owned region is ``<!-- span:NAME -->`` … ``<!-- /span:NAME -->``. Every
    byte outside it — a foreign owner's span — is preserved unchanged, and the
    existing per-target lock and atomic whole-file publication still apply. A
    missing or duplicated marker refuses rather than guess which region is owned.
    """
    if (not isinstance(span, str) or not span or span != span.strip()
            or any(c.isspace() for c in span)):
        raise ValueError("span must be one nonempty token")
    marker = re.escape(span)
    pattern = re.compile(
        rf"<!--\s*span:{marker}\s*-->(?P<body>.*?)<!--\s*/span:{marker}\s*-->", re.S)

    def rewrite(old):
        if old is None:
            raise ValueError(f"record {path} does not exist; cannot {verb} span {span!r}")
        text = old.decode("utf-8")
        matches = list(pattern.finditer(text))
        if len(matches) != 1:
            raise ValueError(
                f"span {span!r} must appear exactly once in {path}; found {len(matches)}")
        match = matches[0]
        return (text[:match.start("body")] + transform(match.group("body"))
                + text[match.end("body"):]).encode("utf-8")

    return _file_effect(root, path, f"{verb} span {span} of", rewrite)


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


def _row_effect(root, path, header, key, key_column, task_id, columns, change, verb,
                *, section=None, heading_level=2, match="one", compound_key=None,
                expected=None):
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
    if section is not None and (not isinstance(section, str) or not section
                                or section != section.strip() or "\n" in section or "\r" in section):
        raise ValueError("section must be a nonempty literal heading title")
    if isinstance(heading_level, bool) or not isinstance(heading_level, int) or not 1 <= heading_level <= 6:
        raise ValueError("table heading level must be between 1 and 6")
    if match not in ("one", "all"):
        raise ValueError("table match must be 'one' or 'all'")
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
    # Bind the same relative text to the table reader and the guarded file effect.
    path = Path(path).as_posix()

    def transform(old):
        if old is None:
            raise ValueError("table file does not exist")
        text = old.decode("utf-8")
        lines = text.splitlines(keepends=True)
        # Reads and writes share the one located selector: the same
        # resolution that reads a row also addresses its write, so a key
        # outside the selected section can never be updated through it.
        located = select_table(
            text, owner=RecordRef("table", path),
            owner_source=SourceLocation(path, 1), table=path, document=".",
            header=header, heading=section, heading_level=heading_level,
            match=match, layout="omit",
            key_column=None if compound_form else key_columns[0],
            leading_token=bool(task_id),
            key_value=None if compound_form else key)
        selected = (located.row_matching(compound_pairs) if compound_form
                    else located.row(key))
        line_number = selected.source.line
        line = lines[line_number - 1]
        live_cells = dict(selected.cells)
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
                     heading_level: int = 2, match: str = "one",
                     compound_key=None, expected: Mapping[str, str] | None = None) -> Effect:
    """Set named cells of one live, exact-header table row.

    The default key is an exact first-cell match. Select another key column,
    or use task_id=True to reuse Otto's leading task ID reader (including
    bold/code IDs). With compound_key, pass an ordered sequence of
    (column, value) pairs and omit key; a row matches only when every pair
    matches. section scopes the search to one literal heading at heading_level
    (default 2). match="one" (default) refuses more than one exact-header
    table in scope; match="all" combines matched tables in document order
    while still refusing duplicate keys across them. expected is a preflight
    snapshot of named cells; when given, an intervening edit to any of them
    refuses at apply with zero writes, while unrelated edits are preserved.
    Supplying both key forms, or neither, is a ValueError. Ambiguous, absent
    and malformed target rows refuse rather than append.
    """
    if not isinstance(updates, Mapping):
        raise ValueError("table updates must be a mapping")
    updates = dict(updates)
    for value in updates.values():
        _cell_value(value)
    return _row_effect(root, path, header, key, key_column, task_id, tuple(updates),
                       lambda cells: updates, "update row",
                       section=section, heading_level=heading_level, match=match,
                       compound_key=compound_key, expected=expected)


def software_run_citation(target, merged, receipt, original):
    """Bind the existing task-close row effect to a confirmed promotion.

    A corrected readback must still identify the original operation and
    content. Never reissue the operation or copy a writer's proposed Progress.

    §2 forbids ``engine`` from importing ``packs`` and the readback validator
    lives with the promotion machinery, so it arrives through
    :func:`register_promotion_outcome` instead of an import.
    """
    reader = _PROMOTION_OUTCOME
    if reader is None:
        raise ValueError("MERGED requires a confirmed integration readback; "
                         "no promotion readback reader is registered")
    if reader(target, merged.event_id, receipt.writer) != "confirmed":
        raise ValueError("MERGED requires a confirmed integration readback")
    run = receipt.run
    citation = (f"{target.target_identity}@{target.head} "
                f"READY-PROOF {original.reference}@{original.head} ({original.run}/{original.run_attempt}) "
                f"{receipt.venue} {run.workflow} {run.run}/{run.attempt} {run.conclusion}")
    if run.red:
        base = receipt.base_run
        citation += f" vs {base.run}/{base.attempt} failures " + ", ".join(sorted(run.failures))
    citation += f" receiver {receipt.receiver}"
    _cell_value(citation)
    return citation


def tick_table_row(root, path, header: tuple[str, ...], key: str, *,
                   column: str = "Progress", suffix: str | None = None,
                   key_column: str | None = None, task_id: bool = False,
                   section: str | None = None, heading_level: int = 2,
                   match: str = "one") -> Effect:
    """Set a leading [ ] to [x], preserving its suffix unless explicitly given.

    An already ticked row is unchanged with no suffix, or updated to the same
    requested completed text. The adapter supplies the required proof link or
    other record-specific suffix; this generic operation does not judge it.
    """
    if suffix is not None:
        _cell_value(suffix)

    def change(cells):
        return {column: _ticked_cell(cells[column], suffix)}

    return _row_effect(root, path, header, key, key_column, task_id, (column,),
                       change, "tick row", section=section,
                       heading_level=heading_level, match=match)


def _ticked_cell(value: str, suffix: str | None) -> str:
    """``value`` with its leading box ticked, keeping the tail unless replaced."""
    if not re.match(r"^\[(?: |x)\](?:\s|$)", value):
        raise ValueError("tick requires a leading [ ] or [x]")
    return "[x]" + value[3:] if suffix is None else "[x]" + (" " + suffix if suffix else "")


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


def board_binding(repo=None):
    """Deployment sender shared by every caller, including fresh role shells."""
    from .engine.board_sender import resolve
    return resolve(repo)


class _ApiStatus(ValueError):
    """A GitHub board request that returned an unexpected HTTP status.

    Only the integer status crosses this seam: never a response body, header,
    token or raw transport text. The status lets the credential preflight tell
    a GitHub App installation token's 403 apart from 401/other failures.
    """

    def __init__(self, status):
        self.status = status
        super().__init__("GitHub board request did not return the required status")


def github_api(method, endpoint, payload=None, *, credentials):
    """The public fixed-authority HTTPS REST transport; never retry or redirect.

    Only the original fixed GitHub API authority receives the token. No
    response body, header, token or raw transport error crosses this seam: an
    unexpected status is reported only as its integer code.
    """
    if method not in ("GET", "POST", "PATCH") or not endpoint.startswith("/") or endpoint.startswith("//"):
        raise ValueError("invalid GitHub board request")
    # The REST path owns exactly one secret component; a credential object
    # without it belongs to another transport and is refused, never crashed on.
    token = dict(credentials.values).get("token")
    if not token:
        raise SendError("credentials")
    if isinstance(payload, (dict, list)):
        try:
            payload = json.dumps(payload, ensure_ascii=True).encode("ascii")
        except (TypeError, ValueError):
            raise ValueError("invalid GitHub board request") from None
    elif payload is not None and not isinstance(payload, (bytes, bytearray, str)):
        raise ValueError("invalid GitHub board request")
    connection = None
    status = None
    body = None
    try:
        connection = http.client.HTTPSConnection("api.github.com", timeout=60)
        connection.request(method, endpoint, body=payload, headers={
            "Authorization": "Bearer " + token,
            "Accept": "application/vnd.github+json",
            "Content-Type": "application/json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "otto-board-send",
        })
        response = connection.getresponse()
        status, body = response.status, response.read()
    except Exception:
        status, body = None, None
    finally:
        if connection is not None:
            try:
                connection.close()
            except Exception:
                pass
    if status is None:
        raise ValueError("GitHub board request could not be verified")
    if status != (201 if method == "POST" else 200):
        raise _ApiStatus(status)
    try:
        return json.loads(body)
    except Exception:
        raise ValueError("GitHub board request could not be verified") from None

_GH_COMMENT_URL = re.compile(
    r"https://github\.com/(?P<repo>[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9_.-]+)"
    r"/issues/(?P<number>[1-9][0-9]*)#issuecomment-(?P<comment>[1-9][0-9]*)\Z")
_GH_ISSUE_URL = re.compile(
    r"https://github\.com/(?P<repo>[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9_.-]+)"
    r"/issues/(?P<number>[1-9][0-9]*)\Z")
# The board destination is a REST path; its first two segments are the repository.
_GH_TARGET = re.compile(r"/repos/([^/\s]+/[^/\s]+)(?:/\S*)?\Z")


def board_transport_mode():
    """Which board transport the deployment selected: "gh" CLI or raw-token "rest".

    An explicit OTTO_BOARD_TRANSPORT wins. Otherwise a raw GH_TOKEN or
    GITHUB_TOKEN keeps the unchanged REST path. A GitHub App broker host holds
    no raw token and blocks ``gh auth token``, so its authenticated ``gh`` CLI
    is the only credential it has, and the preflight below decides whether that
    CLI is really authenticated for the target repository.
    """
    mode = os.environ.get("OTTO_BOARD_TRANSPORT", "").strip().lower()
    if mode not in ("", "gh", "rest"):
        raise SendError("credentials")
    if mode:
        return mode
    return "rest" if (os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")) else "gh"


def _gh_run(arguments, body=""):
    """The single ``gh`` subprocess seam for the broker CLI transport.

    The host's ``gh`` is its own credential: on a GitHub App broker host it is
    a wrapper that mints a short-lived installation token per call and exits 4
    on anything it will not serve. No token, response header or raw stderr text
    crosses this boundary; only a status and a captured stdout line do.
    """
    try:
        result = subprocess.run(["gh", *arguments], input=body, capture_output=True,
                                encoding="utf-8", timeout=60, check=False)
        return result.returncode, result.stdout or ""
    except (OSError, UnicodeError, subprocess.TimeoutExpired):
        return 127, ""


def github_cli_api(method, endpoint, payload=None, *, credentials=None):
    """The public ``gh`` CLI transport: one authenticated ``gh api`` request.

    The broker wrapper permits GET only.

    A write is refused here rather than guessed at: the wrapper mints nothing
    for it, and its refusal is indistinguishable from having no login at all.
    """
    if (method != "GET" or not isinstance(endpoint, str) or not endpoint.startswith("/")
            or endpoint.startswith("//") or any(c.isspace() for c in endpoint)):
        raise ValueError("invalid GitHub board request")
    status, out = _gh_run(["api", "--hostname", "github.com", endpoint])
    if status != 0:
        raise ValueError("GitHub board request could not be verified")
    try:
        return json.loads(out)
    except ValueError:
        raise ValueError("GitHub board request could not be verified") from None


def _parse_gh_paginated_pages(out):
    """Parse one JSON array per response from ``gh api --paginate --jq .``."""
    decoder = json.JSONDecoder()
    pages = []
    index = 0
    length = len(out)
    while True:
        while index < length and out[index].isspace():
            index += 1
        if index >= length:
            break
        try:
            page, index = decoder.raw_decode(out, index)
        except ValueError:
            raise ValueError("GitHub board request could not be verified") from None
        if not isinstance(page, list) or len(page) > 100:
            raise ValueError("GitHub board lookup returned a malformed page")
        pages.append(page)
        if len(pages) > 10000:
            raise ValueError("GitHub board lookup exceeded bounded pagination")
    if not pages:
        raise ValueError("GitHub board request could not be verified")
    return pages


def _github_cli_api_pages(endpoint):
    """Read all pages of one GET endpoint in a single ``gh api --paginate`` call."""
    if (not isinstance(endpoint, str) or not endpoint.startswith("/")
            or endpoint.startswith("//") or any(c.isspace() for c in endpoint)):
        raise ValueError("invalid GitHub board request")
    # Plain --paginate can join REST arrays on piped stdout. gh evaluates
    # the identity filter per response, preserving the 100-item page bound.
    status, out = _gh_run(["api", "--hostname", "github.com", endpoint,
                           "--paginate", "--jq", "."])
    if status != 0:
        raise ValueError("GitHub board request could not be verified")
    return _parse_gh_paginated_pages(out)


@contextmanager
def _gh_body_file(body):
    """A private temp file holding exactly one board body; always removed."""
    handle = tempfile.NamedTemporaryFile("w", encoding="utf-8", delete=False)
    name = handle.name
    try:
        with handle:
            handle.write(body)
        yield name
    finally:
        try:
            os.unlink(name)
        except OSError:
            pass


def _board_edit_issue(endpoint, body, credentials):
    """Replace one issue body; the caller's exact readback still decides."""
    if board_transport_mode() != "gh":
        return github_api("PATCH", endpoint,
                    json.dumps({"body": body}, ensure_ascii=True).encode("ascii"),
                    credentials=credentials)
    match = re.fullmatch(r"/repos/([^/]+/[^/]+)/issues/([1-9][0-9]*)", endpoint)
    if match is None:
        raise ValueError("invalid GitHub board request")
    with _gh_body_file(body) as path:
        status, _ = _gh_run(["issue", "edit", match.group(2), "--repo",
                             _repository_name(match.group(1)), "--body-file", path])
    if status != 0:
        raise ValueError("GitHub board request could not be verified")


def _repository_access(destination, fetch):
    """Prove authenticated read access to exactly the destination's repository.

    The destination is a REST path whose first two segments are the repository,
    so a wrong-repository read is refused. No raw token is read, held or
    required: only the target repository's ``full_name`` is checked.
    """
    match = _GH_TARGET.fullmatch(destination.target)
    if match is None:
        raise SendError("credentials")
    try:
        repository = _repository_name(match.group(1))
        item = fetch("/repos/" + repository)
    except Exception:
        raise SendError("credentials") from None
    if (not isinstance(item, dict) or not isinstance(item.get("full_name"), str)
            or item["full_name"].lower() != repository.lower()):
        raise SendError("credentials")


def gh_board_credentials(destination):
    """Broker-host credentials: prove the ``gh`` CLI reads the exact repository.

    A GitHub App installation token cannot read ``/user``, so identity is proven
    by the write path instead — the posted item's author must equal the
    configured poster — and this preflight only proves authenticated read-only
    access to the target repository. No raw token is read, held or required.
    """
    _repository_access(destination, lambda endpoint: github_cli_api("GET", endpoint))
    return Credentials(destination, ())


def board_credentials(destination):
    """The public credential seam: resolve the exact destination's credentials.

    Selects the deployment's transport (raw-token REST or the ``gh`` broker)
    and proves authenticated access to the destination's exact repository,
    refusing on any other identity. Never returns a partial or mismatched
    credential object.
    """
    if board_transport_mode() == "gh":
        return gh_board_credentials(destination)
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if not token:
        try:
            result = subprocess.run(["gh", "auth", "token", "--hostname", "github.com"],
                                    capture_output=True, encoding="utf-8", timeout=15, check=False)
            token = result.stdout.strip() if result.returncode == 0 else None
        except (OSError, UnicodeError, subprocess.TimeoutExpired):
            token = None
    if not token:
        raise SendError("credentials")
    creds = Credentials(destination, (("token", token),))
    try:
        identity = github_api("GET", "/user", credentials=creds)
    except _ApiStatus as refusal:
        # A GitHub App installation token cannot read ``/user`` (HTTP 403,
        # "Resource not accessible by integration"), so — exactly as on the
        # ``gh`` broker path — prove authenticated access to the target
        # repository instead. Poster identity stays fail-closed on the
        # write/readback item's author in ``_BoardTransport._identity``; any
        # other status (401, malformed, transport failure) is refused.
        if refusal.status == 403:
            _repository_access(destination,
                               lambda endpoint: github_api("GET", endpoint, credentials=creds))
            return creds
        raise SendError("credentials") from None
    except Exception:
        raise SendError("credentials") from None
    if (isinstance(identity, dict) and isinstance(identity.get("login"), str)
            and identity["login"].lower() == destination.poster):
        return creds
    raise SendError("credentials")


class _BoardTransport:
    """Discover by exact marker, verify by native ID and exact provider content."""

    def __init__(self, repo, endpoint, payload, marker, *, issues, api=None):
        self.repo, self.endpoint, self.payload, self.marker = repo, endpoint, payload, marker
        self.issues = issues
        self.api = api or github_api
        self.repository_url = "https://api.github.com/repos/" + repo

    def _collect_candidates(self, items, found):
        if not isinstance(items, list) or len(items) > 100:
            raise ValueError("GitHub board lookup returned a malformed page")
        for item in items:
            if not isinstance(item, dict):
                raise ValueError("GitHub board lookup returned a malformed item")
            if self.issues and "pull_request" in item:
                continue
            if "body" not in item or (item["body"] is not None
                                     and not isinstance(item["body"], str)):
                raise ValueError("GitHub board lookup returned a malformed body")
            if self.marker in (item["body"] or "").splitlines():
                found.append(item)

    def candidates(self, credentials):
        found = []
        # A scan is only a discovery hint. Even a complete scan cannot prove
        # absence of a previously attempted provider create.
        for page in range(1, 10001):
            query = ("state=all&" if self.issues else "") + f"per_page=100&page={page}"
            items = self.api("GET", self.endpoint + "?" + query, credentials=credentials)
            self._collect_candidates(items, found)
            if len(items) < 100:
                return found
        raise ValueError("GitHub board lookup exceeded bounded pagination")

    def _identity(self, item, spec):
        if not isinstance(item, dict):
            raise SendError("confirmation")
        key = "number" if self.issues else "id"
        native = item.get(key)
        if type(native) is not int or native < 1:
            raise SendError("confirmation")
        if self.issues:
            url = f"https://github.com/{self.repo}/issues/{native}"
            target = item.get("repository_url")
            expected_target = self.repository_url
        else:
            issue = self.endpoint.split("/")[-2]
            url = f"https://github.com/{self.repo}/issues/{issue}#issuecomment-{native}"
            target = item.get("issue_url")
            expected_target = self.repository_url + "/issues/" + issue
        user = item.get("user")
        login = user.get("login") if isinstance(user, dict) else None
        if (not isinstance(item.get("html_url"), str)
                or item["html_url"].lower() != url.lower()
                or not isinstance(target, str) or target.lower() != expected_target.lower()
                or item.get("body") != self.payload["body"]):
            raise SendError("confirmation")
        if not isinstance(login, str) or login.lower() != spec.destination.poster:
            # A GitHub App's installation token posts as its canonical
            # ``<slug>[bot]`` login, so a bare configured poster can never
            # match. That one misconfiguration names itself across the transport
            # boundary; the send is still refused, never confirmed for another
            # identity, and its row stays ``attempted``.
            poster = spec.destination.poster
            if (isinstance(poster, str) and isinstance(login, str)
                    and not poster.endswith("[bot]")
                    and login.lower() == poster.lower() + "[bot]"):
                raise SendError("poster-mismatch")
            raise SendError("confirmation")
        if self.issues:
            labels = item.get("labels")
            if ("pull_request" in item or item.get("title") != self.payload["title"]
                    or not isinstance(labels, list)
                    or any(not isinstance(label, dict) or not isinstance(label.get("name"), str)
                           for label in labels)
                    or sorted(label["name"] for label in labels) != sorted(self.payload["labels"])):
                raise SendError("confirmation")
        return str(native), url

    def _readback(self, native, spec, attempt_id, credentials):
        if not isinstance(native, str) or not re.fullmatch(r"[1-9][0-9]*", native):
            raise SendError("confirmation")
        endpoint = (self.endpoint + "/" + native if self.issues
                    else self.repository_url.removeprefix("https://api.github.com")
                    + "/issues/comments/" + native)
        item = github_api("GET", endpoint, credentials=credentials)
        actual, url = self._identity(item, spec)
        if actual != native:
            raise SendError("confirmation")
        return Confirmation(spec.operation_id, spec.binding_digest, attempt_id, actual, url)

    def send(self, spec, attempt_id, payload, credentials, *, follow_redirects):
        if follow_redirects:
            raise SendError("redirect")
        # No retry even for a non-2xx response; it may have created an item.
        item = github_api("POST", self.endpoint, payload, credentials=credentials)
        native, _ = self._identity(item, spec)
        return self._readback(native, spec, attempt_id, credentials)

    def lookup(self, spec, attempt_id, credentials, *, known_id, reconciliation,
               follow_redirects):
        if follow_redirects:
            raise SendError("redirect")
        if known_id is None:
            candidates = self.candidates(credentials)
            if not candidates:
                return None
            if len(candidates) != 1:
                raise SendError("confirmation")
            known_id, _ = self._identity(candidates[0], spec)
        return self._readback(known_id, spec, attempt_id, credentials)


def _comment_receipt(output, repo, number):
    """The Lead overlay returns a JSON receipt. The worker CLI prints a URL.

    Both forms still need an independent GitHub read for the exact body, poster
    and issue. A bad receipt leaves the attempt uncertain and never resends.
    """
    if not output.startswith("{"):
        return output
    try:
        row = json.loads(output)
    except ValueError:
        return ""
    if (row.get("ok") is not True or row.get("operation") != "post_board_comment"
            or row.get("repo") != repo or type(row.get("issue_number")) is not int
            or str(row["issue_number"]) != number or type(row.get("comment_id")) is not int):
        return ""
    url = f"https://github.com/{repo}/issues/{number}#issuecomment-{row['comment_id']}"
    return url if row.get("comment_url") == url else ""


class _GhCliTransport(_BoardTransport):
    """Board transport over the host's authenticated ``gh`` CLI.

    A GitHub App broker host holds no raw token: its ``gh`` mints a short-lived
    installation token per call and serves only a read-only ``gh api`` GET and
    ``gh issue ...``. Posting therefore prints a permalink that IS the provider
    identity, and readback reads that issue or comment directly in O(1) while
    ``_identity()`` verifies ``issue_url`` / ``html_url`` / poster / body.
    """

    def __init__(self, repo, endpoint, payload, marker, *, issues):
        super().__init__(repo, endpoint, payload, marker, issues=issues, api=github_cli_api)

    def candidates(self, credentials):
        # Scan all pages in one broker subprocess (one token mint) instead of
        # N sequential subprocesses that cross command deadlines under SQLite
        # reservation on high-volume boards.
        query = ("state=all&" if self.issues else "") + "per_page=100"
        found = []
        for items in _github_cli_api_pages(self.endpoint + "?" + query):
            self._collect_candidates(items, found)
        return found

    def _item(self, native):
        """The one provider object for this native id, or a refusal."""
        if not isinstance(native, str) or not re.fullmatch(r"[1-9][0-9]*", native):
            raise SendError("confirmation")
        prefix = self.repository_url.removeprefix("https://api.github.com")
        endpoint = (prefix + "/issues/" + native if self.issues
                    else prefix + "/issues/comments/" + native)
        return github_cli_api("GET", endpoint)

    def _readback(self, native, spec, attempt_id, credentials):
        actual, url = self._identity(self._item(native), spec)
        if actual != native:
            raise SendError("confirmation")
        return Confirmation(spec.operation_id, spec.binding_digest, attempt_id, actual, url)

    def send(self, spec, attempt_id, payload, credentials, *, follow_redirects):
        if follow_redirects:
            raise SendError("redirect")
        # No retry even for a refusal; it may still have created the item. The
        # printed permalink is the identity, and readback must still confirm it.
        # safe_send passes the serialized request bytes; the decoded payload is
        # the same immutable request this transport was built from.
        if self.issues:
            arguments, pattern, requested = (
                ["issue", "create", "--repo", self.repo, "--title", self.payload["title"]],
                _GH_ISSUE_URL, None)
            for label in self.payload["labels"]:
                arguments += ["--label", label]
        else:
            requested = self.endpoint.split("/")[-2]
            arguments, pattern = (
                ["issue", "comment", requested, "--repo", self.repo], _GH_COMMENT_URL)
        with _gh_body_file(self.payload["body"]) as path:
            status, out = _gh_run([*arguments, "--body-file", path])
        receipt = out.strip()
        if status == 0 and not self.issues:
            receipt = _comment_receipt(receipt, self.repo, requested)
        match = pattern.fullmatch(receipt) if status == 0 else None
        if (match is None or match["repo"].lower() != self.repo.lower()
                or (requested is not None and int(match["number"]) != int(requested))):
            raise ValueError("GitHub board request could not be verified")
        return self._readback(match["number"] if self.issues else match["comment"],
                              spec, attempt_id, credentials)


def board_transport(repo, endpoint, payload, marker, *, issues):
    """The transport the deployment selected: raw-token REST or broker ``gh``."""
    if board_transport_mode() == "gh":
        return _GhCliTransport(repo, endpoint, payload, marker, issues=issues)
    return _BoardTransport(repo, endpoint, payload, marker, issues=issues)


def _post_effect(name, repo, endpoint, payload, marker, *, issues, reconcile=False):
    path, poster = board_binding(repo)
    store = SQLiteStore(path)
    # The marker is the operation identity, NOT a hash of mutable content or
    # target. Its namespace is the single configured store across repositories.
    # An intentional new write requires a different stable marker.
    data = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")
    destination = Destination("github", endpoint, poster, poster)
    spec = SendSpec(marker, repo, marker, destination, content_digest(data), marker)
    transport = board_transport(repo, endpoint, payload, marker, issues=issues)
    def binding_matches():
        return board_binding(repo) == (path, poster)

    def authorize_lookup(candidate, reconciliation):
        # The invoking caller/transition owns workspace/run authority; this
        # verifies the exact immutable request and current deployment binding.
        return candidate == spec and binding_matches()

    def credentials(candidate):
        if candidate != destination or not binding_matches():
            raise SendError("credentials")
        creds = board_credentials(candidate)
        row = store.read(spec.operation_id)
        if row is None or row.spec != spec:
            raise SendError("credentials")
        # A new send holds a reserved row here; recovery has an attempted
        # or confirmed row. Do not start a new attempt on an unbound marker.
        # This read is under the authoritative reservation, not process-local
        # mutable state and not a test of whether an old attempt was sent.
        if row.state == "reserved":
            if transport.candidates(creds):
                raise SendError("authorization")
        elif row.state not in ("attempted", "confirmed"):
            raise SendError("custody")
        return creds

    def authorize_send(candidate, actual):
        # Called twice under the reservation, around credential resolution.
        return candidate == spec and actual == data and binding_matches()

    effect = safe_send(spec, data, store=store, transport=transport,
                       authorize_send=authorize_send, authorize_lookup=authorize_lookup,
                       credentials=credentials, reconcile=reconcile)

    def needed():
        # First reject collisions locally, before accessing credentials or
        # provider. Keep the existing read-only all-effect preflight gate:
        # a failed/malformed lookup must not allow earlier record writes.
        effect.needed()
        row = store.read(spec.operation_id)
        if row is not None and row.spec != spec:
            raise SendError("operation-collision")
        if not authorize_lookup(spec, None):
            raise SendError("authorization")
        creds = board_credentials(destination)
        if row is not None and row.state == "reserved":
            raise SendError("custody")
        if row is not None and row.state in ("attempted", "confirmed"):
            # Read-only verification in preflight; only safe_send.apply()
            # can publish a durable confirmation. A list miss is unknown.
            known_id = row.confirmation.provider_id if row.confirmation else None
            found = transport.lookup(spec, row.attempt_id, creds, known_id=known_id,
                                     reconciliation=None, follow_redirects=False)
            if found is None:
                raise SendError("unknown")
            if row.confirmation is not None and found != row.confirmation:
                raise SendError("confirmation")
        elif reconcile:
            raise SendError("pending")
        elif transport.candidates(creds):
            raise ValueError("existing board marker lacks a matching authoritative attempt; reconcile custody")
        return True

    def confirmed_result():
        values = effect.confirmed_result()
        if values is not None and issues:
            values = dict(values, number=values["provider_id"])
        return values

    # Keep the existing post effect name/kind and expose the durable result
    # even when apply returns None for a confirmed recovery.
    return SendEffect(name, effect.kind, needed, effect.apply, confirmed_result)


def _native_create_issue(repo: str, title: str, body: str, marker: str, *,
                 labels: tuple[str, ...] = (), reconcile: bool = False) -> Effect:
    """Create one issue under the stable marker's authoritative send record.

    All callers must configure the same shared store and permitted poster.
    A prior unbound marker refuses; an attempted operation only looks up.
    """
    repo = _repository_name(repo).lower()
    endpoint = _repository(repo)
    _single_line(title, "issue title")
    body = _marked_body(body, marker)
    if not isinstance(labels, (tuple, list)):
        raise ValueError("issue labels must be a sequence of names")
    for label in labels:
        _single_line(label, "issue label")
    payload = {"title": title, "body": body, "labels": list(labels)}
    return _post_effect(f"create issue in {repo}: {marker}", repo, endpoint, payload, marker,
                        issues=True, reconcile=reconcile)


def _native_comment_issue(repo: str, number: int, body: str, marker: str, *,
                  reconcile: bool = False) -> Effect:
    """Post one comment, or read back its original verified provider identity."""
    repo = _repository_name(repo).lower()
    base = _repository(repo)
    if type(number) is not int or number < 1:
        raise ValueError("GitHub issue number must be a positive integer")
    body = _marked_body(body, marker)
    endpoint = f"{base}/{number}/comments"
    return _post_effect(f"comment on {repo}#{number}: {marker}", repo, endpoint,
                        {"body": body}, marker, issues=False, reconcile=reconcile)


# Logical board routing is additional to the native safe-send binding. The
# routing rows live in the SAME authoritative send database; the derived
# SQLite lock database holds a cross-process writer transaction while that
# database commits receipts. Never replace either database during custody.

class _BoardRoutingStore(SQLiteStore):
    @contextmanager
    def writer(self):
        lock_path = self.path.with_name(self.path.name + ".board-writer")
        try:
            lock = sqlite3.connect(lock_path, timeout=60)
            try:
                lock.execute("BEGIN IMMEDIATE")
            except BaseException:
                lock.close()
                raise
        except sqlite3.Error:
            raise SendError("custody") from None
        try:
            yield
        finally:
            lock.close()  # rollback and release; a process death also releases

    def read(self, operation_id):
        try:
            return super().read(operation_id)
        except (sqlite3.Error, ValueError, TypeError, KeyError):
            raise SendError("store") from None

    def legacy_attempts(self, endpoint):
        """At enrollment, account for earlier native attempts not yet visible."""
        if not self.path.exists():
            return ()
        try:
            with closing(sqlite3.connect(self.path.as_uri() + "?mode=ro", uri=True,
                                         timeout=10)) as db:
                rows = db.execute("SELECT binding,state,confirmation FROM sends "
                                  "WHERE state IN ('attempted','confirmed')").fetchall()
            result = []
            for binding, state, confirmation in rows:
                destination = json.loads(binding)["destination"]
                if destination["provider"] == "github" and destination["target"] == endpoint:
                    native = (json.loads(confirmation)["provider_id"]
                              if state == "confirmed" else None)
                    result.append(native)
            return tuple(result)
        except (sqlite3.Error, ValueError, TypeError, KeyError):
            raise SendError("store") from None

    def metadata(self, kind, key):
        if not self.path.exists():
            return None
        try:
            with closing(sqlite3.connect(self.path.as_uri() + "?mode=ro", uri=True,
                                         timeout=10)) as db:
                if db.execute("SELECT name FROM sqlite_master WHERE type='table' "
                              "AND name='board_routing'").fetchone() is None:
                    return None
                row = db.execute("SELECT value FROM board_routing WHERE kind=? AND key=?",
                                 (kind, key)).fetchone()
            if row is None:
                return None
            value = json.loads(row[0])
            if not isinstance(value, dict):
                raise ValueError("invalid routing record")
            return value
        except (sqlite3.Error, ValueError):
            raise SendError("store") from None

    def bare_poster_messages(self, root_key: str, issue: int, bare_poster: str) -> tuple[tuple[str, dict], ...]:
        """Return ``message`` routing rows for ``root_key``/``issue`` still bound to ``bare_poster``."""
        if not self.path.exists():
            return ()
        try:
            with closing(sqlite3.connect(self.path.as_uri() + "?mode=ro", uri=True,
                                         timeout=10)) as db:
                if db.execute("SELECT name FROM sqlite_master WHERE type='table' "
                              "AND name='board_routing'").fetchone() is None:
                    return ()
                rows = db.execute(
                    "SELECT key, value FROM board_routing WHERE kind='message' ORDER BY key"
                ).fetchall()
            matched = []
            for key, raw in rows:
                value = json.loads(raw)
                if not isinstance(value, dict):
                    raise ValueError("invalid routing record")
                stored = value.get("poster")
                if (value.get("root") == root_key and value.get("issue") == issue
                        and isinstance(stored, str) and stored.lower() == bare_poster.lower()):
                    matched.append((key, value))
            return tuple(matched)
        except (sqlite3.Error, ValueError):
            raise SendError("store") from None

    def publish(self, *entries):
        # SQLiteStore._write initializes the send table and commits with FULL
        # durability. All callers hold writer(); no private send row is edited.
        try:
            with self._write() as db:
                db.execute("CREATE TABLE IF NOT EXISTS board_routing ("
                           "kind TEXT NOT NULL, key TEXT NOT NULL, value TEXT NOT NULL, "
                           "PRIMARY KEY(kind,key))")
                for kind, key, value in entries:
                    db.execute("INSERT INTO board_routing VALUES (?,?,?) "
                               "ON CONFLICT(kind,key) DO UPDATE SET value=excluded.value",
                               (kind, key, json.dumps(value, sort_keys=True, ensure_ascii=True)))
        except (sqlite3.Error, ValueError):
            raise SendError("store") from None

    def reset_reserved_with_routing(
        self,
        operation_id: str,
        attempt_id: str,
        *,
        evidence: str,
        clear_message_route: bool = False,
    ) -> tuple[SendRecord, bool]:
        """Atomically clear an orphaned pre-attempt `reserved` send row and its
        matching `board_routing` `message` entry in one durable transaction.
        """
        from .send import _public

        _public(operation_id)
        _public(attempt_id)
        _public(evidence)
        try:
            with self._write() as db:
                row = self._row(db, operation_id)
                if (row is None or row[1] != "reserved" or row[2] != attempt_id
                        or row[3] is not None):
                    raise SendError("custody")
                count = db.execute(
                    "DELETE FROM sends "
                    "WHERE operation_id=? AND state='reserved' AND attempt_id=? "
                    "AND confirmation IS NULL",
                    (operation_id, attempt_id),
                ).rowcount
                if count != 1:
                    raise SendError("custody")
                cleared_routing = False
                if (clear_message_route
                        and db.execute("SELECT name FROM sqlite_master WHERE type='table' "
                                       "AND name='board_routing'").fetchone() is not None):
                    cleared_routing = db.execute(
                        "DELETE FROM board_routing WHERE kind='message' AND key=?",
                        (operation_id,),
                    ).rowcount > 0
        except SendError:
            raise
        except (sqlite3.Error, ValueError, TypeError, KeyError):
            raise SendError("store") from None
        binding, state, row_attempt, _result, row_evidence = row
        fields = json.loads(binding)
        fields["destination"] = Destination(**fields["destination"])
        return (SendRecord(SendSpec(**fields), state, row_attempt, None, row_evidence),
                cleared_routing)


def _body_digest(body):
    return content_digest(json.dumps(body, ensure_ascii=True).encode("ascii"))


def create_issue(repo: str, title: str, body: str, marker: str, *,
                 labels: tuple[str, ...] = (), reconcile: bool = False) -> Effect:
    """Native issue create; reserved rollover keys belong to the board writer."""
    from .packs.boards import boards
    effect = _native_create_issue(repo, title, body, marker, labels=labels, reconcile=reconcile)
    path, poster = board_binding(repo)
    store = _BoardRoutingStore(path)

    def guard():
        if board_binding(repo) != (path, poster):
            raise SendError("authorization")
        if (boards.is_successor_marker(marker)
                or store.metadata("message", marker) is not None):
            raise SendError("operation-collision")

    def needed():
        guard()
        return effect.needed()

    def apply():
        with store.writer():
            guard()
            return effect.apply()

    return SendEffect(effect.name, effect.kind, needed, apply, effect.confirmed_result)


def comment_issue(repo: str, number: int, body: str, marker: str, *,
                  reconcile: bool = False) -> Effect:
    """Native issue effect. Managed board segments require logical routing.

    Keep exact native recovery for an already-attempted/confirmed operation.
    A new raw native create must not bypass a registered board's capacity
    reservations. Both paths use the same writer lock and native send fence.
    """
    from .packs.boards import boards
    effect = _native_comment_issue(repo, number, body, marker, reconcile=reconcile)
    repo = _repository_name(repo).lower()
    path, poster = board_binding(repo)
    store = _BoardRoutingStore(path)

    def guard():
        if board_binding(repo) != (path, poster):
            raise SendError("authorization")
        if boards.is_successor_marker(marker):
            raise SendError("operation-collision")
        route = store.metadata("message", marker)
        if route is not None:
            root = route.get("root")
            if (not isinstance(root, str) or root.rpartition("#")[0] != repo
                    or route.get("issue") != number or route.get("poster") != poster):
                raise SendError("operation-collision")
        if route is not None or store.metadata("segment", boards.segment_key(repo, number)) is not None:
            row = store.read(marker)
            if row is None or row.state not in ("attempted", "confirmed"):
                raise ValueError("managed board segment: use logical board post for a new write")

    def needed():
        guard()
        return effect.needed()

    def apply():
        with store.writer():
            guard()
            return effect.apply()

    return SendEffect(effect.name, effect.kind, needed, apply, effect.confirmed_result)


def _root_declared_runs(issue) -> tuple[str, ...]:
    """Every canonical `run:` value in a root board issue's opening key-value block.

    A root board issue opened with a board header (`run: ...` in its opening
    key-value block, optionally preceded by a repeated issue title line) owns
    its canonical run identity. An empty tuple means the body declares no
    parseable header at all — a headerless (or non-header) body, or a `run:`
    value that is not a canonical identity — so the issue owns no run of its
    own and a repair must fall back to the stored `board_routing` row. A tuple
    longer than one names a body whose block declares several runs at once; no
    single one is canonical on the issue's word alone.
    """
    from .packs.boards import boards

    body = issue.get("body") if isinstance(issue, dict) else None
    if not isinstance(body, str) or not body.strip():
        return ()
    title = issue.get("title")
    first, newline, rest = body.partition("\n")
    if isinstance(title, str) and newline and first.rstrip("\r") == title:
        body = rest
    separator = re.search(r"\r?\n\r?\n", body)
    block = body[:separator.start()] if separator is not None else body
    lines = [line for line in re.split(r"\r?\n", block) if line.strip()]
    if not lines:
        return ()
    found = []
    for line in lines:
        key, colon, value = line.partition(":")
        if not colon or not re.fullmatch(r"[a-z_]+", key):
            return ()
        if key == "run":
            value = value.strip()
            if not value or any(c.isspace() for c in value):
                return ()
            try:
                boards._validate_header_value("run", value)
            except Exception:
                return ()
            found.append(value)
    return tuple(found)


def _root_declared_run(issue) -> str | None:
    """Return the one canonical `run:` header declared by a root board issue body.

    A root board issue opened with a board header (`run: ...` in its opening
    key-value block, optionally preceded by a repeated issue title line) owns
    its canonical run identity. Returning None for a headerless body, or one
    whose block declares several runs, keeps unheaded fixtures compatible while
    preventing an ad-hoc comment carrying a different run from poisoning
    `board_routing`'s `root` row.
    """
    runs = _root_declared_runs(issue)
    return runs[0] if len(runs) == 1 else None


class _BoardRouter:
    def __init__(self, repo, root, body, marker, run, logical_board, reconcile):
        from .packs.boards import boards
        self.repo = _repository_name(repo).lower()
        if type(root) is not int or root < 1:
            raise ValueError("GitHub board root issue must be a positive integer")
        _single_line(run, "board run")
        if logical_board is not None:
            _single_line(logical_board, "logical board")
        # These identities must round-trip in the existing reader's marker
        # grammar, which has no escaping for whitespace.
        if any(c.isspace() for c in run) or (logical_board is not None
                and any(c.isspace() for c in logical_board)):
            raise ValueError("continuation board/run identities cannot contain whitespace")
        if type(reconcile) is not bool:
            raise ValueError("reconcile must be boolean")
        self.root, self.run, self.requested_board = root, run, logical_board
        self.root_key = boards.segment_key(self.repo, root)
        self.body, self.marker = _marked_body(body, marker), marker
        if boards.is_successor_marker(marker):
            raise SendError("operation-collision")
        self.digest = content_digest(json.dumps({"body": self.body}, sort_keys=True,
                                               separators=(",", ":"), ensure_ascii=True).encode("ascii"))
        self.path, self.poster = board_binding(self.repo)
        self.store = _BoardRoutingStore(self.path)
        self.reconcile = reconcile

    def _reader(self, credentials):
        from .packs.boards.boards import ConditionalBoardReader, FetchResult
        # Fresh reader per observation: never make a routing decision from a
        # memoized pre-mutation count or link. Use the same verified account
        # and fixed HTTPS authority as the native write adapter.
        api = github_cli_api if board_transport_mode() == "gh" else github_api
        return ConditionalBoardReader(
            lambda endpoint, etag: FetchResult(200, None, api("GET", endpoint,
                                                              credentials=credentials)),
            scope="board-writer", cache_dir=None)

    def _native(self, issue):
        return _native_comment_issue(self.repo, issue, self.body, self.marker,
                                     reconcile=self.reconcile)

    def _route_fields(self):
        return {"root": self.root_key, "run": self.run, "poster": self.poster,
                "digest": self.digest}

    def _existing(self):
        route = self.store.metadata("message", self.marker)
        if route is not None:
            if (any(route.get(k) != v for k, v in self._route_fields().items())
                    or (self.requested_board is not None
                        and route.get("board") != self.requested_board)
                    or type(route.get("issue")) is not int or route["issue"] < 1):
                raise SendError("operation-collision")
        # Earlier native callers and interrupted routed sends share precisely
        # this same marker/SendSpec, not a second key derived from the segment.
        row = self.store.read(self.marker)
        native = None
        if row is not None:
            spec = row.spec
            match = re.fullmatch(re.escape(_repository(self.repo)) + r"/([1-9][0-9]*)/comments",
                                 spec.destination.target)
            if (not match or spec.workspace != self.repo or spec.record != self.marker
                    or spec.approval_id != self.marker or spec.content_digest != self.digest
                    or spec.destination.provider != "github"
                    or spec.destination.account != self.poster
                    or spec.destination.poster != self.poster):
                raise SendError("operation-collision")
            native = int(match.group(1))
            if route is not None and route["issue"] != native:
                raise SendError("operation-collision")
        return route, row, native

    def _snapshot(self):
        from .packs.boards import boards
        if board_binding(self.repo) != (self.path, self.poster):
            raise SendError("authorization")
        route, row, native = self._existing()
        binding = self.store.metadata("root", self.root_key)
        board = self.requested_board
        if binding is not None:
            if (binding.get("run") != self.run
                    or not isinstance(binding.get("board"), str)
                    or (board is not None and board != binding["board"])):
                raise SendError("operation-collision")
            # A stored bare app slug and the configured canonical `<slug>[bot]`
            # login name the same identity, so accept and canonicalise in place
            # rather than refusing the write; any other poster is a real
            # collision and is reported as such.
            if binding.get("poster") != self.poster:
                if not can_canonicalise_bot_poster(binding.get("poster"), self.poster):
                    raise SendError("poster-mismatch")
                binding = dict(binding, poster=self.poster)
            board = binding["board"]
        creds = board_credentials(Destination("github", _repository(self.repo)
                                               + "/" + str(self.root), self.poster, self.poster))
        reader = self._reader(creds)
        segments = boards.resolve_segments(reader, repository=self.repo,
                                           root_issue=self.root, run=self.run, logical_board=board)
        if boards.continuation_link(segments[0][1].get("body"), "predecessor") is not None:
            raise ValueError("board post requires the configured root, not a continuation segment")
        declared_run = _root_declared_run(segments[0][1])
        if declared_run is not None and declared_run != self.run:
            raise ValueError(
                f"board root {self.root_key} declares run {declared_run!r}, "
                f"refusing to bind {self.run!r}")
        if board is None:
            forward = boards.continuation_link(segments[0][1].get("body"), "successor")
            board = forward["board"] if forward is not None else f"issue-{self.root}"
        binding = {"board": board, "run": self.run, "poster": self.poster}
        if route is not None and route.get("board") != board:
            raise SendError("operation-collision")
        target = route["issue"] if route is not None else native
        if target is not None and target not in {number for number, _ in segments}:
            raise SendError("operation-collision")
        metadata = self._observe(binding, segments, reader)
        return binding, segments, metadata, creds, route, row, target

    def _successor_spec(self, binding, predecessor):
        from .packs.boards import boards
        key = boards.segment_key(self.repo, predecessor)
        marker = boards.successor_marker(self.repo, predecessor)
        back = boards.continuation_line("predecessor", key=key, board=binding["board"],
                                        run=binding["run"])
        title = f"Board continuation after #{predecessor}"
        payload = {"title": title, "body": _marked_body(back, marker), "labels": []}
        digest = content_digest(json.dumps(payload, sort_keys=True, separators=(",", ":"),
                                           ensure_ascii=True).encode("ascii"))
        spec = SendSpec(marker, self.repo, marker,
                        Destination("github", _repository(self.repo), self.poster, self.poster),
                        digest, marker)
        return title, back, marker, spec

    def _linked_receipt(self, binding, predecessor, successor):
        _, _, marker, spec = self._successor_spec(binding, predecessor)
        row = self.store.read(marker)
        if row is None:
            return None
        found = row.confirmation
        url = f"https://github.com/{self.repo}/issues/{successor}"
        if (row.spec != spec or row.state != "confirmed" or found is None
                or found.operation_id != marker or found.attempt_id != row.attempt_id
                or found.binding_digest != spec.binding_digest
                or found.provider_id != str(successor) or found.url != url):
            raise ValueError("continuation link disagrees with durable safe-send confirmation")
        return {"url": url, "provider_id": str(successor), "operation_id": marker,
                "content_digest": spec.content_digest, "target": spec.destination.target,
                "binding_digest": spec.binding_digest, "number": str(successor)}

    def _initial_floor(self, number, issue, reader):
        endpoint = _repository(self.repo) + f"/{number}/comments"
        legacy = self.store.legacy_attempts(endpoint)
        # At enrollment, compare the count with visible native IDs even if
        # no local send exists yet (an older board may have a stale count).
        # Reserve each unobserved prior confirmation and every ambiguous
        # native attempt conservatively.
        visible = set()

        def collect(items):
            for item in items:
                native = item.get("id") if isinstance(item, dict) else None
                if type(native) is not int or native < 1:
                    raise ValueError("malformed native comment during board enrollment")
                visible.add(str(native))

        if board_transport_mode() == "gh":
            # Scan all pages in one broker subprocess (one token mint) instead
            # of N sequential subprocesses that cross command deadlines and
            # leave board enrollment uncommitted on high-volume boards.
            for items in _github_cli_api_pages(endpoint + "?per_page=100"):
                collect(items)
            return max(issue["comments"], len(visible)) + sum(
                native is None or native not in visible for native in legacy)
        for page in range(1, 10001):
            items = reader.get_comments_page(self.repo, number, page)
            collect(items)
            if len(items) < 100:
                return max(issue["comments"], len(visible)) + sum(
                    native is None or native not in visible for native in legacy)
        raise ValueError("board enrollment exceeded bounded pagination")

    def _observe(self, binding, segments, reader):
        """Check registered ownership and receipts against the reciprocal chain."""
        from .packs.boards import boards
        metadata = {}
        for index, (number, issue) in enumerate(segments):
            key = boards.segment_key(self.repo, number)
            repo_url = issue.get("repository_url")
            if (not isinstance(repo_url, str)
                    or repo_url.lower() != ("https://api.github.com/repos/" + self.repo).lower()
                    or "pull_request" in issue
                    or (issue.get("body") is not None and not isinstance(issue["body"], str))):
                raise ValueError("board issue does not verify its native repository/body")
            previous = self.store.metadata("segment", key)
            if previous is None:
                previous = {"root": self.root_key,
                            "floor": self._initial_floor(number, issue, reader), "link": None}
            if (previous.get("root") != self.root_key
                    or type(previous.get("floor")) is not int or previous["floor"] < 0):
                raise SendError("operation-collision")
            link = previous.get("link")
            successor = segments[index + 1][0] if index + 1 < len(segments) else None
            receipt = (self._linked_receipt(binding, number, successor)
                       if successor is not None else None)
            if link is not None:
                if (not isinstance(link, dict) or type(link.get("successor")) is not int
                        or link.get("state") not in ("prepared", "attempted", "linked")
                        or not isinstance(link.get("receipt"), dict)):
                    raise SendError("store")
                if successor is not None:
                    if link["successor"] != successor:
                        raise ValueError("board continuation disagrees with durable successor receipt")
                    if (receipt is not None and link["receipt"] != receipt
                            or receipt is None and link["receipt"].get("kind") != "verified-existing-chain"):
                        raise ValueError("board continuation receipt cannot be verified")
                    if (link["state"] != "linked"
                            and _body_digest(issue.get("body")) != link.get("after")):
                        raise ValueError("board continuation body disagrees with prepared link")
                    link = dict(link, state="linked")
                elif link["state"] == "linked":
                    raise ValueError("verified continuation link disappeared; inspect before routing")
            elif successor is not None:
                # A pre-existing chain has already passed resolve_segments'
                # reciprocal verification. Record the observed native link,
                # not a fabricated create receipt.
                link = {"state": "linked", "successor": successor,
                        "receipt": receipt or {"kind": "verified-existing-chain",
                                              "url": f"https://github.com/{self.repo}/issues/{successor}"}}
            current = {"root": self.root_key, "floor": max(previous["floor"], issue["comments"]),
                       "link": link}
            metadata[number] = current
        return metadata

    def _persist_snapshot(self, binding, metadata):
        from .packs.boards import boards
        self.store.publish(("root", self.root_key, binding), *(
            ("segment", boards.segment_key(self.repo, number), record)
            for number, record in metadata.items()))

    def _unbound(self, segments, credentials):
        # Historic marker-only evidence on an earlier segment cannot be
        # bypassed by selecting a new tail. A list miss is not reconciliation.
        for number, _ in segments:
            # The deployment's selected transport scans for the marker; a gh
            # broker host holds no raw token for the REST path to read.
            transport = board_transport(self.repo, _repository(self.repo) + f"/{number}/comments",
                                          {"body": self.body}, self.marker, issues=False)
            if transport.candidates(credentials):
                raise ValueError("existing board marker lacks a matching authoritative attempt; reconcile custody")

    def needed(self):
        binding, segments, metadata, creds, route, row, target = self._snapshot()
        if self.reconcile and row is None:
            raise SendError("pending")
        if row is None:
            self._unbound(segments, creds)
        if target is not None:
            return self._native(target).needed()
        return True

    def _successor(self, binding, predecessor, metadata, creds):
        """Create/recover one successor, journal its receipt, then link it."""
        from .packs.boards import boards
        key = boards.segment_key(self.repo, predecessor)
        title, back, marker, _ = self._successor_spec(binding, predecessor)
        effect = _native_create_issue(self.repo, title, back, marker)
        effect.needed()
        effect.apply()
        receipt = effect.confirmed_result()
        if receipt is None or not re.fullmatch(r"[1-9][0-9]*", receipt.get("number", "")):
            raise SendError("confirmation")
        successor = int(receipt["number"])
        if successor == predecessor:
            raise SendError("confirmation")
        old = self._reader(creds).get_issue(self.repo, predecessor)
        if boards.continuation_link(old.get("body"), "successor") is not None:
            raise ValueError("board continuation changed during successor preparation")
        forward = boards.continuation_line("successor",
                                           key=boards.segment_key(self.repo, successor),
                                           board=binding["board"], run=binding["run"])
        before = old.get("body")
        desired = (before + "\n\n" if before else "") + forward
        link = metadata["link"]
        if link is None:
            link = {"state": "prepared", "successor": successor, "receipt": receipt,
                    "before": _body_digest(before), "after": _body_digest(desired)}
            metadata = dict(metadata, link=link)
            # The exact provider create confirmation already lives in sends.
            # Persist routing identity and link assignment before publishing it.
            self.store.publish(("segment", key, metadata))
        elif (link["successor"] != successor or link["receipt"] != receipt
              or link.get("before") != _body_digest(before)
              or link.get("after") != _body_digest(desired)):
            raise ValueError("continuation link preparation disagrees with durable receipt")
        if link["state"] != "prepared":
            # Never repeat a possibly in-flight issue-body update. A successful
            # lost reply will be observed by the next fresh reciprocal read.
            raise ValueError("continuation link outcome unknown; inspect before retry")
        self.store.publish(("segment", key, dict(metadata, link=dict(link, state="attempted"))))
        endpoint = _repository(self.repo) + "/" + str(predecessor)
        try:
            _board_edit_issue(endpoint, desired, creds)
        except ValueError:
            pass  # The exact readback, not a PATCH acknowledgement, decides.
        observed = self._reader(creds).get_issue(self.repo, predecessor)
        if _body_digest(observed.get("body")) != link["after"]:
            raise ValueError("continuation link outcome unknown; inspect before retry")
        # The next snapshot must verify both directions, including after a
        # lost PATCH reply. It marks this prepared receipt linked durably.

    def _reserve(self, binding, metadata, issue, *, previous_send=False):
        from .packs.boards import boards
        segment = metadata[issue]
        if not previous_send and segment["floor"] >= boards.COMMENTS_CAP:
            raise ValueError("board segment has no unreserved capacity")
        route = dict(self._route_fields(), board=binding["board"], issue=issue)
        # One atomic commit before a possible send: a crash cannot free a
        # slot or change the operation's chosen native target. A failed
        # attempt consumes its slot conservatively until custody is resolved.
        self.store.publish(("message", self.marker, route),
                           ("segment", boards.segment_key(self.repo, issue),
                            dict(segment, floor=segment["floor"] + (not previous_send))))

    def apply(self):
        from .packs.boards import boards
        with self.store.writer():
            binding, segments, metadata, creds, route, row, target = self._snapshot()
            if self.reconcile and row is None:
                raise SendError("pending")
            if row is None:
                self._unbound(segments, creds)
            self._persist_snapshot(binding, metadata)
            if target is None:
                # Prepare the successor BEFORE spending the final slot. With
                # normal counts the current write fills that last slot; all
                # later new operations select the successor. A full board
                # can still be linked using the issue body, not a comment.
                while True:
                    tail = segments[-1][0]
                    floor = metadata[tail]["floor"]
                    pending = (metadata[tail]["link"] is not None
                               or self.store.read(boards.successor_marker(self.repo, tail)) is not None)
                    if floor < boards.COMMENTS_CAP - 1 and not pending:
                        target = tail
                        break
                    if len(segments) >= boards.MAX_SEGMENTS:
                        raise ValueError("board continuation chain limit reached")
                    self._successor(binding, tail, metadata[tail], creds)
                    binding, segments, metadata, creds, _, _, _ = self._snapshot()
                    self._persist_snapshot(binding, metadata)
                    if tail == segments[-1][0]:
                        raise ValueError("successor is not discoverable from the configured root")
                    if metadata[tail]["floor"] < boards.COMMENTS_CAP:
                        target = tail
                        break
            if route is None:
                self._reserve(binding, metadata, target,
                              previous_send=row is not None and row.state in ("attempted", "confirmed"))
            if (row is None or row.state == "ready") and dict(segments)[target]["comments"] >= boards.COMMENTS_CAP:
                raise ValueError("reserved board segment is full; inspect operation custody")
            effect = self._native(target)
            result = effect.apply()
            confirmed = effect.confirmed_result()
            if confirmed is None:
                raise SendError("confirmation")
            return result, confirmed


def logical_board_comment(repo: str, root: int, body: str, marker: str, *,
                          run: str, logical_board: str | None = None,
                          reconcile: bool = False) -> Effect:
    """Route a logical board write through the immutable native send record."""
    router = _BoardRouter(repo, root, body, marker, run, logical_board, reconcile)
    confirmed = None

    def apply():
        nonlocal confirmed
        confirmed = None
        result, confirmed = router.apply()
        return result

    name = f"board post {router.root_key}: {marker}"
    return SendEffect(name, "change" if reconcile else "post", router.needed, apply,
                      lambda: confirmed)


def post_message(repository: str, issue: int, message: BoardMessage, *,
                 run: str, actor: str, actor_session: str,
                 extra_types: Mapping[str, str] | None = None,
                 reconcile: bool = False, logical_board: str | None = None,
                 task_row_ids: Iterable[str] | None = None):
    """Prepare a checked logical board comment with a stable message ID.

    The caller supplies its authorized exact board/run and actor binding;
    the envelope does not itself confer that authority. GitHub account and
    shared operation-store custody are checked by the board effect. No read
    or watch operation imports the write/transition implementation.
    """
    _validate_header_value("expected run", run)
    _validate_header_value("expected actor", actor)
    _validate_header_value("expected actor session", actor_session)
    body = format_message(message, extra_types=extra_types)
    fields = validate_body_form(message, extra_types=extra_types)
    validate_task_field(message, fields, task_row_ids)
    if message.run != run:
        raise BoardFormatError("board post run must match the authorized run")
    if message.from_role != actor or message.from_session != actor_session:
        raise BoardFormatError("board post from/from_session must match the authorized actor binding")
    # The canonical envelope already contains this exact marker line.
    return logical_board_comment(repository, issue, body, message_marker(message),
                                 run=run, logical_board=logical_board, reconcile=reconcile)


def can_canonicalise_bot_poster(stored_poster, poster) -> bool:
    """True when a stored bare app slug is the canonical form of ``poster``.

    A GitHub App posts as ``<slug>[bot]``, so a stored bare ``<slug>`` is the
    same identity in its canonical form and may be rewritten in place; any
    other stored poster is a genuine collision.
    """
    return (
        isinstance(stored_poster, str)
        and poster.endswith("[bot]")
        and stored_poster.lower() == poster[:-5]
    )


def repair_board_root_run(repo: str, root: int, *, run: str | None = None,
                          poster: str | None = None, dry_run: bool = False) -> dict:
    """Reconcile a conflicting local `board_routing` `root` row to the root issue's `run:`.

    Preserves `segment`, prior `message` rows, and `sends` custody records untouched,
    updating only `("root", "<repo>#<root>")["run"]` when the live GitHub root issue
    declares a canonical `run:` header and no continuation chain binds the old run.

    The live header is not the only source of the run. An explicit `run` (and the
    `poster` it is proved for) is honoured, so a headerless or multi-run root does
    not refuse an explicit repair; without one, a root whose issue names no single
    canonical run reconciles to the run the stored `board_routing` row already
    holds. The run written is always one the issue or the caller proves: a
    requested run the live header contradicts is still refused, and a multi-run
    body refuses unless the stored row or the caller names one of its runs.
    """
    from .packs.boards import boards

    repo = _repository_name(repo).lower()
    if type(root) is not int or root < 1:
        raise ValueError("GitHub board root issue must be a positive integer")
    if run is not None:
        _single_line(run, "board run")
        if any(c.isspace() for c in run):
            raise ValueError("continuation board/run identities cannot contain whitespace")
    if poster is not None:
        _single_line(poster, "board poster")
        poster = poster.lower()
    if type(dry_run) is not bool:
        raise ValueError("dry_run must be boolean")

    root_key = boards.segment_key(repo, root)
    path, bound_poster = board_binding(repo)
    poster = bound_poster if poster is None else poster
    store = _BoardRoutingStore(path)

    with store.writer():
        if board_binding(repo) != (path, bound_poster):
            raise SendError("authorization")
        creds = board_credentials(Destination("github", _repository(repo)
                                              + "/" + str(root), poster, poster))
        api = github_cli_api if board_transport_mode() == "gh" else github_api
        reader = boards.ConditionalBoardReader(
            lambda endpoint, etag: boards.FetchResult(200, None, api("GET", endpoint,
                                                                     credentials=creds)),
            scope="board-repair", cache_dir=None)
        issue = reader.get_issue(repo, root)
        repo_url = issue.get("repository_url")
        if (not isinstance(repo_url, str)
                or repo_url.lower() != ("https://api.github.com/repos/" + repo).lower()
                or "pull_request" in issue
                or (issue.get("body") is not None and not isinstance(issue["body"], str))):
            raise ValueError("board issue does not verify its native repository/body")
        if boards.continuation_link(issue.get("body"), "predecessor") is not None:
            raise ValueError("board repair requires the configured root, not a continuation segment")
        binding = store.metadata("root", root_key)
        stored_run = binding.get("run") if isinstance(binding, dict) else None
        declared_runs = _root_declared_runs(issue)
        if run is not None:
            if declared_runs and run not in declared_runs:
                raise ValueError(
                    f"requested run {run!r} disagrees with board root {root_key} "
                    f"header {'/'.join(declared_runs)!r}")
            declared_run = run
        elif len(declared_runs) == 1:
            declared_run = declared_runs[0]
        elif declared_runs:
            # Several runs named at once: the row must already prove one of them.
            if stored_run not in declared_runs:
                raise ValueError(
                    f"board root {root_key} declares several runs {'/'.join(declared_runs)!r}; "
                    "pass --run to name the one it proves")
            declared_run = stored_run
        else:
            # Headerless: reconcile to the run the stored row already holds.
            declared_run = stored_run
        segment = store.metadata("segment", root_key)
        if (boards.continuation_link(issue.get("body"), "successor") is not None
                or (segment is not None and segment.get("link") is not None)):
            raise ValueError(
                f"board root {root_key} has a continuation link; refusing to rewrite root run")
        endpoint = _repository(repo) + f"/{root}/comments"
        if poster.endswith("[bot]"):
            bare_poster = poster[:-5]
            stale_messages = store.bare_poster_messages(root_key, root, bare_poster)
            stale_sends = store.canonicalise_unconfirmed_bot_poster(
                provider="github",
                target=endpoint,
                bare_poster=bare_poster,
                bot_poster=poster,
                dry_run=True,
            )
        else:
            bare_poster = None
            stale_messages = ()
            stale_sends = ()
        if binding is None and not stale_messages and not stale_sends:
            return {"status": "absent", "changed": False, "root": root_key,
                    "declared_run": declared_run, "before": None, "after": None,
                    "canonicalised_messages": 0, "canonicalised_sends": 0}
        if binding is not None:
            if not isinstance(binding.get("board"), str):
                raise SendError("operation-collision")
            stored_poster = binding.get("poster")
            if (stored_poster != poster
                    and not can_canonicalise_bot_poster(stored_poster, poster)):
                raise SendError("operation-collision")
            run_change = declared_run is not None and binding.get("run") != declared_run
            root_needs_repair = run_change or stored_poster != poster
            if root_needs_repair:
                updated = dict(binding, poster=poster)
                if run_change:
                    updated["run"] = declared_run
            else:
                updated = binding
        else:
            root_needs_repair = False
            updated = None
        if not root_needs_repair and not stale_messages and not stale_sends:
            return {"status": "ok", "changed": False, "root": root_key,
                    "declared_run": declared_run, "before": binding, "after": binding,
                    "canonicalised_messages": 0, "canonicalised_sends": 0}
        if dry_run:
            return {"status": "would-repair", "changed": False, "root": root_key,
                    "declared_run": declared_run, "before": binding, "after": updated,
                    "canonicalised_messages": len(stale_messages),
                    "canonicalised_sends": len(stale_sends)}
        repaired_sends = (
            store.canonicalise_unconfirmed_bot_poster(
                provider="github",
                target=endpoint,
                bare_poster=bare_poster,
                bot_poster=poster,
                dry_run=False,
            )
            if stale_sends and bare_poster is not None
            else ()
        )
        entries = []
        if root_needs_repair and updated is not None:
            entries.append(("root", root_key, updated))
        for key, value in stale_messages:
            entries.append(("message", key, dict(value, poster=poster)))
        if entries:
            store.publish(*entries)
        return {"status": "repaired", "changed": True, "root": root_key,
                "declared_run": declared_run, "before": binding, "after": updated,
                "canonicalised_messages": len(stale_messages),
                "canonicalised_sends": len(repaired_sends)}


def reset_board_reserved(operation_id: str, attempt_id: str, *, evidence: str,
                         dry_run: bool = False) -> dict:
    """Explicitly clear one orphaned pre-attempt `reserved` row in the board send store.

    Also clears the matching `board_routing` `("message", operation_id)` row atomically
    under the board-writer lock so a subsequent routed retry (for example `task release`
    with an updated reason or `message_id`) does not collide on the orphaned routing
    digest. Fail-closed: requires `OTTO_BOARD_SEND_STORE` and `OTTO_BOARD_POSTER`, and
    refuses any missing, non-`reserved`, confirmed, attempt-mismatched, digest-mismatched,
    or foreign-poster row so an `attempted` or `confirmed` fence can never be cleared.
    """
    from .send import _public

    if type(dry_run) is not bool:
        raise ValueError("dry_run must be boolean")
    _public(operation_id)
    _public(attempt_id)
    _public(evidence)
    path, poster = board_binding()
    store = _BoardRoutingStore(path)

    def _owns_poster(value: object) -> bool:
        if not isinstance(value, str):
            return False
        low = value.lower()
        return low == poster or (poster.endswith("[bot]") and low == poster[:-5])

    with store.writer():
        if board_binding() != (path, poster):
            raise SendError("authorization")
        row = store.read(operation_id)
        if (row is None or row.state != "reserved" or row.attempt_id != attempt_id
                or row.confirmation is not None):
            raise SendError("custody")
        if not _owns_poster(row.spec.destination.poster):
            raise SendError("custody")
        route = store.metadata("message", operation_id)
        if route is not None:
            if (not _owns_poster(route.get("poster"))
                    or route.get("digest") != row.spec.content_digest):
                raise SendError("custody")
        if dry_run:
            return {"status": "would-reset", "changed": False,
                    "operation_id": operation_id, "attempt_id": attempt_id,
                    "previous_state": row.state,
                    "cleared_routing": route is not None}
        cleared, cleared_routing = store.reset_reserved_with_routing(
            operation_id,
            attempt_id,
            evidence=evidence,
            clear_message_route=route is not None,
        )
        return {"status": "reset", "changed": True,
                "operation_id": operation_id, "attempt_id": attempt_id,
                "previous_state": cleared.state,
                "cleared_routing": cleared_routing}

