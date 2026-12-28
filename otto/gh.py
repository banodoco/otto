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

Entries live under `${XDG_CACHE_HOME:-~/.cache}/otto/gh-etag`, one file per
`(credential, endpoint)`, written atomically so concurrent processes on one
machine share them safely — two tokens on one host never share an ETag or a
cached body. `OTTO_GH_CACHE=0` turns the cache off; `OTTO_GH_CACHE_STATS=1`
prints a one-line `304`/`200` count to stderr when the process exits.
"""
from __future__ import annotations

import atexit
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
from datetime import datetime
from pathlib import Path

from . import github_budget as budget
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
_CACHE_SCOPES: dict[str, str] = {}
# The scope probe (a `gh` CLI round trip) runs once, not once per reader.
_CACHE_LOCK = threading.Lock()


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
        return subprocess.run(command, input=text, capture_output=True, encoding="utf-8",
                              timeout=_TIMEOUT, check=False)
    except (OSError, UnicodeError, subprocess.TimeoutExpired) as exc:
        raise ValueError(f"gh {' '.join(command[1:])} could not complete") from exc


def _check_endpoint(endpoint: str) -> None:
    if (not isinstance(endpoint, str) or not endpoint.startswith("/")
            or any(character.isspace() or not character.isprintable() for character in endpoint)):
        raise ValueError("endpoint must be a printable slash-prefixed REST path")


def _rest_reply(endpoint: str, run, scope: str):
    """One `gh api` REST GET as a budget :class:`github_budget.Reply`.

    A 200 payload is the parsed body and a 304 payload the cached body, so the
    free revalidation still serves the last good body and the cache and the
    ``304``/``200`` counters are updated exactly as on the plain path. The
    response's rate-limit headers are carried through, so the budget observes
    the shared quota. Any other status is returned unreconciled — the budget,
    not this function, classifies and bounds it — and a missing status line
    (``gh`` itself failed, e.g. exit 4 on a broker host) reports as a transient
    502 so a bounded retry still applies.
    """
    cached = _load(scope, endpoint) if enabled() else None
    command = ["gh", "api", "--hostname", "github.com", "--include"]
    if cached is not None:
        command += ["-H", f"If-None-Match: {cached['etag']}"]
    command.append(endpoint)
    result = run(command)
    status, etag, body, headers = _parse_headers(result.stdout or "")
    if status == 304 and cached is not None:
        STATS["304"] += 1
        try:
            os.utime(_entry_path(scope, endpoint))
        except OSError:
            pass
        return budget.Reply(304, headers, cached["body"])
    if status == 200:
        try:
            parsed = json.loads(body)
        except ValueError as exc:
            raise ValueError(f"gh api GET {endpoint} returned invalid JSON") from exc
        STATS["200"] += 1
        if etag and enabled():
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
         control: bool = False, scope: str | None = None):
    """GET a GitHub REST endpoint as parsed JSON; free when it has not changed.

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
            operation, lambda: _rest_reply(endpoint, run, scope), control=control)
        if not outcome.known:
            raise GitHubUnavailable(f"gh read {operation} incomplete: {outcome.reason}")
        return outcome.payload
    cached = None
    if enabled():
        scope = _cache_scope(scope)
        cached = _load(scope, endpoint)
    command = ["gh", "api", "--hostname", "github.com", "--include"]
    if cached is not None:
        command += ["-H", f"If-None-Match: {cached['etag']}"]
    command.append(endpoint)
    result = run(command)
    status, etag, body = _parse(result.stdout or "")
    if status == 304 and cached is not None:
        # gh exits 1 on a 304; the status line, not the exit code, says what happened.
        STATS["304"] += 1
        try:
            os.utime(_entry_path(scope, endpoint))
        except OSError:
            pass
        return cached["body"]
    if status != 200 or result.returncode:
        raise ValueError(f"gh api GET {endpoint} failed (exit {result.returncode or 1})")
    try:
        parsed = json.loads(body)
    except ValueError as exc:
        raise ValueError(f"gh api GET {endpoint} returned invalid JSON") from exc
    STATS["200"] += 1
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
             control: bool, scope: str | None):
    """POST one GraphQL query, budgeted when ``operation`` names a dashboard read."""
    body = json.dumps({"query": query, "variables": variables})

    def send():
        return (run or _run)(
            ["gh", "api", "--hostname", "github.com", "--input", "-", "graphql"], body)

    def parse(result):
        try:
            return json.loads(result.stdout or "")
        except ValueError as exc:
            raise ValueError("gh api graphql returned invalid JSON") from exc

    if operation is None:
        result = send()
        if result.returncode:
            raise ValueError(f"gh api graphql failed (exit {result.returncode})")
        return parse(result)

    def request():
        result = send()
        if result.returncode:
            return budget.Reply(502, {}, None)
        payload = parse(result)
        return budget.Reply(200, _graphql_limits(payload), payload)

    outcome = _credential(scope).read(operation, request, control=control)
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
    :class:`GitHubUnavailable` rather than returning a partial answer.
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
        payload = _graphql(
            "query($owner: String!, $name: String!) { rateLimit { cost remaining resetAt } "
            f"repository(owner: $owner, name: $name) {{ {objects} }} }}",
            {"owner": owner, "name": name}, "commit dates",
            run=run, operation=operation, control=control, scope=scope)
        data = payload.get("data") if isinstance(payload, dict) else None
        found = data.get("repository") if isinstance(data, dict) else None
        if not isinstance(found, dict) or payload.get("errors"):
            raise ValueError(f"GitHub rejected the commit date query for {repository}")
        for index, sha in enumerate(batch):
            node = found.get(f"c{index}")
            if isinstance(node, dict) and isinstance(node.get("committedDate"), str):
                dates[sha] = node["committedDate"]
    return dates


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
