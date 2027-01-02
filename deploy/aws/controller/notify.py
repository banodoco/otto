"""Slice 4: one durable, reconcilable alert route for the Otto controller.

``python -m deploy.aws.controller.notify drain`` is the only way an alert leaves
the controller host. An alert is *raised* when it is committed to the SQLite
outbox and *delivered* only when the one configured destination returns a
receipt for it (or a later lookup finds the message there). Nothing else is
delivery: an absent audience, a zero or unknown SNS subscriber count, a thrown
exception, a lost reply or an HTTP 200 without a message id all leave the alert
``queued`` and visible in :func:`health`.

Exactly one destination is configured with ``OTTO_NOTIFY_DESTINATION``:

``github``
    Redacted, key-marked incident comments on a **private** issue (the owner
    inbox) through a ``gh``-compatible command. Needs ``OTTO_NOTIFY_GITHUB_REPO``
    and ``OTTO_NOTIFY_GITHUB_ISSUE``; ``OTTO_NOTIFY_GH`` names the command
    (default ``gh``; the brokered wrapper on a controller host). Every comment
    carries the machine marker :data:`MACHINE_MARKER` so intake can exclude it.
    GitHub caps an issue at 2,500 comments, so the configured issue is only the
    *first* segment of one logical inbox: see :class:`Destination` for how the
    controller rolls to a successor issue before the cap and keeps one active
    pointer in its state directory.
``sns``
    A private SNS topic (``OTTO_NOTIFY_SNS_TOPIC_ARN``). Publishing is refused
    unless the topic has at least one *confirmed* subscriber.
``discord``
    A Discord webhook (``OTTO_NOTIFY_DISCORD_WEBHOOK_URL``).

Unset or unknown means ``unconfigured``: alerts stay queued, never dropped.

State lives in ``$OTTO_CONTROLLER_STATE_DIR`` (default: the directory of the
controller config's ``ledger``). The outbox is disposable cache, not authority:
the caller's journal is, so a caller re-:func:`enqueue`\\ s any id for which
:func:`delivered` is false; the destination-side ``key:<id>`` marker keeps that
from posting twice when the message is already there.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sqlite3
import subprocess
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

__all__ = [
    "MACHINE_MARKER", "NotifyRefused", "Outbox", "Dispatcher", "GithubTransport",
    "SnsTransport", "DiscordWebhookTransport", "Destination", "build_transport", "enqueue",
    "delivered", "status", "health", "drain", "redact", "resolve_state_dir", "main",
]

OUTBOX_NAME = "alert-outbox.sqlite3"
STATE_DIR_ENV = "OTTO_CONTROLLER_STATE_DIR"
DESTINATION_ENV = "OTTO_NOTIFY_DESTINATION"

#: The machine marker every GitHub incident comment starts with. Intake must
#: exclude any comment that carries it; it is also what the key lookup reads.
MACHINE_MARKER = "<!-- otto-controller-alert"

CONFIRMED = "confirmed"
REJECTED = "rejected"        # the destination answered "no": nothing was posted
UNCONFIRMED = "unconfirmed"  # the reply was lost: it may or may not have landed
INFLIGHT = "inflight"        # written before the send; a crash leaves it here
ABSENT = "absent"            # a lookup proved an unconfirmed send never landed
FOUND = "found"              # a lookup found the alert already delivered

#: Sends one destination may receive for one alert while an earlier send is
#: unconfirmed and cannot be looked up: a lost reply costs at most one labelled
#: duplicate, never a loop.
MAX_BLIND_SENDS = 2
LEASE_SECONDS = 180
BACKOFF_BASE_SECONDS = 30.0
BACKOFF_CAP_SECONDS = 3600.0
STUCK_AFTER_SECONDS = 600.0
DRAIN_BUDGET_SECONDS = 60.0
DRAIN_LIMIT = 25
CALL_TIMEOUT_SECONDS = 20.0
READINESS_TTL_SECONDS = 600.0

#: GitHub refuses the 2,501st comment on an issue. The controller rolls to a
#: successor issue at :data:`ROLLOVER_COMMENTS`, leaving ~100 comments of headroom
#: for cross-links and for writers that race the rotation.
GITHUB_COMMENT_CAP = 2500
ROLLOVER_COMMENTS = 2400
ROTATION_LEASE_SECONDS = 120.0
#: How many of the newest issues are searched for an already-created successor.
SUCCESSOR_SEARCH_LIMIT = 100
_LIMIT_WORDING = re.compile(
    r"(?is)(comments?\b.{0,60}\b(limit|maximum|too many)|\b(limit|maximum|too many)\b.{0,60}\bcomments?)")

_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:@/=+-]{0,159}$")
_SEVERITIES = ("urgent", "warn", "info")
_REDACTIONS = (
    (re.compile(r"https://(?:ptb\.|canary\.)?discord(?:app)?\.com/api/webhooks/\S+"), "[webhook]"),
    (re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})\b"), "[token]"),
    (re.compile(r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b"), "[aws-key]"),
    (re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b"), "[token]"),
    (re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}\b"), "[token]"),
    (re.compile(r"(?i)\b(bearer|authorization:?|token|secret|password|passwd|api[_-]?key)(\s*[=:]\s*|\s+)[^\s\"',;]{6,}"),
     r"\1\2[redacted]"),
)


class NotifyRefused(ValueError):
    """The alert or its destination is not usable; nothing was recorded or sent."""


def redact(text: Any) -> str:
    """``text`` with credential-shaped substrings replaced; never raises."""
    value = str(text if text is not None else "")
    for pattern, replacement in _REDACTIONS:
        value = pattern.sub(replacement, value)
    return value


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _epoch() -> float:
    return time.time()


def resolve_state_dir(explicit: str | os.PathLike[str] | None = None) -> Path:
    """The controller state directory, or :class:`NotifyRefused` when unbound."""
    if explicit:
        return Path(explicit)
    env = os.environ.get(STATE_DIR_ENV)
    if env:
        return Path(env)
    try:
        from otto.controller.config import load_controller_config
        ledger = load_controller_config().get("ledger")
    except Exception as exc:  # noqa: BLE001 - a bad config is a refusal, not a crash
        raise NotifyRefused(f"controller config unreadable: {exc}") from exc
    if ledger:
        return Path(str(ledger)).expanduser().parent
    raise NotifyRefused(f"no state directory: set {STATE_DIR_ENV}")


# --------------------------------------------------------------------------- #
# rendering
# --------------------------------------------------------------------------- #
def key_marker(key: str) -> str:
    return f"key:{key}"


def github_body(alert: Mapping[str, Any]) -> str:
    severity = str(alert.get("severity") or "info")
    lines = [f"{MACHINE_MARKER} {key_marker(alert['key'])} -->",
             f"**[{severity.upper()}] {alert.get('title') or ''}**", "",
             str(alert.get("body") or "")]
    if alert.get("source"):
        lines += ["", f"source: `{alert['source']}`"]
    if alert.get("source_url"):
        lines.append(f"url: {alert['source_url']}")
    return "\n".join(lines)[:60000]


def text_message(alert: Mapping[str, Any]) -> tuple[str, str]:
    severity = str(alert.get("severity") or "info").upper()
    subject = f"[{severity}] {alert.get('title') or 'otto-controller alert'}"
    subject = "".join(ch if 32 <= ord(ch) < 127 else " " for ch in subject)[:100].strip()
    lines = [str(alert.get("body") or "").strip()]
    if alert.get("source"):
        lines.append(f"source: {alert['source']}")
    if alert.get("source_url"):
        lines.append(f"url: {alert['source_url']}")
    lines.append(key_marker(alert["key"]))
    return subject or "otto-controller alert", "\n".join(line for line in lines if line)[:200000]


# --------------------------------------------------------------------------- #
# transports
# --------------------------------------------------------------------------- #
@dataclass
class SendResult:
    outcome: str
    remote_id: str = ""
    detail: str = ""
    retry_after: float = 0.0


@dataclass
class Lookup:
    status: str  # "found" | "absent" | "unknown"
    remote_id: str = ""
    detail: str = ""


class Transport:
    name = "transport"

    def readiness(self) -> str:
        """Why a send could reach nobody, or ``""`` when an audience is verified."""
        return ""

    def send(self, alert: Mapping[str, Any]) -> SendResult:  # pragma: no cover - interface
        raise NotImplementedError

    def find(self, alert: Mapping[str, Any], since: float | None = None) -> Lookup:
        return Lookup("unknown", detail=f"{self.name} cannot list delivered alerts")


def _run(runner: Callable[..., Any], argv: Sequence[str], timeout: float, stdin: str | None = None):
    return runner(list(argv), capture_output=True, text=True, check=False, timeout=timeout,
                  input=stdin)


class Destination:
    """The durable active pointer of one logical GitHub inbox, in the outbox database.

    An inbox is the configured ``(repo, issue)`` plus every successor issue rolled
    to from it. Three facts live in SQLite, each changed in one transaction:

    * ``segments``: the ordered successors, so the active issue is the last one and
      every reader/finder can walk the whole chain;
    * ``rotations``: one row per *predecessor*, created with ``INSERT`` under
      ``BEGIN IMMEDIATE`` so the first rotator wins the compare-and-set and any
      concurrent rotator sees ``held`` (or ``done``) instead of creating a second
      successor; a lease lets a crashed winner be recovered, and recovery first
      looks for the already-created successor by its creation marker.
    """

    def __init__(self, directory: str | os.PathLike[str], repo: str, genesis: int):
        self.path = Path(directory) / OUTBOX_NAME
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.repo, self.genesis = repo, int(genesis)
        c = self._connect()
        try:
            if c.execute("PRAGMA journal_mode").fetchone()[0] != "wal":
                try:
                    c.execute("PRAGMA journal_mode=WAL")
                except sqlite3.OperationalError:
                    pass  # a concurrent first opener is switching it; the mode is not ours to insist on
            c.execute("""CREATE TABLE IF NOT EXISTS segments (
                repo TEXT NOT NULL, genesis INTEGER NOT NULL, seq INTEGER NOT NULL, issue INTEGER NOT NULL,
                created_at TEXT NOT NULL, PRIMARY KEY (repo, genesis, seq), UNIQUE (repo, genesis, issue))""")
            c.execute("""CREATE TABLE IF NOT EXISTS rotations (
                repo TEXT NOT NULL, genesis INTEGER NOT NULL, predecessor INTEGER NOT NULL,
                state TEXT NOT NULL, successor INTEGER, lease_until REAL NOT NULL,
                PRIMARY KEY (repo, genesis, predecessor))""")
        finally:
            c.close()

    def _connect(self) -> sqlite3.Connection:
        c = sqlite3.connect(self.path, timeout=30, isolation_level=None)
        c.execute("PRAGMA busy_timeout=30000")
        c.execute("PRAGMA synchronous=FULL")
        return c

    def chain(self) -> list[int]:
        """Every issue of this inbox, oldest first; the last is the active one."""
        c = self._connect()
        try:
            rows = c.execute("SELECT issue FROM segments WHERE repo = ? AND genesis = ? ORDER BY seq",
                             (self.repo, self.genesis)).fetchall()
        finally:
            c.close()
        return [self.genesis, *(r[0] for r in rows)]

    def claim(self, predecessor: int) -> tuple[str, int | None]:
        """``("won"|"recovered", None)`` to create, ``("held", None)`` or ``("done", successor)``."""
        now = _epoch()
        c = self._connect()
        try:
            c.execute("BEGIN IMMEDIATE")
            try:
                row = c.execute("SELECT state, successor, lease_until FROM rotations WHERE repo = ?"
                                " AND genesis = ? AND predecessor = ?",
                                (self.repo, self.genesis, predecessor)).fetchone()
                if row is None:
                    c.execute("INSERT INTO rotations (repo, genesis, predecessor, state, lease_until)"
                              " VALUES (?, ?, ?, 'creating', ?)",
                              (self.repo, self.genesis, predecessor, now + ROTATION_LEASE_SECONDS))
                    verdict = ("won", None)
                elif row[0] == "created":
                    verdict = ("done", row[1])
                elif row[2] < now:
                    c.execute("UPDATE rotations SET lease_until = ? WHERE repo = ? AND genesis = ?"
                              " AND predecessor = ?",
                              (now + ROTATION_LEASE_SECONDS, self.repo, self.genesis, predecessor))
                    verdict = ("recovered", None)
                else:
                    verdict = ("held", None)
                c.execute("COMMIT")
            except BaseException:
                c.execute("ROLLBACK")
                raise
        finally:
            c.close()
        return verdict

    def complete(self, predecessor: int, successor: int) -> None:
        """Make ``successor`` the active issue, once, atomically with closing the rotation."""
        c = self._connect()
        try:
            c.execute("BEGIN IMMEDIATE")
            try:
                seq = c.execute("SELECT COALESCE(MAX(seq), 0) + 1 FROM segments WHERE repo = ? AND genesis = ?",
                                (self.repo, self.genesis)).fetchone()[0]
                c.execute("INSERT OR IGNORE INTO segments (repo, genesis, seq, issue, created_at)"
                          " VALUES (?, ?, ?, ?, ?)", (self.repo, self.genesis, seq, successor, utc_now()))
                c.execute("UPDATE rotations SET state = 'created', successor = ? WHERE repo = ?"
                          " AND genesis = ? AND predecessor = ?",
                          (successor, self.repo, self.genesis, predecessor))
                c.execute("COMMIT")
            except BaseException:
                c.execute("ROLLBACK")
                raise
        finally:
            c.close()


class GithubTransport(Transport):
    """Marker-keyed incident comments on one private inbox, through a ``gh`` command.

    Given a ``state_dir`` the inbox rolls to a successor issue in the same private
    repository before GitHub's comment cap (see :class:`Destination`); without one
    it posts to the single configured issue only.
    """

    name = "github"
    _COMMENT_URL = re.compile(r"https?://\S+#issuecomment-\d+")
    _PART = re.compile(r"\s+-\s+part\s+\d+$")

    def __init__(self, repo: str, issue: int | str, *, gh: Sequence[str] = ("gh",),
                 runner: Callable[..., Any] | None = None, timeout: float = CALL_TIMEOUT_SECONDS,
                 state_dir: str | os.PathLike[str] | None = None):
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9_.-]+", str(repo)):
            raise NotifyRefused(f"OTTO_NOTIFY_GITHUB_REPO must be owner/name, not {repo!r}")
        if not str(issue).isdigit() or int(issue) < 1:
            raise NotifyRefused(f"OTTO_NOTIFY_GITHUB_ISSUE must be a positive integer, not {issue!r}")
        self.repo, self.issue = str(repo), int(issue)
        self.gh = list(gh)
        self._runner = runner or subprocess.run
        self.timeout = timeout
        self._ready: tuple[float, str] | None = None
        self.destination = Destination(state_dir, self.repo, self.issue) if state_dir else None

    @property
    def active_issue(self) -> int:
        """The issue new alerts are posted to: the last segment of the inbox."""
        return self._chain()[-1]

    def _chain(self) -> list[int]:
        return self.destination.chain() if self.destination else [self.issue]

    def readiness(self) -> str:
        now = _epoch()
        if self._ready and now - self._ready[0] < READINESS_TTL_SECONDS:
            return self._ready[1]
        try:
            proc = _run(self._runner, [*self.gh, "api", f"repos/{self.repo}", "--jq", ".private"],
                        self.timeout)
            if proc.returncode != 0:
                reason = f"destination repository unreadable: {(proc.stderr or '').strip()[:200]}"
            elif (proc.stdout or "").strip() != "true":
                reason = f"{self.repo} is not a verified private repository; refusing to post incidents"
            else:
                reason = ""
        except (subprocess.TimeoutExpired, OSError) as exc:
            reason = f"destination repository unreadable: {type(exc).__name__}"
        if not reason:  # only a verified answer is cached; a failure is asked again
            self._ready = (now, reason)
        return reason

    # -- the inbox's segments ---------------------------------------------
    def _issue_facts(self, issue: int) -> dict | None:
        """``{"comments": n, "title": t}`` for ``issue``, or ``None`` when it cannot be read."""
        try:
            proc = _run(self._runner, [*self.gh, "api", f"repos/{self.repo}/issues/{issue}", "--jq",
                                       "{comments: .comments, title: .title}"], self.timeout)
            if proc.returncode != 0:
                return None
            facts = json.loads(proc.stdout or "")
        except (subprocess.TimeoutExpired, OSError, ValueError):
            return None
        if isinstance(facts, dict) and isinstance(facts.get("comments"), int) \
                and not isinstance(facts["comments"], bool):
            return facts
        return None

    def _successor_marker(self, predecessor: int) -> str:
        return f"{MACHINE_MARKER}-successor from={self.repo}#{predecessor} genesis={self.issue} -->"

    def _discover_successor(self, predecessor: int) -> int | None:
        """The successor already created for ``predecessor`` (a lost reply, a crashed winner)."""
        marker = self._successor_marker(predecessor)
        argv = [*self.gh, "api", f"repos/{self.repo}/issues?state=all&sort=created&direction=desc"
                f"&per_page={SUCCESSOR_SEARCH_LIMIT}", "--jq",
                ".[] | select(.pull_request == null) | {number: .number, body: .body}"]
        try:
            proc = _run(self._runner, argv, self.timeout)
        except (subprocess.TimeoutExpired, OSError):
            return None
        if proc.returncode != 0:
            return None
        found = []
        for line in (proc.stdout or "").splitlines():
            try:
                issue = json.loads(line)
            except ValueError:
                return None
            if isinstance(issue, dict) and marker in str(issue.get("body") or "") \
                    and isinstance(issue.get("number"), int):
                found.append(issue["number"])
        return min(found) if found else None

    def _create_successor(self, predecessor: int, facts: Mapping[str, Any] | None) -> int | None:
        base = self._PART.sub("", str((facts or {}).get("title") or "Otto controller alerts"))
        title = f"{base} - part {len(self._chain()) + 1}"
        body = (f"{self._successor_marker(predecessor)}\n"
                f"Continues #{predecessor}: GitHub caps an issue at {GITHUB_COMMENT_CAP} comments, so the "
                f"controller's alert inbox moved here. Alerts are posted to the newest part.")
        argv = [*self.gh, "api", f"repos/{self.repo}/issues", "-f", f"title={title}", "-f", f"body={body}",
                "--jq", ".number"]
        try:
            proc = _run(self._runner, argv, self.timeout)
        except (subprocess.TimeoutExpired, OSError):
            return None  # the reply may be lost: the caller looks the marker up
        text = (proc.stdout or "").strip()
        return int(text) if proc.returncode == 0 and text.isdigit() else None

    def _link_predecessor(self, predecessor: int, successor: int, comments: int | None) -> None:
        """While the old issue has headroom, point it at its successor, once."""
        if comments is None or comments >= GITHUB_COMMENT_CAP - 1:
            return  # a full issue is not written again; the pointer and the successor's back-link remain
        marker = f"{MACHINE_MARKER}-link to={self.repo}#{successor} -->"
        if self._comment_listing(predecessor, lambda body: marker in body) is not False:
            return
        body = f"{marker}\nAlerts continue in #{successor}."
        try:
            _run(self._runner, [*self.gh, "issue", "comment", str(predecessor), "--repo", self.repo,
                                "--body-file", "-"], self.timeout, stdin=body)
        except (subprocess.TimeoutExpired, OSError):
            pass  # a cross-link is a convenience, never delivery

    def _rotate(self, predecessor: int, facts: Mapping[str, Any] | None) -> int | None:
        """Roll the inbox past ``predecessor``; the new active issue, or ``None`` if not possible now.

        Idempotent and race-safe: the SQLite claim admits one creator, a lost
        create reply is recovered by the creation marker, and whatever issue is
        active when the claim is taken is never rotated twice.
        """
        if self.destination is None:
            return None
        active = self.active_issue
        if active != predecessor:
            return active  # another rotator already moved the pointer
        verdict, done = self.destination.claim(predecessor)
        if verdict == "done":
            return done if done and done != predecessor else self.active_issue
        if verdict == "held":
            return None
        successor = self._discover_successor(predecessor)
        created = successor is None
        if created:
            successor = self._create_successor(predecessor, facts)
            if successor is None:  # create failed or its reply was lost: it may exist
                successor = self._discover_successor(predecessor)
        if successor is None:
            return None
        self.destination.complete(predecessor, successor)
        if created:
            self._link_predecessor(predecessor, successor, (facts or {}).get("comments"))
        return self.active_issue

    # -- sending and finding ----------------------------------------------
    def _post(self, issue: int, alert: Mapping[str, Any]) -> SendResult:
        argv = [*self.gh, "issue", "comment", str(issue), "--repo", self.repo, "--body-file", "-"]
        try:
            proc = _run(self._runner, argv, self.timeout, stdin=github_body(alert))
        except subprocess.TimeoutExpired:
            return SendResult(UNCONFIRMED, detail="comment command timed out")
        except OSError as exc:
            return SendResult(REJECTED, detail=f"{type(exc).__name__}: {exc}")
        if proc.returncode != 0:
            return SendResult(REJECTED, detail=redact((proc.stderr or "").strip())[:300] or "comment failed")
        match = self._COMMENT_URL.search(proc.stdout or "")
        if not match:
            return SendResult(UNCONFIRMED, detail="comment command printed no comment URL")
        return SendResult(CONFIRMED, remote_id=match.group(0))

    def send(self, alert: Mapping[str, Any]) -> SendResult:
        active = self.active_issue
        facts = self._issue_facts(active) if self.destination else None
        count = facts["comments"] if facts else None
        if count is not None and count >= ROLLOVER_COMMENTS:
            moved = self._rotate(active, facts)
            if moved is not None:
                active = moved
            elif count >= GITHUB_COMMENT_CAP - 1:
                return SendResult(REJECTED, detail=f"#{active} is full and its successor is not ready")
        result = self._post(active, alert)
        if result.outcome == REJECTED and self.destination is not None and (
                _LIMIT_WORDING.search(result.detail)
                or (count is None and "validation failed" in result.detail.lower())):
            moved = self._rotate(active, facts or self._issue_facts(active))
            if moved is None or moved == active:
                return result
            # A rejection means it was not posted, but never trust one lookup
            # less than the chain: settle by the alert's own marker first.
            lookup = self.find(alert)
            if lookup.status == "found":
                return SendResult(CONFIRMED, remote_id=lookup.remote_id)
            if lookup.status == "unknown":
                return SendResult(UNCONFIRMED, detail="alert not yet reconciled after rollover")
            return self._post(moved, alert)
        return result

    def _comment_listing(self, issue: int, wanted: Callable[[str], bool]) -> str | bool | None:
        """The first comment URL of ``issue`` whose body ``wanted`` accepts; ``False`` if none; ``None`` unknown."""
        argv = [*self.gh, "api", f"repos/{self.repo}/issues/{issue}/comments", "--paginate",
                "--jq", ".[] | {id: .id, html_url: .html_url, body: .body}"]
        try:
            proc = _run(self._runner, argv, self.timeout)
        except (subprocess.TimeoutExpired, OSError):
            return None
        if proc.returncode != 0:
            return None
        for line in (proc.stdout or "").splitlines():
            try:
                comment = json.loads(line)
            except ValueError:
                return None
            if isinstance(comment, dict) and wanted(str(comment.get("body") or "")):
                return str(comment.get("html_url") or comment.get("id") or "") or True
        return False

    def find(self, alert: Mapping[str, Any], since: float | None = None) -> Lookup:
        """Look for the alert's marker in every segment of the inbox, newest first."""
        marker = f"{MACHINE_MARKER} {key_marker(alert['key'])} -->"
        unknown = False
        for issue in reversed(self._chain()):
            hit = self._comment_listing(issue, lambda body: marker in body)
            if hit is None:
                unknown = True
            elif hit is not False:
                return Lookup("found", remote_id=str(hit))
        return Lookup("unknown", detail="comment listing unreadable") if unknown else Lookup("absent")


class SnsTransport(Transport):
    """Publishes to a private topic; refuses unless a subscriber is confirmed."""

    name = "sns"
    _LOST_REPLY = ("Read timeout", "ReadTimeout", "timed out", "Connection was closed")

    def __init__(self, topic_arn: str, *, aws_bin: str = "aws",
                 runner: Callable[..., Any] | None = None, timeout: float = CALL_TIMEOUT_SECONDS):
        if not re.fullmatch(r"arn:aws[a-z-]*:sns:[a-z0-9-]+:\d{12}:[A-Za-z0-9_-]+", topic_arn or ""):
            raise NotifyRefused("OTTO_NOTIFY_SNS_TOPIC_ARN is not an SNS topic ARN")
        self.topic_arn, self.aws_bin = topic_arn, aws_bin
        self._runner = runner or subprocess.run
        self.timeout = timeout
        self._region = ["--region", topic_arn.split(":")[3]]
        self._verified: float | None = None

    def readiness(self) -> str:
        now = _epoch()
        if self._verified is not None and now - self._verified < READINESS_TTL_SECONDS:
            return ""
        reason = self._read_audience()
        if not reason:  # only a verified audience is cached; a failure is asked again
            self._verified = now
        return reason

    def _read_audience(self) -> str:
        argv = [self.aws_bin, "sns", "get-topic-attributes", "--topic-arn", self.topic_arn,
                "--output", "json", *self._region]
        try:
            proc = _run(self._runner, argv, self.timeout)
            if proc.returncode != 0:
                return f"SNS topic subscriptions cannot be read: {redact((proc.stderr or '').strip())[:200]}"
            attributes = json.loads(proc.stdout or "{}").get("Attributes") or {}
            confirmed = int(attributes.get("SubscriptionsConfirmed", 0))
            pending = int(attributes.get("SubscriptionsPending", 0))
        except (subprocess.TimeoutExpired, OSError, ValueError, TypeError) as exc:
            return f"SNS topic subscriptions cannot be read: {type(exc).__name__}"
        if confirmed < 1:
            return (f"SNS topic has no confirmed subscriber ({pending} pending): "
                    "a publish would be accepted by AWS and delivered to nobody")
        return ""

    def send(self, alert: Mapping[str, Any]) -> SendResult:
        subject, message = text_message(alert)
        argv = [self.aws_bin, "sns", "publish", "--topic-arn", self.topic_arn, "--subject", subject,
                "--message", message, "--output", "json", *self._region]
        try:
            proc = _run(self._runner, argv, self.timeout)
        except subprocess.TimeoutExpired:
            return SendResult(UNCONFIRMED, detail="aws sns publish timed out")
        except OSError as exc:
            return SendResult(REJECTED, detail=f"{type(exc).__name__}: {exc}")
        stderr = redact((proc.stderr or "").strip())
        if proc.returncode != 0:
            outcome = UNCONFIRMED if any(t in stderr for t in self._LOST_REPLY) else REJECTED
            return SendResult(outcome, detail=stderr[:300])
        try:
            message_id = str(json.loads(proc.stdout or "{}").get("MessageId") or "")
        except ValueError:
            message_id = ""
        if not message_id:
            return SendResult(UNCONFIRMED, detail="aws sns publish returned no MessageId")
        return SendResult(CONFIRMED, remote_id=message_id)


class DiscordWebhookTransport(Transport):
    """A Discord webhook with ``?wait=true`` so the reply carries the message id."""

    name = "discord"

    def __init__(self, url: str, *, opener: Callable[..., Any] | None = None,
                 timeout: float = 10.0):
        if not str(url).startswith("https://"):
            raise NotifyRefused("OTTO_NOTIFY_DISCORD_WEBHOOK_URL must be an https URL")
        self.url = url
        self._opener = opener or urllib.request.urlopen
        self.timeout = timeout

    def send(self, alert: Mapping[str, Any]) -> SendResult:
        subject, message = text_message(alert)
        payload = {"username": "Otto controller", "content": f"{subject}\n{message}"[:1900]}
        url = self.url + ("&" if "?" in self.url else "?") + "wait=true"
        request = urllib.request.Request(
            url, data=json.dumps(payload).encode("utf-8"), method="POST",
            headers={"Content-Type": "application/json", "User-Agent": "otto-controller/1"})
        try:
            with self._opener(request, timeout=self.timeout) as response:
                status = int(getattr(response, "status", None) or getattr(response, "code", 200))
                raw = response.read() or b""
        except urllib.error.HTTPError as exc:
            if exc.code == 429:
                try:
                    wait = float(exc.headers.get("Retry-After") or 0)
                except (TypeError, ValueError, AttributeError):
                    wait = 0.0
                return SendResult(REJECTED, detail="HTTP 429", retry_after=wait)
            return SendResult(REJECTED if exc.code < 500 else UNCONFIRMED, detail=f"HTTP {exc.code}")
        except Exception as exc:  # noqa: BLE001 - a lost reply is unknown, never delivery
            return SendResult(UNCONFIRMED, detail=type(exc).__name__)
        try:
            message_id = str(json.loads(raw.decode("utf-8")).get("id") or "")
        except (ValueError, AttributeError):
            message_id = ""
        if not message_id:
            return SendResult(UNCONFIRMED, detail=f"HTTP {status} without a message id")
        return SendResult(CONFIRMED, remote_id=message_id)


def _secret(env_name: str) -> str:
    value = os.environ.get(env_name, "").strip()
    if value:
        return value
    path = os.environ.get(env_name + "_FILE", "").strip()
    if path:
        try:
            return Path(path).expanduser().read_text(encoding="utf-8").strip()
        except OSError:
            return ""
    return ""


def build_transport(env: Mapping[str, str] | None = None, *,
                    state_dir: str | os.PathLike[str] | None = None) -> Transport | None:
    """The one configured destination, or ``None`` (``unconfigured``).

    ``state_dir`` is where a GitHub inbox keeps its active-issue pointer.
    """
    env = os.environ if env is None else env
    kind = (env.get(DESTINATION_ENV) or "").strip().lower()
    if kind == "github":
        gh = (env.get("OTTO_NOTIFY_GH") or "gh").split()
        return GithubTransport(env.get("OTTO_NOTIFY_GITHUB_REPO", ""),
                               env.get("OTTO_NOTIFY_GITHUB_ISSUE", ""), gh=gh, state_dir=state_dir)
    if kind == "sns":
        return SnsTransport(env.get("OTTO_NOTIFY_SNS_TOPIC_ARN", ""),
                            aws_bin=env.get("OTTO_NOTIFY_AWS") or "aws")
    if kind == "discord":
        url = _secret("OTTO_NOTIFY_DISCORD_WEBHOOK_URL")
        return DiscordWebhookTransport(url) if url else None
    return None


# --------------------------------------------------------------------------- #
# the outbox
# --------------------------------------------------------------------------- #
def _iso_from_epoch(value: float | None) -> str | None:
    return None if value is None else datetime.fromtimestamp(value, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Outbox:
    """SQLite outbox; every mutation is one committed transaction."""

    def __init__(self, directory: str | os.PathLike[str]):
        self.path = Path(directory) / OUTBOX_NAME
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as c:
            c.execute("PRAGMA journal_mode=WAL")
            c.execute("""CREATE TABLE IF NOT EXISTS alerts (
                key TEXT PRIMARY KEY, logical_sha256 TEXT NOT NULL, kind TEXT NOT NULL,
                source TEXT NOT NULL, title TEXT NOT NULL, body TEXT NOT NULL,
                severity TEXT NOT NULL, source_url TEXT NOT NULL, status TEXT NOT NULL,
                passes INTEGER NOT NULL DEFAULT 0, next_attempt_at REAL NOT NULL,
                lease_until REAL NOT NULL DEFAULT 0, delivered_via TEXT NOT NULL DEFAULT '',
                remote_id TEXT NOT NULL DEFAULT '', reconciled INTEGER NOT NULL DEFAULT 0,
                possible_duplicate INTEGER NOT NULL DEFAULT 0, last_error TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL, created_epoch REAL NOT NULL, delivered_at TEXT NOT NULL DEFAULT '')""")
            c.execute("""CREATE TABLE IF NOT EXISTS attempts (
                id INTEGER PRIMARY KEY AUTOINCREMENT, key TEXT NOT NULL, transport TEXT NOT NULL,
                outcome TEXT NOT NULL, remote_id TEXT NOT NULL DEFAULT '', detail TEXT NOT NULL DEFAULT '',
                at TEXT NOT NULL, at_epoch REAL NOT NULL)""")
            c.execute("CREATE INDEX IF NOT EXISTS attempts_key ON attempts (key)")

    def _connect(self) -> sqlite3.Connection:
        c = sqlite3.connect(self.path, timeout=30)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA busy_timeout=30000")
        c.execute("PRAGMA synchronous=FULL")
        return c

    @staticmethod
    def _row(row: sqlite3.Row | None) -> dict | None:
        if row is None:
            return None
        data = {name: row[name] for name in row.keys()}
        data["reconciled"] = bool(data["reconciled"])
        data["possible_duplicate"] = bool(data["possible_duplicate"])
        return data

    def get(self, key: str) -> dict | None:
        c = self._connect()
        try:
            return self._row(c.execute("SELECT * FROM alerts WHERE key = ?", (key,)).fetchone())
        finally:
            c.close()

    def enqueue(self, alert: Mapping[str, Any]) -> dict:
        """Record ``alert`` once; the first writer wins and ``created`` says who."""
        now = _epoch()
        fields = [alert[k] for k in ("kind", "source", "title", "body", "severity", "source_url")]
        sha = hashlib.sha256(json.dumps(fields).encode("utf-8")).hexdigest()
        c = self._connect()
        try:
            with c:
                cursor = c.execute(
                    "INSERT OR IGNORE INTO alerts (key, logical_sha256, kind, source, title, body,"
                    " severity, source_url, status, next_attempt_at, created_at, created_epoch)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'queued', ?, ?, ?)",
                    (alert["key"], sha, *fields, now, utc_now(), now))
            row = self._row(c.execute("SELECT * FROM alerts WHERE key = ?", (alert["key"],)).fetchone())
        finally:
            c.close()
        return {"created": cursor.rowcount == 1, "conflict": row["logical_sha256"] != sha, "row": row}

    def claim(self, key: str, *, lease_seconds: float = LEASE_SECONDS, force: bool = False) -> bool:
        now = _epoch()
        due = "" if force else "AND next_attempt_at <= :now"
        c = self._connect()
        try:
            with c:
                cursor = c.execute(
                    f"UPDATE alerts SET lease_until = :lease WHERE key = :key AND status = 'queued'"
                    f" AND lease_until < :now {due}",
                    {"lease": now + lease_seconds, "key": key, "now": now})
        finally:
            c.close()
        return cursor.rowcount == 1

    def due(self, limit: int = DRAIN_LIMIT) -> list[dict]:
        now = _epoch()
        c = self._connect()
        try:
            rows = c.execute(
                "SELECT * FROM alerts WHERE status = 'queued' AND next_attempt_at <= ? AND lease_until < ?"
                " ORDER BY created_epoch, rowid LIMIT ?", (now, now, limit)).fetchall()
        finally:
            c.close()
        return [self._row(r) for r in rows]

    def undelivered(self) -> list[dict]:
        c = self._connect()
        try:
            rows = c.execute("SELECT * FROM alerts WHERE status != 'delivered' ORDER BY created_epoch").fetchall()
        finally:
            c.close()
        return [self._row(r) for r in rows]

    def attempts(self, key: str) -> list[dict]:
        c = self._connect()
        try:
            rows = c.execute("SELECT * FROM attempts WHERE key = ? ORDER BY id", (key,)).fetchall()
        finally:
            c.close()
        return [{n: r[n] for n in r.keys()} for r in rows]

    def begin_attempt(self, key: str, transport: str) -> int:
        """Written *before* the send, so a crash leaves a trace that it may have landed."""
        c = self._connect()
        try:
            with c:
                cursor = c.execute(
                    "INSERT INTO attempts (key, transport, outcome, at, at_epoch) VALUES (?, ?, ?, ?, ?)",
                    (key, transport, INFLIGHT, utc_now(), _epoch()))
            return int(cursor.lastrowid)
        finally:
            c.close()

    def finish_attempt(self, attempt_id: int, outcome: str, remote_id: str = "", detail: str = "") -> None:
        c = self._connect()
        try:
            with c:
                c.execute("UPDATE attempts SET outcome = ?, remote_id = ?, detail = ? WHERE id = ?",
                          (outcome, remote_id, redact(detail)[:500], attempt_id))
        finally:
            c.close()

    def note(self, key: str, transport: str, outcome: str, remote_id: str = "", detail: str = "") -> None:
        c = self._connect()
        try:
            with c:
                c.execute("INSERT INTO attempts (key, transport, outcome, remote_id, detail, at, at_epoch)"
                          " VALUES (?, ?, ?, ?, ?, ?, ?)",
                          (key, transport, outcome, remote_id, redact(detail)[:500], utc_now(), _epoch()))
        finally:
            c.close()

    def pending_state(self, key: str, transport: str) -> dict:
        """Is an earlier send to ``transport`` still unconfirmed, and how many were there?"""
        state = {"unconfirmed": 0, "pending": False, "since": None}
        for attempt in self.attempts(key):
            if attempt["transport"] != transport:
                continue
            if attempt["outcome"] in (UNCONFIRMED, INFLIGHT):
                state["unconfirmed"] += 1
                if not state["pending"]:
                    state["since"] = attempt["at_epoch"]
                state["pending"] = True
            elif attempt["outcome"] == ABSENT:
                state.update(unconfirmed=0, pending=False, since=None)
        return state

    def confirm(self, key: str, transport: str, outcome: str, remote_id: str, detail: str = "", *,
                attempt_id: int | None = None, reconciled: bool = False,
                possible_duplicate: bool = False) -> None:
        """Persist the receipt and mark the alert delivered in one transaction."""
        c = self._connect()
        try:
            with c:
                if attempt_id is None:
                    c.execute("INSERT INTO attempts (key, transport, outcome, remote_id, detail, at, at_epoch)"
                              " VALUES (?, ?, ?, ?, ?, ?, ?)",
                              (key, transport, outcome, remote_id, detail[:500], utc_now(), _epoch()))
                else:
                    c.execute("UPDATE attempts SET outcome = ?, remote_id = ?, detail = ? WHERE id = ?",
                              (outcome, remote_id, detail[:500], attempt_id))
                self._mark_delivered(c, key, transport, remote_id, reconciled, possible_duplicate)
        finally:
            c.close()

    @staticmethod
    def _mark_delivered(c, key, transport, remote_id, reconciled, possible_duplicate) -> None:
        c.execute("UPDATE alerts SET status = 'delivered', delivered_via = ?, remote_id = ?, reconciled = ?,"
                  " possible_duplicate = ?, last_error = '', lease_until = 0, delivered_at = ? WHERE key = ?",
                  (transport, remote_id, int(reconciled), int(possible_duplicate), utc_now(), key))

    def adopt_receipt(self, key: str) -> bool:
        """Settle a queued alert from a receipt an earlier pass persisted but did not mark."""
        c = self._connect()
        try:
            with c:
                row = c.execute("SELECT transport, outcome, remote_id FROM attempts WHERE key = ?"
                                " AND outcome IN (?, ?) ORDER BY id DESC LIMIT 1",
                                (key, CONFIRMED, FOUND)).fetchone()
                if row is None:
                    return False
                self._mark_delivered(c, key, row["transport"], row["remote_id"],
                                     row["outcome"] == FOUND, False)
                return True
        finally:
            c.close()

    def reschedule(self, key: str, *, error: str, retry_after: float = 0.0, backoff: bool = True) -> float:
        c = self._connect()
        try:
            with c:
                row = c.execute("SELECT passes FROM alerts WHERE key = ?", (key,)).fetchone()
                passes = int(row["passes"] if row else 0) + (1 if backoff else 0)
                delay = max(retry_after, min(BACKOFF_CAP_SECONDS,
                                             BACKOFF_BASE_SECONDS * (2 ** max(passes - 1, 0))))
                c.execute("UPDATE alerts SET passes = ?, next_attempt_at = ?, lease_until = 0, last_error = ?"
                          " WHERE key = ?", (passes, _epoch() + delay, redact(error)[:500], key))
            return delay
        finally:
            c.close()

    def last_outcome(self, transport: str) -> dict | None:
        c = self._connect()
        try:
            row = c.execute("SELECT * FROM attempts WHERE transport = ? AND outcome IN (?, ?, ?, ?)"
                            " ORDER BY id DESC LIMIT 1", (transport, CONFIRMED, FOUND, REJECTED, UNCONFIRMED)).fetchone()
        finally:
            c.close()
        return {n: row[n] for n in row.keys()} if row else None


# --------------------------------------------------------------------------- #
# the dispatcher
# --------------------------------------------------------------------------- #
class Dispatcher:
    """Drives queued alerts to a confirmed receipt at the one configured destination."""

    def __init__(self, outbox: Outbox, transport: Transport | None):
        self.outbox = outbox
        self.transport = transport

    def deliver(self, row: Mapping[str, Any]) -> dict:
        """One pass for a row this process has claimed; returns the stored row."""
        key = row["key"]
        alert = {name: row[name] for name in ("kind", "source", "title", "body", "severity", "source_url")}
        alert["key"] = key
        outbox, transport = self.outbox, self.transport
        if outbox.adopt_receipt(key):
            return outbox.get(key)
        if transport is None:
            outbox.reschedule(key, error="no alert destination configured", backoff=False)
            return outbox.get(key)
        state = outbox.pending_state(key, transport.name)
        # 1. Settle every send whose reply was lost, before sending anything.
        if state["pending"]:
            lookup = transport.find(alert, since=state["since"])
            if lookup.status == "found":
                outbox.confirm(key, transport.name, FOUND, lookup.remote_id,
                               "reconciled: already delivered", reconciled=True)
                return outbox.get(key)
            if lookup.status == "absent":
                outbox.note(key, transport.name, ABSENT, detail="reconciled: never delivered")
                state.update(pending=False, unconfirmed=0, since=None)
        if state["pending"] and state["unconfirmed"] >= MAX_BLIND_SENDS:
            outbox.reschedule(key, error=f"{transport.name}: reply lost {state['unconfirmed']}x and "
                                         "cannot be looked up; needs an operator")
            return outbox.get(key)
        # 2. Never send to an audience that is not verified to exist.
        blocked = transport.readiness()
        if blocked:
            outbox.reschedule(key, error=blocked)
            return outbox.get(key)
        # 3. Send; only a receipt is delivery.
        blind = state["pending"]
        started = _epoch()
        attempt = outbox.begin_attempt(key, transport.name)
        try:
            result = transport.send(alert)
        except Exception as exc:  # noqa: BLE001 - an exception is "unknown", never delivered
            result = SendResult(UNCONFIRMED, detail=f"{type(exc).__name__}: {exc}")
        if result.outcome == CONFIRMED and result.remote_id:
            outbox.confirm(key, transport.name, CONFIRMED, result.remote_id, result.detail,
                           attempt_id=attempt, possible_duplicate=blind)
            return outbox.get(key)
        outcome = result.outcome if result.outcome in (REJECTED, UNCONFIRMED) else UNCONFIRMED
        outbox.finish_attempt(attempt, outcome, "", result.detail)
        error = f"{transport.name}: {outcome}: {result.detail}"
        if outcome == UNCONFIRMED:
            lookup = transport.find(alert, since=started)
            if lookup.status == "found":
                outbox.confirm(key, transport.name, FOUND, lookup.remote_id,
                               "reconciled: already delivered", reconciled=True)
                return outbox.get(key)
            if lookup.status == "absent":
                outbox.note(key, transport.name, ABSENT, detail="reconciled: never delivered")
        outbox.reschedule(key, error=error, retry_after=result.retry_after)
        return outbox.get(key)

    def drain(self, *, budget_seconds: float = DRAIN_BUDGET_SECONDS, limit: int = DRAIN_LIMIT) -> dict:
        deadline = time.monotonic() + budget_seconds
        attempted, newly = 0, []
        for row in self.outbox.due(limit):
            if time.monotonic() >= deadline:
                break
            if not self.outbox.claim(row["key"]):
                continue
            attempted += 1
            after = self.deliver(row)
            if after["status"] == "delivered":
                newly.append(after["key"])
        return {"attempted": attempted, "delivered_now": newly}


def health(outbox: Outbox, transport: Transport | None) -> dict:
    """``ok`` | ``degraded`` | ``unconfigured``, always with the reasons."""
    pending = outbox.undelivered()
    oldest = max((_epoch() - r["created_epoch"] for r in pending), default=0.0)
    reasons: list[str] = []
    if transport is None:
        state = "unconfigured"
        reasons.append(f"no alert destination is configured ({DESTINATION_ENV}=github|sns|discord)")
    else:
        state = "ok"
        last = outbox.last_outcome(transport.name)
        if last and last["outcome"] not in (CONFIRMED, FOUND):
            state = "degraded"
            reasons.append(f"last {transport.name} attempt was {last['outcome']}: {last['detail']}")
        blocked = transport.readiness()
        if blocked:
            state = "degraded"
            reasons.append(blocked)
        if pending and oldest > STUCK_AFTER_SECONDS:
            state = "degraded"
            reasons.append(f"{len(pending)} alert(s) undelivered, oldest {int(oldest)}s")
    return {"state": state, "destination": transport.name if transport else None,
            "undelivered": len(pending), "oldest_undelivered_seconds": max(0, int(oldest)), "reasons": reasons}


# --------------------------------------------------------------------------- #
# the caller-facing API
# --------------------------------------------------------------------------- #
def enqueue(operation_id: str, kind: str, source: str, *, title: str = "", body: str = "",
            severity: str = "info", source_url: str = "", state_dir: str | os.PathLike[str] | None = None) -> None:
    """Durably accept an alert, idempotent on ``operation_id``; raises unless committed.

    The first content for an id stands: re-raising it with other text is not an
    error and does not change what is sent. Text is redacted before it is stored.
    """
    if not isinstance(operation_id, str) or not _ID_RE.fullmatch(operation_id):
        raise NotifyRefused(f"operation_id must match {_ID_RE.pattern}: {operation_id!r}")
    if severity not in _SEVERITIES:
        raise NotifyRefused(f"severity must be one of {', '.join(_SEVERITIES)}")
    alert = {"key": operation_id, "kind": redact(kind)[:64], "source": redact(source)[:200],
             "title": redact(title or f"{kind} {operation_id}")[:256], "body": redact(body)[:20000],
             "severity": severity, "source_url": redact(source_url)[:500]}
    try:
        Outbox(resolve_state_dir(state_dir)).enqueue(alert)
    except sqlite3.Error as exc:
        raise NotifyRefused(f"alert outbox unavailable: {exc}") from exc


def status(operation_id: str, *, state_dir: str | os.PathLike[str] | None = None) -> str | None:
    """``queued``, ``delivered`` or ``None`` when the outbox has no such alert."""
    try:
        row = Outbox(resolve_state_dir(state_dir)).get(operation_id)
    except sqlite3.Error:
        return None
    return None if row is None else str(row["status"])


def delivered(operation_id: str, *, state_dir: str | os.PathLike[str] | None = None) -> bool:
    """True only when the destination confirmed this alert (receipt or lookup hit)."""
    return status(operation_id, state_dir=state_dir) == "delivered"


def _receipt(row: Mapping[str, Any]) -> dict:
    return {"transport": row["delivered_via"], "remote_id": row["remote_id"],
            "delivered_at": row["delivered_at"]}


def _pending_alert(item: Mapping[str, Any]) -> dict:
    ident = item.get("id")
    kind = str(item.get("kind") or "alert")
    outcome = str(item.get("status") or "")
    failed = outcome not in ("", "ok", "completed", "success") or item.get("returncode") not in (None, 0)
    fields = [f"{name}: {item[name]}" for name in
              ("schedule_id", "canonical_utc_slot", "status", "returncode", "job_id", "intent_id")
              if item.get(name) not in (None, "")]
    return {"operation_id": ident, "kind": kind, "source": str(item.get("schedule_id") or kind),
            "title": str(item.get("title") or f"{kind} {item.get('schedule_id') or ident}: {outcome or 'event'}"),
            "body": str(item.get("body") or "\n".join(fields)),
            "severity": str(item.get("severity") or ("warn" if failed else "info"))}


def drain(pending: Sequence[Mapping[str, Any]] = (), *, directory: str | os.PathLike[str] | None = None,
          transport: Transport | None = None, budget_seconds: float = DRAIN_BUDGET_SECONDS,
          env: Mapping[str, str] | None = None) -> dict:
    """Enqueue ``pending``, drain the outbox, report receipts for what is confirmed."""
    base = resolve_state_dir(directory)
    outbox = Outbox(base)
    if transport is None:
        try:
            transport = build_transport(env, state_dir=base)
        except NotifyRefused as exc:
            transport_error = str(exc)
        else:
            transport_error = ""
    else:
        transport_error = ""
    requested: list[str] = []
    rejected: list[dict] = []
    for item in pending:
        try:
            spec = _pending_alert(item)
            enqueue(**spec, state_dir=base)
            requested.append(spec["operation_id"])
        except NotifyRefused as exc:
            rejected.append({"id": str(item.get("id")), "error": str(exc)})
    ran = Dispatcher(outbox, transport).drain(budget_seconds=budget_seconds)
    report = health(outbox, transport)
    if transport_error:
        report = {**report, "state": "unconfigured", "reasons": [transport_error, *report["reasons"]]}
    if rejected:
        if report["state"] == "ok":
            report["state"] = "degraded"
        report["reasons"].insert(0, f"{len(rejected)} alert(s) rejected by the outbox")
    report["last_error"] = redact(report["reasons"][0])[:240] if report["reasons"] else None
    ids = list(dict.fromkeys([*requested, *ran["delivered_now"]]))
    done, queued = [], []
    for ident in ids:
        row = outbox.get(ident)
        if row and row["status"] == "delivered":
            done.append({"id": ident, "receipt": _receipt(row)})
        elif row:
            queued.append(ident)
    return {"delivered": done, "queued": queued, "rejected": rejected,
            "attempted": ran["attempted"], "health": report}


def _read_stdin() -> list[Mapping[str, Any]]:
    try:
        if sys.stdin is None or sys.stdin.isatty():
            return []
        raw = sys.stdin.read()
    except (OSError, ValueError):
        return []
    if not raw.strip():
        return []
    document = json.loads(raw)
    items = document.get("pending") if isinstance(document, dict) else None
    if not isinstance(items, list) or not all(isinstance(i, dict) for i in items):
        raise NotifyRefused('stdin must be {"pending": [ {...}, ... ]}')
    return items


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m deploy.aws.controller.notify")
    sub = parser.add_subparsers(dest="command", required=True)
    drain_parser = sub.add_parser("drain", help="enqueue stdin items and drain the outbox")
    drain_parser.add_argument("--state-dir", default=None)
    drain_parser.add_argument("--budget", type=float, default=DRAIN_BUDGET_SECONDS)
    args = parser.parse_args(argv)
    try:
        report = drain(_read_stdin(), directory=args.state_dir, budget_seconds=args.budget)
    except (NotifyRefused, ValueError, sqlite3.Error) as exc:
        print(json.dumps({"ok": False, "error": redact(str(exc))}), file=sys.stdout)
        return 1
    print(json.dumps({"ok": True, **report}, sort_keys=True))
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
