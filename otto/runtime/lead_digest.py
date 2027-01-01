"""``otto.runtime.lead_digest`` — the Lead's one check-in, at three zoom levels.

``build_lead_digest`` rolls a window of *observations* into one digest: every
ask and handoff on the monitored boards, the work that started and landed, the
pulls opened/merged/closed, the cards those merges name, the commits, and the
local supervisor's health — each with its counts.

One tool, three zoom levels: the Lead sees the whole organisation; a lane
orchestrator sees its lane; a project manager sees one project. ``lane`` /
``project`` are **pure filters over the assembled digest**, so every zoom
renders identically and is echoed under ``scope``.

Core reads nothing: the caller supplies the boards, the comments, the pull
requests and the supervisor record, exactly as it observed them. The module
names no repository, workspace, board, owner handle or operator path, and
nothing here writes. Standard library only (Python 3.11+).
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path, PurePosixPath
from typing import Any

from ..core.git_result import git_result
from ..core.observations import CONFLICTING, MERGEABLE, UNKNOWN, merge_state
from ..policies import BranchPolicySet, claimants
from ..repos import RepositoryRegistry, UnlistedRepository
from ..core.board_receipts import receipt_policy_for_read
from ..task_events import (REF_PREFIX, TaskEventError, live_task_states,
                           overlay_task_rows)


__all__ = [
    "SCHEMA_VERSION",
    "DEFAULT_HOURS",
    "DEFAULT_COMMENT_LIMIT",
    "DEFAULT_PR_LIMIT",
    "DEFAULT_WIP_LIMIT",
    "STALE_OPEN_PR_HOURS",
    "ASK_TYPES",
    "INFORMATIONAL_TYPES",
    "LEAD_TOKENS",
    "PROSE_TYPE",
    "OWNER_PROSE_TYPE",
    "UNASSIGNED",
    "SUMMARY_KEYS",
    "DigestInputs",
    "classify_open_pr_queue",
    "hold_label",
    "superseded_by",
    "comment_entry",
    "split_comments",
    "task_buckets",
    "merged_card_ids",
    "fetch_pull_requests",
    "read_dispatcher_health",
    "registry_board_refs",
    "registry_repository_refs",
    "require_registered_repository",
    "UnlistedRepository",
    "lane_board_ref",
    "scope_lane_board_refs",
    "scope_lane_posts",
    "scope_task_buckets",
    "scope_pull_requests",
    "scope_dispatcher",
    "scope_owner_waits",
    "scope_lane_projects",
    "build_lead_digest",
    "format_lead_digest_markdown",
    "silent_repos",
    "card_delta",
    "repo_window",
]

SCHEMA_VERSION = 1

#: The scheduled Lead check-in cadence, and the read caps.
DEFAULT_HOURS = 3.0
DEFAULT_COMMENT_LIMIT = 100
DEFAULT_PR_LIMIT = 30

#: The standing open-PR queue: the open-PR cap, and how long a pull request may
#: sit untouched before it becomes an accountable decision rather than momentum.
DEFAULT_WIP_LIMIT = 8
STALE_OPEN_PR_HOURS = 48.0

#: A post of one of these types is an ask wherever it is addressed.
ASK_TYPES: tuple[str, ...] = ("REQUEST", "ASK", "BLOCKED", "HOLD", "ESCALATION",
                              "OWNER DECISION")
#: Informational types: addressed *to* the Lead but reporting, not asking.
INFORMATIONAL_TYPES: tuple[str, ...] = ("STATUS", "PROGRESS", "READY-PROOF",
                                        "READY-REVIEW", "MERGED", "DONE", "INFO",
                                        "INTERVENTION")
#: Words in a ``to:`` value that make a post the Lead's or the owner's business.
LEAD_TOKENS: tuple[str, ...] = ("lead", "owner")
#: Types synthesised for comments with no RFC-822 header block.
PROSE_TYPE = "PROSE"
OWNER_PROSE_TYPE = "PROSE-OWNER"
#: Bucket name for a task row whose path no record claims.
UNASSIGNED = "unassigned"

#: The exact ``summary`` key set — the digest's stable contract.
SUMMARY_KEYS: tuple[str, ...] = (
    "window_hours", "workspaces", "boards", "comments_in_window", "asks", "other",
    "tasks_created", "tasks_started_or_updated", "tasks_completed", "cards_merged",
    "commits", "waiting_on_owner", "urgent_signals", "prs_opened", "prs_merged",
    "prs_closed", "prs_scanned", "prs_skipped", "dispatcher_lanes",
    "dispatcher_available", "dispatcher_cost_usd", "dispatcher_cost_known",
    "dispatcher_failing",
    "silent_repos", "unread_repos",
)

_MD_LINK_RE = re.compile(r"\[([^\]]*)\]\([^)]*\)")
_MD_EMPHASIS_RE = re.compile(r"\*\*|__|`")
_WORD_RE = re.compile(r"[a-z0-9]+")
_TYPE_SEP_RE = re.compile(r"[\s_-]+")
_REPO_SLUG_RE = re.compile(r"^([^#]+)#(\d+)$")
_MD_LEADER_RE = re.compile(r"^(?:[>\s]+|#{1,6}\s+)")
_REPLY_ID_RE = re.compile(r"(?:issuecomment-|#)(\d{6,})")
#: ``GH-2``, ``R1.7``, ``AW-3``, ``DS-12.3`` — a short upper-case prefix plus
#: *either* a hyphenated number *or* a dotted sub-id. Requiring one of those two
#: shapes keeps a bare service name (``EC2``, ``S3``) out of the card list.
_CARD_ID_RE = re.compile(r"\b([A-Z]{1,4}(?:-\d{1,3}(?:\.\d{1,3})*|\d{1,3}\.\d{1,3}))\b")
_ASK_KEYS = frozenset(_TYPE_SEP_RE.sub(" ", name) for name in ASK_TYPES)
_INFORMATIONAL_KEYS = frozenset(_TYPE_SEP_RE.sub(" ", name) for name in INFORMATIONAL_TYPES)


# --------------------------------------------------------------------------- #
# Small helpers
# --------------------------------------------------------------------------- #
def _now(now: datetime | None = None) -> datetime:
    """An aware UTC ``now``; naive inputs are assumed UTC."""
    if now is None:
        return datetime.now(timezone.utc)
    if now.tzinfo is None:
        return now.replace(tzinfo=timezone.utc)
    return now.astimezone(timezone.utc)


def _parse_dt(value: Any) -> datetime | None:
    """Parse a GitHub-style ISO-8601 timestamp (``Z`` or offset) or a datetime."""
    if isinstance(value, datetime):
        return _now(value)
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        return None
    return _now(moment)


def _iso(value: datetime | None) -> str | None:
    return None if value is None else _now(value).isoformat()


def _collapse(value: Any, limit: int = 200) -> str:
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _one_line(body: str, limit: int = 200) -> str:
    """The first meaningful line of a board body, stripped of Markdown noise."""
    for raw in (body or "").splitlines():
        line = _MD_EMPHASIS_RE.sub("", _MD_LINK_RE.sub(r"\1", raw)).strip()
        line = _MD_LEADER_RE.sub("", line).strip()
        if line:
            return line[:limit]
    return ""


def _type_key(value: Any) -> str:
    """The comparison key for a board ``type:`` value, in the broker's space form."""
    return _TYPE_SEP_RE.sub(" ", str(value or "")).strip().upper()


def _normalize_type(value: Any) -> str:
    """A board ``type:`` value as written, upper-cased (``owner-decision`` stays hyphenated)."""
    return re.sub(r"\s+", " ", str(value or "")).strip().upper()


def _tokens(value: Any) -> set[str]:
    return set(_WORD_RE.findall(str(value or "").lower()))


def _addressed_to(value: Any, tokens: Sequence[str]) -> bool:
    """True when a ``to:`` value names a role/owner (``otto-lead``, ``owner``)."""
    return bool(_tokens(value) & set(tokens))


def _is_ask(msg_type: str, to_role: str) -> bool:
    """A post is an ask if it requests action, or is addressed to Lead/Owner."""
    key = _type_key(msg_type)
    if key in _ASK_KEYS:
        return True
    if key in _INFORMATIONAL_KEYS:
        return False
    return _addressed_to(to_role, LEAD_TOKENS)


def _comment_id(comment: Mapping[str, Any]) -> Any:
    return comment.get("id")


def _comment_author(comment: Mapping[str, Any]) -> str:
    user = comment.get("user") or comment.get("author") or ""
    if isinstance(user, Mapping):
        return str(user.get("login") or "")
    return str(user)


def _comment_body(comment: Mapping[str, Any]) -> str:
    value = comment.get("body")
    return value if isinstance(value, str) else ""


def _comment_time(comment: Mapping[str, Any]) -> datetime | None:
    for key in ("created_at", "createdAt", "created", "submitted_at", "submittedAt"):
        moment = _parse_dt(comment.get(key))
        if moment is not None:
            return moment
    return None


def _default_bot_check(comment: Mapping[str, Any]) -> bool:
    """Is this comment a bot post? A workspace may inject its own test."""
    login = _comment_author(comment)
    return login.endswith("[bot]") or login.endswith("-bot")


def _comment_url(board: str, comment_id: Any) -> str | None:
    match = _REPO_SLUG_RE.match(str(board))
    if not match or comment_id is None:
        return None
    return f"https://github.com/{match.group(1)}/issues/{match.group(2)}#issuecomment-{comment_id}"


def _is_owner(author: str, owner_handle: str) -> bool:
    handle = str(owner_handle or "").lstrip("@").lower()
    return bool(handle) and author.strip().lower() == handle


# --------------------------------------------------------------------------- #
# Boards
# --------------------------------------------------------------------------- #
def registry_board_refs(registry: Mapping[str, Any] | None) -> list[str]:
    """Every monitored board ref recorded in a workspace registry, de-duplicated.

    Accepts refs as plain strings or as ``{"ref"|"board": …}`` mappings; a
    ``sessions`` section is ignored (a session is not a monitored board).
    """
    if not isinstance(registry, Mapping):
        return []
    raw = registry.get("monitors") or registry.get("boards") or []
    refs: list[str] = []
    for entry in raw:
        if isinstance(entry, Mapping):
            ref = entry.get("ref") or entry.get("board")
        else:
            ref = entry
        if ref and str(ref) not in refs:
            refs.append(str(ref))
    return refs



def registry_repository_refs(registry: Mapping[str, Any] | None) -> list[str]:
    """The workspace's repositories, read from the one registry (``otto.repos``).

    This is the same list every other consumer reads: the board refs above and
    the repository names here come from the one document, so a consumer cannot
    drift onto a second source. See :meth:`RepositoryRegistry.refs`.
    """
    return list(RepositoryRegistry.from_document(registry).refs)


def require_registered_repository(repository: Any,
                                  registry: Mapping[str, Any] | None = None) -> str:
    """Return the repository if the registry names it, else refuse it.

    A caller that must not guess — a digest run, a contribution read, a broker
    scope — calls this first. An unlisted repository raises
    :class:`~otto.repos.UnlistedRepository` rather than being inferred.
    """
    return RepositoryRegistry.from_document(registry).require(repository)


def resolve_board_refs(workspace: Mapping[str, Any],
                       registry: Mapping[str, Any] | None = None) -> list[str]:
    """A workspace's boards: its own declaration, else its registry monitors."""
    declared = list(workspace.get("boards") or [])
    if declared:
        return [str(ref) for ref in declared]
    return registry_board_refs(registry)


# --------------------------------------------------------------------------- #
# Comment classification
# --------------------------------------------------------------------------- #
def comment_entry(
    comment: Mapping[str, Any],
    *,
    board: str,
    moment: datetime,
    header_parser: Callable[[str], dict | None],
    is_bot: Callable[[Mapping[str, Any]], bool] | None = None,
    owner_handle: str = "",
) -> dict[str, Any] | None:
    """One comment → its digest entry (or ``None`` for bot/undated posts)."""
    if comment is None:
        return None
    if is_bot is not None and is_bot(comment):
        return None
    posted = _comment_time(comment)
    if posted is None:
        return None
    author = _comment_author(comment)
    parsed = header_parser(_comment_body(comment))
    entry: dict[str, Any] = {
        "board": board,
        "comment_id": _comment_id(comment),
        "author": author,
        "posted_at": _iso(posted),
        "age_h": round((moment - posted).total_seconds() / 3600.0, 2),
        "url": _comment_url(board, _comment_id(comment)),
    }
    if parsed is None:
        entry.update({
            "from": author,
            "to": "",
            "type": OWNER_PROSE_TYPE if _is_owner(author, owner_handle) else PROSE_TYPE,
            "reply_to": None,
            "message_id": "",
            "structured": False,
            "summary": _one_line(_comment_body(comment)),
        })
        entry["ask"] = _is_owner(author, owner_handle)
        return entry
    msg_type = _normalize_type(parsed.get("msg_type"))
    to_role = str(parsed.get("to_role") or "")
    entry.update({
        "from": str(parsed.get("from_role") or author),
        "to": to_role,
        "type": msg_type,
        "reply_to": parsed.get("reply_to"),
        "message_id": str(parsed.get("message_id") or ""),
        "structured": True,
        "summary": _one_line(str(parsed.get("body") or "")),
    })
    entry["ask"] = _is_ask(msg_type, to_role)
    return entry


def split_comments(
    board_comments: Mapping[str, Sequence[Mapping[str, Any]]],
    *,
    moment: datetime,
    hours: float,
    header_parser: Callable[[str], dict | None],
    bot_check: Callable[[Mapping[str, Any]], bool],
    owner_handle: str = "",
) -> tuple[list[dict], list[dict], dict[str, int]]:
    """``(asks, other, counts)`` for every comment created inside the window."""
    asks: list[dict] = []
    other: list[dict] = []
    # This digest consumes raw GitHub comments and classifies asks by login and
    # envelope alone. With receipt policy enabled, only the configured owner
    # handle remains actionable; worker requests lack receipt-backed identity.
    owner_only_asks = receipt_policy_for_read(None) is not None
    counts = {"comments_scanned": 0, "comments_in_window": 0, "asks": 0, "other": 0,
              "prose": 0, "bots": 0}
    for board, comments in board_comments.items():
        for comment in comments or ():
            counts["comments_scanned"] += 1
            if bot_check(comment):
                counts["bots"] += 1
                continue
            entry = comment_entry(comment, board=board, moment=moment,
                                  header_parser=header_parser, is_bot=None,
                                  owner_handle=owner_handle)
            if entry is None:
                continue
            if entry["age_h"] > hours:
                continue
            counts["comments_in_window"] += 1
            if not entry["structured"]:
                counts["prose"] += 1
            ask = entry.pop("ask")
            if ask and owner_only_asks and not _is_owner(entry["author"], owner_handle):
                ask = False
            if ask:
                asks.append(entry)
                counts["asks"] += 1
            else:
                other.append(entry)
                counts["other"] += 1
    asks.sort(key=lambda row: (row["age_h"], str(row["board"])))
    other.sort(key=lambda row: (row["age_h"], str(row["board"])))
    return asks, other, counts


# --------------------------------------------------------------------------- #
# Task rollup
# --------------------------------------------------------------------------- #
def task_buckets(workspace: Mapping[str, Any]) -> dict[str, Any]:
    """Task rows bucketed by lane and project, from the caller's progress rollup.

    ``workspace["git"]`` carries ``tasks_created`` / ``tasks_started_or_updated``
    / ``tasks_completed``; ``workspace["hierarchy"]["by_id"]`` maps each project
    to ``{release, lane}``, the join that keeps lane attribution identical to the
    ``--group-by lane`` rollup.
    """
    git = workspace.get("git") or {}
    by_id = ((workspace.get("hierarchy") or {}).get("by_id")) or {}
    items: dict[str, list[dict]] = {"created": [], "started_or_updated": [], "completed": []}
    lanes: dict[str, dict[str, int]] = {}
    projects: dict[str, dict[str, int]] = {}
    for field_name, key in (("created", "tasks_created"),
                            ("started_or_updated", "tasks_started_or_updated"),
                            ("completed", "tasks_completed")):
        for row in git.get(key) or []:
            project = str(row.get("project") or UNASSIGNED)
            home = by_id.get(project) or {}
            lane = str(home.get("lane") or UNASSIGNED)
            items[field_name].append({
                "id": row.get("id"),
                "project": project,
                "lane": lane,
                "release": str(home.get("release") or UNASSIGNED),
                "path": row.get("path"),
                "kind": row.get("kind"),
                "text": row.get("text"),
            })
            for bucket, name in ((lanes, lane), (projects, project)):
                counter = bucket.setdefault(
                    name, {"created": 0, "started_or_updated": 0, "completed": 0})
                counter[field_name] += 1
    return {
        "counts": {name: len(rows) for name, rows in items.items()},
        "by_lane": dict(sorted(lanes.items())),
        "by_project": dict(sorted(projects.items())),
        "items": items,
    }


# --------------------------------------------------------------------------- #
# Commit / PR rollup
# --------------------------------------------------------------------------- #
def merged_card_ids(pull: Mapping[str, Any]) -> list[str]:
    """The card ids named by the titles of the PRs merged inside the window.

    ``tasks_completed`` counts rows a lane ticked; this answers the sharper
    question — *which* cards actually landed — from the title, which is where a
    card is written when a PR closes it. Newest first, de-duplicated.
    """
    found: list[str] = []
    for row in pull.get("merged") or []:
        for card in _CARD_ID_RE.findall(str(row.get("title") or "")):
            if card not in found:
                found.append(card)
    return found


def commit_rollup(pulls: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """The merge commits named by the window's merged/closed PRs, newest first."""
    commits: list[dict[str, Any]] = []
    seen: set[str] = set()
    for pull in pulls:
        repo = str(pull.get("repo") or "")
        for bucket in ("merged", "closed"):
            for row in pull.get(bucket) or []:
                sha = str(row.get("merge_commit_sha") or row.get("merge_commit") or "")
                key = f"{repo}:{sha}"
                if not sha or key in seen:
                    continue
                seen.add(key)
                commits.append({"repo": repo, "sha": sha, "number": row.get("number"),
                                "title": row.get("title"), "url": row.get("url")})
    return {"count": len(commits), "recent": commits[:20]}


# --------------------------------------------------------------------------- #
# Silent repos and the card delta (the Lead headline's two evidence lines)
#
# Both answer "did anything actually happen here, and what is left?" from
# history rather than from an assumption, and both refuse to turn "I could not
# read it" into a zero: a repo nobody read is ``unknown``, and a window with no
# baseline is ``n/a`` — never ``+0``.
# --------------------------------------------------------------------------- #
def silent_repos(pulls: Sequence[Mapping[str, Any]],
                 commits_by_repo: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Repos with no merges **and** no default-branch commits in the window.

    ``pulls`` are per-repo :func:`fetch_pull_requests` results — the merge side,
    which is a GitHub fact. ``commits_by_repo`` is the **git** side, because a
    direct push never appears in ``commit_rollup(pulls)``: each entry is
    ``{"count": n}`` (commits on the default branch), optionally ``"merges": n``
    when the caller read merges from git instead, or ``{"skipped"|"errors": ...}``
    when the read failed.

    A repo is ``silent`` only when the merge side and the commit side both
    answered zero. A repo absent from ``pulls`` may still be judged, because a
    git merge count answers the same question; a pull read that was *attempted*
    and failed may not, and a failed or skipped commit read never can. Either
    way the repo is ``unknown`` — "not read" must never look like "nothing
    happened".
    """
    pull_by_repo = {str(pull.get("repo") or ""): pull for pull in pulls}
    commits_by_repo = commits_by_repo or {}
    order = [str(repo) for repo in commits_by_repo] + [
        repo for repo in pull_by_repo if repo not in commits_by_repo]

    def cause(value: Any) -> str:
        if isinstance(value, (list, tuple)):
            return "; ".join(str(item) for item in value)
        return str(value or "")

    rows: list[dict[str, Any]] = []
    for repo in dict.fromkeys(order):
        if not repo:
            continue
        pull = pull_by_repo.get(repo)
        entry = commits_by_repo.get(repo) or {}
        failed_pull = pull is not None and bool(pull.get("skipped") or pull.get("errors"))
        unread_commits = bool(entry.get("skipped") or entry.get("errors")) or "count" not in entry
        if failed_pull:
            merges = None
        elif pull is not None:
            merges = len(pull.get("merged") or [])
        else:
            merges = entry.get("merges")
        commits = None if unread_commits else int(entry["count"])
        if merges is None or commits is None:
            reasons = [cause(pull.get("skipped") or pull.get("errors")) if pull else "",
                       cause(entry.get("skipped") or entry.get("errors")) if unread_commits
                       else ""]
            state = "unknown"
            reason = "; ".join(part for part in reasons if part) or "not read"
        elif merges == 0 and commits == 0:
            state, reason = "silent", ""
        else:
            continue
        rows.append({"repo": repo, "state": state, "merges": merges,
                     "commits": commits, "reason": reason})
    return rows


def repo_window(repo: Path | str, hours: float = DEFAULT_HOURS, *,
                now: datetime | None = None, ref: str = "HEAD") -> dict[str, Any]:
    """Commits and merges the default-branch history recorded inside ``hours``.

    The git-side read behind :func:`silent_repos`: ``count`` is what a direct
    push shows and no pull request ever will. An unreadable repository is
    reported ``read=False`` with its reason, never as zero.
    """
    moment = _now(now)
    start = (moment - timedelta(hours=float(hours))).isoformat()
    result: dict[str, Any] = {"repo": repo_name(repo), "path": str(repo), "ref": ref,
                              "hours": float(hours), "as_of": _iso(moment),
                              "count": 0, "merges": 0, "read": False, "note": ""}
    for key, extra in (("count", ()), ("merges", ("--merges",))):
        outcome = _run_git(repo, "rev-list", "--count", f"--since={start}",
                           f"--until={moment.isoformat()}", *extra, ref)
        if outcome is None or outcome.returncode:
            result["note"] = (outcome.stderr.strip() if outcome is not None and outcome.stderr
                              else "git rev-list failed")
            return result
        result[key] = int((outcome.stdout or "0").strip() or 0)
    result["read"] = True
    return result


def repo_name(repo: Path | str) -> str:
    """``owner/name`` from ``origin``, else the directory's own name."""
    outcome = _run_git(repo, "config", "--get", "remote.origin.url")
    url = (outcome.stdout or "").strip() if outcome is not None and not outcome.returncode else ""
    slug = url.rstrip("/")
    slug = slug[: -len(".git")] if slug.endswith(".git") else slug
    for prefix in ("git@github.com:", "https://github.com/", "ssh://git@github.com/"):
        if slug.startswith(prefix):
            return slug[len(prefix):]
    return Path(repo).name


def card_delta(repo: Path | str, ref: str = "HEAD", hours: float = DEFAULT_HOURS,
               now: datetime | None = None) -> dict[str, Any]:
    """Task-card progress between the window's baseline and its end at ``now``.

    Both ends come from ``git rev-list -1 --first-parent --before=<iso> <ref>``
    — **history**, never the local reflog, so a fresh clone or a bare mirror
    still resolves the right one: the baseline at the window's start, the tip at
    ``now``. Reading the tip at ``now`` rather than at ``ref`` itself is what keeps
    ``otto task pulse --at <t>`` honest: a card completed after ``<t>`` is not in
    ``<t>``'s window. Each side is then read with the one card-row reader, with the
    local task event refs folded in up to that side's instant, and the two are
    reported side by side: ``+N new`` cards sit beside ``+M done`` so that adding
    work can never masquerade as a regression. No baseline, or no commit at the
    window's end (a shallow clone, a first push), is ``n/a``, never ``+0``.
    """
    moment = _now(now)
    start = moment - timedelta(hours=float(hours))
    result: dict[str, Any] = {
        "repo": repo_name(repo), "path": str(repo), "ref": ref, "hours": float(hours),
        "as_of": _iso(moment), "window_start": _iso(start), "baseline": None,
        "available": False, "done_before": None, "done_after": 0,
        "total_before": None, "total_after": 0, "delta_done": None, "new": None,
        "note": "",
    }
    baseline = _run_git(repo, "rev-list", "-1", "--first-parent",
                        f"--before={start.isoformat()}", ref)
    if baseline is None or baseline.returncode:
        result["note"] = (baseline.stderr.strip() if baseline is not None and baseline.stderr
                          else "git rev-list failed")
        return result
    end_read = _run_git(repo, "rev-list", "-1", "--first-parent",
                        f"--before={moment.isoformat()}", ref)
    if end_read is None or end_read.returncode:
        result["note"] = (end_read.stderr.strip() if end_read is not None and end_read.stderr
                          else "git rev-list failed")
        return result
    sha = (baseline.stdout or "").strip().split("\n")[0]
    if not sha:
        result["note"] = "n/a — no commit before the window start (shallow or empty history)"
        return result
    result["baseline"] = sha
    tip = (end_read.stdout or "").strip().split("\n")[0]
    if not tip:
        result["note"] = "n/a — no commit at the window end (shallow or empty history)"
        return result
    for label, revision, until in (("before", sha, start), ("after", tip, moment)):
        done, total = _count_cards(repo, revision, until)
        if total is None:
            result["note"] = f"n/a — {revision} could not be read"
            return result
        result[f"done_{label}"] = done
        result[f"total_{label}"] = total
    result["available"] = True
    result["delta_done"] = result["done_after"] - result["done_before"]
    result["new"] = result["total_after"] - result["total_before"]
    return result


def _run_git(repo: Path | str, *args: str) -> Any:
    """One ``git`` read in ``repo``; ``None`` when git could not be run at all."""
    try:
        return git_result(Path(repo), *args)
    except OSError:  # a missing git binary, not a repository state
        return None


def _count_cards(repo: Path | str, revision: str,
                 until: datetime) -> tuple[int, int | None]:
    """``(done, total)`` task rows in every ``tasks.md`` at ``revision``.

    Each plan's task event ref, as it stood at ``until``, overlays its rows.

    ``--full-tree`` keeps every listed path **repository-root relative**. The
    caller passes the workspace root, which is normally a subdirectory of the
    git repository (``dev/``); without ``--full-tree`` a ``git ls-tree`` lists
    paths relative to that directory (``projects/p/tasks.md``), and the
    ``<revision>:<path>`` read below — which is always root-relative — then
    fails, so the whole delta reads ``n/a`` instead of the window's cards.
    ``-z`` (not line splitting) because a path with a space, quote or non-ASCII
    character is otherwise escaped and would be handed back to ``git show``
    as the wrong object name.
    """
    listing = _run_git(repo, "ls-tree", "-r", "--name-only", "--full-tree",
                       "-z", revision)
    refs = _run_git(repo, "for-each-ref", "--format=%(refname)", REF_PREFIX)
    if listing is None or listing.returncode or refs is None or refs.returncode:
        return 0, None
    plans = {ref.removeprefix(REF_PREFIX) for ref in refs.stdout.split()}
    done = total = 0
    for path in (listing.stdout or "").split("\0"):
        if not (path == "tasks.md" or path.endswith("/tasks.md")):
            continue
        blob = _run_git(repo, "show", f"{revision}:{path}")
        if blob is None or blob.returncode:
            return 0, None
        plan = PurePosixPath(path).parent.name
        try:
            states = live_task_states(repo, plan, until=until) if plan in plans else None
        except TaskEventError:
            return 0, None
        for row in overlay_task_rows(_task_rows(blob.stdout), states or {}, plan):
            total += 1
            if row.progress.startswith("[x]"):
                done += 1
    return done, total


def _task_rows(text: str) -> tuple[Any, ...]:
    """The one card-row reader (``otto.core.task_text.read_task_rows``), imported late."""
    from ..core.task_text import read_task_rows
    return read_task_rows(text)


def _pull_row(pull: Mapping[str, Any]) -> dict[str, Any]:
    user = pull.get("user") or {}
    return {
        "number": pull.get("number"),
        "title": _collapse(pull.get("title"), 160),
        "author": str((user or {}).get("login") or "") if isinstance(user, Mapping) else "",
        "url": pull.get("html_url") or "",
        "draft": bool(pull.get("draft")),
        "head_ref": _pull_head_ref(pull),
        "base_ref": _pull_base_ref(pull),
        "state": str(pull.get("state") or ""),
        "created_at": pull.get("created_at"),
        "merged_at": pull.get("merged_at"),
        "closed_at": pull.get("closed_at"),
        "updated_at": pull.get("updated_at"),
        "merge_commit_sha": pull.get("merge_commit_sha"),
    }


def fetch_pull_requests(
    client: Any,
    repo: str,
    *,
    hours: float,
    now: datetime | None = None,
    limit: int = DEFAULT_PR_LIMIT,
) -> dict[str, Any]:
    """Pulls opened, merged or closed inside the window, newest first.

    ``client`` is any object exposing ``get_json(path) -> list[dict]`` (an
    ETag-cached reader in practice). A missing client, or a client error, is
    recorded in place — "no movement" and "not read" must never look alike.
    """
    moment = _now(now)
    start = moment - timedelta(hours=float(hours))
    result: dict[str, Any] = {
        "repo": repo,
        "path": f"/repos/{repo}/pulls?state=all&sort=updated&direction=desc&per_page={int(limit)}",
        "opened": [], "merged": [], "closed": [], "scanned": 0, "errors": [],
    }
    if client is None:
        result["skipped"] = "no client"
        return result
    try:
        data = client.get_json(result["path"])
    except Exception as exc:  # noqa: BLE001 — one repo's failure never stops the digest
        result["errors"].append(f"{type(exc).__name__}: {exc}")
        return result
    pulls = [p for p in (data or []) if isinstance(p, Mapping)]
    result["scanned"] = len(pulls)
    for pull in pulls:
        row = _pull_row(pull)
        opened = _parse_dt(row["created_at"])
        merged = _parse_dt(row["merged_at"])
        closed = _parse_dt(row["closed_at"])
        if opened is not None and opened >= start:
            row["age_h"] = round((moment - opened).total_seconds() / 3600.0, 2)
            result["opened"].append(row)
        if merged is not None and merged >= start:
            result["merged"].append(
                {**row, "age_h": round((moment - merged).total_seconds() / 3600.0, 2)})
        elif closed is not None and closed >= start:
            result["closed"].append(
                {**row, "age_h": round((moment - closed).total_seconds() / 3600.0, 2)})
    for bucket in ("opened", "merged", "closed"):
        result[bucket].sort(key=lambda row: row.get("age_h") or 0.0)
    return result


# --------------------------------------------------------------------------- #
# Supervisor / dispatcher health
# --------------------------------------------------------------------------- #
def _cost_usd(cost: Mapping[str, Any]) -> float | None:
    """A lane's recorded cost in USD, or ``None`` when the record states none.

    A missing, null or unparseable ``total`` is *unknown*, never a silent
    ``$0.00``: coercing with ``float(total or 0.0)`` reads "no cost recorded" as
    "spent nothing", which under-counts the loop's cost guard, and a
    non-numeric total raised out of the whole digest. Following
    :func:`otto.calibration.judge.summarize_usage`, an unknown is ``None`` so
    the caller reports it rather than guesses.
    """
    total = cost.get("total")
    if total is None or isinstance(total, bool):
        return None
    try:
        return float(total)
    except (TypeError, ValueError):
        return None


def _cost_totals(rows: Sequence[Mapping[str, Any]]) -> tuple[float | None, bool]:
    """The rows' summed cost and whether every row's cost is known.

    An unknown row makes the whole total ``None``: an incomplete sum is never
    reported as a smaller number a reader could mistake for the real spend.
    """
    total = 0.0
    for row in rows:
        value = row.get("cost_usd")
        if value is None:
            return None, False
        total += float(value)
    return total, True


def read_dispatcher_health(path: Path | str | None = None) -> dict[str, Any]:
    """A local supervisor's per-lane record, read-only.

    ``path`` is caller-supplied; core names no operator path. The record carries
    each lane's exit code, turns, exact ``cost.total`` USD and ``lastRunAt``.
    An absent or unreadable path reports ``available: False`` — never an error.
    """
    report: dict[str, Any] = {
        "available": False, "path": str(path) if path else None, "supervisor": None,
        "lanes": [], "totals": {"lanes": 0, "turns": 0, "cost_usd": 0.0,
                                "cost_known": True, "failing": []},
        "capacity": None, "errors": [],
    }
    if not path:
        return report
    target = Path(path).expanduser()
    if not target.is_file():
        return report
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        report["errors"].append(f"{type(exc).__name__}: {exc}")
        return report
    if not isinstance(data, dict):
        report["errors"].append("supervisor record is not a JSON object")
        return report

    lanes = data.get("lanes") if isinstance(data.get("lanes"), dict) else {}
    rows: list[dict[str, Any]] = []
    for name, lane in lanes.items():
        if not isinstance(lane, Mapping):
            continue
        cost = lane.get("cost") if isinstance(lane.get("cost"), Mapping) else {}
        tokens = lane.get("tokens") if isinstance(lane.get("tokens"), Mapping) else {}
        exit_code = lane.get("exitCode")
        cost_usd = _cost_usd(cost)
        rows.append({
            "lane": lane.get("lane") or name,
            "board": lane.get("board"),
            "release": lane.get("release"),
            "role": lane.get("role"),
            "model": lane.get("model"),
            "exit_code": exit_code if isinstance(exit_code, int) else None,
            "turns": lane.get("turns"),
            "tokens_total": tokens.get("total"),
            "cost_usd": cost_usd,
            "cost_known": cost_usd is not None,
            "duration_sec": lane.get("durationSec"),
            "last_run_at": lane.get("lastRunAt"),
            "woken_at": lane.get("wokenAt"),
            "dry_run": bool(lane.get("dryRun")),
            "summary": _one_line(str(lane.get("stdoutTail") or ""), 180),
        })
    rows.sort(key=lambda row: str(row.get("lane")))
    total_cost, cost_known = _cost_totals(rows)
    report.update({
        "available": True,
        "supervisor": {"pid": data.get("supervisorPid"),
                       "updated_at": data.get("updatedAt"),
                       "model": data.get("model")},
        "lanes": rows,
        "totals": {
            "lanes": len(rows),
            "turns": sum(row["turns"] or 0 for row in rows),
            "cost_usd": total_cost,
            "cost_known": cost_known,
            "failing": [row["lane"] for row in rows if row["exit_code"] not in (0, None)],
        },
        "capacity": data.get("capacity"),
    })
    return report


# --------------------------------------------------------------------------- #
# Zoom scoping (--lane / --project)
#
# Scoping is a pure filter over the assembled digest, so every zoom renders
# identically.
# --------------------------------------------------------------------------- #
def lane_board_ref(dispatcher: Mapping[str, Any], lane: str | None) -> str | None:
    """The board ref the dispatcher records for ``lane`` — never invented."""
    if not lane:
        return None
    for row in dispatcher.get("lanes") or []:
        if str(row.get("lane") or "") == lane and row.get("board"):
            return str(row["board"])
    return None


def scope_lane_board_refs(refs: Sequence[str], *, lane_board: str | None,
                          lead_board: str | None = None) -> list[str]:
    """The lane's own board plus its lead board — nothing else.

    With no recorded lane board the refs are left untouched (nothing can be
    narrowed without inventing a board).
    """
    if not lane_board:
        return list(refs)
    kept = [ref for ref in refs if ref == lane_board or ref == lead_board]
    return kept or [lane_board]


def _on_board(row: Mapping[str, Any], ref: str | None) -> bool:
    return bool(ref) and str(row.get("board") or "") == ref


def _mentions_lane(row: Mapping[str, Any], lane: str | None) -> bool:
    needle = str(lane or "").lower()
    if not needle:
        return False
    hay = " ".join(str(row.get(key) or "")
                   for key in ("from", "to", "summary", "board")).lower()
    return needle in hay or needle.replace("-", " ") in hay


def scope_lane_posts(asks: Sequence[dict], other: Sequence[dict], *, lane: str,
                     lane_board: str | None) -> tuple[list[dict], list[dict]]:
    """The lane's own-board posts, plus lead-board asks that name the lane."""
    scoped_asks = [row for row in asks
                   if _on_board(row, lane_board) or _mentions_lane(row, lane)]
    scoped_other = [row for row in other if _on_board(row, lane_board)]
    return scoped_asks, scoped_other


def _keep_task(row: Mapping[str, Any], *, lane: str | None, project: str | None) -> bool:
    if lane is not None and str(row.get("lane")) != lane:
        return False
    if project is not None and str(row.get("project")) != project:
        return False
    return True


def scope_task_buckets(buckets: Mapping[str, Any], *, lane: str | None = None,
                       project: str | None = None) -> dict[str, Any]:
    """Filter task rows to the zoom and recompute the lane/project tallies."""
    items = {
        name: [row for row in (rows or []) if _keep_task(row, lane=lane, project=project)]
        for name, rows in (buckets.get("items") or {}).items()
    }
    lanes: dict[str, dict[str, int]] = {}
    projects: dict[str, dict[str, int]] = {}
    for field_name, rows in items.items():
        for row in rows:
            for bucket, name in ((lanes, str(row.get("lane"))),
                                 (projects, str(row.get("project")))):
                counter = bucket.setdefault(
                    name, {"created": 0, "started_or_updated": 0, "completed": 0})
                counter[field_name] += 1
    return {
        "counts": {name: len(rows) for name, rows in items.items()},
        "by_lane": dict(sorted(lanes.items())),
        "by_project": dict(sorted(projects.items())),
        "items": items,
    }


def _zoomed_pulls(pulls: Sequence[Mapping[str, Any]], *, lane: str | None,
                  lane_projects: Sequence[str], project: str | None,
                  projects: Sequence[str], policies: BranchPolicySet | None) -> list[Mapping[str, Any]]:
    """The pull requests a lane or project zoom sees; a title is never a scope.

    Attribution is ``otto pulse``'s (:func:`otto.policies.claimants`) over every
    known project. A claim several projects share is in each of their zooms,
    marked ``shared_projects`` because it belongs to no one of them.
    """
    if project is not None:
        zoom = {f"project:{project}"}
        lanes: tuple[str, ...] = ()
    else:
        zoom = {f"lane:{lane}", *(f"project:{slug}" for slug in lane_projects)}
        lanes = (f"lane:{lane}",)
    known = [*projects, *lane_projects, *(policies.projects if policies else ())]
    if project is not None:
        known.append(project)
    scopes = (*dict.fromkeys(f"project:{slug}" for slug in known), *lanes)
    seen: list[Mapping[str, Any]] = []
    for pull in pulls:
        claims = claimants(policies, scopes, _pull_base_ref(pull), _pull_head_ref(pull))
        if zoom.isdisjoint(claims):
            continue
        shared = [claim.partition(":")[2] for claim in claims if claim.startswith("project:")]
        seen.append({**pull, "shared_projects": shared} if len(shared) > 1 else pull)
    return seen


def scope_pull_requests(pulls: Sequence[Mapping[str, Any]], *, lane: str | None = None,
                        lane_projects: Sequence[str] = (),
                        project: str | None = None,
                        projects: Sequence[str] = (),
                        policies: BranchPolicySet | None = None) -> list[dict[str, Any]]:
    """Filter each repo's opened/merged/closed lists to the zoom.

    ``projects`` names every project the caller knows, so a base shared with a
    project outside the zoom is still marked shared.
    """
    if lane is None and project is None:
        return [dict(pull) for pull in pulls]
    scoped: list[dict[str, Any]] = []
    for pull in pulls:
        row = dict(pull)
        for bucket in ("opened", "merged", "closed"):
            row[bucket] = _zoomed_pulls(pull.get(bucket) or (), lane=lane,
                                        lane_projects=lane_projects, project=project,
                                        projects=projects, policies=policies)
        scoped.append(row)
    return scoped


def scope_dispatcher(dispatcher: Mapping[str, Any], lane: str | None) -> dict[str, Any]:
    """One lane's dispatcher row with its totals recomputed."""
    scoped = dict(dispatcher)
    if not lane:
        return scoped
    rows = [row for row in dispatcher.get("lanes") or [] if str(row.get("lane")) == lane]
    scoped["lanes"] = rows
    total_cost, cost_known = _cost_totals(rows)
    scoped["totals"] = {
        "lanes": len(rows),
        "turns": sum(row.get("turns") or 0 for row in rows),
        "cost_usd": total_cost,
        "cost_known": cost_known,
        "failing": [row["lane"] for row in rows if row.get("exit_code") not in (0, None)],
    }
    return scoped


def scope_owner_waits(rows: Sequence[Mapping[str, Any]],
                      project: str | None) -> list[dict[str, Any]]:
    """Owner-waits whose record path lies in ``project``'s folder."""
    if not project:
        return [dict(row) for row in rows]
    needle = str(project)
    return [dict(row) for row in rows if needle in str(row.get("path") or "")]


def scope_lane_projects(workspace: Mapping[str, Any], lane: str | None) -> set[str]:
    """Every project the workspace's hierarchy assigns to ``lane``."""
    if not lane:
        return set()
    by_id = ((workspace.get("hierarchy") or {}).get("by_id")) or {}
    return {str(project) for project, home in by_id.items()
            if str((home or {}).get("lane") or "") == lane}


# --------------------------------------------------------------------------- #
# Standing open-PR queue (portfolio hygiene)
#
# Opening a PR is not free: every open pull request is a claim on review
# attention and a merge queue. This classifier turns the caller's open pull
# requests into three accountable buckets — ``ready`` (merge when green),
# ``needs_decision`` (an explicit Lead/Chairman call, never an automatic age
# closure) and ``active`` (healthy in-flight work) — plus ``held``, the PRs a
# recorded ``hold`` label already claims. It reads nothing and writes nothing:
# the caller supplies ``open_pulls`` exactly as GitHub returned them.
# --------------------------------------------------------------------------- #
_HOLD_LABEL_RE = re.compile(r"^hold(?:\b|:|\s)", re.IGNORECASE)
#: An explicit ``superseded``/``superseded-by`` label, as ``hold`` is spelled.
_SUPERSEDED_LABEL_RE = re.compile(r"^supersed", re.IGNORECASE)
#: A pull request another open one names as the branch it replaces, in the shape a
#: replacement pull request's own title uses: ``(replacement for #1175)``.
_REPLACEMENT_RE = re.compile(
    r"\b(?:replacement\s+for|supersedes|superseding|replaces)\s+#?(\d{1,7})\b", re.IGNORECASE)
#: Conclusions that mean a check did not pass.
_FAILURE_CONCLUSIONS = frozenset({
    "failure", "cancelled", "canceled", "timed_out", "action_required",
    "startup_failure", "stale", "error",
})
#: Conclusions that mean a check passed (a skipped/neutral check is not a failure).
_OK_CONCLUSIONS = frozenset({"success", "neutral", "skipped"})
#: Check states that mean the run has not finished.
_PENDING_STATES = frozenset({"pending", "queued", "in_progress", "requested",
                             "waiting", "expected", "created"})
#: Why a PR needs a decision, most severe first; the first is the primary reason.
_DECISION_REASONS: tuple[str, ...] = (
    "non_trunk_base", "conflicting", "failing_ci", "stale_over_48h",
)
#: The one accountable next action per reason — a decision, never automatic closure.
_NEXT_ACTIONS: dict[str, str] = {
    "non_trunk_base": ("Owning Lead decides: retarget onto the default branch or "
                       "close; a parallel base is not a merge queue."),
    "conflicting": ("Owning Lead decides: rebase onto the default branch or close "
                    "the dead branch."),
    "failing_ci": ("Owning Lead repairs the failing checks on the exact head or "
                   "closes with a reason; green alone is not authorization."),
    "stale_over_48h": ("Accountable Lead/Chairman decision: merge if ready, else "
                       "route to the owning Lead or close with a reason — never on age."),
}


def _label_names(pull: Mapping[str, Any]) -> list[str]:
    """Every label name on a PR, as written; ``labels`` may be dicts or strings."""
    names: list[str] = []
    for label in pull.get("labels") or []:
        name = label.get("name") if isinstance(label, Mapping) else label
        text = str(name or "").strip()
        if text:
            names.append(text)
    return names


def hold_label(pull: Mapping[str, Any]) -> str | None:
    """The explicit hold label on a PR (``hold``, ``hold:reason``, ``hold reason``).

    A held PR is one a recorded owner already claims: it is counted, never
    re-flagged into ``needs_decision``.
    """
    for name in _label_names(pull):
        if _HOLD_LABEL_RE.match(name):
            return name
    return None


def superseded_by(open_pulls: Sequence[Mapping[str, Any]]) -> dict[str, str]:
    """``{'repo#number': 'repo#number'}``: the open PR each open one says it replaces.

    A replacement branch is the live claim on the work, so the dead branch it
    names is that branch's business and not one more conflict its owner must
    rebase. Only an open pull request in the same repository supersedes another,
    and the first one naming a number is the one reported.
    """
    replaced: dict[str, str] = {}
    for pull in open_pulls:
        home = _pull_repo(pull)
        text = " ".join(str(pull.get(field) or "") for field in ("title", "body"))
        for number in _REPLACEMENT_RE.findall(text):
            if str(number) != str(pull.get("number")):
                replaced.setdefault(f"{home}#{int(number)}", f"{home}#{pull.get('number')}")
    return replaced


def _pull_superseded(pull: Mapping[str, Any], replaced: Mapping[str, str]) -> str | None:
    """Why ``pull`` is superseded: its own label, or the open PR that replaces it."""
    for name in _label_names(pull):
        if _SUPERSEDED_LABEL_RE.match(name):
            return name
    return replaced.get(f"{_pull_repo(pull)}#{pull.get('number')}")


def _check_token(run: Mapping[str, Any]) -> str:
    return str(run.get("conclusion") or run.get("state") or run.get("status")
               or "").strip().lower().replace(" ", "_")


def _checks_state(pull: Mapping[str, Any]) -> str:
    """``passing``/``failing``/``pending``/``unknown`` from whatever the caller has.

    ``checks`` may be GitHub check runs (a list of ``{status, conclusion}``), a
    rolled-up ``{"state": ...}`` mapping, a bare state string or a bool; the
    caller may also set ``check_state`` — :mod:`otto.gh`'s name for the rollup
    it read, which it reads whether or not the pull request asks anyone for
    review — ``checks_passed`` or ``ci_green``. Nothing is fetched here.
    """
    rolled = pull.get("checks")
    if rolled is None:
        rolled = pull.get("check_state")
    if isinstance(rolled, Mapping):
        rolled = (rolled.get("state") or rolled.get("conclusion")
                  or rolled.get("status"))
    if isinstance(rolled, bool):
        return "passing" if rolled else "failing"
    if isinstance(rolled, str):
        state = rolled.strip().lower().replace(" ", "_").replace("-", "_")
        if state in _OK_CONCLUSIONS:
            return "passing"
        if state in _FAILURE_CONCLUSIONS:
            return "failing"
        if state in _PENDING_STATES:
            return "pending"
        return "unknown"
    if isinstance(rolled, Sequence):
        tokens = [_check_token(run) for run in rolled if isinstance(run, Mapping)]
        if any(token in _FAILURE_CONCLUSIONS for token in tokens):
            return "failing"
        if not tokens:
            return "unknown"
        if any(token not in _OK_CONCLUSIONS for token in tokens):
            return "pending"
        return "passing"
    for key in ("checks_passed", "ci_green"):
        if isinstance(pull.get(key), bool):
            return "passing" if pull[key] else "failing"
    return "unknown"


def _pull_base_ref(pull: Mapping[str, Any]) -> str:
    base = pull.get("base_ref") or pull.get("baseRef") or pull.get("baseRefName")
    if not base:
        nested = pull.get("base")
        base = nested.get("ref") if isinstance(nested, Mapping) else nested
    return str(base or "").strip()


def _pull_head_ref(pull: Mapping[str, Any]) -> str:
    head = pull.get("head_ref") or pull.get("headRef") or pull.get("headRefName")
    if not head:
        nested = pull.get("head")
        head = nested.get("ref") if isinstance(nested, Mapping) else nested
    return str(head or "").strip()


def _pull_head_sha(pull: Mapping[str, Any]) -> str:
    sha = pull.get("head_sha") or pull.get("headSha")
    if not sha:
        nested = pull.get("head")
        sha = nested.get("sha") if isinstance(nested, Mapping) else ""
    return str(sha or "").strip()


def _pull_repo(pull: Mapping[str, Any]) -> str:
    repo = str(pull.get("repo") or "").strip()
    if repo:
        return repo
    for side in ("base", "head"):
        nested = pull.get(side)
        if isinstance(nested, Mapping):
            owner = str(nested.get("full_name") or "")
            if owner:
                return owner
            holder = nested.get("repo")
            if isinstance(holder, Mapping) and holder.get("full_name"):
                return str(holder["full_name"])
    return ""


def _pull_touched(pull: Mapping[str, Any]) -> datetime | None:
    for key in ("updated_at", "updatedAt", "created_at", "createdAt"):
        moment = _parse_dt(pull.get(key))
        if moment is not None:
            return moment
    return None


def _queue_item(pull: Mapping[str, Any], *, base_ref: str, checks: str,
                age_h: float | None, draft: bool) -> dict[str, Any]:
    return {
        "repo": _pull_repo(pull),
        "number": pull.get("number"),
        **({"shared_projects": pull["shared_projects"]} if "shared_projects" in pull else {}),
        "title": _collapse(pull.get("title"), 120),
        "url": str(pull.get("url") or pull.get("html_url") or ""),
        "author": str((pull.get("user") or {}).get("login")
                      or pull.get("author") or ""),
        "head_ref": _pull_head_ref(pull),
        "head_sha": _pull_head_sha(pull),
        "base_ref": base_ref,
        "draft": draft,
        "checks": checks,
        "age_h": age_h,
    }


def classify_open_pr_queue(
    open_pulls: Sequence[Mapping[str, Any]] | None = None,
    *,
    now: datetime | None = None,
    stale_hours: float = STALE_OPEN_PR_HOURS,
    wip_limit: int = DEFAULT_WIP_LIMIT,
    default_branch: str | None = None,
    policies: BranchPolicySet | None = None,
    prior_snapshot: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Bucket the standing open-PR queue into accountable next actions.

    ``ready`` — not a draft, on a valid base, positively ``mergeable`` and every
    check passing. A valid base is the trunk (``default_branch``, else the trunk
    ``policies`` declares, else ``main``) or a declared integration base.
    ``needs_decision`` — one of ``non_trunk_base``, ``conflicting``,
    ``failing_ci`` or ``stale_over_48h``, each carrying the exact reason and one
    accountable Lead/Chairman next action (never an automatic age closure).
    ``active`` — healthy in-flight work. ``held`` — a recorded ``hold`` label,
    counted but not re-flagged. ``superseded`` — a branch another open pull
    request already replaces, counted but not queued as its own conflict.
    ``wip_exceeded`` warns when more than ``wip_limit`` pull requests are open
    at once.

    Every row's ``merge_state`` is the canonical ``conflicting``/``mergeable``/
    ``unknown`` (:func:`otto.gh.merge_state`), whatever spelling GitHub used —
    the GraphQL ``mergeable`` enum or ``mergeStateStatus``, REST's
    ``mergeable_state``, a boolean ``mergeable``. A row that does not say a
    branch is ``conflicting`` is never called one, and a row that does not
    positively say it is ``mergeable`` is never ``ready``: the REST *list*
    endpoint answers ``mergeable: null`` for every open pull request, so an
    unread merge state counts as unknown and not as clean. Only a non-draft,
    non-superseded conflict is an actionable jam.

    The returned ``snapshot`` (``repo#number`` → head/bucket/reason) makes the
    report stateless: pass the previous ``open_pr_queue`` (or just its
    ``snapshot``) as ``prior_snapshot`` and ``delta.new_or_changed`` names only
    the PRs whose head or bucket moved — so a 3-hourly digest can stay quiet
    between real changes.
    """
    moment = _now(now)
    limit = int(wip_limit)
    trunk = default_branch or (policies.trunk if policies else "main")
    ready: list[dict[str, Any]] = []
    needs_decision: list[dict[str, Any]] = []
    active: list[dict[str, Any]] = []
    held: list[dict[str, Any]] = []
    superseded_rows: list[dict[str, Any]] = []
    snapshot: dict[str, dict[str, Any]] = {}
    replaced = superseded_by(open_pulls or [])

    for pull in open_pulls or []:
        repo = _pull_repo(pull)
        base_ref = _pull_base_ref(pull)
        checks = _checks_state(pull)
        draft = bool(pull.get("draft"))
        state = merge_state(pull)
        superseded = _pull_superseded(pull, replaced)
        touched = _pull_touched(pull)
        age_h = (round((moment - touched).total_seconds() / 3600.0, 2)
                 if touched is not None else None)
        item = _queue_item(pull, base_ref=base_ref, checks=checks, age_h=age_h,
                           draft=draft)
        item["merge_state"] = state
        if superseded:
            item["superseded_by"] = superseded

        reasons: list[str] = []
        valid_base = base_ref == trunk or bool(policies and policies.integrates(base_ref))
        if not valid_base:
            reasons.append("non_trunk_base")
        # A draft, and a branch a live pull request already replaces, are not
        # conflicts for the owner to act on: nobody is asked to rebase work that
        # is still being written or that the replacement has taken over.
        if state == CONFLICTING and not draft and not superseded:
            reasons.append("conflicting")
        if checks == "failing":
            reasons.append("failing_ci")
        if age_h is not None and age_h >= float(stale_hours):
            reasons.append("stale_over_48h")

        is_ready = (not draft and valid_base and checks == "passing"
                    and state == MERGEABLE and not superseded)
        hold = hold_label(pull)
        reason: str | None = None
        if hold:
            bucket = "held"
            item["hold"] = hold
            held.append(item)
        elif superseded:
            bucket = "superseded"
            superseded_rows.append(item)
        elif is_ready:
            bucket = "ready"
            ready.append(item)
        elif reasons:
            bucket = "needs_decision"
            reason = next(name for name in _DECISION_REASONS if name in reasons)
            item["reasons"] = reasons
            item["reason"] = reason
            item["next_action"] = _NEXT_ACTIONS[reason]
            needs_decision.append(item)
        else:
            bucket = "active"
            active.append(item)
        snapshot[f"{repo}#{pull.get('number')}"] = {
            "head_sha": item["head_sha"], "bucket": bucket, "reason": reason,
        }

    ready.sort(key=lambda row: (row["repo"], str(row["number"])))
    needs_decision.sort(key=lambda row: (-(row["age_h"] or 0.0), row["repo"],
                                         str(row["number"])))
    active.sort(key=lambda row: (row["repo"], str(row["number"])))
    held.sort(key=lambda row: (row["repo"], str(row["number"])))
    superseded_rows.sort(key=lambda row: (row["repo"], str(row["number"])))

    total = len(snapshot)
    unread = sum(1 for rows in (ready, needs_decision, active, held, superseded_rows)
                 for row in rows if row.get("merge_state") == UNKNOWN)
    delta: dict[str, Any] | None = None
    if prior_snapshot is not None:
        prior_raw = prior_snapshot.get("snapshot") if isinstance(
            prior_snapshot.get("snapshot"), Mapping) else prior_snapshot
        prior = {str(key): (value if isinstance(value, Mapping) else {})
                 for key, value in dict(prior_raw).items()}
        new_or_changed = sorted(
            key for key, row in snapshot.items()
            if key not in prior
            or str(prior[key].get("head_sha") or "") != str(row.get("head_sha") or "")
            or str(prior[key].get("bucket") or "") != str(row.get("bucket") or "")
            or str(prior[key].get("reason") or "") != str(row.get("reason") or "")
        )
        resolved = sorted(key for key in prior if key not in snapshot)
        delta = {
            "new_or_changed": new_or_changed,
            "resolved": resolved,
            "unchanged": max(total - len(new_or_changed), 0),
        }

    return {
        "wip_limit": limit,
        "wip_exceeded": total > limit,
        "total_open": total,
        "stale_hours": float(stale_hours),
        "default_branch": default_branch,
        "ready_count": len(ready),
        "needs_decision_count": len(needs_decision),
        "active_count": len(active),
        "held_count": len(held),
        "superseded_count": len(superseded_rows),
        "merge_unread_count": unread,
        "ready": ready,
        "needs_decision": needs_decision,
        "active": active,
        "held": held,
        "superseded": superseded_rows,
        "snapshot": snapshot,
        "delta": delta,
    }


# --------------------------------------------------------------------------- #
# The digest
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class DigestInputs:
    """Everything the digest reads — supplied by the caller, never fetched here."""

    workspaces: Sequence[Mapping[str, Any]] = ()
    board_comments: Mapping[str, Sequence[Mapping[str, Any]]] = field(default_factory=dict)
    pull_requests: Sequence[Mapping[str, Any]] = ()
    #: The git side of ``silent_repos``: repo → ``{"count": n, "merges": n}``
    #: from the default branch, or a ``skipped``/``errors`` entry. A pull read
    #: cannot see a direct push, so this is what tells a repo apart from a hole.
    commits_by_repo: Mapping[str, Any] = field(default_factory=dict)
    dispatcher: Mapping[str, Any] = field(default_factory=dict)
    registry: Mapping[str, Any] | None = None


def _count_by(rows: Sequence[Mapping[str, Any]], field_name: str) -> dict[str, int]:
    counts: dict[str, int] = {}
    for row in rows:
        key = str(row.get(field_name) or "")
        counts[key] = counts.get(key, 0) + 1
    return dict(sorted(counts.items()))


def build_lead_digest(
    inputs: DigestInputs | None = None,
    *,
    hours: float = DEFAULT_HOURS,
    now: datetime | None = None,
    lane: str | None = None,
    project: str | None = None,
    owner_handle: str = "",
    header_parser: Callable[[str], dict | None],
    bot_check: Callable[[Mapping[str, Any]], bool] | None = None,
    open_pulls: Sequence[Mapping[str, Any]] | None = None,
    prior_open_queue: Mapping[str, Any] | None = None,
    wip_limit: int = DEFAULT_WIP_LIMIT,
    pack_obligations: Sequence[Mapping[str, Any]] | None = None,
    policies: BranchPolicySet | None = None,
) -> dict[str, Any]:
    """One Lead check-in over ``hours``, at the organisation, lane or project zoom.

    ``lane`` keeps one lane's board, tasks, PRs and dispatcher row (plus the
    lead board's asks that name the lane); ``project`` keeps one project's
    tasks, PRs and owner-waits. The zoom is echoed under ``scope`` and in the
    Markdown heading.

    ``open_pulls`` is the caller's standing open-PR queue (everything still
    open, not just the window); when supplied, the report carries
    ``open_pr_queue`` from :func:`classify_open_pr_queue`, scoped to the same
    zoom, with ``prior_open_queue`` giving the stateless delta and ``wip_limit``
    the open-PR cap. ``None`` (the default) leaves the report exactly as before.

    ``policies`` is the declaration read from the trusted ref
    (:func:`otto.policies.trusted_policies`), never from a working tree.
    """
    inputs = inputs or DigestInputs()
    moment = _now(now)
    window_start = moment - timedelta(hours=float(hours))
    warnings: list[str] = []
    checks = bot_check or _default_bot_check

    dispatcher = dict(inputs.dispatcher or {})
    lane_board = lane_board_ref(dispatcher, lane)

    comments_by_ref = {str(ref): list(rows or [])
                       for ref, rows in (inputs.board_comments or {}).items()}
    pull_by_repo = {str(pull.get("repo") or ""): dict(pull) for pull in inputs.pull_requests}

    workspace_reports: list[dict[str, Any]] = []
    specs: list[dict[str, Any]] = []
    for workspace in inputs.workspaces:
        refs = resolve_board_refs(workspace, inputs.registry)
        if lane and lane_board:
            refs = scope_lane_board_refs(refs, lane_board=lane_board,
                                        lead_board=str(workspace.get("lead_board") or "") or None)
        spec = {"name": workspace.get("name"), "repo": workspace.get("repo"), "boards": refs}
        specs.append(spec)
        per_board = {ref: comments_by_ref.get(ref, []) for ref in refs}
        asks, other, counts = split_comments(per_board, moment=moment, hours=float(hours),
                                            header_parser=header_parser, bot_check=checks,
                                            owner_handle=owner_handle)
        if lane:
            asks, other = scope_lane_posts(asks, other, lane=lane, lane_board=lane_board)
            counts["asks"] = len(asks)
            counts["other"] = len(other)
        by_type: dict[str, int] = {}
        for row in asks:
            by_type[row["type"]] = by_type.get(row["type"], 0) + 1
        other_by_type: dict[str, int] = {}
        for row in other:
            other_by_type[row["type"]] = other_by_type.get(row["type"], 0) + 1
        counts["boards"] = len(refs)
        counts["by_type"] = dict(sorted(by_type.items()))
        workspace_reports.append({
            "name": workspace.get("name"),
            "repo": workspace.get("repo"),
            "boards": refs,
            "counts": counts,
            "asks": asks,
            "other": other,
            "asks_by_board": _count_by(asks, "board"),
            "asks_by_type": dict(sorted(by_type.items())),
            "other_by_board": _count_by(other, "board"),
            "other_by_type": dict(sorted(other_by_type.items())),
            "tasks": scope_task_buckets(task_buckets(workspace), lane=lane, project=project),
            "owner_waits": scope_owner_waits(workspace.get("waiting_on_owner") or [], project),
            "signals": [signal for signal in (workspace.get("signals") or [])
                        if signal.get("severity") == "urgent"
                        or signal.get("kind") == "owner-wait"],
        })

    pulls: list[dict[str, Any]] = []
    for spec in specs:
        repo = str(spec.get("repo") or "")
        if not repo:
            continue
        pulled = pull_by_repo.get(repo)
        if pulled is None:
            pulled = {"repo": repo, "path": None, "opened": [], "merged": [], "closed": [],
                      "scanned": 0, "skipped": "not supplied"}
        pulls.append(pulled)
        warnings.extend(f"{repo}: {err}" for err in pulled.get("errors") or [])

    lane_projects: set[str] = set()
    if lane:
        for workspace in inputs.workspaces:
            lane_projects |= scope_lane_projects(workspace, lane)
    known_projects = sorted({str(slug) for workspace in inputs.workspaces
                             for slug in (workspace.get("hierarchy") or {}).get("by_id") or {}})
    zoom = {"lane": lane, "lane_projects": sorted(lane_projects), "project": project,
            "projects": known_projects, "policies": policies}
    pulls = scope_pull_requests(pulls, **zoom)

    cards_by_repo = {str(pull.get("repo") or ""): merged_card_ids(pull) for pull in pulls}
    for workspace_report in workspace_reports:
        workspace_report["cards_merged"] = cards_by_repo.get(
            str(workspace_report.get("repo") or ""), [])
    cards_merged: list[str] = []
    for pull in pulls:
        for card in merged_card_ids(pull):
            if card not in cards_merged:
                cards_merged.append(card)

    dispatcher = scope_dispatcher(dispatcher, lane)
    #: Raised pack obligations (PK-9a), already routed by the caller. ``None``
    #: (the default) leaves the report exactly as before.
    pack_rows: list[dict[str, Any]] | None = None
    if pack_obligations is not None:
        pack_rows = [{"obligation_id": str(row.get("obligation_id") or ""),
                      "owner_role": str(row.get("owner_role") or ""),
                      "action": str(row.get("action") or ""),
                      "due_at": row.get("due_at"),
                      "overdue": bool(row.get("overdue"))}
                     for row in pack_obligations]
    open_pr_queue: dict[str, Any] | None = None
    if open_pulls is not None:
        selected = _zoomed_pulls(open_pulls, **zoom) if lane or project else list(open_pulls)
        open_pr_queue = classify_open_pr_queue(selected, now=moment,
                                              policies=policies,
                                              wip_limit=wip_limit,
                                              prior_snapshot=prior_open_queue)
    commits = commit_rollup(pulls)
    # A repo with no merges *and* no commits has stopped moving; one nobody read
    # is only ``unknown``. Both are named, because the difference is the point.
    silent = silent_repos(pulls, inputs.commits_by_repo or {})
    silent_names = [row["repo"] for row in silent if row["state"] == "silent"]
    unread_names = [row["repo"] for row in silent if row["state"] == "unknown"]
    if dispatcher.get("path") and not dispatcher.get("available"):
        # An absent or unreadable ledger is the loop's worst silent failure: no
        # lane is supervised at all, yet ``dispatcher_failing`` is empty. Name it
        # in ``warnings`` so "nothing to report" cannot be read as "nothing wrong".
        detail = "; ".join(str(err) for err in dispatcher.get("errors") or [])
        warnings.append(f"no supervisor record at {dispatcher['path']}"
                        + (f" ({detail})" if detail else ""))

    summary = {
        "window_hours": float(hours),
        "workspaces": len(workspace_reports),
        "boards": sum(row["counts"]["boards"] for row in workspace_reports),
        "comments_in_window": sum(row["counts"]["comments_in_window"]
                                  for row in workspace_reports),
        "asks": sum(row["counts"]["asks"] for row in workspace_reports),
        "other": sum(row["counts"]["other"] for row in workspace_reports),
        "tasks_created": sum(row["tasks"]["counts"]["created"] for row in workspace_reports),
        "tasks_started_or_updated": sum(row["tasks"]["counts"]["started_or_updated"]
                                        for row in workspace_reports),
        "tasks_completed": sum(row["tasks"]["counts"]["completed"] for row in workspace_reports),
        # The card ids the merged PR titles name — the evidence behind
        # ``tasks_completed``, which only counts rows a lane ticked.
        "cards_merged": cards_merged,
        "commits": commits["count"],
        "waiting_on_owner": sum(len(row["owner_waits"]) for row in workspace_reports),
        "urgent_signals": sum(1 for row in workspace_reports
                              for signal in row["signals"]
                              if signal.get("severity") == "urgent"),
        "prs_opened": sum(len(pull.get("opened") or []) for pull in pulls),
        "prs_merged": sum(len(pull.get("merged") or []) for pull in pulls),
        "prs_closed": sum(len(pull.get("closed") or []) for pull in pulls),
        "prs_scanned": sum(int(pull.get("scanned") or 0) for pull in pulls),
        "prs_skipped": bool(pulls) and all(pull.get("skipped") for pull in pulls),
        "dispatcher_lanes": (dispatcher.get("totals") or {}).get("lanes", 0),
        "dispatcher_available": bool(dispatcher.get("available")),
        "dispatcher_cost_usd": (dispatcher.get("totals") or {}).get("cost_usd", 0.0),
        "dispatcher_cost_known": bool((dispatcher.get("totals") or {})
                                      .get("cost_known", True)),
        "dispatcher_failing": list((dispatcher.get("totals") or {}).get("failing") or []),
        "silent_repos": silent_names,
        "unread_repos": unread_names,
    }
    return {
        "schema_version": SCHEMA_VERSION,
        "kind": "lead-digest",
        "as_of": _iso(moment),
        "window_hours": float(hours),
        "window_start": _iso(window_start),
        "scope": {"lane": lane, "project": project},
        "owner": owner_handle,
        "workspaces": workspace_reports,
        "pull_requests": pulls,
        "commits": commits,
        "silent_repos": silent,
        "dispatcher": dispatcher,
        "summary": summary,
        "open_pr_queue": open_pr_queue,
        "pack_obligations": pack_rows,
        "warnings": warnings,
    }


# --------------------------------------------------------------------------- #
# Markdown
# --------------------------------------------------------------------------- #
def _board_number(ref: str) -> str:
    match = _REPO_SLUG_RE.match(str(ref))
    return f"#{match.group(2)}" if match else str(ref or "")


def _ask_line(row: Mapping[str, Any]) -> str:
    reply = ""
    if row.get("reply_to"):
        tail = _REPLY_ID_RE.search(str(row["reply_to"]))
        reply = f" · ↳ `{tail.group(1) if tail else _collapse(row['reply_to'], 40)}`"
    return (f"- **{_board_number(str(row.get('board')))}** `{row.get('comment_id')}` · "
            f"{row.get('age_h')}h · **{row.get('type')}** · "
            f"{_collapse(row.get('from'), 48) or '?'} → {_collapse(row.get('to'), 48) or '—'}"
            f"{reply} — {row.get('summary') or '(no body)'}")


def _task_table(rows: Mapping[str, Mapping[str, int]], heading: str,
                limit: int | None = None) -> list[str]:
    items = sorted(rows.items(), key=lambda item: sum(item[1].values()), reverse=True)
    if limit is not None:
        items = items[:limit]
    lines = [f"| {heading} | Created | Started/Updated | Completed |", "|---|---|---|---|"]
    for name, counts in items:
        lines.append(f"| {name} | {counts.get('created', 0)} | "
                     f"{counts.get('started_or_updated', 0)} | {counts.get('completed', 0)} |")
    return lines


def _dispatcher_lines(dispatcher: Mapping[str, Any]) -> list[str]:
    if not dispatcher.get("available"):
        return [f"_(no supervisor record at `{dispatcher.get('path')}`)_"]
    supervisor = dispatcher.get("supervisor") or {}
    totals = dispatcher.get("totals") or {}
    unknown = [row for row in dispatcher.get("lanes") or [] if row.get("cost_usd") is None]
    total_cost = totals.get("cost_usd")
    total_text = "**unknown**" if total_cost is None else f"**${float(total_cost):.4f}**"
    lines = [
        f"- supervisor record updated **{supervisor.get('updated_at') or '—'}** · pid "
        f"`{supervisor.get('pid')}` · {totals.get('lanes', 0)} lanes · "
        f"{total_text} total · "
        f"{totals.get('turns', 0)} turns"
        + (f" · **{len(unknown)} lane(s) with unknown cost**" if unknown else ""),
    ]
    if totals.get("failing"):
        lines.append(f"- **failing lanes:** {', '.join(str(name) for name in totals['failing'])}")
    lines.extend(["", "| Lane | Exit | Turns | Cost USD | Last run | Board |",
                  "|---|---|---|---|---|---|"])
    for lane in dispatcher.get("lanes") or []:
        exit_code = lane.get("exit_code")
        mark = "—" if exit_code is None else str(exit_code)
        turns = lane.get("turns") if lane.get("turns") is not None else "—"
        cost = lane.get("cost_usd")
        cost_cell = "unknown" if cost is None else f"{float(cost):.4f}"
        lines.append(f"| {lane.get('lane')} | {mark} | {turns} | "
                     f"{cost_cell} | "
                     f"{lane.get('last_run_at') or '—'} | "
                     f"{_board_number(str(lane.get('board') or '')) or '—'} |")
    return lines


def _silent_repo_line(report: Mapping[str, Any]) -> str | None:
    """The digest's one silence line: what stopped moving, and what was never read."""
    rows = list(report.get("silent_repos") or [])
    silent = [row for row in rows if row.get("state") == "silent"]
    unread = [row for row in rows if row.get("state") == "unknown"]
    if not silent and not unread:
        return None
    if silent:
        line = ("- 🔴 SILENT repos: "
                + " · ".join(f"{row.get('repo')} = 0" for row in silent)
                + "  (merges + commits)")
    else:
        line = "- ✓ no silent repos in window"
    if unread:
        line += f"  · ? {len(unread)} unread"
    return line


def _queue_item_line(row: Mapping[str, Any]) -> str:
    marks: list[str] = []
    if row.get("draft"):
        marks.append("draft")
    if row.get("reason"):
        marks.append(str(row["reason"]))
    if row.get("merge_state") == UNKNOWN:
        marks.append("merge state unknown")
    if row.get("hold"):
        marks.append(f"hold:{row['hold']}")
    if row.get("superseded_by"):
        marks.append(f"superseded by {row['superseded_by']}")
    tail = f" · {', '.join(marks)}" if marks else ""
    line = (f"- `{row.get('repo')}#{row.get('number')}` · {row.get('age_h')}h · "
            f"base `{row.get('base_ref') or '?'}` · "
            f"{row.get('title') or '(no title)'}{tail}")
    if row.get("next_action"):
        line = f"{line} — {row['next_action']}"
    return line


def _open_queue_lines(queue: Mapping[str, Any], *, full_queue: bool) -> list[str]:
    """The standing open-PR queue: counts and WIP always, lists on request."""
    total = queue.get("total_open", 0)
    lines = [
        f"- **{total}** open · ready **{queue.get('ready_count', 0)}** · "
        f"needs-decision **{queue.get('needs_decision_count', 0)}** · "
        f"active **{queue.get('active_count', 0)}** · held **{queue.get('held_count', 0)}** · "
        f"superseded **{queue.get('superseded_count', 0)}**",
    ]
    if queue.get("merge_unread_count"):
        lines.append(f"- merge state **unread** on **{queue['merge_unread_count']}** — the "
                     "REST list endpoint answers `mergeable: null` for every open pull "
                     "request, so none of them is proven clean.")
    if queue.get("wip_exceeded"):
        lines.append(f"- **WIP limit exceeded:** {total} open pull requests > "
                     f"{queue.get('wip_limit')} — stop opening PRs and route the "
                     f"queue to its owners.")
    delta = queue.get("delta")
    if delta is not None:
        changed = delta.get("new_or_changed") or []
        resolved = delta.get("resolved") or []
        if changed:
            lines.append("- **new or changed:** "
                         + ", ".join(f"`{key}`" for key in changed))
        if resolved:
            lines.append("- **resolved:** " + ", ".join(f"`{key}`" for key in resolved))
        if not changed and not resolved:
            lines.append("- no change since the last snapshot")
    if full_queue:
        for heading, key in (("READY", "ready"), ("NEEDS-DECISION", "needs_decision"),
                             ("HELD", "held"), ("SUPERSEDED", "superseded")):
            rows = queue.get(key) or []
            if rows:
                lines.extend(["", f"**{heading}**", ""])
                lines.extend(_queue_item_line(row) for row in rows)
    return lines


def _pack_obligation_line(row: Mapping[str, Any]) -> str:
    """One raised pack obligation: its identity, its one owner and its clock."""
    line = (f"- `{row.get('obligation_id') or '?'}` → "
            f"**{row.get('owner_role') or '?'}** ({row.get('action') or '?'})")
    if row.get("due_at"):
        line += f" · due {row['due_at']}"
    if row.get("overdue"):
        line += " · **overdue**"
    return line


def format_lead_digest_markdown(report: Mapping[str, Any], *,
                                full_queue: bool = False) -> str:
    """Render the digest as the Lead's check-in briefing.

    The heading carries the zoom — ``organisation``, ``organisation /
    lane:<name>`` or ``organisation / project:<name>`` — so the Lead, a lane
    orchestrator and a project manager all read the same tool at three zoom
    levels. ``full_queue`` expands the standing open-PR queue into the full
    ``READY``/``NEEDS-DECISION`` lists (daily and Chairman check-ins); the
    default shows only counts, the WIP banner and the delta (three-hourly wakes).
    """
    summary = report.get("summary") or {}
    workspaces = report.get("workspaces") or []
    names = ", ".join(str(row.get("name")) for row in workspaces) or "—"
    scope = report.get("scope") or {}
    if scope.get("lane"):
        names = f"{names} / lane:{scope['lane']}"
    elif scope.get("project"):
        names = f"{names} / project:{scope['project']}"
    cost_cell = ("unknown" if summary.get("dispatcher_cost_usd") is None
                 else f"${float(summary['dispatcher_cost_usd']):.4f}")
    lines = [
        f"# Lead digest — {names}",
        "",
        f"_{report.get('as_of') or '—'} · window {report.get('window_hours')}h · "
        f"owner {report.get('owner') or '—'}_",
        "",
        "## Summary",
        "",
        f"- **{summary.get('asks', 0)}** asks · {summary.get('other', 0)} informational posts · "
        f"{summary.get('comments_in_window', 0)} comments in window",
        f"- tasks: **{summary.get('tasks_created', 0)}** created · "
        f"{summary.get('tasks_started_or_updated', 0)} started/updated · "
        f"**{summary.get('tasks_completed', 0)}** completed",
        f"- pulls: {summary.get('prs_opened', 0)} opened · "
        f"**{summary.get('prs_merged', 0)}** merged · {summary.get('prs_closed', 0)} closed · "
        f"{summary.get('commits', 0)} commits",
        f"- cards merged: {', '.join(summary.get('cards_merged') or []) or '—'}",
        f"- waiting on owner: **{summary.get('waiting_on_owner', 0)}** · "
        f"urgent signals: **{summary.get('urgent_signals', 0)}**",
        f"- dispatcher: {summary.get('dispatcher_lanes', 0)} lanes · "
        f"{cost_cell} · "
        f"failing {', '.join(summary.get('dispatcher_failing') or []) or '—'}"
        f"{'' if summary.get('dispatcher_available') else ' · **no ledger**'}",
        "",
    ]
    silent_line = _silent_repo_line(report)
    if silent_line:
        lines.insert(len(lines) - 1, silent_line)
    queue = report.get("open_pr_queue")
    if queue:
        lines.extend(["## Standing Open PR Queue", ""])
        lines.extend(_open_queue_lines(queue, full_queue=full_queue))
        lines.append("")
    pack_rows = report.get("pack_obligations")
    if pack_rows:
        lines.extend(["## Pack Obligations", ""])
        lines.extend(_pack_obligation_line(row) for row in pack_rows)
        lines.append("")
    for workspace in workspaces:
        lines.extend([f"## {workspace.get('name') or '(unnamed)'} — {workspace.get('repo') or '—'}",
                      ""])
        counts = workspace.get("counts") or {}
        lines.append(f"- boards: {', '.join(workspace.get('boards') or []) or '—'} · "
                     f"{counts.get('comments_in_window', 0)} comments in window · "
                     f"{counts.get('asks', 0)} asks")
        asks = workspace.get("asks") or []
        if asks:
            lines.extend(["", "### Asks", ""])
            lines.extend(_ask_line(row) for row in asks)
        tasks = workspace.get("tasks") or {}
        if tasks.get("by_lane"):
            lines.extend(["", "### Tasks by lane", ""])
            lines.extend(_task_table(tasks["by_lane"], "Lane"))
        if tasks.get("by_project"):
            lines.extend(["", "### Tasks by project", ""])
            lines.extend(_task_table(tasks["by_project"], "Project", limit=12))
        if workspace.get("cards_merged"):
            lines.extend(["", f"**Cards merged:** {', '.join(workspace['cards_merged'])}"])
        lines.append("")
    lines.extend(["## Dispatcher", ""])
    lines.extend(_dispatcher_lines(report.get("dispatcher") or {}))
    if report.get("warnings"):
        lines.extend(["", "## Warnings", ""])
        lines.extend(f"- {warning}" for warning in report["warnings"])
    return "\n".join(lines).rstrip() + "\n"
