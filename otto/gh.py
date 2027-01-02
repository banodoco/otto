"""Canonical GitHub reads and pull-request check monitoring.

Agents on one machine share one GitHub token, so GitHub reads must be cheap.
Watching a pull request with per-check REST calls (`gh pr checks --watch`,
`gh pr view`, `gh run view`) drains the shared REST core quota. Two rules keep
it cheap, and both have a single home here:

* An unchanged REST read is free. `read` sends `If-None-Match` with the ETag of
  the last response for that exact endpoint; GitHub answers `304 Not Modified`,
  which does not count against the rate limit, and the cached body is returned.
* A pull request's checks come from one batched GraphQL rollup per poll, not one
  REST call per check, and `watch` bounds the polling with a fixed interval, an
  overall timeout and a wait for the reported rate-limit reset. Commit dates are
  likewise batched: `commit_dates` spends one GraphQL point per hundred commits.
* A repository's pull requests, their changed paths and branch comparisons are
  batched over GraphQL by `RepositoryBatch`, which lists pushed branches from the
  repository activity log rather than walking every branch.
* A fleet host's `gh` is a GitHub App broker wrapper that serves REST reads only.
  It refuses GraphQL, which is then asked once, never retried, and answered over
  REST instead. There each REST read is a slow round trip, so `RepositoryBatch`
  answers pushed branches, commit dates, comparisons and changed files from a
  git mirror (`otto/git_mirror.py`) when git can fetch the repository in time.
* The CI of many immutable commits across repositories is one more batched query,
  `branch_checks`; over REST it is two reads a commit under a hard cap. Nothing
  it starts outlives the deadline it was given.

No more than `MAX_CONCURRENCY` `gh` processes run at once, however many threads
are reading.

Entries live under `${XDG_CACHE_HOME:-~/.cache}/otto/gh-etag`, one file per
`(credential, endpoint)`, written atomically so concurrent processes on one
machine share them safely — two tokens on one host never share an ETag or a
cached body. `OTTO_GH_CACHE=0` turns the cache off; `OTTO_GH_CACHE_STATS=1`
prints cache counts and cumulative subprocess timings by operation to stderr at exit.
"""
from __future__ import annotations

import atexit
import functools
import hashlib
import json
import math
import os
import random
import re
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
from collections import deque
from collections.abc import Mapping
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path

from . import git_mirror, github_budget as budget
from .shared_reads import AuthorizedPages, BoardReadError, REPRESENTATION, UpstreamPage
from .core.github_names import repository_name
from .core.observations import (  # noqa: F401 - re-exported for existing importers
    CONFLICTING, MERGEABLE, MERGE_STATES, UNKNOWN, ActivityRecord, ActivitySnapshot,
    BranchCheck, CheckContext, merge_state)

STATS = {"304": 0, "200": 0}
_TIMINGS = {}
_MEASURE = os.environ.get("OTTO_GH_CACHE_STATS") == "1"
STATES = {"success": 0, "failure": 1, "pending": 3}
_TIMEOUT = 60
_PRUNE_DAYS = 7
_STATUS = re.compile(r"HTTP/\S+\s+(\d{3})")
# GitHub's own rollup states, in the words a reader acts on.
_REPORTED = {"SUCCESS": "success", "FAILURE": "failure", "ERROR": "failure",
             "PENDING": "pending", "EXPECTED": "pending"}
_GREEN = frozenset({"SUCCESS", "NEUTRAL", "SKIPPED"})
#: GitHub's REST comparison lists no more changed files than this.
_REST_COMPARE_FILES = 300
#: An open pull request this long without activity has no checks read over REST.
_INACTIVE = timedelta(days=7)
#: The deadline of the current thread's reads; see :func:`branch_checks`.
_DEADLINE = threading.local()
#: Seconds a request needs left before a deadline to be started at all.
_MIN_REQUEST = 1.0
_CACHE_SCOPES: dict[str, str] = {}
# The scope probe (a `gh` CLI round trip) runs once, not once per reader.
_CACHE_LOCK = threading.Lock()
_STATS_LOCK = threading.Lock()
#: ``gh`` processes this process runs at once; GitHub throttles wider bursts.
MAX_CONCURRENCY = 8
_IN_FLIGHT = threading.BoundedSemaphore(MAX_CONCURRENCY)
#: ``gh`` exits 4 when it cannot authenticate, and a broker wrapper exits 4 for
#: every command it will not serve, among them ``gh api`` with a request body.
_AUTH_EXIT = 4
#: The ``gh`` seams found to refuse GraphQL; asking again only spawns a refusal.
_NO_GRAPHQL: set = set()
#: Per credential partition, the verdict of its one ``gh api graphql`` probe:
#: ``True`` once it refused, ``False`` once it answered. One probe per partition
#: is remembered for the process, whatever workspace or repository asks next.
_GRAPHQL_PROBED: dict[str, bool] = {}
#: The lock that serializes a partition's first probe, so readers that start
#: together spend one probe rather than one each; and the lock over both tables.
_GRAPHQL_PROBES: dict[str, threading.Lock] = {}
_GRAPHQL_LOCK = threading.Lock()
#: The ``gh`` seams that have sent a GraphQL query.
_GRAPHQL_SERVED: set = set()


class GraphQLRefused(ValueError):
    """This host's ``gh`` will not send a GraphQL query; asking again cannot help."""


class GitHubUnavailable(RuntimeError):
    """A dashboard read the shared budget could not complete.

    The read is ``unknown`` — throttled, exhausted or stopped by the reserve —
    never an empty result, so a caller never mistakes a bounded-out read for
    "nothing found". A definite refusal (a bad credential or a missing
    resource) instead raises :class:`github_budget.GitHubBudgetError`.
    """


# The dashboard operations ``otto/github_budget.py`` names, so a caller can
# validate its label before spending: task flow, pulse and readiness are REST
# core reads, the pull-request checks rollup is one GraphQL point spend and a
# search is its own metered bucket.
DASHBOARD_OPERATIONS = tuple(budget.OPERATION_BUDGET)

ROLLUP_QUERY = """query($owner: String!, $name: String!, $number: Int!) {
  rateLimit { cost remaining resetAt }
  repository(owner: $owner, name: $name) {
    pullRequest(number: $number) {
      number
      headRefOid
      state
      merged
      commits(last: 1) { nodes { commit { statusCheckRollup {
        state
        contexts(first: 100) { totalCount nodes {
          __typename
          ... on CheckRun { name status conclusion }
          ... on StatusContext { context state }
        } }
      } } } }
    }
  }
}"""


def enabled() -> bool:
    return os.environ.get("OTTO_GH_CACHE", "1") != "0"


def cache_dir() -> Path:
    base = os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache")
    return Path(base) / "otto" / "gh-etag"


def _entry_path(scope: str, endpoint: str) -> Path:
    key = f"{scope}\x00{endpoint}"
    return cache_dir() / (hashlib.sha256(key.encode("utf-8")).hexdigest() + ".json")


def _load(scope: str, endpoint: str):
    """The cached {etag, body} for `(scope, endpoint)`, or None when unusable."""
    try:
        entry = json.loads(_entry_path(scope, endpoint).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if (not isinstance(entry, dict) or entry.get("scope") != scope
            or entry.get("endpoint") != endpoint
            or not isinstance(entry.get("etag"), str) or not entry["etag"]
            or "body" not in entry):
        return None
    return entry


def _store(scope: str, endpoint: str, etag: str, body) -> None:
    directory = cache_dir()
    try:
        directory.mkdir(parents=True, exist_ok=True)
        handle, temporary = tempfile.mkstemp(dir=directory, prefix=".tmp-", suffix=".json")
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as file:
                json.dump({"scope": scope, "endpoint": endpoint, "etag": etag, "body": body},
                          file)
            os.replace(temporary, _entry_path(scope, endpoint))
        except BaseException:
            try:
                os.unlink(temporary)
            except OSError:
                pass
            raise
    except OSError:
        return  # A cache that cannot be written only costs the next read.
    if random.random() < 0.01:
        _prune(directory)


def _prune(directory: Path) -> None:
    # Reads with a changing query (`page=`) leave entries nobody asks for again.
    cutoff = time.time() - _PRUNE_DAYS * 86400
    for path in directory.glob("*.json"):
        try:
            if path.stat().st_mtime < cutoff:
                path.unlink()
        except OSError:
            pass


def _parse_headers(stdout: str):
    """(status, etag, body text, headers) from `gh api -i` output."""
    parts = re.split(r"\r?\n\r?\n", stdout, maxsplit=1)
    head, body = parts[0], parts[1] if len(parts) > 1 else ""
    lines = head.splitlines()
    match = _STATUS.match(lines[0]) if lines else None
    status = int(match[1]) if match else None
    etag = None
    headers: dict[str, str] = {}
    for line in lines[1:]:
        name, sep, value = line.partition(":")
        if not sep:
            continue
        name, value = name.strip(), value.strip()
        if name.lower() == "etag":
            etag = value
        if name:
            headers[name] = value
    return status, etag, body, headers


def _parse(stdout: str):
    """(status, etag, body text) from `gh api -i` output."""
    status, etag, body, _headers = _parse_headers(stdout)
    return status, etag, body


def _report() -> None:
    timings = " ".join(f"{key}={count} calls/{seconds:.1f}s"
                       for key, (count, seconds) in sorted(_TIMINGS.items()))
    print(f"gh: 304={STATS['304']} 200={STATS['200']} {timings}".rstrip(), file=sys.stderr)


if _MEASURE:
    atexit.register(_report)


def _time_left() -> float | None:
    """Seconds until this thread's deadline; ``None`` when it has none."""
    deadline = getattr(_DEADLINE, "at", None)
    return None if deadline is None else deadline - time.monotonic()


def _run(command, text=""):
    """The single `gh` subprocess seam; tests replace it or preload a fake `gh`.

    On a thread with a deadline, neither the wait for a slot nor the process
    outlives it.
    """
    refusal = f"gh {' '.join(command[1:])} could not complete"
    left = _time_left()
    if not _IN_FLIGHT.acquire(timeout=None if left is None else max(0.0, left)):
        raise ValueError(refusal)
    try:
        left = _time_left()
        if left is not None and left < _MIN_REQUEST:
            raise ValueError(refusal)
        started = time.monotonic()
        try:
            return subprocess.run(command, input=text, capture_output=True, encoding="utf-8",
                                  timeout=_TIMEOUT if left is None else min(_TIMEOUT, left), check=False)
        finally:
            if _MEASURE:
                # Only fixed labels. Never emit an endpoint, query, header or body.
                path = command[-1].partition("?")[0]
                group = next((name for name in ("graphql", "issues", "pulls", "activity",
                                                "commits", "compare") if name in path.split("/")),
                             "other")
                with _STATS_LOCK:
                    count, seconds = _TIMINGS.get(group, (0, 0.0))
                    _TIMINGS[group] = count + 1, seconds + time.monotonic() - started
    except (OSError, UnicodeError, subprocess.TimeoutExpired) as exc:
        raise ValueError(refusal) from exc
    finally:
        _IN_FLIGHT.release()


def _count(status: str) -> None:
    with _STATS_LOCK:
        STATS[status] += 1


def _check_endpoint(endpoint: str) -> None:
    if (not isinstance(endpoint, str) or not endpoint.startswith("/")
            or any(character.isspace() or not character.isprintable() for character in endpoint)):
        raise ValueError("endpoint must be a printable slash-prefixed REST path")


#: A content-addressed REST path: ``/git/commits/{sha}`` names one commit, and
#: a commit is immutable, so its stored body is its answer. A merged pull
#: request's file list is final too, but a number is not a digest, so a caller
#: that knows names it (`immutable=`).
_IMMUTABLE = re.compile(r"/repos/[^/\s]+/[^/\s]+/git/commits/[0-9a-f]{40}(?:[0-9a-f]{24})?")


def _immutable(endpoint: str, named: bool) -> bool:
    """Whether ``endpoint``'s answer can never change; ``named`` is the caller's own word."""
    return bool(named) or _IMMUTABLE.fullmatch(endpoint) is not None


def _touch(scope: str, endpoint: str) -> None:
    """Re-stamp a served entry, so the prune keeps what is still being read."""
    try:
        os.utime(_entry_path(scope, endpoint))
    except OSError:
        pass


def _rest_reply(endpoint: str, run, scope: str, *, cache: bool = True, immutable: bool = False):
    """One `gh api` REST GET as a budget :class:`github_budget.Reply`.

    A 200 payload is the parsed body and a 304 payload the cached body, so the
    free revalidation still serves the last good body and the cache and the
    ``304``/``200`` counters are updated exactly as on the plain path. A reply
    for an immutable resource (see :func:`_immutable`) is its stored body
    without a round trip at all, since no revalidation could change it. The
    response's rate-limit headers are carried through, so the budget observes
    the shared quota. Any other status is returned unreconciled — the budget,
    not this function, classifies and bounds it — and a missing status line
    (``gh`` itself failed, e.g. exit 4 on a broker host) reports as a transient
    502 so a bounded retry still applies. ``cache=False`` always fetches, for a
    caller that needs this reply's own headers.
    """
    cache = cache and enabled()
    cached = _load(scope, endpoint) if cache else None
    if cached is not None and _immutable(endpoint, immutable):
        _count("304")
        _touch(scope, endpoint)
        return budget.Reply(304, {}, cached["body"])
    command = ["gh", "api", "--hostname", "github.com", "--include"]
    if cached is not None:
        command += ["-H", f"If-None-Match: {cached['etag']}"]
    command.append(endpoint)
    result = run(command)
    status, etag, body, headers = _parse_headers(result.stdout or "")
    if status == 304 and cached is not None:
        _count("304")
        _touch(scope, endpoint)
        return budget.Reply(304, headers, cached["body"])
    if status == 200:
        try:
            parsed = json.loads(body)
        except ValueError as exc:
            raise ValueError(f"gh api GET {endpoint} returned invalid JSON") from exc
        _count("200")
        if etag and cache:
            _store(scope, endpoint, etag, parsed)
        return budget.Reply(200, headers, parsed)
    return budget.Reply(status if status is not None else 502, headers, None)


def _cache_scope(scope: str | None) -> str:
    """The credential partition a cached ETag and body are keyed under.

    An explicit ``scope`` wins. Otherwise the running credential context is
    used — ``otto/boards.py::board_credential_scope`` — so a raw ``GH_TOKEN``
    (or ``GITHUB_TOKEN``) hashes to its own label and a host whose ``gh`` CLI
    is the credential resolves once to its installation label. Resolved labels
    are memoized per raw-token value, so the ``gh`` probe runs once and two
    tokens on one host still keep two partitions. A host with no resolvable
    context falls back to one host-level label rather than refuse: the plain
    read must still work, and there is no second credential to keep it from.
    """
    if scope:
        return scope
    from .core.board_reader import BoardReadError, board_credential_scope
    key = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN") or ""
    label = _CACHE_SCOPES.get(key)
    if label is None:
        with _CACHE_LOCK:
            label = _CACHE_SCOPES.get(key)
            if label is None:
                try:
                    label = board_credential_scope()
                except BoardReadError:
                    label = "ctx-unknown"
                _CACHE_SCOPES[key] = label
    return label


def _credential(scope: str | None):
    """This host's credential-partitioned budget (see ``otto/github_budget.py``).

    The scope defaults to the same credential fingerprint the board reader
    already caches under (``otto.core.board_reader.board_credential_scope``), so
    two credentials on one host keep two budgets and neither spends the other's
    quota.
    """
    if scope is None:
        from .core.board_reader import board_credential_scope
        scope = board_credential_scope()
    return budget.for_credential(scope)


def read(endpoint: str, *, run=None, operation: str | None = None,
         control: bool = False, scope: str | None = None, immutable: bool = False):
    """GET a GitHub REST endpoint as parsed JSON; free when it has not changed.

    ``immutable`` says the endpoint's answer can never change — a merged pull
    request's file list — and is detected for the content-addressed
    ``/git/commits/{sha}`` path besides (see :func:`_immutable`). A read of one
    that is already cached is answered from disk, with no round trip.

    With no ``operation`` this is the plain cached GET: the ETag makes an
    unchanged read free and any failure raises ``ValueError``. When
    ``operation`` names a dashboard operation (``task-flow``, ``pulse``,
    ``ready``, ``pr-checks`` or ``search`` — ``DASHBOARD_OPERATIONS``) the read
    is admitted against that operation's budget on this host's credential: a
    read the budget could not complete raises :class:`GitHubUnavailable` with
    its disposition, never an empty result, and the credential's reserve keeps
    the last slice for a control read.

    Either way the cached ETag and body are keyed by the credential (see
    :func:`_cache_scope`), so a second token on one host never sends or
    receives the first token's validator or cached body.
    """
    _check_endpoint(endpoint)
    run = run or _run
    if operation is not None:
        scope = _cache_scope(scope)
        outcome = _credential(scope).read(
            operation, lambda: _rest_reply(endpoint, run, scope, immutable=immutable),
            control=control)
        if not outcome.known:
            raise GitHubUnavailable(f"gh read {operation} incomplete: {outcome.reason}")
        return outcome.payload
    cached = None
    if enabled():
        scope = _cache_scope(scope)
        cached = _load(scope, endpoint)
    if cached is not None and _immutable(endpoint, immutable):
        _count("304")
        _touch(scope, endpoint)
        return cached["body"]
    command = ["gh", "api", "--hostname", "github.com", "--include"]
    if cached is not None:
        command += ["-H", f"If-None-Match: {cached['etag']}"]
    command.append(endpoint)
    result = run(command)
    status, etag, body = _parse(result.stdout or "")
    if status == 304 and cached is not None:
        # gh exits 1 on a 304; the status line, not the exit code, says what happened.
        _count("304")
        _touch(scope, endpoint)
        return cached["body"]
    if status != 200 or result.returncode:
        raise ValueError(f"gh api GET {endpoint} failed (exit {result.returncode or 1})")
    try:
        parsed = json.loads(body)
    except ValueError as exc:
        raise ValueError(f"gh api GET {endpoint} returned invalid JSON") from exc
    _count("200")
    if etag and enabled():
        _store(scope, endpoint, etag, parsed)
    return parsed


_OBSERVATION_PATH = re.compile(
    r"/repos/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+/issues/([1-9][0-9]*)(/comments)?")
_OBSERVATION_BYTES = 4 * 1024 * 1024


def _observation_target(endpoint, representation):
    _check_endpoint(endpoint)
    path, _, query = endpoint.partition("?")
    target = _OBSERVATION_PATH.fullmatch(path)
    if (representation != REPRESENTATION or target is None or "#" in query
            or len(endpoint) > 1024
            or any(part in {".", ".."} for part in path.split("/"))):
        raise BoardReadError("unsupported GitHub observation target")
    try:
        options = urllib.parse.parse_qsl(query, strict_parsing=True, max_num_fields=3)
    except ValueError:
        options = None
    if options is None:
        raise BoardReadError("unsupported GitHub observation parameters")
    params = dict(options)
    if len(options) != len(params) or set(params) - {"since", "per_page", "page"}:
        raise BoardReadError("unsupported GitHub observation parameters")
    if target[2] is None:
        if options:
            raise BoardReadError("unsupported GitHub observation parameters")
        return int(target[1]), None
    since = params.get("since")
    if since is not None and not re.fullmatch(
            r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|[+-]\d\d:\d\d)", since):
        raise BoardReadError("invalid GitHub observation timestamp")
    size, page = params.get("per_page", "30"), params.get("page", "1")
    if (not re.fullmatch(r"[1-9][0-9]{0,2}", size) or int(size) > 100
            or not re.fullmatch(r"[1-9][0-9]{0,8}", page)):
        raise BoardReadError("invalid GitHub observation page")
    return int(target[1]), int(size)


def _observation_reply(run, grant, endpoint, representation, timeout, target):
    """One exact GitHub GET using the authenticated broker's explicit transport."""
    command = ["gh", "api", "--hostname", "github.com", "--include",
               "--method", "GET", "-H", f"Accept: {representation}", endpoint]
    try:
        result = run(grant, command, timeout=timeout)
    except (OSError, UnicodeError, subprocess.TimeoutExpired):
        return budget.Reply(502)
    status, _, body, headers = _parse_headers(result.stdout or "")
    reply = budget.Reply(status or 502, headers)
    resource = reply.header("x-ratelimit-resource")
    if resource is not None and resource != budget.CORE:
        return budget.Reply(422)
    if status == 200 and result.returncode:
        return budget.Reply(422, headers)
    if (len(body) > _OBSERVATION_BYTES
            or len(body.encode("utf-8")) > _OBSERVATION_BYTES):
        return budget.Reply(422, headers) if status == 200 else reply
    if status not in (200, 403, 429):
        return reply
    try:
        payload = json.loads(body)
    except ValueError:
        return budget.Reply(422, headers) if status == 200 else reply
    if status == 200:
        media = (reply.header("content-type") or "").split(";", 1)[0].strip().lower()
        issue, page_size = target
        if media not in {"application/json", representation}:
            return budget.Reply(422, headers)
        if page_size is None:
            complete = (isinstance(payload, dict) and type(payload.get("number")) is int
                        and payload["number"] == issue and type(payload.get("comments")) is int
                        and payload["comments"] >= 0)
        else:
            complete = (isinstance(payload, list) and len(payload) <= page_size
                        and all(isinstance(row, dict) for row in payload)
                        and (len(payload) == page_size
                             or not re.search(r'\brel\s*=\s*"?next\b', reply.header("link") or "",
                                              flags=re.IGNORECASE)))
        if not complete:
            return budget.Reply(422, headers)
        _count("200")
    return budget.Reply(status, headers, payload)


class ObservationReader:
    """Opt-in broker-only reader for issue and issue comment observations.

    Construct it with the authenticated request's authorize(endpoint, media)
    callback and the broker's shared coordinator. The explicit transport
    run(grant, command, timeout=...) must use credentials bound to that grant
    and enforce the timeout. No ambient CLI, credential label or disk cache is
    used. Bind the callbacks to the authenticated request before handing the
    reader to the board walker, which may call it from worker threads.
    """

    def __init__(self, *, authorize, run, coordinator, clock=time.time,
                 max_age=60, timeout=_TIMEOUT):
        if not callable(authorize) or not callable(run) or coordinator is None or run is _run:
            raise ValueError("an authenticated GitHub broker is required")
        if type(timeout) not in (int, float) or not math.isfinite(timeout) or not 0 < timeout <= _TIMEOUT:
            raise ValueError("invalid GitHub observation timeout")
        self._run = run
        self._clock = clock
        self._timeout = timeout
        self._pages = AuthorizedPages(authorize=authorize, fetch_authorized=self._fetch,
                                      coordinator=coordinator, clock=clock, max_age=max_age)

    @property
    def pages(self):
        """Grant-bound page source for the incremental board observation walk."""
        return self._pages

    def __call__(self, endpoint, *, operation="pulse"):
        if operation != "pulse":
            raise BoardReadError("unsupported GitHub observation operation")
        return self.observe(endpoint).value

    def observe(self, endpoint, *, representation=REPRESENTATION):
        """Return the JSON page and its original start-of-collection cutoff."""
        _observation_target(endpoint, representation)
        return self._pages.observe(endpoint, representation=representation)

    def read_control(self, endpoint, *, representation=REPRESENTATION):
        """Run an independent GET for trusted control traffic on this quota."""
        _observation_target(endpoint, representation)
        return self._pages.control(endpoint, representation=representation).value

    def _fetch(self, endpoint, representation, grant, current, control):
        target = _observation_target(endpoint, representation)
        credential = budget.for_quota_owner(grant.quota_owner)
        started = self._clock()
        deadline = time.monotonic() + self._timeout

        def time_left():
            left = deadline - time.monotonic()
            if left <= 0:
                raise BoardReadError("GitHub observation timed out")
            return left

        def request():
            current()
            return _observation_reply(self._run, grant, endpoint, representation,
                                      time_left(), target)

        def after_attempt():
            current()
            time_left()

        outcome = credential.read("pulse", request, control=control, after_attempt=after_attempt,
                                  deadline=deadline)
        if not outcome.known or not isinstance(outcome.payload, (list, dict)):
            raise BoardReadError("GitHub observation incomplete")
        return UpstreamPage(200, True, started, outcome.payload)


def _board_tail_reply(endpoint, run, pages):
    """Read an advertised tail in one broker process. Require each response boundary.

    With --include, gh preserves the HTTP headers and array of each page, even
    on versions that otherwise join arrays. A short walk cannot prove absence.
    """
    result = run(["gh", "api", "--hostname", "github.com", "--include", "--paginate", endpoint])
    output = (result.stdout or "").lstrip()
    decoder = json.JSONDecoder()
    rows = []
    for index in range(pages):
        status, _, body, headers = _parse_headers(output)
        if status is None:
            raise ValueError("unverified paginated GitHub board response")
        if status != 200:
            return budget.Reply(status, headers)
        body = body.lstrip()
        page, end = decoder.raw_decode(body)
        output = body[end:].lstrip()
        if (not isinstance(page, list) or not 0 < len(page) <= 100
                or index < pages - 1 and len(page) != 100):
            raise ValueError("malformed paginated GitHub board response")
        rows.extend(page)
        _count("200")
    reply = budget.Reply(200, headers, rows)
    if result.returncode or output or 'rel="next"' in (reply.header("link") or ""):
        raise ValueError("incomplete paginated GitHub board response")
    return reply


def _board_pages(endpoint, cap, *, run=None, operation="pulse", control=False, scope=None):
    """Return (rows, complete, error) for the since-filtered comments of one board.

    Keep the conditional first GET. Only combine the remaining pages when
    GitHub explicitly bounds them within this read's cap. On an older CLI or
    missing pagination metadata the caller can continue page by page.
    """
    _check_endpoint(endpoint)
    run, scope = run or _run, _cache_scope(scope)
    credential = _credential(scope)
    first = None

    def start():
        nonlocal first
        first = _rest_reply(endpoint + "&page=1", run, scope)
        return first

    outcome = credential.read(operation, start, control=control)
    if not outcome.known:
        raise GitHubUnavailable(f"gh read {operation} incomplete: {outcome.reason}")
    rows = outcome.payload
    if not isinstance(rows, list) or len(rows) > 100:
        raise ValueError("invalid comments response")
    if len(rows) < 100:
        return rows, True, None
    link = first.header("link") or ""
    last = re.search(r'<https://api\.github\.com/[^>]*[?&]page=(\d+)(?:&[^>]*)?>;\s*rel="last"', link)
    if not last or not 2 <= (count := int(last[1])) <= cap or first.remaining is None:
        return rows, False, None
    try:
        outcome = credential.read(
            operation, lambda: _board_tail_reply(endpoint + "&page=2", run, count - 1),
            control=control, pages=count - 1)
    except ValueError:
        # A wrapper may not implement --paginate or preserve headers.
        return rows, False, None
    except budget.GitHubBudgetError as exc:
        return rows, False, str(exc)
    if not outcome.known:
        if not outcome.attempts:
            return rows, False, None
        return rows, False, f"gh read {operation} incomplete: {outcome.reason}"
    return rows + outcome.payload, True, None


read.board_pages = _board_pages


def _number(value):
    if type(value) is not int or value <= 0:
        raise ValueError("pull request number must be a positive integer")
    return value


def _positive(value, label):
    if (isinstance(value, bool) or not isinstance(value, (int, float))
            or not math.isfinite(value) or value <= 0):
        raise ValueError(f"{label} must be a positive finite number of seconds")
    return float(value)


def _row(node):
    if not isinstance(node, dict):
        return None
    if node.get("__typename") == "CheckRun":
        name, status, conclusion = node.get("name"), node.get("status"), node.get("conclusion")
        pending = status != "COMPLETED"
        failed = not pending and (conclusion or "").upper() not in _GREEN
    else:
        name, status = node.get("context"), node.get("state")
        conclusion = status
        pending = status == "PENDING"
        failed = not pending and status != "SUCCESS"
    return {"name": name, "status": status, "conclusion": conclusion,
            "pending": pending, "failed": failed}


def _rollup(payload, repository: str, number: int) -> dict:
    """Interpret one GraphQL response; report fixed text, never raw API output."""
    if not isinstance(payload, dict) or payload.get("errors"):
        raise ValueError("GitHub rejected the pull request checks query")
    data = payload.get("data")
    repository_data = data.get("repository") if isinstance(data, dict) else None
    pull = repository_data.get("pullRequest") if isinstance(repository_data, dict) else None
    if not isinstance(pull, dict):
        raise ValueError(f"pull request {repository}#{number} was not found")
    commits = pull.get("commits")
    commit_nodes = commits.get("nodes") if isinstance(commits, dict) else None
    first = (commit_nodes[0] if isinstance(commit_nodes, list) and commit_nodes
             and isinstance(commit_nodes[0], dict) else {})
    commit = first.get("commit")
    rollup = commit.get("statusCheckRollup") if isinstance(commit, dict) else None
    rollup = rollup if isinstance(rollup, dict) else {}
    contexts = rollup.get("contexts")
    contexts = contexts if isinstance(contexts, dict) else {}
    context_nodes = contexts.get("nodes")
    rows = [row for row in (_row(node) for node in
                            (context_nodes if isinstance(context_nodes, list) else [])) if row]
    total = contexts.get("totalCount")
    total = total if type(total) is int else len(rows)
    reported = rollup.get("state")
    reported = reported if isinstance(reported, str) else None
    # No contexts yet means the checks have not been created; keep waiting.
    state = _REPORTED.get(reported, "pending") if total else "pending"
    limit = data.get("rateLimit") if isinstance(data, dict) else None
    return {
        "repository": repository,
        "number": pull.get("number") if type(pull.get("number")) is int else number,
        "sha": pull.get("headRefOid"),
        "merged": bool(pull.get("merged")),
        "state": state,
        "reported_state": reported,
        "total": total,
        "checks": tuple(rows),
        "failing": tuple(row["name"] for row in rows if row["failed"]),
        "rate_limit": ({"cost": limit.get("cost"), "remaining": limit.get("remaining"),
                        "reset_at": limit.get("resetAt")} if isinstance(limit, dict) else None),
    }


def _graphql_limits(payload) -> dict:
    """GitHub's reported GraphQL point budget, as meter headers for the budget.

    The rollup query already asks for ``rateLimit``; mapping it onto the same
    header names the REST path uses lets one budget observe both transports.
    An unparseable or absent block leaves the budget unobserved for this reply,
    never zero.
    """
    data = payload.get("data") if isinstance(payload, dict) else None
    limit = data.get("rateLimit") if isinstance(data, dict) else None
    if not isinstance(limit, dict):
        return {}
    headers: dict[str, str] = {}
    if isinstance(limit.get("remaining"), int) and not isinstance(limit["remaining"], bool):
        headers["x-ratelimit-remaining"] = str(limit["remaining"])
    reset = limit.get("resetAt")
    if isinstance(reset, str):
        try:
            headers["x-ratelimit-reset"] = str(
                datetime.fromisoformat(reset.replace("Z", "+00:00")).timestamp())
        except ValueError:
            pass
    return headers


def _graphql(query: str, variables: dict, label: str, *, run, operation: str | None,
             control: bool, scope: str | None, partial: bool = False):
    """POST one GraphQL query, budgeted when ``operation`` names a dashboard read.

    ``partial`` accepts an answer that carries any repository beside errors, for a
    batched query whose caller reports each missing alias itself. A ``gh`` that
    will not send the query raises :class:`GraphQLRefused` before any retry. On a
    thread with a deadline a failed reply is final, since a backoff would outlive it.
    """
    body = json.dumps({"query": query, "variables": variables})
    seam = run or _run

    def refused():
        return GraphQLRefused(f"gh api graphql refused (exit {_AUTH_EXIT})")

    if seam in _NO_GRAPHQL:
        raise refused()

    def send():
        result = seam(["gh", "api", "--hostname", "github.com", "--input", "-", "graphql"], body)
        if result.returncode == _AUTH_EXIT:
            _NO_GRAPHQL.add(seam)
            raise refused()
        _GRAPHQL_SERVED.add(seam)
        return result

    def probe():
        """One GraphQL probe per credential partition, never two side by side.

        The production seam is one process-wide function, so a host whose ``gh``
        will not send a query is asked once and remembered for every later
        reader. Readers that start together would each spend a probe before the
        first answer arrived, so a partition's first probe runs alone and the
        rest wait for its verdict; a partition that answered never waits again.
        An injected seam keeps the narrower per-seam memory, so one test's
        refusal never reaches another.
        """
        if run is not None and run is not _run:
            return send()
        label = _cache_scope(scope)
        with _GRAPHQL_LOCK:
            verdict = _GRAPHQL_PROBED.get(label)
            if verdict is None:
                gate = _GRAPHQL_PROBES.setdefault(label, threading.Lock())
        if verdict:
            raise refused()
        if verdict is False:
            return send()
        with gate:
            with _GRAPHQL_LOCK:
                verdict = _GRAPHQL_PROBED.get(label)
            if verdict:
                raise refused()
            if verdict is None:
                try:
                    result = send()
                except GraphQLRefused:
                    with _GRAPHQL_LOCK:
                        _GRAPHQL_PROBED[label] = True
                    raise
                with _GRAPHQL_LOCK:
                    _GRAPHQL_PROBED[label] = False
                return result
        # Another thread just confirmed support. Never hold a probe lock over I/O.
        return send()

    def parse(result):
        try:
            return json.loads(result.stdout or "")
        except ValueError as exc:
            raise ValueError("gh api graphql returned invalid JSON") from exc

    def usable(result):
        """The payload of a failed exit that still answered, under ``partial``."""
        if not partial:
            return None
        try:
            payload = parse(result)
        except ValueError:
            return None
        data = payload.get("data") if isinstance(payload, dict) else None
        answered = isinstance(data, dict) and any(
            value for key, value in data.items() if key != "rateLimit")
        return payload if answered else None

    if operation is None:
        result = probe()
        if not result.returncode:
            return parse(result)
        payload = usable(result)
        if payload is None:
            raise ValueError(f"gh api graphql failed (exit {result.returncode})")
        return payload

    def request():
        result = probe()
        if result.returncode:
            payload = usable(result)
            if payload is None:
                if _time_left() is not None:
                    return budget.Reply(422, {}, None)
                # A throttle is named only on stderr and needs its long wait, unlike a 5xx.
                if "rate limit" in (result.stderr or "").lower():
                    return budget.Reply(403, {}, {"message": result.stderr})
                return budget.Reply(502, {}, None)
        else:
            payload = parse(result)
        return budget.Reply(200, _graphql_limits(payload), payload)

    outcome = _credential(_cache_scope(scope)).read(operation, request, control=control)
    if not outcome.known:
        raise GitHubUnavailable(f"gh {label} {operation} incomplete: {outcome.reason}")
    return outcome.payload


def checks(repository: str, number: int, *, run=None, operation: str | None = None,
           control: bool = False, scope: str | None = None) -> dict:
    """One batched GraphQL request: a pull request's current check rollup.

    With ``operation`` set (``pr-checks`` names this caller) the request is
    admitted against the GraphQL budget on this host's credential, and the
    rollup's reported ``cost``/``remaining`` feed the budget; an incomplete read
    raises :class:`GitHubUnavailable` rather than reporting an empty rollup.
    """
    owner, name = repository_name(repository).split("/")
    number = _number(number)
    payload = _graphql(ROLLUP_QUERY, {"owner": owner, "name": name, "number": number}, "checks",
                       run=run, operation=operation, control=control, scope=scope)
    return _rollup(payload, repository, number)


_OID = re.compile(r"[0-9a-f]{40}(?:[0-9a-f]{24})?")


def commit_dates(repository: str, shas, *, run=None, operation: str | None = None,
                 control: bool = False, scope: str | None = None) -> dict[str, str]:
    """``{sha: committer date}`` for many commits, one GraphQL point per hundred.

    A sha the repository does not hold is absent from the result. With
    ``operation`` set (``branch-tips`` names this caller) each request is
    admitted against the GraphQL budget, and an incomplete read raises
    :class:`GitHubUnavailable` rather than returning a partial answer. Where
    GraphQL is refused, each commit is one REST read.
    """
    owner, name = repository_name(repository).split("/")
    shas = list(dict.fromkeys(shas))
    if not all(isinstance(sha, str) and _OID.fullmatch(sha) for sha in shas):
        raise ValueError(f"{repository}: not a commit sha")
    dates: dict[str, str] = {}
    for start in range(0, len(shas), 100):
        batch = shas[start:start + 100]
        objects = " ".join(f'c{index}: object(oid: "{sha}") {{ ... on Commit {{ committedDate }} }}'
                           for index, sha in enumerate(batch))
        try:
            payload = _graphql(
                "query($owner: String!, $name: String!) { rateLimit { cost remaining resetAt } "
                f"repository(owner: $owner, name: $name) {{ {objects} }} }}",
                {"owner": owner, "name": name}, "commit dates",
                run=run, operation=operation, control=control, scope=scope)
        except GraphQLRefused:
            return _rest_commit_dates(f"{owner}/{name}", shas, run=run,
                                      operation=operation and "pulse", control=control, scope=scope)
        data = payload.get("data") if isinstance(payload, dict) else None
        found = data.get("repository") if isinstance(data, dict) else None
        if not isinstance(found, dict) or payload.get("errors"):
            raise ValueError(f"GitHub rejected the commit date query for {repository}")
        for index, sha in enumerate(batch):
            node = found.get(f"c{index}")
            if isinstance(node, dict) and isinstance(node.get("committedDate"), str):
                dates[sha] = node["committedDate"]
    return dates


def _rest_commit_dates(repository: str, shas: list, **options) -> dict[str, str]:
    def date(sha):
        try:
            return read(f"/repos/{repository}/git/commits/{sha}", **options)["committer"]["date"]
        except (KeyError, TypeError, ValueError, budget.GitHubBudgetError):
            return None  # not held here; an unread budget still raises

    with ThreadPoolExecutor(max_workers=MAX_CONCURRENCY) as pool:
        return {sha: found for sha, found in zip(shas, pool.map(date, shas)) if found}


#: GitHub's check run conclusions that fail a commit. ``CANCELLED`` and ``STALE``
#: are neither a failure nor a pass.
_CHECK_FAILED = frozenset({"FAILURE", "TIMED_OUT", "ACTION_REQUIRED", "STARTUP_FAILURE"})
#: REST requests one :func:`branch_checks` call may make, two for each commit.
_REST_CHECK_GETS = 12
#: Commits one GraphQL query of :func:`branch_checks` asks about.
_CHECK_BATCH = 50
_COMMIT_CHECKS = """fragment Checks on Commit { oid statusCheckRollup { state contexts(first: 100) {
  pageInfo { hasNextPage }
  nodes {
    __typename
    ... on CheckRun { name status conclusion startedAt completedAt
      checkSuite { app { slug } workflowRun { workflow { databaseId name } } } }
    ... on StatusContext { context state createdAt }
  }
} } }"""


def _check_word(reported) -> str | None:
    """A rollup or commit status state as ``SUCCESS``, ``FAILURE``, ``PENDING`` or ``None``."""
    word = _REPORTED.get(str(reported).upper())
    return word.upper() if word else None


def _run_context(name, app_slug, workflow, status, conclusion, observed_at) -> CheckContext:
    """A check run; ``workflow`` is GraphQL's ``{databaseId, name}``, which REST cannot name."""
    pending = status.upper() != "COMPLETED"
    conclusion = "" if pending else (conclusion or "").upper()
    state = ("PENDING" if pending else "SUCCESS" if conclusion in _GREEN
             else "FAILURE" if conclusion in _CHECK_FAILED else None)
    workflow = workflow or {}
    return CheckContext("check_run", name, app_slug or "", str(workflow.get("databaseId") or ""),
                        workflow.get("name") or "", state, conclusion, observed_at)


def _status_context(name, reported, observed_at) -> CheckContext:
    """A legacy commit status."""
    return CheckContext("status", name, state=_check_word(reported),
                        conclusion=str(reported).upper(), observed_at=observed_at)


def _graphql_context(node: dict) -> CheckContext:
    if node["__typename"] != "CheckRun":
        return _status_context(node["context"], node["state"], node.get("createdAt"))
    suite = node.get("checkSuite") or {}
    return _run_context(node["name"], (suite.get("app") or {}).get("slug"),
                        (suite.get("workflowRun") or {}).get("workflow"), node["status"],
                        node.get("conclusion"), node.get("completedAt") or node.get("startedAt"))


def _branch_check(key: tuple[str, str], sha: str = "", contexts=(), reported: str | None = None,
                  complete: bool = False) -> BranchCheck:
    """The :class:`BranchCheck` of ``key`` from the contexts read on ``sha``.

    ``reported`` is GitHub's combined state of them, which also covers contexts
    past the ones listed. Without ``complete`` the answer is never ``SUCCESS``.
    """
    repository, ref = key
    pinned = _OID.fullmatch(ref) is not None
    found = {context.state for context in contexts}
    failed = [context for context in contexts if context.state == "FAILURE"]
    # GitHub rolls a cancelled run up as a failure; alone it proves none.
    if failed or reported == "FAILURE" and None not in found:
        state = "FAILURE"
    elif "PENDING" in found or reported == "PENDING":
        state = "PENDING"
    else:
        state = "SUCCESS" if complete and found and None not in found else None
    return BranchCheck(
        repository, "" if pinned else ref, sha or (ref if pinned else ""), state, complete,
        min((context.observed_at for context in failed if context.observed_at), default=None),
        tuple(contexts), tuple(dict.fromkeys(context.name for context in failed)))


def _graphql_branch_checks(answers: dict, keys: list, **options) -> None:
    """Answer ``keys`` into ``answers`` with one query across their repositories."""
    repositories: dict[str, list] = {}
    for key in keys:
        repositories.setdefault(key[0], []).append(key)
    fields, aliases = [], {}
    for at, (repository, held) in enumerate(repositories.items()):
        owner, name = repository.split("/")
        objects = []
        for index, key in enumerate(held):
            ref = key[1]
            objects.append(
                f"c{index}: object(oid: {json.dumps(ref)}) {{ ...Checks }}" if _OID.fullmatch(ref) else
                f"c{index}: ref(qualifiedName: {json.dumps('refs/heads/' + ref)}) "
                "{ target { ...Checks } }")
            aliases[f"r{at}", f"c{index}"] = key
        fields.append(f"r{at}: repository(owner: {json.dumps(owner)}, name: {json.dumps(name)}) "
                      f"{{ {' '.join(objects)} }}")
    payload = _graphql(f"query {{ rateLimit {{ cost remaining resetAt }} {' '.join(fields)} }} "
                       f"{_COMMIT_CHECKS}", {}, "branch checks", partial=True, **options)
    data = payload["data"]
    # An error under an alias leaves that commit's list short; one with no path, any of them.
    tainted = {tuple(error.get("path") or ())[:2] for error in payload.get("errors") or ()}
    for alias, key in aliases.items():
        try:
            commit = data[alias[0]][alias[1]]
            if not _OID.fullmatch(key[1]):
                commit = commit["target"]
            sha = commit["oid"]
            rollup = commit.get("statusCheckRollup")
            nodes = rollup["contexts"]["nodes"] if rollup else []
            complete = (not tainted & {(), alias[:1], alias} and all(nodes)
                        and not (rollup and rollup["contexts"]["pageInfo"]["hasNextPage"]))
            answers[key] = _branch_check(
                key, sha, [_graphql_context(node) for node in nodes if node],
                _check_word(rollup["state"]) if rollup else None, complete)
        except (AttributeError, KeyError, TypeError, ValueError):
            continue  # unread


def _rest_branch_check(answers: dict, key: tuple[str, str], get) -> None:
    """Answer ``key`` over REST: the combined status pins the commit its check runs are read on."""
    repository, ref = key
    pinned = _OID.fullmatch(ref) is not None
    head = ref if pinned else urllib.parse.quote(f"heads/{ref}", safe="/")
    combined = get(f"/repos/{repository}/commits/{head}/status?per_page=100")
    sha = combined["sha"]
    if not _OID.fullmatch(sha) or pinned and sha != ref:
        return
    total = combined["total_count"]
    statuses = [_status_context(row["context"], row["state"],
                                row.get("updated_at") or row.get("created_at"))
                for row in combined["statuses"]]
    # With no statuses GitHub calls the combined state ``pending``.
    reported = _check_word(combined["state"]) if total else None
    answers[key] = _branch_check(key, sha, statuses, reported)  # kept if the runs cannot be read
    checks = get(f"/repos/{repository}/commits/{sha}/check-runs?per_page=100")
    runs = [_run_context(run["name"], (run.get("app") or {}).get("slug"), None, run["status"],
                         run.get("conclusion"), run.get("completed_at") or run.get("started_at"))
            for run in checks["check_runs"]]
    complete = len(statuses) >= total and len(runs) >= checks["total_count"]
    answers[key] = _branch_check(key, sha, runs + statuses, reported, complete)


def _rest_branch_checks(answers: dict, keys: list, deadline: float, *, run, control: bool,
                        scope: str) -> None:
    """Answer ``keys`` in the order asked, two at a time, within the request cap."""
    waiting, lock, gets = deque(keys), threading.Lock(), [_REST_CHECK_GETS]

    def get(endpoint: str):
        if deadline - time.monotonic() < _MIN_REQUEST:
            raise ValueError("no time left to read")

        def request():
            reply = _rest_reply(endpoint, run, scope)
            # A failed reply is final: the budget's backoff would outlive the deadline.
            return reply if reply.status in (200, 304) else budget.Reply(422, reply.headers, None)

        outcome = _credential(scope).read("pulse", request, control=control)
        if not outcome.known:
            raise GitHubUnavailable(f"gh read pulse incomplete: {outcome.reason}")
        return outcome.payload

    def work():
        _DEADLINE.at = deadline
        while True:
            with lock:
                if not waiting or gets[0] < 2:
                    return
                gets[0] -= 2
                key = waiting.popleft()
            try:
                _rest_branch_check(answers, key, get)
            except (AttributeError, KeyError, TypeError, OSError, RuntimeError, ValueError):
                pass  # it stays as far as it was read

    # Daemons: a hung read never holds up the process's exit.
    workers = [threading.Thread(target=work, daemon=True) for _ in range(min(2, len(keys)))]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join()


def branch_checks(refs, *, deadline: float, run=None, control: bool = False,
                  scope: str | None = None) -> dict[tuple[str, str], BranchCheck]:
    """The CI of each ``(repository, ref)``, ``ref`` a branch name or a full commit sha.

    This is :class:`~otto.core.observations.BranchChecksPort`. One GraphQL query
    reads every commit, spending the ``pulse-graphql`` budget. Where GraphQL is
    refused each commit is two REST reads of one sha, at most
    ``_REST_CHECK_GETS`` of them in the order asked. A ref not read by
    ``deadline``, a :func:`time.monotonic` instant, answers unread; the call
    returns by then and raises for no single ref.
    """
    answers = {(repository, ref): _branch_check((repository, ref)) for repository, ref in refs}
    readable = []
    for key in answers:
        try:
            repository_name(key[0])
        except ValueError:
            continue
        readable.append(key)
    if not readable or deadline - time.monotonic() < _MIN_REQUEST:
        return answers

    def read_all():
        _DEADLINE.at = deadline
        label = _cache_scope(scope)
        for start in range(0, len(readable), _CHECK_BATCH):
            if deadline - time.monotonic() < _MIN_REQUEST:
                return
            try:
                _graphql_branch_checks(answers, readable[start:start + _CHECK_BATCH], run=run,
                                       operation="pulse-graphql", control=control, scope=label)
            except GraphQLRefused:
                _rest_branch_checks(answers, readable[start:], deadline, run=run or _run,
                                    control=control, scope=label)
                return
            except (KeyError, TypeError, OSError, RuntimeError, ValueError):
                continue  # unread

    reader = threading.Thread(target=read_all, daemon=True)
    reader.start()
    reader.join(max(0.0, deadline - time.monotonic()))
    return dict(answers)


_PULL_PAGE = """query($owner: String!, $name: String!, $after: String, $states: [PullRequestState!]) {
  rateLimit { cost remaining resetAt }
  repository(owner: $owner, name: $name) {
    pullRequests(first: 100, after: $after, states: $states,
                 orderBy: {field: UPDATED_AT, direction: DESC}) {
      pageInfo { hasNextPage endCursor }
      nodes {
        number title url isDraft createdAt updatedAt closedAt mergedAt mergeCommit { oid }
        headRefName headRefOid baseRefName headRepository { nameWithOwner }
        author { login } mergedBy { login }%s
      }
    }
  }
}"""
#: What a reader needs to judge an open pull request. Only the open listing asks:
#: on pages of mostly merged pull requests these fields triple the query time.
_REVIEW_FIELDS = """
        mergeable mergeStateStatus reviewDecision
        reviewRequests(first: 20) { pageInfo { hasNextPage } nodes { requestedReviewer {
          ... on User { login } ... on Bot { login } ... on Mannequin { login }
          ... on Team { slug } } } }
        commits(last: 1) { nodes { commit { committedDate statusCheckRollup { state } } } }"""
#: The GraphQL ``mergeable`` enum as the boolean REST spells it, for the rows
#: :func:`_review_fields` hands readers that expect REST's shape.
_MERGEABLE = {"MERGEABLE": True, "CONFLICTING": False}

#: Aliases per batched query: few requests, each well inside GitHub's time limit
#: even for large file lists.
_BATCH = 25
#: One aliased pull request's merge state and head checks, read together: the
#: conflict, the state GitHub computed it against, and the rollup a queue needs.
_MERGE_FIELDS = """number mergeable mergeStateStatus
        commits(last: 1) { nodes { commit { oid statusCheckRollup { state } } } }"""
#: The explicit bound on one :meth:`RepositoryBatch.merge_states` pass: aliases per
#: query, queries per pass, and the most REST fallback reads it spends.
_MERGE_BATCH = 25
_MERGE_QUERIES = 8
_REST_MERGE_GETS = 25


def _check_state(commit: Mapping | None) -> str | None:
    """A commit's ``statusCheckRollup`` as ``SUCCESS``/``FAILURE``/``PENDING``/``None``."""
    rollup = commit.get("statusCheckRollup") if isinstance(commit, Mapping) else None
    word = _REPORTED.get(str((rollup or {}).get("state")).upper())
    return word.upper() if word else None


def _merge_row(node: Mapping) -> dict:
    """One pull request node as its canonical merge state and its head's checks."""
    commits = node.get("commits")
    nodes = commits.get("nodes") if isinstance(commits, Mapping) else None
    first = nodes[0] if isinstance(nodes, list) and nodes else None
    commit = first.get("commit") if isinstance(first, Mapping) else None
    return {"merge_state": merge_state(node), "check_state": _check_state(commit)}


def _unread_merge_state() -> dict:
    """The honest answer for a pull request whose merge state was not read."""
    return {"merge_state": UNKNOWN, "check_state": None}


def _review_fields(node: dict) -> dict:
    """``requested_reviewers``, ``requested_teams`` and ``mergeable`` as REST names them,
    with the review decision, the head commit's ``SUCCESS``/``FAILURE``/``PENDING``/``None``
    rollup and its ``head_committed_at``, the commit's own time and never a push time.

    ``reviewers_complete`` is ``True`` only when GitHub says the request list ends here
    and every request named its user or team; otherwise someone asked may be missing.
    ``mergeable`` is ``None`` while GitHub computes it; ``merge_state`` states the same
    fact in the one canonical word, and is ``unknown`` until GitHub computes it.
    """
    commits = node["commits"]["nodes"]
    commit = commits[0]["commit"] if commits else {}
    requests = node["reviewRequests"]
    asked = [request["requestedReviewer"] or {} for request in requests["nodes"]]
    return {
        "head_committed_at": commit.get("committedDate"),
        "requested_reviewers": [{"login": who["login"]} for who in asked if who.get("login")],
        "requested_teams": [{"slug": who["slug"]} for who in asked if who.get("slug")],
        "reviewers_complete": ((requests.get("pageInfo") or {}).get("hasNextPage") is False
                               and all(who.get("login") or who.get("slug") for who in asked)),
        "mergeable": _MERGEABLE.get(node["mergeable"]),
        "merge_state": merge_state(node),
        "review_decision": node["reviewDecision"],
        "check_state": _check_state(commit),
    }


def _pull_row(node: dict) -> dict:
    """A GraphQL pull request in the shape the REST list returns it."""
    home = node["headRepository"]
    author, merger = node["author"], node["mergedBy"]
    row = {
        "number": node["number"], "title": node["title"], "html_url": node["url"],
        "draft": node["isDraft"], "created_at": node["createdAt"],
        "updated_at": node["updatedAt"], "closed_at": node["closedAt"],
        "merged_at": node["mergedAt"],
        "head": {"ref": node["headRefName"], "sha": node["headRefOid"],
                 "repo": {"full_name": home["nameWithOwner"]} if home else None},
        "base": {"ref": node["baseRefName"]},
        "merge_commit_sha": (node.get("mergeCommit") or {}).get("oid"),
        "user": {"login": author["login"]} if author else None,
        "merged_by": {"login": merger["login"]} if merger else None,
    }
    if "reviewRequests" in node:
        row.update(_review_fields(node))
    return row


#: Seconds one :meth:`RepositoryBatch.compare` pass may spend altogether, the local
#: mirror's reads and the API's alike: a comparison that would start a read past the
#: budget is reported unread, never hung on, whatever the host's throttling.
COMPARE_BUDGET = git_mirror.READ_BUDGET


class RepositoryBatch:
    """One ``owner/name`` repository's pulse reads, batched and run concurrently.

    Nothing here depends on the workspace asking, and every listing, file list and
    comparison is kept, so one instance serves every workspace that shares the
    repository and reads each thing once. Pull requests (with the review state of
    the open ones), changed paths and comparisons come from GraphQL; REST is used
    only for the activity log, a comparison's files, and the files GraphQL cannot
    give (more than a hundred, or a rename whose old path is needed). A host that
    refuses GraphQL lists pull requests over REST and reads branches, comparisons
    and files from ``mirror``, over REST what the mirror cannot give. Only the
    real ``gh`` is mirrored by default: an injected ``run`` reaches no real host.
    """

    def __init__(self, repository: str, *, run=None, operation: str | None = None,
                 control: bool = False, scope: str | None = None, mirror=None,
                 compare_budget: float | None = None):
        self.repository = repository_name(repository)
        self.owner, self.name = self.repository.split("/")
        self._run = run or _run
        self._operation = operation
        self._graph_operation = None if operation is None else "pulse-graphql"
        self._control = control
        self._scope = _cache_scope(scope)
        if mirror is None and run is None and git_mirror.enabled():
            mirror = git_mirror.GitMirror(self.repository)
        self._mirror = mirror
        #: REST pull request rows by number, from which the mirror names their files.
        self._rows: dict[int, dict] = {}
        self._memo: dict = {}
        self._lock = threading.Lock()
        #: A ``gh`` that refuses GraphQL is asked once for this batch, never per read.
        self._graphql_refused = False
        #: The latest window start asked for, which is never after now.
        self._since: datetime | None = None
        #: Seconds one :meth:`compare` pass may spend, mirror and API together.
        self._compare_budget = COMPARE_BUDGET if compare_budget is None else compare_budget

    def _refused(self) -> bool:
        """Whether this host's ``gh`` refuses GraphQL, asked of it at most once."""
        if self._run in _NO_GRAPHQL:
            return True
        if self._run in _GRAPHQL_SERVED:
            return False
        try:
            _graphql("query { rateLimit { cost remaining resetAt } }", {}, "rate limit",
                     run=self._run, operation=self._graph_operation, control=self._control,
                     scope=self._scope)
        except GraphQLRefused:
            return True
        except (OSError, RuntimeError, ValueError):
            pass
        return False

    def _local(self):
        """The fetched mirror where GraphQL is refused; ``None`` reads the API."""
        if self._mirror is not None and self._refused() and self._mirror.sync():
            return self._mirror
        return None

    def _each(self, keys, load) -> list:
        """One answer per key, each loaded once.

        ``load`` is handed the keys nobody has asked for yet, all together so it
        can batch them, and returns their answers in order. Its failure is kept
        like an answer.
        """
        claimed, futures = [], []
        with self._lock:
            for key in keys:
                future = self._memo.get(key)
                if future is None:
                    future = self._memo[key] = Future()
                    claimed.append((key, future))
                futures.append(future)
        if claimed:
            try:
                for (_, future), answer in zip(claimed, load([key for key, _ in claimed]),
                                               strict=True):
                    future.set_result(answer)
            except BaseException as exc:
                for _, future in claimed:
                    if not future.done():
                        future.set_exception(exc)
        return [future.result() for future in futures]

    def _once(self, key, load):
        """Run ``load`` once per ``key``, keeping its answer or its failure."""
        return self._each((key,), lambda _: (load(),))[0]

    def _query(self, query: str, variables: dict, label: str, *, partial: bool = False) -> dict:
        """This batch's one GraphQL read; a refusal is remembered, never retried."""
        if self._graphql_refused:
            raise GraphQLRefused(f"{self.repository}: gh api graphql is refused here")
        try:
            payload = _graphql(query, {"owner": self.owner, "name": self.name, **variables}, label,
                               run=self._run, operation=self._graph_operation,
                               control=self._control, scope=self._scope, partial=partial)
        except GraphQLRefused:
            self._graphql_refused = True
            raise
        data = payload.get("data") if isinstance(payload, dict) else None
        found = data.get("repository") if isinstance(data, dict) else None
        if not isinstance(found, dict) or (payload.get("errors") and not partial):
            raise ValueError(f"GitHub rejected the {label} query for {self.repository}")
        return found

    def _aliases(self, fields: list[str], label: str) -> dict:
        return self._query(
            "query($owner: String!, $name: String!) { rateLimit { cost remaining resetAt } "
            f"repository(owner: $owner, name: $name) {{ {' '.join(fields)} }} }}",
            {}, label, partial=True)

    def _get(self, endpoint: str, *, immutable: bool = False):
        return read(endpoint, run=self._run, operation=self._operation, control=self._control,
                    scope=self._scope, immutable=immutable)

    def _page(self, endpoint: str):
        """``(body, next endpoint)`` of one cursor-paged REST read."""
        def request():
            return _rest_reply(endpoint, self._run, self._scope, cache=False)

        if self._operation is None:
            reply = request()
            if reply.status != 200:
                raise ValueError(f"gh api GET {endpoint} failed (HTTP {reply.status})")
        else:
            seen = []

            def observed():
                seen[:] = [request()]
                return seen[0]

            outcome = _credential(self._scope).read(self._operation, observed,
                                                    control=self._control)
            if not outcome.known:
                raise GitHubUnavailable(
                    f"gh read {self._operation} incomplete: {outcome.reason}")
            reply = seen[0]
        link = re.search(r'<https://api\.github\.com(/[^>]*)>;\s*rel="next"',
                         reply.header("link") or "")
        # GitHub links the next page by repository id, which a broker cannot scope a token to.
        return reply.payload, link and re.sub(r"^/repositories/\d+/",
                                              f"/repos/{self.repository}/", link[1])

    def prefetch(self, since: datetime, page_cap: int, branch_page_cap: int, *,
                 activity: bool = False) -> None:
        """Start independent listings. The first consumer of each awaits its shared future."""
        pool = ThreadPoolExecutor(max_workers=4)
        pool.submit(self.open_pulls, page_cap)
        pool.submit(self.pulls, since, page_cap)
        pool.submit(self.branches, since, branch_page_cap)
        if activity:
            pool.submit(self.activity, since, branch_page_cap)
        pool.shutdown(wait=False)

    def _pull_pages(self, states, page_cap, done):
        """``(rows, status)``: ``exhausted``, ``windowed`` (``done``) or ``capped``."""
        rows, after = [], None
        query = _PULL_PAGE % (_REVIEW_FIELDS if states == ["OPEN"] else "")
        for _ in range(page_cap):
            try:
                found = self._query(query, {"after": after, "states": states}, "pull requests")
            except GraphQLRefused:
                return self._rest_pull_pages(states, page_cap, done)
            listing = found["pullRequests"]
            page = [_pull_row(node) for node in listing["nodes"]]
            rows.extend(page)
            if not listing["pageInfo"]["hasNextPage"]:
                return rows, "exhausted"
            if done(page):
                return rows, "windowed"
            after = listing["pageInfo"]["endCursor"]
        return rows, "capped"

    def _rest_pull_pages(self, states, page_cap, done):
        """:meth:`_pull_pages` over REST. Its rows name every requested reviewer and team,
        and carry the canonical ``merge_state`` of the flags GitHub gave them — which a
        *list* answers as ``null`` for every open pull request, so they read ``unknown``
        until :meth:`merge_states` asks each pull request itself. Only an open pull
        request that asks a person for review has its checks read."""
        state = "open" if states == ["OPEN"] else "all"
        rows, status = [], "capped"
        for page in range(1, page_cap + 1):
            found = self._get(f"/repos/{self.repository}/pulls?state={state}"
                              f"&sort=updated&direction=desc&per_page=100&page={page}")
            if not isinstance(found, list):
                raise ValueError(f"{self.repository}: invalid pulls response")
            rows.extend({**row, "merge_state": merge_state(row)} for row in found)
            self._rows.update((row.get("number"), row) for row in found)
            if len(found) < 100 or done(found):
                status = "exhausted" if len(found) < 100 else "windowed"
                break
        return rows, status

    def _with_checks(self, row: dict) -> dict:
        """``row`` with the ``check_state`` of its head's check runs and commit statuses
        together, if it asks anyone for review; unread unless both are read, except
        that a failing check run is a failure whatever the statuses say."""
        if not row.get("requested_reviewers"):
            return row
        try:
            commit = f"/repos/{self.repository}/commits/{row['head']['sha']}"
            checks = self._get(f"{commit}/check-runs?per_page=100")
            runs = checks["check_runs"]
            found = {"PENDING" if run["status"] != "completed"
                     else "SUCCESS" if (run["conclusion"] or "").upper() in _GREEN else "FAILURE"
                     for run in runs}
            if "FAILURE" not in found:
                statuses = self._get(f"{commit}/status?per_page=100")
                # With no statuses GitHub calls the combined state ``pending``; otherwise it
                # covers every context, those on unread pages too.
                if statuses["total_count"]:
                    found.add(_REPORTED[statuses["state"].upper()].upper())
            state = next((bad for bad in ("FAILURE", "PENDING") if bad in found), None)
            # Unread check-run pages could still hold a failure.
            if state is None and found and checks["total_count"] <= len(runs):
                state = "SUCCESS"
        except (AttributeError, KeyError, TypeError, OSError, RuntimeError, ValueError):
            return row  # unread
        return {**row, "check_state": state}

    def pulls(self, since: datetime, page_cap: int):
        """``(rows, status)`` of pull requests by newest activity, back to ``since``."""
        self._since = max(self._since or since, since)

        def before_window(page):
            return all(datetime.fromisoformat(row["updated_at"].replace("Z", "+00:00")) < since
                       for row in page)
        return self._once(("pulls", since, page_cap),
                          lambda: self._pull_pages(None, page_cap, before_window))

    def open_pulls(self, page_cap: int):
        """``(rows, complete)`` of every open pull request. A GraphQL row carries its
        review state (see :func:`_review_fields`)."""
        def load():
            rows, status = self._pull_pages(["OPEN"], page_cap, lambda page: False)
            return rows, status == "exhausted"
        return self._once(("open", page_cap), load)

    def review_states(self, page_cap: int, numbers) -> dict:
        """``{number: open row}``. Raises what :meth:`open_pulls` raised when the listing
        cannot be read, so unread review state is never mistaken for none.

        A REST row lacks its head's check state, which is read only for those of
        ``numbers`` active in the last week, and its ``head_committed_at``, which
        only the mirror gives.
        """
        rows = {row["number"]: row for row in self.open_pulls(page_cap)[0]}
        unchecked = [number for number in dict.fromkeys(numbers)
                     if (row := rows.get(number)) and "check_state" not in row
                     and row.get("requested_reviewers")]
        if unchecked:
            unchecked = self._active(rows, unchecked)
        if unchecked:
            def checked(number):
                return self._once(("checks", number),
                                  functools.partial(self._with_checks, rows[number]))
            with ThreadPoolExecutor(max_workers=MAX_CONCURRENCY) as pool:
                rows.update(zip(unchecked, pool.map(checked, unchecked)))
        self._date_heads(rows)
        return rows

    def _active(self, rows: dict, numbers: list) -> list:
        """``numbers`` without the pull requests provably inactive for a week.

        The window start and the newest activity listed are both no later than now,
        so a row a week older than either is that old whatever the time is.
        """
        def updated(row):
            at = row.get("updated_at")
            return datetime.fromisoformat(at.replace("Z", "+00:00")) if at else None

        latest = max(filter(None, (self._since, *map(updated, rows.values()))), default=None)
        if latest is None:
            return numbers
        return [number for number in numbers
                if (at := updated(rows[number])) is None or latest - at <= _INACTIVE]

    def _date_heads(self, rows: dict) -> None:
        """Add ``head_committed_at`` from the mirror to REST rows whose head it holds."""
        if all("head_committed_at" in row for row in rows.values()) or not (local := self._local()):
            return
        try:
            dates = local.pull_head_dates()
        except git_mirror.MirrorError:
            return
        for number, row in rows.items():
            if date := dates.get((row.get("head") or {}).get("sha")):
                rows[number] = {**row, "head_committed_at": date}

    def merge_states(self, numbers=None) -> dict:
        """``{number: {'merge_state': word, 'check_state': word | None}}`` for ``numbers``.

        A REST *list* answers ``mergeable: null`` and ``mergeable_state: null`` for
        every open pull request, so a queue read from a listing alone cannot see a
        conflict at all. This asks GitHub about each number directly: one batched,
        aliased query per ``_MERGE_BATCH`` numbers reads ``mergeable``,
        ``mergeStateStatus`` and the head's checks rollup together,
        so a pull request that asks nobody for review still has its checks read.
        ``numbers`` defaults to the open listing's first page, and a number may be
        any pull request a queue depends on, open or not; a number this pass does
        not answer is ``unknown``, so an unenriched row never reads clean.

        The pass is bounded: at most ``_MERGE_QUERIES`` queries, then at most
        ``_REST_MERGE_GETS`` REST reads of the numbers those queries did not
        answer — the fallback a host that refuses GraphQL needs, since the pull
        request itself carries the flags. An alias GitHub omits, refuses or
        answers ``UNKNOWN`` for stays ``unknown``, never ``mergeable``.
        """
        if numbers is None:
            numbers = [row.get("number") for row in self.open_pulls(1)[0]]
        numbers = list(dict.fromkeys(_number(number) for number in numbers))

        def load(keys):
            found = self._read_merge_states([number for _, number in keys])
            return [found[number] for _, number in keys]
        return dict(zip(numbers, self._each([("merge-state", number) for number in numbers],
                                            load)))

    def _read_merge_states(self, numbers: list) -> dict:
        """One answer per number: the batched aliases first, then REST for the rest."""
        answers: dict = {}
        asked = numbers[: _MERGE_BATCH * _MERGE_QUERIES]
        for start in range(0, len(asked), _MERGE_BATCH):
            chunk = asked[start:start + _MERGE_BATCH]
            try:
                found = self._aliases(
                    [f"p{number}: pullRequest(number: {number}) {{ {_MERGE_FIELDS} }}"
                     for number in chunk], "pull request merge states")
            except GraphQLRefused:
                break
            except (OSError, RuntimeError, ValueError):
                continue  # this chunk is read over REST below, inside the same cap
            for number in chunk:
                node = found.get(f"p{number}")
                if isinstance(node, Mapping):
                    answers[number] = _merge_row(node)
        unread = [number for number in numbers if number not in answers][:_REST_MERGE_GETS]
        if unread:
            with ThreadPoolExecutor(max_workers=MAX_CONCURRENCY) as pool:
                answers.update(zip(unread, pool.map(self._rest_merge_state, unread)))
        return {number: answers.get(number) or _unread_merge_state() for number in numbers}

    def _rest_merge_state(self, number: int) -> dict:
        """One pull request over REST: the one read that carries ``mergeable``."""
        try:
            row = self._get(f"/repos/{self.repository}/pulls/{number}")
        except (OSError, RuntimeError, ValueError):
            return _unread_merge_state()
        return _merge_row(row) if isinstance(row, Mapping) else _unread_merge_state()

    def branches(self, since: datetime, page_cap: int):
        """``(rows, complete)`` of the branches pushed since ``since``, at their latest head.
        A mirrored branch is one whose head was committed since, and its row dates it."""
        def load():
            if local := self._local():
                try:
                    return ([{"name": branch, "commit": {"sha": sha, "date": at}}
                             for branch, sha, at in local.branches(since)], True)
                except (git_mirror.MirrorError, ValueError):
                    pass  # the activity log answers instead
            heads: dict[str, str | None] = {}
            endpoint = f"/repos/{self.repository}/activity?per_page=100"
            complete = False
            for _ in range(page_cap):
                events, endpoint = self._activity_page(endpoint)
                for event in events:
                    if datetime.fromisoformat(event["timestamp"].replace("Z", "+00:00")) < since:
                        complete = True
                        break
                    prefix, _, branch = event["ref"].partition("refs/heads/")
                    if not prefix and branch:
                        deleted = event["activity_type"] == "branch_deletion"
                        heads.setdefault(branch, None if deleted else event["after"])
                if complete or endpoint is None:
                    complete = True
                    break
            return ([{"name": branch, "commit": {"sha": sha}}
                     for branch, sha in heads.items() if sha], complete)
        return self._once(("branches", since, page_cap), load)

    def _activity_page(self, endpoint: str):
        """``(events, next endpoint)`` of one activity page, newest first, read once."""
        def load():
            events, following = self._page(endpoint)
            if not isinstance(events, list):
                raise ValueError(f"{self.repository}: invalid activity response")
            return events, following
        return self._once(("activity-page", endpoint), load)

    def activity(self, since: datetime, page_cap: int) -> ActivitySnapshot:
        """The branch updates since ``since``, oldest first, from the activity log.

        It is incomplete, never an error, when a page cannot be read or ``page_cap``
        pages do not reach back to ``since``; what was read is still returned.
        """
        def load():
            records, complete = [], False
            endpoint = f"/repos/{self.repository}/activity?per_page=100"
            try:
                for _ in range(page_cap):
                    events, endpoint = self._activity_page(endpoint)
                    for event in events:
                        at = datetime.fromisoformat(event["timestamp"].replace("Z", "+00:00"))
                        if at < since:
                            complete = True
                            break
                        prefix, _, branch = event["ref"].partition("refs/heads/")
                        if not prefix and branch:
                            records.append(ActivityRecord(
                                str(event["id"]), self.repository, branch, event["before"],
                                event["after"], event["activity_type"], at))
                    if complete or endpoint is None:
                        complete = True
                        break
            except (AttributeError, KeyError, TypeError, OSError, RuntimeError, ValueError):
                complete = False
            records.reverse()
            return ActivitySnapshot(tuple(records), complete)
        return self._once(("activity", since, page_cap), load)

    def _file_pages(self, number: int, page_cap: int, *, immutable: bool = False):
        """``(rows, complete)`` from REST, which names a renamed file's old path."""
        rows = []
        for page in range(1, page_cap + 2):
            found = self._get(f"/repos/{self.repository}/pulls/{number}/files"
                              f"?per_page=100&page={page}", immutable=immutable)
            if not isinstance(found, list):
                raise ValueError(f"{self.repository}: invalid pulls/{number}/files response")
            if page > page_cap:
                return rows, not found
            rows.extend(found)
            if len(found) < 100:
                break
        return rows, True

    def files(self, numbers, page_cap: int, *, immutable=()) -> dict:
        """``{number: (rows, complete) | Exception}`` of each pull request's changed files.

        ``immutable`` names the merged pull requests, whose file list GitHub will
        never change again: their cached pages answer without a round trip (see
        :func:`read`).
        """
        numbers = list(dict.fromkeys(_number(number) for number in numbers))
        settled = frozenset(immutable)

        def load(keys):
            found = self._read_files([number for _, number, _ in keys], page_cap, settled)
            return [found[number] for _, number, _ in keys]
        keys = [("files", number, page_cap) for number in numbers]
        return dict(zip(numbers, self._each(keys, load)))

    def _read_files(self, numbers: list, page_cap: int, immutable=frozenset()) -> dict:
        def batch(chunk):
            try:
                found = self._aliases(
                    [f"p{number}: pullRequest(number: {number}) {{ files(first: 100) "
                     "{ pageInfo { hasNextPage } nodes { path changeType } } }"
                     for number in chunk], "pull request files")
            except GraphQLRefused:
                return {}, chunk
            except (OSError, RuntimeError, ValueError) as exc:
                return {number: exc for number in chunk}, []
            known, rest = {}, []
            for number in chunk:
                files = (found.get(f"p{number}") or {}).get("files")
                if (not files or files["pageInfo"]["hasNextPage"]
                        or any(node["changeType"] == "RENAMED" for node in files["nodes"])):
                    rest.append(number)
                else:
                    known[number] = ([{"filename": node["path"]} for node in files["nodes"]], True)
            return known, rest

        def pages(number):
            try:
                return self._file_pages(number, page_cap, immutable=number in immutable)
            except (OSError, RuntimeError, ValueError) as exc:
                return exc

        result, paged = {}, []
        with ThreadPoolExecutor(max_workers=MAX_CONCURRENCY) as pool:
            if numbers and (local := self._local()):
                deadline = git_mirror.read_deadline()

                def mirrored(number):
                    try:
                        return local.pull_files(self._rows[number], deadline), True
                    except (KeyError, TypeError, git_mirror.MirrorError):
                        return None
                result = {number: found for number, found
                          in zip(numbers, pool.map(mirrored, numbers)) if found}
                numbers = [number for number in numbers if number not in result]
            for known, rest in pool.map(batch, (numbers[i:i + _BATCH]
                                                for i in range(0, len(numbers), _BATCH))):
                result.update(known)
                paged.extend(rest)
            result.update(zip(paged, pool.map(pages, paged)))
        return result

    def compare(self, comparisons) -> list:
        """``[{'ahead_by', 'files', 'truncated'} | Exception]`` for each
        ``(base, head sha, wants files)``.

        Files are listed only for a head that is ahead and wants them; ``truncated``
        says the list is not every changed file. One deadline, started here, bounds
        the whole pass — the mirror's reads and the API's together — so no comparison
        can outlive the batch's budget.
        """
        comparisons = list(comparisons)
        answers = [None] * len(comparisons)
        deadline = time.monotonic() + self._compare_budget
        if comparisons and (local := self._local()):
            def mirrored(comparison):
                try:
                    return local.compare(*comparison, deadline=deadline)
                except (git_mirror.MirrorError, ValueError):
                    return None
            with ThreadPoolExecutor(max_workers=MAX_CONCURRENCY) as pool:
                answers = list(pool.map(mirrored, comparisons))
        unread = [index for index, answer in enumerate(answers) if answer is None]
        if unread:
            if time.monotonic() >= deadline:
                # The mirror spent the pass; asking the API would only outlive it.
                for index in unread:
                    answers[index] = self._budget_error()
            else:
                for index, answer in zip(unread, self._api_compare(
                        [comparisons[i] for i in unread], deadline=deadline)):
                    answers[index] = answer
        return answers

    def _budget_error(self) -> TimeoutError:
        """The one report of a spent comparison budget, in fixed text."""
        return TimeoutError(f"branch comparison budget exceeded ({self._compare_budget:g}s)")

    def _api_compare(self, comparisons: list, *, deadline: float | None = None) -> list:
        """:meth:`compare` over the API: counts over GraphQL, files over REST.

        ``deadline``, a :func:`time.monotonic` instant, bounds the pass: no read is
        started at or after it, and every comparison left unread is reported with
        this batch's budget error rather than hung on. An answer already read is
        served whatever the deadline, so the REST comparison fetched for its count
        is reused for its files.
        """
        def spent() -> bool:
            return deadline is not None and time.monotonic() >= deadline

        def settled(base: str, head: str) -> bool:
            """Whether this batch already holds the REST comparison it would read."""
            with self._lock:
                return ("rest-compare", base, head) in self._memo

        def batch(chunk):
            if spent():
                return [self._budget_error()] * len(chunk)
            try:
                found = self._aliases(
                    [f"c{index}: ref(qualifiedName: {json.dumps('refs/heads/' + base)}) "
                     f"{{ compare(headRef: {json.dumps(head)}) {{ aheadBy }} }}"
                     for index, (_, base, head) in enumerate(chunk)], "branch comparison")
            except GraphQLRefused:
                return [None] * len(chunk)  # each is asked over REST instead
            except (OSError, RuntimeError, ValueError) as exc:
                return [exc] * len(chunk)
            answers = []
            for index, (_, base, head) in enumerate(chunk):
                comparison = (found.get(f"c{index}") or {}).get("compare")
                answers.append(
                    {"ahead_by": comparison["aheadBy"], "files": [], "truncated": False}
                    if comparison else ValueError(f"cannot compare {base}...{head}"))
            return answers

        def rest_ahead(key):
            if spent():
                return self._budget_error()
            try:
                return {"ahead_by": self._rest_compare(*key[1:])["ahead_by"], "files": [],
                        "truncated": False}
            except (KeyError, TypeError, OSError, RuntimeError, ValueError) as exc:
                return exc

        def compare_files(key):
            if spent() and not settled(*key[1:]):
                return self._budget_error()
            try:
                return self._rest_compare(*key[1:])["files"]
            except (KeyError, TypeError, OSError, RuntimeError, ValueError) as exc:
                return exc

        with ThreadPoolExecutor(max_workers=MAX_CONCURRENCY) as pool:
            def ahead(keys):
                if self._graphql_refused:
                    answers = [None] * len(keys)  # asking again only spawns a refusal
                else:
                    answers = [answer for chunk in pool.map(
                        batch, (keys[i:i + _BATCH] for i in range(0, len(keys), _BATCH)))
                        for answer in chunk]
                refused = [index for index, answer in enumerate(answers) if answer is None]
                for index, answer in zip(refused, pool.map(rest_ahead,
                                                           (keys[index] for index in refused))):
                    answers[index] = answer
                return answers

            answers = self._each([("compare", base, head) for base, head, _ in comparisons], ahead)
            wanted = {index: ("compare-files", base, head)
                      for index, ((base, head, wants), answer) in enumerate(zip(comparisons, answers))
                      if wants and not isinstance(answer, Exception) and answer["ahead_by"]}
            listed = self._each(wanted.values(), lambda keys: list(pool.map(compare_files, keys)))
        for index, files in zip(wanted, listed):
            answers[index] = (files if isinstance(files, Exception)
                              else {"ahead_by": answers[index]["ahead_by"], "files": files,
                                    "truncated": len(files) >= _REST_COMPARE_FILES})
        return answers


    def _rest_compare(self, base: str, head: str) -> dict:
        """The REST comparison of ``base`` with ``head``, read once."""
        def load():
            quoted = "...".join(urllib.parse.quote(part, safe="") for part in (base, head))
            return self._get(f"/repos/{self.repository}/compare/{quoted}?per_page=1")
        return self._once(("rest-compare", base, head), load)


def _batched(repository: str, reader) -> RepositoryBatch:
    """The batched source equivalent to ``reader``, a :func:`read` or a partial of it."""
    bound = reader.keywords if isinstance(reader, functools.partial) else {}
    return RepositoryBatch(repository, **bound)


#: ``otto/surfaces.py`` (which may not import this adapter) asks the reader it was
#: handed for a batched source; any other reader is called path by path.
read.batched = _batched


def _delay(rollup: dict, interval: float, clock) -> float:
    """The gap before the next poll: the interval, or the reported limit reset."""
    limit = rollup.get("rate_limit") or {}
    reset = limit.get("reset_at")
    if limit.get("remaining") == 0 and isinstance(reset, str):
        try:
            moment = datetime.fromisoformat(reset.replace("Z", "+00:00")).timestamp()
        except ValueError:
            return interval
        return max(interval, moment - clock())
    return interval


def watch(repository: str, number: int, *, interval: float = 60.0, timeout: float = 1800.0,
          sleep=time.sleep, clock=time.time, run=None, operation: str | None = None,
          control: bool = False, scope: str | None = None) -> dict:
    """Poll a pull request's checks until they finish or the timeout elapses.

    The first rollup is immediate. While it is pending, polls are at least
    `interval` apart (60 s, as astrid-dev's own merge-when-green uses), never a
    tight loop, and a poll that reports the rate limit exhausted waits for the
    reported reset instead. The result is the last rollup seen; a still-pending
    one means the timeout elapsed first. When ``operation`` is given each poll
    is admitted against that operation's budget (``pr-checks`` names this
    caller) on ``scope``'s credential, so a watched rollup spends the shared
    GraphQL budget rather than the whole poll loop bypassing it.
    """
    interval = _positive(interval, "poll interval")
    deadline = clock() + _positive(timeout, "timeout")
    run = run or (lambda repo, num: checks(repo, num, operation=operation,
                                           control=control, scope=scope))
    while True:
        rollup = run(repository, number)
        if rollup["state"] != "pending":
            return rollup
        remaining = deadline - clock()
        if remaining <= 0:
            return rollup
        sleep(min(_delay(rollup, interval, clock), remaining))


def format_rollup(rollup: dict) -> str:
    """One line a reader can act on, with the failing check names."""
    line = (f"{rollup['repository']}#{rollup['number']} "
            f"{(rollup.get('sha') or '-')[:8]} {rollup['state']}  {rollup['total']} checks")
    if rollup["failing"]:
        line += "  failing [" + ", ".join(rollup["failing"]) + "]"
    return line
