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

No more than `MAX_CONCURRENCY` `gh` processes run at once, however many threads
are reading.

Entries live under `${XDG_CACHE_HOME:-~/.cache}/otto/gh-etag`, one file per
`(credential, endpoint)`, written atomically so concurrent processes on one
machine share them safely — two tokens on one host never share an ETag or a
cached body. `OTTO_GH_CACHE=0` turns the cache off; `OTTO_GH_CACHE_STATS=1`
prints a one-line `304`/`200` count to stderr when the process exits.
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
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from . import git_mirror, github_budget as budget
from .effects import _repository_name

STATS = {"304": 0, "200": 0}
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
    print(f"gh: 304={STATS['304']} 200={STATS['200']}", file=sys.stderr)


if os.environ.get("OTTO_GH_CACHE_STATS") == "1":
    atexit.register(_report)


def _run(command, text=""):
    """The single `gh` subprocess seam; tests replace it or preload a fake `gh`."""
    try:
        with _IN_FLIGHT:
            return subprocess.run(command, input=text, capture_output=True, encoding="utf-8",
                                  timeout=_TIMEOUT, check=False)
    except (OSError, UnicodeError, subprocess.TimeoutExpired) as exc:
        raise ValueError(f"gh {' '.join(command[1:])} could not complete") from exc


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
    from .packs.boards.boards import BoardReadError, board_credential_scope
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
    already caches under (``otto/boards.py::board_credential_scope``), so two
    credentials on one host keep two budgets and neither spends the other's
    quota.
    """
    if scope is None:
        from .packs.boards.boards import board_credential_scope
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

    ``partial`` accepts an answer that carries the repository beside errors, for a
    batched query whose caller reports each missing alias itself. A ``gh`` that
    will not send the query raises :class:`GraphQLRefused` before any retry.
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
            elif verdict:
                raise refused()
            else:
                return send()
        with gate:
            with _GRAPHQL_LOCK:
                verdict = _GRAPHQL_PROBED.get(label)
                if verdict is not None:
                    if verdict:
                        raise refused()
                    return send()
            try:
                result = send()
            except GraphQLRefused:
                with _GRAPHQL_LOCK:
                    _GRAPHQL_PROBED[label] = True
                raise
            with _GRAPHQL_LOCK:
                _GRAPHQL_PROBED[label] = False
            return result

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
        return payload if isinstance(data, dict) and data.get("repository") else None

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
    owner, name = _repository_name(repository).split("/")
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
    owner, name = _repository_name(repository).split("/")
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


_PULL_PAGE = """query($owner: String!, $name: String!, $after: String, $states: [PullRequestState!]) {
  rateLimit { cost remaining resetAt }
  repository(owner: $owner, name: $name) {
    pullRequests(first: 100, after: $after, states: $states,
                 orderBy: {field: UPDATED_AT, direction: DESC}) {
      pageInfo { hasNextPage endCursor }
      nodes {
        number title url isDraft createdAt updatedAt closedAt mergedAt
        headRefName headRefOid baseRefName headRepository { nameWithOwner }
        author { login } mergedBy { login }%s
      }
    }
  }
}"""
#: What a reader needs to judge an open pull request. Only the open listing asks:
#: on pages of mostly merged pull requests these fields triple the query time.
_REVIEW_FIELDS = """
        mergeable reviewDecision
        reviewRequests(first: 20) { nodes { requestedReviewer {
          ... on User { login } ... on Bot { login } ... on Mannequin { login } } } }
        commits(last: 1) { nodes { commit { statusCheckRollup { state } } } }"""
_MERGEABLE = {"MERGEABLE": True, "CONFLICTING": False}
#: Aliases per batched query: few requests, each well inside GitHub's time limit
#: even for large file lists.
_BATCH = 25


def _review_fields(node: dict) -> dict:
    """``requested_reviewers`` and ``mergeable`` as REST names them, with the review
    decision and the head commit's ``SUCCESS``/``FAILURE``/``PENDING``/``None`` rollup.

    A requested team carries no login and is left out, as REST leaves it out of
    ``requested_reviewers``. ``mergeable`` is ``None`` while GitHub computes it.
    """
    commits = node["commits"]["nodes"]
    rollup = commits[0]["commit"]["statusCheckRollup"] if commits else None
    state = rollup and _REPORTED.get(rollup["state"])
    return {
        "requested_reviewers": [
            {"login": reviewer["login"]} for request in node["reviewRequests"]["nodes"]
            if (reviewer := request["requestedReviewer"]) and reviewer.get("login")],
        "mergeable": _MERGEABLE.get(node["mergeable"]),
        "review_decision": node["reviewDecision"],
        "check_state": state.upper() if state else None,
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
        "user": {"login": author["login"]} if author else None,
        "merged_by": {"login": merger["login"]} if merger else None,
    }
    if "reviewRequests" in node:
        row.update(_review_fields(node))
    return row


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
                 control: bool = False, scope: str | None = None, mirror=None):
        self.repository = _repository_name(repository)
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

    def prefetch(self, since: datetime, page_cap: int, branch_page_cap: int) -> None:
        """Start the three independent listings together; each caller reports its own failure.

        Returns without the open listing, much the slowest: little needs it early.
        """
        pool = ThreadPoolExecutor(max_workers=3)
        pool.submit(self.open_pulls, page_cap)
        for future in (pool.submit(self.pulls, since, page_cap),
                       pool.submit(self.branches, since, branch_page_cap)):
            future.exception()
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
        """:meth:`_pull_pages` over REST. Its rows name the requested reviewers but no
        conflict, so only an open pull request that asks for review has its checks read."""
        state = "open" if states == ["OPEN"] else "all"
        rows, status = [], "capped"
        for page in range(1, page_cap + 1):
            found = self._get(f"/repos/{self.repository}/pulls?state={state}"
                              f"&sort=updated&direction=desc&per_page=100&page={page}")
            if not isinstance(found, list):
                raise ValueError(f"{self.repository}: invalid pulls response")
            rows.extend(found)
            self._rows.update((row.get("number"), row) for row in found)
            if len(found) < 100 or done(found):
                status = "exhausted" if len(found) < 100 else "windowed"
                break
        return rows, status

    def _with_checks(self, row: dict) -> dict:
        """``row`` with the ``check_state`` of its head's check runs and commit statuses
        together, if it asks anyone for review; unread unless both are read."""
        if not row.get("requested_reviewers"):
            return row
        try:
            commit = f"/repos/{self.repository}/commits/{row['head']['sha']}"
            checks = self._get(f"{commit}/check-runs?per_page=100")
            runs = checks["check_runs"]
            found = {"PENDING" if run["status"] != "completed"
                     else "SUCCESS" if (run["conclusion"] or "").upper() in _GREEN else "FAILURE"
                     for run in runs}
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
        """``{number: open row}``; empty, leaving review state unread, when the listing fails.

        A REST row lacks its head's check state, which is read only for ``numbers``.
        """
        try:
            rows = {row["number"]: row for row in self.open_pulls(page_cap)[0]}
        except (KeyError, TypeError, OSError, RuntimeError, ValueError):
            return {}
        unchecked = [number for number in dict.fromkeys(numbers)
                     if (row := rows.get(number)) and "check_state" not in row
                     and row.get("requested_reviewers")]
        if unchecked:
            def checked(number):
                return self._once(("checks", number),
                                  functools.partial(self._with_checks, rows[number]))
            with ThreadPoolExecutor(max_workers=MAX_CONCURRENCY) as pool:
                rows.update(zip(unchecked, pool.map(checked, unchecked)))
        return rows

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
                events, endpoint = self._page(endpoint)
                if not isinstance(events, list):
                    raise ValueError(f"{self.repository}: invalid activity response")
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
        says the list is not every changed file.
        """
        comparisons = list(comparisons)
        answers = [None] * len(comparisons)
        if comparisons and (local := self._local()):
            deadline = git_mirror.read_deadline()

            def mirrored(comparison):
                try:
                    return local.compare(*comparison, deadline=deadline)
                except (git_mirror.MirrorError, ValueError):
                    return None
            with ThreadPoolExecutor(max_workers=MAX_CONCURRENCY) as pool:
                answers = list(pool.map(mirrored, comparisons))
        unread = [index for index, answer in enumerate(answers) if answer is None]
        for index, answer in zip(unread, self._api_compare([comparisons[i] for i in unread])):
            answers[index] = answer
        return answers

    def _api_compare(self, comparisons: list) -> list:
        """:meth:`compare` over the API: counts over GraphQL, files over REST."""
        def batch(chunk):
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
            try:
                return {"ahead_by": self._rest_compare(*key[1:])["ahead_by"], "files": [],
                        "truncated": False}
            except (KeyError, TypeError, OSError, RuntimeError, ValueError) as exc:
                return exc

        def compare_files(key):
            try:
                return self._rest_compare(*key[1:])["files"]
            except (KeyError, TypeError, OSError, RuntimeError, ValueError) as exc:
                return exc

        with ThreadPoolExecutor(max_workers=MAX_CONCURRENCY) as pool:
            def ahead(keys):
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
